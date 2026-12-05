"""An ESC's stated supply window (DECISIONS.md section 6): the pack's voltage from empty to full charge must lie inside it. The proof
'Pack voltage to ESC' compares the two exactly, a bound the page does not state is UNVERIFIED on its side, an ESC that states no
window carries no such proof, and the search plans no ESC whose stated window the pack crosses."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.electrical.sizing import pack_window, range_holds
from rotorforge_engine.optimise.search import enumerate_candidates
from rotorforge_engine.outputs.evidence import evidence_bundle
from rotorforge_engine.schema import Build, ProofState, Refusal

REQ = dict(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=5)
ESC = "RF-ESC-S65x4"  # the 7-inch 5 km build's four-in-one


def _windowed(cat, lo: float | None, hi: float | None, tag: str) -> str:
    """A test-only clone of the build's ESC that states a supply window, the new fields sourced as its current rating is."""
    orig = cat.get(ESC)
    prov = dict(orig.provenance)
    for f, v in (("input_v_min", lo), ("input_v_max", hi)):
        if v is not None:
            prov[f] = orig.provenance["cont_current_a"]
    clone = orig.model_copy(update={"id": f"{ESC}-{tag}", "mpn": f"{orig.mpn}-{tag}", "name": f"{orig.name} ({tag})", "input_v_min": lo, "input_v_max": hi,
                                    "provenance": prov})
    cat.add_component(clone)
    return clone.id


def _stating(cat, esc_id: str, lo: float | None, hi: float | None) -> None:
    """The catalogue's own ESC record, now stating a supply window (the same id, so a search takes it as it took the original)."""
    orig = cat.get(esc_id)
    prov = dict(orig.provenance)
    for f, v in (("input_v_min", lo), ("input_v_max", hi)):
        if v is not None:
            prov[f] = orig.provenance["cont_current_a"]
    cat.add_component(orig.model_copy(update={"input_v_min": lo, "input_v_max": hi, "provenance": prov}))


def test_the_packs_window_is_proved_inside_the_escs_stated_window():
    cat = synthetic_catalogue()
    eng = Engine(cat, Policy())
    b = eng.build(RequirementSet(**REQ))
    assert isinstance(b, Build) and b.selection["roles"]["esc"] == ESC
    assert "Pack voltage to ESC" not in {p.interface for p in b.proofs}  # the fixture's ESC states no window: no such proof
    lo, hi = pack_window(cat.get(b.selection["roles"]["battery"]), eng.effective_policy(RequirementSet(**REQ)))
    inside = eng.reevaluate(b, {"esc": _windowed(cat, lo - 1.0, hi + 1.0, "WIDE")})
    assert isinstance(inside, Build)
    proof = next(p for p in inside.proofs if p.interface == "Pack voltage to ESC")
    assert (proof.state, proof.result) == (ProofState.OK, "Inside the supply window")
    assert proof.requirement.endswith(f": {lo - 1.0:g}-{hi + 1.0:g} V") and proof.chosen == f"pack {lo:.1f}-{hi:.1f} V, empty to full"
    exact = eng.reevaluate(b, {"esc": _windowed(cat, lo, hi, "EXACT")})  # the window's own ends hold: compared exactly
    assert isinstance(exact, Build) and next(p for p in exact.proofs if p.interface == "Pack voltage to ESC").state == ProofState.OK
    # the same request on a catalogue whose ESC states the window: the build carries the proof and the evidence explains it
    stated = synthetic_catalogue()
    _stating(stated, ESC, lo - 1.0, hi + 1.0)
    eng2 = Engine(stated, Policy())
    b2 = eng2.build(RequirementSet(**REQ))
    assert isinstance(b2, Build) and b2.selection["roles"] == b.selection["roles"]
    assert next(p for p in b2.proofs if p.interface == "Pack voltage to ESC").state == ProofState.OK
    bundle = evidence_bundle(b2, stated, eng2.policy, RequirementSet(**REQ))
    assert bundle["unexplained"] == [] and bundle["not_reproduced"] == []


def test_a_crossed_bound_refuses_the_swap_and_one_stated_bound_is_unverified():
    cat = synthetic_catalogue()
    eng = Engine(cat, Policy())
    b = eng.build(RequirementSet(**REQ))
    lo, hi = pack_window(cat.get(b.selection["roles"]["battery"]), eng.effective_policy(RequirementSet(**REQ)))
    for tag, window in (("LOW", (lo - 5.0, hi - 0.1)), ("HIGH", (lo + 0.1, hi + 5.0))):  # the full pack above the top; the empty pack under the bottom
        r = eng.reevaluate(b, {"esc": _windowed(cat, *window, tag)})
        assert isinstance(r, Refusal) and r.constraint == "compatibility: Pack voltage to ESC", tag
    half = eng.reevaluate(b, {"esc": _windowed(cat, lo - 1.0, None, "FLOOR")})  # a bottom alone: the top is not in the catalogue
    assert isinstance(half, Build)
    proof = next(p for p in half.proofs if p.interface == "Pack voltage to ESC")
    assert proof.state == ProofState.UNVERIFIED and "no maximum in the catalogue" in proof.requirement and "one bound of the window only" in proof.margin
    crossed = eng.reevaluate(b, {"esc": _windowed(cat, lo + 0.1, None, "FLOOR-HIGH")})  # a stated bound the pack crosses fails whatever the other side
    assert isinstance(crossed, Refusal) and crossed.constraint == "compatibility: Pack voltage to ESC"


def test_the_search_plans_no_esc_whose_window_the_pack_crosses():
    """Every standalone ESC of the fixture given a window that ends 0.1 V under a 6S LiPo pack's full charge: the search, which paired
    them with such packs before, pairs none now, and the 7-inch 5 km request is still built, on a pack inside the window."""
    pol = Policy()
    req = RequirementSet(**REQ)

    def crossing(cat, top: float) -> int:
        cands, _ = enumerate_candidates(cat, Engine(cat, pol).effective_policy(req), req)
        return sum(1 for c in cands if c.sel.esc is not None and pack_window(c.sel.battery, pol)[1] > top)

    cat = synthetic_catalogue()
    six_s = next(b for b in cat.components.values() if b.category.value == "battery" and b.cells == 6 and b.chemistry == "lipo")
    top = pack_window(six_s, pol)[1] - 0.1
    assert crossing(cat, top) > 0
    for e in [c for c in cat.components.values() if c.category.value == "esc"]:
        _stating(cat, e.id, None, top)
    assert crossing(cat, top) == 0
    b = Engine(cat, pol).build(req)
    assert isinstance(b, Build)
    esc = cat.get(b.selection["roles"]["esc"]) if "esc" in b.selection["roles"] else None
    assert esc is None or range_holds(*pack_window(cat.get(b.selection["roles"]["battery"]), pol), esc.input_v_min, esc.input_v_max) is not False


def test_a_part_added_again_under_its_id_replaces_the_record():
    """Catalogue.add_component: a record filed again under an id it already holds replaces the old one in its category's list, in
    its place, so the search reads the part once, with its new fields."""
    cat = synthetic_catalogue()
    before = [c.id for c in cat.components.values() if c.category.value == "esc"]
    listed = [c.id for c in cat.of(cat.get(ESC).category)]
    _stating(cat, ESC, 10.0, 60.0)
    now = cat.of(cat.get(ESC).category)
    assert [c.id for c in now] == listed and [c.id for c in cat.components.values() if c.category.value == "esc"] == before
    assert next(c for c in now if c.id == ESC).input_v_max == 60.0 and cat.get(ESC).input_v_min == 10.0
