"""Package pub-skyzone: Skyzone (skyzonefpv.com) is a placeholder adapter. The site is Skyzone's own store on Shopify, and it
publishes its Terms of service twice, read on 2026-11-09: the footer's policy page (/policies/terms-of-service) and a store page of
the same name (/pages/terms-of-service), both the Shopify template and one text but for the governing law (SECTION 18) and the
address for questions (SECTION 20). In both, SECTION 12 (i) prohibits using the site or its content 'to spam, phish, pharm, pretext,
spider, crawl, or scrape' and SECTION 2 forbids copying any portion of the Service without written permission. So the register row
says `prohibits_automation`, the adapter has no seeds and names no part, discovery never fetches, and the register refuses the host
(and any subdomain, which inherits the row) before any request, until Skyzone permits in writing or the owner records an override
(docs/TODO.md GAT-014). The goggles the example aircraft would take from Skyzone stay unsourced until then.

Saved inputs: robots.txt whole and byte for byte, and each terms page as fourteen verbatim passages, read on 2026-11-09 by three
plain GETs, one at a time and 14 s and 41 s apart (tests_scrape/fixtures/skyzonefpv.com/), and the Caddx store's saved terms
(tests_scrape/fixtures/caddxfpv.com/), the Shopify page the template clauses are compared with. No product text of Skyzone is kept or
copied here, not even as typed text: the header menu, the recommendation block and the reviews widget of the terms pages stay in the
raw store (tests_scrape/fixtures/README.md). The products, pages and titles behind the naming and open-gate tests are synthetic and
name no Skyzone product. The test marked `on_the_captures` checks the capture index and that the fixtures are verbatim excerpts of
their captures, on the machine that holds them (catalog_data/raw/www.skyzonefpv.com, git-ignored); elsewhere it is skipped, and no
other test depends on it. No test opens the network."""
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
from rotorforge_scrape.adapters.manufacturers.skyzone import SKYZONE
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings
from rotorforge_scrape.status import status

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime, settings_for

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
FX = "skyzonefpv.com"
WWW = "www.skyzonefpv.com"  # the host the pages are served from; the register row is skyzonefpv.com
SITE = f"https://{WWW}/"
PRODUCTS_JSON = SITE + "products.json"
PRODUCTS_PAGE_1 = PRODUCTS_JSON + "?limit=250&page=1"
SITEMAP = SITE + "sitemap.xml"  # robots.txt's Sitemap line
TERMS_POLICY = SITE + "policies/terms-of-service"  # the footer's 'Terms of service'
TERMS_PAGE = SITE + "pages/terms-of-service"  # the store page of the same name, the URL a web search gave
PRODUCT = SITE + "products/a-product"  # a product page of the store's shape; the handle is a placeholder, no Skyzone product
SUBDOMAIN = "a-subdomain.skyzonefpv.com"  # a synthetic subdomain: no row of its own, so it takes the skyzonefpv.com row
LOCALES = ("zh", "zh-cn", "en-cn", "en-ca", "en-au", "en-gb", "en-de", "en-fr")  # the prefixes of the terms pages' hreflang links
REGISTER_PATH = REPO_ROOT / "catalog_data" / "access_register.json"
SPIDER_CLAUSE = "to spam, phish, pharm, pretext, spider, crawl, or scrape"
COPY_CLAUSE = "without express written permission by us"
COPY_SENTENCE = ("You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the "
                 "Service or any contact on the website through which the service is provided, " + COPY_CLAUSE)
PLATFORM_SENTENCE = "Our store is hosted on Shopify Inc. They provide us with the online e-commerce platform that allows us to sell our products and services to you."
COPYRIGHT = '<small class="copyright__content">&copy; 2026, <a href="/" title="">SKYZONEFPV</a>. All rights reserved.</small>'
TERMS_LINK = '<li><small class="copyright__content"><a href="/policies/terms-of-service">Terms of service</a></small></li>'
POLICY_EXCERPT = (FX, "policies_terms-of-service_excerpt.html")
PAGE_EXCERPT = (FX, "pages_terms-of-service_excerpt.html")
ROBOTS = (FX, "robots.txt")
SHOPIFY_TERMS = ("caddxfpv.com", "terms-of-service_excerpt.html")  # a Shopify store's own terms ('Our store is hosted on Shopify Inc.'), saved by pub-caddx
OMITTED = "\n<!-- [passage omitted] -->\n"
HELD = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.name_record names a page from the page first (SCR-040)

# what each terms page says in the two sentences where they differ: SECTION 18's law and SECTION 20's address
DIFFERS = {POLICY_EXCERPT: ("the laws of China", "miaya@skyzonehobbies.com"), PAGE_EXCERPT: ("the Law of UK", "skyzonehobbies@gmail.com")}

# The three captures of 2026-11-09, named by their sha256 as CaptureStore filed them: robots.txt (the fixture byte for byte), the store's
# terms page and the footer's terms page
ROBOTS_SHA = "405a146cab3d5e9a1349a0c43b78d54cfb9ded7ffc1469d8eec9e84737bedb0c"
PAGE_SHA = "49a7c8099d6a6de960483ad9c49b044013335186619e3e8f45675e6caa6ab48e"
POLICY_SHA = "1673c812d9cf381166dfff9b16f35717ddb5710292e62bf763d380a1004c61a9"
CAPTURE_NAMES = (f"{ROBOTS_SHA}.txt", f"{PAGE_SHA}.html", f"{POLICY_SHA}.html")


def captures_dir() -> Path | None:
    """The folder that holds the index and the three captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / WWW
        if all((folder / n).is_file() for n in CAPTURE_NAMES) and (folder / "index.jsonl").is_file():
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.skyzonefpv.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag and comment read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose skyzonefpv.com row carries a synthetic owner override: the gate open for one test."""
    data = json.loads(REGISTER_PATH.read_text())
    for r in data["hosts"]:
        if r["host"] == FX:
            r["override"] = {"by": "test", "date": "2026-11-09", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def products_json(picks: dict[str, str]) -> str:
    """A synthetic products.json page: placeholder handles and generic titles, an empty product type, one variant each."""
    return json.dumps({"products": [{"id": i, "handle": h, "title": t, "vendor": "Skyzone", "product_type": "", "tags": [],
                                     "variants": [{"id": 100 + i, "title": "Default Title", "sku": "", "available": True}]}
                                    for i, (h, t) in enumerate(picks.items())]})


def discover_with_the_gate_open(rt) -> dict:
    saved = SKYZONE.status, SKYZONE.seeds
    try:
        SKYZONE.status, SKYZONE.seeds = "built", (SKYZONE.extra["seed_when_permitted"],)
        return jobs.discover("skyzone", rt=rt)
    finally:
        SKYZONE.status, SKYZONE.seeds = saved


# ---------------------------------------------------------------- the placeholder and the register row

def test_skyzone_is_a_registered_placeholder_without_seeds():
    a = SKYZONE
    assert REGISTRY["skyzone"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == (FX,) and a.file_hosts == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route, a.licence, a.publisher_class) == (
        "Skyzone", "Skyzone", "manufacturer", "shopify", AccessRoute.STRUCTURED, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    for words in (SPIDER_CLAUSE, COPY_CLAUSE, "/policies and /pages, read 2026-11-09", "robots allow", "GAT-014", "no part is named"):
        assert words in a.note, words
    assert a.describe()["status"] == "placeholder" and a.describe()["seeds"] == []
    assert a.extra["seed_when_permitted"] == PRODUCTS_JSON and a.extra["terms_url"] == TERMS_POLICY and a.extra["terms_page"].startswith(TERMS_PAGE + " ")
    assert a.extra["contact"].startswith("miaya@skyzonehobbies.com ") and "skyzonehobbies@gmail.com" in a.extra["contact"]
    assert adapter_for_url(PRODUCT) is a
    for host in (WWW, FX, SUBDOMAIN):  # a subdomain: the same adapter, the same row
        assert {x.name for x in adapters_for_host(host)} == {"skyzone"}, host


def test_the_register_row_records_the_terms_and_refuses_the_host_before_any_fetch():
    data = json.loads(REGISTER_PATH.read_text())
    assert [r["host"] for r in data["hosts"]].count(FX) == 1 and not any(r["host"].endswith("." + FX) for r in data["hosts"])
    reg = Register()
    row = reg.rule_for_host(WWW)
    assert row is not None and row is reg.rule_for_host(FX) and row.host == FX and row.publisher == "Skyzone" and row.publisher_class == "manufacturer"
    assert (row.terms, row.cost, row.robots, row.access, row.licence, row.read_on, row.override) == (
        Terms.PROHIBITS_AUTOMATION, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.STRUCTURED, Licence.UNKNOWN, "2026-11-09", None)
    assert reg.robots_override(WWW) is None and reg.rule_for_host(SUBDOMAIN) is row  # no row of its own: it inherits this one
    for words in ("the footer's policy list links 'Terms of service' to /policies/terms-of-service",
                  "the store page /pages/terms-of-service (its own canonical; its URL came from a web search)", "read 2026-11-09 03:51 to 03:52 UTC",
                  ROBOTS_SHA, PAGE_SHA, POLICY_SHA, "redirects not followed (none came), none blocked", "the home page was not read",
                  "the link in that page's footer", "No licence is granted", "so the licence is unknown", "GAT-014", "the route then is products.json",
                  "A subdomain of skyzonefpv.com has no row of its own and inherits this one", "names no part"):
        assert words in row.note, words
    for url in (SITE, f"https://{FX}/", PRODUCTS_JSON, PRODUCTS_PAGE_1, PRODUCT, SITEMAP, TERMS_POLICY, TERMS_PAGE, SITE + "en-gb/products/a-product",
                f"https://{SUBDOMAIN}/a-page"):
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            reg.check(url)
    assert load_register(REGISTER_PATH)[FX].terms == Terms.PROHIBITS_AUTOMATION  # the engine reads the same row
    assert all(reg.rule_for_host(h) is not None for h in SKYZONE.hosts + SKYZONE.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_register_note_and_the_adapter_quote_the_saved_terms_pages():
    """The verdict rests on the saved pages, not on the note. On each page the scraping clause sits in SECTION 12 and the copying clause
    in SECTION 2; SECTION 18's law and SECTION 20's address are the only sentences where the two pages differ; every clause, name and
    law the note quotes is in an excerpt; each page names itself as its canonical link, and the footer of each links the policy page
    as 'Terms of service' beside the copyright line, the only rights statement. 'The Shopify template' rests on a saved page too:
    SECTION 12 whole, the SECTION 2 sentence and the platform sentence are word for word those of the Caddx store's terms."""
    note = Register().rule_for_host(FX).note
    shopify = page_text(fixture_text(*SHOPIFY_TERMS))
    texts = {}
    for excerpt, (law, contact) in DIFFERS.items():
        markup = fixture_text(*excerpt)
        text = texts[excerpt] = page_text(markup)
        assert text.startswith("Terms of service – SKYZONEFPV SKYZONE Official Terms of service OVERVIEW This website is operated by skyzon.")
        s2 = text[text.index("SECTION 2 - GENERAL CONDITIONS"):text.index("SECTION 12 - PROHIBITED USES")]
        s12 = text[text.index("SECTION 12 - PROHIBITED USES"):text.index("SECTION 18 - GOVERNING LAW")]
        s18 = text[text.index("SECTION 18 - GOVERNING LAW"):text.index("SECTION 20 - CONTACT INFORMATION")]
        s20 = text[text.index("SECTION 20 - CONTACT INFORMATION"):text.index("© 2026")]
        assert COPY_SENTENCE + "." in s2 and "you are prohibited from using the site or its content:" in s12 and "(i) " + SPIDER_CLAUSE + ";" in s12
        assert s18.strip() == ("SECTION 18 - GOVERNING LAW These Terms of Service and any separate agreements whereby we provide you Services shall be "
                               f"governed by and construed in accordance with {law}.")
        assert s20.strip() == f"SECTION 20 - CONTACT INFORMATION Questions about the Terms of Service should be sent to us at {contact}."
        body12 = s12.removeprefix("SECTION 12 - PROHIBITED USES").strip()
        assert body12.endswith("for violating any of the prohibited uses.") and body12 in shopify  # the section whole
        assert COPY_SENTENCE + "." in shopify and PLATFORM_SENTENCE in text and PLATFORM_SENTENCE in shopify
        for quote in ("This website is operated by skyzon", "Our store is hosted on Shopify Inc.", "(i) " + SPIDER_CLAUSE, COPY_SENTENCE, law, contact,
                      "SKYZONE Official", "Terms of service"):
            assert quote in note and quote in text, quote
        for tag in (COPYRIGHT, TERMS_LINK, '<span class="announcement-text">SKYZONE Official</span>', '<meta property="og:site_name" content="SKYZONEFPV">'):
            assert tag in markup, tag
        assert text.endswith("Powered by Shopify Refund policy Privacy policy Terms of service Shipping policy Contact information Legal notice")
        assert "licen" not in text.lower()  # no licence is granted on either page
    for excerpt, url in ((POLICY_EXCERPT, TERMS_POLICY), (PAGE_EXCERPT, TERMS_PAGE)):  # its own canonical; the default, English and eight locale versions
        markup = fixture_text(*excerpt)
        path = url.removeprefix(SITE)
        assert f'<link rel="canonical" href="{url}">' in markup
        assert re.findall(r'<link rel="alternate" hreflang="[^"]+" href="([^"]+)">', markup) == [url, url, *(f"{SITE}{loc}/{path}" for loc in LOCALES)]
    assert "eight locale prefixes (hreflang: " + ", ".join(f"/{loc}/" for loc in LOCALES) + "), not read" in note
    assert "'© 2026, SKYZONEFPV. All rights reserved.'" in note and "og:site_name 'SKYZONEFPV'" in note  # as the copyright line renders
    # one text but for the two sentences
    (law, contact), (law_page, contact_page) = DIFFERS[POLICY_EXCERPT], DIFFERS[PAGE_EXCERPT]
    assert texts[POLICY_EXCERPT] != texts[PAGE_EXCERPT] and texts[POLICY_EXCERPT].replace(law, law_page).replace(contact, contact_page) == texts[PAGE_EXCERPT]
    assert "'the laws of China' on /policies and 'the Law of UK' on /pages" in note
    assert "miaya@skyzonehobbies.com on /policies and to skyzonehobbies@gmail.com on /pages" in note
    assert SPIDER_CLAUSE in SKYZONE.note and COPY_CLAUSE in SKYZONE.note


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed'. The fixture is the capture byte for byte (its sha256 is the capture's name): Shopify's 2026
    storefront file, whose `*` group our token falls under (the second group names adsbot-google alone). It allows the three reads behind
    the row, products.json, product, collection, page and policy pages and the same pages under a locale prefix; it bars admin, cart,
    checkout, orders, account, the services, the shop's id path, the AJAX surfaces and the sort, filter, preview and language-picker traps; it sets no
    crawl delay and names one sitemap; its preamble names Shopify's own terms, not Skyzone's: every claim of the register note about the file."""
    raw = fixture_bytes(*ROBOTS)
    assert hashlib.sha256(raw).hexdigest() == ROBOTS_SHA and len(raw) == 3708
    text = raw.decode()
    lines = text.splitlines()
    assert lines[0].startswith("# Shopify storefront.") and "# Terms of Service: https://www.shopify.com/legal/terms" in lines
    assert "# Agent instructions: https://www.skyzonefpv.com/agents.md" in lines and not any(line.lower().startswith("crawl-delay") for line in lines)
    assert [line for line in lines if line.startswith("User-agent:")] == ["User-agent: *", "User-agent: adsbot-google"]
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    rc.load_text(WWW, text)
    for u in (SITE + "robots.txt", TERMS_PAGE, TERMS_POLICY,  # the three reads behind the row
              SITE, PRODUCTS_PAGE_1, PRODUCT, SITE + "collections/a-collection/products/a-product", SITE + "collections/a-collection", SITE + "pages/a-page",
              SITEMAP, *(f"{SITE}{loc}/products/a-product" for loc in LOCALES)):
        assert rc.allowed(u), u
    for u in (SITE + "admin", SITE + "cart/", SITE + "checkout", SITE + "checkouts/a", SITE + "orders/a", SITE + "account", SITE + "en-gb/account",
              SITE + "services/a", SITE + "59796684956/a", SITE + "cdn/wpm/a.js", SITE + "cart.js", SITE + "recommendations/products",
              SITE + "collections/a-collection?sort_by=price-ascending", SITE + "collections/a+b", SITE + "collections/a?filter.a=1&filter.b=2",
              SITE + "pages/a-page?preview_theme_id=1", SITE + "pages/a-page?ls=a&ls=b"):
        assert not rc.allowed(u), u
    assert rc.sitemaps(WWW) == [SITEMAP] and rc.crawl_delay(WWW) is None
    assert rc.verdict(PRODUCT) == RobotsState.ALLOWED == Register().rule_for_host(FX).robots
    note = Register().rule_for_host(FX).note
    for claim in ("robots.txt opens '# Shopify storefront.'", "robots.txt (Shopify's 2026 storefront file, 3,708 bytes): 'User-agent: *' with 'Allow: /'",
                  "a second group names adsbot-google alone", "no Crawl-delay", f"'Sitemap: {SITEMAP}'", "names Shopify's own terms, not Skyzone's",
                  "the shop's id path /59796684956, /cdn/wpm/*.js"):
        assert claim in note, claim


# ---------------------------------------------------------------- nothing is fetched, nothing is named

def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={WWW: fixture_text(*ROBOTS)})
    rep = jobs.discover("skyzone", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and SKYZONE.note in rep["skipped"]
    # a record that reached the frontier some other way, named by hand, is still refused by the register (no override on the row) before any request
    fr = Frontier(rt.settings.frontier_dir, "skyzone")
    fr.add(PRODUCT, "product", meta={"category": "goggles", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("skyzone", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0) and "terms prohibit automated access" in out["errors"][0]
    for url in (PRODUCTS_PAGE_1, SITEMAP, TERMS_POLICY):  # a fetch typed by hand stops at the register too
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            rt.fetcher.fetch(url)
    assert sess.calls == [] and not (tmp_path / "raw").exists()


def test_the_placeholder_names_no_part():
    """No Skyzone product text may be crawled, scraped or copied, so no rule names a part: any text, URL, SKU or handle gives no category
    and no MPN. The texts are the schema's own category names, alone and in pairs, and the shapes a first-keyword rule files wrongly: a
    goggle's video receiver module or its receiver antennas (filed as an RC receiver), an antenna that names its VTX, a camera mount. A
    product URL with a variant query, a fragment or a locale prefix, as links may carry, is the same page and no second product. The
    shared defaults the placeholder overrides name such texts."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Goggles with Video Recorder", "Video Receiver Module", "Receiver Antenna", "Goggles Antenna (2PCS)", "VTX Antenna", "Camera Mount",
             "Flight Controller", "4in1 ESC", "GPS Module", "Motor and Propeller Combo"]
    for t in texts:
        page = SITE + "products/" + slug(t)
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert SKYZONE.category_of(*args) is None, args
        assert SKYZONE.mpn_of(t) is None and SKYZONE.mpn_of(t, t, slug(t)) is None and SKYZONE.mpn_of(None, None, page) is None, t
    pages = (PRODUCT, PRODUCT + "/", SITE + "collections/a-collection/products/a-product", f"https://{FX}/products/a-product")
    same_pages = (PRODUCT + "?variant=1", PRODUCT + "#reviews", SITE + "collections/a-collection/products/a-product?variant=1",
                  *(f"{SITE}{loc}/products/a-product" for loc in LOCALES))  # a product page again, never a second product
    others = (SITE, PRODUCTS_JSON, PRODUCTS_PAGE_1, SITEMAP, SITE + "collections/a-collection", TERMS_POLICY, TERMS_PAGE, SITE + "products/{{handle}}",
              f"https://{SUBDOMAIN}/products/a-product", "https://other.example/products/a-product")
    assert all(SKYZONE.is_product_url(u) for u in pages) and not any(SKYZONE.is_product_url(u) for u in same_pages + others)
    for u in pages + same_pages + others:
        assert SKYZONE.category_of(u) is None and SKYZONE.mpn_of(None, None, u) is None, u
    for segment in ("a-product", "a-product?variant=1", "a-product#reviews"):  # what sitemap and link discovery hand over: the URL's last path segment
        assert SKYZONE.mpn_of(None, None, segment) is None
    named = {t: SourceAdapter.category_of(SKYZONE, None, None, t) for t in ("Video Receiver Module", "Receiver Antenna", "VTX Antenna", "Camera Mount")}
    assert named == {"Video Receiver Module": "receiver", "Receiver Antenna": "receiver", "VTX Antenna": "vtx", "Camera Mount": "camera"}  # what the overrides replace
    assert SourceAdapter.mpn_of(SKYZONE, "A Product", "SKU-1", "a-product") == "SKU-1"


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override on the skyzonefpv.com row of a temporary copy of the register) and the
    products.json seed set, discovery would read one page and file each product with no category and no MPN, and the spec refresh would
    fetch each page and hold it for a human: no candidate. The products and pages are synthetic and name no Skyzone product."""
    picks = {"a-goggle": "Goggles", "a-receiver-module": "Video Receiver Module", "an-antenna": "Receiver Antenna"}
    sess = FakeSession()
    sess.add(PRODUCTS_PAGE_1, 200, products_json(picks), "application/json")
    for h, t in picks.items():
        sess.add(SITE + "products/" + h, 200, f"<!doctype html><html><head><title>{t}</title></head><body><h1>{t}</h1></body></html>")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={WWW: fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 3 and sess.urls() == [PRODUCTS_PAGE_1]
    fr = Frontier(rt.settings.frontier_dir, "skyzone")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {SITE + "products/" + h: ("product", None, None) for h in picks}
    out = jobs.refresh_specs("skyzone", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["named_from_page"], out["errors"]) == (3, 3, 0, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted((SITE + "products/" + h, HELD) for h in picks)
    assert sorted(sess.urls()[1:]) == sorted(SITE + "products/" + h for h in picks)
    assert SKYZONE.status == "placeholder" and SKYZONE.seeds == ()


def test_the_status_report_lists_the_host_as_refused_and_the_placeholder_with_its_reason(tmp_path):
    rep = status(settings_for(tmp_path), NOW)
    assert FX in rep["refused_hosts"]
    row = next(r for r in rep["sources"] if r["source"] == "skyzone")
    assert row["status"] == "placeholder" and row["kind"] == "manufacturer" and row["hosts"] == [FX] and row["note"] == SKYZONE.note
    assert row["frontier"] is None and row["captures"] == {}


@on_the_captures
def test_the_capture_index_records_the_three_reads_and_the_fixtures_are_verbatim_excerpts():
    """Provenance on the machine that read Skyzone: index.jsonl holds the three reads and nothing else, robots.txt, the store's terms page
    14 s later and the footer's terms page 41 s after that, one at a time, each a 200 through Cloudflare filed by CaptureStore (its sha256 is
    its name); the row's read date is the terms reads' (UTC). The robots fixture is its capture byte for byte; each terms excerpt is
    fourteen passages of its capture in page order, each found once. The captures link products (the store's /products/ paths in the
    header menu); the excerpts keep none."""
    assert CAPTURES is not None
    index = [json.loads(line) for line in (CAPTURES / "index.jsonl").read_text().splitlines() if line.strip()]
    assert [(r["url"], r["host"], r["status"], r["fetched_at"]) for r in index] == [(SITE + "robots.txt", WWW, 200, "2026-11-09T03:51:38+00:00"),
                                                                                (TERMS_PAGE, WWW, 200, "2026-11-09T03:51:52+00:00"),
                                                                                (TERMS_POLICY, WWW, 200, "2026-11-09T03:52:33+00:00")]
    times = [datetime.fromisoformat(r["fetched_at"]) for r in index]
    assert [(b - a).total_seconds() for a, b in zip(times, times[1:], strict=False)] == [14.0, 41.0]
    assert all(r["fetched_at"].startswith(Register().rule_for_host(FX).read_on) for r in index[1:])
    assert [(r["sha256"], r["size"], r["content_type"], r["headers"]["server"]) for r in index] == [
        (ROBOTS_SHA, 3708, "text/plain; charset=utf-8", "cloudflare"), (PAGE_SHA, 575125, "text/html; charset=utf-8", "cloudflare"),
        (POLICY_SHA, 534029, "text/html; charset=utf-8", "cloudflare")]
    for name in CAPTURE_NAMES:
        assert hashlib.sha256((CAPTURES / name).read_bytes()).hexdigest() == name.split(".")[0]
    assert (CAPTURES / f"{ROBOTS_SHA}.txt").read_bytes() == fixture_bytes(*ROBOTS)
    for sha, excerpt in ((PAGE_SHA, PAGE_EXCERPT), (POLICY_SHA, POLICY_EXCERPT)):
        page = (CAPTURES / f"{sha}.html").read_bytes()
        pieces = fixture_bytes(*excerpt).split(OMITTED.encode())
        assert len(pieces) == 14 and all(page.count(p) == 1 for p in pieces), excerpt
        assert [page.index(p) for p in pieces] == sorted(page.index(p) for p in pieces)  # in page order
        assert b'href="/products/' in page and b"/products/" not in fixture_bytes(*excerpt)


def test_fixture_files_are_documented():
    readme = (FIXTURES / "README.md").read_text()
    names = ["pages_terms-of-service_excerpt.html", "policies_terms-of-service_excerpt.html", "robots.txt"]
    assert sorted(p.name for p in (FIXTURES / FX).iterdir()) == names  # no shop page of a publisher whose terms prohibit crawling
    for name in names:
        assert f"`{FX}/{name}`" in readme, name
    for excerpt in (PAGE_EXCERPT, POLICY_EXCERPT):  # the terms excerpts link no product and name none of the store's menus
        assert "/products/" not in fixture_text(*excerpt) and "/collections/" not in fixture_text(*excerpt)
