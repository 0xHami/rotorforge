"""Gemfan (SCR-013, batch B): placeholder. gemfanhobby.com is a custom corporate catalogue (every product and article is a
`/<slug>.html`, so a product URL cannot be told from an article by shape; robots.txt allows everything and lists
sitemap.xml and llms.txt). The homepage and the About page refused the terms reader with HTTP 403 on 2026-10-10 and no
terms, privacy or legal page was found by search, so the terms are unread: terms `unknown` in the register, no seeds, no
fetch until the owner reads the terms in a browser and sets the row. Gemfan names props by size code (8040-3, 1811-3,
51466): that code is the MPN."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

SIZE_CODE = re.compile(r"(?<![0-9])(\d{4,5}(?:-\d)?)(?![0-9])")  # 8040-3, 1811-3, 51466, 2512


class GemfanAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        blob = " ".join(t for t in (product_type, title, self.url_text(url)) if t).lower()  # never the host (SCR-052)
        if "prop" in blob or SIZE_CODE.search(blob):
            return "propeller"
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, url_handle(handle)):  # the handle never carries its query or fragment (SCR-047)
            if text:
                m = SIZE_CODE.search(text.rsplit("/", 1)[-1])
                if m:
                    return m.group(1).upper()
        return sku or None


GEMFAN = register(GemfanAdapter(
    name="gemfan", hosts=("gemfanhobby.com",), publisher="Gemfan", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"gemfanhobby\.com/[a-z0-9-]+\.html$",), brand="Gemfan",
    status="placeholder", note="terms unknown: the site answered HTTP 403 to the terms reader (homepage and About page, 2026-10-10) and no legal page was found; "
                               "robots.txt allows everything (sitemap.xml, llms.txt). No fetch until the owner reads the terms and sets the register row."))
