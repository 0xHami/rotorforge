"""CaddxFPV (caddxfpv.com): the register row, the robots verdict, the saved terms and the placeholder adapter. Three files were read on
2026-11-07 (robots.txt, the home page to find the terms link, the Terms of Service). The terms are the Shopify template: SECTION 12 (i)
prohibits using the site or its content 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 forbids copying any
portion of the Service without written permission, so the row says `prohibits_automation`, the register refuses the host and the
adapter is a placeholder with no seeds that names no part (docs/SOURCES.md GAT-014; its holds are proven in
tests_scrape/test_prohibit_cleanup.py). Kept as fixtures: robots.txt whole and seven verbatim passages of the terms. The home page is not
kept and no product text of the store is copied here, not even as typed text: the terms forbid it (tests_scrape/fixtures/README.md). The
product URLs below carry placeholder handles that name no CaddxFPV product. No test opens the network (the conftest blocks sockets) and
nothing here fetches."""
from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest

from rotorforge_engine.catalog.access import load_register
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
PRODUCT = f"{SITE}/products/a-product"  # a product page of the store's shape; the handle is a placeholder, no CaddxFPV product
COLLECTION = f"{SITE}/collections/a-collection"
SPIDER_CLAUSE = "(i) to spam, phish, pharm, pretext, spider, crawl, or scrape"
COPY_CLAUSE = "You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service"
TERMS_EXCERPT = ("caddxfpv.com", "terms-of-service_excerpt.html")


# ---------------------------------------------------------------- the register row and the saved terms

def test_register_row_records_the_prohibiting_terms_and_the_host_is_refused():
    reg = Register()
    rule = reg.rule_for_host("www.caddxfpv.com")
    assert rule is not None and rule is reg.rule_for_host("caddxfpv.com") and rule.host == "caddxfpv.com"
    assert rule.terms == Terms.PROHIBITS_AUTOMATION and rule.robots == RobotsState.ALLOWED and rule.access == AccessRoute.STRUCTURED
    assert rule.cost == CostClass.FREE and rule.licence == Licence.UNKNOWN and rule.read_on == "2026-11-07" and rule.override is None
    assert rule.publisher_class == "manufacturer" and "Caddx" in rule.publisher and "Walksnail" in rule.publisher
    assert SPIDER_CLAUSE in rule.note and COPY_CLAUSE in rule.note and "GAT-014" in rule.note
    assert re.findall(r"/products/[^\s,;)]*", rule.note) == ["/products/<handle>"]  # the URL shape only: no product handle of the store
    for url in (f"{SITE}/products.json", PRODUCT, "https://caddxfpv.com/sitemap.xml"):
        with pytest.raises(AccessDenied, match="prohibit"):
            reg.check(url)
    assert load_register(REPO_ROOT / "catalog_data" / "access_register.json")["caddxfpv.com"].terms == Terms.PROHIBITS_AUTOMATION  # the engine reads the same row


def test_the_saved_terms_carry_the_clauses_the_row_quotes():
    html = fixture_text(*TERMS_EXCERPT)
    note = Register().rule_for_host("caddxfpv.com").note
    assert "<title>Terms of Service</title>" in html and "SECTION 12 - PROHIBITED USES" in html and "SECTION 2 - GENERAL CONDITIONS" in html
    assert SPIDER_CLAUSE in html and COPY_CLAUSE + ", use of the Service, or access to the Service" in html and "without express written permission by us" in html
    assert "Our store is hosted on Shopify Inc." in html and "service@caddxfpv.com" in html  # the template's platform line; the contact SECTION 20 names
    for quote in ("Our store is hosted on Shopify Inc.", SPIDER_CLAUSE, COPY_CLAUSE + ", use of the Service, or access to the Service", "without express written permission by us"):
        assert quote in note and quote in html, quote
    assert "/".join(TERMS_EXCERPT) in note and CADDX.extra["terms_url"].endswith("/pages/terms-of-service")


def test_robots_fixture_matches_the_register_claims():
    """The row says robots 'allowed': the saved file's `*` group (our token has no group of its own) allows the product pages, the
    collections and /products.json, and bars the admin, cart, checkout and account paths and the sort-order collection pages."""
    text = fixture_text("caddxfpv.com", "robots.txt")
    rc = RobotsCache(None)
    rc.load_text("www.caddxfpv.com", text)
    for url in (PRODUCT, f"{SITE}/products.json", COLLECTION, f"{COLLECTION}/products/a-product", f"{SITE}/pages/terms-of-service", f"{SITE}/sitemap.xml"):
        assert rc.allowed(url), url
    for url in (f"{SITE}/cart/", f"{SITE}/checkout", f"{SITE}/account", f"{SITE}/admin", f"{COLLECTION}?sort_by=price-ascending"):
        assert not rc.allowed(url), url
    assert rc.verdict(PRODUCT) == RobotsState.ALLOWED and rc.crawl_delay("www.caddxfpv.com") is None
    assert rc.sitemaps("www.caddxfpv.com") == ["https://www.caddxfpv.com/sitemap.xml"]
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]


# ---------------------------------------------------------------- the placeholder adapter

def test_placeholder_is_registered_without_seeds_and_names_the_clause():
    assert REGISTRY["caddx"] is CADDX and CADDX not in adapters(status="built") and {a.name for a in adapters_for_host("www.caddxfpv.com")} == {"caddx"}
    assert CADDX.status == "placeholder" and CADDX.seeds == () and CADDX.kind == "manufacturer" and CADDX.platform == "shopify" and CADDX.route == AccessRoute.STRUCTURED
    assert CADDX.hosts == ("caddxfpv.com",) and CADDX.licence == Licence.UNKNOWN and CADDX.brand == "Caddx" and CADDX.publisher_class.value == "manufacturer"
    assert "spider, crawl, or scrape" in CADDX.note and "written permission" in CADDX.note and "GAT-014" in CADDX.note and "no part is named" in CADDX.note
    assert CADDX.extra["seed_when_permitted"] == f"{SITE}/products.json"  # discovery once permitted, like KDE Direct and CNHL
    assert CADDX.describe()["status"] == "placeholder" and adapter_for_url(PRODUCT) is CADDX
    for host in CADDX.hosts + CADDX.file_hosts:  # every host the adapter claims has its register row (the registry consistency rule)
        assert Register().rule_for_host(host) is not None


def test_discovery_skips_the_placeholder_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("caddx", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and CADDX.note in rep["skipped"]
    assert sess.calls == []


def test_product_urls():
    """Shopify's product page, alone or under a collection, on either host; a handle may hold an underscore. The same page with a
    variant query or a fragment is no second product."""
    for url in (PRODUCT, PRODUCT + "/", f"{COLLECTION}/products/a-product", "https://caddxfpv.com/products/a-product", f"{SITE}/products/a_product"):
        assert CADDX.is_product_url(url), url
    for url in (f"{SITE}/products.json", COLLECTION, f"{SITE}/pages/terms-of-service", f"{SITE}/", "https://other.example/products/a-product",
                PRODUCT + "?variant=1", PRODUCT + "#reviews"):
        assert not CADDX.is_product_url(url), url
