"""Lumenier: lumenier.com, the publisher's own store, a Shopify Hydrogen storefront on Oxygen (its pages load their assets from
cdn.shopify.com/oxygen-v2/) that answered a plain client without a challenge on 2026-11-07. Package pub-lumenier.

Terms and robots (register row `lumenier.com`, read 2026-11-07). The Terms and Conditions (/terms-and-conditions, linked from the
footer) say who runs the store ('Lumenier.com is the online store owned and operated by Lumenier Holdco, LLC') and cover RF
licensing, a warning notice, no warranty, faulty items and incorrectly published product details; nothing on automated access,
crawling or copying. Terms silent: read at the robots pacing. No licence is granted (the footer reads 'Copyright © 2026
Lumenier. All Rights Reserved.'), so the licence is unknown. robots.txt bars cart, checkout, account, collection sort and filter
paths, /policies/ and /search for every agent and names the sitemap.

Discovery. The sitemap is one urlset whose 250 product URLs are the Storefront API's page maximum: on 2026-11-07 it held no
motor, frame or fibre-optic product. So the collection pages of the shop menu are seeds too (`COLLECTION_CATEGORY` decides every
collection the saved menu links; the seeds are those of one catalogue category). A collection page shows the first cards and a
'Load more' cursor link that `jobs.discover` does not follow (an index seed is read once). `index_entries` files each card with
its title and the SKU of its add-to-cart form; the category is what the title names, else the collection's.

Naming. The MPN is the SKU the product page states (its JSON-LD Product `sku`, also printed under 'More information'), so a
part found by the sitemap and by a collection gets one MPN; discovery leaves the MPN to the page. The category comes from the
product's own name (`category_of`): its title, else its URL handle, read up to ' for ', ' w/ ', ' - ' or '(' so that
'Antenna for DJI ... Goggles' is an antenna and 'Grommet Insert for Flight Controllers' an accessory. Accessories, packs and
bundles name no part; the fibre-optic sky and ground modules sold alone are modules of a kit, not a kit, and are held.

Brand. Lumenier's own products carry the JSON-LD brand 'Lumenier'. The fibre-optic products carry 'General', the Shopify vendor
the store gives to products sold without a maker's name; the store presents that line as its own (its pages link the 'Fiber
Optics Performance Chart' on Lumenier's SharePoint, lumeniercom.sharepoint.com, and the 'Fiber Optics Manual' in the store's
own files; the sky module's pictures are named 'lumenier-fiber-optics-...'; the home page lists 'Fiber Optics' among its
Military & Defense solutions), so a 'General' page whose product name is of the fibre-optic line is filed under Lumenier with
a note naming the vendor. 'General' on any other product names no maker and holds the page, as does another maker's brand: a
reseller copy is not a source (DECISIONS.md §6), whichever route named the page.

Parsing. A product page carries the JSON-LD Product (name, brand, sku, gtin), a 'Specifications' list of 'Key: value' items and
a 'More information' table (SKU, UPC (GTIN), Country of Origin) that the engine's `spec_pairs` reads. The engine is handed the
title discovery filed, else the JSON-LD Product name, so it reads what the name states (a propeller's size, a battery's chemistry)
and leaves out a figure the name and the page's lines state differently ('Master Airscrew 3X Power 10x9 3-Blade Propeller' beside
'Pitch: 10"': no pitch). The engine's normaliser
types weight (in its printed unit: 'Weight (with fiber): 0.95kg' is 950 g), size and connector; on top of it this adapter reads, each
as printed and converted by its unit only: a weight, read again (the normaliser reads the printed unit and thousands separators
too, '1,250 g' is 1,250 g to both, so the figure changes only where the two readers differ); a fibre canister's 'Fiber length' (length_m, thousands separators read:
'~10,100 m (10 km)' is 10,100 m) and its weight with the fibre
(spool_mass_g); an antenna's band from the title it is named by ('5.8GHz' is 5,800 MHz; a title naming two bands gives none)
and its polarisation (RHCP / LHCP in the title); the GTIN from the JSON-LD Product. Each of those fields records its derivation
(parsed_html) and a note naming the printed text. A printed pair the normaliser maps but cannot read ('Dimensions: 101 mm
diameter × 355 mm height' has two figures where a size needs three) stays among the unmapped pairs rather than vanishing. Fields
the category's model has no field for are left out with a note, every record notes the required fields the page does not print,
and a record the category's schema cannot hold (a field the model requires is missing: an antenna without a band, a stack
without its nested records) is held with the reason, never written for promote to refuse. A linked PDF is held: the one seen,
the Fiber Optic User Guide 2025 in the store's files on cdn.shopify.com, is linked from every fibre page, so it is no one
part's datasheet."""
from __future__ import annotations

import dataclasses
import html as htmllib
import json
import re
from collections.abc import Iterable
from urllib.parse import urljoin, urlsplit

from pydantic import ValidationError

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key, normalise_record
from rotorforge_engine.schema.components import CATEGORY_MODEL, REQUIRED_FIELDS, Category, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, brand_names, page_product, page_text, same_brand

SITE = "https://www.lumenier.com"
BRAND = "Lumenier"
STORE_VENDORS = ("General",)  # the Shopify vendor the store gives to products sold without a maker's name
FIBRE_LINE = re.compile(r"\bfib(?:er|re)[\s-]*optics?\b", re.I)  # the line the store presents as its own: 'Fiber Optic Canister V2 - 10km'

# Every collection the shop menu links (saved 2026-11-07: tests_scrape/fixtures/lumenier.com/collections_fiber-optic-solutions_excerpt.html),
# decided: the catalogue category its products are, or None for a parent page whose leaves are listed here, a page that mixes
# kinds, and accessories, complete aircraft and kinds the catalogue has no category for.
COLLECTION_CATEGORY: dict[str, str | None] = {
    "fiber-optic-solutions": "fibre_kit",  # canisters (kits); the sky and ground modules sold alone are held by their names
    "video-antennas": "antenna", "radio-antennas": "antenna",
    "frame-kits": "frame",
    "motors": "motor",
    "flight-controllers": "flight_controller", "electronic-speed-controllers-escs": "esc", "stacks": "stack", "aios": "stack",
    "gps": "gps", "fpv-cameras": "camera", "fpv-goggles": "goggles", "fpv-monitors": "goggles", "video-transmitters": "vtx",
    "batteries": "battery", "chargers": "charger", "radio-controllers": "radio", "radio-receivers": "receiver", "propellers": "propeller",
    # parents (their leaves above and below) and a page across categories
    "accessories": None, "antennas": None, "batteries-chargers": None, "electronics": None, "fpv-equipment": None, "frames": None,
    "motors-1": None, "radios": None, "ndaa-products": None,
    # no catalogue part: frame parts, accessories, TX modules, video receivers, Remote ID, planes, complete aircraft
    "frame-parts": None, "motor-accessories": None, "battery-accessories": None, "straps": None, "radio-transmitters": None,
    "radio-accessories": None, "video-receivers": None, "remote-ids": None, "planes": None, "rtf-drones": None, "hardware": None,
    "tools": None, "cables-wires": None, "connectors": None, "adhesives": None, "backpacks-bags": None,
}
SEEDS: tuple[str, ...] = (f"{SITE}/sitemap.xml",) + tuple(f"{SITE}/collections/{c}" for c, cat in COLLECTION_CATEGORY.items() if cat)

# The product's own name settles these before anything else (phrases on the whole name, words lower-cased).
DECIDED: tuple[tuple[str, str | None], ...] = (
    ("fiber optic canister", "fibre_kit"),  # the spool with its fibre; a V2 canister carries the sky module built in
    ("fiber optic sky module", None),  # the kit's air end sold alone: a module of a kit, not a kit
    ("fiber optic ground module", None),  # the kit's ground end sold alone, with a power bank: a module of a kit, not a kit
    ("remote id", None), ("video receiver", None),  # no catalogue category
)
# Words that make the head of a name an accessory, whatever part word the name also carries (from the saved sitemap's handles).
NOT_A_PART = frozenset({
    "cable", "cables", "extension", "pigtail", "pigtails", "adapter", "adapters", "plate", "plates", "mount", "mounts", "mounting",
    "screw", "screws", "bolt", "bolts", "nut", "nuts", "standoff", "standoffs", "grommet", "grommets", "strap", "straps", "pad", "pads",
    "feet", "bumper", "bumpers", "landing", "brace", "sheet", "tray", "rack", "case", "bag", "bags", "backpack", "tweezers", "tool",
    "tools", "cap", "caps", "bundle", "combo", "hardware", "checker", "wedge", "charging", "bank", "capacitor", "switcher", "rtf", "bnf",
    "led", "leds",
})
PACK = re.compile(r"\b(?:[2-9]|[1-9]\d+) ?(?:pcs|pc|pack)\b|\bset of \d+\b")  # '(2 Pcs)', '4-pack', 'set of 13'; '1pc' is one part
# The part words of a name's head, in order: the first that appears names the category ('Stack' before 'Flight Controller').
PART_WORDS: tuple[tuple[str, str], ...] = (
    ("antenna", "antenna"), ("stack", "stack"), ("aio", "stack"), ("flight controller", "flight_controller"),
    ("4 in 1 esc", "esc"), ("4in1", "esc"), ("esc", "esc"), ("blheli", "esc"), ("speed controller", "esc"),
    ("frame", "frame"), ("motor", "motor"), ("propeller", "propeller"), ("props", "propeller"), ("gps", "gps"),
    ("video transmitter", "vtx"), ("vtx", "vtx"), ("receiver", "receiver"), ("goggles", "goggles"), ("monitor", "goggles"),
    ("camera", "camera"), ("radio controller", "radio"), ("charger", "charger"), ("power distribution board", "pdb"), ("pdb", "pdb"),
    ("battery", "battery"),
)
_HEAD_END = re.compile(r"\s(?:for|w/|w|with)\s|\s[-–|]\s|\(", re.I)  # where the head of a name ends: ' for ', ' w/ ', ' - ', '('

SKU = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,39}")
CARD = re.compile(r'<h3\b[^>]*>\s*<a\b[^>]*?\bhref="(/products/[^"?#]+)"[^>]*>(.*?)</a>\s*</h3>', re.S | re.I)
CART_INPUT = re.compile(r'<input type="hidden" name="cartFormInput" value="([^"]*)"', re.I)

_THOUSANDS = r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?"  # '10,100', '2,050'; never '0,386', a decimal comma
_NUM = rf"({_THOUSANDS}|\d+(?:[.,]\d+)?)"
_MASS = re.compile(_NUM + r"\s*(kilograms?|kg|grams?|gr|g|pounds?|lbs?|ounces?|oz)\b", re.I)
_GRAMS_PER = {"kg": 1000.0, "kilogram": 1000.0, "kilograms": 1000.0, "g": 1.0, "gr": 1.0, "gram": 1.0, "grams": 1.0,
              "lb": 453.59237, "lbs": 453.59237, "pound": 453.59237, "pounds": 453.59237, "oz": 28.349523125, "ounce": 28.349523125, "ounces": 28.349523125}
_LENGTH = re.compile(_NUM + r"\s*(kilometers?|kilometres?|km|meters?|metres?|m)\b", re.I)
_BAND = re.compile(r"((?:\d+(?:\.\d+)?\s*[/&]\s*)*\d+(?:\.\d+)?)\s*(ghz|mhz)\b", re.I)
PDF_HELD = (f"{HELD_PREFIX}a PDF linked from Lumenier's product pages is not read: the one seen, the Fiber Optic User Guide 2025, is linked "
            "from every fibre page, so it is no one part's datasheet; the capture is kept for a reader")
FIBRE_LENGTH_KEY = re.compile(r"^fib(?:er|re)\s+length\b", re.I)
SPOOL_WEIGHT_KEY = re.compile(r"^weight\b.*\bwith\s+(?:the\s+)?fib(?:er|re)\b", re.I)  # the label Lumenier prints: 'Weight (with fiber)'
FIBRE_DIAMETER_KEY = re.compile(r"^(?:wire|fib(?:er|re))\s+diameter\b", re.I)  # the label Lumenier prints: 'Wire diameter' (PHY-018)
_MILLIMETRES = re.compile(_NUM + r"\s*mm\b", re.I)
INTERFACE_FIELDS = ("video_in", "control_out", "ground_video_out", "ground_control_in")


def number(text: str) -> float | None:
    """The first number of a string: '10,100' is ten thousand one hundred (a comma before groups of exactly three digits, after
    a leading group that is not 0, groups thousands); '0,95' and '0,386' are decimal commas."""
    m = re.search(_NUM, text)
    return _num(m.group(1)) if m else None


def _num(s: str) -> float:
    return float(s.replace(",", "")) if re.fullmatch(_THOUSANDS, s) else float(s.replace(",", "."))


def grams(text: str) -> float | None:
    """The first mass a value states with its unit, in grams ('0.95kg' 950, '2.4g' 2.4); None without a unit."""
    m = _MASS.search(text)
    return round(_num(m.group(1)) * _GRAMS_PER[m.group(2).lower()], 3) if m else None


def millimetres(text: str) -> float | None:
    """The first length a value states in millimetres ('0.26 mm (30AWG)' 0.26); None without the unit, so a gauge alone states none."""
    m = _MILLIMETRES.search(text)
    return _num(m.group(1)) if m else None


def metres(text: str) -> float | None:
    """The first length a value states with its unit, in metres ('~10,100 m (10 km)' 10100, '2 km' 2000); None without a unit."""
    m = _LENGTH.search(text)
    if not m:
        return None
    return _num(m.group(1)) * (1000.0 if m.group(2).lower().startswith("k") else 1.0)


def band_mhz(title: str | None) -> float | None:
    """The one band a title names ('5.8GHz' 5800, '900MHz' 900); None when it names none or more than one ('2.4/5.8GHz', 'dual band')."""
    if not title or re.search(r"\bdual[\s-]*band\b", title, re.I):
        return None
    values = {round(float(v) * (1000.0 if unit.lower() == "ghz" else 1.0), 3)
              for group, unit in _BAND.findall(title) for v in re.split(r"\s*[/&]\s*", group)}
    return values.pop() if len(values) == 1 else None


def polarisation(title: str | None) -> str | None:
    """'RHCP' or 'LHCP' when the title names exactly one."""
    found = {m.upper() for m in re.findall(r"\b(RHCP|LHCP)\b", title or "", re.I)}
    return found.pop() if len(found) == 1 else None


def _words(text: str | None) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip() + " "


def _has(phrase: str, words: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"s?(?![a-z0-9])", words) is not None


def handle_of(url: str | None) -> str | None:
    """The URL's last path segment, the Shopify handle of a product page."""
    if not url:
        return None
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] or None


def decide(title: str | None, url: str | None = None) -> tuple[bool, str | None]:
    """(decided, category) from the product's own name: its title, else its URL handle. Decided is True when the name settles it:
    an explicit decision (`DECIDED`), an accessory word in the head (`NOT_A_PART`), a handset's battery, a part word in the head
    (`PART_WORDS`), or a pack or a set of parts (`PACK`: the single part has its own page and a pack's figures may be per pack;
    propellers are sold in sets, so a set of propellers stays a propeller). Undecided names leave the category to the
    collection that lists them."""
    text = title or (handle_of(url) or "").replace("-", " ")
    whole = _words(text)
    for phrase, decision in DECIDED:
        if _has(phrase, whole):
            return True, decision
    head = _words(_HEAD_END.split(text, 1)[0])
    if set(head.split()) & NOT_A_PART or {"transmitter", "battery"} <= set(whole.split()):  # a handset's battery is the radio's accessory
        return True, None
    cat = next((c for phrase, c in PART_WORDS if _has(phrase, head)), None)
    if PACK.search(whole) and cat != "propeller":
        return True, None
    return cat is not None, cat


def card_skus(html: str) -> dict[str, str]:
    """handle -> SKU from the add-to-cart forms of a collection page (the selected variant's SKU, as the card carries it)."""
    out: dict[str, str] = {}
    for m in CART_INPUT.finditer(html):
        try:
            data = json.loads(htmllib.unescape(m.group(1)))
            variant = data["inputs"]["lines"][0]["selectedVariant"]
        except (ValueError, KeyError, IndexError, TypeError):
            continue
        handle, sku = (variant.get("product") or {}).get("handle"), variant.get("sku")
        if handle and sku:
            out.setdefault(handle, sku)
    return out


def model_fields(category: str) -> set[str]:
    return set(CATEGORY_MODEL[Category(category)].model_fields)


def brand_problem(brands: list[str], title: str | None) -> str | None:
    """Why a page's JSON-LD brands keep it out of Lumenier's catalogue, or None when they do not: 'Lumenier' passes; the store's
    vendor 'General' passes only when the product's own name is of the fibre-optic line (`FIBRE_LINE`), which the store presents
    as its own; any other name is another maker's. A page that names no brand is the store's own page and passes."""
    for b in brands:
        if same_brand(b, BRAND):
            continue
        if any(same_brand(b, v) for v in STORE_VENDORS):
            if title and FIBRE_LINE.search(title):
                continue
            return (f"the page's JSON-LD brand {b!r} is the store's vendor for products sold without a maker's name, and the product is "
                    "not of the fibre-optic line Lumenier presents as its own: no maker is named")
        return f"the page's JSON-LD brand {b!r} is another maker's: Lumenier resells it, and a reseller page is not a source"
    return None


def page_gtin(ld: dict, pairs: dict[str, str]) -> tuple[str, str] | None:
    """(GTIN, where it was read): the JSON-LD Product's gtin, else the printed 'UPC (GTIN)'."""
    for key in ("gtin", "gtin12", "gtin13", "gtin14", "gtin8"):
        value = page_text(ld.get(key))
        if value and value.isdigit():
            return value, f"the JSON-LD Product {key}"
    printed = pairs.get("UPC (GTIN)", "").strip()
    return (printed, "the printed 'UPC (GTIN)'") if printed.isdigit() else None


class LumenierAdapter(SourceAdapter):
    def is_product_url(self, url: str) -> bool:
        """A product page of this store whose handle does not name an accessory, a pack or a fibre module sold alone: those are
        never filed, so no request is spent on a page that would only be held."""
        if not super().is_product_url(url):
            return False
        decided, cat = decide(None, url)
        return not (decided and cat is None)

    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The catalogue category the product's own name gives (`decide`); a name that settles nothing tries the product type's
        part words; None otherwise, and for accessories, packs, bundles and the fibre modules sold alone."""
        decided, cat = decide(title, url)
        if decided or not product_type:
            return cat
        words = _words(product_type)
        return next((c for phrase, c in PART_WORDS if _has(phrase, words)), None)

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The SKU the product page states, upper-cased; titles and handles name no part number here, so without the SKU there is
        no MPN and the record is named by its page when fetched."""
        s = (sku or "").strip()
        return s.upper() if SKU.fullmatch(s) else None

    def name_from_page(self, html: str, url: str) -> dict:
        """The base naming (SCR-040) behind this store's brand rule (`brand_problem`): a page branded Lumenier, or 'General' on the
        fibre-optic line, is named by the base rules; any other brand holds the page with the reason, naming nothing."""
        ld = page_product(html, url)
        title = page_text(ld.get("name"))
        why = brand_problem(brand_names(ld.get("brand")), title)
        if why:
            return {"title": title, "category": None, "mpn": None, "named_by": {}, "held": f"{why}; capture saved, a human names the part"}
        return SourceAdapter.name_from_page(dataclasses.replace(self, brand=None), html, url)

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """Every product card of a collection page whose title names a part: the product URL with the card's title, the SKU of
        its add-to-cart form, the collection, and the category the title names, else the collection's when the title settles
        nothing. A card whose title names an accessory, a pack or a fibre module sold alone is not filed. The MPN is left to the
        product page. The 'Load more' cursor link is not a product and is not filed. Relative links resolve against `base`, the URL
        that served the page (the seed when None); the collection is the seed's."""
        collection = handle_of(seed) or ""
        fallback = COLLECTION_CATEGORY.get(collection)
        skus = card_skus(body)
        out: dict[str, dict] = {}
        for m in CARD.finditer(body):
            url = urljoin(base or seed, m.group(1).strip())
            title = page_text(m.group(2))
            decided, cat = decide(title, url)
            if url in out or not self.is_product_url(url) or (decided and cat is None):
                continue
            meta = {"title": title, "handle": handle_of(url), "sku": skus.get(handle_of(url) or ""), "listing": collection,
                    "category": cat if decided else fallback}
            out[url] = {k: v for k, v in meta.items() if v is not None}
        return list(out.items())

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One capture -> one candidate: the engine's parsers first (`ingest_capture`, handed the title, else the product name the page's
        JSON-LD prints, so the engine reads the size, pack count or chemistry the name states and compares it with the page's lines), then
        on a product page the brand check, the weight with its unit, the fibre canister's length and spool mass, the antenna's band and
        polarisation, and the GTIN; fields the category's model lacks left out; the required fields the page does not print noted; a
        record the schema refuses held. A linked PDF is held (see the module note)."""
        if cap.content_type.split(";")[0].strip() == "application/pdf" or cap.path.lower().endswith(".pdf") or cap.url.lower().split("?")[0].endswith(".pdf"):
            src = make_source(cap.url, self.publisher, self.publisher_class, self.licence, retrieved_at=cap.fetched_at)
            return CandidateRecord(category=category, brand=BRAND, mpn=mpn, name=name or f"{BRAND} {mpn}", source=src, capture=cap,
                                   notes=[PDF_HELD])
        html = content.decode("utf-8", "replace")
        ld = page_product(html, cap.url)
        title = page_text(ld.get("name")) or name
        rec = ingest_capture(cap, content, category, BRAND, mpn, self.publisher, self.publisher_class, self.licence, name or title)
        if rec.derivation != Derivation.PARSED_HTML:
            return rec
        brands = brand_names(ld.get("brand"))
        why = brand_problem(brands, title)
        if why:
            rec.notes.append(f"{HELD_PREFIX}{why}")
            return rec
        notes: list[str] = []
        vendor = next((b for b in brands if not same_brand(b, BRAND)), None)
        if vendor:
            notes.append(f"the page's JSON-LD brand is {vendor!r}, the store's vendor for products sold without a maker's name; the fibre-optic line is "
                         "the one the store presents as its own: filed under Lumenier, the publisher of the page")
        pairs = spec_pairs(html)
        self._keep_unread(rec, pairs, category)
        notes += self._mass_with_unit(rec, pairs, category)
        if category == "fibre_kit":
            notes += self._fibre_fields(rec, pairs)
        if category == "antenna":
            notes += self._antenna_fields(rec, title)
        gtin = page_gtin(ld, pairs)
        if gtin and "gtin" not in rec.fields:
            rec.fields["gtin"] = gtin[0]
            rec.field_derivation["gtin"] = Derivation.PARSED_HTML
            rec.unmapped.pop("UPC (GTIN)", None)
            notes.append(f"gtin {gtin[0]} from {gtin[1]}")
        if pairs.get("SKU", "").strip().upper() == mpn:
            rec.unmapped.pop("SKU", None)  # the SKU is the MPN
        rec.notes += notes
        self._keep_model_fields(rec)
        missing = [f for f in REQUIRED_FIELDS.get(Category(category), ["mass_g"]) if f not in rec.fields]
        if missing:
            rec.notes.append(f"required fields the page does not print: {', '.join(missing)}")
        if category == "fibre_kit" and not any(rec.fields.get(f) for f in INTERFACE_FIELDS):
            rec.notes.append("the page names no video or control interface: video_in, control_out, ground_video_out and ground_control_in stay empty")
        why = self._schema_refuses(rec)
        if why:
            rec.notes.append(f"{HELD_PREFIX}{why}")
        return rec

    @staticmethod
    def _keep_unread(rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """A printed pair the normaliser maps to a field but cannot read goes back among the unmapped pairs, so the record's notes
        still carry it: 'Dimensions: 101 mm diameter × 355 mm height' and 'Size: 77mm x 17mm' give two figures where a size needs
        three (the normaliser keeps such a pair raw itself; this keeps any it would drop). Nothing is read from them."""
        for k, v in pairs.items():
            if k in rec.unmapped or canonical_key(k, category) is None:
                continue
            if normalise_record({k: v}, category) == ({}, {}):
                rec.unmapped[k] = v

    @staticmethod
    def _mass_with_unit(rec: CandidateRecord, pairs: dict[str, str], category: str) -> list[str]:
        """The weight the normaliser read, read again by this adapter's reader: the last weight key it read (it keeps the last; a weight
        line it leaves raw, such as one cell's 'Weight: 45g (Per Cell)' beside a NAV pack's 'WEIGHT: 205g', is passed over), converted
        by the printed unit, a thousands separator read ('1,250 g' is 1,250 g, as the normaliser reads it too). A value without a unit
        stays as the engine read it, and so does one both read alike ('0.95kg' is 950 g to both)."""
        key = next((k for k in reversed(list(pairs)) if canonical_key(k, category) == "mass_g" and k not in rec.unmapped and number(pairs[k]) is not None), None)
        if key is None or "mass_g" not in rec.fields:
            return []
        g = grams(pairs[key])
        if g is None or abs(g - rec.fields["mass_g"]) < 1e-9:
            return []
        old, rec.fields["mass_g"] = rec.fields["mass_g"], g
        rec.field_derivation["mass_g"] = Derivation.PARSED_HTML
        return [f"mass_g {g:g} g from '{key}: {pairs[key]}', converted by its unit (the normaliser read {old:g})"]

    @staticmethod
    def _fibre_fields(rec: CandidateRecord, pairs: dict[str, str]) -> list[str]:
        said: list[str] = []
        notes: list[str] = []
        length_key = next((k for k in pairs if FIBRE_LENGTH_KEY.match(k)), None)
        if length_key is not None:
            m = metres(pairs[length_key])
            if m is not None:
                rec.fields["length_m"] = m
                rec.field_derivation["length_m"] = Derivation.PARSED_HTML
                rec.unmapped.pop(length_key, None)
                said.append(f"length_m {m:g} ('{length_key}: {pairs[length_key]}')")
            else:
                notes.append(f"'{length_key}: {pairs[length_key]}' states no length with a unit: length_m left out")
        weight_key = next((k for k in pairs if SPOOL_WEIGHT_KEY.match(k)), None)
        g = grams(pairs[weight_key]) if weight_key is not None else None
        if weight_key is not None and g is not None:
            rec.fields["spool_mass_g"] = g
            rec.field_derivation["spool_mass_g"] = Derivation.PARSED_HTML
            said.append(f"spool_mass_g {g:g} ('{weight_key}: {pairs[weight_key]}', the canister with its fibre)")
        elif weight_key is not None:
            notes.append(f"'{weight_key}: {pairs[weight_key]}' states no mass with a unit: spool_mass_g left out")
        diameter_key = next((k for k in pairs if FIBRE_DIAMETER_KEY.match(k)), None)
        d = millimetres(pairs[diameter_key]) if diameter_key is not None else None
        if diameter_key is not None and d is not None:  # the fibre's printed diameter; its mass per metre needs a sourced density (PHY-018)
            rec.fields["fibre_diameter_mm"] = d
            rec.field_derivation["fibre_diameter_mm"] = Derivation.PARSED_HTML
            rec.unmapped.pop(diameter_key, None)
            said.append(f"fibre_diameter_mm {d:g} ('{diameter_key}: {pairs[diameter_key]}')")
        elif diameter_key is not None:
            notes.append(f"'{diameter_key}: {pairs[diameter_key]}' states no diameter in mm: fibre_diameter_mm left out")
        if said:
            notes.insert(0, "fibre fields read from Lumenier's labels: " + "; ".join(said))
        return notes

    @staticmethod
    def _antenna_fields(rec: CandidateRecord, title: str | None) -> list[str]:
        said: list[str] = []
        band = band_mhz(title)
        if band is not None and "band_mhz" not in rec.fields:
            rec.fields["band_mhz"] = band
            rec.field_derivation["band_mhz"] = Derivation.PARSED_HTML
            said.append(f"band_mhz {band:g}")
        pol = polarisation(title)
        if pol is not None and "polarisation" not in rec.fields:
            rec.fields["polarisation"] = pol
            rec.field_derivation["polarisation"] = Derivation.PARSED_HTML
            said.append(f"polarisation {pol}")
        if said:
            return [f"{' and '.join(said)} from the title Lumenier names the antenna by ('{title}')"]
        return []

    @staticmethod
    def _keep_model_fields(rec: CandidateRecord) -> None:
        """Leave out, with a note, the fields the record's category has no field for."""
        allowed = model_fields(rec.category)
        dropped = {k: v for k, v in rec.fields.items() if k not in allowed}
        for k in dropped:
            rec.fields.pop(k)
            rec.field_derivation.pop(k, None)
            rec.field_derived_from.pop(k, None)
            rec.field_note.pop(k, None)
        if dropped:
            rec.notes.append(f"left out, not fields of a {rec.category}: " + ", ".join(f"{k} {v}" for k, v in dropped.items()))

    @staticmethod
    def _schema_refuses(rec: CandidateRecord) -> str | None:
        """Why the category's schema cannot hold the record (promote would refuse it), or None."""
        try:
            parse_component(rec.to_component_dict())
        except ValidationError as e:
            missing = [".".join(str(p) for p in err["loc"]) for err in e.errors() if err["type"] == "missing"]
            other = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors() if err["type"] != "missing"]
            parts = ([f"needs {', '.join(missing)}, which the page does not give"] if missing else []) + other
            return f"the {rec.category} schema cannot hold the record: {'; '.join(parts)}"
        return None


LUMENIER = register(LumenierAdapter(
    name="lumenier", hosts=("lumenier.com",), publisher="Lumenier", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=SEEDS, file_hosts=("cdn.shopify.com",),
    product_url_patterns=(r"lumenier\.com/products/[a-z0-9][a-z0-9-]*/?$",), brand=BRAND, status="built",
    extra={"platform_detail": "Shopify Hydrogen storefront on Oxygen",
           "store_vendor": "General: filed under Lumenier on the fibre-optic line only, which the store presents as its own; held on any other product",
           "sitemap_cap": "250 products (the Storefront API page maximum)", "pagination": "collection 'Load more' cursor links not followed"},
    note="terms silent (Terms and Conditions of Lumenier Holdco, LLC say nothing on automated access or copying), robots allowed, licence unknown (no grant; "
         "'All Rights Reserved') (read 2026-11-07); "
         f"{len(SEEDS)} seeds: the sitemap (250 products, none a motor, frame or fibre product) and the shop menu's part collections (first page each); "
         "spec lists the engine's spec_pairs reads; fibre length and spool mass, antenna band and polarisation, weights with their unit and the GTIN read here; "
         "the store's 'General' vendor filed under Lumenier on the fibre-optic line only; other makers' pages and linked PDFs held"))

ADAPTERS = (LUMENIER,)
