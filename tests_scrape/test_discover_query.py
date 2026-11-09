"""SCR-047: discovery never passes a URL's query or fragment into an MPN. The sitemap and link routes of `jobs.discover` and
`name_from_page` hand an adapter's `mpn_of` the URL's handle (`SourceAdapter.handle_from_url`: the last segment of the path without
the query or the fragment); an adapter whose pages name the product in the query reads it there (EMAX's directory pages, Matek's
portfolio pages). Links and sitemap entries are filed without their fragment; a link that is only a fragment is not followed.

The listing page and the sitemap of the discovery tests are synthetic, on the reserved host shop.example (RFC 2606) with a register
row of its own, for an adapter whose MPN is the handle upper-cased; their handles are real ones the publisher tests name (Caddx's
menu, SpeedyBee's sitemap, RunCam's products.json). The adapter checks use the handles and MPNs of the publisher tests and the saved
EMAX sitemap."""
from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from rotorforge_scrape import discovery, jobs
from rotorforge_scrape.adapters import REGISTRY, register
from rotorforge_scrape.adapters.base import SourceAdapter, url_handle, url_path
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, make_runtime

NOW = datetime(2026, 11, 8, 23, 0, tzinfo=UTC)
SHOP = "https://shop.example"
LISTING_SEED = f"{SHOP}/collections/all"
SITEMAP_SEED = f"{SHOP}/sitemap.xml"
TEST_SOURCE = "discover_query_test"
SHOP_ROW = {"host": "shop.example", "publisher": "Synthetic Shop (test)", "publisher_class": "manufacturer", "terms": "silent", "cost": "free", "robots": "none",
            "access": "http", "licence": "unknown", "read_on": "2026-11-08", "note": "synthetic test host (RFC 2606 .example); never fetched outside the tests"}
EMAX_DETAIL = "https://emaxmodel.com/motor-detail-dark.html?motor=eco-ii-2207"  # in the saved directory sitemap


class HandleShop(SourceAdapter):
    """An adapter whose MPN is the URL's handle upper-cased: the shape of Caddx's and SpeedyBee's slug rules, without their prefixes."""

    def mpn_of(self, title, sku=None, handle=None):
        return handle.upper() if handle else None


def handle_shop(seed: str) -> HandleShop:
    return HandleShop(name=TEST_SOURCE, hosts=("shop.example",), publisher="Synthetic Shop (test)", kind="manufacturer", seeds=(seed,),
                      product_url_patterns=(r"shop\.example/products/",), brand="Synthetic")


def discover_once(tmp_path, seed: str, body: str, content_type: str) -> tuple[dict, Frontier, FakeSession]:
    """`jobs.discover` over one seed the fake session serves, with the synthetic adapter registered for the call only."""
    sess = FakeSession()
    sess.add(seed, 200, body, content_type)
    register_path = tmp_path / "register.json"
    register_path.write_text(json.dumps({"hosts": [SHOP_ROW]}))
    rt = make_runtime(tmp_path, sess, NOW, register_path=register_path)
    register(handle_shop(seed))
    try:
        rep = jobs.discover(TEST_SOURCE, rt=rt)
    finally:
        REGISTRY.pop(TEST_SOURCE, None)
    return rep, Frontier(rt.settings.frontier_dir, TEST_SOURCE), sess


# ---------------------------------------------------------------- the two URL routes of jobs.discover

LISTING = """<html><body>
<a href="/products/walksnail-moonlight-vtx?variant=1">Walksnail Moonlight VTX</a>
<a href="/products/speedybee-f7-v3-flight-controller#reviews">SpeedyBee F7 V3</a>
<a href="/products/runcam-phoenix-2-sp?variant=2#specs">RunCam Phoenix 2 SP</a>
<a href="#top">Top</a><a href="/pages/about">About</a>
</body></html>"""


def test_link_discovery_files_the_handle_without_the_query_or_the_fragment_as_the_mpn(tmp_path):
    rep, fr, sess = discover_once(tmp_path, LISTING_SEED, LISTING, "text/html; charset=utf-8")
    assert rep["errors"] == [] and rep["added"] == 3 and sess.urls() == [LISTING_SEED]
    assert {u: r.meta["mpn"] for u, r in fr.records.items()} == {
        f"{SHOP}/products/walksnail-moonlight-vtx?variant=1": "WALKSNAIL-MOONLIGHT-VTX",  # the query stays in the URL, never in the MPN
        f"{SHOP}/products/speedybee-f7-v3-flight-controller": "SPEEDYBEE-F7-V3-FLIGHT-CONTROLLER",  # a fragment is in neither
        f"{SHOP}/products/runcam-phoenix-2-sp?variant=2": "RUNCAM-PHOENIX-2-SP",
    }
    assert all(r.kind == "product" and r.parent_url == LISTING_SEED for r in fr.records.values())  # '#top' points into the page; the about page is no product


SITEMAP = ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           + "".join(f"<url><loc>{SHOP}{path}</loc></url>" for path in (
               "/products/walksnail-moonlight-vtx?variant=1", "/products/speedybee-f7-v3-bl32-50a-30x30-stack?variant=1&amp;currency=USD",
               "/products/speedybee-f7-v3-flight-controller#specs", "/products/runcam-phoenix-2-sp/?ref=sitemap", "/pages/about"))
           + "</urlset>")


def test_sitemap_discovery_files_the_handle_without_the_query_or_the_fragment_as_the_mpn(tmp_path):
    rep, fr, sess = discover_once(tmp_path, SITEMAP_SEED, SITEMAP, "application/xml")
    assert rep["errors"] == [] and rep["added"] == 4 and sess.urls() == [SITEMAP_SEED]
    assert {u: r.meta["mpn"] for u, r in fr.records.items()} == {
        f"{SHOP}/products/walksnail-moonlight-vtx?variant=1": "WALKSNAIL-MOONLIGHT-VTX",
        f"{SHOP}/products/speedybee-f7-v3-bl32-50a-30x30-stack?variant=1&currency=USD": "SPEEDYBEE-F7-V3-BL32-50A-30X30-STACK",  # '&amp;' is XML for '&'
        f"{SHOP}/products/speedybee-f7-v3-flight-controller": "SPEEDYBEE-F7-V3-FLIGHT-CONTROLLER",  # filed without its fragment
        f"{SHOP}/products/runcam-phoenix-2-sp/?ref=sitemap": "RUNCAM-PHOENIX-2-SP",  # a trailing slash before the query
    }


def test_name_from_page_reads_the_handle_without_the_query_or_the_fragment():
    page = "<html><head><title>Walksnail Moonlight VTX</title></head><body></body></html>"
    named = handle_shop(LISTING_SEED).name_from_page(page, f"{SHOP}/products/walksnail-moonlight-vtx?variant=1#specs")
    assert named["mpn"] == "WALKSNAIL-MOONLIGHT-VTX" and named["named_by"]["mpn"] == "URL" and named["held"] is None


def test_links_and_sitemap_entries_are_filed_without_their_fragment():
    html = ('<a href="/products/a#reviews">a</a><a href="#top">top</a><a href=" #grid ">grid</a><a href="?page=2#grid">2</a>'
            '<a href="/files/sheet.pdf#page=3">sheet</a><a href=" /products/a ">a again</a>')
    assert discovery.links(html, LISTING_SEED) == [f"{SHOP}/products/a", f"{LISTING_SEED}?page=2", f"{SHOP}/files/sheet.pdf"]
    assert discovery.linked_files(html, LISTING_SEED, (".pdf",)) == [f"{SHOP}/files/sheet.pdf"]  # a datasheet linked at one of its pages is found
    fr = Frontier("/nonexistent-dir-never-saved", TEST_SOURCE)
    listed = [f"{SHOP}/products/a#specs", f"{SHOP}/products/a", f"{SHOP}/products/b?variant=1#specs"]
    assert discovery.file_urls(fr, listed, lambda u: "/products/" in u) == 2 and set(fr.records) == {f"{SHOP}/products/a", f"{SHOP}/products/b?variant=1"}


def test_url_handle_is_the_last_path_segment_without_the_query_or_the_fragment():
    assert url_handle("https://www.caddxfpv.com/products/walksnail-moonlight-vtx?variant=1") == "walksnail-moonlight-vtx"
    assert url_handle("https://www.speedybee.com/speedybee-f7-v3-flight-controller/?setCurrencyId=1#specs") == "speedybee-f7-v3-flight-controller"
    assert url_handle("/products/runcam-phoenix-2-sp#specs") == url_handle("runcam-phoenix-2-sp?variant=1") == "runcam-phoenix-2-sp"
    assert url_handle("https://www.mateksys.com/?portfolio=h743-slim") is None and url_handle("https://shop.example/") is None and url_handle(None) is None
    assert url_path("https://shop.example/a/b?x=1#y") == "/a/b" and url_path("a:b?x=1") == "a:b"  # a ':' outside a full URL is no scheme


# ---------------------------------------------------------------- every adapter rule that reads a handle off a URL

# (adapter, a handle the publisher tests name, the MPN they give it); each handle is also tried with a query, a fragment and both,
# as a path with and without a trailing slash before the query, and as a URL through `handle_from_url`
HANDLES = [
    ("caddx", "walksnail-moonlight-vtx", "MOONLIGHT-VTX"),
    ("speedybee", "speedybee-f7-v3-flight-controller", "F7-V3-FLIGHT-CONTROLLER"),
    ("runcam", "runcam-phoenix-2-sp", "PHOENIX-2-SP"),
    ("emax", "emax-eco-ii-3214-brushless-motor", "ECOII-3214"),
    ("hqprop", "hqprop-t36x3x3-grey-2cw2ccw-poly-carbonate-15mm-p0567.html", "T36X3X3"),
    ("iflight", "XING2-2207-4S-6S-FPV-Motor-Unibell-Black-for-Nazgul-Evoque-F5-pro1610", "XING2 2207"),
    ("tmotor", "P60-pin-kv170-p-type.html", "P60 PIN KV170"),
    ("apc", "PER3_10x45MR.dat", "10X45MR"),
    ("geprc", "gep-domain4-2-frame", "GEP-DOMAIN4-2"),
    ("gemfan", "gemfan-hurricane-51466-mck-v2-3-blade-propeller.html", "51466"),
    ("dalprop", "Dalprop-T5045BN-Propeller-g-56.html", "T5045BN"),
    ("mad", "mad-components-5008-eee", "5008 EEE"),
    ("axisflying", "motor-az6215-12s", "AZ6215"),
    ("brotherhobby", "avenger-2812-v3-motorcw", "AVENGER 2812 V3"),
]


@pytest.mark.parametrize(("name", "handle", "mpn"), HANDLES, ids=[h[0] for h in HANDLES])
def test_an_adapter_names_a_handle_alike_with_a_query_or_a_fragment(name, handle, mpn):
    a = REGISTRY[name]
    assert a.mpn_of(None, None, handle) == mpn
    for variant in (f"{handle}?variant=1", f"{handle}#specs", f"{handle}?variant=1#specs", f"/products/{handle}/?ref=x", f"/products/{handle}?variant=1#specs"):
        assert a.mpn_of(None, None, variant) == mpn, variant
    url = f"{SHOP}/products/{handle}?variant=1&currency=USD#specs"
    assert a.handle_from_url(url) == handle and a.mpn_of(None, None, a.handle_from_url(url)) == mpn


def test_a_query_never_supplies_the_code_or_the_category():
    """A rule that searches the handle for a code or a word finds none in the query: the query names no part."""
    assert REGISTRY["gemfan"].mpn_of(None, None, "propellers.html?id=51466") is None and REGISTRY["dalprop"].mpn_of(None, None, "propellers.html?ref=7040") is None
    assert REGISTRY["apc"].mpn_of(None, None, "https://www.apcprop.com/download.php?file=PER3_10x45MR.dat") is None
    tm = REGISTRY["tmotor"]
    assert tm.category_of("https://store.tmotor.com/product/P60-pin-kv170-p-type.html?from=prop-page") == tm.category_of("https://store.tmotor.com/product/P60-pin-kv170-p-type.html") == "motor"
    assert REGISTRY["holybro"].mpn_of(None, None, "/autopilot/pixhawk-6c/technical-specification?q=1#overview") == "PIXHAWK-6C"
    assert REGISTRY["caddx"].category_of("https://www.caddxfpv.com/products/walksnail-moonlight-vtx?variant=1#specs") == "vtx"


def test_emax_and_matek_read_the_product_name_in_the_query():
    emax, matek = REGISTRY["emax"], REGISTRY["matek"]
    assert emax.handle_from_url(EMAX_DETAIL) == emax.handle_from_url(EMAX_DETAIL + "#specs") == "eco-ii-2207" and emax.mpn_of(None, None, "eco-ii-2207") == "ECOII-2207"
    shop_page = "https://shop.emaxmodel.com/products/emax-eco-ii-3214-brushless-motor?variant=1"
    assert emax.handle_from_url(shop_page) == "emax-eco-ii-3214-brushless-motor"  # the shop names its products in the path
    pages, _ = discovery.parse_sitemap(fixture_bytes("emaxmodel.com", "sitemap_excerpt.xml"))
    named = {u: emax.mpn_of(None, None, emax.handle_from_url(u)) for u in pages if emax.is_product_url(u)}
    motors = {u: m for u, m in named.items() if "/motor-detail-dark.html?" in u}
    assert len(named) == 21 and len(motors) == 9 and all(motors.values()) and named[EMAX_DETAIL] == "ECOII-2207"
    assert not any(m and set(m) & set("?#=&") for m in named.values())
    portfolio = "https://www.mateksys.com/?portfolio=h743-slim"
    assert matek.handle_from_url(portfolio) == matek.handle_from_url(portfolio + "#specs") == "h743-slim" and matek.mpn_of(None, None, "h743-slim") == "H743-SLIM"
    assert matek.handle_from_url("https://www.mateksys.com/?page_id=3834") is None  # a category page names no product
