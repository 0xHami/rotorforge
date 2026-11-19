"""Package acq-adapters: discovery resolves relative links against the document's `<base href>` (SCR-041), a sitemap walk reads the
advertised sitemaps and every child before it guesses `/sitemap.xml` (SCR-043), and the KDE and SpeedyBee adapters name no catalogue
part for an accessory or a complete aircraft (the diagnoses of 2026-11-07). The saved pages are listed with their provenance in
tests_scrape/fixtures/README.md; the one-line pages built inside the tests are labelled synthetic. No test opens the network."""
from __future__ import annotations

from datetime import UTC, datetime

from rotorforge_scrape import discovery, jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR
from rotorforge_scrape.adapters.stores import KDE_STORE
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
TM = "https://store.tmotor.com/"
TM_CATEGORY = TM + "categorys/uav-motor-u-type"
TM_PRODUCT = TM + "product/air-gear-355-combo-set.html"
TM_PRODUCTS = {TM + "product/" + slug for slug in ("air-gear-355-combo-set.html", "air-gear-450II-combo-set.html", "air-gear-355-quick-release-version.html",
                                                   "u3-motor-u-power.html", "u-power-u5.html", "tmotor-u7-v2-motor-u-power.html")}
SB_INDEX = "https://www.speedybee.com/xmlsitemap.php"
SB_CHILDREN = [f"{SB_INDEX}?type={t}&page=1" for t in ("pages", "products", "categories", "brands", "news")]
SB_PRODUCTS_CHILD = SB_CHILDREN[1]
SB_GUESS = "https://www.speedybee.com/sitemap.xml"
KDE_PJ1 = "https://www.kdedirect.com/products.json?limit=250&page=1"


# ---------------------------------------------------------------- SCR-041: <base href>

def test_links_resolve_against_the_documents_base_href():
    """T-Motor's category pages declare <base href="https://store.tmotor.com/"> and link products as 'product/<slug>.html'; resolved
    against the page URL they became /categorys/product/<slug>.html, which answered 404 for 207 of 213 records on 2026-11-07."""
    html = fixture_text("store.tmotor.com", "category_u-type_excerpt.html")
    assert discovery.document_base(html, TM_CATEGORY) == TM
    found = discovery.links(html, TM_CATEGORY)
    assert set(found) >= TM_PRODUCTS | {TM + "categorys/uav-motor-u-power", TM + "categorys/airgear-series-combo-set", TM + "favicon.ico"}
    assert not any("/categorys/product/" in u or "/categorys/categorys/" in u for u in found)
    assert {u for u in found if TMOTOR.is_product_url(u)} == TM_PRODUCTS
    # without the <base> tag the same hrefs resolve against the page, as before
    bare = html.replace('<base href="https://store.tmotor.com/" >', "")
    assert discovery.document_base(bare, TM_CATEGORY) == TM_CATEGORY and TM + "categorys/product/u3-motor-u-power.html" in discovery.links(bare, TM_CATEGORY)


def test_a_base_that_is_not_an_http_url_is_ignored_and_a_relative_one_resolves_against_the_page():
    """Synthetic one-line pages: the base is the first <base href>, resolved against the page URL as a browser does; a base that does
    not give an http(s) URL (javascript:, data:, empty) leaves the page URL in charge."""
    page = "https://shop.example/a/b/page.html"
    for odd in ('<base href="javascript:void(0)">', '<base href="data:text/html,x">', '<base href="">', "<base target=\"_blank\">"):
        assert discovery.document_base(f"<html><head>{odd}</head><body><a href='p.html'>x</a></body></html>", page) == page, odd
        assert "https://shop.example/a/b/p.html" in discovery.links(f"<head>{odd}</head><a href='p.html'>x</a>", page), odd
    assert discovery.document_base('<head><base href="/shop/"></head>', page) == "https://shop.example/shop/"
    assert discovery.document_base("<head><BASE HREF='https://cdn.example/x/'><base href='https://second.example/'></head>", page) == "https://cdn.example/x/"
    assert discovery.links('<head><base href=https://cdn.example/x/ ></head><a href="y.pdf">', page) == ["https://cdn.example/x/y.pdf"]  # unquoted value


def test_linked_files_resolve_against_the_documents_base_href():
    """The product page's gallery pictures are 'images/<yyyymm>/goods_img/<name>.jpg' under the same <base>: the files live at
    /images/..., not /product/images/..."""
    html = fixture_text("store.tmotor.com", "product_air-gear-355_gallery_excerpt.html")
    files = discovery.linked_files(html, TM_PRODUCT)
    assert files == [f"{TM}images/202608/goods_img/air-gear-355-260820-white-common-{n}.jpg" for n in (3, 4, 1, 2)]


def test_tmotor_category_discovery_files_the_store_product_urls(tmp_path):
    sess = FakeSession()
    sess.add(TM_CATEGORY, 200, fixture_text("store.tmotor.com", "category_u-type_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW)
    saved = TMOTOR.seeds
    try:
        TMOTOR.seeds = (TM_CATEGORY,)
        rep = jobs.discover("tmotor", rt=rt)
    finally:
        TMOTOR.seeds = saved
    assert rep["errors"] == [] and rep["added"] == 6 and sess.urls() == [TM_CATEGORY]
    fr = Frontier(rt.settings.frontier_dir, "tmotor")
    assert set(fr.records) == TM_PRODUCTS and all(r.kind == "product" and r.parent_url == TM_CATEGORY for r in fr.records.values())
    assert {u.rsplit("/", 1)[-1]: r.meta["category"] for u, r in fr.records.items()} == {
        "air-gear-355-combo-set.html": "powertrain", "air-gear-450II-combo-set.html": "powertrain", "air-gear-355-quick-release-version.html": "powertrain",
        "u3-motor-u-power.html": "motor", "u-power-u5.html": None, "tmotor-u7-v2-motor-u-power.html": "motor"}  # 'u-power-u5' names no part (SCR-052)
    assert not TMOTOR.is_product_url(TM + "categorys/product/u3-motor-u-power.html")  # the shape the page-relative resolution produced does not exist


def test_tmotor_store_robots_and_register_row():
    """The store answers a robots.txt (ECShop's, read by the run of 2026-11-07): CMS, search, goods.php and sort-order paths are barred,
    the category seeds and /product/ pages are not; the register row says so."""
    rb = Robots.parse(fixture_text("store.tmotor.com", "robots.txt"))
    assert rb.allowed(TM_CATEGORY) and all(rb.allowed(u) for u in TM_PRODUCTS) and rb.crawl_delay() is None
    assert not rb.allowed(TM + "goods.php?id=1197") and not rb.allowed(TM + "categorys/uav-motor-u-type-DESC") and not rb.allowed(TM + "search.php?keywords=u8")
    row = Register().rule_for_host("store.tmotor.com")
    assert row is not None and row.robots.value == "allowed" and row.terms.value == "silent"


# ---------------------------------------------------------------- SCR-043: sitemap indexes whose children share one path

# Every `speedybee-` product page of the saved products child (whole, 78 entries), named by hand from its slug: the part the slug
# names, or None (held until a page names it) for a complete aircraft, an accessory or spare, and the TX Ultra radio, whose slug names
# no category. The AIO boards are flight controllers by SpeedyBee's own slug ('…-aio-flight-controller').
SB_NAMED: dict[str | None, tuple[str, ...]] = {
    "flight_controller": ("f7-v3-flight-controller", "f405-v3-30x30-flight-controller", "f745-35a-bls-25-5x25-5-aio-flight-controller",
                          "f405-aio-40a-bluejay-25-5x25-5-3-6s-flight-controller", "f405-aio-v2-35-40a-bluejay-25-5x25-5-3-6s-flight-controller"),
    "stack": ("f405-v3-bls-50a-30x30-fc-esc-stack", "f405-v3-bls-60a-30x30-fc-esc-stack", "f405-v4-bls-55a-30x30-fc-esc-stack", "f405-v4-bls-60a-30x30-fc-esc-stack",
              "f405-v5-55a-stack", "f405-mini-bls-35a-20x20-stack", "f7-v3-bl32-50a-30x30-stack", "f7-mini-35a-3-6s-8-bit-flight-controller-stack"),
    "esc": ("f7-v3-bl32-50a-4-in-1-esc", "f405-bls-50a-30x30-4-in-1-esc", "bls-60a-30x30-4-in-1-esc"),
    "frame": ("bee25-frame", "bee35-3-5-inch-frame", "master3x-frame"),
    "motor": ("1404-4600kv-motor-bee25-2-5-inch-fpv", "1507-3600kv-motor-master3x-3-3-6-inch-fpv", "2006-1950kv-motor-bee35-3-5-inch-fpv",
              "2306-5-1800kv-motor-master5v2-5-inch-fpv"),
    "regulator": ("f405-aio-9v-5v-2a-external-bec", "12v-1a-micro-bec-module-with-physical-switch-support-3-6s-lipo"),
    "antenna": ("expresslrs-elrs-915mhz-t-antenna",),
    None: ("mario-minix-modular-o4-lite-o4-pro-hd-digital-vtx-fpv-drone", "bee25-2-5-inch-drone-hd-o3-air-unit-fpv",  # complete aircraft: not a vtx
           "bee35-3-5-inch-drone-hd-o3-air-unit-fpv", "master3x-drone", "mario5-drone",
           "bee35-propeller-protection-duct", "jst-xh-2-6s-lipo-battery-balance-cable-charging-extension-wire-22awg",  # not a propeller, not a battery
           "carbon-fiber-arm-for-fs225-v2-frame-1-pcs", "master-5-v1-arm", "master-5-v1-hd-arm",  # spare arms, not frames
           "programable-2812-arm-leds-4-pcs", "master-5-v1-v2-programmable-2812-cellular-led", "master-5-v1-o3-installation-kit",
           "nd-uv-cpl-filter-set-compatible-with-o4-air-unit-pro-for-bee25-master3x-fpv-drones", "bee25-master-3x-o4-pro-aluminum-alloy-head-new-version",
           "bee25-multi-color-injection-molded-parts", "mario-minix-accessories", "f405-aio-type-c-extension-module", "short-circuit-protector-smart-power-tester",
           "adapter-3", "tx-ultra"),
}


def test_the_sitemap_index_children_share_one_path_and_are_unescaped():
    pages, children = discovery.parse_sitemap(fixture_bytes("speedybee.com", "xmlsitemap_index.xml"))
    assert pages == [] and children == SB_CHILDREN  # '&amp;' in <loc> is the XML escape of '&'


def test_a_sitemap_walk_reads_the_seed_index_and_its_children_before_guessing():
    """The walk of 2026-11-07 asked for the guessed /sitemap.xml right after the index, before the five children; that request
    answered a 404 page the block detector of that hour called a challenge, the host was stopped, and every child fetch was refused
    silently. The advertised sitemaps and their children now come first; /sitemap.xml is asked only when no seed gave a sitemap."""
    bodies = {SB_INDEX: fixture_bytes("speedybee.com", "xmlsitemap_index.xml"), SB_PRODUCTS_CHILD: fixture_bytes("speedybee.com", "xmlsitemap_products.xml")}
    fetched: list[str] = []

    def fetch(url: str) -> bytes | None:
        fetched.append(url)
        return bodies.get(url)

    urls = discovery.discover_sitemaps(SB_INDEX, fetch, seeds=[SB_INDEX])
    assert fetched == [SB_INDEX, *SB_CHILDREN] and SB_GUESS not in fetched
    assert len(urls) == 78 and urls[0] == "https://www.speedybee.com/8gb-class10-high-speed-microsd-card-for-blackbox-logging-tested-by-speedybee/"
    assert urls[-1] == "https://www.speedybee.com/hqprop-duct-t90mmx3-for-bee35-2cw-2ccw/"
    # no seed answers with a sitemap: the conventional /sitemap.xml is the fallback, asked once, last
    fetched.clear()
    assert discovery.discover_sitemaps(SB_INDEX, lambda u: fetched.append(u) or None, seeds=[SB_INDEX, SB_INDEX]) == []
    assert fetched == [SB_INDEX, SB_GUESS]
    # a seed that answers something that is not a sitemap (a soft-404 page at 200) counts as no sitemap
    fetched.clear()
    assert discovery.discover_sitemaps(SB_INDEX, lambda u: fetched.append(u) or b"<html><body>Not found</body></html>", seeds=[SB_INDEX]) == []
    assert fetched == [SB_INDEX, SB_GUESS]


def test_speedybee_discovery_files_and_names_the_products_child_when_the_guess_would_block(tmp_path):
    """Through jobs.discover on the saved index and the whole products child, with /sitemap.xml answering 403 (a block that stops the
    host): the guess is never asked, every `speedybee-` product page is filed, and each is named as SB_NAMED says."""
    sess = FakeSession()
    sess.add(SB_INDEX, 200, fixture_bytes("speedybee.com", "xmlsitemap_index.xml"), "text/xml; charset=UTF-8")
    sess.add(SB_PRODUCTS_CHILD, 200, fixture_bytes("speedybee.com", "xmlsitemap_products.xml"), "text/xml; charset=UTF-8")
    sess.add(SB_GUESS, 403, "<html><head><title>403 Forbidden</title></head><body>Forbidden</body></html>")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.speedybee.com": fixture_text("speedybee.com", "robots.txt")})
    rep = jobs.discover("speedybee", rt=rt)
    assert rep["errors"] == [] and SB_GUESS not in sess.urls() and sess.urls() == [SB_INDEX, *SB_CHILDREN]
    expected = {f"https://www.speedybee.com/speedybee-{slug}/": cat for cat, slugs in SB_NAMED.items() for slug in slugs}
    assert len(expected) == 47 and rep["added"] == 47  # the other 31 entries lack the speedybee- slug: other brands' items, cables, mounts, sets
    fr = Frontier(rt.settings.frontier_dir, "speedybee")
    assert set(fr.records) == set(expected) and all(r.kind == "product" for r in fr.records.values())
    assert {u: r.meta["category"] for u, r in fr.records.items()} == expected
    for u, r in fr.records.items():  # until a page hands over the SKU, the MPN is the slug without its speedybee- prefix
        assert r.meta["mpn"] == u.removeprefix("https://www.speedybee.com/speedybee-").rstrip("/").upper(), u
    assert fr.records["https://www.speedybee.com/speedybee-f7-v3-flight-controller/"].meta == {"category": "flight_controller", "mpn": "F7-V3-FLIGHT-CONTROLLER"}


# ---------------------------------------------------------------- KDE: accessories are no catalogue part

KDE_EXPECTED = {
    "kde6815xf-sr": None,  # 'Motor Shafts': a shaft replacement kit
    "kde13218xf-sr-series-shaft-replacement-kit": None,  # the same kit with an empty product type
    "kde2315xf-brk": None,  # 'Replacements': a bearing kit
    "kdexf-pa612-rh": None,  # 'Propeller Adapters'
    "kde-dpahl-ml": None,  # 'Propeller Adapters': the blade hub; its page states a weight, which made it a propeller with a mass
    "kde-twhb25": None,  # 'Torque Wrench': a hex bit ('Blade' in the title made it a propeller)
    "kde-dma": None,  # 'Electronic Speed Controllers': the USB programming adapter
    "kde-ubecuvc": "regulator",  # 'Electronic Speed Controllers': KDE's title names a Battery Eliminator Circuit
    "kde-uas55hvc": "esc",  # an ESC with an empty product type: the title names it
    "kde-uas85uvc": "esc",
    "kde7215xf-135": "motor",
    "kde-cf125-dp": "propeller",
}


def test_kde_names_accessories_as_no_part_and_the_ubec_as_a_regulator(tmp_path):
    """The 2026-11-07 KDE run gave 59 candidates without a spec field: 51 accessory pages without a spec table (30 shaft kits,
    18 propeller adapters, 2 torque-wrench bits, the programming adapter) that the product-type fallback named motor, propeller
    or ESC, and 8 documents linked from one ESC page (manuals, protocol and geometry sheets, a datasheet). The saved products.json
    excerpt now gives these categories."""
    sess = FakeSession()
    sess.add(KDE_PJ1, 200, fixture_bytes("kdedirect.com", "products_accessories_excerpt.json"), "application/json")
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("kde", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 12 and sess.urls() == [KDE_PJ1]
    fr = Frontier(rt.settings.frontier_dir, "kde")
    got = {r.meta["handle"]: r.meta["category"] for r in fr.records.values()}
    assert got == KDE_EXPECTED
    assert fr.records["https://www.kdedirect.com/products/kde-ubecuvc"].meta["mpn"] == "KDE-UBECUVC"
    assert KDE.category_of(product_type="Propeller Blades") == "propeller" and KDE.category_of(product_type="KDECAN Bus Wires") is None
    assert KDE.category_of(product_type="Motor Shafts") is None and KDE.category_of(product_type="Some New Type", title="KDE9999XF-100 Brushless Motor") is None


def test_the_kde_store_names_listings_by_the_same_rule():
    """The store's listings come from the same products.json; a listing whose category contradicts the part's is never attached
    (listings/match.py), so the UBEC listing must say regulator like its component, and an accessory listing names no category."""
    prods = KDE_STORE.products(fixture_bytes("kdedirect.com", "products_accessories_excerpt.json"))
    cands = KDE_STORE.listings_from_products(prods, NOW.date())
    by_handle = {c.raw["handle"]: c.category for c in cands}
    assert by_handle == KDE_EXPECTED and all(c.store == "kde_store" and c.method == "platform" for c in cands)
