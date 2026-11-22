"""An ESC's channel count is never assumed (CLAUDE.md section 2, rule 5): the schema holds no default count, an ESC record whose page
states none is held at promote as missing the field (never 'unsourced' for a count nobody filed), the search plans no standalone ESC
without one, and a stack whose ESC states none proves its channels UNVERIFIED, as a flight controller without an output count proves
its outputs UNVERIFIED: an unknown count never passes."""
import pytest

from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.assembly import Selection, assemble
from rotorforge_engine.catalog.ingest.promote import gate
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.compat.rules import proofs
from rotorforge_engine.optimise.search import _escs_for
from rotorforge_engine.physics import air_density
from rotorforge_engine.schema import ProofState
from rotorforge_engine.schema.components import ESC, parse_component
from rotorforge_engine.schema.provenance import PublisherClass

SRC = "src-test000001"
PUB = {SRC: PublisherClass.MANUFACTURER}


def _prov(*fields: str) -> dict:
    return {f: {"source_id": SRC, "derivation": "parsed_html", "retrieved_at": "2026-11-07"} for f in fields}


def test_an_esc_without_a_stated_count_has_none_and_is_held_as_missing_it():
    rec = {"id": "RF-ESC-TEST0002", "category": "esc", "brand": "Synthetic", "mpn": "E40", "name": "Synthetic 40 A ESC", "cont_current_a": 40.0,
           "mass_g": 30.0, "provenance": _prov("cont_current_a", "mass_g")}
    esc = parse_component(rec)
    assert isinstance(esc, ESC) and esc.channels is None and "channels" not in esc.spec_fields() and esc.unsourced_fields(PUB) == []
    assert gate(rec, PUB)[1] == ["missing required field 'channels'"]
    stated = {**rec, "channels": 4, "provenance": _prov("cont_current_a", "channels", "mass_g")}
    assert gate(stated, PUB)[1] == []
    assert gate({**stated, "provenance": _prov("cont_current_a", "mass_g")}, PUB)[1] == ["unsourced field 'channels'"]  # a count filed without a source


def _stack_selection(cat, stack, fc=None) -> Selection:
    return Selection(layout="quad", rotors=4, motor=cat.get("RF-MOT-S2306"), prop=cat.get("RF-PRP-S5146"), battery=cat.get("RF-BAT-S6S1300"),
                     esc=None, fc=fc, stack=stack)


def test_a_stack_whose_esc_states_no_count_proves_its_channels_unverified(cat):
    pol, req = Policy(), RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    rho = air_density(req.altitude_m, req.temperature_c)
    stack = cat.get("RF-STK-SF405-50")
    stated = proofs(assemble(cat, _stack_selection(cat, stack), req, pol, rho), req, pol, rho)
    assert next(p for p in stated if p.interface == "ESC channels").state == ProofState.OK  # its 4-in-1 states four channels
    blind = stack.model_copy(update={"esc": stack.esc.model_copy(update={"channels": None})})
    sel = _stack_selection(cat, blind)
    assert sel.esc_channels_total is None and sel.esc_units == 0
    p = next(p for p in proofs(assemble(cat, sel, req, pol, rho), req, pol, rho) if p.interface == "ESC channels")
    assert (p.state, p.chosen, p.result) == (ProofState.UNVERIFIED, "ESC channel count not in catalogue", "Cannot verify")
    no_outputs = blind.model_copy(update={"fc": blind.fc.model_copy(update={"motor_outputs": None})})
    q = next(p for p in proofs(assemble(cat, _stack_selection(cat, no_outputs), req, pol, rho), req, pol, rho)
             if p.interface == "Flight controller motor outputs")
    assert (q.state, q.chosen) == (ProofState.UNVERIFIED, "output count not in catalogue")  # never OK on a count nobody stated


def test_a_standalone_esc_without_a_count_is_never_planned(cat):
    esc = cat.get("RF-ESC-S40").model_copy(update={"id": "RF-ESC-SBLIND", "channels": None})
    sel = Selection(layout="quad", rotors=4, motor=cat.get("RF-MOT-S2306"), prop=cat.get("RF-PRP-S5146"), battery=cat.get("RF-BAT-S6S1300"),
                    esc=esc, fc=cat.get("RF-FC-SF405"))
    assert sel.esc_channels_total is None
    with pytest.raises(ValueError, match="states no channel count"):
        _ = sel.esc_units  # the boards four rotors take are unknown: no count is assumed
    own = Catalogue()
    own.allow_unsourced = True  # the gate would drop it first; the search's own guard is what is tested here
    own.add_component(esc)
    own.add_component(cat.get("RF-ESC-S40"))
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5)
    opts = _escs_for(own, Policy(), req, 4, cat.get("RF-MOT-S2306"), cat.get("RF-PRP-S5146"), 22.2, 6)
    assert [e.id for e, _ in opts if e is not None] == ["RF-ESC-S40"]
