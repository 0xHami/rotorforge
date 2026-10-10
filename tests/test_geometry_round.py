"""ENG-041 centre of gravity, ENG-042 cargo bay and landing gear, ENG-043 footprint and folded dimensions."""
from rotorforge_engine import RequirementSet
from rotorforge_engine.geometry import CGItem, estimate_cg
from rotorforge_engine.schema import Build, CargoDims, ProofState, Refusal

FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
HEXA21 = dict(control_system="fibre_human", payload_kg=2, range_km=8, fibre_length_km=10, wind="calm", layout="hexa", prop_size_in=21)


def test_cg_estimate_is_on_the_result_and_the_proof_passes(engine):
    b = engine.build(RequirementSet(**FIBRE))
    assert isinstance(b, Build)
    assert b.performance.cg_offset_mm_full is not None and b.performance.cg_offset_mm_empty is not None
    cg = next(p for p in b.proofs if p.interface == "Centre of gravity")
    assert cg.state == ProofState.OK  # spool aft, cargo below: inside the envelope with the policy placement


def test_cg_outside_the_envelope_says_how_far_to_move_the_pack():
    r = estimate_cg(1000.0, [CGItem("airframe", 4000, 0.0), CGItem("pack", 3000, 0.0), CGItem("spool", 2000, 600.0, True, False)], 0.10)  # 133 mm vs a 100 mm envelope
    assert not r.inside and r.x_takeoff_mm > r.envelope_mm
    assert r.pack_shift_to_centre_mm < 0  # move the pack forward to balance an aft spool
    assert r.x_end_mm == 0.0  # the spool is paid out by the end of the mission
    assert r.notes and "move the pack" in r.notes[0]


def test_cargo_too_tall_for_the_landing_gear_fails(engine):
    ok = engine.build(RequirementSet(**HEXA21, cargo_dims=CargoDims(l_mm=300, w_mm=200, h_mm=200)))
    tall = engine.build(RequirementSet(**HEXA21, cargo_dims=CargoDims(l_mm=300, w_mm=200, h_mm=400)))
    assert isinstance(ok, Build)
    assert any(p.interface == "Cargo height to landing gear" and p.state == ProofState.OK for p in ok.proofs)
    assert any(p.interface == "Cargo to payload bay" for p in ok.proofs)
    assert isinstance(tall, Refusal) and "Cargo height" in tall.constraint


def test_footprint_and_folded_dims_are_reported(engine):
    b = engine.build(RequirementSet(**HEXA21))
    assert isinstance(b, Build)
    p = b.performance
    assert p.overall_diameter_mm is not None and abs(p.overall_diameter_mm - (p.wheelbase_mm + p.prop_in * 25.4)) < 1e-6
    frame = next(x for x in b.parts if x.role == "frame")
    if frame.component_id == "RF-FRM-S22H":
        assert p.footprint_folded_mm == [700, 400, 350]
    else:
        assert p.footprint_folded_mm is None or len(p.footprint_folded_mm) == 3
