"""GEPRC (SCR-013, batch B): placeholder. geprc.com is a WooCommerce store (`/product/<slug>/`, `/product-category/frames/`).
Its Terms & Conditions (/terms-conditions/, read 2026-10-10) carry the Shopify template clauses: §12(i) prohibits use 'to
spam, phish, pharm, pretext, spider, crawl, or scrape' and §2 forbids reproducing or copying any portion of the Service:
`prohibits_automation` in the register. robots.txt itself answered HTTP 403 to our user agent (a block; stopped). No seeds,
no fetch until GEPRC permits or the owner records an override. GEPRC part codes lead the slug (gep-px3-frame → GEP-PX3)."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

PART_CODE = re.compile(r"\b(gep-[a-z]+\d*(?:-\d+)?)", re.I)  # gep-px3, gep-tg, gep-domain4-2
SLUG_CATEGORY: tuple[tuple[str, str], ...] = (
    ("frame", "frame"), ("stack", "stack"), ("esc", "esc"), ("flight-controller", "flight_controller"), ("-fc", "flight_controller"), ("vtx", "vtx"),
    ("camera", "camera"), ("propeller", "propeller"), ("prop", "propeller"), ("antenna", "antenna"), ("receiver", "receiver"), ("battery", "battery"), ("motor", "motor"),
)


class GEPRCAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        blob = " ".join(t for t in (product_type, title, self.url_text(url)) if t).lower().replace(" ", "-")  # never the host (SCR-052)
        for key, cat in SLUG_CATEGORY:
            if key in blob:
                return cat
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        for text in (sku, title, url_handle(handle)):  # the handle never carries its query or fragment (SCR-047)
            if text:
                m = PART_CODE.search(text.rstrip("/").rsplit("/", 1)[-1])
                if m:
                    return m.group(1).upper()
        return sku or None


GEPRC = register(GEPRCAdapter(
    name="geprc", hosts=("geprc.com",), publisher="GEPRC", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="woocommerce",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"geprc\.com/product/[a-z0-9-]+/?$",), brand="GEPRC",
    status="placeholder", note="terms prohibit automation: Shopify-template §12(i) 'spider, crawl, or scrape' in GEPRC's Terms & Conditions (read 2026-10-10); "
                               "robots.txt answered HTTP 403 to our user agent. No fetch until GEPRC permits or the owner records an override."))
