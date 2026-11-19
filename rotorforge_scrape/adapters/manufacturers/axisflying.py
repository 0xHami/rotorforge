"""Axisflying (SCR-013, batch B): placeholder that needs the browser. axisflying.com is a UEESHOP-hosted store ('POWERED BY
UEESHOP') with Shopify-shaped paths (`/collections/<handle>`, `/products/<handle>`) but no Shopify JSON. Terms silent (own
text, read 2026-10-10), robots allow, and the sitemap named in robots.txt (410 URLs, 275 product pages) is a good
discovery seed — but the one product page fetched over HTTP on 2026-10-10 was an empty JavaScript shell (the block detector
stopped the host), so product pages need the UC browser (SCR-005): route BROWSER, no seeds until the owner enables it.
Motor codes lead the slug (motor-az6215-12s → AZ6215); frames and kits carry a series name, not a code (held for a human)."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

MOTOR_CODE = re.compile(r"\b((?:af|ae|az|c)\d{4})\b", re.I)
SLUG_CATEGORY: tuple[tuple[str, str | None], ...] = (
    ("power-kit", None), ("frame", "frame"), ("stack", "stack"), ("esc", "esc"), ("-fc", "flight_controller"), ("flight-controller", "flight_controller"),
    ("vtx", "vtx"), ("camera", "camera"), ("propeller", "propeller"), ("prop", "propeller"), ("antenna", "antenna"), ("motor", "motor"), ("drone", None), ("bnf", None),
)


class AxisflyingAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        blob = " ".join(t for t in (product_type, title, self.url_text(url)) if t).lower().replace(" ", "-")  # never the host (SCR-052)
        for key, cat in SLUG_CATEGORY:
            if key in blob:
                return cat
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        for text in (sku, title, url_handle(handle)):  # the handle never carries its query or fragment (SCR-047)
            if text:
                m = MOTOR_CODE.search(text.rstrip("/").rsplit("/", 1)[-1].replace("-", " "))
                if m:
                    return m.group(1).upper()
        return sku or None


AXISFLYING = register(AxisflyingAdapter(
    name="axisflying", hosts=("axisflying.com",), publisher="Axisflying", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.BROWSER, seeds=(), product_url_patterns=(r"axisflying\.com/products/[a-z0-9-]+/?$",), brand="Axisflying",
    status="placeholder", note="needs browser: terms silent and robots allow (read 2026-10-10), the sitemap works over HTTP, but the product page fetched over HTTP "
                               "was an empty JavaScript shell (block detector, 2026-10-10); UC route (SCR-005) when the owner enables it."))
