"""RunCam (runcam.com), package pub-runcam: the register row and the evidence behind it (terms silent, licence unknown: RunCam
publishes neither terms nor a licence), discovery from the saved products.json, category and MPN naming on RunCam's own titles, SKUs
and tags (a title naming another maker and not RunCam names no part), and `parse_specs` on four saved product pages. The two camera pages
give system, body width and mass from their Specs table (the engine's parser reads Weight and Dimensions; the adapter reads the
Signal System, the Shutter and the square face); the two digital VTX pages carry no Specs table and name no video system, so they
are held. Eight GETs on 2026-11-07, plain requests with the Rotorforge user agent at least six seconds apart, each body saved
verbatim under catalog_data/raw/ (tests_scrape/fixtures/README.md lists the excerpts). The few inputs edited inside a test are
labelled synthetic. No test opens the network (the conftest blocks sockets) or starts a browser."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema.components import Camera, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters_for_host
from rotorforge_scrape.adapters.manufacturers.runcam import NO_SPECS_TABLE, RUNCAM, model_required, specs_html
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.platforms import shopify_products
from rotorforge_scrape.robots import RobotsCache

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
FX = "runcam.com"
SITE = "https://runcam.com"
PJ1 = f"{SITE}/products.json?limit=250&page=1"
PHOENIX = f"{SITE}/products/runcam-phoenix-2-sp"
RACER_NANO = f"{SITE}/products/runcam-racer-nano-4"
LINK = f"{SITE}/products/runcam-link-digital-fpv-air-unit"
WIFILINK2 = f"{SITE}/products/runcam-wifilink2"
PAGES = {PHOENIX: "product_runcam-phoenix-2-sp_excerpt.html", RACER_NANO: "product_runcam-racer-nano-4_excerpt.html",
         LINK: "product_runcam-link-digital-fpv-air-unit_excerpt.html", WIFILINK2: "product_runcam-wifilink2_excerpt.html"}

# handle -> (category, MPN) for every product of the saved listing, named by hand from RunCam's title, product type, SKU and tags
NAMED: dict[str, tuple[str | None, str]] = {
    "runcam-phoenix-2-sp": ("camera", "PHOENIX2-SPV3"),
    "runcam-racer-nano-4": ("camera", "RACERNANO4"),
    "runcam-robin-3": ("camera", "ROBIN3-V2"),
    "runcam-night-eagle-3-v2": ("camera", "NIGHTEAGLE3-V2"),  # empty product type: the camera family names it
    "runcam-nano-4-ntsc-only": ("camera", "NANO4-N"),
    "runcam-split-4-v3": ("camera", "SPLIT4-25V3"),  # typed 'Video Camera', a Split board camera; the first variant's SKU
    "runcam-phoenix-2-special-edition": ("camera", "PHOENIX-2-SPECIAL-EDITION"),  # no SKU on the variant: the handle without 'runcam-'
    "runcam-webcam-nano": ("camera", "WEBCAM-NANO"),  # product type DIY
    "runcam-link-digital-fpv-air-unit": ("vtx", "RUNCAM-LINK"),
    "runcam-wifilink": ("vtx", "WIFI-LINK"),
    "runcam-wifilink2": ("vtx", "WIFILINK2"),
    "skyguy-nano-2-4g-expresslrs-elrs-receiver": ("receiver", "SG-NANO-2G4-RX"),
    "runcam-5-8-ghz-antenna": ("antenna", "DJI-ANT-M11"),  # 'Product Name RunCam 5.8 GHz Antenna': RunCam's own antenna
    # held for a human: a ground video receiver, a tracker, accessories, an action camera, merchandise, a warehouse duplicate
    "dji-o3-air-unit-antenna": (None, "DJI-O3-AIRUNIT-ANTENNA"),  # DJI's name and DJI's description: another maker's part
    "compatible-dji-o3-antenna": (None, "ANTENNA-O3"),  # made to fit DJI's O3; RunCam's data names no maker
    "runcam-wifilink-rx": (None, "WIFILINK-RX"),
    "skyguy-tracker": (None, "TRACKER-T"),
    "lens-for-phoenix-2-sp-v5": (None, "RH-69"),
    "fov-140-degree-for-runcam-night-eagle-series": (None, "RH-55"),  # a lens titled by the camera it fits: the customs-lens tag
    "standard-mipi-digital-video-interface-26p-cable-for-runcam-link-dji-air-unit": (None, "CABLE-26P-60"),
    "runcam-special-order-link": (None, "OTHER-1"),  # 'Link' in the title, no air unit
    "runcam-dual-charger": (None, "RDC"),  # charges RunCam's action-camera batteries, not flight packs
    "runcam-mini-fpv-dvr": (None, "RUNCAM-DVR-S"),
    "runcam-thumb-2": (None, "THUMB2"),
    "runcam-banner": (None, "RC-BANNER"),
    "runcam-swift-de": (None, "AQ-SWIFT-UP-OR"),  # 'RunCam Swift(German warehouse)': a stock location of the RunCam Swift
}


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html; charset=utf-8", sha256="0" * 64, path="/tmp/runcam.html")


def parse(url: str, category: str, mpn: str, name: str | None = None, html: str | None = None):
    body = html if html is not None else fixture_text(FX, PAGES[url])
    return RUNCAM.parse_specs(capture(url), body.encode("utf-8"), category, mpn, name)


def listing():
    return shopify_products(fixture_bytes(FX, "products_excerpt.json"), SITE + "/")


# ---------------------------------------------------------------- the register row and its evidence

def test_runcam_is_a_built_shopify_adapter_with_its_register_row():
    assert REGISTRY["runcam"] is RUNCAM and RUNCAM.kind == "manufacturer" and RUNCAM.status == "built" and RUNCAM.platform == "shopify"
    assert RUNCAM.route == AccessRoute.STRUCTURED and RUNCAM.seeds == (f"{SITE}/products.json",) and RUNCAM.file_hosts == ()
    assert RUNCAM.brand == RUNCAM.publisher == "RunCam" and RUNCAM.publisher_class == PublisherClass.MANUFACTURER and RUNCAM.note
    assert RUNCAM in adapters_for_host("www.runcam.com") and adapter_for_url(PHOENIX, kind="manufacturer") is RUNCAM
    reg = Register()
    rule = reg.check(PHOENIX)  # the register permits the product pages and the listing
    assert reg.check("https://www.runcam.com/products.json").host == "runcam.com" and reg.cost_flag(PJ1) is None
    assert (rule.terms, rule.robots, rule.access, rule.licence, rule.cost, rule.read_on) == (
        Terms.SILENT, RobotsState.ALLOWED, AccessRoute.STRUCTURED, Licence.UNKNOWN, CostClass.FREE, "2026-11-07")
    assert "/policies/terms-of-service answers 404" in rule.note and "'Privacy policy'" in rule.note and "Last updated: November 4, 2026" in rule.note
    # no terms and no licence are published: the licence is unknown, as the adapter itself declares, and the row says why
    assert RUNCAM.licence == Licence.UNKNOWN and "'© 2026 RunCam, Powered by Shopify', so the licence is unknown" in rule.note
    # the registry consistency rule for this adapter (tests_scrape/test_adapters.py checks every built adapter the same way)
    for host in RUNCAM.hosts + RUNCAM.file_hosts:
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")
    assert reg.rule_for_host("dl.runcam.cn") is None  # the manuals' host has no row: refresh files no linked PDF from it


def test_the_saved_robots_and_policies_carry_the_rows_claims():
    rc = RobotsCache(None)
    rc.load_text("runcam.com", fixture_text(FX, "robots.txt"))
    for url in (PJ1, PHOENIX, f"{SITE}/sitemap.xml", f"{SITE}/collections/fpv-cameras", f"{SITE}/policies/privacy-policy"):
        assert rc.allowed(url), url
    for url in (f"{SITE}/cart/", f"{SITE}/checkout", f"{SITE}/account", f"{SITE}/collections/all?sort_by=price", f"{SITE}/admin"):
        assert not rc.allowed(url), url
    assert rc.crawl_delay("runcam.com") is None and rc.sitemaps("runcam.com") == [f"{SITE}/sitemap.xml"]
    # terms: the standard policy path is a 404 and the footer's Terms and Policies list holds the privacy policy alone
    missing = fixture_text(FX, "policies_terms-of-service_404_excerpt.html")
    assert "404 Not Found" in missing and "<h1>Page not found</h1>" in missing and "Terms and Policies" in missing
    footer = missing[missing.index('id="terms-policies-popover"'):]
    assert footer.count("<li>") == 1 and 'href="/policies/privacy-policy"' in footer and ">Privacy policy</a>" in footer
    privacy = fixture_text(FX, "policies_privacy-policy_excerpt.html")
    assert "Last updated: November 4, 2026" in privacy and "disclose your personal information" in privacy
    assert "If there is a conflict between our Terms of Service and this Privacy Policy" in privacy  # template wording: no such terms are published
    assert not any(w in privacy.lower() for w in ("scrape", "crawl", "robot", "data mining"))
    # the only rights statement is the footer's copyright line; no saved page grants a licence
    copyright_line = missing[missing.index('<span class="footer-utilities__text">'):missing.index("</span>")]
    assert "&copy; 2026" in copyright_line and '<a href="/" title="">RunCam</a>' in copyright_line and ">Powered by Shopify</a>" in copyright_line
    for page in (missing, privacy) + tuple(fixture_text(FX, name) for name in PAGES.values()):
        assert "licen" not in page.lower()


# ---------------------------------------------------------------- discovery and naming

def test_discovery_files_every_product_of_the_saved_listing(tmp_path):
    sess = FakeSession()
    sess.add(PJ1, 200, fixture_bytes(FX, "products_excerpt.json"), "application/json")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"runcam.com": fixture_text(FX, "robots.txt")})
    rep = jobs.discover("runcam", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(NAMED) == 26
    assert sess.urls() == [PJ1]  # fewer than 250 products: one page, no second request (the live listing had 169 on one page)
    fr = Frontier(rt.settings.frontier_dir, "runcam")
    assert set(fr.records) == {f"{SITE}/products/{h}" for h in NAMED} and all(r.kind == "product" for r in fr.records.values())
    assert fr.records[PHOENIX].meta == {"title": "RunCam Phoenix 2 SP V3", "product_type": "FPV Camera", "handle": "runcam-phoenix-2-sp", "sku": "PHOENIX2-SPV3",
                                        "vendor": "Runcam", "category": "camera", "mpn": "PHOENIX2-SPV3"}
    assert {h: (fr.records[f"{SITE}/products/{h}"].meta["category"], fr.records[f"{SITE}/products/{h}"].meta["mpn"]) for h in NAMED} == NAMED


def test_category_and_mpn_come_from_runcams_titles_skus_and_tags():
    prods = listing()
    assert {p.handle for p in prods} == set(NAMED)
    for p in prods:
        v = p.variants[0] if p.variants else None
        assert (RUNCAM.category_of(p.url, p.product_type, p.title, p.tags), RUNCAM.mpn_of(p.title, v.sku if v else None, p.handle)) == NAMED[p.handle], p.handle
    # the tags decide for a lens whose title names only the camera it fits; without them the title alone would name a camera
    lens = next(p for p in prods if p.handle == "fov-140-degree-for-runcam-night-eagle-series")
    assert "customs-lens" in lens.tags and RUNCAM.category_of(lens.url, lens.product_type, lens.title, ()) == "camera"
    # a URL alone names the part from its handle, as a sitemap or a frontier record without meta would
    assert RUNCAM.category_of(url=PHOENIX) == "camera" and RUNCAM.category_of(url=LINK) == "vtx" and RUNCAM.category_of(url=f"{SITE}/products/runcam-wifilink-rx") is None
    assert RUNCAM.mpn_of(None, handle=PHOENIX) == "PHOENIX-2-SP" and RUNCAM.mpn_of("RunCam Phoenix 2 SP V3", sku="  ", handle="runcam-phoenix-2-sp") == "PHOENIX-2-SP"
    assert RUNCAM.mpn_of("RunCam Phoenix 2 SP V3") is None  # no SKU and no handle: held, never invented from a title
    assert RUNCAM.mpn_of(None, handle="runcam-6-clear-lens-protector-nd-filter-set-副本") is None  # a handle that is no stock code
    for url in (PHOENIX, "https://www.runcam.com/products/runcam-phoenix-2-sp?variant=52283750777115"):
        assert RUNCAM.is_product_url(url), url
    # a collection-scoped copy of a product page is not filed again (the pages' canonical link is /products/<handle>)
    for url in (f"{SITE}/collections/fpv-cameras/products/runcam-robin-3", f"{SITE}/collections/fpv-cameras", f"{SITE}/policies/privacy-policy",
                f"{SITE}/pages/download", "https://shop.runcam.com/products/x", "https://dl.runcam.cn/runcam/download/manual/Phoenix_2-Manual.pdf",
                "https://other.example/products/runcam-phoenix-2-sp"):
        assert not RUNCAM.is_product_url(url), url


def test_a_title_naming_another_maker_and_not_runcam_names_no_part():
    """RunCam's store also sells DJI's own parts and parts made to fit them. A reseller's page is no source for another maker's part,
    so a title that names DJI (or TBS) and not RunCam is held, whatever part word it carries; RunCam's own antenna is named."""
    prods = {p.handle: p for p in listing()}
    dji = prods["dji-o3-air-unit-antenna"]
    assert dji.title == "DJI O3 Air Unit Antenna" and dji.vendor == "我的商店" and "Dual-band dual-polarized antenna" in (dji.body_html or "")
    assert "runcam" not in (dji.title + (dji.body_html or "")).lower()  # DJI's name and DJI's description, nothing of RunCam's
    fits = prods["compatible-dji-o3-antenna"]
    assert fits.title == "Compatible DJI O3 Antenna" and fits.vendor == "我的商店" and "runcam" not in (fits.title + (fits.body_html or "")).lower()
    for p in (dji, fits):
        assert RUNCAM.category_of(p.url, p.product_type, p.title, p.tags) is None and RUNCAM.category_of(url=p.url) is None, p.handle
    ours = prods["runcam-5-8-ghz-antenna"]
    assert "Product Name RunCam 5.8 GHz Antenna" in (ours.body_html or "") and RUNCAM.category_of(ours.url, ours.product_type, ours.title, ours.tags) == "antenna"
    # Shopify's default vendor cannot decide: RunCam's own Link carries it too; the SkyGuy receivers carry RunCam's own vendor value
    assert prods["runcam-link-digital-fpv-air-unit"].vendor == "我的商店" and prods["skyguy-nano-2-4g-expresslrs-elrs-receiver"].vendor == "Runcam"
    # synthetic titles: a title naming RunCam as well is RunCam's part made for that system; TBS is the other maker RunCam's titles name
    assert RUNCAM.category_of(title="RunCam Antenna for DJI O3") == "antenna" and RUNCAM.category_of(title="TBS Unify Antenna") is None


# ---------------------------------------------------------------- parse_specs: cameras (system, body width, mass)

def test_the_phoenix_2_sp_v3_specs_table_gives_system_body_width_and_mass():
    html = fixture_text(FX, PAGES[PHOENIX])
    rec = parse(PHOENIX, "camera", "PHOENIX2-SPV3", "RunCam Phoenix 2 SP V3")
    assert rec.fields == {"mass_g": 7.5, "dims": {"l_mm": 19.0, "w_mm": 19.0, "h_mm": 21.0}, "system": "analog", "shutter": "rolling", "body_width_mm": 19.0}
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {
        "system": Derivation.COMPUTED, "shutter": Derivation.PARSED_HTML, "body_width_mm": Derivation.COMPUTED}
    assert is_held(rec) is None and rec.brand == "RunCam" and rec.name == "RunCam Phoenix 2 SP V3" and rec.source.publisher == "RunCam"
    # each field the adapter reads names the printed row it came from
    assert rec.notes == ["system 'analog' from 'Signal System: NTSC / PAL' (NTSC and PAL are the analog television standards)",
                         "shutter 'rolling' from 'Shutter: Rolling Shutter'",
                         "body_width_mm 19 from 'Dimensions: 19×19×21mm' (the first two figures agree: a square face)"]
    # printed rows the schema has no field for stay unmapped and travel in the notes; the two rows the adapter read do not
    assert {"Power Input", "Current", "Analog Resolution", "Image Sensor"} <= set(rec.unmapped) and not {"Signal System", "Shutter", "Weight", "Dimensions"} & set(rec.unmapped)
    # the page's other text is not this product's: the mega-menu card and the drawing caption are on the page, outside the Specs section
    whole = spec_pairs(html)
    assert "RunCam Battery Bag Parameters Brand" in whole and whole["Unit"] == "mm"
    assert not {"RunCam Battery Bag Parameters Brand", "Unit"} & set(rec.unmapped) and "Battery Bag" not in (specs_html(html) or "")
    # every field carries provenance and the record is a sourced camera the validator accepts
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields) and all(p["source_id"] == rec.source.id and p["retrieved_at"] == "2026-11-07" for p in d["provenance"].values())
    assert {f: p["derivation"] for f, p in d["provenance"].items()} == {
        "mass_g": "parsed_html", "dims": "parsed_html", "system": "computed", "shutter": "parsed_html", "body_width_mm": "computed"}
    assert d["datasheet_url"] == PHOENIX
    cam = parse_component(d)
    assert isinstance(cam, Camera) and cam.system == "analog" and cam.body_width_mm == 19.0 and cam.mass_g == 7.5 and cam.shutter == "rolling"
    assert cam.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([cam]).errors(cam.id) == []


def test_the_racer_nano_4_reads_as_a_14_mm_analog_camera():
    rec = parse(RACER_NANO, "camera", "RACERNANO4", "RunCam Racer Nano 4")
    assert rec.fields == {"mass_g": 4.5, "dims": {"l_mm": 14.0, "w_mm": 14.0, "h_mm": 20.0}, "system": "analog", "shutter": "rolling", "body_width_mm": 14.0}
    assert is_held(rec) is None and "Water / Dust Protection" in rec.unmapped
    assert parse_component(rec.to_component_dict()).is_sourced({rec.source.id: PublisherClass.MANUFACTURER})


def test_what_a_camera_table_does_not_print_stays_absent():
    """Synthetic: the saved Phoenix page with one row edited. Without the Signal System row the camera has no system and is held (the
    camera schema requires one); figures that disagree give no body width; a global shutter is read as printed."""
    html = fixture_text(FX, PAGES[PHOENIX])
    row = '<tr><th scope="row">Signal System</th><td>NTSC / PAL</td></tr>'
    assert row in html
    rec = parse(PHOENIX, "camera", "PHOENIX2-SPV3", html=html.replace(row, ""))
    assert "system" not in rec.fields and rec.fields["mass_g"] == 7.5 and is_held(rec) == "the Specs table prints no system, which the camera schema requires"
    rec = parse(PHOENIX, "camera", "PHOENIX2-SPV3", html=html.replace(row, row.replace("NTSC / PAL", "Digital")))
    assert "system" not in rec.fields and is_held(rec)  # a signal system that names neither standard is no analog camera
    rec = parse(PHOENIX, "camera", "PHOENIX2-SPV3", html=html.replace("<td>19×19×21mm</td>", "<td>21×19×19mm</td>"))
    assert rec.fields["dims"] == {"l_mm": 21.0, "w_mm": 19.0, "h_mm": 19.0} and "body_width_mm" not in rec.fields and is_held(rec) is None
    rec = parse(PHOENIX, "camera", "PHOENIX2-SPV3", html=html.replace("<td>Rolling Shutter</td>", "<td>Global Shutter</td>"))
    assert rec.fields["shutter"] == "global"
    assert model_required("camera") == ["system"] and model_required("vtx") == ["system"] and model_required("flight_controller") == []


# ---------------------------------------------------------------- parse_specs: the digital VTX pages

@pytest.mark.parametrize("url, mpn, description", [
    (LINK, "RUNCAM-LINK", "Dimensions 29×29×13 mm Net Weight 18.8 g"),
    (WIFILINK2, "WIFILINK2", "Manual English WiFiLink2-Bracket"),
])
def test_the_vtx_pages_print_no_specs_table_and_no_system_and_are_held(url, mpn, description):
    html = fixture_text(FX, PAGES[url])
    opening = '<script type="application/ld+json">'
    ld = json.loads(html[html.index(opening) + len(opening):html.index("</script>")])
    sku = ld.get("sku") or ld["hasVariant"][0]["sku"]  # the WiFiLink2 is a ProductGroup of two variants
    assert sku.upper() == mpn and RUNCAM.mpn_of(ld["name"], sku) == mpn
    assert description in ld["description"]  # the specification as RunCam's JSON-LD carries it: run-together text, no key/value structure
    assert specs_html(html) is None
    main = html[html.index('id="MainContent"'):]
    assert "DJI" not in main and "Walksnail" not in main and "HDZero" not in main and "analog" not in main.lower()  # no video system named
    rec = parse(url, "vtx", mpn)
    assert rec.fields == {} and is_held(rec) == NO_SPECS_TABLE and rec.source.url == url
    if url == LINK:  # DJI appears only on other products' menu cards in the site header: never read as this unit's system
        assert '<span class="mega-menu-product-split__card-title wrap-text">Compatible DJI O3 Antenna</span>' in html


# ---------------------------------------------------------------- the whole route on the fake session

def test_refresh_writes_the_two_cameras_and_holds_the_two_vtx_pages(tmp_path):
    sess = FakeSession()
    sess.add(PJ1, 200, fixture_bytes(FX, "products_excerpt.json"), "application/json")
    for url, name in PAGES.items():
        sess.add(url, 200, fixture_text(FX, name))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"runcam.com": fixture_text(FX, "robots.txt")})
    jobs.discover("runcam", rt=rt)
    rep = jobs.refresh_specs("runcam", rt=rt)
    assert rep["errors"] == [] and rep["blocked"] == 0 and rep["fetched"] == 4 and rep["gone"] == len(NAMED) - 4  # the other product pages answer 404 here
    assert rep["candidates"] == 2 and rep["linked"] == 0  # the manuals on dl.runcam.cn: no register row, not filed
    held = {h["url"]: h["why"] for h in rep["held"]}
    assert held == {LINK: NO_SPECS_TABLE, WIFILINK2: NO_SPECS_TABLE}
    sources, comps = read_candidates(rep["candidates_file"])
    by_mpn = {c["mpn"]: c for c in comps}
    assert set(by_mpn) == {"PHOENIX2-SPV3", "RACERNANO4"} and all(c["system"] == "analog" and c["category"] == "camera" for c in comps)
    assert by_mpn["PHOENIX2-SPV3"]["name"] == "RunCam Phoenix 2 SP V3" and by_mpn["RACERNANO4"]["body_width_mm"] == 14.0
    assert {(s.publisher, s.terms, s.licence, s.access, s.robots) for s in sources} == {("RunCam", Terms.SILENT, Licence.UNKNOWN, AccessRoute.STRUCTURED, RobotsState.ALLOWED)}
    assert sorted(s.url for s in sources) == sorted([PHOENIX, RACER_NANO]) and all(s.publisher_class == PublisherClass.MANUFACTURER for s in sources)
