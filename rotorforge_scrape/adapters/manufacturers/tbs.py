"""Team BlackSheep (TBS): team-blacksheep.com, the publisher's own store, a custom PHP storefront behind Cloudflare that answered
a plain client without a challenge on 2026-11-07.

Terms and robots (register row, read 2026-11-07). No terms of use are published: the footer links a retailers map, the privacy
policy and 'Legal Information / Impressum' (/about), which names the companies (the Singapore headquarters, Blacksheep Avionics
Co Ltd in Hong Kong, Conceptos Pirker GmbH in Austria) and the support desk and says nothing about automated access or copying;
the footer adds '© 2026 TEAM BLACKSHEEP. All Rights Reserved.' Terms silent: read at the robots pacing. robots.txt bars only
/shipped-yet*, /rinvoice.php* and /invoice.php* and names no sitemap. No page states a licence: the licence is unknown, on the
register row and here.

Discovery. The shop lists a category's products on one page, /shop/cat:<slug> (no pagination on 2026-11-07), as cards whose bold
title is the product's name. Every page carries two category menus: the sidebar tree (159 categories on 2026-11-07) and the
slide-out CATEGORIES menu (155), which names 24 categories the sidebar leaves out (VTX 1G3 and 2G4, batteries 3S, 5S and 7S+,
motors 08XX, 11XX, 16XX and brushed, cameras 21-22mm, 26mm and whoop, among others). `LISTING_CATEGORY` decides every category
of both menus: a catalogue category, or None for complete aircraft, accessories, TX modules, video receivers, OSD boards, brushed
motors (the engine's motor model is brushless), tools, wings, swag, lessons and pages that mix several kinds. `SEEDS` are the
listing pages of one catalogue category: the leaves where the menus have them, the parent page where the products sit there
(radio handsets, goggles, screens). `index_entries` files each card with the listing's category, its title and the MPN. TBS
also sells other brands (VAS, IB Crazy, ORT, ETHIX, HNY Tech): a card whose title is not TBS's own ('TBS ...')
is a reseller copy, not a source (DECISIONS.md §6), and is not filed. Neither is a TBS accessory (`ACCESSORY_WORDS`,
`ACCESSORY_PHRASES`) or a set of parts: a title that states more than one piece ('(RHCP 2pcs)', 'set of 4', 'pair'), read by the
listing layer's `units_from_text`, the reading that gives a listing its unit count, names a set, and a set is never one
catalogue part (the saved antenna listing has five TBS two-piece sets). A propeller pack is no exception: the schema's
`units_per_pack` would carry its count, and no TBS propeller page is saved to read it from.

Category check. A product page marks its own shop category in its sidebar tree: the `category active` entries, from the top
down (the four saved product pages: RC Link > Receivers > 868/915, FPV Equipment > VTX > 5G8, FPV Equipment > Antennas > 5G8 >
Omni Directional, RC Link > Radio; the receiver, the VTX and the Tango 2 were each fetched right after a page that marks another
shop category or none, so the chain is the product's, not the visit's). `parse_specs` maps the last entry through
`LISTING_CATEGORY` and holds the record when that category is not the listing's, holds no catalogue part of one kind, is not
decided here, or is not marked: every filed record's category is the one its listing and its own page give.

Naming. The MPN is TBS's product name in its own title: the 'TBS' prefix, the marketing tail after ' - ' and a trailing sale tag
dropped ('TBS Crossfire Nano Rx - FPV LONG RANGE DRONE RECEIVER' -> 'CROSSFIRE NANO RX'). The brand is 'Team BlackSheep', the name
the pages sign with. The JSON-LD 'sku' is the GTIN, not a part number, and is filed as `gtin`.

Parsing. A product page carries a JSON-LD Product (name, gtin13, price, availability), TBS's category path in a hidden #cat_path
div, and a 'Specifications' list or two-column table that the engine's `spec_pairs` reads. The engine's normaliser types weight,
size and connector; it has no reader for the link fields, so `link_fields` reads them from the same pairs under the labels TBS
prints (`LINK_LABELS`), each value as printed or converted by its unit only. TBS names one link two ways: 'Signal format: CRSF' on
its Crossfire receivers and 'RC System: TBS Crossfire' on the Tango 2, whose page also says 'TBS Crossfire built-in'; both are
filed as CRSF (`LINK_NAMES`), so the engine's receiver-to-handset rule compares like with like.

A bound is no value. A figure printed with a sign or words that place the value above or below it ('500+ mW', '500mW+', 'over
500mW', 'at least', '12 or more', '>' put it above; 'up to 1W', 'max 13V', '800 mW (max)', 'under', '<', '≤' put it at or below;
`bound_span`) is not filed: the field it would fill is left out with a note quoting the line, and the line stays among the unmapped
pairs as printed. The output power is the highest figure, read only when that figure is printed plain ('PIT (<0.1mW) / 25 / 200 /
800 mW' gives 800); the Unify Pro32 Nano prints 'Output Power: 25 / 100 / 400 / 500+ mW', a top setting above 500 mW, a figure the
page does not print, so its record has no `power_mw_max`. A power figure written with a comma inside it ('1,200mW') is not read
either: the comma may separate thousands or decimals. A '+' between two figures joins them ('2.4GHz + 5.8GHz') and is no bound.

Frequencies are read, never chosen. A value under a band label (`BAND_LABELS`), or in the product's name (the title, the JSON-LD
Product name), is a band when it prints one figure or a list with a unit ('2.4GHz', '868/915MHz') and the limits of a range when
it prints two figures joined by a dash ('5500-6000MHz'); 'Frequency Min' and 'Frequency Max' (`LIMIT_LABELS`) are limits.
`band_mhz` is the one band the page prints, inside every limit it prints (the Triumph Pro's JSON-LD name prints '5.8 Ghz': 5800,
within 'Frequency range: 5500-6000MHz'). A page that prints no band but names one in TBS's notation in its title, product name
or category path ('5G8' is 5.8 GHz) gets that band with derivation `computed`, never `parsed_html`, and only inside the limits
it prints (the Unify Pro32 Nano: 5800, within 5658 and 5945 MHz). A page that prints several bands, only limits, or a named band
outside its limits gets no `band_mhz`: the Crossfire Nano RX prints 'Frequency Min: 868 MHz' and 'Frequency Max: 915 MHz' and no
single band. A radio handset's `bands_mhz` are the bands it prints, never limits. A frequency line that prints a figure with no
unit after it ('1,200MHz', '2.4GHz (CH1-CH8)') or a frequency as a bound ('up to 6GHz', '5.8GHz and above') is not read, nor is a
name that prints a frequency as a bound; while the page prints a frequency the adapter does not read, no `band_mhz` or
`bands_mhz` is filed, printed or computed, because that frequency could contradict it.

A weight printed as a range ('Weight: 2-3g', the Triumph Pro) is filed at its upper figure when the range is in grams, with a
note: the engine's normaliser files no figure of a range, and the light end would understate the aircraft's mass; a range in no
unit or another unit leaves the mass out, and so does a weight printed as a bound ('3g+', '<1g', 'up to 10 g'), whose figure the
normaliser files without the bound. A field the category's model does not have is left out with a note (a receiver's 'Input
Voltage Min/Max' names no cell count and stays raw), and every record notes the required fields it could not read from the page.
A record that lacks a field its category's model cannot be built without (a receiver's `band_mhz`, a frame's arms, a stack's
nested flight controller and ESC) is held, because written as a candidate it would stop promote; so is a page whose title is not
TBS's own or names an accessory or a set."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from html import unescape
from typing import get_args
from urllib.parse import urljoin

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key, number
from rotorforge_engine.schema.components import CATEGORY_MODEL, REQUIRED_FIELDS, Category, ComponentBase
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from ...listings.variants import units_from_text
from ...platforms import jsonld_products, opengraph
from .. import register
from ..base import SourceAdapter

SHOP = "https://www.team-blacksheep.com/shop/cat:"

_FRAMES = ("frames-whoops", "frames-micro-23-frame", "frames-4-frame", "frames-5-frame", "frames-6-frame", "frames-7-frame", "frames-9-frame",
           "frames-10-frame", "frames-11-frame", "frames-xclass")
_ANTENNAS = ("fpv-equipment-antennas-1g3", "fpv-equipment-antennas-2g4", "fpv-equipment-antennas-5g8", "fpv-equipment-antennas-5g8-omni-directional",
             "fpv-equipment-antennas-5g8-directional", "rc-link-antennas", "rc-link-antennas-433", "rc-link-antennas-2g4", "rc-link-antennas-868915")
_PROPS = ("props", "props-sub-2-props", "props-2-props", "props-2pt5-props", *(f"props-{n}-props" for n in range(3, 18)))
_MOTORS = (*(f"motors-{n:02d}xx" for n in (8, 10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 23, 24, 25, 28, 30, 31, 32, 43, 45)), "motors-xclass")
_BATTERIES = tuple(f"battery-{n}s" for n in range(1, 8))  # 1S to 7S+
_CAMERAS = tuple(f"fpv-equipment-fpv-cameras-{size}" for size in ("14mm", "19mm", "2122mm", "26mm", "whoop"))
_VTX = ("fpv-equipment-vtx", "fpv-equipment-vtx-1g3", "fpv-equipment-vtx-2g4", "fpv-equipment-vtx-5g8")
_NOT_PARTS = (
    "ready-to-fly", "ready-to-fly-race", "ready-to-fly-race-micro", "ready-to-fly-race-miniquad", "ready-to-fly-freestyle", "ready-to-fly-whoops", "new", "bundles",
    "ready-to-fly-cinematic", "ready-to-fly-long-range", "ready-to-fly-whoops-brushed", "ready-to-fly-whoops-brushless",
    "frames", "frames-frame-parts", "frames-frame-parts-source-one", "frames-frame-parts-source-two", "frames-frame-parts-source-v", "frames-frame-parts-source-x",
    "frames-frame-parts-source-podracer", "frames-frame-parts-oblivion", "frames-frame-parts-source-micro",
    "electronics", "electronics-pdb-osd-bec", "electronics-leds", "electronics-mounting-boards", "electronics-capacitors", "electronics-hd-camera",
    "electronics-hd-camera-accessories", "electronics-misc",
    "fpv-equipment", "fpv-equipment-vrx", "fpv-equipment-vrx-1g3", "fpv-equipment-vrx-2g4", "fpv-equipment-vrx-5g8", "fpv-equipment-hdsys", "fpv-equipment-osd",
    "fpv-equipment-goggles-accessories", "fpv-equipment-goggles-batteries", "fpv-equipment-screens-accessories", "fpv-equipment-screens-batteries",
    "fpv-equipment-antennas", "fpv-equipment-antennas-adapters-filters", "fpv-equipment-fpv-cameras", "fpv-equipment-fpv-cameras-camera-parts",
    "rc-link", "rc-link-radio-accessories", "rc-link-tx-modules", "rc-link-tx-modules-2g4", "rc-link-tx-moduldes-868915", "rc-link-tx-moduldes-accessories",
    "rc-link-receivers", "rc-link-receivers-accessories", "cat_crossfire", "tbs-crossfire-radio-transmitter", "cat_tracer",
    "battery", "battery-chargers-and-accessories", "battery-straps-and-pads", "motors", "motors-accessories", "motors-brushed",
    "wings", "wings-kits", "wings-pnp", "wings-electronics", "wings-motors", "wings-servos", "wings-props", "wings-accessories", "wings-spare-parts",
    "wings-spare-parts-tbs-caipirinha-2", "wings-body",
    "hardware-and-tools", "hardware-and-tools-soldering", "hardware-and-tools-screw-drivers", "hardware-and-tools-screws", "hardware-and-tools-ndfilter",
    "hardware-and-tools-straps", "hardware-and-tools-prop-tools", "hardware-and-tools-shrink-tubes", "hardware-and-tools-plugs-cables",
    "hardware-and-tools-awg-cables", "hardware-and-tools-adhesive", "hardware-and-tools-race-track-equipment", "hardware-and-tools-misc",
    "software", "swag", "swag-stickers", "swag-tshirts", "swag-hoodie", "swag-hats", "swag-bags", "swag-other", "ethix", "hny-tech", "clearance", "cat_lessons",
)
# every category of the shop's two menus on 2026-11-07 (the saved listing: the sidebar tree and the slide-out CATEGORIES menu), decided:
# the catalogue category its products are, or None
LISTING_CATEGORY: dict[str, str | None] = {
    **dict.fromkeys(_FRAMES, "frame"),
    "electronics-flight-controllers-fc": "flight_controller", "electronics-electronic-speed-controllers-esc": "esc",
    "electronics-stacks": "stack", "electronics-aioinone": "stack", "electronics-gps": "gps",
    **dict.fromkeys(_VTX, "vtx"), "fpv-equipment-goggles": "goggles", "fpv-equipment-screens": "goggles",
    **dict.fromkeys(_ANTENNAS, "antenna"),
    **dict.fromkeys(_CAMERAS, "camera"),
    "rc-link-radio": "radio", "rc-link-receivers-2g4": "receiver", "rc-link-receivers-868915": "receiver", "tbs-crossfire-radio-receivers": "receiver",
    **dict.fromkeys(_PROPS, "propeller"),
    **dict.fromkeys(_BATTERIES, "battery"),
    **dict.fromkeys(_MOTORS, "motor"),
    **dict.fromkeys(_NOT_PARTS, None),
}
# parents of one catalogue category whose leaves are seeded: reading both would fetch every product twice
PARENTS_OF_SEEDED_LEAVES = frozenset({"fpv-equipment-vtx", "fpv-equipment-antennas-5g8", "rc-link-antennas", "props"})
SEEDS: tuple[str, ...] = tuple(SHOP + slug for slug, cat in LISTING_CATEGORY.items() if cat and slug not in PARENTS_OF_SEEDED_LEAVES)

# words in a TBS title that make it an accessory or a collection of parts, never one catalogue part (the saved listing has the two
# antenna packs; the Tango 2 page links its strap mount, skins and SMA mod; the home page the Unify pigtail). A title that states a
# piece count is a set (`is_set`).
ACCESSORY_WORDS = frozenset({"pigtail", "adapter", "strap", "mount", "skin", "sticker", "spare", "replacement", "case", "bag", "bundle"})
ACCESSORY_PHRASES = ("antenna pack",)
SALE_TAGS = frozenset({"BLOWOUT", "CLEARANCE"})

# schema field <- the labels TBS prints it under on the saved pages (lower case); only fields of the record's category are read
LINK_LABELS: dict[str, tuple[str, ...]] = {
    "protocol": ("signal format", "rc system"),  # receivers 'Signal format: CRSF'; the Tango 2 'RC System: TBS Crossfire'
    "output_protocol": ("output formats",),
    "system": ("video system",),
    "antenna_connector": ("antenna connector",),
    "power_mw_max": ("output power",),
    "input_v_min": ("min input voltage",),
    "input_v_max": ("max input voltage",),
    "polarisation": ("polarization",),
    "channels": ("max channels",),
}
# frequency labels: a value under a band label prints bands (one figure or a list) or the limits of a range (two figures and a dash);
# a min or max label prints one limit (the Crossfire Nano RX 'Frequency Min' / 'Frequency Max', the Unify 'Min/Max Frequency Band')
BAND_LABELS = ("frequency bands", "frequency band", "frequency range", "frequency")
LIMIT_LABELS: dict[str, str] = {"frequency min": "min", "min frequency band": "min", "min frequency": "min",
                                "frequency max": "max", "max frequency band": "max", "max frequency": "max"}
LINK_NAMES = {"crsf": "CRSF", "tbs crossfire": "CRSF"}  # TBS's two names of the Crossfire link (see the module docstring)
BAND_NAME = re.compile(r"(?<![A-Za-z0-9.])([1-9])G([0-9])(?![A-Za-z0-9])")  # TBS's band notation: 1G3, 2G4, 5G8
# figures with the frequency unit printed after them: a list ('868/915', '868, 915') or a range ('5500-6000') takes the unit printed
# after its last figure; a comma joins a list only before a space ('1,200' and '5,8' are no list), and a figure right after a letter,
# a dot or a comma starts no run ('Pro32', 'V1.1')
FREQUENCY_RUN = re.compile(r"(?<![\w.,])(\d+(?:\.\d+)?(?:\s*(?:/|,(?=\s)|-|–|~|\bto\b|\band\b)\s*\d+(?:\.\d+)?)*)\s*(ghz|mhz)\b", re.I)
LIST_SEP = re.compile(r"\s*(?:/|,(?=\s)|\band\b)\s*")
RANGE_SEP = re.compile(r"\s*(?:-|–|~|\bto\b)\s*")
WEIGHT_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:g\s*)?(?:-|–|~|\bto\b)\s*(\d+(?:\.\d+)?)\s*([a-z]+)?", re.I)  # 'Weight: 2-3g' (the Triumph Pro)
# a bound printed with a figure (the module docstring): a sign or words right before it ('up to 1W', 'max. 800mW', 'over 500mW',
# '> 500 mW', 'at least 500mW', '≤1W') or right after it, past its unit ('500+ mW', '500mW+', '500 mW or more', '800 mW (max)',
# '12 and up'); a '+' with a figure after it joins two figures ('2.4GHz + 5.8GHz') and is no bound
BOUND_BEFORE = re.compile(r"(?:\b(?:up\s*to|max(?:imum)?|min(?:imum)?|over|above|under|below|beyond|at\s+(?:least|most)|"
                          r"(?:no\s+)?(?:more|less|greater|fewer|higher|lower)\s+than)\b[.:]?|[<>≤≥]=?)\s*$", re.I)
BOUND_AFTER = re.compile(r"\s*(?:[^\W\d_]+\.?\s*)??(?:\+(?!\s*\d)|(?P<open>\()?\s*(?:or\s+(?:more|less|higher|lower|greater|above|below|over|under)|"
                         r"and\s+(?:up|above|over|more|higher|below|under|less|lower)|max(?:imum)?|min(?:imum)?)\b\.?(?(open)\s*\)))", re.I)
UNIT_AFTER = re.compile(r"\s?(?!(?:x|to|and|or)\b)[^\W\d_]+\b", re.I)  # the unit after a bound or a figure, for the note: '500+ mW', 'up to 1W'
FIGURE = re.compile(r"\d+(?:\.\d+)?")
POWER_FIGURE = re.compile(r"(\d+(?:[.,]\d+)*)\s*\+?\s*(mw|w)?\b", re.I)  # a figure with the comma or dots inside it kept ('1,200mW'), its unit if printed

CARD = re.compile(r'<a href="(/products/[^"]+)"[^>]*>\s*<img\b[^>]*>\s*<p>\s*<b>(.*?)</b>', re.S | re.I)
TITLE_H1 = re.compile(r'<h1 class="category-header[^"]*">(.*?)</h1>', re.S | re.I)
CAT_PATH = re.compile(r'<div id="cat_path"[^>]*>([^<]*)</div>', re.I)
ACTIVE_CATEGORY = re.compile(r'<li class="category active[^"]*"[^>]*>\s*<a href="/shop/cat:([A-Za-z0-9_-]+)"[^>]*>([^<]*)</a>', re.I)
LISTING_SLUG = re.compile(r"/shop/cat:([A-Za-z0-9_-]+)")
NESTED_MODELS = frozenset({Category.STACK.value, Category.POWERTRAIN.value})  # their models nest an FC and an ESC; the flat fields stay as read


def clean(text: str) -> str:
    """Markup and entities out, whitespace collapsed: '<b>TBS Oblivion Dog&#39;s Rocket</b>' -> "TBS Oblivion Dog's Rocket"."""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def tbs_name(title: str | None) -> str | None:
    """TBS's product name in its own title, upper case; None when the title is not TBS's ('VAS ...', 'IB Crazy ...').
    Assumes TBS titles its own products 'TBS <name>[ - <marketing tail>]', with a sale tag at the end at times."""
    if not title:
        return None
    m = re.match(r"(?i)^TBS\s+(.+)$", clean(title))
    if not m:
        return None
    words = m.group(1).split(" | ")[0].split(" - ")[0].split()  # ' | Team BlackSheep' ends the Open Graph and JSON-LD names
    while words and words[-1].upper() in SALE_TAGS:
        words.pop()
    return " ".join(words).upper() or None


def is_accessory(title: str) -> bool:
    low = clean(title).lower()
    return any(p in low for p in ACCESSORY_PHRASES) or bool(ACCESSORY_WORDS.intersection(re.findall(r"[a-z]+", low)))


def pieces(title: str) -> tuple[int, str | None]:
    """(pieces, the words that say so) a title states, read as the listing layer reads a listing's units: 'TBS Triumph SMA (RHCP 2pcs)'
    -> (2, '2pcs'); (1, None) when it states no count."""
    return units_from_text(clean(title))


def is_set(title: str) -> bool:
    """A title that states more than one piece names a set of parts, never one catalogue part."""
    return pieces(title)[0] > 1


def listing_slug(url: str | None) -> str | None:
    m = LISTING_SLUG.search(url or "")
    return m.group(1) if m else None


def model_fields(category: str) -> set[str]:
    return set(CATEGORY_MODEL[Category(category)].model_fields)


def model_required(category: str) -> list[str]:
    """The fields the category's model cannot be built without (no default), beside the identity fields every record carries:
    a receiver's protocol and band_mhz, a frame's arms, wheelbase_mm and max_prop_in, a stack's fc and esc."""
    return [k for k, f in CATEGORY_MODEL[Category(category)].model_fields.items() if f.is_required() and k not in ComponentBase.model_fields]


def literals(category: str, field: str) -> tuple[str, ...]:
    """The values a Literal field of the category's model allows ('analog', 'dji', ... for a VTX's system); () when it is no Literal."""
    info = CATEGORY_MODEL[Category(category)].model_fields.get(field)
    return tuple(a for a in get_args(info.annotation) if isinstance(a, str)) if info is not None else ()


def bound_span(raw: str, start: int, end: int) -> tuple[int, int] | None:
    """The span of the figure at raw[start:end] together with the bound printed around it and the unit after them ('500+ mW' in
    '25 / 100 / 400 / 500+ mW', 'up to 1W' in '25/200/800mW (up to 1W)'); None for a figure printed plain. Assumes the bound stands
    right before the figure or right after it and its unit (`BOUND_BEFORE`, `BOUND_AFTER`)."""
    before = BOUND_BEFORE.search(raw, 0, start)
    after = BOUND_AFTER.match(raw, end)
    if before is None and after is None:
        return None
    lo, hi = (before.start() if before else start), (after.end() if after else end)
    unit = UNIT_AFTER.match(raw, hi)
    return lo, unit.end() if unit else hi


def figure_bound(raw: str) -> str | None:
    """The first figure a value prints with a bound, as printed ('3g+' in '3g+', '<1g'); None when every figure is plain."""
    for m in FIGURE.finditer(raw):
        span = bound_span(raw, m.start(), m.end())
        if span is not None:
            return raw[span[0]:span[1]].strip()
    return None


def frequency_bound(raw: str) -> str | None:
    """The first frequency a text prints with a bound, as printed ('up to 6GHz', '5.8GHz and above'); None when it prints none."""
    for m in FREQUENCY_RUN.finditer(raw):
        span = bound_span(raw, m.start(), m.end())
        if span is not None:
            return raw[span[0]:span[1]].strip()
    return None


def one_figure(raw: str) -> re.Match[str] | None:
    """The one figure a value prints; None when it prints none or several ('5-13V')."""
    found = list(FIGURE.finditer(raw))
    return found[0] if len(found) == 1 else None


def printed_frequencies(raw: str) -> tuple[list[float], list[tuple[float, float]]]:
    """(bands, ranges) a text prints with a unit, in MHz, each figure in the unit printed after it or after the figures that follow
    it: one figure or each figure of a list is a band ('868/915MHz' -> [868, 915], 'FPV Drone 5.8 Ghz Antennas' -> [5800]); two
    figures joined by a dash, a tilde or 'to' are the limits of a range ('5500-6000MHz' -> (5500, 6000)). A figure with no unit
    after it is no frequency ('5G8 V1.1', '5600-6000')."""
    bands: list[float] = []
    ranges: list[tuple[float, float]] = []
    for run, unit in FREQUENCY_RUN.findall(raw):
        scale = 1000.0 if unit.lower() == "ghz" else 1.0
        for piece in LIST_SEP.split(run):
            figs = [round(float(x) * scale, 3) for x in RANGE_SEP.split(piece) if x]
            if RANGE_SEP.search(piece):
                if len(figs) == 2:
                    ranges.append((min(figs), max(figs)))
            else:
                bands += figs
    return bands, ranges


def stray_figures(raw: str) -> bool:
    """True when a value prints a figure outside its frequencies ('1,200MHz', '2.4GHz (CH1-CH8)'): which figures the unit governs is
    then not printed, so a frequency label's value is not read."""
    return bool(re.search(r"\d", FREQUENCY_RUN.sub(" ", raw)))


def named_band(names: dict[str, str]) -> tuple[float, str, list[str]] | None:
    """(MHz, token, where) for the one band TBS names the part by in its notation across `names` ('5G8' -> 5800, in the title and the
    category path); None for none or several."""
    found: dict[float, tuple[str, list[str]]] = {}
    for where, text in names.items():
        for a, b in BAND_NAME.findall(text):
            token, places = found.setdefault(float(int(a) * 1000 + int(b) * 100), (f"{a}G{b}", []))
            if where not in places:
                places.append(where)
    if len(found) != 1:
        return None
    mhz, (token, places) = next(iter(found.items()))
    return mhz, token, places


Reading = tuple[object | None, str | None]  # (the value; or None, with the reason when the value prints one)


def _text(raw: str, category: str) -> Reading:
    return raw.strip() or None, None


def _protocol(raw: str, category: str) -> Reading:
    t = raw.strip()
    return LINK_NAMES.get(t.lower(), t) or None, None


def _system(raw: str, category: str) -> Reading:
    s = raw.strip().lower()
    return (s if s in literals(category, "system") else None), None


def _power_mw(raw: str, category: str) -> Reading:
    """The highest output power printed, in mW, each figure in the unit printed after it or after the figures that follow it:
    '25/200/800mW' -> 800, '1W' -> 1000, '25mW / 1.2W' -> 1200; None when no unit is printed. None, with the reason, when the
    highest figure is printed as a bound ('25 / 100 / 400 / 500+ mW': the top setting is above 500 mW, a figure the page does not
    print; 'up to 1W') or a figure carries a comma inside it ('1,200mW': thousands or decimals)."""
    values: list[tuple[float, re.Match[str]]] = []
    unit = ""
    for m in reversed(list(POWER_FIGURE.finditer(raw))):
        unit = (m.group(2) or "").lower() or unit
        if not unit:
            continue
        if "," in m.group(1) or m.group(1).count(".") > 1:
            return None, f"prints '{m.group(1)}', a figure with a comma, which may separate thousands or decimals"
        values.append((float(m.group(1)) * (1000.0 if unit == "w" else 1.0), m))
    if not values:
        return None, None
    top = max(v for v, _ in values)
    for value, m in values:
        span = bound_span(raw, m.start(1), m.end(1)) if value == top else None
        if span is not None:
            return None, f"prints its highest figure as a bound ('{raw[span[0]:span[1]].strip()}'), not a value"
    return top, None


def _bound_note(raw: str, m: re.Match[str]) -> str | None:
    span = bound_span(raw, m.start(), m.end())
    return f"prints its figure as a bound ('{raw[span[0]:span[1]].strip()}'), not a value" if span else None


def _volts(raw: str, category: str) -> Reading:
    """The one figure of a voltage printed with its V; None, with the reason, when that figure is printed as a bound ('up to 13V')."""
    m = one_figure(raw)
    if m is None or not re.search(r"\d\s*v\b", raw, re.I):
        return None, None
    why = _bound_note(raw, m)
    return (None, why) if why else (float(m.group()), None)


def _count(raw: str, category: str) -> Reading:
    """The one whole figure of a count; None, with the reason, when that figure is printed as a bound ('16 or more')."""
    m = one_figure(raw)
    if m is None or not float(m.group()).is_integer():
        return None, None
    why = _bound_note(raw, m)
    return (None, why) if why else (int(float(m.group())), None)


READERS: dict[str, Callable[[str, str], Reading]] = {"protocol": _protocol, "output_protocol": _text, "system": _system, "antenna_connector": _text,
                                                      "power_mw_max": _power_mw, "input_v_min": _volts, "input_v_max": _volts, "polarisation": _text, "channels": _count}


def _label(key: str) -> str:
    return re.sub(r"\s+", " ", key.strip().lower().rstrip(":")).strip()


def _mhz(values: Iterable[float]) -> str:
    return ", ".join(f"{v:g}" for v in values)


def _a(word: str) -> str:
    return ("an " if word[:1] in "aeiou" else "a ") + word


def _series(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def link_fields(pairs: dict[str, str], category: str, names: dict[str, str] | None = None) -> tuple[dict, list[str], list[str], set[str]]:
    """(fields, the keys whose values they encode, notes, the fields computed rather than printed) for the link fields a TBS page
    prints under `LINK_LABELS`, `BAND_LABELS` and `LIMIT_LABELS`, for the fields the category's model has. `names` are the part's
    names on the page by where they stand ('the title', 'the product name', 'the category path'): the title and the product name may
    print a band, and all three may name one in TBS's notation. Assumes the values as printed: one that yields nothing for its field,
    or prints its figure as a bound, is noted and left out, and a band is read, or computed from TBS's band name inside the printed
    limits, never chosen, and never filed while a frequency the page prints is not read."""
    names = names or {}
    allowed = model_fields(category)
    by_label = {_label(k): (k, v) for k, v in pairs.items()}
    fields: dict = {}
    read: list[str] = []
    said: list[str] = []
    notes: list[str] = []
    computed: set[str] = set()
    for field, labels in LINK_LABELS.items():
        hit = next((by_label[label] for label in labels if field in allowed and label in by_label), None)
        if hit is None:
            continue
        key, raw = hit
        value, why = READERS[field](raw, category)
        if value is None:
            notes.append(f"{field} left out: '{key}: {raw}' {why}" if why else f"'{key}: {raw}' gives no {field}: left out")
            continue
        fields[field] = value
        read.append(key)
        said.append(f"{field} {value} ('{key}: {raw}')")

    bands: list[tuple[float, str, str | None]] = []  # (MHz, where it is printed, the spec key or None for a name)
    limits: list[tuple[float, float]] = []
    limit_text: list[str] = []
    frequency_values: list[tuple[str, str, str]] = []  # (label, key, value) of the frequency lines a figure of which is read
    unread: list[str] = []  # the frequency lines and names that print a frequency this adapter does not read
    wants_band = bool({"band_mhz", "bands_mhz"} & allowed)
    for label in (*BAND_LABELS, *LIMIT_LABELS):
        if label in by_label and wants_band:
            key, raw = by_label[label]
            bound = frequency_bound(raw)
            if stray_figures(raw):
                notes.append(f"'{key}: {raw}' prints figures with no frequency unit after them: not read")
            elif bound is not None:
                notes.append(f"'{key}: {raw}' prints a frequency as a bound ('{bound}'): not read")
            else:
                frequency_values.append((label, key, raw))
                continue
            unread.append(f"'{key}: {raw}'")
    for label, key, raw in frequency_values:
        if label in BAND_LABELS:
            b, r = printed_frequencies(raw)
            bands += [(f, f"'{key}: {raw}'", key) for f in b]
            limits += r
            limit_text += [f"'{key}: {raw}'"] if r else []
    for where in ("the title", "the product name"):
        text = names.get(where)
        if not text or not wants_band:
            continue
        bound = frequency_bound(text)
        if bound is not None:
            notes.append(f"{where} '{text}' prints a frequency as a bound ('{bound}'): not read")
            unread.append(f"{where} '{text}'")
            continue
        b, r = printed_frequencies(text)
        bands += [(f, f"{where} '{text}'", None) for f in b]
        limits += r
        limit_text += [f"{where} '{text}'"] if r else []
    sides: dict[str, list[float]] = {"min": [], "max": []}
    for label, key, raw in frequency_values:
        if label in LIMIT_LABELS:
            b, _ = printed_frequencies(raw)
            sides[LIMIT_LABELS[label]] += b
            limit_text += [f"'{key}: {raw}'"] if b else []
    if sides["min"] or sides["max"]:
        limits.append((min(sides["min"], default=float("-inf")), max(sides["max"], default=float("inf"))))
    printed_limits = "; ".join(limit_text)
    printed_bands = "; ".join(dict.fromkeys(w for _, w, _ in bands))
    not_read = "a frequency this adapter does not read (" + "; ".join(unread) + ")"

    def within(f: float) -> bool:
        return all(lo <= f <= hi for lo, hi in limits)

    if "band_mhz" in allowed:
        distinct = sorted({f for f, _, _ in bands})
        if len(distinct) == 1 and within(distinct[0]) and unread:
            notes.append(f"band_mhz left out: the page prints {distinct[0]:g} MHz ({printed_bands}) and {not_read}")
        elif len(distinct) == 1 and within(distinct[0]):
            f = distinct[0]
            fields["band_mhz"] = f
            read += [k for g, _, k in bands if k is not None and g == f]
            said.append(f"band_mhz {f:g} (printed: {printed_bands}" + (f"; within {printed_limits}" if limits else "") + ")")
        elif len(distinct) == 1:
            notes.append(f"band_mhz left out: the band printed, {distinct[0]:g} MHz, lies outside the printed limits {printed_limits}")
        elif distinct:
            notes.append(f"band_mhz left out: the page prints {len(distinct)} bands, {_mhz(distinct)} MHz ({printed_bands}), and {_a(category)} record holds one")
        else:
            named = named_band(names)
            if named is not None and within(named[0]) and unread:
                notes.append(f"band_mhz left out: TBS names the band '{named[1]}' ({named[0]:g} MHz), and the page prints {not_read} to hold it against")
            elif named is not None and within(named[0]):
                fields["band_mhz"] = named[0]
                computed.add("band_mhz")
                notes.append(f"band_mhz {named[0]:g} computed, not printed: TBS names the band '{named[1]}', its notation for {named[0] / 1000:g} GHz, in "
                             + _series(named[2]) + (f"; within the printed limits {printed_limits}" if limits else "; the page prints no frequency to hold it against"))
            elif named is not None:
                notes.append(f"band_mhz left out: TBS names the band '{named[1]}' ({named[0]:g} MHz), outside the printed limits {printed_limits}")
            else:
                notes.append("band_mhz left out: the page prints no single band" + (f" ({printed_limits})" if limits else ""))
    if "bands_mhz" in allowed:
        listed = sorted({f for f, _, _ in bands})
        if listed and unread:
            notes.append(f"bands_mhz left out: the page prints {_mhz(listed)} MHz ({printed_bands}) and {not_read}")
        elif listed:
            fields["bands_mhz"] = listed
            read += [k for _, _, k in bands if k is not None]
            said.append(f"bands_mhz {_mhz(listed)} (the bands printed: {printed_bands})")
        elif limits:
            notes.append(f"bands_mhz left out: the page prints limits, no band ({printed_limits})")
    if "protocol" in fields and any(by_label.get(label, ("", ""))[1].strip().lower() == "tbs crossfire" for label in LINK_LABELS["protocol"]):
        notes.append("protocol CRSF: TBS's Crossfire receivers print 'Signal format: CRSF'; this page names the link 'TBS Crossfire'")
    if said:
        notes.insert(0, "link fields as printed: " + "; ".join(said))
    return fields, list(dict.fromkeys(read)), notes, computed


def page_title(html: str) -> str | None:
    """The product's title: the first category-header <h1> after #product_description, else og:title without the site name."""
    start = html.find('id="product_description"')
    m = TITLE_H1.search(html, start if start >= 0 else 0)
    if start >= 0 and m:
        return clean(m.group(1)) or None
    og = opengraph(html).get("og:title")
    return clean(og.split(" | ")[0]) or None if og else None


def product_name(html: str) -> str | None:
    """The product's name in the page's JSON-LD Product, else its og:title, without the ' | Team BlackSheep' site name
    ('TBS Triumph Pro (U.FL) - FPV Drone 5.8 Ghz Antennas')."""
    for product in jsonld_products(html):
        if product.get("name"):
            return clean(str(product["name"])).split(" | ")[0] or None
    og = opengraph(html).get("og:title")
    return clean(og).split(" | ")[0] or None if og else None


def category_path(html: str) -> str | None:
    m = CAT_PATH.search(html)
    return clean(m.group(1)) or None if m else None


def shop_category(html: str) -> list[tuple[str, str]]:
    """The page's own shop category, from the top down: the (slug, name) of each `category active` entry of its sidebar tree; on a
    product page the last is the product's category ([..., ('rc-link-receivers-868915', '868/915')] on the Crossfire Nano RX)."""
    return [(slug, clean(name)) for slug, name in ACTIVE_CATEGORY.findall(html)]


def category_check(html: str, category: str) -> tuple[str | None, str | None]:
    """(the reason to hold, None) when the page's own shop category is not `category`, holds no catalogue part of one kind, is not
    decided in `LISTING_CATEGORY` or is not marked; (None, a note naming it) when it is `category`."""
    chain = shop_category(html)
    if not chain:
        return f"the page marks no shop category in its sidebar, so the listing's category ({category}) is not checked on it", None
    slug = chain[-1][0]
    where = f"'{' > '.join(name for _, name in chain)}' ({slug})"
    if slug not in LISTING_CATEGORY:
        return f"the page files the product under {where}, a shop category this adapter has not decided", None
    page_category = LISTING_CATEGORY[slug]
    if page_category is None:
        return f"the page files the product under {where}, which holds no catalogue part of one kind", None
    if page_category != category:
        return f"the page files the product under {where}, {_a(page_category)}; the listing gave {category}", None
    return None, f"category {category}: the page's own shop category is {where}"


def page_gtin(html: str) -> str | None:
    for product in jsonld_products(html):
        for key in ("gtin13", "gtin12", "gtin14", "gtin8", "gtin"):
            value = product.get(key)
            if value:
                return str(value).strip()
    return None


def keep_model_fields(rec: CandidateRecord) -> None:
    """Leave out, with a note, the fields the record's category has no field for (a receiver has no cells)."""
    if rec.category in NESTED_MODELS:
        return
    allowed = model_fields(rec.category)
    dropped = {k: v for k, v in rec.fields.items() if k not in allowed}
    for k in dropped:
        rec.fields.pop(k)
        rec.field_derivation.pop(k, None)
    if dropped:
        rec.notes.append(f"left out, not fields of {_a(rec.category)}: " + ", ".join(f"{k} {v}" for k, v in dropped.items()))


def read_weight(rec: CandidateRecord, pairs: dict[str, str], category: str) -> tuple[str, str] | None:
    """The weight pair the record's mass came from: the normaliser files the last weight key whose value holds a number; None when
    the record holds no mass or holds another figure."""
    weights = [(k, v) for k, v in pairs.items() if canonical_key(k, category) == "mass_g" and number(v) is not None]
    if "mass_g" not in rec.fields or not weights or number(weights[-1][1]) != rec.fields["mass_g"]:
        return None
    return weights[-1]


def mass_bound(rec: CandidateRecord, pairs: dict[str, str], category: str) -> list[str]:
    """Notes for a weight the page prints as a bound ('Weight: 3g+', 'Weight: <1g', 'Weight: up to 10 g'): the engine's normaliser
    files its figure without the bound, and the record leaves the mass out."""
    weight = read_weight(rec, pairs, category)
    bound = figure_bound(weight[1]) if weight else None
    if weight is None or bound is None:
        return []
    rec.fields.pop("mass_g")
    rec.field_derivation.pop("mass_g", None)
    return [f"mass_g left out: '{weight[0]}: {weight[1]}' prints a figure as a bound ('{bound}'), not a value"]


def mass_from_range(rec: CandidateRecord, pairs: dict[str, str], category: str) -> list[str]:
    """Notes for a weight the page prints as a range, which the engine's normaliser files no figure of and keeps raw: the record takes
    the upper figure when the range is in grams ('Weight: 2-3g' -> 3: a part's mass is never understated), the line leaves the raw
    pairs and the engine's note that left the mass out goes, and leaves the mass out when the range names no unit or another one.
    Reads the last weight key whose value holds a number, when the record holds no mass."""
    weights = [(k, v) for k, v in pairs.items() if canonical_key(k, category) == "mass_g" and number(v) is not None]
    if "mass_g" in rec.fields or not weights:
        return []
    key, raw = weights[-1]
    first = re.search(r"\d", raw)
    m = WEIGHT_RANGE.match(raw, first.start()) if first else None  # the range starts at the value's first figure
    if m is None:
        return []
    if (m.group(3) or "").lower() not in ("g", "gram", "grams"):
        return [f"mass_g left out: '{key}: {raw}' prints a range that is not in grams"]
    top = max(float(m.group(1)), float(m.group(2)))
    rec.fields["mass_g"] = top
    rec.unmapped.pop(key, None)
    line = f"'{key}: {raw}'"
    rec.notes = [n for n in rec.notes if not (n.startswith("mass_g left out:") and line in n)]  # the engine's note on the line it read
    note = (f"mass_g {top:g}: the upper figure of the printed range '{key}: {raw}' (the engine's normaliser files no figure of a range; "
            "the light end would understate the aircraft's mass)")
    return [note]


def hold_unbuildable(rec: CandidateRecord) -> bool:
    """Hold, with the reason, a record that lacks a field its category's model cannot be built without: written as a candidate, it
    would stop promote, which builds every candidate through the model."""
    missing = [f for f in model_required(rec.category) if f not in rec.fields]
    if missing:
        why = [n for n in rec.notes if any(n.startswith(f"{f} left out:") for f in missing)]  # what the page prints instead, when it prints something
        rec.notes.append(f"{HELD_PREFIX}{_a(rec.category)} cannot be built without {', '.join(missing)}, and the page gives no value for "
                         + ("it" if len(missing) == 1 else "them") + (f" ({'; '.join(why)})" if why else ""))
    return bool(missing)


class TBSAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The catalogue category of a shop listing (`product_type` is its slug, or the listing URL); None for a title that is not
        TBS's own or names an accessory or a set of parts, and for a listing that holds no catalogue part. No keyword guessing on
        product URLs."""
        if title is not None and (tbs_name(title) is None or is_accessory(title) or is_set(title)):
            return None
        slug = product_type if product_type in LISTING_CATEGORY else listing_slug(url)
        return LISTING_CATEGORY.get(slug) if slug else None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """TBS's product name from its title (`tbs_name`); the SKU (a GTIN) and the URL handle name no part number, so without a
        title there is no MPN and the record is held."""
        return tbs_name(title)

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """Every card of a listing page whose title is one TBS part, with the listing's category, the title and the MPN.
        Relative links resolve against `base`, the URL that served the page (the seed when None); the listing is the seed's."""
        slug = listing_slug(seed)
        start = body.find('id="product_listing"')
        out: dict[str, dict] = {}
        for m in CARD.finditer(body, start if start >= 0 else 0):
            url, title = urljoin(base or seed, m.group(1).strip()), clean(m.group(2))
            if url in out or not self.is_product_url(url):
                continue
            category = self.category_of(url, product_type=slug, title=title)
            if category is not None:
                out[url] = {"title": title, "category": category, "mpn": self.mpn_of(title), "listing": slug}
        return list(out.items())

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One capture -> one candidate: the engine's parsers first (`ingest_capture`); on a product page, the title and the page's own
        shop category checked, then the link fields TBS prints (`link_fields`), a weight printed as a bound left out, a weight range's
        upper figure and the JSON-LD GTIN, the fields the category has no field for left out; a linked PDF keeps the engine's reading
        under the same field rule. A record the category's model cannot be built from is held, and so is a page whose title is not
        TBS's own, names an accessory or a set, or whose shop category is not the listing's."""
        rec = ingest_capture(cap, content, category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, name)
        if rec.derivation != Derivation.PARSED_HTML:
            keep_model_fields(rec)
            hold_unbuildable(rec)
            return rec
        html = content.decode("utf-8", "replace")
        title = page_title(html) or name
        if title is not None and tbs_name(title) is None:
            rec.notes.append(f"{HELD_PREFIX}'{title}' is not a Team BlackSheep product: TBS resells it, and a reseller page is not a source")
            return rec
        if title is not None and is_set(title):
            rec.notes.append(f"{HELD_PREFIX}'{title}' states {pieces(title)[0]} pieces ('{pieces(title)[1]}'): a set of parts, never one catalogue part")
            return rec
        if title is not None and is_accessory(title):
            rec.notes.append(f"{HELD_PREFIX}'{title}' names an accessory, not a catalogue part")
            return rec
        if name is None and title:
            rec.name = title
        held, confirmed = category_check(html, category)
        if held is not None:
            rec.notes.append(HELD_PREFIX + held)
            return rec
        notes = [confirmed] if confirmed else []
        names = {where: text for where, text in (("the title", title), ("the product name", product_name(html)), ("the category path", category_path(html))) if text}
        pairs = spec_pairs(html)
        fields, read, link_notes, computed = link_fields(pairs, category, names)
        for k, v in fields.items():
            if k not in rec.fields:  # a field the engine read stands
                rec.fields[k] = v
                if k in computed:
                    rec.field_derivation[k] = Derivation.COMPUTED
        for k in read:
            rec.unmapped.pop(k, None)
        notes += link_notes + mass_bound(rec, pairs, category) + mass_from_range(rec, pairs, category)  # in this order: a bound leaves no mass to widen
        gtin = page_gtin(html)
        if gtin and "gtin" not in rec.fields:
            rec.fields["gtin"] = gtin
            notes.append(f"gtin {gtin} from the page's JSON-LD Product")
        rec.notes += notes
        keep_model_fields(rec)
        missing = [f for f in REQUIRED_FIELDS.get(Category(category), ["mass_g"]) if f not in rec.fields]
        if missing:
            rec.notes.append(f"required fields not read from the page: {', '.join(missing)}")
        hold_unbuildable(rec)
        return rec


TBS = register(TBSAdapter(
    name="tbs", hosts=("team-blacksheep.com",), publisher="Team BlackSheep", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=SEEDS, product_url_patterns=(r"team-blacksheep\.com/products/(?:prod|product):[^/?#\s]+$",),
    brand="Team BlackSheep", status="built",
    extra={"listing": SHOP + "<slug>", "resold_brands": "VAS, IB Crazy, ORT, ETHIX, HNY Tech: not filed (reseller copies)",
           "category_check": "each record against its page's own shop category (the sidebar's active entries)"},
    note="terms silent (no terms published; footer and the Legal Information page silent on automated access and copying), robots allowed "
         f"(read 2026-11-07), licence unknown (no page states one); {len(SEEDS)} category listing seeds, one page each; resold brands, accessories "
         "and sets of parts not filed; each record's category checked on its page's own shop category; spec lists and tables the engine's spec_pairs "
         "reads; link fields read from TBS's labels as printed, a figure printed as a bound ('500+ mW', 'up to 1W') left out; band_mhz from a "
         "printed band or, with derivation computed, from TBS's band name inside the printed limits, and none while a frequency the page "
         "prints is not read; a weight range at its upper figure, a weight printed as a bound left out; JSON-LD GTIN; records the model cannot "
         "be built from held"))

ADAPTERS = (TBS,)
