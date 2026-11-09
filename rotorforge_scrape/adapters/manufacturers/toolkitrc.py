"""ToolkitRC (pub-toolkitrc): placeholder. www.toolkitrc.com is ToolkitRC's own site and store on WordPress with WooCommerce: its
robots.txt bars WooCommerce's log and upload folders and the add-to-cart query and names WordPress's core sitemap
(/wp-sitemap.xml), and its terms say 'Our store is hosted on WordPress.com'. The Terms of Service (/terms-of-service/, the footer's
'Terms of Service' under 'Policy Terms', read 2026-11-09) are the Shopify template, 'This website is operated by ToolkitRC', with
the template's platform sentence naming WordPress.com where Shopify's names Shopify Inc.: SECTION 12 prohibits using the site or
its content '(i) to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 forbids reproducing or copying any portion
of the Service 'without express written permission by us'; SECTION 19 puts the terms under 'the laws of China' and SECTION 21
sends questions to info@toolkitrc.com (verbatim in tests_scrape/fixtures/toolkitrc.com/terms-of-service_excerpt.html). That is
`prohibits_automation` in the register, the gate of the Caddx, BETAFPV, RadioMaster and Flywoo stores. robots.txt has one group,
`*`, which bars only WooCommerce's and WPForms' upload folders, the add-to-cart query and /wp-admin/: the terms page and the
sitemap are allowed. No seeds and no fetch until ToolkitRC permits in writing or the owner records an override (GAT-014); then the
seed is that sitemap (`extra['seed_when_permitted']`), the one discovery route the saved files name. The downloads host,
download.toolkitrc.com (the footer's 'Downloads'), has no row of its own, so it inherits this host's row and is refused too.

The adapter names no part. No ToolkitRC product page, listing or sitemap was fetched, and the terms forbid crawling or scraping
ToolkitRC's catalogue and copying any part of it, so no rule can say what a product URL looks like, which part a text names or
which key is its MPN: `product_url_patterns` is empty, so no URL is a product URL, and `category_of` and `mpn_of` give None for
every input. They override the shared keyword guess, which files a text under its first keyword (a 'Battery Charger' as a
battery), and the shared SKU default. A record that reaches the frontier by any route is refused by the register before a
request; were the gate opened, discovery would file no page and the spec refresh would hold a page its record does not name for
a human, never file it. The day the gate opens, saved excerpts of the sitemap and of product pages show ToolkitRC's product URLs,
titles and specification layout, and the category, MPN and specification rules are written and tested on them."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter


class ToolkitRCAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about ToolkitRC's texts: none may be crawled, scraped or copied until the gate opens
        (GAT-014), so no rule can say which part a text names. Overrides the shared keyword guess (`base.guess_category`), which
        files a text under its first keyword and so would file a battery charger as a battery."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of ToolkitRC's keys (a URL slug, a WooCommerce SKU, a title) names one
        part is unknown until its pages can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


TOOLKITRC = register(ToolkitRCAdapter(
    name="toolkitrc", hosts=("toolkitrc.com",), publisher="ToolkitRC", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER,
    platform="woocommerce", licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(), brand="ToolkitRC", status="placeholder",
    extra={"seed_when_permitted": "https://www.toolkitrc.com/wp-sitemap.xml", "terms_url": "https://www.toolkitrc.com/terms-of-service/",
           "contact": "info@toolkitrc.com (SECTION 21 of the Terms of Service)",
           "downloads_host": "download.toolkitrc.com (the footer's 'Downloads'; no row of its own, so the toolkitrc.com row refuses it)"},
    note="terms prohibit automation: Shopify template SECTION 12 (i) 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2 "
         "'without express written permission by us' (Terms of Service, read 2026-11-09); robots allow. No fetch until ToolkitRC permits in "
         "writing or the owner records an override (GAT-014); no part is named until then."))

ADAPTERS = (TOOLKITRC,)
