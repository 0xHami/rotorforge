"""PHY-004: the engine against eCalc's xcopterCalc, an independently calibrated calculator, on identical inputs.

The mechanics (how a saved calculator result becomes the engine's inputs, which path the build takes, the residual arithmetic, the
diagnosis, what is reported absent, how the acceptance judges) are proven on small results written inside this file (synthetic,
test-only). The agreement itself is measured on the real results saved from the logged-in calculator on 2026-11-07
(`tests/fixtures/ecalc/*.json`) and pinned to the report `catalog_data/reports/validation_ecalc_2026-11-07.json`. The two density
fixes the cross-check exposed in the table and calibrated paths are proven here too: the T-Motor table it uses as the referee was
read with the density counted twice."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from rotorforge_engine import Policy
from rotorforge_engine.assembly import build_rotor_unit
from rotorforge_engine.calculator_check import (
    CALCULATOR_FIELDS,
    COMPARED,
    RESULT_FORMAT,
    SIZE_CLASSES,
    PublishedMotor,
    PublishedPropeller,
    acceptance,
    build_parts,
    calculator_residuals,
    calculator_values,
    case_from_result,
    chemistry_of,
    engine_prediction,
    power_coefficient,
    size_class,
    table_rpm_at,
    thrust_coefficient,
)
from rotorforge_engine.catalog.ingest.calc_check_data import published_motors, uiuc_propeller
from rotorforge_engine.catalog.ingest.uiuc_dat import static_coefficients
from rotorforge_engine.physics import Aircraft, MotorModel, PackModel, PropModel, RotorUnit, air_density, calibrate_from_table, fallback_fm, full_throttle
from rotorforge_engine.physics.rotor import TABLE_RHO
from rotorforge_engine.physics.validation import fallback_residuals
from rotorforge_engine.schema.components import ThrustTable
from rotorforge_engine.schema.provenance import Derivation, FieldProvenance

ROOT = Path(__file__).resolve().parents[1]
ECALC_DIR = Path(__file__).parent / "fixtures" / "ecalc"
REPORT = ROOT / "catalog_data" / "reports" / "validation_ecalc_2026-11-07.json"
KDE_SHEET = ROOT / "catalog_data" / "candidates" / "kde_6213xf_108_KDE6213-108kV.json"
TMOTOR_PAGE = ECALC_DIR / "published" / "tmotor_u8ii_pro_kv100_page.json"
UIUC_STATIC = ROOT / "tests_scrape" / "fixtures" / "m-selig.ae.illinois.edu" / "apcsf_8x3.8_static_2777rd.txt"
UIUC_URL = "https://m-selig.ae.illinois.edu/props/volume-1/data/apcsf_8x3.8_static_2777rd.txt"
G = 9.80665
S08_3S, S08_4S, S08_ALT = ("s08_kde2315xf-965_apcsf-8x3.8_3s-2200", "s08_kde2315xf-965_apcsf-8x3.8_4s-2200", "s08alt_kde2315xf-965_apcsf-8x3.8_3s-2200_1500m")


# ------------------------------------------------------------------ synthetic results in the saved layout (test-only numbers)
def _result(key: str, *, kv=1800.0, io=1.2, io_v=10.0, rm=0.08, d=5.1, p=4.6, blades=3, prop_type="GemFan", cell="LiPo 1600mAh - 80/120C", s=6, par=1,
            cap=1600.0, ir=0.01, v=3.7, disc=0.85, auw=650.0, rotors=4, elev=0.0, temp=25.0, brand="iFlight", mpn="XING X2207-1800KV",
            out: dict[str, str] | None = None) -> tuple[dict, dict]:
    setup = {"key": key, "motor_manufacturer": brand, "motor_type": f"{mpn} ({kv:g})", "motor_brand": brand, "motor_mpn": mpn, "prop_type": prop_type,
             "prop_diameter_in": d, "prop_pitch_in": p, "prop_blades": blades, "battery_cell": cell, "cells_s": s, "cells_p": par, "max_discharge": disc,
             "weight_g": auw, "weight_mode": "incl. Drive", "rotors": rotors, "elevation_m": elev, "temperature_c": temp}
    printed = {"outTotHoverI": "20.0", "outTotHoverPin": "440", "outHoverThrottle": "40", "outBHoverFlightTime": "4.0", "outTotThrustWeight": "4.0",
               "outTotAUW": f"{auw:g}", "outHoverRpm": "15000", "outTotHoverPout": "352", "outMaxRpm": "26000"} | (out or {})
    results = {k: {"label": None, "value": val, "unit": None, "number": None if val in ("-", "") else float(val)} for k, val in printed.items()}
    result = {"format": RESULT_FORMAT, "key": key, "date": "2026-11-07", "setup": setup,
              "inputs": {"motor": {"kv": kv, "io_a": io, "io_at_v": io_v, "rm_ohm": rm, "mass_g": 34.0},
                         "propeller": {"type": prop_type, "diameter_in": d, "pitch_in": p, "blades": blades},
                         "battery": {"cell": cell, "cells_s": s, "cells_p": par, "cell_capacity_mah": cap, "ir_ohm": ir, "v_cell": v, "max_discharge": disc},
                         "accessories": {"current_a": 0.0}, "general": {"rotors": rotors, "elevation_m": elev, "temperature_c": temp, "pressure_hpa": 1013.0}},
              "results": results}
    return setup, result


def _kde_motor() -> PublishedMotor:
    """KDE's real performance sheet, through the same loader the report uses (its source and provenance as the catalogue holds them)."""
    (m,) = published_motors(KDE_SHEET)
    return m


def _tmotor_28in() -> ThrustTable:
    """T-Motor's measured U8II Pro KV100 table for the 28x9.2 at 47 V, from the store page saved 2026-10-10."""
    data = json.loads(TMOTOR_PAGE.read_text())
    rec = next(c for c in data["components"] if c.get("category") == "motor")
    return next(ThrustTable.model_validate(t) for t in rec["thrust_tables"] if t["prop_diameter_in"] == 28.0)


def _interp(xs: list[float], ys: list[float], x: float) -> float:
    for x0, x1, y0, y1 in zip(xs, xs[1:], ys, ys[1:]):
        if x0 <= x <= x1:
            return y0 + (x - x0) / (x1 - x0) * (y1 - y0)
    raise AssertionError(f"{x} outside {xs[0]}..{xs[-1]}")


def test_a_saved_result_becomes_the_engines_inputs_and_a_missing_figure_is_refused():
    setup, result = _result("s1", par=2, temp=10.0)
    result["inputs"]["motor"]["max_power_w"] = 845.0
    c = case_from_result(setup, result)
    assert (c.kv, c.io_a, c.io_at_v, c.rm_ohm, c.prop_diameter_in, c.prop_blades, c.cells_s, c.cells_p, c.cell_capacity_mah) == (1800.0, 1.2, 10.0, 0.08, 5.1, 3, 6, 2, 1600.0)
    assert c.auw_g == 650.0 and c.chemistry == "lipo" and c.size_class == "5-6 in" and c.max_discharge == 0.85 and c.temperature_c == 10.0
    assert c.max_power_w == 845.0 and c.max_current_a is None  # the limit by the unit eCalc showed it in
    del result["inputs"]["motor"]["kv"]
    with pytest.raises(ValueError, match="motor KV"):
        case_from_result(setup, result)
    setup2, result2 = _result("s2")
    result2["results"]["outTotAUW"]["number"] = None  # the page printed '-'
    with pytest.raises(ValueError, match="all-up weight"):
        case_from_result(setup2, result2)


def test_chemistry_from_the_cell_label_and_size_classes_are_bins_not_limits():
    assert chemistry_of("LiPo 1600mAh - 80/120C") == "lipo" and chemistry_of("HV-LiPo 1300mAh - 75/150C") == "lihv"
    assert chemistry_of("Samsung INR18650-20S - 15C/20C") == "liion" and chemistry_of("Molicel INR21700-P42A - 7C/10C") == "liion"
    assert chemistry_of("NiMH 2000mAh") is None and chemistry_of("custom") is None
    assert [size_class(x) for x in (3.0, 4.0, 5.1, 7.0, 10.0, 15.5, 21.5, 30.5, 62.0)] == ["3-4 in", "3-4 in", "5-6 in", "7-9 in", "10-14 in", "15-20 in", "21 in and up", "21 in and up", "21 in and up"]
    assert SIZE_CLASSES[-1][2] == math.inf  # the last bin is open: no cap on propeller size


# ------------------------------------------------------------------ the two density fixes (rotor table path, calibrated coefficients)
def test_a_table_is_read_at_the_required_thrust_and_corrected_for_density_once():
    """ENGINE.md: a matched table is interpolated and density-corrected, sqrt(rho0 / rho) more power for the same thrust. The table
    path read the table at T rho0 / rho and then scaled by sqrt(rho0 / rho) as well, (rho0 / rho)^2 in all, so (rho0 / rho)^1.5 too
    much power: 5.3 % at sea level and 25 C (a build's default air) on a table that follows the momentum law P = k T^1.5, 38 % at
    1500 m, and 4.9 % on T-Motor's U8II Pro table at both s28 hovers of the cross-check. On the law table the result is exact."""
    k = 0.012
    law = ThrustTable(voltage_v=44.4, prop_diameter_in=28.0, prop_pitch_in=9.2, prop_blades=2,
                      points=[{"thrust_g": t, "power_w": k * t**1.5} for t in (500.0, 1000.0, 2000.0, 4000.0, 8000.0)],
                      provenance=FieldProvenance(source_id="test", derivation=Derivation.COMPUTED))  # synthetic, this test only
    ru = RotorUnit(MotorModel(kv=100.0), PropModel(28.0, 9.2, 2), table=law)
    for elev in (0.0, 1500.0):
        rho = air_density(elev, 25.0)
        for t_g in (750.0, 2500.0, 5000.0):
            st = ru.state_for_thrust(t_g / 1000.0 * G, rho, 44.4)
            assert st.mode == "table"
            between = _interp([500.0, 1000.0, 2000.0, 4000.0, 8000.0], [k * t**1.5 for t in (500.0, 1000.0, 2000.0, 4000.0, 8000.0)], t_g)
            assert st.pack_w == pytest.approx(between * math.sqrt(TABLE_RHO / rho), rel=1e-12)  # the table's own power at that thrust, scaled once
    assert ru.state_for_thrust(1.0, air_density(0.0, 25.0), 44.4).notes == ["below first table point, T^1.5 extrapolation"]
    low = ru.state_for_thrust(250.0 / 1000.0 * G, air_density(0.0, 25.0), 44.4)
    assert low.pack_w == pytest.approx(k * 500.0**1.5 * 0.5**1.5 * math.sqrt(TABLE_RHO / air_density(0.0, 25.0)), rel=1e-12)
    # on the law P = k T^1.5 the double count is k (T rho0 / rho)^1.5 sqrt(rho0 / rho) against k T^1.5 sqrt(rho0 / rho): (rho0 / rho)^1.5
    # too much, 5.3 % at 25 C and 38 % at 1500 m (between the points of a sparse table the linear interpolation moves it a little)
    assert (round((TABLE_RHO / air_density(0.0, 25.0)) ** 1.5 - 1.0, 3), round((TABLE_RHO / air_density(1500.0, 25.0)) ** 1.5 - 1.0, 2)) == (0.053, 0.38)
    # T-Motor's real table: at its own density the table's power, at 25 C that power times sqrt(rho0 / rho), nothing more
    tm = _tmotor_28in()
    ru = RotorUnit(MotorModel(kv=100.0), PropModel(28.0, 9.2, 2), table=tm)
    pts = sorted((p.thrust_g, p.power_w) for p in tm.points)
    at = _interp([p[0] for p in pts], [p[1] for p in pts], 2500.0)
    assert ru.state_for_thrust(2.5 * G, TABLE_RHO, 44.4).pack_w == pytest.approx(at, rel=1e-12)
    rho = air_density(0.0, 25.0)
    assert ru.state_for_thrust(2.5 * G, rho, 44.4).pack_w == pytest.approx(at * math.sqrt(TABLE_RHO / rho), rel=1e-12)
    assert ru.state_for_thrust(9.2 * G, rho, 44.4).mode != "table"  # above what the table's top rpm lifts in thinner air

    def read_twice(t_g: float) -> float:
        """The reading this replaced, on T-Motor's table at 25 C: the table at T rho0 / rho, then scaled by sqrt(rho0 / rho) as well."""
        return _interp([p[0] for p in pts], [p[1] for p in pts], t_g * TABLE_RHO / rho) * math.sqrt(TABLE_RHO / rho)

    # at the cross-check's two T-Motor hovers (10 and 12 kg on four rotors, sea level, 25 C) the double count was 4.9 % of the power
    assert [round(read_twice(auw / 4) / ru.state_for_thrust(auw / 4 / 1000.0 * G, rho, 44.4).pack_w - 1.0, 3) for auw in (10000.0, 12000.0)] == [0.049, 0.049]


def test_in_air_denser_than_the_tables_the_table_carries_every_thrust_its_top_rpm_lifts():
    """Below about 15 C at sea level the air is denser than the table's: the top rpm lifts the top thrust times rho / rho0. Every
    thrust up to it is the table's, the part above the top point by the same T^1.5 law the density correction rests on, so at the
    table's maximum the power is the top point's times rho / rho0 (the same rpm moving denser air); nothing beyond it. Read at the
    thrust itself, the table answered no thrust above its top point, and the build took the fallback there while its maximum thrust
    came from the table. Full throttle does not reach the top rpm in that air: the propeller needs more torque at it than full duty
    gives, so the motor slows. The full-throttle figure (`max_thrust_n`) therefore holds the top point at the table's density, never
    scaled up (PHY-012), a lower bound: the slower motor draws more current than at the bench, and lifts more than the top point."""
    k = 0.012
    thrusts = (500.0, 1000.0, 2000.0, 4000.0, 8000.0)
    law = ThrustTable(voltage_v=44.4, prop_diameter_in=28.0, prop_pitch_in=9.2, prop_blades=2,
                      points=[{"thrust_g": t, "power_w": k * t**1.5} for t in thrusts],
                      provenance=FieldProvenance(source_id="test", derivation=Derivation.COMPUTED))  # synthetic, this test only
    ru = RotorUnit(MotorModel(kv=100.0), PropModel(28.0, 9.2, 2), table=law)
    rho = air_density(0.0, -10.0)
    assert rho > TABLE_RHO
    t_top = 8000.0 / 1000.0 * G
    t_ft, src = ru.max_thrust_n(rho, 44.4)
    assert src == "table" and t_ft == pytest.approx(t_top, rel=1e-12)  # full throttle: the top point held at the table's density
    t_max = t_top * rho / TABLE_RHO  # what the top rpm lifts in this air
    for t in (t_top * 1.02, 0.5 * (t_top + t_max), t_max):
        st = ru.state_for_thrust(t, rho, 44.4)
        assert st.mode == "table" and st.notes == ["above the top table point in air denser than the table's, T^1.5 extrapolation to its top rpm"]
        assert st.pack_w == pytest.approx(k * (t / G * 1000.0) ** 1.5 * math.sqrt(TABLE_RHO / rho), rel=1e-12)
        assert st.uncertainty == pytest.approx(ru.table_uncertainty + 0.03)  # as below the first point: outside the measured thrusts
    assert ru.state_for_thrust(t_max, rho, 44.4).pack_w == pytest.approx(k * 8000.0**1.5 * rho / TABLE_RHO, rel=1e-12)
    assert ru.state_for_thrust(t_max * 1.001, rho, 44.4).mode != "table"  # beyond what the top rpm lifts: not the table's
    inside = ru.state_for_thrust(3.0 * G, rho, 44.4)
    assert inside.mode == "table" and inside.pack_w == pytest.approx(_interp(list(thrusts), [k * t**1.5 for t in thrusts], 3000.0) * math.sqrt(TABLE_RHO / rho), rel=1e-12)
    # T-Motor's real table at -10 C: 3 % above its top point is still the table's, not the fallback's
    tm = _tmotor_28in()
    ru = RotorUnit(MotorModel(kv=100.0), PropModel(28.0, 9.2, 2), table=tm)
    top = max(tm.points, key=lambda p: p.thrust_g)
    st = ru.state_for_thrust(top.thrust_g * 1.03 / 1000.0 * G, rho, 44.4)
    assert st.mode == "table" and st.pack_w == pytest.approx(top.power_w * 1.03**1.5 * math.sqrt(TABLE_RHO / rho), rel=1e-12)


def test_coefficients_calibrated_from_a_table_are_taken_at_the_tables_density():
    """A table is a measurement at the reference density: coefficients fitted to it come out the same whatever density the build
    flies at, and the build's density then acts once, through the coefficient model. Fitted at the build's density, they made a
    calibrated rotor need the sea-level power at any altitude."""
    kde = _kde_motor()
    pol = Policy()
    setup, result = _result("cal", kv=108.0, rm=0.202, io=0.6, d=24.5, p=8.1, blades=2, s=8, cap=16000.0, ir=0.0008, auw=9000.0, brand="KDE Direct",
                            mpn="KDE6213XF-108", prop_type="KDE Direct KDE-CF")
    c = case_from_result(setup, result)
    cat, m, p = build_parts(c, kde)
    same_d = next(t for t in kde.tables if abs(t.prop_diameter_in - 24.5) < 0.15 and t.prop_blades == 2)
    ct0, cp0, _ = calibrate_from_table(same_d, TABLE_RHO, c.rm_ohm, c.io_a, c.kv, pol.electrical_efficiency_fallback)
    units = []
    for elev in (0.0, 2500.0):
        rho = air_density(elev, 25.0)
        ru, _unc, notes = build_rotor_unit(cat, m, p, 29.6, pol, rho)
        assert ru.table is None and ru.prop.source == "calibrated" and any("calibrated" in n for n in notes)
        assert (ru.prop.ct0, ru.prop.cp0) == (ct0, cp0)
        units.append((ru, rho))
    (lo, rho_lo), (hi, rho_hi) = units
    t = 9000.0 / 4 / 1000.0 * G
    shaft_lo, shaft_hi = lo.state_for_thrust(t, rho_lo, 29.6).shaft_w, hi.state_for_thrust(t, rho_hi, 29.6).shaft_w
    assert shaft_hi / shaft_lo == pytest.approx(math.sqrt(rho_lo / rho_hi), rel=1e-9)  # thinner air: sqrt(rho0 / rho) more shaft power


def test_the_fallback_is_validated_against_a_table_at_the_pack_where_the_table_path_uses_it():
    """PHY-002 compares the fallback with a published table at the point the table path takes the table's power: the pack (the ESC
    input, where a maker measures supply V x I, the bench's ESC included), against the fallback's pack power exactly as a build takes
    it. The fallback efficiency is motor and ESC together (its policy meaning), so the fallback adds no ESC loss of its own (PHY-012):
    its pack power is the momentum-theory shaft power over that efficiency alone. On PHY-002's 18 saved tables (102 points; the U8II
    Pro page read as one table per throttle sweep) the median at the pack is +6.3 % (median absolute 6.4 %, p10 -0.3 %, p90 +13.2 %)."""
    from rotorforge_engine.catalog.ingest.html_tables import parse_component_page
    from rotorforge_engine.catalog.ingest.kde_pdf import parse_kde_performance
    from rotorforge_engine.physics.validation import residual_report

    pol = Policy()
    tm = _tmotor_28in()
    res = fallback_residuals(tm, pol)
    fm = fallback_fm(pol, 28.0, 9.2)  # the lookup fallback_residuals and a build use (PHY-011)
    ru = RotorUnit(MotorModel(kv=1000.0, electrical_efficiency_fallback=pol.electrical_efficiency_fallback), PropModel(28.0, 9.2, 2, fm_fallback=fm.value),
                   fallback_uncertainty=pol.fallback_uncertainty)
    assert res and all(r.throttle_pct is not None and r.throttle_pct >= 40.0 for r in res)
    for r in res:
        st = ru.state_for_thrust(r.thrust_g / 1000.0 * G, TABLE_RHO, tm.voltage_v)
        assert r.predicted_w == pytest.approx(st.pack_w, rel=1e-12)
        assert st.shaft_w is not None and st.pack_w == pytest.approx(st.shaft_w / pol.electrical_efficiency_fallback, rel=1e-12)  # no ESC loss on top
    assert not hasattr(MotorModel(kv=1000.0), "esc_efficiency")  # the ESC is a series resistance (MotorModel.esc_r_ohm); no efficiency constant
    # PHY-002's own tables (tests/test_physics_validation.py): KDE's 6213XF-108 sheet and T-Motor's U8II Pro page, saved 2026-10-10
    ingest = Path(__file__).parent / "fixtures" / "ingest"
    kde, _ = parse_kde_performance((ingest / "kde_6213xf_108_performance.txt").read_text())
    _, _, tmt = parse_component_page((ingest / "tmotor_u8ii_pro_tables.html").read_text(), "motor", "T-Motor", "U8II Pro KV100")
    tables = [(f"KDE {i}", t) for i, t in enumerate(kde)] + [(f"T-Motor {i}", t) for i, t in enumerate(tmt)]
    assert len(tables) == 18
    assert residual_report(tables, pol)["overall"] == {"n": 102, "median": 0.063, "median_abs": 0.064, "p10": -0.003, "p90": 0.132}


# ------------------------------------------------------------------ the harness on synthetic results
def test_the_harness_runs_the_builds_own_rotor_unit_on_the_calculators_motor_record():
    """No copy of the build: `engine_prediction` builds the calculator's motor and propeller as records (`build_parts`, with eCalc's
    limit and the published table's source) and calls `assembly.build_rotor_unit`; the same hover pack power and maximum thrust on the
    fallback, on a published table (KDE's real sheet) and on calibrated coefficients. The fallback's figure of merit is the build's
    (`fallback_fm` at the propeller's diameter and pitch) and the path's detail says how it was found."""
    pol = Policy()
    rho = air_density(0.0, 25.0)
    kde = _kde_motor()
    setup, result = _result("lim")
    result["inputs"]["motor"].update({"max_power_w": 845.0})
    _cat, m, p = build_parts(case_from_result(setup, result))
    assert (m.kv, m.rm_ohm, m.io_a, m.io_at_v, m.max_power_w, m.max_current_a, m.mass_g) == (1800.0, 0.08, 1.2, 10.0, 845.0, None, 34.0)
    assert m.id.startswith("RF-MOT-") and p.id.startswith("RF-PRP-") and not m.thrust_tables and (p.ct0, p.cp0) == (None, None)
    cases = (
        _result("fb", kv=1800.0, rm=0.08, io=1.2, d=5.1, p=4.6, blades=3, s=6),  # no published data: fallback
        _result("tab", kv=108.0, rm=0.202, io=0.6, d=24.5, p=8.1, blades=2, s=12, cap=16000.0, ir=0.0008, auw=12000.0, brand="KDE Direct", mpn="KDE6213XF-108",
                prop_type="KDE Direct KDE-CF"),  # 44.4 V within 6 % of the 42.0 V sheet: table
        _result("cal", kv=108.0, rm=0.202, io=0.6, d=24.5, p=8.1, blades=2, s=8, cap=16000.0, ir=0.0008, auw=9000.0, brand="KDE Direct", mpn="KDE6213XF-108",
                prop_type="KDE Direct KDE-CF"),  # 29.6 V matches no sheet voltage: coefficients calibrated from the same-diameter table
    )
    seen = []
    for setup, result in cases:
        c = case_from_result(setup, result)
        motor = kde if kde.matches(c) else None
        e = engine_prediction(c, pol, motor)
        seen.append((e["path"], e["path_basis"]))
        cat, m, p = build_parts(c, motor)
        ru, unc, _notes = build_rotor_unit(cat, m, p, e["v_pack_v"], pol, rho)
        st = ru.state_for_thrust(c.auw_g / 1000.0 * G / c.rotors, rho, e["v_pack_v"])
        assert e["hover_power_w"] == pytest.approx(st.pack_w * c.rotors, abs=1e-3)  # the harness rounds to the milliwatt
        assert e["hover_uncertainty"] == st.uncertainty
        pack = PackModel(c.chemistry, c.cells_s, c.cell_capacity_mah * c.cells_p, pol.ocv_per_cell[c.chemistry], ir_mohm_per_cell=c.cell_ir_ohm * 1000.0 / c.cells_p,
                         v_nom_per_cell=c.cell_v_nom)  # PHY-012: the build's one full-throttle point, at the same loaded pack (25 C: no cold factor)
        ft = full_throttle(Aircraft(c.rotors, ru, pack, c.auw_g), rho, e["v_pack_v"])
        t_max, src = ft.thrust_per_rotor_n, ft.source
        if src == "none":
            assert e["max_thrust_g"] is None and any("no maximum thrust" in n for n in e["notes"])
        else:
            assert e["max_thrust_g"] == pytest.approx(t_max * c.rotors / G * 1000.0, abs=0.01) and e["max_thrust_source"] == src
        if e["path"] == "table":
            assert unc["thrust"] == e["hover_uncertainty"] == 0.08  # the build's figure for a manufacturer's parsed sheet, its source in the build's catalogue
        if e["path"] == "fallback":  # the build's figure of merit, by diameter and pitch ratio (PHY-011), named with how it was found
            fm = fallback_fm(pol, c.prop_diameter_in, c.prop_pitch_in)
            assert ru.prop.fm_fallback == fm.value and fm.pitch_factor is not None and fm.pitch_factor != 1.0
            assert e["path_detail"] == f"momentum theory with figure of merit {fm.value:.3f} ({fm.note}); rpm from a typical ct0"
    assert seen == [("fallback", "policy"), ("table", "published_table"), ("model", "calibrated_from_table")]


def test_residuals_are_engine_minus_calculator_and_a_missing_figure_is_absent_not_a_pass():
    pol = Policy()
    s1, r1 = _result("a")
    s2, r2 = _result("b", d=7.0, p=4.0, blades=3, kv=1300.0, out={"outHoverThrottle": "-"})  # the page printed no throttle
    s3, r3 = _result("c", cell="NiMH 2000mAh")  # a chemistry the engine does not model
    s4, _r4 = _result("d")  # no result saved
    _s5, r5 = _result("e")  # a result whose setup is missing
    rep = calculator_residuals([s1, s2, s3, s4], [r1, r2, r3, r5], pol)
    assert rep["setups"] == 3 and {u["setup"] for u in rep["unmatched"]} == {"d", "e"}
    a = next(r for r in rep["rows"] if r["setup"] == "a")
    e, c = a["engine"]["prediction"], a["calculator"]
    assert a["engine"]["residuals"]["hover_current"] == pytest.approx((e["hover_current_a"] - 20.0) / 20.0, abs=1e-5)
    assert a["engine"]["residuals"]["hover_power"] == pytest.approx((e["hover_power_w"] - 440.0) / 440.0, abs=1e-5)
    assert c["max_thrust_g"] == 2600.0 and "outTotThrustWeight" in c["max_thrust_derivation"]  # 4.0 x 650 g, both printed
    assert c["max_thrust_print_rel"] == pytest.approx(0.05 / 4.0)  # the ratio printed to one decimal: half a step over the ratio
    assert a["engine"]["path"] == "fallback" and a["fallback"] is a["engine"]
    assert "max_thrust" in a["engine"]["absent"] and "fallback" in a["engine"]["absent"]["max_thrust"]  # the fallback has no maximum thrust
    b = next(r for r in rep["rows"] if r["setup"] == "b")
    assert b["engine"]["absent"]["hover_throttle"] == "the calculator printed none" and "hover_throttle" not in b["engine"]["residuals"]
    cc = next(r for r in rep["rows"] if r["setup"] == "c")
    assert "hover_current" in cc["engine"]["absent"] and any("names no chemistry" in n for n in cc["engine"]["prediction"]["notes"])
    s6, r6 = _result("f", ir=None, v=None)  # the page showed no cell resistance and no cell voltage
    e6 = engine_prediction(case_from_result(s6, r6), pol)
    assert any("no cell resistance" in n for n in e6["notes"]) and any("no cell voltage" in n and "3.7" in n for n in e6["notes"]) and e6["v_pack_v"] == 22.2
    assert rep["engine"]["overall"]["hover_current"]["n"] == 2 and rep["engine"]["by_size_class"]["5-6 in"]["setups"] == 2
    acc = calculator_residuals([s1, s2], [r1, r2], pol, accuracy=0.15)["engine"]["overall"]["hover_current"]
    assert acc["within_accuracy"] == sum(abs(r["engine"]["residuals"]["hover_current"]) <= 0.15 for r in rep["rows"] if r["setup"] in ("a", "b"))
    assert "within_accuracy" not in rep["engine"]["overall"]["hover_current"]  # counted only against a stated figure
    assert rep["engine"]["by_size_class"]["7-9 in"]["setups"] == 1 and "fallback" in rep["engine"]["by_path"]
    worst = rep["worst"]["hover_current"]
    assert [abs(w["residual"]) for w in worst] == sorted((abs(w["residual"]) for w in worst), reverse=True)
    assert set(COMPARED) == {"hover_current", "hover_power", "hover_throttle", "flight_time", "max_thrust"}
    assert calculator_values({"results": {}})["max_thrust_g"] is None


def test_the_diagnosis_splits_the_power_residual_into_the_propeller_and_the_drive():
    """Hover power = shaft power / drive efficiency on both sides, so (1 + power residual) = (1 + shaft residual) / (1 + efficiency
    residual); the coefficients are T / (rho n^2 D^4) and P / (rho n^3 D^5) from each side's own rpm. A side that gives no figure
    gives no residual."""
    pol = Policy()
    setup, result = _result("a")
    rep = calculator_residuals([setup], [result], pol)
    row = rep["rows"][0]
    dg, res = row["engine"]["diagnosis"], row["engine"]["residuals"]
    rho = air_density(0.0, 25.0)
    t = 650.0 / 1000.0 * G / 4
    assert dg["rho_kg_m3"] == round(rho, 5)
    assert dg["calculator"]["hover_ct"] == round(t / (rho * (15000 / 60) ** 2 * (5.1 * 0.0254) ** 4), 5) == round(thrust_coefficient(t, 15000.0, 5.1, rho), 5)
    assert dg["calculator"]["hover_cp"] == round(power_coefficient(352.0 / 4, 15000.0, 5.1, rho), 5)
    assert dg["calculator"]["drive_efficiency"] == round(352.0 / 440.0, 5)
    assert dg["calculator"]["max_ct"] == round(thrust_coefficient(4.0 * 650.0 / 1000.0 * G / 4, 26000.0, 5.1, rho), 5) and dg["calculator"]["max_ct_print_rel"] == pytest.approx(0.0125)
    assert 1 + res["hover_power"] == pytest.approx((1 + dg["residuals"]["shaft_power"]) / (1 + dg["residuals"]["drive_efficiency"]), abs=1e-4)
    assert dg["engine"]["max_rpm_source"] == "fallback" and "max_rpm" not in dg["residuals"]  # a no-load estimate is not a loaded full-throttle rpm
    assert power_coefficient(100.0, 6000.0, 8.0, 1.2) == pytest.approx(100.0 / (1.2 * 100.0**3 * 0.2032**5))
    gone = calculator_residuals(*map(list, zip(_result("g", out={"outTotHoverPout": "-", "outMaxRpm": ""}))), pol)["rows"][0]["engine"]["diagnosis"]
    assert gone["calculator"]["hover_shaft_w"] is None and gone["calculator"]["max_ct"] is None and "shaft_power" not in gone["residuals"]


def test_published_data_matches_field_against_field_and_says_what_it_could_not_check():
    pol = Policy()
    sf_setup, sf_result = _result("sf", kv=920.0, rm=0.098, io=0.75, d=8.0, p=3.8, blades=2, prop_type="APC SlowFly SF", s=3, cap=2200.0, ir=0.005, auw=800.0,
                                  brand="T-Motor", mpn="Antigravity MN2214-920")
    s = static_coefficients(UIUC_STATIC.read_text())
    uiuc = PublishedPropeller("APC SlowFly SF", "APC", "Slow Flyer", 8.0, 3.8, None, s["ct0"], s["cp0"], f"{UIUC_URL} (parsed_dat, 2026-11-07)")
    c = case_from_result(sf_setup, sf_result)
    assert uiuc.matches(c)
    assert not PublishedPropeller("APC SlowFly SF", "APC", "Slow Flyer", 8.0, 3.8, 3, s["ct0"], s["cp0"], "x").matches(c)  # a stated blade count must agree
    assert not PublishedPropeller("APC Electric E", "APC", "Thin Electric", 8.0, 3.8, None, s["ct0"], s["cp0"], "x").matches(c)  # another product line
    assert not PublishedPropeller("APC SlowFly SF", "APC", "Slow Flyer", 8.0, 4.7, None, s["ct0"], s["cp0"], "x").matches(c)  # another pitch
    rep = calculator_residuals([sf_setup], [sf_result], pol, propellers=[uiuc])
    row = rep["rows"][0]
    assert row["engine"]["path"] == "model" and row["engine"]["prediction"]["path_basis"] == "published_coefficients" and "parsed_dat" in row["engine"]["prediction"]["path_source"]
    assert any("states no blade count" in n for n in row["engine"]["prediction"]["notes"])
    assert row["engine"]["prediction"]["max_thrust_g"] is not None and "max_thrust" in row["engine"]["residuals"]  # coefficients give a maximum thrust
    assert row["engine"]["diagnosis"]["engine"]["hover_ct"] == pytest.approx(s["ct0"], abs=1e-5)  # the model path holds the published ct0
    assert row["engine"]["diagnosis"]["engine"]["max_rpm_source"] == "model" and "max_rpm" in row["engine"]["diagnosis"]["residuals"]
    assert row["fallback"]["path"] == "fallback" and row["fallback"]["prediction"]["max_thrust_g"] is None  # and the fallback on the same inputs is kept
    kde = _kde_motor()
    kc = case_from_result(*_result("k", kv=108.0, d=24.5, p=8.1, blades=2, brand="KDE Direct", mpn="KDE6213XF-108"))
    assert kde.matches(kc) and not kde.matches(case_from_result(*_result("k2", kv=185.0, brand="KDE Direct", mpn="KDE6213XF-185")))
    assert PublishedMotor("KDE Direct", "KDE6213XF-108", 108.0, kde.tables, "x").matches(kc)
    assert not PublishedMotor("KDE Direct", "KDE6213XF-108", 110.0, kde.tables, "x").matches(kc)  # a stated KV must agree within 1 rpm/V
    assert kde.source_record is not None and kde.source_record.publisher_class.value == "manufacturer" and kde.table_provenance is not None


def test_where_the_makers_table_carries_the_hover_it_is_the_referee():
    """On the table path the published table is the manufacturer's measurement: the row says how far the calculator and the engine's
    fallback each are from it at the same hover (residual = (model - table) / table), for power, current and, where the table prints
    rpm, the table's rpm at the hover thrust (read at T rho0 / rho: the same rpm moves air in proportion to the density)."""
    pol = Policy()
    kde = _kde_motor()
    setup, result = _result("tab", kv=108.0, rm=0.202, io=0.6, d=24.5, p=8.1, blades=2, s=12, cap=16000.0, ir=0.0008, auw=12000.0, brand="KDE Direct",
                            mpn="KDE6213XF-108", prop_type="KDE Direct KDE-CF", out={"outTotHoverPin": "1500", "outTotHoverI": "33.8", "outHoverRpm": "2500"})
    rep = calculator_residuals([setup], [result], pol, motors=[kde])
    row = rep["rows"][0]
    assert rep["against_table"] == [{"setup": "tab", **row["against_table"]}]
    t, fb, against = row["engine"]["prediction"], row["fallback"]["prediction"], row["against_table"]
    assert row["engine"]["path"] == "table" and against["source"] == kde.source
    assert against["hover_power"]["table"] == round(t["hover_power_w"], 3)
    assert against["hover_power"]["calculator"] == pytest.approx((1500.0 - t["hover_power_w"]) / t["hover_power_w"], abs=1e-5)
    assert against["hover_power"]["fallback"] == pytest.approx((fb["hover_power_w"] - t["hover_power_w"]) / t["hover_power_w"], abs=1e-5)
    assert against["hover_current"]["calculator"] == pytest.approx((33.8 - t["hover_current_a"]) / t["hover_current_a"], abs=1e-5)
    table = next(tb for tb in kde.tables if tb.voltage_v == 42.0 and abs(tb.prop_diameter_in - 24.5) < 0.15)
    rho = air_density(0.0, 25.0)
    if any(p.rpm for p in table.points):
        pts = sorted((p.thrust_g, p.rpm) for p in table.points if p.rpm)
        want = _interp([p[0] for p in pts], [p[1] for p in pts], 3000.0 * TABLE_RHO / rho)
        assert against["hover_rpm"]["table"] == pytest.approx(want, abs=1e-3) and against["hover_rpm"]["calculator"] == pytest.approx((2500.0 - want) / want, abs=1e-5)
    else:
        assert "hover_rpm" not in against  # a table without rpm gives no rpm referee
    tm = _tmotor_28in()
    pts = sorted((p.thrust_g, p.rpm) for p in tm.points)
    assert table_rpm_at(tm, 2.5 * G, rho, TABLE_RHO) == pytest.approx(_interp([p[0] for p in pts], [p[1] for p in pts], 2500.0 * TABLE_RHO / rho))
    assert table_rpm_at(tm, 20.0 * G, rho, TABLE_RHO) is None  # beyond the table: no rpm read
    fb_only = calculator_residuals(*map(list, zip(_result("plain"))), pol)["rows"][0]
    assert "against_table" not in fb_only  # only where a published table carried the hover


def test_the_acceptance_can_fail_and_an_empty_check_is_never_a_pass():
    """PHY-004's acceptance takes its tolerances from others (the calculator's stated accuracy, the policy's fallback uncertainty), so
    it can fail on the data: a residual beyond the tolerance makes the statement false; no setup on the path makes it None. On a
    measured propeller the statement is the drive efficiency's; the hover current, power and shaft power are a finding, never a pass
    or a fail of the engine."""
    def row(path: str, basis: str, current: float, power: float, against: dict | None = None, drive: float = -0.02, shaft: float = -0.16) -> dict:
        r = {"setup": f"{path}-{power}-{drive}", "engine": {"path": path, "prediction": {"path_basis": basis}, "residuals": {"hover_current": current, "hover_power": power},
                                                           "diagnosis": {"residuals": {"drive_efficiency": drive, "shaft_power": shaft}}}}
        return r | ({"against_table": against} if against else {})

    ok = row("model", "published_coefficients", -0.12, -0.13)
    hover_off = row("model", "published_coefficients", -0.16, -0.16)  # the propeller data differ beyond the accuracy: a finding only
    off = row("model", "published_coefficients", -0.12, -0.13, drive=-0.151)
    calibrated = row("model", "calibrated_from_table", -0.4, -0.4, drive=-0.4)  # not a published propeller: outside this statement
    assert acceptance([ok, calibrated], 0.15, 0.2)["measured_propeller"]["holds"] is True
    a = acceptance([ok, hover_off], 0.15, 0.2)
    assert a["measured_propeller"]["holds"] is True and "holds" not in a["measured_propeller_hover"]
    assert a["measured_propeller_hover"]["rows"][1] == {"setup": hover_off["setup"], "hover_current": {"residual": -0.16, "within": False},
                                                       "hover_power": {"residual": -0.16, "within": False}, "hover_shaft_power": {"residual": -0.16, "within": False}}
    assert acceptance([ok, off], 0.15, 0.2)["measured_propeller"]["holds"] is False
    assert acceptance([calibrated], 0.15, 0.2)["measured_propeller"]["holds"] is None and acceptance([], 0.15, 0.2)["measured_table"]["holds"] is None
    assert "measured_propeller" not in acceptance([ok], None, 0.2) and "measured_propeller_hover" not in acceptance([ok], None, 0.2)  # no stated accuracy
    near = {q: {"table": 1.0, "calculator": 0.4, "fallback": -0.05} for q in ("hover_power", "hover_current", "hover_rpm")}
    far = near | {"hover_rpm": {"table": 1.0, "calculator": -0.04, "fallback": -0.21}}
    assert acceptance([row("table", "published_table", -0.3, -0.3, near)], 0.15, 0.2)["measured_table"]["holds"] is True
    assert acceptance([row("table", "published_table", -0.3, -0.3, far)], 0.15, 0.2)["measured_table"]["holds"] is False
    found = acceptance([row("table", "published_table", -0.3, -0.3, near)], 0.15, 0.2)["calculator_against_table"]
    assert "holds" not in found and found["rows"][0]["hover_power"] == {"residual": 0.4, "within": False}  # a finding about the calculator, not a criterion


def test_calculator_field_ids_are_the_pages():
    assert CALCULATOR_FIELDS["hover_current_a"] == "outTotHoverI" and CALCULATOR_FIELDS["hover_power_w"] == "outTotHoverPin"
    assert CALCULATOR_FIELDS["hover_throttle_pct"] == "outHoverThrottle" and CALCULATOR_FIELDS["hover_flight_time_min"] == "outBHoverFlightTime"
    assert CALCULATOR_FIELDS["thrust_weight"] == "outTotThrustWeight" and CALCULATOR_FIELDS["all_up_weight_g"] == "outTotAUW"
    assert CALCULATOR_FIELDS["hover_shaft_w"] == "outTotHoverPout" and CALCULATOR_FIELDS["max_rpm"] == "outMaxRpm"


# ------------------------------------------------------------------ the real results saved from the calculator on 2026-11-07
def _saved_run():
    results = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(ECALC_DIR.glob("*.json"))]
    setups = [r["setup"] for r in results]
    motors = published_motors(ECALC_DIR / "published", setups)
    prop = uiuc_propeller(UIUC_STATIC.read_text(), UIUC_URL, "2026-11-07")
    return setups, results, motors, [prop] if prop else []


def test_the_saved_calculator_results_are_dated_sourced_and_span_3_to_30_inches():
    setups, results, _motors, props = _saved_run()
    assert len(results) >= 30
    for r in results:
        assert r["format"] == RESULT_FORMAT and r["date"] == "2026-11-07" and r["read_at"].startswith("2026-11-07")
        assert r["source"]["licence"] == "private_use" and r["source"]["derivation"] == "read_calculator" and r["source"]["url"] == "https://www.ecalc.ch/xcoptercalc.php"
        assert r["inputs"]["motor"]["kv"] > 0 and r["inputs"]["motor"]["rm_ohm"] > 0 and r["inputs"]["battery"]["ir_ohm"] > 0  # eCalc's own constants, read back
        assert r["inputs"]["general"]["weight_g"] == r["setup"]["weight_g"] and r["inputs"]["propeller"]["diameter_in"] == r["setup"]["prop_diameter_in"]
        for f in ("outTotHoverI", "outTotHoverPin", "outHoverThrottle", "outBHoverFlightTime", "outTotThrustWeight", "outTotAUW", "outTotHoverPout", "outMaxRpm"):
            assert r["results"][f]["number"] is not None, (r["key"], f)
        assert not any(name.endswith(".png") for name in r)  # numbers, never screenshots
    sizes = sorted(s["prop_diameter_in"] for s in setups)
    assert sizes[0] <= 3.0 and sizes[-1] >= 30.0 and {size_class(x) for x in sizes} == {c[0] for c in SIZE_CLASSES}
    # the class setups at the propeller sizes of mission profiles 02 (5 in) and 03 (7 in): the profiles fix the size only
    assert sum("profiles/02-5-inch-trainer-cheapest.json" in s["purpose"] for s in setups) >= 2 and sum("profiles/03-7-inch-long-range-10-km.json" in s["purpose"] for s in setups) >= 2
    assert props and props[0].calculator_type == "APC SlowFly SF" and props[0].blades is None


def test_the_saved_numbers_give_the_diagnosis_by_hand():
    """The diagnosis on the KDE2315XF-965 with the APC SF 8x3.8 on 3S, recomputed here from the numbers eCalc printed (all-up weight,
    hover and full-throttle rpm, thrust-to-weight, P(in) and P(out) at hover) and UIUC's coefficients: eCalc's hover thrust
    coefficient 0.099 and full-throttle one 0.078 against UIUC's 0.103, its hover power coefficient 0.050 against UIUC's 0.044."""
    setups, results, motors, props = _saved_run()
    r = next(x for x in results if x["key"] == "s08_kde2315xf-965_apcsf-8x3.8_3s-2200")
    n = {k: r["results"][k]["number"] for k in ("outTotAUW", "outHoverRpm", "outMaxRpm", "outTotThrustWeight", "outTotHoverPout", "outTotHoverPin")}
    rho, d4, d5 = air_density(0.0, 25.0), (8.0 * 0.0254) ** 4, (8.0 * 0.0254) ** 5
    ct_hover = n["outTotAUW"] / 1000.0 * G / 4 / (rho * (n["outHoverRpm"] / 60.0) ** 2 * d4)
    ct_max = n["outTotThrustWeight"] * n["outTotAUW"] / 1000.0 * G / 4 / (rho * (n["outMaxRpm"] / 60.0) ** 2 * d4)
    cp_hover = n["outTotHoverPout"] / 4 / (rho * (n["outHoverRpm"] / 60.0) ** 3 * d5)
    rep = calculator_residuals([r["setup"]], [r], Policy(), motors, props)
    dg = rep["rows"][0]["engine"]["diagnosis"]
    assert (dg["calculator"]["hover_ct"], dg["calculator"]["max_ct"], dg["calculator"]["hover_cp"]) == (round(ct_hover, 5), round(ct_max, 5), round(cp_hover, 5))
    assert (round(ct_hover, 3), round(ct_max, 3), round(cp_hover, 3)) == (0.099, 0.078, 0.050)
    assert (round(props[0].ct0, 3), round(props[0].cp0, 3)) == (0.103, 0.044)
    assert dg["calculator"]["drive_efficiency"] == round(n["outTotHoverPout"] / n["outTotHoverPin"], 5)
    e = rep["rows"][0]["engine"]["prediction"]
    assert dg["engine"]["max_rpm"] == e["max_rpm"] and dg["residuals"]["max_rpm"] == round((e["max_rpm"] - n["outMaxRpm"]) / n["outMaxRpm"], 5)


def test_the_engine_against_the_calculator_recomputes_to_the_report_and_its_drive_lies_within_the_calculators_accuracy():
    """PHY-004: every saved setup through the engine with eCalc's inputs. The statistics, the diagnosis, the referee rows, the worst
    cases and the acceptance recompute to the report's numbers (a change in the physics shows here and is approved by regenerating
    the report). The acceptance is recomputed here from the residuals, and both statements hold. Against T-Motor's measured table the
    engine's fallback lies within the policy's fallback uncertainty, and eCalc's hover power does not lie within its own accuracy of
    that table. On UIUC's measured propeller the two sides read the propeller from different measurements, so what eCalc's figures
    test there is the drive (motor, ESC as a series resistance, pack): its efficiency is within 2.1, 1.0 and 1.6 % of eCalc's on 3S, 4S
    and at 1500 m, inside eCalc's stated 15 %. The hover current at the loaded pack (-13.7, -14.7, -14.1 %, PHY-017: inside that accuracy on
    all three), power (-15.0, -15.9, -15.4 %) and shaft power
    (-16.8, -16.7, -16.7 %) are the finding that the propeller data differ: the engine's hover shaft power on UIUC's coefficients is
    16.7 % below eCalc's on every one of the three, beyond that accuracy on all three for the shaft power. The unsourced 0.97 ESC
    efficiency (PHY-012) had held the hover inside on 4S and at 1500 m by putting 3 % of loss into the drive (its residual -3.4 to
    -4.5 %). At full throttle (PHY-012) the engine's loaded pack voltage is within 1.2 % of eCalc's battery voltage on all five setups
    that give a maximum thrust, and on T-Motor's table the maximum thrust lies within the printing step of eCalc's thrust-to-weight
    ratio."""
    setups, results, motors, props = _saved_run()
    saved = json.loads(REPORT.read_text(encoding="utf-8"))
    acc = saved["calculator"]["stated_accuracy"]
    assert acc == 0.15 and "xcoptercalc_accuracy_2026-11-07_excerpt.html" in saved["calculator"]["stated_accuracy_source"]  # eCalc's own figure, committed
    rep = calculator_residuals(setups, results, Policy(), motors, props, accuracy=acc, accuracy_source=saved["calculator"]["stated_accuracy_source"])
    assert rep["setups"] == saved["setups"] == len(results) and rep["unmatched"] == [] == saved["unmatched"]
    for k in ("engine", "fallback", "diagnosis", "against_table", "acceptance", "worst", "worst_fallback", "policy"):
        assert rep[k] == saved[k], k
    saved_rows = {r["setup"]: r for r in saved["rows"]}
    assert set(saved_rows) == {r["setup"] for r in rep["rows"]}
    for r in rep["rows"]:  # every setup, not only the statistics: the altitude repeats and the setups at the profiles' propeller sizes
        s = saved_rows[r["setup"]]
        assert (r["calculator"], r["engine"]["prediction"], r["engine"]["residuals"], r["engine"]["absent"]) == \
            (s["calculator"], s["engine"]["prediction"], s["engine"]["residuals"], s["engine"]["absent"]), r["setup"]
        if r["fallback"] is r["engine"]:
            assert s["fallback"] == {"path": "fallback", "same_as": "engine"}, r["setup"]
        else:
            assert (r["fallback"]["prediction"], r["fallback"]["residuals"]) == (s["fallback"]["prediction"], s["fallback"]["residuals"]), r["setup"]
        if "against_table" in r:  # the referee rows' fallback is the policy figure of merit with the DC model on eCalc's Rm and Io, not PHY-002's fallback efficiency
            notes = r["fallback"]["prediction"]["notes"]
            assert any("momentum theory with figure of merit" in n for n in notes) and not any("fallback electrical efficiency" in n for n in notes), r["setup"]
    assert saved["against_table"] and all(a["source"].startswith("https://store.tmotor.com/") for a in saved["against_table"])
    paths = {r["setup"]: r["engine"]["path"] for r in rep["rows"]}
    assert {k for k, p in paths.items() if p == "table"} == {k for k in paths if "u8iipro" in k}  # T-Motor's own table, under eCalc's spelling
    assert {k for k, p in paths.items() if p == "model"} == {k for k in paths if "apcsf" in k}  # UIUC's coefficients
    fu = Policy().fallback_uncertainty
    a = rep["acceptance"]
    assert (a["measured_propeller"]["tolerance"], a["measured_table"]["tolerance"]) == (acc, fu)
    assert sorted(x["setup"] for x in a["measured_propeller"]["rows"]) == sorted(k for k in paths if "apcsf" in k)
    assert sorted(x["setup"] for x in a["measured_table"]["rows"]) == sorted(k for k in paths if "u8iipro" in k)
    hover = {S08_3S: (-0.1369, -0.14966), S08_4S: (-0.14711, -0.15892), S08_ALT: (-0.14054, -0.15377)}  # hover current, hover power
    drive = {S08_3S: (-0.16757, -0.02107), S08_4S: (-0.16741, -0.01008), S08_ALT: (-0.16712, -0.01577)}  # shaft power, drive efficiency
    for r in rep["rows"]:
        if r["engine"]["path"] == "model":
            res, dg = r["engine"]["residuals"], r["engine"]["diagnosis"]["residuals"]
            assert (res["hover_current"], res["hover_power"]) == hover[r["setup"]] and (dg["shaft_power"], dg["drive_efficiency"]) == drive[r["setup"]]
            assert abs(res["hover_current"]) <= acc and (abs(res["hover_power"]) <= acc) == (r["setup"] == S08_3S), r["setup"]
            assert abs(dg["shaft_power"]) > acc > abs(dg["drive_efficiency"])  # the propeller, not the drive
        if "against_table" in r:
            assert all(abs(r["against_table"][q]["fallback"]) <= fu for q in ("hover_power", "hover_current", "hover_rpm")), r["setup"]
            assert all(r["against_table"][q]["calculator"] > acc for q in ("hover_power", "hover_current")), r["setup"]
            assert 0.0 < r["engine"]["residuals"]["max_thrust"] <= r["calculator"]["max_thrust_print_rel"], r["setup"]
        if "max_thrust" in r["engine"]["residuals"]:
            assert abs(r["engine"]["residuals"]["max_voltage"]) <= acc and "max_current" in r["engine"]["residuals"], r["setup"]
    assert sum("max_thrust" in r["engine"]["residuals"] for r in rep["rows"]) == 5 == rep["engine"]["overall"]["max_voltage"]["within_accuracy"]
    assert rep["engine"]["overall"]["max_voltage"]["max_abs"] == 0.0118
    assert a["measured_propeller"]["holds"] is True and a["measured_table"]["holds"] is True
    assert [(r["setup"], r["drive_efficiency"]) for r in a["measured_propeller"]["rows"]] == [
        (k, {"residual": drive[k][1], "within": True}) for k in sorted(drive, key=[x["setup"] for x in a["measured_propeller"]["rows"]].index)]
    found = {r["setup"]: r for r in a["measured_propeller_hover"]["rows"]}
    assert "holds" not in a["measured_propeller_hover"] and set(found) == set(hover)
    for k, (current, power) in hover.items():
        assert (found[k]["hover_current"]["residual"], found[k]["hover_power"]["residual"], found[k]["hover_shaft_power"]["residual"]) == (current, power, drive[k][0])
        assert found[k]["hover_shaft_power"]["within"] is False and found[k]["hover_current"]["within"] is True and found[k]["hover_power"]["within"] is (k == S08_3S)
    assert "bands" not in saved and "bands_fallback" not in saved  # no tolerance read off the data


def test_the_hover_current_is_the_loaded_packs():
    """PHY-017: the hover current is the pack's at its nominal voltage behind the resistance the discharge uses, the loaded root
    I = (V - sqrt(V^2 - 4 R P)) / (2 R): on the saved s08 setups (eCalc's pack resistance read back) 8.890, 8.819 and 9.695 A where
    the nominal voltage gave 8.764, 8.695 and 9.545 A, and P / V with no resistance; the ESC's duty rises by V / (V - R I)."""
    import math

    from rotorforge_engine.physics.battery import PackModel

    setups, results, motors, props = _saved_run()
    rows = {r["setup"]: r for r in calculator_residuals(setups, results, Policy(), motors, props)["rows"]}
    got = {k: rows[k]["engine"]["prediction"]["hover_current_a"] for k in (S08_3S, S08_4S, S08_ALT)}
    assert {k: round(v, 3) for k, v in got.items()} == {S08_3S: 8.89, S08_4S: 8.819, S08_ALT: 9.695}
    pack = PackModel("lipo", 4, 2200, [[0.0, 3.3], [1.0, 4.2]], 30.0)
    p = 200.0
    i = pack.current_at_nominal(p)
    assert math.isclose(i * (pack.v_nom - i * pack.r_pack_ohm), p) and i > p / pack.v_nom
    stiff = PackModel("lipo", 4, 2200, [[0.0, 3.3], [1.0, 4.2]], 0.0)
    assert stiff.current_at_nominal(p) == p / stiff.v_nom
    assert pack.current_at_nominal(pack.v_nom ** 2 / (4 * pack.r_pack_ohm) * 1.01) == math.inf  # past the pack's most power
