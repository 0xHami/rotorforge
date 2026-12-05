"""Where the catalogue holds no power distribution board that carries a build, its ESC runs are spliced to the pack leads in a
harness the workshop builds (DECISIONS.md section 9): the candidate is evaluated again without the board, the build names the
harness, and the wiring list sizes its runs. The wiring list names what a build carries: a board, a harness or one ESC board."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.outputs.evidence import evidence_bundle
from rotorforge_engine.outputs.guide import guide_markdown
from rotorforge_engine.outputs.wiring import power_layout, wiring
from rotorforge_engine.schema import Build, Category

CARGO = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")  # the fixture's 12S hexa on a board


def _weak_boards(cat) -> None:
    """Every board of the fixture rated for a tenth of its current: none carries the cargo hexa."""
    for b in list(cat.of(Category.PDB)):
        cat.add_component(b.model_copy(update={"cont_current_a": b.cont_current_a / 10.0}))


def test_a_board_that_carries_the_build_stays_and_the_wiring_names_it():
    cat = synthetic_catalogue()
    eng = Engine(cat, Policy())
    req = RequirementSet(**CARGO)
    b = eng.build(req)
    assert isinstance(b, Build) and b.layout == "hexa" and "pdb" in {p.role for p in b.parts}
    assert power_layout(b) == ("board", 6) and not any("harness" in w for w in b.warnings)
    rows = wiring(b, req, eng.policy, cat)
    assert (rows[0].frm, rows[0].to) == ("Battery pack", "Power distribution board")
    assert any(r.frm == "Power distribution board" and r.to == "each of 6 ESCs" for r in rows) and any(r.frm.startswith("PDB ") for r in rows)


def test_no_board_carries_the_build_so_its_runs_are_a_harness():
    cat = synthetic_catalogue()
    _weak_boards(cat)
    eng = Engine(cat, Policy())
    req = RequirementSet(**CARGO)
    b = eng.build(req)
    assert isinstance(b, Build) and b.layout == "hexa"
    assert "pdb" not in {p.role for p in b.parts} and "pdb" not in b.selection["avionics"]
    assert not any(p.interface in ("Current to PDB", "PDB to battery") for p in b.proofs)
    note = next(w for w in b.warnings if w.startswith("no power distribution board in the catalogue carries this build ("))
    assert "Current to PDB: PDB under-rated" in note and note.endswith("in a harness built in the workshop, each run sized in the wiring list")
    assert power_layout(b) == ("harness", 6)
    rows = wiring(b, req, eng.policy, cat)
    assert (rows[0].frm, rows[0].to) == ("Battery pack", "Power distribution harness") and "keep both leads equal length" in rows[0].note
    run = next(r for r in rows if r.frm == "Power distribution harness")
    assert run.to == "each of 6 ESCs" and "spliced to the pack leads in the workshop" in run.note and run.gauge.endswith("AWG")
    assert not any(r.frm.startswith("PDB ") for r in rows) and any(r.frm.startswith("Regulated outputs") for r in rows)
    assert "their pack runs of equal length to the harness joint at the pack leads" in guide_markdown(b, req, eng.policy, cat)
    bundle = evidence_bundle(b, cat, eng.policy, req)
    assert bundle["unexplained"] == [] and bundle["not_reproduced"] == []
    again = eng.reevaluate(b, {})  # the stored selection carries no board: a second evaluation is the same aircraft
    assert isinstance(again, Build) and "pdb" not in {p.role for p in again.parts}


def test_one_esc_board_is_fed_on_its_own_pads_whatever_the_cells():
    """A quad on one four-in-one board has no distribution to build, at 6S or at 12S: the pack lead goes to the board's pads."""
    cat = synthetic_catalogue()
    eng = Engine(cat, Policy())
    req = RequirementSet(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=5)
    b = eng.build(req)
    assert isinstance(b, Build) and power_layout(b) == ("single", 1)
    rows = wiring(b, req, eng.policy, cat)
    assert (rows[0].frm, rows[0].to) == ("Battery pack", "ESC pack pads") and any(r.frm == "ESC" and r.to == "4 motors" for r in rows)
    high = b.model_copy(update={"performance": b.performance.model_copy(update={"cells": 12})})  # the same parts read as a 12S build
    assert wiring(high, req, eng.policy, cat)[0].to == "ESC pack pads"
