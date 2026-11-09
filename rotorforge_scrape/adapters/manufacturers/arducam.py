"""Arducam (pub-arducam): placeholder. arducam.com is Arducam's own site; its robots.txt redirects to www.arducam.com's. That file
(read 2026-11-09 02:09 UTC, the only request made to the host; whole and verbatim in tests_scrape/fixtures/arducam.com/robots.txt)
has two groups. Thirteen named agents (Googlebot, Bingbot, Slurp, DuckDuckBot, Yandex, ClaudeBot, Claude-SearchBot, GPTBot,
OAI-SearchBot, GrokAgent, Twitterbot, PerplexityBot, Perplexity-User) are barred only from the checkout, account, wishlist, review,
newsletter, compare and search paths and the session and paging query strings. Every other agent, Rotorforge included, falls under
'User-agent: *' with 'Disallow: /' and only 'Allow: /media/', 'Allow: /static/' and 'Allow: /pub/media/', the media and static
asset folders. The home page, the sitemap the file names (https://www.arducam.com/sitemap.xml), every product page and the page
that would hold the terms are therefore disallowed for our user agent, and robots.txt is honoured unless the owner records an
exception (docs/ACQUISITION.md). So the terms were not read (`unknown` on the register row) and robots is `disallowed`. The
disallowed paths are Magento's (/catalogsearch/, /sendfriend/, /catalog/product_compare/, /*?SID=; /static/ and /pub/media/ are
Magento 2's asset folders), hence the platform.

No seeds and no fetch until the owner reads Arducam's terms in a browser and sets the row, and Arducam permits our agent in writing
or the owner records a `robots_override` on the row (GAT-014). The seed then is the sitemap robots.txt names
(`extra['seed_when_permitted']`). A subdomain of arducam.com has no row of its own, so it inherits this one and is refused too.

The adapter names no part: `category_of` and `mpn_of` give None for every input, and no URL is a product URL
(`product_url_patterns` is empty), so a record that reaches the frontier by any route is held for a human, never filed. A naming
rule rests on the publisher's own product texts and URL shapes, and our agent may read no page of the site, so no rule can be
written or tested yet. The day the gate opens, saved excerpts of the sitemap and of a few product pages show Arducam's URL shapes,
titles and SKUs and what the camera pages print against the camera schema (system, shutter, resolution, interface, mass_g); the
rules and the spec parsing are written and tested on them."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

ROBOTS_URL = "https://arducam.com/robots.txt"  # redirects to https://www.arducam.com/robots.txt, which governs both hosts
SITEMAP = "https://www.arducam.com/sitemap.xml"  # the file's own 'Sitemap:' line, a path the same file disallows for our agent


class ArducamAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about Arducam's texts: robots.txt disallows every page of the site for our agent and
        the terms are unread until the gate opens (GAT-014), so no rule can say which part a text names. Overrides the shared keyword
        guess (`base.guess_category`), which files a text under the first keyword it contains, even inside a word: a camera with a
        motorized focus as a motor, one that states its frame rate as a frame, a fluorescent-light filter as an ESC, and a camera's
        cable or lens as a camera."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of Arducam's keys (a SKU, a URL key, a title) names one part is unknown
        until a page can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


ARDUCAM = register(ArducamAdapter(
    name="arducam", hosts=("arducam.com",), publisher="Arducam", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="magento",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(), brand="Arducam", status="placeholder",
    extra={"seed_when_permitted": SITEMAP, "robots_url": ROBOTS_URL},
    note="robots.txt disallows every page for our agent: 'User-agent: *' with 'Disallow: /' and only /media/, /static/ and /pub/media/ "
         "allowed (read 2026-11-09 02:09 UTC; thirteen named agents get their own group), so the terms were not read "
         "(unknown). No fetch until the owner reads the terms in a browser and Arducam permits our agent in writing or the owner records "
         "a robots_override (GAT-014); no part is named until then."))

ADAPTERS = (ARDUCAM,)
