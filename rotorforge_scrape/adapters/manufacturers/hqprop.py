"""HQProp (SCR-013, batch B): a UEESHOP-hosted catalogue site. Discovery is the sitemap (379 URLs on 2026-10-10: product pages
`/<slug>-p<nnnn>.html`, category pages `/c/<slug>`); a product page carries a Product JSON-LD (name, sku = a GTIN-13, brand,
offer) and its specification as 'Key: value' lines separated by <br> inside `<div class="desc editor_txt">` (Propeller
Diameter, Pitch, Blades, Material, Weight, Hub Diameter, Hub Thickness, Shaft). The engine's HTML parser reads tables, <dl>
and <li>/<p> lines, not <br>-separated text in a <div>, so `parse_specs` yields no typed field on the saved page (noted
below; the engine is not patched from here). HQProp's own model number sits in `<div class="prod_info_number">`
(e.g. EthixP2-PK-PC) and is not in the title or the slug; the MPN here is the size code the title and slug carry
(T3.6X3X3, 5X4X3, 7X8X3R) or the Ethix model token (ETHIX-P2), else None (held for a human). Terms: none published (silent);
robots allow the product paths (register 2026-10-10)."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

# T3.6X3X3, 5X4X3, 51X4X3 (the slug drops the dot), 1.2X0.8X3, 7X8X3R, E-16X10 → the size code as HQProp writes it
SIZE = re.compile(r"(?<![a-z0-9.])(T?\d{1,2}(?:\.\d)?X\d{1,2}(?:\.\d)?(?:X\d)?R?)(?![a-z0-9.])", re.I)
ETHIX = re.compile(r"\bethix[-_ ]?([a-z]\d{1,2}[a-z]?)\b", re.I)
NOT_PARTS = ("standoff", "swag", "shirt", "hat", "sticker", "hoodie", "keychain", "bag")


class HQPropAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        # the URL's path only (`url_text`): the 'prop' in the host hqprop.com names no part (SCR-052)
        blob = " ".join(t for t in (product_type, title, self.url_text(url)) if t).lower()
        if "motor" in blob:
            return "motor"
        if any(k in blob for k in NOT_PARTS):
            return None
        if "prop" in blob or SIZE.search(blob):
            return "propeller"
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, url_handle(handle)):  # the handle never carries its query or fragment (SCR-047)
            if not text:
                continue
            t = text.rsplit("/", 1)[-1].removesuffix(".html")
            m = SIZE.search(t.replace("-", " "))
            if m:
                return m.group(1).upper()
            m = ETHIX.search(t)
            if m:
                return f"ETHIX-{m.group(1).upper()}"
        return None


HQPROP = register(HQPropAdapter(
    name="hqprop", hosts=("hqprop.com",), publisher="HQProp", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=("https://hqprop.com/sitemap.xml",),
    product_url_patterns=(r"hqprop\.com/[a-z0-9-]+-p\d{4}\.html$",), brand="HQProp", status="built",
    note="UEESHOP site; terms: none published (silent), robots allow (register 2026-10-10); parser does not read this layout; fields found: none "
         "(the page states Propeller Diameter, Pitch, Blades, Material, Weight, Hub Diameter, Hub Thickness, Shaft as 'Key: value' lines separated by <br> "
         "in a <div>; the model number, e.g. EthixP2-PK-PC, is in div.prod_info_number)"))
