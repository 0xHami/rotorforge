"""A pack of identical batteries in series (DECISIONS.md section 9): they add their cells, so the string has their voltage,
resistance and mass added and one battery's capacity and current rating. For a cell count the catalogue holds no battery of, the
search builds the string from the fewest identical batteries; every battery is counted in the mass and the parts list, each is
charged on its own, the wiring names the series link and the firmware reads the string's cells."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.assembly import build_pack
from rotorforge_engine.optimise.search import _battery_classes, enumerate_candidates
from rotorforge_engine.outputs.bom import SparesPolicy, bom
from rotorforge_engine.outputs.evidence import evidence_bundle
from rotorforge_engine.outputs.firmware import ardupilot_params, pack_settings
from rotorforge_engine.outputs.wiring import wiring
from rotorforge_engine.outputs.workshop import inputs_from_builds
from rotorforge_engine.schema import Build, Category, ProofState

CARGO = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")  # the fixture flies it on 12S


def _without_12s():
    """The fixture without its 12S batteries: a 12S pack is then two of its 6S batteries in series."""
    cat = synthetic_catalogue()
    for b in [b for b in cat.of(Category.BATTERY) if b.cells == 12]:
        cat.remove_component(b.id)
    return cat


def test_batteries_in_series_add_their_cells_and_keep_one_batterys_capacity():
    cat, pol = synthetic_catalogue(), Policy()
    six = cat.get("RF-BAT-S6S10000")
    one, _, _ = build_pack(six, 1, pol, 25.0)
    two, _, _ = build_pack(six, 1, pol, 25.0, 2)
    assert (two.cells, two.v_nom, two.capacity_ah) == (12, pytest.approx(2 * one.v_nom), one.capacity_ah)
    assert two.r_pack_ohm == pytest.approx(2 * one.r_pack_ohm) and two.energy_wh == pytest.approx(2 * one.energy_wh)
    assert two.max_cont_current_a == one.max_cont_current_a  # the same current runs through every battery of the string
    both, _, _ = build_pack(six, 2, pol, 25.0, 2)  # two strings in parallel: twice the capacity, half the string's resistance
    assert (both.cells, both.capacity_ah) == (12, 2 * one.capacity_ah) and both.r_pack_ohm == pytest.approx(one.r_pack_ohm)


def test_a_string_is_built_only_for_a_cell_count_the_catalogue_holds_no_battery_of():
    cat, pol = synthetic_catalogue(), Policy()
    req = RequirementSet(**CARGO)
    bats = sorted(cat.of(Category.BATTERY), key=lambda b: b.capacity_mah)
    assert all(series == 1 and b.cells == 12 for b, series in _battery_classes(pol, req, cat, bats, 12))  # the fixture holds 12S batteries
    bare = _without_12s()
    strings = _battery_classes(pol, req, bare, sorted(bare.of(Category.BATTERY), key=lambda b: b.capacity_mah), 12)
    assert strings and all(b.cells * series == 12 for b, series in strings)
    by_class = {round(b.capacity_mah / 500.0): series for b, series in strings}
    six_classes = {round(b.capacity_mah / 500.0) for b in bare.of(Category.BATTERY) if b.cells == 6}
    assert all(by_class[k] == 2 for k in six_classes if k in by_class), "two 6S batteries before three 4S ones"
    assert _battery_classes(pol, req, bare, sorted(bare.of(Category.BATTERY), key=lambda b: b.capacity_mah), 7) == []  # no 7S battery and no divisor of 7


def test_the_cargo_build_flies_two_batteries_in_series_where_no_12s_battery_exists():
    """The 3 kg, 10 km fibre request on the fixture without its 12S batteries: the same class of aircraft on two 6S batteries in
    series. The result counts both batteries everywhere and reads the string's twelve cells where the voltage matters."""
    cat = _without_12s()
    eng = Engine(cat, Policy())
    req = RequirementSet(**CARGO)
    b = eng.build(req)
    assert isinstance(b, Build)
    assert b.selection["packs_series"] == 2 and (b.performance.cells, b.performance.packs_series) == (12, 2)
    bat = cat.get(b.selection["roles"]["battery"])
    assert bat.cells == 6
    total = 2 * b.selection["packs_parallel"]
    line = next(p for p in b.parts if p.role == "battery")
    assert line.quantity == total and "in series" in line.why and "a 12S pack" in line.why
    mass = next(m for m in b.mass_table if m.item == f"{total} x battery {bat.name}")
    assert mass.mass_g == pytest.approx(total * bat.mass_g)
    assert b.performance.pack_v_nom == pytest.approx(12 * (bat.v_nom_per_cell or 3.7), rel=0.05)
    # the voltage proofs read the string, the charger proof the battery it charges
    to_motor = next(p for p in b.proofs if p.interface == "Battery to motor")
    assert to_motor.state == ProofState.OK and to_motor.chosen == f"battery is 12S {bat.chemistry} (2 x 6S in series)"
    charger = next(p for p in b.proofs if p.interface == "Charger to battery")
    assert charger.requirement.startswith("6S pack")
    # firmware: twelve cells, one battery's capacity per string
    ps = pack_settings(b, req, cat, eng.policy)
    assert (ps.cells, ps.capacity_mah) == (12, round(bat.capacity_mah) * b.selection["packs_parallel"])
    assert ardupilot_params(b, req, cat, eng.policy)["BATT_CAPACITY"] == ps.capacity_mah
    # wiring: the pack row names the string and a series link follows it
    rows = wiring(b, req, eng.policy, cat)
    assert "12S pack voltage (2 x 6S in series)" in rows[0].carries
    link = rows[1]
    assert link.carries.startswith("series link") and "1 link join the 2 batteries end to end into the 12S pack" in link.note and link.gauge == rows[0].gauge
    # parts list and workshop: a pack in rotation is the whole set, and each battery is charged on its own on a 6S charger
    lines, _totals = bom(b, quantity=1, sp=SparesPolicy(sorties_per_day=8))
    bl = next(l for l in lines if l.role == "battery")
    assert bl.total_units % total == 0 and bl.total_units > total and f"each a set of {total} batteries" in bl.note
    inp = inputs_from_builds([(b, req)], eng.policy, cat)
    assert (inp.cells_max, inp.charge_cells) == (12, 6)
    # the evidence explains every figure and reproduces the build
    bundle = evidence_bundle(b, cat, eng.policy, req)
    assert bundle["unexplained"] == [] and bundle["not_reproduced"] == []
    # a swap and a second evaluation keep the string
    again = eng.reevaluate(b, {})
    assert isinstance(again, Build) and again.selection["packs_series"] == 2 and again.performance.auw_g == pytest.approx(b.performance.auw_g)


def test_two_6s_in_series_fly_as_one_12s_battery_of_the_same_cells_would():
    """The physics of a string: the candidate on two 6S batteries in series performs exactly as it would on one 12S battery with
    their cells, capacity, resistance, ratings and twice the mass (a test-only record)."""
    cat = _without_12s()
    eng = Engine(cat, Policy())
    req = RequirementSet(**CARGO)
    b = eng.build(req)
    assert isinstance(b, Build) and b.selection["packs_series"] == 2
    six = cat.get(b.selection["roles"]["battery"])
    twelve = six.model_copy(update={"id": six.id + "-12S", "mpn": (six.mpn or "x") + "-12S", "name": six.name + " (as one 12S)", "cells": 12,
                                    "mass_g": 2 * six.mass_g})
    cat.add_component(twelve)
    for x in list(cat.listings.get(six.id, [])):
        cat.add_listing(x.model_copy(update={"component_id": twelve.id}))
    sel = dict(b.selection)
    sel.pop("packs_series")
    one = eng.reevaluate(b.model_copy(update={"selection": sel}), {"battery": twelve.id})
    assert isinstance(one, Build) and one.performance.packs_series == 1
    for f in ("auw_g", "pack_v_nom", "hover_min", "range_km", "twr_derated", "hover_current_a", "pack_wh"):
        assert getattr(one.performance, f) == pytest.approx(getattr(b.performance, f), rel=1e-9), f


def test_a_single_battery_is_never_replaced_by_a_string():
    """On the whole fixture, which holds 12S batteries, no candidate of the cargo request carries batteries in series, and the result's
    selection writes no `packs_series`."""
    eng = Engine(synthetic_catalogue(), Policy())
    req = RequirementSet(**CARGO)
    cands, _ = enumerate_candidates(eng.cat, eng.effective_policy(req), req)
    assert cands and all(c.sel.packs_series == 1 for c in cands)
    b = eng.build(req)
    assert isinstance(b, Build) and "packs_series" not in b.selection and b.performance.packs_series == 1


def test_the_search_builds_no_string_longer_than_the_policy_states():
    """`search_series_max` (4): a cell count only five or more identical batteries would make is not tried; 0 tries any count."""
    cat, pol = synthetic_catalogue(), Policy()
    req = RequirementSet(**CARGO)
    bats = sorted(cat.of(Category.BATTERY), key=lambda b: b.capacity_mah)
    assert pol.search_series_max == 4
    fours = [b for b in bats if b.cells == 4]
    assert fours and not any(b.cells in (5, 10, 20) for b in bats)
    assert _battery_classes(pol, req, cat, bats, 20) == []  # five 4S batteries: one more than the search joins
    assert all(series == 4 and b.cells == 4 for b, series in _battery_classes(pol, req, cat, fours, 16)) and _battery_classes(pol, req, cat, fours, 16)
    free = pol.model_copy(update={"search_series_max": 0})
    assert {(b.cells, series) for b, series in _battery_classes(free, req, cat, bats, 20)} == {(4, 5)}
