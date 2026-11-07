"""Firmware projects as a source of flight-controller facts (publisher class firmware_project).

* Betaflight targets in both repository layouts: the unified targets (github.com/betaflight/unified-targets,
  configs/default/<MFR>-<BOARD>.config, Betaflight 4.0 to 4.4) and the config headers of betaflight/config
  (configs/<MFR>/<BOARD>/config.h, Betaflight 4.5+). Both state the board's resources: motor outputs and pins, UARTs,
  gyro and MCU, and the barometer, OSD chip and blackbox device the file wires (CAT-016, CAT-029).
  `betaflight_target_format` tells the layouts apart and `parse_betaflight_target` dispatches.
* ArduPilot's autopilot index (ardupilot.org/copter/docs/common-autopilots.html) and PX4's flight
  controller index (docs.px4.io/main/en/flight_controller/): which boards each firmware supports;
  every board on either list accepts MAVLink offboard commands (CAT-017). Per-board pages give
  UART and output counts in prose; `board_page_facts` reads the usual phrasings (CAT-028).
All parsers work on saved text/HTML; nothing here touches the network.
"""
from __future__ import annotations

import re
from html import unescape

_RES = re.compile(r"^resource\s+([A-Z_0-9]+)\s+(\d+)\s+(\S+)", re.MULTILINE)
_SET = re.compile(r"^set\s+([a-z0-9_]+)\s*=\s*(\S+)", re.MULTILINE)

# betaflight/config headers: one `#define NAME VALUE` per fact; a trailing backslash continues a macro on the next line
_DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_][A-Za-z0-9_]*)(?:[ \t]+([^\n\\]*?))?[ \t]*\\?[ \t]*$", re.MULTILINE)
_PIN = re.compile(r"^P([A-K])(\d{1,2})$")  # the header's pin names: PB6 is port B pin 6, which the CLI calls B06
_MOTOR_PIN = re.compile(r"MOTOR(\d+)_PIN")
_UART_PIN = re.compile(r"((?:LP)?UART\d+)_(?:TX|RX)_PIN")
_SENSOR_DEFINE = re.compile(r"USE_(?:GYRO|ACC|ACCGYRO)(?:_SPI|_I2C)?_([A-Z0-9]+)")
_GYRO_PIN = re.compile(r"GYRO_(\d)_(?:CS|EXTI)_PIN")
_IMU_PREFIXES = ("ICM", "MPU", "BMI", "LSM", "IIM", "ASM", "IIS")
_HEADER_MARK = re.compile(r"^[ \t]*#[ \t]*define[ \t]+(?:BOARD_NAME|FC_TARGET_MCU|MANUFACTURER_ID)\b", re.MULTILINE)
_UNIFIED_MARK = re.compile(r"^(?:board_name|manufacturer_id|resource)\s+\S|^#\s*Betaflight\s*/", re.MULTILINE)
# the resources that wire a flash chip or an SD card slot in a unified target, and the pins a header names for them; SDCARD_SPI_CS_PIN is the pin
# a unified target calls SDCARD_CS (SPEEDYBEEF405V4: PC14 and C14). FLASH_SPI_INSTANCE and SDCARD_SPI_INSTANCE are bus assignments, USE_FLASH* and
# USE_SDCARD* driver declarations; neither names a device on its own.
_BLACKBOX_RESOURCES = frozenset({"FLASH_CS", "SDCARD_CS", "SDCARD_DETECT"})
_BLACKBOX_PINS = ("FLASH_CS_PIN", "SDCARD_SPI_CS_PIN", "SDCARD_DETECT_PIN")

# board pages: the phrasings firmware projects use for counts
_UART_WORDS = r"(?:UARTs?|serial ports?|serial interfaces?)"
_UART_QUALIFIERS = r"(?:(?:general[- ]purpose|hardware|hw|full|dedicated)\s+)*"
_UART_COUNT = re.compile(rf"\b(\d{{1,2}})\s*-?\s*(?:x\s*)?{_UART_QUALIFIERS}{_UART_WORDS}\b", re.IGNORECASE)
_UART_LABEL = re.compile(rf"{_UART_WORDS}\s*[:=]\s*(\d{{1,2}})\b", re.IGNORECASE)
_SERIAL_MAP = re.compile(r"\bSERIAL(\d)\s*(?:->|=>|→)\s*((?:LP)?US?ART\d+|USB|OTG\d*)\b", re.IGNORECASE)
_PWM_COUNT = re.compile(r"\b(\d{1,2})\s*-?\s*(?:x\s*)?(?:(?:FMU|IO)\s+)?(?:PWM\s*(?:servo\s*)?|motor\s*)(?:outputs?|channels?)\b", re.IGNORECASE)
_PWM_LABEL = re.compile(r"(?:PWM|motor)\s*(?:servo\s*)?(?:outputs?|channels?)\s*[:=]\s*(\d{1,2})\b", re.IGNORECASE)
_MCU_PART = re.compile(r"\b(STM32[A-Z]\d{3}\w*|AT32F\d{3}\w*)\b")
_MCU_FAMILY = re.compile(r"\b(STM32[A-Z]\d)\b")
_IMU_NAME = re.compile(r"\b(ICM-?\d{5}|MPU-?\d{4}|BMI\d{3}|IIM-?\d{5}|ADIS\d{5})\b")


def parse_betaflight_config(text: str) -> dict:
    """Flight-controller fields from one unified-target config: board_name, manufacturer_id, mcu, motor_outputs, uarts, imus, has_baro, has_osd, has_blackbox.
    A device counts only when the target wires it or names it: a baro on a BARO_CS resource, unless the target turns it off with
    `baro_hardware = NONE` (BEFH-BETAFPVF405.config wires BARO_CS and sets that); an OSD chip on an OSD_CS resource; a blackbox on a FLASH_CS,
    SDCARD_CS or SDCARD_DETECT resource or a `blackbox_device` of SPIFLASH or SDCARD. A `#define USE_*` line declares a driver the build compiles
    in, not a fitted device: AIRB-AIRBOTF4.config declares USE_MAX7456 and wires no OSD_CS, and lists five baro drivers (USE_BARO_BMP280 twice);
    CLNE-FREEAXISF4.config declares USE_BARO and USE_BARO_BMP280 and sets `baro_hardware = NONE`. A bus setting (`baro_bustype`,
    `baro_i2c_device`, `max7456_spi_bus`) is no fitted device either: HBRO-KAKUTEH7.config sets `mag_bustype` and `mag_i2c_device` and declares no
    magnetometer. A baro on I2C has no chip select, so its file proves none. Comment text counts for nothing. Such a boolean is False, which
    the adapter reports as unverified."""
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
    imus = sorted({x for x in re.findall(r"\b(ICM\d{5}|MPU\d{4}|BMI\d{3}|LSM\d\w+)\b", text)})
    if imus:
        out["imus"] = imus
    wired = {k for k, _, _ in resources}
    out["has_baro"] = "BARO_CS" in wired and settings.get("baro_hardware", "").upper() != "NONE"
    out["has_osd"] = "OSD_CS" in wired
    bb = settings.get("blackbox_device", "").upper()
    out["has_blackbox"] = bool(wired & _BLACKBOX_RESOURCES) or bb in ("SPIFLASH", "SDCARD")
    out["gyro_count"] = len(gyros) if gyros else (1 if any(k == "GYRO_EXTI" for k, _, _ in resources) else 0)
    return out


def _strip_c_comments(text: str) -> str:
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL))


def cli_pin(pin: str) -> str:
    """A config.h pin name in the CLI resource form: PB6 → B06, PA10 → A10. Anything that is not a port pin comes back unchanged."""
    m = _PIN.match(pin.strip())
    return f"{m.group(1)}{int(m.group(2)):02d}" if m else pin.strip()


def _wired(defines: dict[str, str], name: str) -> bool:
    """True when the header defines `name` as a port pin (PC14); an absent define, NONE or a macro name wires nothing."""
    return bool(_PIN.match(defines.get(name, "")))


def parse_betaflight_config_h(text: str) -> dict:
    """Flight-controller fields from one betaflight/config header (configs/<MFR>/<BOARD>/config.h, Betaflight 4.5+): board_name, manufacturer_id,
    mcu (FC_TARGET_MCU), motor_outputs and motor_pins (the MOTORn_PIN defines in n order, written in the CLI resource form, PB6 → B06), uarts
    (distinct UARTn with a TX or RX pin; an LPUARTn is its own port), imus (the sensors named by USE_GYRO_*, USE_ACC_* and USE_ACCGYRO_*),
    has_baro (a BARO_CS_PIN), has_osd (a MAX7456_SPI_CS_PIN), has_blackbox (a FLASH_CS_PIN, SDCARD_SPI_CS_PIN or SDCARD_DETECT_PIN, or
    DEFAULT_BLACKBOX_DEVICE naming flash or the SD card), gyro_count (distinct GYRO_n CS or EXTI pins, else 1 when a sensor is named). A pin
    define counts only when its value is a port pin (PB6); NONE or a macro name is no pin. A device counts only when the header wires it or
    names it as the blackbox device, the rule of the unified layout: a driver declaration (USE_BARO*, USE_MAX7456, USE_FLASH*, USE_SDCARD*)
    or a bus assignment (BARO_I2C_INSTANCE, MAX7456_SPI_INSTANCE, FLASH_SPI_INSTANCE, SDCARD_SPI_INSTANCE) alone is no fitted device. The
    SpeedyBee F405 V4 header declares USE_BARO and USE_BARO_DPS310 and puts the baro on I2C, which wires no chip select, so its baro stays
    unverified; it also assigns MAG_I2C_INSTANCE and declares no magnetometer. Comments are dropped; preprocessor conditionals are not
    evaluated, so every #define counts whichever #if branch holds it and the first definition of a name wins. A count the header does not
    define stays absent; a boolean is False when the header wires no such device, which the adapter reports as unverified."""
    defines: dict[str, str] = {}
    for name, value in _DEFINE.findall(_strip_c_comments(text)):
        defines.setdefault(name, (value or "").strip())
    out: dict = {"firmware_support": ["betaflight"]}
    for key, define in (("board_name", "BOARD_NAME"), ("manufacturer_id", "MANUFACTURER_ID"), ("mcu", "FC_TARGET_MCU")):
        if defines.get(define):
            out[key] = defines[define]
    motors: list[tuple[int, str]] = []
    uarts: set[str] = set()
    imus: set[str] = set()
    gyros: set[str] = set()
    for name, value in defines.items():
        if (m := _MOTOR_PIN.fullmatch(name)) and _PIN.match(value):
            motors.append((int(m.group(1)), cli_pin(value)))
        elif (m := _UART_PIN.fullmatch(name)) and _PIN.match(value):
            uarts.add(m.group(1))
        elif (m := _SENSOR_DEFINE.fullmatch(name)) and m.group(1).startswith(_IMU_PREFIXES) and any(ch.isdigit() for ch in m.group(1)):
            imus.add(m.group(1))
        elif (m := _GYRO_PIN.fullmatch(name)) and _PIN.match(value):
            gyros.add(m.group(1))
    if motors:
        motors.sort(key=lambda x: x[0])
        out["motor_outputs"] = len(motors)
        out["motor_pins"] = [pin for _, pin in motors]  # resource order, for the Betaflight resource mapping (OUT-022)
    if uarts:
        out["uarts"] = len(uarts)
    if imus:
        out["imus"] = sorted(imus)
    out["has_baro"] = _wired(defines, "BARO_CS_PIN")
    out["has_osd"] = _wired(defines, "MAX7456_SPI_CS_PIN")
    out["has_blackbox"] = (any(_wired(defines, p) for p in _BLACKBOX_PINS)
                           or defines.get("DEFAULT_BLACKBOX_DEVICE") in ("BLACKBOX_DEVICE_FLASH", "BLACKBOX_DEVICE_SDCARD"))
    out["gyro_count"] = len(gyros) if gyros else (1 if imus else 0)
    return out


def betaflight_target_format(text: str) -> str | None:
    """'config.h' for a betaflight/config header (a #define of BOARD_NAME, FC_TARGET_MCU or MANUFACTURER_ID), 'unified' for a unified-target
    .config (board_name, manufacturer_id or resource lines, or the '# Betaflight / <MCU>' header), None for anything else."""
    if _HEADER_MARK.search(text):
        return "config.h"
    if _UNIFIED_MARK.search(text):
        return "unified"
    return None


def parse_betaflight_target(text: str) -> dict:
    """Either Betaflight layout through its parser, with `target_format` ('config.h', 'unified' or 'unknown') in the result. Text in neither
    layout goes through the unified parser, which then states nothing beyond the firmware."""
    fmt = betaflight_target_format(text)
    out = parse_betaflight_config_h(text) if fmt == "config.h" else parse_betaflight_config(text)
    out["target_format"] = fmt or "unknown"
    return out


def _strip(html: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(text))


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
    """PWM output and UART counts and the MCU from a board page's prose, when the page states them. Phrasings read: '8 PWM outputs',
    '16- PWM servo outputs', '8x motor outputs', 'PWM outputs: 8'; '7 UARTs', '6x UARTs', '3 general purpose serial ports', 'UARTs: 8';
    an ArduPilot 'SERIALn -> UARTx' mapping list, counted by its distinct U(S)ART targets (a USB or OTG entry is not a UART); 'STM32H743'
    or, when the page gives no part number, the family it names ('STM32H7'); IMU part numbers. Several mentions give the largest count
    (an overview says '8 UARTs', a connector '1 UART'). Each count comes with the phrase it was read from (`motor_outputs_from`,
    `uarts_from`; `mcu_from` when only the family is named) so the candidate's notes carry the derivation. A figure the page does not
    state stays absent."""
    t = _strip(html)
    out: dict = {}
    pwm = [(int(m.group(1)), m.group(0)) for m in _PWM_COUNT.finditer(t)] + [(int(m.group(1)), m.group(0)) for m in _PWM_LABEL.finditer(t)]
    if pwm:
        out["motor_outputs"], out["motor_outputs_from"] = max(pwm, key=lambda x: x[0])
    uarts = [(int(m.group(1)), m.group(0)) for m in _UART_COUNT.finditer(t)] + [(int(m.group(1)), m.group(0)) for m in _UART_LABEL.finditer(t)]
    serial = _SERIAL_MAP.findall(t)
    targets: list[str] = []
    for _n, target in serial:
        if target.upper().startswith(("UART", "USART", "LPUART")) and target.upper() not in targets:
            targets.append(target.upper())
    if targets:
        uarts.append((len(targets), f"SERIAL mapping: {len(targets)} of {len(serial)} SERIALn entries map to a UART ({', '.join(targets)})"))
    if uarts:
        out["uarts"], out["uarts_from"] = max(uarts, key=lambda x: x[0])  # the board count is the largest mention
    parts = _MCU_PART.findall(t)
    if parts:
        out["mcu"] = parts[0]
    else:
        fam = _MCU_FAMILY.search(t)
        if fam:
            out["mcu"] = fam.group(1)
            out["mcu_from"] = f"the page names the family {fam.group(1)}, not a part number"
    imus = sorted(set(_IMU_NAME.findall(t)))
    if imus:
        out["imus"] = imus
    return out
