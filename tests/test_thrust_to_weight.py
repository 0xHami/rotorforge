"""ENG-168: a request states the thrust-to-weight the aircraft is flown for (DECISIONS.md section 5). It is the published static
thrust over the take-off weight, a requirement with no upper limit: the build's thrust floor is the greater of the wind's and this
figure after the derate, and a figure no combination reaches is refused with the highest one any combination reaches."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from rotorforge_engine import RequirementSet
from rotorforge_engine import margins as margins_mod
from rotorforge_engine.schema import Build, Refusal

BASE = dict(control_system="radio_fpv", prop_size_in=5, endurance_min=3, range_km=0.4, wind="calm")


def test_the_requests_thrust_to_weight_is_the_floor_when_it_is_above_the_winds(engine, policy):
    plain = engine.build(RequirementSet(**BASE))
    assert isinstance(plain, Build)
    pol = engine.effective_policy(RequirementSet(**BASE))
    wind_floor = pol.min_twr("calm")
    # a figure the wind's floor already covers changes nothing
    low = wind_floor / pol.thrust_derate * 0.9
    same = engine.build(RequirementSet(**BASE, thrust_to_weight=low))
    assert isinstance(same, Build) and same.selection == plain.selection
    assert margins_mod.thrust_floor(RequirementSet(**BASE, thrust_to_weight=low), pol) == wind_floor
    # a figure above it is the floor: on published thrust the build reaches it, and every reader says where the floor came from
    asked = round(plain.performance.twr_published * 0.95, 2)
    assert asked * pol.thrust_derate > wind_floor, "the fixture's 5 in build makes more thrust than the wind asks"
    req = RequirementSet(**BASE, thrust_to_weight=asked)
    assert margins_mod.thrust_floor(req, pol) == pytest.approx(asked * pol.thrust_derate)
    b = engine.build(req)
    assert isinstance(b, Build) and b.performance.twr_published >= asked
    check = next(c for c in b.requirement_checks if c["check"] == "thrust_to_weight")
    assert check["ok"] and check["asked"] == f"{asked * pol.thrust_derate:.2f} (the request's {asked:g} on published thrust)"
    assert b.margins.derived["hover_floor"] == pytest.approx(asked * pol.thrust_derate)
    assert b.margins.derived["hover_floor_origin"].startswith(f"the request's thrust-to-weight {asked:g} on published thrust")
    assert any(f"the request's thrust-to-weight {asked:g} on published thrust" in n for n in b.performance.notes)


def test_a_thrust_to_weight_no_combination_reaches_is_refused_with_the_highest_one(engine, policy):
    """No upper limit on the figure: 60 is a valid request, refused on thrust-to-weight with the highest published figure any
    combination reaches and the build that reaches it. Asking that figure builds."""
    req = RequirementSet(**BASE, thrust_to_weight=60)
    r = engine.build(req)
    assert isinstance(r, Refusal) and r.constraint == "thrust_to_weight"
    pol = engine.effective_policy(req)
    assert r.asked == f"thrust-to-weight 60 on published thrust ({60 * pol.thrust_derate:.2f} after the derate)"
    top = float(r.possible.split(" ", 1)[0])
    assert 1.0 < top < 60 and "is the highest any catalogue combination reaches (quad, " in r.possible and r.possible.endswith("after the derate")
    assert r.what_to_relax[0] == "thrust_to_weight" and "prop_size_in (pinned to 5 in)" in r.what_to_relax
    assert r.nearest_feasible is not None and r.margins.derived["hover_floor"] == pytest.approx(60 * pol.thrust_derate)
    reached = engine.build(RequirementSet(**BASE, thrust_to_weight=round(top * 0.9, 2)))
    assert isinstance(reached, Build) and reached.performance.twr_published >= top * 0.9
    # cargo and mission equipment are named in what was asked and in what to relax
    loaded = engine.build(RequirementSet(**{**BASE, "payload_kg": 0.2, "equipment_kg": 0.1}, thrust_to_weight=60))
    assert isinstance(loaded, Refusal) and loaded.constraint == "thrust_to_weight" and "carrying 0.2 kg" in loaded.asked
    assert {"thrust_to_weight", "payload", "equipment_kg"} <= set(loaded.what_to_relax)


def test_the_figure_holds_on_a_transit_mission_and_is_a_positive_number(engine, policy):
    """A transit mission is held to the take-off floor instead of the wind's; the thrust-to-weight the request is flown for still
    holds. Zero and negative figures are no thrust-to-weight."""
    transit = dict(control_system="fibre_human", payload_kg=1, range_km=5, fibre_length_km=5, wind="moderate", precision_landing=False, hover_share=0.05)
    pol = engine.effective_policy(RequirementSet(**transit))
    relaxed = margins_mod.derive(RequirementSet(**transit), pol)
    assert relaxed.hover_floor == pol.min_twr_transit < pol.min_twr("moderate") and "transit" in relaxed.hover_floor_origin
    held = margins_mod.derive(RequirementSet(**transit, thrust_to_weight=4), pol)
    assert held.hover_floor == pytest.approx(4 * pol.thrust_derate) and "above the" in held.hover_floor_origin and "transit mission" in held.hover_floor_origin
    for bad in (0, -2):
        with pytest.raises(ValidationError):
            RequirementSet(**BASE, thrust_to_weight=bad)


def test_the_evidence_of_a_build_and_of_a_refusal_names_the_requests_thrust_to_weight(engine, cat, policy):
    """The evidence bundle explains every number: with the request's thrust-to-weight as the floor it says so on the derived hover
    floor, for the build and for the refusal alike, and leaves nothing unexplained."""
    from rotorforge_engine.outputs import evidence as ev

    plain = engine.build(RequirementSet(**BASE))
    asked = round(plain.performance.twr_published * 0.95, 2)
    for ttw, kind in ((asked, Build), (60, Refusal)):
        req = RequirementSet(**BASE, thrust_to_weight=ttw)
        result = engine.build(req)
        assert isinstance(result, kind)
        bundle = ev.evidence_bundle(result, cat, policy, req)
        text = ev.to_markdown(bundle)
        assert "Requirement thrust_to_weight (published static thrust over take-off weight) times policy thrust_derate" in text
        assert f"the request's thrust-to-weight {ttw:g} on published thrust" in text
