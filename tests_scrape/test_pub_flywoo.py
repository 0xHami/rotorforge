"""Package pub-flywoo: Flywoo (flywoo.net) is a placeholder adapter. The store runs on Shopline (robots.txt opens '#we use Shopline
as our ecommerce platform') and its Terms of Service (/pages/terms-of-service, read 2026-11-07) are the Shopify template with its
blanks unfilled: SECTION 12 (i) prohibits using the site or its content 'to spam, phish, pharm, pretext, spider, crawl, or scrape'
and SECTION 2 forbids copying any portion of the Service without written permission. So the register row says
`prohibits_automation`, the adapter has no seeds and names no part, discovery never fetches, and the register refuses the host
before any request, until Flywoo permits in writing or the owner records an override (docs/TODO.md GAT-014).

Saved inputs: robots.txt whole and the terms page as nine verbatim passages, both read on 2026-11-07
(tests_scrape/fixtures/flywoo.net/), and the Caddx store's saved terms (tests_scrape/fixtures/caddxfpv.com/), the Shopify-hosted
page the template clauses are compared with. The second read, the home page that gave the terms link, stays in the raw store: no
shop page of Flywoo is kept or copied here, not even as typed text, because the terms forbid it (tests_scrape/fixtures/README.md).
The products behind the open-gate test are synthetic and name no Flywoo product. The test marked `on_the_captures` checks that both
fixtures are verbatim excerpts of their captures and that the three reads were paced, on the machine that holds the captures
(catalog_data/raw/flywoo.net, git-ignored); elsewhere it is skipped, and no other test depends on it. No test opens the network."""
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
from rotorforge_scrape.adapters.manufacturers.flywoo import FLYWOO
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Group, Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
FX = "flywoo.net"
SITE = "https://flywoo.net/"
SITEMAP = SITE + "sitemap.xml"
TERMS_URL = SITE + "pages/terms-of-service"
PRODUCT = SITE + "products/a-product"  # a product page of the store's shape; the handle is a placeholder, no Flywoo product
REGISTER_PATH = REPO_ROOT / "catalog_data" / "access_register.json"
SPIDER_CLAUSE = "to spam, phish, pharm, pretext, spider, crawl, or scrape"
COPY_CLAUSE = "without express written permission by us"
COPY_SENTENCE = ("You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the "
                 "Service or any contact on the website through which the service is provided, " + COPY_CLAUSE)
TERMS_EXCERPT = (FX, "terms-of-service_excerpt.html")
ROBOTS = (FX, "robots.txt")
SHOPIFY_TERMS = ("caddxfpv.com", "terms-of-service_excerpt.html")  # a Shopify store's own terms ('Our store is hosted on Shopify Inc.'), saved by pub-caddx
OMITTED = "\n<!-- [passage omitted] -->\n"
HELD = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.name_record names a page from the page first (SCR-040)

# The three captures of 2026-11-07, named by their sha256 as CaptureStore filed them: robots.txt, the home page that gave the terms
# link, the terms page
ROBOTS_SHA = "916aae733d11606050de22ceab7ca5c6fc6269c58fcd40eeec4fc489c5c2c5c8"
HOME_SHA = "3269dc1ee7e3f1e946edac2230bbf38de99acc3299e1501932ffaca1c8d8b1a5"
TERMS_SHA = "6509ab052961ff84287964c79f1c9dd2c68fc66bbbfac7c461f16734402776f0"
CAPTURE_NAMES = (f"{ROBOTS_SHA}.txt", f"{HOME_SHA}.html", f"{TERMS_SHA}.html")


def captures_dir() -> Path | None:
    """The folder that holds the three captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / FX
        if all((folder / n).is_file() for n in CAPTURE_NAMES) and (folder / "index.jsonl").is_file():
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-07 live under catalog_data/raw/flywoo.net (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag and comment read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose flywoo.net row carries a synthetic owner override: the gate open for one test."""
    data = json.loads(REGISTER_PATH.read_text())
    for r in data["hosts"]:
        if r["host"] == FX:
            r["override"] = {"by": "test", "date": "2026-11-07", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def sitemap(urls: list[str]) -> str:
    """A synthetic sitemap (Flywoo's own was not fetched): one <url> per page."""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"<url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n")


def discover_with_the_gate_open(rt) -> dict:
    saved = FLYWOO.status, FLYWOO.seeds
    try:
        FLYWOO.status, FLYWOO.seeds = "built", (FLYWOO.extra["seed_when_permitted"],)
        return jobs.discover("flywoo", rt=rt)
    finally:
        FLYWOO.status, FLYWOO.seeds = saved


def test_flywoo_is_a_registered_placeholder_without_seeds():
    a = FLYWOO
    assert REGISTRY["flywoo"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == (FX,) and a.file_hosts == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route, a.licence, a.publisher_class) == (
        "Flywoo", "Flywoo", "manufacturer", "custom", AccessRoute.HTTP, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    assert SPIDER_CLAUSE in a.note and COPY_CLAUSE in a.note and "GAT-014" in a.note and "no part is named" in a.note and a.describe()["status"] == "placeholder"
    assert a.extra["platform_detail"] == "shopline" and a.extra["seed_when_permitted"] == SITEMAP and a.extra["terms_url"] == TERMS_URL
    assert a.extra["contact"].startswith("support@flywoo.net ")
    assert adapter_for_url(PRODUCT) is a and {x.name for x in adapters_for_host("www.flywoo.net")} == {"flywoo"}


def test_the_register_row_records_the_terms_and_refuses_the_host_before_any_fetch():
    data = json.loads(REGISTER_PATH.read_text())
    assert [r["host"] for r in data["hosts"]].count(FX) == 1
    reg = Register()
    row = reg.rule_for_host("www.flywoo.net")
    assert row is not None and row is reg.rule_for_host(FX) and row.host == FX and row.publisher == "Flywoo" and row.publisher_class == "manufacturer"
    assert (row.terms, row.cost, row.robots, row.access, row.licence, row.read_on, row.override) == (
        Terms.PROHIBITS_AUTOMATION, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, "2026-11-07", None)
    assert "/pages/terms-of-service" in row.note and "GAT-014" in row.note and "names no part" in row.note
    for url in (SITEMAP, PRODUCT, "https://www.flywoo.net/products/a-product", SITE + "collections/a-collection", TERMS_URL, SITE):
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            reg.check(url)
    assert load_register(REGISTER_PATH)[FX].terms == Terms.PROHIBITS_AUTOMATION  # the engine reads the same row
    assert all(reg.rule_for_host(h) is not None for h in FLYWOO.hosts + FLYWOO.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_register_note_and_the_adapter_quote_the_saved_terms_page():
    """The verdict rests on the saved page, not on the note: every clause, name, link and law the note quotes is in the excerpt, the
    scraping clause sits in SECTION 12, the copying clause in SECTION 2, the law and the company in SECTION 18, the address for
    questions in SECTION 20; the platform the note names is the robots file's own. 'The Shopify template' rests on a saved page too:
    SECTION 12 whole and the SECTION 2 sentence are word for word those of the Caddx store's terms, which say the store is hosted
    on Shopify."""
    markup = fixture_text(*TERMS_EXCERPT)
    text = page_text(markup)
    note = Register().rule_for_host(FX).note
    assert text.startswith("terms-of-service-FLYWOO OVERVIEW This website is operated by [Please indicate your store name].")
    for quote in ("This website is operated by [Please indicate your store name]", "(i) " + SPIDER_CLAUSE, COPY_SENTENCE, "the laws of France",
                  "UMALL TECHNOLOGY S.A.R.L", "support@flywoo.net", "Terms of Service", "© 2026 FLYWOO"):
        assert quote in note and quote in text, quote
    s2 = text[text.index("SECTION 2 - GENERAL CONDITIONS"):text.index("SECTION 12 - PROHIBITED USES")]
    s12 = text[text.index("SECTION 12 - PROHIBITED USES"):text.index("SECTION 18 - GOVERNING LAW")]
    s18 = text[text.index("SECTION 18 - GOVERNING LAW"):text.index("SECTION 20 - CONTACT INFORMATION")]
    s20 = text[text.index("SECTION 20 - CONTACT INFORMATION"):]
    assert COPY_SENTENCE + "." in s2 and "you are prohibited from using the site or its content:" in s12 and "(i) " + SPIDER_CLAUSE + ";" in s12
    assert "shall be governed by and construed in accordance with the laws of France. UMALL TECHNOLOGY S.A.R.L 15 RUE DES HALLES, PARIS, FRANCE." in s18
    assert "Questions about the Terms of Service should be sent to us at [please indicate your contact support@flywoo.net" in s20
    assert text.endswith("Terms of Service © 2026 FLYWOO")  # the footer's link and copyright line close the excerpt
    assert "<title>terms-of-service-FLYWOO</title>" in markup and '<p class="footer__copyright">' in markup
    assert 'footer__block-item" href="/pages/terms-of-service" target="_self" rel="noreferrer">Terms of Service</a>' in markup
    assert "/pages/terms-of-service, the footer's 'Terms of Service'" in note and FLYWOO.extra["terms_url"].endswith("/pages/terms-of-service")
    assert "'#we use Shopline as our ecommerce platform'" in note and fixture_text(*ROBOTS).startswith("#we use Shopline as our ecommerce platform\n")
    assert SPIDER_CLAUSE in FLYWOO.note and COPY_CLAUSE in FLYWOO.note
    shopify = page_text(fixture_text(*SHOPIFY_TERMS))
    assert "Our store is hosted on Shopify Inc." in shopify and "Shopify" not in text and "Shopline" not in text  # Flywoo's terms name no platform
    assert s12.strip().endswith("for violating any of the prohibited uses.") and s12.strip() in shopify and COPY_SENTENCE + "." in shopify  # the section whole
    assert "are the Shopify template with its blanks unfilled" in note


def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={FX: fixture_text(*ROBOTS)})
    rep = jobs.discover("flywoo", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and FLYWOO.note in rep["skipped"]
    # a record that reached the frontier some other way, named by hand, is still refused by the register (no override on the row) before any request
    fr = Frontier(rt.settings.frontier_dir, "flywoo")
    fr.add(PRODUCT, "product", meta={"category": "stack", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("flywoo", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0) and "terms prohibit automated access" in out["errors"][0]
    assert sess.calls == []


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed'. The saved file holds two groups for '*', which RFC 9309 combines into one group; each group read
    alone, and the two combined, allow the three reads of 2026-11-07 (robots.txt, the home page that led to the terms link, the terms
    page), the sitemap and the product and collection pages, so the verdict holds however the file is read. The first bars the admin,
    cart, checkout, search, user and preview paths; the second the account pages, two collections and ten /pages/ paths; combined,
    they bar both lists. Crawl delays are set only for other crawlers, Nutch is barred from /, and the one sitemap is named four
    times: every claim of the register note about the file."""
    text = fixture_text(*ROBOTS)
    robots = Robots.parse(text)
    stars = [g for g in robots.groups if "*" in g.agents]
    assert [(g.agents, len(g.rules), g.crawl_delay) for g in stars] == [(["*"], 18, None), (["*"], 15, None)]
    first, second = (Robots([g], []) for g in stars)
    combined = Robots([Group(["*"], [r for g in stars for r in g.rules])], [])  # RFC 9309 §2.2.1: groups that match one agent are one group
    for reading in (first, second, combined):
        for u in (SITE + "robots.txt", SITE, TERMS_URL, SITEMAP, PRODUCT, SITE + "collections/a-collection"):
            assert reading.allowed(u), u
    for u in (SITE + "admin", SITE + "cart", SITE + "checkout/a", SITE + "search?q=a", SITE + "products/search", SITE + "user/a", SITE + "preview",
              SITE + "apple-app-site-association"):
        assert not first.allowed(u) and not combined.allowed(u), u
    for u in (SITE + "user/signIn", SITE + "collections/new-products", SITE + "collections/on-sales-clearance", SITE + "pages/contact-us", SITE + "pages/where-to-buy"):
        assert not second.allowed(u) and not combined.allowed(u), u
    prefixes = [r.pattern.split("/")[1] for r in second.groups[0].rules]
    assert (prefixes.count("user"), prefixes.count("collections"), prefixes.count("pages")) == (3, 2, 10)
    delays = {a: g.crawl_delay for g in robots.groups if g.crawl_delay is not None for a in g.agents}
    assert delays == {"ahrefsbot": 10.0, "ahrefssiteaudit": 10.0, "mj12bot": 10.0, "pinterest": 1.0}
    assert not robots.allowed(PRODUCT, "Nutch") and robots.allowed(PRODUCT, "Googlebot")
    assert text.count("Sitemap: https://flywoo.net/sitemap.xml") == 4 and set(robots.sitemaps) == {SITEMAP} and len(fixture_bytes(*ROBOTS)) == 2826
    rc = RobotsCache(None)
    rc.load_text(FX, text)
    assert rc.verdict(PRODUCT) == RobotsState.ALLOWED == Register().rule_for_host(FX).robots and rc.crawl_delay(FX) is None
    note = Register().rule_for_host(FX).note
    for claim in ("robots.txt (2,826 bytes) holds two '*' groups", "the first (18 rules)", "the second (15 rules)", "ten /pages/ paths",
                  "AhrefsBot, AhrefsSiteAudit and MJ12bot (10) and Pinterest (1)", "Nutch is barred from /", "Sitemap: https://flywoo.net/sitemap.xml (four times)"):
        assert claim in note, claim


def test_the_placeholder_names_no_part():
    """No Flywoo product text may be crawled, scraped or copied, so no rule names a part: any text, URL, SKU or handle gives no
    category and no MPN. The texts are the schema's own category names, alone and in pairs, and the shapes a first-keyword rule files
    wrongly: an antenna that names its receiver or VTX, an all-in-one board that names its VTX, a propeller or ESC that names the
    motor, a GPS receiver. A product URL with a query or a fragment, as links may carry, is the same page and no second product, and
    /products/search (barred by robots.txt) is the search page. The shared defaults the placeholder overrides name such texts."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Receiver Antenna", "Antenna for Receiver", "VTX Antenna (2PCS)", "AIO Camera", "AIO Flight Controller with VTX", "5in1 Brushless Flight Controller",
             "Flight Controller", "Propellers", "Propellers for Motors", "ESC", "4in1 ESC for Motors", "GPS Module", "GPS Receiver", "Motor and Propeller Combo"]
    for t in texts:
        page = SITE + "products/" + slug(t)
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert FLYWOO.category_of(*args) is None, args
        assert FLYWOO.mpn_of(t) is None and FLYWOO.mpn_of(t, t, slug(t)) is None and FLYWOO.mpn_of(None, None, page) is None, t
    pages = (PRODUCT, PRODUCT + "/", "https://www.flywoo.net/products/a-product", SITE + "products/a-part-v1.2", SITE + "products/a_part")
    same_pages = (PRODUCT + "?sku=1", PRODUCT + "#reviews")  # a product page again, never a second product
    others = (SITE, SITEMAP, SITE + "products/", SITE + "products/search", SITE + "products/search?q=a", SITE + "collections/a-collection", TERMS_URL,
              "https://other.example/products/a-product", "https://notflywoo.net/products/a-product")
    assert all(FLYWOO.is_product_url(u) for u in pages) and not any(FLYWOO.is_product_url(u) for u in same_pages + others)
    for u in pages + same_pages + others:
        assert FLYWOO.category_of(u) is None and FLYWOO.mpn_of(None, None, u) is None, u
    for segment in ("a-product", "a-product?sku=1", "a-product#reviews"):  # what sitemap and link discovery hand over: the URL's last path segment
        assert FLYWOO.mpn_of(None, None, segment) is None
    named = {t: SourceAdapter.category_of(FLYWOO, None, None, t) for t in ("Receiver Antenna", "VTX Antenna (2PCS)", "4in1 ESC for Motors", "GPS Receiver")}
    assert all(named.values()) and SourceAdapter.mpn_of(FLYWOO, "A Product", "SKU-1", "a-product") == "SKU-1"  # what the overrides replace


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override in a temporary copy of the register) and the sitemap seed set, discovery would
    read the sitemap once (the seed and the robots.txt line are one URL) and file each product page with no category and no MPN, but
    not the collection or the terms page it also lists; the spec refresh would fetch each page and hold it for a human: no candidate.
    The sitemap and the pages are synthetic and name no Flywoo product."""
    picks = {"a-receiver-antenna": "Receiver Antenna", "an-aio-board": "AIO Flight Controller with VTX", "a-motor": "Motor"}
    sess = FakeSession()
    sess.add(SITEMAP, 200, sitemap([SITE + "products/" + h for h in picks] + [SITE + "collections/a-collection", TERMS_URL]), "application/xml")
    for h, t in picks.items():
        sess.add(SITE + "products/" + h, 200, f"<!doctype html><html><head><title>{t}</title></head><body><h1>{t}</h1></body></html>")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={FX: fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 3 and sess.urls() == [SITEMAP]
    fr = Frontier(rt.settings.frontier_dir, "flywoo")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {SITE + "products/" + h: ("product", None, None) for h in picks}
    out = jobs.refresh_specs("flywoo", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (3, 3, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted((SITE + "products/" + h, HELD) for h in picks)
    assert sorted(sess.urls()[1:]) == sorted(SITE + "products/" + h for h in picks)
    assert FLYWOO.status == "placeholder" and FLYWOO.seeds == ()


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its row in
    index.jsonl gives the URL, the status and the time of the read); the three reads came one at a time, 13 s and 17 s apart, and the
    home page links the terms page; the robots fixture is its capture whole, and the terms excerpt is nine passages of its capture in
    page order, each found once."""
    assert CAPTURES is not None
    for name in CAPTURE_NAMES:
        assert hashlib.sha256((CAPTURES / name).read_bytes()).hexdigest() == name.split(".")[0]
    index = {r["sha256"]: r for r in reversed(list(map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row
    reads = [(index[s]["url"], index[s]["status"], index[s]["fetched_at"]) for s in (ROBOTS_SHA, HOME_SHA, TERMS_SHA)]
    assert reads == [(SITE + "robots.txt", 200, "2026-11-07T18:48:57+00:00"), (SITE, 200, "2026-11-07T18:49:10+00:00"), (TERMS_URL, 200, "2026-11-07T18:49:27+00:00")]
    times = [datetime.fromisoformat(t) for _, _, t in reads]
    assert [(b - a).total_seconds() for a, b in zip(times, times[1:], strict=False)] == [13.0, 17.0]
    assert b'href="/pages/terms-of-service"' in (CAPTURES / f"{HOME_SHA}.html").read_bytes()
    assert fixture_bytes(*ROBOTS) == (CAPTURES / f"{ROBOTS_SHA}.txt").read_bytes()
    terms = (CAPTURES / f"{TERMS_SHA}.html").read_bytes()
    pieces = fixture_bytes(*TERMS_EXCERPT).removesuffix(b"\n").split(OMITTED.encode())
    assert len(pieces) == 9 and all(terms.count(p) == 1 for p in pieces)
    assert [terms.index(p) for p in pieces] == sorted(terms.index(p) for p in pieces)  # in page order


def test_fixture_files_are_documented():
    readme = (FIXTURES / "README.md").read_text()
    assert sorted(p.name for p in (FIXTURES / FX).iterdir()) == ["robots.txt", "terms-of-service_excerpt.html"]  # no shop page of a store whose terms prohibit crawling
    for name in ("robots.txt", "terms-of-service_excerpt.html"):
        assert f"`{FX}/{name}`" in readme, name
