"""PHY-005 cold packs sag more; PHY-006 the motor-out check; PHY-002 the fallback model against real published tables."""
from pathlib import Path

from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page
from rotorforge_engine.catalog.ingest.kde_pdf import parse_kde_performance
from rotorforge_engine.physics.validation import fallback_residuals, residual_report, summarise
from rotorforge_engine.schema import Build

FIX = Path(__file__).parent / "fixtures" / "ingest"


def test_cold_pack_sags_more(engine):
    """PHY-005: below the reference temperature the pack's internal resistance rises (policy coefficient), so the landing
    voltage is lower. Hover endurance is not compared: cold air is denser, which lowers hover power and more than offsets the
    extra sag in this fixture; the test pins the sag, which is what the policy value models."""
    warm = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert isinstance(warm, Build)
    # the same aircraft in the cold: a cold pack's sag also lowers its full-throttle thrust (PHY-012), which can move the search to
    # another pack, so the comparison keeps the warm build's parts
    cold = engine.reevaluate(warm, {}, RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", temperature_c=-5))
    assert isinstance(cold, Build) and cold.selection == warm.selection
    assert cold.performance.landing_cell_v < warm.performance.landing_cell_v
    assert cold.performance.hover_power_w < warm.performance.hover_power_w  # denser air
    assert any("internal resistance x1.90" in w for w in cold.warnings)  # 1 + 0.03/C x 30 C
    assert not any("internal resistance x" in w for w in warm.warnings)
    assert "ir_temp_coeff_per_c" in Policy().margin_keys() or Policy().ir_temp_coeff_per_c == 0.03


def test_motor_out_check_is_present_and_sensible(engine):
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, motor_out_tolerance=True, wind="calm"))
    assert isinstance(b, Build) and b.layout == "hexa"
    mo = next(c for c in b.requirement_checks if c["check"] == "motor_out")
    assert mo["ok"] and "4 of 6" in mo["asked"]
    twr_mo = float(mo["got"])
    assert abs(twr_mo - b.performance.twr_derated * 4 / 6) < 0.05  # four of six rotors lift with one out and its opposite idled
    plain = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert not any(c["check"] == "motor_out" for c in plain.requirement_checks)


def _real_tables() -> list[tuple[str, dict]]:
    out = []
    kde, _ = parse_kde_performance((FIX / "kde_6213xf_108_performance.txt").read_text())
    out += [(f"KDE6213XF-108 {t['prop_name']} {t['voltage_v']:g} V", t) for t in kde]
    _, _, tm = parse_component_page((FIX / "tmotor_u8ii_pro_tables.html").read_text(), "motor", "T-Motor", "U8II Pro KV100")
    out += [(f"T-Motor U8II Pro {t['prop_diameter_in']:g}x{t['prop_pitch_in']:g} {t['voltage_v']:g} V", t) for t in tm]
    return out


def test_fallback_model_against_real_published_tables():
    """PHY-002: the momentum-theory fallback with the policy figure-of-merit table and electrical efficiency, against every
    published point at 40 % throttle and above from two manufacturers' tables (18 tables, 2026-10-10)."""
    tables = _real_tables()
    assert len(tables) >= 10
    report = residual_report(tables, Policy())
    assert report["overall"]["n"] > 60
    assert abs(report["overall"]["median"]) < 0.15, report["overall"]
    assert report["overall"]["median_abs"] < 0.25, report["overall"]
    pts = fallback_residuals(tables[0][1], Policy())
    assert all(p.predicted_w > 0 and p.published_w > 0 for p in pts)
    assert summarise([])["n"] == 0
