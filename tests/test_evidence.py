"""OUT-023: the evidence bundle per build (rotorforge_engine/outputs/evidence.py) on the synthetic fixture catalogue.

Every number in a bundle names its source, its policy key or the computation that produced it, and an unsourced input under a
computation stays unexplained; a field stripped of provenance is flagged and a field the record does not state is absent, never
unsourced, with what the computation uses in its place; a field an UNVERIFIED proof found absent is listed on its part; each
check's margin states the formula search.evaluate uses for it and each confidence figure its own computation; every figure,
check, proof, mass line, confidence figure and stored margin the re-evaluation or a stated formula does not reproduce is listed
with both values, key by key for a record; the engine constants a computation names follow the engine; a calibrated coefficient
names the table it came from and the fallback figure of merit its diameter table and pitch factor; each radio link names its
reach, the limit that sets it and every figure of its budget; every numeric part field carries a unit; the wiring and hardware
line names the masses and the motor current of its terms and its formula gives the line, as a frame specification's does (a
formula the engine no longer runs is listed); a figure no record states that the engine counts as zero (a part's mass, an
avionics part's power, a motor current no record or table states in the hardware line, a motor's max_current_a in the Monte
Carlo's thermal check) is listed and the build is never called fully sourced; the saved validation reports give the build
its size class (the UIUC sweep's numeric bounds; the eCalc calculator check's classes from its own SIZE_CLASSES, or its labels read
in their own words for a report another version wrote; the propulsion residual report of the PHY-002 tables and the SCR-038 bench
join by physics/validation.py DIAMETER_CLASSES); a saved eCalc result whose motor, propeller and pack match the build's parts joins
(and says how) while one that does not stays out, on each rule of the match; the saved simulator report joins the build it flew
and no other; malformed saved inputs are listed, never fatal; a refusal's bundle carries its numbers; the CLI writes JSON and
Markdown, exits 1 when a number is unexplained, a value not reproduced or a figure counted as zero, and the recorded command
reproduces the bundle byte for byte. Saved inputs: catalog_data/reports, the eCalc results of tests/fixtures/ecalc, the PHY-002
tables of tests/fixtures/ingest, the miniquadtestbench pages of tests_scrape/fixtures and the simulator run of
tests/fixtures/evidence (one README line per file in each folder).
"""
from __future__ import annotations

import json
import math
import re
import shlex
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "link"))
from synthetic_catalogue import synthetic_catalogue
from synthetic_link_parts import (
    ANTENNA_8DBI,
    GOGGLES_ANALOG_15DBI,
    GOGGLES_HIGH_GAIN,
    GOGGLES_NO_SENSITIVITY,
    GOGGLES_STD,
    RADIO_1W,
    RX_24,
    VTX_1W,
    VTX_1W_STATED_8KM,
    VTX_25MW,
    VTX_ANALOG_1W,
    link_catalogue,
)

from rotorforge_engine import Engine, Policy, RequirementSet, assembly
from rotorforge_engine import margins as margins_mod
from rotorforge_engine.calculator_check import SIZE_CLASSES as CALCULATOR_SIZE_CLASSES
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page
from rotorforge_engine.catalog.ingest.kde_pdf import parse_kde_performance
from rotorforge_engine.catalog.ingest.mqtb_html import validation_cases
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.compat.links import CONTROL, LINK_INTERFACES, VIDEO
from rotorforge_engine.optimise import AvionicsPlan, evaluate
from rotorforge_engine.outputs import evidence as ev
from rotorforge_engine.outputs.firmware import ardupilot_params
from rotorforge_engine.physics import air_density, full_throttle, hover_state, rating_current, twr_voltage
from rotorforge_engine.physics import atmosphere as atmosphere_mod
from rotorforge_engine.physics import performance as performance_mod
from rotorforge_engine.physics.atmosphere import G
from rotorforge_engine.physics.motor import MotorModel, esc_class_resistance
from rotorforge_engine.physics.rotor import TABLE_RHO, RotorUnit
from rotorforge_engine.physics.validation import residual_report
from rotorforge_engine.schema import Build, BuildSummary, ConfidenceBreakdown, Performance, Proof, ProofState, Refusal
from rotorforge_engine.schema import components as components_mod
from rotorforge_engine.schema import provenance as provenance_mod
from rotorforge_engine.schema.provenance import CostClass, Derivation, FieldProvenance, Licence, PublisherClass, Source
from rotorforge_sitl.harness.runner import frame_json_from_build

ROOT = Path(__file__).resolve().parents[1]
# the six reference aircraft as plain missions (tests/fixtures/profiles/README.md): the service's profiles ask a confidence of 0.90, which the
# fixture catalogue does not reach on the fibre aircraft; they are built on the sourced catalogue by tests/test_foundational_types.py
PROFILES = sorted((ROOT / "tests" / "fixtures" / "profiles").glob("0*.json"))
POLICY_FILE = ROOT / "catalog_data" / "policy" / "default.json"
REPORTS = ROOT / "catalog_data" / "reports"
FIX = Path(__file__).parent / "fixtures" / "evidence"
ECALC = Path(__file__).parent / "fixtures" / "ecalc"  # the PHY-004 calculations (README there)
ECALC_REPORT = REPORTS / "validation_ecalc_2026-11-07.json"  # the PHY-004 calculator check's report
MATCH = "s03_xing2-1404-3800_gemfan-3x1.8x3_4s-850"
OTHER = "s03_xing-x1303-5000_gemfan-3x2x3_3s-450"
LIION = "s07ref_xing2-2809-1250_gemfan-7x4x3_6s2p-p42a"
SITL_REPORT = FIX / "sitl" / "report_04_fibre_hexa.json"
SITL_BUILD = FIX / "sitl" / "build_04_fibre_hexa.json"
REFUSED = {"control_system": "fibre_human", "payload_kg": 5, "range_km": 15, "fibre_length_km": 15, "wind": "moderate"}  # acceptance: refused
UIUC = REPORTS / "validation_uiuc_2026-11-07.json"
INGEST = Path(__file__).parent / "fixtures" / "ingest"
MQTB = ROOT / "tests_scrape" / "fixtures" / "miniquadtestbench.com"
MQTB_PAGES = (287, 95, 32, 102)  # the four saved full results pages (tests_scrape/fixtures/README.md)
PROPULSION = "validation_propulsion.json"
LONG_RANGE = dict(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=10)  # the mission of profile 03, the 7-inch long range


def _req(profile: Path) -> RequirementSet:
    return RequirementSet.model_validate(json.loads(profile.read_text())["requirement"])


def _bundle(result, cat: Catalogue, policy: Policy, req: RequirementSet, profile: Path | None = None, ecalc=(), reports=(), sitl=None) -> dict:
    return ev.evidence_bundle(result, cat, policy, req, profile=ev.load_json_file(profile) if profile else None, catalogue_path="synthetic fixture",
                              policy_file=ev.load_json_file(POLICY_FILE), ecalc=list(ecalc), reports=list(reports), sitl=sitl, command="test")


def _fixture_dir(path: Path, edit=None) -> Path:
    """The synthetic fixture catalogue saved as a catalogue directory, with `edit(components)` applied to components.json."""
    synthetic_catalogue().save_dir(path)
    if edit is not None:
        comps = json.loads((path / "components.json").read_text())
        edit({c["id"]: c for c in comps})
        (path / "components.json").write_text(json.dumps(comps, indent=1))
    return path


def _kinds(obj, kind=None, path="$", out=None) -> list[tuple[str, object, str | None]]:
    """(path, number, the nearest explanation: 'source', 'policy_key', 'computation' or None) for every number; written apart from
    the module's walker so the test does not grade the walker with itself."""
    out = [] if out is None else out
    if isinstance(obj, dict):
        here = None if obj.get("unsourced") else kind  # a value marked unsourced is not explained by a computation that reads it
        src = obj.get("source")
        if isinstance(src, dict) and any(isinstance(src.get(k), str) and src.get(k) for k in ("url", "path", "source_id")):
            here = "source"
        elif isinstance(obj.get("policy_key"), str) and obj["policy_key"] in Policy.model_fields:
            here = "policy_key"
        elif (isinstance(obj.get("computation"), str) and obj["computation"].strip()) or (isinstance(obj.get("computation"), dict) and obj["computation"].get("formula")):
            here = "computation"
        for k, v in obj.items():
            if not (path == "$" and k == "unexplained"):
                _kinds(v, here, f"{path}.{k}", out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _kinds(v, kind, f"{path}[{i}]", out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        out.append((path, obj, kind))
    return out


@pytest.fixture(scope="module")
def default_policy() -> Policy:
    return Policy.load(POLICY_FILE)


def propulsion_report(policy: Policy) -> dict:
    """physics/validation.py residual_report over the PHY-002 manufacturer tables (KDE6213XF-108 and T-Motor U8II Pro, read from
    tests/fixtures/ingest as tests/test_physics_validation.py reads them) and the SCR-038 bench join (the four saved
    miniquadtestbench results pages, read as tests/test_fm_pitch.py reads them), as the producer gives it."""
    kde, _ = parse_kde_performance((INGEST / "kde_6213xf_108_performance.txt").read_text())
    _, _, tm = parse_component_page((INGEST / "tmotor_u8ii_pro_tables.html").read_text(), "motor", "T-Motor", "U8II Pro KV100")
    tables: list = [(f"KDE6213XF-108 {t['prop_name']} {t['voltage_v']:g} V", t) for t in kde]
    tables += [(f"T-Motor U8II Pro {t['prop_diameter_in']:g}x{t['prop_pitch_in']:g} {t['voltage_v']:g} V", t) for t in tm]
    tables += [c for uid in MQTB_PAGES for c in validation_cases((MQTB / f"motorinfo_uid{uid}_excerpt.html").read_text())]
    return residual_report(tables, policy)


@pytest.fixture(scope="module")
def reports_dir(tmp_path_factory, default_policy) -> Path:
    """One directory holding every saved validation report, for the CLI's --reports: catalog_data/reports (the UIUC sweep, the eCalc
    calculator check, the nightly catalogue validation) and the propulsion residual report, saved from its inputs."""
    d = tmp_path_factory.mktemp("evidence_reports")
    for p in sorted(REPORTS.glob("validation_*.json")):
        shutil.copyfile(p, d / p.name)
    (d / PROPULSION).write_text(json.dumps(propulsion_report(default_policy), indent=1))
    return d


def _reports(reports_dir: Path) -> list[ev.LoadedFile]:
    return ev.load_json_dir(reports_dir, "validation_*.json")


@pytest.fixture(scope="module")
def six(cat, default_policy, reports_dir):
    """The six reference profiles built on the fixture catalogue, each with its bundle (every saved report, the saved eCalc results, the simulator report)."""
    eng = Engine(cat, default_policy)
    reports, ecalc, sitl = _reports(reports_dir), ev.load_json_dir(ECALC), ev.load_json_file(SITL_REPORT)
    out = {}
    for p in PROFILES:
        req = _req(p)
        result = eng.build(req)
        out[p.stem] = (req, result, _bundle(result, cat, default_policy, req, p, ecalc, reports, sitl))
    return out


# ------------------------------------------------------------------------------------------------------------- every number
def test_every_number_in_the_six_bundles_names_a_source_a_policy_key_or_a_computation(six):
    for name, (_req_, result, b) in six.items():
        assert isinstance(result, Build), name
        found = _kinds(b)
        assert len(found) > 500, (name, len(found))  # a real bundle, not an empty one
        bare = [(p, v) for p, v, k in found if k is None]
        assert bare == [], (name, bare[:10])
        assert b["unexplained"] == [] and ev.unexplained_numbers(b) == []
        assert {k for _p, _v, k in found} == {"source", "policy_key", "computation"}
        # part fields are explained by their catalogue source, policy values by their key (the figure of merit interpolated at the
        # propeller's diameter is a computation on the policy table): not by a computation further up
        assert all(k == "source" for p, _v, k in found if ".parts[" in p and ".fields[" in p), name
        assert all(k == ("computation" if p.endswith(".interpolated.value") else "policy_key") for p, _v, k in found if p.startswith("$.policy_values[")), name
        assert "every number names its source" in b["summary"]


def test_the_walker_flags_a_number_nothing_explains():
    doc = {"a": {"b": 1.5}, "c": {"value": 2, "computation": "x / y"}, "d": {"policy_key": "not_a_policy_value", "value": 3},
           "e": {"source": {"url": ""}, "value": 4}, "f": {"policy_key": "thrust_derate", "value": 0.7, "inner": [5]}, "g": True,
           "h": {"value": 6, "computation": "4 x the motor's mass_g", "fields": [{"field": "motor.mass_g", "value": 7, "unsourced": "no provenance"},
                                                                              {"field": "motor.kv", "value": 8, "source": {"url": "https://example.invalid/m"}}]},
           "i": {"computation": "a computation over an input it names as unsourced", "inputs": {"unsourced": "no provenance", "nested": {"value": 9}}}}
    assert ev.unexplained_numbers(doc) == [{"path": "$.a.b", "value": 1.5}, {"path": "$.d.value", "value": 3}, {"path": "$.e.value", "value": 4},
                                           {"path": "$.h.fields[0].value", "value": 7}, {"path": "$.i.inputs.nested.value", "value": 9}]
    # a computation explains its result, never an input without a source; the input's own source still explains it
    assert {"path": "$.h.value", "value": 6} not in ev.unexplained_numbers(doc)


def test_an_unsourced_input_under_a_computation_stays_unexplained(tmp_path, default_policy):
    """The 1404 motor's mass_g loses its provenance: the field is flagged on its part, and the mass-table lines that read it (the
    motor's line, explained by its computation, 4 x the motor's mass_g, and the wiring and hardware line, whose fraction term
    multiplies the motors' mass) list the same field as an input whose number has no source."""
    d = _fixture_dir(tmp_path / "cat", lambda c: c["RF-MOT-S1404"]["provenance"].pop("mass_g"))
    cat = Catalogue.load_dir(d, allow_unsourced=True)
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["motor"] == "RF-MOT-S1404"
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    motor = next(p for p in b["build"]["parts"] if p["role"] == "motor")
    i, j = b["build"]["parts"].index(motor), next(k for k, f in enumerate(motor["fields"]) if f["field"] == "mass_g")
    line = next(m for m in b["build"]["mass_table"] if m.get("role") == "motor")
    k = b["build"]["mass_table"].index(line)
    assert line["computation"] == "4 x the motor's mass_g" and line["fields"][0]["unsourced"] == "no provenance" and "source" not in line
    hw = next(m for m in b["build"]["mass_table"] if m["item"] == "wiring, connectors, hardware")
    h, f = b["build"]["mass_table"].index(hw), next(n for n, r in enumerate(hw["fields"]) if r["field"] == "motor.mass_g")
    assert hw["fields"][f]["unsourced"] == "no provenance" and hw["formula_equal"] is True
    assert b["unexplained"] == [{"path": f"$.build.parts[{i}].fields[{j}].value", "value": motor["fields"][j]["value"]},
                                {"path": f"$.build.mass_table[{k}].fields[0].value", "value": motor["fields"][j]["value"]},
                                {"path": f"$.build.mass_table[{h}].fields[{f}].value", "value": motor["fields"][j]["value"]}]


def test_every_policy_value_the_engine_read_is_named_in_the_bundle(cat, default_policy, six):
    """Policy attribute reads recorded while search.evaluate runs the build's selection: every one is a policy value of the bundle.
    Policy.wind_ms and Policy.min_twr build a lookup of all three wind classes and read the one asked for; the other two classes are
    not used and are left out of the comparison."""
    fields, read = set(Policy.model_fields), set()

    class Recording(Policy):
        def __getattribute__(self, name):
            if name in fields:
                read.add(name)
            return super().__getattribute__(name)

    for name, (req, build, b) in six.items():
        eng = Engine(cat, default_policy)
        rec = Recording.model_validate(eng.effective_policy(req).model_dump())
        sel = eng._selection_from(build.selection, {})
        read.clear()
        assembly._ROTOR_CACHE.clear()  # the rotor unit reads its fallback values when it is built, not from the cache
        evaluate(cat, rec, req, sel, AvionicsPlan(aircraft=dict(sel.avionics), ground_kit=dict(sel.ground_kit)), seed=build.run.seed)
        named = {p["policy_key"] for p in b["policy_values"]} | {m["policy_key"] for m in b["margins"]["values"]}
        other = {f"{k}_{w}" for k in ("wind_ms", "min_twr") for w in ("calm", "moderate", "strong") if w != req.wind.value}
        assert read - named - other == set(), (name, sorted(read - named - other))
        for p in b["policy_values"]:
            assert p["meaning"] == Policy.model_fields[p["policy_key"]].description and p["origin"] and p["used_by"]


def test_each_performance_figure_has_its_computation_path_policy_values_and_derived_margins(six):
    _req_, build, b = six["01-3-inch-trainer"]
    perf = {f["figure"]: f for f in b["build"]["performance"]}
    assert set(perf) == set(Performance.model_fields)
    assert all(f.get("computation") and f.get("recomputed_equal") is True for f in perf.values())
    assert b["build"]["recomputed"]["performance_equal"] and b["build"]["recomputed"]["proofs_equal"]
    hover = perf["hover_power_w"]
    assert hover["value"] == build.performance.hover_power_w
    rotor = hover["computation"]["rotor"]
    assert rotor["path"] == "table" and rotor["rotor_notes"] == ["thrust table at 14.8 V, 3 in"]
    assert rotor["table"]["field"] == "motor.thrust_tables[0]" and rotor["table"]["source"]["url"] == "https://example.invalid/synthetic"
    assert {p["policy_key"] for p in hover["policy"]} >= {"avionics_overhead_w", "hardware_mass_fixed_g"}
    twr = {p["policy_key"]: p for p in perf["twr_derated"]["policy"]}
    assert twr["thrust_derate"]["value"] == 0.7 and twr["thrust_derate"]["origin"] == "profile conservative (the policy table's value)"
    assert twr["thrust_derate"]["meaning"] == Policy.model_fields["thrust_derate"].description
    pay = perf["max_payload_g"]
    floor = next(p for p in pay["policy"] if p["policy_key"] == "min_twr_calm")
    assert floor["derived_from_mission"] == "hover_floor" and floor["table_value"] == 1.9
    assert pay["derived"][0]["key"] == "hover_floor" and pay["derived"][0]["origin"] == "hover/landing phases in calm wind: profile floor"
    assert perf["hover_min"]["derived"][0] == {"key": "reserve_pct", "value": 10.0, "computation": "margins.derive for this request (see derived_margins)"}
    assert perf["prop_in"]["source"]["source_id"] == "src-synthetic-fixture" and perf["cells"]["fields"][0]["field"] == "battery.cells"
    assert perf["cruise_speed_kmh"]["computation"]["formula"].startswith("The ground speed with the least energy per metre")


SEARCH = ROOT / "rotorforge_engine" / "optimise" / "search.py"


def _check_operands(cand, used: Policy, dm, req: RequirementSet, rho: float) -> dict[str, tuple[float, float]]:
    """(value, limit) of every requirement check as search.evaluate compares them, worked out here from the evaluated candidate:
    an oracle written apart from evidence.py, so the test does not grade the module's formulas with themselves."""
    ac, sel = cand.asm.aircraft, cand.sel
    hs = hover_state(ac, rho)
    t_max = full_throttle(ac, rho, twr_voltage(ac, used)).thrust_per_rotor_n  # the one full-throttle point at the loaded pack (PHY-012)
    ops = {"thrust_to_weight": (cand.twr_derated, used.min_twr(req.wind.value)), "cruise_authority": (cand.cruise_authority, dm.cruise_authority_floor),
           "motor_out": (t_max * used.thrust_derate * (sel.rotors - 2) / (ac.takeoff_mass_g / 1000.0 * G), used.motor_out_twr),
           "endurance": (cand.mission.hover_min, req.endurance_min), "range": (cand.mission.range_km, req.range_km), "climb": (cand.climb_ms, used.min_climb_rate_ms),
           "throttle_headroom": (hs.duty, used.max_duty_hover), "sub_250g": (ac.takeoff_mass_g, 250.0), "max_dimension": (cand.asm.geometry.footprint_mm, req.max_dimension_mm),
           "pack_fraction": ((sel.battery.mass_g or 0.0) * sel.packs_total / ac.takeoff_mass_g, used.max_pack_mass_fraction),
           "budget": (cand.cost_aircraft + (cand.cost_ground if req.budget_scope.ground_kit else 0.0), req.budget_usd),
           "pack_power": (1.0 if math.isfinite(cand.mission.hover_min) else 0.0, 1.0)}
    if sel.motor_spec.max_current_a:
        ops["motor_thermal"] = (hs.pack_current_a / sel.rotors / sel.motor_spec.max_current_a, used.hover_current_fraction_max)
    if sel.frame is not None:
        ops["frame_rating"] = (ac.takeoff_mass_g, sel.frame.max_takeoff_mass_g
                               or used.frame_mtow_ref_g * (sel.frame.wheelbase_mm / 1000.0 / used.wheelbase_ref_m) ** used.frame_mtow_exponent)
    rated = [c.max_altitude_m for c in (sel.motor_spec, sel.battery) if c.max_altitude_m is not None]
    if rated:  # PHY-029: the operating altitude against the lowest rating the motor and the battery state
        ops["altitude_rating"] = (req.altitude_m, min(rated))
    if req.tethered():  # the hover inside the tether's share, and the pack's own minutes against the reserve (DECISIONS.md section 2)
        ops["tether_power"] = (hs.pack_w, req.tether_power_w * used.tether_power_fraction)
        ops["tether_reserve"] = (cand.mission.hover_min, used.tether_reserve_min)
    return ops


def test_each_check_margin_states_the_formula_search_evaluate_uses(six, cat, default_policy, tmp_path):
    """Every Check of search.evaluate has a stated margin formula, and on builds that carry all seventeen checks between them (the six
    profiles, a hexa with motor-out tolerance, a 3-inch build off its tables, a refused sub-250 g request's nearest build, a tethered
    aircraft, the 5-inch trainer at 1000 m on a motor rated to 3000 m) the stated formula applied to the check's value and limit gives the margin
    the build stores; the other direction would not."""
    names = set(re.findall(r'Check\("(\w+)"', SEARCH.read_text()))
    assert len(names) == 17 and names == set(ev.CHECK_BOUNDS)
    cases = [(name, req, result, b, cat) for name, (req, result, b) in six.items()]
    eng = Engine(cat, default_policy)
    for label, extra in (("motor out", {**json.loads(PROFILES[3].read_text())["requirement"], "motor_out_tolerance": True}),
                         ("sub 250 g", {"control_system": "radio_fpv", "prop_size_in": 3, "wind": "calm", "sub_250g": True, "max_dimension_mm": 400, "budget_usd": 2000}),
                         ("tethered", {"control_system": "gps_autopilot", "equipment_kg": 1.0, "equipment_w": 20, "endurance_min": 480, "wind": "moderate",
                                       "tether_m": 80, "tether_g_per_m": 12, "tether_power_w": 1500})):
        req = RequirementSet.model_validate(extra)
        result = eng.build(req)
        cases.append((label, req, result, _bundle(result, cat, default_policy, req), cat))

    def off_table(c):
        for t in c["RF-MOT-S1404"]["thrust_tables"]:
            t["prop_pitch_in"] = 4.0

    model_cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", off_table))
    req = _req(PROFILES[0])
    result = Engine(model_cat, default_policy).build(req)
    cases.append(("off the tables", req, result, _bundle(result, model_cat, default_policy, req), model_cat))

    def rated(c):  # the 5-inch motor states an altitude rating, as its own page would
        c["RF-MOT-S2306"]["max_altitude_m"] = 3000.0
        c["RF-MOT-S2306"]["provenance"]["max_altitude_m"] = c["RF-MOT-S2306"]["provenance"]["kv"]

    rated_cat = Catalogue.load_dir(_fixture_dir(tmp_path / "rated", rated))
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", altitude_m=1000)
    result = Engine(rated_cat, default_policy).build(req)
    assert isinstance(result, Build) and result.selection["roles"]["motor"] == "RF-MOT-S2306"
    cases.append(("rated to an altitude", req, result, _bundle(result, rated_cat, default_policy, req), rated_cat))
    seen: set[str] = set()
    for label, req, result, b, catalogue in cases:
        subject = b["build"] or b["refusal"]["nearest_build"]
        selection = result.selection if isinstance(result, Build) else result.nearest_feasible.selection
        cand, _rebuilt, eff = ev.reevaluate_selection(catalogue, default_policy, req, selection, result.run.seed)
        dm = margins_mod.derive(req, eff, cruise_speed_kmh=cand.cruise_speed_ms * 3.6)
        ops = _check_operands(cand, margins_mod.apply(eff, dm, req.wind.value), dm, req, air_density(req.altitude_m, req.temperature_c))
        for c in subject["requirement_checks"]:
            m, (value, limit) = c["margin"], ops[c["check"]]
            assert m["bound"] == ev.CHECK_BOUNDS[c["check"]] and m["computation"] == ev.MARGIN_FORMULAS[m["bound"]], (label, c["check"])
            stated = {"lower": value / limit - 1.0, "upper": limit / max(value, 1e-9) - 1.0, "pass_fail": value - 1.0}[m["bound"]]
            assert abs(m["value"] - stated) <= 5e-5 + 1e-12, (label, c["check"], m["value"], stated)  # the stored margin is the stated formula rounded to 4 decimals
            if m["bound"] != "pass_fail" and abs(stated) > 1e-3:
                other = limit / max(value, 1e-9) - 1.0 if m["bound"] == "lower" else value / limit - 1.0
                assert abs(m["value"] - other) > 1e-3, (label, c["check"])
            seen.add(c["check"])
    assert seen == names
    assert ev.MARGIN_FORMULAS["upper"].startswith("limit / value - 1") and ev.MARGIN_FORMULAS["lower"].startswith("value / limit - 1")


def test_policy_values_name_the_override_the_profile_and_a_derived_floor(cat, default_policy):
    """Under the standard profile with a user override at 40 C: the override and the profile are named as origins, and the motor's
    allowed hover current is the derived thermal fraction (the profile cap derated for the ambient), with the table's value beside it."""
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", temperature_c=40, margin_profile="standard", margin_overrides={"thrust_derate": 0.85})
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    b = _bundle(build, cat, default_policy, req)
    vals = {p["policy_key"]: p for p in b["policy_values"]}
    assert vals["thrust_derate"]["value"] == 0.85 and vals["thrust_derate"]["origin"] == "override (requirement margin_overrides)"
    assert vals["min_twr_calm"]["value"] == 1.7 and vals["min_twr_calm"]["origin"] == "profile standard"
    thermal = vals["hover_current_fraction_max"]
    assert thermal["table_value"] == 0.70 and thermal["value"] == pytest.approx(0.70 * (1 - 0.05 * 15 / 10))
    assert thermal["origin"] == "derived for this mission (thermal_fraction_max, see derived_margins); profile standard gives 0.7"
    assert "thrust_derate" in b["margins"]["differs_from_defaults"] and b["margins"]["profile"] == "standard"
    assert b["unexplained"] == []


def test_parts_carry_every_field_with_value_unit_source_licence_and_publisher_class(six, cat):
    _req_, build, b = six["01-3-inch-trainer"]
    parts = {p["role"]: p for p in b["build"]["parts"]}
    assert {p["bucket"] for p in parts.values()} == {"aircraft", "ground_kit", "fleet"}
    motor = {f["field"]: f for f in parts["motor"]["fields"]}
    assert set(motor) == set(cat.get("RF-MOT-S1404").spec_fields()) - {"thrust_tables"} | {"thrust_tables[0]", "thrust_tables[1]"}
    kv = motor["kv"]
    assert kv["value"] == 3800 and kv["unit"] == "RPM/V"
    assert kv["source"] == {"source_id": "src-synthetic-fixture", "derivation": "stated", "read_date": "2026-10-08", "url": "https://example.invalid/synthetic",
                            "publisher": "SYNTHETIC TEST FIXTURE", "publisher_class": "manufacturer", "licence": "commercial_ok"}
    table = motor["thrust_tables[0]"]
    assert table["value"]["voltage_v"] == 14.8 and len(table["value"]["points"]) == 8 and table["units"]["thrust_g"] == "g"
    stack = {f["field"]: f for f in parts["stack"]["fields"]}
    assert stack["fc.mcu"]["value"] == "STM32F405" and "provenance_from" not in stack["fc.mcu"] and "source" in stack["fc.mcu"]  # its own (CAT-049)
    battery = {f["field"]: f for f in parts["battery"]["fields"]}
    assert battery["capacity_mah"]["unit"] == "mAh" and battery["dims"]["units"] == {"l_mm": "mm", "w_mm": "mm", "h_mm": "mm"}
    price = parts["battery"]["price"]  # the cheapest live listing that ships to the US: the fixture's second store
    assert price["source"]["url"] == "https://example.invalid/cn/RF-BAT-S4S850" and price["unit_price_usd"] == 13.5 and price["source"]["read_date"] == "2026-10-08"
    assert parts["battery"]["line"] == {"line_usd": 13.5, "computation": "Unit price x quantity"}
    assert parts["motor"]["quantity"] == {"value": 4.0, "computation": "One per rotor: 4"}
    assert all(p["unsourced_fields"] == [] for p in parts.values())
    # the fixture's receiver states no input range, so its supply proof is UNVERIFIED and names the fields it lacks (ENG-151)
    assert parts["receiver"]["absent_fields"] == [{"field": f, "proofs": ["Supply for the receiver"]} for f in ("cells_max", "input_v_max", "input_v_min")]
    assert all(p["absent_fields"] == [] for role, p in parts.items() if role != "receiver")


def _numeric_schema_fields() -> dict[str, set[str]]:
    """Every field of every component schema whose type holds a number (int or float, alone, optional or in a list), by name, with
    the classes that carry it: written apart from the module so the test does not grade unit_for with itself."""
    import types
    import typing

    from pydantic import BaseModel

    def numeric(tp) -> bool:
        origin = typing.get_origin(tp)
        if tp in (int, float):
            return True
        if origin in (typing.Union, types.UnionType):
            return any(numeric(a) for a in typing.get_args(tp) if a is not type(None))
        if origin in (list, tuple):
            return any(numeric(a) for a in typing.get_args(tp))
        return False

    out: dict[str, set[str]] = {}
    for name in dir(components_mod):
        cls = getattr(components_mod, name)
        if isinstance(cls, type) and issubclass(cls, BaseModel) and cls is not BaseModel:
            for f, info in cls.model_fields.items():
                if numeric(info.annotation):
                    out.setdefault(f, set()).add(name)
    return out


def _part_field_units(b: dict) -> list[tuple[str, str]]:
    """(part role, field) of every numeric part field in a bundle that carries no unit: a number without `unit`, a list of numbers
    without `unit`, a structured value whose numeric keys lack a unit in `units`."""
    bare = []
    for part in b["build"]["parts"]:
        for f in part.get("fields", []):
            v = f["value"]
            number = isinstance(v, (int, float)) and not isinstance(v, bool)
            numbers = isinstance(v, list) and bool(v) and all(isinstance(x, (int, float)) for x in v)
            if (number or numbers) and not f.get("unit"):
                bare.append((part["role"], f["field"]))
            elif isinstance(v, (dict, list)) and not (isinstance(v, list) and all(isinstance(x, (int, float, str)) for x in v)):
                rows = v if isinstance(v, list) else [v]
                keys = {k for r in rows if isinstance(r, dict) for k, x in r.items() if isinstance(x, (int, float)) and not isinstance(x, bool)}
                bare += [(part["role"], f"{f['field']}.{k}") for k in keys if not (f.get("units") or {}).get(k)]
    return bare


def test_every_numeric_part_field_carries_its_unit(six, default_policy):
    """Every numeric spec field of every component schema has a unit (the coefficients are listed as dimensionless); in the six
    bundles and in a bundle of the radio-link parts every numeric part field carries it: transmit power in mW, sensitivity in dBm,
    antenna gains in dBi."""
    not_spec = {"warranty_months", "independent_tests"}  # ComponentBase.spec_fields leaves them out: no part field carries them
    assert {f for f in _numeric_schema_fields() if f not in not_spec and ev.unit_for(f) is None} == set()
    assert (ev.unit_for("power_mw_max"), ev.unit_for("sensitivity_dbm"), ev.unit_for("antenna_gain_dbi"), ev.unit_for("gain_dbi")) == ("mW", "dBm", "dBi", "dBi")
    assert ev.unit_for("ct0") == ev.unit_for("cp0") == "dimensionless"
    for name, (_req_, _build, b) in six.items():
        assert _part_field_units(b) == [], name
    cat = link_catalogue(VTX_1W, GOGGLES_HIGH_GAIN, RX_24, RADIO_1W)
    req = RequirementSet(**LONG_RANGE)
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    b = _bundle(build, cat, default_policy, req)
    assert _part_field_units(b) == []
    units = {(p["role"], f["field"]): f["unit"] for p in b["build"]["parts"] for f in p.get("fields", []) if "unit" in f}
    assert (units[("vtx", "power_mw_max")], units[("vtx", "antenna_gain_dbi")], units[("goggles", "sensitivity_dbm")], units[("radio", "power_mw_max")],
            units[("receiver", "antenna_gain_dbi")]) == ("mW", "dBi", "dBm", "mW", "dBi")


def test_a_frame_specification_names_its_policy_values(six, cat, default_policy):
    """The fibre hexa of profile 04 specifies its frame: the specification's mass names its policy values. A powertrain's nested
    records carry their own provenance: the saved simulator build (the SX6 powertrain the report flew; today's profile 04 takes a
    motor and a separate ESC, the powertrain's integrated ESC lacking the policy headroom over the full-throttle current at full
    charge, PHY-012) shows them."""
    _req_, build, b = six["04-fibre-human-pilot-3-kg-10-km"]
    frame = next(p for p in b["build"]["parts"] if p["role"] == "frame")
    assert frame["component_id"] == "SPEC-FRAME" and frame["reliability"] == {"value": 0.0, "policy_key": "frame_spec_reliability"}
    spec = frame["specification"]
    assert spec["mass_g"]["value"] == build.selection["frame_spec"]["mass_g"]
    assert {p["policy_key"] for p in spec["mass_g"]["policy"]} == {"frame_spec_mass_ref_g", "wheelbase_ref_m", "frame_spec_mass_exponent", "tip_clearance_fraction",
                                                                    "tip_clearance_min_mm", "frame_spec_hexa_factor"}
    assert frame["quantity"]["computation"] == "One per aircraft"
    flown = Build.model_validate(json.loads(SITL_BUILD.read_text()))
    fb = _bundle(flown, cat, default_policy, _req(PROFILES[3]), PROFILES[3])
    powertrain = {f["field"]: f for f in next(p for p in fb["build"]["parts"] if p["role"] == "powertrain")["fields"]}
    assert powertrain["motor.kv"]["value"] == 130 and powertrain["motor.kv"].get("provenance_from") is None  # the nested motor carries its own provenance
    assert powertrain["prop.diameter_in"]["value"] == 23
    assert powertrain["motor.mount_patterns"]["value"] == ["clamp"] and powertrain["motor.mount_patterns"]["unit"] is None  # a clamp is no spacing in mm
    charger = next(p for p in b["build"]["parts"] if p["role"] == "charger")
    assert charger["bucket"] == "fleet" and charger["quantity"]["computation"] == "One for the fleet"


def test_a_field_stripped_of_provenance_is_flagged(tmp_path, default_policy):
    """The 1404 motor (the fixture's only motor for a 3-inch propeller, so the build keeps it) loses the provenance of kv: the gate
    would keep it out of a build, so the catalogue is loaded with allow_unsourced; the bundle flags the field on its part and lists its
    number as unexplained."""
    d = _fixture_dir(tmp_path / "cat", lambda c: c["RF-MOT-S1404"]["provenance"].pop("kv"))
    cat = Catalogue.load_dir(d, allow_unsourced=True)
    assert not cat.get("RF-MOT-S1404").is_sourced(cat.publisher_of)
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["motor"] == "RF-MOT-S1404"
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    motor = next(p for p in b["build"]["parts"] if p["role"] == "motor")
    assert motor["unsourced_fields"] == ["kv"]
    field = next(f for f in motor["fields"] if f["field"] == "kv")
    assert field["unsourced"] == "no provenance" and "source" not in field and field["value"] == 3800
    i, j = b["build"]["parts"].index(motor), motor["fields"].index(field)
    assert {"path": f"$.build.parts[{i}].fields[{j}].value", "value": 3800} in b["unexplained"]
    assert all(u["value"] == 3800 for u in b["unexplained"])  # nothing else lost its explanation
    assert "unexplained number(s)" in b["summary"]
    md = ev.to_markdown(b)
    assert "Fields without a reliable source: kv." in md and f"$.build.parts[{i}].fields[{j}].value" in md


def test_a_field_an_unverified_proof_needed_is_listed_as_absent(tmp_path, default_policy):
    """The 1404 motor without its bolt pattern: the motor-to-frame proof is UNVERIFIED and the bundle lists the field it found absent."""
    def drop(c):
        c["RF-MOT-S1404"]["mount_patterns"] = []
        c["RF-MOT-S1404"]["provenance"].pop("mount_patterns")

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", drop))
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["motor"] == "RF-MOT-S1404"
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    motor = next(p for p in b["build"]["parts"] if p["role"] == "motor")
    assert motor["absent_fields"] == [{"field": "mount_patterns", "proofs": ["Motor to frame arm"]}]
    assert "mount_patterns" not in {f["field"] for f in motor["fields"]}
    proof = next(p for p in b["build"]["proofs"] if p["interface"] == "Motor to frame arm")
    assert proof["state"] == "unverified" and proof["absent"] == ["motor.mount_patterns"] and proof["fields"] == ["motor.mount_patterns", "frame.motor_mount_patterns"]
    others = [p["interface"] for p in b["build"]["proofs"] if p["state"] == "unverified" and p["interface"] != "Motor to frame arm"]
    assert others == ["Supply for the receiver"]  # the fixture's receiver states no input range (ENG-151)
    assert all(p["absent_fields"] == [] for p in b["build"]["parts"] if p["role"] not in ("motor", "receiver"))
    assert b["unexplained"] == []
    assert "Absent fields an UNVERIFIED proof needed: mount_patterns (Motor to frame arm)." in ev.to_markdown(b)


def test_every_proof_interface_of_the_builds_is_in_the_table_of_compared_fields(six):
    links = {}
    for name, (_req_, build, b) in six.items():
        for p in b["build"]["proofs"]:
            assert ev.proof_fields(p["interface"]) is not None, (name, p["interface"])
            assert p["fields"] is not None and "fields_note" not in p
            assert ("link" in p) is (p["interface"] in LINK_INTERFACES), (name, p["interface"])
            if p["interface"] in LINK_INTERFACES:
                links[(name, p["interface"])] = p
    # the fixture's radio parts state no link figures: each link the 10 km profiles fly on is UNVERIFIED and names what it lacks
    assert {k: (p["state"], p["absent"]) for k, p in links.items()} == {
        ("03-7-inch-long-range-10-km", "Control link range"): ("unverified", ["radio.power_mw_max", "radio.antenna_gain_dbi", "receiver.sensitivity_dbm", "receiver.antenna_gain_dbi"]),
        ("03-7-inch-long-range-10-km", "Video link range"): ("unverified", ["vtx.antenna_gain_dbi", "goggles.sensitivity_dbm", "goggles.antenna_gain_dbi"]),
        ("04-fibre-human-pilot-3-kg-10-km", "RF backup link range"): ("unverified", ["radio.power_mw_max", "radio.antenna_gain_dbi", "receiver.sensitivity_dbm", "receiver.antenna_gain_dbi"]),
        ("05-fibre-ai-ground-station-3-kg-10-km", "RF backup link range"): ("unverified", ["radio.power_mw_max", "radio.antenna_gain_dbi", "receiver.sensitivity_dbm", "receiver.antenna_gain_dbi"]),
    }
    video = links[("03-7-inch-long-range-10-km", "Video link range")]["link"]
    assert video["budget"] is None and video["reach_m"]["value"] is None and video["need_m"]["value"] == 10_000.0
    assert video["transmit_power"]["value"] == 1000.0 and video["transmit_dbm"]["value"] == pytest.approx(30.0) and video["fade_margin"]["value"] == 20.0
    unknown = Proof(interface="Something new", requirement="r", chosen="c", state=ProofState.UNVERIFIED, result="Cannot verify")
    entries, absent = ev.proofs_section([unknown], {})
    assert entries[0]["fields"] is None and "PROOF_FIELDS" in entries[0]["fields_note"] and absent == {}
    assert ev.proof_fields("Power for compute") == (("compute", "input_v_min"), ("compute", "input_v_max"), ("compute", "cells_max"))
    assert ev.proof_fields("12 V rail budget") == (("esc", "bec"), ("flight_controller", "bec"), ("pdb", "bec"))


def _fspl_reach_m(tx_mw: float, g_tx: float, g_rx: float, sens: float, fade: float, f_mhz: float) -> float:
    """The free-space reach worked by hand: 10^((P_tx dBm + G_tx + G_rx - sensitivity - fade - 20 log10(f Hz) - 20 log10(4 pi / c)) / 20)."""
    allowed = 10.0 * math.log10(tx_mw) + g_tx + g_rx - sens - fade
    return 10.0 ** ((allowed - 20.0 * math.log10(f_mhz * 1e6) - 20.0 * math.log10(4.0 * math.pi / 299_792_458.0)) / 20.0)


def test_each_radio_link_names_its_reach_the_limit_that_sets_it_and_every_figure_of_its_budget(default_policy):
    """The radio links of PHY-014 on the synthetic link parts: each link proof carries its link, whose need is the requirement's
    range, whose figures are the parts' fields with their sources (an antenna fitted to the transmitter in place of its own gain),
    whose fade margin is the policy's, and whose budget reach and received power the bundle evaluates again from those figures. The
    reach is the budget's or a maker's stated range, whichever is lower, and the bundle names which; an UNVERIFIED link names the
    fields it lacks; a refusal's nearest build carries its failing link with both distances."""
    req = RequirementSet(**LONG_RANGE)
    cat = link_catalogue(VTX_25MW, VTX_1W, GOGGLES_STD, GOGGLES_HIGH_GAIN, RX_24, RADIO_1W)
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    b = _bundle(build, cat, default_policy, req)
    links = {p["interface"]: p for p in b["build"]["proofs"] if p["interface"] in LINK_INTERFACES}
    assert set(links) == {CONTROL, VIDEO} and all(p["state"] == "ok" for p in links.values())
    video = links[VIDEO]["link"]
    reach = _fspl_reach_m(1000.0, 3.0, 21.0, -95.0, 20.0, 5800.0)  # 11.59 km (tests/test_link_range.py works it by hand)
    assert video["need_m"]["value"] == 10_000.0 and video["band"]["value"] == 5800 and video["band"]["field"] == "vtx.band_mhz"
    assert (video["transmit_power"]["field"], video["transmit_power"]["value"], video["transmit_gain"]["field"], video["receive_gain"]["value"],
            video["sensitivity"]["value"]) == ("vtx.power_mw_max", 1000.0, "vtx.antenna_gain_dbi", 21.0, -95.0)
    assert all("source" in video[k] for k in ("band", "transmit_power", "transmit_gain", "receive_gain", "sensitivity"))
    assert video["fade_margin"]["policy_key"] == "link_fade_margin_db" and video["fade_margin"]["value"] == 20.0
    assert video["budget"]["budget_reach_m"]["value"] == pytest.approx(reach, rel=1e-9) and video["budget"]["budget_reach_m"]["formula_equal"] is True
    # in free space the margin at the need is the loss between the need and the reach: 20 log10(reach / need), +1.3 dB here
    assert video["budget"]["received_dbm_at_need"]["formula_equal"] is True
    assert video["budget"]["margin_at_need_db"]["value"] == pytest.approx(20.0 * math.log10(reach / 10_000.0), abs=1e-9) and round(video["budget"]["margin_at_need_db"]["value"], 1) == 1.3
    assert video["reach_m"] == {"value": pytest.approx(reach, rel=1e-9), "governed_by": "link budget", "computation": video["reach_m"]["computation"]}
    assert video["limit"] == "link budget with the 20 dB fade margin" and video["ratio"]["value"] == pytest.approx(reach / 10_000.0) and video["state"] == "ok"
    assert links[CONTROL]["link"]["reach_m"]["value"] == pytest.approx(_fspl_reach_m(1000.0, 2.0, 2.0, -108.0, 20.0, 2400.0), rel=1e-9)  # 12.51 km
    assert links[VIDEO]["fields"] == ["vtx.power_mw_max", "vtx.antenna_gain_dbi", "vtx.max_range_km", "goggles.sensitivity_dbm", "goggles.antenna_gain_dbi",
                                      "goggles.max_range_km", "vtx.band_mhz"]
    assert [p["policy_key"] for p in links[VIDEO]["policy"]] == ["link_fade_margin_db"] and b["unexplained"] == [] and b["not_reproduced"] == []
    # a maker's stated range below the budget's reach sets the reach, and the bundle says so
    stated = link_catalogue(VTX_1W_STATED_8KM, GOGGLES_HIGH_GAIN, RX_24, RADIO_1W)
    req7 = RequirementSet(**{**LONG_RANGE, "range_km": 7})
    build = Engine(stated, default_policy).build(req7)
    assert isinstance(build, Build)
    video = next(p for p in _bundle(build, stated, default_policy, req7)["build"]["proofs"] if p["interface"] == VIDEO)["link"]
    assert video["reach_m"]["value"] == 8000.0 and video["reach_m"]["governed_by"] == "stated maximum range" and video["stated_maximum_range"]["value"] == 8000.0
    assert video["limit"].startswith("Synthetic 1 W digital air unit rated 8 km's stated maximum range; the budget alone allows 11.59 km")
    assert {f["field"]: f.get("value") for f in video["stated_maximum_range"]["fields"]} == {"vtx.max_range_km": 8.0, "goggles.max_range_km": None}
    # an antenna fitted to the transmitter gives the transmit gain, and the link names its field
    fitted = link_catalogue(VTX_ANALOG_1W, GOGGLES_ANALOG_15DBI, ANTENNA_8DBI)
    build = Engine(fitted, default_policy).build(req)
    assert isinstance(build, Build)
    video = next(p for p in _bundle(build, fitted, default_policy, req)["build"]["proofs"] if p["interface"] == VIDEO)
    assert video["link"]["transmit_gain"]["field"] == "antenna.gain_dbi" and video["link"]["transmit_gain"]["value"] == 8.0
    assert "antenna.gain_dbi" in video["fields"] and "vtx.antenna_gain_dbi" not in video["fields"] and video["state"] == "ok"
    assert video["link"]["reach_m"]["value"] == pytest.approx(_fspl_reach_m(1000.0, 8.0, 15.0, -95.0, 20.0, 5800.0), rel=1e-9)  # 10.33 km
    # goggles that publish no sensitivity leave the video link UNVERIFIED, and the bundle names that field and no other
    blind = link_catalogue(VTX_1W, GOGGLES_NO_SENSITIVITY, RX_24, RADIO_1W)
    build = Engine(blind, default_policy).build(req)
    assert isinstance(build, Build)
    b = _bundle(build, blind, default_policy, req)
    video = next(p for p in b["build"]["proofs"] if p["interface"] == VIDEO)
    assert video["state"] == "unverified" and video["absent"] == ["goggles.sensitivity_dbm"] and video["link"]["budget"] is None
    assert next(p for p in b["build"]["parts"] if p["role"] == "goggles")["absent_fields"] == [{"field": "sensitivity_dbm", "proofs": [VIDEO]}]
    # every pairing short of the farthest point: the refusal's nearest build carries the failing link with both distances
    short = link_catalogue(VTX_25MW, GOGGLES_STD, GOGGLES_HIGH_GAIN)
    r = Engine(short, default_policy).build(req)
    assert isinstance(r, Refusal) and r.constraint == "link_range"
    b = _bundle(r, short, default_policy, req)
    video = next(p for p in b["refusal"]["nearest_build"]["proofs"] if p["interface"] == VIDEO)
    assert video["state"] == "fail" and video["link"]["state"] == "fail" and video["link"]["need_m"]["value"] == 10_000.0
    assert video["link"]["reach_m"]["value"] == pytest.approx(_fspl_reach_m(25.0, 3.0, 21.0, -95.0, 20.0, 5800.0), rel=1e-9)  # 1.83 km
    assert b["unexplained"] == []


def test_a_stored_figure_the_selection_no_longer_gives_is_listed_as_not_reproduced(six, cat, default_policy):
    """A build whose stored values differ from the engine's re-evaluation (here edited: hover endurance, a motor mass line, the
    climb check's margin, the run's catalogue hash): each differing value is marked recomputed_equal false with the value the
    engine gives, listed under not_reproduced with both values (a record key by key, never a whole record against a single value),
    and counted in the summary; the untouched entries stay equal."""
    req, build, _b = six["01-3-inch-trainer"]
    perf = build.performance
    motor_line = next(m for m in build.mass_table if m.item.startswith("4 x motor"))
    mass = [m.model_copy(update={"mass_g": m.mass_g + 1.0}) if m is motor_line else m for m in build.mass_table]
    climb_margin = next(c["margin"] for c in build.requirement_checks if c["check"] == "climb")
    checks = [{**c, "margin": c["margin"] + 0.5} if c["check"] == "climb" else c for c in build.requirement_checks]
    run = build.run.model_copy(update={"catalogue_hash": "0000000000000000"})  # as if made on another catalogue; the seed is kept
    edited = build.model_copy(update={"performance": perf.model_copy(update={"hover_min": perf.hover_min + 1.0}), "mass_table": mass, "requirement_checks": checks,
                                      "run": run})
    b = _bundle(edited, cat, default_policy, req, PROFILES[0])
    figures = {f["figure"]: f for f in b["build"]["performance"]}
    hover = figures["hover_min"]
    assert hover["recomputed_equal"] is False and hover["value"] == perf.hover_min + 1.0 and hover["recomputed_value"] == perf.hover_min
    assert all(f["recomputed_equal"] is True and "recomputed_value" not in f for name, f in figures.items() if name != "hover_min")
    line = next(m for m in b["build"]["mass_table"] if m["item"] == motor_line.item)
    # the line's stated formula (4 x the motor's mass_g) and the re-evaluation both give the unedited mass
    assert line["formula_equal"] is False and line["formula_value"] == pytest.approx(motor_line.mass_g)
    assert line["recomputed_equal"] is False and line["recomputed_value"]["mass_g"] == motor_line.mass_g and line["recomputed_value"]["provenance"] == motor_line.provenance
    assert all(m["recomputed_equal"] is True for m in b["build"]["mass_table"] if m["item"] != motor_line.item)
    climb = next(c for c in b["build"]["requirement_checks"] if c["check"] == "climb")
    assert climb["recomputed_equal"] is False and climb["recomputed_value"]["margin"] == climb_margin and climb["margin"]["value"] == climb_margin + 0.5
    assert all(c["recomputed_equal"] is True for c in b["build"]["requirement_checks"] if c["check"] != "climb")
    assert all(p["recomputed_equal"] is True for p in b["build"]["proofs"])
    flags = b["build"]["recomputed"]
    assert (flags["performance_equal"], flags["mass_table_equal"], flags["requirement_checks_equal"], flags["proofs_equal"], flags["confidence_equal"]) == (False, False, False, True, True)
    assert flags["only_in_recomputed"] == []
    i = b["build"]["performance"].index(hover)
    k = b["build"]["mass_table"].index(line)
    c = b["build"]["requirement_checks"].index(climb)
    assert [(u["path"], u["name"], u["value"], u["compared_with"]) for u in b["not_reproduced"]] == [
        (f"$.build.mass_table[{k}]", f"{motor_line.item}.mass_g", motor_line.mass_g + 1.0, motor_line.mass_g),  # the re-evaluation
        (f"$.build.mass_table[{k}]", motor_line.item, motor_line.mass_g + 1.0, pytest.approx(motor_line.mass_g)),  # the formula
        (f"$.build.performance[{i}]", "hover_min", perf.hover_min + 1.0, perf.hover_min),
        (f"$.build.requirement_checks[{c}]", "climb.margin", climb_margin + 0.5, climb_margin),
        ("$.run", "run.catalogue_hash", "0000000000000000", cat.hash()),
    ]
    assert b["run"]["recomputed_equal"] is False and b["run"]["recomputed_value"]["catalogue_hash"] == cat.hash()
    assert b["unexplained"] == [] and b["summary"].endswith("; every number names its source, policy key or computation; 5 value(s) not reproduced")
    md = ev.to_markdown(b)
    assert "## Re-evaluation" in md and f"| $.build.requirement_checks[{c}] | climb.margin | {climb_margin + 0.5:.6g} | {climb_margin:.6g} |" in md
    assert f"| $.run | run.catalogue_hash | 0000000000000000 | {cat.hash()} |" in md


def test_entries_only_one_side_carries_are_listed_key_by_key(six, cat, default_policy):
    """A check, a proof and a mass line the result carries that the re-evaluation does not give (here added to the stored build),
    and ones the re-evaluation gives that the result does not carry (here dropped from it): each listed key by key with the
    missing side null; the run, the proofs and the mass lines left alone stay equal."""
    req, build, _b = six["01-3-inch-trainer"]
    assert req.endurance_min is None  # so the re-evaluation gives no endurance check
    made_up = {"check": "endurance", "ok": True, "asked": "at least 5 min", "got": "6 min", "margin": 0.2}
    climb = next(c for c in build.requirement_checks if c["check"] == "climb")
    checks = [c for c in build.requirement_checks if c["check"] != "climb"] + [made_up]
    proofs = build.proofs[1:]
    edited_proof = build.proofs[1].model_copy(update={"result": "edited"})
    battery_line = next(m for m in build.mass_table if "battery" in m.item)
    mass = [m for m in build.mass_table if m is not battery_line]
    edited = build.model_copy(update={"requirement_checks": checks, "proofs": [edited_proof, *proofs[1:]], "mass_table": mass})
    b = _bundle(edited, cat, default_policy, req, PROFILES[0])
    flags = b["build"]["recomputed"]
    assert (flags["requirement_checks_equal"], flags["proofs_equal"], flags["mass_table_equal"]) == (False, False, False)
    extra = {(x["section"], x.get("check") or x.get("interface") or x.get("item")) for x in flags["only_in_recomputed"]}
    assert extra == {("requirement_checks", "climb"), ("proofs", build.proofs[0].interface), ("mass_table", battery_line.item)}
    rows = {u["name"]: (u["value"], u["compared_with"]) for u in b["not_reproduced"]}
    assert {k: rows[f"climb.{k}"] for k in ev.CHECK_KEYS} == {k: (None, climb[k]) for k in ev.CHECK_KEYS}
    assert {k: rows[f"endurance.{k}"] for k in ev.CHECK_KEYS} == {k: (made_up[k], None) for k in ev.CHECK_KEYS}
    first = build.proofs[0]
    assert rows[f"{first.interface}.state"] == (None, first.state.value) and rows[f"{first.interface}.result"] == (None, first.result)
    assert rows[f"{edited_proof.interface}.result"] == ("edited", build.proofs[1].result)
    assert rows[f"{battery_line.item}.mass_g"] == (None, battery_line.mass_g) and rows[f"{battery_line.item}.provenance"] == (None, battery_line.provenance)
    proof = next(p for p in b["build"]["proofs"] if p["interface"] == edited_proof.interface)
    assert proof["recomputed_equal"] is False and proof["recomputed_value"]["result"] == build.proofs[1].result
    assert b["unexplained"] == [] and all(not isinstance(u["value"], dict) and not isinstance(u["compared_with"], dict) for u in b["not_reproduced"])
    assert ev.pair_entries(["a", "b", "a"], ["a", "a", "c"]) == ([0, None, 1], [2])  # the k-th of a repeated name pairs with the k-th


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else 0.5 * (s[m - 1] + s[m])


@pytest.mark.parametrize("path", ["model", "fallback", "calibrated"])
def test_a_figure_off_the_table_names_its_path_the_part_fields_and_the_policy_values(path, tmp_path, default_policy, reports_dir):
    """The 3-inch build off its motor's tables. Model: the tables are moved to another pitch, so none matches the propeller (and none
    gives a published maximum on it, PHY-012) and the propeller's own ct0 and cp0 drive the DC motor model, behind the ESC's series
    resistance from eCalc's class table; the model gives the full-throttle thrust and rpm. Fallback: the tables keep the propeller but
    are moved to 0.9 of their voltages and state no rpm, so none matches the pack, none calibrates a coefficient, and the propeller
    loses its own: hover power is momentum theory with the policy figure of merit (the diameter table times the pitch factor), the
    full-throttle thrust is the published maximum measured on this propeller (held at its voltage, below the loaded pack), and with no
    rpm anywhere the rpm is the motor's no-load estimate at the loaded voltage. Calibrated: the tables are moved to another pitch and
    the propeller loses its coefficients, so assembly calibrates ct0 and cp0 from the motor's first table at the propeller's diameter
    and blade count (its 14.8 V table's top thrust tripled, test-only); the model gives the full-throttle thrust. The rotor path, the
    full-throttle rpm and the full-throttle point each name that table with its source and the calibrated coefficients, which an
    oracle written here from the stated computation gives again."""
    def edit(c):
        for t in c["RF-MOT-S1404"]["thrust_tables"]:
            if path in ("model", "calibrated"):
                t["prop_pitch_in"] = 4.0
            else:
                t["voltage_v"] = round(t["voltage_v"] * 0.9, 6)
                for q in t["points"]:
                    q["rpm"] = None
                    q["voltage_v"] = t["voltage_v"]
        if path in ("fallback", "calibrated"):
            for k in ("ct0", "cp0"):
                c["RF-PRP-S3025"].pop(k)
                c["RF-PRP-S3025"]["provenance"].pop(k)
        if path == "calibrated":
            top = max(c["RF-MOT-S1404"]["thrust_tables"][0]["points"], key=lambda q: q["thrust_g"])
            top["thrust_g"] *= 3

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", edit))
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["propeller"] == "RF-PRP-S3025"
    b = _bundle(build, cat, default_policy, req, PROFILES[0], reports=_reports(reports_dir))
    perf = {f["figure"]: f for f in b["build"]["performance"]}
    rotor = perf["hover_power_w"]["computation"]["rotor"]
    assert rotor["path"] == ("model" if path == "calibrated" else path) and "table" not in rotor
    keys = {p["policy_key"] for p in perf["hover_power_w"]["policy"]}
    motor = cat.get("RF-MOT-S1404")
    assert not hasattr(MotorModel(kv=1.0), "esc_efficiency")  # the ESC is a series resistance (PHY-012), no efficiency constant
    held = cat.get(build.selection["roles"].get("stack") or build.selection["roles"]["esc"])  # the ESC, or the stack that carries it
    esc = held.esc if isinstance(held, components_mod.Stack) else held
    assert esc.resistance_ohm is None  # no sourced resistance of its own: eCalc's class for its rating
    want = esc_class_resistance(default_policy.esc_resistance_by_class, esc.cont_current_a)
    assert want is not None and rotor["esc"]["value"] == want[0] and rotor["esc"]["formula_equal"] is True and "esc_resistance_by_class" in keys
    row = next(q for q in perf["hover_power_w"]["policy"] if q["policy_key"] == "esc_resistance_by_class")
    assert (row["at_cont_current_a"], row["class_row"]["class_a"], row["class_row"]["ohms"]) == (esc.cont_current_a, want[1], want[0])
    assert row["value"] == default_policy.esc_resistance_by_class and row["meaning"] == Policy.model_fields["esc_resistance_by_class"].description
    vs = default_policy.value_sources["esc_resistance_by_class"]  # eCalc's classes: private use, a membership, read on the calculator
    assert row["value_source"] == {"source_id": vs.source.id, "publisher": "eCalc", "url": "https://www.ecalc.ch/xcoptercalc.php", "publisher_class": "professional_database",
                                   "licence": "private_use", "cost": "membership", "derivation": "read_calculator", "read_date": "2026-11-07", "note": vs.note}
    assert rotor["motor"] == (f"DC model from KV, Rm and Io behind the ESC's series resistance of {want[0]:g} ohm (esc): the ESC's loss I^2 R at the motor "
                              "current, and at full throttle the motor sees the ESC input voltage less I R (physics/motor.py MotorModel)")
    rpm = perf["tip_mach"]["computation"]["full_throttle_rpm"]
    top = perf["twr_derated"]["computation"]["full_throttle"]
    assert top["esc"]["value"] == want[0] and top["thrust"].get("formula_equal", True) is True and top["loaded_voltage"]["formula_equal"] is True
    fields = {f["field"]: f for f in rotor["fields"]}
    if path == "model":
        assert rotor["propeller"] == "ct0 and cp0 from the propeller record" and rotor["motor"].startswith("DC model from KV, Rm and Io")
        assert set(fields) == {"propeller.ct0", "propeller.cp0", "motor.kv", "motor.rm_ohm", "motor.io_a"} and "calibrated_from" not in rotor
        assert all("source" in f for f in rotor["fields"]) and "figure_of_merit_by_diameter" not in keys
        assert [(c["coefficient"], c["from"], "source" in c) for c in rotor["coefficients"]] == [("ct0", "the propeller record", True), ("cp0", "the propeller record", True)]
        assert top["bound_by"] == "model" and top["thrust"]["formula_equal"] is True and "table" not in top
        assert rpm["from"] == "model" and rpm["how"].startswith("The coefficient model's own full-throttle point on the loaded pack") and "formula_value" not in rpm
        assert rpm["esc"]["value"] == want[0]  # the ESC's drop enters the model's full-throttle rpm
    elif path == "fallback":
        # main's fallback figure of merit: 0.42 by diameter at 3 in x 1.22 at pitch ratio 2.5 / 3 (the 3 in row: 1.26 at 0.8, 1.02 at 1.0)
        assert rotor["rotor_notes"][0] == "rpm estimated from a typical ct0 (no coefficient in catalogue)"
        # the motor states Rm and Io, so the DC model counts the ESC's loss once, I^2 R at the motor current (PHY-012)
        assert re.fullmatch(rf"ESC loss \d+\.\d\d W per rotor: I\^2 R at \d+\.\d A through the ESC's {want[0]:.4f} ohm", rotor["rotor_notes"][1])
        assert rotor["rotor_notes"][2:] == [("no cp0: momentum theory with figure of merit 0.51 (0.42 at 3 in x 1.22 at pitch ratio 0.83; policy "
                                             "figure_of_merit_by_diameter and figure_of_merit_pitch_factor)")]
        assert rotor["propeller"].startswith("no ct0 and no cp0: momentum theory with the policy figure of merit")
        fm = rotor["figure_of_merit"]
        assert fm["by_diameter"]["value"] == 0.42 and fm["pitch_ratio"]["value"] == pytest.approx(2.5 / 3.0) and fm["pitch_factor"]["value"] == pytest.approx(1.22)
        assert fm["value"] == pytest.approx(0.42 * 1.22) and fm["formula_equal"] is True and fm["note"].startswith("0.42 at 3 in x 1.22 at pitch ratio 0.83")
        by_d = next(p for p in perf["hover_power_w"]["policy"] if p["policy_key"] == "figure_of_merit_by_diameter")
        factor = next(p for p in perf["hover_power_w"]["policy"] if p["policy_key"] == "figure_of_merit_pitch_factor")
        assert by_d["at_diameter_in"] == 3.0 and by_d["interpolated"]["value"] == 0.42
        assert factor["at_diameter_in"] == 3.0 and factor["at_pitch_ratio"] == pytest.approx(2.5 / 3.0) and factor["interpolated"]["value"] == pytest.approx(1.22)
        assert "electrical_efficiency_fallback" not in keys  # the motor has Rm and Io
        assert fields["propeller.ct0"]["in_place"].startswith("physics/propeller.py typical_ct0") and fields["propeller.cp0"]["in_place"].startswith("momentum theory")
        ct0_row = next(c for c in rotor["coefficients"] if c["coefficient"] == "ct0")
        assert ct0_row["in_place"]["value"] == pytest.approx(0.13 * (1.0 + 0.5 * (2.5 / 3.0 - 0.5)))  # typical_ct0 of a three-blade propeller
        assert top["bound_by"] == "published" and top["table"]["field"].startswith("motor.thrust_tables[")
        idx = int(re.fullmatch(r"motor\.thrust_tables\[(\d+)\]", top["table"]["field"]).group(1))
        assert top["figure"]["thrust_g"] == max(p.thrust_g for p in motor.thrust_tables[idx].points) and top["figure"]["voltage_v"] == motor.thrust_tables[idx].voltage_v
        assert top["loaded_voltage_v"] > top["figure"]["voltage_v"] and top["thrust"]["formula_equal"] is True  # held at its voltage, density-scaled
        assert "prop coefficients calibrated" not in " ".join(b["build"]["assembly_notes"])
        assert ("no coefficients calibrated from the motor's 13.32 V table at this propeller's diameter: its points give no ct0 and no cp0 (ct0 needs rpm "
                "and thrust, cp0 rpm and power or current)") in b["build"]["assembly_notes"]
        uiuc = next(v for v in b["cross_checks"]["validation"] if v["report"]["path"].endswith(UIUC.name))
        assert uiuc["statistic_for_build"].startswith("fallback_points (per point) and fallback (per file)")
        assert "fallback_diameter_only" in uiuc["statistic_for_build"] and uiuc["policy_compared"] == {"figure_of_merit_by_diameter": True, "figure_of_merit_pitch_factor": True}
        # no torque curve and no rpm with the figure or in a matched table, but the motor has Rm and Io: the engine's fallback is the DC
        # model's no-load rpm at the loaded voltage, not 0.9 KV V; the tip Mach reads it at full charge (PHY-029), above the nominal point's
        v = rpm["loaded_voltage_v"]
        assert rpm["from"] == "fallback" and rpm["how"].startswith("The motor's no-load estimate at the loaded voltage, KV x (V - Io x Rm)")
        assert v > top["loaded_voltage_v"] and rpm["formula_value"] == pytest.approx(motor.kv * (v - motor.io_a * motor.rm_ohm)) and rpm["formula_equal"] is True
        assert rpm["rpm"] == pytest.approx(rpm["formula_value"], rel=1e-9) and rpm["rpm"] != pytest.approx(0.9 * motor.kv * v, rel=1e-3)
        assert {f["field"] for f in rpm["fields"]} == {"motor.kv", "motor.rm_ohm", "motor.io_a"}
    else:
        # the oracle: the stated computation (medians of T / (rho n^2 D^4) and of (i - Io) rpm / KV / (rho n^3 D^5) at the table's density,
        # i the winding current of the energy balance electrical power = (rpm / KV + i Rm) i, PHY-032)
        table = motor.thrust_tables[0]
        d_m, pts = table.prop_diameter_in * 0.0254, [q for q in table.points if q.rpm and q.thrust_g > 0]
        ct0 = _median([q.thrust_g / 1000.0 * G / (TABLE_RHO * (q.rpm / 60.0) ** 2 * d_m**4) for q in pts])

        def winding_a(q) -> float:
            e, p_elec = q.rpm / motor.kv, q.power_w if q.power_w is not None else (q.voltage_v or table.voltage_v) * q.current_a
            return (math.sqrt(e * e + 4.0 * motor.rm_ohm * p_elec) - e) / (2.0 * motor.rm_ohm)

        cp0 = _median([(winding_a(q) - motor.io_a) * q.rpm / motor.kv / (TABLE_RHO * (q.rpm / 60.0) ** 3 * d_m**5) for q in pts])
        source = {"source_id": "src-synthetic-fixture", "derivation": "stated", "read_date": "2026-10-08", "url": "https://example.invalid/synthetic",
                  "publisher": "SYNTHETIC TEST FIXTURE", "publisher_class": "manufacturer", "licence": "commercial_ok"}
        assert "prop coefficients calibrated from the motor's 14.8 V table" in b["build"]["assembly_notes"]
        assert top["bound_by"] == "model" and top["thrust"]["formula_equal"] is True
        for where in (rotor, rpm, top):  # the rotor path, the full-throttle rpm and the full-throttle point each name the calibration
            assert where["propeller"] == "ct0 and cp0 calibrated from the motor's thrust table (calibrated_from)"
            cal = where["calibrated_from"]
            # assembly took the motor's first table at this diameter and blade count; the bundle names every table that gives the
            # coefficients again, and on this synthetic catalogue (one ct0 and cp0 for every point) both tables give them to the bit
            named = [cal["table"]] if "table" in cal else cal["tables"]
            first = next(t for t in named if t["field"] == "motor.thrust_tables[0]")
            assert first["voltage_v"] == table.voltage_v and first["source"] == source and all(t["source"] == source for t in named)
            assert cal["air_density_kg_m3"]["value"] == TABLE_RHO
            rows = {c["coefficient"]: c for c in where["coefficients"]}
            assert rows["ct0"]["value"] == pytest.approx(ct0, rel=1e-12) and rows["cp0"]["value"] == pytest.approx(cp0, rel=1e-12)
            assert all(r["formula_equal"] is True and r["computation"].startswith("physics/propeller.py calibrate_from_table") for r in rows.values())
            got = {f["field"]: f for f in where["fields"]}
            assert got["propeller.ct0"]["absent"] is True and got["propeller.ct0"]["in_place"].startswith("calibrated from the motor's thrust table")
        assert cat.get("RF-PRP-S3025").ct0 is None and "figure_of_merit_by_diameter" not in keys and "figure_of_merit" not in rotor
        assert rpm["from"] == "model"
    assert all(f.get("recomputed_equal") is True for f in perf.values()) and b["unexplained"] == [] and b["not_reproduced"] == []
    # the hover duty the throttle_headroom check reads: off the table the hover point is the DC motor's, (V_m + I R_esc) / V at the
    # pack's terminal voltage at the hover current (PHY-017), the ESC's series resistance from eCalc's class, restated apart from the
    # engine and named by the check
    duty = perf["hover_duty"]
    block = duty["computation"]["duty"]
    assert duty["value"] == build.performance.hover_duty is not None and block["formula_equal"] is True and block["esc"]["value"] == want[0]
    v_loaded = build.performance.pack_v_nom - perf["hover_current_a"]["computation"]["pack_resistance_ohm"] * build.performance.hover_current_a
    assert block["pack_voltage_v"] == pytest.approx(v_loaded, rel=1e-12) and v_loaded < build.performance.pack_v_nom
    assert block["formula_value"] == pytest.approx((block["motor_voltage_v"] + block["current_a"] * want[0]) / v_loaded, rel=1e-12)
    current = perf["hover_current_a"]["computation"]
    assert current["formula_equal"] is True and current["formula_value"] > build.performance.hover_power_w / build.performance.pack_v_nom
    assert "esc_resistance_by_class" in {q["policy_key"] for q in duty["policy"]}
    check = next(c for c in b["build"]["requirement_checks"] if c["check"] == "throttle_headroom")
    assert check["got"] == f"{build.performance.hover_duty:.2f}" and check["value_from"].startswith("build.performance hover_duty")


def test_in_air_denser_than_the_benchs_the_bundle_holds_the_measured_figure_at_the_benchs_density(tmp_path, default_policy):
    """Profile 01 at -20 C (air denser than the bench's): the matched 14.8 V table's top point gives the full-throttle thrust, held at
    the bench's density (never scaled up by rho / rho0) and scaled by (V / V_ref)^2 to the loaded pack below its voltage. The bundle
    writes the figure out apart from the engine, x min(1, rho / rho0) = 1, and gives the engine's thrust; the rpm it proves carries
    sqrt(rho0 / rho) (in denser air full throttle draws more current than the figure, so rho n^2 rises above rho0 n^2)."""
    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat"))
    req = _req(PROFILES[0]).model_copy(update={"temperature_c": -20.0})
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    rho = air_density(req.altitude_m, req.temperature_c)
    assert rho > TABLE_RHO
    b = _bundle(build, cat, default_policy, req)
    top = next(f for f in b["build"]["performance"] if f["figure"] == "twr_derated")["computation"]["full_throttle"]
    fig = next(f for f in top["figures"] if f["from"] == top["bound_by"])
    assert top["bound_by"] == "table" and top["thrust"]["formula_equal"] is True and fig["thrust_g"]["formula_equal"] is True
    t_g, v_ref, v = fig["measured"]["thrust_g"], fig["measured"]["voltage_v"], fig["loaded_voltage"]["value"]
    assert v < v_ref and fig["thrust_g"]["formula_value"] == pytest.approx(t_g * (v / v_ref) ** 2, rel=1e-12) == top["per_rotor_g"]
    assert fig["rpm_floor"]["formula_equal"] is True and fig["rpm_floor"]["value"] == pytest.approx(fig["measured"]["rpm"] * v / v_ref * math.sqrt(TABLE_RHO / rho), rel=1e-12)
    assert b["unexplained"] == [] and b["not_reproduced"] == []


def _off_voltage(c):
    """The 1404 motor's tables moved to 0.9 of their voltages: none matches the pack, so the rotor takes the model path with the
    propeller's own coefficients, while each table is still measured on the 3-inch propeller and gives the published maximum (PHY-012)."""
    for t in c["RF-MOT-S1404"]["thrust_tables"]:
        t["voltage_v"] = round(t["voltage_v"] * 0.9, 6)
        for q in t["points"]:
            q["voltage_v"] = t["voltage_v"]


def test_the_constants_a_computation_names_follow_the_engine(monkeypatch, tmp_path, default_policy):
    """The engine constants a computation's text names are read from the engine when the bundle is made: changed in the engine, they
    change in the text (the climb and altitude solver bounds, the discharge steps, the provenance base uncertainty, the ESC's series
    resistance on the rotor unit). A fresh catalogue keeps the rotor cache of the other tests apart."""
    monkeypatch.setattr(performance_mod, "CLIMB_SOLVER_CAP_MS", 55.0)
    monkeypatch.setattr(atmosphere_mod, "ALTITUDE_SOLVER_CAP_M", 9000.0)
    monkeypatch.setitem(provenance_mod._BASE_UNCERTAINTY, PublisherClass.MANUFACTURER, 0.09)
    discharge = performance_mod._discharge

    def longer(ac, policy, power_fn, reserve_frac, steps=120, cargo_until_m=None):
        return discharge(ac, policy, power_fn, reserve_frac, steps, cargo_until_m)

    monkeypatch.setattr(performance_mod, "_discharge", longer)
    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", _off_voltage))
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    perf = {f["figure"]: f for f in b["build"]["performance"]}
    assert "bisection up to the solver's 55 m/s bound (physics/performance.py CLIMB_SOLVER_CAP_MS)" in perf["climb_rate_ms"]["computation"]["formula"]
    assert "the solver's 55 m/s bound" in perf["climb_rate_display"]["computation"]["formula"]
    assert "the solver's 9000 m bound (physics/atmosphere.py ALTITUDE_SOLVER_CAP_M)" in perf["ceiling_display"]["computation"]["formula"]
    assert "(120 steps of state of charge, physics/performance.py _discharge" in perf["hover_min"]["computation"]["formula"]
    rows = {r["input"]: r for r in b["build"]["confidence"]["inputs_uncertainty_from"]}
    assert rows["thrust"]["value"] == pytest.approx(0.09)
    assert rows["thrust"]["from"] == "the thrust_tables provenance through schema/provenance.py relative_uncertainty: manufacturer base 9 % plus stated penalty 0 %"
    assert rows["thrust"]["formula_equal"] is True and rows["thrust"]["recomputed_equal"] is True
    assert "manufacturer 9 %" in b["build"]["confidence"]["provenance_uncertainty"]
    assert b["not_reproduced"] == [] and b["unexplained"] == []
    cand, _rebuilt, eff = ev.reevaluate_selection(cat, default_policy, req, build.selection, build.run.seed)
    ctx = ev._context(cat, default_policy, req, cand, eff, build.parts)
    cand.asm.aircraft.rotor.motor.esc_r_ohm = 0.02
    rotor, _keys = ev.rotor_path(ctx, hover_state(cand.asm.aircraft, ctx.rho).thrust_per_rotor_n)
    assert rotor["path"] == "model" and rotor["motor"].startswith("DC model from KV, Rm and Io behind the ESC's series resistance of 0.02 ohm (esc)")
    assert rotor["esc"]["value"] == 0.02 and rotor["esc"]["formula_equal"] is False  # the rotor unit's value, which assembly no longer gives
    assembly._ROTOR_CACHE.clear()


def test_an_upper_estimate_of_the_full_throttle_rpm_is_written_out_and_checked(monkeypatch, tmp_path, default_policy):
    """The 3-inch build with its propeller's coefficients taken out (so no coefficient model) on its matched 14.8 V table: the table's
    top point, taken down to the sagging 4S pack at its nominal voltage, is part throttle, a lower bound, and the full-throttle rpm is
    an upper estimate, the most the rotor turns at the loaded voltage while drawing at least the figure's current, with the figure's
    own resistance at the ESC input (physics/rotor.py). The tip Mach reads the full-throttle point at full charge (PHY-029), above the
    table's voltage, where the estimate is the figure's rpm taken up with the voltage, within that most. The bundle writes both
    estimates out apart from the engine (evidence._upper_estimate) and each gives the engine's rpm; changed in the engine (100 rpm
    more), the bundle lists the figure instead of passing it."""
    def edit(c):
        for k in ("ct0", "cp0"):
            c["RF-PRP-S3025"].pop(k)
            c["RF-PRP-S3025"]["provenance"].pop(k)

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", edit))
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["propeller"] == "RF-PRP-S3025"
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    perf = {f["figure"]: f for f in b["build"]["performance"]}
    rpm, top = perf["tip_mach"]["computation"]["full_throttle_rpm"], perf["twr_derated"]["computation"]["full_throttle"]
    assert (top["bound_by"], top["rpm_source"], rpm["from"]) == ("table", "upper_estimate", "upper_estimate")
    assert top["loaded_voltage_v"] < top["figure"]["voltage_v"] == 14.8  # below the table's voltage: part throttle
    t_g, i_a, n_fig, v_ref = (top["figure"][k] for k in ("thrust_g", "current_a", "rpm", "voltage_v"))
    kv, k = cat.get("RF-MOT-S1404").kv, min(1.0, air_density(req.altitude_m, req.temperature_c) / TABLE_RHO)
    r_own = (v_ref - n_fig / kv) / i_a
    cand, _rebuilt, eff = ev.reevaluate_selection(cat, default_policy, req, build.selection, build.run.seed)
    at_nominal = ev.full_throttle_rpm(ev._context(cat, default_policy, req, cand, eff, build.parts))  # the candidate's own point, nominal voltage
    v = top["loaded_voltage_v"]
    assert at_nominal["loaded_voltage_v"] == v and at_nominal["from"] == "upper_estimate" and at_nominal["formula_equal"] is True
    assert at_nominal["formula_value"] == pytest.approx(kv * (v - i_a * k * (v / v_ref) ** 2 * r_own), rel=1e-12)
    assert at_nominal["rpm"] > n_fig * v / v_ref and at_nominal["how"].startswith("An estimate from above, the smallest of the figures that are lower "
                                                                                  "bounds here (no coefficient model gives the rpm)")
    v_tip = rpm["loaded_voltage_v"]  # full charge: above the table's voltage, the figure's rpm taken up with it within the ceiling
    assert v_tip > v_ref > v and rpm["formula_equal"] is True
    raw, ceiling = n_fig * v_tip / v_ref * math.sqrt(max(1.0, 1.0 / k)), kv * (v_tip - i_a * k * r_own)
    assert rpm["formula_value"] == pytest.approx(max(rpm["floor"]["value"], min(raw, ceiling)), rel=1e-12)
    assert b["not_reproduced"] == [] and b["unexplained"] == []
    # the engine changed in place, 100 rpm more where each point's estimate binds: the raw estimate at full charge, the ceiling at the
    # nominal voltage; the bundle's restatement keeps its own number and lists the figure
    real_raw, real_ceiling = RotorUnit._upper_rpm, RotorUnit._rpm_ceiling
    monkeypatch.setattr(RotorUnit, "_upper_rpm", lambda self, fp, least, notes=None: real_raw(self, fp, least, notes) + 100.0)
    performance_mod._FT_CACHE.clear()  # its cached full-throttle points are not the changed engine's
    drifted = _bundle(build, cat, default_policy, req, PROFILES[0])
    rpm2 = next(f for f in drifted["build"]["performance"] if f["figure"] == "tip_mach")["computation"]["full_throttle_rpm"]
    assert rpm2["formula_equal"] is False and rpm2["rpm"] == pytest.approx(rpm["rpm"] + 100.0, rel=1e-12) and rpm2["formula_value"] == rpm["formula_value"]
    assert any(u["path"].endswith(".computation.full_throttle_rpm") for u in drifted["not_reproduced"])
    monkeypatch.setattr(RotorUnit, "_upper_rpm", real_raw)
    monkeypatch.setattr(RotorUnit, "_rpm_ceiling", lambda self, v_in, i_min, own, words=True: (real_ceiling(self, v_in, i_min, own, words)[0] + 100.0, "a changed ceiling"))
    performance_mod._FT_CACHE.clear()
    cand2, _rebuilt2, eff2 = ev.reevaluate_selection(cat, default_policy, req, build.selection, build.run.seed)
    drifted_nominal = ev.full_throttle_rpm(ev._context(cat, default_policy, req, cand2, eff2, build.parts))
    assert drifted_nominal["formula_equal"] is False and drifted_nominal["rpm"] == pytest.approx(at_nominal["rpm"] + 100.0, rel=1e-12)
    assert drifted_nominal["formula_value"] == at_nominal["formula_value"]
    assembly._ROTOR_CACHE.clear()


def test_a_formula_the_engine_no_longer_runs_is_listed_as_not_reproduced(monkeypatch, tmp_path, default_policy):
    """The 1404 motor without Rm and Io on a propeller without coefficients, its tables stating no rpm: the full-throttle thrust is the
    matched table's top point, and with no rpm with it, no thrust coefficient and no rpm in the table, the full-throttle rpm is the
    loaded-droop fallback at the loaded voltage, stated with the engine's own factor and checked against the engine's rpm. When the
    engine's fallback changes into something that formula does not describe, the bundle lists it instead of passing it."""
    def edit(c):
        for t in c["RF-MOT-S1404"]["thrust_tables"]:
            for q in t["points"]:
                q["rpm"] = None
        for comp, keys in (("RF-MOT-S1404", ("rm_ohm", "io_a")), ("RF-PRP-S3025", ("ct0", "cp0"))):
            for k in keys:
                c[comp].pop(k)
                c[comp]["provenance"].pop(k)

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", edit))
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["motor"] == "RF-MOT-S1404"
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    rpm = next(f for f in b["build"]["performance"] if f["figure"] == "tip_mach")["computation"]["full_throttle_rpm"]
    v, kv = rpm["loaded_voltage_v"], cat.get("RF-MOT-S1404").kv
    v_full = build.performance.cells * default_policy.ocv_per_cell["lipo"][-1][1]  # the pack's open-circuit voltage at a full charge: the tip Mach reads full throttle there (PHY-029)
    assert rpm["thrust_from"] == "table" and build.performance.pack_v_nom < v < v_full  # the table's top point at the loaded full pack
    assert rpm["from"] == "fallback" and rpm["how"].startswith(f"{MotorModel(kv=1.0).max_rpm_at_voltage(1.0, lambda r: 0.0):g} x KV x the loaded voltage: the loaded-droop fallback")
    assert rpm["how"].startswith("0.9 x KV") and rpm["formula_equal"] is True and rpm["rpm"] == pytest.approx(0.9 * kv * v)
    assert b["not_reproduced"] == [] and b["unexplained"] == []
    real = MotorModel.max_rpm_at_voltage
    monkeypatch.setattr(MotorModel, "max_rpm_at_voltage", lambda self, v_pack, torque: real(self, v_pack, torque) - 1000.0)
    performance_mod._FT_CACHE.clear()  # the engine changed in place: its cached full-throttle points are not the changed engine's
    drifted = _bundle(build, cat, default_policy, req, PROFILES[0])
    rpm = next(f for f in drifted["build"]["performance"] if f["figure"] == "tip_mach")["computation"]["full_throttle_rpm"]
    assert rpm["formula_equal"] is False and rpm["rpm"] == pytest.approx(0.9 * kv * v - 1000.0)
    i = next(k for k, f in enumerate(drifted["build"]["performance"]) if f["figure"] == "tip_mach")
    listed = {u["path"]: u for u in drifted["not_reproduced"]}
    assert listed[f"$.build.performance[{i}].computation.full_throttle_rpm"]["value"] == rpm["rpm"]
    assert listed[f"$.build.performance[{i}]"]["name"] == "tip_mach"  # the stored figure is not what the changed engine gives either
    assembly._ROTOR_CACHE.clear()


def test_the_confidence_inputs_and_the_motor_current_come_from_the_engine(six, cat, default_policy):
    """Each relative one-sigma the Monte Carlo sampled is the engine's own value for the selection, with where it came from; the
    motor's full-throttle current for the ratings is the engine's (physics/performance.py rating_current) on the build's own
    propeller: on the 3-inch the matched 14.8 V table's top point (16 A, the published maximum, one figure) taken up to the 4S pack at
    full charge, the larger of it and the coefficient model's own current there, each restated and checked."""
    req, build, b = six["01-3-inch-trainer"]
    cand, _rebuilt, _eff = ev.reevaluate_selection(cat, default_policy, req, build.selection, build.run.seed)
    rows = {r["input"]: r for r in b["build"]["confidence"]["inputs_uncertainty_from"]}
    assert set(rows) == set(build.confidence.inputs_uncertainty) == {"thrust", "power", "capacity", "hardware_mass", "cd_a", "avionics_w"}
    assert all(rows[k]["value"] == cand.asm.uncertainties[k] for k in ("thrust", "capacity", "hardware_mass", "cd_a", "avionics_w"))
    assert rows["power"]["value"] == cand.mission.uncertainty and all(r["recomputed_equal"] is True for r in rows.values())
    battery = cat.get("RF-BAT-S4S850")
    src = cat.sources[battery.provenance["capacity_mah"].source_id]
    assert rows["capacity"]["formula_value"] == pytest.approx(provenance_mod.relative_uncertainty(src.publisher_class, battery.provenance["capacity_mah"].derivation))
    assert rows["hardware_mass"]["policy"][0]["policy_key"] == "fallback_uncertainty" and rows["cd_a"]["from"].startswith("the drag-area estimate: a constant of assembly")
    assert rows["power"]["drag_area_estimate_uncertainty"] == pytest.approx(math.sqrt(rows["power"]["cruise_power_uncertainty"] ** 2 - rows["power"]["cruise_rotor_path_uncertainty"] ** 2))
    mmc = next(f for f in b["build"]["performance"] if f["figure"] == "motor_max_current_a")
    ac = cand.asm.aircraft
    rc = rating_current(ac.rotor, ac.pack, ac.rotors, air_density(req.altitude_m, req.temperature_c))
    rating = mmc["computation"]["rating"]
    assert mmc["value"] == rating["value"] == rc.current_a == build.performance.motor_max_current_a and rating["formula_equal"] is True
    rows = {r["from"]: r for r in rating["candidates"]}
    assert set(rows) == {"table", "model"} and rating["from"] == "table" and rows["table"]["table"]["field"] == "motor.thrust_tables[0]"
    assert all(r["current_a"]["formula_equal"] is True for r in rows.values()) and rows["table"]["voltage"]["formula_equal"] is True
    v = rows["table"]["voltage"]["value"]
    assert rating["pack_full_charge_v"] == pytest.approx(16.8) and 14.8 < v < 16.8 and rows["table"]["measured"] == {**rows["table"]["measured"], "current_a": pytest.approx(16.0), "voltage_v": 14.8}
    assert rows["table"]["current_a"]["value"] == pytest.approx(16.0 * (v / 14.8) ** 2, rel=1e-12)
    assert rows["table"]["current_a"]["value"] > rows["model"]["current_a"]["value"]
    assert all(x["formula_equal"] is True for x in (rows["model"]["model"][k] for k in ("current_a", "loaded_voltage", "motor_voltage", "thrust_g")))


def test_each_confidence_figure_names_its_own_computation(six, monkeypatch, cat, default_policy):
    """No one sentence covers the confidence block: the score, the pass fraction and the sigma margin by check, the dominant inputs,
    the sampled uncertainties and the correlation each name their own computation (the sample count its policy key), every field of
    ConfidenceBreakdown is described and reproduced by the re-evaluation, and a field the table does not describe keeps its number
    unexplained."""
    assert set(ev.confidence_figures(1)) == set(ConfidenceBreakdown.model_fields)
    req, build, b = six["01-3-inch-trainer"]
    conf = b["build"]["confidence"]
    stored = build.confidence.model_dump(mode="json")
    assert "computation" not in conf
    for key in ConfidenceBreakdown.model_fields:
        assert conf[key]["value"] == stored[key] and (conf[key].get("computation") or conf[key].get("policy_key")), key
        assert conf[key].get("recomputed_equal") is (None if key == "inputs_uncertainty" else True), key  # the inputs are compared one by one
    assert conf["samples"] == {"value": build.confidence.samples, "policy_key": "monte_carlo_samples", "recomputed_equal": True}
    texts = [conf[k]["computation"] for k in ConfidenceBreakdown.model_fields if k != "samples"]
    assert len(set(texts)) == len(texts)
    assert conf["sigma_margin_by_check"]["computation"].startswith("Per check: (mean of the sampled value - the limit) / the standard deviation of the sampled value")
    assert conf["pass_fraction_by_check"]["computation"].startswith("Per check: the share of the samples whose sampled value meets that check's limit")
    assert f"seed {build.run.seed}, the policy's monte_carlo_seed the run metadata records" in conf["score"]["computation"] and build.run.seed == default_policy.monte_carlo_seed
    assert b["build"]["recomputed"]["confidence_equal"] is True
    explained_by = {p: k for p, _v, k in _kinds(b) if p.startswith("$.build.confidence.") and not p.startswith("$.build.confidence.policy")}
    assert explained_by and set(explained_by.values()) <= {"computation", "policy_key"}
    md = ev.to_markdown(b)
    check = sorted(build.confidence.pass_fraction_by_check)[0]
    assert f"| {check} | {build.confidence.pass_fraction_by_check[check]:.6g} | {build.confidence.sigma_margin_by_check[check]:.6g} |" in md
    assert f"Pass fraction. {conf['pass_fraction_by_check']['computation']}." in md and f"Sigma margin. {conf['sigma_margin_by_check']['computation']}." in md
    real = ev.confidence_figures
    monkeypatch.setattr(ev, "confidence_figures", lambda seed, policy_seed=None: {k: v for k, v in real(seed, policy_seed).items() if k != "score"})
    partial = _bundle(build, cat, default_policy, req, PROFILES[0])
    assert partial["build"]["confidence"]["score"]["note"].startswith("not described by the evidence table")
    assert {"path": "$.build.confidence.score.value", "value": build.confidence.score} in partial["unexplained"]


def test_a_confidence_figure_the_selection_no_longer_gives_is_listed(six, cat, default_policy):
    """The stored confidence edited (the score, one check's sigma margin, a pass fraction for a check the re-evaluation does not
    model, the thrust uncertainty): each is marked recomputed_equal false with the re-evaluation's value and listed under
    not_reproduced, a per-check figure by its check (null on the side that has no such check); the untouched figures stay equal."""
    req, build, _b = six["01-3-inch-trainer"]
    c = build.confidence
    check = sorted(c.sigma_margin_by_check)[0]
    thrust = c.inputs_uncertainty["thrust"]
    edited = build.model_copy(update={"confidence": c.model_copy(update={"score": c.score - 0.25, "inputs_uncertainty": {**c.inputs_uncertainty, "thrust": thrust + 0.01},
                                                                           "pass_fraction_by_check": {**c.pass_fraction_by_check, "made_up": 0.5},
                                                                           "sigma_margin_by_check": {**c.sigma_margin_by_check, check: c.sigma_margin_by_check[check] + 1.0}})})
    b = _bundle(edited, cat, default_policy, req, PROFILES[0])
    conf = b["build"]["confidence"]
    rows = {r["input"]: r for r in conf["inputs_uncertainty_from"]}
    assert rows["thrust"]["recomputed_equal"] is False and rows["thrust"]["recomputed_value"] == thrust and rows["thrust"]["formula_equal"] is False
    assert all(r["recomputed_equal"] is True for k, r in rows.items() if k != "thrust")
    assert conf["score"]["recomputed_equal"] is False and conf["score"]["recomputed_value"] == c.score
    assert conf["sigma_margin_by_check"]["recomputed_equal"] is False and conf["sigma_margin_by_check"]["recomputed_value"] == c.sigma_margin_by_check
    assert conf["pass_fraction_by_check"]["recomputed_value"] == {**c.pass_fraction_by_check, "made_up": None}  # every check either side names
    assert all(conf[k]["recomputed_equal"] is True for k in ("samples", "dominant_inputs", "flagged", "refused", "thrust_power_correlation"))
    assert b["build"]["recomputed"]["confidence_equal"] is False and b["build"]["recomputed"]["performance_equal"] is True
    assert [(u["name"], u["value"], u["compared_with"]) for u in b["not_reproduced"]] == [
        ("score", c.score - 0.25, c.score), ("pass_fraction_by_check.made_up", 0.5, None),
        (f"sigma_margin_by_check.{check}", c.sigma_margin_by_check[check] + 1.0, c.sigma_margin_by_check[check]),
        ("thrust", thrust + 0.01, thrust),  # against the re-evaluation
        ("thrust", thrust + 0.01, pytest.approx(thrust)),  # against relative_uncertainty of the thrust table's provenance
    ]
    assert b["unexplained"] == []


DERIVED_KEYS = {"single_flight", "pack_reused", "reserve_pct", "hover_floor", "cruise_authority_floor", "thermal_fraction_max", "esc_headroom", "hover_share",
                "gust_ms", "mission_minutes", "ambient_derate"}


def test_the_derived_margins_are_the_values_margins_derive_gives(six, cat, default_policy):
    """Each derived margin the bundle states is margins.derive's value for the request at the cruise speed the build flies, and each
    figure's reference to one is DerivedMargins.as_dict's: on the six profiles, a 12-minute endurance request (its mission minutes
    the requirement's), a single-flight aircraft and a 40 C request (an ambient derate below 1)."""
    cases = [(name, req, result) for name, (req, result, _b) in six.items()]
    for label, req in (("endurance 12 min", RequirementSet(control_system="autonomous_onboard", range_km=1, endurance_min=12, wind="moderate")),
                       ("single flight", RequirementSet(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate", design_life_flights=1)),
                       ("hot", RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", temperature_c=40))):
        cases.append((label, req, Engine(cat, default_policy).build(req)))
    minutes = {}
    for label, req, result in cases:
        assert isinstance(result, Build), label
        b = _bundle(result, cat, default_policy, req)
        cand, _rebuilt, eff = ev.reevaluate_selection(cat, default_policy, req, result.selection, result.run.seed)
        dm = margins_mod.derive(req, eff, cruise_speed_kmh=cand.cruise_speed_ms * 3.6)
        rows = {r["key"]: r["value"] for r in b["derived_margins"]}
        assert set(rows) == DERIVED_KEYS and rows == {k: getattr(dm, k) for k in DERIVED_KEYS}, label
        refs = [ref for f in b["build"]["performance"] for ref in f.get("derived", [])] + [ref for c in b["build"]["requirement_checks"] for ref in c.get("derived", [])]
        assert refs and all(ref["value"] == dm.as_dict()[ref["key"]] for ref in refs), label
        minutes[label] = rows["mission_minutes"]
    assert minutes["endurance 12 min"] == 12.0 and minutes["single flight"] == 15.0
    assert next(r for r in _bundle(cases[-1][2], cat, default_policy, cases[-1][1])["derived_margins"] if r["key"] == "ambient_derate")["value"] < 1.0


def test_a_non_finite_figure_is_written_as_text(six, cat, default_policy):
    """JSON has no infinity or NaN: a non-finite figure is written as the text 'inf', '-inf' or 'nan', so the bundle dumps with
    allow_nan=False, and the figure (edited here) is listed as not reproduced with its text."""
    assert ev._json_safe({"a": math.inf, "b": [-math.inf, math.nan, 1.5], "c": (2, math.inf), "d": "inf", "e": {"f": -math.inf}}) == {
        "a": "inf", "b": ["-inf", "nan", 1.5], "c": [2, "inf"], "d": "inf", "e": {"f": "-inf"}}
    req, build, _b = six["01-3-inch-trainer"]
    edited = build.model_copy(update={"performance": build.performance.model_copy(update={"climb_rate_ms": math.inf, "ceiling_m": math.nan})})
    b = _bundle(edited, cat, default_policy, req, PROFILES[0])
    json.dumps(b, allow_nan=False)
    figures = {f["figure"]: f for f in b["build"]["performance"]}
    assert figures["climb_rate_ms"]["value"] == "inf" and figures["ceiling_m"]["value"] == "nan"
    assert [(u["name"], u["value"]) for u in b["not_reproduced"]] == [("climb_rate_ms", "inf"), ("ceiling_m", "nan")]


def _null_unsourced(obj, path="$"):
    """Every object that marks a null value as unsourced (a missing figure presented as a value without a source)."""
    if isinstance(obj, dict):
        if "unsourced" in obj and obj.get("value") is None:
            yield path
        for k, v in obj.items():
            yield from _null_unsourced(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _null_unsourced(v, f"{path}[{i}]")


def test_a_field_the_record_does_not_state_is_absent_never_unsourced(six, cat, tmp_path, default_policy):
    """The fixture batteries state no internal resistance, so the engine uses the policy default: hover endurance lists the field
    as absent (no value, no unsourced flag), its formula and policy values name the default, and no entry of the six bundles marks
    a null value unsourced. A battery that states the resistance is read with its value and source instead."""
    for name, (_req_, build, b) in six.items():
        assert list(_null_unsourced(b)) == [], name
        hover = next(f for f in b["build"]["performance"] if f["figure"] == "hover_min")
        battery = cat.get(build.selection["roles"]["battery"])
        assert battery.ir_mohm_per_cell is None
        ir = next(f for f in hover["fields"] if f["field"] == "battery.ir_mohm_per_cell")
        assert ir == {"field": "battery.ir_mohm_per_cell", "component_id": battery.id, "absent": True, "note": ev.ABSENT_NOTE,
                      "in_place": f"policy default_ir_mohm_per_cell for {battery.chemistry}, scaled by 1000 mAh over the capacity (physics/battery.py default_ir_mohm)"}, name
        assert f"policy default_ir_mohm_per_cell for {battery.chemistry} scaled by 1000 mAh over the capacity" in hover["computation"]["formula"]
        assert ("default_ir_mohm_per_cell", battery.chemistry) in {(p["policy_key"], p.get("element")) for p in hover["policy"]}

    def state_ir(c):
        c["RF-BAT-S4S850"]["ir_mohm_per_cell"] = 4.0
        c["RF-BAT-S4S850"]["provenance"]["ir_mohm_per_cell"] = c["RF-BAT-S4S850"]["provenance"]["capacity_mah"]

    with_ir = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", state_ir))
    req = _req(PROFILES[0])
    build = Engine(with_ir, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["battery"] == "RF-BAT-S4S850"
    b = _bundle(build, with_ir, default_policy, req, PROFILES[0])
    hover = next(f for f in b["build"]["performance"] if f["figure"] == "hover_min")
    ir = next(f for f in hover["fields"] if f["field"] == "battery.ir_mohm_per_cell")
    assert ir["value"] == 4.0 and ir["source"]["url"] == "https://example.invalid/synthetic" and "absent" not in ir
    assert "internal resistance, the battery's ir_mohm_per_cell (physics/battery.py)" in hover["computation"]["formula"]
    assert "default_ir_mohm_per_cell" not in {p["policy_key"] for p in hover["policy"]} and b["unexplained"] == []


def test_a_part_without_a_mass_never_enters_a_build_and_a_load_without_a_draw_is_unverified(tmp_path, default_policy):
    """ENG-146: the gate asks a propeller for its mass (mass_g_each or mass_g), so the fixture's 3-inch propeller without either is
    not sourced and profile 01, which only it fits, is refused, never built on a 0 g line; past the gate (a test catalogue that admits
    unsourced records) the search skips it and the refusal names the part and its missing mass. An avionics part whose record states
    no power draw builds with an UNVERIFIED proof naming it, the pack power counting only the policy's small-avionics overhead in its
    place, and the bundle lists the absent draw under absent_as_zero for the figures that read it, so its summary never says every
    number is sourced."""
    def drop(c):
        for k in ("mass_g", "mass_g_each"):
            c["RF-PRP-S3025"].pop(k, None)
            c["RF-PRP-S3025"]["provenance"].pop(k, None)

    d = _fixture_dir(tmp_path / "cat", drop)
    cat = Catalogue.load_dir(d)
    req = _req(PROFILES[0])
    assert not cat.is_sourced(cat.get("RF-PRP-S3025"))
    r = Engine(cat, default_policy).build(req)
    assert isinstance(r, Refusal) and r.constraint == "catalogue"
    r = Engine(Catalogue.load_dir(d, allow_unsourced=True), default_policy).build(req)
    assert isinstance(r, Refusal) and "propeller Synthetic 3x2.5x3 (T-mount) states no mass" in r.reason

    def quiet(c):  # a receiver whose record states no power
        c["RF-RX-SELRS24"].pop("power_w")
        c["RF-RX-SELRS24"]["provenance"].pop("power_w")

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat2", quiet))
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["avionics"]["receiver"] == "RF-RX-SELRS24"
    proof = next(p for p in build.proofs if p.interface == "Power draw of the receiver")
    assert proof.state is ProofState.UNVERIFIED and proof.requirement.endswith(": its power draw")
    assert f"the policy's {default_policy.avionics_overhead_w:g} W overhead for small avionics" in proof.chosen
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    zero = {z["name"]: z["fields"] for z in b["absent_as_zero"]}
    assert zero == {"hover_power_w": ["receiver.power_w"], "pack_full_throttle_current_a": ["receiver.power_w"], "cruise_power_w": ["receiver.power_w"]}
    hover = next(f for f in b["build"]["performance"] if f["figure"] == "hover_power_w")
    loads = {f["field"]: f for f in hover["fields"]}
    assert loads["receiver.power_w"]["in_place"] == ev.ZERO_POWER and loads["vtx.power_w"]["value"] == 10.0 and "source" in loads["vtx.power_w"]
    assert "every number names its source" not in b["summary"]


HARDWARE = "wiring, connectors, hardware"
HARDWARE_KEYS = {"hardware_mass_fixed_g", "hardware_mass_fraction", "hardware_mass_per_amp_g"}


def _hardware(b: dict) -> tuple[int, dict]:
    """The wiring and hardware line of a bundle's mass table, with its index."""
    return next((k, m) for k, m in enumerate(b["build"]["mass_table"]) if m["item"] == HARDWARE)


def _hardware_formula(p: Policy, t: dict) -> float:
    """electrical.hardware_mass_g written out on a line's terms: fixed + fraction x (frame + motors + ESCs) + per amp x pack current."""
    return p.hardware_mass_fixed_g + p.hardware_mass_fraction * (t["frame_g"] + t["motors_g"] + t["escs_g"]) + p.hardware_mass_per_amp_g * t["max_pack_current_a"]


def test_the_wiring_and_hardware_line_names_each_term_and_its_formula_gives_the_line(six, cat, default_policy):
    """On the six profiles the wiring and hardware line names its three policy values (and a frame specification's, whose mass its
    fraction multiplies) and the part fields of each term: the masses the fraction multiplies (the frame, the motors and the stack
    or ESCs, or the powertrains) and the full-throttle current the ratings read (the motor_max_current_a figure's own block, its
    candidates naming the tables measured on the build's propeller). Each term's figure is
    the mass table's own line for that part (the frame specification's policy mass for the hexa) and rotors x
    Performance.motor_max_current_a; the formula on those figures gives the line, and nothing counts as zero. A frame
    specification's line gives its policy formula the same way."""
    for name, (_req_, build, b) in six.items():
        _k, line = _hardware(b)
        roles = build.selection["roles"]
        lines = {m["role"]: m["mass_g"] for m in b["build"]["mass_table"] if "role" in m}
        frame_spec = next((m for m in b["build"]["mass_table"] if m["item"].startswith("Frame spec:")), None)
        t = line["terms"]
        spec_keys = set() if frame_spec is None else {p["policy_key"] for p in frame_spec["policy"]}
        assert {p["policy_key"] for p in line["policy"]} == HARDWARE_KEYS | spec_keys and (frame_spec is None) == (spec_keys == set()), name
        assert line["formula_equal"] is True and line["formula_value"] == pytest.approx(line["mass_g"], rel=1e-12), name
        assert line["formula_value"] == pytest.approx(_hardware_formula(default_policy, t), rel=1e-12) and "absent_as_zero" not in line, name
        assert t["frame_g"] == (lines["frame"] if frame_spec is None else frame_spec["mass_g"]), name
        assert t["motors_g"] == lines.get("motor", lines.get("powertrain")) and t["escs_g"] == lines.get("stack", lines.get("esc", 0.0)), name
        assert t["max_pack_current_a"] == pytest.approx(build.performance.rotors * build.performance.motor_max_current_a, rel=1e-12), name
        mass_roles = (["frame"] if roles.get("frame") else []) + (["powertrain"] if roles.get("powertrain") else
                                                                  ["motor", "stack" if roles.get("stack") else "esc"])
        assert [f["field"] for f in line["fields"]] == [f"{r}.mass_g" for r in mass_roles], name
        assert all(f["value"] == cat.get(roles[r]).mass_g and f["source"]["url"] for f, r in zip(line["fields"], mass_roles)), name
        mmc = next(f for f in b["build"]["performance"] if f["figure"] == "motor_max_current_a")
        assert line["rating_current"] == mmc["computation"]["rating"], name  # the same full-throttle current the ratings read
        tables = [c["table"] for c in line["rating_current"]["candidates"] if "table" in c]
        motor_field = "powertrain.motor" if roles.get("powertrain") else "motor"
        assert tables and all(x["field"].startswith(f"{motor_field}.thrust_tables[") and x["source"]["url"] for x in tables), name
        if frame_spec is not None:
            assert frame_spec["formula_equal"] is True and frame_spec["formula_value"] == pytest.approx(build.selection["frame_spec"]["mass_g"], rel=1e-12), name
    _req_, build, b = six["01-3-inch-trainer"]
    line = _hardware(b)[1]
    assert [c["table"]["field"] for c in line["rating_current"]["candidates"] if "table" in c] == ["motor.thrust_tables[0]"]
    assert line["terms"]["max_pack_current_a"] == 4 * line["rating_current"]["value"] == 4 * build.performance.motor_max_current_a


def _no_motor_current(c):
    """The 1404 motor with nothing that gives its full-throttle current: no max_current_a, no Rm and Io (so no coefficient model), and
    its tables' points without current or power (a figure measured on the propeller that states no current), so
    physics/performance.py rating_current gives none."""
    m = c["RF-MOT-S1404"]
    for k in ("max_current_a", "rm_ohm", "io_a"):
        m.pop(k)
        m["provenance"].pop(k)
    for t in m["thrust_tables"]:
        for q in t["points"]:
            q["current_a"] = q["power_w"] = None


def test_a_motor_current_no_record_or_table_states_sizes_the_hardware_on_the_escs_rating(tmp_path, default_policy):
    """ENG-146: the 1404 motor with nothing that gives its full-throttle current (no max_current_a, no coefficient model, no current with
    its tables' points) still builds profile 01: the Motor current to ESC proof is UNVERIFIED, so is the Full-throttle thrust proof (the
    published maximum states no current and nothing bounds one, so its thrust is taken at the unloaded pack, an estimate). The wiring
    and hardware mass is sized on the current the leads are sized for, the stack's continuous rating per channel, never 0 A: the line
    names the ESC's rating, its terms carry four times it and its formula gives the line. The thermal check is unverified (the motor
    states no rating) and the Monte Carlo samples none, so no figure counts as zero and the bundle lists none."""
    d = _fixture_dir(tmp_path / "cat", _no_motor_current)
    cat = Catalogue.load_dir(d)
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["motor"] == "RF-MOT-S1404" and build.performance.motor_max_current_a is None
    assert next(p for p in build.proofs if p.interface == "Motor current to ESC").state == ProofState.UNVERIFIED
    thrust = next(p for p in build.proofs if p.interface == "Full-throttle thrust")
    assert thrust.state == ProofState.UNVERIFIED and thrust.chosen.startswith("published maximum ") and "an estimate, not a lower bound" in thrust.margin
    thermal = next(k for k in build.requirement_checks if k["check"] == "motor_thermal")
    assert thermal["ok"] and thermal["unverified"] and thermal["got"] == f"{cat.get('RF-MOT-S1404').name} states no current rating"
    assert "motor_thermal" not in build.confidence.pass_fraction_by_check and any(w.startswith("motor thermal unverified: ") for w in build.warnings)
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    _k, line = _hardware(b)
    roles = build.selection["roles"]
    esc_a = cat.get(roles["stack"]).esc.cont_current_a
    parts_g = cat.get(roles["frame"]).mass_g + 4 * cat.get("RF-MOT-S1404").mass_g + cat.get(roles["stack"]).mass_g
    assert line["terms"] == {"frame_g": cat.get(roles["frame"]).mass_g, "motors_g": 4 * cat.get("RF-MOT-S1404").mass_g, "escs_g": cat.get(roles["stack"]).mass_g,
                             "max_pack_current_a": 4 * esc_a}
    assert line["mass_g"] == pytest.approx(default_policy.hardware_mass_fixed_g + default_policy.hardware_mass_fraction * parts_g
                                           + default_policy.hardware_mass_per_amp_g * 4 * esc_a, rel=1e-12)
    assert line["formula_equal"] is True and line["recomputed_equal"] is True and "absent_as_zero" not in line
    assert line["computation"].endswith("esc_rating: the ESC record's cont_current_a, nothing giving the motor's full-throttle current")
    assert any(f["field"] == "stack.esc.cont_current_a" and f.get("value") == esc_a for f in line["fields"])  # the stack's own ESC, read under the stack
    mmc = next(f for f in b["build"]["performance"] if f["figure"] == "motor_max_current_a")
    assert mmc["value"] is None and next(f for f in mmc["fields"] if f["field"] == "motor.max_current_a")["in_place"] == ev.MOTOR_CURRENT_UNKNOWN
    assert mmc["computation"]["rating"]["candidates"] == [] and mmc["computation"]["rating"]["formula_value"] is None
    assert b["absent_as_zero"] == [] and b["unexplained"] == [] and b["not_reproduced"] == []


def test_with_no_full_throttle_current_the_leads_carry_the_escs_rating(tmp_path, default_policy):
    """PHY-012 review round 3 (P4) on the same build (profile 01, the 1404 motor with nothing that gives its full-throttle current): no
    lead is sized below the draw. The motor leads carry the stack's 35 A continuous rating per channel, the most its ESC is rated to
    deliver to one motor, and the note says so (by its own table that motor draws 16 A at 14.8 V, 18.17 A at full charge on the 3-inch
    golden's pack). The pack leads carry the larger of the hover current x connector_cont_margin and the pack's full-throttle current,
    every motor at that rating and the continuous loads at the pack's voltage under that draw (Performance.pack_full_throttle_current_a),
    / connector_peak_factor; the evidence bundle restates that current apart from the engine. The guide's soldering station reads the
    wiring's pack-lead gauge. With the stack's record gone from the catalogue the motor leads read n/a, unverified."""
    from rotorforge_engine.electrical import wire_awg_for_current
    from rotorforge_engine.outputs.guide import tools_for
    from rotorforge_engine.outputs.wiring import wiring

    d = _fixture_dir(tmp_path / "cat", _no_motor_current)
    cat = Catalogue.load_dir(d)
    req = _req(PROFILES[0])
    pol = default_policy
    build = Engine(cat, pol).build(req)
    assert isinstance(build, Build) and build.performance.motor_max_current_a is None
    p = build.performance
    assert p.motor_max_current_source is None  # no rating, no source: the result page reads n/a, never "full-throttle figure"
    stack = cat.get(build.selection["roles"]["stack"])
    assert stack.esc.cont_current_a == 35.0 and p.rotors == 4
    rows = wiring(build, req, pol, cat)
    pack, motors = rows[0], next(w for w in rows if w.carries == "three phase")
    assert motors.current_a == 35.0 and motors.gauge == f"{wire_awg_for_current(35.0, pol)} AWG"
    assert motors.note.startswith(f"motor leads at the {stack.esc.name}'s 35 A continuous rating per channel, the most it is rated to deliver to one motor "
                                  "(no full-throttle current on this propeller")
    i_full = p.pack_full_throttle_current_a
    assert i_full is not None and 4 * 35.0 < i_full < 4 * 35.0 * 1.01  # the motors at the ESC's rating and the continuous loads
    assert pack.current_a == max(p.hover_current_a * pol.connector_cont_margin, i_full / pol.connector_peak_factor) == i_full / pol.connector_peak_factor
    assert pack.gauge == f"{wire_awg_for_current(pack.current_a, pol)} AWG" and f"every motor at the {stack.esc.name}'s 35 A continuous rating per channel" in pack.note
    b = _bundle(build, cat, pol, req, PROFILES[0])
    entry = next(f for f in b["build"]["performance"] if f["figure"] == "pack_full_throttle_current_a")
    pc = entry["computation"]["pack_current"]
    assert (pc["from"].split(":")[0], pc["current_per_rotor_a"], pc["formula_equal"], pc["continuous_load_w"]["formula_equal"]) == ("esc_rating", 35.0, True, True)
    assert pc["formula_value"] == pytest.approx(4 * 35.0 + pc["continuous_load_w"]["formula_value"] / pc["terminal_v"], rel=1e-12)
    assert any(f["field"] == "stack.esc.cont_current_a" for f in entry["fields"]) and b["unexplained"] == []
    assert tools_for(build, req, pol, cat)[0].endswith(f"(pack leads are {pack.gauge})")
    del cat.components[stack.id]
    bare = next(w for w in wiring(build, req, pol, cat) if w.carries == "three phase")
    assert (bare.gauge, bare.current_a) == ("n/a", None)
    assert bare.note == "motor leads unverified: no full-throttle current on this propeller and no ESC record to bound it; swap any two phases to reverse direction"


def test_a_pack_limited_full_throttle_on_the_escs_rating_says_so(tmp_path, default_policy):
    """The profile-01 build whose 1404 motor states no current: its pack's full-throttle current, 140.91 A, rests on the stack's 35 A
    continuous rating per channel (nothing gives the motor's; the wiring and hardware mass is sized on it too, ENG-146, so the build
    takes the 850 mAh pack). On a pack stated at a 50 C burst (42 A, test-only) the Full-throttle current proof warns that the pack
    limits full throttle and names that rating as what the current rests on."""
    import dataclasses

    from rotorforge_engine.assembly import assemble
    from rotorforge_engine.compat import proofs as compat_proofs

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", _no_motor_current))
    req = _req(PROFILES[0])
    eng = Engine(cat, default_policy)
    build = eng.build(req)
    assert isinstance(build, Build) and round(build.performance.pack_full_throttle_current_a, 2) == 140.91 and build.selection["roles"]["battery"] == "RF-BAT-S4S850"
    pol = eng.effective_policy(req)
    rho = air_density(req.altitude_m, req.temperature_c)
    asm = assemble(cat, eng._selection_from(dict(build.selection), {}), req, pol, rho)
    assert asm.pack_current.source == "esc_rating"
    weak = dataclasses.replace(asm, sel=dataclasses.replace(asm.sel, battery=asm.sel.battery.model_copy(update={"c_rating_burst": 50.0})))
    proof = next(p for p in compat_proofs(weak, req, pol, rho) if p.interface == "Full-throttle current")
    assert proof.state == ProofState.WARN and proof.chosen == "pack burst 42 A"
    assert proof.requirement == ("motors can pull 141 A at full throttle (every motor at the ESC's continuous rating per channel: nothing gives the motor's "
                                 "full-throttle current)")


def test_the_bundle_names_the_seed_a_stored_build_drew(default_policy):
    """The confidence's seed as the run records it: a build stored since policy version 12 drew the policy's monte_carlo_seed, which the
    bundle names; one stored before (its seed drawn from its own request) is re-drawn from that seed and named so, its confidence still
    reproduced."""
    req = _req(PROFILES[0])
    cat = synthetic_catalogue()
    build = Engine(cat, default_policy).build(req)
    assert build.run.seed == default_policy.monte_carlo_seed
    now = _bundle(build, cat, default_policy, req)["build"]["confidence"]["score"]["computation"]
    assert f"seed {build.run.seed}, the policy's monte_carlo_seed the run metadata records" in now
    from rotorforge_engine.optimise import AvionicsPlan, evaluate

    eng = Engine(cat, default_policy)
    sel = eng._selection_from(dict(build.selection), {})
    old_conf = evaluate(cat, eng.effective_policy(req), req, sel, AvionicsPlan(aircraft=dict(sel.avionics), ground_kit=dict(sel.ground_kit)), seed=1234567).confidence
    stored = build.model_copy(update={"run": build.run.model_copy(update={"seed": 1234567}), "confidence": old_conf})
    b = _bundle(stored, cat, default_policy, req)
    words = b["build"]["confidence"]["score"]["computation"]
    assert ("seed 1234567, the one the run metadata records: drawn from the request when the result was stored, before policy version 12 gave every "
            "request the policy's monte_carlo_seed (7 here), so the samples are re-drawn from 1234567") in words
    assert b["build"]["recomputed"]["confidence_equal"] is True


def _s2306_at_90(only_14v8: bool = False, no_dc_model: bool = False):
    """The S2306's points all stated at 90 % throttle (test-only), optionally with only its 14.8 V table and without Rm and Io."""
    def edit(c):
        m = c["RF-MOT-S2306"]
        if only_14v8:
            m["thrust_tables"] = [t for t in m["thrust_tables"] if abs(t["voltage_v"] - 22.2) > 1e-6]
        for t in m["thrust_tables"]:
            for q in t["points"]:
                q["throttle_pct"] = 90.0
        if no_dc_model:
            for k in ("rm_ohm", "io_a"):
                m.pop(k)
                m["provenance"].pop(k)
    return edit


def test_points_measured_below_full_throttle_are_written_out_as_lower_bounds(tmp_path, default_policy):
    """The bundle of a build whose full-throttle figures are stated below full throttle (PHY-012 review rounds 3 and 4).
    (a) The S2306's points all at 90 %, the 5-inch cheapest request (4S 850 mAh): each figure, the matched 14.8 V table's top point and
    the published maximum, is marked as measured below full throttle, a lower bound only; the rating, the motor's rated 36.0 A, and
    the stand, the coefficient model's 1265.91 g, each restate their lower limits from those points apart from the engine; nothing is
    unexplained or not reproduced. (b) Only the 14.8 V table, on 6S, the motor's Rm and Io left out (no coefficient model): the
    published maximum, measured at 14.8 V below the 21.17 V loaded pack, gives the thrust as a lower bound and the rpm is the estimate
    from above at part throttle, the most the motor turns at the loaded voltage, KV V: 42413.3 rpm at the 24.17 V the full pack gives
    under load, where the tip Mach reads it (PHY-029; a part-throttle point's own resistance at the ESC input is the switching, no
    rotor's), which the bundle writes out apart from the engine and finds equal. (c) As
    (b) with a test-only rated 15 A: the point's lower limit, 18.54 A, holds the rating (source 'part_throttle', which the ESC proof
    names), and the bundle restates it: the value is unverified (a lower limit, no upper estimate), so the ESC proof is unverified (an ESC
    short of the limit with the headroom fails), the leads carry the larger of the limit and the ESC's 40 A rating (the motor draws
    38.81 A unmodified, not the 18.54 A limit) and the stand line is unverified. (d) As (a) with the propeller record's ct0 x 0.7
    (test-only): the model's stand falls under the published maximum's lower limit, 2000 g x (16.8 / 22.2)^2 = 1145.4 g, so the stand is
    unverified (None, source 'part_throttle'), which the bundle restates."""
    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "a", _s2306_at_90()))
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap")
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and (build.selection["roles"]["motor"], build.selection["roles"]["battery"]) == ("RF-MOT-S2306", "RF-BAT-S4S850")
    b = _bundle(build, cat, default_policy, req)
    perf = {f["figure"]: f for f in b["build"]["performance"]}
    figs = perf["twr_derated"]["computation"]["full_throttle"]["figures"]
    assert [f["from"] for f in figs] == ["table", "published"]
    assert all(f["standing"] == "a lower bound of the full-throttle thrust, current and rpm: measured below full throttle, never one operating point" for f in figs)
    rating = perf["motor_max_current_a"]["computation"]["rating"]
    assert (rating["value"], rating["from"], rating["formula_equal"]) == (36.0, "motor_rating", True)
    assert {x["from"] for x in rating["minimums"]} == {"table", "published"} and all(x["current_a"]["formula_equal"] and x["voltage"]["formula_equal"] for x in rating["minimums"])
    stand = perf["stand_thrust_g"]["computation"]["stand"]
    assert (round(stand["value"], 2), stand["from"], stand["formula_equal"]) == (1265.91, "model", True)
    assert round(max(x["thrust_g"]["formula_value"] for x in stand["minimums"]), 1) == 1145.4 and all(x["thrust_g"]["formula_equal"] for x in stand["minimums"])
    assert b["unexplained"] == [] and b["not_reproduced"] == []
    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "b", _s2306_at_90(only_14v8=True, no_dc_model=True)))
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap", cells=6)
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["battery"] == "RF-BAT-S6S1300"
    b = _bundle(build, cat, default_policy, req)
    perf = {f["figure"]: f for f in b["build"]["performance"]}
    ft = perf["twr_derated"]["computation"]["full_throttle"]
    rpm = perf["tip_mach"]["computation"]["full_throttle_rpm"]
    assert [f["from"] for f in ft["figures"]] == ["published"] and ft["figures"][0]["standing"].endswith("measured below full throttle, never one operating point")
    kv, v = cat.get("RF-MOT-S2306").kv, rpm["loaded_voltage_v"]  # the tip Mach's point at full charge (PHY-029), above the nominal point's
    assert (rpm["from"], rpm["rpm_figure"], rpm["formula_equal"]) == ("upper_estimate", "published", True) and v > ft["loaded_voltage_v"] > 14.8
    assert rpm["rpm"] == pytest.approx(kv * v, rel=1e-12) and round(rpm["rpm"], 1) == 42413.3
    assert b["unexplained"] == [] and b["not_reproduced"] == []

    def rated_15(c):  # (c) as (b) with a test-only rated 15 A: the point's lower limit, 18.54 A, holds the rating
        _s2306_at_90(only_14v8=True, no_dc_model=True)(c)
        c["RF-MOT-S2306"]["max_current_a"] = 15.0

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "c", rated_15))
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and round(build.performance.motor_max_current_a, 2) == 18.54
    b = _bundle(build, cat, default_policy, req)
    rating = next(f for f in b["build"]["performance"] if f["figure"] == "motor_max_current_a")["computation"]["rating"]
    assert (rating["from"], rating["formula_equal"], rating["formula_value"]) == ("part_throttle", True, build.performance.motor_max_current_a)
    assert rating["minimums"][0]["current_a"]["formula_value"] == build.performance.motor_max_current_a > 15.0
    esc = next(p for p in build.proofs if p.interface == "Motor current to ESC")
    assert esc.requirement.startswith("at least 18.5 A per motor, a point measured below full throttle on this propeller")
    assert esc.state == ProofState.UNVERIFIED and esc.margin.endswith("a lower limit only: no figure gives an upper estimate of the motor's full-throttle current")
    assert build.performance.motor_max_current_source == "part_throttle" and "unverified: held at 18.54 A" in next(
        n for n in build.performance.notes if n.startswith("full-throttle current for the ratings"))
    from rotorforge_engine.outputs.wiring import wiring
    from rotorforge_engine.outputs.workshop import inputs_from_builds, rule_propulsion_test

    esc_rec = cat.get(build.selection["roles"]["esc"])
    phase = next(w for w in wiring(build, req, default_policy, cat) if w.carries == "three phase")
    assert phase.current_a == max(18.543242503988584, esc_rec.cont_current_a) == esc_rec.cont_current_a == 40.0  # the motor draws 38.81 A unmodified
    assert f"the larger of the 19 A lower limit a point measured below full throttle sets and the {esc_rec.name}'s 40 A continuous rating" in phase.note
    pack_lead = wiring(build, req, default_policy, cat)[0]  # the pack lead names what every motor's current rests on
    assert (pack_lead.gauge, pack_lead.note.split("; ")[0]) == ("10 AWG", (f"sized for 4 A hover x 1.5 and 160 A full throttle / 3, every motor at the larger "
                                                                          f"of the 19 A lower limit a point measured below full throttle sets and the "
                                                                          f"{esc_rec.name}'s 40 A continuous rating per channel"))
    no_esc = Catalogue.load_dir(_fixture_dir(tmp_path / "c_no_esc", rated_15))
    del no_esc.components[esc_rec.id]  # the ESC record gone: a lower limit alone sizes no lead
    bare = next(w for w in wiring(build, req, default_policy, no_esc) if w.carries == "three phase")
    assert (bare.current_a, bare.gauge) == (None, "n/a") and bare.note.startswith(  # one ESC per arm: each ESC's phase leads to its motor
        "phase leads unverified: at least 19 A, a lower limit a point measured below full throttle sets, and no ESC record to bound it")
    pack = next(f for f in b["build"]["performance"] if f["figure"] == "pack_full_throttle_current_a")["computation"]["pack_current"]
    assert (pack["current_per_rotor_a"], pack["formula_equal"], pack["from"].split(":")[0]) == (40.0, True, "part_throttle")
    import dataclasses

    from rotorforge_engine.assembly import assemble
    from rotorforge_engine.compat import proofs as compat_proofs

    eng, rho = Engine(cat, default_policy), air_density(req.altitude_m, req.temperature_c)
    pol = eng.effective_policy(req)
    asm = assemble(cat, eng._selection_from(dict(build.selection), {}), req, pol, rho)
    weak = dataclasses.replace(asm, sel=dataclasses.replace(asm.sel, battery=asm.sel.battery.model_copy(update={"c_rating_burst": 50.0})))
    limited = next(p for p in compat_proofs(weak, req, pol, rho) if p.interface == "Full-throttle current")  # a 50 C burst (test-only)
    assert (limited.state, limited.chosen) == (ProofState.WARN, "pack burst 65 A") and limited.requirement == (
        f"motors can pull {asm.pack_current.current_a:.0f} A at full throttle (every motor at the larger of the 18.54 A lower limit a point measured "
        f"below full throttle sets and the {esc_rec.name}'s 40 A continuous rating per channel: nothing gives an upper estimate of the motor's "
        "full-throttle current)")
    unsourced = build.model_copy(update={"performance": build.performance.model_copy(update={"motor_max_current_source": None})})  # stored without it
    assert next(w for w in wiring(unsourced, req, default_policy, cat) if w.carries == "three phase").current_a == 40.0  # read again from the selection
    stand_line = next(x for x in rule_propulsion_test(inputs_from_builds([(build, req)], default_policy, cat), default_policy, cat) if x.subtype == "thrust_stand")
    assert build.performance.stand_thrust_g is None and stand_line.component_id is None and "unverified" in stand_line.spec

    def stage_esc(c):  # (c') as (c) with the 40 A ESC stated at 20 A (test-only): short of the lower limit with the headroom, so it fails
        rated_15(c)
        c["RF-ESC-S40"]["cont_current_a"] = 20.0
        c["RF-ESC-S40"]["burst_current_a"] = 25.0

    cat2 = Catalogue.load_dir(_fixture_dir(tmp_path / "c2", stage_esc))
    from rotorforge_engine.optimise import AvionicsPlan, evaluate
    eng2 = Engine(cat2, default_policy)
    sel2 = eng2._selection_from(dict(build.selection), {})
    cand2 = evaluate(cat2, eng2.effective_policy(req), req, sel2, AvionicsPlan(aircraft=dict(sel2.avionics), ground_kit=dict(sel2.ground_kit)))
    short = next(p for p in cand2.proofs if p.interface == "Motor current to ESC")
    assert (short.state, short.margin) == (ProofState.FAIL, "ESC is 3.2 A short of the policy headroom")  # 18.54 A x 1.25 = 23.2 A against 20 A
    assert b["unexplained"] == [] and b["not_reproduced"] == []

    def weak_prop(c):  # (d) as (a) with the propeller record's ct0 x 0.7: the model's stand falls under the published maximum's limit
        _s2306_at_90()(c)
        c["RF-PRP-S5146"]["ct0"] = c["RF-PRP-S5146"]["ct0"] * 0.7

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "d", weak_prop))
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap")
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["battery"] == "RF-BAT-S4S850"
    b = _bundle(build, cat, default_policy, req)
    stand = next(f for f in b["build"]["performance"] if f["figure"] == "stand_thrust_g")["computation"]["stand"]
    assert (stand["from"], stand["formula_equal"], stand["value"], stand["formula_value"]) == ("part_throttle", True, None, None)  # unverified
    model = next(x for x in stand["candidates"] if x["from"] == "model")
    low = max(x["thrust_g"]["formula_value"] for x in stand["minimums"])
    assert [x["from"] for x in stand["candidates"]] == ["model"] and model["model"]["thrust_g"]["formula_value"] < low and round(low, 1) == 1145.4
    assert build.performance.stand_thrust_g is None and stand["note"].startswith("thrust on the stand unverified: at least 1145 g")
    assert any(n.startswith("thrust on the stand unverified: at least 1145 g") for n in build.performance.notes)  # the build's note says why
    stand_line = next(x for x in rule_propulsion_test(inputs_from_builds([(build, req)], default_policy, cat), default_policy, cat) if x.subtype == "thrust_stand")
    assert stand_line.component_id is None and stand_line.spec.endswith("carries no thrust on the stand (no upper estimate of it: no figure measured at "
                                                                        "full throttle on the propeller and no coefficient model, or a point measured "
                                                                        "below full throttle above them)")
    assert b["unexplained"] == [] and b["not_reproduced"] == []


def test_a_motor_current_stored_without_its_source_is_computed_again(tmp_path, default_policy):
    """A build stored before the rating's source existed carries the current an earlier rule computed (the 3-inch golden's 1404 at its
    own 14.8 V table point, 16 A): the wiring, the workshop and the guide read the current its stored selection gives on the catalogue
    now, with its source (the table's top point at the pack's full charge, 18.17 A, 14 AWG motor leads), never the stored figure under
    the live source (16 A read as the table's, 16 AWG). Where nothing gives a current now (the 1404 without its current, Rm and Io,
    test-only) the stored figure is not read either: the motor leads carry the stack's 35 A rating per channel, as for a build that
    never carried one."""
    from rotorforge_engine.outputs.wiring import live_build, wiring

    req = RequirementSet(control_system="radio_fpv", prop_size_in=3, wind="calm")
    cat = synthetic_catalogue()
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    p = build.performance
    assert (round(p.motor_max_current_a, 2), p.motor_max_current_source) == (18.17, "table")
    stored = build.model_copy(update={"performance": p.model_copy(update={"motor_max_current_a": 16.0, "motor_max_current_source": None})})
    live = live_build(stored, req, default_policy, cat).performance
    assert (live.motor_max_current_a, live.motor_max_current_source) == (p.motor_max_current_a, "table")
    lead = next(w for w in wiring(stored, req, default_policy, cat) if w.carries == "three phase")
    assert (lead.current_a, lead.gauge) == (p.motor_max_current_a, "14 AWG")  # the stored 16 A would read 16 AWG
    unrated = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", _no_motor_current))
    none_now = live_build(stored, req, default_policy, unrated).performance
    assert (none_now.motor_max_current_a, none_now.motor_max_current_source) == (None, None)
    bare = next(w for w in wiring(stored, req, default_policy, unrated) if w.carries == "three phase")
    assert bare.current_a == 35.0 and "35 A continuous rating per channel, the most it is rated to deliver to one motor" in bare.note


def test_a_lower_limit_with_no_rating_candidate_holds_the_rating(tmp_path, default_policy):
    """The S2306 with its points stated at 90 % throttle, its 14.8 V table only, no Rm and Io and no rated current (test-only): no
    figure measured at full throttle, no coefficient model, no rating, so no candidate of the ratings, and one lower limit, the published
    maximum's 19.19 A taken down to the 24.17 V pack and the thinner air, 18.54 A. The limit holds the rating, unverified (source
    'part_throttle'): the ESC proof is unverified on the 40 A ESC and the motor leads carry its 40 A, 12 AWG; the search offers no ESC
    short of the limit with the 25 % headroom, 23.2 A (with the 40 A ESC stated at 15 A it takes the 35 A 4-in-1), and the same
    selection on the 15 A ESC fails, 8.2 A short, never passing unverified with 16 AWG leads. The bundle restates the limit."""
    from rotorforge_engine.outputs.wiring import wiring

    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap", cells=6)

    def unrated(c, esc_a=None):
        _s2306_at_90(only_14v8=True, no_dc_model=True)(c)
        c["RF-MOT-S2306"].pop("max_current_a", None)
        c["RF-MOT-S2306"]["provenance"].pop("max_current_a", None)
        if esc_a is not None:
            c["RF-ESC-S40"]["cont_current_a"], c["RF-ESC-S40"]["burst_current_a"] = esc_a, esc_a + 5.0

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "a", unrated))
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["esc"] == "RF-ESC-S40"
    p = build.performance
    assert (round(p.motor_max_current_a, 2), p.motor_max_current_source) == (18.54, "part_throttle")
    assert next(n for n in p.notes if n.startswith("full-throttle current for the ratings")).endswith(
        "(no figure measured at full throttle on this propeller states a current, no coefficient model gives one and the motor states no rating): the "
        "full-throttle current is at least that, and nothing gives an upper estimate of it")
    esc = next(x for x in build.proofs if x.interface == "Motor current to ESC")
    assert esc.state == ProofState.UNVERIFIED and esc.requirement.startswith("at least 18.5 A per motor, a point measured below full throttle")
    phase = next(w for w in wiring(build, req, default_policy, cat) if w.carries == "three phase")
    assert (phase.current_a, phase.gauge) == (40.0, "12 AWG")
    b = _bundle(build, cat, default_policy, req)
    rating = next(f for f in b["build"]["performance"] if f["figure"] == "motor_max_current_a")["computation"]["rating"]
    assert (rating["from"], rating["candidates"], rating["formula_equal"]) == ("part_throttle", [], True)
    assert b["unexplained"] == [] and b["not_reproduced"] == []
    weak = Catalogue.load_dir(_fixture_dir(tmp_path / "b", lambda c: unrated(c, 15.0)))
    eng = Engine(weak, default_policy)
    other = eng.build(req)
    assert isinstance(other, Build) and other.selection["roles"]["esc"] == "RF-ESC-S35x4"  # the 15 A ESC is short of the limit with the headroom
    sel = eng._selection_from(dict(build.selection), {})
    short = evaluate(weak, eng.effective_policy(req), req, sel, AvionicsPlan(aircraft=dict(sel.avionics), ground_kit=dict(sel.ground_kit)))
    proof = next(x for x in short.proofs if x.interface == "Motor current to ESC")
    assert (proof.state, proof.margin) == (ProofState.FAIL, "ESC is 8.2 A short of the policy headroom")  # 18.54 A x 1.25 = 23.2 A against 15 A


def test_a_motor_without_max_current_a_has_an_unverified_thermal_check_the_monte_carlo_does_not_sample(six, tmp_path, default_policy):
    """ENG-146: the 1404 motor without max_current_a keeps its tables: the wiring and hardware line takes the full-throttle current the
    ratings read (the 14.8 V table's top point and the coefficient model) and counts nothing as zero. Its thermal check is unverified,
    named in the warnings, and the Monte Carlo samples no thermal check, never one that passes on no data; so no confidence figure lists
    an absent field. With the stated 16 A (profile 01 of the six) the thermal check is proved and sampled."""
    def drop(c):
        c["RF-MOT-S1404"].pop("max_current_a")
        c["RF-MOT-S1404"]["provenance"].pop("max_current_a")

    d = _fixture_dir(tmp_path / "cat", drop)
    cat = Catalogue.load_dir(d)
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"]["motor"] == "RF-MOT-S1404"
    thermal = next(k for k in build.requirement_checks if k["check"] == "motor_thermal")
    assert thermal["ok"] and thermal["unverified"] and thermal["margin"] == 0.0
    assert "motor_thermal" not in build.confidence.pass_fraction_by_check and "motor_thermal" not in build.confidence.sigma_margin_by_check
    assert any(w.startswith("motor thermal unverified: ") for w in build.warnings)
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    _k, line = _hardware(b)
    assert [c["table"]["field"] for c in line["rating_current"]["candidates"] if "table" in c] == ["motor.thrust_tables[0]"]
    assert "absent_as_zero" not in line and line["formula_equal"] is True
    conf = b["build"]["confidence"]
    assert all("absent_as_zero" not in conf[key] for key in conf) and conf["pass_fraction_by_check"]["recomputed_equal"] is True
    assert b["absent_as_zero"] == [] and b["unexplained"] == [] and b["not_reproduced"] == []
    _req_, stated, sb = six["01-3-inch-trainer"]
    assert stated.confidence.pass_fraction_by_check["motor_thermal"] == 1.0 and stated.confidence.sigma_margin_by_check["motor_thermal"] < 99.0
    assert not next(k for k in stated.requirement_checks if k["check"] == "motor_thermal")["unverified"]
    assert all("fields" not in sb["build"]["confidence"][key] for key in ("score", "pass_fraction_by_check", "sigma_margin_by_check"))


def test_a_mass_formula_the_engine_no_longer_runs_is_listed_as_not_reproduced(six, cat, monkeypatch, default_policy):
    """When the engine's wiring and hardware mass changes into something the stated formula does not describe (5 g more here), the
    build and its re-evaluation still agree, but the formula on the record's figures does not give the line: it is listed under
    not_reproduced with both values. A frame specification's stored line that its policy formula does not give is listed the same
    way, beside the re-evaluation's value."""
    real = assembly.hardware_mass_g
    monkeypatch.setattr(assembly, "hardware_mass_g", lambda *args: real(*args) + 5.0)
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    b = _bundle(build, cat, default_policy, req, PROFILES[0])
    k, line = _hardware(b)
    assert line["recomputed_equal"] is True and line["formula_equal"] is False and line["mass_g"] == pytest.approx(line["formula_value"] + 5.0, rel=1e-12)
    assert b["not_reproduced"] == [{"path": f"$.build.mass_table[{k}]", "name": HARDWARE, "value": line["mass_g"], "compared_with": line["formula_value"],
                                    "computation": "The engine's value against the formula the entry states, evaluated on the record's figures (see the entry at path)"}]
    monkeypatch.undo()
    req, hexa, _b = six["04-fibre-human-pilot-3-kg-10-km"]
    j = next(n for n, m in enumerate(hexa.mass_table) if m.item.startswith("Frame spec:"))
    stored = hexa.mass_table[j].mass_g
    edited = hexa.model_copy(update={"mass_table": [m.model_copy(update={"mass_g": stored + 1.0}) if n == j else m for n, m in enumerate(hexa.mass_table)]})
    b = _bundle(edited, cat, default_policy, req, PROFILES[3])
    line = b["build"]["mass_table"][j]
    assert line["formula_equal"] is False and line["formula_value"] == pytest.approx(stored, rel=1e-12) and line["recomputed_equal"] is False
    rows = [(u["path"], u["name"], u["value"], u["compared_with"]) for u in b["not_reproduced"]]
    assert rows == [(f"$.build.mass_table[{j}]", f"{line['item']}.mass_g", stored + 1.0, stored),  # against the re-evaluation, key by key
                    (f"$.build.mass_table[{j}]", line["item"], stored + 1.0, line["formula_value"])]  # against the policy formula


def test_an_esc_without_a_mass_is_not_sourced_and_never_counts_0_g(tmp_path, default_policy):
    """ENG-146: the gate asks a standalone ESC for its mass. The 50 A 4-in-1 without mass_g is not sourced, so profile 02 builds on
    another ESC and no line counts 0 g for it; past the gate (a test catalogue that admits unsourced records) the search skips every
    option on it, naming the part, so the build is the same."""
    def drop(c):
        c["RF-ESC-S50x4"].pop("mass_g")
        c["RF-ESC-S50x4"]["provenance"].pop("mass_g")

    d = _fixture_dir(tmp_path / "cat", drop)
    cat = Catalogue.load_dir(d)
    assert not cat.is_sourced(cat.get("RF-ESC-S50x4"))
    req = _req(PROFILES[1])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build) and build.selection["roles"].get("esc") != "RF-ESC-S50x4"
    assert all(m.mass_g > 0.0 for m in build.mass_table)
    b = _bundle(build, cat, default_policy, req, PROFILES[1])
    assert b["absent_as_zero"] == [] and b["unexplained"] == []
    past = Engine(Catalogue.load_dir(d, allow_unsourced=True), default_policy).build(req)
    assert isinstance(past, Build) and past.selection["roles"] == build.selection["roles"] and all(m.mass_g > 0.0 for m in past.mass_table)


def test_without_a_run_the_reevaluation_keeps_evaluate_s_own_seed(six, cat, default_policy, monkeypatch):
    """The re-evaluation passes the run's seed to search.evaluate; a result with no run passes none, so evaluate keeps its own
    default (no copy of it in the bundle), and its confidence is not compared because its seed is not known."""
    req, build, _b = six["01-3-inch-trainer"]
    seen: list = []
    real = ev.evaluate

    def recording(*args, **kwargs):
        seen.append(kwargs.get("seed", "evaluate's default"))
        return real(*args, **kwargs)

    monkeypatch.setattr(ev, "evaluate", recording)
    b = _bundle(build.model_copy(update={"run": None}), cat, default_policy, req, PROFILES[0])
    assert seen == ["evaluate's default"]
    conf = b["build"]["confidence"]
    assert b["run"] is None and conf["recomputed_note"].startswith("The result carries no run") and all("recomputed_equal" not in conf[k] for k in ConfidenceBreakdown.model_fields)
    assert "the result carries no run, so its seed is not known" in conf["score"]["computation"]
    assert b["unexplained"] == [] and b["not_reproduced"] == [] and b["build"]["recomputed"]["performance_equal"] is True
    seen.clear()
    _bundle(build, cat, default_policy, req, PROFILES[0])
    assert seen == [build.run.seed]


def test_a_single_flight_aircraft_records_the_margins_it_releases(cat, default_policy):
    req = RequirementSet(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate", design_life_flights=1)
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    b = _bundle(build, cat, default_policy, req)
    rows = {r["key"]: r for r in b["derived_margins"]}
    assert rows["single_flight"]["value"] is True and rows["pack_reused"]["value"] is False
    assert rows["reserve_pct"]["value"] == 3.0 and [p["policy_key"] for p in rows["reserve_pct"]["policy"]] == ["single_flight_reserve_pct", "reserve_pct_default"]
    assert rows["esc_headroom"]["value"] == 0.05 and [p["policy_key"] for p in rows["esc_headroom"]["policy"]] == ["esc_headroom", "esc_headroom_single_flight"]
    assert rows["thermal_fraction_max"]["origin"].startswith("single flight of ~15 min: per-flight heat only")
    assert "motor_thermal_time_constant_s" not in {p["policy_key"] for p in rows["thermal_fraction_max"]["policy"]}
    esc = next(p for p in b["policy_values"] if p["policy_key"] == "esc_headroom")
    assert esc["value"] == 0.05 and esc["table_value"] == 0.25 and esc["origin"].startswith("derived for this mission (esc_headroom")
    assert b["unexplained"] == []


def test_the_stored_margin_regime_is_compared_with_what_the_engine_gives_again(six, cat, default_policy):
    """Build.margins as the result stores it: the profile, each value with its default, the user's overrides and the derived margins
    with the origin texts the engine stored, each compared with Policy.margins_used for the request and margins.derive for the build.
    A stored derived margin edited (reserve_pct 99, hover_floor 9.9) and a stored override the request does not make are listed
    under not_reproduced with both values; nothing stored is dropped."""
    req, build, b = six["01-3-inch-trainer"]
    m = b["margins"]
    assert {r["key"]: r["value"] for r in m["derived"]} == build.margins.derived and all(r["recomputed_equal"] is True for r in m["derived"])
    assert m["overrides"] == [] and m["only_in_recomputed"] == [] and m["profile_check"] == {"field": "profile", "value": "conservative", "recomputed_equal": True}
    assert all(v["recomputed_equal"] is True for v in m["values"])
    origin = next(r for r in m["derived"] if r["key"] == "hover_floor_origin")
    assert origin["value"] == build.margins.derived["hover_floor_origin"] and origin["computation"] == ev.STORED_DERIVED
    edited = build.model_copy(update={"margins": build.margins.model_copy(update={"derived": {**build.margins.derived, "reserve_pct": 99.0, "hover_floor": 9.9}})})
    e = _bundle(edited, cat, default_policy, req, PROFILES[0])
    assert {u["name"]: (u["value"], u["compared_with"]) for u in e["not_reproduced"]} == {"reserve_pct": (99.0, build.margins.derived["reserve_pct"]),
                                                                                       "hover_floor": (9.9, build.margins.derived["hover_floor"])}
    assert "2 value(s) not reproduced" in e["summary"] and "| reserve_pct | 99 | no |" in ev.to_markdown(e)
    over = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", margin_overrides={"thrust_derate": 0.85})
    b2 = Engine(cat, default_policy).build(over)
    assert isinstance(b2, Build)
    e2 = _bundle(b2, cat, default_policy, over)
    assert e2["margins"]["overrides"] == [{"policy_key": "thrust_derate", "value": 0.85, "origin": "override (requirement margin_overrides)", "recomputed_equal": True}]
    assert e2["not_reproduced"] == []
    forged = b2.model_copy(update={"margins": b2.margins.model_copy(update={"overrides": {**b2.margins.overrides, "esc_headroom": 0.5}})})
    e3 = _bundle(forged, cat, default_policy, over)
    assert [(u["name"], u["value"], u["compared_with"]) for u in e3["not_reproduced"]] == [("esc_headroom", 0.5, None)]


def test_sources_that_do_not_count_are_flagged_and_paid_ones_say_so():
    cat = Catalogue()
    cat.add_source(Source(id="src-old", url="file:contractor.json", publisher="Contractor", publisher_class=PublisherClass.UNSOURCED, retrieved_at=date(2026, 9, 1)))
    cat.add_source(Source(id="src-ecalc", url="https://www.ecalc.ch/xcoptercalc.php", publisher="eCalc", publisher_class=PublisherClass.PRO_DATABASE,
                          licence=Licence.PRIVATE_USE, retrieved_at=date(2026, 11, 7), cost=CostClass.MEMBERSHIP))
    ref, problem = ev.source_ref(cat, FieldProvenance(source_id="src-old", derivation=Derivation.MIGRATED_UNSOURCED))
    assert problem == "publisher class unsourced is not a reliable source" and ref["read_date"] == "2026-09-01"
    ref, problem = ev.source_ref(cat, FieldProvenance(source_id="src-ecalc", derivation=Derivation.READ_CALCULATOR, note="eCalc entry", derived_from=["kv"]))
    assert problem is None and ref["cost"] == "membership" and ref["licence"] == "private_use" and ref["note"] == "eCalc entry" and ref["derived_from"] == ["kv"]
    ref, problem = ev.source_ref(cat, FieldProvenance(source_id="src-gone", derivation=Derivation.STATED))
    assert problem == "source src-gone is not in the catalogue's sources" and ref["read_date"] is None
    assert ev.source_ref(cat, None) == (None, "no provenance")


# ------------------------------------------------------------------------------------------------------------- cross-checks
def test_the_validation_reports_give_the_build_its_diameter_class(six):
    """The UIUC sweep (PHY-010, PHY-011): the 3-inch build's class with its summary, the fallback by the diameter table alone beside
    the fallback with the pitch factor, the leave-one-brand-out error of the factor for the class, the build's pitch-ratio band with
    the band's own summary, and both figure-of-merit tables equal to the build's."""
    _r, _b, small = six["01-3-inch-trainer"]
    by_kind = {v["kind"]: v for v in small["cross_checks"]["validation"]}
    rep = json.loads(UIUC.read_text())
    uiuc = by_kind["propeller model residuals by diameter class"]
    assert uiuc["applies"] and uiuc["class"] == "under 4 in" and uiuc["bounds_in"] == [0.0, 4.0] and uiuc["item"] == "PHY-010, PHY-011"
    assert uiuc["summary"]["files"] == 16 and uiuc["summary"]["coefficient_points"]["median"] == rep["classes"]["under 4 in"]["coefficient_points"]["median"]
    assert uiuc["summary"]["fallback_diameter_only"] == rep["classes"]["under 4 in"]["fallback_diameter_only"]
    assert {k: v for k, v in uiuc["pitch_factor_out_of_sample"].items() if k != "computation"} == rep["pitch_factor_fit"]["out_of_sample"]["classes"]["under 4 in"]
    assert uiuc["build"]["inside_measured_diameters"] is True and uiuc["build"]["hover_path"] == "table"
    assert uiuc["statistic_for_build"].startswith("none: the build's hover power comes from a published thrust table")
    assert uiuc["pitch_ratio"]["band"] == "0.75 to 1.0" and uiuc["pitch_ratio"]["summary"]["fallback"] == rep["pitch_classes"]["0.75 to 1.0"]["fallback"]
    assert uiuc["policy_compared"] == {"figure_of_merit_by_diameter": True, "figure_of_merit_pitch_factor": True} and uiuc["policy_figure_of_merit_matches"] is True
    nightly = by_kind["catalogue validation"]
    assert nightly["applies"] is False and "dd871971c8d0a081" in nightly["reason"]
    _r, _b, big = six["04-fibre-human-pilot-3-kg-10-km"]
    uiuc = next(v for v in big["cross_checks"]["validation"] if v["report"]["path"].endswith(UIUC.name))
    assert uiuc["class"] == "10 in and over" and uiuc["build"]["inside_measured_diameters"] is False  # 23 in against 10 to 21 in measured


def test_the_calculator_check_report_gives_the_build_its_size_class(six):
    """The PHY-004 report (catalog_data/reports, as calculator_check wrote it) states its size classes as labels and its summaries
    under engine.by_size_class; its classes are read from the calculator check's own SIZE_CLASSES (lower bound included, upper
    excluded) once they are the report's labels and all 39 rows lie in their own class: the 3-inch build falls in '3-4 in' and the
    23-inch hexa in '21 in and up'; the summary is the report's block for that class, with the calculator's source and licence, and
    the report ran on the build's figure-of-merit tables."""
    rep = json.loads(ECALC_REPORT.read_text())
    sha = ev.load_json_file(ECALC_REPORT).sha256
    assert rep["size_classes"] == [c[0] for c in CALCULATOR_SIZE_CLASSES]
    for name, label, bounds, words, measured, paths, stat in (
        ("01-3-inch-trainer", "3-4 in", [0.0, 4.5], "0 to 4.5 in, the lower bound included and the upper excluded", [3.0, 4.0], {"table": 0, "model": 0, "fallback": 4},
         "none: no setup of the class took the build's table path; summary.engine describes the paths its setups took (paths)"),
        ("04-fibre-human-pilot-3-kg-10-km", "21 in and up", [20.5, None], "20.5 in and more", [21.5, 22.0, 24.5, 27.5, 28.0, 30.5],
         {"table": 2, "model": 0, "fallback": 8}, "summary.engine: the engine's own path on each setup of the class, 2 of its 10 setups on the build's table path (paths)"),
    ):
        _req_, build, b = six[name]
        v = next(x for x in b["cross_checks"]["validation"] if x["report"]["path"].endswith(ECALC_REPORT.name))
        assert v["kind"] == "engine residuals by propeller size class" and v["applies"] is True and v["class"] == label, name
        assert v["classes_read_from"]["reading"] == "producer"
        assert v["bounds_in"] == bounds and v["bounds_from"] == f"the calculator check's own bin for '{label}' (rotorforge_engine.calculator_check SIZE_CLASSES): {words}"
        assert v["summary"] == {"engine": rep["engine"]["by_size_class"][label], "fallback": rep["fallback"]["by_size_class"][label]}
        assert {k: v["label_check"][k] for k in ("rows", "checked", "inside")} == {"rows": 39, "checked": 39, "inside": 39}
        assert {k: n for k, n in v["paths"].items() if k != "computation"} == paths
        assert v["build"]["prop_in"] == build.performance.prop_in and v["build"]["measured_diameters_in"] == measured and v["build"]["inside_measured_diameters"] is True
        assert v["build"]["hover_path"] == "table" and v["statistic_for_build"] == stat
        assert v["policy_compared"] == {"figure_of_merit_by_diameter": True, "figure_of_merit_pitch_factor": True} and v["policy_figure_of_merit_matches"] is True
        assert v["source"]["path"].endswith(ECALC_REPORT.name) and v["report"]["sha256"] == sha
        assert {k: x for k, x in v["source"].items() if k != "path"} == {"sha256": sha, "name": "eCalc xcopterCalc", "url": "https://www.ecalc.ch/xcoptercalc.php",
                                                                       "publisher": "eCalc (Solution for All Markus Mueller)", "licence": "private_use",
                                                                       "derivation": "read_calculator", "read_on": ["2026-11-07"]}
        assert (v["sign"], v["item"], v["run_at"]) == (rep["sign"], rep["title"], rep["date"])
        md = ev.to_markdown(b)
        hover = rep["engine"]["by_size_class"][label]["hover_power"]
        assert f"| hover_power | {hover['n']} | {hover['median']:.6g} | {hover['p10']:.6g} | {hover['p90']:.6g} |" in md


def test_the_calculator_checks_own_bins_class_every_diameter_its_labels_leave_out(default_policy):
    """The labels' own words leave gaps ('3-4 in' then '5-6 in'); the calculator check's SIZE_CLASSES do not: 2.5, 4.5, 6.6, 9.6 and
    20.7 in each fall in the bin that holds them, and a bin holds its lower bound, not its upper."""
    rep = ev.load_json_file(ECALC_REPORT)

    def one(prop_in):
        return ev.validation_cross_check([rep], prop_in, None, "table", default_policy, "h", [])[0]

    assert [one(x)["class"] for x in (2.5, 4.4, 4.5, 6.6, 9.5, 9.6, 14.5, 20.7, 40.0)] == [
        "3-4 in", "3-4 in", "5-6 in", "7-9 in", "10-14 in", "10-14 in", "15-20 in", "21 in and up", "21 in and up"]
    assert all(one(x)["classes_read_from"]["reading"] == "producer" for x in (2.5, 20.7))
    assert one(6.6)["bounds_in"] == [6.5, 9.5]


def test_the_size_class_labels_are_read_in_their_own_words_when_the_report_is_not_the_checks(monkeypatch, tmp_path, default_policy):
    """A labelled report whose classes are not the calculator check's own (here the check's table changed under it) is read in the
    labels' own words: both ends of a label's span are inside it; a diameter between the labels' words has no class (never a guess);
    the statistic follows the build's hover path; a report that ran on other figure-of-merit tables says so. A row outside its own
    class's label, labels in other words, a class without a summary and labels that are not a list are each named, never fatal."""
    monkeypatch.setattr(ev, "CALCULATOR_SIZE_CLASSES", (("3-4.5 in", 0.0, 4.5),))
    phy = ev.load_json_file(ECALC_REPORT)

    def one(prop_in, path="table", policy=default_policy, rep=phy):
        return ev.validation_cross_check([rep], prop_in, None, path, policy, "h", [])[0]

    assert one(3.0)["classes_read_from"] == {"reading": "labels", "why": ("the calculator check's SIZE_CLASSES ['3-4.5 in'] are not the report's labels, so each "
                                                                          "label is read in its own words")}
    assert [one(x)["class"] for x in (3.0, 4.0, 5.0, 6.0, 9.0, 10.0, 21.0, 40.0)] == ["3-4 in", "3-4 in", "5-6 in", "5-6 in", "7-9 in", "10-14 in", "21 in and up",
                                                                                     "21 in and up"]
    assert one(3.0)["bounds_from"] == "the label '3-4 in' in its own words: 3 to 4 in, both included; the report states no numeric bounds"
    for x in (2.5, 4.2, 6.5, 20.7):
        e = one(x)
        assert e["applies"] is False and e["reason"] == f"no class label states a span that holds a {x:g} in propeller", x
    # inside its class, the build's diameter may still lie outside the diameters the class measured (21.5 to 30.5 in)
    assert [one(x)["build"]["inside_measured_diameters"] for x in (21.0, 25.0, 30.5, 40.0)] == [False, True, True, False]
    assert one(8.0, "model")["statistic_for_build"] == "summary.engine: the engine's own path on each setup of the class, 3 of its 7 setups on the build's model path (paths)"
    assert one(8.0, "fallback")["statistic_for_build"] == "summary.fallback: the fallback path run on every setup of the class, the path the build takes"
    assert one(8.0, None)["statistic_for_build"] == "none: the build's hover path is not known"
    assert one(None)["applies"] is False and one(None)["reason"] == "the build carries no propeller record"
    other = Policy.model_validate({**default_policy.model_dump(), "figure_of_merit_by_diameter": [[3.0, 0.5], [30.0, 0.72]]})
    assert one(8.0, policy=other)["policy_figure_of_merit_matches"] is False and one(8.0)["policy_figure_of_merit_matches"] is True
    flat = Policy.model_validate({**default_policy.model_dump(), "figure_of_merit_pitch_factor": []})  # the diameter table alone: not the report's tables
    assert one(8.0, policy=flat)["policy_compared"] == {"figure_of_merit_by_diameter": True, "figure_of_merit_pitch_factor": False}
    assert ev.label_span("3-4 in") == (3.0, 4.0) and ev.label_span("21 in and up") == (21.0, math.inf) and ev.label_span("under 4 in") is None
    assert ev.row_diameter({"prop": "KDE Direct KDE-CF 30.5x9.7x3"}) == 30.5 and ev.row_diameter({"prop": "a propeller"}) is None
    doc = json.loads(ECALC_REPORT.read_text())

    def variant(name: str, d: dict) -> ev.LoadedFile:
        p = tmp_path / name
        p.write_text(json.dumps(d))
        return ev.load_json_file(p)

    moved = json.loads(ECALC_REPORT.read_text())
    moved["rows"][0]["size_class"] = "21 in and up"  # a 5.1 in setup filed under the largest class
    e = one(23.0, rep=variant("validation_moved.json", moved))
    assert e["applies"] is False and e["reason"] == ("the class labels read in their own words disagree with the report's own rows: "
                                                     f"{doc['rows'][0]['setup']} (5.1 in in 21 in and up)")
    assert e["label_check"]["checked"] == 39 and e["label_check"]["inside"] == 38
    overlapping = {**doc, "size_classes": [*doc["size_classes"], "4-6 in"]}  # a label no row uses, whose span shares 4 in with '3-4 in'
    e = one(4.0, rep=variant("validation_overlapping.json", overlapping))
    assert e["applies"] is False and e["reason"] == "the labels ['3-4 in', '4-6 in'] each state a span that holds a 4 in propeller"
    assert one(3.0, rep=variant("validation_overlapping.json", overlapping))["class"] == "3-4 in"
    unread = {**doc, "size_classes": [*doc["size_classes"], "huge"]}  # a label in other words states no span: named, never read as one
    e = one(2.5, rep=variant("validation_unread.json", unread))
    assert e["applies"] is False and e["reason"] == "no class label states a span that holds a 2.5 in propeller; labels in other words: ['huge']"
    words = {**doc, "size_classes": ["small", "medium", "large"]}
    e = one(3.0, rep=variant("validation_words.json", words))
    assert e["applies"] is False and e["reason"] == "no row of the report gives a propeller diameter and a class label to check the labels' reading against"
    no_summary = {**doc, "engine": {**doc["engine"], "by_size_class": {k: s for k, s in doc["engine"]["by_size_class"].items() if k != "3-4 in"}}}
    e = one(3.0, rep=variant("validation_no_summary.json", no_summary))
    assert e["applies"] is False and e["reason"] == "the label 3-4 in holds a 3 in propeller but engine.by_size_class states no summary object for it"
    not_list = {**doc, "size_classes": "3-4 in"}
    e = one(3.0, rep=variant("validation_not_list.json", not_list))
    assert e["kind"] == "not recognised" and e["reason"] == "the report's size_classes is not a non-empty array of labels"
    assert ev.unexplained_numbers({"v": [one(x) for x in (3.0, 4.2, 23.0)]}) == []
    monkeypatch.undo()
    # the check's own bins with a row outside its class's bin: read in the labels' words, and the row is named
    e = one(23.0, rep=variant("validation_moved.json", moved))
    assert e["classes_read_from"]["reading"] == "labels" and e["classes_read_from"]["why"].startswith(f"rows ['{doc['rows'][0]['setup']}'] lie outside their class's bin")


def test_the_propulsion_report_gives_the_build_its_class_by_the_producers_bins(six, reports_dir, default_policy, tmp_path):
    """The propulsion residual report of physics/validation.py (the PHY-002 manufacturer tables and the SCR-038 bench join, saved from
    their inputs): its classes are DIAMETER_CLASSES and every table lies in its own class; the 5.1 in builds fall in '4 to 6 in'
    with its 24 bench tables, the 7 in build in '6 to 8 in' whose 7 tables are all 6 in, the 28 in hexas in '10 in and over' with the
    18 manufacturer tables of 24.5 to 30.5 in (the U8II Pro page read as one table per throttle sweep); the 3 in class holds no table,
    so the report does not apply to the
    3 in build. The report ran on the build's figure-of-merit tables and fallback efficiency."""
    rep = json.loads((reports_dir / PROPULSION).read_text())
    want = {"01-3-inch-trainer": ("under 4 in", None), "02-5-inch-trainer-cheapest": ("4 to 6 in", 24), "03-7-inch-long-range-10-km": ("6 to 8 in", 7),
            "04-fibre-human-pilot-3-kg-10-km": ("10 in and over", 18), "05-fibre-ai-ground-station-3-kg-10-km": ("10 in and over", 18),
            "06-autonomous-no-payload-1-km-15-min": ("4 to 6 in", 24)}
    for name, (_req_, build, b) in six.items():
        v = next(x for x in b["cross_checks"]["validation"] if x["report"]["path"].endswith(PROPULSION))
        cls, tables = want[name]
        assert v["kind"].startswith("propulsion model residuals") and v["class"] == cls, name
        assert v["class_check"] == {"tables": 49, "checked": 49, "inside": 49, "computation": v["class_check"]["computation"]}
        if tables is None:
            assert v["applies"] is False and v["reason"] == f"the class {cls} that holds a {build.performance.prop_in:g} in propeller holds no table of the report"
            continue
        assert v["applies"] is True and len(v["tables"]) == tables and v["summary"] == {k: rep["classes"][cls][k] for k in ("tables", "points", "fallback", "coefficient")}
        measured = sorted({t["diameter_in"] for t in v["tables"]})
        assert v["build"]["measured_diameters_in"] == measured and v["build"]["inside_measured_diameters"] is (measured[0] <= build.performance.prop_in <= measured[-1])
        assert v["statistic_for_build"].startswith("none: the build's hover power comes from a published thrust table")
        assert v["policy_compared"] == {"figure_of_merit_by_diameter": True, "figure_of_merit_pitch_factor": True, "electrical_efficiency_fallback": True}
    seven = next(x for x in six["03-7-inch-long-range-10-km"][2]["cross_checks"]["validation"] if x["report"]["path"].endswith(PROPULSION))
    assert seven["build"]["measured_diameters_in"] == [6.0] and seven["build"]["inside_measured_diameters"] is False
    assert seven["bounds_in"] == [6.0, 8.0] and seven["bounds_from"].startswith("physics/validation.py DIAMETER_CLASSES")
    # the statistic follows the build's hover path and where its coefficients came from
    one = [ev.load_json_file(reports_dir / PROPULSION)]
    assert ev.validation_cross_check(one, 5.0, 4.0, "fallback", default_policy, "h", [])[0]["statistic_for_build"].startswith("summary.fallback: momentum theory")
    assert ev.validation_cross_check(one, 5.0, 4.0, "model", default_policy, "h", [], "calibrated")[0]["statistic_for_build"].startswith(
        "summary.coefficient: ct0 and cp0 calibrated from each table's own points, as the build's rotor unit")
    assert "not its coefficients" in ev.validation_cross_check(one, 5.0, 4.0, "model", default_policy, "h", [], "record")[0]["statistic_for_build"]
    bad = {**rep, "tables": {**rep["tables"], "moved": {**next(iter(rep["tables"].values())), "class": "8 to 10 in"}}}
    p = tmp_path / "validation_bad_propulsion.json"
    p.write_text(json.dumps(bad))
    e = ev.validation_cross_check([ev.load_json_file(p)], 5.0, 4.0, "table", default_policy, "h", [])[0]
    assert e["applies"] is False and e["reason"].startswith("the report's tables lie outside their own class: moved (")
    renamed = {**rep, "classes": {f"bin {k}": c for k, c in rep["classes"].items()}}
    p.write_text(json.dumps(renamed))
    e = ev.validation_cross_check([ev.load_json_file(p)], 5.0, 4.0, "table", default_policy, "h", [])[0]
    assert e["applies"] is False and "are not physics/validation.py DIAMETER_CLASSES" in e["reason"]
    assert ev.unexplained_numbers({"v": [v for _n, (_r, _b, bb) in six.items() for v in bb["cross_checks"]["validation"]]}) == []


def test_a_class_holds_its_lower_bound_and_not_its_upper(default_policy):
    """Numeric bounds (the UIUC report's method.classes and pitch-ratio bands): a diameter or a pitch ratio on a boundary belongs
    to the class that starts there, never to the one that ends there."""
    uiuc = ev.load_json_file(UIUC)

    def one(prop_in, pitch_in=None, path="table", policy=default_policy):
        return ev.validation_cross_check([uiuc], prop_in, pitch_in, path, policy, "h", [])[0]

    assert [one(x)["class"] for x in (3.99, 4.0, 6.0, 8.0, 10.0, 30.0)] == ["under 4 in", "4 to 6 in", "6 to 8 in", "8 to 10 in", "10 in and over", "10 in and over"]
    assert [one(4.0, p)["pitch_ratio"]["band"] for p in (1.0, 2.0, 2.99, 3.0, 4.0)] == ["under 0.5", "0.5 to 0.75", "0.5 to 0.75", "0.75 to 1.0", "1.0 and over"]
    assert one(4.0, 3.0)["pitch_ratio"]["value"] == 0.75 and one(4.0, 3.0)["pitch_ratio"]["report_band"]["band"] == "0.75 to 1.0"
    assert one(4.0, path="model")["statistic_for_build"].startswith("coefficient_points: the coefficient path's implied hover-power error")
    assert one(4.0, path="fallback")["statistic_for_build"].startswith("fallback_points (per point) and fallback (per file): momentum theory")
    assert one(4.0, path="table")["statistic_for_build"].startswith("none: the build's hover power comes from a published thrust table")
    assert one(4.0, path=None)["statistic_for_build"] == "none: the build's hover path is not known"
    other = Policy.model_validate({**default_policy.model_dump(), "figure_of_merit_by_diameter": [[3.0, 0.5], [30.0, 0.72]]})
    assert one(4.0, policy=other)["policy_figure_of_merit_matches"] is False and one(4.0)["policy_figure_of_merit_matches"] is True


def test_a_report_without_diameter_classes_does_not_apply(tmp_path):
    p = tmp_path / "validation_other.json"
    p.write_text(json.dumps({"title": "residuals by size label", "by_size_class": {"21 in and up": {"median": -0.28}}}))
    out = ev.validation_cross_check([ev.load_json_file(p)], 23.0, 8.8, "table", Policy(), "h", [])
    assert out[0]["applies"] is False and out[0]["kind"] == "not recognised"
    assert ev.unexplained_numbers({"validation": out}) == []


def test_a_catalogue_validation_of_this_catalogue_brings_its_findings_on_the_build_parts(six, cat, tmp_path):
    _r, build, _b = six["01-3-inch-trainer"]
    p = tmp_path / "validation_2026-11-08.json"
    p.write_text(json.dumps({"run_at": "2026-11-08", "catalogue": "fixture", "catalogue_hash": cat.hash(), "validation": {"errors": 0, "warnings": 2, "infos": 0},
                             "findings": [{"component_id": "RF-MOT-S1404", "severity": "warn", "check": "thrust per mass", "detail": "synthetic finding"},
                                          {"component_id": "RF-MOT-S8012-100", "severity": "warn", "check": "thrust per mass", "detail": "not a part of this build"}],
                             "conflicts": []}))
    ids = [p_.component_id for p_ in build.parts]
    out = ev.validation_cross_check([ev.load_json_file(p)], 3.0, 2.5, "table", Policy(), cat.hash(), ids)
    assert out[0]["applies"] is True and [f["component_id"] for f in out[0]["findings"]] == ["RF-MOT-S1404"]
    assert ev.unexplained_numbers({"validation": out}) == []


def test_a_file_that_is_not_an_ecalc_result_is_named_and_left_out(tmp_path, cat):
    p = tmp_path / "notes.json"
    p.write_text(json.dumps({"format": "something else", "key": "x"}))
    x = ev.ecalc_cross_check([ev.load_json_file(p)], {"motor": cat.get("RF-MOT-S1404")}, 1, None)
    assert x == {"results": [{"file": {"path": str(p), "sha256": ev.load_json_file(p).sha256}, "key": "x", "joined": False,
                              "reasons": {"format": "not an eCalc result in the rotorforge.ecalc_result/1 format"}}], "joined": []}


def test_a_matching_saved_ecalc_result_joins_and_says_how(tmp_path, default_policy):
    """Synthetic stand-ins named as eCalc's entry: the fixture's 1404 3800KV motor and 3-inch three-blade propeller are relabelled to the
    calculation's iFlight XING2 1404-3800KV and GemFan 3 x 1.8 x 3 (the pitch from the eCalc file); its 4S 850 mAh LiPo pack already is
    the calculation's pack. No number of the real parts is claimed: the test exercises the join."""
    def relabel(c):
        c["RF-MOT-S1404"].update({"brand": "iFlight", "mpn": "XING2 1404-3800KV", "name": "XING2 1404-3800KV (synthetic stand-in)"})
        c["RF-PRP-S3025"].update({"brand": "GemFan", "pitch_in": 1.8, "name": "GemFan 3018 three-blade (synthetic stand-in)"})

    cat = Catalogue.load_dir(_fixture_dir(tmp_path / "cat", relabel))
    req = _req(PROFILES[0])
    build = Engine(cat, default_policy).build(req)
    assert isinstance(build, Build)
    assert [build.selection["roles"][r] for r in ("motor", "propeller", "battery")] == ["RF-MOT-S1404", "RF-PRP-S3025", "RF-BAT-S4S850"]
    b = _bundle(build, cat, default_policy, req, PROFILES[0], ev.load_json_dir(ECALC))
    x = b["cross_checks"]["ecalc"]
    assert x["joined"] == [MATCH]
    hit = next(r for r in x["results"] if r["key"] == MATCH)
    assert hit["how"]["motor"].startswith("iFlight XING2 1404-3800KV and eCalc's iFlight XING2 1404-3800KV reduce to one key: brand iflight, size code 1404")
    assert hit["how"]["propeller"] == "eCalc's type 'GemFan' starts with the brand GemFan; 3 x 1.8 in, 3 blades equal"
    assert hit["how"]["pack"].startswith("eCalc's cell 'LiPo 850mAh - 80/120C' names lipo; its 4S1P at 850 mAh per cell in parallel totals 850 mAh, equal to the "
                                         "build's 1 x Synthetic 4S 850 mAh LiPo (4S, 850 mAh each)")
    calc = hit["calculator"]
    assert calc["source"]["url"] == "https://www.ecalc.ch/xcoptercalc.php" and calc["source"]["licence"] == "private_use" and calc["source"]["read_at"] == "2026-11-07T18:09:26+00:00"
    assert {r["key"]: r["value"] for r in calc["results"]}["outTotHoverI"] == 5.19 and calc["conditions"]["weight_g"] == 280
    assert [r["figure"] for r in hit["build"]][:2] == ["auw_g", "hover_current_a"] and "not residuals" in hit["note"]
    miss = next(r for r in x["results"] if r["key"] == OTHER)
    assert miss["joined"] is False and miss["reasons"]["motor"] == "size code differs: 1404 against X1303"
    assert miss["reasons"]["propeller"].startswith("pitch differs") and miss["reasons"]["pack"].startswith("series cells differ")
    assert b["unexplained"] == []


def test_a_saved_ecalc_result_for_other_parts_does_not_join(six):
    """Every saved PHY-004 calculation (tests/fixtures/ecalc) against the six builds of synthetic parts: none joins, each says why."""
    n = len(list(ECALC.glob("*.json")))
    assert n == 39
    for name, (_r, _b, b) in six.items():
        x = b["cross_checks"]["ecalc"]
        assert x["joined"] == [] and len(x["results"]) == n and all(r["reasons"] for r in x["results"]), name
    _r, _b, b = six["01-3-inch-trainer"]
    hit = next(r for r in b["cross_checks"]["ecalc"]["results"] if r["key"] == MATCH)
    assert hit["joined"] is False and hit["reasons"]["motor"] == "brand differs: Synthetic against eCalc's iFlight XING2 1404-3800KV"
    assert hit["reasons"]["propeller"].startswith("brand differs") and hit["reasons"]["pack"].startswith("eCalc's cell 'LiPo 850mAh - 80/120C' names lipo")
    assert "calculator" not in hit


def test_the_ecalc_matchers_never_guess(cat):
    prop, bat = cat.get("RF-PRP-S3025"), cat.get("RF-BAT-S4S850")
    gem = prop.model_copy(update={"brand": "Gemfan", "pitch_in": 1.8})
    d = {"setup": {"prop_type": "GemFan Hulkie", "prop_diameter_in": 3.0, "prop_pitch_in": 1.8, "prop_blades": 3}}
    ok, why = ev.ecalc_propeller_match(gem, d)
    assert not ok and why.startswith("series words ['hulkie'] of eCalc's type 'GemFan Hulkie' are not whole words of the propeller's name or MPN")
    kde_type = {"setup": {"prop_type": "KDE Direct KDE-CF", "prop_diameter_in": 30.5, "prop_pitch_in": 9.7, "prop_blades": 2}}
    kde = prop.model_copy(update={"brand": "KDE", "name": "KDE CF 30.5 x 9.7 dual-blade (synthetic stand-in)", "diameter_in": 30.5, "pitch_in": 9.7, "blades": 2})
    ok, how = ev.ecalc_propeller_match(kde, kde_type)
    assert ok and "['cf']" in how  # the brand spelled through BRAND_ALIASES; KDE is a brand word, CF is a whole word of the name
    glued = kde.model_copy(update={"name": "KDE-CF305-DP (synthetic stand-in)"})
    ok, why = ev.ecalc_propeller_match(glued, kde_type)
    assert not ok and why.startswith("series words ['cf'] of eCalc's type 'KDE Direct KDE-CF' are not whole words")  # cf305 is one word, not cf
    named_cell = {"inputs": {"battery": {"cell": "Molicel INR21700-P42A - 7C/10C", "cells_s": 4, "cells_p": 1, "cell_capacity_mah": 850}}}
    # the calculator check's own reader names a branded 21700 code Li-ion: no LiPo pack joins it
    assert ev.ecalc_pack_match(bat, 1, named_cell) == (False, "chemistry differs: lipo against eCalc's liion ('Molicel INR21700-P42A - 7C/10C')")
    custom = {"inputs": {"battery": {"cell": "custom NiMH 850mAh", "cells_s": 4, "cells_p": 1, "cell_capacity_mah": 850}}}
    assert ev.ecalc_pack_match(bat, 1, custom) == (False, "eCalc's cell 'custom NiMH 850mAh' names no chemistry the engine models (calculator_check.chemistry_of)")
    lipo_2p = {"inputs": {"battery": {"cell": "LiPo 850mAh - 80/120C", "cells_s": 4, "cells_p": 2, "capacity_mah": 1700}}}
    assert ev.ecalc_pack_match(bat, 1, lipo_2p) == (False, "total capacity differs: the build's 1 x 850 mAh = 850 mAh against eCalc's 2P x 850 mAh = 1700 mAh")
    ok, how = ev.ecalc_pack_match(bat, 2, lipo_2p)  # two packs in parallel; the capacity per cell from eCalc's total over its parallel count
    assert ok and "its 4S2P at 850 mAh per cell in parallel totals 1700 mAh, equal to the build's 2 x Synthetic 4S 850 mAh LiPo (4S, 850 mAh each)" in how


def test_each_rule_of_the_ecalc_pack_and_propeller_match_decides_alone(cat):
    """Everything else equal, each rule refuses the join on its own: a LiHV or Li-ion pack against eCalc's LiPo cell, another
    capacity per pack, another series count, a setup without its parallel count or capacity, a two-blade propeller against eCalc's
    three blades, another pitch. eCalc's parallel count is cells in parallel, so one pack that holds them (a 6S2P Li-ion pack, as one
    record) joins eCalc's 6S2P of its cells (synthetic stand-ins)."""
    bat, prop = cat.get("RF-BAT-S4S850"), cat.get("RF-PRP-S3025")
    lipo = {"inputs": {"battery": {"cell": "LiPo 850mAh - 80/120C", "cells_s": 4, "cells_p": 1, "cell_capacity_mah": 850}}}
    assert ev.ecalc_pack_match(bat, 1, lipo)[0] is True
    assert ev.ecalc_pack_match(bat.model_copy(update={"chemistry": "lihv"}), 1, lipo) == (False, "chemistry differs: lihv against eCalc's lipo ('LiPo 850mAh - 80/120C')")
    assert ev.ecalc_pack_match(bat.model_copy(update={"chemistry": "liion"}), 1, lipo) == (False, "chemistry differs: liion against eCalc's lipo ('LiPo 850mAh - 80/120C')")
    big = bat.model_copy(update={"capacity_mah": 1300.0, "name": "Synthetic 4S 1300 mAh LiPo (synthetic stand-in)"})
    assert ev.ecalc_pack_match(big, 1, lipo) == (False, "total capacity differs: the build's 1 x 1300 mAh = 1300 mAh against eCalc's 1P x 850 mAh = 850 mAh")
    assert ev.ecalc_pack_match(bat.model_copy(update={"cells": 6}), 1, lipo) == (False, "series cells differ: 6S against eCalc's 4S")
    no_p = {"inputs": {"battery": {"cell": "LiPo 850mAh - 80/120C", "cells_s": 4, "cell_capacity_mah": 850}}}
    assert ev.ecalc_pack_match(bat, 1, no_p) == (False, "eCalc's setup states no cells in parallel to total the pack with")
    no_cap = {"inputs": {"battery": {"cell": "LiPo 850mAh - 80/120C", "cells_s": 4, "cells_p": 1}}}
    assert ev.ecalc_pack_match(bat, 1, no_cap) == (False, "eCalc's setup states no capacity to total the pack with")
    # the saved 6S2P Li-ion calculation: one 6S 8000 mAh Li-ion record joins its pack (eCalc's 2P x 4000 mAh cells)
    liion_pack = bat.model_copy(update={"chemistry": "liion", "cells": 6, "capacity_mah": 8000.0, "name": "6S2P 21700 Li-ion pack (synthetic stand-in)"})
    saved = ev.load_json_file(ECALC / f"{LIION}.json").data
    ok, how = ev.ecalc_pack_match(liion_pack, 1, saved)
    assert ok and how.startswith("eCalc's cell 'Molicel INR21700-P42A - 7C/10C' names liion; its 6S2P at 4000 mAh per cell in parallel totals 8000 mAh, equal to the "
                                 "build's 1 x 6S2P 21700 Li-ion pack (synthetic stand-in) (6S, 8000 mAh each)")
    gem = prop.model_copy(update={"brand": "GemFan", "pitch_in": 1.8, "name": "GemFan 3018 three-blade (synthetic stand-in)"})
    three = {"setup": {"prop_type": "GemFan", "prop_diameter_in": 3.0, "prop_pitch_in": 1.8, "prop_blades": 3}}
    assert ev.ecalc_propeller_match(gem, three)[0] is True
    assert ev.ecalc_propeller_match(gem.model_copy(update={"blades": 2}), three) == (False, "blade count differs: 2 against eCalc's 3")
    assert ev.ecalc_propeller_match(gem.model_copy(update={"pitch_in": 2.0}), three) == (False, "pitch differs: 2 in against eCalc's 1.8 in")
    assert ev.ecalc_propeller_match(gem.model_copy(update={"diameter_in": 3.1}), three) == (False, "diameter differs: 3.1 in against eCalc's 3 in")


def test_a_count_that_is_not_a_whole_number_never_joins(cat):
    """A saved blade count of 3.7 or a series count of 4.6 is no count: it is refused with that reason, never truncated into a
    match with a three-blade propeller or a 4S pack; a parallel count of 1.5 likewise. Whole numbers written as 3.0 and 4.0 join."""
    bat, prop = cat.get("RF-BAT-S4S850"), cat.get("RF-PRP-S3025")
    gem = prop.model_copy(update={"brand": "GemFan", "pitch_in": 1.8, "name": "GemFan 3018 three-blade (synthetic stand-in)"})

    def blades(n):
        return {"setup": {"prop_type": "GemFan", "prop_diameter_in": 3.0, "prop_pitch_in": 1.8, "prop_blades": n}}

    assert ev.ecalc_propeller_match(gem, blades(3.7)) == (False, "eCalc's blade count 3.7 is not a whole number")
    assert ev.ecalc_propeller_match(gem, blades(3.0))[0] is True and ev.ecalc_propeller_match(gem, blades(4.0)) == (False, "blade count differs: 3 against eCalc's 4")

    def pack(s, p):
        return {"inputs": {"battery": {"cell": "LiPo 850mAh - 80/120C", "cells_s": s, "cells_p": p, "cell_capacity_mah": 850}}}

    assert ev.ecalc_pack_match(bat, 1, pack(4.6, 1)) == (False, "eCalc's series cell count 4.6 is not a whole number")
    assert ev.ecalc_pack_match(bat, 1, pack(4, 1.5)) == (False, "eCalc's parallel cell count 1.5 is not a whole number")
    assert ev.ecalc_pack_match(bat, 1, pack(4.0, 1.0))[0] is True and ev.ecalc_pack_match(bat, 1, pack(5, 1)) == (False, "series cells differ: 4S against eCalc's 5S")


def test_a_propeller_of_another_line_does_not_join_on_a_letter_inside_a_word(cat):
    """eCalc's series words are compared as whole words: 'p' of T-Motor P-CF is not found inside 'propeller', 'd' of GemFan D not
    inside 'blade' (synthetic stand-ins named like the products; the sizes are equal so only the series words decide)."""
    prop = cat.get("RF-PRP-S3025")
    ns = prop.model_copy(update={"brand": "T-Motor", "name": "T-Motor NS 15x5 CF propeller (synthetic stand-in)", "mpn": "NS1550", "diameter_in": 15.0,
                                 "pitch_in": 5.0, "blades": 2})
    ok, why = ev.ecalc_propeller_match(ns, {"setup": {"prop_type": "T-Motor P-CF", "prop_diameter_in": 15, "prop_pitch_in": 5, "prop_blades": 2}})
    assert not ok and why.startswith("series words ['p'] of eCalc's type 'T-Motor P-CF' are not whole words of the propeller's name or MPN")
    hurricane = prop.model_copy(update={"brand": "GemFan", "name": "GemFan Hurricane 3018 three-blade (synthetic stand-in)", "mpn": "HURRICANE3018", "pitch_in": 1.8})
    ok, why = ev.ecalc_propeller_match(hurricane, {"setup": {"prop_type": "GemFan D", "prop_diameter_in": 3, "prop_pitch_in": 1.8, "prop_blades": 3}})
    assert not ok and why.startswith("series words ['d'] of eCalc's type 'GemFan D' are not whole words")
    ok, how = ev.ecalc_propeller_match(hurricane, {"setup": {"prop_type": "GemFan Hurricane", "prop_diameter_in": 3, "prop_pitch_in": 1.8, "prop_blades": 3}})
    assert ok and "['hurricane']" in how
    assert ev.name_words("T-Motor NS 15x5 CF propeller") == ["t", "motor", "ns", "15x5", "cf", "propeller"]


def test_the_ecalc_motor_match_checks_kv_stator_mark_and_series(cat):
    """Brand and size code equal, then each later rule of calc_match decides alone: a KV more than 1 RPM/V apart, a stator mark that
    differs in the same place, a series word the other side lacks. Synthetic stand-ins named like eCalc entries."""
    base = cat.get("RF-MOT-S1404")

    def ecalc(mpn: str, kv: float) -> dict:
        return {"setup": {"motor_brand": "iFlight", "motor_mpn": mpn, "motor_kv": kv}}

    xing2 = base.model_copy(update={"brand": "iFlight", "mpn": "XING2 1404-3800KV", "name": "XING2 1404-3800KV (synthetic stand-in)", "kv": 3800.0})
    assert ev.ecalc_motor_match(xing2, ecalc("XING2 1404-3800KV", 3800))[0] is True
    assert ev.ecalc_motor_match(xing2, ecalc("XING2 1404-3801KV", 3801))[0] is True  # within 1 RPM/V: the same winding
    assert ev.ecalc_motor_match(xing2, ecalc("XING2 1404-4600KV", 4600)) == (False, "KV differs: 1404 at 3800 KV against 1404 at 4600 KV")
    marked = xing2.model_copy(update={"mpn": "X1404-3800KV", "name": "X1404-3800KV (synthetic stand-in)"})
    assert ev.ecalc_motor_match(marked, ecalc("V1404-3800KV", 3800)) == (False, "stator mark differs: X1404 against V1404")
    assert ev.ecalc_motor_match(marked, ecalc("1404-3800KV", 3800))[0] is True  # a mark one side leaves out is no contradiction
    assert ev.ecalc_motor_match(xing2, ecalc("XING-E 1404-3800KV", 3800)) == (False, "series differs: ['xing2'] against ['e', 'xing']")


def test_the_saved_simulator_report_joins_the_build_it_flew(cat, default_policy):
    """The report joins the build it flew (the saved Build), and the evidence mirror of the harness's frame-model derivation equals
    the harness's own on that build and on the engine's build of profile 04 today. Today's build is another aircraft: the ESC check
    reads the full-throttle current at full charge on the build's own propeller (PHY-012), the SX6 powertrain the report flew draws
    more than its integrated 60 A ESC carries with the policy headroom, and the search takes the 28 in S8012-100 with separate 60 A
    HV ESCs on two 12S 10000 mAh packs in parallel (the range past the 10 km spool earns nothing, ENG-149, so the 22000 mAh pack the
    report flew no longer leads), where the report flew the 23 in SX6; its frame model differs and the report does not join it: the
    bundle names the keys."""
    build = Build.model_validate(json.loads(SITL_BUILD.read_text()))
    req = _req(PROFILES[3])
    fresh = Engine(cat, default_policy).build(req)
    assert isinstance(fresh, Build) and build.selection["roles"]["battery"] == "RF-BAT-S12S22000" and build.selection.get("packs_parallel", 1) == 1
    assert (fresh.selection["roles"]["battery"], fresh.selection["packs_parallel"]) == ("RF-BAT-S12S10000", 2)
    assert build.selection["roles"]["powertrain"] == "RF-PWT-SX6" and "powertrain" not in fresh.selection["roles"]
    assert (fresh.selection["roles"]["motor"], fresh.selection["roles"]["esc"], fresh.selection["roles"]["propeller"]) == ("RF-MOT-S8012-100", "RF-ESC-S60HV", "RF-PRP-S2892")
    cand, _rebuilt, _eff = ev.reevaluate_selection(cat, default_policy, req, build.selection, build.run.seed)
    esc = next(p for p in cand.proofs if p.interface == "Motor current to ESC")
    assert esc.state == ProofState.FAIL and cand.asm.motor_max_current_a * (1.0 + default_policy.esc_headroom) > 60.0  # the flown selection, evaluated today
    for flown in (build, fresh):
        fj = frame_json_from_build(flown, ardupilot_params(flown, req))
        assert ev.sitl_frame_values(flown) == {k: fj.values[k] for k in ev.SITL_FRAME}  # the evidence mirror equals the harness's own derivation
    b = _bundle(build, cat, default_policy, req, PROFILES[3], sitl=ev.load_json_file(SITL_REPORT))
    sim = b["cross_checks"]["simulator"]
    assert sim["joined"] is True and all(r["equal"] for r in sim["frame_model"]) and len(sim["frame_model"]) == 8
    assert sim["results"]["ok"] is True and sim["results"]["failsafe_mode"] == "LAND" and sim["results"]["hover_within_band"] is True
    assert sim["results"]["source"]["firmware_version"] == "4.7.1"
    current = next(c for c in sim["comparisons"] if c["what"].startswith("hover current"))
    assert current["simulator"]["value"] == pytest.approx(44.3707, abs=1e-4) and current["build"]["value"] == build.performance.hover_current_a
    assert current["difference"]["value"] == pytest.approx((44.37067226890756 - build.performance.hover_current_a) / build.performance.hover_current_a)
    assert b["unexplained"] == []
    # the saved build's own figures are not what the engine gives today: the bundle lists them, never passes them
    assert any(u["name"] == "hover_power_w" for u in b["not_reproduced"])
    moved = {k for k, v in ev.sitl_frame_values(fresh).items() if v != ev.sitl_frame_values(build)[k]}
    assert moved == {"mass", "diagonal_size", "disc_area", "refCurrent", "hoverThrOut"}
    today = ev.simulator_cross_check(fresh, ev.load_json_file(SITL_REPORT))
    assert today["joined"] is False and today["reason"] == ("the report's layout and frame model are not this build's: mass, diagonal_size, disc_area, refCurrent, "
                                                            "hoverThrOut differ")


def test_the_simulator_report_joins_only_the_aircraft_it_flew(six, tmp_path):
    """None of the six builds of today is the aircraft the report flew: the two fibre hexas fly a separate 28 in motor and ESC where it
    flew the 23 in SX6 powertrain (PHY-012) and differ in mass, size, disc
    area, hover current and hover throttle, the autonomous quad in every key and the layout. The layout decides alone, and one
    frame-model key decides alone."""
    joined = {name: b["cross_checks"]["simulator"]["joined"] for name, (_r, _b, b) in six.items()}
    assert joined == dict.fromkeys(joined, False) and len(joined) == 6
    for name in ("04-fibre-human-pilot-3-kg-10-km", "05-fibre-ai-ground-station-3-kg-10-km"):
        assert six[name][2]["cross_checks"]["simulator"]["reason"] == ("the report's layout and frame model are not this build's: mass, diagonal_size, disc_area, "
                                                                       "refCurrent, hoverThrOut differ")
    other = six["06-autonomous-no-payload-1-km-15-min"][2]["cross_checks"]["simulator"]
    assert other["reason"].startswith("the report's layout and frame model are not this build's: mass, diagonal_size, num_motors, disc_area")
    assert other["reason"].endswith(", layout differ")
    # the layout decides alone: the report of the build it flew, its layout written as another, keeps every frame-model key equal and does not join
    build = Build.model_validate(json.loads(SITL_BUILD.read_text()))
    report = json.loads(SITL_REPORT.read_text())
    assert report["build_layout"] == build.layout
    p = tmp_path / "report_other_layout.json"
    p.write_text(json.dumps({**report, "build_layout": "quad"}))
    sim = ev.simulator_cross_check(build, ev.load_json_file(p, strict=False))
    assert all(r["equal"] for r in sim["frame_model"]) and sim["layout"] == {"report": "quad", "build": build.layout, "equal": False}
    assert sim["joined"] is False and sim["reason"] == "the report's layout and frame model are not this build's: layout differs" and "results" not in sim
    # one frame-model key alone decides the same way
    p.write_text(json.dumps({**report, "frame_json": {**report["frame_json"], "mass": report["frame_json"]["mass"] + 0.001}}))
    sim = ev.simulator_cross_check(build, ev.load_json_file(p, strict=False))
    assert sim["layout"]["equal"] is True and sim["joined"] is False and sim["reason"] == "the report's layout and frame model are not this build's: mass differs"


# ------------------------------------------------------------------------------------------------------------- refusals
def test_a_refusals_bundle_carries_its_numbers(cat, default_policy):
    req = RequirementSet.model_validate(REFUSED)
    r = Engine(cat, default_policy).build(req)
    assert isinstance(r, Refusal) and r.nearest_feasible is not None
    b = _bundle(r, cat, default_policy, req)
    assert b["kind"] == "refusal" and b["build"] is None
    ref = b["refusal"]
    assert (ref["constraint"], ref["asked"], ref["possible"], ref["reason"]) == (r.constraint, r.asked, r.possible, r.reason)
    assert ref["what_to_relax"] == r.what_to_relax and ref["passes_under_profile"] == r.passes_under_profile
    assert ref["nearest"]["auw_g"] == r.nearest_feasible.auw_g and ref["nearest"]["range_km"] == r.nearest_feasible.range_km and ref["nearest"]["computation"]
    near = ref["nearest_build"]
    assert near["feasible"] is False and near["failing"]
    failing = [c for c in near["requirement_checks"] if not c["ok"]]
    assert failing and all(c["margin"]["value"] < 0 for c in failing) and {c["check"] for c in failing} <= set(near["failing"])
    roles = {p["role"]: p["component_id"] for p in near["parts"]}
    sel = r.nearest_feasible.selection
    assert all(roles[role] == cid for role, cid in sel["roles"].items() if role in roles)
    assert all(roles[role] == cid for role, cid in sel["avionics"].items())
    assert b["cross_checks"]["applies_to"] == "the refusal's nearest build" and b["derived_margins"]
    assert b["unexplained"] == [] and b["summary"].startswith(f"Refused on {r.constraint}: asked {r.asked}; possible {r.possible}")
    again = near["recomputed"]  # the nearest build evaluated again reproduces every figure of the refusal's own summary
    # every BuildSummary field but the search's own (ranking terms, why not chosen, the selection) is compared
    assert set(ev.SUMMARY_FIGURES) == set(BuildSummary.model_fields) - {"score_terms", "why_not_chosen", "selection"} and len(ev.SUMMARY_FIGURES) == 13
    assert again["equal"] is True and [x["field"] for x in again["figures"]] == list(ev.SUMMARY_FIGURES)
    assert {x["field"]: x["value"] for x in again["figures"]} == {k: getattr(r.nearest_feasible, k) for k in ev.SUMMARY_FIGURES}
    perf = {f["figure"]: f["value"] for f in near["performance"]}
    assert (perf["range_km"], perf["auw_g"], perf["hover_min"]) == (r.nearest_feasible.range_km, r.nearest_feasible.auw_g, r.nearest_feasible.hover_min)
    assert b["run"]["recomputed_equal"] is True and b["margins"]["values"] and all(v["recomputed_equal"] for v in b["margins"]["values"])
    # Engine.build stores, on a refusal, the derived margins of its nearest build at that build's own cruise speed (ENG-147), so every
    # stored value is the nearest's own and nothing is listed as not reproduced
    cand, _rebuilt, eff = ev.reevaluate_selection(cat, default_policy, req, r.nearest_feasible.selection, r.run.seed)
    own = margins_mod.derive(req, eff, cruise_speed_kmh=cand.cruise_speed_ms * 3.6).as_dict()
    assert r.margins.derived == own and b["not_reproduced"] == []
    assert all(row["computation"] == ev.STORED_DERIVED_REFUSAL and row["recomputed_equal"] for row in b["margins"]["derived"])
    md = ev.to_markdown(b)
    assert f"Possible: {r.possible}." in md and "### Nearest build" in md and "The refusal's summary of this build equals the selection evaluated again." in md


def test_a_refusal_whose_summary_the_nearest_selection_does_not_give_is_flagged(cat, default_policy):
    """The refusal's stated all-up mass and range for its nearest build are edited: the re-evaluated nearest build no longer gives
    them, so each figure is marked, listed under not_reproduced with both values, and counted in the summary."""
    req = RequirementSet.model_validate(REFUSED)
    r = Engine(cat, default_policy).build(req)
    assert isinstance(r, Refusal) and r.nearest_feasible is not None
    near = r.nearest_feasible
    edited = r.model_copy(update={"nearest_feasible": near.model_copy(update={"range_km": near.range_km + 2.0, "auw_g": near.auw_g + 10.0})})
    b = _bundle(edited, cat, default_policy, req)
    again = b["refusal"]["nearest_build"]["recomputed"]
    row = next(x for x in again["figures"] if x["field"] == "range_km")
    assert again["equal"] is False and row["recomputed_equal"] is False and row["recomputed_value"] == near.range_km
    assert [x["field"] for x in again["figures"] if not x["recomputed_equal"]] == ["auw_g", "range_km"]
    rows = [(u["name"], u["value"], u["compared_with"]) for u in b["not_reproduced"] if u["path"].startswith("$.refusal")]
    assert rows == [("auw_g", near.auw_g + 10.0, near.auw_g), ("range_km", near.range_km + 2.0, near.range_km)]
    assert b["refusal"]["nearest"]["range_km"] == near.range_km + 2.0 and f"{len(b['not_reproduced'])} value(s) not reproduced" in b["summary"]
    assert "differs from the selection evaluated again: auw_g" in ev.to_markdown(b)


def test_a_refusal_on_inputs_carries_the_missing_fields(cat, default_policy):
    req = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10)
    r = Engine(cat, default_policy).build(req)
    assert isinstance(r, Refusal) and r.constraint == "inputs"
    b = _bundle(r, cat, default_policy, req)
    assert b["refusal"]["missing_fields"] == ["fibre_length_km"] and b["refusal"].get("nearest_build") is None
    assert b["cross_checks"]["applies_to"] == "nothing: the refusal carries no nearest build" and b["unexplained"] == []


# ------------------------------------------------------------------------------------------------------------- requirement, run, CLI
def test_the_requirement_names_where_each_field_came_from(six):
    _r, _b, b = six["04-fibre-human-pilot-3-kg-10-km"]
    rows = {r["field"]: r for r in b["requirement"]}
    assert set(rows) == set(RequirementSet.model_fields)
    assert rows["payload_kg"]["source"]["path"].endswith("04-fibre-human-pilot-3-kg-10-km.json") and rows["payload_kg"]["unit"] == "kg"
    assert rows["one_way"]["computation"].startswith("Derived by RequirementSet") and rows["reserve_pct"]["computation"].startswith("RequirementSet default")
    run = b["run"]
    assert run["run_id"] == six["04-fibre-human-pilot-3-kg-10-km"][1].run.run_id and run["computation"].startswith("Engine.run_meta")
    assert b["inputs"]["policy"]["sha256"] == ev.load_json_file(POLICY_FILE).sha256 and b["inputs"]["catalogue"]["publishers"] == ["SYNTHETIC TEST FIXTURE"]


def test_a_requirement_passed_in_memory_names_no_document(cat, default_policy):
    """Without a profile file the stated requirement fields say they were stated by the caller (a computation, not a source with a
    made-up path), so the walker never counts them as backed by a document."""
    req = RequirementSet.model_validate(json.loads(PROFILES[0].read_text())["requirement"])
    build = Engine(cat, default_policy).build(req)
    b = _bundle(build, cat, default_policy, req)
    rows = {r["field"]: r for r in b["requirement"]}
    assert all("source" not in r for r in b["requirement"])
    assert [f for f, r in rows.items() if r.get("computation") == ev.STATED_BY_CALLER] == ["control_system", "wind", "prop_size_in"]
    assert rows["prop_size_in"]["value"] == 3 and b["inputs"]["profile"] == {"kind": "requirement stated by the caller in memory", "path": None, "sha256": None, "name": None}
    assert "(in memory)" not in json.dumps(b) and b["unexplained"] == []
    with_file = _bundle(build, cat, default_policy, req, PROFILES[0])
    assert {r["field"]: r for r in with_file["requirement"]}["prop_size_in"]["source"]["sha256"] == ev.load_json_file(PROFILES[0]).sha256


def test_malformed_saved_inputs_are_listed_never_fatal(tmp_path, six, cat, default_policy, capsys):
    """Validation reports with a null lower bound (no bound), bounds written as labels, a null lower pitch-ratio bound, a class
    without measured diameters, bytes that are not JSON; an eCalc file whose sections are of the wrong type; a simulator file that
    is not a report. None raises: each is used where it holds or listed with the reason, and the CLI writes the bundle."""
    reports = tmp_path / "reports"
    reports.mkdir()
    docs = {"validation_a_null_lower.json": {"method": {"classes": [["under 4 in", None, 4.0], ["4 in and up", 4.0, None]],
                                                        "pitch_ratio_bands": [["low", None, 0.8], ["high", 0.8, None]]},
                                             "classes": {"under 4 in": {"files": 1, "diameter_in": [2.0, 3.9]}}},
            "validation_b_labels.json": {"method": {"classes": [["3-4 in", "3", "4"]]}, "classes": {"3-4 in": {}}},
            "validation_c_no_diameters.json": {"method": {"classes": [["all", 0.0, None]], "pitch_ratio_bands": "0.5 to 1"}, "classes": {"all": {"files": 2}}},
            "validation_d_class_not_object.json": {"method": {"classes": [["all", 0.0, None]]}, "classes": {"all": 7}},
            "validation_e_findings_number.json": {"catalogue_hash": cat.hash(), "findings": 5, "conflicts": "none"}}
    for name, doc in docs.items():
        (reports / name).write_text(json.dumps(doc))
    (reports / "validation_f_not_json.json").write_bytes(b"{not json")
    out = {v["report"]["path"].rsplit("/", 1)[-1]: v for v in ev.validation_cross_check(ev.load_json_dir(reports, "validation_*.json"), 3.0, 2.5, "table", Policy(), cat.hash(), [])}
    a = out["validation_a_null_lower.json"]
    assert a["applies"] is True and a["class"] == "under 4 in" and a["bounds_in"] == [None, 4.0] and a["pitch_ratio"]["band"] == "high"
    assert a["build"]["inside_measured_diameters"] is True
    assert out["validation_b_labels.json"]["kind"] == "not recognised" and out["validation_b_labels.json"]["reason"].startswith("the report's method.classes is malformed: row 0 is")
    c = out["validation_c_no_diameters.json"]
    assert c["applies"] is True and c["build"]["inside_measured_diameters"] is None and c["pitch_ratio"]["band"] is None
    assert c["pitch_ratio"]["note"].startswith("the report's method.pitch_ratio_bands is malformed")
    assert out["validation_d_class_not_object.json"]["applies"] is False and "states no summary object" in out["validation_d_class_not_object.json"]["reason"]
    assert out["validation_e_findings_number.json"]["applies"] is True and out["validation_e_findings_number.json"]["findings"] == []
    assert out["validation_f_not_json.json"]["kind"] == "not recognised" and out["validation_f_not_json.json"]["reason"].startswith("not valid UTF-8 JSON")
    assert ev.unexplained_numbers({"validation": list(out.values())}) == []
    ecalc = tmp_path / "ecalc"
    ecalc.mkdir()
    (ecalc / "wrong_types.json").write_text(json.dumps({"format": ev.ECALC_FORMAT, "key": "x", "setup": ["not", "an", "object"], "inputs": 3, "results": []}))
    (ecalc / "broken.json").write_bytes(b"\xff\xfe")
    _req_, build, _b = six["01-3-inch-trainer"]
    parts = {p.role: cat.components[p.component_id] for p in build.parts if p.component_id in cat.components}
    x = ev.ecalc_cross_check(ev.load_json_dir(ecalc), parts, 1, build)
    reasons = {r["file"]["path"].rsplit("/", 1)[-1]: r for r in x["results"]}
    assert x["joined"] == [] and reasons["wrong_types.json"]["reasons"]["motor"].startswith("brand differs")
    assert reasons["broken.json"]["reasons"]["format"].startswith(f"not an eCalc result in the {ev.ECALC_FORMAT} format (not valid UTF-8 JSON")
    sitl = tmp_path / "sitl.json"
    sitl.write_text(json.dumps(["not", "a", "report"]))
    sim = ev.simulator_cross_check(build, ev.load_json_file(sitl, strict=False))
    assert sim["joined"] is False and sim["reason"] == "the file is not a simulator report: it carries no frame_json object"
    cat_dir = _fixture_dir(tmp_path / "cat")
    out_dir = tmp_path / "out"
    assert ev.main(["--profile", str(PROFILES[0]), "--catalogue", str(cat_dir), "--policy", str(POLICY_FILE), "--reports", str(reports), "--ecalc", str(ecalc),
                    "--sitl", str(sitl), "--out", str(out_dir)]) == 0
    written = json.loads((out_dir / f"{PROFILES[0].stem}.json").read_text())
    assert len(written["cross_checks"]["validation"]) == 6 and written["unexplained"] == [] and written["not_reproduced"] == []
    capsys.readouterr()


SIZE_CLASS = {"01-3-inch-trainer": "3-4 in", "02-5-inch-trainer-cheapest": "5-6 in", "03-7-inch-long-range-10-km": "7-9 in",
              "04-fibre-human-pilot-3-kg-10-km": "21 in and up", "05-fibre-ai-ground-station-3-kg-10-km": "21 in and up",
              "06-autonomous-no-payload-1-km-15-min": "5-6 in"}  # the PHY-004 class each reference build's propeller (3, 5.1, 7, 28, 28, 5.1 in) falls in
DIAMETER_CLASS = {"01-3-inch-trainer": "under 4 in", "02-5-inch-trainer-cheapest": "4 to 6 in", "03-7-inch-long-range-10-km": "6 to 8 in",
                  "04-fibre-human-pilot-3-kg-10-km": "10 in and over", "05-fibre-ai-ground-station-3-kg-10-km": "10 in and over",
                  "06-autonomous-no-payload-1-km-15-min": "4 to 6 in"}  # the UIUC sweep's and the propulsion report's class


@pytest.mark.parametrize("profile", PROFILES, ids=[p.stem for p in PROFILES])
def test_the_cli_writes_json_and_markdown_for_each_reference_profile(profile, tmp_path_factory, reports_dir, capsys):
    cat_dir = tmp_path_factory.getbasetemp() / "evidence_fixture_catalogue"
    if not cat_dir.exists():
        _fixture_dir(cat_dir)
    out = tmp_path_factory.mktemp("evidence_out")
    argv = ["--profile", str(profile), "--catalogue", str(cat_dir), "--policy", str(POLICY_FILE), "--reports", str(reports_dir), "--ecalc", str(ECALC),
            "--sitl", str(SITL_REPORT), "--out", str(out)]
    assert ev.main(argv) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("Build: ") and "every number names its source" in printed
    b = json.loads((out / f"{profile.stem}.json").read_text())
    assert b["format"] == ev.BUNDLE_FORMAT and b["kind"] == "build" and b["unexplained"] == [] and b["not_reproduced"] == []
    assert b["reproduce"]["command"] == shlex.join(["python", "-m", "rotorforge_engine.outputs.evidence", *argv[:6], "--ecalc", str(ECALC), "--reports", str(reports_dir),
                                                    "--sitl", str(SITL_REPORT), "--out", str(out)])
    by_file = {v["report"]["path"].rsplit("/", 1)[-1]: v for v in b["cross_checks"]["validation"]}
    phy = by_file[ECALC_REPORT.name]
    assert phy["kind"] == "engine residuals by propeller size class" and phy["applies"] is True and phy["class"] == SIZE_CLASS[profile.stem]
    assert by_file[UIUC.name]["class"] == by_file[PROPULSION]["class"] == DIAMETER_CLASS[profile.stem]
    assert by_file[UIUC.name]["policy_figure_of_merit_matches"] is phy["policy_figure_of_merit_matches"] is True
    assert b["absent_as_zero"] == [] and len(b["cross_checks"]["ecalc"]["results"]) == 39
    md = (out / f"{profile.stem}.md").read_text()
    for heading in ("# Evidence: ", "## Requirement", "## Build", "## Parts", "## Performance", "## Requirement checks", "## Compatibility proofs",
                    "## Policy values used", "## Derived margins", "## Cross-checks", "## Run and reproduction", "## Absent figures counted as zero",
                    "## Unexplained numbers"):
        assert heading in md, heading
    assert f"{ECALC_REPORT.name}: engine residuals by propeller size class, class {SIZE_CLASS[profile.stem]} (the calculator check's own bin for '{SIZE_CLASS[profile.stem]}'" in md
    em_dash = chr(0x2014)
    assert em_dash not in md and em_dash not in json.dumps(b, ensure_ascii=False)  # no em dash anywhere


def test_the_cli_exits_1_when_a_value_is_not_reproduced(tmp_path, monkeypatch, capsys):
    """The engine's result carries a hover endurance the selection evaluated again does not give (Engine.build patched to add a
    minute): every number is still explained, the value is listed as not reproduced, and the CLI writes the bundle and exits 1."""
    real = Engine.build

    def drifted(self, req, *args, **kwargs):
        result = real(self, req, *args, **kwargs)
        return result.model_copy(update={"performance": result.performance.model_copy(update={"hover_min": result.performance.hover_min + 1.0})})

    monkeypatch.setattr(Engine, "build", drifted)
    out = tmp_path / "out"
    assert ev.main(["--profile", str(PROFILES[0]), "--catalogue", str(_fixture_dir(tmp_path / "cat")), "--policy", str(POLICY_FILE), "--out", str(out)]) == 1
    b = json.loads((out / f"{PROFILES[0].stem}.json").read_text())
    assert b["unexplained"] == [] and [u["name"] for u in b["not_reproduced"]] == ["hover_min"]
    assert "1 value(s) not reproduced" in capsys.readouterr().out and (out / f"{PROFILES[0].stem}.md").exists()


def test_the_recorded_command_reproduces_the_bundle_byte_for_byte(tmp_path, reports_dir, capsys):
    cat_dir = _fixture_dir(tmp_path / "cat")
    out = tmp_path / "out"
    assert ev.main(["--profile", str(PROFILES[3]), "--catalogue", str(cat_dir), "--policy", str(POLICY_FILE), "--reports", str(reports_dir),
                    "--sitl", str(SITL_REPORT), "--out", str(out)]) == 0
    first_json, first_md = (out / f"{PROFILES[3].stem}.json").read_bytes(), (out / f"{PROFILES[3].stem}.md").read_bytes()
    command = json.loads(first_json)["reproduce"]["command"]
    args = shlex.split(command)
    assert args[:3] == ["python", "-m", "rotorforge_engine.outputs.evidence"]
    assert ev.main(args[3:]) == 0
    assert (out / f"{PROFILES[3].stem}.json").read_bytes() == first_json and (out / f"{PROFILES[3].stem}.md").read_bytes() == first_md
    capsys.readouterr()
