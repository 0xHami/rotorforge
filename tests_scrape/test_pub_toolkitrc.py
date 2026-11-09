"""Package pub-toolkitrc: ToolkitRC (toolkitrc.com) is a placeholder adapter. The site is ToolkitRC's own store on WordPress with
WooCommerce, and its Terms of Service (/terms-of-service/, read 2026-11-09) are the Shopify template with the platform sentence
naming WordPress.com: SECTION 12 (i) prohibits using the site or its content 'to spam, phish, pharm, pretext, spider, crawl, or
scrape' and SECTION 2 forbids copying any portion of the Service without written permission. So the register row says
`prohibits_automation`, the adapter has no seeds and names no part, discovery never fetches, and the register refuses the host and
the downloads host (download.toolkitrc.com, which inherits the row) before any request, until ToolkitRC permits in writing or the
owner records an override (docs/TODO.md GAT-014).

Saved inputs: robots.txt whole and byte for byte, and the terms page as twelve verbatim passages, both read on 2026-11-09 by two
plain GETs 40 s apart (tests_scrape/fixtures/toolkitrc.com/), and the Caddx store's saved terms (tests_scrape/fixtures/caddxfpv.com/),
the Shopify-hosted page the template clauses are compared with. No product text of ToolkitRC is kept or copied here, not even as
typed text: the terms page's product menu and comparison widget stay in the raw store (tests_scrape/fixtures/README.md). The
sitemap, pages and titles behind the naming and open-gate tests are synthetic and name no ToolkitRC product. The test marked
`on_the_captures` checks the capture index and that both fixtures are verbatim excerpts of their captures, on the machine that holds
them (catalog_data/raw/www.toolkitrc.com, git-ignored); elsewhere it is skipped, and no other test depends on it. No test opens
the network."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.access import load_register
from rotorforge_engine.schema.components import Category
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.toolkitrc import TOOLKITRC
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings
from rotorforge_scrape.status import status

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime, settings_for

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
FX = "toolkitrc.com"
WWW = "www.toolkitrc.com"  # the host the pages are served from; the register row is toolkitrc.com
SITE = f"https://{WWW}/"
SITEMAP = SITE + "wp-sitemap.xml"  # robots.txt's Sitemap line: WordPress's core sitemap
TERMS_URL = SITE + "terms-of-service/"
ZH_TERMS = SITE + "zh-hans/terms-of-service/"  # the Chinese version the terms page names (hreflang zh); not read
DOWNLOADS = "http://download.toolkitrc.com/category/download"  # the footer's 'Downloads': a subdomain without a row of its own
PAGE = SITE + "a-page/"  # a page of the site's shape; the slug is a placeholder, no ToolkitRC page
PRODUCT = SITE + "product/a-product/"  # WooCommerce's default product path with a placeholder slug; no ToolkitRC product
REGISTER_PATH = REPO_ROOT / "catalog_data" / "access_register.json"
SPIDER_CLAUSE = "to spam, phish, pharm, pretext, spider, crawl, or scrape"
COPY_CLAUSE = "without express written permission by us"
COPY_SENTENCE = ("You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the "
                 "Service or any contact on the website through which the service is provided, " + COPY_CLAUSE)
PLATFORM_SENTENCE = "Our store is hosted on WordPress.com. They provide us with the online e-commerce platform that allows us to sell our products and services to you."
TERMS_EXCERPT = (FX, "terms-of-service_excerpt.html")
ROBOTS = (FX, "robots.txt")
SHOPIFY_TERMS = ("caddxfpv.com", "terms-of-service_excerpt.html")  # a Shopify store's own terms ('Our store is hosted on Shopify Inc.'), saved by pub-caddx
OMITTED = "\n<!-- [passage omitted] -->\n"
HELD = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.name_record names a page from the page first (SCR-040)

# The two captures of 2026-11-09, named by their sha256 as CaptureStore filed them: robots.txt (the fixture byte for byte), the terms page
ROBOTS_SHA = "11498bd67bff1543d45cb2fa38e6043e4fc35728ec668777b86c0c526dcc1aa7"
TERMS_SHA = "5bed5dc547651c6d6d5ca5d7f7cf36a6c74647364f40158425e53e80146432dc"
CAPTURE_NAMES = (f"{ROBOTS_SHA}.txt", f"{TERMS_SHA}.html")


def captures_dir() -> Path | None:
    """The folder that holds the index and both captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / WWW
        if all((folder / n).is_file() for n in CAPTURE_NAMES) and (folder / "index.jsonl").is_file():
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.toolkitrc.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag and comment read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose toolkitrc.com row carries a synthetic owner override: the gate open for one test."""
    data = json.loads(REGISTER_PATH.read_text())
    for r in data["hosts"]:
        if r["host"] == FX:
            r["override"] = {"by": "test", "date": "2026-11-09", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def sitemap_index(children: list[str]) -> str:
    """A synthetic WordPress sitemap index (ToolkitRC's own was not fetched): one <sitemap> per child."""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"<sitemap><loc>{u}</loc></sitemap>\n" for u in children) + "</sitemapindex>\n")


def sitemap(urls: list[str]) -> str:
    """A synthetic sitemap: one <url> per page."""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"<url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n")


def discover_with_the_gate_open(rt) -> dict:
    saved = TOOLKITRC.status, TOOLKITRC.seeds
    try:
        TOOLKITRC.status, TOOLKITRC.seeds = "built", (TOOLKITRC.extra["seed_when_permitted"],)
        return jobs.discover("toolkitrc", rt=rt)
    finally:
        TOOLKITRC.status, TOOLKITRC.seeds = saved


# ---------------------------------------------------------------- the placeholder and the register row

def test_toolkitrc_is_a_registered_placeholder_without_seeds():
    a = TOOLKITRC
    assert REGISTRY["toolkitrc"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.product_url_patterns == () and a.hosts == (FX,) and a.file_hosts == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route, a.licence, a.publisher_class) == (
        "ToolkitRC", "ToolkitRC", "manufacturer", "woocommerce", AccessRoute.HTTP, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    for words in (SPIDER_CLAUSE, COPY_CLAUSE, "read 2026-11-09", "robots allow", "GAT-014", "no part is named"):
        assert words in a.note, words
    assert a.describe()["status"] == "placeholder" and a.describe()["seeds"] == []
    assert a.extra["seed_when_permitted"] == SITEMAP and a.extra["terms_url"] == TERMS_URL and a.extra["contact"].startswith("info@toolkitrc.com ")
    assert a.extra["downloads_host"].startswith("download.toolkitrc.com ")
    for host in (WWW, FX, "download.toolkitrc.com"):  # the downloads host is a subdomain: the same adapter, the same row
        assert {x.name for x in adapters_for_host(host)} == {"toolkitrc"}, host


def test_the_register_row_records_the_terms_and_refuses_the_host_before_any_fetch():
    data = json.loads(REGISTER_PATH.read_text())
    assert [r["host"] for r in data["hosts"]].count(FX) == 1 and not any(r["host"].endswith("." + FX) for r in data["hosts"])
    reg = Register()
    row = reg.rule_for_host(WWW)
    assert row is not None and row is reg.rule_for_host(FX) and row.host == FX and row.publisher == "ToolkitRC" and row.publisher_class == "manufacturer"
    assert (row.terms, row.cost, row.robots, row.access, row.licence, row.read_on, row.override) == (
        Terms.PROHIBITS_AUTOMATION, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, "2026-11-09", None)
    assert reg.robots_override(WWW) is None and reg.rule_for_host("download.toolkitrc.com") is row  # no row of its own: it inherits this one
    for words in ("/terms-of-service/, the footer's 'Terms of Service' under 'Policy Terms'", "read 2026-11-09 03:25 UTC", ROBOTS_SHA, TERMS_SHA,
                  "40 s apart, neither redirected nor blocked", "the home page was not read", "/zh-hans/terms-of-service/, hreflang zh), not read",
                  "download.toolkitrc.com (the footer's 'Downloads') has no row of its own and inherits this one", "GAT-014", "names no part",
                  "No licence is granted", "so the licence is unknown"):
        assert words in row.note, words
    for url in (SITE, "https://toolkitrc.com/", SITEMAP, TERMS_URL, ZH_TERMS, PAGE, PRODUCT, DOWNLOADS, "https://download.toolkitrc.com/a-document.pdf"):
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            reg.check(url)
    assert load_register(REGISTER_PATH)[FX].terms == Terms.PROHIBITS_AUTOMATION  # the engine reads the same row
    assert all(reg.rule_for_host(h) is not None for h in TOOLKITRC.hosts + TOOLKITRC.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_register_note_and_the_adapter_quote_the_saved_terms_page():
    """The verdict rests on the saved page, not on the note: every clause, name, link and law the note quotes is in the excerpt, the
    scraping clause sits in SECTION 12, the copying clause in SECTION 2, the law in SECTION 19, the address for questions in SECTION
    21; the footer links the page read and the downloads host. 'The Shopify template' rests on a saved page too: SECTION 12 whole and
    the SECTION 2 sentence are word for word those of the Caddx store's terms, which say the store is hosted on Shopify, and
    ToolkitRC's platform sentence is the same sentence naming WordPress.com."""
    markup = fixture_text(*TERMS_EXCERPT)
    text = page_text(markup)
    note = Register().rule_for_host(FX).note
    assert text.startswith("Terms of Service – ToolkitRC Terms of Service OVERVIEW This website is operated by ToolkitRC.")
    for quote in ("This website is operated by ToolkitRC", "Our store is hosted on WordPress.com.", "(i) " + SPIDER_CLAUSE, COPY_SENTENCE, "the laws of China",
                  "info@toolkitrc.com", "Terms of Service", "Policy Terms", "Downloads", "Copyright © 2026 | Powered by ToolkitRC"):
        assert quote in note and quote in text, quote
    s2 = text[text.index("SECTION 2 – GENERAL CONDITIONS"):text.index("SECTION 12 – PROHIBITED USES")]
    s12 = text[text.index("SECTION 12 – PROHIBITED USES"):text.index("SECTION 19 – GOVERNING LAW")]
    s19 = text[text.index("SECTION 19 – GOVERNING LAW"):text.index("SECTION 21 – CONTACT INFORMATION")]
    s21 = text[text.index("SECTION 21 – CONTACT INFORMATION"):text.index("Support Product Q&A")]
    assert COPY_SENTENCE + "." in s2 and "you are prohibited from using the site or its content:" in s12 and "(i) " + SPIDER_CLAUSE + ";" in s12
    assert s19.strip().endswith("shall be governed by and construed in accordance with the laws of China.")
    assert s21.strip() == "SECTION 21 – CONTACT INFORMATION Questions about the Terms of Service should be sent to us at info@toolkitrc.com ."
    assert text.endswith("Policy Terms Terms of Service Privacy Policy Return/Warranty Policy Shipping Terms Copyright © 2026 | Powered by ToolkitRC")
    for tag in ("<title>Terms of Service &#8211; ToolkitRC</title>", '<link rel="canonical" href="https://www.toolkitrc.com/terms-of-service/" />',
                '<link rel="alternate" hreflang="zh" href="https://www.toolkitrc.com/zh-hans/terms-of-service/" />',
                '<a href="/terms-of-service/" target="_blank">', f'<a href="{DOWNLOADS}">', '<a href="mailto:info@toolkitrc.com">info@toolkitrc.com</a>'):
        assert tag in markup, tag
    assert TOOLKITRC.extra["terms_url"].endswith("/terms-of-service/") and DOWNLOADS.split("/")[2] in TOOLKITRC.extra["downloads_host"]
    assert SPIDER_CLAUSE in TOOLKITRC.note and COPY_CLAUSE in TOOLKITRC.note
    shopify = page_text(fixture_text(*SHOPIFY_TERMS))
    assert PLATFORM_SENTENCE in text and PLATFORM_SENTENCE.replace("WordPress.com.", "Shopify Inc.") in shopify and "Shopify" not in text
    body12 = s12.removeprefix("SECTION 12 – PROHIBITED USES").strip()
    assert body12.endswith("for violating any of the prohibited uses.") and body12 in shopify and COPY_SENTENCE + "." in shopify  # the section whole
    assert "are the Shopify template, its platform sentence naming WordPress.com where the template names Shopify Inc." in note


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed'. The fixture is the capture byte for byte (its sha256 is the capture's name): one group, `*`,
    which our token falls under, of seven Disallow lines and one Allow, WordPress's own pair (/wp-admin/ barred, admin-ajax.php
    allowed) beside WooCommerce's and WPForms' folders and the add-to-cart query. It allows the two reads behind the row
    (robots.txt, the terms page), the home page, the sitemap it names, the Chinese terms page and any page path, bars the folders and
    the query wherever it sits, sets no crawl delay, and names one sitemap: every claim of the register note about the file."""
    raw = fixture_bytes(*ROBOTS)
    assert hashlib.sha256(raw).hexdigest() == ROBOTS_SHA and len(raw) == 359
    text = raw.decode()
    lines = text.splitlines()
    assert sum(line.startswith("Disallow: ") for line in lines) == 7 and sum(line.startswith("Allow: ") for line in lines) == 1
    assert [line for line in lines if line.startswith("User-agent:")] == ["User-agent: *"] and Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    rc.load_text(WWW, text)
    for u in (SITE + "robots.txt", TERMS_URL, SITE, SITEMAP, ZH_TERMS, PAGE, PRODUCT, SITE + "wp-admin/admin-ajax.php", SITE + "wp-content/uploads/a-document.pdf"):
        assert rc.allowed(u), u
    for u in (SITE + "wp-admin/", SITE + "wp-admin/options.php", SITE + "?add-to-cart=1", PAGE + "?a=1&add-to-cart=1", SITE + "wp-content/uploads/wc-logs/a.log",
              SITE + "wp-content/uploads/woocommerce_transient_files/a", SITE + "wp-content/uploads/woocommerce_uploads/a.zip", SITE + "wp-content/uploads/wpforms/a"):
        assert not rc.allowed(u), u
    assert rc.sitemaps(WWW) == [SITEMAP] and rc.crawl_delay(WWW) is None
    assert rc.verdict(TERMS_URL) == RobotsState.ALLOWED == Register().rule_for_host(FX).robots
    note = Register().rule_for_host(FX).note
    for claim in ("robots.txt (359 bytes) has one group, 'User-agent: *', of seven Disallow lines and one Allow", "/wp-admin/admin-ajax.php is allowed",
                  "/*?add-to-cart=, /*?*add-to-cart=", "the home page, the terms page and the sitemap are allowed", "no Crawl-delay", f"Sitemap: {SITEMAP}"):
        assert claim in note, claim
    for rule in ("/wp-content/uploads/wc-logs/", "/wp-content/uploads/woocommerce_transient_files/", "/wp-content/uploads/woocommerce_uploads/",
                 "/*?add-to-cart=", "/*?*add-to-cart=", "/wp-admin/", "/wp-content/uploads/wpforms/"):
        assert f"Disallow: {rule}" in lines and rule in note, rule


# ---------------------------------------------------------------- nothing is fetched, nothing is named

def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={WWW: fixture_text(*ROBOTS)})
    rep = jobs.discover("toolkitrc", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and TOOLKITRC.note in rep["skipped"]
    # records that reached the frontier some other way, named by hand, are still refused by the register (no override on the row) before any request
    fr = Frontier(rt.settings.frontier_dir, "toolkitrc")
    fr.add(PRODUCT, "product", meta={"category": "charger", "mpn": "A-PRODUCT"})
    fr.add("https://download.toolkitrc.com/a-document.pdf", "pdf", meta={"category": "charger", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("toolkitrc", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (2, 0, 2, 0) and len(out["errors"]) == 2
    assert all("terms prohibit automated access" in e for e in out["errors"])
    for url in (SITEMAP, TERMS_URL, DOWNLOADS):  # a fetch typed by hand stops at the register too
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            rt.fetcher.fetch(url)
    assert sess.calls == [] and not (tmp_path / "raw").exists()


def test_the_placeholder_names_no_part():
    """No ToolkitRC product text may be crawled, scraped or copied, so no rule names a part: any text, URL, SKU or handle gives no
    category and no MPN, and no URL is a product URL. The texts are the schema's own category names, alone and in pairs, and the
    shapes a first-keyword rule files wrongly: a battery charger or a LiPo charger (filed as a battery), an ESC tester (filed as an
    ESC), an antenna that names its receiver, a GPS receiver. The URLs are the ones the saved inputs name and placeholders of the
    site's shapes: a page path, WooCommerce's default product path, the downloads host. The shared defaults the placeholder overrides
    name such texts and take such URLs."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Battery Charger", "LiPo Charger", "Dual Channel Charger", "AC/DC Charger 6S", "Charger and Power Supply", "Battery Checker", "Servo Tester",
             "ESC Tester", "Voltage Regulator", "BEC", "Power Supply", "Receiver Antenna", "GPS Receiver", "Motor and Propeller Combo"]
    for t in texts:
        for page in (SITE + slug(t) + "/", SITE + "product/" + slug(t) + "/", "https://download.toolkitrc.com/" + slug(t) + "/"):
            for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
                assert TOOLKITRC.category_of(*args) is None, args
            assert TOOLKITRC.mpn_of(None, None, page) is None and not TOOLKITRC.is_product_url(page), page
        assert TOOLKITRC.mpn_of(t) is None and TOOLKITRC.mpn_of(t, t, slug(t)) is None, t
    urls = (SITE, "https://toolkitrc.com/", SITEMAP, TERMS_URL, ZH_TERMS, PAGE, PRODUCT, PRODUCT + "?variation_id=1", PRODUCT + "#reviews",
            SITE + "products/a-product", DOWNLOADS, "https://download.toolkitrc.com/a-document.pdf")
    for u in urls:
        assert not TOOLKITRC.is_product_url(u) and adapter_for_url(u) is TOOLKITRC, u  # the host's adapter by the registry's fallback, never as a product
        assert TOOLKITRC.category_of(u) is None and TOOLKITRC.mpn_of(None, None, u) is None and TOOLKITRC.mpn_of(None, None, u.rstrip("/").rsplit("/", 1)[-1]) is None, u
    named = {t: SourceAdapter.category_of(TOOLKITRC, None, None, t) for t in ("Battery Charger", "LiPo Charger", "ESC Tester", "Receiver Antenna", "GPS Receiver")}
    assert named == {"Battery Charger": "battery", "LiPo Charger": "battery", "ESC Tester": "esc", "Receiver Antenna": "receiver", "GPS Receiver": "gps"}  # what the overrides replace
    assert SourceAdapter.mpn_of(TOOLKITRC, "A Product", "SKU-1", "a-product") == "SKU-1"
    assert SourceAdapter.__dataclass_fields__["product_url_patterns"].default == (r"/products/",)  # the shared pattern would take SITE/products/a-product


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override on the toolkitrc.com row of a temporary copy of the register) and the sitemap
    that robots.txt names set as the seed, discovery would read that sitemap index once (the seed and the robots.txt line are one URL)
    and its two children, and file none of their pages, since no URL is a ToolkitRC product URL; pages filed by hand without a name
    would be fetched and held for a human by the spec refresh: no candidate. The sitemaps, the pages and their titles are synthetic
    and name no ToolkitRC product; the child names are WordPress's own (core pages, WooCommerce's product type)."""
    children = [SITE + "wp-sitemap-posts-page-1.xml", SITE + "wp-sitemap-posts-product-1.xml"]
    pages = {PAGE: "Battery Charger", PRODUCT: "Voltage Regulator", SITE + "another-page/": "Dual Channel Charger"}
    sess = FakeSession()
    sess.add(SITEMAP, 200, sitemap_index(children), "application/xml")
    sess.add(children[0], 200, sitemap([PAGE, TERMS_URL, SITE + "another-page/"]), "application/xml")
    sess.add(children[1], 200, sitemap([PRODUCT]), "application/xml")
    for u, t in pages.items():
        sess.add(u, 200, f'<!doctype html><html><head><title>{t}</title><script type="application/ld+json">{{"@type": "Product", "name": "{t}", '
                         f'"sku": "SKU-1", "brand": {{"@type": "Brand", "name": "ToolkitRC"}}}}</script></head><body><h1>{t}</h1>'
                         "<p>A synthetic page made for this test only: it names no product of the publisher and prints no specification of any part.</p></body></html>")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={WWW: fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 0 and sess.urls() == [SITEMAP, *children]
    fr = Frontier(rt.settings.frontier_dir, "toolkitrc")
    assert fr.records == {}
    for u in pages:
        fr.add(u, "product")  # filed by hand, without a name
    fr.save()
    out = jobs.refresh_specs("toolkitrc", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["named_from_page"], out["errors"]) == (3, 3, 0, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted((u, HELD) for u in pages)  # the pages' own titles, JSON-LD and SKU name nothing
    assert sorted(sess.urls()[3:]) == sorted(pages)
    assert TOOLKITRC.status == "placeholder" and TOOLKITRC.seeds == ()


def test_the_status_report_lists_the_host_as_refused_and_the_placeholder_with_its_reason(tmp_path):
    rep = status(settings_for(tmp_path), NOW)
    assert FX in rep["refused_hosts"]
    row = next(r for r in rep["sources"] if r["source"] == "toolkitrc")
    assert row["status"] == "placeholder" and row["kind"] == "manufacturer" and row["hosts"] == [FX] and row["note"] == TOOLKITRC.note
    assert row["frontier"] is None and row["captures"] == {}


@on_the_captures
def test_the_capture_index_records_the_two_reads_and_the_fixtures_are_verbatim_excerpts():
    """Provenance on the machine that read ToolkitRC: index.jsonl holds the two reads and nothing else, robots.txt and the terms page
    40 s later, one at a time, each a 200 filed by CaptureStore (its sha256 is its name); the row's read date is the terms read's
    (UTC). The robots fixture is its capture byte for byte; the terms excerpt is twelve passages of its capture in page order, each
    found once. The capture links products (WooCommerce's /product/ paths among its menu links); the excerpt keeps none."""
    assert CAPTURES is not None
    index = [json.loads(line) for line in (CAPTURES / "index.jsonl").read_text().splitlines() if line.strip()]
    assert [(r["url"], r["host"], r["status"], r["fetched_at"]) for r in index] == [(SITE + "robots.txt", WWW, 200, "2026-11-09T03:25:11+00:00"),
                                                                                (TERMS_URL, WWW, 200, "2026-11-09T03:25:51+00:00")]
    robots, terms = index
    times = [datetime.fromisoformat(r["fetched_at"]) for r in index]
    assert (times[1] - times[0]).total_seconds() == 40.0 and terms["fetched_at"].startswith(Register().rule_for_host(FX).read_on)
    assert (robots["sha256"], robots["size"], robots["content_type"]) == (ROBOTS_SHA, 359, "text/plain; charset=utf-8")
    assert (terms["sha256"], terms["size"], terms["content_type"]) == (TERMS_SHA, 615027, "text/html; charset=UTF-8")
    for name in CAPTURE_NAMES:
        assert hashlib.sha256((CAPTURES / name).read_bytes()).hexdigest() == name.split(".")[0]
    assert (CAPTURES / f"{ROBOTS_SHA}.txt").read_bytes() == fixture_bytes(*ROBOTS)
    page = (CAPTURES / f"{TERMS_SHA}.html").read_bytes()
    pieces = fixture_bytes(*TERMS_EXCERPT).removesuffix(b"\n").split(OMITTED.encode())
    assert len(pieces) == 12 and all(page.count(p) == 1 for p in pieces)
    assert [page.index(p) for p in pieces] == sorted(page.index(p) for p in pieces)  # in page order
    assert b'href="https://www.toolkitrc.com/product/' in page and b"/product/" not in fixture_bytes(*TERMS_EXCERPT)


def test_fixture_files_are_documented():
    readme = (FIXTURES / "README.md").read_text()
    assert sorted(p.name for p in (FIXTURES / FX).iterdir()) == ["robots.txt", "terms-of-service_excerpt.html"]  # no shop page of a publisher whose terms prohibit crawling
    for name in ("robots.txt", "terms-of-service_excerpt.html"):
        assert f"`{FX}/{name}`" in readme, name
