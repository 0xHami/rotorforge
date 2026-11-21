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
from rotorforge_engine.catalog.ingest.firmware_targets import board_page_facts, parse_ardupilot_index, parse_betaflight_config, parse_px4_index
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
    # 'Up to 30.5"' bounds the propeller and '24.5"-DP Maximum on 14S' bounds it on 14S: no smallest size, whatever size the
    # page recommends
    assert f["prop_max_in"] == 30.5 and "prop_min_in" not in f and f["shaft_mm"] == 4.0 and f["max_current_a"] == 20 and f["io_a"] == 0.6


def test_first_real_motor_promotes_through_the_pipeline(tmp_path):
    """CAT-011 with CAT-024: the saved T-Motor store page -> candidate carrying its source and the register's terms -> promote ->
    a sourced motor with its two thrust tables, one per propeller sweep. The live run on 2026-10-10 did the same for the KDE6213XF-108 (page + PDF merged)."""
    path = FIX / "tmotor_u8ii_pro_tables.html"
    html = path.read_bytes()
    cap = RawCapture(url="https://store.tmotor.com/goods.php?id=1197", fetched_at=date(2026, 10, 10), content_type="text/html",
                     sha256=hashlib.sha256(html).hexdigest(), path=str(path))
    rec = ingest_capture(cap, html, "motor", "T-Motor", "U8II Pro KV100", "T-Motor", PublisherClass.MANUFACTURER, Licence.UNKNOWN, "T-Motor U8II Pro KV100")
    _apply_rule(rec.source, check_access(cap.url))
    assert rec.fields["kv"] == 100 and rec.fields["cells_min"] == 12 and rec.fields["cells_max"] == 12 and rec.fields["mass_g"] == 287
    assert len(rec.thrust_tables) == 2 and rec.source.terms.value == "silent" and rec.source.licence.value == "unknown"  # one table per sweep; the row quotes no grant (SCR-048)
    cand = tmp_path / "cand"
    cand.mkdir()
    write_candidates([rec], cand / "tmotor.json")
    srcs, items = read_candidates(cand / "tmotor.json")
    assert [s.id for s in srcs] == [rec.source.id] and items[0]["id"] == rec.component_id()
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    cat = Catalogue.load_dir(tmp_path / "sourced")
    m = cat.get(rec.component_id())
    assert cat.is_sourced(m) and len(m.thrust_tables) == 2 and m.cells_max == 12 and cat.kind == "sourced"


def test_betaflight_unified_targets_give_outputs_uarts_and_sensors():
    expect = {"SPBE-SPEEDYBEEF405V4": ("STM32F405", 8, 6), "MTKS-MATEKH743": ("STM32H743", 8, 7), "HBRO-KAKUTEH7": ("STM32H743", 8, 6)}
    for name, (mcu, motors, uarts) in expect.items():
        f = parse_betaflight_config((FW / f"{name}.config").read_text())
        assert f["board_name"] == name.split("-", 1)[1] and f["mcu"] == mcu and f["motor_outputs"] == motors and f["uarts"] == uarts
        assert f["firmware_support"] == ["betaflight"] and f["has_osd"] and f["has_blackbox"]  # has_baro unverified: each baro sits on I2C, which wires no chip select
    assert parse_betaflight_config((FW / "MTKS-MATEKH743.config").read_text())["gyro_count"] == 2


def test_ardupilot_and_px4_indexes_list_boards_with_offboard_capability():
    ap = parse_ardupilot_index((FW / "ardupilot_common_autopilots_excerpt.html").read_text())
    assert len(ap) > 100 and all(b["firmware"] == "ardupilot" and b["offboard_capable"] for b in ap)
    assert any("pixhawk6c" in b["page"].lower() for b in ap) and any(b["discontinued"] for b in ap)
    px = parse_px4_index((FW / "px4_flight_controller_index_excerpt.html").read_text())
    assert len(px) > 40 and any("pixhawk6c" in b["page"] for b in px) and all(b["firmware"] == "px4" for b in px)
    facts = board_page_facts((FW / "px4_pixhawk6c_excerpt.txt").read_text())
    assert facts.get("mcu") == "STM32H743" and "ICM-42688-P" in facts.get("imus", [])
