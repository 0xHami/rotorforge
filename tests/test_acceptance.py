"""Acceptance tests: the six aircraft, the contractor's seven requests, and refusals.

They run on the SYNTHETIC fixture catalogue, so they prove the engine's behaviour, not
any real part. The expectations are written in terms of class (layout, prop class,
cells, refusal constraint) rather than exact numbers.
"""

from rotorforge_engine import RequirementSet
from rotorforge_engine.schema import Build, ProofState, Refusal


def _ok(b: Build):
    assert isinstance(b, Build), getattr(b, "reason", b)
    assert not any(p.state == ProofState.FAIL for p in b.proofs)
    assert all(c["ok"] for c in b.requirement_checks)
    return b


# --- the six aircraft --------------------------------------------------------------
def test_3_inch_trainer(engine):
    b = _ok(engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=3, wind="calm")))
    assert b.layout == "quad" and b.performance.prop_in == 3 and b.performance.cells == 4
    assert b.firmware == "betaflight"
    assert {p.role for p in b.parts} >= {"frame", "motor", "propeller", "battery", "receiver", "vtx", "camera"}
    assert any(p.bucket == "ground_kit" for p in b.parts)


def test_5_inch_trainer_cheapest_is_6s_quad(engine):
    b = _ok(engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap")))
    assert b.layout == "quad" and abs(b.performance.prop_in - 5.1) < 0.2
    assert b.performance.twr_derated > 3  # a trainer is overpowered by design
    assert b.cost_aircraft_usd < 400


def test_7_inch_long_range(engine):
    b = _ok(engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=10)))
    assert b.layout == "quad" and b.performance.prop_in == 7 and b.performance.cells == 6
    assert b.performance.range_km >= 10


def test_fibre_human_3kg_10km(engine):
    b = _ok(engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")))
    assert b.layout == "hexa" and b.performance.prop_in >= 21 and b.performance.cells == 12
    assert b.performance.twr_derated >= 2.1 and b.performance.range_km >= 10
    assert b.firmware == "ardupilot"
    roles = {p.role for p in b.parts}
    assert {"fibre_kit", "release", "receiver", "camera"} <= roles
    assert "radio" in roles and "monitor" in roles  # ground kit
    assert b.performance.cargo_g == 3000


def test_fibre_ai_ground_same_aircraft_different_ground_kit(engine):
    h = _ok(engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10)))
    a = _ok(engine.build(RequirementSet(control_system="fibre_ai_ground", payload_kg=3, range_km=10, fibre_length_km=10)))
    air_h = sorted(p.component_id for p in h.parts if p.bucket == "aircraft")
    air_a = sorted(p.component_id for p in a.parts if p.bucket == "aircraft")
    assert air_h == air_a
    # the AI ground station is custom and not modelled (DECISIONS.md section 2): no ground computer, input bridge or monitor is picked
    assert not any(p.role in ("ground_computer", "input_bridge", "monitor") for p in a.parts) and any(p.role == "monitor" for p in h.parts)
    assert any(p.role == "radio" for p in a.parts)  # the robot holds the handset
    assert a.cost_ground_kit_usd < h.cost_ground_kit_usd


def test_autonomous_model3_small_platform(engine):
    b = _ok(engine.build(RequirementSet(control_system="autonomous_onboard", payload_kg=0, range_km=1, endurance_min=15, wind="moderate")))
    assert 5 <= b.performance.prop_in <= 10
    assert b.firmware == "ardupilot"
    roles = {p.role for p in b.parts}
    assert {"compute", "cam_down", "cam_fwd", "rangefinder", "optical_flow"} <= roles
    assert not any(r in roles for r in ("vtx", "fibre_kit", "gps"))
    assert b.performance.hover_min >= 15
    # the computer's draw is counted
    assert any("MAVLink" in p.interface or "Onboard computer" in p.interface for p in b.proofs)


# --- the contractor's requests -----------------------------------------------------
def test_autonomous_2kg_12km_refused_on_range_with_a_number(engine):
    # the contractor's request: on this fixture the engine either refuses on range with the possible number, or builds and
    # shows the range-optimal speed it chose (ENG-033) with the range it reaches; it never returns a build short of 12 km
    free = engine.build(RequirementSet(control_system="autonomous_onboard", payload_kg=2, range_km=12, wind="moderate"))
    if isinstance(free, Build):
        assert free.performance.cruise_speed_origin == "range-optimal" and free.performance.range_km >= 12
    else:
        assert free.constraint in ("range", "payload_and_range") and "km" in free.possible and free.nearest_feasible is not None
    # the same cargo over 20 km is beyond every lifter in the catalogue: refused with a number and a nearest build
    r = engine.build(RequirementSet(control_system="autonomous_onboard", payload_kg=2, range_km=20, wind="moderate", cruise_speed_kmh=25))
    assert isinstance(r, Refusal) and r.constraint in ("range", "payload_and_range")
    assert "km" in r.possible and r.nearest_feasible is not None


def test_fibre_5kg_15km_refused_with_nearest(engine):
    r = engine.build(RequirementSet(control_system="fibre_human", payload_kg=5, range_km=15, fibre_length_km=20, wind="moderate"))
    assert isinstance(r, Refusal) and r.constraint in ("range", "payload", "payload_and_range")
    assert r.nearest_feasible is not None and r.what_to_relax


def test_3_inch_cannot_carry_a_kilo(engine):
    r = engine.build(RequirementSet(control_system="radio_fpv", payload_kg=1, prop_size_in=3, wind="calm"))
    assert isinstance(r, Refusal) and r.constraint == "payload"
    assert "kg" in r.possible


def test_strong_wind_demands_more_thrust(engine):
    calm = engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=8, fibre_length_km=10, wind="calm"))
    strong = engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=8, fibre_length_km=10, wind="strong"))
    assert isinstance(calm, Build)
    # refused on the payload, or on the range the aircraft that lift it can fly (their nearest names the shortfall), else built with the thrust
    assert (isinstance(strong, Refusal) and strong.constraint in ("payload", "payload_and_range", "range")) or strong.performance.twr_derated >= 2.5
    if isinstance(strong, Refusal) and strong.constraint == "range":
        assert "lifts the payload" in strong.possible  # the range named is the most any combination that lifts the cargo flies


def test_impossible_demand_is_refused_not_built(engine):
    r = engine.build(RequirementSet(control_system="radio_fpv", payload_kg=5, prop_size_in=3))
    assert isinstance(r, Refusal) and r.constraint == "payload"


def test_budget_is_a_hard_constraint(engine):
    r = engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, budget_usd=800))
    assert isinstance(r, Refusal) and r.constraint == "budget"
    assert "$" in r.possible


def test_missing_fields_are_asked_for(engine):
    r = engine.build(RequirementSet(control_system="fibre_human", payload_kg=3))
    assert isinstance(r, Refusal) and r.constraint == "inputs"
    assert "fibre_length_km" in r.missing_fields


def test_motor_out_tolerance_forces_hexa(engine):
    b = _ok(engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, motor_out_tolerance=True, wind="calm")))
    assert b.layout == "hexa" and b.performance.rotors == 6
    assert any(p.interface == "ESC channels" and p.state == ProofState.OK for p in b.proofs)


def test_feasibility_envelope_on_partial_inputs(engine):
    env = engine.feasibility(RequirementSet(control_system="fibre_human", payload_kg=3, fibre_length_km=10))
    assert env.max_payload_g and env.max_payload_g > 3000
    assert env.max_range_km and env.feasible_layouts
    env0 = engine.feasibility(RequirementSet())
    assert env0.missing_fields == ["control_system"]


def test_every_number_has_a_source_or_is_labelled_policy(engine):
    b = _ok(engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")))
    assert {m.provenance for m in b.mass_table} <= {"spec", "policy"}
    assert b.confidence.samples >= 1000


def test_altitude_and_heat_reduce_margin(engine):
    sea = _ok(engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=8, fibre_length_km=10, wind="calm")))
    high = engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=8, fibre_length_km=10, wind="calm", altitude_m=2500, temperature_c=38))
    if isinstance(high, Build):
        assert high.performance.twr_derated < sea.performance.twr_derated or high.performance.range_km < sea.performance.range_km
    else:
        assert high.constraint in ("payload", "range", "payload_and_range")
