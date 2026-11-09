"""Flywoo (pub-flywoo): placeholder. flywoo.net is Flywoo's own store on Shopline: its robots.txt opens '#we use Shopline as our
ecommerce platform', its footer reads '© 2026 FLYWOO' and its terms send questions to support@flywoo.net. The Terms of Service
(/pages/terms-of-service, the footer's 'Terms of Service', read 2026-11-07) are the Shopify template with its blanks left
unfilled ('This website is operated by [Please indicate your store name]'): SECTION 12 prohibits using the site or its content
'(i) to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 forbids reproducing or copying any portion of the
Service 'without express written permission by us'; SECTION 18 puts the terms under 'the laws of France' and names UMALL
TECHNOLOGY S.A.R.L (verbatim in tests_scrape/fixtures/flywoo.net/terms-of-service_excerpt.html). That is
`prohibits_automation` in the register, the gate of the Caddx, BETAFPV, Holybro, Diatone and SunnySky USA stores. robots.txt holds two
`*` groups, and neither bars a product page, the terms page or the sitemap the file names. No seeds and no fetch until
Flywoo permits in writing or the owner records an override (GAT-014); then the seed is that sitemap
(`extra['seed_when_permitted']`), the one discovery route the saved files name, and the product pages are read over HTTP.

The adapter names no part: `category_of` and `mpn_of` give None for every input, so a record that reaches the frontier by any
route is held for a human, never filed. A naming rule rests on the publisher's own product texts, and the terms forbid crawling
or scraping Flywoo's catalogue and copying any part of it, so no rule can be written or tested yet. The day the gate opens,
saved excerpts of the sitemap and of product pages show Flywoo's titles, handles and specification layout, and the category,
MPN and specification rules are written and tested on them."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

# the store's product page; the same page with a query or a fragment is not another product, and /products/search (barred by
# robots.txt) is the search page
PRODUCT_URL = r"flywoo\.net/products/(?!search/?$)[^/?#]+/?$"


class FlywooAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about Flywoo's texts: none may be crawled, scraped or copied until the gate opens
        (GAT-014), so no rule can say which part a text names. Overrides the shared keyword guess (`base.guess_category`), which
        files a text under its first keyword and so would file an antenna that names its VTX as a VTX."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of Flywoo's keys (a handle, a platform SKU) names one part is unknown
        until its pages can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


FLYWOO = register(FlywooAdapter(
    name="flywoo", hosts=("flywoo.net",), publisher="Flywoo", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(PRODUCT_URL,), brand="Flywoo", status="placeholder",
    extra={"platform_detail": "shopline", "seed_when_permitted": "https://flywoo.net/sitemap.xml", "terms_url": "https://flywoo.net/pages/terms-of-service",
           "contact": "support@flywoo.net (SECTION 20 of the Terms of Service)"},
    note="terms prohibit automation: Shopify template SECTION 12 (i) 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 "
         "'without express written permission by us' (Terms of Service, read 2026-11-07); robots allow. No fetch until Flywoo permits in "
         "writing or the owner records an override (GAT-014); no part is named until then."))

ADAPTERS = (FLYWOO,)
