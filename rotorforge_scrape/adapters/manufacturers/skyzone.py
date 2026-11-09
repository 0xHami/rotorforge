"""Skyzone (pub-skyzone): placeholder. www.skyzonefpv.com is Skyzone's own store (the header's announcement 'SKYZONE Official', the
footer's '© 2026, SKYZONEFPV. All rights reserved.') on Shopify: its robots.txt opens '# Shopify storefront.' and its terms say 'Our store
is hosted on Shopify Inc.'. The store publishes its Terms of service twice, both the Shopify template ('This website is operated by
skyzon'), read 2026-11-09: the footer's policy list links 'Terms of service' to /policies/terms-of-service, and the store page
/pages/terms-of-service carries the same text but for two sentences, the governing law (SECTION 18: 'the laws of China' on /policies,
'the Law of UK' on /pages) and the address for questions (SECTION 20: miaya@skyzonehobbies.com on /policies, skyzonehobbies@gmail.com
on /pages). In both, SECTION 12 prohibits using the site or its content '(i) to spam, phish, pharm, pretext, spider, crawl, or scrape'
and SECTION 2 forbids reproducing or copying any portion of the Service 'without express written permission by us' (verbatim in
tests_scrape/fixtures/skyzonefpv.com/). That is `prohibits_automation` in the register, the gate of the Caddx, BETAFPV, RadioMaster,
Flywoo and ToolkitRC stores. robots.txt allows / for every agent, products.json and the product pages included. No seeds and no fetch
until Skyzone permits in writing or the owner records an override (GAT-014); then the seed is products.json
(`extra['seed_when_permitted']`), as for BETAFPV. A subdomain of skyzonefpv.com has no row of its own, so it inherits this host's row
and is refused too.

The adapter names no part: `category_of` and `mpn_of` give None for every input, so a record that reaches the frontier by any route
is held for a human, never filed. A naming rule rests on the publisher's own product texts, and the terms forbid crawling or scraping
Skyzone's catalogue and copying any part of it, so no rule can be written or tested yet, and the goggles the example aircraft would
take from Skyzone stay unsourced here. The day the gate opens, a saved excerpt of products.json shows Skyzone's product types, titles,
handles and variant SKUs, and the category, MPN and specification rules are written and tested on it."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SITE = "https://www.skyzonefpv.com/"
# Shopify's product page on the store's host, alone or under a collection; the same page with a variant query, a fragment or a locale
# prefix (/en-gb/, one of the eight the terms pages' hreflang links name) is not another product, and a subdomain is not the store
PRODUCT_URL = r"(?<![\w.-])(?:www\.)?skyzonefpv\.com/(?:collections/[a-z0-9-]+/)?products/[a-z0-9-]+/?$"


class SkyzoneAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about Skyzone's texts: none may be crawled, scraped or copied until the gate opens
        (GAT-014), so no rule can say which part a text names. Overrides the shared keyword guess (`base.guess_category`), which files a
        text under its first keyword and so would file a goggle's receiver module or its antennas as a receiver."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of Skyzone's keys (a variant SKU, a handle) names one part is unknown until
        products.json can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


SKYZONE = register(SkyzoneAdapter(
    name="skyzone", hosts=("skyzonefpv.com",), publisher="Skyzone", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=(), product_url_patterns=(PRODUCT_URL,), brand="Skyzone", status="placeholder",
    extra={"seed_when_permitted": SITE + "products.json", "terms_url": SITE + "policies/terms-of-service",
           "terms_page": SITE + "pages/terms-of-service (the same template but for SECTION 18 and SECTION 20)",
           "contact": "miaya@skyzonehobbies.com (SECTION 20 of the footer's Terms of service; the /pages copy names skyzonehobbies@gmail.com)"},
    note="terms prohibit automation: Shopify template SECTION 12 (i) 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 "
         "'without express written permission by us' (Terms of service, /policies and /pages, read 2026-11-09); robots allow. No fetch until "
         "Skyzone permits in writing or the owner records an override (GAT-014); no part is named until then."))

ADAPTERS = (SKYZONE,)
