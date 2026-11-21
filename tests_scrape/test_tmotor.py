"""T-Motor adapters (SCR-013, CAT-012) on the saved pages: the store's U8II Pro KV100 product excerpt and one category page; the UAV
site's MN601-S product excerpt (tables as pictures) and one listing excerpt, with a fake transcriber and no network."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_engine.schema.provenance import AccessRoute, Derivation
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters import REGISTRY
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR, TMOTOR_UAV, uav_title
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

CATEGORY = "https://store.tmotor.com/categorys/agricultural-uav-motor-p-type"
PRODUCT = "https://store.tmotor.com/product/P60-pin-kv170-p-type.html"
UAV_LIST = "https://uav-en.tmotor.com/Multirotor/Motors/navigato/"
UAV_PRODUCT = "https://uav-en.tmotor.com/2018/navigato_0402/41.html"
NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
# what a transcriber returns for the MN601-S P20x6 test picture (the first rows of the real table, read by eye 2026-11-07)
TRANSCRIBED = {"tables": [{"motor": "MN601S KV170", "voltage_v": 48, "prop": "P20x6",
                           "points": [{"throttle_pct": 40, "voltage_v": 47.96, "thrust_g": 1414, "current_a": 2.7, "power_w": 129, "rpm": 3272, "efficiency_g_w": 10.92},
                                      {"throttle_pct": 50, "voltage_v": 47.9, "thrust_g": 1957, "current_a": 4.3, "power_w": 206, "rpm": 3851, "efficiency_g_w": 9.5}]}],
               "specs": {"kv": 170, "weight_g": 250, "max_current_a": 30, "max_power_w": 1500, "idle_current_a": 0.8, "resistance_mohm": 115, "shaft_mm": 6, "cells": "6-12S"}}
NOTHING = {"tables": [], "specs": {}}


def test_tmotor_names_categories_and_parts_from_its_own_titles():
    assert TMOTOR.is_product_url(PRODUCT) and TMOTOR.is_product_url("https://store.tmotor.com/product/air-gear-355-combo-set.html") and TMOTOR.is_product_url("https://store.tmotor.com/goods.php?id=1197")
    assert not TMOTOR.is_product_url(CATEGORY) and not TMOTOR.is_product_url("https://store.tmotor.com/")
    assert TMOTOR.mpn_of("U8II Pro KV100") == "U8II Pro KV100" and TMOTOR.mpn_of("MN505-S KV320 Navigator") == "MN505-S KV320"
    assert TMOTOR.mpn_of("NS17x5.8 Prop UAV Carbon Fiber") == "NS17x5.8" and TMOTOR.mpn_of("FLAME 60A 12S ESC") == "FLAME 60A 12S"
    assert TMOTOR.mpn_of(None, handle="P60-pin-kv170-p-type.html") == "P60 PIN KV170" and TMOTOR.mpn_of(None, handle="ns17x5_8-prop-uav-carbon-fiber.html") == "NS17X5.8"
    assert TMOTOR.mpn_of("Something without a model", sku="X1") == "X1" and TMOTOR.mpn_of("nothing") is None
    assert TMOTOR.category_of(title="U8II Pro KV100") == "motor" and TMOTOR.category_of(url=PRODUCT) == "motor"
    assert TMOTOR.category_of(url="https://store.tmotor.com/categorys/product/ns17x5_8-prop-uav-carbon-fiber.html") == "propeller"
    assert TMOTOR.category_of(url="https://store.tmotor.com/product/air-gear-355-combo-set.html") == "powertrain" and TMOTOR.category_of(title="FLAME 60A 12S") == "esc"
    assert len(TMOTOR.seeds) == 20 and all(s.startswith("https://store.tmotor.com/categorys/") for s in TMOTOR.seeds)


def test_tmotor_names_each_product_apart_where_the_store_shares_a_sku():
    """The store's saved pages (2026-11-07) print the JSON-LD sku AWD01010267 on the MN1325 and the MN1330 and AZP20010005 on the
    HEP-S 18" and 22" propellers; a combo pack's title opens with its motor's code. The title's model code, series and inch size and
    its 'Combo' name each product apart; a title that names a size or a KV keeps it (CAT-055)."""
    assert TMOTOR.mpn_of("MN1325 120kg MTOW Heavy Lifting Industrial Drone Motor", "AWD01010267") == "MN1325"
    assert TMOTOR.mpn_of("MN1330 140kg MTOW Heavy Duty Industrial Multirotor UAV Motor", "AWD01010267") == "MN1330"
    assert TMOTOR.mpn_of('HEP-S 18" Carbon Propeller| Heavy-Lift High-Strength Blade', "AZP20010005") == "HEP-S 18"
    assert TMOTOR.mpn_of('HEP-S 22" Multirotor Propeller | Fast-Response Heavy-Lift Blade', "AZP20010005") == "HEP-S 22"
    assert TMOTOR.mpn_of("U15XL KV38 Combo Pack Manned Aircraft - 81kg Max.Thrust") == "U15XL KV38 Combo"
    assert TMOTOR.mpn_of("U15XL KV38 Manned Aircraft / UAV Motor - 81kg Max.Thrust") == "U15XL KV38"
    assert TMOTOR.mpn_of("G26*8.5 Prop 2PCS/Pair", handle="g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html") == "G26X8.5"  # the size, never 'G26'
    assert TMOTOR.mpn_of("Air Gear 355 UAV Power Combo Set for Training & DIY Drones", "AWD11010040") == "AWD11010040"  # no code: the sku


def test_tmotor_store_page_parses_through_the_engine():
    cap = RawCapture(url="https://store.tmotor.com/goods.php?id=1197", fetched_at=date(2026, 10, 10), content_type="text/html", sha256="0" * 64, path="/tmp/t.html")
    rec = TMOTOR.parse_specs(cap, fixture_bytes("store.tmotor.com", "product_u8ii_pro_excerpt.html"), "motor", "U8II Pro KV100")
    assert rec.brand == "T-Motor" and rec.fields["kv"] == 100 and rec.fields["mass_g"] == 287 and len(rec.thrust_tables) == 2 and rec.source.publisher == "T-Motor"


def test_tmotor_category_page_discovery(tmp_path):
    sess = FakeSession()
    sess.add(CATEGORY, 200, fixture_text("store.tmotor.com", "category_excerpt.html"))
    rt = make_runtime(tmp_path, sess, datetime(2026, 10, 10, 23, 0, tzinfo=UTC))
    saved = TMOTOR.seeds
    try:
        TMOTOR.seeds = (CATEGORY,)
        rep = jobs.discover("tmotor", rt=rt)
    finally:
        TMOTOR.seeds = saved
    assert rep["added"] >= 8 and rep["errors"] == []
    fr = Frontier(rt.settings.frontier_dir, "tmotor")
    kinds = {r.kind for r in fr.records.values()}
    assert kinds == {"product"} and all(TMOTOR.is_product_url(u) for u in fr.records)
    p60 = fr.records[PRODUCT]
    assert p60.meta["category"] == "motor" and p60.meta["mpn"] == "P60 PIN KV170" and p60.parent_url == CATEGORY
    cats = {r.meta["category"] for r in fr.records.values()}
    assert "propeller" in cats and "powertrain" in cats


# --- uav-en.tmotor.com: the image route (CAT-012) ---


def test_tmotor_uav_is_built_and_names_parts_from_the_listing():
    # a placeholder until the image route passes its validation (CAT-012): no seeds, so no timer runs it; the seeds wait in extra
    assert TMOTOR_UAV.status == "placeholder" and TMOTOR_UAV.seeds == () and TMOTOR_UAV.route == AccessRoute.HTTP and REGISTRY["tmotor_uav"] is TMOTOR_UAV
    waiting = TMOTOR_UAV.extra["seeds_when_validated"]
    assert len(waiting) == 4 and all(s.startswith("https://uav-en.tmotor.com/Multirotor/Motors/") for s in waiting) and TMOTOR_UAV.file_hosts == ("en.tmotor.com",)
    assert TMOTOR_UAV.is_product_url(UAV_PRODUCT) and TMOTOR_UAV.is_product_url("https://uav-en.tmotor.com/2022/u_0311/786.html") and not TMOTOR_UAV.is_product_url(UAV_LIST)
    assert TMOTOR_UAV.category_of(url=UAV_PRODUCT) == "motor" and TMOTOR_UAV.category_of(url="https://uav-en.tmotor.com/2018/flame_0410/63.html") == "esc"
    assert TMOTOR_UAV.category_of(url="https://uav-en.tmotor.com/2018/Glossy_0410/89.html") == "propeller" and TMOTOR_UAV.category_of(url="https://uav-en.tmotor.com/2018/p_0331/14.html") == "motor"
    assert uav_title("U8Ⅱ PRO") == "U8II PRO" and TMOTOR_UAV.mpn_of("MN601-S") == "MN601-S" and TMOTOR_UAV.mpn_of(None, handle="41.html") is None
    entries = dict(TMOTOR_UAV.index_entries(fixture_text("uav-en.tmotor.com", "listing_navigator_excerpt.html"), UAV_LIST))
    assert set(entries) == {UAV_PRODUCT, "https://uav-en.tmotor.com/2018/navigato_0402/40.html", "https://uav-en.tmotor.com/2018/navigato_0402/42.html", "https://uav-en.tmotor.com/2018/navigato_0402/46.html"}
    assert entries[UAV_PRODUCT] == {"title": "MN601-S", "mpn": "MN601-S", "category": "motor"}


def test_tmotor_uav_page_lists_its_table_pictures_and_hands_them_to_the_transcriber():
    html = fixture_text("uav-en.tmotor.com", "product_mn601-s_excerpt.html")
    images = TMOTOR_UAV.table_images(html, UAV_PRODUCT)
    assert len(images) == 10 and all(u.startswith("https://en.tmotor.com/uploadfile/") for u in images) and not any("draw" in u for u in images)
    assert TMOTOR_UAV.table_images(fixture_text("store.tmotor.com", "product_u8ii_pro_excerpt.html"), PRODUCT) == []  # an HTML table: nothing to transcribe
    cap = RawCapture(url=UAV_PRODUCT, fetched_at=date(2026, 11, 7), content_type="text/html", sha256="0" * 64, path="/tmp/t.html")
    seen: list[str] = []

    def fake(path):
        seen.append(str(path))
        return TRANSCRIBED if path.endswith("table.jpg") else NOTHING

    TMOTOR_UAV.transcriber = fake
    try:
        rec = TMOTOR_UAV.parse_specs(cap, html.encode(), "motor", "MN601-S", "MN601-S", images=["/tmp/spec.jpg", "/tmp/table.jpg", "/tmp/graph.jpg"])
    finally:
        TMOTOR_UAV.transcriber = None
    assert seen == ["/tmp/spec.jpg", "/tmp/table.jpg", "/tmp/graph.jpg"]
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation["thrust_tables"] == Derivation.EXTRACTED_IMAGE
    assert len(rec.thrust_tables) == 1 and rec.thrust_tables[0]["prop_diameter_in"] == 20 and rec.thrust_tables[0]["prop_pitch_in"] == 6 and rec.thrust_tables[0]["motor"] == "MN601S KV170"
    assert rec.thrust_tables[0]["points"][1]["thrust_g"] == 1957 and rec.thrust_tables[0]["points"][1]["voltage_v"] == 47.9
    assert rec.fields["kv"] == 170 and rec.fields["mass_g"] == 250 and rec.fields["max_current_a"] == 30 and rec.fields["rm_ohm"] == pytest.approx(0.115)
    assert rec.fields["io_a"] == 0.8 and rec.fields["shaft_mm"] == 6 and rec.fields["cells_min"] == 6 and rec.fields["cells_max"] == 12
    assert all(rec.field_derivation[k] == Derivation.EXTRACTED_IMAGE for k in ("kv", "mass_g", "rm_ohm"))
    comp = rec.to_component_dict()
    assert comp["thrust_tables"][0]["provenance"]["derivation"] == "extracted_image" and comp["provenance"]["kv"]["derivation"] == "extracted_image"
    # without a transcriber and without the key the record is held with the reason, nothing invented
    held = TMOTOR_UAV.parse_specs(cap, html.encode(), "motor", "MN601-S", "MN601-S", images=["/tmp/table.jpg"])
    assert held.thrust_tables == [] and "kv" not in held.fields and any(n.startswith("held: 1 table images need the gated image transcription") for n in held.notes)


def test_tmotor_uav_refresh_fetches_the_pictures_behind_the_register_and_holds_without_the_key(tmp_path, monkeypatch):
    """discover reads the listing's names; refresh_specs fetches the product page, then its pictures on en.tmotor.com through the
    same fetcher (register row, pacing, capture), and the candidate carries the transcribed table with derivation extracted_image."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    html = fixture_text("uav-en.tmotor.com", "product_mn601-s_excerpt.html")
    sess = FakeSession()
    sess.add(UAV_LIST, 200, fixture_text("uav-en.tmotor.com", "listing_navigator_excerpt.html"))
    sess.add(UAV_PRODUCT, 200, html)
    sess.add("https://en.tmotor.com/uploadfile/*", 200, b"\x89PNG not really", content_type="image/jpeg")
    rt = make_runtime(tmp_path, sess, NOW)
    saved = TMOTOR_UAV.seeds, TMOTOR_UAV.status
    try:
        TMOTOR_UAV.seeds, TMOTOR_UAV.status = (UAV_LIST,), "built"  # the route as it will run once CAT-012 passes
        rep = jobs.discover("tmotor_uav", rt=rt)
    finally:
        TMOTOR_UAV.seeds, TMOTOR_UAV.status = saved
    assert rep["added"] == 4 and rep["errors"] == []
    fr = Frontier(rt.settings.frontier_dir, "tmotor_uav")
    assert fr.records[UAV_PRODUCT].meta == {"title": "MN601-S", "mpn": "MN601-S", "category": "motor"} and fr.records[UAV_PRODUCT].parent_url == UAV_LIST
    for u in list(fr.records):
        if u != UAV_PRODUCT:
            del fr.records[u]
    fr.save()
    # closed gate: the page and its ten pictures are fetched and saved, the record is held with the reason, no candidates file
    rep = jobs.refresh_specs("tmotor_uav", rt=rt)
    image_calls = [u for u in sess.urls() if "en.tmotor.com/uploadfile/" in u]
    assert rep["fetched"] == 1 and len(image_calls) == 10 and rep["candidates"] == 0 and rep["errors"] == []
    assert rep["held"] == [{"url": UAV_PRODUCT, "why": "10 table images need the gated image transcription (ANTHROPIC_API_KEY, docs/SOURCES.md anthropic_api)"}]
    assert (rt.settings.raw_dir / "en.tmotor.com" / "index.jsonl").exists() and len(list((rt.settings.raw_dir / "en.tmotor.com").glob("*.jpg"))) == 1  # one body, indexed ten times
    # open gate (a fake transcriber stands in for the model): the candidate carries the table and the spec fields from the pictures
    calls: list[str] = []

    def fake(path):
        calls.append(path)
        return TRANSCRIBED if len(calls) == 2 else NOTHING

    fr.records[UAV_PRODUCT].next_due = None
    fr.save()
    TMOTOR_UAV.transcriber = fake
    try:
        rep = jobs.refresh_specs("tmotor_uav", rt=rt)
    finally:
        TMOTOR_UAV.transcriber = None
    assert rep["candidates"] == 1 and rep["held"] == [] and len(calls) == 10 and all(Path(p).exists() for p in calls)
    comps = json.loads(Path(rep["candidates_file"]).read_text())["components"]
    assert comps[0]["mpn"] == "MN601-S" and comps[0]["kv"] == 170 and comps[0]["provenance"]["kv"]["derivation"] == "extracted_image"
    assert comps[0]["thrust_tables"][0]["provenance"]["derivation"] == "extracted_image" and comps[0]["thrust_tables"][0]["points"][0]["thrust_g"] == 1414
    assert comps[0]["datasheet_url"] == UAV_PRODUCT
