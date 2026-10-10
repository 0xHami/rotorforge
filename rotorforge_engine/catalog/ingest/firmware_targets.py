"""Firmware projects as a source of flight-controller facts (publisher class firmware_project).

* Betaflight unified targets (github.com/betaflight/unified-targets, configs/default/*.config): the
  board's resources — motor outputs, UARTs, gyro, barometer, OSD, blackbox (CAT-016).
* ArduPilot's autopilot index (ardupilot.org/copter/docs/common-autopilots.html) and PX4's flight
  controller index (docs.px4.io/main/en/flight_controller/): which boards each firmware supports;
  every board on either list accepts MAVLink offboard commands (CAT-017). Per-board pages give
  UART and output counts in prose; `board_page_facts` reads the usual phrasings.
All parsers work on saved text/HTML; nothing here touches the network.
"""
from __future__ import annotations

import re

_RES = re.compile(r"^resource\s+([A-Z_0-9]+)\s+(\d+)\s+(\S+)", re.MULTILINE)
_SET = re.compile(r"^set\s+([a-z0-9_]+)\s*=\s*(\S+)", re.MULTILINE)


def parse_betaflight_config(text: str) -> dict:
    """Flight-controller fields from one unified-target config: board_name, manufacturer_id, mcu, motor_outputs, uarts, imus, has_baro, has_osd, has_blackbox."""
    out: dict = {"firmware_support": ["betaflight"]}
    m = re.search(r"^board_name\s+(\S+)", text, re.MULTILINE)
    if m:
        out["board_name"] = m.group(1)
    m = re.search(r"^manufacturer_id\s+(\S+)", text, re.MULTILINE)
    if m:
        out["manufacturer_id"] = m.group(1)
    m = re.search(r"^#\s*Betaflight\s*/\s*(STM32\w+|AT32\w+|[A-Z0-9]+)", text, re.MULTILINE)
    if m:
        out["mcu"] = m.group(1)
    resources = _RES.findall(text)
    motors = {int(n) for kind, n, _ in resources if kind == "MOTOR"}
    out["motor_outputs"] = len(motors)
    pins = sorted(((int(n), pin) for kind, n, pin in resources if kind == "MOTOR"), key=lambda x: x[0])
    if pins:
        out["motor_pins"] = [pin for _, pin in pins]  # resource order, for the Betaflight resource mapping (OUT-022)
    uarts = {int(n) for kind, n, _ in resources if kind in ("SERIAL_TX", "SERIAL_RX")}
    out["uarts"] = len(uarts)
    settings = dict(_SET.findall(text))
    gyros = [v for k, v in settings.items() if k.startswith("gyro_") and k.endswith("_sensor_align")]
    hw = re.findall(r"^#\s*(?:config|name):?\s*(.*)$", text, re.MULTILINE)
    imus = sorted({x for x in re.findall(r"\b(ICM\d{5}|MPU\d{4}|BMI\d{3}|LSM\d\w+)\b", text)})
    if imus:
        out["imus"] = imus
    out["has_baro"] = any(k == "BARO_CS" for k, _, _ in resources) or any(k.startswith("baro_") for k in settings) or "BARO" in " ".join(hw).upper()
    out["has_osd"] = any(k == "OSD_CS" for k, _, _ in resources) or "max7456" in " ".join(settings)
    bb = settings.get("blackbox_device", "").upper()
    out["has_blackbox"] = any(k in ("FLASH_CS", "SDCARD_CS", "SDCARD_DETECT") for k, _, _ in resources) or bb in ("SPIFLASH", "SDCARD")
    out["gyro_count"] = len(gyros) if gyros else (1 if any(k == "GYRO_EXTI" for k, _, _ in resources) else 0)
    return out


def _strip(html: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def parse_ardupilot_index(html: str) -> list[dict]:
    """Boards on ArduPilot's autopilot index: name, relative page, section (Open Hardware / Closed Hardware / Linux Based / Discontinued)."""
    out: list[dict] = []
    section = None
    for m in re.finditer(r"<h2[^>]*>(.*?)</h2>|<a[^>]+href=\"(common-[a-z0-9-]+\.html)\"[^>]*>(.*?)</a>", html, flags=re.DOTALL | re.IGNORECASE):
        if m.group(1) is not None:
            section = re.sub(r"<[^>]+>|¶|#", "", m.group(1)).strip()
            continue
        href, label = m.group(2), re.sub(r"<[^>]+>", "", m.group(3)).strip()
        if not label or section is None or href in ("common-acknowledgments.html", "common-advanced-configuration.html"):
            continue
        if any(w in section.lower() for w in ("hardware", "linux", "discontinued")):
            out.append({"name": label, "page": href, "section": section, "firmware": "ardupilot", "offboard_capable": True,
                        "discontinued": "discontinued" in section.lower()})
    seen: set[str] = set()
    uniq = []
    for b in out:
        if b["page"] not in seen:
            seen.add(b["page"])
            uniq.append(b)
    return uniq


def parse_px4_index(html: str) -> list[dict]:
    """Boards on PX4's flight controller index: name and relative page; every one takes MAVLink offboard control."""
    out: list[dict] = []
    seen: set[str] = set()
    for m in re.finditer(r"<a[^>]+href=\"(/main/en/flight_controller/([a-z0-9_-]+)\.html)\"[^>]*>(.*?)</a>", html, flags=re.DOTALL | re.IGNORECASE):
        page, slug, label = m.group(1), m.group(2), re.sub(r"<[^>]+>", "", m.group(3)).strip()
        if slug in seen or slug in ("index", "autopilot_pixhawk_standard", "autopilot_manufacturer_supported", "autopilot_experimental") or not label:
            continue
        seen.add(slug)
        out.append({"name": label, "page": page, "firmware": "px4", "offboard_capable": True})
    return out


def board_page_facts(html: str) -> dict:
    """UART and PWM output counts and the MCU from a board page's prose, when stated: e.g. '8 PWM outputs', '7 UARTs', 'STM32H743'."""
    t = _strip(html)
    out: dict = {}
    uarts = [int(x) for x in re.findall(r"(\d{1,2})\s*(?:x\s*)?(?:UARTs?|serial ports?)\b", t, re.IGNORECASE)]
    uarts += [int(x) for x in re.findall(r"(?:UARTs?|serial ports?)\s*[:=]\s*(\d{1,2})\b", t, re.IGNORECASE)]
    if uarts:
        out["uarts"] = max(uarts)  # pages say "8 UARTs" in the overview and "1 UART" for a connector; the board count is the largest
    pwm = [int(x) for x in re.findall(r"(\d{1,2})\s*(?:x\s*)?PWM\s*(?:outputs?|servo|channels?)", t, re.IGNORECASE)]
    pwm += [int(x) for x in re.findall(r"PWM\s*(?:outputs?|channels?)\s*[:=]\s*(\d{1,2})\b", t, re.IGNORECASE)]
    if pwm:
        out["motor_outputs"] = max(pwm)
    m = re.search(r"\b(STM32[A-Z]\d{3}\w*|AT32F\d{3}\w*)\b", t)
    if m:
        out["mcu"] = m.group(1)
    imus = sorted({x for x in re.findall(r"\b(ICM-?\d{5}|MPU-?\d{4}|BMI\d{3}|IIM-?\d{5}|ADIS\d{5})\b", t)})
    if imus:
        out["imus"] = imus
    return out
