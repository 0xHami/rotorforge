"""FrSky (pub-frsky): placeholder. frsky-rc.com is the host of FrSky's website. Its robots.txt was read on both hosts, one plain GET
each, neither redirected: https://frsky-rc.com/robots.txt (2026-11-09 03:09 UTC) and https://www.frsky-rc.com/robots.txt (03:10
UTC), the only two requests made to the site. Both served the same 26 bytes (whole and verbatim in
tests_scrape/fixtures/frsky-rc.com/robots.txt), two lines: 'User-agent: *' and 'Disallow: /'. Every agent, Rotorforge included, is
disallowed from every path of both hosts: the home page, every product page and the page that would hold the terms. The file names
no sitemap and sets no Crawl-delay. robots.txt is honoured unless the owner records an exception (docs/ACQUISITION.md), so the
terms were not read (`unknown` on the register row) and robots is `disallowed`. The server answers 'nginx' and nothing read names
the site's platform, hence `custom`.

No seeds and no fetch until the owner reads FrSky's terms in a browser and sets the row, and FrSky permits our agent in writing or
the owner records a `robots_override` on the row (GAT-014). No seed is known: robots.txt names no sitemap, and no page that would
link one may be read. A subdomain of frsky-rc.com has no row of its own, so it inherits this one and is refused too.

The adapter names no part: `category_of` and `mpn_of` give None for every input, and no URL is a product URL
(`product_url_patterns` is empty), so a record that reaches the frontier by any route is held for a human, never filed. A naming
rule rests on the publisher's own product texts and URL shapes, and our agent may read no page of the site, so no rule can be
written or tested yet. The day the gate opens, saved excerpts of the site's sitemap or index pages and of a radio handset, a
receiver and an antenna page show FrSky's URL shapes, titles and specification layout and what each page prints against the
schema's required fields (radio: protocol; receiver: protocol, band_mhz, mass_g; antenna: connector, mass_g); the rules and the
spec parsing are written and tested on them."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

# the two files read, one per host: neither redirected, and both bodies are the same bytes
ROBOTS_URLS = ("https://frsky-rc.com/robots.txt", "https://www.frsky-rc.com/robots.txt")


class FrSkyAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about FrSky's texts: robots.txt disallows every page of the site for every agent and
        the terms are unread until the gate opens (GAT-014), so no rule can say which part a text names. Overrides the shared keyword
        guess (`base.guess_category`), which files a text under the first keyword of its list that the text contains, even inside a
        word: a receiver's antenna as a receiver, a telescopic antenna as an ESC, a voltage or current sensor as a battery or an ESC,
        a speed sensor as a motor or a propeller, a handset's battery as a flight pack and a servo motor as a motor."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of FrSky's keys (a model name in a title, a SKU, a URL slug) names one
        part is unknown until a page can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


FRSKY = register(FrSkyAdapter(
    name="frsky", hosts=("frsky-rc.com",), publisher="FrSky", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(), brand="FrSky", status="placeholder",
    extra={"robots_urls": ROBOTS_URLS},
    note="robots.txt disallows every page for every agent: 'User-agent: *' with 'Disallow: /' on frsky-rc.com and www.frsky-rc.com "
         "(the same 26 bytes on both, read 2026-11-09 03:09 and 03:10 UTC; no sitemap named, no Crawl-delay), so the terms were not "
         "read (unknown). No fetch until the owner reads the terms in a browser and FrSky permits our agent in writing or the owner "
         "records a robots_override (GAT-014); no part is named until then."))

ADAPTERS = (FRSKY,)
