"""Parsers against real published documents saved as text excerpts (CAT-005 PDF layout on a KDE sheet, CAT-016 Betaflight targets,
CAT-017 ArduPilot / PX4 hardware lists, CAT-006 on a real APC file is in test_ingest_live_files)."""
import hashlib
from datetime import date
from pathlib import Path

from rotorforge_engine import Catalogue
from rotorforge_engine.catalog.access import check_access
from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates, write_candidates
from rotorforge_engine.catalog.ingest.cli import _apply_rule
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.fetch import ingest_capture
from rotorforge_engine.catalog.ingest.firmware_targets import (
    betaflight_target_format,
    board_page_facts,
    parse_ardupilot_index,
    parse_betaflight_config,
    parse_betaflight_config_h,
    parse_betaflight_target,
    parse_px4_index,
)
from rotorforge_engine.catalog.ingest.kde_pdf import is_kde_performance_sheet, parse_kde_performance
from rotorforge_engine.catalog.ingest.normalise import canonical_key, normalise_record, prop_inches
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Derivation, FieldProvenance, Licence, Motor, PublisherClass, Source, ThrustTable

FIX = Path(__file__).parent / "fixtures" / "ingest"
FW = FIX / "firmware"


def test_kde_performance_sheet_yields_tables_per_prop_and_voltage():
    text = (FIX / "kde_6213xf_108_performance.txt").read_text()
    assert is_kde_performance_sheet(text)
    tables, notes = parse_kde_performance(text)
    assert len(tables) >= 12
    volts = {t["voltage_v"] for t in tables}
    assert {25.2, 33.6, 42.0, 50.4} <= volts  # 6S, 8S, 10S, 12S at full charge
    t = next(t for t in tables if t["voltage_v"] == 25.2 and t["prop_diameter_in"] == 27.5 and t["prop_blades"] == 2)
    assert t["prop_pitch_in"] == 8.9 and len(t["points"]) == 7
    full = t["points"][-1]
    assert full["throttle_pct"] == 100 and full["thrust_g"] == 3075 and full["thrust_measured_g"] == 2804 and full["power_w"] == 271 and full["rpm"] == 2410
    assert all(p["voltage_v"] == 25.2 for p in t["points"])
    assert any("sea level" in n for n in notes)
    # the tables pass the plausibility validator as part of a motor record
    src = Source(id="src-kde-test", url="https://www.kdedirect.com/products/kde6213xf-108", publisher="KDE Direct", publisher_class=PublisherClass.MANUFACTURER, retrieved_at=__import__("datetime").date(2026, 10, 10))
    prov = FieldProvenance(source_id=src.id, derivation=Derivation.PARSED_PDF)
    m = Motor(id="RF-MOT-KDETEST", category="motor", brand="KDE Direct", mpn="KDE6213XF-108", name="KDE6213XF-108", kv=108, mass_g=360, cells_min=6, cells_max=14,
              thrust_tables=[ThrustTable(**{k: v for k, v in t.items() if k != "points"}, points=[{k: v for k, v in p.items() if k in ("throttle_pct", "thrust_g", "current_a", "power_w", "rpm", "voltage_v", "efficiency_g_w")} for p in t["points"]], provenance=prov) for t in tables])
    rep = validate_all([m])
    assert not rep.errors(m.id), [f.detail for f in rep.errors(m.id)]


def test_normaliser_learned_from_the_kde_page():
    assert canonical_key("Maximum Continuous Current*") == "max_current_a"
    assert canonical_key("Shaft Length") is None and canonical_key("Shaft Diameter") == "shaft_mm"
    assert canonical_key("Stator Poles") is None
    assert prop_inches('Up to 30.5"-TP ( 24.5"-DP Maximum on 14S)') == [30.5, 24.5]
    f, _ = normalise_record({"Recommended Propeller": 'KDE Direct 27.5" x 8.9 Dual-Propeller Blades', "Propeller Blade Size": 'Up to 30.5"-TP ( 24.5"-DP Maximum on 14S)',
                             "Shaft Diameter": "ф4 mm ( ф8 mm Internal)", "Shaft Length": "5.5 mm", "Maximum Continuous Current*": "20 A (180 s)", "Io (@10V)": "0.6 A"}, "motor")
    assert f["prop_max_in"] == 30.5 and f["prop_min_in"] == 24.5 and f["shaft_mm"] == 4.0 and f["max_current_a"] == 20 and f["io_a"] == 0.6


def test_first_real_motor_promotes_through_the_pipeline(tmp_path):
    """CAT-011 with CAT-024: the saved T-Motor store page -> candidate carrying its source and the register's terms -> promote ->
    a sourced motor with its three thrust tables. The live run on 2026-10-10 did the same for the KDE6213XF-108 (page + PDF merged)."""
    path = FIX / "tmotor_u8ii_pro_tables.html"
    html = path.read_bytes()
    cap = RawCapture(url="https://store.tmotor.com/goods.php?id=1197", fetched_at=date(2026, 10, 10), content_type="text/html",
                     sha256=hashlib.sha256(html).hexdigest(), path=str(path))
    rec = ingest_capture(cap, html, "motor", "T-Motor", "U8II Pro KV100", "T-Motor", PublisherClass.MANUFACTURER, Licence.UNKNOWN, "T-Motor U8II Pro KV100")
    _apply_rule(rec.source, check_access(cap.url))
    assert rec.fields["kv"] == 100 and rec.fields["cells_min"] == 12 and rec.fields["cells_max"] == 12 and rec.fields["mass_g"] == 287
    assert len(rec.thrust_tables) == 3 and rec.source.terms.value == "silent" and rec.source.licence.value == "commercial_ok"
    cand = tmp_path / "cand"
    cand.mkdir()
    write_candidates([rec], cand / "tmotor.json")
    srcs, items = read_candidates(cand / "tmotor.json")
    assert [s.id for s in srcs] == [rec.source.id] and items[0]["id"] == rec.component_id()
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    cat = Catalogue.load_dir(tmp_path / "sourced")
    m = cat.get(rec.component_id())
    assert cat.is_sourced(m) and len(m.thrust_tables) == 3 and m.cells_max == 12 and cat.kind == "sourced"


def test_betaflight_unified_targets_give_outputs_uarts_and_sensors():
    expect = {"SPBE-SPEEDYBEEF405V4": ("STM32F405", 8, 6), "MTKS-MATEKH743": ("STM32H743", 8, 7), "HBRO-KAKUTEH7": ("STM32H743", 8, 6)}
    for name, (mcu, motors, uarts) in expect.items():
        f = parse_betaflight_config((FW / f"{name}.config").read_text())
        assert f["board_name"] == name.split("-", 1)[1] and f["mcu"] == mcu and f["motor_outputs"] == motors and f["uarts"] == uarts
        assert f["firmware_support"] == ["betaflight"] and f["has_baro"] and f["has_osd"] and f["has_blackbox"]
    assert parse_betaflight_config((FW / "MTKS-MATEKH743.config").read_text())["gyro_count"] == 2


def test_ardupilot_and_px4_indexes_list_boards_with_offboard_capability():
    ap = parse_ardupilot_index((FW / "ardupilot_common_autopilots_excerpt.html").read_text())
    assert len(ap) > 100 and all(b["firmware"] == "ardupilot" and b["offboard_capable"] for b in ap)
    assert any("pixhawk6c" in b["page"].lower() for b in ap) and any(b["discontinued"] for b in ap)
    px = parse_px4_index((FW / "px4_flight_controller_index_excerpt.html").read_text())
    assert len(px) > 40 and any("pixhawk6c" in b["page"] for b in px) and all(b["firmware"] == "px4" for b in px)
    facts = board_page_facts((FW / "px4_pixhawk6c_excerpt.txt").read_text())
    assert facts.get("mcu") == "STM32H743" and "ICM-42688" in facts.get("imus", [])


def test_board_page_prose_reads_servo_outputs_general_purpose_serial_ports_and_the_mcu_family():
    """CAT-028, the firmware prose part. PX4 writes '16- PWM servo outputs' and '3 general purpose serial ports'; ArduPilot lists
    SERIAL0..7 with their UART targets and names only the family ('STM32H7 cpus'). Every count carries the phrase it came from."""
    px = board_page_facts((FW / "px4_pixhawk6c_excerpt.txt").read_text())
    assert px["motor_outputs"] == 16 and px["uarts"] == 3 and px["mcu"] == "STM32H743" and "ICM-42688" in px["imus"] and "BMI055" in px["imus"]
    assert px["motor_outputs_from"] == "16- PWM servo outputs" and px["uarts_from"] == "3 general purpose serial ports" and "mcu_from" not in px
    ap = board_page_facts((FW / "ardupilot_pixhawk6c_excerpt.txt").read_text())
    assert ap["uarts"] == 6 and ap["mcu"] == "STM32H7"  # SERIAL1..6 map to UART7, UART5, USART1, UART8, USART2, USART3; SERIAL0 is USB
    assert ap["uarts_from"].startswith("SERIAL mapping: 6 of 7") and "UART7" in ap["uarts_from"] and "USART3" in ap["uarts_from"] and "USB" not in ap["uarts_from"]
    assert "family" in ap["mcu_from"] and "STM32H7" in ap["mcu_from"]
    assert "motor_outputs" not in ap  # this excerpt ends inside the UART mapping, before the page's "PWM Output" section (the full article is under tests_scrape/fixtures/)
    # phrasings on other boards' pages, and what is not a count
    other = board_page_facts("<li>14 PWM servo outputs (8 from IO, 6 from FMU)</li><li>5 general purpose serial ports</li><li>2 GPS ports</li><li>1 I2C port</li>")
    assert other["motor_outputs"] == 14 and other["uarts"] == 5
    assert board_page_facts("<p>6x UARTs, 8x motor outputs, an AT32F435 MCU</p>") == {"uarts": 6, "uarts_from": "6x UARTs", "motor_outputs": 8, "motor_outputs_from": "8x motor outputs",
                                                                                         "mcu": "AT32F435"}
    usb_only = board_page_facts("<p>SERIAL0 -&gt; USB</p><p>SERIAL7 -&gt; USB (SLCAN)</p><p>an STM32 based board with 2 CAN buses</p>")
    assert "uarts" not in usb_only and "mcu" not in usb_only and "motor_outputs" not in usb_only
    assert "uarts" not in board_page_facts("<p>a full UART, such as SERIAL5 (UART3), would be needed; SERIAL1 - SERIAL4 on the Mini</p>")


def test_betaflight_config_h_header_yields_outputs_pins_uarts_gyro_and_mcu():
    """CAT-029: the betaflight/config header layout (Betaflight 4.5+ boards) parsed next to the unified target of the same board gives
    the same eight motor pins in the CLI resource form, the same six UARTs, the MCU from FC_TARGET_MCU and the gyro from USE_GYRO_SPI_*."""
    text = (FW / "SPEEDYBEEF405V4_config.h").read_text()
    unified = (FW / "SPBE-SPEEDYBEEF405V4.config").read_text()
    assert betaflight_target_format(text) == "config.h" and betaflight_target_format(unified) == "unified" and betaflight_target_format("not a target") is None
    h = parse_betaflight_config_h(text)
    u = parse_betaflight_config(unified)
    assert h["board_name"] == "SPEEDYBEEF405V4" and h["manufacturer_id"] == "SPBE" and h["mcu"] == "STM32F405" and h["firmware_support"] == ["betaflight"]
    assert h["motor_outputs"] == 8 and h["motor_pins"] == u["motor_pins"] == ["B06", "B07", "B00", "B01", "C08", "C09", "B10", "A15"]
    assert h["uarts"] == u["uarts"] == 6 and h["imus"] == ["ICM42688P"] and h["gyro_count"] == 1
    assert h["has_baro"] is True and h["has_osd"] is True and h["has_blackbox"] is True
    d = parse_betaflight_target(text)
    assert d["target_format"] == "config.h" and {k: v for k, v in d.items() if k != "target_format"} == h
    d2 = parse_betaflight_target(unified)
    assert d2["target_format"] == "unified" and d2["motor_pins"] == u["motor_pins"] and d2["board_name"] == "SPEEDYBEEF405V4"
    # a header that defines none of it states nothing: no counts, no pins, no sensors; a dual-gyro board counts its GYRO_n pins
    bare = parse_betaflight_config_h("/* licence */\n#pragma once\n#define FC_TARGET_MCU STM32H743\n#define BOARD_NAME X\n// #define MOTOR1_PIN PA0\n")
    assert bare["mcu"] == "STM32H743" and bare["board_name"] == "X" and "manufacturer_id" not in bare
    assert "motor_outputs" not in bare and "motor_pins" not in bare and "uarts" not in bare and "imus" not in bare and bare["gyro_count"] == 0
    assert bare["has_baro"] is False and bare["has_osd"] is False and bare["has_blackbox"] is False
    dual = parse_betaflight_config_h("#define USE_ACCGYRO_BMI270\n#define USE_GYRO_SPI_ICM42605\n#define GYRO_1_CS_PIN PA4\n#define GYRO_2_CS_PIN PC13\n#define USE_FLASH_W25Q128FV\n"
                                     "#define FLASH_CS_PIN PB12\n#define LPUART1_TX_PIN PA2\n#define UART1_TX_PIN PA9\n#define UART1_RX_PIN PA10\n#define MOTOR1_PIN PE9\n#define MOTOR2_PIN PE11\n")
    assert dual["gyro_count"] == 2 and dual["imus"] == ["BMI270", "ICM42605"] and dual["has_blackbox"] is True and dual["has_osd"] is False
    assert dual["uarts"] == 2 and dual["motor_outputs"] == 2 and dual["motor_pins"] == ["E09", "E11"] and "mcu" not in dual
