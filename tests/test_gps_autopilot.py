"""The GPS autopilot control system and the request's mission equipment (DECISIONS.md section 2), on the synthetic fixture.

`gps_autopilot`: an ArduPilot or PX4 autopilot that flies on GPS, supervised over a radio link. It carries a GPS, a receiver and
its handset; its controller never lists Betaflight alone; its video is optional and `video_system: none` leaves it out; its radio
links are proved at the farthest point; a release is fitted when the cargo is left at the far end. Mission equipment the catalogue
does not hold is the user's figure: aircraft mass that is never released, its draw in the pack power, its supply UNVERIFIED."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.assembly import EQUIPMENT_ITEM
from rotorforge_engine.outputs.evidence import evidence_bundle
from rotorforge_engine.outputs.firmware import ardupilot_params, px4_params
from rotorforge_engine.physics.performance import drag_area_m2
from rotorforge_engine.schema import Build, Category, ProofState, Refusal

SURVEY = dict(control_system="gps_autopilot", equipment_kg=0.8, equipment_w=12, endurance_min=20, range_km=2, wind="moderate")


def _roles(b: Build) -> dict[str, str]:
    return {p.role: p.component_id for p in b.parts}


def test_the_request_reads_a_gps_autopilot_as_a_round_trip_on_gps():
    req = RequirementSet(control_system="gps_autopilot")
    assert req.mission_class.value == "autonomous" and req.one_way is False
    assert req.carries_gps() and req.flies_autopilot() and not req.needs_gps
    assert not RequirementSet(control_system="radio_fpv").carries_gps() and RequirementSet(control_system="radio_fpv", needs_gps=True).carries_gps()
    assert RequirementSet(control_system="gps_autopilot", video_system="none").video_system.value == "none"
    for other in ("radio_fpv", "fibre_human", "autonomous_onboard"):
        with pytest.raises(ValidationError, match="video_system none is for a GPS autopilot aircraft"):
            RequirementSet(control_system=other, video_system="none")


def test_a_gps_autopilot_build_carries_gps_link_and_an_autopilot_controller(engine):
    b = engine.build(RequirementSet(**SURVEY))
    assert isinstance(b, Build)
    roles = _roles(b)
    assert {"gps", "receiver", "radio"} <= set(roles) and "compute" not in roles and "release" not in roles
    assert b.firmware == "ardupilot"
    fc = engine.cat.get(roles.get("flight_controller") or roles["stack"])
    listed = [f.lower() for f in getattr(fc, "firmware_support", [])]
    assert "ardupilot" in listed or "px4" in listed, "a controller that lists the autopilot firmware is taken before one that lists none"
    assert roles["flight_controller"] != "RF-FC-SF405", "a Betaflight and INAV board flies no GPS autopilot"
    # its radio links are proved at the farthest point, as on radio FPV
    link = next(p for p in b.proofs if p.interface == "Control link range")
    fpv = engine.build(RequirementSet(control_system="radio_fpv", range_km=2, wind="moderate"))
    assert "2 km" in link.requirement and link.state == next(p for p in fpv.proofs if p.interface == "Control link range").state
    # video is optional: fitted here because the fixture pairs a transmitter, a camera and goggles
    assert {"vtx", "camera"} <= set(roles)
    bare = engine.build(RequirementSet(**{**SURVEY, "video_system": "none"}))
    assert isinstance(bare, Build) and not {"vtx", "camera", "antenna", "goggles"} & set(_roles(bare))
    assert any(w.startswith("video: none asked") for w in bare.warnings)


def test_a_gps_autopilot_without_a_gps_in_the_catalogue_is_refused_naming_it():
    cat = synthetic_catalogue()
    for g in list(cat.of(Category.GPS)):
        cat.remove_component(g.id)
    r = Engine(cat, Policy()).build(RequirementSet(**SURVEY))
    assert isinstance(r, Refusal) and r.constraint == "catalogue" and r.asked == "A GPS autopilot build"
    assert "The catalogue has no GPS" in r.reason and "add GPS to the catalogue" in r.what_to_relax


def test_a_release_is_fitted_only_when_the_cargo_is_left_at_the_far_end(engine):
    home = RequirementSet(control_system="gps_autopilot", payload_kg=1, range_km=3, wind="moderate")
    carried = engine.build(home)
    dropped = engine.build(RequirementSet(control_system="gps_autopilot", payload_kg=1, range_km=3, wind="moderate", return_empty=True))
    assert isinstance(carried, Build) and isinstance(dropped, Build)
    assert "release" not in _roles(carried) and "release" in _roles(dropped)
    both_ways = engine.reevaluate(dropped, {}, req=home)  # the same aircraft carrying the cargo home
    assert isinstance(both_ways, Build) and dropped.performance.range_km > both_ways.performance.range_km  # the return leg flies empty


def test_the_firmware_returns_to_launch_on_gps(engine):
    req = RequirementSet(**SURVEY)
    b = engine.build(req)
    assert isinstance(b, Build)
    ap = ardupilot_params(b, req, engine.cat, engine.policy)
    assert (ap["FS_THR_ENABLE"], ap["FS_GCS_ENABLE"], ap["BATT_FS_LOW_ACT"], ap["FENCE_ENABLE"]) == (1, 1, 2, 1) and "EK3_SRC1_POSXY" not in ap
    px = px4_params(b, req, engine.cat, engine.policy)
    assert (px["NAV_RCL_ACT"], px["NAV_DLL_ACT"], px["COM_ARM_WO_GPS"]) == (2, 2, 0)
    fpv = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    assert px4_params(engine.build(fpv), fpv, engine.cat, engine.policy)["COM_ARM_WO_GPS"] == 1


def test_mission_equipment_is_aircraft_mass_power_and_drag_as_the_request_states(engine):
    """`equipment_kg` is a line of the mass table with the request as its provenance, part of the empty mass and never cargo;
    `equipment_w` is in the hover power; its supply is UNVERIFIED (no record states its input range); with no draw there is no such
    proof. The drag area counts it as a body under the airframe, as it counts cargo."""
    with_eq = engine.build(RequirementSet(**SURVEY))
    assert isinstance(with_eq, Build)
    line = next(m for m in with_eq.mass_table if m.item == EQUIPMENT_ITEM)
    assert (line.mass_g, line.provenance) == (800.0, "request")
    p = with_eq.performance
    assert p.cargo_g == 0 and p.auw_g == pytest.approx(p.empty_g) and p.empty_g == pytest.approx(sum(m.mass_g for m in with_eq.mass_table))
    supply = next(x for x in with_eq.proofs if x.interface == "Supply for the mission equipment")
    assert supply.state == ProofState.UNVERIFIED and supply.requirement == "12 W, as stated in the request"
    # the same aircraft without the draw hovers on less power, by the equipment's own watts
    cold = engine.reevaluate(with_eq, {}, req=RequirementSet(**{**SURVEY, "equipment_w": 0}))
    assert isinstance(cold, Build) and cold.selection == with_eq.selection
    assert p.hover_power_w - cold.performance.hover_power_w == pytest.approx(12.0, abs=1e-6)
    assert "Supply for the mission equipment" not in {x.interface for x in cold.proofs}
    pol = engine.policy
    side = (0.8 / pol.cargo_density_kg_m3) ** (1.0 / 3.0)
    assert drag_area_m2(pol, 500.0, 0.0, None, 800.0) - drag_area_m2(pol, 500.0, 0.0, None) == pytest.approx(pol.cd_cargo * side * side)
    # the evidence explains the line as the request's figure, and nothing is left unexplained
    bundle = evidence_bundle(with_eq, engine.cat, engine.policy, RequirementSet(**SURVEY))
    row = next(m for m in bundle["build"]["mass_table"] if m["item"] == EQUIPMENT_ITEM)
    assert row["formula_equal"] is True and row["inputs"] == ["requirement.equipment_kg"]
    assert bundle["unexplained"] == [] and bundle["not_reproduced"] == []


def test_equipment_counts_on_every_control_system(engine):
    """An action camera on an FPV quad: 150 g carried, drawing nothing from the pack."""
    plain = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    cam = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", equipment_kg=0.15))
    assert isinstance(plain, Build) and isinstance(cam, Build)
    assert next(m.mass_g for m in cam.mass_table if m.item == EQUIPMENT_ITEM) == 150.0
    assert "Supply for the mission equipment" not in {x.interface for x in cam.proofs}
