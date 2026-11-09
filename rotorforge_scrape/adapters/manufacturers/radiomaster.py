"""RadioMaster (pub-radiomaster): placeholder. radiomasterrc.com is RadioMaster's own store ('This website is operated by RadioMaster
RC') on Shopify ('Our store is hosted on Shopify Inc.'; its robots.txt opens '# Shopify storefront.'). Its Terms of service
(/policies/terms-of-service, the footer's 'Terms of Service', read 2026-11-07; SECTION 21 names HONGKONG MAYLINK TECH CO., LIMITED and
marketing@radiomasterrc.com, SECTION 19 'the laws of HK') are the Shopify template: SECTION 12 prohibits using the site or its
content '(i) to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 forbids reproducing or copying any portion of the
Service 'without express written permission by us' (verbatim in tests_scrape/fixtures/radiomasterrc.com/terms-of-service_excerpt.html).
That is `prohibits_automation` in the register. robots.txt allows / for every agent, products.json and the product pages included.
No seeds and no fetch until RadioMaster permits in writing (the address SECTION 21 names) or the owner records an override (GAT-014);
then the seed is products.json (`extra['seed_when_permitted']`), as for KDE Direct. The pages name the bare host as canonical; the
register reads www.radiomasterrc.com, where robots.txt was read, under the same row, so it is refused too.

The adapter names no part: `category_of` and `mpn_of` give None for every input, so a record that reaches the frontier by any route
is held for a human, never filed. A naming rule rests on the publisher's own product texts, and the terms forbid crawling or scraping
RadioMaster's catalogue and copying any part of it, so no rule can be written or tested yet, and no product text of RadioMaster's is
kept in this repository. The day the gate opens, a saved excerpt of products.json shows RadioMaster's product types, titles, handles
and variant SKUs, and the category and MPN rules are written and tested on it."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

# Shopify's product page, alone or under a collection; the same page with a variant query or a fragment is not another product
PRODUCT_URL = r"radiomasterrc\.com/(?:collections/[a-z0-9-]+/)?products/[a-z0-9-]+/?$"


class RadioMasterAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about RadioMaster's texts: none may be crawled, scraped or copied until the gate opens
        (GAT-014), so no rule can say which part a text names. Overrides the shared keyword guess (`base.guess_category`), which files a
        text under its first keyword and so would file a receiver's antenna, a radio's battery or a GPS receiver by whichever word comes
        first in its keyword list."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of RadioMaster's keys (a title's model code, a variant SKU, a handle) names
        one part is unknown until products.json can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


RADIOMASTER = register(RadioMasterAdapter(
    name="radiomaster", hosts=("radiomasterrc.com",), publisher="RadioMaster", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=(), product_url_patterns=(PRODUCT_URL,), brand="RadioMaster", status="placeholder",
    extra={"seed_when_permitted": "https://radiomasterrc.com/products.json", "terms_url": "https://radiomasterrc.com/policies/terms-of-service",
           "terms_contact": "marketing@radiomasterrc.com"},
    note="terms prohibit automation: Shopify template SECTION 12 (i) 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 "
         "'without express written permission by us' (Terms of service, read 2026-11-07); robots allow. No fetch until RadioMaster permits in "
         "writing or the owner records an override (GAT-014); no part is named until then."))

ADAPTERS = (RADIOMASTER,)
