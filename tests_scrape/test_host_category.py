"""SCR-052: a category is never read from the host name. The shared keyword guess (`SourceAdapter.category_of`) reads the product
type, the title, the tags and the URL's words (`SourceAdapter.url_text`: the path, plus the handle an adapter reads off the query
where its pages name the product there), never the scheme, the host or the rest of the query; the adapter rules that read a URL
for keywords themselves read the same words (HQProp, Axisflying, Diatone, GEPRC, Tattu, SpeedyBee, Foxeer, Gemfan). So the word
'motor' in store.tmotor.com names no part for a T-Motor store URL whose own words name none (propellers among them), nor 'motor'
in mad-motor.com for MAD, nor 'prop' in hqprop.com for HQProp's own rule, and every registered adapter's rule, its own or the
shared one, files a URL the same whatever rule word its query, its fragment or a subdomain of its host holds (Foxeer's 'goggle',
Tattu's 'charger'). A protocol-relative URL ('//store.tmotor.com/...') is a full URL without its scheme: `url_path` and
`url_handle`, and every rule that reads a URL through them (T-Motor's own words, Happymodel's post slug, Holybro's docs path), read
its path and never take its host for a path segment.

The inputs are saved real ones: the T-Motor U-type category page and the U5 and T9545-B product page excerpts, the U8II Pro excerpt
at the store's goods.php address, the HQProp sitemap excerpt, the Holybro Pixhawk 6C table of contents and the Happymodel news
listing (tests_scrape/fixtures/README.md), and the MAD URLs its publisher tests name. The query, fragment and subdomain checks use
synthetic URLs: a synthetic handle on the reserved host shop.example (RFC 2606), and on the registered hosts the site root or the
path '/products/x', which names no part, with a rule's own word (`rule_words`) in the query, the fragment or a subdomain."""
from __future__ import annotations

import re
import sys
from datetime import UTC, datetime

from rotorforge_engine.schema.components import Category
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters import REGISTRY
from rotorforge_scrape.adapters.base import CATEGORY_KEYWORDS, SourceAdapter, page_text, url_handle, url_path
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR, keyword_category
from rotorforge_scrape.discovery import links, parse_sitemap
from rotorforge_scrape.frontier import Frontier, FrontierRecord

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

TM = "https://store.tmotor.com/"
U_TYPE = TM + "categorys/uav-motor-u-type"  # category_u-type_excerpt.html
U5 = TM + "product/u-power-u5.html"  # product_u-power-u5_excerpt.html
T9545B = TM + "product/t9545-b-polymer-straight.html"  # product_t9545-b_excerpt.html
U8II_PRO = TM + "goods.php?id=1197"  # the address product_u8ii_pro_excerpt.html was read at
HOLYBRO_PAGE = "https://docs.holybro.com/autopilot/pixhawk-6c"  # page_pixhawk-6c_nav_excerpt.html
HM_LISTING = "https://www.happymodel.cn/index.php/news-2/"  # news-2_excerpt.html
HTML = "text/html; charset=utf-8"
NOW = datetime(2026, 11, 9, 2, 0, tzinfo=UTC)


def no_scheme(url: str) -> str:
    """The protocol-relative form of a full URL: 'https://store.tmotor.com/a' gives '//store.tmotor.com/a'."""
    return "//" + url.split("://", 1)[1]


def heading(html: str) -> str | None:
    m = re.search(r"<h1\b[^>]*>(.*?)</h1>", html, re.S | re.I)
    return page_text(m.group(1)) if m else None


def url_names(a: SourceAdapter, url: str) -> dict:
    """What discovery files for a URL found on an index page or in a sitemap: the category and the MPN the adapter reads off the URL alone."""
    return {"category": a.category_of(url), "mpn": a.mpn_of(None, None, a.handle_from_url(url))}


def rule_words() -> list[str]:
    """The words the category rules match, spelled as URL text (lower case, a space as '-'): the shared keyword table, every (word,
    category) table an adapter's module holds (Foxeer's 'goggle', SpeedyBee's '4-in-1-esc', Axisflying's '-fc') and the catalogue's
    category names, which carry the words rules test inline (Tattu's 'charger', HQProp's 'motor', the 'prop' Gemfan finds in
    'propeller')."""
    words = {kw for kw, _ in CATEGORY_KEYWORDS} | {c.value for c in Category}
    for a in REGISTRY.values():
        for table in vars(sys.modules[type(a).__module__]).values():
            if isinstance(table, tuple) and table and all(isinstance(p, tuple) and len(p) == 2 and isinstance(p[0], str) for p in table):
                words |= {p[0] for p in table}
    spelled = {w.strip().lower() for w in words}
    return sorted(w.replace(" ", "-") for w in spelled if re.fullmatch(r"[a-z0-9 _-]+", w))


def test_a_tmotor_store_page_whose_title_and_path_name_no_part_is_not_filed_as_a_motor():
    page = fixture_text("store.tmotor.com", "product_t9545-b_excerpt.html")
    assert heading(page) == "T9545-B-2PCS/PAIR"
    assert TMOTOR.category_of(T9545B, None, heading(page)) is None  # neither the path nor the heading names a part; the host's 'motor' did
    for url in (U5, T9545B, U8II_PRO, TM, TM.rstrip("/"), "http://store.tmotor.com/goods.php?id=1197#motor", "//store.tmotor.com/", "//store.tmotor.com",
                no_scheme(T9545B)):
        assert TMOTOR.category_of(url) is None and keyword_category(url, None, None) is None, url  # T-Motor's own words as well as the shared guess
    # discovery files the URL with no category, so the page's own words name the part: a propeller, never a motor
    rec = FrontierRecord("tmotor", T9545B, "product", meta=url_names(TMOTOR, T9545B))
    assert rec.meta == {"category": None, "mpn": None}
    named = jobs.name_record(TMOTOR, rec, HTML, page.encode())
    # the model code the name opens with, never the sku the store prints on several products' pages (CAT-055)
    assert (named.category, named.mpn, named.held) == ("propeller", "T9545-B", None)
    assert named.note == "Named from the page: category propeller from the JSON-LD Product name, MPN T9545-B from the JSON-LD Product name"


def test_a_tmotor_page_whose_path_names_a_motor_still_is():
    assert TMOTOR.category_of(TM + "product/u3-motor-u-power.html") == TMOTOR.category_of("//store.tmotor.com/product/u3-motor-u-power.html") == "motor"  # 'motor' in the path
    assert TMOTOR.category_of(TM + "product/P60-pin-kv170-p-type.html") == "motor"  # a KV in the path
    assert TMOTOR.category_of(TM + "categorys/product/ns17x5_8-prop-uav-carbon-fiber.html") == "propeller"
    named = TMOTOR.name_from_page(fixture_text("store.tmotor.com", "product_u8ii_pro_excerpt.html"), U8II_PRO)
    assert (named["category"], named["named_by"]["category"]) == ("motor", "first heading")  # the heading's KV100; goods.php names nothing


def test_discovery_names_what_the_url_says_and_the_page_names_the_rest(tmp_path):
    sess = FakeSession()
    sess.add(U_TYPE, 200, fixture_text("store.tmotor.com", "category_u-type_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW)
    saved = TMOTOR.seeds
    try:
        TMOTOR.seeds = (U_TYPE,)
        rep = jobs.discover("tmotor", rt=rt)
    finally:
        TMOTOR.seeds = saved
    fr = Frontier(rt.settings.frontier_dir, "tmotor")
    assert rep["errors"] == [] and {u.rsplit("/", 1)[-1]: r.meta["category"] for u, r in fr.records.items()} == {
        "air-gear-355-combo-set.html": "powertrain", "air-gear-450II-combo-set.html": "powertrain", "air-gear-355-quick-release-version.html": "powertrain",
        "u3-motor-u-power.html": "motor", "tmotor-u7-v2-motor-u-power.html": "motor", "u-power-u5.html": None}
    named = jobs.name_record(TMOTOR, fr.records[U5], HTML, fixture_bytes("store.tmotor.com", "product_u-power-u5_excerpt.html"))
    assert (named.category, named.mpn, named.held) == ("motor", "U5 KV400", None)
    assert named.note == "Named from the page: category motor from the JSON-LD Product name, MPN U5 KV400 from the JSON-LD Product name"


def test_the_shared_guess_reads_the_urls_path_never_its_scheme_host_or_query():
    mad = REGISTRY["mad"]
    assert type(mad).category_of is SourceAdapter.category_of  # MAD keeps the shared guess
    assert mad.category_of("https://mad-motor.com/products/mad-components-5008-eee") is None  # 'motor' in mad-motor.com named it
    assert mad.category_of("https://mad-motor.com/products/mad-components-m6c12-eee-industrial-drone-motor") == "motor"
    assert mad.category_of("https://mad-motor.com/products/mad-eastwind-80a-bldc-14s-drone-esc") == "esc"
    assert TMOTOR.url_text(U5 + "?from=motor#prop") == "/product/u-power-u5.html" and TMOTOR.url_text("//store.tmotor.com/product/a.html") == "/product/a.html"
    assert TMOTOR.url_text(TM) is None and TMOTOR.url_text(None) is None and TMOTOR.url_text("u-power-u5.html?x=1") == "u-power-u5.html"
    for root in ("//store.tmotor.com/", "//store.tmotor.com", "//mad-motor.com/", "//mad-motor.com"):  # a protocol-relative site root has no path words
        assert TMOTOR.url_text(root) is None and mad.url_text(root) is None, root
    assert TMOTOR.category_of("//store.tmotor.com/") is None and mad.category_of("//mad-motor.com/") is None
    assert mad.category_of("//mad-motor.com/products/mad-components-m6c12-eee-industrial-drone-motor") == "motor"  # its path still names it
    shop = SourceAdapter(name="host_category_test", hosts=("shop.example",), publisher="Synthetic Shop (test)", kind="manufacturer")
    assert shop.category_of("https://shop.example/products/a-b?ref=motor") is None and shop.category_of("https://shop.example/products/a-motor?ref=b") == "motor"
    foxeer, tattu = REGISTRY["foxeer"], REGISTRY["tattu"]  # rules of their own over the same URL words: their keywords in the query or fragment name nothing
    assert foxeer.category_of("https://www.foxeer.com/products/x?ref=antenna#goggle") is None and foxeer.category_of("https://www.foxeer.com/products/goggle-x?ref=antenna") == "goggles"
    assert tattu.category_of("https://genstattu.com/products/x?ref=lipo-charger") is None and tattu.category_of("https://genstattu.com/products/x-charger?ref=lipo") == "charger"
    matek = REGISTRY["matek"]  # a Matek product page names the product in the query; that handle is the URL's word, the rest of the query is not
    assert matek.url_text("https://www.mateksys.com/?portfolio=h743-slim") == "h743-slim" and matek.url_text("https://www.mateksys.com/?page_id=2845&x=motor") is None


def test_hqprop_reads_prop_in_the_url_path_never_in_the_host():
    hq = REGISTRY["hqprop"]
    pages, _ = parse_sitemap(fixture_bytes("hqprop.com", "sitemap_excerpt.xml"))
    named = {u: hq.category_of(u) for u in pages if hq.is_product_url(u)}
    flowerpig = "https://hqprop.com/flowerpig-r29v4-pink-2cw2ccw-poly-carbonate-p0548.html"  # no size code, no 'prop' in its slug
    assert len(named) == 45 and [u for u, c in named.items() if c != "propeller"] == [flowerpig] and named[flowerpig] is None
    assert hq.category_of("https://hqprop.com/hqprop-t36x3x3-grey-2cw2ccw-poly-carbonate-15mm-p0567.html") == "propeller"  # its size code
    assert hq.category_of("https://hqprop.com/") is None
    ethix = hq.name_from_page(fixture_text("hqprop.com", "product_ethix-p2_excerpt.html"), "https://hqprop.com/ethix-p2-pickle-prop-2cw2ccw-poly-carbonate-p0459.html")
    assert (ethix["category"], ethix["named_by"]["category"]) == ("propeller", "JSON-LD Product name")  # 'Ethix P2 Pickle Prop ...'


def test_a_protocol_relative_url_is_read_by_its_path_never_its_host():
    assert url_path("//store.tmotor.com/product/u-power-u5.html?x=1#y") == url_path(U5 + "?x=1#y") == "/product/u-power-u5.html"
    assert url_path("//store.tmotor.com") == "" and url_path("a:b?x=1") == "a:b"  # text without '://' or a leading '//' is still a path
    assert url_handle("//store.tmotor.com/") is None and url_handle("//store.tmotor.com") is None and url_handle(no_scheme(U5)) == "u-power-u5.html"
    for url in (U5, T9545B, U8II_PRO, TM + "product/u3-motor-u-power.html", TM + "categorys/product/ns17x5_8-prop-uav-carbon-fiber.html"):
        assert [f(no_scheme(url)) for f in (TMOTOR.category_of, TMOTOR.url_text, TMOTOR.handle_from_url)] == \
            [f(url) for f in (TMOTOR.category_of, TMOTOR.url_text, TMOTOR.handle_from_url)], url
    # Holybro reads the docs path: the host is not its first segment
    holybro = REGISTRY["holybro"]
    docs = {u: holybro.category_of(u) for u in links(fixture_text("docs.holybro.com", "page_pixhawk-6c_nav_excerpt.html"), HOLYBRO_PAGE) if holybro.is_product_url(u)}
    assert docs[HOLYBRO_PAGE + "/overview"] == "flight_controller" and {u: holybro.category_of(no_scheme(u)) for u in docs} == docs
    # Happymodel reads a post's slug: never the query, the fragment or the host
    hm = REGISTRY["happymodel"]
    posts = {u: hm.category_of(u) for u, _meta in hm.index_entries(fixture_text("happymodel.cn", "news-2_excerpt.html"), HM_LISTING)}
    assert any(posts.values()) and {u: hm.category_of(no_scheme(u)) for u in posts} == posts
    assert hm.category_of("//happymodel.cn/?ref=motor#prop") is None and hm.category_of("https://happymodel.cn/?ref=motor#prop") is None


def test_no_adapter_names_a_category_from_its_own_site_root():
    """Every registered adapter gives its own site roots, full or protocol-relative, what it gives no input at all: None, or a
    database's one category (UIUC's propellers, miniquadtestbench's motors), never a category from the host's words; a root leaves
    no URL words (`url_text`) and no handle (`handle_from_url`)."""
    for a in REGISTRY.values():
        for host in a.hosts + a.file_hosts:
            for root in (f"https://{host}/", f"http://www.{host}/", f"https://{host}", f"//{host}/", f"//www.{host}", f"//{host}/?ref=motor#prop"):
                assert a.category_of(root) == a.category_of(), (a.name, root)
                assert a.url_text(root) is None and a.handle_from_url(root) is None, (a.name, root)


def test_no_rule_reads_a_category_from_the_query_the_fragment_or_the_host():
    """Every registered adapter's category rule, its own or the shared one, gives a URL on its hosts, full or protocol-relative, the
    same category whatever rule word (`rule_words`) the query and the fragment or a subdomain of the host hold: the URL's words are
    its path's (EMAX reads a query only on its directory pages, Matek only its 'portfolio' and 'page_id' keys, and none of these
    URLs is one or holds one). The site root and '/products/x' name no part, so a rule that read the raw URL would file the word's
    category."""
    words = rule_words()
    assert {"goggle", "antenna", "charger", "lipo", "motor", "prop", "4-in-1-esc", "-fc"} <= set(words)  # every kind of source above
    for a in REGISTRY.values():
        for host in a.hosts + a.file_hosts:
            for start in ("https://", "//"):
                for path in ("/", "/products/x"):
                    bare = a.category_of(f"{start}{host}{path}")
                    for w in words:
                        for url in (f"{start}{host}{path}?ref={w}#{w}", f"{start}{w}.{host}{path}"):
                            assert a.category_of(url) == bare, (a.name, url, bare)
