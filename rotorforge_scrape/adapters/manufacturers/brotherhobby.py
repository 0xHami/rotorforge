"""BrotherHobby (SCR-014): the official store www.brotherhobbystore.com (uEeShop platform, /products/<slug> pages, flat sitemap of 90 URLs)
publishes no terms (silent) and its robots.txt allows product pages, but on 2026-10-10 the host answered HTTP 403 to our user agent on
the second round of requests (robots.txt and /sitemap.xml had returned 200; the next robots.txt read and the first product page did
not), so the pacer stopped it: a block is a human decision (docs/ACQUISITION.md). The saved sitemap fixes the URL shapes; no product page
was captured, so the spec layout (spec table + thrust image per SOURCES.md) is unverified. Placeholder, no seeds, until the owner
decides (ask BrotherHobby, UC route, or wait)."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

MPN = re.compile(r"\b((?:avenger|returner|tornado|venom|vy|dxa|nipple|land snail|hyperbola)(?:\s+(?:lr|r\d|t\d|v\d))?\s+\d{4,5}(?:\s+v\d)?)\b", re.I)
NOT_A_PART = {"bell", "bearing", "bearings", "washer", "screw", "screws", "truck", "wheels", "grip", "tape", "skateboard", "remote", "wheel"}


def slug_words(url_or_text: str | None) -> list[str]:
    if not url_or_text:
        return []
    slug = (url_handle(url_or_text) or "") if "/" in url_or_text else url_or_text  # a URL's slug, never its query or fragment (SCR-047)
    return [w for w in re.split(r"[\s-]+", slug.lower()) if w]


class BrotherHobbyAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        words = set(slug_words(url) + slug_words(title))
        if not words or words & NOT_A_PART:
            return None
        if "frame" in words:
            return "frame"
        if "drone" in words or "quad" in words:
            return None
        if "motor" in words or "motorcw" in words or "motorccw" in words:
            return "motor"
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, url_handle(handle)):
            if text:
                m = MPN.search(" ".join(slug_words(text)) if "/" in text or "-" in text else text)
                if m:
                    return re.sub(r"\s+", " ", m.group(1)).upper()
        return sku or None


BROTHERHOBBY = register(BrotherHobbyAdapter(
    name="brotherhobby", hosts=("brotherhobbystore.com",), publisher="BrotherHobby", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"brotherhobbystore\.com/products/[a-z0-9-]+$",), brand="BrotherHobby",
    status="placeholder", extra={"platform_detail": "ueeshop", "sitemap": "https://www.brotherhobbystore.com/sitemap.xml"},
    note="no product data found: blocked — HTTP 403 to our user agent on 2026-10-10 after robots.txt and /sitemap.xml had answered 200 (terms silent, robots allowed); "
         "a human decides (docs/ACQUISITION.md) before any further request"))

ADAPTERS = (BROTHERHOBBY,)
