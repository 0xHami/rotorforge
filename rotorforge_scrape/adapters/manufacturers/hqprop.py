"""HQProp (SCR-013, batch B): a UEESHOP-hosted catalogue site. Discovery is the sitemap (379 URLs on 2026-10-10: product pages
`/<slug>-p<nnnn>.html`, category pages `/c/<slug>`); a product page carries a Product JSON-LD (name, sku = a GTIN-13, brand,
offer) and its specification as 'Key: value' lines separated by <br> inside `<div class="desc editor_txt">` (Propeller
Diameter, Pitch, Blades, Material, Weight, Hub Diameter, Hub Thickness, Shaft). The engine's HTML parser reads tables, <dl>
and <li>/<p> lines, not <br>-separated text in a <div>, so the spec lines give no typed field on the saved page (noted
below; the engine is not patched from here). Sitemap discovery files no title, so `parse_specs` takes the product name the
page prints (`product_name`): it states the pack ('(2CW+2CCW)', four propellers) and, where it prints one, the size with
its decimal points ('HQProp T3.6X3X3 Grey ...' where the slug reads T36X3X3), which the engine files with a note
(`normalise.derive_fields`); a product name that names no aircraft part ('Drone Race Gate 5X5') holds the record whatever
category its frontier entry gives. HQProp's own model number sits in `<div class="prod_info_number">`
(e.g. EthixP2-PK-PC) and is not in the title or the slug; the MPN here is the size code the title and slug carry
(T3.6X3X3, 5X4X3, 7X8X3R) or the Ethix model token (ETHIX-P2), else None (held for a human). Terms: none published (silent);
robots allow the product paths (register 2026-10-10)."""
from __future__ import annotations

import re

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, page_product, page_text, url_handle

# T3.6X3X3, 5X4X3, 51X4X3 (the slug drops the dot), 1.2X0.8X3, 7X8X3R, E-16X10 → the size code as HQProp writes it, each figure whole
# (CLAUDE.md section 2: no digit caps)
SIZE = re.compile(r"(?<![a-z0-9.])(T?\d+(?:\.\d+)?X\d+(?:\.\d+)?(?:X\d+)?R?)(?![a-z0-9.])", re.I)
ETHIX = re.compile(r"\bethix[-_ ]?([a-z]\d+[a-z]?)\b", re.I)  # each figure whole
# products that are no aircraft part; a race gate's '5x5' reads like a propeller size (drone-race-gate-5x5, sitemap 2026-11-07)
NOT_PARTS = ("standoff", "swag", "shirt", "hat", "sticker", "hoodie", "keychain", "bag", "race gate", "race-gate")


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

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """A capture through the engine's parsers, with the product name the page prints (`product_name`) when none is handed over: the
        sitemap discovery HQProp uses files only the category and the MPN. A product name that names no aircraft part (a `NOT_PARTS`
        word: 'Drone Race Gate 5X5') holds the record whatever category it was filed under: a frontier entry filed before the name was
        checked would make the gate's 'Size: 5x5 Opening' a propeller size. A PDF or .dat capture goes through as it is."""
        if name is None and not (cap.content_type.split(";")[0] == "application/pdf" or cap.path.endswith((".pdf", ".dat"))):
            name = product_name(content.decode("utf-8", "replace"), cap.url)
        rec = super().parse_specs(cap, content, category, mpn, name)
        word = next((k for k in NOT_PARTS if name and re.search(rf"(?<![a-z]){re.escape(k)}s?(?![a-z])", name.lower())), None)
        if word:
            rec.notes.append(f"{HELD_PREFIX}the product name '{name}' names no aircraft part ('{word}'), whatever the category it was filed under "
                             f"({category}); capture saved, a human names the part")
        return rec


_H1 = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.S | re.I)


def product_name(html: str, url: str) -> str | None:
    """The product name an HQProp page prints: its JSON-LD Product `name` ('Ethix P2 Pickle Prop (2CW+2CCW)-Poly Carbonate'), else its
    first <h1>; None when it prints neither."""
    name = page_text(page_product(html, url).get("name"))
    if name:
        return name
    h1 = _H1.search(html)
    return page_text(h1.group(1)) if h1 else None


HQPROP = register(HQPropAdapter(
    name="hqprop", hosts=("hqprop.com",), publisher="HQProp", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=("https://hqprop.com/sitemap.xml",),
    product_url_patterns=(r"hqprop\.com/[a-z0-9-]+-p\d{4}\.html$",), brand="HQProp", status="built",
    note="UEESHOP site; terms: none published (silent), robots allow (register 2026-10-10); parser does not read this layout; fields found: units_per_pack, "
         "and diameter_in, pitch_in and blades where the product name prints a size, both from the product name parse_specs takes from the page's JSON-LD, "
         "sitemap discovery filing no title (the page states Propeller Diameter, Pitch, Blades, Material, Weight, Hub Diameter, Hub Thickness, Shaft as 'Key: value' lines separated by <br> "
         "in a <div>; the model number, e.g. EthixP2-PK-PC, is in div.prod_info_number)"))
