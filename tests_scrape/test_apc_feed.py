"""APC's store feed (its WooCommerce Store API, a structured endpoint) gives each propeller's diameter, pitch and one propeller's weight
as stated, and its blade count by APC's own classification (DECISIONS.md section 6): a propeller in an 'N Bladed' category, named '-N',
has N blades; one in neither, with no blade mark, has two. The first test reads a verbatim saved response; the others build product
entries in the feed's own shape."""
from __future__ import annotations

import json

from rotorforge_scrape.adapters.manufacturers.apc import feed_fields, per3_code

from .fakes import fixture_bytes


def test_the_saved_feed_gives_size_weight_and_two_blades() -> None:
    products = {p["name"]: p for p in json.loads(fixture_bytes("apcprop.com", "store_products_search_5x4.5.json"))}
    fields, notes = feed_fields(products["5.5x4.5E"])
    assert fields == {"diameter_in": 5.5, "pitch_in": 4.5, "mass_g_each": 3.97, "blades": 2}
    assert notes["mass_g_each"] == "mass_g_each 3.97: APC's feed states 'Product Weight: 0.14 oz.', converted from ounces"
    assert notes["blades"].startswith("blades 2: APC files every multi-blade propeller under its '3 Bladed' or '4 Bladed' categories")
    assert per3_code("5.5x4.5E") == "55X45E" and per3_code("5.1x5.0E-3") == "51X50E-3"


def _product(name: str, categories: list[str]) -> dict:
    return {"name": name, "categories": [{"name": c} for c in categories],
            "attributes": [{"name": "Propeller Diameter (in.)", "terms": [{"name": "5"}]}, {"name": "Pitch (inches)", "terms": [{"name": "4"}]}]}


def test_a_bladed_category_and_name_give_the_blade_count() -> None:
    fields, notes = feed_fields(_product("5x4E-3-B4", ["3 Bladed (Electric Only)", "FPV Racing / Freestyle"]))
    assert fields["blades"] == 3 and "category '3 Bladed (Electric Only)'" in notes["blades"] and "name '5x4E-3-B4'" in notes["blades"]
    assert feed_fields(_product("10x6-4", ["4 Bladed (for IC Engines)"]))[0]["blades"] == 4


def test_a_category_and_a_name_that_disagree_give_no_blade_count() -> None:
    fields, _ = feed_fields(_product("5x4E-4", ["3 Bladed (Electric Only)"]))
    assert "blades" not in fields and fields["diameter_in"] == 5.0


def test_the_checker_re_reads_a_feed_record_from_its_saved_page(tmp_path) -> None:
    """Offline provenance verification reads a record of APC's store feed again from the saved feed page (every product on it), so its
    diameter, pitch, weight and blades verify like a page's fields; nothing is requested."""
    from rotorforge_engine.catalog.ingest.base import write_candidates
    from rotorforge_scrape import verify
    from rotorforge_scrape.adapters.manufacturers.apc import APC, FEED
    from rotorforge_scrape.capture import CaptureStore

    from .test_provenance_verify import LATER, NoNetwork, runtime_at

    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    body = fixture_bytes("apcprop.com", "store_products_search_5x4.5.json")
    saved = rt.store.save(FEED + "1", body, "application/json; charset=UTF-8", status=200)
    recs = APC.feed_page_records(CaptureStore.as_raw_capture(saved), body)
    assert {r.mpn for r in recs} == {"55X45EP", "55X45E", "475X45EC"}
    cands = tmp_path / "candidates" / "apc_feed.json"
    cands.parent.mkdir(parents=True, exist_ok=True)
    write_candidates(recs, cands)
    run = verify.run_checks(cands, rt=rt)
    assert run.checks and {c.status for c in run.checks} == {"verified"}
    assert {c.field for c in run.checks} == {"diameter_in", "pitch_in", "mass_g_each", "blades"}
