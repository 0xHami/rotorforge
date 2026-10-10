"""KDE Direct (SCR-013, reference adapter): a Shopify site, so discovery is `products.json` (structured, complete), product pages
carry the specification tables the engine's HTML parser reads, and datasheet PDFs live on cdn.shopify.com (linked files,
SCR-018). Terms silent, robots allowed, confirmation e-mail pending (docs/SOURCES.md)."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

PRODUCT_TYPE_TO_CATEGORY = {
    "brushless motors": "motor", "motors": "motor", "multi-rotor brushless motors": "motor", "uas brushless motors": "motor",
    "electronic speed controllers": "esc", "esc": "esc", "escs": "esc", "uas electronic speed controllers": "esc",
    "propeller blades": "propeller", "propellers": "propeller", "props": "propeller",
}


class KDEAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if product_type:
            key = product_type.strip().lower()
            for k, v in PRODUCT_TYPE_TO_CATEGORY.items():
                if k in key:
                    return v
        return super().category_of(url, product_type, title, tags)


KDE = register(KDEAdapter(
    name="kde", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=("https://www.kdedirect.com/products.json",), file_hosts=("cdn.shopify.com",),
    product_url_patterns=(r"kdedirect\.com/products/[a-z0-9-]+",), brand="KDE Direct",
    mpn_pattern=r"\b(KDE\d{3,4}[A-Z]{0,3}-\d{2,4}[A-Z]{0,2}(?:-[A-Z0-9]+)?|KDE-?[A-Z]{2,4}\d{2,3}[A-Z-]*\d*[A-Z]*)\b",
    status="built", note="terms silent, robots allowed; confirmation e-mail pending (GAT-013)"))
