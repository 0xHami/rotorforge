"""Jumper (jumper-rc.com), package pub-jumper: Jumper's own site, a WordPress catalogue without a shop (WordPress 6.6.11, the
Impreza theme with WPBakery; no WooCommerce, no JSON-LD), read at www.jumper-rc.com, its canonical host. Terms: none published (the
home page links no terms, conditions or privacy page and WordPress's page sitemap lists none among 105 pages), so the register row
says silent; the footer's 'Copyright © 2020 Jumper. All Right Reserved.' grants nothing, so the licence is unknown, on the row and
here. robots.txt allows the pages and names the sitemap index (register row read 2026-11-09).

Discovery is the sitemap index robots.txt names (`/wp-sitemap.xml`); its page child lists every product page. Products are WordPress
pages: handsets under /transmitters/<page>/, receivers under /receivers/<page>/, and a few at the root whose slug opens with
one of Jumper's model codes (/t15-duo/, /t18-h7/, /t22-duo/, /p16-gemini-receiver-2/); the home page's TRANSMITTERS grid holds the
three T pages. Modules, accessories, the FPV drone and the paper plane name no part of the catalogue, and the certificate pages
(/t15-ce-certificate/, /t14-rohs/, /bumblebee-fcc/) and the site's own pages are no products, so none of them is filed.

Naming: the section names the category (a root T page is a handset, a root page whose slug or title says receiver a receiver).
The MPN is Jumper's own name for the product, its page title in capitals ('T15', 'T-LITE V2', 'P16 GEMINI RECEIVER'); Jumper prints
no SKU or part number. A slug alone names no MPN: WordPress suffixes the slugs of pages that share a title (/transmitters/t20/,
t20-2 and t20-3 are three pages titled T20), so a record discovered from the sitemap is named from its page (`name_from_page`
reads og:title, then the title tag and the h1). Pages that share a title share an MPN, and promote's cross-source check flags
figures that differ between them.

What a product page publishes: the T15 page prints a text Specification, a WPBakery text column whose `<h2>Specification</h2>`
heads a list of 'Key: value' items; `parse_specs` hands the engine's HTML parser that list only (the menus, footer and download
gallery are never read as the product's facts), which reads Weight (mass_g) and Size (dims). The handset's 'Built-in RF' row gives
`protocol` ELRS when it names ELRS or ExpressLRS and no other link (Jumper's JP4IN1 multiprotocol modules and D16 receivers are
the others its pages name), and `bands_mhz` when it names exactly one band with its unit. The T15 row reads 'ELRS,(915MHz/2.4GHz)':
two bands joined by a slash, which does not say whether one handset transmits on both or each version on one (the same page joins
its seven colours and its two gimbal options with slashes), so no band is read and the note says why; the receiver-to-radio
check then reads 'band cannot be verified'. 'Transmission power: Max 1000mW' has no schema field and travels unmapped. A row the
parser maps to a field the category's schema lacks (MCU on a handset) stays unmapped. The T-Lite V2, 2.4GHZ ELRS RX MINI and P16
GEMINI RECEIVER pages carry their whole description as pictures: no Specification, so they are held with the reason, as is a page
whose Specification lacks a field its category needs (a handset's protocol; a receiver's protocol, band and mass)."""
from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_engine.schema.components import CATEGORY_MODEL, REQUIRED_FIELDS, Category
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SITE = "https://www.jumper-rc.com/"
SITEMAP = SITE + "wp-sitemap.xml"  # robots.txt's Sitemap line: the index whose page child lists every product page
SECTION_CATEGORY = {"transmitters": "radio", "receivers": "receiver"}  # the sections whose pages name a part of the catalogue
DOCUMENT_WORDS = ("certificate", "fcc", "rohs")  # root pages named for a document, never a product ('t12-fcc-certificate', 't14-rohs')
_MODEL_SLUG = re.compile(r"[tp]\d+(?:-[a-z0-9]+)*")  # a root page named by one of Jumper's model codes ('t15-duo', 'p16-gemini-receiver-2')
# a section's child page, or a root page named by a model code and no document; the same page with a query or a fragment is not another product
SECTION_PRODUCT = r"(?<![\w.-])(?:www\.)?jumper-rc\.com/(?:transmitters|receivers)/[a-z0-9-]+/?$"
ROOT_PRODUCT = r"(?<![\w.-])(?:www\.)?jumper-rc\.com/(?![a-z0-9-]*(?:certificate|fcc|rohs))[tp]\d+(?:-[a-z0-9]+)*/?$"
_SPECIFICATION = re.compile(r"<h([1-6])\b[^>]*>\s*Specifications?\s*</h\1>\s*(<(ul|ol|table|dl)\b.*?</\3>)", re.S | re.I)
NO_TEXT_SPECIFICATION = ("the page prints no text Specification (a 'Specification' heading over a list or table); its description is "
                         "pictures, which the engine's parsers do not read")
_SITE_SUFFIX = re.compile(r"\s*\|\s*jumper-rc\s*$", re.I)  # the title tag's ' | jumper-rc'
RF_ROW = "built-in rf"  # the handset's row naming its internal RF module ('Built-in RF: ELRS,(915MHz/2.4GHz)')
# the other links Jumper's page names carry (its JP4IN1 multiprotocol modules, its D16 receiver), as words; 'multi-protocol' too
OTHER_LINK_WORDS = frozenset({"jp4in1", "multiprotocol", "d16"})
_MULTI_PROTOCOL = re.compile(r"multi[\s-]protocol", re.I)
_BAND = re.compile(r"(\d+(?:\.\d+)?)\s*(ghz|mhz|g|m)(?![a-z])", re.I)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _key(k: str) -> str:
    return re.sub(r"\s+", " ", k.strip().lower().rstrip(":：")).strip()


def specification_html(html: str) -> str | None:
    """The product's own Specification: the list or table under its 'Specification' heading, heading included; None when the page
    prints none (a page whose description is pictures)."""
    m = _SPECIFICATION.search(html)
    return m.group(0) if m else None


def needed_fields(category: str) -> list[str]:
    """What a record of the category must carry: the sourced gate's fields (`REQUIRED_FIELDS`) and those its schema model requires."""
    model = CATEGORY_MODEL[Category(category)]
    by_model = [n for n, f in model.model_fields.items() if f.is_required() and n not in ("id", "category", "brand", "mpn", "name")]
    return list(dict.fromkeys(REQUIRED_FIELDS.get(Category(category), []) + by_model))


def link_protocol(text: str) -> str | None:
    """'ELRS' when the text names ELRS or ExpressLRS and none of the other links Jumper's pages name; None otherwise (no link named,
    or several, which the schema's one protocol field cannot hold)."""
    words = set(re.split(r"[^a-z0-9]+", text.lower()))
    if not words & {"elrs", "expresslrs"} or words & OTHER_LINK_WORDS or _MULTI_PROTOCOL.search(text):
        return None
    return "ELRS"


def rf_bands(text: str) -> tuple[list[float], str | None]:
    """(bands in MHz, None) when the text names exactly one band with its unit ('2.4GHz', '915MHz', '2.4G') and every other figure in
    it carries a unit of its own ('1000mW'); otherwise ([], why): several bands, a figure without a unit beside a band ('2.4G/915'),
    or no band at all. Assumes the text is one row about one RF module."""
    found = list(_BAND.finditer(text))
    bands = sorted({float(m.group(1)) * (1000.0 if m.group(2).lower().startswith("g") else 1.0) for m in found})
    spans = [m.span(1) for m in found]
    bare = [m.group(0) for m in _NUMBER.finditer(text)
            if not any(s <= m.start() < e for s, e in spans) and not re.match(r"\s*[a-z]", text[m.end():], re.I)]
    if len(bands) == 1 and not bare:
        return bands, None
    if not bands:
        return [], "it names no band"
    named = " and ".join(f"{b:g} MHz" for b in bands)
    if len(bands) > 1:
        return [], f"it names {named}, which does not say whether one handset transmits on all of them or each version on one"
    return [], f"it names {named} beside a figure without a unit ({', '.join(bare)}), which does not say which band one handset transmits on"


class JumperAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The site's section names the part: /transmitters/<page>/ is a radio handset, /receivers/<page>/ a receiver; a root page named
        by one of Jumper's model codes is a handset when the code is a T (Jumper's T-series, the home page's TRANSMITTERS grid) and a
        receiver when its slug or title says receiver (P16 GEMINI RECEIVER). Everything else names no part: modules, accessories, the
        drone, the paper plane, certificates and the site's own pages. Assumes a jumper-rc.com URL; without one nothing is named, since
        a title alone does not say whether 'T15 Panel transparent case' is the handset or its accessory."""
        if not url or not self.claims(url):
            return None
        path = [p for p in urlsplit(url).path.lower().split("/") if p]
        if len(path) == 2 and path[0] in SECTION_CATEGORY:
            return SECTION_CATEGORY[path[0]]
        if len(path) == 1 and _MODEL_SLUG.fullmatch(path[0]) and not any(w in path[0] for w in DOCUMENT_WORDS):
            words = set(re.split(r"[^a-z0-9]+", f"{path[0]} {title or ''}".lower()))
            if "receiver" in words:
                return "receiver"
            return "radio" if path[0].startswith("t") else None
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """Jumper's own name for the product: the page's title in capitals, whitespace collapsed, the title tag's ' | jumper-rc'
        removed ('T15 | jumper-rc' gives 'T15'). Jumper's pages carry no SKU, part number or JSON-LD, so a SKU handed in is not used,
        and a slug alone names nothing (WordPress suffixes the slugs of pages that share a title: t20, t20-2, t20-3)."""
        if not title:
            return None
        name = re.sub(r"\s+", " ", _SITE_SUFFIX.sub("", title)).strip()
        return name.upper() or None

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The product's Specification list through the engine's HTML parser, then the handset's Built-in RF row. Assumes an HTML
        product page of Jumper's WordPress site (no PDF is linked from the pages read). The record's name is the page title with the
        brand before it ('Jumper T15'). Held (a `held:` note) when the page prints no Specification or the Specification lacks a field
        the category needs."""
        html = content.decode("utf-8", "replace")
        block = specification_html(html)
        brand = self.brand or self.publisher
        if name and not name.lower().startswith(brand.lower()):
            name = f"{brand} {name}"
        rec = ingest_capture(cap, (block or "").encode("utf-8"), category, brand, mpn, self.publisher, self.publisher_class, self.licence, name)
        if block is None:
            rec.notes.append(HELD_PREFIX + NO_TEXT_SPECIFICATION)
            return rec
        pairs = spec_pairs(block)
        self._keep_schema_fields(rec, pairs, category)
        if category == "radio":
            self._rf_readings(rec, pairs)
        missing = [f for f in needed_fields(category) if f not in rec.fields]
        if missing:
            rec.notes.append(f"{HELD_PREFIX}the Specification prints no {', '.join(missing)}, which the {category} needs")
        return rec

    @staticmethod
    def _keep_schema_fields(rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """A printed row the engine's normaliser maps to a field the category's schema lacks ('MCU' on a handset) goes back to the
        unmapped rows under its printed key, so the candidate carries no field the catalogue would drop."""
        model = CATEGORY_MODEL[Category(category)].model_fields
        for k, v in pairs.items():
            foreign = [f for f in normalise_record({k: v}, category)[0] if f not in model]
            for f in foreign:
                rec.fields.pop(f, None)
                rec.field_derivation.pop(f, None)
            if foreign:
                rec.unmapped[k] = v

    @staticmethod
    def _rf_readings(rec: CandidateRecord, pairs: dict[str, str]) -> None:
        """Protocol and bands from the Built-in RF row, each with the printed row in the notes; a band set the row does not settle is
        left absent with the reason. A field already filled is left as it is."""
        row = next(((k, v) for k, v in pairs.items() if _key(k).startswith(RF_ROW)), None)
        if row is None:
            return
        key, value = row
        read = False
        proto = link_protocol(value)
        if proto and "protocol" not in rec.fields:
            rec.fields["protocol"] = proto
            rec.field_derivation["protocol"] = Derivation.PARSED_HTML  # the printed link, in the schema's vocabulary
            rec.notes.append(f"protocol '{proto}' from '{key}: {value}'")
            read = True
        if "bands_mhz" not in rec.fields:
            bands, why = rf_bands(value)
            if bands:
                rec.fields["bands_mhz"] = bands
                rec.field_derivation["bands_mhz"] = Derivation.PARSED_HTML  # the printed band, in MHz
                rec.notes.append(f"bands_mhz {', '.join(f'{b:g}' for b in bands)} from '{key}: {value}'")
                read = True
            else:
                rec.notes.append(f"bands_mhz not read from '{key}: {value}': {why}")
        if read:
            rec.unmapped.pop(key, None)


JUMPER = register(JumperAdapter(
    name="jumper", hosts=("jumper-rc.com",), publisher="Jumper", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(SITEMAP,), product_url_patterns=(SECTION_PRODUCT, ROOT_PRODUCT), brand="Jumper",
    status="built", extra={"page_sitemap": SITE + "wp-sitemap-posts-page-1.xml", "specification": "the list under the page's <h2>Specification</h2>"},
    note="WordPress catalogue at www.jumper-rc.com; terms: none published (no terms page linked or in the page sitemap), no licence "
         "published (footer 'Copyright © 2020 Jumper. All Right Reserved.': licence unknown), robots allow (register 2026-11-09). Discovery: "
         "the sitemap index robots.txt names; handsets under /transmitters/, receivers under /receivers/ and root T and P model pages; the "
         "MPN is the page title. Pages with a text Specification (T15): the parser reads mass_g and dims, the adapter reads protocol ELRS "
         "and one band from 'Built-in RF'; 'ELRS,(915MHz/2.4GHz)' names two bands, so none is read. The T-Lite V2, 2.4GHZ ELRS RX MINI and "
         "P16 GEMINI RECEIVER pages are pictures only: held, so Jumper fills no receiver from the pages read"))

ADAPTERS = (JUMPER,)
