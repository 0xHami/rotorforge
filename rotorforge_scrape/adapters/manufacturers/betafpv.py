"""BETAFPV (pub-betafpv): placeholder. betafpv.com is BETAFPV's own store ('This website/application is operated by BETAFPV team')
on Shopify (its robots.txt opens '# Shopify storefront.'). Its TERMS AND CONDITIONS (/pages/terms-conditions, the footer's 'Terms &
Conditions', read 2026-11-07; the page closes with the address of Hong Kong Humming Technology Co., Limited and support@betafpv.com)
are the Shopify template: SECTION 12 prohibits using the site or its content '(i) to spam, phish, pharm, pretext, spider, crawl, or
scrape' and SECTION 2 forbids reproducing or copying any portion of the Service 'without express written permission by us'
(verbatim in tests_scrape/fixtures/betafpv.com/terms-conditions_excerpt.html). That is `prohibits_automation` in the register, the
gate of the Holybro, Diatone and SunnySky USA stores. robots.txt allows / for every agent, products.json and the product pages
included. No seeds and no fetch until BETAFPV permits in writing or the owner records an override (GAT-014); then the seed is
products.json (`extra['seed_when_permitted']`), as for KDE Direct. The help centre support.betafpv.com (the footer's 'Help Center')
has no row of its own, so it inherits this host's row and is refused too.

The adapter names no part: `category_of` and `mpn_of` give None for every input, so a record that reaches the frontier by any route
is held for a human, never filed. A naming rule rests on the publisher's own product texts, and the terms forbid crawling or scraping
BETAFPV's catalogue and copying any part of it, so no rule can be written or tested yet. The day the gate opens, a saved excerpt of
products.json shows BETAFPV's product types, titles, handles and variant SKUs, and the category and MPN rules are written and
tested on it."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

# Shopify's product page, alone or under a collection; the same page with a variant query or a fragment is not another product
PRODUCT_URL = r"betafpv\.com/(?:collections/[a-z0-9-]+/)?products/[a-z0-9-]+/?$"


class BETAFPVAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about BETAFPV's texts: none may be crawled, scraped or copied until the gate opens
        (GAT-014), so no rule can say which part a text names. Overrides the shared keyword guess (`base.guess_category`), which files a text under
        its first keyword and so would file an antenna that names its VTX as a VTX."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of BETAFPV's keys (a variant SKU, a handle) names one part is unknown until
        products.json can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


BETAFPV = register(BETAFPVAdapter(
    name="betafpv", hosts=("betafpv.com",), publisher="BETAFPV", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=(), product_url_patterns=(PRODUCT_URL,), brand="BETAFPV", status="placeholder",
    extra={"seed_when_permitted": "https://betafpv.com/products.json", "terms_url": "https://betafpv.com/pages/terms-conditions",
           "help_centre": "https://support.betafpv.com/hc/en-us (the footer's 'Help Center'; no row of its own, so the betafpv.com row refuses it)"},
    note="terms prohibit automation: Shopify template SECTION 12 (i) 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 "
         "'without express written permission by us' (TERMS AND CONDITIONS, read 2026-11-07); robots allow. No fetch until BETAFPV permits in "
         "writing or the owner records an override (GAT-014); no part is named until then."))

ADAPTERS = (BETAFPV,)
