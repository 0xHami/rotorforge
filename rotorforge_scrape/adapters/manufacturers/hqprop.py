"""HQProp (SCR-013, batch B): a UEESHOP-hosted catalogue site. Discovery is the sitemap (379 URLs on 2026-10-10: product pages
`/<slug>-p<nnnn>.html`, category pages `/c/<slug>`); a product page carries a Product JSON-LD (name, sku = a GTIN-13, brand,
offer) and its specification as 'Key: value' lines separated by <br> inside `<div class="desc editor_txt">` (Propeller
Diameter, Pitch, Blades, Material, Weight, Hub Diameter, Hub Thickness, Shaft, Adaptor Rings). The engine's `spec_pairs` reads
those lines (one line per <br>, the <div>'s own text; a line without a colon or a value is no pair); the option picker above the
description (Shaft, Color, Ships From) lists a variant's choices and is not read. The pairs go through `html_tables.typed_fields`
with the normaliser's propeller synonyms (CAT-027): diameter, pitch, blades and material, 'Shaft' as the bore and 'Weight' as one
propeller's mass (`mass_g_each`); a slash list ('Shaft: 2/1.5/2mm', the bores of a set) is never one figure and stays raw, as do
the hub lines and 'Adaptor Rings'. Sitemap discovery files no title, so `parse_specs` takes the product name the page prints
(`product_name`): it states the pack ('(2CW+2CCW)', four propellers) and, where it prints one, the size with its decimal points
('HQProp T3.6X3X3 Grey ...' where the slug reads T36X3X3), which the engine compares with the size lines and files with a note
(`normalise.derive_fields`); a product name that names no aircraft part ('Drone Race Gate 5X5') holds the record whatever
category its frontier entry gives. A record's MPN is HQProp's own model number, which the page prints in
`<div class="... prod_info_number">` (DP3X4X3V1S-PC; `model_number`): one per product, where the size code is shared by a size's
versions, shafts and materials (3X4X3 and 3X4X3V1S; T3X1.8X3 with a 1.5 mm and a 2 mm shaft) and the GTIN by some of them.
A page whose entry lacks a name is named from its breadcrumb's category links ('MultiRotor Prop', 'Airplane Prop', and the
sub-category beside them: 'Swag', 'Standoffs', 'Motor'), which `page_kind` hands to `category_of` (SCR-060), and a page whose title
and slug carry no size code from its model number (FlowerPig R29.5's FPR29.5-PC). Until the page is read, discovery names a product by
the size code its title or slug carries (T3.6X3X3, 5X4X3, 7X8X3R) or its
Ethix model token (ETHIX-P2, ETHIX-P3.3), else None (held for a human). Terms: none published (silent); robots allow the
product paths (register 2026-10-10)."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, capture_format
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, page_product, page_text, url_handle

# T3.6X3X3, 5X4X3, 51X4X3 (the slug drops the dot), 1.2X0.8X3, 7X8X3R, E-16X10 → the size code as HQProp writes it, each figure whole
# (CLAUDE.md section 2: no digit caps)
SIZE = re.compile(r"(?<![a-z0-9.])(T?\d+(?:\.\d+)?X\d+(?:\.\d+)?(?:X\d+)?R?)(?![a-z0-9.])", re.I)
ETHIX = re.compile(r"\bethix[-_ ]?([a-z]\d+(?:\.\d+)?[a-z]?)\b", re.I)  # each figure whole, its decimal too ('Ethix P3.3')
MODEL_NUMBER = re.compile(r'<div class="[^"]*\bprod_info_number\b[^"]*"[^>]*>(.*?)</div>', re.S | re.I)
# products that are no aircraft part; a race gate's '5x5' reads like a propeller size (drone-race-gate-5x5, sitemap 2026-11-07)
NOT_PARTS = ("standoff", "swag", "shirt", "hat", "sticker", "hoodie", "keychain", "bag", "race gate", "race-gate")
_LOCATION = re.compile(r'<div\b[^>]*\bid\s*=\s*["\']location["\'][^>]*>(.*?)</div>', re.S | re.I)
_LINK = re.compile(r"<a\b[^>]*\bhref\s*=\s*[\"']([^\"']*)[\"'][^>]*>(.*?)</a>", re.S | re.I)


def breadcrumb(html: str) -> list[str]:
    """The category links of an HQProp page's breadcrumb ('Your position: Home / MultiRotor Prop / 5.1"'), in page order: the anchors of
    `<div id="location">` that link a category page (`/c/<slug>`), as printed ('MultiRotor Prop', '5.1"'); [] when the page prints none."""
    m = _LOCATION.search(html)
    if not m:
        return []
    return [text for href, inner in _LINK.findall(m.group(1)) if urlsplit(href).path.startswith("/c/") and (text := page_text(inner))]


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

    def page_kind(self, html: str, url: str, product: dict) -> tuple[str, str | None]:
        """The breadcrumb's category links, joined ('MultiRotor Prop / 5.1"', 'MultiRotor Prop / Swag'): HQProp prints a page's kind
        there, never in its JSON-LD (SCR-060); the shared reading when the page prints no breadcrumb."""
        crumbs = breadcrumb(html)
        if crumbs:
            return "breadcrumb", " / ".join(crumbs)
        return super().page_kind(html, url, product)

    def name_from_page(self, html: str, url: str) -> dict:
        """The shared reading with the breadcrumb as the page's kind (`page_kind`), then, for an MPN still missing, the model number the
        page prints (`model_number`: FlowerPig R29.5's 'FPR29.5-PC', whose title and slug carry no size code)."""
        out = super().name_from_page(html, url)
        if out.get("held") is None and out.get("mpn") is None:
            number = model_number(html)
            if number:
                out = {**out, "mpn": number, "named_by": {**(out.get("named_by") or {}), "mpn": "model number"}}
        return out

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """A capture through the engine's parsers, with the product name the page prints (`product_name`) when none is handed over: the
        sitemap discovery HQProp uses files only the category and the MPN. A product name that names no aircraft part (a `NOT_PARTS`
        word: 'Drone Race Gate 5X5') holds the record whatever category it was filed under: a frontier entry filed before the name was
        checked would make the gate's 'Size: 5x5 Opening' a propeller size. A PDF or .dat capture goes through as it is."""
        code = None
        if capture_format(cap) == "html":
            html = content.decode("utf-8", "replace")
            if name is None:
                name = product_name(html, cap.url)
            code = model_number(html)
        rec = super().parse_specs(cap, content, category, code or mpn, name)
        if code and code != mpn:
            rec.notes.append(f"MPN {code}: HQProp's model number as the page prints it" + (f", not the code {mpn} its title or slug carries" if mpn else ""))
        word = next((k for k in NOT_PARTS if name and re.search(rf"(?<![a-z]){re.escape(k)}s?(?![a-z])", name.lower())), None)
        if word:
            rec.notes.append(f"{HELD_PREFIX}the product name '{name}' names no aircraft part ('{word}'), whatever the category it was filed under "
                             f"({category}); capture saved, a human names the part")
        return rec


_H1 = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.S | re.I)


def model_number(html: str) -> str | None:
    """HQProp's model number as its product page prints it (`<div class="themes_subtitle widget prod_info_number">DP3X4X3V1S-PC</div>`),
    white space one space; None when the page prints none. Every saved product page of 2026-11-07 (327) prints one and
    no two the same."""
    m = MODEL_NUMBER.search(html)
    code = re.sub(r"\s+", " ", page_text(m.group(1)) or "").strip() if m else ""
    return code or None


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
    note="UEESHOP site; terms: none published (silent), robots allow (register 2026-10-10); the spec is 'Key: value' lines separated by <br> in a <div> (Propeller Diameter, "
         "Pitch, Blades, Material, Weight, Hub Diameter, Hub Thickness, Shaft, Adaptor Rings), read by the engine's spec_pairs and typed with the normaliser's "
         "propeller synonyms (CAT-027: diameter_in, pitch_in, blades, material, bore_mm from 'Shaft', mass_g_each from 'Weight'); units_per_pack, and the size where "
         "the product name prints one, from the product name parse_specs takes from the page's JSON-LD, sitemap discovery filing no title; the MPN is the model "
         "number the page prints in div.prod_info_number (EthixP2-PK-PC), one per product"))
