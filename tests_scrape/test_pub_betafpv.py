"""Package pub-betafpv: BETAFPV (betafpv.com) is a placeholder adapter. The store runs on Shopify and its TERMS AND CONDITIONS
(/pages/terms-conditions, read 2026-11-07) are the Shopify template: SECTION 12 (i) prohibits using the site or its content 'to spam,
phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 forbids copying any portion of the Service without written permission.
So the register row says `prohibits_automation`, the adapter has no seeds and names no part, discovery never fetches, and the
register refuses the host (and its help-centre subdomain, which inherits the row) before any request, until BETAFPV permits in
writing or the owner records an override (docs/TODO.md GAT-014).

Saved inputs: the terms page as a verbatim excerpt and robots.txt whole but for one comment block, both read on 2026-11-07
(tests_scrape/fixtures/betafpv.com/). No shop page of BETAFPV is kept or copied here, not even as typed text: the terms forbid it
(tests_scrape/fixtures/README.md). The products behind the open-gate test are synthetic and name no BETAFPV product. The test
marked `on_the_captures` checks that both fixtures are verbatim excerpts of their captures, on the machine that holds them
(catalog_data/raw/betafpv.com, git-ignored); elsewhere it is skipped, and no other test depends on it. No test opens the network."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine.schema.components import Category
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.betafpv import BETAFPV
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
BF = "https://betafpv.com/"
PRODUCTS_JSON = BF + "products.json"
PRODUCTS_PAGE_1 = PRODUCTS_JSON + "?limit=250&page=1"
PRODUCT = BF + "products/a-product"  # a product page of the store's shape; the handle is a placeholder, no BETAFPV product
TERMS_CLAUSE = "to spam, phish, pharm, pretext, spider, crawl, or scrape"
COPY_CLAUSE = "without express written permission by us"
COPY_SENTENCE = ("You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the "
                 "Service or any contact on the website/application through which the service is provided, " + COPY_CLAUSE)
TERMS_EXCERPT = ("betafpv.com", "terms-conditions_excerpt.html")
ROBOTS = ("betafpv.com", "robots.txt")
OMITTED = "\n<!-- [passage omitted] -->\n"
HELD = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.py names a page from the page first (SCR-040)

# The two captures of 2026-11-07 the fixtures are excerpts of, named by their sha256 as CaptureStore filed them
TERMS_SHA = "2015121f9e5de37a150bdc1b85db9f5feaa53f0cbb5532181e2952b3c487f837"
ROBOTS_SHA = "825c8d5ecc9ac57d4d4e03bb2416a9d20f6e663de699124c18a8084b5112d5e3"
CAPTURE_NAMES = (f"{TERMS_SHA}.html", f"{ROBOTS_SHA}.txt")


def captures_dir() -> Path | None:
    """The folder that holds both captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "betafpv.com"
        if all((folder / n).is_file() for n in CAPTURE_NAMES):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-07 live under catalog_data/raw/betafpv.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose betafpv.com row carries a synthetic owner override: the gate open for one test."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] == "betafpv.com":
            r["override"] = {"by": "test", "date": "2026-11-07", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def products_json(picks: dict[str, str]) -> str:
    """A synthetic products.json page: placeholder handles and generic titles, an empty product type, one variant each."""
    return json.dumps({"products": [{"id": i, "handle": h, "title": t, "vendor": "BETAFPV", "product_type": "", "tags": [],
                                     "variants": [{"id": 100 + i, "title": "Default Title", "sku": "", "available": True}]}
                                    for i, (h, t) in enumerate(picks.items())]})


def discover_with_the_gate_open(rt) -> dict:
    saved = BETAFPV.status, BETAFPV.seeds
    try:
        BETAFPV.status, BETAFPV.seeds = "built", (BETAFPV.extra["seed_when_permitted"],)
        return jobs.discover("betafpv", rt=rt)
    finally:
        BETAFPV.status, BETAFPV.seeds = saved


def test_betafpv_is_a_registered_placeholder_without_seeds():
    a = BETAFPV
    assert REGISTRY["betafpv"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == ("betafpv.com",) and a.file_hosts == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route.value, a.licence.value) == ("BETAFPV", "BETAFPV", "manufacturer", "shopify", "structured", "unknown")
    assert TERMS_CLAUSE in a.note and COPY_CLAUSE in a.note and "GAT-014" in a.note and "no part is named" in a.note and a.describe()["status"] == "placeholder"
    assert a.extra["seed_when_permitted"] == PRODUCTS_JSON and a.extra["terms_url"] == BF + "pages/terms-conditions"
    assert adapter_for_url(PRODUCT) is a and {x.name for x in adapters_for_host("www.betafpv.com")} == {"betafpv"}


def test_the_register_row_records_the_terms_and_refuses_the_host_before_any_fetch():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("betafpv.com") == 1
    reg = Register()
    row = reg.rule_for_host("www.betafpv.com")
    assert row is not None and row.host == "betafpv.com" and row.publisher == "BETAFPV" and row.publisher_class == "manufacturer"
    assert (row.terms.value, row.cost.value, row.robots.value, row.access.value, row.licence.value, row.read_on) == (
        "prohibits_automation", "free", "allowed", "structured", "unknown", "2026-11-07")
    assert "/pages/terms-conditions" in row.note and "GAT-014" in row.note and row.override is None
    for url in (PRODUCTS_JSON, "https://www.betafpv.com/products/a-product", BF + "sitemap.xml", "https://support.betafpv.com/hc/en-us"):  # the help centre inherits the row
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            reg.check(url)
    assert all(reg.rule_for_host(h) is not None for h in BETAFPV.hosts + BETAFPV.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_register_note_and_the_adapter_quote_the_saved_terms_page():
    """The verdict rests on the saved page, not on the note: every clause, name, link and law the note quotes is in the excerpt, the
    scraping clause sits in SECTION 12 and the copying clause in SECTION 2; the platform the note names is the robots file's own."""
    markup = fixture_text(*TERMS_EXCERPT)
    text = page_text(markup)
    note = Register().rule_for_host("betafpv.com").note
    assert text.startswith("TERMS AND CONDITIONS – BETAFPV TERMS AND CONDITIONS OVERVIEW This website/application is operated by BETAFPV team.")
    for quote in ("This website/application is operated by BETAFPV team", "(i) " + TERMS_CLAUSE, COPY_SENTENCE, "the laws of UK",
                  "Hong Kong Humming Technology Co., Limited", "support@betafpv.com", "Terms & Conditions", "Help Center"):
        assert quote in note and quote in text, quote
    s2 = text[text.index("SECTION 2 - GENERAL CONDITIONS"):text.index("SECTION 12 - PROHIBITED USES")]
    s12 = text[text.index("SECTION 12 - PROHIBITED USES"):text.index("SECTION 18 - GOVERNING LAW")]
    assert COPY_SENTENCE + "." in s2 and "you are prohibited from using the site or its content:" in s12 and "(i) " + TERMS_CLAUSE + ";" in s12
    assert "shall be governed by and construed in accordance with the laws of UK." in text[text.index("SECTION 18 - GOVERNING LAW"):]
    assert '<a href="/pages/terms-conditions">Terms & Conditions</a>' in markup and BETAFPV.extra["terms_url"].endswith("/pages/terms-conditions")
    assert '<a href="https://support.betafpv.com/hc/en-us"' in markup and BETAFPV.extra["help_centre"].startswith("https://support.betafpv.com/hc/en-us")
    assert "'# Shopify storefront.'" in note and fixture_text(*ROBOTS).startswith("# Shopify storefront.")
    assert TERMS_CLAUSE in BETAFPV.note and COPY_CLAUSE in BETAFPV.note


def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"betafpv.com": fixture_text(*ROBOTS)})
    rep = jobs.discover("betafpv", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and BETAFPV.note in rep["skipped"]
    # a record that reached the frontier some other way, named by hand, is still refused by the register (no override on the row) before any request
    fr = Frontier(rt.settings.frontier_dir, "betafpv")
    fr.add(PRODUCT, "product", meta={"category": "vtx", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("betafpv", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0) and "terms prohibit automated access" in out["errors"][0]
    assert sess.calls == []


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed': the saved file (Shopify's 2026 storefront robots.txt) gives our token the '*' group, which allows /
    (so the three reads of 2026-11-07, the home page that led to the terms link among them), products.json, product, collection and
    policy pages, bars cart, checkout, account, admin and the sort and filter traps, names the sitemap and sets no crawl delay."""
    text = fixture_text(*ROBOTS)
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    rc.load_text("betafpv.com", text)
    for u in (BF, BF + "pages/terms-conditions", BF + "robots.txt",  # the three reads behind the row
              PRODUCTS_PAGE_1, PRODUCT, BF + "collections/a-collection/products/a-product", BF + "collections/a-collection", BF + "sitemap.xml"):
        assert rc.allowed(u), u
    for u in (BF + "cart/", BF + "checkout", BF + "account", BF + "admin", BF + "collections/a-collection?sort_by=price-ascending"):
        assert not rc.allowed(u), u
    assert rc.sitemaps("betafpv.com") == [BF + "sitemap.xml"] and rc.crawl_delay("betafpv.com") is None
    assert rc.verdict(PRODUCT).value == "allowed" == Register().rule_for_host("betafpv.com").robots.value


def test_the_placeholder_names_no_part():
    """No BETAFPV product text may be crawled, scraped or copied, so no rule names a part: any text, URL, SKU or handle gives no category and no MPN. The
    texts are the schema's own category names, alone and in pairs, and the shapes a first-keyword rule files wrongly: an antenna that
    names its receiver or VTX, an all-in-one board that names its VTX, a propeller or ESC that names the motor, a GPS receiver. A
    product URL with a variant query or a fragment, as links may carry, is the same page and no second product. The shared defaults the
    placeholder overrides name such texts."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Receiver Antenna", "Antenna for Receiver", "VTX Antenna (2PCS)", "AIO Camera", "AIO Flight Controller with VTX", "5in1 Brushless Flight Controller",
             "Flight Controller", "Propellers", "Propellers for Motors", "ESC", "4in1 ESC for Motors", "GPS Module", "GPS Receiver", "Motor and Propeller Combo"]
    for t in texts:
        page = BF + "products/" + slug(t)
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert BETAFPV.category_of(*args) is None, args
        assert BETAFPV.mpn_of(t) is None and BETAFPV.mpn_of(t, t, slug(t)) is None and BETAFPV.mpn_of(None, None, page) is None, t
    pages = (PRODUCT, PRODUCT + "/", BF + "collections/a-collection/products/a-product", "https://www.betafpv.com/products/a-product")
    same_pages = (PRODUCT + "?variant=1", PRODUCT + "#reviews", BF + "collections/a-collection/products/a-product?variant=1")  # a product page again, never a second product
    others = (BF, PRODUCTS_JSON, BF + "collections/a-collection", BF + "pages/terms-conditions", BF + "products/{{handle}}", "https://other.example/products/a-product")
    assert all(BETAFPV.is_product_url(u) for u in pages) and not any(BETAFPV.is_product_url(u) for u in same_pages + others)
    for u in pages + same_pages + others:
        assert BETAFPV.category_of(u) is None and BETAFPV.mpn_of(None, None, u) is None, u
    for segment in ("a-product", "a-product?variant=1", "a-product#reviews"):  # what sitemap and link discovery hand over: the URL's last path segment
        assert BETAFPV.mpn_of(None, None, segment) is None
    named = {t: SourceAdapter.category_of(BETAFPV, None, None, t) for t in ("Receiver Antenna", "VTX Antenna (2PCS)", "4in1 ESC for Motors", "GPS Receiver")}
    assert all(named.values()) and SourceAdapter.mpn_of(BETAFPV, "A Product", "SKU-1", "a-product") == "SKU-1"  # what the overrides replace


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override in a temporary copy of the register) and the products.json seed set, discovery
    would file each product with no category and no MPN, and the spec refresh would fetch each page and hold it for a human: no
    candidate. The products and pages are synthetic and name no BETAFPV product."""
    picks = {"a-receiver-antenna": "Receiver Antenna", "an-aio-board": "AIO Flight Controller with VTX", "a-motor": "Motor"}
    sess = FakeSession()
    sess.add(PRODUCTS_PAGE_1, 200, products_json(picks), "application/json")
    for h, t in picks.items():
        sess.add(BF + "products/" + h, 200, f"<!doctype html><html><head><title>{t}</title></head><body><h1>{t}</h1></body></html>")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"betafpv.com": fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 3 and sess.urls() == [PRODUCTS_PAGE_1]
    fr = Frontier(rt.settings.frontier_dir, "betafpv")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {BF + "products/" + h: ("product", None, None) for h in picks}
    out = jobs.refresh_specs("betafpv", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (3, 3, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted((BF + "products/" + h, HELD) for h in picks)
    assert sorted(sess.urls()[1:]) == sorted(BF + "products/" + h for h in picks)
    assert BETAFPV.status == "placeholder" and BETAFPV.seeds == ()


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its row in
    index.jsonl gives the URL and the time of the read), the terms excerpt is twelve passages of the capture in page order, and the
    robots fixture is the capture but for lines 2 to 18, which are all comments."""
    for name in CAPTURE_NAMES:
        assert hashlib.sha256((CAPTURES / name).read_bytes()).hexdigest() == name.split(".")[0]
    index = {r["sha256"]: r for r in reversed(list(map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row
    assert (index[TERMS_SHA]["url"], index[TERMS_SHA]["status"], index[TERMS_SHA]["fetched_at"]) == (BF + "pages/terms-conditions", 200, "2026-11-07T17:41:06+00:00")
    assert (index[ROBOTS_SHA]["url"], index[ROBOTS_SHA]["status"], index[ROBOTS_SHA]["fetched_at"]) == (BF + "robots.txt", 200, "2026-11-07T17:41:49+00:00")
    terms = (CAPTURES / f"{TERMS_SHA}.html").read_bytes()
    pieces = fixture_bytes(*TERMS_EXCERPT).split(OMITTED.encode())
    assert len(pieces) == 12 and all(terms.count(p) == 1 for p in pieces)
    assert [terms.index(p) for p in pieces] == sorted(terms.index(p) for p in pieces)  # in page order
    captured = (CAPTURES / f"{ROBOTS_SHA}.txt").read_text().splitlines()
    kept = fixture_text(*ROBOTS).splitlines()
    assert kept == [*captured[:1], "# [passage omitted]", *captured[18:]] and all(line.startswith("#") for line in captured[1:18])  # only comments left out
