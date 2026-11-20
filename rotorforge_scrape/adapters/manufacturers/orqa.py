"""Orqa (orqafpv.com), package pub-orqa: the own site of Orqa d.o.o. (Osijek, Croatia; 'Orqa Ltd.' in its footer), a React application
whose pages are served prerendered as HTML (the prerender's canonical links read http://localhost:45678/...), so plain HTTP reads them.
Register row read 2026-11-09: no terms of use are published (the footer's one legal page, 'Privacy Policy' at /privacy-policy, covers
the personal data of Orqa's FPV.Connect app and is silent on automated access, crawling and copying), no licence is published (the
footer's 'Copyright © 2026 Orqa Ltd. All rights reserved.' only, so the licence is unknown), and robots.txt bars nothing ('User-agent:
*' with an empty 'Disallow:'). Orqa's store, shop.orqafpv.com (the header's 'Shop' link and the 'buy now' links of the product pages
read), has its own register row with its terms unread, so this adapter never reads it; so have the four other sites a web search
lists on Orqa's domain: developer.orqafpv.com (listed with a terms page of its own), enterprise.orqafpv.com, ace.orqafpv.com and
skydive.orqafpv.com.

Discovery is the home page: its product menu (the desktop dropdown, `a.products__dropdown__nav`, the product's name in the entry's
`<span>`) lists ten products, /products/<slug>. robots.txt names no sitemap, and neither a sitemap nor a products.json was requested.
Each entry is filed with Orqa's own name for the product as the menu prints it, the category its family names and the MPN from that
name.

Naming: Orqa's product families name the category, read from the slug of a product URL or, without a URL, from the product's name with
case and punctuation aside: FPV.One is Orqa's goggles (the FPV.One Pilot page's title reads 'Drone Goggles - Immersive Goggle
Experience - Orqa'), FPV.Ctrl its radio handset ('FPV Controller - Best Remote Drone Radio Transmitter - Orqa'), WingCore its flight
controller ('H7 WingCore - NDAA-Compliant Fixed-Wing Flight Controller'). The other products name no part of the catalogue and are
held: the MRM1-5 and MRM2-10 drones, the SkyDive simulator, Drone Soccer, the FPV.Ace bundle, the rapidFIRE drone detector and the
Power Meter v2, as the alt texts of the menu's images describe them. The MPN is the product's name as the menu prints it, upper-cased
('FPV.ONE PILOT', 'FPV.CTRL', 'H7 WINGCORE'): no page read prints a SKU or part number, and a slug is not the name ('fpvonepilot'). A
product page names itself in the same menu, which every page read carries: its own
entry is marked as the current page (`aria-current="page"`), so `name_from_page` reads that entry for a record discovery did not name
(the category from the URL, the MPN from the entry's name). The page's title tag is a description ('Drone Goggles - Immersive Goggle
Experience - Orqa') and its first heading is not always the name (the H7 WingCore's is 'FLIGHT CONTROLLER'), so neither is read; a
page that marks no entry of its menu is held for a person.

What a product page publishes: each product page read has class names of its own, and its specification is a set of spec items, a
`div` whose class names a spec and whose only children are a heading (the label) and a paragraph (the value): on the FPV.One Pilot page
three feature blocks repeat rows of its 'Technical specifications' block, some under other labels, and the H7 WingCore page prints two
blocks. No page read carries JSON-LD or a table. `parse_specs` reads every spec item in page order; each distinct row goes through
the engine's normaliser and the fields of the category's schema model are filed (a GroundItem's cells figures are not: on that model
they mean a charger's cell count); a field two rows give different values is filed from neither, and every other row stays unmapped,
as does a row the normaliser keeps beside the field it read (a barometer's part name beside has_baro).
Goggles take their video input from a row whose label names a video input: 'HDMI video input: micro HDMI' gives `video_systems`
['hdmi'] and, being the one input the page names, `protocol` 'hdmi' (on goggles the schema's protocol is the video system they
display, and 'hdmi' is its `video_systems` word for an HDMI input), filed as parsed_html with the printed row in the notes. The
'Standard receiver bay' row ('5V, High power') names no video system, so none is filed for it. A record that lacks a field its
category requires is held with the reason.

What the saved pages print (2026-11-09): the FPV.One Pilot files a sourced goggles record (256 g, 177 x 107 x 72 mm, HDMI input);
the H7 WingCore files a sourced flight controller (36.6 g, 54 x 39 x 17 mm, 30.5 x 30.5 mm mounting, four motor outputs, STM32H743, a
barometer from 'BAROMETER: DPS310', the part's name kept unmapped); its IMU row ('Twin (orthogonal) ICM-42688') counts two sensors, which
the normaliser's IMU list does not take, so the row stays unmapped; it prints no UART count ('Interfaces: UART, GPIO, ADC, PWM, i2c CAN
bus, USB-C'); the FPV.Ctrl page prints no
specification at all, so the handset is held, and names the Ghost Uberlite radio module as what connects to the drone ('all you need
is the Ghost Uberlite radio module that connects to your drone'), with a 'buy now' link of its own to the store. The site's product
menu lists no stack and no ESC. Whether the store prints the FPV.Ctrl's specification, or sells stacks and ESCs, is not known: the
store was not read."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX
from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_engine.schema.components import CATEGORY_MODEL, REQUIRED_FIELDS, Category, GroundItem
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SITE = "https://orqafpv.com/"
# a product page on the site itself (not the store's /products/ pages); the same page with a query or a fragment is not another product
PRODUCT_PAGE = r"(?<![\w.-])(?:www\.)?orqafpv\.com/products/[a-z0-9-]+/?$"
_PRODUCT_PATH = re.compile(r"^/products/([a-z0-9-]+)/?$")
MENU_ENTRY = "products__dropdown__nav"  # the class of the desktop product menu's entries
_SPEC_CLASS = re.compile(r"spec", re.I)  # a spec item's class names a spec ('fpv-pilot-compare-spec', 'wingcore-firstspecs-text')
_LABEL_TAGS = ("h2", "h3", "h4")
# Orqa's product families, as letters and digits of a slug or a name, and the category each names (module docstring)
FAMILY_CATEGORY: tuple[tuple[str, str], ...] = (
    ("fpvone", "goggles"),  # FPV.One goggles: 'FPV.One Pilot', /products/fpvonepilot
    ("fpvctrl", "radio"),  # FPV.Ctrl radio handset: /products/fpvctrl
    ("wingcore", "flight_controller"),  # WingCore flight controllers: 'H7 Wingcore', /products/h7-wingcore
)
_VIDEO_INPUT = re.compile(r"\bvideo inputs?\b", re.I)
_RECEIVER_BAY = re.compile(r"\breceiver bay\b", re.I)
# words of a video input row and the goggles schema's word for each (GroundItem.video_systems)
VIDEO_SYSTEM_WORDS = {"hdmi": "hdmi", "analog": "analog", "analogue": "analog", "dji": "dji", "walksnail": "walksnail", "hdzero": "hdzero"}
CHARGER_ONLY = ("cells_min", "cells_max")  # GroundItem's cells figure is a charger's (components.py); never filed on goggles or a handset
NO_SPEC_ROWS = "the page prints no specification: no spec item (a label heading over a value paragraph) on the page"
OWN_ENTRY = "product menu's entry marked as this page"  # what names the MPN when `name_from_page` reads a page (jobs.PAGE_NOTE)
NOT_NAMED_BY_PAGE = ("the page marks no entry of its product menu as itself (aria-current=\"page\"), its title tag is a description and its "
                     "first heading is not always the name (the H7 WingCore's is 'FLIGHT CONTROLLER'), so nothing on it names the product")
NO_FAMILY = "the product family in the URL names no part of the catalogue (those that do: FPV.One goggles, FPV.Ctrl handsets, WingCore flight controllers)"


@dataclass(frozen=True)
class Row:
    label: str
    value: str

    def printed(self) -> str:
        return f"'{self.label}: {self.value}'"


def _text(el: Any) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True).replace("\xa0", " ")).strip()


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def menu_entries(html: str, base: str) -> list[tuple[str, str, bool]]:
    """(page URL, product name, marked as the current page) for each entry of Orqa's product menu (`a.products__dropdown__nav`, the
    name in its `<span>`, the mark `aria-current="page"`), in page order, relative links resolved against `base`. Assumes Orqa's 2026
    markup."""
    from bs4 import BeautifulSoup, Tag

    out: list[tuple[str, str, bool]] = []
    for a in BeautifulSoup(html, "lxml").find_all("a", class_=MENU_ENTRY):
        href, span = a.get("href"), a.find("span")
        if not isinstance(href, str) or not isinstance(span, Tag):
            continue
        name = _text(span)
        if name:
            out.append((urljoin(base, href), name, a.get("aria-current") == "page"))
    return out


def product_menu(html: str, base: str) -> list[tuple[str, str]]:
    """(page URL, product name) for each entry of the product menu (`menu_entries`), the first entry of a URL kept."""
    out: dict[str, str] = {}
    for url, name, _ in menu_entries(html, base):
        out.setdefault(url, name)
    return list(out.items())


def own_menu_name(html: str, url: str) -> str | None:
    """The product's name on its own page: the menu entry marked as the current page whose link is the page itself (a trailing slash
    aside); None when no such entry, or entries that disagree, are found."""
    page = url.split("#")[0].split("?")[0].rstrip("/")
    names = {name for u, name, current in menu_entries(html, url) if current and u.rstrip("/") == page}
    return names.pop() if len(names) == 1 else None


def family_category(text: str | None) -> str | None:
    """The category the product family named in `text` gives (FAMILY_CATEGORY), read from its letters and digits; None when it names
    none. `text` is a product URL's slug or Orqa's name for the product."""
    k = _key(text or "")
    return next((cat for word, cat in FAMILY_CATEGORY if word in k), None) if k else None


def product_slug(url: str) -> str | None:
    """The slug of a page on the site's /products/ path ('fpvonepilot'); None for any other URL, the store's pages included."""
    if not re.search(PRODUCT_PAGE, url):
        return None
    m = _PRODUCT_PATH.match(urlsplit(url).path)
    return m.group(1) if m else None


def spec_rows(html: str) -> list[Row]:
    """Every spec item of the page in page order: a `div` whose class names a spec and whose only element children are a heading (h2
    to h4, the label) and a paragraph (the value). Assumes Orqa's 2026 markup, where each product page read has class names of its
    own."""
    from bs4 import BeautifulSoup, Tag

    rows: list[Row] = []
    for div in BeautifulSoup(html, "lxml").find_all("div", class_=_SPEC_CLASS):
        kids = [c for c in div.children if isinstance(c, Tag)]
        if len(kids) != 2 or kids[0].name not in _LABEL_TAGS or kids[1].name != "p":
            continue
        label, value = _text(kids[0]), _text(kids[1])
        if label and value:
            rows.append(Row(label, value))
    return rows


def distinct_rows(rows: list[Row]) -> list[Row]:
    """The rows with repeats dropped, case aside ('IPD Range: 56-74 mm' and 'IPD range: 56-74 mm' are one row); the first spelling is
    kept, in page order."""
    seen: dict[tuple[str, str], Row] = {}
    for r in rows:
        seen.setdefault((r.label.casefold(), r.value.casefold()), r)
    return list(seen.values())


def video_inputs(rows: list[Row]) -> tuple[list[str], list[Row]]:
    """(the video systems named, the rows naming them) from the rows whose label names a video input; each system is the goggles
    schema's word (VIDEO_SYSTEM_WORDS) for a word of the row's label or value, in page order."""
    systems: list[str] = []
    used: list[Row] = []
    for r in rows:
        if not _VIDEO_INPUT.search(r.label):
            continue
        named = [VIDEO_SYSTEM_WORDS[w] for w in re.findall(r"[a-z0-9]+", f"{r.label} {r.value}".lower()) if w in VIDEO_SYSTEM_WORDS]
        if named:
            used.append(r)
            systems += named
    return list(dict.fromkeys(systems)), used


def required(category: str) -> list[str]:
    """The fields a record of this category must carry: those its schema model requires (no default) and those the sourced gate
    requires (`REQUIRED_FIELDS`), in that order."""
    cat = Category(category)
    named = [n for n, f in CATEGORY_MODEL[cat].model_fields.items() if f.is_required() and n not in ("id", "category", "brand", "mpn", "name")]
    return list(dict.fromkeys(named + REQUIRED_FIELDS.get(cat, ["mass_g"])))


def filed_fields(category: str) -> set[str]:
    """The fields this adapter files from the normaliser for a category: its schema model's fields, except the cells figures of a
    GroundItem that is not a charger (CHARGER_ONLY)."""
    model = CATEGORY_MODEL[Category(category)]
    names = set(model.model_fields)
    return names - set(CHARGER_ONLY) if model is GroundItem and category != Category.CHARGER.value else names


def _shown(v: object) -> str:
    return f"{v:g}" if isinstance(v, float) else repr(v)


class OrqaAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The category Orqa's product family names (FAMILY_CATEGORY): from the slug when `url` is given (any URL that is not a page on
        the site's /products/ path names nothing), else from `title`, Orqa's name for the product. Assumes no product type or tags:
        the site publishes none."""
        if url:
            slug = product_slug(url)
            return family_category(slug) if slug else None
        return family_category(title)

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """Orqa's name for the product, upper-cased, a leading 'Orqa' (the brand) dropped: 'FPV.One Pilot' gives 'FPV.ONE PILOT'.
        Assumes `title` is the name as Orqa's product menu prints it; None without one: no page read prints a SKU, and a slug is
        not the name ('fpvonepilot'), so `sku` and `handle` name nothing."""
        name = re.sub(r"\s+", " ", title or "").strip()
        name = re.sub(r"^orqa(?:\s+|$)", "", name, flags=re.I).strip()
        return name.upper() or None

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """The product pages of the home page's product menu, each with Orqa's name for it as `title`, its category and its MPN.
        Relative links resolve against `base`, the URL that served the page (the seed when None: the page was not redirected); the seed names the page."""
        return [(url, {"title": name, "category": self.category_of(url, title=name), "mpn": self.mpn_of(name)})
                for url, name in product_menu(body, base or seed) if self.is_product_url(url)]

    def name_from_page(self, html: str, url: str) -> dict:
        """The part a product page names: the category from its URL and the MPN from its own entry in its product menu
        (`own_menu_name`), the entry's name as the title. Held with the reason when the page marks no entry as itself
        (NOT_NAMED_BY_PAGE) or its family names no category (NO_FAMILY). Never reads the title tag or the first heading (module
        docstring). Assumes the HTML is the page at `url`."""
        name = own_menu_name(html, url)
        category = self.category_of(url)
        if name is None:
            return {"title": None, "category": category, "mpn": None, "named_by": {}, "held": NOT_NAMED_BY_PAGE}
        if category is None:
            return {"title": name, "category": None, "mpn": self.mpn_of(name), "named_by": {}, "held": NO_FAMILY}
        return {"title": name, "category": category, "mpn": self.mpn_of(name), "named_by": {"category": "URL", "mpn": OWN_ENTRY}, "held": None}

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The page's spec items (module docstring) through the engine's normaliser, the category's fields filed and the rest kept
        unmapped; goggles add their video input. Assumes an HTML product page of Orqa's 2026 site and `name`, when given, Orqa's name
        for the product. Held (a `held:` note) when the page prints no spec item or lacks a field the category requires."""
        html = content.decode("utf-8", "replace")
        product = re.sub(r"\s+", " ", name).strip() if name else ""
        src = make_source(cap.url, self.publisher, self.publisher_class, self.licence, retrieved_at=cap.fetched_at)
        brand = self.brand or self.publisher
        rec = CandidateRecord(category=category, brand=brand, mpn=mpn, name=f"{brand} {product or mpn}", derivation=Derivation.PARSED_HTML,
                              source=src, capture=cap)
        rows = spec_rows(html)
        if not rows:
            rec.notes.append(HELD_PREFIX + NO_SPEC_ROWS)
            return rec
        rows_once = distinct_rows(rows)
        rec.notes.append(f"read {len(rows)} spec items ({len(rows_once)} distinct rows) from the page's spec blocks")
        self._read_rows(rec, rows_once, category)
        why = self._read_video_inputs(rec, rows_once) if category == "goggles" else ""
        missing = [f for f in required(category) if f not in rec.fields]
        if missing:
            rec.notes.append(f"{HELD_PREFIX}the page prints no {', '.join(missing)}, which a {category} record requires" + (f": {why}" if why else ""))
        return rec

    @staticmethod
    def _read_rows(rec: CandidateRecord, rows: list[Row], category: str) -> None:
        """Each row through the engine's normaliser; the fields `filed_fields` allows are filed, every other row stays unmapped, and so
        does a row the normaliser keeps beside the field it read, which holds the row in part ('BAROMETER: DPS310' gives has_baro and
        the part's name stays unmapped, CAT-031). A field two rows give different values is filed from neither."""
        allowed = filed_fields(category)
        read: dict[str, list[tuple[object, Row]]] = {}
        for row in rows:
            got, kept = normalise_record({row.label: row.value}, category)
            fields = {f: v for f, v in got.items() if f in allowed}
            if not fields or kept:
                key, n = row.label, 2
                while key in rec.unmapped:  # the same label with another value: both kept
                    key, n = f"{row.label} ({n})", n + 1
                rec.unmapped[key] = row.value
            for f, v in fields.items():
                read.setdefault(f, []).append((v, row))
        for f, found in read.items():
            values = {repr(v) for v, _ in found}
            if len(values) > 1:
                rec.notes.append(f"{f} not filed: the rows disagree ({'; '.join(r.printed() + ' gives ' + _shown(v) for v, r in found)})")
            else:
                rec.fields[f] = found[0][0]

    @staticmethod
    def _read_video_inputs(rec: CandidateRecord, rows: list[Row]) -> str:
        """Goggles: `video_systems` from the rows naming a video input and, when they name one system, `protocol` the same (both
        parsed_html, the rows in the notes); a receiver bay's row is noted as naming no system. Returns why `protocol` was not read,
        else ''."""
        for r in rows:
            if _RECEIVER_BAY.search(r.label):
                rec.notes.append(f"{r.printed()} names no video system: none is filed for it")
        systems, used = video_inputs(rows)
        if not systems:
            return f"the page prints no video input the goggles schema names ({', '.join(sorted(set(VIDEO_SYSTEM_WORDS.values())))})"
        rec.fields["video_systems"] = systems
        rec.field_derivation["video_systems"] = Derivation.PARSED_HTML
        for r in used:  # the rows read here leave the unmapped rows, under whichever key `_read_rows` gave them
            for k in [k for k, v in rec.unmapped.items() if v == r.value and (k == r.label or k.startswith(f"{r.label} ("))]:
                del rec.unmapped[k]
        printed = ", ".join(r.printed() for r in used)
        if len(systems) > 1:
            rec.notes.append(f"video_systems {systems} from {printed}")
            return f"the page names {len(systems)} video inputs ({', '.join(systems)}) and the goggles schema's protocol holds one"
        rec.fields["protocol"] = systems[0]
        rec.field_derivation["protocol"] = Derivation.PARSED_HTML
        rec.notes.append(f"video_systems {systems} and protocol {systems[0]!r} from {printed}: the one video input the page names")
        return ""


ORQA = register(OrqaAdapter(
    name="orqa", hosts=("orqafpv.com",), publisher="Orqa", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(SITE,), product_url_patterns=(PRODUCT_PAGE,), brand="Orqa", status="built",
    extra={"menu": "a.products__dropdown__nav", "store": "shop.orqafpv.com (the header's 'Shop' link; its own register row: terms not read)"},
    note="Orqa d.o.o.'s own site (a prerendered React application); terms: none published (the footer's one legal page is the Privacy "
         "Policy of the FPV.Connect app, silent on automated access), no licence published (footer 'Copyright © 2026 Orqa Ltd. All rights "
         "reserved.' only: licence unknown), robots bar nothing (register 2026-11-09). Discovery: the home page's product menu, each product "
         "named by Orqa's own name for it. The parser reads the spec items (label heading over value paragraph) through the engine's "
         "normaliser and a goggles video input row; the FPV.One Pilot and the H7 WingCore are filed, the FPV.Ctrl page prints no "
         "specification and is held; the store shop.orqafpv.com and the other sites on Orqa's domain (each with an unread register row) "
         "are not read"))

ADAPTERS = (ORQA,)
