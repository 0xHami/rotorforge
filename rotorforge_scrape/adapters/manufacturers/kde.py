"""KDE Direct (SCR-013, reference adapter): a Shopify site, so discovery is `products.json` (structured, complete), product pages
carry the specification tables the engine's HTML parser reads, and datasheet PDFs live on cdn.shopify.com (linked files,
SCR-018). Terms silent and robots allowed, so the pages are read at the robots pacing; licence unknown (the register row: the
copyright clause permits copying for ordering or promoting KDE Direct products alone).

The category comes from KDE's own words: the title first where it names an accessory or a part other than the product type
says (KDE files its programming adapter and its UBECs under 'Electronic Speed Controllers'), then the store's product type,
matched whole. The accessory types ('Motor Shafts', 'Propeller Adapters', 'Replacements', 'Torque Wrench', 'Bullet Connectors',
'KDECAN Bus Wires') and any type not in the map name no catalogue part, so those records are held for a human: a keyword in
the type or title is no evidence ('Motor Shafts' is not a motor, a hex 'Blade' is not a propeller). Only an empty product type
falls back to the keyword rule over title and URL."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

PRODUCT_TYPE_TO_CATEGORY = {
    "brushless motors": "motor", "motors": "motor", "multi-rotor brushless motors": "motor", "uas brushless motors": "motor",
    "electronic speed controllers": "esc", "esc": "esc", "escs": "esc", "uas electronic speed controllers": "esc",
    "propeller blades": "propeller", "propellers": "propeller", "props": "propeller",
}
# phrases in KDE's titles that decide the category whatever the product type says (None: an accessory, no catalogue part);
# 'adapter' covers the Device Manager Adapter, the Propeller Adapters and the Propeller Blade Adapters
TITLE_CATEGORY: tuple[tuple[str, str | None], ...] = (
    ("battery eliminator circuit", "regulator"), ("adapter", None), ("replacement kit", None), ("hex blade", None),
)


class KDEAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        t = (title or "").lower()
        for phrase, cat in TITLE_CATEGORY:
            if phrase in t:
                return cat
        key = (product_type or "").strip().lower()
        if key:
            return PRODUCT_TYPE_TO_CATEGORY.get(key)
        return super().category_of(url, product_type, title, tags)


KDE = register(KDEAdapter(
    name="kde", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=("https://www.kdedirect.com/products.json",), file_hosts=("cdn.shopify.com",),
    product_url_patterns=(r"kdedirect\.com/products/[a-z0-9-]+",), brand="KDE Direct",
    mpn_pattern=r"\b(KDE\d{3,4}[A-Z]{0,3}-\d{2,4}[A-Z]{0,2}(?:-[A-Z0-9]+)?|KDE-?[A-Z]{2,4}\d{2,3}[A-Z-]*\d*[A-Z]*)\b",
    status="built", note="terms silent, robots allowed; licence unknown (the copyright clause permits copying for one purpose)"))
