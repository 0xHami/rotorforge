"""Matek Systems (SCR-015): www.mateksys.com is a WordPress site without WooCommerce (category pages ?page_id=<n>, e.g. 3834 flight
controllers and 2845 PDB & BEC; product pages are the portfolio post type, ?portfolio=<slug>). It publishes no terms (silent) and no
robots.txt (none). On 2026-10-10 the homepage answered HTTP 200 to our user agent with a JavaScript-only shell (fewer than 15 visible
words), which the block detector reports as 'empty shell (JavaScript-only page)'; the pacer stopped the host and the body was not
stored. Needs the browser (UC) route; a human decides (docs/ACQUISITION.md). Placeholder, no seeds."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

CATEGORY_PAGES = {"3834": "flight_controller", "2845": "pdb"}
MODEL = re.compile(r"\b((?:H743|H7|F405|F722|F4|F7|F411|G474|M8Q|M9N|M10Q|SAM)[A-Z0-9-]*(?:-[A-Z0-9]+)*)\b", re.I)
PORTFOLIO_SLUG = re.compile(r"[a-z0-9_-]+", re.I)  # the slug of a product URL, ?portfolio=<slug>


class MatekAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if url:
            q = parse_qs(urlsplit(url).query)
            if "page_id" in q:
                return CATEGORY_PAGES.get(q["page_id"][0])
        return super().category_of(url, product_type, title, tags)

    def handle_from_url(self, url: str) -> str | None:
        """A product page names its product in the query ('https://www.mateksys.com/?portfolio=h743-slim' gives 'h743-slim',
        SCR-047); the site's paths name no product, so any other URL gives none."""
        q = parse_qs(urlsplit(url).query)
        return q["portfolio"][0] if q.get("portfolio") else None

    def mpn_of(self, title, sku=None, handle=None):
        for text in (handle, title):
            if text and "portfolio=" in text:
                q = parse_qs(urlsplit(text).query if "://" in text else text.lstrip("?"))
                if q.get("portfolio"):
                    return q["portfolio"][0].upper()
        if handle and PORTFOLIO_SLUG.fullmatch(handle):
            return handle.upper()  # the slug `handle_from_url` reads off a product URL
        if title:
            m = MODEL.search(title)
            if m:
                return m.group(1).upper()
        return sku or None


MATEK = register(MatekAdapter(
    name="matek", hosts=("mateksys.com",), publisher="Matek Systems", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.BROWSER, seeds=(), product_url_patterns=(r"mateksys\.com/\?portfolio=[a-z0-9_-]+$",), brand="Matek",
    wait_for="main", status="placeholder", extra={"platform_detail": "wordpress (no woocommerce)", "category_pages": CATEGORY_PAGES},
    note="needs browser: the HTTP route returned a JavaScript-only shell to our user agent (block detector, 2026-10-10) and the pacer stopped the host; terms silent "
         "(none published), robots none; a human decides before the UC route is tried (docs/ACQUISITION.md)"))

ADAPTERS = (MATEK,)
