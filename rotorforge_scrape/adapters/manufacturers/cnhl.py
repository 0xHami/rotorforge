"""CNHL / ChinaHobbyLine (SCR-013, batch B): a Shopify store, so discovery is `products.json` (structured) and a product page
carries the specification tables the engine's HTML parser reads (Capacity, Nominal Voltage, Cell Count, Discharge Rating,
Output Connector, Dimensions, Approx. Weight, Stock Number). On the saved page the parser maps Capacity and Dimensions;
Cell Count, Nominal Voltage, Discharge Rating, Output Connector and 'Approx. Weight' are not synonyms the normaliser knows
yet and stay in `unmapped` (noted below; the engine is not patched from here). Variants are warehouses (US / Global / EU /
AU) and the SKU is CNHL's stock number plus the warehouse token ('2201206PZ US'): the MPN is the stock number alone.
Terms silent (two documents, both CNHL's own text), robots allow (register 2026-10-10)."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

PRODUCT_TYPE_TO_CATEGORY = {"lipo": "battery", "li-ion": "battery", "liion": "battery", "lihv": "battery", "battery": "battery", "charger": "charger"}
NOT_PARTS = ("toys", "toy", "rc models", "cars", "car", "boat", "accessor")  # CNHL also sells RC cars and boats: not catalogue parts
STOCK_NUMBER = re.compile(r"^\s*([0-9]{4,}[A-Z0-9]*)(?:\s+(?:US|GL|EU|AU|CA|UK|CN\d?))?\s*$", re.I)


class CNHLAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if product_type:
            key = product_type.strip().lower()
            if any(k in key for k in NOT_PARTS):
                return None
            for k, v in PRODUCT_TYPE_TO_CATEGORY.items():
                if k in key:
                    return v
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        if sku:
            m = STOCK_NUMBER.match(sku)
            if m:
                return m.group(1).upper()
        return super().mpn_of(title, sku, handle)


CNHL = register(CNHLAdapter(
    name="cnhl", hosts=("chinahobbyline.com",), publisher="CNHL (ChinaHobbyLine)", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=("https://chinahobbyline.com/products.json",),
    product_url_patterns=(r"chinahobbyline\.com/products/[a-z0-9-]+",), brand="CNHL", status="built",
    note="Shopify store; terms silent (own text, read 2026-10-10), robots allow. Parser reads the spec table partly; fields found: capacity_mah, dims; "
         "unmapped: Cell Count, Nominal Voltage, Discharge Rating, Output Connector, Approx. Weight, Stock Number"))
