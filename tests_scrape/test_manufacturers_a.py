"""Manufacturer adapters, batch A (SCR-013..015): iFlight, EMAX and the Holybro documentation are built on pages saved 2026-10-10 — the
engine's parsers run on the excerpts, product URLs are told apart from the rest of each sitemap, categories and MPNs come from the real
titles and slugs, and discovery files the frontier through jobs.discover on the fake session; Hobbywing, SunnySky, MAD Components,
BrotherHobby and Matek are placeholders with no seeds, each for a recorded reason (terms, a 403, a JavaScript shell). The modules are
imported inside a module fixture, not at collection: they are not wired into the registry yet, and the registry test in test_adapters.py
checks every built adapter against the main access register, whose rows for these hosts are the lead's to add. The saved robots.txt
files are checked against the verdicts the register rows claim. No test opens the network."""
from __future__ import annotations

import importlib
import json
import re
from datetime import UTC, date, datetime

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters import REGISTRY, register
from rotorforge_scrape.discovery import linked_files, parse_sitemap
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.platforms import detect, jsonld_products, shopify_products
from rotorforge_scrape.robots import RobotsCache
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

MODULES = ("iflight", "emax", "holybro", "brotherhobby", "hobbywing", "sunnysky", "mad", "matek")
NOW = datetime(2026, 10, 10, 23, 0, tzinfo=UTC)
TODAY = date(2026, 10, 10)
IFLIGHT_PRODUCT = "https://shop.iflight.com/xing2-2207-4s-6s-fpv-motor-unibell-pro1464"
EMAX_PRODUCT = "https://shop.emaxmodel.com/products/emax-ecoii-3210-800kv-900kv-1050kv-1200kv-brushless-drone-motor-for-8-10inch-fpv-rc-drone"
EMAX_DETAIL = "https://emaxmodel.com/motor-detail-dark.html?motor=eco-ii-2207"
EMAX_PJ1 = "https://shop.emaxmodel.com/products.json?limit=250&page=1"
HOLYBRO_PAGE = "https://docs.holybro.com/autopilot/pixhawk-6c"
# the batch-A register rows as proposed to the lead (hosts whose terms allow a fetch); a test copy, the main register is not edited here
SILENT_ROWS = (("shop.iflight.com", "iFlight", "http"), ("cdn.iflight.com", "iFlight", "http"), ("emaxmodel.com", "EMAX", "http"), ("shop.emaxmodel.com", "EMAX", "structured"),
               ("docs.holybro.com", "Holybro", "http"))


@pytest.fixture(scope="module", autouse=True)
def batch_a():
    saved = dict(REGISTRY)
    mods = {m: importlib.import_module(f"rotorforge_scrape.adapters.manufacturers.{m}") for m in MODULES}
    for mod in mods.values():  # a module imported earlier in the session registered once; make sure every adapter is in the registry now
        for a in mod.ADAPTERS:
            register(a)
    yield mods
    REGISTRY.clear()
    REGISTRY.update(saved)


def register_with_batch_a_rows(tmp_path):
    rows = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())["hosts"]
    rows += [{"host": h, "publisher": p, "publisher_class": "manufacturer", "terms": "silent", "cost": "free", "robots": "allowed", "access": route, "licence": "unknown",
              "read_on": "2026-10-10", "note": "test copy of the batch-A register row"} for h, p, route in SILENT_ROWS]
    path = tmp_path / "register.json"
    path.write_text(json.dumps({"hosts": rows}))
    return path


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=TODAY, content_type="text/html", sha256="f" * 64, path="/tmp/page.html")


def robots_for(*hosts: str) -> dict[str, str]:
    return {h: fixture_text(h.removeprefix("www."), "robots.txt") for h in hosts}


# ---------------------------------------------------------------- iFlight (OpenCart store, sitemap discovery, 'Key: value' spec lines) ----


def test_iflight_parses_motor_specs_from_the_saved_page(batch_a):
    a = batch_a["iflight"].IFLIGHT
    html = fixture_text("shop.iflight.com", "product_xing2-2207_excerpt.html")
    rec = a.parse_specs(capture(IFLIGHT_PRODUCT), html.encode(), "motor", "XING2 2207", "XING2 2207 4S 6S FPV Motor")
    assert rec.brand == "iFlight" and rec.source.publisher == "iFlight" and rec.derivation.value == "parsed_html" and rec.category == "motor"
    assert rec.fields["kv"] == 1855 and rec.fields["mass_g"] == 31.6 and rec.fields["max_current_a"] == 35.08  # 'KV: 1855KV / 2755KV' → the first variant's value
    assert rec.fields["mount_patterns"] == ["16x16"] and rec.fields["shaft_mm"] == 5
    assert {"Interphase Resistance", "Input Volts", "Max Watt"} <= set(rec.unmapped)  # iFlight's synonyms the normaliser does not know yet (recorded, not patched)
    assert rec.thrust_tables == []
    prods = jsonld_products(html)
    product = next(p for p in prods if p.get("@type") == "Product")
    assert product["sku"] == "204020013871" and product["brand"]["name"] == "iFlight" and product["offers"]["priceCurrency"] == "USD" and product["aggregateRating"]["reviewCount"] == 9
    assert detect(html, IFLIGHT_PRODUCT) == a.platform == "custom" and a.extra["platform_detail"] == "opencart"
    files = linked_files(html, IFLIGHT_PRODUCT)
    assert "cdn.iflight.com" in html and files and all(u.startswith("https://cdn.iflight.com/") and "?x-oss-process=" in u for u in files)  # OSS-processed image URLs are linked files (SCR-018)


def test_iflight_tells_product_urls_from_the_rest_of_the_sitemap(batch_a):
    a = batch_a["iflight"].IFLIGHT
    pages, children = parse_sitemap(fixture_bytes("shop.iflight.com", "sitemap_excerpt.xml"))
    assert len(pages) == 56 and children == []
    accepted = [u for u in pages if a.is_product_url(u)]
    assert IFLIGHT_PRODUCT in accepted and "https://shop.iflight.com/BLITZ-E80-4-IN1-Pro-ESC-G2-Pro1770" in accepted and "https://shop.iflight.com/Borg-H7-Stack-60-ESC-Pro3833" in accepted
    assert "https://shop.iflight.com/index.php?route=product/product&product_id=4011" in accepted and "https://shop.iflight.com/BLITZ-E80-Single-ESC-Pro-1797" in accepted
    assert not any("/runcam-manu12" in u for u in accepted)  # the manufacturer-path duplicates of every product
    assert "https://shop.iflight.com/BOB57-Cinematic-6S-HD-" not in accepted and "https://shop.iflight.com/runcam-manu12?product_id=4011" not in accepted
    assert len(accepted) == 27  # 56 = 28 originals (one malformed) + their 28 /runcam-manu12/ duplicates
    assert not a.is_product_url("https://shop.iflight.com/motion-control-systems-cat34") and not a.is_product_url("https://other.example/x-Pro1464")


def test_iflight_categories_and_mpns_from_real_titles_and_slugs(batch_a):
    a = batch_a["iflight"].IFLIGHT
    assert a.category_of(IFLIGHT_PRODUCT, None, "XING2 2207 4S 6S FPV Motor") == "motor" and a.category_of("https://shop.iflight.com/BOB57-2506-1500KV-6S-FPV-Motor-Pro1786") == "motor"
    assert a.category_of("https://shop.iflight.com/BLITZ-E55-4-IN-1-2-6S-ESC-Pro1694") == "esc" and a.category_of("https://shop.iflight.com/Borg-H7-Stack-60-ESC-Pro3833") == "stack"
    assert a.category_of("https://shop.iflight.com/Borg-H7-Flight-Controller-Pro3832") == "flight_controller" and a.category_of("https://shop.iflight.com/AOS-Cine25-EVO-Frame-Kit-Pro1965") == "frame"
    assert a.category_of("https://shop.iflight.com/Commando-8-Pro-Radio-Transmitter-Pro2391") == "radio"
    for finished_or_spare in ("https://shop.iflight.com/Nazgul-XL5-ECO-6S-Pro2193", "https://shop.iflight.com/Chimera7-Pro-V2-6S-O4-HD-Pro2259", "https://shop.iflight.com/Defender-20-Lite-X-Pro3983",
                              "https://shop.iflight.com/Replacement-Rotor-Bell-for-XING2-2306-Pro1652", "https://shop.iflight.com/ipower-motor-gm110-10-brushless-gimbal-motor-pro1297",
                              "https://shop.iflight.com/SONY-ZV-E10-Plate-Kit-for-Chimera7-Pro-Pro-1814", "https://shop.iflight.com/index.php?route=product/product&product_id=4011"):
        assert a.category_of(finished_or_spare) is None, finished_or_spare
    assert a.mpn_of("XING2 2207 4S 6S FPV Motor", "204020013871") == "XING2 2207" and a.mpn_of(None, None, "XING2-2207-4S-6S-FPV-Motor-Unibell-Black-for-Nazgul-Evoque-F5-pro1610") == "XING2 2207"
    assert a.mpn_of("BLITZ-E80-4-IN1-Pro-ESC-G2-Pro1770") == "BLITZ E80" and a.mpn_of("BLITZ-Mini-E55S-4-IN-1-ESC-Pro2062") == "BLITZ MINI E55S" and a.mpn_of("BLITZ-E80-Single-ESC-Pro-1797") == "BLITZ E80"
    assert a.mpn_of("Borg-H7-Stack-60-ESC-Pro3833") == "BORG H7 STACK 60" and a.mpn_of("xing2-2306-4s-6s-fpv-motor-unibell-pro1465") == "XING2 2306" and a.mpn_of("BOB57-2506-1500KV-6S-FPV-Motor-Pro1786") == "BOB57 2506"
    assert a.mpn_of("Nazgul-XL5-ECO-6S-Pro2193", sku="S-123") == "S-123" and a.mpn_of("Defender-20-Lite-X-Pro3983") is None


def test_iflight_discovery_files_the_sitemap_through_jobs(tmp_path, batch_a):
    sess = FakeSession()
    sess.add("https://shop.iflight.com/sitemap.xml", 200, fixture_bytes("shop.iflight.com", "sitemap_excerpt.xml"), "application/xml")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_for("shop.iflight.com"), register_path=register_with_batch_a_rows(tmp_path))
    assert rt.fetcher.robots.crawl_delay("shop.iflight.com") == 10.0 and rt.fetcher.robots.allowed(IFLIGHT_PRODUCT) and not rt.fetcher.robots.allowed("https://shop.iflight.com/index.php?route=product/search")
    rep = jobs.discover("iflight", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 27 and rep["frontier"]["discovered"] == 27
    fr = Frontier(rt.settings.frontier_dir, "iflight")
    assert fr.records[IFLIGHT_PRODUCT].kind == "product" and all(r.kind == "product" for r in fr.records.values()) and not any("runcam-manu12" in u for u in fr.records)
    assert sess.urls() == ["https://shop.iflight.com/sitemap.xml"]  # the sitemap only; no product page is fetched by discovery
    assert rt.fetcher.pacer.state("shop.iflight.com").requests == 1


# ---------------------------------------------------------------- EMAX (Shopify store + static directory) ---------------------------------


def test_emax_shop_products_json_gives_categories_and_mpns(batch_a):
    a = batch_a["emax"].EMAX
    prods = shopify_products(fixture_bytes("shop.emaxmodel.com", "products_limit5.json"), "https://shop.emaxmodel.com/")
    assert len(prods) == 5 and all(p.vendor == "Emax" for p in prods)
    by_handle = {p.handle: p for p in prods}
    motor = by_handle["emax-ecoii-3210-800kv-900kv-1050kv-1200kv-brushless-drone-motor-for-8-10inch-fpv-rc-drone"]
    assert motor.product_type == "Motor" and [v.options[0] for v in motor.variants] == ["800KV", "900KV", "1050KV", "1200KV"] and motor.variants[0].sku == "0101096182" and motor.variants[0].grams == 300
    assert a.category_of(motor.url, motor.product_type, motor.title, motor.tags) == "motor" and a.mpn_of(motor.title, motor.variants[0].sku, motor.handle) == "ECOII-3210"
    m3214 = by_handle["emax-eco-ii-3214-brushless-motor"]
    assert a.mpn_of(m3214.title, None, m3214.handle) == "ECOII-3214" and a.mpn_of(None, None, m3214.handle) == "ECOII-3214"
    e3 = by_handle["emax-e3-series-0702b-35000kv-brushless-motors"]
    assert a.category_of(e3.url, e3.product_type, e3.title) == "motor" and a.mpn_of(e3.title, "0101096168", e3.handle) == "E3-0702"
    lipo = by_handle["emax-1s-270mah-hv-em2-0-lipo-battery"]
    assert a.category_of(lipo.url, lipo.product_type, lipo.title) == "battery" and a.mpn_of(lipo.title, "0112012047", lipo.handle) == "0112012047"  # no motor series: EMAX's product code
    assert a.is_product_url(motor.url) and a.is_product_url("https://shop.emaxmodel.com/collections/tinyhawk-aero/products/emax-tinyhawk-aero-65mm-1s-fpv-racing-whoop-bnf")
    assert not a.is_product_url("https://shop.emaxmodel.com/collections/all") and not a.is_product_url("https://shop.emaxmodel.com/pages/about")


def test_emax_shop_page_parse_records_what_the_parser_reads_and_what_it_does_not(batch_a):
    a = batch_a["emax"].EMAX
    html = fixture_text("shop.emaxmodel.com", "product_ecoii-3210_excerpt.html")
    assert detect(html, EMAX_PRODUCT) == "shopify" == a.platform and html.count("<table") == 4 and "Voltage V" in html and "HQ8045 3-blade propeller" in html
    rec = a.parse_specs(capture(EMAX_PRODUCT), html.encode(), "motor", "ECOII-3210")
    assert rec.brand == "EMAX" and rec.fields["mass_g"] == 99.0 and rec.fields["mount_patterns"] == ["19x19"] and rec.fields["mount_screw"] == "M3"
    # the record of the gap (the promote rules in docs/DATA.md decide the rest): KV is the row key of the 'By KV option' table, the per-KV cells are prose, and the thrust tables name their
    # propeller in the heading above the table, so the engine files none of them. When the parser learns this layout these two lines change.
    assert "kv" not in rec.fields and {"800KV", "900KV", "1050KV", "1200KV"} <= set(rec.unmapped) and rec.unmapped["800KV"].startswith("6–8S · 8–10″ prop · 58mΩ")
    assert rec.thrust_tables == []


def test_emax_directory_pages_are_classified_and_parsed(batch_a):
    a = batch_a["emax"].EMAX
    pages, _ = parse_sitemap(fixture_bytes("emaxmodel.com", "sitemap_excerpt.xml"))
    assert len(pages) == 31
    products = [u for u in pages if a.is_product_url(u)]
    assert EMAX_DETAIL in products and all(re.search(r"/(?:motor|control|propeller)-detail-dark\.html\?", u) for u in products) and len(products) == 21
    assert not any(a.is_product_url(u) for u in pages if "servo-detail" in u or "fpv-detail" in u or u.endswith(("motors-dark.html", "product-guide.html", "inquiry.html", "emaxmodel.com/")))
    assert a.category_of(EMAX_DETAIL) == "motor" and a.category_of("https://emaxmodel.com/propeller-detail-dark.html?product=avan-micro-2-inch-propeller-6-cw-6-ccw-bulk-pack") == "propeller"
    assert a.category_of("https://emaxmodel.com/control-detail-dark.html?product=babyhawk-ii-hd-part-b-aio-flight-controller-esc-board") == "stack"
    assert a.category_of("https://emaxmodel.com/control-detail-dark.html?product=mini-magnum-2-f4-blheli32-35amp-6s") == "stack"
    assert a.category_of("https://emaxmodel.com/control-detail-dark.html?product=mini-magnum2-parts-f4-flight-controller-main-board") == "flight_controller"
    assert a.category_of("https://emaxmodel.com/control-detail-dark.html?product=mini-magnum2-parts-vtx-board") == "vtx"
    assert a.category_of("https://emaxmodel.com/servo-detail-dark.html?servo=emax-rc-servos-es9054ii-high-voltage-magnetic-encoder-radio-control-servos") is None
    assert a.mpn_of(EMAX_DETAIL) == "ECOII-2207" and a.mpn_of("motor-detail-dark.html?motor=mt1806-1430kv") == "MT-1806" and a.mpn_of("motor-detail-dark.html?motor=gtii-2212t") == "GTII-2212T"
    assert a.mpn_of("motor-detail-dark.html?motor=e3-2808") == "E3-2808" and a.mpn_of("ECO II 2207 Brushless Motor") == "ECOII-2207"
    html = fixture_text("emaxmodel.com", "motor-detail_eco-ii-2207_excerpt.html")
    rec = a.parse_specs(capture(EMAX_DETAIL), html.encode(), "motor", "ECOII-2207")
    assert rec.fields["stator_dia_mm"] == 22 and rec.fields["stator_len_mm"] == 7 and rec.fields["kv"] == 1700  # 'KV Options: 1700KV, 1900KV, 2400KV' → the first option (variant question)
    assert "mass_g" not in rec.fields and rec.unmapped["SKU"].startswith("ECO222071700")  # the shell carries no weight: the tables come from data/motor-eco-ii-2207.js
    assert 'src="data/motors-data.js' in html and detect(html, EMAX_DETAIL) == "custom"


def test_emax_discovery_files_both_hosts_through_jobs(tmp_path, batch_a):
    sess = FakeSession()
    sess.add(EMAX_PJ1, 200, fixture_bytes("shop.emaxmodel.com", "products_limit5.json"), "application/json")
    sess.add("https://emaxmodel.com/sitemap.xml", 200, fixture_bytes("emaxmodel.com", "sitemap_excerpt.xml"), "application/xml")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_for("shop.emaxmodel.com", "emaxmodel.com"), register_path=register_with_batch_a_rows(tmp_path))
    rep = jobs.discover("emax", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 5 + 21  # five shop products from products.json, 21 directory detail pages from the sitemap excerpt
    fr = Frontier(rt.settings.frontier_dir, "emax")
    shop = fr.records[EMAX_PRODUCT]
    assert shop.kind == "product" and shop.meta["category"] == "motor" and shop.meta["mpn"] == "ECOII-3210" and shop.meta["sku"] == "0101096182" and shop.meta["vendor"] == "Emax"
    detail = fr.records[EMAX_DETAIL]  # sitemap discovery files the category and MPN the adapter reads off the URL (file_urls meta_for)
    assert detail.kind == "product" and detail.meta["category"] == "motor" and detail.meta["mpn"] == "ECOII-2207"
    assert sess.urls() == [EMAX_PJ1, "https://emaxmodel.com/sitemap.xml"] and rt.fetcher.robots.sitemaps("emaxmodel.com") == ["https://emaxmodel.com/sitemap.xml"]


# ---------------------------------------------------------------- Holybro documentation (GitBook) -----------------------------------------


def test_holybro_docs_adapter_on_the_saved_toc_page(batch_a):
    a = batch_a["holybro"].HOLYBRO
    html = fixture_text("docs.holybro.com", "page_pixhawk-6c_nav_excerpt.html")
    assert detect(html, HOLYBRO_PAGE) == "docs" == a.platform and "~gitbook" in html
    hrefs = sorted(set(re.findall(r'href="(/[^"]+)"', html)))
    assert "/autopilot/pixhawk-6c/technical-specification" in hrefs and "/company/about-us" in hrefs and "/ubec" in hrefs and len(hrefs) == 27
    accepted = [h for h in hrefs if a.is_product_url("https://docs.holybro.com" + h)]
    assert "/autopilot/pixhawk-6c/technical-specification" in accepted and "/esc/current-sensor-scale" in accepted and "/peripherals/as1318c-airspeed-sensor" in accepted and "/ubec" in accepted
    assert not any(h.startswith("/company/") for h in accepted) and "/autopilot/controller-comparison" not in accepted
    assert not a.is_product_url("https://docs.holybro.com/welcome") and not a.is_product_url("https://docs.holybro.com/sitemap.xml") and not a.is_product_url("https://docs.holybro.com/llms.txt")
    assert a.category_of(HOLYBRO_PAGE) == "flight_controller" and a.category_of("https://docs.holybro.com/esc/current-sensor-scale") == "esc"
    assert a.category_of("https://docs.holybro.com/peripherals/as1318c-airspeed-sensor") == "sensor" and a.category_of("https://docs.holybro.com/power-module-and-pdb/power-module-comparison") == "pdb"
    assert a.category_of("https://docs.holybro.com/drone-development-kit/s500-frame-kit") is None and a.category_of(None, None, "Pixhawk 6C | Holybro") is None
    assert a.mpn_of(None, None, "https://docs.holybro.com/autopilot/pixhawk-6c/technical-specification") == "PIXHAWK-6C" and a.mpn_of("Pixhawk 6C | Holybro") == "PIXHAWK-6C"
    assert a.mpn_of(None, None, "/autopilot/kakute-h7-v1-v2-mini/kakute-h7-v2/overview") == "KAKUTE-H7-V2" and a.mpn_of(None, None, "https://docs.holybro.com/ubec") == "UBEC"
    rec = a.parse_specs(capture(HOLYBRO_PAGE), html.encode(), "flight_controller", "PIXHAWK-6C", "Pixhawk 6C")
    assert rec.fields == {} and rec.thrust_tables == [] and rec.brand == "Holybro"  # the record of the gap: GitBook renders the document body client-side; the .md route is next
    assert "only the table of contents is in the HTML" in a.note and "Markdown route" in a.note and a.extra["markdown_route"].endswith(".md (llms.txt lists every page)")
    assert a.status == "placeholder" and a.seeds == () and a.extra["seed_when_built"] == "https://docs.holybro.com/sitemap.xml"


def test_holybro_discovery_walks_the_sitemap_index_through_jobs(tmp_path, batch_a):
    child = ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
             + "".join(f"<url><loc>https://docs.holybro.com{p}</loc></url>" for p in ("/autopilot/pixhawk-6c/technical-specification", "/autopilot/pixhawk-6x", "/esc/current-sensor-scale", "/welcome", "/company/about-us"))
             + "</urlset>")  # synthetic child (the saved sitemap.xml is the real index that names it)
    sess = FakeSession()
    sess.add("https://docs.holybro.com/sitemap.xml", 200, fixture_bytes("docs.holybro.com", "sitemap.xml"), "application/xml")
    sess.add("https://docs.holybro.com/sitemap-pages.xml", 200, child, "application/xml")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_for("docs.holybro.com"), register_path=register_with_batch_a_rows(tmp_path))
    a = batch_a["holybro"].HOLYBRO  # a placeholder until the Markdown route exists (docs/TODO.md): the discovery path is proven with its seed restored for the test
    saved = (a.status, a.seeds)
    a.status, a.seeds = "built", (a.extra["seed_when_built"],)
    try:
        rep = jobs.discover("holybro", rt=rt)
    finally:
        a.status, a.seeds = saved
    assert rep["errors"] == [] and rep["added"] == 3
    fr = Frontier(rt.settings.frontier_dir, "holybro")
    assert set(fr.records) == {"https://docs.holybro.com/autopilot/pixhawk-6c/technical-specification", "https://docs.holybro.com/autopilot/pixhawk-6x", "https://docs.holybro.com/esc/current-sensor-scale"}
    assert sess.urls() == ["https://docs.holybro.com/sitemap.xml", "https://docs.holybro.com/sitemap-pages.xml"]


# ---------------------------------------------------------------- placeholders: no seeds, a recorded reason, nothing fetched -----------------


def test_placeholders_have_no_seeds_and_discovery_never_fetches(tmp_path, batch_a):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, register_path=register_with_batch_a_rows(tmp_path))
    reasons = {"brotherhobby": "HTTP 403", "hobbywing": "terms prohibit", "sunnysky": "terms unknown", "mad": "terms prohibit", "matek": "needs browser"}
    for name, reason in reasons.items():
        a = batch_a[name].ADAPTERS[0]
        assert a.name == name and a.status == "placeholder" and a.seeds == () and reason in a.note, name
        rep = jobs.discover(name, rt=rt)
        assert rep["added"] == 0 and "placeholder" in rep["skipped"]
    assert sess.urls() == []
    assert {a.kind for m in batch_a.values() for a in m.ADAPTERS} == {"manufacturer"} and all(a.describe()["status"] in ("built", "placeholder") for m in batch_a.values() for a in m.ADAPTERS)
    assert [batch_a[m].ADAPTERS[0].status for m in ("iflight", "emax", "holybro")] == ["built", "built", "placeholder"]  # Holybro waits for the Markdown route (docs/TODO.md)


def test_brotherhobby_sitemap_shapes_mpns_and_categories(batch_a):
    a = batch_a["brotherhobby"].BROTHERHOBBY
    pages, _ = parse_sitemap(fixture_bytes("brotherhobbystore.com", "sitemap.xml"))
    assert len(pages) == 90
    products = [u for u in pages if a.is_product_url(u)]
    assert len(products) == 56 and all("/products/" in u for u in products) and not any("/collections/" in u for u in products) and "https://brotherhobbystore.com" not in products
    assert len([u for u in pages if "/collections/" in u]) == 27 and len(pages) - len(products) == 34  # the rest: 27 collection pages, the root and six other pages
    assert a.is_product_url("https://www.brotherhobbystore.com/products/avenger-2812-v3-motorcw") and not a.is_product_url("https://brotherhobbystore.com/collections/motors-371")
    assert a.mpn_of(None, None, "avenger-2812-v3-motorcw") == "AVENGER 2812 V3" and a.mpn_of("https://brotherhobbystore.com/products/vy-15045-motor-cw") == "VY 15045"
    assert a.mpn_of("returner-r8-2208-motor") == "RETURNER R8 2208" and a.mpn_of("dxa-22075-motor") == "DXA 22075" and a.mpn_of("avenger-lr-2004-motor-cw") == "AVENGER LR 2004"
    assert a.mpn_of("BrotherHobby Avenger 2812 V3 Motor") == "AVENGER 2812 V3" and a.mpn_of("land-snail-930-electric-skateboard") is None
    assert a.category_of("https://brotherhobbystore.com/products/avenger-2812-v3-motorcw") == "motor" and a.category_of("https://brotherhobbystore.com/products/hyperbola-7-frame") == "frame"
    for not_a_part in ("avenger-28065-bell", "prop-washer-for-2812-and-3115-motor-4-pcs", "hyperbola-5quot-drone", "nmb-12x6x4-bearing-a-pair", "rear-tension-suspension-truck"):
        assert a.category_of(f"https://brotherhobbystore.com/products/{not_a_part}") is None, not_a_part
    assert a.extra["platform_detail"] == "ueeshop" and a.platform == "custom"


def test_other_placeholders_recognise_their_product_urls(batch_a):
    hw, ss, mad, mk = batch_a["hobbywing"].HOBBYWING, batch_a["sunnysky"].SUNNYSKY, batch_a["mad"].MAD, batch_a["matek"].MATEK
    assert hw.is_product_url("https://www.hobbywing.com/products/xerun-v10-g5") and not hw.is_product_url("https://www.hobbywing.com/products?id=1") and not hw.is_product_url("https://www.hobbywing.com/Service/policy")
    assert hw.mpn_of("XRotor Pro X6 Plus Power System") == "XROTOR PRO X6" and hw.mpn_of("Platinum 60A V5 ESC") == "PLATINUM 60A"
    assert ss.is_product_url("http://en.rcsunnysky.com/x-fixedwingseries/1102.html") and ss.is_product_url("https://sunnyskyusa.com/collections/v-motors/products/sunnysky-v2806-motor")
    assert not ss.is_product_url("http://en.rcsunnysky.com/x-fixedwingseries/index.html") and not ss.is_product_url("https://sunnyskyusa.com/pages/legal-information")
    assert ss.mpn_of("X2216-III_SUNNYSKY-The most stable power system") == "X2216-III" and ss.mpn_of("Sunny Sky X2212 KV980 Brushless Motors") == "X2212" and ss.mpn_of("Sunny Sky X3108S KV900") == "X3108S"
    assert ss.mpn_of(None, None, "sunnysky-airplane-x5230-v3-brushless-motors-x120r-equivalent-power") == "X5230-V3"
    assert mad.is_product_url("https://mad-motor.com/products/mad-components-5008-eee") and not mad.is_product_url("https://mad-motor.com/collections/fpv-motor") and not mad.is_product_url("https://mad-motor.com/pages/terms-of-service")
    assert mad.mpn_of(None, None, "mad-components-5008-eee") == "5008 EEE" and mad.mpn_of("https://mad-motor.com/products/mad-components-m6c12-eee-industrial-drone-motor") == "M6C12 EEE"
    assert mad.mpn_of("mad-eastwind-80a-bldc-14s-drone-esc") == "EASTWIND 80A" and mad.category_of("https://mad-motor.com/products/mad-eastwind-80a-bldc-14s-drone-esc") == "esc"
    assert mad.category_of("https://mad-motor.com/products/mad-components-m6c12-eee-industrial-drone-motor") == "motor"
    assert mk.is_product_url("https://www.mateksys.com/?portfolio=h743-slim") and not mk.is_product_url("https://www.mateksys.com/?page_id=3834") and mk.route.value == "browser"
    assert mk.category_of("https://www.mateksys.com/?page_id=3834") == "flight_controller" and mk.category_of("https://www.mateksys.com/?page_id=2845") == "pdb"
    assert mk.mpn_of(None, None, "https://www.mateksys.com/?portfolio=h743-slim") == "H743-SLIM" and mk.mpn_of("Matek H743-SLIM V3") == "H743-SLIM"


# ---------------------------------------------------------------- the saved robots.txt files agree with the register rows -------------------


def test_robots_fixtures_match_the_proposed_register_claims():
    rc = RobotsCache(None)
    for host in ("shop.iflight.com", "iflight.com", "emaxmodel.com", "shop.emaxmodel.com", "brotherhobbystore.com", "docs.holybro.com", "holybro.com", "hobbywing.com", "sunnyskyusa.com",
                 "mad-motor.com", "rcsunnysky.com", "en.rcsunnysky.com"):
        rc.load_text(host, fixture_text(host, "robots.txt"))
    for www in ("hobbywing.com", "rcsunnysky.com"):  # the cache is keyed by the exact netloc; these two were read on their www. hosts
        rc.load_text("www." + www, fixture_text(www, "robots.txt"))
    v = lambda u: rc.verdict(u).value
    assert v(IFLIGHT_PRODUCT) == "allowed" and v("https://shop.iflight.com/index.php?route=product/search") == "disallowed" and rc.crawl_delay("shop.iflight.com") == 10.0
    assert v("https://iflight.com/en-blog.html") == "allowed" and rc.entry("iflight.com").robots.groups == []  # Disallow lines without a User-agent line: no group applies
    assert v(EMAX_DETAIL) == "allowed" and v("https://emaxmodel.com/scripts/x.js") == "disallowed" and rc.sitemaps("emaxmodel.com") == ["https://emaxmodel.com/sitemap.xml"]
    # the EMAX shop's robots.txt spells its directive 'User‑agent' with U+2011 (non-breaking hyphen); the matcher normalises Unicode hyphens in directive
    # names (SCR-035), so the file's one group applies and /checkout is disallowed as the store intends
    assert "User‑agent: *" in fixture_text("shop.emaxmodel.com", "robots.txt") and [g.agents for g in rc.entry("shop.emaxmodel.com").robots.groups][:1] == [["*"]]
    assert v("https://shop.emaxmodel.com/products.json") == "allowed" and v(EMAX_PRODUCT) == "allowed" and v("https://shop.emaxmodel.com/checkout") == "disallowed"
    assert v("https://brotherhobbystore.com/products/avenger-2812-v3-motorcw") == "allowed" and v("https://brotherhobbystore.com/account/login") == "disallowed"
    assert v("https://brotherhobbystore.com/static/js/a.js") == "allowed" and v("https://brotherhobbystore.com/static/x.png") == "disallowed"  # the longest match wins
    assert v("https://mad-motor.com/products/mad-components-5008-eee") == "allowed" and v("https://mad-motor.com/account/") == "disallowed"
    assert v(HOLYBRO_PAGE) == "allowed" and rc.sitemaps("docs.holybro.com") == ["https://docs.holybro.com/sitemap.xml"]
    assert v("https://holybro.com/products.json") == "allowed" and v("https://sunnyskyusa.com/products.json") == "allowed" and v("https://sunnyskyusa.com/checkout") == "disallowed"
    assert v("https://www.hobbywing.com/products/xerun-v10-g5") == "allowed" and v("https://www.hobbywing.com/fwadmin/") == "disallowed"
    assert v("http://www.rcsunnysky.com/") == "disallowed" and v("http://www.rcsunnysky.com/index.php?lang=en-us") == "disallowed"  # 'Disallow: /' for every agent
    assert v("http://en.rcsunnysky.com/x-fixedwingseries/1102.html") == "allowed" and v("http://en.rcsunnysky.com/upload/x.jpg") == "disallowed"
