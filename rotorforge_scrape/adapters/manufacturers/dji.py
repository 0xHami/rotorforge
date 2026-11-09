"""DJI (pub-dji): placeholder, terms unknown. DJI's brand site is www.dji.com and its store is store.dji.com. Two plain GETs went to
www.dji.com on 2026-11-07 with the Rotorforge user agent, 12 s apart: robots.txt (whole and verbatim in
tests_scrape/fixtures/dji.com/robots.txt), then /terms. robots.txt has one group, `User-agent: *`, whose `Disallow: /*/terms` bars
/terms under any path prefix, and /terms was redirected to /ca/terms: a client that honours robots.txt could not read DJI's terms.
Both register rows say `unknown`, the register refuses every DJI host, and this adapter has no seeds until the owner reads the terms
in a browser and sets the rows (docs/SOURCES.md GAT-014). store.dji.com was asked nothing.

The plain GET of /terms followed the redirect into /ca/terms, which robots.txt disallows, with no owner override on the row. The
body is kept verbatim under catalog_data/raw/www.dji.com/ as the record of that request; nothing here rests on it.

The adapter names no part. No DJI product page, listing or sitemap was read, so no rule can say what a DJI product URL looks like,
which part a DJI text names or which key is its MPN: `product_url_patterns` is empty, so no URL is a product URL, and `category_of`
and `mpn_of` give None for every input. They override the shared keyword guess and the shared SKU default, rules never checked on a
DJI text. A record that reaches the frontier by any route is refused by the register before a request; were the gate opened,
discovery would file no page and the spec refresh would hold a page its record does not name for a human, never file it. The
sitemap robots.txt names waits in `extra` for the day the rules are written on DJI's own pages."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter


class DjiAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about DJI's texts: none was read, so no rule can say which part a text names.
        Overrides the shared keyword guess (`base.guess_category`), which files a text under its first keyword and was never
        checked on a DJI text."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of DJI's keys (a URL slug, a title, a product code) names one part is
        unknown until DJI's pages can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


DJI = register(DjiAdapter(
    name="dji", hosts=("dji.com", "store.dji.com"), publisher="DJI", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(), brand="DJI", status="placeholder",
    extra={"sitemap_in_robots": "https://www.dji.com/sitemap.xml",
           "terms_page": "https://www.dji.com/terms was redirected to https://www.dji.com/ca/terms (2026-11-07); robots.txt disallows /*/terms"},
    note="terms unknown: robots.txt (www.dji.com, read 2026-11-07) disallows /*/terms, /terms under any path prefix, and /terms was "
         "redirected to /ca/terms, so a client that honours robots.txt could not read them; store.dji.com was asked nothing. No fetch "
         "until the owner reads the terms in a browser and sets the rows (docs/SOURCES.md GAT-014); no part is named until then."))

ADAPTERS = (DJI,)
