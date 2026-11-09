"""Raspberry Pi (pub-raspberrypi): placeholder. www.raspberrypi.com is Raspberry Pi's own site, a WordPress site (its robots.txt bars
/wp/wp-admin/ and carries a Yoast block) served through Cloudflare; the package's category is compute. Two requests reached it on
2026-11-09 (UTC): robots.txt answered 200 at 02:11:58, and the home page, read to find the terms link, answered HTTP 403 at 02:12:26
with a Cloudflare managed challenge ('Just a moment...', 'Enable JavaScript and cookies to continue', cType 'managed'; verbatim in
tests_scrape/fixtures/raspberrypi.com/home_403_challenge_excerpt.html). A challenge stops the host (docs/ACQUISITION.md): nothing
was retried and the terms page was never requested, so the terms are unread, `unknown` in the register, which refuses the host before
any request. robots.txt allows / for every agent (its two '*' groups bar only the admin path, the news archive and two success-story
query traps) and names the sitemap index, the seed once the gate opens (`extra['seed_when_permitted']`). The product briefs the
package names on datasheets.raspberrypi.com were not read; that host has no row of its own, inherits the raspberrypi.com row and is
refused too. No seeds and no fetch until the owner reads the terms in a browser and sets the row, then decides the route, since the
browser is not used on a host that challenged the HTTP client (GAT-014).

The adapter names no part: `category_of` and `mpn_of` give None for every input, and no URL is a product URL, so a record that
reaches the frontier by any route is held for a human, never filed. A naming rule rests on the publisher's own product texts, and a
product URL pattern on the publisher's own pages; the challenge kept every page from being read, so neither can be written or tested
yet. The day the gate opens, saved excerpts of the sitemap, the product pages and the briefs show Raspberry Pi's URL shapes, titles
and model names, and the rules are written and tested on them."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SITEMAP_INDEX = "https://www.raspberrypi.com/sitemap_index.xml"  # the Sitemap line of robots.txt (read 2026-11-09 02:11:58 UTC)


class RaspberryPiAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about Raspberry Pi's texts: none could be read (the site answered with a challenge,
        GAT-014), so no rule can say which part a text names. Overrides the shared keyword guess (`base.guess_category`), which files
        a text under its first keyword and so would file a camera cable as a camera."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of Raspberry Pi's keys (a model name, a slug, a brief's file name) names
        one part is unknown until its pages can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


RASPBERRYPI = register(RaspberryPiAdapter(
    name="raspberrypi", hosts=("raspberrypi.com",), file_hosts=("datasheets.raspberrypi.com",), publisher="Raspberry Pi", kind="manufacturer",
    publisher_class=PublisherClass.MANUFACTURER, platform="custom", licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(),
    brand="Raspberry Pi", status="placeholder",
    extra={"seed_when_permitted": SITEMAP_INDEX, "platform_detail": "wordpress (robots.txt: /wp/wp-admin/ and a Yoast block), served through Cloudflare",
           "briefs_host": "datasheets.raspberrypi.com (the product briefs the package names; not read; no row of its own, so the raspberrypi.com row refuses it)"},
    note="blocked: the home page answered HTTP 403 with a Cloudflare managed challenge (2026-11-09 02:12 UTC), so the host is stopped and the "
         "terms are unread (`unknown`); robots allow. No fetch until the owner reads the terms in a browser, sets the register row and decides "
         "the route (GAT-014); no part is named until then."))

ADAPTERS = (RASPBERRYPI,)
