"""PHY-012: full throttle at the loaded pack, the ESC as a series resistance, one function for every caller.

`performance.full_throttle` solves every rotor's full-throttle point against the pack's terminal voltage (the policy voltage less all
rotors' current through the pack resistance the discharge uses, cold-pack factor included), each motor behind its ESC's series
resistance. A table or published figure, measured on the build's own propeller, is taken from where it was measured (its voltage, the
bench's air density, ISA sea level as the atmosphere model computes it) to the loaded voltage and the build's air down, never up:
above the loaded voltage thrust and current scale by (V/V_ref)^2 and its rpm by V/V_ref, below it the figure is held at its own
voltage; into thinner air thrust and current scale by rho/rho0 at the figure's rpm, in denser air the figure is held at the bench's
density. Only where the figure is used as measured, at its own voltage and the bench's density, is it one operating point (thrust,
current, voltage, rpm). Anywhere else it is part throttle at the build's point: its thrust, current and rpm are lower bounds, and the
rpm is the coefficient model's own full-throttle rpm on the same supply where the model turns at least the figure's, else an upper
estimate. Every estimate has its own rpm source, which the notes and the tip-Mach proof name. Thrust-to-weight, maximum payload,
climb, ceiling, cruise authority, tip Mach, the search screen and ranking, the build's result and the eCalc cross-check read that one
figure.

Real inputs: the eCalc xcopterCalc calculations saved on 2026-11-07 (`tests/fixtures/ecalc/*.json`: eCalc's motor, cell and controller
constants with its printed results), UIUC's static file for the APC SF 8x3.8, T-Motor's U8II Pro KV100 tables (its store page, saved
2026-10-10), KDE's KDE6213XF-108 tables (`catalog_data/sourced`) and eCalc's controller classes (`tests/fixtures/ecalc/controllers/`).
Engine-level checks run on the synthetic catalogue (`tests/fixtures/synthetic_catalogue.py`, test-only numbers, whose tables are the
coefficient model's own points at 1.225 kg/m3, with each motor's Rm rounded to 0.1 mOhm in its record); test-only propeller records
and coefficient variants are built inside the tests that use them. The figures of the engine before PHY-012 are pinned from a run of
that engine (branch wf/ecalc-check, commit a80b87b: `RotorUnit.max_thrust_n(rho, v)` and `RotorUnit.max_rpm(rho, v)`, its bench's
density 1.225 kg/m3) and from the eCalc report it committed.
"""
from __future__ import annotations

import dataclasses
import json
import math
import re
from pathlib import Path

import pytest
from synthetic_catalogue import SRC, synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.assembly import Selection, assemble, build_rotor_unit, esc_resistance
from rotorforge_engine.calculator_check import PublishedMotor, build_parts, case_from_result, engine_prediction, esc_of
from rotorforge_engine.catalog.ingest.calc_check_data import published_motors, uiuc_propeller
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.compat import proofs as compat_proofs
from rotorforge_engine.electrical import esc_check
from rotorforge_engine.margins import apply as apply_margins
from rotorforge_engine.margins import derive as derive_margins
from rotorforge_engine.optimise.search import Candidate, _esc_need_a, enumerate_candidates, rank, screen_thrust_n
from rotorforge_engine.outputs.explain import explain_build
from rotorforge_engine.outputs.guide import guide_markdown, tools_for
from rotorforge_engine.outputs.wiring import LIVE_FIGURES, live_build, wiring
from rotorforge_engine.outputs.workshop import inputs_from_builds, rule_crimping, rule_per_technician, rule_propulsion_test
from rotorforge_engine.physics import (
    Aircraft,
    MotorModel,
    PackModel,
    PropModel,
    RotorUnit,
    air_density,
    esc_class_resistance,
    full_throttle,
    hover_state,
    match_table,
    max_climb_rate_ms,
    max_payload_g,
    pack_supply,
    published_maximum,
    rating_current,
    service_ceiling_m,
    speed_of_sound_ms,
    stand_thrust,
    terminal_voltage,
    thrust_to_weight,
    twr_voltage,
)
from rotorforge_engine.physics.atmosphere import RHO_SEA_LEVEL, altitude_for_density
from rotorforge_engine.physics.rotor import TABLE_RHO, point_current_a
from rotorforge_engine.schema import Build, Category, ProofState, Refusal
from rotorforge_engine.schema.components import ESC, Motor, Propeller, ThrustPoint, ThrustTable
from rotorforge_engine.schema.provenance import Derivation, FieldProvenance

ROOT = Path(__file__).resolve().parents[1]
ECALC_DIR = ROOT / "tests" / "fixtures" / "ecalc"
CONTROLLERS = ECALC_DIR / "controllers" / "ecalc_controller_classes_2026-11-07.json"
TMOTOR_PAGE = ECALC_DIR / "published" / "tmotor_u8ii_pro_kv100_page.json"
UIUC_STATIC = ROOT / "tests_scrape" / "fixtures" / "m-selig.ae.illinois.edu" / "apcsf_8x3.8_static_2777rd.txt"
UIUC_URL = "https://m-selig.ae.illinois.edu/props/volume-1/data/apcsf_8x3.8_static_2777rd.txt"
G = 9.80665
S08_3S, S08_4S, S08_ALT = ("s08_kde2315xf-965_apcsf-8x3.8_3s-2200", "s08_kde2315xf-965_apcsf-8x3.8_4s-2200", "s08alt_kde2315xf-965_apcsf-8x3.8_3s-2200_1500m")
S28 = "s28_u8iipro-100_tmotorcf-28x9.2_12s-16000"


# ------------------------------------------------------------------ helpers on the saved eCalc calculations
def _saved() -> tuple[dict[str, dict], list[PublishedMotor], list]:
    results = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(ECALC_DIR.glob("*.json"))}
    motors = published_motors(ECALC_DIR / "published", [r["setup"] for r in results.values()])
    prop = uiuc_propeller(UIUC_STATIC.read_text(), UIUC_URL, "2026-11-07")
    return results, motors, [prop] if prop else []


def _ecalc_aircraft(key: str, pol: Policy, *, zero_r: bool = False) -> tuple[Aircraft, float, float]:
    """The aircraft the eCalc cross-check builds for a saved setup (`calculator_check.engine_prediction`): the build's rotor unit on the
    calculator's motor, the published table or coefficients it matches, eCalc's controller resistance and eCalc's cell. `zero_r`: no
    pack and no ESC resistance (a stiff supply). Returns (aircraft, rho, nominal pack voltage)."""
    results, motors, props = _saved()
    r = results[key]
    c = case_from_result(r["setup"], r)
    m = [pm for pm in motors if pm.matches(c)]
    p = [pp for pp in props if pp.matches(c)]
    cat, mo, pr = build_parts(c, m[0] if len(m) == 1 else None, p[0] if len(p) == 1 else None)
    rho = air_density(c.elevation_m, c.temperature_c)
    v = c.cells_s * c.cell_v_nom
    esc_r, esc_note = (0.0, "") if zero_r else esc_of(c, pol)
    ru, _unc, _notes = build_rotor_unit(cat, mo, pr, v, pol, rho, esc_r, esc_note)
    ir = 0.0 if zero_r else c.cell_ir_ohm * 1000.0 * (1.0 + pol.ir_temp_coeff_per_c * max(0.0, pol.ir_reference_c - c.temperature_c))
    pack = PackModel(c.chemistry, c.cells_s, c.cell_capacity_mah * c.cells_p, pol.ocv_per_cell[c.chemistry], ir_mohm_per_cell=ir / c.cells_p, v_nom_per_cell=c.cell_v_nom)
    return Aircraft(c.rotors, ru, pack, c.auw_g, avionics_w=c.accessory_current_a * pack.v_nom), rho, v


def _tmotor_tables() -> list[ThrustTable]:
    data = json.loads(TMOTOR_PAGE.read_text(encoding="utf-8"))
    rec = next(c for c in data["components"] if c.get("category") == "motor")
    return [ThrustTable.model_validate(t) for t in rec["thrust_tables"]]


def _stiff(ac: Aircraft) -> Aircraft:
    """The same aircraft on a pack with no resistance."""
    p = ac.pack
    return Aircraft(ac.rotors, ac.rotor, PackModel(p.chemistry, p.cells, p.capacity_mah, p.ocv_curve, 0.0, v_nom_per_cell=p.v_nom_per_cell), ac.empty_mass_g)


def _alone(ac: Aircraft, rotor: RotorUnit, rho: float, v_pol: float):
    """The coefficient model alone on the same aircraft and pack: its own self-consistent full-throttle point."""
    return full_throttle(Aircraft(ac.rotors, RotorUnit(rotor.motor, rotor.prop, esc_note=rotor.esc_note), ac.pack, ac.empty_mass_g,
                                  avionics_w=ac.avionics_w, compute_w=ac.compute_w), rho, v_pol)


def _same_aircraft(ac: Aircraft, rotor: RotorUnit) -> Aircraft:
    """The aircraft with another rotor unit (a test-only variant of its own)."""
    return Aircraft(ac.rotors, rotor, ac.pack, ac.empty_mass_g, avionics_w=ac.avionics_w, compute_w=ac.compute_w)


def _s2306_build(cat, pol: Policy, *, altitude_m: float = 0.0, temperature_c: float = 25.0, only_14v8: bool = False):
    """The synthetic S2306 build on 6S (5.1x4.6x3, the 1300 mAh 6S pack, the 40 A ESC). With its 22.2 V table the table matches the
    pack; `only_14v8` keeps only its 14.8 V table (test-only variant of the synthetic motor record), so no table matches the 22.2 V pack
    and the published maximum, that table's top point, is the measured figure. Returns (assembled, request, density)."""
    m = cat.get("RF-MOT-S2306")
    if only_14v8:
        m = m.model_copy(deep=True)
        m.thrust_tables = [t for t in m.thrust_tables if t.voltage_v == 14.8]
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", altitude_m=altitude_m, temperature_c=temperature_c)
    rho = air_density(req.altitude_m, req.temperature_c)
    sel = Selection(layout="quad", rotors=4, motor=m, prop=cat.get("RF-PRP-S5146"), battery=cat.get("RF-BAT-S6S1300"), esc=cat.get("RF-ESC-S40"),
                    fc=cat.get("RF-FC-SF405"))
    return assemble(cat, sel, req, pol, rho), req, rho


def _tip_proof(asm, req: RequirementSet, pol: Policy, rho: float):
    return next(p for p in compat_proofs(asm, req, pol, rho) if p.interface == "Propeller tip speed")


def _tip_expected(ac, req: RequirementSet, pol: Policy, rho: float, cruise_ms: float = 0.0) -> tuple[float, str]:
    """PHY-029's tip proof written out apart from the proof: the full-throttle point at full charge (`full_throttle` at the pack's
    open-circuit voltage at a full charge, where the tips run fastest) and the cruise airspeed on the advancing tip (the cruise ground
    speed plus the policy share of the wind as headwind; the proof called alone has no cruise speed, so the wind share alone),
    (pi D n / 60 + V) / a. Returns (Mach, the proof's words)."""
    ff = full_throttle(ac, rho, ac.pack.ocv(1.0))
    air = cruise_ms + pol.wind_ms(req.wind.value) * (pol.headwind_fraction_one_way if req.one_way else pol.headwind_fraction_round_trip)
    mach = (math.pi * ac.rotor.prop.diameter_m * (ff.rpm or 0.0) / 60.0 + air) / speed_of_sound_ms(req.temperature_c)
    on_tip = f", plus {air:.0f} m/s cruise airspeed on the advancing tip" if air > 0 else ""
    return mach, f"Mach {mach:.2f} ({ff.rpm_source.replace('_', ' ')} rpm at full charge{on_tip})"


# ------------------------------------------------------------------ 1. a stiff supply reproduces the engine before PHY-012
RHO_25C, RHO_2000M_30C = 1.1839251532625141, 0.9135340503244922  # air_density(0, 25) and air_density(2000, 30) when the figures were taken
# (motor, propeller, cells, rho) -> (newtons per rotor, source then, source now, rpm then) from the engine before PHY-012 at cells x 3.7 V;
# "table" now where it read "published": the matched table's top point is the published maximum, one measurement, one candidate since
# PHY-012. The rpm then was the coefficient model's at the unloaded voltage, whatever gave the thrust; it is the rpm now where the
# measured figure, off its own voltage or the bench's density, is a lower bound and the model turns at least the rpm it proves
# (FLOOR_ABOVE_MODEL names the rows where it does not)
BEFORE_SYNTHETIC = {
    ("RF-MOT-S1404", "RF-PRP-S3025", 4, 1.225): (3.4321553711356647, "model", "model", 36876.134713978594),
    ("RF-MOT-S1404", "RF-PRP-S3025", 4, RHO_25C): (3.3172398869262376, "published", "table", 37191.57921202906),
    ("RF-MOT-S2306", "RF-PRP-S5146", 6, 1.225): (19.611656470129663, "model", "model", 28612.94466002954),
    ("RF-MOT-S2306", "RF-PRP-S5146", 6, RHO_25C): (18.955656496721367, "table", "table", 28811.443117537012),
    # the 6S table's top on 4S, thrust x (14.8/22.2)^2, a part-throttle point, was the figure then; the 14.8 V table's top proves more
    ("RF-MOT-S2306", "RF-PRP-S5146", 4, 1.225): (8.717022222222225, "published", "model", 20458.755851100665),
    ("RF-MOT-S2807", "RF-PRP-S7040", 6, RHO_2000M_30C): (15.357786333625175, "table", "table", 17656.530749376907),
    ("RF-MOT-S8012-100", "RF-PRP-S2892", 12, RHO_25C): (85.3004542352461, "published", "table", 3033.3768076360475),
}
# (motor, propeller, cells, rho) -> the rpm the matched table's top point proves there, where the coefficient model gives the thrust and
# turns slower: the table is measured at the build's own voltage and the synthetic table is the model's own point at 1.225 kg/m3, but
# the motor record states Rm to 0.1 mOhm, so the model turns 0.8 to 1.3 rpm slower than the table's top point (4e-5): it contradicts the
# measurement, and the floor holds (the rpm is min(upper estimate, max(model, floor)), PHY-012 review rounds 2 and 3: the largest floor
# holds whichever candidate gives the thrust, and the rpm is continuous where the model's crosses it). On the S2306's 4S row the 14.8 V
# table's top point proves more thrust (1022.5 g x rho / rho0) than the 6S table's top scaled to 14.8 V (888.9 g, the engine before's
# figure, a weaker lower bound), so the coefficient model's own point, below the larger bound, gives it. -> the floor, the rpm now
FLOOR_ABOVE_MODEL = {("RF-MOT-S1404", "RF-PRP-S3025", 4, 1.225): 36877.0594, ("RF-MOT-S2306", "RF-PRP-S5146", 6, 1.225): 28614.1436,
                     ("RF-MOT-S2306", "RF-PRP-S5146", 4, 1.225): 20459.4791}
# a measured figure, a lower bound: how much more than its thrust the propeller lifts at the model's rpm
LIFT_AT_MODEL_RPM = {("RF-MOT-S1404", 4, RHO_25C): 0.0171, ("RF-MOT-S2306", 6, RHO_25C): 0.0138,
                     ("RF-MOT-S2807", 6, RHO_2000M_30C): 0.184, ("RF-MOT-S8012-100", 12, RHO_25C): 0.0165}
# the engine before took a table at 1.225 kg/m3; the bench's density is now ISA sea level as the atmosphere model computes it (TABLE_RHO,
# 1.2250123), so a measured figure scaled into the same thinner air carries rho / rho0 with that rho0: the figure before x 1.225 / TABLE_RHO
BENCH_MOVED = 1.225 / TABLE_RHO
# saved eCalc setup -> (newtons per rotor, rpm) from the engine before PHY-012; x 4 rotors they are its report's 2303.14, 3927.54 and 1966.25 g
BEFORE_ECALC = {S08_3S: (5.6465208605581205, 9888.11652185141), S08_4S: (9.628996369389533, 12912.597640477565),
                S08_ALT: (4.820574052421547, 10001.358285988554)}


def test_zero_pack_and_esc_resistance_reproduce_the_engine_before_phy012(cat):
    """With no pack and no ESC resistance the full-throttle thrust is the stiff-supply figure the engine computed before PHY-012, on
    the model, table and published paths alike, in air no denser than the bench's: on the model path to the last bit; a measured figure
    scaled into thinner air times 1.225 / TABLE_RHO (1 - 1.0e-5, the bench's density moved from 1.225 to ISA sea level as the atmosphere
    model computes it), within one rounding step. So is the rpm on the synthetic rows where the model turns at least the rpm the
    measured figures prove: the coefficient model's at the unloaded voltage, the model's own point or the rpm a measured figure takes
    where it is a lower bound (off its own voltage or the bench's density; the propeller lifts 1.4 to 18.4 % more at the model's rpm than
    the figure). Where the model gives the thrust but turns slower than that (FLOOR_ABOVE_MODEL: 0.8 to 1.3 rpm, the record's Rm rounded
    to 0.1 mOhm), it contradicts the measurement and the rpm is the floor the matched table's top point proves, which lies within that
    point's estimate from above (at its own voltage in air 1e-5 thinner than the bench's: the figure's rpm x sqrt(rho0 / rho) within the
    most it turns, KV (V - I R) with its own resistance): min(upper, max(model, floor)); and on the S2306's 4S row the 14.8 V table's
    top point, a larger lower bound than the 6S table's top scaled to 14.8 V, leaves the thrust to the model's own point, 15 % above the
    engine before's figure. A table measured above the pack voltage is now scaled to it
    (rule 2): T-Motor's 47 V table on a 44.4 V pack gave the same thrust before through the published path. Below 47 V that is a
    part-throttle point, and with no coefficients for the 28x9.2 its rpm is now an upper bound, the most the rotor turns at 44.4 V while
    drawing at least the figure's current with the figure's own resistance at the ESC input (47 V less 3673 rpm / KV 100, over 31.11 A:
    0.3301 ohm), KV (V - I R) = 3554.2 rpm, where it was the 3673 rpm measured at 47 V in the bench's air; the figure's own 3673 x 44.4 /
    47 = 3469.8 rpm is a lower bound."""
    pol = Policy()
    assert (air_density(0.0, 25.0), air_density(2000.0, 30.0)) == (RHO_25C, RHO_2000M_30C) and round(BENCH_MOVED - 1.0, 7) == -1.00e-5
    for (mid, pid, cells, rho), (newtons, then, now, rpm_then) in BEFORE_SYNTHETIC.items():
        v = cells * 3.7
        ru, _unc, _notes = build_rotor_unit(cat, cat.get(mid), cat.get(pid), v, pol, rho)
        stiff = PackModel("lipo", cells, 1000.0, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=0.0)
        ft = full_throttle(Aircraft(4, ru, stiff, 1000.0), rho, v)
        key = (mid, pid, cells, rho)
        moved = then == "published" and now == "model"  # the S2306's 4S row: the larger bound leaves the thrust to the model
        want = ft.model.thrust_n if moved else (newtons if now == "model" else newtons * BENCH_MOVED)
        assert ft.thrust_per_rotor_n == pytest.approx(want, rel=1e-15, abs=0.0) and ft.source == now and (ft.v_loaded, ft.esc_r_ohm) == (v, 0.0), key
        assert ft.model is not None and ft.model.rpm == rpm_then  # the coefficient model's own point is the engine before's, to the bit
        if key in FLOOR_ABOVE_MODEL:
            table = next(f for f in ft.figures if f.source == "table")
            floor = FLOOR_ABOVE_MODEL[key]
            assert round(ft.floor, 4) == round(table.floor, 4) == floor > rpm_then and table.v_ref == v and table.i_ref
            r_own = (v - table.n_ref / ru.motor.kv) / table.i_ref  # the figure's own resistance at the ESC input, at its own voltage
            k = rho / TABLE_RHO
            upper = max(table.floor, min(table.n_ref * math.sqrt(1.0 / k), ru.motor.kv * (v - table.i_ref * k * r_own)))
            # min(upper, max(model, floor)): the model below the floor contradicts the measurement, so the floor, within the upper estimate
            assert (ft.rpm_source, ft.rpm_figure) == ("floor", "table") and ft.rpm == ft.floor == table.floor == min(upper, max(rpm_then, ft.floor)) < upper, key
            assert ru.max_rpm(rho, v) == (ft.rpm, "floor"), key
            assert any(n.startswith(f"the coefficient model's own point on this supply ({ft.model.thrust_n / G * 1000.0:.0f} g at {ft.model.v_in:.3f} V loaded) "
                                    f"turns {rpm_then:.0f} rpm, below the {ft.floor:.0f} rpm the figures measured on this propeller prove") for n in ft.notes), key
            if moved:
                pub = next(f for f in ft.figures if f.source == "published")
                assert pub.thrust_n == pytest.approx(newtons * BENCH_MOVED, rel=1e-15) and pub.thrust_n < ft.thrust_per_rotor_n < table.thrust_n, key  # the weaker bound, before
                assert round(ft.thrust_per_rotor_n / pub.thrust_n - 1.0, 3) == 0.150
        else:
            assert (ft.rpm, ft.rpm_source) == (rpm_then, "model"), key  # the engine before's rpm, to the bit
            assert ru.max_rpm(rho, v) == (rpm_then, "model")
        assert ru.max_thrust_n(rho, v) == (ft.thrust_per_rotor_n, ft.source)  # the stiff wrapper, one solver
        lift = round(ru.prop.thrust_at_rps(rpm_then / 60.0, rho) / ft.thrust_per_rotor_n - 1.0, 4)
        assert lift == (0.0 if now == "model" else LIFT_AT_MODEL_RPM[(mid, cells, rho)]), key
    for key, (newtons, rpm) in BEFORE_ECALC.items():
        ac, rho, v = _ecalc_aircraft(key, pol, zero_r=True)
        ft = full_throttle(ac, rho, v)
        assert (ft.thrust_per_rotor_n, ft.rpm, ft.source, ft.v_loaded) == (newtons, rpm, "model", v), key
        assert round(ft.thrust_per_rotor_n * 4 / G * 1000.0, 2) == {S08_3S: 2303.14, S08_4S: 3927.54, S08_ALT: 1966.25}[key]
    ac, rho, v = _ecalc_aircraft(S28, pol, zero_r=True)
    ft = full_throttle(ac, rho, v)
    m = ac.rotor.motor
    assert ft.thrust_per_rotor_n == pytest.approx(77.15589735793066 * BENCH_MOVED, rel=1e-15) and ft.source == "table"  # "published" before, the same point
    r_own = (47.0 - 3673.0 / m.kv) / 31.11  # the figure's own resistance at the ESC input
    assert ft.rotor_current_a == pytest.approx(31.11 * (44.4 / 47.0) ** 2 * rho / TABLE_RHO, rel=1e-12) and m.kv == 100.0 and round(r_own, 4) == 0.3301
    assert ft.rpm_source == "upper_estimate" and ft.rpm == pytest.approx(m.kv * (v - ft.rotor_current_a * r_own), rel=1e-12)
    assert (round(ft.rpm, 1), round(3673.0 * 44.4 / 47.0, 1)) == (3554.2, 3469.8)  # 3673 rpm before
    # a published maximum alone: the V^2 rule below its voltage and the density scaling into thinner air, as before
    ru = RotorUnit(MotorModel(kv=1755), PropModel(5.1, 4.6, 3), published_max_thrust_g=2000.0, published_max_thrust_v=22.2)
    before = {22.2: (19.6133, 16.656512667391283), 18.5: (13.620347222222223, 11.567022685688393), 14.8: (8.717022222222223, 7.402894518840572)}
    for v, (sea, high) in before.items():
        stiff = PackModel("lipo", 6, 1000.0, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=0.0, v_nom_per_cell=v / 6)
        for rho, want in ((TABLE_RHO, sea), (air_density(1500.0, 10.0), high * BENCH_MOVED)):  # at the bench's density as it was at 1.225
            ft = full_throttle(Aircraft(4, ru, stiff, 1000.0), rho, v)
            assert ft.thrust_per_rotor_n == pytest.approx(want, rel=1e-15) and ft.source == "published" and ft.pack_current_a is None


# ------------------------------------------------------------------ 2. the saved s08 setups move toward eCalc
# setup -> eCalc's printed figures (thrust-to-weight x all-up weight, Current @ max, battery Voltage, Revolutions at maximum)
ECALC_MAX = {S08_3S: (1620.0, 25.51, 10.65, 9533.0), S08_4S: (2640.0, 40.81, 13.84, 12163.0), S08_ALT: (1440.0, 22.24, 10.71, 9684.0)}
BEFORE = {S08_3S: (2303.14, 9888.1), S08_4S: (3927.54, 12912.6), S08_ALT: (1966.25, 10001.4)}  # the engine before PHY-012: thrust g, rpm (its report)
AFTER = {S08_3S: (2070.7, 30.286, 10.564, 9375.9), S08_4S: (3341.19, 47.64, 13.676, 11909.8), S08_ALT: (1790.73, 26.461, 10.632, 9544.5)}


def test_the_saved_s08_setups_move_toward_ecalc():
    """KDE2315XF-965 on the APC SF 8x3.8 (UIUC's measured coefficients) on 3S, 4S and 3S at 1500 m, through the cross-check with eCalc's
    own controller resistance (0.01 ohm, 'max 20A') and cells: full-throttle thrust from 42 / 49 / 37 % above eCalc to 28 / 27 / 24 %, the
    rpm from 3.7 / 6.2 / 3.3 % above to 1.6 / 2.1 / 1.4 % below, the loaded pack voltage within 1.2 % of eCalc's battery voltage. What
    remains of the thrust gap is the propeller: the engine's full-throttle thrust coefficient is UIUC's measured ct0 (0.103, measured
    3030 to 7015 rpm and rising with rpm), eCalc's printed figures imply 0.078 to 0.081 at its full-throttle rpm; the thrust ratio is
    exactly their ratio times the rpm ratio squared."""
    pol = Policy()
    results, motors, props = _saved()
    for key, (t_c, i_c, v_c, rpm_c) in ECALC_MAX.items():
        r = results[key]
        c = case_from_result(r["setup"], r)
        e = engine_prediction(c, pol, None, props[0])
        t_b, rpm_b = BEFORE[key]
        assert (e["max_thrust_g"], e["max_current_a"], e["max_voltage_v"], e["max_rpm"]) == AFTER[key], key
        assert (e["max_thrust_source"], e["max_rpm_source"], e["esc_r_ohm"]) == ("model", "model", 0.01)
        assert abs(e["max_thrust_g"] - t_c) < abs(t_b - t_c) and abs(e["max_rpm"] - rpm_c) < abs(rpm_b - rpm_c)  # toward eCalc
        assert round((e["max_voltage_v"] - v_c) / v_c, 4) == {S08_3S: -0.0081, S08_4S: -0.0118, S08_ALT: -0.0073}[key]  # the sag eCalc shows
        assert e["max_current_a"] > i_c  # the propeller's power coefficient: UIUC's measured one takes more power than eCalc's model
        rho, d4 = air_density(c.elevation_m, c.temperature_c), (8.0 * 0.0254) ** 4
        ct_e = e["max_thrust_g"] / 1000.0 * G / 4 / (rho * (e["max_rpm"] / 60.0) ** 2 * d4)
        ct_c = t_c / 1000.0 * G / 4 / (rho * (rpm_c / 60.0) ** 2 * d4)
        assert ct_e == pytest.approx(props[0].ct0, rel=2e-5)  # UIUC's coefficient (the harness rounds thrust and rpm)
        assert round(ct_c, 4) == {S08_3S: 0.0779, S08_4S: 0.0780, S08_ALT: 0.0805}[key]  # eCalc's, implied by its printed figures
        assert e["max_thrust_g"] / t_c == pytest.approx(ct_e / ct_c * (e["max_rpm"] / rpm_c) ** 2, rel=1e-12)
        assert any(n.startswith("full throttle at the loaded pack:") for n in e["notes"])
        assert "ESC resistance 0.01 ohm: the calculator's controller 'max 20A' (inERi)" in e["notes"]
    rows = [[float(x) for x in line.split()] for line in UIUC_STATIC.read_text().splitlines()[1:] if line.strip()]
    assert (rows[0][0], rows[-1][0], rows[0][1], rows[-1][1]) == (3030.0, 7015.0, 0.0951, 0.1143)  # UIUC's CT rises over its rpm range


# ------------------------------------------------------------------ 3. every caller reads the one figure
def test_every_caller_reads_the_one_full_throttle_figure(engine):
    """One aircraft (the 5-inch trainer on the synthetic catalogue): the search candidate's full-throttle point is `full_throttle` at
    the policy voltage, and thrust-to-weight, maximum payload, climb, ceiling, cruise authority, tip Mach (and the proof that recomputes
    it), the quick screen, the ranking's hover fraction and the build's result all read the same thrust."""
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    pol = engine.effective_policy(req)
    seed = engine.run_meta(req, pol).seed
    cands, _ = enumerate_candidates(engine.cat, pol, req, seed=seed)
    best = rank(cands, pol, req.objective, req.mission_class.value, req.endurance_min, req.range_km)[0]
    b = engine.build(req)
    assert isinstance(b, Build) and b.selection["roles"]["battery"] == best.sel.battery.id and b.selection["roles"]["motor"] == best.sel.motor.id
    ac, rho, wind = best.asm.aircraft, air_density(req.altitude_m, req.temperature_c), req.wind.value
    ft = full_throttle(ac, rho, twr_voltage(ac, pol))
    t = ft.thrust_per_rotor_n
    assert best.full_throttle is not None and best.full_throttle.thrust_per_rotor_n == t and best.full_throttle.v_loaded == ft.v_loaded < ft.v_policy
    dm = derive_margins(req, pol, cruise_speed_kmh=best.cruise_speed_ms * 3.6)
    pol2 = apply_margins(pol, dm, wind)
    w = ac.takeoff_mass_g / 1000.0 * G
    assert thrust_to_weight(ac, pol2, rho) == (best.twr_derated, best.twr_published, ft.source)
    assert best.twr_derated == pytest.approx(t * pol2.thrust_derate * ac.rotors / w, rel=1e-15)
    assert max_payload_g(ac, pol2, rho, pol2.min_twr(wind)) == best.max_payload_g
    assert best.max_payload_g == pytest.approx(t * pol2.thrust_derate * ac.rotors / pol2.min_twr(wind) / G * 1000.0 - ac.empty_mass_g - ac.fibre_mass_g, rel=1e-12)
    assert max_climb_rate_ms(ac, pol2, rho) == best.climb_ms
    t0 = full_throttle(ac, pol2.air_density_sea_level, twr_voltage(ac, pol2)).thrust_per_rotor_n  # the ceiling's sea-level point
    twr0 = t0 * pol2.thrust_derate * ac.rotors / w
    assert service_ceiling_m(ac, pol2, req.temperature_c, req.altitude_m) == altitude_for_density(  # the ISA lapse above the mission's air (PHY-029)
        pol2.air_density_sea_level * pol2.ceiling_twr / twr0, req.temperature_c, lapse_from_m=req.altitude_m) == best.ceiling_m
    v_air = best.cruise_speed_ms + dm.gust_ms
    assert best.cruise_authority == pytest.approx(t * pol2.thrust_derate * ac.rotors / math.hypot(w, 0.5 * rho * v_air**2 * ac.cd_a_m2), rel=1e-12)
    assert screen_thrust_n(ac, pol, rho) == t
    # the tip Mach reads the full-throttle point at full charge and the cruise airspeed (PHY-029), the one full_throttle function there
    mach, words = _tip_expected(ac, req, pol2, rho, best.cruise_speed_ms)
    assert best.tip_mach == pytest.approx(mach, rel=1e-12) and best.tip_full_throttle is not None and best.tip_full_throttle.rpm == full_throttle(ac, rho, ac.pack.ocv(1.0)).rpm
    tip_proof = next(p for p in best.proofs if p.interface == "Propeller tip speed")
    again = next(p for p in compat_proofs(best.asm, req, pol2, rho, cruise_speed_ms=best.cruise_speed_ms) if p.interface == "Propeller tip speed")  # the proof computing its own
    assert again.chosen == tip_proof.chosen == words and again.state == tip_proof.state
    hover_fraction = (w / ac.rotors) / (t * pol.thrust_derate)
    assert best.score_terms["hover_fraction"] == round(hover_fraction, 3)
    perf = b.performance
    assert (perf.twr_derated, perf.max_payload_g, perf.tip_mach, perf.climb_rate_ms) == (best.twr_derated, max(0.0, best.max_payload_g), best.tip_mach, best.climb_ms)
    assert perf.hover_throttle_fraction == pytest.approx(hover_fraction, rel=1e-12)
    origin = {"table": "the matched thrust table", "published": "the published maximum", "model": "the coefficient model"}[ft.source]
    assert f"full-throttle thrust {t / G * 1000.0:.0f} g per rotor from {origin}, {ft.rpm:.0f} rpm ({ft.rpm_source.replace('_', ' ')})" in perf.notes
    assert any(n.startswith("full throttle at the loaded pack:") for n in perf.notes)


def test_the_cross_check_reads_the_builds_full_throttle_figure():
    """The eCalc cross-check reports the full-throttle point of the aircraft it builds: thrust x rotors, the pack current and the loaded
    voltage, the rpm with its source."""
    pol = Policy()
    results, _motors, props = _saved()
    r = results[S08_4S]
    e = engine_prediction(case_from_result(r["setup"], r), pol, None, props[0])
    ac, rho, v = _ecalc_aircraft(S08_4S, pol)
    ft = full_throttle(ac, rho, v)
    assert (e["max_thrust_g"], e["max_current_a"], e["max_voltage_v"], e["max_rpm"], e["max_rpm_source"]) == (
        round(ft.thrust_per_rotor_n * ac.rotors / G * 1000.0, 2), round(ft.pack_current_a, 3), round(ft.v_loaded, 3), round(ft.rpm, 1), ft.rpm_source)


# ------------------------------------------------------------------ 4. a measured figure above the loaded voltage is scaled
def test_a_table_measured_above_the_loaded_voltage_is_scaled_and_noted():
    """T-Motor's measured U8II Pro KV100 table for the 28x9.2 at 47 V (top point 9122 g at 31.11 A, 3673 rpm) on eCalc's 12S pack: the
    table is matched at the pack's nominal 44.4 V (the loaded voltage would match none), and its top point is taken at the loaded
    voltage, thrust and current scaled by (V / 47)^2, the voltage solved with that current through the pack's resistance; the note
    says so. Below 47 V that point is part throttle, in the bench's air too. The figure stands for the rotor at the ESC input: at 47 V
    and 31.11 A it turned 3673 rpm, so its resistance there is (47 - 3673 / KV 100) / 31.11 = 0.3301 ohm. At the scaled point's 3390
    rpm (3673 x V / 47) and 26.50 A it needs E + I R = 42.65 V, less than the 43.38 V loaded pack, so full duty spins it faster (its
    I R drop falls with I ~ V^2). Its thrust, current and rpm are lower bounds and 43.38 V an upper bound of the loaded voltage. With no
    coefficient model for the 28x9.2 the rpm is the most the rotor turns there while drawing at least the figure's current,
    KV (V - I R) = 3463.2 rpm, an upper bound named so, which at 47 V would be the figure's own 3673. In the eCalc setup's air (25 C,
    1.1839 kg/m3) thrust and current also take rho / rho0 at the figure's rpm: 3494.6 rpm the same way. On a full charge (policy
    twr_at_voltage 'full', 50.4 V behind the pack) the loaded voltage stays above 47 V: the table is held at 47 V, never scaled up, so
    its thrust and current are lower bounds and 49.25 V, the pack under that current, an upper bound of the loaded voltage; the rpm is
    3673 x V / 47 x sqrt(rho0 / rho) = 3914.7, an upper estimate within the rotor's 3932.0 rpm most there, named so in the notes and
    the rpm source."""
    pol = Policy()
    ac, rho, v = _ecalc_aircraft(S28, pol)
    tm28 = next(t for t in _tmotor_tables() if t.prop_diameter_in == 28.0)
    assert ac.rotor.table is not None and ac.rotor.table.voltage_v == 47.0 == tm28.voltage_v and v == pytest.approx(44.4)
    top = max(tm28.points, key=lambda p: p.thrust_g)
    assert (top.thrust_g, top.current_a, top.rpm) == (9122.0, 31.11, 3673.0) and not (ac.rotor.prop.ct0 or ac.rotor.prop.cp0)  # no coefficient model
    m = ac.rotor.motor
    r_own = (47.0 - 3673.0 / m.kv) / 31.11  # the figure's own resistance at the ESC input
    assert m.kv == 100.0 and round(r_own, 4) == 0.3301
    what = "thrust table top point 9122 g"
    # in the bench's air: part throttle below 47 V
    f0 = full_throttle(ac, TABLE_RHO, v)
    assert match_table(_tmotor_tables(), ac.rotor.prop, f0.v_loaded) is None  # matching on the loaded voltage would drop the table
    s0, r0 = (f0.v_loaded / 47.0) ** 2, f0.v_loaded / 47.0
    assert (f0.source, f0.rpm_source, round(f0.v_loaded, 3)) == ("table", "upper_estimate", 43.382)
    assert f0.thrust_per_rotor_n == pytest.approx(9122.0 / 1000.0 * G * s0, rel=1e-12) and f0.rotor_current_a == pytest.approx(31.11 * s0, rel=1e-12)
    assert f0.v_loaded == pytest.approx(v - ac.pack.r_pack_ohm * f0.pack_current_a, rel=1e-12)  # self-consistent: the sag of its own current
    need = m.back_emf(3673.0 * r0) + f0.rotor_current_a * r_own  # what the scaled point asks of the rotor at full duty
    assert round(need, 2) == 42.65 and need < f0.v_loaded  # part throttle: full duty spins the motor faster
    assert f0.rpm == pytest.approx(m.kv * (f0.v_loaded - f0.rotor_current_a * r_own), rel=1e-12) and round(f0.rpm, 1) == 3463.2
    assert m.kv * (47.0 - 31.11 * r_own) == pytest.approx(3673.0, rel=1e-12)  # at the figure's own point the bound is its own rpm
    assert (f"{what}, measured at 47 V, scaled to the {f0.v_loaded:.2f} V loaded pack by (V/V_ref)^2 = {s0:.3f} (thrust and current ~ V^2 at a fixed "
            "propeller): that is part throttle there, since the motor's I Rm drop falls with the current, so full duty spins it faster than V/V_ref of the "
            "figure's rpm") in f0.notes
    assert (f"{what}: its thrust is a lower bound of the full-throttle thrust here and its current a lower bound of the current; {f0.v_loaded:.2f} V, "
            "the pack under that current, is an upper bound of the loaded voltage") in f0.notes
    assert (f"{what}: its own 3673 rpm, scaled by V/V_ref = {r0:.3f} to 3390 rpm with its thrust (thrust ~ rpm^2 at a fixed propeller); that is a "
            "part-throttle rpm at the loaded pack, so full throttle here turns at least 3390 rpm") in f0.notes
    assert (f"{what}: 3463 rpm, an upper bound: the 3463 rpm the rotor turns at most at {f0.v_loaded:.2f} V while drawing at least the figure's "
            f"{f0.rotor_current_a:.2f} A, KV (V - I R) with the figure's own 0.3301 ohm at the ESC input, (V_ref - n_ref/KV) / I_ref at 47 V") in f0.notes
    # in the eCalc setup's air: thinner as well
    ft = full_throttle(ac, rho, v)
    s, r, k = (ft.v_loaded / 47.0) ** 2, ft.v_loaded / 47.0, rho / TABLE_RHO
    assert (ft.source, ft.rpm_source, round(ft.v_loaded, 3)) == ("table", "upper_estimate", 43.415)
    assert ft.thrust_per_rotor_n == pytest.approx(9122.0 / 1000.0 * G * k * s, rel=1e-12)
    assert ft.rotor_current_a == pytest.approx(31.11 * k * s, rel=1e-12) and ft.pack_current_a == pytest.approx(4 * 31.11 * k * s, rel=1e-12)
    assert ft.v_loaded == pytest.approx(v - ac.pack.r_pack_ohm * ft.pack_current_a, rel=1e-12)
    assert ft.rpm == pytest.approx(m.kv * (ft.v_loaded - ft.rotor_current_a * r_own), rel=1e-12) and round(ft.rpm, 1) == 3494.6
    assert (f"{what}: scaled by rho/rho0 = {k:.3f} at its own rpm into air thinner than the bench's ({rho:.4f} against 1.2250 kg/m3), where the "
            "propeller needs less torque at that rpm: that is part throttle there, and full duty spins the propeller faster") in ft.notes
    assert (f"{what}: its own 3673 rpm, scaled by V/V_ref = {r:.3f} to {3673.0 * r:.0f} rpm with its thrust (thrust ~ rpm^2 at a fixed propeller); that "
            f"is a part-throttle rpm at the loaded pack, so full throttle here turns at least {3673.0 * r:.0f} rpm") in ft.notes
    # on a full charge: held at 47 V
    full = pol.model_copy(update={"twr_at_voltage": "full"})
    v_full = twr_voltage(ac, full)
    assert v_full == pytest.approx(12 * 4.2)
    ff = full_throttle(ac, rho, v_full)
    assert ff.source == "table" and ff.v_loaded > 47.0 and ff.thrust_per_rotor_n == pytest.approx(9122.0 / 1000.0 * G * k, rel=1e-12)
    assert ff.rotor_current_a == pytest.approx(31.11 * k, rel=1e-12) and ff.v_loaded == pytest.approx(v_full - ac.pack.r_pack_ohm * ff.pack_current_a, rel=1e-12)
    assert round(ff.v_loaded, 3) == 49.245
    assert ff.rpm_source == "upper_estimate" and ff.rpm == pytest.approx(3673.0 * ff.v_loaded / 47.0 * math.sqrt(1.0 / k), rel=1e-12) and round(ff.rpm, 1) == 3914.7
    assert round(m.kv * (ff.v_loaded - ff.rotor_current_a * r_own), 1) == 3932.0  # the rotor's most there, above the estimate
    assert f"{what}, measured at 47 V, below the {ff.v_loaded:.2f} V loaded pack: held at 47 V, never scaled up" in ff.notes
    assert f"{what}: its own 3673 rpm, as measured; that is its rpm in the bench's air at 47 V, so full throttle here turns at least 3673 rpm" in ff.notes
    assert (f"{what}: 3915 rpm, an upper estimate: the figure's 3673 rpm at 47 V x V/V_ref = {ff.v_loaded / 47.0:.3f} x sqrt(rho0/rho) = "
            f"{math.sqrt(1.0 / k):.3f} (full throttle turns slower: above 47 V the rpm rises less than the voltage, its current rising with it and the "
            "motor's I Rm drop too; in thinner air full throttle draws no more current than the figure at the bench, so rho n^2 stays below rho0 n^2)") in ff.notes
    a = speed_of_sound_ms(25.0)
    assert ac.rotor.tip_mach(rho, v_full, a, (ff.rpm, ff.rpm_source)) == (math.pi * ac.rotor.prop.diameter_m * ff.rpm / 60.0 / a, "upper_estimate")


def test_a_top_points_own_measured_voltage_is_the_reference():
    """Where the top point records the voltage it was measured at (a battery bench sags), that voltage, not the table's, is V_ref
    (test-only variant of T-Motor's table: the top point marked as measured at 45 V)."""
    pol = Policy()
    ac, rho, v = _ecalc_aircraft(S28, pol)
    table = ac.rotor.table
    assert table is not None
    marked = table.model_copy(deep=True)
    top = max(marked.points, key=lambda p: p.thrust_g)
    top.voltage_v = 45.0
    ru = RotorUnit(ac.rotor.motor, ac.rotor.prop, table=marked)
    ft = full_throttle(Aircraft(4, ru, ac.pack, ac.empty_mass_g), rho, v)
    assert ft.thrust_per_rotor_n == pytest.approx(9122.0 / 1000.0 * G * rho / TABLE_RHO * (ft.v_loaded / 45.0) ** 2, rel=1e-12)
    assert any("measured at 45 V, scaled to the" in n for n in ft.notes)


# ------------------------------------------------------------------ 4b. a figure measured below the loaded voltage is held: a lower bound
def test_a_figure_held_below_the_loaded_voltage_is_a_lower_bound_with_the_models_rpm(cat):
    """S2306 with only its 14.8 V table on 6S: the published maximum (1022.49 g at 19.19 A and 20459.5 rpm, measured at 14.8 V) sits
    below the loaded pack, so it is held at 14.8 V, never scaled up. Its thrust and current are lower bounds of the full-throttle
    thrust and current, and 21.171 V, the pack under that current, an upper bound of the loaded voltage: the coefficient model, which
    on this catalogue reproduces the table, settles at 20.494 V, between 14.8 V and 21.171 V, lifting 1696 g at 30.76 A. The figure's
    20459.5 rpm is its rpm at 14.8 V in the bench's air, a lower bound of the full-throttle rpm at the higher loaded voltage; the
    coefficient model's own point on the same supply turns 26799.6 rpm, at least that and within the 29770.3 rpm upper estimate, so the
    rpm is the model's (rpm_source 'model'). Tip Mach 0.525 reads it in the candidate's proof, where the figure's 14.8 V rpm would read
    0.401 (and the engine before PHY-012 read 0.565 from the model at the unloaded 22.2 V)."""
    pol = Policy()
    asm, req, rho = _s2306_build(cat, pol, only_14v8=True)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    assert ru.table is None and (ru.published_max_thrust_v, round(ru.published_max_thrust_g, 2)) == (14.8, 1022.49)
    assert (round(ru.published_max_current_a, 2), round(ru.published_max_rpm, 1)) == (19.19, 20459.5)
    assert ru.prop.ct0 and ru.prop.cp0 and ru.motor.has_dc_model and ru.motor.esc_r_ohm == 0.006 and ac.pack.r_pack_ohm > 0
    ft = full_throttle(ac, rho, v_pol)
    k = rho / TABLE_RHO
    assert (ft.source, ft.rpm_source, round(ft.v_loaded, 3)) == ("published", "model", 21.171)
    assert ft.thrust_per_rotor_n == pytest.approx(ru.published_max_thrust_g / 1000.0 * G * k, rel=1e-12)  # held at 14.8 V
    assert ft.rotor_current_a == pytest.approx(ru.published_max_current_a * k, rel=1e-12)
    assert ft.v_loaded == pytest.approx(pack_supply(ac, v_pol)(ft.rotor_current_a), rel=1e-12)  # the pack under the figure's current
    alone = _alone(ac, ru, rho, v_pol)
    assert (alone.source, round(alone.v_loaded, 3), round(alone.thrust_per_rotor_n / G * 1000.0), round(alone.rotor_current_a, 2)) == ("model", 20.494, 1696, 30.76)
    assert 14.8 < alone.v_loaded < ft.v_loaded  # the loaded voltage lies between the figure's and the held point's
    assert alone.thrust_per_rotor_n > ft.thrust_per_rotor_n and alone.rotor_current_a > ft.rotor_current_a  # lower bounds, both
    assert ft.rpm == alone.rpm and round(ft.rpm, 1) == 26799.6
    upper = ru.published_max_rpm * ft.v_loaded / 14.8 * math.sqrt(1.0 / k)
    assert ru.published_max_rpm < ft.rpm < upper and round(upper, 1) == 29770.3
    assert ru.prop.thrust_at_rps(ru.published_max_rpm / 60.0, TABLE_RHO) == pytest.approx(ru.published_max_thrust_g / 1000.0 * G, rel=2e-4)  # the table is the model's
    what = "published maximum 1022.49 g"
    assert f"{what}, measured at 14.8 V, below the 21.17 V loaded pack: held at 14.8 V, never scaled up" in ft.notes
    assert (f"{what}: its thrust is a lower bound of the full-throttle thrust here and its current a lower bound of the current; 21.17 V, the pack "
            "under that current, is an upper bound of the loaded voltage") in ft.notes
    assert f"{what}: its own 20459.5 rpm, as measured; that is its rpm in the bench's air at 14.8 V, so full throttle here turns at least 20459 rpm" in ft.notes
    assert (f"{what}: full-throttle rpm 26800, the coefficient model's own point on this supply (1696 g at 20.494 V loaded), at least the {ft.floor:.0f} rpm "
            "the figures prove and within the 29770 rpm estimate from above") in ft.notes and ft.floor == ru.published_max_rpm
    a = speed_of_sound_ms(req.temperature_c)
    tip = math.pi * ru.prop.diameter_m * ft.rpm / 60.0 / a
    assert _tip_proof(asm, req, pol, rho).chosen == _tip_expected(asm.aircraft, req, pol, rho)[1] and round(tip, 3) == 0.525  # the proof reads full charge (PHY-029)
    assert round(math.pi * ru.prop.diameter_m * ru.published_max_rpm / 60.0 / a, 3) == 0.401  # the figure's 14.8 V rpm, the point before
    rpm_then = BEFORE_SYNTHETIC[("RF-MOT-S2306", "RF-PRP-S5146", 6, RHO_25C)][3]  # the engine before PHY-012: the model at the unloaded 22.2 V
    assert rho == RHO_25C and round(math.pi * ru.prop.diameter_m * rpm_then / 60.0 / a, 3) == 0.565


def test_a_model_that_contradicts_the_held_figure_gives_way_to_the_floor(cat):
    """The same held build with the propeller's coefficients tripled (test-only variant): the coefficient model alone now lifts 2743 g
    at 19679.8 rpm, more than the figure at fewer rpm than the figure's own 20459.5 rpm at 14.8 V, which full throttle at the 21.17 V
    loaded pack exceeds: its propeller is not the measured one and it contradicts the measurement. The rpm is min(upper estimate,
    max(model, floor)) (PHY-012 review round 3): the floor, the figure's own 20459.5 rpm (rpm_source 'floor'; the tip proof reads the
    point at full charge, PHY-029), within the 29770.3 rpm estimate from above (the figure's scaled by V / 14.8 and by sqrt(rho0 / rho)), so the rpm moves
    continuously as the model's crosses the floor; it lies below the 26799.6 rpm the measured propeller's own coefficients give on the
    same supply. A model of the measured propeller cannot reach this branch: the figure gives the thrust only where the model lifts more,
    and with the figure's thrust coefficient that takes more rpm than the figure's."""
    pol = Policy()
    asm, req, rho = _s2306_build(cat, pol, only_14v8=True)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    tripled = PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades, ct0=ru.prop.ct0 * 3.0, cp0=ru.prop.cp0 * 3.0)
    ru3 = dataclasses.replace(ru, prop=tripled)
    ac3 = _same_aircraft(ac, ru3)
    ft = full_throttle(ac3, rho, v_pol)
    alone = _alone(ac3, ru3, rho, v_pol)
    assert alone.thrust_per_rotor_n > ft.thrust_per_rotor_n and round(alone.rpm, 1) == 19679.8 < ru.published_max_rpm
    assert round(alone.thrust_per_rotor_n / G * 1000.0) == 2743 and round(ft.thrust_per_rotor_n / G * 1000.0) == 988
    k = rho / TABLE_RHO
    assert (ft.source, ft.rpm_source, ft.rpm_figure, round(ft.v_loaded, 3)) == ("published", "floor", "published", 21.171)
    assert ft.rpm == ft.floor == ru.published_max_rpm and round(ft.rpm, 1) == 20459.5  # the figure's own rpm at 14.8 V, the least full throttle turns
    upper = ru.published_max_rpm * ft.v_loaded / 14.8 * math.sqrt(1.0 / k)
    assert alone.rpm < ft.rpm < upper and round(upper, 1) == 29770.3  # min(upper, max(model, floor)): the floor binds
    assert ft.rpm < full_throttle(ac, rho, v_pol).rpm == pytest.approx(26799.6, abs=0.05)  # below the measured propeller's own point
    what = "published maximum 1022.49 g"
    assert (f"{what}: the coefficient model's own point on this supply (2743 g at 19.496 V loaded) turns 19680 rpm, below the {ft.floor:.0f} rpm the figures "
            "measured on this propeller prove: it contradicts the measurement, so the floor holds, the least full throttle turns here") in ft.notes
    assert not any(n.startswith(f"{what}: 29770 rpm, an upper estimate") for n in ft.notes)  # the estimate from above bounds it, it does not give it
    proof = _tip_proof(dataclasses.replace(asm, aircraft=ac3), req, pol, rho)
    assert proof.chosen == _tip_expected(ac3, req, pol, rho)[1]  # the tip proof reads the point at full charge (PHY-029), not this one


# ------------------------------------------------------------------ 4c. off the bench's density the figure is a bound; denser air holds it
def test_in_thin_air_the_model_gives_the_rpm_and_the_tip_proof_reads_it(cat):
    """The S2306 build with its 22.2 V table on the 6S 1300 (25 C) at 4000 and 6000 m. The table's top point (2000 g at 36 A and
    28614.1 rpm at 22.2 V) is taken to the loaded voltage and density-scaled at its own rpm, which in that thin air is part throttle:
    its thrust, current and own rpm (27242 and 27540 rpm, scaled by V / V_ref) are lower bounds. The coefficient model's own point on
    the same supply turns at least that, so the rpm is the model's: 29709 rpm at 4000 m and 31099 rpm at 6000 m. At 6000 m that point
    reads Mach 0.609, above the policy's 0.60, as the engine before PHY-012 did from 32692 rpm, the model at the unloaded 22.2 V; the
    figure's own 27540 rpm read Mach 0.54. The tip-Mach proof reads the point at full charge and the wind share on the advancing tip
    (PHY-029), above either, and warns where that passes the limit."""
    pol = Policy()
    for alt, rpm_ft, fig_rpm, before, state in ((4000.0, 29708.9, 27242, 31469, ProofState.OK), (6000.0, 31098.7, 27540, 32692, ProofState.WARN)):
        asm, req, rho = _s2306_build(cat, pol, altitude_m=alt)
        ac = asm.aircraft
        ru, v_pol = ac.rotor, twr_voltage(ac, pol)
        assert ru.table is not None and ru.table.voltage_v == pytest.approx(22.2)
        ft = full_throttle(ac, rho, v_pol)
        alone = _alone(ac, ru, rho, v_pol)
        assert (ft.source, ft.rpm_source) == ("table", "model") and ft.rpm == alone.rpm and round(ft.rpm, 1) == rpm_ft, alt
        top = max(ru.table.points, key=lambda q: q.thrust_g)
        r, k = ft.v_loaded / ru.table.voltage_v, rho / TABLE_RHO
        assert ft.thrust_per_rotor_n == pytest.approx(top.thrust_g / 1000.0 * G * k * r**2, rel=1e-12) and ft.rotor_current_a == pytest.approx(top.current_a * k * r**2, rel=1e-12)
        assert alone.thrust_per_rotor_n > ft.thrust_per_rotor_n and alone.rotor_current_a > ft.rotor_current_a  # lower bounds
        assert round(top.rpm * r) == fig_rpm < ft.rpm
        assert any(n.startswith(f"thrust table top point 2000 g: full-throttle rpm {ft.rpm:.0f}, the coefficient model's own point on this supply "
                                f"({alone.thrust_per_rotor_n / G * 1000.0:.0f} g at {alone.v_loaded:.3f} V loaded), at least the {ft.floor:.0f} rpm the figures "
                                "prove and within the ") for n in ft.notes), alt
        prop, at = ru.prop, rho
        assert before == round(ru.motor.max_rpm_at_voltage(22.2, lambda n, prop=prop, at=at: prop.torque_at_rps(n / 60.0, at) or 0.0))  # the engine before's rpm
        proof = _tip_proof(asm, req, pol, rho)
        tip = math.pi * ru.prop.diameter_m * ft.rpm / 60.0 / speed_of_sound_ms(req.temperature_c)  # the policy-voltage point's Mach
        mach, words = _tip_expected(ac, req, pol, rho)  # what the proof reads: full charge and the wind share (PHY-029)
        assert proof.chosen == words and mach > tip and proof.state == (ProofState.OK if mach <= pol.max_tip_mach else ProofState.WARN), alt
        assert (tip <= pol.max_tip_mach) == (state == ProofState.OK), alt
    assert round(tip, 3) == 0.609 > pol.max_tip_mach
    assert round(math.pi * ru.prop.diameter_m * fig_rpm / 60.0 / speed_of_sound_ms(25.0), 2) == 0.54  # the figure's own rpm: under the limit


def test_without_a_model_the_upper_estimate_carries_the_thin_air(cat):
    """The S2306 build with only its 14.8 V table at 5000 m. With its coefficients the rpm is the model's own on the same supply,
    30412.3 rpm. Without them (test-only propeller with no ct0 or cp0) nothing solves the rpm: the upper estimate takes the figure's
    20459.5 rpm at 14.8 V times V / 14.8 and times sqrt(rho0 / rho) (in thinner air full throttle draws no more current than the figure
    at the bench, so rho n^2 stays below rho0 n^2), 41695.8 rpm, held to the most the motor turns at the loaded voltage while drawing
    at least the figure's 9.89 A with the figure's own resistance at the ESC input ((14.8 V - 20459.5 rpm / KV 1755) / 19.19 A = 0.1638
    ohm), KV (V - I R) = 35155.4 rpm, below the motor's no-load speed KV (V - Io (Rm + R_esc)) = 37519.9 and at least the model's own
    30412.3. The figure's rpm times V / 14.8 alone gave 29929.7 rpm, below the model's."""
    pol = Policy()
    asm, req, rho = _s2306_build(cat, pol, altitude_m=5000.0, only_14v8=True)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    ft = full_throttle(ac, rho, v_pol)
    assert (ft.source, ft.rpm_source, round(ft.rpm, 1)) == ("published", "model", 30412.3)
    bare = dataclasses.replace(ru, prop=PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades))
    fb = full_throttle(_same_aircraft(ac, bare), rho, v_pol)
    m = ru.motor
    raw = ru.published_max_rpm * fb.v_loaded / 14.8 * math.sqrt(TABLE_RHO / rho)
    r_own = (14.8 - ru.published_max_rpm / m.kv) / ru.published_max_current_a
    most = m.kv * (fb.v_loaded - fb.rotor_current_a * r_own)
    no_load = m.kv * (fb.v_loaded - m.io_a * (m.rm_ohm + m.esc_r_ohm))
    assert (fb.source, fb.rpm_source, fb.v_loaded) == ("published", "upper_estimate", ft.v_loaded) and fb.rpm == pytest.approx(min(raw, most), rel=1e-12)
    assert (round(r_own, 4), round(raw, 1), round(most, 1), round(no_load, 1), round(fb.rpm, 1)) == (0.1638, 41695.8, 35155.4, 37519.9, 35155.4) and fb.rpm >= ft.rpm
    assert fb.rotor_current_a == pytest.approx(ru.published_max_current_a * rho / TABLE_RHO, rel=1e-12) and round(fb.rotor_current_a, 2) == 9.89
    assert round(ru.published_max_rpm * fb.v_loaded / 14.8, 1) == 29929.7 < ft.rpm  # V / V_ref alone
    assert any(n.endswith(f"held to the 35155 rpm the rotor turns at most at {fb.v_loaded:.2f} V while drawing at least the figure's 9.89 A, KV (V - I "
                          "R) with the figure's own 0.1638 ohm at the ESC input, (V_ref - n_ref/KV) / I_ref at 14.8 V (full throttle turns slower: above 14.8 V "
                          "the rpm rises less than the voltage, its current rising with it and the motor's I Rm drop too; in thinner air full throttle draws no "
                          "more current than the figure at the bench, so rho n^2 stays below rho0 n^2)") for n in fb.notes)


def test_in_air_denser_than_the_benchs_a_measured_figure_is_held_at_the_benchs_density(cat):
    """The S2306 build with its 22.2 V table at -10 C (1.3414 kg/m3). At the table's top rpm the propeller would lift 2000 g x rho / rho0
    and need as much more torque, more than full duty gives: the motor slows, draws more current and lifts more than the top point, but
    not that. The engine before PHY-012 scaled the top point up by rho / rho0 (an upper bound) and took the model only where it was
    lower. Now the top point is held at the bench's density: scaled by (V / 22.2)^2 to the 19.153 V loaded pack and never up, 1488.69 g
    at 26.80 A, lower bounds (the coefficient model alone lifts 1600.94 g at 29.14 A). The figure's rpm there, 24687 rpm, is a
    part-throttle rpm in the bench's air; in this denser air full throttle draws more current than the figure, so rho n^2 rises above
    rho0 n^2 and the rpm is at least 24687 x sqrt(rho0 / rho) = 23592. The coefficient model's own point turns 24464.9 rpm, at least
    that, so the rpm is the model's. Without coefficients it is the most the rotor turns at the 19.153 V loaded pack while drawing at
    least the figure's 26.80 A with the figure's own 0.1638 ohm at the ESC input, KV (V - I R) = 25912.1 rpm, an upper bound (the
    figure's own 24687 rpm at V lies between the bounds). On a stiff supply with no ESC the full-throttle
    thrust is the top point itself, 19.6133 N, where the engine before took the model's 20.6766 N (below 2000 g x rho / rho0 = 21.4766
    N)."""
    pol = Policy()
    asm, req, rho = _s2306_build(cat, pol, temperature_c=-10.0)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    k = rho / TABLE_RHO
    assert round(rho, 4) == 1.3414 and k > 1.0 and ru.table is not None
    top = max(ru.table.points, key=lambda q: q.thrust_g)
    v_ref = top.voltage_v or ru.table.voltage_v
    assert (round(top.thrust_g, 6), round(top.current_a, 6), round(top.rpm, 1), round(v_ref, 1)) == (2000.0, 36.0, 28614.1, 22.2)
    ft = full_throttle(ac, rho, v_pol)
    s = (ft.v_loaded / v_ref) ** 2
    assert (ft.source, ft.rpm_source, round(ft.v_loaded, 3)) == ("table", "model", 19.153)
    assert ft.thrust_per_rotor_n == pytest.approx(top.thrust_g / 1000.0 * G * s, rel=1e-12) and ft.rotor_current_a == pytest.approx(top.current_a * s, rel=1e-12)
    alone = _alone(ac, ru, rho, v_pol)
    assert (round(ft.thrust_per_rotor_n / G * 1000.0, 2), round(alone.thrust_per_rotor_n / G * 1000.0, 2)) == (1488.69, 1600.94)
    assert alone.rotor_current_a > ft.rotor_current_a and ft.rpm == alone.rpm and round(ft.rpm, 1) == 24464.9
    floor = top.rpm * ft.v_loaded / v_ref / math.sqrt(k)  # the figure's rpm at V, times sqrt(rho0 / rho): the least full throttle turns here
    assert (round(top.rpm * ft.v_loaded / v_ref), round(floor)) == (24687, 23592) and floor < ft.rpm
    what = "thrust table top point 2000 g"
    assert (f"{what}: held at the bench's density, never scaled up by rho/rho0 = {k:.3f}: in air denser than the bench's ({rho:.4f} against 1.2250 kg/m3) "
            "the propeller needs more torque at its rpm than full duty gives, so the motor slows, draws more current and lifts more") in ft.notes
    assert any(n.startswith(f"{what}: its thrust is a lower bound of the full-throttle thrust here") for n in ft.notes)
    assert (f"{what}: its own 28614.1 rpm, scaled by V/V_ref = {ft.v_loaded / v_ref:.3f} to 24687 rpm with its thrust (thrust ~ rpm^2 at a fixed "
            f"propeller); that is a part-throttle rpm at the loaded pack, so full throttle here turns at least 23592 rpm (x sqrt(rho0/rho) = {1.0 / math.sqrt(k):.3f}: "
            "in denser air full throttle draws more current than the figure, so rho n^2 rises above rho0 n^2)") in ft.notes
    bare = dataclasses.replace(ru, prop=PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades))
    fb = full_throttle(_same_aircraft(ac, bare), rho, v_pol)
    r_own = (v_ref - top.rpm / ru.motor.kv) / top.current_a  # the figure's own resistance at the ESC input
    assert (fb.source, fb.rpm_source, fb.thrust_per_rotor_n) == ("table", "upper_estimate", ft.thrust_per_rotor_n)
    assert fb.rpm == pytest.approx(ru.motor.kv * (fb.v_loaded - fb.rotor_current_a * r_own), rel=1e-12) and round(fb.rpm, 1) == 25912.1
    assert floor < top.rpm * fb.v_loaded / v_ref < fb.rpm
    assert (f"{what}: 25912 rpm, an upper bound: the 25912 rpm the rotor turns at most at {fb.v_loaded:.2f} V while drawing at least the figure's 26.80 A, "
            "KV (V - I R) with the figure's own 0.1638 ohm at the ESC input, (V_ref - n_ref/KV) / I_ref at 22.2 V") in fb.notes
    m0 = dataclasses.replace(ru.motor, esc_r_ohm=0.0)
    stiff = PackModel("lipo", 6, 1000.0, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=0.0)
    st = full_throttle(Aircraft(4, dataclasses.replace(ru, motor=m0), stiff, 1000.0), rho, 22.2)
    mo = full_throttle(Aircraft(4, RotorUnit(m0, ru.prop), stiff, 1000.0), rho, 22.2)
    assert st.source == "table" and st.thrust_per_rotor_n == pytest.approx(top.thrust_g / 1000.0 * G, rel=1e-12)  # the top point, held
    assert round(mo.thrust_per_rotor_n, 4) == 20.6766 < round(top.thrust_g / 1000.0 * G * k, 4) == 21.4766  # the engine before's: the model, under k T0


# ------------------------------------------------------------------ 4d. the published maximum is measured on the build's propeller
def _kde_units(d_in: float, pitch_in: float, pol: Policy, blades: tuple[int, ...] = (2, 3)):
    """KDE's KDE6213XF-108 (catalog_data/sourced) with test-only d_in x pitch_in propeller records of the given blade counts (no
    coefficients, as a catalogue holds a propeller before calibration), each built as the engine builds a rotor unit for eCalc's 12S
    setup (its pack, controller and density). Returns ({blades: rotor unit}, eCalc's 12S aircraft, rho, nominal pack voltage, build notes
    by blades, the motor record)."""
    src = Catalogue.load_dir(ROOT / "catalog_data" / "sourced")
    kde = next(c for c in src.of(Category.MOTOR) if c.mpn == "KDE6213XF-108")
    s28, rho, v = _ecalc_aircraft(S28, pol)
    units, notes = {}, {}
    for b in blades:
        rec = Propeller(id=f"RF-PRP-T{round(d_in * 10)}-{b}", brand="Test", mpn=f"T{round(d_in * 10)}-{b}", name=f"Test-only {d_in:g}x{pitch_in:g} {b}-blade",
                        diameter_in=d_in, pitch_in=pitch_in, blades=b)
        units[b], _unc, notes[b] = build_rotor_unit(src, kde, rec, v, pol, rho, s28.rotor.motor.esc_r_ohm, s28.rotor.esc_note)
    return units, s28, rho, v, notes, kde


def test_the_published_maximum_is_measured_on_the_builds_propeller():
    """KDE's KDE6213XF-108 tables at 24.5 in (catalog_data/sourced): the 2-blade at 33.6, 42 and 50.4 V, the 3-blade at 33.6 and 42 V.
    The published maximum is the largest point measured on the build's own propeller (`published_maximum`, `table_fits_prop`): the
    2-blade's 6924 g at 50.4 V and 4405 rpm for a 24.5x8.1 2-blade build, the 3-blade's own 5981 g at 42 V and 3610 rpm for a 3-blade
    build, its matched table's top point, so one candidate. Another propeller's figure is that propeller's and bounds nothing for this
    one, so it is never taken: on eCalc's 12S pack the 3-blade build used to take the 2-blade's 6924 g scaled to its 43.836 V loaded
    pack, 5062 g, 12.4 % below its own measured 5780.4 g (5981 g held at 42 V, density-scaled), and that figure's current set the loaded
    voltage. The 2-blade build has two figures of its own: its matched 42 V table's top point, 5218 g held at 42 V below the 43.82 V
    loaded pack (5043.0 g in the setup's air), and its published 6924 g at 50.4 V scaled down to the 43.836 V pack (5062.2 g); both are
    lower bounds of the full-throttle thrust, and the larger, the published maximum's, is what the measurement proves (the weaker is
    named, never used). The table's 3850 rpm held at 42 V proves more rpm than the published 4405 rpm x V / 50.4, 3831.3 rpm; with no
    coefficients the rpm is the estimate from above of the figure that gives the thrust, KV (V - I R) with its own resistance at the
    ESC input, 3975.2 rpm. A 4-blade build has no table on its propeller: no published maximum, no full-throttle figure from these
    tables."""
    pol = Policy()
    units, s28, rho, v, _notes, kde = _kde_units(24.5, 8.1, pol, (2, 3, 4))
    tabs = [(t.prop_blades, t.voltage_v, max(q.thrust_g for q in t.points)) for t in kde.thrust_tables if abs(t.prop_diameter_in - 24.5) < 0.15]
    assert sorted(tabs) == [(2, 33.6, 3670.0), (2, 42.0, 5218.0), (2, 50.4, 6924.0), (3, 33.6, 4215.0), (3, 42.0, 5981.0)]
    for blades in (2, 3):
        assert units[blades].table is not None and (units[blades].table.prop_blades, units[blades].table.voltage_v) == (blades, 42.0) and not units[blades].prop.ct0
    two, three = units[2], units[3]
    assert (two.published_max_thrust_g, two.published_max_thrust_v, two.published_max_rpm, two.published_max_current_a) == (6924.0, 50.4, 4405.0, 20.1)
    assert (three.published_max_thrust_g, three.published_max_thrust_v, three.published_max_rpm, three.published_max_current_a) == (5981.0, 42.0, 3610.0, 19.7)
    pub3 = published_maximum(kde.thrust_tables, three.prop)
    assert pub3 is not None and (pub3[0].thrust_g, pub3[1].prop_blades, pub3[1].voltage_v) == (5981.0, 3, 42.0)
    k = rho / TABLE_RHO
    ac3 = _same_aircraft(s28, three)
    f3 = full_throttle(ac3, rho, v)
    assert (f3.source, f3.rpm_source, round(f3.v_loaded, 3)) == ("table", "upper_estimate", 43.669)
    assert f3.thrust_per_rotor_n == pytest.approx(5981.0 / 1000.0 * G * k, rel=1e-12) and f3.rotor_current_a == pytest.approx(19.7 * k, rel=1e-12)
    assert round(f3.thrust_per_rotor_n / G * 1000.0, 1) == 5780.4 and not any(n.startswith("published maximum") for n in f3.notes)  # one candidate
    assert f3.rpm == pytest.approx(3610.0 * f3.v_loaded / 42.0 * math.sqrt(1.0 / k), rel=1e-12) and round(f3.rpm, 1) == 3818.0
    # what the 2-blade's figure gave the 3-blade build before: another propeller's thrust and current
    then = three._figure_point("published", "the 2-blade's maximum", 6924.0, 20.1, None, 50.4, rho, pack_supply(ac3, v))
    assert (round(then.v, 3), round(then.thrust_n / G * 1000.0)) == (43.836, 5062) and round(1.0 - then.thrust_n / f3.thrust_per_rotor_n, 3) == 0.124
    assert len(f3.figures) == 1 and f3.figures[0].source == "table"  # its own figure only
    # the 2-blade: its matched table's top point (5218 g held at 42 V) and its published 6924 g at 50.4 V scaled down, two lower bounds
    ac2 = _same_aircraft(s28, two)
    f2 = full_throttle(ac2, rho, v)
    table2, pub2 = (next(f for f in f2.figures if f.source == src) for src in ("table", "published"))
    assert (f2.source, f2.rpm_source, f2.rpm_figure, round(f2.thrust_per_rotor_n / G * 1000.0, 1)) == ("published", "upper_estimate", "published", 5062.2)
    assert round(table2.thrust_n / G * 1000.0, 1) == 5043.0 and pub2.thrust_n == f2.thrust_per_rotor_n and (round(table2.v, 2), round(pub2.v, 3)) == (43.82, 43.836)
    assert pub2.notes[0].startswith("published maximum 6924 g, measured at 50.4 V, scaled to the 43.84 V loaded pack by (V/V_ref)^2 = 0.756")
    assert ("thrust table top point 5218 g: 5043.0 g at its 43.82 V, a weaker lower bound than published maximum 6924 g's 5062.2 g, so not the full-throttle "
            "thrust") in f2.notes
    assert (round(table2.floor, 1), round(pub2.floor, 1), round(f2.floor, 1)) == (3850.0, 3831.3, 3850.0)
    m = two.motor
    r_own = (50.4 - 4405.0 / m.kv) / 20.1  # the published figure's own resistance at the ESC input
    assert f2.rpm == pytest.approx(max(f2.floor, m.kv * (f2.v_loaded - pub2.current_a * r_own)), rel=1e-12) and round(f2.rpm, 1) == 3975.2
    # a 4-blade: no table measured on its propeller
    four = units[4]
    assert four.table is None and four.published_max_thrust_g is None and not four.prop.ct0 and published_maximum(kde.thrust_tables, four.prop) is None
    f4 = full_throttle(_same_aircraft(s28, four), rho, v)
    assert (f4.source, f4.thrust_per_rotor_n) == ("none", 0.0)


def test_a_propeller_no_figure_was_measured_on_is_skipped_by_the_search():
    """A propeller no table of the motor was measured on, without coefficients, has no full-throttle figure (the published maximum is
    the build's own propeller's): test-only variant of the synthetic catalogue, the S1404's tables stating two blades and the 3-inch
    three-blade propeller without ct0 and cp0. The search's quick screen reads zero thrust, skips the motor and propeller with the
    reason (no heavier pack lifts more, so it tries none) and goes on to the other combinations; the request is answered, never
    stopped on the screen's own figure."""
    cat = synthetic_catalogue()
    for t in cat.get("RF-MOT-S1404").thrust_tables:
        t.prop_blades = 2
    prop = cat.get("RF-PRP-S3025")
    prop.ct0 = prop.cp0 = None
    for k in ("ct0", "cp0"):
        prop.provenance.pop(k, None)
    pol = Policy()
    req = RequirementSet(control_system="radio_fpv", prop_size_in=3, wind="calm")
    sel = Selection(layout="quad", rotors=4, motor=cat.get("RF-MOT-S1404"), prop=prop, battery=cat.get("RF-BAT-S4S850"), esc=None, fc=None,
                    stack=cat.get("RF-STK-SF405M-35"))
    ac = assemble(cat, sel, req, pol, air_density(0.0, 25.0)).aircraft
    assert ac.rotor.table is None and ac.rotor.published_max_thrust_g is None and not ac.rotor.prop.ct0 and screen_thrust_n(ac, pol, 1.2) == 0.0
    cands, skipped = enumerate_candidates(cat, pol, req, seed=Engine(cat, pol).run_meta(req, pol).seed)
    reason = "quad 3 in Synthetic 1404 3800KV: no thrust figure in the catalogue for this propeller"
    assert reason in skipped and not any(c.sel.motor_spec.id == "RF-MOT-S1404" and c.sel.prop.id == "RF-PRP-S3025" for c in cands)
    assert isinstance(Engine(cat, pol).build(req), (Build, Refusal))


def test_a_held_maximum_of_the_builds_propeller_gives_a_lower_bound_and_bounds_the_models_rpm():
    """KDE6213XF-108 at 30.5 in: the 2-blade at 25.2, 33.6 and 42 V, the 3-blade at 25.2 and 33.6 V only. On eCalc's 12S pack a 30.5x9.7
    3-blade build (test-only record) matches no table near 44.4 V, so its coefficients are calibrated from its own 25.2 V table, and
    its published maximum is its own 33.6 V point, 6490 g at 2495 rpm and 25.5 A (it took the 2-blade's 8171 g at 42 V before). Below
    the 43.454 V loaded pack it is held at 33.6 V and, in the setup's air, density-scaled: 6272.3 g, a lower bound, and its 2495 rpm a
    lower bound of the rpm. Above its own voltage the rpm rises less than the voltage, so the figure also bounds the rpm from above:
    2495 rpm x V / 33.6 x sqrt(rho0 / rho) = 3282.2 rpm at the 43.454 V pack under its current. The coefficient model's own point on the
    same supply (its coefficients come from the 25.2 V table: it lifts 11275 g there, so the figure gives the thrust) turns 3426.5 rpm,
    faster than the measurement allows, so the rpm is that estimate from above, min(upper, max(model, floor)) (rpm_source
    'upper_estimate'). The 2-blade build's own 42 V table carries the 2-blade's maximum: held, no coefficients, so an upper estimate,
    3075 rpm x V / 42 x sqrt(rho0 / rho) = 3225.7 rpm."""
    pol = Policy()
    units, s28, rho, v, notes, _kde = _kde_units(30.5, 9.7, pol)
    three, two = units[3], units[2]
    assert three.table is None and notes[3] == ["prop coefficients calibrated from the motor's 25.2 V table"] and three.prop.ct0 and three.prop.cp0
    assert (three.published_max_thrust_g, three.published_max_thrust_v, three.published_max_rpm, three.published_max_current_a) == (6490.0, 33.6, 2495.0, 25.5)
    ac3 = _same_aircraft(s28, three)
    f3 = full_throttle(ac3, rho, v)
    alone = _alone(ac3, three, rho, v)
    k = rho / TABLE_RHO
    assert (f3.source, f3.rpm_source, f3.rpm_figure, round(f3.v_loaded, 3)) == ("published", "upper_estimate", "published", 43.454)
    assert f3.thrust_per_rotor_n == pytest.approx(6490.0 / 1000.0 * G * k, rel=1e-12) and f3.rotor_current_a == pytest.approx(25.5 * k, rel=1e-12)
    assert round(f3.thrust_per_rotor_n / G * 1000.0, 1) == 6272.3 and alone.thrust_per_rotor_n > f3.thrust_per_rotor_n
    assert f3.rpm == pytest.approx(2495.0 * f3.v_loaded / 33.6 * math.sqrt(1.0 / k), rel=1e-12) and round(f3.rpm, 1) == 3282.2
    assert f3.floor == 2495.0 < f3.rpm < alone.rpm and round(alone.rpm, 1) == 3426.5 and round(alone.thrust_per_rotor_n / G * 1000.0) == 11275
    assert "published maximum 6490 g, measured at 33.6 V, below the 43.45 V loaded pack: held at 33.6 V, never scaled up" in f3.notes
    assert "published maximum 6490 g: its own 2495 rpm, as measured; that is its rpm in the bench's air at 33.6 V, so full throttle here turns at least 2495 rpm" in f3.notes
    assert ("published maximum 6490 g: the coefficient model's own point on this supply (11275 g at 42.413 V loaded) turns 3426 rpm, above the 3282 rpm "
            "the estimate from above allows, so that estimate") in f3.notes
    assert any(n.startswith("published maximum 6490 g: 3282 rpm, an upper estimate: the figure's 2495 rpm at 33.6 V x V/V_ref = 1.293 x sqrt(rho0/rho) = 1.017")
               for n in f3.notes)
    assert two.table is not None and (two.published_max_thrust_g, two.published_max_thrust_v) == (8171.0, 42.0) and not two.prop.ct0
    assert (two.table.prop_blades, two.table.voltage_v) == (2, 42.0)
    f2 = full_throttle(_same_aircraft(s28, two), rho, v)
    assert (f2.source, f2.rpm_source) == ("table", "upper_estimate") and f2.rpm == pytest.approx(3075.0 * f2.v_loaded / 42.0 * math.sqrt(1.0 / k), rel=1e-12)
    assert round(f2.rpm, 1) == 3225.7
    assert any(n.startswith("thrust table top point 8171 g, measured at 42 V, below the 43.31 V loaded pack: held at 42 V, never scaled up") for n in f2.notes)


# ------------------------------------------------------------------ 5. the ESC resistance: the record, else eCalc's class
def _esc_with(resistance: float | None, sourced: bool) -> ESC:
    prov_fields = ["channels", "cont_current_a", "burst_current_a", "cells_min", "cells_max", "protocols", "mass_g"] + (["resistance_ohm"] if sourced and resistance else [])
    return ESC(id="RF-ESC-SRES40", brand="Synthetic", mpn="RES40", name="Synthetic 40 A ESC with a stated resistance", channels=1, cont_current_a=40,
               burst_current_a=50, cells_min=3, cells_max=6, protocols=["DShot600"], mass_g=8, resistance_ohm=resistance,
               provenance={f: FieldProvenance(source_id=SRC.id, derivation=Derivation.STATED) for f in prov_fields})


def test_the_esc_resistance_comes_from_the_record_else_the_class_table_named_in_the_notes(cat, engine):
    """A sourced record's own resistance first; else eCalc's class for the ESC's continuous rating (the largest class at or below it,
    the smallest below every class); the note names which. A record whose resistance carries no source is not sourced, never enters a
    build, and alone would fall to the class table. The build states the source in its notes."""
    classes = Policy().esc_resistance_by_class
    assert [esc_class_resistance(classes, a) for a in (20, 35, 50, 65, 5, 400)] == [(0.01, 20.0), (0.008, 30.0), (0.005, 50.0), (0.0045, 60.0), (0.015, 10.0), (0.001, 250.0)]
    assert esc_class_resistance(classes, None) is None and esc_class_resistance(classes, 0.0) is None and esc_class_resistance([], 30.0) is None
    pol = Policy()
    base = dict(layout="quad", rotors=4, motor=cat.get("RF-MOT-S2306"), prop=cat.get("RF-PRP-S5146"), battery=cat.get("RF-BAT-S6S1300"))
    r, note = esc_resistance(cat, Selection(**base, esc=cat.get("RF-ESC-S40"), fc=cat.get("RF-FC-SF405")), pol)
    assert (r, note) == (0.006, "ESC resistance 0.006 ohm: eCalc's class 'max 40A' for a 40 A ESC (policy esc_resistance_by_class)")
    r, note = esc_resistance(cat, Selection(**base, esc=None, fc=None, stack=cat.get("RF-STK-SF405-50")), pol)
    assert (r, note) == (0.005, "ESC resistance 0.005 ohm: eCalc's class 'max 50A' for a 50 A ESC (policy esc_resistance_by_class)")
    own = Catalogue()
    own.add_source(SRC)
    stated = _esc_with(0.0021, True)
    own.add_component(stated)
    assert own.is_sourced(stated) and own.of(stated.category) == [stated]
    assert esc_resistance(own, Selection(**base, esc=stated, fc=None), pol) == (0.0021, "ESC resistance 0.0021 ohm from the record of Synthetic 40 A ESC with a stated resistance")
    own.remove_component(stated.id)
    unsourced = _esc_with(0.0021, False)  # the resistance carries no provenance
    own.add_component(unsourced)
    assert not own.is_sourced(unsourced) and own.of(unsourced.category) == [] and unsourced.unsourced_fields(own.publisher_of) == ["resistance_ohm"]
    r, note = esc_resistance(own, Selection(**base, esc=unsourced, fc=None), pol)
    assert r == 0.006 and "class 'max 40A'" in note
    bare = _esc_with(None, False).model_copy(update={"cont_current_a": 0.0})
    assert esc_resistance(cat, Selection(**base, esc=bare, fc=None), pol) == (0.0, "Synthetic 40 A ESC with a stated resistance states no current rating: no ESC class, no ESC loss")
    asm = assemble(cat, Selection(**base, esc=cat.get("RF-ESC-S40"), fc=cat.get("RF-FC-SF405")), RequirementSet(control_system="radio_fpv", prop_size_in=5), pol, 1.225)
    assert asm.aircraft.rotor.motor.esc_r_ohm == 0.006 and "class 'max 40A'" in asm.aircraft.rotor.esc_note
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert isinstance(b, Build)
    assert any(n.startswith("ESC resistance ") and "(policy esc_resistance_by_class)" in n for n in b.performance.notes)


def test_hover_takes_the_esc_loss_as_i2r_and_the_fallback_none_of_its_own():
    """eCalc's 4S s08 setup at its hover (KDE2315XF-965: KV 965, Rm 0.102 ohm, Io 0.5 A; UIUC's APC SF 8x3.8; eCalc's 'max 20A' controller,
    0.01 ohm): the ESC loss is I^2 R at the motor current, the pack power is the motor's electrical power plus it, and the throttle covers
    the ESC's drop. Without Rm and Io the policy's fallback efficiency is motor and ESC together (its meaning), so no ESC loss is added."""
    pol = Policy()
    ac, rho, v = _ecalc_aircraft(S08_4S, pol)
    m = ac.rotor.motor
    st = ac.rotor.state_for_thrust(ac.takeoff_mass_g / 1000.0 * G / ac.rotors, rho, v)
    assert st.mode == "model" and st.rpm and st.shaft_w
    i = m.current_for_torque(st.shaft_w / (st.rpm * 2.0 * math.pi / 60.0))
    v_m = m.back_emf(st.rpm) + i * m.rm_ohm
    assert st.pack_w == pytest.approx(v_m * i + i * i * 0.01, rel=1e-12) and st.duty == pytest.approx((v_m + i * 0.01) / v, rel=1e-12)
    assert f"ESC loss {i * i * 0.01:.2f} W per rotor: I^2 R at {i:.1f} A through the ESC's 0.0100 ohm" in st.notes
    fb = MotorModel(kv=m.kv, electrical_efficiency_fallback=pol.electrical_efficiency_fallback, esc_r_ohm=0.01).operating_point(st.rpm, st.shaft_w, v)
    assert fb["p_esc_w"] == 0.0 and fb["p_pack_w"] == pytest.approx(st.shaft_w / pol.electrical_efficiency_fallback, rel=1e-15)
    assert "Motor + ESC efficiency" in Policy.model_fields["electrical_efficiency_fallback"].description


def test_the_fallback_paths_pack_power_is_the_shaft_power_over_the_policy_efficiency_alone(cat):
    """PHY-016, the ESC loss counted once. A motor that states no Rm and Io takes the fallback path, where the policy's
    electrical_efficiency_fallback is one value for motor and ESC together (its meaning says so). Its pack power is the shaft power
    over that value alone, with no ESC loss of its own whatever the ESC's resistance: per rotor (`RotorUnit.state_for_thrust` on a
    test-only variant of the synthetic S2306 with no Rm, Io or table, behind the 40 A ESC's eCalc class resistance and behind none) and
    for the aircraft at hover (`hover_state`: rotors x that plus the continuous loads). The model path, with Rm and Io, adds I^2 R_esc
    once (`test_hover_takes_the_esc_loss_as_i2r_and_the_fallback_none_of_its_own`)."""
    pol = Policy()
    eff = pol.electrical_efficiency_fallback
    assert "motor and ESC together" in Policy.model_fields["electrical_efficiency_fallback"].description
    bare = cat.get("RF-MOT-S2306").model_copy(update={"rm_ohm": None, "io_a": None, "thrust_tables": []})
    prop = cat.get("RF-PRP-S5146")
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    rho = air_density(req.altitude_m, req.temperature_c)
    sel = Selection(layout="quad", rotors=4, motor=bare, prop=prop, battery=cat.get("RF-BAT-S6S1300"), esc=cat.get("RF-ESC-S40"), fc=cat.get("RF-FC-SF405"))
    ac = assemble(cat, sel, req, pol, rho).aircraft
    ru = ac.rotor
    assert not ru.motor.has_dc_model and ru.table is None and ru.motor.esc_r_ohm == 0.006 and ru.motor.electrical_efficiency_fallback == eff
    t_per = ac.takeoff_mass_g / 1000.0 * G / ac.rotors
    shaft = ru.prop.shaft_power(t_per, rho)
    st = ru.state_for_thrust(t_per, rho, ac.pack.v_nom)
    assert st.mode == "fallback" and st.shaft_w == shaft and st.pack_w == shaft / eff
    assert "motor Rm/Io unknown: fallback electrical efficiency used (motor and ESC together, so no separate ESC loss)" in st.notes
    assert not any(n.startswith("ESC loss") for n in st.notes)
    no_esc = dataclasses.replace(ru, motor=dataclasses.replace(ru.motor, esc_r_ohm=0.0))
    assert no_esc.state_for_thrust(t_per, rho, ac.pack.v_nom).pack_w == st.pack_w  # the ESC's resistance plays no part on this path
    hs = hover_state(ac, rho)
    assert ac.continuous_w > 0 and hs.mode == "fallback" and hs.pack_w == st.pack_w * ac.rotors + ac.continuous_w
    assert hs.pack_w == pytest.approx(ac.rotors * shaft / eff + ac.continuous_w, rel=1e-15)


def test_the_policy_classes_are_the_values_ecalc_filled_in():
    """Every class of `esc_resistance_by_class` is the resistance eCalc's calculator filled in for that generic controller type: from the
    saved calculations (their inputs.esc) or from the settled rows of the controller-type read; where both give a class they agree;
    every class read either way is in the table, except 300 A, which no settled read gives."""
    calc: dict[float, set[float]] = {}
    for p in ECALC_DIR.glob("*.json"):
        e = (json.loads(p.read_text(encoding="utf-8")).get("inputs") or {}).get("esc") or {}
        if str(e.get("type", "")).startswith("max "):
            calc.setdefault(float(e["cont_current_a"]), set()).add(float(e["ri_ohm"]))
    read = json.loads(CONTROLLERS.read_text(encoding="utf-8"))
    assert read["source"]["derivation"] == "read_calculator" and read["generic"] == 15 and read["options"] == 321
    settled = {float(c["current_class_a"]): float(c["ri_ohm"]) for c in read["classes"] if c["settled"]}
    assert all(c["cont_current_a"] == c["current_class_a"] for c in read["classes"] if c["settled"])
    table = {float(c): float(r) for c, r in Policy().esc_resistance_by_class}
    for cls, ohms in table.items():
        assert calc.get(cls) == {ohms} or settled.get(cls) == ohms, cls
        if cls in calc and cls in settled:
            assert calc[cls] == {settled[cls]}, cls
    assert set(table) == set(calc) | set(settled) and 300.0 not in table
    assert sorted(calc) == [10.0, 20.0, 30.0, 40.0, 60.0, 80.0, 100.0, 120.0] and sorted(settled) == [30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 150.0, 200.0, 250.0]


# ------------------------------------------------------------------ 6. the solved point is self-consistent
def test_the_full_throttle_point_is_solved_self_consistently():
    """On eCalc's 4S s08 setup: the pack's terminal voltage is the policy voltage less all rotors' current through the pack resistance;
    each motor sees that voltage less its own current through the ESC resistance; at the solved rpm the motor's E + I Rm equals that
    voltage and the propeller's torque sets I; the thrust is the propeller's at that rpm."""
    pol = Policy()
    ac, rho, v = _ecalc_aircraft(S08_4S, pol)
    ft = full_throttle(ac, rho, twr_voltage(ac, pol))
    m, p = ac.rotor.motor, ac.rotor.prop
    i = ft.rotor_current_a
    assert ft.v_policy == v and ft.r_pack_ohm == ac.pack.r_pack_ohm == pytest.approx(4 * 0.0059) and ft.esc_r_ohm == m.esc_r_ohm == 0.01
    assert ft.pack_current_a == pytest.approx(4 * i, rel=1e-15) and ft.v_loaded == pytest.approx(v - ft.r_pack_ohm * ft.pack_current_a, rel=1e-12)
    assert ft.v_motor == pytest.approx(ft.v_loaded - i * 0.01, rel=1e-15)
    assert m.back_emf(ft.rpm) + i * m.rm_ohm == pytest.approx(ft.v_motor, rel=1e-9)
    assert i == pytest.approx(m.current_for_torque(p.torque_at_rps(ft.rpm / 60.0, rho)), rel=1e-12)
    assert ft.thrust_per_rotor_n == pytest.approx(p.thrust_at_rps(ft.rpm / 60.0, rho), rel=1e-15)
    stiff = full_throttle(_stiff(ac), rho, v)
    assert stiff.v_loaded == v and stiff.thrust_per_rotor_n > ft.thrust_per_rotor_n  # sag and the ESC only take thrust away


def test_the_pack_supply_carries_the_continuous_load_and_its_power_limit():
    """V = v - R (N i + P_c / V), the upper root; no resistance gives v; past the pack's maximum power the voltage at that maximum."""
    pol = Policy()
    pack = PackModel("lipo", 6, 1300.0, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=4.0)
    ac = Aircraft(4, RotorUnit(MotorModel(kv=1755), PropModel(5.1, 4.6, 3)), pack, 700.0, avionics_w=8.0, compute_w=4.0)
    sup = pack_supply(ac, 22.2)
    r = pack.r_pack_ohm
    for i in (0.0, 10.0, 30.0):
        vv = sup(i)
        assert vv == pytest.approx(22.2 - r * (4 * i + 12.0 / vv), rel=1e-12) and vv < 22.2
    assert sup(10.0) > sup(30.0)
    i_limit = (22.2 - 1.0) / (4 * r)  # leaves 1 V of v - R N i, less than the 2 sqrt(R P_c) the continuous load needs
    assert 2.0 * math.sqrt(r * 12.0) > 1.0 and sup(i_limit) == pytest.approx(0.5, rel=1e-12)  # the voltage at the pack's maximum power
    assert sup(22.2 / (4 * r) + 1.0) == 0.0  # beyond the short-circuit current
    assert pack_supply(_stiff(ac), 22.2)(50.0) == 22.2
    # the one law: the supply the solvers call writes physics/performance.py terminal_voltage in place, the pack leads' figure calls it
    for i in (0.0, 10.0, 30.0, i_limit, 22.2 / (4 * r) + 1.0):
        assert sup(i) == terminal_voltage(22.2, r, 4, i, 12.0), i
    assert terminal_voltage(22.2, 0.0, 4, 50.0, 12.0) == 22.2


def test_a_cold_pack_sags_more_at_full_throttle(engine):
    """The full throttle uses the pack resistance the discharge uses, the cold-pack factor included: the same aircraft at -5 C carries
    1.9 times the resistance (policy ir_temp_coeff_per_c 0.03 below 25 C), sags further at full throttle and lifts less per volt."""
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    pol = engine.effective_policy(req)
    cands, _ = enumerate_candidates(engine.cat, pol, req)
    sel = rank(cands, pol, req.objective, req.mission_class.value, req.endurance_min, req.range_km)[0].sel
    cold_req = req.model_copy(update={"temperature_c": -5.0})
    rho = air_density(0.0, -5.0)
    warm = assemble(engine.cat, sel, req, pol, rho).aircraft  # the same density: only the pack differs
    cold = assemble(engine.cat, sel, cold_req, pol, rho).aircraft
    assert cold.pack.r_pack_ohm == pytest.approx(warm.pack.r_pack_ohm * 1.9, rel=1e-12)
    fw, fc = full_throttle(warm, rho, twr_voltage(warm, pol)), full_throttle(cold, rho, twr_voltage(cold, pol))
    assert fc.r_pack_ohm == cold.pack.r_pack_ohm and fc.v_loaded < fw.v_loaded and fc.thrust_per_rotor_n < fw.thrust_per_rotor_n
    assert fc.v_policy - fc.v_loaded == pytest.approx(fc.r_pack_ohm * fc.pack_current_a, rel=1e-9)


# ------------------------------------------------------------------ 7. one operating point only as measured; part throttle off it
# inches -> in the bench's air: (thrust source, the figure's loaded voltage, its own rpm and the voltage it was measured at, its rpm
# taken to the loaded voltage, the full-throttle rpm (the coefficient model's own point on the same supply), the model alone's loaded
# voltage), on the synthetic catalogue's radio_fpv winners (calm, sea level, 25 C)
BENCH_AIR = {
    3: ("table", 13.98, 36877.1, 14.8, 34834.3, 35058.8, 13.966),
    5: ("table", 14.225, 20459.5, 14.8, 19664.9, 19668.9, 14.221),
    7: ("table", 13.505, 12071.7, 14.8, 11015.6, 11159.5, 13.459),
}
# inches -> in the request's air (25 C, 1.1839 kg/m3): (the figure's loaded voltage, the rpm (the model's own), tip Mach)
REQUEST_AIR = {3: (14.005, 35379.0, 0.4078), 5: (14.243, 19791.7, 0.3878), 7: (13.542, 11268.9, 0.3031)}


def _winner(engine, inches: int, temperature_c: float = 25.0):
    """The radio_fpv winner at `inches` (calm, sea level, temperature_c): (candidate, request, policy, density)."""
    req = RequirementSet(control_system="radio_fpv", prop_size_in=inches, wind="calm", temperature_c=temperature_c)
    pol = engine.effective_policy(req)
    cands, _ = enumerate_candidates(engine.cat, pol, req, seed=engine.run_meta(req, pol).seed)
    best = rank(cands, pol, req.objective, req.mission_class.value, req.endurance_min, req.range_km)[0]
    return best, req, pol, air_density(req.altitude_m, req.temperature_c)


def _figure(ru: RotorUnit, src: str) -> tuple[float, float, float, float]:
    """The measured figure that gives the thrust: the matched table's top point, or the published maximum. (thrust g, current A, rpm,
    the voltage it was measured at)."""
    if src == "table":
        top = max(ru.table.points, key=lambda q: q.thrust_g)
        return top.thrust_g, top.current_a, top.rpm, top.voltage_v or ru.table.voltage_v
    return ru.published_max_thrust_g, ru.published_max_current_a, ru.published_max_rpm, ru.published_max_thrust_v


def test_below_its_own_voltage_the_figure_is_part_throttle_and_the_model_gives_the_rpm(engine):
    """The 3-, 5- and 7-inch radio_fpv winners, all on 4S, take their full-throttle thrust from a figure measured above the loaded
    voltage, the matched 14.8 V table's top point, while the coefficient model with the DC motor exists; on the 5 and 7 in the published
    maximum, the 6S table's top scaled down to the 4S pack, is a weaker lower bound and is named as one. In the bench's own air the figure is
    taken to the loaded voltage, thrust and current by (V / V_ref)^2 and its rpm with them by V / V_ref, and that is a part-throttle
    point, as the motor's voltage equation shows: the figure stands for the rotor at the ESC input, so its own resistance there is
    R = (V_ref - n_ref / KV) / I_ref (the motor's Rm, as stated to 0.1 mOhm: the synthetic tables have no ESC), and at the scaled rpm
    and current the rotor needs E + I R, less than the loaded voltage even with the build's ESC added, so full duty spins it faster
    (its I R drop falls with I ~ V^2). The figure's thrust, current and rpm (34834.3, 19664.9 and 11015.6 rpm) are lower bounds and the
    loaded voltage an upper bound; the rpm is the coefficient model's own point on the same supply, 35058.8, 19668.9 and 11159.5 rpm
    (rpm_source 'model'), 0.6, 0.02 and 1.3 % faster, where the model lifts more and draws more, at least the floor and within the
    estimate from above."""
    for inches, (src, v_loaded, fig_rpm, v_ref, fig_at_v, rpm, v_model) in BENCH_AIR.items():
        best, _req, pol, _rho = _winner(engine, inches)
        ac = best.asm.aircraft
        ru, m, p, v_pol = ac.rotor, ac.rotor.motor, ac.rotor.prop, twr_voltage(ac, pol)
        ft = full_throttle(ac, TABLE_RHO, v_pol)
        assert (ft.source, ft.rpm_source, round(ft.v_loaded, 3), round(ft.rpm, 1)) == (src, "model", v_loaded, rpm), inches
        assert m.esc_r_ohm > 0 and ac.pack.r_pack_ohm > 0 and m.has_dc_model and p.ct0 and p.cp0  # the coefficient model exists, and loses
        t_g, i_a, n_fig, v_fig = _figure(ru, src)
        assert (round(n_fig, 1), round(v_fig, 3)) == (fig_rpm, v_ref) and ft.v_loaded < v_fig
        r = ft.v_loaded / v_fig
        n_pt, i_pt = n_fig * r, i_a * r**2
        assert ft.thrust_per_rotor_n == pytest.approx(t_g / 1000.0 * G * r**2, rel=1e-12) and ft.rotor_current_a == pytest.approx(i_pt, rel=1e-12)
        assert ft.v_loaded == pytest.approx(pack_supply(ac, v_pol)(ft.rotor_current_a), rel=1e-12) and round(n_pt, 1) == fig_at_v
        r_own = (v_fig - n_fig / m.kv) / i_a  # the figure's own resistance at the ESC input
        assert r_own == pytest.approx(m.rm_ohm, abs=5e-5)
        assert m.back_emf(n_pt) + i_pt * (r_own + m.esc_r_ohm) < ft.v_loaded  # part throttle: full duty spins the motor faster
        alone = full_throttle(_same_aircraft(ac, RotorUnit(m, p)), TABLE_RHO, v_pol)
        assert (alone.source, alone.rpm_source, round(alone.v_loaded, 3)) == ("model", "model", v_model) and alone.rpm == ft.rpm > n_pt
        assert alone.thrust_per_rotor_n > ft.thrust_per_rotor_n and alone.pack_current_a > ft.pack_current_a  # lower bounds, both
        assert round(ft.rpm / n_pt - 1.0, 4) == {3: 0.0064, 5: 0.0002, 7: 0.0131}[inches]
        what = f"thrust table top point {t_g:g} g" if src == "table" else f"published maximum {t_g:g} g"
        assert (f"{what}: its own {n_fig:g} rpm, scaled by V/V_ref = {r:.3f} to {n_pt:.0f} rpm with its thrust (thrust ~ rpm^2 at a fixed propeller); "
                f"that is a part-throttle rpm at the loaded pack, so full throttle here turns at least {n_pt:.0f} rpm") in ft.notes
        assert any(n.startswith(f"{what}: its thrust is a lower bound of the full-throttle thrust here") for n in ft.notes)
        assert any(n.startswith(f"{what}: full-throttle rpm {ft.rpm:.0f}, the coefficient model's own point on this supply ({alone.thrust_per_rotor_n / G * 1000.0:.0f} g "
                                f"at {alone.v_loaded:.3f} V loaded), at least the {ft.floor:.0f} rpm the figures prove and within the ") for n in ft.notes), inches
        weaker = [f for f in ft.figures if f is not next(g for g in ft.figures if g.source == src)]
        assert [f.source for f in weaker] == ([] if inches == 3 else ["published"]) and all(f.thrust_n < ft.thrust_per_rotor_n for f in weaker)
        assert all(any(n.startswith(f"{f.what}: {f.thrust_n / G * 1000.0:.1f} g at its {f.v:.2f} V, a weaker lower bound than {what}'s") for n in ft.notes) for f in weaker)


def test_off_the_benchs_density_the_figure_is_a_lower_bound_and_the_model_gives_the_rpm(engine):
    """The same winners in the request's air (25 C, 1.1839 kg/m3, thinner than the bench's): the figure, density-scaled at its own rpm,
    is part throttle there. Its own rpm lifts its thrust in that air (the synthetic table being the model's point at 1.225 kg/m3, x
    TABLE_RHO / 1.225), the coefficient model's own point on the same supply turns faster and lifts more, so the figure's thrust and
    current are lower bounds and the rpm is the model's: 35379.0, 19791.7 and 11268.9 rpm, Mach 0.4078, 0.3878 and 0.3031, where the
    figure's own rpm read 0.4022, 0.3858 and 0.2971 (-1.4, -0.5 and -2.0 %). The candidate's tip Mach and its proof read the point at
    full charge with the cruise airspeed on the advancing tip (PHY-029), above both."""
    for inches, (v_loaded, rpm, tip) in REQUEST_AIR.items():
        best, req, pol, rho = _winner(engine, inches)
        ac = best.asm.aircraft
        ru, m, p, v_pol = ac.rotor, ac.rotor.motor, ac.rotor.prop, twr_voltage(ac, pol)
        src = BENCH_AIR[inches][0]
        ft = full_throttle(ac, rho, v_pol)
        alone = full_throttle(_same_aircraft(ac, RotorUnit(m, p)), rho, v_pol)
        assert (ft.source, ft.rpm_source, round(ft.v_loaded, 3), round(ft.rpm, 1)) == (src, "model", v_loaded, rpm) and ft.rpm == alone.rpm, inches
        t_g, i_a, n_fig, v_fig = _figure(ru, src)
        r, k = ft.v_loaded / v_fig, rho / TABLE_RHO
        assert ft.thrust_per_rotor_n == pytest.approx(t_g / 1000.0 * G * k * r**2, rel=1e-12) and ft.rotor_current_a == pytest.approx(i_a * k * r**2, rel=1e-12)
        assert p.thrust_at_rps(n_fig * r / 60.0, rho) == pytest.approx(ft.thrust_per_rotor_n / BENCH_MOVED, rel=1e-12)  # the figure's own rpm: part throttle here
        assert alone.thrust_per_rotor_n > ft.thrust_per_rotor_n and alone.rotor_current_a > ft.rotor_current_a and alone.rpm > n_fig * r
        what = f"thrust table top point {t_g:g} g" if src == "table" else f"published maximum {t_g:g} g"
        assert any(n.startswith(f"{what}: its thrust is a lower bound of the full-throttle thrust here") for n in ft.notes)
        a = speed_of_sound_ms(req.temperature_c)
        assert best.full_throttle.rpm == ft.rpm and round(math.pi * p.diameter_m * ft.rpm / 60.0 / a, 4) == tip  # the policy-voltage point's Mach
        assert round(1.0 - n_fig * r / ft.rpm, 3) == {3: 0.014, 5: 0.005, 7: 0.020}[inches]
        assert round(math.pi * p.diameter_m * n_fig * r / 60.0 / a, 4) == {3: 0.4022, 5: 0.3858, 7: 0.2971}[inches]
        mach, words = _tip_expected(ac, req, pol, rho, best.cruise_speed_ms)  # the tip reads full charge and the cruise airspeed (PHY-029)
        assert best.tip_mach == pytest.approx(mach, rel=1e-12) and best.tip_mach > tip and best.tip_mach_source == "model"
        assert next(x for x in best.proofs if x.interface == "Propeller tip speed").chosen == words


def test_standard_air_is_the_benchs_and_near_it_the_rpm_is_the_models_own(engine, cat):
    """ISA standard air at sea level (15 C) is the bench's air to the bit: the atmosphere model's air_density(0, 15) is the density a
    published table is taken at (TABLE_RHO, atmosphere RHO_SEA_LEVEL) and the policy's sea-level density, saved and in code, so a build
    there scales nothing by the density and no note names a density branch. The 5- and 7-inch radio_fpv winners at 15 C (the 5-inch's
    4S 1500 mAh LiPo and the 7-inch's 4S 850 mAh LiPo, each the top score among aircraft of its size, DECISIONS.md section 5) take their
    thrust from their 14.8 V tables' top points, measured above the loaded voltage, part throttle there, and the rpm is
    the coefficient model's own point on the same supply, 19479.1 and 10943.6 rpm, the 5-inch's Mach 0.3883 (its tip-Mach proof reads
    the point at full charge with the cruise airspeed, PHY-029). Near the bench's density
    the rpm stays the model's own, continuous through rho0, with no switch to an estimate: the S2306 build on 6S with its 22.2 V table
    (part throttle below 22.2 V) and with only its 14.8 V table (held below the loaded pack) reads the model's rpm at 1.20, 1.2249,
    rho0, 1.2251 and 1.25 kg/m3, each density's own, the same for both figures."""
    pol = Policy()
    saved = Policy.load(ROOT / "catalog_data" / "policy" / "default.json")
    assert air_density(0.0, 15.0) == RHO_SEA_LEVEL == TABLE_RHO == pol.air_density_sea_level == saved.air_density_sea_level
    for inches, src, rpm in ((5, "table", 19479.1), (7, "table", 10943.6)):
        best, _req, p, rho = _winner(engine, inches, 15.0)
        assert rho == TABLE_RHO
        ac = best.asm.aircraft
        ft = full_throttle(ac, rho, twr_voltage(ac, p))
        alone = full_throttle(_same_aircraft(ac, RotorUnit(ac.rotor.motor, ac.rotor.prop)), rho, twr_voltage(ac, p))
        assert (ft.source, ft.rpm_source, round(ft.rpm, 1)) == (src, "model", rpm) and ft.rpm == alone.rpm and best.full_throttle.rpm == ft.rpm, inches
        assert not any("thinner than the bench's" in n or "denser than the bench's" in n for n in ft.notes), inches
        if inches == 5:
            tip = next(x for x in best.proofs if x.interface == "Propeller tip speed")
            assert round(math.pi * ac.rotor.prop.diameter_m * ft.rpm / 60.0 / speed_of_sound_ms(15.0), 4) == 0.3883  # the policy-voltage point's Mach
            mach, words = _tip_expected(ac, _req, p, rho, best.cruise_speed_ms)  # what the tip reads: full charge and the cruise airspeed (PHY-029)
            assert best.tip_mach == pytest.approx(mach, rel=1e-12) and (best.tip_mach_source, tip.chosen, tip.state) == ("model", words, ProofState.OK)
            assert best.sel.battery.id == "RF-BAT-S4S1500" and not best.tie  # the top score outright among aircraft of its size
    rpms = {1.20: 26716.0, 1.2249: 26588.2, TABLE_RHO: 26587.6, 1.2251: 26587.2, 1.25: 26461.5}
    for only in (False, True):
        asm, _req, _rho = _s2306_build(cat, pol, only_14v8=only)
        ac = asm.aircraft
        v_pol = twr_voltage(ac, pol)
        for rho, rpm in rpms.items():
            ft, alone = full_throttle(ac, rho, v_pol), _alone(ac, ac.rotor, rho, v_pol)
            assert (ft.source, ft.rpm_source, round(ft.rpm, 1)) == ("published" if only else "table", "model", rpm) and ft.rpm == alone.rpm, (only, rho)


def test_used_as_measured_the_figure_is_one_operating_point_and_its_bounds_meet_it():
    """Only used as measured, at its own voltage and the bench's density, is a measured figure one operating point: T-Motor's 28x9.2
    top point on a stiff 47 V supply in the bench's air gives 9122 g at 31.11 A and its own 3673 rpm (rpm_source 'table'), and no note
    claims a bound. A step off it the figure is a bound, and the rpm, an estimate from above, meets the figure's own as the condition
    reaches it: 0.01 V below (part throttle: the most the rotor turns there with the figure's own 0.3301 ohm at the ESC input, which at
    47 V is the figure's own rpm), 0.01 V above (held at 47 V: the figure's rpm x V / 47) and 1e-6 kg/m3 either side (thinner: x
    sqrt(rho0 / rho); denser: held at the bench's density), each within 0.8 rpm of 3673 and the thrust within 0.05 %."""
    pol = Policy()
    ac, _rho, _v = _ecalc_aircraft(S28, pol)
    st = _stiff(ac)
    at = full_throttle(st, TABLE_RHO, 47.0)
    assert (at.source, at.rpm_source, at.rpm, at.v_loaded) == ("table", "table", 3673.0, 47.0)
    assert at.thrust_per_rotor_n == pytest.approx(9122.0 / 1000.0 * G, rel=1e-12) and at.rotor_current_a == pytest.approx(31.11, rel=1e-12)
    assert "thrust table top point 9122 g, measured at 47 V, the loaded pack's voltage: used as measured" in at.notes
    assert "thrust table top point 9122 g: its own 3673 rpm, as measured" in at.notes and not any("bound" in n or "estimate" in n for n in at.notes)
    steps = {(46.99, TABLE_RHO): 3672.437, (47.01, TABLE_RHO): 3673.781, (47.0, TABLE_RHO - 1e-6): 3673.001, (47.0, TABLE_RHO + 1e-6): 3673.0}
    for (v, rho), rpm in steps.items():
        off = full_throttle(st, rho, v)
        assert (off.source, off.rpm_source, round(off.rpm, 3)) == ("table", "upper_estimate", rpm), (v, rho)
        assert any(n.startswith("thrust table top point 9122 g: its thrust is a lower bound") for n in off.notes), (v, rho)
        assert abs(off.rpm - at.rpm) < 0.8 and abs(off.thrust_per_rotor_n / at.thrust_per_rotor_n - 1.0) < 5e-4, (v, rho)


def test_a_figure_without_an_rpm_takes_the_propellers_then_an_estimate_the_note_names(engine):
    """The 3-inch radio_fpv winner's rotor with rpm taken out of its table (test-only variants of the synthetic table). On the winner's
    pack the figure, measured above the loaded voltage, is part throttle, and its rpm there, a lower bound, comes from where the
    propeller's thrust coefficient lifts the point's thrust in the bench's air (the note says so): the full-throttle rpm is the
    coefficient model's own, 35058.8 rpm, as with the table's rpm. Without a thrust coefficient (so without the model) the figure's rpm
    comes from where the thrust coefficient of the table's highest-rpm point lifts it (thrust ~ rpm^2 at a fixed propeller), an
    estimate named so, and the full-throttle rpm is the most the rotor turns at the loaded voltage drawing at least the figure's
    current, 35847.5 rpm; with no rpm in the table either, the motor's no-load estimate ('fallback'). Used as measured, on a stiff 14.8
    V supply in the bench's air with no coefficient model (a propeller with ct0 alone, or none), the figure is one operating point and
    the rpm is that rpm itself, with its own source, which the tip-Mach proof names: 'propeller' (the figure's own rpm x sqrt(1.225 /
    rho0), the table being the model's point at 1.225 kg/m3) and 'table_estimate' (on this table, whose points share one coefficient,
    the figure's own rpm, where the table's highest rpm, a lower point's, fell 7.7 % short). In the request's air the same, with the
    model's 35379.0 rpm and the most the rotor turns there, 36461.3 rpm. Thrust, current and voltage stay the figure's throughout."""
    best, req, pol, rho = _winner(engine, 3)
    ac = best.asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    ft0 = full_throttle(ac, TABLE_RHO, v_pol)
    assert (ft0.source, ft0.rpm_source) == ("table", "model") and ru.table is not None
    top = max(ru.table.points, key=lambda q: q.thrust_g)
    what = "thrust table top point 350 g"

    def variant_aircraft(table: ThrustTable, prop: PropModel, on: Aircraft = ac) -> Aircraft:
        return _same_aircraft(on, RotorUnit(ru.motor, prop, table=table))

    def variant(table: ThrustTable, prop: PropModel, at: float, on: Aircraft = ac, v: float = v_pol):
        return full_throttle(variant_aircraft(table, prop, on), at, v)

    no_rpm, top_only = ru.table.model_copy(deep=True), ru.table.model_copy(deep=True)
    for q in no_rpm.points:
        q.rpm = None
    max(top_only.points, key=lambda q: q.thrust_g).rpm = None
    bare = PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades)  # no coefficients
    ct_only = PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades, ct0=ru.prop.ct0)  # a thrust coefficient, no power coefficient: no model
    hi = max((q for q in top_only.points if q.rpm), key=lambda q: q.rpm)
    # on the winner's pack, in the bench's air: part throttle
    pr = variant(no_rpm, ru.prop, TABLE_RHO)
    n_lift = 60.0 * ru.prop.rps_for_thrust(pr.thrust_per_rotor_n, TABLE_RHO)  # where the propeller lifts the scaled thrust in the bench's air
    assert (pr.source, pr.rpm_source, pr.rpm, pr.thrust_per_rotor_n, pr.v_loaded, pr.pack_current_a) == ("table", "model", ft0.rpm, ft0.thrust_per_rotor_n, ft0.v_loaded, ft0.pack_current_a)
    assert (f"{what}: no rpm published with it; {n_lift:.0f} rpm, where the propeller's thrust coefficient {ru.prop.ct0:g} gives that thrust in the bench's air; "
            f"that is a part-throttle rpm at the loaded pack, so full throttle here turns at least {n_lift:.0f} rpm") in pr.notes
    tb = variant(top_only, bare, TABLE_RHO)
    n_est = hi.rpm * math.sqrt(top.thrust_g / hi.thrust_g)  # the table estimate of the figure's rpm at 14.8 V
    r_own = (14.8 - n_est / ru.motor.kv) / top.current_a
    assert (tb.source, tb.rpm_source, tb.thrust_per_rotor_n, tb.v_loaded) == ("table", "upper_estimate", ft0.thrust_per_rotor_n, ft0.v_loaded)
    assert tb.rpm == pytest.approx(ru.motor.kv * (tb.v_loaded - tb.rotor_current_a * r_own), rel=1e-12) and round(tb.rpm, 1) == 35847.5 > ft0.rpm
    assert any(n.startswith(f"{what}: no rpm published with it; ") and "an estimate, not the figure's own; that is a part-throttle rpm at the loaded pack" in n for n in tb.notes)
    fb = variant(no_rpm, bare, TABLE_RHO)
    assert (fb.source, fb.rpm_source, fb.thrust_per_rotor_n, fb.v_loaded) == ("table", "fallback", ft0.thrust_per_rotor_n, ft0.v_loaded)
    assert fb.rpm == ru.motor.max_rpm_at_voltage(fb.v_loaded, lambda n: 0.0) and fb.rpm > tb.rpm  # the speed at no load
    assert (f"{what}: no rpm published with it; no thrust coefficient for the propeller and no rpm in a matched table; {fb.rpm:.0f} rpm from the "
            f"motor's no-load estimate at the {fb.v_loaded:.2f} V loaded pack, not the figure's own") in fb.notes
    # used as measured: a stiff 14.8 V supply in the bench's air, no coefficient model
    st = _stiff(ac)
    assert twr_voltage(st, pol) == 14.8 == top.voltage_v
    pc = variant(no_rpm, ct_only, TABLE_RHO, st, 14.8)
    assert (pc.source, pc.rpm_source, pc.v_loaded, pc.rotor_current_a) == ("table", "propeller", 14.8, top.current_a)
    assert pc.rpm == 60.0 * ct_only.rps_for_thrust(top.thrust_g / 1000.0 * G, TABLE_RHO) == pytest.approx(top.rpm * math.sqrt(BENCH_MOVED), rel=1e-12)
    assert f"{what}: no rpm published with it; {pc.rpm:.0f} rpm, where the propeller's thrust coefficient {ru.prop.ct0:g} gives that thrust in the bench's air" in pc.notes
    te = variant(top_only, bare, TABLE_RHO, st, 14.8)
    assert (te.source, te.rpm_source, te.v_loaded) == ("table", "table_estimate", 14.8) and te.rpm == pytest.approx(n_est, rel=1e-15)
    assert te.rpm == pytest.approx(top.rpm, rel=1e-12) and round(1.0 - hi.rpm / top.rpm, 3) == 0.077  # a lower point's rpm fell short
    assert (f"{what}: no rpm published with it; {te.rpm:.0f} rpm, where the thrust coefficient of the matched table's {hi.thrust_g:g} g point at "
            f"{hi.rpm:g} rpm gives that thrust (no coefficient for the propeller; thrust ~ rpm^2 at a fixed propeller), an estimate, not the figure's own") in te.notes
    variant_ac = variant_aircraft(top_only, bare, st)
    proof = _tip_proof(dataclasses.replace(best.asm, aircraft=variant_ac), req, pol, TABLE_RHO)
    assert proof.chosen == _tip_expected(variant_ac, req, pol, TABLE_RHO)[1]  # the tip proof reads the point at full charge (PHY-029)
    one = variant(no_rpm, bare, TABLE_RHO, st, 14.8)
    assert (one.rpm_source, one.rpm) == ("fallback", ru.motor.max_rpm_at_voltage(14.8, lambda n: 0.0))
    # in the request's air
    ft = full_throttle(ac, rho, v_pol)
    pr2, tb2, fb2 = variant(no_rpm, ru.prop, rho), variant(top_only, bare, rho), variant(no_rpm, bare, rho)
    assert (pr2.rpm_source, pr2.rpm, pr2.thrust_per_rotor_n) == ("model", ft.rpm, ft.thrust_per_rotor_n) and round(pr2.rpm, 1) == 35379.0
    assert (tb2.rpm_source, tb2.thrust_per_rotor_n) == ("upper_estimate", ft.thrust_per_rotor_n)
    assert tb2.rpm == pytest.approx(ru.motor.kv * (tb2.v_loaded - tb2.rotor_current_a * r_own), rel=1e-12) and round(tb2.rpm, 1) == 36461.3
    assert (fb2.rpm_source, round(fb2.rpm, 1)) == ("fallback", 52491.0)


def test_the_table_estimate_on_tmotors_measured_table():
    """T-Motor's measured 28x9.2 table at 47 V, used as measured on a stiff 47 V supply in the bench's air, with the top point's 3673 rpm
    taken out (test-only variant): the estimate is the rpm where the thrust coefficient of the table's highest remaining rpm point
    (7663 g at 3367 rpm) lifts the top point's thrust, 3673.6 rpm against the 3673 rpm T-Motor measured (+0.02 %), where that point's
    own 3367 rpm was 8.3 % short. T-Motor's coefficient rises with rpm over the table (0.0705 to 0.0762), so a lower point's coefficient
    errs high in rpm, the side the tip-Mach limit wants. A propeller with a thrust coefficient (test-only: the top point's own, 0.0762)
    gives the measured 3673 rpm back ('propeller'). On eCalc's 12S pack the figure is part throttle and the rpm the most the rotor turns
    at the loaded voltage drawing at least the figure's current, with the figure's own resistance at the ESC input from its estimated
    rpm: in the bench's air 3463.7 rpm against 3463.2 with the measured rpm, in the eCalc setup's air 3495.1 against 3494.6 (+0.01 %)."""
    pol = Policy()
    ac, rho, v = _ecalc_aircraft(S28, pol)
    ru = ac.rotor
    assert ru.table is not None and not ru.prop.ct0
    marked = ru.table.model_copy(deep=True)
    max(marked.points, key=lambda q: q.thrust_g).rpm = None
    d4 = (28.0 * 0.0254) ** 4
    ct_top = 9122.0 / 1000.0 * G / (TABLE_RHO * (3673.0 / 60.0) ** 2 * d4)
    st = _stiff(ac)
    units = {"measured": RotorUnit(ru.motor, ru.prop, table=ru.table), "estimate": RotorUnit(ru.motor, ru.prop, table=marked),
             "propeller": RotorUnit(ru.motor, PropModel(28.0, 9.2, 2, ct0=ct_top), table=marked)}
    one = {k: full_throttle(_same_aircraft(st, u), TABLE_RHO, 47.0) for k, u in units.items()}
    assert [(f.source, f.rpm_source) for f in one.values()] == [("table", "table"), ("table", "table_estimate"), ("table", "propeller")]
    assert one["measured"].rpm == 3673.0 and one["propeller"].rpm == pytest.approx(3673.0, rel=1e-12) and round(ct_top, 4) == 0.0762
    e0 = one["estimate"]
    assert e0.rpm == pytest.approx(3367.0 * math.sqrt(9122.0 / 7663.0), rel=1e-12) and round(e0.rpm, 1) == 3673.6
    assert round(e0.rpm / 3673.0 - 1.0, 4) == 0.0002 and round(1.0 - 3367.0 / 3673.0, 3) == 0.083
    assert e0.thrust_per_rotor_n == one["measured"].thrust_per_rotor_n and e0.v_loaded == 47.0
    for at, measured, estimated in ((TABLE_RHO, 3463.2, 3463.7), (rho, 3494.6, 3495.1)):
        ft, est = full_throttle(ac, at, v), full_throttle(_same_aircraft(ac, units["estimate"]), at, v)
        assert (est.source, est.rpm_source, est.thrust_per_rotor_n, est.v_loaded) == ("table", "upper_estimate", ft.thrust_per_rotor_n, ft.v_loaded)
        r_est = (47.0 - e0.rpm / ru.motor.kv) / 31.11
        assert est.rpm == pytest.approx(ru.motor.kv * (est.v_loaded - est.rotor_current_a * r_est), rel=1e-12)
        assert (ft.rpm_source, round(ft.rpm, 1), round(est.rpm, 1)) == ("upper_estimate", measured, estimated) and round(est.rpm / ft.rpm - 1.0, 4) == 0.0001
    ct = [q.thrust_g / 1000.0 * G / (TABLE_RHO * (q.rpm / 60.0) ** 2 * d4) for q in ru.table.points]
    assert (round(ct[0], 4), round(ct[-1], 4)) == (0.0705, 0.0762) and all(b > a for a, b in zip(ct, ct[1:]))


# ------------------------------------------------------------------ 8. the ranking reads the candidate's own point, which no candidate lacks
def test_the_ranking_reads_the_candidates_own_point_and_no_candidate_lacks_one(engine):
    """At 1500 m the candidate's full-throttle point (at the request's density) and a sea-level one differ by the density; the ranking's
    hover fraction is the candidate's own. A Candidate cannot be made without its point, so no reader falls back to a figure computed
    at another density."""
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", altitude_m=1500.0)
    pol = engine.effective_policy(req)
    cands, _ = enumerate_candidates(engine.cat, pol, req, seed=engine.run_meta(req, pol).seed)
    best = rank(cands, pol, req.objective, req.mission_class.value, req.endurance_min, req.range_km)[0]
    ac, rho = best.asm.aircraft, air_density(req.altitude_m, req.temperature_c)
    ft, sea = full_throttle(ac, rho, twr_voltage(ac, pol)), full_throttle(ac, pol.air_density_sea_level, twr_voltage(ac, pol))
    assert best.full_throttle.thrust_per_rotor_n == ft.thrust_per_rotor_n < sea.thrust_per_rotor_n
    w_per = ac.takeoff_mass_g / 1000.0 * G / ac.rotors
    own, at_sea = round(w_per / (ft.thrust_per_rotor_n * pol.thrust_derate), 3), round(w_per / (sea.thrust_per_rotor_n * pol.thrust_derate), 3)
    assert best.score_terms["hover_fraction"] == own != at_sea
    point = next(f for f in dataclasses.fields(Candidate) if f.name == "full_throttle")
    assert point.default is dataclasses.MISSING and point.default_factory is dataclasses.MISSING and point.kw_only
    with pytest.raises(TypeError, match="full_throttle"):
        Candidate(*[getattr(best, f.name) for f in dataclasses.fields(Candidate) if f.init and not f.kw_only])  # every field but the point


# ------------------------------------------------------------------ 9. the bounds, the ratings and the stand (PHY-012 review)
def _published_only(ru: RotorUnit, current_a: float | None, max_current_a: float | None) -> RotorUnit:
    """The S2306's published maximum alone (2000 g at 22.2 V and 28614.1 rpm), its current stated or not, on a propeller with no
    coefficients (test-only, so no coefficient model) and a motor record with or without its rated current."""
    return RotorUnit(dataclasses.replace(ru.motor, max_current_a=max_current_a), PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades),
                     published_max_thrust_g=2000.0, published_max_thrust_v=22.2, published_max_current_a=current_a, published_max_rpm=28614.1)


def test_a_figure_without_its_current_is_taken_under_the_most_current_full_throttle_draws(cat):
    """The S2306's published maximum on its 6S 1300 mAh pack at 25 C with no coefficient model. With its 36 A the figure is taken to the
    20.547 V loaded pack, 1655.8 g, a lower bound. Without a current (a maker table that prints thrust and rpm only) the pack is taken
    under the most current full throttle draws, the motor's rated 36 A: 20.204 V, a lower bound of the loaded voltage, so the figure
    there, 1601.0 g, is still a lower bound and no more than with its current, and its upper rpm estimate reads the no-load speed at
    the unloaded pack, the most the loaded voltage can be. With no rated current either, nothing bounds the current: the figure at the
    unloaded 22.198 V, 1932.6 g, is an estimate, the point is not verified, and no note calls that voltage loaded or that thrust a
    bound."""
    pol = Policy()
    asm, _req, rho = _s2306_build(cat, pol)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    supply = pack_supply(ac, v_pol)
    k = rho / TABLE_RHO
    stated, bound, none = (full_throttle(_same_aircraft(ac, _published_only(ru, cur, imax)), rho, v_pol)
                           for cur, imax in ((36.0, 36.0), (None, 36.0), (None, None)))
    assert (stated.source, round(stated.v_loaded, 3), round(stated.thrust_per_rotor_n / G * 1000.0, 1), stated.verified) == ("published", 20.547, 1655.8, True)
    assert stated.v_loaded == pytest.approx(supply(36.0 * k * (stated.v_loaded / 22.2) ** 2), rel=1e-12)
    fig = bound.figures[0]
    assert (bound.source, bound.verified, fig.i_bound, bound.rotor_current_a) == ("published", True, 36.0, None)
    assert bound.v_loaded == supply(36.0) and round(bound.v_loaded, 3) == 20.204
    assert bound.thrust_per_rotor_n == pytest.approx(2000.0 / 1000.0 * G * k * (bound.v_loaded / 22.2) ** 2, rel=1e-12)
    assert round(bound.thrust_per_rotor_n / G * 1000.0, 1) == 1601.0 and bound.thrust_per_rotor_n <= stated.thrust_per_rotor_n
    assert ("published maximum 2000 g: no current published with it, so the pack is taken under at most the motor's rated 36 A per motor: 20.20 V, a "
            "lower bound of the loaded voltage") in bound.notes
    assert ("full throttle at 20.20 V: the full-throttle figure gives no current, so the pack is taken under the most current full throttle draws, a lower "
            "bound of the loaded voltage") in bound.notes
    m = ru.motor
    assert bound.rpm_source == "upper_estimate" and bound.rpm == pytest.approx(m.kv * (supply(0.0) - m.io_a * m.rm_ohm), rel=1e-12)  # at the unloaded pack
    assert (none.source, none.verified, none.v_loaded, round(none.thrust_per_rotor_n / G * 1000.0, 1)) == ("published", False, supply(0.0), 1932.6)
    assert none.figures[0].i_bound is None and not none.figures[0].bounded and none.floor is None
    assert ("full throttle at 22.20 V: the full-throttle figure gives no current and nothing bounds it, so the pack's sag is not computed and the "
            "thrust is not proved") in none.notes
    figure_notes = [n for n in none.notes if n.startswith("published maximum")]
    assert figure_notes and not any(re.search(r"(?<!un)loaded pack|lower bound", n) for n in figure_notes)
    assert any("scaled to the 22.20 V unloaded pack" in n for n in figure_notes)
    assert any(n.endswith("taken at the unloaded 22.20 V, an estimate, not a bound") for n in none.notes)


def test_the_rpm_the_measurement_proves_holds_whichever_candidate_gives_the_thrust(cat):
    """The S2306 on 6S with its 22.2 V table at 25 C, its propeller's cp0 raised (test-only: a propeller record that disagrees with the
    maker's bench). At x1.1 the coefficient model gives the thrust, 1621.1 g below the 1655.8 g the table proves there, and turns
    26204 rpm, below the 26483.9 rpm the table's top point proves: it contradicts the measurement, and the floor holds (the rpm is
    min(upper estimate, max(model, floor)), rpm_source 'floor'), within the 27494.1 rpm estimate from above. Where the model's thrust
    crosses the table's (cp0 x 1.052066) both sides read the floor; at every factor the rpm is at least the floor and at most the
    estimate from above."""
    pol = Policy()
    asm, _req, rho = _s2306_build(cat, pol)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)

    def at(f: float):
        p2 = PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades, ct0=ru.prop.ct0, cp0=ru.prop.cp0 * f)
        return full_throttle(_same_aircraft(ac, dataclasses.replace(ru, prop=p2)), rho, v_pol)

    hi = at(1.1)
    table = next(f for f in hi.figures if f.source == "table")
    assert (hi.source, hi.rpm_source, hi.rpm_figure) == ("model", "floor", "table")
    assert (round(hi.thrust_per_rotor_n / G * 1000.0, 1), round(table.thrust_n / G * 1000.0, 1)) == (1621.1, 1655.8)
    assert (round(hi.model.rpm), round(hi.floor, 1)) == (26204, 26483.9) and hi.rpm == hi.floor == table.floor
    upper = ru._upper_rpm(table, hi.floor)
    assert round(upper, 1) == 27494.1 and hi.model.rpm < hi.rpm < upper  # min(upper, max(model, floor))
    lo_f, hi_f = 1.0, 1.1
    for _ in range(50):
        mid = 0.5 * (lo_f + hi_f)
        if at(mid).source == "model":
            hi_f = mid
        else:
            lo_f = mid
    below, above = at(lo_f), at(hi_f)
    assert (below.source, above.source, round(hi_f, 6)) == ("table", "model", 1.052066)
    assert below.rpm == above.rpm == below.floor and below.rpm_source == above.rpm_source == "floor"
    for f in (1.0, 1.05, 1.0515, 1.052, 1.06, 1.1, 1.2, 1.3):
        ft = at(f)
        fig = next(x for x in ft.figures if x.source == "table")
        assert ft.floor is not None and ft.floor <= ft.rpm <= ru._upper_rpm(fig, ft.floor), f


def test_the_rpm_is_continuous_where_the_models_rpm_crosses_the_floor(cat):
    """P6 of the PHY-012 review round 3: the same S2306 build, cp0 stepped from x1.05204 to x1.05205 in steps of 1e-7, across the factor
    (x1.0520438) where the coefficient model's own rpm falls below the 26483.9 rpm the table's top point proves. The rpm is min(upper
    estimate, max(model, floor)): on one side the model's (rpm_source 'model'), on the other the floor ('floor'), and no step moves it
    by more than 0.01 % (it moved 3.8 % there, from 26483.87 to 27494.11 rpm, when the estimate from above replaced a model below the
    floor); it never falls below the floor."""
    pol = Policy()
    asm, _req, rho = _s2306_build(cat, pol)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    rows = []
    for i in range(101):
        f = 1.05204 + i * 1e-7
        p2 = PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades, ct0=ru.prop.ct0, cp0=ru.prop.cp0 * f)
        ft = full_throttle(_same_aircraft(ac, dataclasses.replace(ru, prop=p2)), rho, v_pol)
        assert ft.floor is not None and ft.rpm >= ft.floor, f
        rows.append((ft.rpm, ft.rpm_source))
    assert {src for _rpm, src in rows} == {"model", "floor"}  # the crossing lies inside the steps
    assert max(abs(b[0] / a[0] - 1.0) for a, b in zip(rows, rows[1:])) <= 1e-4


def test_the_largest_measured_bound_is_the_full_throttle_thrust():
    """KDE's KDE6213XF-108 with a test-only 24.5x8.1 2-blade record on a 12S 16000 mAh pack at 2 mOhm per cell, 25 C: the matched 42 V
    table's top point, held at 42 V below the loaded pack, proves at least 5043.0 g; the published 6924 g at 50.4 V, scaled down to the
    loaded pack, proves 4880.1 g, a weaker lower bound, which the notes name and the thrust never takes."""
    pol = Policy()
    src = Catalogue.load_dir(ROOT / "catalog_data" / "sourced")
    kde = next(c for c in src.of(Category.MOTOR) if c.mpn == "KDE6213XF-108")
    rho = air_density(0.0, 25.0)
    pack = PackModel("lipo", 12, 16000.0, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=2.0)
    rec = Propeller(id="RF-PRP-T245-2", brand="Test", mpn="T245-2", name="Test-only 24.5x8.1 2-blade", diameter_in=24.5, pitch_in=8.1, blades=2)
    ru, _unc, _notes = build_rotor_unit(src, kde, rec, pack.v_nom, pol, rho, 0.004, "test")
    ft = full_throttle(Aircraft(4, ru, pack, 8000.0), rho, pack.v_nom)
    table, pub = (next(f for f in ft.figures if f.source == s) for s in ("table", "published"))
    assert (ft.source, round(ft.thrust_per_rotor_n / G * 1000.0, 1), round(pub.thrust_n / G * 1000.0, 1)) == ("table", 5043.0, 4880.1)
    assert ft.thrust_per_rotor_n == table.thrust_n == max(f.thrust_n for f in ft.figures) and ft.model is None
    assert any(n.startswith("published maximum 6924 g: 4880.1 g at its ") and n.endswith("a weaker lower bound than thrust table top point 5218 g's "
                                                                                       "5043.0 g, so not the full-throttle thrust") for n in ft.notes)


def test_the_ratings_read_the_builds_own_full_throttle_current_at_full_charge(cat, engine):
    """KDE6213XF-108 with a test-only 30.5x9.7 3-blade record on eCalc's 12S 16000 mAh pack: the ratings read the full-throttle current on
    this propeller at full charge, an upper estimate, the larger of two: 63.41 A per motor, what the coefficient model calibrated from its
    own 25.2 V table draws at the 47.97 V pack without the ESC's drop, and 52.85 A, its own published maximum, 25.5 A at 33.6 V, x
    (V/V_ref)^2 at the 48.37 V pack; at least the 51.75 A the model draws at the loaded nominal pack behind the ESC. The 2-blade's 42 V table (29.3 A), another propeller's, is
    never read; a 40 A ESC fails the 25 % headroom (it passed on that table's figure). On the synthetic catalogue the search's ESC
    options, the build's ESC check, its Full-throttle current proof, its wiring runs and its hardware mass read the same figure."""
    pol = Policy()
    units, s28, rho, v, _notes, kde = _kde_units(30.5, 9.7, pol)
    three = units[3]
    rc = rating_current(three, s28.pack, 4, rho)
    cands = {c.source: c for c in rc.candidates}
    assert (rc.source, round(rc.current_a, 2), round(cands["published"].current_a, 2)) == ("model", 63.41, 52.85) and set(cands) == {"published", "model"}
    assert rc.current_a == cands["model"].current_a  # the larger of the two upper estimates
    assert (cands["published"].i_ref, cands["published"].v_ref) == (25.5, 33.6) and rc.v_full == pytest.approx(50.4)
    assert cands["published"].current_a == pytest.approx(25.5 * (cands["published"].v / 33.6) ** 2, rel=1e-12)
    assert cands["published"].v == pytest.approx(rc.v_full - rc.r_pack_ohm * 4 * cands["published"].current_a, rel=1e-12)
    ft = full_throttle(_same_aircraft(s28, three), rho, v)
    assert round(ft.model.current_a, 2) == 51.75 <= rc.current_a
    other = [t for t in kde.thrust_tables if abs(t.prop_diameter_in - 30.5) < 0.15 and t.prop_blades == 2 and t.voltage_v == 42.0]
    assert other and max(q.current_a for q in other[0].points) == 29.3 and all(c.i_ref != 29.3 for c in rc.candidates)
    assert not esc_check(rc.current_a, 40.0, pol).ok and esc_check(29.3, 40.0, pol).ok  # the other propeller's figure passed a 40 A ESC
    # one figure for every rating on a build of the synthetic catalogue
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap")
    build = engine.build(req)
    assert isinstance(build, Build)
    sel = engine._selection_from(build.selection, {})
    asm = assemble(engine.cat, sel, req, engine.effective_policy(req), air_density(req.altitude_m, req.temperature_c))
    i = asm.motor_max_current_a
    assert asm.rating is not None and i == asm.rating.current_a == build.performance.motor_max_current_a and asm.rating.v_full == pytest.approx(25.2)
    dm = derive_margins(req, engine.effective_policy(req))
    need = _esc_need_a(engine.cat, engine.effective_policy(req), req, sel.rotors, sel.motor_spec, sel.prop, sel.battery,
                       air_density(req.altitude_m, req.temperature_c), dm.esc_headroom)
    assert need == pytest.approx(i * (1.0 + dm.esc_headroom), rel=1e-12)
    esc = next(p for p in build.proofs if p.interface == "Motor current to ESC")
    assert esc.requirement == f"full throttle {i:.1f} A per motor at full charge, {need:.1f} A with the policy headroom of {dm.esc_headroom * 100:.0f} %"
    runs = {w.carries: w for w in wiring(build, req, engine.policy, engine.cat)}
    assert runs["three phase"].current_a == i
    hw = next(m for m in build.mass_table if m.item == "wiring, connectors, hardware")
    parts = (sel.frame.mass_g or 0.0) + (sel.motor_spec.mass_g or 0.0) * sel.rotors + (sel.esc.mass_g or 0.0) * sel.esc_units
    p = engine.policy
    assert hw.mass_g == pytest.approx(p.hardware_mass_fixed_g + p.hardware_mass_fraction * parts + p.hardware_mass_per_amp_g * sel.rotors * i, rel=1e-12)


def test_the_stand_carries_the_most_thrust_on_the_builds_propeller_at_full_charge(engine):
    """T-Motor's U8II Pro KV100 with the 28x9.2 on eCalc's 12S 16000 mAh pack: the full-throttle point at the loaded nominal pack lifts
    7522 g per rotor, while the motor's published maximum on this propeller is 9122 g at 47 V; on the bench at the pack's full charge,
    50.4 V, the stand carries up to 9122 x (50.4 / 47)^2 = 10489.5 g (the rpm rises at most with the voltage), so with the policy's
    1.2 the workshop asks a stand of at least 12.6 kg, above the 10.95 kg the margin over the published maximum alone asks. A build's
    stand figure is the one the workshop, the guide and the budget's workshop cost read."""
    pol = Policy()
    ac, rho, v = _ecalc_aircraft(S28, pol)
    st = stand_thrust(ac.rotor, ac.pack)
    ft = full_throttle(ac, rho, v)
    assert (round(ft.thrust_per_rotor_n / G * 1000.0), st.source, st.v_full) == (7522, "table", pytest.approx(50.4))
    assert st.thrust_g == pytest.approx(9122.0 * (st.v_full / 47.0) ** 2, rel=1e-12) and round(st.thrust_g, 1) == 10489.5
    assert st.thrust_g * pol.workshop_stand_margin >= 10950.0 and round(st.thrust_g * pol.workshop_stand_margin / 1000.0, 1) == 12.6
    req = RequirementSet(control_system="autonomous_onboard", payload_kg=2, range_km=12, wind="calm")
    build = engine.build(req)
    assert isinstance(build, Build)
    stand_g = build.performance.stand_thrust_g
    assert stand_g is not None and stand_g > build.performance.twr_published * build.performance.auw_g / build.performance.rotors
    inp = inputs_from_builds([(build, req)], engine.policy, engine.cat)
    line = next(x for x in rule_propulsion_test(inp, engine.policy, engine.cat) if x.subtype == "thrust_stand")
    assert inp.max_motor_thrust_g == stand_g and line.spec.startswith(f"rated ≥ {stand_g * engine.policy.workshop_stand_margin / 1000:.1f} kg (")
    assert f"x the largest motor's {stand_g / 1000:.1f} kg on the stand at full charge)" in line.spec
    tools = tools_for(build, req, engine.policy, engine.cat)
    assert any(f"thrust stand rated above {stand_g * engine.policy.workshop_stand_margin / 1000:.1f} kg per motor" in t for t in tools)
    assert "before the derate" in explain_build(build) and "published figures" not in explain_build(build)
    # the build's notes say where its stand figure, its rating current and its pack current came from
    rho_b = air_density(req.altitude_m, req.temperature_c)
    asm = assemble(engine.cat, engine._selection_from(build.selection, {}), req, engine.effective_policy(req), rho_b)
    st_b = stand_thrust(asm.aircraft.rotor, asm.aircraft.pack)
    assert st_b.thrust_g == stand_g and st_b.note in build.performance.notes and st_b.note.startswith("thrust on the stand at full charge (")
    assert asm.rating is not None and asm.rating.note in build.performance.notes and asm.rating.note.startswith("full-throttle current for the ratings at full charge")
    assert asm.pack_current is not None and asm.pack_current.note in build.performance.notes
    assert build.performance.pack_full_throttle_current_a == asm.pack_current.current_a
    # the guide's summary row: the full-throttle thrust-to-weight is the loaded pack's, before the derate, never called published
    row = next(line for line in guide_markdown(build, req, engine.policy, engine.cat).splitlines() if line.startswith("| Thrust-to-weight |"))
    p = build.performance
    assert row == f"| Thrust-to-weight | {p.twr_derated:.2f} derated / {p.twr_published:.2f} before the derate |" and "published" not in row


def test_one_measurement_is_one_figure_and_a_points_power_gives_its_current(cat):
    """The S2306's 22.2 V table on its 6S pack: its top point is the published maximum (the same thrust at the same voltage), one
    measurement, so the full-throttle point holds one figure. A published point that states its power but no current gives its current
    as the power over its voltage (its own, else the table's); the table's top point is the point the hover curve puts last, the
    largest thrust among the points that state a power or a current, never a point that states neither."""
    pol = Policy()
    asm, _req, rho = _s2306_build(cat, pol)
    ac = asm.aircraft
    ft = full_throttle(ac, rho, twr_voltage(ac, pol))
    top = ac.rotor._table_top()
    assert top is not None and (ac.rotor.published_max_thrust_g, ac.rotor.published_max_thrust_v) == (top.thrust_g, top.voltage_v or ac.rotor.table.voltage_v)
    assert [f.source for f in ft.figures] == ["table"] and not any(n.startswith("published maximum") for n in ft.notes)
    assert point_current_a(ThrustPoint(thrust_g=1000.0, power_w=444.0), 22.2) == pytest.approx(20.0, rel=1e-12)
    assert point_current_a(ThrustPoint(thrust_g=1000.0, power_w=444.0, voltage_v=24.0), 22.2) == pytest.approx(18.5, rel=1e-12)
    assert point_current_a(ThrustPoint(thrust_g=1000.0), 22.2) is None and point_current_a(ThrustPoint(thrust_g=1000.0, current_a=7.0, power_w=1.0), 22.2) == 7.0
    table = ac.rotor.table.model_copy(deep=True)
    for q in table.points:
        q.current_a = None  # power only, as some makers print
    bare = RotorUnit(ac.rotor.motor, PropModel(5.1, 4.6, 3), table=table, published_max_thrust_g=top.thrust_g, published_max_thrust_v=22.2,
                     published_max_current_a=point_current_a(max(table.points, key=lambda q: q.thrust_g), 22.2))
    pub = bare._measured_figures()[0]
    assert pub[3] == pytest.approx(top.power_w / 22.2, rel=1e-12) and full_throttle(_same_aircraft(ac, bare), rho, 22.2).rotor_current_a is not None
    marked = ac.rotor.table.model_copy(deep=True)
    biggest = max(marked.points, key=lambda q: q.thrust_g)
    marked.points.append(biggest.model_copy(update={"thrust_g": biggest.thrust_g + 100.0, "current_a": None, "power_w": None}))  # thrust alone
    tied = biggest.model_copy(update={"power_w": biggest.power_w + 5.0, "current_a": biggest.current_a + 0.2})  # same thrust, more power
    marked.points.append(tied)
    unit = RotorUnit(ac.rotor.motor, ac.rotor.prop, table=marked)
    curve = unit._table_curve()
    assert unit._table_top() is tied and curve is not None and curve[-1][0] == pytest.approx(tied.thrust_g / 1000.0 * G, rel=1e-12) and curve[-1][1] == tied.power_w


# ------------------------------------------------------------------ 10. PHY-012 review round 3: part throttle, the bounds, the leads, the stand
def _u8_27(variant: str) -> tuple[RotorUnit, PackModel, float]:
    """T-Motor's U8II Pro KV100 as the saved page read of 2026-10-10 files it (`TMOTOR_PAGE`: its three tables, Io 1.0 A and Rm 0.134
    ohm, the low end of the page's 'Internal Resistance 134-141mΩ', which the served record leaves out as a range) on a test-only 27x8.8
    2-blade record, eCalc's 12S 16000 mAh LiPo at 25 C, the eCalc class's 3.5 mOhm ESC: 'published' as T-Motor publishes it; 'part'
    without the 47 V table on the 27x8.8, so the 48 V table, whose top point is 55 % throttle (3458 g at 7.24 A), is the only one measured
    on the propeller; 'part, no DC model' as 'part' without the record's Rm and Io."""
    pol = Policy()
    src = Catalogue.load_dir(ROOT / "catalog_data" / "sourced")
    page = next(c for c in json.loads(TMOTOR_PAGE.read_text(encoding="utf-8"))["components"] if c.get("category") == "motor")
    u8 = Motor.model_validate({k: v for k, v in page.items() if k not in ("capture", "sources", "source")})
    if variant != "published":
        u8 = u8.model_copy(update={"thrust_tables": [t for t in u8.thrust_tables if not (t.prop_diameter_in == 27.0 and t.voltage_v == 47.0)]})
    if variant == "part, no DC model":
        u8 = u8.model_copy(update={"rm_ohm": None, "io_a": None})
    rho = air_density(0.0, 25.0)
    pack = PackModel("lipo", 12, 16000.0, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=3.0 * 1000 / 16000)
    rec = Propeller(id="RF-PRP-T27-2", brand="Test", mpn="T27-2", name="Test-only 27x8.8 2-blade", diameter_in=27.0, pitch_in=8.8, blades=2)
    ru, _unc, _notes = build_rotor_unit(src, u8, rec, pack.v_nom, pol, rho, 0.0035, "test")
    return ru, pack, rho


def test_a_part_throttle_point_is_never_a_full_throttle_figure():
    """P3 of the PHY-012 review round 3: T-Motor's 48 V table on the 27x8.8 tops out at 55 % throttle (3458 g, 7.24 A); its 47 V table
    shows 27.64 A at 100 %. As published, the ratings read 31.43 A (the 47 V top point's 27.64 A x (V/V_ref)^2 at full charge) and the
    stand carries 9708 g. With only the 48 V table the point stating 55 % is a lower bound of full throttle and nothing more: never one
    operating point (not even at its own 48 V in the bench's air), no candidate of the ratings or the stand. With no full-throttle figure
    left the rating is the larger of the coefficient model's 38.14 A and the motor's rated 31 A (source 'model'), at least the 31 A, and
    the stand the model's 11179 g, at least the 9708 g; without Rm and Io no model exists, the rating is the rated 31 A (source
    'motor_rating', which the ESC proof names as the motor's rating, not a full-throttle figure) and the stand is unverified (None),
    never the part-throttle point taken up. The point is a lower limit of both, taken down, never up: at least its 7.24 A x rho / rho0 = 7.00 A at the 50.34 V
    pack (above its 48 V) and its 3458 g at 50.4 V. Where the candidates fall under it (a test-only rated 5 A; a propeller lifting a
    fifth) the rating is held at it, unverified (source 'part_throttle': a lower limit, no upper estimate), and the stand is
    unverified, None: a lower limit sizes no stand. With no candidate at all (no Rm and Io, no rated current) the limit holds the
    rating too, so an ESC below it with the headroom fails, never passes unverified."""
    ru, pack, rho = _u8_27("published")
    rc, st = rating_current(ru, pack, 4, rho), stand_thrust(ru, pack)
    assert (rc.source, round(rc.current_a, 2), st.source, round(st.thrust_g)) == ("table", 31.43, "table", 9708) and ru.published_max_throttle_pct == 100.0
    for variant in ("part", "part, no DC model"):
        ru, pack, rho = _u8_27(variant)
        assert (ru.table, ru.published_max_thrust_g, ru.published_max_thrust_v, ru.published_max_current_a, ru.published_max_throttle_pct) == (None, 3458.0, 48.0, 7.24, 55.0)
        assert [f[6] for f in ru._measured_figures()] == [True]  # the point states 55 %: part throttle
        rc, st = rating_current(ru, pack, 4, rho), stand_thrust(ru, pack)
        assert rc.current_a is not None and rc.current_a >= 31.0 and rc.source == ("model" if variant == "part" else "motor_rating"), variant
        assert not any(c.source == "published" for c in rc.candidates) and not any(c[0] == "published" for c in ru.stand_candidates(st.v_full)), variant
        ft = full_throttle(Aircraft(4, ru, pack, 20000.0), rho, pack.v_nom)
        fig = ft.figures[0]
        assert (ft.source, fig.part_throttle, fig.bounded, fig.one_point) == ("published", True, True, False), variant
        assert ("published maximum 3458 g: measured below full throttle, so a lower bound of the full-throttle thrust, current and rpm only, never one "
                "operating point, and no figure for the ratings or the stand") in ft.notes, variant
        at_own = full_throttle(Aircraft(4, ru, PackModel("lipo", 12, 16000.0, Policy().ocv_per_cell["lipo"], ir_mohm_per_cell=0.0), 20000.0), TABLE_RHO, 48.0)
        own = at_own.figures[0]
        assert (own.v, own.v_ref, own.k, own.one_point, own.floor) == (48.0, 48.0, 1.0, False, 2489.0), variant  # its own voltage and air, a lower bound
        # its 2489 rpm is part throttle there: the estimate from above is the most the motor turns at 48 V drawing at least its 7.24 A, KV (V - I Rm)
        # with the record's Rm (its own (V_ref - n_ref / KV) / I_ref, 3.19 ohm, is the part-throttle switching, no resistance of the rotor), or KV V
        ceiling = 100.0 * (48.0 - 7.24 * 0.134) if variant == "part" else 100.0 * 48.0
        if variant == "part":  # the coefficient model's own point lies between: its rpm
            assert (at_own.rpm_source, round(at_own.rpm, 1)) == ("model", 4302.1) and 2489.0 < at_own.rpm == at_own.model.rpm < ceiling
        else:
            assert (at_own.rpm_source, at_own.rpm_figure) == ("upper_estimate", "published") and at_own.rpm == pytest.approx(ceiling, rel=1e-12)
    ru, pack, rho = _u8_27("part")
    rc, st = rating_current(ru, pack, 4, rho), stand_thrust(ru, pack)
    assert [(c.source, round(c.current_a, 2)) for c in rc.candidates] == [("model", 38.14), ("motor_rating", 31.0)] and round(rc.current_a, 2) == 38.14
    assert ("38.14 A, the coefficient model's own 38.14 A at the 50.06 V pack, without the ESC's drop; the largest of it and 31.00 A, the motor's rated "
            "31 A (no figure measured at full throttle on this propeller states a current); at least 7.00 A, published maximum 3458 g's 7.24 A measured "
            "below full throttle, a lower limit") in rc.note
    k = rho / TABLE_RHO
    low = rc.minimums[0]
    assert (low.source, low.i_ref, low.v_ref, round(low.v, 2)) == ("published", 7.24, 48.0, 50.34) and low.current_a == pytest.approx(7.24 * k, rel=1e-12)
    assert (st.source, round(st.thrust_g)) == ("model", 11179) and st.thrust_g >= 9708.0 and [m[2] for m in st.minimums] == [3458.0]
    esc = esc_check(rc.current_a, 40.0, Policy(), rc.source)  # the model's current is a full-throttle figure: a 40 A ESC is short of the headroom
    assert not esc.ok and esc.requirement.startswith("full throttle 38.1 A per motor at full charge, 47.7 A with the policy headroom of 25 %")
    assert esc_check(31.43, 40.0, Policy(), "table").requirement.startswith("full throttle 31.4 A per motor")
    weak = dataclasses.replace(ru, prop=PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades, ct0=ru.prop.ct0 / 5.0, cp0=ru.prop.cp0))
    held = stand_thrust(weak, pack)  # a propeller record lifting a fifth: the model's stand falls under the measured point, which sizes no stand
    assert (held.thrust_g, held.source) == (None, "part_throttle") and held.candidates[0][2] < 3458.0
    assert held.note.startswith("thrust on the stand unverified: at least 3458 g, published maximum 3458 g measured below full throttle") and held.note.endswith(
        "a lower limit sizes no stand")
    ru, pack, rho = _u8_27("part, no DC model")
    rc, st = rating_current(ru, pack, 4, rho), stand_thrust(ru, pack)
    assert [(c.source, c.current_a) for c in rc.candidates] == [("motor_rating", 31.0)] and (rc.current_a, rc.source) == (31.0, "motor_rating")
    esc = esc_check(rc.current_a, 40.0, Policy(), rc.source)  # the motor's rating, named as that and never as a full-throttle figure
    assert esc.requirement.startswith("the motor's rated 31.0 A per motor (no figure measured at full throttle on this propeller states a current)")
    assert esc.margin == "29 % above the motor's rated current"
    assert (st.thrust_g, st.source, st.candidates) == (None, "none", []) and [m[2] for m in st.minimums] == [3458.0]
    assert st.note.endswith("; at least 3458 g, published maximum 3458 g measured below full throttle, a lower limit at 50.40 V")
    small = rating_current(dataclasses.replace(ru, motor=dataclasses.replace(ru.motor, max_current_a=5.0)), pack, 4, rho)  # a test-only rated 5 A
    assert (small.source, small.current_a) == ("part_throttle", small.minimums[0].current_a) and small.current_a > 5.0
    assert small.note.startswith("full-throttle current for the ratings at full charge (50.40 V behind the pack's 2.25 mOhm) unverified: held at 7.00 A")
    assert small.note.endswith("the full-throttle current is at least that, and nothing gives an upper estimate of it")
    assert esc_check(small.current_a, 40.0, Policy(), small.source).requirement.startswith("at least 7.0 A per motor, a point measured below full throttle")
    unrated = rating_current(dataclasses.replace(ru, motor=dataclasses.replace(ru.motor, max_current_a=None)), pack, 4, rho)
    assert (unrated.current_a, unrated.source, unrated.candidates) == (small.current_a, "part_throttle", [])  # no candidate: the limit holds the rating
    assert unrated.note == ("full-throttle current for the ratings at full charge (50.40 V behind the pack's 2.25 mOhm) unverified: held at 7.00 A, published "
                            "maximum 3458 g's 7.24 A measured below full throttle, a lower limit at the 50.34 V pack x rho/rho0 = 0.966 in air thinner than the "
                            "bench's (no figure measured at full throttle on this propeller states a current, no coefficient model gives one and the motor states "
                            "no rating): the full-throttle current is at least that, and nothing gives an upper estimate of it")
    unrated_esc = esc_check(unrated.current_a, 5.0, Policy(), unrated.source)  # an ESC below the limit with the headroom is short whatever the current
    assert not unrated_esc.ok and unrated_esc.requirement.startswith("at least 7.0 A per motor, a point measured below full throttle")


def test_a_figure_without_a_current_is_bounded_by_the_larger_of_the_models_and_the_motors_rating(cat):
    """The S2306's published maximum with no current on its own propeller with coefficients (so a coefficient model, 30.76 A on the
    supply): the most current full throttle draws is the larger of the model's own and the motor's rated current. Rated 60 A, the pack
    is taken under 60 A (18.875 V); rated 5 A, or not rated, under the model's 30.76 A (20.494 V); the point is verified either way."""
    pol = Policy()
    asm, _req, rho = _s2306_build(cat, pol)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    supply = pack_supply(ac, v_pol)
    for rated, bound, v in ((60.0, 60.0, 18.875), (5.0, None, 20.494), (None, None, 20.494)):
        unit = RotorUnit(dataclasses.replace(ru.motor, max_current_a=rated), ru.prop, published_max_thrust_g=2000.0, published_max_thrust_v=22.2,
                         published_max_current_a=None, published_max_rpm=28614.1)
        ft = full_throttle(_same_aircraft(ac, unit), rho, v_pol)
        fig, model = ft.figures[0], ft.model
        assert model is not None and round(model.current_a, 2) == 30.76, rated
        want = bound if bound is not None else model.current_a
        assert fig.i_bound == want == max(model.current_a, rated or 0.0) and ft.verified and fig.bounded, rated
        assert ft.v_loaded == supply(want) and round(ft.v_loaded, 3) == v, rated


def test_a_figure_used_as_measured_proves_its_rpm_where_the_model_gives_the_thrust(cat):
    """The S2306's 22.2 V table on a stiff supply at the top point's own voltage in the bench's air: the top point is used as measured,
    one operating point (no floor of its own), and the coefficient model, the record's Rm rounded to 0.1 mOhm, lifts 1999.8 g at
    28612.9 rpm, below its 2000 g, so the model gives the thrust. The point's own 28614.1 rpm is the least full throttle turns there
    and holds: the rpm is the floor (rpm_source 'floor', from the table), never the model's slower one."""
    pol = Policy()
    ru, _unc, _notes = build_rotor_unit(cat, cat.get("RF-MOT-S2306"), cat.get("RF-PRP-S5146"), 22.2, pol, TABLE_RHO)
    top = ru._table_top()
    v = top.voltage_v or ru.table.voltage_v
    ft = full_throttle(Aircraft(4, ru, PackModel("lipo", 6, 1000.0, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=0.0), 1000.0), TABLE_RHO, v)
    fig = ft.figures[0]
    assert (fig.source, fig.one_point, fig.floor, fig.n_pt) == ("table", True, None, top.rpm) and ft.model is not None
    assert (ft.source, ft.rpm_source, ft.rpm_figure) == ("model", "floor", "table") and ft.thrust_per_rotor_n == ft.model.thrust_n < fig.thrust_n
    assert ft.rpm == ft.floor == top.rpm > ft.model.rpm and (round(ft.model.rpm, 1), round(ft.rpm, 1)) == (28612.9, 28614.1)


def test_the_rpm_is_the_models_held_between_the_floor_and_the_estimate_from_above(cat):
    """RotorUnit._between, the rule every full-throttle rpm off a measured point follows: min(upper estimate, max(model, floor)),
    named by what binds. The model's own rpm within the two is the rpm ('model'); below the floor the floor ('floor'); above the
    estimate from above that estimate ('upper_estimate'), unless the estimate is the floor itself (the motor record turns no more than
    the figures prove), when it is the floor ('floor')."""
    asm, _req, rho = _s2306_build(cat, Policy())
    ru = asm.aircraft.rotor
    model = ru._model_full_throttle(rho, pack_supply(asm.aircraft, 22.2))
    assert model is not None

    def at(rpm: float, least: float, n_hi: float) -> tuple[float, str]:
        got = ru._between(dataclasses.replace(model, rpm=rpm), least, n_hi)
        return got[0], got[1]

    assert at(25000.0, 20000.0, 30000.0) == (25000.0, "model")
    assert at(19000.0, 20000.0, 30000.0) == (20000.0, "floor")
    assert at(31000.0, 20000.0, 30000.0) == (30000.0, "upper_estimate")
    assert at(31000.0, 20000.0, 20000.0) == (20000.0, "floor")
    assert at(20000.0, 20000.0, 20000.0) == (20000.0, "model")  # on both bounds: its own


def test_a_pack_lead_carries_the_larger_of_the_hover_and_the_full_throttle_draw():
    """wiring.pack_lead_current: the hover current x connector_cont_margin (continuous) against the pack's full-throttle current /
    connector_peak_factor (a burst within the lead's momentary limit), the larger."""
    from rotorforge_engine.outputs.wiring import pack_lead_current

    pol = Policy()
    assert pack_lead_current(10.0, 20.0, pol) == 10.0 * pol.connector_cont_margin == 15.0  # the hover draw decides
    assert pack_lead_current(10.0, 90.0, pol) == 90.0 / pol.connector_peak_factor == 30.0  # the full-throttle draw decides


def test_the_rating_cache_reads_rho_and_the_nominal_voltage_exactly(cat):
    """assembly.rating_for caches a rating per motor, propeller, pack and air, each value as the rating reads it: two densities equal
    to five decimals (air at 30.0 and 30.0006 C) are two ratings, the second the one rating_current gives it alone, never the first's;
    two packs at 23.6170 V and 23.6172 V nominal (test-only cell voltages, equal to three decimals) carry rotor units either side of
    the S2306's 22.2 V table's match limit, 22.2 / 0.94 = 23.6170 V, and are two ratings: the first from the matched table, the second
    from the published maximum, as each alone."""
    from rotorforge_engine.assembly import _RATING_CACHE, _ROTOR_CACHE, rating_for

    pol = Policy()
    asm, _req, rho = _s2306_build(cat, pol)
    r1, r2 = air_density(0.0, 30.0), air_density(0.0, 30.0006)
    assert round(r1, 5) == round(r2, 5) and r1 != r2
    ru, pack = asm.aircraft.rotor, asm.aircraft.pack
    motor, prop = asm.sel.motor_spec, asm.sel.prop
    _RATING_CACHE.clear()
    first = rating_for(motor, prop, ru, pack, 4, pol, r1)
    second = rating_for(motor, prop, ru, pack, 4, pol, r2)
    alone = rating_current(ru, pack, 4, r2)
    assert second is not first and second.current_a == alone.current_a and [c.current_a for c in second.candidates] == [c.current_a for c in alone.candidates]
    assert [c.current_a for c in first.candidates] != [c.current_a for c in second.candidates]  # the model's current reads rho
    low, high = (dataclasses.replace(pack, v_nom_per_cell=v / pack.cells) for v in (23.6170, 23.6172))
    assert round(low.v_nom, 3) == round(high.v_nom, 3) and low.v_nom < 22.2 / 0.94 < high.v_nom
    units = []
    for pk in (low, high):
        _ROTOR_CACHE.clear()
        units.append(build_rotor_unit(cat, motor, prop, pk.v_nom, pol, rho)[0])
    _RATING_CACHE.clear()
    on_table, off_table = rating_for(motor, prop, units[0], low, 4, pol, rho), rating_for(motor, prop, units[1], high, 4, pol, rho)
    assert (on_table.source, off_table.source) == ("table", "published") == (rating_current(units[0], low, 4, rho).source,
                                                                             rating_current(units[1], high, 4, rho).source)


def test_the_rotor_unit_cache_reads_the_pack_voltage_exactly(cat):
    """assembly.build_rotor_unit caches a rotor unit per motor, propeller, voltage and air (ENG-103), each value exactly: the S2306's
    22.2 V table on its 5.1x4.6x3 propeller matches a pack within 6 % of it (rotor.match_table), up to 22.2 / 0.94 = 23.6170 V, so
    pack voltages of 23.6170 V and 23.6172 V, equal to three decimals, built one after the other are two rotor units, the first on the
    table and the second on none, as built alone: the first's is never handed to the second."""
    from rotorforge_engine.assembly import _ROTOR_CACHE

    pol, rho = Policy(), air_density(0.0, 25.0)
    motor, prop = cat.get("RF-MOT-S2306"), cat.get("RF-PRP-S5146")
    inside, outside = 23.6170, 23.6172
    assert round(inside, 3) == round(outside, 3) and inside < 22.2 / 0.94 < outside
    _ROTOR_CACHE.clear()
    first, second = (build_rotor_unit(cat, motor, prop, v, pol, rho)[0] for v in (inside, outside))
    _ROTOR_CACHE.clear()
    alone = build_rotor_unit(cat, motor, prop, outside, pol, rho)[0]
    assert first.table is not None and first.table.voltage_v == pytest.approx(22.2)
    assert second is not first and second.table is None and alone.table is None


def test_the_estimate_from_above_is_the_smallest_any_bounded_figure_allows(cat):
    """The S2306 on 6S with its 22.2 V table at 25 C beside a test-only published maximum, 1950 g at 22.6 V, 34 A and 27800 rpm: both
    are lower bounds at the 20.55 V loaded pack, the table's top point the larger (1655.8 g against 1577.2 g), so it gives the thrust.
    Their estimates from above are 27494.1 rpm (the table's) and 26689.4 rpm (the published maximum's, its own resistance at the ESC
    input the larger); the coefficient model's own point turns 26799.6 rpm, between them. Every bounded figure bounds the rpm, not the
    one that gives the thrust alone: the rpm is the smaller estimate, 26689.4 rpm (rpm_source 'upper_estimate', from the published
    maximum), never the model's above it."""
    pol = Policy()
    asm, _req, rho = _s2306_build(cat, pol)
    ac = asm.aircraft
    ru, v_pol = ac.rotor, twr_voltage(ac, pol)
    unit = dataclasses.replace(ru, published_max_thrust_g=1950.0, published_max_thrust_v=22.6, published_max_current_a=34.0, published_max_rpm=27800.0)
    ft = full_throttle(_same_aircraft(ac, unit), rho, v_pol)
    table, pub = (next(f for f in ft.figures if f.source == src) for src in ("table", "published"))
    assert table.bounded and pub.bounded and (round(table.thrust_n / G * 1000.0, 1), round(pub.thrust_n / G * 1000.0, 1)) == (1655.8, 1577.2)
    ups = (unit._upper_rpm(table, ft.floor), unit._upper_rpm(pub, ft.floor))
    assert (round(ups[0], 1), round(ups[1], 1), round(ft.model.rpm, 1)) == (27494.1, 26689.4, 26799.6) and ups[1] < ft.model.rpm < ups[0]
    assert (ft.source, ft.rpm_source, ft.rpm_figure, ft.rpm) == ("table", "upper_estimate", "published", ups[1])


def test_the_full_throttle_current_proof_reads_the_packs_full_throttle_current(cat):
    """The Full-throttle current proof compares the pack's full-throttle current at full charge (assembly.pack_current: every motor at
    the rating current, else at the ESC's continuous rating per channel, and the continuous loads), the figure the pack leads are sized
    for, with the pack's burst; with no such current it is unverified. On the S2306 build on its 6S 1300 mAh pack the motors pull
    155.4 A at full charge, inside its 234 A burst: no warning; the same pack stated at a 50 C burst (65 A, test-only) is
    pack-limited, a warning naming that current."""
    pol = Policy()
    asm, req, rho = _s2306_build(cat, pol)
    pc = asm.pack_current
    assert pc is not None and pc.source == "rating" and pc.current_a == pytest.approx(4 * asm.rating.current_a + pc.continuous_w / pc.v, rel=1e-12)
    bat = asm.sel.battery
    burst = asm.aircraft.pack.max_cont_current_a * pol.pack_burst_factor_default  # 120 C x 1.3 Ah, x the policy's burst factor 1.5: no burst stated
    assert (bat.c_rating_burst, round(pc.current_a, 1), burst) == (None, 155.4, 234.0)
    assert not any(p.interface == "Full-throttle current" for p in compat_proofs(asm, req, pol, rho))
    weak = dataclasses.replace(asm, sel=dataclasses.replace(asm.sel, battery=bat.model_copy(update={"c_rating_burst": 50.0})))
    proof = next(p for p in compat_proofs(weak, req, pol, rho) if p.interface == "Full-throttle current")
    assert (proof.requirement, proof.chosen, proof.state) == (f"motors can pull {pc.current_a:.0f} A at full throttle", "pack burst 65 A", ProofState.WARN)
    bare = dataclasses.replace(asm, pack_current=None)
    gone = next(p for p in compat_proofs(bare, req, pol, rho) if p.interface == "Full-throttle current")
    assert gone.state == ProofState.UNVERIFIED and gone.chosen.startswith("no full-throttle current")


def test_a_table_stated_below_full_throttle_sets_lower_limits_for_the_rating_and_the_stand():
    """The S2306's points all stated at 90 % throttle (test-only), the 5-inch cheapest request: the build flies the 4S 850 mAh pack, its
    matched 14.8 V table's top point and its published maximum (the 22.2 V table's top) both part throttle, lower bounds only. The
    rating is the motor's rated 36.0 A (source 'motor_rating', which the ESC proof names), above the coefficient model's 20.48 A and
    the points' lower limits; the stand is the coefficient model's 1265.91 g at 16.8 V, at least the published maximum's 2000 g x
    (16.8 / 22.2)^2 = 1145.4 g. Read as full-throttle figures they would have set both."""
    cat = synthetic_catalogue()
    m = cat.get("RF-MOT-S2306")
    tables = [t.model_copy(update={"points": [q.model_copy(update={"throttle_pct": 90.0}) for q in t.points]}) for t in m.thrust_tables]
    listings = cat.listings.get(m.id)
    cat.remove_component(m.id)
    cat.add_component(m.model_copy(update={"thrust_tables": tables}))
    if listings is not None:
        cat.listings[m.id] = listings
    eng = Engine(cat, Policy())
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap")
    b = eng.build(req)
    assert isinstance(b, Build) and (b.selection["roles"]["motor"], b.selection["roles"]["battery"]) == ("RF-MOT-S2306", "RF-BAT-S4S850")
    asm = assemble(cat, eng._selection_from(b.selection, {}), req, eng.effective_policy(req), air_density(req.altitude_m, req.temperature_c))
    assert all(c.source not in ("table", "published") for c in asm.rating.candidates)  # no point stated at 90 % is a rating candidate
    assert {f[0] for f in asm.aircraft.rotor._measured_figures() if f[6]} == {"table", "published"}  # both stated at 90 %
    assert (asm.rating.source, asm.rating.current_a, b.performance.motor_max_current_a) == ("motor_rating", 36.0, 36.0)
    assert [c.source for c in asm.rating.candidates] == ["model", "motor_rating"] and round(asm.rating.candidates[0].current_a, 2) == 20.48
    assert {c.source for c in asm.rating.minimums} == {"table", "published"} and max(c.current_a for c in asm.rating.minimums) < 36.0
    st = stand_thrust(asm.aircraft.rotor, asm.aircraft.pack)
    assert (st.source, round(st.thrust_g, 2), b.performance.stand_thrust_g) == ("model", 1265.91, st.thrust_g)
    assert max(x[2] for x in st.minimums) == pytest.approx(2000.0 * (16.8 / 22.2) ** 2, rel=1e-9) and round(max(x[2] for x in st.minimums), 1) == 1145.4
    esc = next(p for p in b.proofs if p.interface == "Motor current to ESC")
    assert esc.requirement.startswith("the motor's rated 36.0 A per motor (no figure measured at full throttle on this propeller states a current)")


def _low_kv(top_g: float, pol: Policy, cat) -> RotorUnit:
    """A test-only S2306 record with KV 1100, on a propeller with no coefficients (no model): its 22.2 V table reduced to two points
    with no rpm (500 g at 5 A, top_g at 30 A) and a published maximum of 2400 g at 25.2 V, 40 A and 30000 rpm (a figure the record's KV
    cannot reach at 22.2 V)."""
    asm, _req, _rho = _s2306_build(cat, pol)
    ru = asm.aircraft.rotor
    t22 = next(t for t in cat.get("RF-MOT-S2306").thrust_tables if abs(t.voltage_v - 22.2) < 1e-6)
    table = t22.model_copy(update={"points": [ThrustPoint(thrust_g=500.0, current_a=5.0), ThrustPoint(thrust_g=top_g, current_a=30.0)]})
    return RotorUnit(dataclasses.replace(ru.motor, kv=1100.0, esc_r_ohm=0.0), PropModel(ru.prop.diameter_in, ru.prop.pitch_in, ru.prop.blades), table=table,
                     published_max_thrust_g=2400.0, published_max_thrust_v=25.2, published_max_current_a=40.0, published_max_rpm=30000.0)


def test_no_estimate_takes_the_rpm_below_the_floor(cat):
    """A record whose KV cannot turn what a figure proves (_low_kv, stiff 22.2 V in the bench's air): the published maximum, taken down
    from 25.2 V, proves 30000 x 22.2 / 25.2 = 26428.6 rpm. Where the table's top point without an rpm gives the thrust (2000 g against the
    published maximum's 1862.6 g), the motor's no-load estimate, 24131.7 rpm, lies below that floor, so the floor holds (rpm_source 'floor',
    from the published maximum); where the published maximum gives it, its estimate from above, the most the motor turns at 22.2 V while
    drawing its current, KV (V - I Rm) = 18827 rpm, also lies below the floor, which holds. Neither rpm falls below the floor."""
    pol = Policy()
    stiff = PackModel("lipo", 6, 1000.0, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=0.0)
    floor = 30000.0 * 22.2 / 25.2
    table_gives = full_throttle(Aircraft(4, _low_kv(2000.0, pol, cat), stiff, 1000.0), TABLE_RHO, 22.2)
    assert (table_gives.source, table_gives.rpm_source, table_gives.rpm_figure) == ("table", "floor", "published")
    assert table_gives.rpm == pytest.approx(floor, rel=1e-12) and table_gives.floor == pytest.approx(floor, rel=1e-12)
    unit = _low_kv(2000.0, pol, cat)
    assert round(unit._fallback_rpm(22.2)[0], 1) == 24131.7 < floor
    assert any(n.endswith("not the figure's own; below the 26429 rpm another figure proves here, so that floor") for n in table_gives.notes)
    pub_gives = full_throttle(Aircraft(4, _low_kv(1000.0, pol, cat), stiff, 1000.0), TABLE_RHO, 22.2)
    assert (pub_gives.source, pub_gives.rpm_source, pub_gives.rpm_figure) == ("published", "floor", "published")
    assert pub_gives.rpm == pytest.approx(floor, rel=1e-12)
    assert any(n.startswith("published maximum 2400 g: 26429 rpm, the floor: it lies above the 18827 rpm the motor turns at most at 22.20 V while drawing "
                            "at least the figure's 31.04 A") for n in pub_gives.notes)


def test_an_unverified_full_throttle_names_the_voltage_it_was_taken_at(cat):
    """The Full-throttle thrust proof of a point no current bounds names the voltage the figure was taken at, the full-throttle point's
    loaded voltage (the pack at no rotor current there), not the policy voltage behind the pack: on a crafted point at 21.37 V under a
    22.2 V policy voltage the proof reads 21.37 V."""
    pol = Policy()
    asm, req, rho = _s2306_build(cat, pol)
    ft = full_throttle(asm.aircraft, rho, twr_voltage(asm.aircraft, pol))
    crafted = dataclasses.replace(ft, verified=False, v_loaded=21.37)
    assert crafted.v_policy == pytest.approx(22.2)
    proof = next(p for p in compat_proofs(asm, req, pol, rho, ft=crafted) if p.interface == "Full-throttle thrust")
    assert proof.state == ProofState.UNVERIFIED and proof.margin.startswith("the thrust-to-weight reads the figure at the unloaded 21.37 V, an estimate")


def test_a_stored_build_is_read_with_its_live_full_throttle_figures(engine):
    """P4 of the PHY-012 review round 3: a build stored before its full-throttle figures existed (no rating current, no pack current,
    no stand figure) is read by the workshop, the guide and the wiring with the figures its stored selection gives on the catalogue now
    (wiring.live_build), never a lower figure standing in; a figure the build carries is read as it is; two builds' stand is the larger
    of theirs. With the stored parts gone from the catalogue nothing is computed: the stand line is unverified, matches no stand and
    stays unpriced, the pack leads read n/a, and the guide says the stand's rating is unverified."""
    pol = engine.policy
    req = RequirementSet(control_system="autonomous_onboard", payload_kg=2, range_km=12, wind="calm")
    build = engine.build(req)
    assert isinstance(build, Build)
    p = build.performance
    assert all(getattr(p, k) is not None for k in LIVE_FIGURES)
    stored = build.model_copy(update={"performance": p.model_copy(update={k: None for k in LIVE_FIGURES})})
    live = live_build(stored, req, pol, engine.cat)
    assert {k: getattr(live.performance, k) for k in LIVE_FIGURES} == {k: getattr(p, k) for k in LIVE_FIGURES}
    inp = inputs_from_builds([(stored, req)], pol, engine.cat)
    assert inp.max_motor_thrust_g == p.stand_thrust_g and inp.stand_note == ""
    assert [w.__dict__ for w in wiring(stored, req, pol, engine.cat)] == [w.__dict__ for w in wiring(build, req, pol, engine.cat)]
    assert tools_for(stored, req, pol, engine.cat) == tools_for(build, req, pol, engine.cat)
    marked = build.model_copy(update={"performance": p.model_copy(update={"stand_thrust_g": p.stand_thrust_g + 1000.0})})
    assert inputs_from_builds([(marked, req)], pol, engine.cat).max_motor_thrust_g == p.stand_thrust_g + 1000.0  # carried: read as it is
    half = build.model_copy(update={"performance": p.model_copy(update={"stand_thrust_g": p.stand_thrust_g + 1000.0, "pack_full_throttle_current_a": None})})
    filled = live_build(half, req, pol, engine.cat).performance  # only the figure it lacks is computed again; the one it carries stays
    assert (filled.stand_thrust_g, filled.pack_full_throttle_current_a) == (p.stand_thrust_g + 1000.0, p.pack_full_throttle_current_a)
    small_req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    small = engine.build(small_req)
    assert isinstance(small, Build) and small.performance.stand_thrust_g < p.stand_thrust_g
    both = inputs_from_builds([(small, small_req), (build, req)], pol, engine.cat)
    assert both.max_motor_thrust_g == max(small.performance.stand_thrust_g, p.stand_thrust_g) == p.stand_thrust_g
    gone = synthetic_catalogue()
    del gone.components[build.selection["roles"]["motor"]]
    assert live_build(stored, req, pol, gone) is stored
    inp = inputs_from_builds([(small, small_req), (stored, req)], pol, gone)
    words = f"the {stored.layout} {p.prop_in:g} in {p.cells}S build ({p.auw_g / 1000.0:.2f} kg)"
    assert inp.max_motor_thrust_g is None and inp.pack_lead_awg is None
    assert inp.stand_note == (f"unverified: {words} carries no thrust on the stand (no upper estimate of it: no figure measured at full throttle on the "
                              "propeller and no coefficient model, or a point measured below full throttle above them)")
    line = next(x for x in rule_propulsion_test(inp, pol, gone) if x.subtype == "thrust_stand")
    assert (line.component_id, line.line_usd) == (None, None) and line.spec == (f"rated above {pol.workshop_stand_margin:g} x the largest motor's thrust on the "
                                                                                f"stand at full charge; {inp.stand_note}")
    lead = wiring(stored, req, pol, gone)[0]
    assert (lead.gauge, lead.current_a) == ("n/a", None) and lead.note.startswith("unverified: no full-throttle pack current")
    esc = gone.get(build.selection["roles"]["esc"])  # a standalone ESC (role esc): its own record bounds the motor leads
    phase = next(w for w in wiring(stored, req, pol, gone) if w.carries == "three phase")
    assert phase.current_a == esc.cont_current_a and f"the {esc.name}'s {esc.cont_current_a:g} A continuous rating per channel" in phase.note
    tools = tools_for(stored, req, pol, gone)
    assert any(t.endswith(f"thrust stand rated above {pol.workshop_stand_margin:g} x the motor's thrust on the stand at full charge, which is unverified: "
                          "the build carries no stand figure (no upper estimate of it: no figure measured at full throttle on the propeller and no "
                          "coefficient model, or a point measured below full throttle above them)") for t in tools)
    assert tools[0] == f"soldering station: at least {pol.workshop_iron_w_heavy:g} W (pack leads are of an unverified gauge)"
    # an unverified lead gauge takes the heavy tooling, which also takes a thinner lead; no stripper or lug is matched to it
    tech = {x.name: x for x in rule_per_technician(inp, pol, gone)}
    station = next(x for x in tech.values() if x.subtype == "soldering")
    assert station.spec == f"≥ {pol.workshop_iron_w_heavy:.0f} W (pack leads are an unverified gauge (a build's pack lead is unverified))"
    strip = next(x for x in tech.values() if x.spec.startswith("strippers"))
    assert strip.spec == "strippers down to an unverified gauge (a build's pack lead is unverified)" and strip.component_id is None
    crimp = rule_crimping(inp, pol, gone)
    assert crimp and crimp[0].spec.endswith("lugs for an unverified gauge (a build's pack lead is unverified)") and all(x.component_id is None for x in crimp)


def test_the_budgets_workshop_cost_reads_the_stand_and_the_wirings_pack_lead(engine, monkeypatch):
    """The budget's workshop cost (WSH-014) is priced on the candidate's own figures: the thrust on the stand (physics stand_thrust) and
    the pack lead the wiring sizes (wiring.pack_lead_current: the hover current x connector_cont_margin against the pack's full-throttle
    current / connector_peak_factor), never the flight's full-throttle thrust or the hover current alone. Without a stand figure the
    stand is unpriced and named."""
    import rotorforge_engine.outputs.workshop as ws_mod
    from rotorforge_engine.outputs.wiring import pack_lead_current

    seen: list[tuple] = []
    real = ws_mod.workshop_cost_estimate

    def spy(cells, lead_a, stand_g, *args, **kwargs):
        seen.append((cells, lead_a, stand_g))
        return real(cells, lead_a, stand_g, *args, **kwargs)

    req = RequirementSet(control_system="autonomous_onboard", payload_kg=2, range_km=12, wind="calm", budget_usd=20000,
                         budget_scope={"aircraft": True, "workshop": True})
    build = engine.build(req)
    assert isinstance(build, Build)
    monkeypatch.setattr(ws_mod, "workshop_cost_estimate", spy)
    again = engine.reevaluate(build, {})
    assert isinstance(again, Build) and len(seen) == 1
    pol = engine.effective_policy(req)
    rho = air_density(req.altitude_m, req.temperature_c)
    asm = assemble(engine.cat, engine._selection_from(build.selection, {}), req, pol, rho)
    stand = stand_thrust(asm.aircraft.rotor, asm.aircraft.pack).thrust_g
    hs = hover_state(asm.aircraft, rho)
    assert seen[0] == (asm.sel.battery.cells, pack_lead_current(hs.pack_current_a, asm.pack_current.current_a, pol), stand)
    assert stand == build.performance.stand_thrust_g and seen[0][1] > hs.pack_current_a * pol.connector_cont_margin  # the full-throttle draw decides here
    cost, unpriced = real(12, 50.0, None, 18000.0, 6, 1250.0, 1, 1, pol, engine.cat)
    with_stand, _ = real(12, 50.0, 9000.0, 18000.0, 6, 1250.0, 1, 1, pol, engine.cat)
    assert "Thrust stand" in unpriced and cost < with_stand
    _cost, no_lead = real(12, None, 9000.0, 18000.0, 6, 1250.0, 1, 1, pol, engine.cat)  # the pack lead unverified: no stripper matched to it
    assert "Cutters, strippers, tweezers" in no_lead and "Cutters, strippers, tweezers" not in real(12, 50.0, 9000.0, 18000.0, 6, 1250.0, 1, 1, pol, engine.cat)[1]
