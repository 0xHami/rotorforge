"""Caddx and Walksnail (caddxfpv.com): the register row, the robots verdict and the placeholder adapter. Three files were read on
2026-11-07 (robots.txt, the home page to find the terms link, the Terms of Service). The terms are the Shopify template: SECTION 12
(i) prohibits using the site or its content 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 forbids
copying any portion of the Service without written permission, so the row says `prohibits_automation`, the register refuses the
host and the adapter is a placeholder with no seeds (docs/SOURCES.md GAT-014). Kept as fixtures: robots.txt and the four blocks of
the terms the row quotes; the home page is not kept (the terms forbid copying it), so the naming rules are proven on a table of the
product titles and handles its menu showed. No test opens the network (the conftest blocks sockets) and nothing here fetches."""
from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from rotorforge_engine.catalog.access import load_register
from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.manufacturers.caddx import CADDX
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import FakeSession, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
SITE = "https://www.caddxfpv.com"
GOGGLES_X = f"{SITE}/products/walksnail-avatar-hd-goggles-x-only"
RATEL_PRO = f"{SITE}/products/caddxfpv-ratel-pro-analog-camera"
SPIDER_CLAUSE = "(i) to spam, phish, pharm, pretext, spider, crawl, or scrape"
COPY_CLAUSE = "You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service"

# handle -> the publisher's product title, as the home-page menu showed them on 2026-11-07 (the alt text of each menu picture; the
# capture is under catalog_data/raw/www.caddxfpv.com/), with the category each must get, named by hand: None = held for a human
MENU: dict[str, tuple[str, str | None]] = {
    "walksnail-avatar-hd-goggles-x-only": ("Walksnail Avatar HD Goggles X Only", "goggles"),
    "walksnail-avatar-hd-goggles-l-only": ("Walksnail Avatar HD Goggles L Only", "goggles"),
    "walksnail-ascent-goggles": ("Walksnail Ascent HD Goggles", "goggles"),
    "walksnail-avatar-hd-pro-camera": ("Walksnail Avatar HD Pro Camera", "camera"),
    "walksnail-moonlight-camera-only": ("Walksnail Moonlight Camera Only", "camera"),
    "walksnail-avatar-hd-nano-camera-v3": ("Walksnail Avatar HD Nano Camera  V3", "camera"),
    "walksnail-moonlight-camera-with-rec-board": ("Walksnail Moonlight Camera with REC Board", "camera"),
    "caddxfpv-ratel-pro-analog-camera": ("CADDXFPV Ratel Pro Analog Camera", "camera"),
    "caddx-ant-analog-camera": ("CADDXFPV Ant Analog Camera", "camera"),
    "ratel-2-1-1-8inch-starlight-sensor-freestyle-fpv-camera": ("CaddxFPV Ratel2 Analog Camera", "camera"),
    "caddxfpv-ant-lite-4-3-fpvcycle-edition": ("CADDXFPV Ant Lite Analog Camera  (FPV Cycle Edition)", "camera"),
    "walksnail-avatar-hd-vtx-v2-only": ("Walksnail Avatar HD VTX V2 Module", "vtx"),
    "walksnail-avatar-hd-vtx-v2-only-dual-antennas": ("Walksnail Avatar HD VTX V2 Module (Dual Antennas Version)", "vtx"),
    "walksnail-moonlight-vtx": ("Walksnail Moonlight VTX", "vtx"),
    "walksnail-avatar-gt-vtx": ("Walksnail Avatar GT VTX", "vtx"),
    "vtx-for-walksnail-avatar-hd-mini-1s-and-mini-1s-lite-only": ("Walksnail Avatar HD Mini 1s And Mini 1s Lite Module", "vtx"),
    "walksnail-vtx-v2-antenna": ("Walksnail VTX V2 Antenna", "antenna"),
    "polar-antenna": ("Polar Antenna for Vista", "antenna"),
    "walksnail-ws-m181gps": ("Walksnail WS-M181 GPS", "gps"),
    "cadx-caddxf4_aio_elrs": ("CADDXFPV F4_AIO_ELRS", "stack"),
    "caddxfpv-1102-14000kv-brushless-motor-1-pc": ("Protos Motors", "motor"),
    "caddxfpv-650mah-6s-22-2v-150c-fpv-lipo-battery": ("CADDXFPV 650mAh 4S 14.8V 150C FPV Lipo Battery", "battery"),
    "caddxfpv-curve-micro-16-battery-charger": ("CADDXFPV Curve Micro 16 6-Channel A30 LiHV Battery Charger", "charger"),
    # held: a camera and a VTX on one page, complete aircraft, a video receiver, the repeater, gimbals, the GoFilm, the beta-test FC
    # and VTX board, the Alink controller, propellers HQProp makes, spares, ground-side antennas and batteries, cables, accessories,
    # merchandise
    "walksnail-avatar-hd-pro-kit": ("Walksnail Avatar HD Pro Kit", None),
    "walksnail-moonlight-kit-only": ("Walksnail Avatar Moonlight Kit Only", None),
    "caddxfpv-protos-fpv-drone-rtf-kit": ("CaddxFPV Protos FPV Drone RTF Kit", None),
    "curve-micro-16-hd-fpv-whoop": ("CaddxFPV Curve Micro 16 HD Tiny Whoop", None),
    "walksnail-avatar-fpv-vrx-only": ("Walksnail Avatar FPV VRX Only", None),
    "walksnail-avatar-repeater": ("Walksnail Avatar Repeater", None),
    "caddxfpv-gimbal-gm3-v2": ("CaddxFPV Gimbal GM3 V2", None),
    "caddxfpv-gm2": ("CaddxFPV GM2", None),
    "caddxfpv-gofilm-20-only": ("CADDXFPV Gofilm 20 Only", None),
    "beta-test-walksnail-nexus-aio-1s-flight-controller-vtx": ("[BETA TEST] Walksnail Nexus AIO-1S Flight Controller & VTX", None),
    "caddxfpv-alink": ("CaddxFPV Alink Controller", None),
    "caddxfpv-t2x2x3-2-3-blade-t-mount-propeller-set-2x-cw-2x-ccw": ('CADDXFPV HQprop T2X2X3 2" 3-Blade T-Mount Propeller Set (2x CW / 2x CCW)', None),
    "caddxfpv-hq-3-blade-propeller-set-2cw-2ccw": ("CaddxFPV HQ 3-Blade Propeller Set (2CW + 2CCW)", None),
    "caddxfpv-curve-micro-16-replacement-propeller-set": ("CaddxFPV Curve Micro 16 Replacement Propeller Set", None),
    "caddxfpv-goggles-battery": ("CaddxFPV Goggles Battery with Power Cable", None),
    "walksnail-redbird-antenna-v2-for-avatar-goggles-x-2pcs": ("Walksnail Redbird Antenna V2 for Avatar HD Goggles X (2pcs)", None),
    "walksnail-ascent-fpv-vrx-pro-antenna": ("Walksnail Ascent FPV VRX PRO Antenna (2pcs)", None),
    "walksnail-moonlight-vtx-usb-cable": ("Free-Walksnail Moonlight VTX USB Cable", None),
    "goggle-x-extension-board": ("Goggles X Extension Board", None),
    "walksnail-ascent-hd-lite-camera-lens": ("Walksnail Ascent HD Lite+ Camera Lens", None),
    "bag-for-walksnail-avatar-hd-goggles-x": ("Bag for Walksnail Avatar HD Goggles X", None),
    "caddxfpv-logo-battery-strap": ("CaddxFPV Logo Battery Strap", None),
}


def named(handle: str) -> tuple[str | None, str, str | None]:
    """(category, brand, MPN) as discovery names a products.json entry without a SKU: from the URL, the title and the handle."""
    title = MENU[handle][0]
    return CADDX.category_of(f"{SITE}/products/{handle}", None, title), CADDX.brand_of(title, handle), CADDX.mpn_of(title, None, handle)


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html", sha256="0" * 64, path="/tmp/x.html")


# ---------------------------------------------------------------- the register row and the saved terms

def test_register_row_records_the_prohibiting_terms_and_the_host_is_refused():
    reg = Register()
    rule = reg.rule_for_host("www.caddxfpv.com")
    assert rule is not None and rule is reg.rule_for_host("caddxfpv.com") and rule.host == "caddxfpv.com"
    assert rule.terms == Terms.PROHIBITS_AUTOMATION and rule.robots == RobotsState.ALLOWED and rule.access == AccessRoute.STRUCTURED
    assert rule.cost == CostClass.FREE and rule.licence == Licence.UNKNOWN and rule.read_on == "2026-11-07" and rule.override is None
    assert rule.publisher_class == "manufacturer" and "Caddx" in rule.publisher and "Walksnail" in rule.publisher
    assert SPIDER_CLAUSE in rule.note and COPY_CLAUSE in rule.note and "GAT-014" in rule.note
    for url in (f"{SITE}/products.json", GOGGLES_X, "https://caddxfpv.com/sitemap.xml"):
        with pytest.raises(AccessDenied, match="prohibit"):
            reg.check(url)
    assert load_register(REPO_ROOT / "catalog_data" / "access_register.json")["caddxfpv.com"].terms == Terms.PROHIBITS_AUTOMATION  # the engine reads the same row


def test_the_saved_terms_carry_the_clauses_the_row_quotes():
    html = fixture_text("caddxfpv.com", "terms-of-service_excerpt.html")
    assert "<title>Terms of Service</title>" in html and "SECTION 12 - PROHIBITED USES" in html and "SECTION 2 - GENERAL CONDITIONS" in html
    assert SPIDER_CLAUSE in html and COPY_CLAUSE + ", use of the Service, or access to the Service" in html and "without express written permission by us" in html
    assert "Our store is hosted on Shopify Inc." in html and "service@caddxfpv.com" in html  # the template's platform line; the contact SECTION 20 names


def test_robots_fixture_matches_the_register_claims():
    """The row says robots 'allowed': the saved file's `*` group (our token has no group of its own) allows the product pages, the
    collections and /products.json, and bars the admin, cart, checkout and account paths and the sort-order collection pages."""
    text = fixture_text("caddxfpv.com", "robots.txt")
    rc = RobotsCache(None)
    rc.load_text("www.caddxfpv.com", text)
    for url in (GOGGLES_X, RATEL_PRO, f"{SITE}/products.json", f"{SITE}/collections/analog-camera", f"{SITE}/pages/terms-of-service", f"{SITE}/sitemap.xml"):
        assert rc.allowed(url), url
    for url in (f"{SITE}/cart/", f"{SITE}/checkout", f"{SITE}/account", f"{SITE}/admin", f"{SITE}/collections/analog-camera?sort_by=price-ascending"):
        assert not rc.allowed(url), url
    assert rc.verdict(GOGGLES_X) == RobotsState.ALLOWED and rc.crawl_delay("www.caddxfpv.com") is None
    assert rc.sitemaps("www.caddxfpv.com") == ["https://www.caddxfpv.com/sitemap.xml"]
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]


# ---------------------------------------------------------------- the placeholder adapter

def test_placeholder_is_registered_without_seeds_and_names_the_clause():
    assert REGISTRY["caddx"] is CADDX and CADDX not in adapters(status="built") and {a.name for a in adapters_for_host("www.caddxfpv.com")} == {"caddx"}
    assert CADDX.status == "placeholder" and CADDX.seeds == () and CADDX.kind == "manufacturer" and CADDX.platform == "shopify" and CADDX.route == AccessRoute.STRUCTURED
    assert CADDX.hosts == ("caddxfpv.com",) and CADDX.licence == Licence.UNKNOWN and CADDX.brand == "Caddx" and CADDX.publisher_class.value == "manufacturer"
    assert "spider, crawl, or scrape" in CADDX.note and "written permission" in CADDX.note and "GAT-014" in CADDX.note
    assert CADDX.extra["seed_when_built"] == f"{SITE}/products.json"  # discovery once permitted, like KDE Direct and CNHL
    assert CADDX.describe()["status"] == "placeholder" and adapter_for_url(GOGGLES_X) is CADDX
    for host in CADDX.hosts + CADDX.file_hosts:  # every host the adapter claims has its register row (the registry consistency rule)
        assert Register().rule_for_host(host) is not None


def test_discovery_skips_the_placeholder_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("caddx", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and CADDX.note in rep["skipped"]
    assert sess.calls == []


def test_product_urls():
    assert all(CADDX.is_product_url(f"{SITE}/products/{h}") for h in MENU)
    assert CADDX.is_product_url("https://caddxfpv.com/products/walksnail-moonlight-vtx") and CADDX.is_product_url(f"{SITE}/collections/analog-camera/products/caddx-ant-analog-camera")
    for url in (f"{SITE}/products.json", f"{SITE}/collections/analog-camera", f"{SITE}/pages/terms-of-service", f"{SITE}/", "https://other.example/products/walksnail-moonlight-vtx"):
        assert not CADDX.is_product_url(url), url


# ---------------------------------------------------------------- category, brand and MPN on the publisher's titles

def test_every_listed_item_is_named_or_held_as_named_by_hand():
    for handle, (title, category) in MENU.items():
        assert named(handle)[0] == category, (handle, title)
    assert {c for _, c in MENU.values()} == {"goggles", "camera", "vtx", "antenna", "gps", "stack", "motor", "battery", "charger", None}


def test_the_video_parts_the_example_aircraft_need():
    assert named("walksnail-avatar-hd-goggles-x-only") == ("goggles", "Walksnail", "AVATAR-HD-GOGGLES-X")
    assert named("walksnail-ascent-goggles") == ("goggles", "Walksnail", "ASCENT-GOGGLES")
    assert named("walksnail-avatar-hd-pro-camera") == ("camera", "Walksnail", "AVATAR-HD-PRO-CAMERA")
    assert named("walksnail-moonlight-camera-only") == ("camera", "Walksnail", "MOONLIGHT-CAMERA")
    assert named("caddxfpv-ratel-pro-analog-camera") == ("camera", "Caddx", "RATEL-PRO-ANALOG-CAMERA")
    assert named("caddx-ant-analog-camera") == ("camera", "Caddx", "ANT-ANALOG-CAMERA")
    assert CADDX.category_of(f"{SITE}/products/caddxfpv-ant-lite-4-3-fpvcycle-edition") is None  # the title names the camera, the handle alone does not
    assert named("walksnail-avatar-hd-vtx-v2-only") == ("vtx", "Walksnail", "AVATAR-HD-VTX-V2")
    # 'Dual Antennas' names a variant of the VTX; an item whose head is the antenna is an antenna even when it names the VTX it fits
    assert named("walksnail-avatar-hd-vtx-v2-only-dual-antennas") == ("vtx", "Walksnail", "AVATAR-HD-VTX-V2-DUAL-ANTENNAS")
    assert named("walksnail-vtx-v2-antenna") == ("antenna", "Walksnail", "VTX-V2-ANTENNA")
    assert named("walksnail-moonlight-vtx") == ("vtx", "Walksnail", "MOONLIGHT-VTX")
    assert CADDX.category_of(None, None, "Walksnail Avatar HD Mini 1s And Mini 1s Lite Module") == "vtx"  # Walksnail calls the VTX alone a 'Module'
    assert named("polar-antenna") == ("antenna", "Caddx", "POLAR-ANTENNA")  # words after 'for' name what it fits, not the item
    assert named("walksnail-redbird-antenna-v2-for-avatar-goggles-x-2pcs")[0] is None  # an antenna for the goggles is ground gear


def test_held_items_are_never_guessed():
    assert MENU["caddxfpv-t2x2x3-2-3-blade-t-mount-propeller-set-2x-cw-2x-ccw"][0].startswith("CADDXFPV HQprop")  # another maker's propeller: its own adapter, not a resale page
    assert CADDX.category_of(f"{SITE}/products/flexible-payments") is None  # the store's payment page sits under /products/
    assert CADDX.category_of(None, None, "CaddxFPV Alink Controller") is None and CADDX.category_of(None, "Accessories", None) is None
    assert CADDX.category_of(None, "FPV Camera", None) == "camera"  # a product type is read last, by the same words


def test_mpn_prefers_the_publishers_sku_then_the_handle_then_the_title():
    assert CADDX.mpn_of("Walksnail Avatar HD Goggles X Only", " sku-test-1 ", "walksnail-avatar-hd-goggles-x-only") == "SKU-TEST-1"  # a synthetic SKU: the variant's code wins
    assert CADDX.mpn_of("Walksnail Avatar HD Goggles X Only", None, GOGGLES_X) == "AVATAR-HD-GOGGLES-X"  # a full URL reads as its handle
    assert CADDX.mpn_of("Walksnail Avatar HD Goggles X Only") == "AVATAR-HD-GOGGLES-X"  # the title gives the same code as the handle
    assert CADDX.mpn_of(None, None, "walksnail-ws-m181gps") == "WS-M181GPS" and CADDX.mpn_of(None, None, "cadx-caddxf4_aio_elrs") == "CADDXF4_AIO_ELRS"
    assert CADDX.mpn_of(None, None, "vtx-for-walksnail-avatar-hd-mini-1s-and-mini-1s-lite-only") == "VTX-FOR-AVATAR-HD-MINI-1S-AND-MINI-1S-LITE"
    assert CADDX.mpn_of(None) is None and CADDX.mpn_of("Walksnail Only") is None


def test_parse_specs_takes_the_brand_from_the_product_line_and_reads_nothing_unprinted():
    """A page without a specification block yields no field: the brand comes from the publisher's own product line (Walksnail for
    the Avatar, Moonlight and Ascent lines, Caddx otherwise), the source is the publisher's page, and nothing is read from a title.
    The pages here are built in the test and carry no figure: no Caddx product page was fetched (the terms prohibit it)."""
    goggles = b"<!doctype html><html><head><title>Walksnail Avatar HD Goggles X Only</title></head><body><h1>Walksnail Avatar HD Goggles X Only</h1></body></html>"
    rec = CADDX.parse_specs(capture(GOGGLES_X), goggles, "goggles", "AVATAR-HD-GOGGLES-X", "Walksnail Avatar HD Goggles X Only")
    assert rec.brand == "Walksnail" and rec.source.publisher == CADDX.publisher and rec.source.url == GOGGLES_X and rec.fields == {} and rec.derivation.value == "parsed_html"
    assert CADDX.parse_specs(capture(GOGGLES_X), goggles, "goggles", "AVATAR-HD-GOGGLES-X").brand == "Walksnail"  # without a title the handle decides
    camera = b"<!doctype html><html><head><title>CADDXFPV Ratel Pro Analog Camera</title></head><body></body></html>"
    rec = CADDX.parse_specs(capture(RATEL_PRO), camera, "camera", "RATEL-PRO-ANALOG-CAMERA", "CADDXFPV Ratel Pro Analog Camera")
    assert rec.brand == "Caddx" and rec.fields == {} and rec.component_id().startswith("RF-CAM-")
