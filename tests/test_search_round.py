"""ENG-032 parallel packs, ENG-063 powertrain without prop, ENG-104 diverse alternatives, ENG-105 pin tolerance,
ENG-106 pins in refusals, ENG-107 search knobs, ENG-111 correlated inputs, ENG-035/112 margins to limits,
ENG-121 run ids, ENG-122 why-not, ENG-123 reevaluate, ENG-133 packs over the design life, ENG-145 near ties, DAT-021 catalogue hash."""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.confidence import evaluate as confidence
from rotorforge_engine.optimise import enumerate_candidates, rank
from rotorforge_engine.optimise.search import CHEAP_CONFIDENCE_WEIGHT, SCORE_WEIGHTS, near_tie, pin_tolerance_in, score_band, tie_checks, tie_key
from rotorforge_engine.outputs import bom
from rotorforge_engine.schema import Build, Objective, Refusal

FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
FIBRE_TIE = dict(control_system="fibre_human", payload_kg=4, range_km=12, fibre_length_km=12, wind="calm")  # a near tie the ranking decides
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


P1_BUDGET = dict(control_system="autonomous_onboard", wind="strong", temperature_c=20, altitude_m=2500, payload_kg=0, range_km=5, endurance_min=10,
                 budget_usd=1500)
P1_MINIMAL = dict(control_system="autonomous_onboard", wind="calm", temperature_c=-10, altitude_m=1000, payload_kg=2, range_km=1, margin_profile="minimal")


def test_a_two_pack_twin_takes_an_esc_that_carries_its_two_pack_current(engine, cat):
    """ENG-032 with PHY-012: two packs in parallel halve the pack's resistance, so the full-throttle current rises, and with it the ESC
    the proof asks for. A two-pack twin keeps its option where the ESC carries the two-pack current with the headroom, else takes the
    first option of its battery's list that does. The 5.1 in S2306 on 6S 1300 mAh needs 37.92 A x 1.25 = 47.40 A on one pack and
    41.63 A x 1.25 = 52.04 A on two, so its twin leaves the 50 A 4-in-1 for the 65 A one: the strong-wind request on a $1500 budget
    builds it ($726.75, 1189.4 g), which the one-pack ESC refused on the budget, and the minimal-profile 2 kg request returns the S3115
    on 6S 1300 mAh x2 on the 65 A ($877.50 with the 12 V regulator its computer needs, ENG-152) in place of the 6S 10000 mAh x1. In both, no two-pack candidate fails the ESC
    proof while an ESC option for its cells and rotors carries its two-pack current, and each twin is evaluated once."""
    from rotorforge_engine.margins import derive
    from rotorforge_engine.optimise.search import _esc_carries, _esc_need_a, _escs_for
    from rotorforge_engine.physics import air_density

    req = RequirementSet(**P1_BUDGET)
    pol = engine.effective_policy(req)
    head, rho = derive(req, pol).esc_headroom, air_density(req.altitude_m, req.temperature_c)
    s2306, s5146, s6s1300 = cat.get("RF-MOT-S2306"), cat.get("RF-PRP-S5146"), cat.get("RF-BAT-S6S1300")
    one, two = (_esc_need_a(cat, pol, req, 4, s2306, s5146, s6s1300, rho, head, packs) for packs in (1, 2))
    assert (head, round(one, 2), round(two, 2)) == (0.25, 47.40, 52.04) and cat.get("RF-ESC-S50x4").cont_current_a < two
    b = engine.build(req)
    assert isinstance(b, Build) and (b.layout, b.selection["packs_parallel"], b.cost_aircraft_usd, round(b.performance.auw_g, 1)) == ("quad", 2, 726.75, 1189.4)
    assert (b.selection["roles"]["battery"], b.selection["roles"]["esc"]) == ("RF-BAT-S6S1300", "RF-ESC-S65x4") and cat.get("RF-ESC-S65x4").cont_current_a >= two
    assert ("two packs in parallel (2P): a single pack met the thrust margin but not the energy; on the Synthetic 65 A 4-in-1 (30.5x30.5), which carries "
            "the two-pack full-throttle current with the headroom") in b.warnings
    minimal = engine.build(RequirementSet(**P1_MINIMAL))
    assert isinstance(minimal, Build) and (minimal.selection["roles"]["motor"], minimal.selection["roles"]["battery"], minimal.selection["packs_parallel"],
                                           minimal.selection["roles"]["esc"], minimal.cost_aircraft_usd) == ("RF-MOT-S3115", "RF-BAT-S6S1300", 2, "RF-ESC-S65x4", 877.5)
    for kw in (P1_BUDGET, P1_MINIMAL):
        r = RequirementSet(**kw)
        p = engine.effective_policy(r)
        hr, dens = derive(r, p).esc_headroom, air_density(r.altitude_m, r.temperature_c)
        cands, _ = enumerate_candidates(cat, p, r)
        twins = [c for c in cands if c.sel.packs_parallel == 2 and c.sel.powertrain is None]
        assert twins
        for c in twins:
            need = _esc_need_a(cat, p, r, c.sel.rotors, c.sel.motor_spec, c.sel.prop, c.sel.battery, dens, hr, 2)
            options = _escs_for(cat, p, r, c.sel.rotors, c.sel.motor_spec, c.sel.prop, c.sel.battery.cells * 3.7, c.sel.battery.cells)
            if "compatibility: Motor current to ESC" in c.failing():
                assert not any(_esc_carries(e, st, need) for e, st in options)
        signatures = [(c.sel.layout, c.sel.prop.id, c.sel.motor.id if c.sel.motor else None, c.sel.powertrain.id if c.sel.powertrain else None,
                       c.sel.battery.id, c.sel.packs_parallel, c.sel.esc.id if c.sel.esc else None, c.sel.stack.id if c.sel.stack else None,
                       c.sel.fc.id if c.sel.fc else None, c.sel.frame.id if c.sel.frame else None, "pdb" in c.sel.avionics) for c in cands]
        assert len(signatures) == len(set(signatures))  # no twin evaluated twice (a build on a board and its harness variant are two aircraft)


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


SEED_REFUSALS = {  # requests whose refusal moved with the Monte Carlo sample before ENG-145 ranked the nearest build on its checks and proofs
    "fibre_human_strong_1kg_10km": (dict(control_system="fibre_human", wind="strong", temperature_c=5, altitude_m=1000, payload_kg=1, range_km=10,
                                         fibre_length_km=12, margin_profile="standard"), "payload_and_range"),
    "fibre_ai_ground_12km_25min": (dict(control_system="fibre_ai_ground", wind="moderate", temperature_c=0, altitude_m=1000, payload_kg=0.5, range_km=12,
                                        fibre_length_km=12, endurance_min=25, cruise_speed_kmh=80), "range"),
    "autonomous_hexa_cheap_strong": (dict(control_system="autonomous_onboard", wind="strong", temperature_c=-10, altitude_m=1052, objective="cheap",
                                          payload_kg=0.3, range_km=10, endurance_min=10, layout="hexa", design_life_flights=50), "payload_and_range"),
}


@pytest.mark.parametrize("name", sorted(SEED_REFUSALS))
def test_a_refusal_rests_on_its_failing_checks_and_proofs_never_the_sample(cat, policy, name):
    """ENG-145: a refusal's constraint and nearest build rest on the failing checks and proofs alone: the candidate with the fewest, then
    the least bad of them, never counting a confidence below the floor, which the sample decides. Each of three requests whose answer
    moved with the policy seed (a quad failing thrust-to-weight alone by 0.5 % whose confidence crossed the 0.30 floor between seeds; an
    SX6 hexa whose confidence crossed 0.40) gives one constraint and one nearest build under policy seeds 7, 11, 2026, 90001, 5 and 123."""
    import json

    from rotorforge_engine import Engine

    kw, constraint = SEED_REFUSALS[name]
    req = RequirementSet(**kw)
    answers = set()
    for seed in (7, 11, 2026, 90001, 5, 123):
        eng = Engine(cat, policy.model_copy(update={"monte_carlo_seed": seed}))
        pol = eng.effective_policy(req)
        cands, skipped = enumerate_candidates(cat, pol, req)
        assert not rank(cands, pol, req.objective, req.mission_class.value, req.endurance_min, req.range_km)  # refused under every seed
        r = eng._refuse(req, cands, skipped, pol)
        answers.add((r.constraint, json.dumps(r.nearest_feasible.selection, sort_keys=True)))
    assert len(answers) == 1 and next(iter(answers))[0] == constraint


def test_a_refusal_on_the_confidence_alone_names_it_with_its_numbers(engine):
    """A combination that passes every requirement check and compatibility proof, its sampled confidence alone under the floor, is the
    nearest build before any that fails a check; among several, the one with the largest capability margins, then the lighter, then the
    cheaper (search.tie_key), never the one the sample favours. The refusal carries the numbers (rule 6): the 7 in, 8 km request in strong
    wind at the policy seed, 36.4 % against the 40 % floor, with what to relax."""
    from rotorforge_engine.engine import _summary
    from rotorforge_engine.schema import ProofState

    req = RequirementSet(control_system="radio_fpv", prop_size_in=7, range_km=8, wind="strong")
    r = engine.build(req)
    assert isinstance(r, Refusal) and (r.constraint, r.asked) == ("confidence", "confidence of at least 40 %")
    assert r.possible == "36.4 % is the highest confidence of any combination that passes every requirement check and compatibility proof"
    assert {"confidence_refuse_below (margin override)", "payload", "range or endurance", "wind"} <= set(r.what_to_relax)
    pol = engine.effective_policy(req)
    cands, _ = enumerate_candidates(engine.cat, pol, req)
    only = [c for c in cands if all(k.ok for k in c.checks) and not any(p.state == ProofState.FAIL for p in c.proofs)]
    assert only and all(c.confidence.refused for c in only)
    checks = tie_checks(only)
    assert r.nearest_feasible.selection == _summary(min(only, key=lambda c: tie_key(c, checks))).selection


def test_a_budget_refusal_names_the_cheapest_by_its_checks_and_proofs(engine, cat):
    """A budget refusal names the cheapest combination that meets every other check and proof, the sampled confidence deciding none of
    it: the refused_budget_800 golden's $3,769. Where that combination's confidence is under the floor (35 %, test-only) the same build
    stays the nearest and the refusal names it and says so. Where none meets every other check and proof (the 23 combinations of the
    strong-wind fibre request on $1500 that also fail a proof, one of them a PDB under-rated for its current), it gives the nearest
    build's cost and what else it fails, never a missing figure ('$nan' before)."""
    from rotorforge_engine.schema import ProofState

    req = RequirementSet(**FIBRE, budget_usd=800)
    pol = engine.effective_policy(req)
    cands, skipped = enumerate_candidates(cat, pol, req)
    r = engine._refuse(req, cands, skipped, pol)
    assert (r.constraint, r.possible) == ("budget", "$3,769 is the cheapest build that meets everything else")
    rest = [c for c in cands if all(k.ok for k in c.checks if k.name != "budget") and not any(p.state == ProofState.FAIL for p in c.proofs)]
    assert len(rest) == 1
    rest[0].confidence = rest[0].confidence.model_copy(update={"score": 0.35, "refused": True})
    low = engine._refuse(req, cands, skipped, pol)
    assert low.possible == "$3,769 is the cheapest build that meets every other check and proof; its confidence, 35.0 %, is under the 40 % floor"
    assert low.nearest_feasible.selection == r.nearest_feasible.selection
    strong = RequirementSet(control_system="fibre_human", wind="strong", temperature_c=5, altitude_m=0, objective="cheap", payload_kg=0, range_km=10,
                            fibre_length_km=10, endurance_min=5, budget_usd=1500)
    spol = engine.effective_policy(strong)
    scands, sskipped = enumerate_candidates(cat, spol, strong)
    proof_too = [c for c in scands if not next(k for k in c.checks if k.name == "budget").ok and any(p.state == ProofState.FAIL for p in c.proofs)]
    assert len(proof_too) == 24  # one of them the harness variant of a hexa whose board is under-rated
    none_else = engine._refuse(strong, proof_too, sskipped, spol)
    assert (none_else.constraint, none_else.possible) == ("budget", "$2,580 is the nearest build's cost, and it also fails compatibility: Motor current to ESC")


def _named(c: SimpleNamespace, motor: str) -> SimpleNamespace:
    """A stand-in with a selection the build's note can name (layout, propeller, motor, pack, ESC)."""
    c.sel = SimpleNamespace(layout="quad", rotors=4, prop=SimpleNamespace(diameter_in=5.1), powertrain=None, motor_spec=SimpleNamespace(name=motor),
                            stack=None, esc=SimpleNamespace(name="ESC"), battery=SimpleNamespace(name="pack"), packs_parallel=1, packs_series=1)
    return c


def test_a_three_build_tie_names_the_runner_ups_margin():
    """In a near tie of three builds the build's note names its deciding margin beside the second's in the tie order (the runner-up),
    never the third's: stand-ins within one band whose smallest capability margins are +30 %, +20 % and +10 % (the top score the third's)."""
    from rotorforge_engine.engine import _tie_note

    pol = Policy()
    w = SCORE_WEIGHTS["confidence"]
    third = _named(_stand_in(0.5600, 0.9, (0.10, 0.5, 0.5), 9000.0, 2000.0), "C")
    second = _named(_stand_in(0.5595, 0.9, (0.20, 0.5, 0.5), 9000.0, 2000.0), "B")
    first = _named(_stand_in(0.5590, 0.9, (0.30, 0.5, 0.5), 9000.0, 2000.0), "A")
    ranked = near_tie([third, second, first], pol, w)
    assert ranked == [first, second, third] and first.tie["runner_up"] is second and first.tie["decided_by"] == "thrust-to-weight"
    note = _tie_note(first)[0]
    assert "(decided by thrust-to-weight: this build's +30.0 % against the next one's +20.0 %)" in note and "+10.0 %" not in note


@pytest.mark.parametrize("n", [0, 1])
def test_the_alternatives_cut_keeps_every_tied_build(engine, n):
    """ENG-145: every build of the near tie the build won is an alternative whatever count is asked. The autonomous no-payload
    golden's tie holds the 65 A twin of its build ($730.50 against $715.50, the build's layout, propeller, cells and packs, so neither the
    other-layout nor the cheapest rule keeps it): at alternatives=0 and 1 it is listed with the margins that decided the tie."""
    b = engine.build(RequirementSet(control_system="autonomous_onboard", endurance_min=15, range_km=1, wind="calm"), alternatives=n)
    assert isinstance(b, Build) and b.cost_aircraft_usd == 715.5
    tied = [a for a in b.alternatives if a.why_not_chosen.startswith("a near tie")]
    assert [(a.selection["roles"].get("esc"), a.cost_aircraft_usd, a.layout) for a in tied] == [("RF-ESC-S65x4", 730.5, b.layout)]
    assert tied[0].why_not_chosen.endswith("so the tie is ranked by thrust-to-weight: the build's +28.3 % against this one's +27.8 %")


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


CAP = ("thrust_to_weight", "endurance", "range")  # three of search.CAPABILITY_CHECKS the stand-ins carry


def _stand_in(score: float, p: float, margins: tuple[float, ...], mass_g: float, cost: float, extra: dict[str, float] | None = None) -> SimpleNamespace:
    """A candidate as the ranking reads it: its score, its confidence p, its requirement checks (capability margins on CAP in order,
    the pack's share of the mass and the pass/fail pack_power check beside them, `extra` more by name), its take-off mass, its cost
    with every part priced, and what the score reads (feasible, full-throttle thrust, rotors, mission, reliability)."""
    checks = [SimpleNamespace(name=n, margin=m) for n, m in zip(CAP, margins)] + [SimpleNamespace(name="pack_fraction", margin=0.9),
                                                                                  SimpleNamespace(name="pack_power", margin=0.0)]
    checks += [SimpleNamespace(name=n, margin=m) for n, m in (extra or {}).items()]
    return SimpleNamespace(score=score, confidence=SimpleNamespace(score=p), checks=checks, cost_aircraft=cost, unpriced={}, sel=SimpleNamespace(rotors=4), tie={},
                           feasible=True, reliability=1.0, score_terms={}, full_throttle=SimpleNamespace(thrust_per_rotor_n=20.0),
                           asm=SimpleNamespace(aircraft=SimpleNamespace(takeoff_mass_g=mass_g)), mission=SimpleNamespace(hover_min=20.0, range_km=10.0))


def test_the_near_tie_rule_orders_by_the_capability_margins_then_mass_then_cost():
    """ENG-145 (DECISIONS.md section 5) on stand-in candidates. Two scores closer than policy score_tie_z standard errors of the
    confidence term's sampling, 1.96 x 0.20 x sqrt(v_a / n + v_b / n) at n = monte_carlo_samples with each variance v = p (1 - p) at
    least (n - 1) / n^2 (0.0037 at p = 0.9; at p = 1 the floor keeps 0.00028), are a near tie. It is ranked by the margins of the
    checks both builds carry that measure what the aircraft can do, the smallest first and the larger leading, whatever the scores'
    order; never the pack's share of the mass (whose margin dead mass raises) or the pass/fail pack_power check, nor a capability
    check one build carries and the other does not. Equal margins go to the lighter, equal mass to the cheaper; each member carries the
    tie, which names the leader, its score, the checks compared and the check that decided. Outside the band the score's order stands."""
    pol = Policy()
    w = SCORE_WEIGHTS["confidence"]
    a, b = _stand_in(0.5600, 0.9, (0.014, 0.30, 0.5), 9000.0, 2000.0), _stand_in(0.5577, 0.9, (0.022, 0.10, 0.5), 9500.0, 2100.0)
    band = score_band(a, b, pol, w)
    assert band == pytest.approx(1.96 * 0.20 * math.sqrt(2 * 0.9 * 0.1 / 2000), rel=1e-12) and round(band, 4) == 0.0037 > a.score - b.score
    one = _stand_in(0.9, 1.0, (0.1, 0.1, 0.1), 1.0, 1.0)
    floor_band = score_band(one, one, pol, w)  # a pass fraction of 1 keeps the band of one sample in n
    assert floor_band == pytest.approx(1.96 * 0.20 * math.sqrt(2 * (1999 / 2000**2) / 2000), rel=1e-12) and round(floor_band, 5) == 0.00028
    assert [c is b for c in near_tie([a, b], pol, w)] == [True, False]  # the larger smallest capability margin leads the lower score
    assert b.tie is a.tie and b.tie["members"] == [b.sel, a.sel] and b.tie["lead"] is a.sel and b.tie["lead_score"] == 0.5600
    assert (b.tie["checks"], b.tie["decided_by"]) == (["endurance", "range", "thrust_to_weight"], "thrust-to-weight")  # each smallest: +2.2 % against +1.4 %
    assert b.tie["bands"] == [band, score_band(a, a, pol, w)] and tie_checks([a, b]) == ["endurance", "range", "thrust_to_weight"]
    assert tie_key(b, b.tie["checks"]) == ((-0.022, -0.10, -0.5), 9500.0, 2100.0)  # pack_fraction and pack_power are no capability margins
    heavy, light = _stand_in(0.5600, 0.9, (0.02, 0.1, 0.5), 9800.0, 1000.0), _stand_in(0.5590, 0.9, (0.02, 0.1, 0.5), 9700.0, 3000.0)
    assert near_tie([heavy, light], pol, w)[0] is light and light.tie["decided_by"] == "mass"  # equal margins: the lighter
    dear, cheap = _stand_in(0.5600, 0.9, (0.02, 0.1, 0.5), 9700.0, 3000.0), _stand_in(0.5590, 0.9, (0.02, 0.1, 0.5), 9700.0, 2500.0)
    assert near_tie([dear, cheap], pol, w)[0] is cheap and cheap.tie["decided_by"] == "cost"  # equal margins and mass: the cheaper
    lone, both = _stand_in(0.5600, 0.9, (0.3, 0.3, 0.5), 9000.0, 2000.0, {"climb": 0.001}), _stand_in(0.5590, 0.9, (0.2, 0.3, 0.5), 9000.0, 2000.0)
    assert tie_checks([lone, both]) == ["endurance", "range", "thrust_to_weight"] and near_tie([lone, both], pol, w)[0] is lone  # climb: one build's only
    g, h = _stand_in(0.5600, 0.9, (0.014, 0.1, 0.5), 9000.0, 2000.0), _stand_in(0.5600 - band * 1.01, 0.9, (0.5, 0.5, 0.5), 5000.0, 100.0)
    assert near_tie([g, h], pol, w) == [g, h] and g.tie == {} and h.tie == {}  # outside the band: the score decides
    i, j = _stand_in(0.5600, 0.9, (0.014, 0.1, 0.5), 9000.0, 2000.0), _stand_in(0.5600 - band * 0.99, 0.9, (0.5, 0.5, 0.5), 5000.0, 100.0)
    assert near_tie([i, j], pol, w)[0] is j  # just inside it
    wide = pol.model_copy(update={"score_tie_z": 3.0})
    assert score_band(a, b, wide, w) == pytest.approx(band * 3.0 / 1.96, rel=1e-12)  # the policy value sets the band


def test_the_band_reads_both_candidates_sampling_error():
    """The band two scores are compared within is the sampling error of their difference, both pass fractions' variances (not the
    leader's alone): a leader at p = 0.99 beside a candidate at p = 0.5 whose score lies 0.003 below, above the leader's own band
    (0.0012) and inside the pair's (0.0045), is a near tie, and the candidate with the larger capability margins leads it."""
    pol = Policy()
    w = SCORE_WEIGHTS["confidence"]
    lead, other = _stand_in(0.6000, 0.99, (0.05, 0.5, 0.5), 9000.0, 2000.0), _stand_in(0.5970, 0.5, (0.20, 0.5, 0.5), 9000.0, 2000.0)
    own, pair = score_band(lead, lead, pol, w), score_band(lead, other, pol, w)
    assert (round(own, 4), round(pair, 4)) == (0.0012, 0.0045) and own < lead.score - other.score < pair
    assert pair == pytest.approx(1.96 * 0.20 * math.sqrt((0.99 * 0.01 + 0.5 * 0.5) / 2000), rel=1e-12)
    ranked = near_tie([lead, other], pol, w)
    assert ranked[0] is other and other.tie["members"] == [other.sel, lead.sel] and other.tie["decided_by"] == "thrust-to-weight"


def test_the_tie_ranking_names_throttle_headroom_at_hover():
    """DECISIONS.md section 5 (23b644c): the hover duty check is named "throttle headroom at hover" wherever the tie names it, in the
    policy's meaning, the build's note and the why-not; a compatibility proof's rating margin (the ESC's current headroom) ranks
    nothing."""
    from rotorforge_engine.engine import _tie_words
    from rotorforge_engine.optimise.search import CAPABILITY_CHECKS

    assert CAPABILITY_CHECKS["throttle_headroom"] == "throttle headroom at hover" and "esc_headroom" not in CAPABILITY_CHECKS
    meaning = Policy.model_fields["score_tie_z"].description or ""
    assert ("motor thermal, throttle headroom at hover; never the pack's share of the mass, which dead mass raises, nor a compatibility proof's rating "
            "margin") in meaning
    a = _stand_in(0.5, 0.9, (0.5, 0.5, 0.5), 1.0, 1.0, {"throttle_headroom": 0.12})
    b = _stand_in(0.5, 0.9, (0.5, 0.5, 0.5), 1.0, 1.0, {"throttle_headroom": 0.08})
    checks = tie_checks([a, b])
    assert "throttle_headroom" in checks and _tie_words(a, b, checks) == "throttle headroom at hover: the build's +12.0 % against this one's +8.0 %"
    assert _tie_words(a, b, checks, "this build's", "the next one's") == "throttle headroom at hover: this build's +12.0 % against the next one's +8.0 %"


def test_the_default_seed_is_the_policys():
    """search.evaluate without a seed draws its samples from the policy's monte_carlo_seed: the fibre golden's selection under a policy
    whose seed is 11 gives the confidence of seed 11, not of 7."""
    from rotorforge_engine import Engine
    from rotorforge_engine.optimise import AvionicsPlan, evaluate

    cat = synthetic_catalogue()
    req = RequirementSet(**FIBRE)
    b = Engine(cat, Policy()).build(req)
    pol = Policy().model_copy(update={"monte_carlo_seed": 11})
    eng = Engine(cat, pol)
    eff = eng.effective_policy(req)
    sel = eng._selection_from(dict(b.selection), {})
    plan = AvionicsPlan(aircraft=dict(sel.avionics), ground_kit=dict(sel.ground_kit))
    default, eleven, seven = (evaluate(cat, eff, req, sel, plan, **kw).confidence for kw in ({}, {"seed": 11}, {"seed": 7}))
    assert default == eleven and default.score != seven.score
    assert eng.run_meta(req, eff).seed == 11


def test_every_tied_build_is_an_alternative_whatever_the_count_asked():
    """A near tie the build won is always shown: the 4 kg, 12 km fibre request asked for no alternatives (alternatives=0) still lists
    the tied 12S 10000 mAh x2 build with its near-tie why-not (beside the best build of the other layout and the cheapest, which the
    diversity rule keeps too)."""
    from rotorforge_engine import Engine

    b = Engine(synthetic_catalogue(), Policy()).build(RequirementSet(**FIBRE_TIE), alternatives=0)
    assert isinstance(b, Build)
    tied = [a for a in b.alternatives if a.why_not_chosen.startswith("a near tie")]
    assert [(a.selection["roles"]["battery"], a.selection["packs_parallel"]) for a in tied] == [("RF-BAT-S12S10000", 2)]


def test_a_climb_floor_of_zero_asks_no_climb():
    """min_climb_rate_ms = 0, an allowed override, asks no climb: the build returns with no climb check (no distance to a floor of 0),
    in the requirement checks and in the confidence's samples alike, and its climb rate still computed, never a division by zero."""
    from rotorforge_engine import Engine

    b = Engine(synthetic_catalogue(), Policy()).build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm",
                                                                     margin_overrides={"min_climb_rate_ms": 0.0}))
    assert isinstance(b, Build) and all(c["check"] != "climb" for c in b.requirement_checks) and b.performance.climb_rate_ms > 0.0
    assert "climb" not in b.confidence.pass_fraction_by_check and "climb" not in b.confidence.sigma_margin_by_check


def test_the_cheap_objectives_band_reads_its_own_confidence_weight():
    """The cheap objective scores -cost + 0.01 x confidence (search.CHEAP_CONFIDENCE_WEIGHT), so its band is 0.01 of the confidence
    term's sampling error: two builds of equal cost whose confidences differ by 0.05 (0.0005 of score, against a band of 0.00016)
    are no tie, and the more confident leads although the other carries the larger capability margins; at the best-reliable weight
    (0.20) the same pair would be a tie."""
    pol = Policy()
    sure, other = _stand_in(0.0, 0.95, (0.10, 0.10, 0.10), 9000.0, 500.0), _stand_in(0.0, 0.90, (0.50, 0.50, 0.50), 9000.0, 500.0)
    ranked = rank([other, sure], pol, Objective.CHEAP)
    assert ranked[0] is sure and sure.tie == {} and other.tie == {}
    assert sure.score - other.score == pytest.approx(0.01 * 0.05, rel=1e-9)
    assert score_band(sure, other, pol, CHEAP_CONFIDENCE_WEIGHT) < sure.score - other.score < score_band(sure, other, pol, SCORE_WEIGHTS["confidence"])


def test_the_why_not_of_a_near_tie_never_names_two_equal_figures():
    """The tied alternative's why-not names the deciding capability check with both figures, written with the decimals that tell
    them apart (+28.341 % against +28.344 %, never +28.3 % against +28.3 %); with equal margins the mass (1852.3 g against 1852.4 g),
    then the cost ($715.50 against $715.49); a different check at the same place names both checks."""
    from rotorforge_engine.engine import _tie_words

    checks = ["endurance", "range", "thrust_to_weight"]
    a, b = _stand_in(0.5, 0.9, (0.28344, 0.6, 0.7), 1852.3, 715.5), _stand_in(0.5, 0.9, (0.28341, 0.6, 0.7), 1852.3, 715.5)
    assert _tie_words(a, b, checks) == "thrust-to-weight: the build's +28.344 % against this one's +28.341 %"
    c, d = _stand_in(0.5, 0.9, (0.2, 0.6, 0.7), 1852.3, 715.5), _stand_in(0.5, 0.9, (0.2, 0.6, 0.7), 1852.4, 715.5)
    assert _tie_words(c, d, checks) == "mass, the capability margins being equal: the build's 1852.3 g against this one's 1852.4 g"
    e, f = _stand_in(0.5, 0.9, (0.2, 0.6, 0.7), 1852.3, 715.49), _stand_in(0.5, 0.9, (0.2, 0.6, 0.7), 1852.3, 715.50)
    assert _tie_words(e, f, checks) == "cost, the capability margins and the mass being equal: the build's $715.49 against this one's $715.50"
    g, h = _stand_in(0.5, 0.9, (0.3, 0.6, 0.7), 1.0, 1.0), _stand_in(0.5, 0.9, (0.9, 0.2, 0.7), 1.0, 1.0)
    assert _tie_words(g, h, checks) == ("the smallest capability margins: the build's thrust-to-weight +30.0 % against this one's endurance +20.0 %")


def test_one_policy_seed_draws_every_requests_samples(engine):
    """DECISIONS.md section 5: every request and every candidate draws the same confidence samples, from the policy's
    monte_carlo_seed, which the run metadata records; the run id still names the request."""
    pol = engine.policy
    reqs = [RequirementSet(**FIBRE), RequirementSet(**{**FIBRE, "control_system": "fibre_ai_ground"}), RequirementSet(**FIBRE, sorties_per_day=2),
            RequirementSet(control_system="radio_fpv", prop_size_in=3, wind="calm")]
    metas = [engine.run_meta(r, engine.effective_policy(r)) for r in reqs]
    assert {m.seed for m in metas} == {pol.monte_carlo_seed} == {7} and len({m.run_id for m in metas}) == 4
    other = engine.run_meta(reqs[0], pol.model_copy(update={"monte_carlo_seed": 11}))
    assert other.seed == 11 and other.policy_hash != metas[0].policy_hash  # the seed is a policy value: changing it changes the policy


@pytest.mark.parametrize("field", ["sorties_per_day", "quantity", "technicians"])
def test_a_field_no_aircraft_figure_reads_never_changes_the_aircraft(engine, field):
    """P1 of the PHY-012 review round 4: the golden autonomous request (no payload, 15 min, 1 km, calm) with `field` at each of 1 to
    80 returns one aircraft: the field sizes the fleet's packs or the workshop and no aircraft figure reads it, and every request
    draws the same samples, so its near tie (the 50 A and 65 A four-in-one ESCs) is decided the same way each time."""
    base = dict(control_system="autonomous_onboard", endurance_min=15, range_km=1, wind="calm")
    seen = set()
    for k in range(1, 81):
        b = engine.build(RequirementSet(**base, **{field: k}))
        assert isinstance(b, Build), k
        seen.add((tuple(sorted((pt.role, pt.component_id) for pt in b.parts if pt.bucket == "aircraft")), b.selection["packs_parallel"]))
    assert len(seen) == 1
    assert dict(next(iter(seen))[0])["esc"] == "RF-ESC-S50x4"


def test_the_fibre_requests_fly_one_aircraft_and_name_its_tie(engine):
    """ENG-145, DECISIONS.md sections 2 and 5: fibre_human, fibre_ai_ground (the same aircraft, another ground kit) and fibre_human
    with sorties_per_day=2 return the same aircraft. On 4 kg over 12 km in calm air it is the hexa on one 12S 16000 mAh pack with 60 A
    HV ESCs, from the near tie with 12S 10000 mAh x2 (both at 0.9223, within 0.0058): the smallest capability margins decide, the
    build's thrust-to-weight +10.2 % against the other's +3.9 %. The build names the tie and the tied alternative shows it."""
    base = dict(payload_kg=4, range_km=12, fibre_length_km=12, wind="calm")
    reqs = [RequirementSet(control_system="fibre_human", **base), RequirementSet(control_system="fibre_ai_ground", **base),
            RequirementSet(control_system="fibre_human", sorties_per_day=2, **base)]
    builds = [engine.build(r) for r in reqs]
    assert all(isinstance(b, Build) for b in builds)
    air = {(tuple(sorted((pt.role, pt.component_id) for pt in b.parts if pt.bucket == "aircraft")), b.selection["packs_parallel"]) for b in builds}
    assert len(air) == 1 and {b.performance.auw_g for b in builds} == {builds[0].performance.auw_g}
    b = builds[0]
    assert (b.selection["roles"]["battery"], b.selection["roles"]["esc"], b.selection["packs_parallel"]) == ("RF-BAT-S12S16000", "RF-ESC-S60HV", 1)
    note = next(x for x in b.warnings if x.startswith("near tie: 2 candidates score within the confidence term's sampling error of the top score"))
    assert ("ranked by the margins of the capability checks they all carry (climb, cruise authority, motor thermal, range, thrust-to-weight), then mass, then "
            "cost (decided by thrust-to-weight: this build's +10.2 % against the next one's +3.9 %)") in note
    assert "1.96 standard errors at 2000 samples" in note  # the note names both builds' deciding margins, not the leader's alone
    alt = next(a for a in b.alternatives if a.why_not_chosen.startswith("a near tie"))
    assert (alt.selection["roles"]["battery"], alt.selection["packs_parallel"]) == ("RF-BAT-S12S10000", 2)
    assert alt.why_not_chosen == ("a near tie: its score 0.9223 lies within 0.0058 of the top score 0.9223, the confidence term's sampling error, so the "
                                  "tie is ranked by thrust-to-weight: the build's +10.2 % against this one's +3.9 %")
    # the 3 kg, 10 km request, on its 10 km spool, has no tie left: the range past the spool earns nothing (ENG-149), so the 22000 mAh pack
    # the tie once kept is an alternative on cost
    three = engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate"))
    assert isinstance(three, Build) and not any(w.startswith("near tie") for w in three.warnings)
    assert [a.why_not_chosen for a in three.alternatives if a.selection["roles"].get("battery") == "RF-BAT-S12S22000"] == ["cost $3,769 vs $3,514; confidence 43 % vs 43 %"]
    trainer = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=3, wind="calm"))  # the pack ENG-145 was filed on: no tie left
    assert isinstance(trainer, Build) and trainer.selection["roles"]["battery"] == "RF-BAT-S4S850" and not any(w.startswith("near tie") for w in trainer.warnings)


def _clone_esc(cat, esc_id: str, more_g: float) -> str:
    """A test-only clone of an ESC, the same in every field, listing and source but `more_g` heavier."""
    orig = cat.get(esc_id)
    clone = orig.model_copy(update={"id": esc_id + "-HEAVY", "mpn": (orig.mpn or "x") + "-HEAVY", "name": orig.name + " (heavier clone)",
                                    "mass_g": (orig.mass_g or 0.0) + more_g})
    cat.add_component(clone)
    for x in list(cat.listings.get(esc_id, [])):
        cat.add_listing(x.model_copy(update={"component_id": clone.id}))
    for x in list(cat.listing_history.get(esc_id, [])):
        cat.add_listing_history(x.model_copy(update={"component_id": clone.id}))
    cat.rebuild_summaries()
    return clone.id


def test_dead_mass_never_wins_a_near_tie():
    """P2 of the PHY-012 review round 4: the golden autonomous build's ESC beside a test-only clone 5 g or 15 g heavier, the same in
    rating, resistance, price and sources: the two score within the band, and the lighter leads, by thrust-to-weight (the heavier
    clone's pack share of the mass is the larger margin, which ranks nothing). The golden autonomous build's own near tie, the 50 A
    four-in-one against the 65 A one, is decided by thrust-to-weight, +28.3 % against +27.8 %, and the 65 A build, which shares the
    winner's layout, propeller, cells and packs, is shown as an alternative with that why-not."""
    from rotorforge_engine import Engine
    from rotorforge_engine.optimise import AvionicsPlan, evaluate

    req = RequirementSet(control_system="autonomous_onboard", endurance_min=15, range_km=1, wind="calm")
    for more in (5.0, 15.0):
        cat = synthetic_catalogue()
        eng = Engine(cat, Policy())
        b = eng.build(req)
        assert isinstance(b, Build) and b.selection["roles"]["esc"] == "RF-ESC-S50x4"
        clone = _clone_esc(cat, "RF-ESC-S50x4", more)
        pol = eng.effective_policy(req)
        pair = []
        for swap in ({}, {"esc": clone}):
            sel = eng._selection_from(dict(b.selection), swap)
            pair.append(evaluate(cat, pol, req, sel, AvionicsPlan(aircraft=dict(sel.avionics), ground_kit=dict(sel.ground_kit))))
        light, heavy = pair
        margins = [{k.name: k.margin for k in c.checks} for c in pair]
        assert margins[1]["pack_fraction"] > margins[0]["pack_fraction"] and margins[1]["thrust_to_weight"] < margins[0]["thrust_to_weight"], more
        ranked = rank([heavy, light], pol, req.objective, req.mission_class.value, req.endurance_min, req.range_km)
        assert ranked[0] is light and light.tie["decided_by"] == "thrust-to-weight", more
    eng = Engine(synthetic_catalogue(), Policy())
    golden = eng.build(req)
    note = next(w for w in golden.warnings if w.startswith("near tie"))
    assert "(decided by thrust-to-weight: this build's +28.3 % against the next one's +27.8 %)" in note
    tied = next(a for a in golden.alternatives if a.selection["roles"].get("esc") == "RF-ESC-S65x4")
    assert tied.why_not_chosen.endswith("so the tie is ranked by thrust-to-weight: the build's +28.3 % against this one's +27.8 %")
    assert (tied.selection["layout"], tied.selection["roles"]["propeller"], tied.selection["roles"]["battery"]) == (
        golden.selection["layout"], golden.selection["roles"]["propeller"], golden.selection["roles"]["battery"])


def test_catalogue_hash_changes_when_a_part_changes():
    cat = synthetic_catalogue()
    h = cat.hash()
    assert h == cat.hash()
    m = cat.get("RF-MOT-S2306")
    cat.add_component(m.model_copy(update={"id": "RF-MOT-S2306-B", "mass_g": 35.0}))
    assert cat.hash() != h


def test_reevaluate_swaps_a_part_without_a_search(engine):
    """The 7-inch 5 km build flies its 4 Ah 6S Li-ion pack behind a 65 A four-in-one ESC, the aircraft sized to the mission (1.3 kg;
    on the 8 Ah pack it weighs 2.6 kg, heavier than 5 km needs): the 8 Ah Li-ion pack swaps in without a search. The 10 Ah 6S LiPo,
    whose lower resistance lets each motor draw 59.8 A at full charge, is refused on the ESC's headroom (25 % over that current is
    74.7 A), and a tiny 4S pack cannot fly 5 km."""
    req = RequirementSet(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=5)
    b = engine.build(req)
    assert isinstance(b, Build) and b.selection and b.requirement
    roles = {p.role: p.component_id for p in b.parts}
    assert (roles["battery"], roles["esc"]) == ("RF-BAT-S6S4000LI", "RF-ESC-S65x4")
    heavy = next(a for a in b.alternatives if a.selection["roles"]["battery"] == "RF-BAT-S6S8000LI")
    assert heavy.why_not_chosen.startswith(f"take-off mass {heavy.auw_g:.0f} g vs {b.performance.auw_g:.0f} g: heavier than the mission needs")
    other = "RF-BAT-S6S8000LI"
    again = engine.reevaluate(b, {"battery": other})
    assert isinstance(again, Build)
    assert next(p for p in again.parts if p.role == "battery").component_id == other
    assert again.performance.hover_min != b.performance.hover_min
    assert any("re-evaluated" in w for w in again.warnings) and again.run.run_id != b.run.run_id
    lipo = engine.reevaluate(b, {"battery": "RF-BAT-S6S10000"})
    assert isinstance(lipo, Refusal) and lipo.constraint == "compatibility: Motor current to ESC"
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


def test_a_swap_takes_only_a_sourced_part_of_the_roles_category():
    """CAT-049: Engine.reevaluate refuses a part of another category in a role, and a part that does not pass the sourced gate,
    naming the field it lacks a source for; a sourced part of the same category is taken."""
    from rotorforge_engine import Engine

    cat = synthetic_catalogue()
    eng = Engine(cat, Policy())
    b = eng.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert isinstance(b, Build) and b.selection["roles"]["battery"] == "RF-BAT-S4S1500"
    with pytest.raises(ValueError, match="RF-MOT-S2306 is a motor, not a battery: it cannot take the battery role"):
        eng.reevaluate(b, {"battery": "RF-MOT-S2306"})
    with pytest.raises(ValueError, match="no role 'spoiler' in this build"):
        eng.reevaluate(b, {"spoiler": "RF-BAT-S4S1500"})
    assert isinstance(eng.reevaluate(b, {"battery": "RF-BAT-S4S1500"}), Build)
    cat.get("RF-BAT-S4S1500").provenance.pop("capacity_mah")
    cat._sourced_cache.clear()
    with pytest.raises(ValueError, match=r"RF-BAT-S4S1500 is not sourced \(no reliable source for capacity_mah\): it cannot enter a build"):
        eng.reevaluate(b, {"battery": "RF-BAT-S4S1500"})


# ----------------------------------------------------------------------------- ENG-170: what a rejected candidate keeps, and a refusal's own words
def test_a_rejected_candidate_keeps_its_failed_proofs_and_a_feasible_one_keeps_them_all(cat, policy):
    """A wide search evaluates tens of thousands of selections and keeps each one for the refusal to draw its numbers from. Of a
    rejected candidate's proofs only the failed ones are read again, and the others were half its memory: they are dropped once the
    candidate is filed. A feasible candidate keeps every proof, since it may be the build."""
    from rotorforge_engine.schema import ProofState

    cands, _ = enumerate_candidates(cat, policy, RequirementSet(**FIBRE))
    feasible, rejected = [c for c in cands if c.feasible], [c for c in cands if not c.feasible]
    assert feasible and rejected
    full = max(len(c.proofs) for c in feasible)
    assert full > 20 and all(len(c.proofs) == full or len(c.proofs) > 20 for c in feasible)  # every interface, proven or not
    assert all(p.state == ProofState.FAIL for c in rejected for p in c.proofs)  # nothing but what it fails on
    failing = [c for c in rejected if c.proofs]
    assert all(f"compatibility: {c.proofs[0].interface}" in c.failing() for c in failing)  # and what it fails on is still told


def test_a_refusal_without_a_branch_of_its_own_states_its_checks_words(engine):
    """A check the refusal has no sentence of its own for (a span limit here) is stated in the check's words: what it asks, and what
    the closest combination gives. Never a list printed raw."""
    r = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", max_dimension_mm=150))
    assert isinstance(r, Refusal) and r.constraint == "max_dimension"
    assert r.asked == "span under 150 mm" and r.possible.endswith(" mm on the closest combination") and float(r.possible.split(" ", 1)[0]) > 150
    assert "[" not in r.asked + r.possible and r.nearest_feasible is not None and "max_dimension" in r.what_to_relax


def test_a_figure_short_of_what_was_asked_is_printed_short_of_it():
    """A range of 27.99 km against 28 km asked read '28.0 km is the most any combination achieves': the figure is printed to one
    decimal, or to as many as show the shortfall."""
    from rotorforge_engine.engine import _short_of

    assert _short_of(20.5, 28, "km") == "20.5 km" and _short_of(58.46, 84, "min") == "58.5 min"
    assert _short_of(27.99, 28, "km") == "27.99 km" and _short_of(27.9996, 28, "km") == "27.9996 km"
    assert _short_of(9.96, 10.0, "min") == "9.96 min"
    assert _short_of(28.04, 28, "km") == "28.0 km" and _short_of(12.34, None, "km") == "12.3 km"  # not short of it: the figure as it is
