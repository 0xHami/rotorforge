"""ENG-032 parallel packs, ENG-063 powertrain without prop, ENG-104 diverse alternatives, ENG-105 pin tolerance,
ENG-106 pins in refusals, ENG-107 search knobs, ENG-111 correlated inputs, ENG-035/112 margins to limits,
ENG-121 run ids, ENG-122 why-not, ENG-123 reevaluate, ENG-133 packs over the design life, DAT-021 catalogue hash."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue  # noqa: E402

from rotorforge_engine import Policy, RequirementSet  # noqa: E402
from rotorforge_engine.confidence import evaluate as confidence  # noqa: E402
from rotorforge_engine.optimise import enumerate_candidates, rank  # noqa: E402
from rotorforge_engine.optimise.search import pin_tolerance_in  # noqa: E402
from rotorforge_engine.outputs import bom  # noqa: E402
from rotorforge_engine.schema import Build, Objective, Refusal  # noqa: E402

FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
NOM = {"twr_derated": 2.2, "hover_min": 21.0, "cruise_min": 25.0, "range_km": 12.0, "climb_ms": 8.0,
       "hover_current_fraction": 0.3, "policy_mass_share": 0.1, "parasite_share": 0.3, "avionics_power_share": 0.05, "hover_duty": 0.5}
REQ = {"min_twr": 2.1, "endurance_min": 20.0, "range_km": 10.0, "min_climb_ms": 3.0, "hover_current_fraction_max": 0.6, "auw_g": 5000, "max_duty": 0.8}


def test_parallel_packs_appear_when_only_energy_fails(cat, policy):
    req = RequirementSet(control_system="radio_fpv", prop_size_in=7, wind="calm", endurance_min=30)
    cands, _ = enumerate_candidates(cat, policy, req)
    twos = [c for c in cands if c.sel.packs_parallel == 2]
    assert twos, "no 2P candidate was tried"
    assert all(any("2P" in w for w in c.warnings) for c in twos)
    assert all(c.asm.aircraft.pack.capacity_mah == 2 * c.sel.battery.capacity_mah for c in twos)


def test_powertrain_sold_without_a_prop_gets_a_catalogue_prop(cat, policy):
    req = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=5, fibre_length_km=5, wind="calm", prop_size_in=28)
    cands, _ = enumerate_candidates(cat, policy, req)
    x7 = [c for c in cands if c.sel.powertrain is not None and c.sel.powertrain.id == "RF-PWT-SX7"]
    assert x7 and all(c.sel.prop.id == "RF-PRP-SX7P" for c in x7)  # the clamp-mount prop in its range, not the M6 one
    assert all(any("propeller" in m.item for m in c.asm.mass_table) for c in x7)


def test_alternatives_are_diverse_and_explained(engine):
    b = engine.build(RequirementSet(**FIBRE))
    assert isinstance(b, Build) and b.alternatives and b.score_terms
    assert all(a.why_not_chosen and a.score_terms and a.selection for a in b.alternatives)
    cands, _ = enumerate_candidates(engine.cat, engine.policy, RequirementSet(**FIBRE))
    feas = rank(cands, engine.policy, Objective.BEST_RELIABLE, "cargo", None, 10)
    if any(c.sel.layout != b.layout for c in feas):
        assert {a.layout for a in b.alternatives} | {b.layout} == {"quad", "hexa"}
    cheapest = min(feas, key=lambda c: c.cost_aircraft).cost_aircraft
    assert any(abs(a.cost_aircraft_usd - cheapest) < 1e-6 for a in b.alternatives) or abs(b.cost_aircraft_usd - cheapest) < 1e-6


def test_prop_pin_tolerance_depends_on_the_class(engine, cat, policy):
    assert pin_tolerance_in(17, policy) == policy.prop_pin_tolerance_large_in
    assert pin_tolerance_in(5, policy) == policy.prop_pin_tolerance_small_in
    req = RequirementSet(control_system="fibre_human", payload_kg=1, range_km=5, fibre_length_km=5, wind="calm", prop_size_in=17)
    cands, _ = enumerate_candidates(cat, policy, req)
    assert {c.sel.prop.diameter_in for c in cands} >= {17.0, 18.0}  # a 17 in pin admits the 18 in prop
    b = engine.build(req)
    assert isinstance(b, Build) and 16 <= b.performance.prop_in <= 18
    small = enumerate_candidates(cat, policy, RequirementSet(control_system="radio_fpv", prop_size_in=5.0, wind="calm"))[0]
    assert {c.sel.prop.diameter_in for c in small} == {5.1}  # within 0.3 in


def test_refusal_names_the_pins(engine):
    r = engine.build(RequirementSet(**FIBRE, cells=4))
    assert isinstance(r, Refusal)
    assert any(x.startswith("cells (pinned to 4S)") for x in r.what_to_relax)


def test_alternatives_and_candidate_budget_are_parameters(engine, cat, policy):
    b = engine.build(RequirementSet(**FIBRE), alternatives=1)
    assert isinstance(b, Build) and len(b.alternatives) <= 2  # one asked; the diversity rule may add the other layout or the cheapest
    cands, skipped = enumerate_candidates(cat, policy, RequirementSet(**FIBRE), max_candidates=3)
    assert 3 <= len(cands) <= 4 and any("candidate budget" in s for s in skipped)


def test_thrust_power_correlation_changes_confidence_monotonically():
    unc = {"thrust": 0.1, "power": 0.1, "capacity": 0.05}
    scores = [confidence(NOM, unc, REQ, Policy(thrust_power_correlation=c)).score for c in (0.9, 0.0, -0.9)]
    assert scores[0] <= scores[1] <= scores[2]  # anti-correlated errors make the thrust and endurance failures overlap
    assert confidence(NOM, unc, REQ, Policy()).thrust_power_correlation == -0.5


def test_margins_to_limits_are_reported(engine):
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert isinstance(b, Build)
    assert all("margin" in c for c in b.requirement_checks)
    assert all(c["margin"] >= -1e-9 for c in b.requirement_checks if c["ok"])
    sm = b.confidence.sigma_margin_by_check
    assert {"thrust_to_weight", "climb", "motor_thermal"} <= set(sm) and all(isinstance(v, float) for v in sm.values())


def test_run_id_is_deterministic_and_on_every_result(engine):
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    a, b = engine.build(req), engine.build(req)
    assert isinstance(a, Build) and a.run and a.run.run_id == b.run.run_id and a.run.seed == b.run.seed
    assert a.confidence.score == b.confidence.score
    assert a.run.policy_hash == engine.policy.hash() and a.run.catalogue_hash == engine.cat.hash() and a.run.engine_version
    c = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="moderate"))
    assert c.run.run_id != a.run.run_id
    r = engine.build(RequirementSet(control_system="radio_fpv", payload_kg=5, prop_size_in=3))
    assert isinstance(r, Refusal) and r.run and r.run.run_id
    env = engine.feasibility(RequirementSet(control_system="radio_fpv"))
    assert env.run and env.run.catalogue_hash == a.run.catalogue_hash


def test_catalogue_hash_changes_when_a_part_changes():
    cat = synthetic_catalogue()
    h = cat.hash()
    assert h == cat.hash()
    m = cat.get("RF-MOT-S2306")
    cat.add_component(m.model_copy(update={"id": "RF-MOT-S2306-B", "mass_g": 35.0}))
    assert cat.hash() != h


def test_reevaluate_swaps_a_part_without_a_search(engine):
    req = RequirementSet(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=5)
    b = engine.build(req)
    assert isinstance(b, Build) and b.selection and b.requirement
    bat = next(p for p in b.parts if p.role == "battery").component_id
    other = "RF-BAT-S6S10000" if bat != "RF-BAT-S6S10000" else "RF-BAT-S6S8000LI"
    again = engine.reevaluate(b, {"battery": other})
    assert isinstance(again, Build)
    assert next(p for p in again.parts if p.role == "battery").component_id == other
    assert again.performance.hover_min != b.performance.hover_min
    assert any("re-evaluated" in w for w in again.warnings) and again.run.run_id != b.run.run_id
    bad = engine.reevaluate(b, {"battery": "RF-BAT-S4S850"})  # a tiny 4S pack cannot fly 5 km on a 7-inch
    assert isinstance(bad, Refusal) and "swap" in " ".join(bad.what_to_relax)


def test_packs_over_the_design_life_in_performance_and_bom(engine):
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", design_life_flights=500))
    assert isinstance(b, Build)
    assert b.performance.pack_cycle_life == 300 and b.performance.packs_over_life == 2  # 500 flights / 300 cycles
    lines, totals = bom(b, quantity=1)
    bat = next(l for l in lines if l.role == "battery")
    assert totals["packs_over_life"] == 2 and bat.total_units >= 2 and "cycle life" in bat.note
    reusable = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert reusable.performance.packs_over_life is None
