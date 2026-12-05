"""The aircraft is sized to the mission (DECISIONS.md section 5): under the best-reliable objective the score carries a mass term,
full for aircraft within 1.5 times the lightest feasible candidate's take-off mass (one size) and falling with the mass past it, so
reliability, confidence, cost and margin decide between aircraft of one size and a heavier aircraft than the mission needs loses."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.optimise.search import ONE_SIZE, SCORE_WEIGHTS, enumerate_candidates, rank
from rotorforge_engine.schema import Build, Objective

SHOW = dict(control_system="gps_autopilot", video_system="none", equipment_kg=0.05, equipment_w=15, endurance_min=10, range_km=0.3, wind="moderate")


def _stand_in(mass_g: float, reliability: float = 0.8, p: float = 0.95) -> SimpleNamespace:
    """A feasible candidate as the ranking reads it: its take-off mass, reliability and confidence; every part priced at one cost."""
    checks = [SimpleNamespace(name=n, margin=0.2) for n in ("thrust_to_weight", "endurance", "range")]
    return SimpleNamespace(score=0.0, confidence=SimpleNamespace(score=p), checks=checks, cost_aircraft=500.0, unpriced={}, sel=SimpleNamespace(rotors=4), tie={},
                           feasible=True, reliability=reliability, score_terms={}, full_throttle=SimpleNamespace(thrust_per_rotor_n=mass_g / 1000.0 * 9.80665 / 4 / 0.8 * 2),
                           asm=SimpleNamespace(aircraft=SimpleNamespace(takeoff_mass_g=mass_g)), mission=SimpleNamespace(hover_min=20.0, range_km=10.0))


def test_the_mass_term_is_full_within_one_size_and_falls_with_the_mass_past_it():
    pol = Policy()
    light, same_size, heavy = _stand_in(1000.0), _stand_in(1500.0), _stand_in(3000.0)
    ranked = rank([heavy, same_size, light], pol, Objective.BEST_RELIABLE, "autonomous", 10, None)
    w = SCORE_WEIGHTS["mass"]
    assert ONE_SIZE == 1.5 and light.score_terms["mass"] == same_size.score_terms["mass"] == pytest.approx(w)
    assert heavy.score_terms["mass"] == pytest.approx(w * 1.5 / 3.0, abs=1e-4) and ranked[-1] is heavy
    assert (light.score_terms["takeoff_mass_g"], heavy.score_terms["takeoff_mass_g"]) == (1000.0, 3000.0)
    assert light.score_terms["lightest_feasible_g"] == heavy.score_terms["lightest_feasible_g"] == 1000.0
    assert light.score - heavy.score == pytest.approx(w * 0.5, abs=1e-6)  # every other term is equal


def test_reliability_decides_between_aircraft_of_one_size_and_mass_between_sizes():
    """A more reliable aircraft four times as heavy as the mission needs loses to the light one (0.30 x (1 - 1.5 / 4) = 0.19 against
    0.45 x 0.2 = 0.09); at 1.4 times the mass, one size, it wins on its reliability alone."""
    pol = Policy()
    light = _stand_in(1000.0, reliability=0.8)
    oversized, close = _stand_in(4000.0, reliability=1.0), _stand_in(1400.0, reliability=1.0)
    assert rank([oversized, light], pol, Objective.BEST_RELIABLE, "autonomous", 10, None)[0] is light
    light = _stand_in(1000.0, reliability=0.8)
    ranked = rank([light, close], pol, Objective.BEST_RELIABLE, "autonomous", 10, None)
    assert ranked[0] is close and close.score - light.score == pytest.approx(0.45 * 0.2, abs=1e-6)


def test_the_cheap_objective_reads_no_mass_term():
    pol = Policy()
    a, b = _stand_in(1000.0), _stand_in(3000.0)
    rank([a, b], pol, Objective.CHEAP, "autonomous", 10, None)
    assert "mass" not in a.score_terms and "mass" not in b.score_terms


def test_a_small_mission_gets_a_small_aircraft(engine):
    """A 50 g light flown for ten minutes: the build is the right-sized aircraft, within twice the lightest feasible candidate's
    take-off mass, and each heavier alternative's why-not names the two masses when mass decided."""
    req = RequirementSet(**SHOW)
    b = engine.build(req)
    assert isinstance(b, Build)
    pol = engine.effective_policy(req)
    cands, _ = enumerate_candidates(engine.cat, pol, req)
    feas = [c for c in cands if c.feasible]
    lightest = min(c.asm.aircraft.takeoff_mass_g for c in feas)
    heaviest = max(c.asm.aircraft.takeoff_mass_g for c in feas)
    assert heaviest > 3.0 * lightest, "the fixture offers far heavier aircraft that fly this mission too"
    assert b.performance.auw_g <= 2.0 * lightest
    assert b.score_terms["lightest_feasible_g"] == pytest.approx(lightest, abs=0.1) and b.score_terms["takeoff_mass_g"] == pytest.approx(b.performance.auw_g, abs=0.1)
    heavier = [a for a in b.alternatives if a.auw_g > 2.0 * b.performance.auw_g]
    assert all("take-off mass" in a.why_not_chosen for a in heavier if "near tie" not in a.why_not_chosen)
