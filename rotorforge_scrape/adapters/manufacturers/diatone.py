"""Diatone (SCR-013, batch B): placeholder. diatone.us is a Shopify store ('Our store is hosted on Shopify Inc.'); its Terms of
service (/pages/terms-and-conditions, read 2026-10-10) are the Shopify template, §12(i) prohibiting use 'to spam, phish,
pharm, pretext, spider, crawl, or scrape': `prohibits_automation` in the register (the same gate as the Shopify FPV stores,
docs/SOURCES.md GAT-014). robots.txt allows /products.json and the product pages. No seeds, no fetch until Diatone permits or the
owner records an override; when it does, discovery is `products.json` like KDE Direct."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

TITLE_CATEGORY: tuple[tuple[str, str], ...] = (
    ("frame", "frame"), ("stack", "stack"), ("4in1 esc", "esc"), ("4-in-1 esc", "esc"), (" esc", "esc"), ("flight controller", "flight_controller"), (" fc", "flight_controller"),
    ("bec", "regulator"), ("vtx", "vtx"), ("camera", "camera"), ("propeller", "propeller"), ("motor", "motor"), ("antenna", "antenna"), ("receiver", "receiver"),
)


class DiatoneAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        blob = " " + " ".join(t for t in (product_type, title, self.url_text(url)) if t).lower().replace("-", " ") + " "  # never the host (SCR-052)
        for key, cat in TITLE_CATEGORY:
            if key in blob:
                return cat
        return super().category_of(url, product_type, title, tags)


DIATONE = register(DiatoneAdapter(
    name="diatone", hosts=("diatone.us",), publisher="Diatone", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=(), product_url_patterns=(r"diatone\.us/products/[a-z0-9-]+",), brand="Diatone",
    status="placeholder", note="terms prohibit automation: Shopify template §12(i) 'spider, crawl, or scrape' (Terms of service, read 2026-10-10); robots allow. "
                               "No fetch until Diatone permits or the owner records an override (GAT-014 pattern)."))
