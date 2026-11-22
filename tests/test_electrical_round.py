"""ENG-054 regulators, ENG-055 wiring gauges per run, ENG-064 dual-channel ESCs, ENG-074 regulator proof."""
from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.assembly import Selection
from rotorforge_engine.optimise.search import _escs_for
from rotorforge_engine.outputs import wiring
from rotorforge_engine.schema import Build, ProofState

AUTO = dict(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate")
FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")


def test_computer_on_a_quad_gets_its_own_regulator(engine):
    b = engine.build(RequirementSet(**AUTO))
    assert isinstance(b, Build)
    roles = {p.role for p in b.parts}
    assert "regulator_compute" in roles, roles
    reg = next(p for p in b.proofs if p.interface == "Regulator to compute")
    assert reg.state == ProofState.OK  # ENG-074: input covers the pack, output inside the computer's range, current with headroom
    assert not any(p.interface == "Power for compute" for p in b.proofs)  # no WARN left: the regulator feeds it
    assert any("regulator" in w.lower() for w in b.warnings)


def test_wiring_gauges_follow_the_run_currents(engine, cat, policy):
    req = RequirementSet(**FIBRE)
    b = engine.build(req)
    rows = wiring(b, req, policy, cat)
    pack = rows[0]
    motor = next(r for r in rows if "three phase" in r.carries)
    awg = lambda r: int(r.gauge.split()[0])
    assert awg(pack) <= awg(motor)  # the pack lead is at least as thick (smaller AWG) as a motor lead
    assert pack.current_a and motor.current_a and pack.current_a > motor.current_a
    assert b.performance.motor_max_current_a


def test_dual_channel_esc_counts_three_units_on_a_hexa(cat):
    esc = cat.get("RF-ESC-S60x2HV")
    motor, prop, bat, fc = cat.get("RF-MOT-S6007-160"), cat.get("RF-PRP-S2163"), cat.get("RF-BAT-S12S16000"), cat.get("RF-FC-SPIX6C")
    hexa = Selection(layout="hexa", rotors=6, motor=motor, prop=prop, battery=bat, esc=esc, fc=fc)
    assert hexa.esc_units == 3 and hexa.esc_channels_total == 6
    quad = Selection(layout="quad", rotors=4, motor=motor, prop=prop, battery=bat, esc=esc, fc=fc)
    assert quad.esc_units == 2
    req = RequirementSet(control_system="fibre_human", fibre_length_km=5, payload_kg=1, range_km=3)
    opts = _escs_for(cat, Policy(), req, 6, motor, prop, 44.4, 12)
    assert any(e is not None and e.channels == 2 for e, _ in opts)
    assert not any(e is not None and e.channels == 4 for e, _ in opts)  # a 4-in-1 still cannot drive a hexa


def test_a_pdb_is_proved_against_the_pack(engine):
    """ENG-150: the PDB is picked per candidate for the pack it carries and proved: 'PDB to battery' compares the pack's cells with the
    PDB's cells_max, 'Current to PDB' its continuous rating with the hover current times pdb_cont_margin and with the full-throttle
    current within connector_peak_factor, and its BECs count as rails only when both pass. Both fibre builds carry the 14S 200 A PDB,
    both proofs OK; re-evaluating one with the 6S PDB is refused on 'PDB to battery', naming 12S against 6S."""
    from rotorforge_engine.schema import Refusal

    for cs in ("fibre_human", "fibre_ai_ground"):
        b = engine.build(RequirementSet(**{**FIBRE, "control_system": cs}))
        assert isinstance(b, Build) and b.selection["avionics"]["pdb"] == "RF-PDB-S12S" and b.performance.cells == 12
        proofs = {p.interface: p for p in b.proofs}
        assert proofs["PDB to battery"].state is ProofState.OK and proofs["PDB to battery"].requirement == "12S pack"
        assert proofs["Current to PDB"].state is ProofState.OK and "200 A continuous" in proofs["Current to PDB"].chosen
    r = engine.reevaluate(b, {"pdb": "RF-PDB-S6S"})
    assert isinstance(r, Refusal) and r.constraint == "compatibility: PDB to battery"
    assert "12S" in r.asked and "6S" in r.possible
