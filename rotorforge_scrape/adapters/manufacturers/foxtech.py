"""Foxtech (pub-foxtech): placeholder. www.foxtechfpv.com is Foxtech's own store, served through Cloudflare; its robots.txt carries
Magento 1's paths (/app/, /downloader/, /pkginfo/, /catalog/seo_sitemap/, /catalog/product/view/, /LICENSE_AFL.txt), hence the
platform. The package's categories are frame (the heavy-lift hexa and octo frames) and release (payload droppers). Two requests
reached the host on 2026-11-09 (UTC): robots.txt answered 200 at 03:02:49, and the home page, read to find the terms link, answered
HTTP 403 at 03:04:54 with a Cloudflare managed challenge ('Just a moment...', 'Enable JavaScript and cookies to continue', cType
'managed'; verbatim in tests_scrape/fixtures/foxtechfpv.com/home_403_challenge_excerpt.html). A challenge stops the host
(docs/ACQUISITION.md): nothing was retried and the terms page was never requested, so the terms are unread, `unknown` in the
register, which refuses the host before any request. robots.txt gives every agent but MegaIndex the one '*' group, which allows the
home page and the .html pages outside its barred paths and sets 'Crawl-delay: 120', the pacer's delay for the host once the gate
opens. It advertises no sitemap (the site's Sitemap line is a comment) and names Magento's HTML site map as allowed
('Allow: /catalog/seo_sitemap/category/'); the seed is chosen the day a page can be read. No seeds and no fetch until the owner reads
the terms in a browser and sets the row, then decides the route, since the browser is not used on a host that challenged the HTTP
client (GAT-014).

The adapter names no part: `category_of` and `mpn_of` give None for every input, and no URL is a product URL
(`product_url_patterns` is empty), so a record that reaches the frontier by any route is held for a human, never filed. A naming
rule rests on the publisher's own product texts, and a product URL pattern on the publisher's own pages; the challenge kept every
page from being read, so neither can be written or tested yet. The day the gate opens, saved excerpts of an index page and of a few
product pages show Foxtech's URL shapes, titles and SKUs and what the frame and release pages print against the frame schema
(arms, wheelbase_mm, max_prop_in, mass_g; max_takeoff_mass_g) and the release schema (rated_load_kg, mass_g); the rules and the
spec parsing are written and tested on them."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SITE = "https://www.foxtechfpv.com/"
ROBOTS_URL = SITE + "robots.txt"  # read 2026-11-09 03:02:49 UTC, the first of the two requests to the host
HTML_SITE_MAP = SITE + "catalog/seo_sitemap/category/"  # robots.txt's 'Allow: /catalog/seo_sitemap/category/'; not read


class FoxtechAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about Foxtech's texts: none could be read (the site answered with a challenge,
        GAT-014), so no rule can say which part a text names. Overrides the shared keyword guess (`base.guess_category`), which files
        a text under the first keyword it contains, even inside a word: a frame kit that lists its motors or propellers as a motor or
        a propeller, a payload release that names the GPS or the camera it works beside as a GPS or a camera, and a telescopic
        landing gear as an ESC."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of Foxtech's keys (a SKU, a URL key, a title) names one part is unknown
        until a page can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


FOXTECH = register(FoxtechAdapter(
    name="foxtech", hosts=("foxtechfpv.com",), publisher="Foxtech", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="magento",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(), brand="Foxtech", status="placeholder",
    extra={"robots_url": ROBOTS_URL, "html_site_map": HTML_SITE_MAP + " (robots.txt names it as allowed; not read; no XML sitemap is advertised)"},
    note="blocked: the home page answered HTTP 403 with a Cloudflare managed challenge (2026-11-09 03:04 UTC), so the host is stopped and the "
         "terms are unread (`unknown`); robots allow, with 'Crawl-delay: 120'. No fetch until the owner reads the terms in a browser, sets the "
         "register row and decides the route (GAT-014); no part is named until then."))

ADAPTERS = (FOXTECH,)
