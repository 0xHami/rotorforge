"""ENG-159: a missing price is never $0, and a budget never passes on one; an out-of-stock part names its last price.

Each test builds on its own copy of the synthetic catalogue with some listings removed or marked out of stock, so the session
fixture stays whole."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))

from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.outputs import bom
from rotorforge_engine.schema import Build, Refusal

FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")


def _catalogue(keep=lambda cid: True, out_of_stock=lambda cid: False):
    c = synthetic_catalogue()
    c.listings = {cid: ls for cid, ls in c.listings.items() if keep(cid)}
    for cid, ls in c.listings.items():
        if out_of_stock(cid):
            for listing in ls:
                listing.in_stock = False
    c.rebuild_summaries()
    return c


def test_a_build_with_no_price_has_no_cost_and_names_every_part():
    b = Engine(_catalogue(keep=lambda cid: False), Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(b, Build)
    assert b.cost_aircraft_usd is None and b.cost_ground_kit_usd is None
    assert set(b.unpriced_parts) == {p.name for p in b.parts}
    lines, totals = bom(b, quantity=2)
    assert totals["aircraft"]["usd"] is None and totals["ground_kit"]["usd"] is None
    assert set(totals["aircraft"]["unpriced"]) == {line.name for line in lines if line.bucket == "aircraft"}


def test_a_budget_with_unpriced_parts_is_unverified_and_named():
    full = Engine(_catalogue(), Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(full, Build)
    motor = next(p.component_id for p in full.parts if p.role == "motor")
    cat = _catalogue(keep=lambda cid: cid != motor)
    b = Engine(cat, Policy()).build(RequirementSet(**FIBRE, budget_usd=100000))
    assert isinstance(b, Build)
    check = next(k for k in b.requirement_checks if k["check"] == "budget")
    assert check["ok"] and check["unverified"] and "without a price" in check["got"]
    assert any(w.startswith("budget unverified") for w in b.warnings)
    assert b.cost_aircraft_usd is not None and b.unpriced_parts  # the priced parts still sum; the unpriced ones are named
    fully = next(k for k in full.requirement_checks if k["check"] == "thrust_to_weight")
    assert not fully["unverified"]


def test_priced_parts_above_the_budget_still_refuse_it():
    full = Engine(_catalogue(), Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(full, Build) and full.cost_aircraft_usd
    r = Engine(_catalogue(), Policy()).build(RequirementSet(**FIBRE, budget_usd=1.0))
    assert isinstance(r, Refusal) and r.constraint == "budget"


def test_the_cheap_objective_never_takes_a_missing_price_for_a_low_one():
    """With the cheapest build's battery unpriced, the cheap objective picks a fully priced build, never the one whose missing
    price would look free (a 5 inch trainer: several packs fly it)."""
    trainer = dict(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap")
    base = Engine(_catalogue(), Policy()).build(RequirementSet(**trainer))
    assert isinstance(base, Build)
    pack = next(p.component_id for p in base.parts if p.role == "battery")
    b = Engine(_catalogue(keep=lambda cid: cid != pack), Policy()).build(RequirementSet(**trainer))
    assert isinstance(b, Build)
    assert b.score_terms["unpriced_parts"] == 0 and next(p.component_id for p in b.parts if p.role == "battery") != pack


def test_an_out_of_stock_part_names_its_last_price_and_stays_unpriced():
    full = Engine(_catalogue(), Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(full, Build)
    battery = next(p for p in full.parts if p.role == "battery")
    cat = _catalogue(out_of_stock=lambda cid: cid == battery.component_id)
    b = Engine(cat, Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(b, Build)
    gone = next((p for p in b.parts if p.component_id == battery.component_id), None)
    if gone is not None:  # the search may now prefer an in-stock pack; when it keeps this one, the line says it is out of stock
        assert gone.unit_price_usd is None and gone.out_of_stock and gone.last_price_usd is not None and gone.price_retrieved_at
        lines, _ = bom(b, quantity=1)
        assert "out of stock when read" in next(line.note for line in lines if line.component_id == battery.component_id)
    pick = cat.out_of_stock_listing(battery.component_id)
    assert pick is not None and not pick.in_stock and cat.unit_price(battery.component_id) is None
