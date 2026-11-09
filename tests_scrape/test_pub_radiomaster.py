"""Package pub-radiomaster: RadioMaster (radiomasterrc.com) is a placeholder adapter. The store runs on Shopify and its Terms of
service (/policies/terms-of-service, read 2026-11-07) are the Shopify template: SECTION 12 (i) prohibits using the site or its
content 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 forbids copying any portion of the Service without
written permission. So the register row says `prohibits_automation`, the adapter has no seeds and names no part, discovery never
fetches, and the register refuses the host, with or without www., before any request, until RadioMaster permits in writing or the
owner records an override (docs/TODO.md GAT-014).

Saved inputs: the terms page as twelve verbatim passages and robots.txt whole but for one comment block, both read on 2026-11-07
(tests_scrape/fixtures/radiomasterrc.com/). No shop page of RadioMaster is kept or copied here, not even as typed text: the terms
forbid it (tests_scrape/fixtures/README.md). Every product, title, handle and SKU below is synthetic and names no RadioMaster product.
The tests marked `on_the_captures` run on the machine that holds the captures (catalog_data/raw/radiomasterrc.com and
catalog_data/raw/www.radiomasterrc.com, git-ignored): both fixtures are verbatim excerpts of their captures, and no product handle or
product link text of the home page appears in this package's files. Elsewhere they are skipped, and no other test depends on them.
No test opens the network."""
from __future__ import annotations

import hashlib
import html as htmllib
import inspect
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine.schema.components import Category
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers import radiomaster as radiomaster_module
from rotorforge_scrape.adapters.manufacturers.radiomaster import RADIOMASTER
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
SITE = "https://radiomasterrc.com/"
WWW = "https://www.radiomasterrc.com/"
PRODUCTS_JSON = SITE + "products.json"
PRODUCTS_PAGE_1 = PRODUCTS_JSON + "?limit=250&page=1"
PRODUCT = SITE + "products/a-product"  # a product page of the store's shape; the handle is a placeholder, no RadioMaster product
TERMS_URL = SITE + "policies/terms-of-service"
TERMS_CLAUSE = "to spam, phish, pharm, pretext, spider, crawl, or scrape"
COPY_CLAUSE = "without express written permission by us"
COPY_SENTENCE = ("You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the "
                 "Service or any contact on the website through which the service is provided, " + COPY_CLAUSE)
TERMS_EXCERPT = ("radiomasterrc.com", "terms-of-service_excerpt.html")
ROBOTS = ("radiomasterrc.com", "robots.txt")
OMITTED = "\n<!-- [passage omitted] -->\n"
HELD_ENDING = "capture saved, a human names the part"  # the end of the reason jobs.py gives a record nothing names

# The three reads of 2026-11-07 behind the register row, named by their sha256 as CaptureStore filed them: robots.txt (at www.), the
# home page (read for the footer's terms link; its capture is not copied anywhere) and the terms page
ROBOTS_SHA = "5d934a5e5547fd4f5b33f050b2d0aefe0af0e535e731fcc70a2a15a708feed43"
HOME_SHA = "8a8fcb6f07efdbcc46e37489c271f7d080449bb81ebefe541aba91b99e653c97"
TERMS_SHA = "418084b231c848644bcc33beecca6d93801bf89a8fc54447050937d7da2b8e7a"
CAPTURE_FILES = (("www.radiomasterrc.com", f"{ROBOTS_SHA}.txt"), ("radiomasterrc.com", f"{HOME_SHA}.html"), ("radiomasterrc.com", f"{TERMS_SHA}.html"))


def raw_dir() -> Path | None:
    """The raw folder that holds the three captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        if all((raw / host / name).is_file() for host, name in CAPTURE_FILES):
            return raw
    return None


RAW = raw_dir()
on_the_captures = pytest.mark.skipif(RAW is None, reason="the captures of 2026-11-07 live under catalog_data/raw (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag and comment read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose radiomasterrc.com row carries a synthetic owner override: the gate open for one test."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] == "radiomasterrc.com":
            r["override"] = {"by": "test", "date": "2026-11-07", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


# synthetic products for the open gate: (title, product type, variant SKU) by placeholder handle. Each is a shape the shared defaults
# name (a keyword in the title or type, a SKU), and two are shapes a first-keyword rule files wrongly (an antenna that names its
# receivers, a battery that names its radio)
PICKS = {"a-receiver": ("Receiver", "Receiver", "SKU-1"), "a-receiver-antenna": ("Antenna for Receivers", "Antenna", "SKU-2"),
         "a-radio-battery": ("Battery for Radio", "Battery", "SKU-3")}


def products_json() -> str:
    """A synthetic products.json page: placeholder handles, generic titles and types, one tag and one variant with a SKU each."""
    return json.dumps({"products": [{"id": i, "handle": h, "title": t, "vendor": "RadioMaster", "product_type": pt, "tags": [pt],
                                     "variants": [{"id": 100 + i, "title": "Default Title", "sku": sku, "available": True}]}
                                    for i, (h, (t, pt, sku)) in enumerate(PICKS.items())]})


def product_page(title: str, product_type: str, sku: str) -> str:
    """A synthetic product page: a JSON-LD Product with the brand, name, category, SKU and MPN, a <title>, an <h1> and a description
    long enough to read as content, not as a JavaScript shell (`browser.detect_block`)."""
    ld = {"@context": "https://schema.org", "@type": "Product", "name": title, "category": product_type, "sku": sku, "mpn": sku,
          "brand": {"@type": "Brand", "name": "RadioMaster"}}
    return (f'<!doctype html><html><head><title>{title}</title><script type="application/ld+json">{json.dumps(ld)}</script></head>'
            f"<body><h1>{title}</h1><p>A synthetic product page written for this test. It names no product of any maker and states no "
            f"specification of any real part.</p></body></html>")


def discover_with_the_gate_open(rt) -> dict:
    saved = RADIOMASTER.status, RADIOMASTER.seeds
    try:
        RADIOMASTER.status, RADIOMASTER.seeds = "built", (RADIOMASTER.extra["seed_when_permitted"],)
        return jobs.discover("radiomaster", rt=rt)
    finally:
        RADIOMASTER.status, RADIOMASTER.seeds = saved


def test_radiomaster_is_a_registered_placeholder_without_seeds():
    a = RADIOMASTER
    assert REGISTRY["radiomaster"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == ("radiomasterrc.com",) and a.file_hosts == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route, a.licence) == ("RadioMaster", "RadioMaster", "manufacturer", "shopify", AccessRoute.STRUCTURED, Licence.UNKNOWN)
    assert TERMS_CLAUSE in a.note and COPY_CLAUSE in a.note and "GAT-014" in a.note and "no part is named" in a.note
    assert a.describe()["status"] == "placeholder" and a.describe()["seeds"] == []
    assert a.extra["seed_when_permitted"] == PRODUCTS_JSON and a.extra["terms_url"] == TERMS_URL and a.extra["terms_contact"] == "marketing@radiomasterrc.com"
    assert adapter_for_url(PRODUCT, kind="manufacturer") is a and {x.name for x in adapters_for_host("www.radiomasterrc.com")} == {"radiomaster"}


def test_the_register_row_records_the_terms_and_refuses_the_host_before_any_fetch(tmp_path):
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("radiomasterrc.com") == 1
    reg = Register()
    row = reg.rule_for_host("www.radiomasterrc.com")  # robots.txt was read at www.; one row covers both hosts
    assert row is not None and row.host == "radiomasterrc.com" and row.publisher == "RadioMaster" and row.publisher_class == "manufacturer"
    assert (row.terms, row.cost, row.robots, row.access, row.licence, row.read_on) == (
        Terms.PROHIBITS_AUTOMATION, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.STRUCTURED, Licence.UNKNOWN, "2026-11-07")
    assert not row.allowed and row.override is None and "/policies/terms-of-service" in row.note and "GAT-014" in row.note
    for url in (PRODUCTS_JSON, PRODUCT, WWW + "products/a-product", SITE + "sitemap.xml", SITE + "collections/a-collection"):
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            reg.check(url)
    assert all(reg.rule_for_host(h) is not None for h in RADIOMASTER.hosts + RADIOMASTER.file_hosts)  # the registry rule: every host of an adapter has its row
    # the owner's recorded permission is the one way in (a synthetic override on a temporary copy of the register; the real row carries none)
    assert Register(override_register(tmp_path)).check(PRODUCTS_JSON).publisher == "RadioMaster"


def test_the_register_note_and_the_adapter_quote_the_saved_terms_page():
    """The verdict rests on the saved page, not on the note: every clause, name, address and law the note quotes is in the excerpt,
    the scraping clause sits in SECTION 12, the copying clause in SECTION 2, the products' end use in SECTION 15, the law in SECTION 19
    and the company in SECTION 21; the canonical link and the footer link are the page's own, and the platform the note names is the
    robots file's own."""
    markup = fixture_text(*TERMS_EXCERPT)
    text = page_text(markup)
    note = Register().rule_for_host("radiomasterrc.com").note
    assert text.startswith("Terms of service – RadioMaster RC Terms of service OVERVIEW This website is operated by RadioMaster RC. Our store is hosted on Shopify Inc.")
    for quote in ("This website is operated by RadioMaster RC", "Our store is hosted on Shopify Inc.", TERMS_CLAUSE, COPY_SENTENCE, "Radiomaster products",
                  "Any military, paramilitary, or defense-related use", "the laws of HK", "HONGKONG MAYLINK TECH CO., LIMITED", "marketing@radiomasterrc.com"):
        assert quote in note and quote in text, quote
    for label in ("§2 ", "§12(i)", "§15", "§19", "§21", "GAT-014"):
        assert label in note, label

    def section(start: str, end: str | None) -> str:
        return text[text.index(start):text.index(end) if end else None]

    s2 = section("SECTION 2 - GENERAL CONDITIONS", "SECTION 12 - PROHIBITED USES")
    s12 = section("SECTION 12 - PROHIBITED USES", "SECTION 15 – PROHIBITED USE")
    s15 = section("SECTION 15 – PROHIBITED USE", "SECTION 19 - GOVERNING LAW")
    s19 = section("SECTION 19 - GOVERNING LAW", "SECTION 21 - CONTACT INFORMATION")
    s21 = section("SECTION 21 - CONTACT INFORMATION", None)
    assert COPY_SENTENCE + "." in s2 and "you are prohibited from using the site or its content:" in s12 and "(i) " + TERMS_CLAUSE + ";" in s12
    assert "The direct or indirect use of Radiomaster products" in s15 and "(4) Military or Defense Purposes – Any military, paramilitary, or defense-related use" in s15
    assert "shall be governed by and construed in accordance with the laws of HK." in s19
    assert "should be sent to us at marketing@radiomasterrc.com." in s21 and "Company Name: HONGKONG MAYLINK TECH CO., LIMITED" in s21
    assert f'<link rel="canonical" href="{TERMS_URL}">' in markup and RADIOMASTER.extra["terms_url"] == TERMS_URL  # the pages name the bare host as canonical
    assert '<a href="/policies/terms-of-service">Terms of Service</a>' in markup and "the footer's 'Terms of Service' link" in note
    assert "'# Shopify storefront.'" in note and fixture_text(*ROBOTS).startswith("# Shopify storefront.")
    assert TERMS_CLAUSE in RADIOMASTER.note and COPY_CLAUSE in RADIOMASTER.note and RADIOMASTER.extra["terms_contact"] in s21


def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"radiomasterrc.com": fixture_text(*ROBOTS)})
    rep = jobs.discover("radiomaster", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and RADIOMASTER.note in rep["skipped"]
    # a record that reached the frontier some other way, named by hand, is still refused by the register (no override on the row) before any request
    fr = Frontier(rt.settings.frontier_dir, "radiomaster")
    fr.add(PRODUCT, "product", meta={"category": "receiver", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("radiomaster", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0) and "terms prohibit automated access" in out["errors"][0]
    assert sess.calls == []  # neither the page nor robots.txt was asked for


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed': the saved file (Shopify's 2026 storefront robots.txt, read at www.) gives our token the '*'
    group, which allows / (so the three reads of 2026-11-07), products.json and the product, collection and policy pages, bars admin,
    cart, checkout, account, orders, services, recommendations and the collection sort and filter traps, names the sitemap and sets no
    crawl delay. Only the comment block addressed to software agents is left out, as one marked line."""
    text = fixture_text(*ROBOTS)
    assert text.splitlines()[1] == "# [passage omitted]" and Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    for host in ("radiomasterrc.com", "www.radiomasterrc.com"):
        rc.load_text(host, text)
    for u in (WWW + "robots.txt", SITE, TERMS_URL,  # the three reads behind the row
              PRODUCTS_PAGE_1, PRODUCT, WWW + "products/a-product", SITE + "collections/a-collection/products/a-product", SITE + "collections/a-collection",
              SITE + "sitemap.xml"):
        assert rc.allowed(u), u
    for u in (SITE + "cart/", SITE + "checkout", SITE + "account", SITE + "orders", SITE + "admin", SITE + "services", SITE + "recommendations/products?product_id=1",
              SITE + "collections/a-collection?sort_by=price-ascending", SITE + "collections/a-collection?filter.a=1&filter.b=2"):
        assert not rc.allowed(u), u
    assert rc.sitemaps("radiomasterrc.com") == [SITE + "sitemap.xml"] and rc.crawl_delay("radiomasterrc.com") is None
    row = Register().rule_for_host("radiomasterrc.com")
    assert row is not None and "Sitemap: " + SITE + "sitemap.xml" in row.note and "no Crawl-delay" in row.note
    assert rc.verdict(PRODUCT) == rc.verdict(PRODUCTS_JSON) == row.robots == RobotsState.ALLOWED


# shapes beyond the schema's category names, all generic or synthetic: a receiver's antenna, a radio's battery, a GPS receiver or
# module, sensors and tachometers, a module, codes in capitals joined by a hyphen, model codes with variant words, an edition
SHAPES = ("ELRS Receiver", "ExpressLRS Receiver", "Receiver Antenna", "2.4GHz Antenna for Receivers", "Handheld Radio", "Radio Transmitter", "Battery for Radio",
          "Radio Battery", "GPS Module", "GPS Receiver", "Current Sensor", "Current Sensor Module", "Tachometer", "Optical Tachometer Sensor",
          "Flight Controller", "Helicopter Flight Controller", "Transmitter Module", "External RF Module", "ABC-X Receiver", "ABC-DEF 900MHz Antenna",
          "ABC-GPS GPS Module", "XY12 Radio", "XY12 MAX Radio (Synthetic Edition)", "XY-1 Receiver", "Receiver and Antenna Combo")


def test_the_placeholder_names_no_part():
    """No RadioMaster product text may be crawled, scraped or copied, so no rule names a part: any title, URL, SKU or handle gives no
    category and no MPN. The texts are the schema's own category names, alone and in pairs, with the synthetic and generic shapes
    above, as a title, a product type, a tag, a handle and a SKU. A product URL with a variant query or a fragment, as links may
    carry, is the same page and no second product. The shared defaults the placeholder overrides name such texts."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b), *SHAPES]
    for t in texts:
        page = SITE + "products/" + slug(t)
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert RADIOMASTER.category_of(*args) is None, args
        assert RADIOMASTER.mpn_of(t) is None and RADIOMASTER.mpn_of(t, t, slug(t)) is None and RADIOMASTER.mpn_of(None, None, page) is None, t
        assert RADIOMASTER.mpn_of(None, slug(t).upper()) is None and RADIOMASTER.mpn_of(None, None, slug(t)) is None, t
    pages = (PRODUCT, PRODUCT + "/", SITE + "collections/a-collection/products/a-product", WWW + "products/a-product")
    same_pages = (PRODUCT + "?variant=1", PRODUCT + "#reviews", SITE + "collections/a-collection/products/a-product?variant=1")  # a product page again, never a second product
    others = (SITE, PRODUCTS_JSON, SITE + "collections/a-collection", TERMS_URL, SITE + "products/{{handle}}", "https://other.example/products/a-product")
    assert all(RADIOMASTER.is_product_url(u) for u in pages) and not any(RADIOMASTER.is_product_url(u) for u in same_pages + others)
    for u in pages + same_pages + others:
        assert RADIOMASTER.category_of(u) is None and RADIOMASTER.mpn_of(None, None, u) is None, u
    for segment in ("a-product", "a-product?variant=1", "a-product#reviews"):  # what sitemap and link discovery hand over: the URL's last path segment
        assert RADIOMASTER.mpn_of(None, None, segment) is None
    named = {t: SourceAdapter.category_of(RADIOMASTER, None, None, t) for t in ("Receiver Antenna", "2.4GHz Antenna for Receivers", "Battery for Radio", "GPS Receiver")}
    assert named == {"Receiver Antenna": "receiver", "2.4GHz Antenna for Receivers": "receiver", "Battery for Radio": "battery", "GPS Receiver": "gps"}
    assert SourceAdapter.mpn_of(RADIOMASTER, "A Product", "SKU-1", "a-product") == "SKU-1"  # what the overrides replace


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override in a temporary copy of the register) and the products.json seed set, discovery
    would file each product with no category and no MPN, though its title, type, tag and SKU are shapes the shared defaults name, and
    the spec refresh would fetch each page, whose JSON-LD names a brand, a category and an MPN, and hold it for a human: no candidate.
    The products and pages are synthetic and name no RadioMaster product."""
    sess = FakeSession()
    sess.add(PRODUCTS_PAGE_1, 200, products_json(), "application/json")
    for h, (t, pt, sku) in PICKS.items():
        sess.add(SITE + "products/" + h, 200, product_page(t, pt, sku))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"radiomasterrc.com": fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 3 and sess.urls() == [PRODUCTS_PAGE_1]
    fr = Frontier(rt.settings.frontier_dir, "radiomaster")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {SITE + "products/" + h: ("product", None, None) for h in PICKS}
    assert {r.meta["sku"] for r in fr.records.values()} == {"SKU-1", "SKU-2", "SKU-3"}  # the SKUs were read and still name nothing
    out = jobs.refresh_specs("radiomaster", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (3, 3, 0, [])
    assert sorted(h["url"] for h in out["held"]) == sorted(SITE + "products/" + h for h in PICKS)
    assert all(h["why"].endswith(HELD_ENDING) and "category" in h["why"] and "MPN" in h["why"] for h in out["held"]), out["held"]
    assert sorted(sess.urls()[1:]) == sorted(SITE + "products/" + h for h in PICKS)
    cands = rt.settings.candidates_dir
    assert not cands.exists() or not any(cands.iterdir())  # no candidates file
    assert RADIOMASTER.status == "placeholder" and RADIOMASTER.seeds == ()


def test_the_fixture_folder_keeps_only_what_the_register_verdict_needs():
    """Two files, each with its README row naming the capture it is cut from (by sha256) and its own size: no shop page, no listing,
    no product text."""
    assert sorted(p.name for p in (FIXTURES / "radiomasterrc.com").iterdir()) == ["robots.txt", "terms-of-service_excerpt.html"]
    rows = [line for line in (FIXTURES / "README.md").read_text().splitlines() if line.startswith("| `radiomasterrc.com/")]
    assert [r.split("`")[1] for r in rows] == ["radiomasterrc.com/robots.txt", "radiomasterrc.com/terms-of-service_excerpt.html"]
    robots_row, terms_row = rows
    assert f"`catalog_data/raw/www.radiomasterrc.com/{ROBOTS_SHA[:8]}….txt`" in robots_row and f"({len(fixture_bytes(*ROBOTS)):,} B)" in robots_row
    assert f"`catalog_data/raw/radiomasterrc.com/{TERMS_SHA[:8]}….html`" in terms_row and f"({len(fixture_bytes(*TERMS_EXCERPT)):,} B)" in terms_row
    assert f"`catalog_data/raw/radiomasterrc.com/{HOME_SHA[:8]}….html`, git-ignored" in terms_row  # the home page stays only as its capture
    assert fixture_text(*TERMS_EXCERPT).count(OMITTED) == 11 and "twelve verbatim passages" in terms_row


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its row in
    index.jsonl gives the URL, the status, the time and the size), the terms excerpt is twelve passages of the capture in page order,
    the robots fixture is the capture but for lines 2 to 18, which are all comments, and the home page, read for the terms link and
    not copied, carries the footer's Terms of Service link and names the bare host as canonical, as the terms page does."""
    assert RAW is not None
    for host, name in CAPTURE_FILES:
        assert hashlib.sha256((RAW / host / name).read_bytes()).hexdigest() == name.split(".")[0]
    index = {r["sha256"]: r for host in ("radiomasterrc.com", "www.radiomasterrc.com") for r in map(json.loads, (RAW / host / "index.jsonl").read_text().splitlines())}
    assert [(index[s]["url"], index[s]["status"], index[s]["fetched_at"], index[s]["size"]) for s in (ROBOTS_SHA, HOME_SHA, TERMS_SHA)] == [
        (WWW + "robots.txt", 200, "2026-11-07T17:41:41+00:00", 3703), (SITE, 200, "2026-11-07T17:41:56+00:00", 977290),
        (TERMS_URL, 200, "2026-11-07T17:42:09+00:00", 879557)]
    note = Register().rule_for_host("radiomasterrc.com").note
    assert "3,703 bytes" in note and "read 2026-11-07 at www.radiomasterrc.com" in note
    terms = (RAW / "radiomasterrc.com" / f"{TERMS_SHA}.html").read_bytes()
    pieces = fixture_bytes(*TERMS_EXCERPT).split(OMITTED.encode())
    assert len(pieces) == 12 and all(terms.count(p) == 1 for p in pieces)
    assert [terms.index(p) for p in pieces] == sorted(terms.index(p) for p in pieces)  # in page order
    captured = (RAW / "www.radiomasterrc.com" / f"{ROBOTS_SHA}.txt").read_text().splitlines()
    kept = fixture_text(*ROBOTS).splitlines()
    assert kept == [*captured[:1], "# [passage omitted]", *captured[18:]] and all(line.startswith("#") for line in captured[1:18])  # only comments left out
    home = (RAW / "radiomasterrc.com" / f"{HOME_SHA}.html").read_bytes()
    assert home.count(b'<a href="/policies/terms-of-service">Terms of Service</a>') == 1
    assert home.count(f'<link rel="canonical" href="{SITE}">'.encode()) == 1 and "The pages name the bare host as canonical" in note  # both pages, as the note says


@on_the_captures
def test_no_product_text_of_the_shop_is_kept_in_this_package():
    """The terms forbid copying any portion of the site, so no product text of RadioMaster's is kept here: none of the product handles
    and none of the texts of the product links on the home page (the one shop page read, for the footer's terms link, and kept only as
    its capture) appears in this package's files, whatever its letter case: the adapter, this module, the two fixtures, their README
    rows and the register row."""
    assert RAW is not None
    home = (RAW / "radiomasterrc.com" / f"{HOME_SHA}.html").read_text(encoding="utf-8")
    handles = set(re.findall(r"/products/([a-z0-9-]+)", home))
    links = {page_text(m) for m in re.findall(r'<a\b[^>]*href="[^"]*/products/[a-z0-9-]+[^"]*"[^>]*>(.*?)</a>', home, flags=re.S)} - {""}
    assert len(handles) > 50 and len(links) > 50  # the page links the shop's products, so the check has something to find

    def copied(text: str) -> list[str]:
        low = text.lower()
        return sorted(h for h in handles if h in low) + sorted(t for t in links if t.lower() in low)

    assert copied(min(links).upper()) and copied("/products/" + min(handles))  # a copy is found, whatever its case
    row = next(r for r in json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())["hosts"] if r["host"] == "radiomasterrc.com")
    readme = [line for line in (FIXTURES / "README.md").read_text().splitlines() if line.startswith("| `radiomasterrc.com/")]
    kept = {"adapter": inspect.getsource(radiomaster_module), "tests": Path(__file__).read_text(), "README rows": "\n".join(readme),
            "register row": json.dumps(row, ensure_ascii=False), **{p.name: p.read_text() for p in (FIXTURES / "radiomasterrc.com").iterdir()}}
    assert len(readme) == 2 and len(kept) == 6
    for name, text in kept.items():
        assert copied(text) == [], name


def test_no_built_adapter_and_no_seed_sits_on_a_host_the_register_refuses():
    """The registry-wide form of the rule this package follows: a host without a row, or whose row refuses it (terms prohibit or unread,
    no override), has a placeholder or gated adapter without seeds, so discovery never reaches it."""
    reg = Register()
    for a in REGISTRY.values():
        for host in a.hosts:
            rule = reg.rule_for_host(host)
            if rule is None or not rule.allowed:
                assert a.status in ("placeholder", "gated") and a.seeds == (), (a.name, host)
    assert reg.rule_for_host("radiomasterrc.com") is not None and RADIOMASTER.status == "placeholder"
