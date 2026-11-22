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


# ----------------------------------------------------------------------------- ENG-151: supply voltage across the charge window
def _battery(chemistry: str, cells: int, **kw):
    from rotorforge_engine.schema import Battery, Category

    return Battery(id=f"RF-BAT-T{cells}{chemistry}", category=Category.BATTERY, brand="Test", mpn=f"T{cells}{chemistry}", name=f"Test {cells}S {chemistry}",
                   chemistry=chemistry, cells=cells, capacity_mah=5000, mass_g=600, **kw)


def test_the_pack_window_runs_from_empty_to_full_by_the_record_or_the_chemistry():
    """One helper gives a pack's window: cells x the record's empty and full cell voltages, else the chemistry's OCV curve at empty
    and full charge (policy ocv_per_cell). A 12S LiHV pack reads 52.2 V full, so a regulator rated to 51 V in is refused on it."""
    from rotorforge_engine.electrical import pack_window, range_holds

    pol = Policy()
    lo, hi = pack_window(_battery("lihv", 12), pol)
    assert hi == round(12 * pol.ocv_per_cell["lihv"][-1][1], 6) == 52.2 and lo == round(12 * pol.ocv_per_cell["lihv"][0][1], 6)
    assert pack_window(_battery("liion", 6, v_min_per_cell=2.8, v_max_per_cell=4.2), pol) == (16.8, 25.2)  # the record's own figures
    assert range_holds(lo, hi, 10.0, 51.0) is False and range_holds(lo, hi, 10.0, 60.0) is True
    assert range_holds(lo, hi, 10.0, None) is None and range_holds(lo, hi, 60.0, None) is False  # a missing bound decides nothing on its side


def test_supplies_compare_exactly_and_a_missing_bound_is_unverified():
    """A rail feeds a load only inside its stated range, exactly (a 5.8 V output never feeds a 5.5 V maximum); a 7 to 20 V computer on
    5S (21.0 V full) needs its own supply; a load stating no range is fed by nothing the engine can prove."""
    from rotorforge_engine.electrical import RailLoad, pack_window, rail_assignment

    pol = Policy()
    win = pack_window(_battery("lipo", 5), pol)
    assert win == (16.5, 21.0)
    five = RailLoad("receiver", "a 4.5 to 5.5 V receiver", 0.5, 4.5, 5.5, None)
    rails, served, unmet, unproved = rail_assignment([five], [(5.8, 3.0)], win, 5)
    assert rails == {} and served == [] and unmet == [five] and unproved == []
    rails, served, _, _ = rail_assignment([five], [(5.0, 3.0), (5.8, 3.0)], win, 5)
    assert rails == {5.0: 0.5} and served == [five]
    computer = RailLoad("compute", "a 7 to 20 V computer", 15.0, 7.0, 20.0, None)
    _, served, unmet, _ = rail_assignment([computer], [], win, 5)
    assert served == [] and unmet == [computer]
    silent = RailLoad("camera", "a camera stating no input range", 1.0, None, None, None)
    _, served, unmet, unproved = rail_assignment([silent], [(5.0, 3.0)], win, 5)
    assert served == [] and unmet == [] and unproved == [silent]


def test_builds_carry_the_supply_proofs():
    """In builds: the onboard computer stating 7 V and no maximum builds with its supply UNVERIFIED on the missing side (never a
    TypeError); a VTX stating no supply figure is UNVERIFIED, never fed from the pack unproved; a VTX inside the pack's window is OK."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
    from synthetic_catalogue import synthetic_catalogue

    from rotorforge_engine import Engine

    cat = synthetic_catalogue()
    comp = cat.get("RF-CMP-SORIN")
    comp.input_v_max = None
    comp.provenance.pop("input_v_max", None)
    b = Engine(cat, Policy()).build(RequirementSet(**AUTO))
    assert isinstance(b, Build)
    supply = next(p for p in b.proofs if p.interface in ("Regulator to compute", "Supply for the onboard computer"))
    assert supply.state is ProofState.UNVERIFIED and "no maximum" in supply.requirement
    five = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    ok = Engine(synthetic_catalogue(), Policy()).build(five)
    assert isinstance(ok, Build)
    vtx_id = ok.selection["avionics"].get("vtx")
    assert vtx_id is not None and next(p for p in ok.proofs if p.interface == "Supply for the video transmitter").state is ProofState.OK
    bare = synthetic_catalogue()
    vtx = bare.get(vtx_id)
    for f in ("input_v_min", "input_v_max", "cells_max"):
        setattr(vtx, f, None)
        vtx.provenance.pop(f, None)
    b = Engine(bare, Policy()).build(five)
    assert isinstance(b, Build)
    assert next(p for p in b.proofs if p.interface == "Supply for the video transmitter").state is ProofState.UNVERIFIED
