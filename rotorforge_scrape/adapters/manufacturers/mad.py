"""MAD Components (SCR-014): the 'MAD MOTOR Official Store' mad-motor.com runs on the uEeShop platform (/products/<slug>, /collections/<slug>,
no platform JSON). Its terms of service §11(i) prohibit use 'to spam, phish, pharm, pretext, spider, crawl, or scrape' and §2 any
reproduction without written permission (read 2026-10-10); robots.txt allows product pages. Placeholder, no seeds, until MAD permits
or the owner records an override (docs/SOURCES.md GAT-014 pattern)."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

MPN = re.compile(r"\b(M\d{1,2}C\d{2}(?:\s+(?:IPE|EEE|PRO|V\d))*|\d{4}\s+(?:IPE|EEE)(?:\s+V\d)?|EASTWIND\s+\d{2,3}A|AMPX\s+\d{2,3}A)\b", re.I)


class MADAdapter(SourceAdapter):
    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, url_handle(handle)):  # the handle never carries its query or fragment (SCR-047)
            if text:
                t = text.rstrip("/").rsplit("/", 1)[-1].replace("-", " ") if ("/" in text or "-" in text) else text
                m = MPN.search(t)
                if m:
                    return re.sub(r"\s+", " ", m.group(1)).upper()
        return sku or None


MAD = register(MADAdapter(
    name="mad", hosts=("mad-motor.com",), publisher="MAD Components", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"mad-motor\.com/products/[a-z0-9-]+$",), brand="MAD Components",
    status="placeholder", extra={"platform_detail": "ueeshop"},
    note="terms prohibit: /pages/terms-of-service §11(i) 'spider, crawl, or scrape' and §2 no reproduction without written permission (read 2026-10-10); "
         "robots allowed; permission or an owner override needed before any fetch"))

ADAPTERS = (MAD,)
