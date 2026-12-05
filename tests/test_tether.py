"""A tethered aircraft flies on ground power (DECISIONS.md section 2). `tether_m`, `tether_g_per_m` and `tether_power_w` are the
request's figures for a tether system the catalogue does not hold. The aircraft lifts the whole cable at full height; its hover
must fit inside the policy's share of the tether's power, and then the flight time is the ground supply's; the pack is the
reserve that brings it down. The cable's drag in wind and the airborne unit's output to the pack are UNVERIFIED."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.assembly import TETHER_ITEM
from rotorforge_engine.outputs.evidence import evidence_bundle
from rotorforge_engine.outputs.firmware import ardupilot_params
from rotorforge_engine.outputs.guide import guide_markdown
from rotorforge_engine.schema import Build, ProofState, Refusal

WATCH = dict(control_system="gps_autopilot", equipment_kg=1.0, equipment_w=20, endurance_min=480, wind="moderate",
             tether_m=80, tether_g_per_m=12, tether_power_w=1500)


def test_a_tether_is_its_three_figures_and_holds_the_aircraft_over_one_point():
    req = RequirementSet(**WATCH)
    assert req.tethered() and req.missing_fields() == [] and not RequirementSet(control_system="gps_autopilot").tethered()
    part = RequirementSet(control_system="gps_autopilot", tether_m=80)
    assert part.missing_fields() == ["tether_g_per_m", "tether_power_w"]  # all three or none
    assert RequirementSet(control_system="gps_autopilot", tether_power_w=1500).missing_fields() == ["tether_m", "tether_g_per_m"]
    with pytest.raises(ValidationError, match="a fibre aircraft takes no tether"):
        RequirementSet(control_system="fibre_human", fibre_length_km=5, tether_m=80, tether_g_per_m=12, tether_power_w=1500)
    with pytest.raises(ValidationError, match="a tethered aircraft is not one way"):
        RequirementSet(**WATCH, one_way=True)
    with pytest.raises(ValidationError, match="reaches no farther than its tether: range_km 1 km is beyond tether_m 80 m"):
        RequirementSet(**WATCH, range_km=1)
    assert RequirementSet(**WATCH, range_km=0.05).range_km == 0.05


def test_a_tethered_build_hovers_on_ground_power_with_its_pack_as_the_reserve(engine):
    req = RequirementSet(**WATCH)
    b = engine.build(req)
    assert isinstance(b, Build) and b.performance.tethered
    line = next(m for m in b.mass_table if m.item == TETHER_ITEM)
    assert (line.mass_g, line.provenance) == (80 * 12.0, "request")  # the whole cable, at full height
    checks = {k["check"]: k for k in b.requirement_checks}
    assert "endurance" not in checks and "range" not in checks  # the ground supply and the tether set them
    power, reserve = checks["tether_power"], checks["tether_reserve"]
    assert power["ok"] and power["asked"] == "hover within 80 % of the tether's 1500 W" and power["got"] == f"{b.performance.hover_power_w:.0f} W at hover"
    assert b.performance.hover_power_w <= 0.8 * 1500
    assert reserve["ok"] and reserve["asked"] == "3 min of hover on the pack alone" and b.performance.hover_min >= 3.0
    assert {"tether_power", "tether_reserve"} <= set(b.confidence.pass_fraction_by_check) and "endurance" not in b.confidence.pass_fraction_by_check
    note = next(w for w in b.warnings if w.startswith("tethered: the flight time is the ground supply's"))
    assert f"the hover draws {b.performance.hover_power_w:.0f} W of the tether's 1500 W" in note and "the reserve to come down and land" in note
    proofs = {p.interface: p for p in b.proofs}
    assert proofs["Tether drag in wind"].state == ProofState.UNVERIFIED and proofs["Tether supply to the pack"].state == ProofState.UNVERIFIED
    assert proofs["Tether supply to the pack"].requirement == "1500 W continuous at the aircraft, as stated in the request"
    assert ardupilot_params(b, req, engine.cat, engine.policy)["BATT_FS_LOW_ACT"] == 1  # the ground power has failed: land where it hangs
    assert "Tether (80 m, 12 g/m, 1500 W, as stated in the request)" in guide_markdown(b, req, engine.policy, engine.cat)
    bundle = evidence_bundle(b, engine.cat, engine.policy, req)
    assert bundle["unexplained"] == [] and bundle["not_reproduced"] == []
    row = next(m for m in bundle["build"]["mass_table"] if m["item"] == TETHER_ITEM)
    assert row["formula_equal"] is True and row["inputs"] == ["requirement.tether_m", "requirement.tether_g_per_m"]
    # the same aircraft cut loose weighs the cable less, and eight hours on its own pack is no mission any pack flies
    free = {k: v for k, v in WATCH.items() if not k.startswith("tether_")}
    loose = engine.reevaluate(b, {}, req=RequirementSet(**{**free, "endurance_min": None}))
    assert isinstance(loose, Build) and b.performance.auw_g - loose.performance.auw_g == pytest.approx(960.0)
    alone = engine.build(RequirementSet(**free))
    assert isinstance(alone, Refusal) and alone.constraint in ("endurance", "payload", "payload_and_range")  # no pack flies eight hours


def test_a_tether_too_weak_for_the_hover_is_refused_with_the_least_power_that_hovers(engine):
    r = engine.build(RequirementSet(**{**WATCH, "tether_power_w": 150}))
    assert isinstance(r, Refusal) and r.constraint == "tether_power"
    assert r.asked == "hover within 80 % of the tether's 150 W, carrying 0 kg cargo and 1 kg of mission equipment on 80 m of tether (0.96 kg)"
    assert r.possible.endswith("W is the least any combination that lifts it hovers on") and float(r.possible.split(" W")[0]) > 120.0
    assert r.what_to_relax[0] == "tether_power_w" and r.nearest_feasible is not None


def test_the_tether_margins_are_the_users_to_change(engine):
    pol = Policy()
    assert (pol.tether_power_fraction, pol.tether_reserve_min) == (0.8, 3.0)
    assert {"tether_power_fraction", "tether_reserve_min"} <= set(pol.user_adjustable)
    b = engine.build(RequirementSet(**WATCH, margin_overrides={"tether_power_fraction": 0.6, "tether_reserve_min": 5}))
    assert isinstance(b, Build)
    checks = {k["check"]: k for k in b.requirement_checks}
    assert checks["tether_power"]["asked"] == "hover within 60 % of the tether's 1500 W" and checks["tether_reserve"]["asked"] == "5 min of hover on the pack alone"
    assert b.performance.hover_power_w <= 0.6 * 1500 and b.performance.hover_min >= 5.0


def test_a_payload_refusal_counts_the_equipment_the_request_states(engine):
    """A request whose mission equipment no catalogue aircraft lifts: the refusal states the cargo and the equipment asked and what
    the best combination lifts of them together, never '0 kg'."""
    r = engine.build(RequirementSet(control_system="gps_autopilot", equipment_kg=60, endurance_min=5, wind="moderate"))
    assert isinstance(r, Refusal) and r.constraint == "payload"
    assert r.asked.startswith("0 kg cargo and 60 kg of mission equipment at thrust-to-weight")
    assert "kg of cargo, mission equipment and tether together is the most any catalogue combination lifts" in r.possible
    assert 0.0 < float(r.possible.split(" kg")[0]) < 60.0 and "equipment_kg" in r.what_to_relax
