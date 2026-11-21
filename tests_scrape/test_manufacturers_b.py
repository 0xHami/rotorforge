"""Batch B manufacturer adapters (SCR-013): HQProp, CNHL and SpeedyBee are built and proven on saved excerpts — what the engine's
parser reads on each page, product-URL recognition, category and MPN on the real titles, and discovery filing through
`jobs.discover` on the fake session; Gemfan, Tattu/Grepow, Foxeer, GEPRC, Diatone, DALPROP and Axisflying are placeholders
that never fetch. The adapter modules are imported by a module fixture that restores the registry afterwards, and the register
rows proposed for the three built hosts are mirrored here, so everything passes before and after the lead wires the modules into
`adapters/manufacturers/__init__.py` and adds the rows to catalog_data/access_register.json. No test opens the network (the
conftest blocks sockets)."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters import REGISTRY
from rotorforge_scrape.discovery import parse_sitemap
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.platforms import shopify_products
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 10, 10, 23, 0, tzinfo=UTC)
HQ_SITEMAP = "https://hqprop.com/sitemap.xml"
HQ_ETHIX = "https://hqprop.com/ethix-p2-pickle-prop-2cw2ccw-poly-carbonate-p0459.html"
HQ_T36 = "https://hqprop.com/hqprop-t36x3x3-grey-2cw2ccw-poly-carbonate-15mm-p0567.html"
CNHL_PJ1 = "https://chinahobbyline.com/products.json?limit=250&page=1"
CNHL_6S = "https://chinahobbyline.com/products/cnhl-speedy-pizza-2200mah-6s-120c-lipo-battery"
SB_INDEX = "https://www.speedybee.com/xmlsitemap.php"
SB_FC = "https://www.speedybee.com/speedybee-f7-v3-flight-controller/"
SB_STACK = "https://www.speedybee.com/speedybee-f7-v3-bl32-50a-30x30-stack/"

# the rows proposed for catalog_data/access_register.json (batch B report); terms silent, robots allowed — read 2026-10-10
BATCH_B_ROWS = [
    {"host": "hqprop.com", "publisher": "HQProp", "publisher_class": "manufacturer", "terms": "silent", "cost": "free", "robots": "allowed", "access": "http", "licence": "unknown", "read_on": "2026-10-10", "note": "test mirror of the proposed row"},
    {"host": "chinahobbyline.com", "publisher": "CNHL (ChinaHobbyLine)", "publisher_class": "manufacturer", "terms": "silent", "cost": "free", "robots": "allowed", "access": "structured", "licence": "unknown", "read_on": "2026-10-10", "note": "test mirror of the proposed row"},
    {"host": "speedybee.com", "publisher": "SpeedyBee", "publisher_class": "manufacturer", "terms": "silent", "cost": "free", "robots": "allowed", "access": "http", "licence": "unknown", "read_on": "2026-10-10", "note": "test mirror of the proposed row"},
]


@pytest.fixture(scope="module")
def b():
    """The batch B adapters, registered for this module only: the modules register themselves on import, and the names that were
    not in the registry before are removed afterwards, so `test_adapters.py`'s registry-vs-register check keeps its view until the
    lead wires the modules in (then they are already registered and nothing is removed)."""
    before = set(REGISTRY)
    from rotorforge_scrape.adapters.manufacturers import axisflying, cnhl, dalprop, diatone, foxeer, gemfan, geprc, hqprop, speedybee, tattu

    ns = SimpleNamespace(HQPROP=hqprop.HQPROP, CNHL=cnhl.CNHL, SPEEDYBEE=speedybee.SPEEDYBEE, GEMFAN=gemfan.GEMFAN, TATTU=tattu.TATTU, FOXEER=foxeer.FOXEER,
                         GEPRC=geprc.GEPRC, DIATONE=diatone.DIATONE, DALPROP=dalprop.DALPROP, AXISFLYING=axisflying.AXISFLYING)
    ns.BUILT = (ns.HQPROP, ns.CNHL, ns.SPEEDYBEE)
    ns.PLACEHOLDERS = (ns.GEMFAN, ns.TATTU, ns.FOXEER, ns.GEPRC, ns.DIATONE, ns.DALPROP, ns.AXISFLYING)
    for a in ns.BUILT + ns.PLACEHOLDERS:
        REGISTRY[a.name] = a  # idempotent: a module imported earlier in the session registered on that import
    yield ns
    for name in set(REGISTRY) - before:
        REGISTRY.pop(name)


def batch_b_register(tmp_path: Path) -> Path:
    """The repository register plus the batch B rows (a row already present in the repository wins)."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    present = {r["host"] for r in data["hosts"]}
    data["hosts"] += [r for r in BATCH_B_ROWS if r["host"] not in present]
    p = tmp_path / "access_register.json"
    p.write_text(json.dumps(data))
    return p


def capture(url: str, content_type: str = "text/html") -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 10, 10), content_type=content_type, sha256="0" * 64, path="/tmp/x.html")


def runtime_for(tmp_path: Path, sess: FakeSession, robots_hosts: dict[str, str]):
    return make_runtime(tmp_path, sess, NOW, robots_texts={host: fixture_text(fx, "robots.txt") for host, fx in robots_hosts.items()}, register_path=batch_b_register(tmp_path))


def test_batch_b_adapters_are_registered_with_the_right_shape(b):
    for a in b.BUILT + b.PLACEHOLDERS:
        assert REGISTRY[a.name] is a and a.kind == "manufacturer" and a.describe()["kind"] == "manufacturer" and a.brand and a.note
    for a in b.BUILT:
        assert a.status == "built" and a.seeds and (FIXTURES / a.hosts[0] / "robots.txt").exists(), a.name
    for a in b.PLACEHOLDERS:
        assert a.status == "placeholder" and a.seeds == (), a.name
    assert b.HQPROP.platform == "custom" and b.CNHL.platform == "shopify" and b.SPEEDYBEE.platform == "custom" and b.GEPRC.platform == "woocommerce" and b.DIATONE.platform == "shopify"
    assert b.CNHL.route.value == "structured" and b.HQPROP.route.value == "http" and b.AXISFLYING.route.value == "browser" and b.TATTU.route.value == "browser"


# ---------------------------------------------------------------- HQProp (UEESHOP, sitemap discovery)

def test_hqprop_recognises_products_categories_and_size_codes(b):
    hq = b.HQPROP
    assert hq.is_product_url(HQ_ETHIX) and hq.is_product_url(HQ_T36)
    assert not hq.is_product_url("https://hqprop.com/c/5quot-0379") and not hq.is_product_url("https://hqprop.com/art/about-us-a0040.html")
    assert not hq.is_product_url("https://hqprop.com") and not hq.is_product_url("https://other.example/some-prop-p0459.html")
    assert hq.category_of(title="HQProp T3.6X3X3 Grey (2CW+2CCW)-Poly Carbonate-1.5MM") == "propeller" and hq.category_of(url=HQ_ETHIX) == "propeller"
    assert hq.category_of(url="https://hqprop.com/hqprop-2207-5-1750kv-motor-p0500.html") == "motor" and hq.category_of(url="https://hqprop.com/c/standoffs-0397") is None
    assert hq.mpn_of("HQProp T3.6X3X3 Grey (2CW+2CCW)-Poly Carbonate-1.5MM") == "T3.6X3X3"
    assert hq.mpn_of(None, handle="hqprop-t36x3x3-grey-2cw2ccw-poly-carbonate-15mm-p0567.html") == "T36X3X3"  # the slug drops the dot: a stable code without the site id
    assert hq.mpn_of("HQ Ultralight Whoop Prop 1.2X0.8X3(31MM) Light Grey (2CW+2CCW)-PC-1MM Shaft") == "1.2X0.8X3"
    assert hq.mpn_of("Thin Electric Pusher Prop 7X8X3R (2CW)") == "7X8X3R"
    assert hq.mpn_of("Ethix P2 Pickle Prop (2CW+2CCW)-Poly Carbonate", handle="ethix-p2-pickle-prop-2cw2ccw-poly-carbonate-p0459.html") == "ETHIX-P2"
    assert hq.mpn_of("Swag Hat", handle="hqprop-hat-p0100.html") is None  # no code → held for a human, never invented


def test_hqprop_parse_specs_records_the_layout_gap(b):
    """The saved page states Propeller Diameter 5.1 inch, Pitch 2.9, Blades 3, Weight 3.8 g as 'Key: value' lines separated by <br>
    inside a <div>; the engine's HTML parser reads tables, <dl> and <li>/<p> lines, so nothing typed comes out. The adapter note says
    so; when the engine learns the layout this test is the signal to update both."""
    html = fixture_text("hqprop.com", "product_ethix-p2_excerpt.html")
    assert "Propeller Diameter: 5.1 inch" in html and "Blades : 3" in html and "Weight :3.8g" in html and "EthixP2-PK-PC" in html
    rec = b.HQPROP.parse_specs(capture(HQ_ETHIX), html.encode(), "propeller", "ETHIX-P2", "Ethix P2 Pickle Prop")
    assert rec.brand == "HQProp" and rec.source.publisher == "HQProp" and rec.mpn == "EthixP2-PK-PC" and rec.derivation.value == "parsed_html"
    assert "MPN EthixP2-PK-PC: HQProp's model number as the page prints it, not the code ETHIX-P2 its title or slug carries" in rec.notes
    assert not rec.fields.get("diameter_in") and not rec.fields.get("blades"), "the engine now reads <br>-separated spec lines: update the HQProp adapter note and this test"
    assert "parser does not read this layout" in b.HQPROP.note


def test_hqprop_discovery_files_the_sitemap_products(b, tmp_path):
    sess = FakeSession()
    sess.add(HQ_SITEMAP, 200, fixture_bytes("hqprop.com", "sitemap_excerpt.xml"), "text/xml")
    rt = runtime_for(tmp_path, sess, {"hqprop.com": "hqprop.com"})
    pages, children = parse_sitemap(fixture_bytes("hqprop.com", "sitemap_excerpt.xml"))
    expected = [u for u in pages if b.HQPROP.is_product_url(u)]
    assert children == [] and len(expected) >= 40 and len(pages) - len(expected) >= 50  # category, article and account pages are not products
    rep = jobs.discover("hqprop", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(expected) and sess.urls() == [HQ_SITEMAP]  # robots.txt came from the saved fixture, no second request
    fr = Frontier(rt.settings.frontier_dir, "hqprop")
    assert set(fr.records) == set(expected) and all(r.kind == "product" for r in fr.records.values())
    # the sitemap branch names each URL from what the adapter can read in it (category, MPN), as the products.json and index-page
    # branches do, so refresh_specs does not hold every record for a human (found by this batch, fixed in jobs.discover)
    assert fr.records[HQ_T36].meta == {"category": "propeller", "mpn": "T36X3X3"} and fr.records[HQ_ETHIX].meta["category"] == "propeller"
    assert b.HQPROP.category_of(HQ_T36) == "propeller" and b.HQPROP.mpn_of(None, handle=HQ_T36) == "T36X3X3"
    assert not any("/c/" in u for u in fr.records)


# ---------------------------------------------------------------- CNHL (Shopify, products.json discovery)

def test_cnhl_products_json_gives_categories_and_stock_numbers(b):
    cnhl = b.CNHL
    prods = shopify_products(fixture_bytes("chinahobbyline.com", "products_limit5.json"), "https://chinahobbyline.com/")
    assert len(prods) == 5 and {p.product_type for p in prods} == {"Lipo", "Toys"}
    six_s = next(p for p in prods if p.handle == "cnhl-speedy-pizza-2200mah-6s-120c-lipo-battery")
    assert six_s.url == CNHL_6S and cnhl.is_product_url(six_s.url) and cnhl.category_of(six_s.url, six_s.product_type, six_s.title, six_s.tags) == "battery"
    assert cnhl.mpn_of(six_s.title, six_s.variants[0].sku, six_s.handle) == "2201206PZ" and six_s.variants[0].sku == "2201206PZ US"  # the warehouse token is not part of the stock number
    assert [v.options for v in six_s.variants] == [["US"], ["Global"]] and six_s.variants[0].grams == 315
    racing = next(p for p in prods if "Racing Series" in p.title)
    assert cnhl.mpn_of(racing.title, racing.variants[-1].sku) == "620903BT80" and cnhl.category_of(product_type=racing.product_type) == "battery"
    car = next(p for p in prods if p.product_type == "Toys")
    assert cnhl.category_of(car.url, car.product_type, car.title, car.tags) is None  # RC cars are not catalogue parts
    assert cnhl.category_of(product_type="Li-ion") == "battery" and cnhl.category_of(product_type="Charger") == "charger"
    assert not cnhl.is_product_url("https://chinahobbyline.com/collections/all") and not cnhl.is_product_url("https://chinahobbyline.com/pages/terms-and-conditions")
    assert cnhl.seeds == ("https://chinahobbyline.com/products.json",)


def test_cnhl_parse_specs_reads_the_spec_table_partly(b):
    html = fixture_text("chinahobbyline.com", "product_speedy-pizza-2200mah-6s_excerpt.html")
    pairs = spec_pairs(html)
    assert pairs["Capacity"] == "2200mAh" and pairs["Cell Count"] == "6S" and pairs["Discharge Rating"] == "120C" and pairs["Output Connector"] == "XT60 Plug"
    assert pairs["Approx. Weight"].startswith("315g") and pairs["Stock Number"] == "2201206PZ"
    rec = b.CNHL.parse_specs(capture(CNHL_6S), html.encode(), "battery", "2201206PZ")
    assert rec.brand == "CNHL" and rec.fields["capacity_mah"] == 2200 and rec.fields["dims"] == {"l_mm": 117.0, "w_mm": 38.0, "h_mm": 36.0}
    for key in ("Cell Count", "Discharge Rating", "Output Connector", "Approx. Weight"):
        assert key not in rec.unmapped, key  # the battery synonyms (CAT-026; tests_scrape/test_normalise.py has the values)
    assert rec.fields["mass_g"] == 315 and rec.fields["cells"] == 6 and "cells_min" not in rec.fields
    assert "fields found: capacity_mah, cells" in b.CNHL.note


def test_cnhl_discovery_files_products_json(b, tmp_path):
    sess = FakeSession()
    sess.add(CNHL_PJ1, 200, fixture_bytes("chinahobbyline.com", "products_limit5.json"), "application/json")
    rt = runtime_for(tmp_path, sess, {"chinahobbyline.com": "chinahobbyline.com"})
    rep = jobs.discover("cnhl", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 5 and sess.urls() == [CNHL_PJ1]  # five products: one page, no second request
    fr = Frontier(rt.settings.frontier_dir, "cnhl")
    rec = fr.records[CNHL_6S]
    assert rec.kind == "product" and rec.meta["category"] == "battery" and rec.meta["mpn"] == "2201206PZ" and rec.meta["sku"] == "2201206PZ US"
    car = next(r for r in fr.records.values() if "drift-rc-car" in r.url)
    assert car.meta["category"] is None  # filed, held later: a human names it or it is dropped
    assert jobs.discover("cnhl", rt=rt, dry_run=True)["skipped"].startswith("dry run")


# ---------------------------------------------------------------- SpeedyBee (BigCommerce, sitemap-index discovery)

def test_speedybee_slugs_categories_and_specs(b):
    sb = b.SPEEDYBEE
    assert sb.is_product_url(SB_FC) and sb.is_product_url(SB_STACK) and sb.is_product_url("https://www.speedybee.com/speedybee-bee25-frame/")
    for u in ("https://www.speedybee.com/stack/", "https://www.speedybee.com/products/", "https://www.speedybee.com/privacy-policy/", "https://www.speedybee.com/"):
        assert not sb.is_product_url(u), u
    assert sb.category_of(url=SB_FC) == "flight_controller" and sb.category_of(url=SB_STACK) == "stack"
    assert sb.category_of(url="https://www.speedybee.com/speedybee-f7-v3-bl32-50a-4-in-1-esc/") == "esc"
    assert sb.category_of(url="https://www.speedybee.com/speedybee-bee25-frame/") == "frame" and sb.category_of(title="SpeedyBee Goggles BEC") == "regulator"
    assert sb.category_of(url="https://www.speedybee.com/speedybee-bee35-3-5-inch-drone-hd-o3-air-unit-fpv/") is None  # a complete drone is not a part
    assert sb.mpn_of("SpeedyBee F7 V3 Flight Controller", sku="SPEEDYBEE-F7V3") == "SPEEDYBEE-F7V3"
    assert sb.mpn_of(None, handle="speedybee-f7-v3-flight-controller") == "F7-V3-FLIGHT-CONTROLLER" and sb.mpn_of(None, handle="stack") is None
    html = fixture_text("speedybee.com", "product_f7-v3-flight-controller_excerpt.html")
    rec = sb.parse_specs(capture(SB_FC), html.encode(), "flight_controller", "F7-V3-FLIGHT-CONTROLLER", "SpeedyBee F7 V3 Flight Controller")
    assert rec.brand == "SpeedyBee" and rec.fields["mcu"] == "STM32F722" and rec.fields["imus"] == ["BMI270"] and rec.fields["uarts"] == 5
    assert rec.fields["mount_mm"] == "30.5x30.5" and rec.fields["mass_g"] == 10.7 and rec.fields["dims"] == {"l_mm": 41.0, "w_mm": 38.0, "h_mm": 8.1}
    assert rec.fields["cells_min"] == 3 and rec.fields["cells_max"] == 6 and "SpeedyBee_F7V3_Stack_Manual_EN.pdf" in html  # 'Power Input: 3S - 6S Lipo' (CAT-028); the manual is a linked file for SCR-018


def test_speedybee_discovery_walks_the_sitemap_index(b, tmp_path):
    products_child = "https://www.speedybee.com/xmlsitemap.php?type=products&page=1"
    child_xml = ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                 f"<url><loc>{SB_FC}</loc></url><url><loc>{SB_STACK}</loc></url><url><loc>https://www.speedybee.com/stack/</loc></url></urlset>")
    sess = FakeSession()
    sess.add(SB_INDEX, 200, fixture_bytes("speedybee.com", "xmlsitemap_index.xml"), "text/xml")
    sess.add(products_child, 200, child_xml, "text/xml")  # synthetic child built here; the index is the saved one
    rt = runtime_for(tmp_path, sess, {"www.speedybee.com": "speedybee.com"})
    rep = jobs.discover("speedybee", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 2
    assert sess.urls()[0] == SB_INDEX and products_child in sess.urls() and all(u.startswith("https://www.speedybee.com/") for u in sess.urls())
    assert len(sess.urls()) <= 7  # the index, the conventional /sitemap.xml (404 here), five children: no product page is fetched by discovery
    fr = Frontier(rt.settings.frontier_dir, "speedybee")
    assert set(fr.records) == {SB_FC, SB_STACK} and all(r.kind == "product" and r.meta == sb_meta(b, u) for u, r in fr.records.items())  # named from the URL
    assert sb_meta(b, SB_FC) == {"category": "flight_controller", "mpn": "F7-V3-FLIGHT-CONTROLLER"} and sb_meta(b, SB_STACK)["category"] == "stack"
    assert "https://www.speedybee.com/stack/" not in fr.records


def sb_meta(b, url: str) -> dict:
    """The frontier meta discovery gives a SpeedyBee sitemap URL: what the adapter names from the URL alone."""
    return {"category": b.SPEEDYBEE.category_of(url), "mpn": b.SPEEDYBEE.mpn_of(None, None, url.rstrip("/").rsplit("/", 1)[-1])}


# ---------------------------------------------------------------- placeholders: never fetched, still name their parts

def test_placeholders_are_skipped_by_discovery_without_a_request(b, tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW)
    for a in b.PLACEHOLDERS:
        rep = jobs.discover(a.name, rt=rt)
        assert rep["added"] == 0 and rep["skipped"] and "placeholder" in rep["skipped"] and a.note in rep["skipped"], a.name
    assert sess.calls == []


def test_placeholder_adapters_recognise_their_own_sites(b):
    geprc, foxeer, diatone, dalprop, gemfan, tattu, axis = b.GEPRC, b.FOXEER, b.DIATONE, b.DALPROP, b.GEMFAN, b.TATTU, b.AXISFLYING
    assert geprc.is_product_url("https://geprc.com/product/gep-domain4-2-frame/") and not geprc.is_product_url("https://geprc.com/product-category/frames/")
    assert geprc.category_of(url="https://geprc.com/product/gep-domain4-2-frame/") == "frame" and geprc.mpn_of(None, handle="gep-domain4-2-frame") == "GEP-DOMAIN4-2"
    assert geprc.mpn_of("GEP-PX3 Frame - GEPRC") == "GEP-PX3" and geprc.mpn_of(None, handle="https://geprc.com/product/gep-tg-frame/") == "GEP-TG"
    assert "spider, crawl, or scrape" in geprc.note
    cam = "https://www.foxeer.com/foxeer-micro-toothless-2-fov-switchable-fpv-starlight-camera-1-2-sensor-super-hdr-g-281"
    assert foxeer.is_product_url(cam) and not foxeer.is_product_url("https://www.foxeer.com/termsconditions-a-3")
    assert foxeer.category_of(url=cam) == "camera" and foxeer.category_of(title="Foxeer Reaper Infinity 5.8G VTX") == "vtx" and foxeer.category_of(title="Foxeer Lollipop 4 Antenna") == "antenna"
    assert "data mining, robots" in foxeer.note
    assert diatone.is_product_url("https://www.diatone.us/products/diatone-micro-bec") and not diatone.is_product_url("https://www.diatone.us/pages/terms-and-conditions")
    assert diatone.category_of(title="DIATONE Micro BEC") == "regulator" and diatone.category_of(title="Roma F5 V2 Frame Kit") == "frame" and diatone.category_of(title="MAMBA F722 MK4 Stack") == "stack"
    assert dalprop.is_product_url("http://dalprop.com/DALprop-TJ5045-Propeller-g-57.html") and dalprop.category_of() == "propeller"
    assert dalprop.mpn_of("Factory wholesale Dalprop 3 blade TJ5045 Propeller") == "TJ5045" and dalprop.mpn_of(None, handle="Dalprop-T5045BN-Propeller-g-56.html") == "T5045BN"
    assert dalprop.mpn_of("DALProp Cyclone T5146.5 V2 Freestyle 3-Blade Propeller (Set of 4)") == "T5146.5" and "parked" in dalprop.note
    assert gemfan.is_product_url("https://www.gemfanhobby.com/gemfan-8040-3-high-altitude-propeller-pc.html") and not gemfan.is_product_url("https://www.gemfanhobby.com/")
    assert gemfan.mpn_of("Gemfan 8040-3 High-altitude propeller pc") == "8040-3" and gemfan.mpn_of("Gemfan 1811-3 Propellers for 45mm Micro FPV Drones") == "1811-3"
    assert gemfan.mpn_of(None, handle="gemfan-hurricane-51466-mck-v2-3-blade-propeller.html") == "51466" and gemfan.category_of(url="https://www.gemfanhobby.com/gemfan-8040-3-high-altitude-propeller-pc.html") == "propeller"
    assert "HTTP 403" in gemfan.note
    assert tattu.is_product_url("https://genstattu.com/tattu-4500mah-6s-95c-22-2v-lipo-battery-xt90-plug-r-line-1-0/") and tattu.is_product_url("https://genstattu.com/tattu-3s1p-75c-11-1v-650mah-lipo-battery-pack-with-xt30-plug.html")
    assert tattu.is_product_url("https://www.grepow.com/uav-battery/tattu-pro-12s-22000mah-45-6v-25c-lipo-smart-drone-battery.html")
    assert not tattu.is_product_url("https://genstattu.com/tattu-batteries/") and not tattu.is_product_url("https://www.grepow.com/terms-of-service.html")
    assert tattu.category_of(title="Tattu 4500mAh 6S 95C 22.2V Lipo Battery | XT90 Plug | R-Line 1.0") == "battery" and tattu.category_of(title="Tattu TA1500 Smart Charger") == "charger"
    assert tattu.mpn_of("Tattu 4500mAh 6S 95C 22.2V Lipo Battery") is None and "CAPTCHA" in tattu.note and "prohibit" in tattu.note
    pages, _ = parse_sitemap(fixture_bytes("axisflying.com", "sitemap_excerpt.xml"))
    products = [u for u in pages if axis.is_product_url(u)]
    assert len(products) == 40 and len(pages) - len(products) >= 100 and all("/products/" in u for u in products)
    assert axis.category_of(url="https://www.axisflying.com/products/manta7-frame") == "frame" and axis.category_of(url="https://www.axisflying.com/products/bando-5-se-power-kit") is None
    assert axis.mpn_of(None, handle="motor-az6215-12s") == "AZ6215" and axis.mpn_of(None, handle="modular-motor-af2406-4-6s") == "AF2406"
    assert axis.category_of(url="https://www.axisflying.com/products/motors-az7215-8-12s") == "motor" and "needs browser" in axis.note


def test_robots_fixtures_match_the_register_claims():
    """The proposed register rows say robots 'allowed' for the product paths of every batch B host that answered; the saved files agree,
    and the AI-crawler groups on the BigCommerce stores do not name our token."""
    rc = RobotsCache(None)
    for host, fx in (("hqprop.com", "hqprop.com"), ("chinahobbyline.com", "chinahobbyline.com"), ("www.speedybee.com", "speedybee.com"), ("www.axisflying.com", "axisflying.com"),
                     ("genstattu.com", "genstattu.com"), ("www.gemfanhobby.com", "gemfanhobby.com"), ("www.grepow.com", "grepow.com"), ("www.foxeer.com", "foxeer.com"), ("www.diatone.us", "diatone.us")):
        rc.load_text(host, fixture_text(fx, "robots.txt"))
    assert rc.allowed(HQ_ETHIX) and rc.allowed(HQ_SITEMAP) and not rc.allowed("https://hqprop.com/account/") and not rc.allowed("https://hqprop.com/static/x.png")
    assert rc.allowed("https://chinahobbyline.com/products.json") and rc.allowed(CNHL_6S) and not rc.allowed("https://chinahobbyline.com/checkout")
    assert rc.allowed(SB_FC) and rc.allowed(SB_INDEX) and not rc.allowed("https://www.speedybee.com/cart.php")
    assert rc.allowed("https://www.axisflying.com/products/manta7-frame") and not rc.allowed("https://www.axisflying.com/ajax/x") and rc.sitemaps("www.axisflying.com") == ["https://www.axisflying.com/www-axisflying-com-sitemap.xml"]
    assert rc.allowed("https://genstattu.com/tattu-4500mah-6s-95c-22-2v-lipo-battery-xt90-plug-r-line-1-0/") and rc.crawl_delay("genstattu.com") is None
    ai_group = Robots.parse(fixture_text("genstattu.com", "robots.txt")).group_for("GPTBot")
    assert ai_group is not None and ai_group.crawl_delay == 10 and "claudebot" in ai_group.agents and "rotorforge" not in ai_group.agents
    assert rc.allowed("https://www.gemfanhobby.com/gemfan-8040-3-high-altitude-propeller-pc.html") and rc.sitemaps("www.gemfanhobby.com") == ["https://www.gemfanhobby.com/sitemap.xml", "https://www.gemfanhobby.com/llms.txt"]
    assert rc.allowed("https://www.grepow.com/uav-battery/x.html") and not rc.allowed("https://www.grepow.com/admin/")
    assert rc.allowed("https://www.foxeer.com/foxeer-x-g-281") and rc.allowed("https://www.diatone.us/products.json") and not rc.allowed("https://www.diatone.us/cart/")
    assert not (FIXTURES / "geprc.com").exists()  # robots.txt answered HTTP 403: nothing saved, register row says 'none'


def test_hqprop_names_each_product_by_its_model_number(b):
    """The saved 3X4X3 and 3X4X3V1S pages (2026-11-07) share the size code 3X4X3 their discovery names them by; each prints its own
    model number, which is the part's MPN, so the two are two parts (CAT-055)."""
    plain = b.HQPROP.parse_specs(capture("https://hqprop.com/hq-durable-prop-3x4x3-2cw2ccw-poly-carbonateml-p0098.html"),
                                 fixture_bytes("hqprop.com", "product_3x4x3_excerpt.html"), "propeller", "3X4X3")
    v1s = b.HQPROP.parse_specs(capture("https://hqprop.com/hq-durable-prop-3x4x3v1s-2cw2ccw-poly-carbonate-p0173.html"),
                               fixture_bytes("hqprop.com", "product_3x4x3v1s_excerpt.html"), "propeller", "3X4X3")
    assert (plain.mpn, v1s.mpn) == ("DP-3X4X3-PC", "DP3X4X3V1S-PC") and plain.component_id() != v1s.component_id()
    assert b.HQPROP.mpn_of("Ethix P3.3 Mango Lassi (2CW+2CCW)-Poly Carbonate") == "ETHIX-P3.3"  # the decimal is the model's
