"""The pairs the search keeps (`search._beam`). A pair whose derated thrust is under the weight of its own motor and propeller at the
thrust-to-weight floor builds no aircraft and is left out, named; so is a pair with no thrust figure at all. Beside the pairs that
lift most and those that hover most efficiently, the beam keeps the lightest pairs that still carry what the request states, so a
small mission keeps the small pair that is enough for it (DECISIONS.md section 5). For a pinned propeller size, a motor that states
neither a propeller range nor a test table is named in the skip reasons: no propeller is paired with it (CAT-064)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.optimise.search import AIRFRAME_SHARE, _beam, _props_for_motor, _rotor_proxy, enumerate_candidates
from rotorforge_engine.schema import Category, Refusal

REQ = RequirementSet(control_system="radio_fpv", wind="calm")


def _pairs(cat, diameter_in: float):
    return [(m, p, None) for m in cat.of(Category.MOTOR) for p in _props_for_motor(cat, m) if abs(p.diameter_in - diameter_in) < 0.15]


def test_a_pair_that_cannot_lift_its_own_motor_is_left_out_and_named():
    """The fixture's 5-inch motor made a thousand times heavier (a test-only record): on its 5.1 in propeller it still makes its
    thrust, which is now under its own weight at the floor, so the beam drops the pair and names it; the pair as it is stays."""
    cat, pol = synthetic_catalogue(), Policy()
    light = cat.get("RF-MOT-S2306")
    heavy = light.model_copy(update={"id": "RF-MOT-T-ANVIL", "mpn": "T-ANVIL", "name": "Test-only anvil of a motor", "mass_g": light.mass_g * 1000.0})
    cat.add_component(heavy)
    pairs = _pairs(cat, 5.1)
    assert any(m is heavy for m, _p, _pt in pairs)
    grounded: list = []
    kept = _beam(cat, pol, REQ, 4, pairs, {}, grounded, [])
    assert {m.id for m, _p in grounded} == {heavy.id} and not any(m is heavy for m, _p, _pt in kept) and any(m.id == light.id for m, _p, _pt in kept)
    thrust_g = _rotor_proxy(cat, pol, REQ, heavy, grounded[0][1])[3] / 9.80665 * 1000.0
    assert 0.0 < thrust_g * pol.thrust_derate < (heavy.mass_g + (grounded[0][1].mass_g_each or 0.0)) * pol.min_twr("calm")
    _cands, skipped = enumerate_candidates(cat, pol, RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert any(s.endswith(f"{heavy.name}: the pair lifts less than its own motor and propeller at the thrust margin") for s in skipped)


def test_a_pair_with_no_thrust_figure_is_left_out_before_any_esc_is_tried():
    """A motor with no table at the propeller's size and no coefficient model (its Rm and Io gone, the propeller's coefficients
    gone): nothing gives the pair a thrust, so it never reaches the ESC options and is named with that reason."""
    cat, pol = synthetic_catalogue(), Policy()
    m = cat.get("RF-MOT-S2306")
    bare = m.model_copy(update={"id": "RF-MOT-T-MUTE", "mpn": "T-MUTE", "name": "Test-only motor without figures", "thrust_tables": [], "rm_ohm": None, "io_a": None,
                                "prop_min_in": 4.0, "prop_max_in": 6.0})
    cat.add_component(bare)
    for p in [p for p in cat.of(Category.PROPELLER) if abs(p.diameter_in - 5.1) < 0.15]:
        cat.add_component(p.model_copy(update={"ct0": None, "cp0": None}))
    figureless: list = []
    kept = _beam(cat, pol, REQ, 4, _pairs(cat, 5.1), {}, [], figureless)
    assert any(mm is bare for mm, _p in figureless) and not any(mm is bare for mm, _p, _pt in kept)
    _cands, skipped = enumerate_candidates(cat, pol, RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert any(s.endswith(f"{bare.name}: no thrust figure in the catalogue for this propeller") for s in skipped)
    assert not any(bare.name in s and "no ESC" in s for s in skipped)


def test_the_beam_keeps_the_lightest_pair_that_carries_the_mission():
    """Eight test-only copies of the 5-inch motor, each heavier and stronger than the last on paper (the same thrust, more mass
    would rank them by lift alone): with a beam of one, lift and efficiency keep the same strongest pair, and the lightest pair
    that still carries the request is kept beside it; asked to carry more than the light ones lift, the lightest able one is."""
    cat = synthetic_catalogue()
    pol = Policy().model_copy(update={"search_beam_per_class": 1})
    base = cat.get("RF-MOT-S2306")
    for i in range(1, 9):
        cat.add_component(base.model_copy(update={"id": f"RF-MOT-T-W{i}", "mpn": f"T-W{i}", "name": f"Test-only motor {i}", "mass_g": base.mass_g * (1.0 + i)}))
    pairs = _pairs(cat, 5.1)
    kept = _beam(cat, pol, REQ, 4, pairs, {}, [], [])
    lightest = min(pairs, key=lambda c: c[0].mass_g)
    assert any(m is lightest[0] for m, _p, _pt in kept)  # the motor as it is: the lightest, and enough for an empty aircraft
    # a load only the copies up to a mass can carry at the floor: the kept light pair is the lightest whose thrust carries it
    prop = lightest[1]
    thrust_g = _rotor_proxy(cat, pol, REQ, lightest[0], prop)[3] / 9.80665 * 1000.0
    twr = pol.min_twr("calm")

    def carries(m, load_g: float) -> bool:
        return thrust_g * pol.thrust_derate * 4 >= twr * (4 * (m.mass_g + (prop.mass_g_each or 0.0)) * AIRFRAME_SHARE + load_g)

    load_kg = (thrust_g * pol.thrust_derate * 4 / twr - 4 * (base.mass_g * 2.5 + (prop.mass_g_each or 0.0)) * AIRFRAME_SHARE) / 1000.0
    loaded = RequirementSet(control_system="radio_fpv", wind="calm", payload_kg=round(load_kg, 3))
    able = [m for m, p, _pt in pairs if p is prop and carries(m, loaded.payload_kg * 1000.0)]
    assert able and len(able) < len({id(m) for m, _p, _pt in pairs})
    kept_loaded = _beam(cat, pol, loaded, 4, pairs, {}, [], [])
    assert min(able, key=lambda m: m.mass_g).id in {m.id for m, _p, _pt in kept_loaded}


def test_a_pinned_size_names_the_motors_no_propeller_pairs_with():
    """A motor that states neither a propeller range nor a test table pairs with nothing; for a pinned size the skip reasons name
    it, and a refusal for a size nothing flies says so instead of quoting a combination that was never an aircraft."""
    cat = synthetic_catalogue()
    m = cat.get("RF-MOT-S1404")
    silent = m.model_copy(update={"id": "RF-MOT-T-SILENT", "mpn": "T-SILENT", "name": "Test-only motor that states no propeller", "thrust_tables": [],
                                  "prop_min_in": None, "prop_max_in": None})
    cat.add_component(silent)
    assert _props_for_motor(cat, silent) == []
    eng = Engine(cat, Policy())
    r = eng.build(RequirementSet(control_system="radio_fpv", prop_size_in=1.6, wind="calm"))
    assert isinstance(r, Refusal) and r.constraint == "catalogue"
    assert "the motor states neither a propeller range nor a test table, so no propeller is paired with it" in r.reason and silent.name in r.reason
