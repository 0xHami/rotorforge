"""ISDT (isdt.co): the maker's own site (www.isdt.co, WordPress with Yoast SEO and qTranslate-XT). Terms: none published (the footer
of every page lists no terms, conditions or privacy page; the one policy it links, the After-sales service policy, covers the warranty
only); robots.txt allows every path for '*'; no licence is published (the footer's 'Copyright © 2025 Isdt Inc. All rights reserved.'
is the only rights statement), so the register row and this adapter both say unknown (register row read 2026-11-09).

Discovery reads the English home page's product menu (`index_entries` over `/?lang=en`): every card of the menu group 'Hobby' is filed
with the card's model name, its description, and the group and subcategory it sits under as the product type ('Hobby / AC+DC
Charger'). The cards link the English pages (`<slug>.html?lang=en`). The other groups (Drones & Camcorders, Desktop Power Supply,
Mobile Power, Smart Battery) hold DJI-battery, AA/AAA, camera and USB desktop chargers, a bench power supply, power banks and a smart
battery: nothing a build or its ground kit takes, so they are not filed. The Yoast sitemap (`/sitemap_index.xml`, named by robots.txt) is not a seed: its
post sitemap lists the same products under bare URLs (`/k4.html`) beside advertisement, news, FAQ, manual and policy posts, names no
product type, and a URL without `?lang=en` serves the Chinese page (og:locale zh_CN), whose specification keys the engine's parser
does not read. Discontinued products are not in the menu and are not filed.

Category: only the menu's own charger subcategories of the Hobby group (AC Charger, AC+DC Charger, DC Charger) name a part, the
charger; the Hobby group's 'Others' (battery checkers, a discharger, a parallel charging board, a brushed ESC, adaptors, a six-channel
charger the menu files there) and 'Power Supply' cards are filed and held for a human. A title or URL alone names nothing: ISDT's
titles call phone, camera, AA/AAA and DJI-battery chargers 'Charger' in the same words as pack chargers, and the 608PD page's own
title and first heading call it a power bank ('608PD - Power bank for laptop'). MPN: the menu's model name ('K4', 'X16', '608PD',
'Q6 Retro' gives 'Q6-RETRO'), or a page title's part before ' - ' ('K4 - ISDT'); a card naming two models ('B80 / B60', 'P10 / P20')
or a series ('Q SERIES') gives none, and a URL slug never does (WordPress suffixes duplicates: 'd2-2.html' is the D2).

What a product page publishes: a two-column specification table inside `<main>` (headed 'Specification', 'Specifications' or
'parametric'; the K4 page carries it twice, for wide and narrow screens). The engine's HTML parser reads Weight (mass_g) and Dimension
or Size (dims) from it; a charger's 'Input voltage' row is its supply, which the normaliser leaves unmapped for a charger. The adapter
reads, from the same table: `cells_max` from the battery types and cell count row, the upper bound of the range printed after the
chemistry list that names LiPo ('LiFe,LiIon,LiPo 1~8S；LiHv,ULiHv 1~7S; ...' gives 8, the LiHv range aside); `channels` from the
charging current printed per channel times N ('0.2~20.0A ×2' gives 2, computed); `power_w` only when the charging power row prints
one figure ('240W/10A'), never from a row giving the power per supply or per channel ('AC 400W / DC 600W ×2', '1100W ×2(@220V AC)
800W x2(@110V AC)'), which the schema's single power_w cannot state; a weight printed in kilograms ('About 3.5kg') as grams. Each
reading carries the printed row in the notes. No page names a pack connector in its table (the K4 page names XT60 only in prose
about BattAir, the 608PD page as its DC input), so `connectors` stays absent. A table that prints no LiPo cell count is held.

Every page carries the site's Support menu, which links about a hundred manual PDFs of every ISDT product (`/down/pdf/<model>.pdf`);
the spec refresh files them as linked files under the name of the page that linked them, which is not the manual's product. A PDF
capture is therefore held, never parsed under that name. A page that is not the English one is held with its locale."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urljoin

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key, number
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Category
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from ...platforms import opengraph
from .. import register
from ..base import SourceAdapter

SITE = "https://www.isdt.co/"
HOME = SITE + "?lang=en"  # the English home page: its product menu is the discovery index
PRODUCT_URL = r"(?<![\w.])(?:www\.)?isdt\.co/[a-z0-9][a-z0-9-]*\.html\?lang=en$"
HOBBY = "Hobby"
CHARGER_SUBCATEGORIES = frozenset({"AC Charger", "AC+DC Charger", "DC Charger"})
_MODEL_WORD = r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
MODEL = re.compile(rf"{_MODEL_WORD}(?: {_MODEL_WORD}){{0,2}}")
_MAIN = re.compile(r"<main\b[^>]*>(.*?)</main>", re.S | re.I)
_TABLE = re.compile(r"<table\b[^>]*>.*?</table>", re.S | re.I)
# a cell range ('1~8S', '2~16S', '1-6S') or one count ('6S'); a figure with a decimal point is a voltage, never a count
_CELL_RANGE = re.compile(r"(?<![\d.])(\d+)\s*(?:[~～\-–]\s*(\d+))?\s*S\b", re.I)  # each figure whole
_LIPO = re.compile(r"\bLiPo\b", re.I)
_PER_CHANNEL = re.compile(r"A\s*[×xX*]\s*(\d+)\b")  # '0.2~20.0A ×2': the current of each of 2 channels
_WATTS = re.compile(r"(\d+(?:\.\d+)?)\s*W\b")
_MULTIPLIER = re.compile(r"[\dWA)]\s*[×xX*]\s*\d")  # '600W ×2', '800W x2': a figure times N
_KILOGRAMS = re.compile(r"\d\s*kg\b", re.I)
NO_SPEC_TABLE = "the page carries no specification table inside <main>"
NO_LIPO_CELLS = "the specification table prints no LiPo cell count (cells_max), which the charger schema requires"
MANUAL_PDF = ("a manual PDF linked from the Support menu every isdt.co page carries (about a hundred manuals of every ISDT product); "
              "the page that filed it named its own part, not the manual's, so nothing is read from it under that name")
POWER_KEYS = ("max. charging power", "maximum charging power", "max charging power")


def _text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _label(k: str) -> str:
    """A table key as printed, without its closing colon ('Weight:' is 'Weight')."""
    return _text(k).rstrip(":：").strip()


def _key(k: str) -> str:
    return _label(k).lower()


def is_cell_count_key(key: str) -> bool:
    """The battery types and cell count row ('Supported battery types and cell count', 'Supported Battery Types and Strings'), not
    an alarm row that names the cell count ('Incorrect cell count setting alarm')."""
    return "battery types" in key and ("cell count" in key or "strings" in key)


@dataclass(frozen=True)
class MenuCard:
    """One product card of the home page's menu: the English page it links, the group and subcategory it sits under, and the model
    name and description it prints."""

    url: str
    group: str
    subcategory: str | None
    model: str
    description: str

    @property
    def product_type(self) -> str:
        return f"{self.group} / {self.subcategory}" if self.subcategory else self.group

    @property
    def title(self) -> str:
        return _text(f"{self.model} {self.description}")


def menu_cards(html: str, base: str) -> list[MenuCard]:
    """Every product card of the menu (`div.header-con` groups, `p.hover-catname` subcategories, `div.post-list` cards) in page
    order. Assumes ISDT's 2026 theme: a group's label is its `p.hidden-lg` text, a card's model its `.hover-p-title` and its
    description the card's first `<span>`; a subcategory is the nearest heading before the card inside the same group."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    cards: list[MenuCard] = []
    for card in soup.select("div.header-con div.post-list"):
        group_el = card.find_parent("div", class_="header-con")
        link, model_el, desc_el = card.find("a", href=True), card.select_one(".hover-p-title"), card.find("span")
        if group_el is None or link is None or model_el is None:
            continue
        label = group_el.find("p", class_="hidden-lg")
        group = _text(label.get_text(" ")) if label else ""
        heading = card.find_previous("p", class_="hover-catname")
        sub = _text(heading.get_text(" ")) if heading is not None and heading.find_parent("div", class_="header-con") is group_el else None
        cards.append(MenuCard(urljoin(base, str(link["href"])), group, sub or None, _text(model_el.get_text(" ")),
                              _text(desc_el.get_text(" ")) if desc_el else ""))
    return cards


def spec_table(html: str) -> str | None:
    """The page's specification table: the first `<table>` inside `<main>` (the menus and the footer sit outside it); None when
    there is none."""
    main = _MAIN.search(html)
    table = _TABLE.search(main.group(1)) if main else None
    return table.group(0) if table else None


def lipo_cells_max(value: str) -> int | None:
    """The upper bound of the cell range printed after the chemistry list that names LiPo; None when no range follows LiPo. A range
    belongs to the chemistries printed between it and the range before it ('LiFe,LiIon,LiPo 1~8S；LiHv,ULiHv 1~7S' gives 8;
    'LiFe，LiPo，LiHv，ULiHv (2~16S)' gives 16; 'LiFe,LiPo,LiHv(4.35~4.50V)1-6S' gives 6)."""
    start = 0
    for m in _CELL_RANGE.finditer(value):
        chemistries, start = value[start:m.start()], m.end()
        if _LIPO.search(chemistries):
            return int(m.group(2) or m.group(1))
    return None


def channels_of(value: str) -> int | None:
    """N when the charging current is printed per channel times N ('0.2~20.0A ×2'); None when no multiplier is printed."""
    m = _PER_CHANNEL.search(value)
    return int(m.group(1)) if m else None


def single_power(value: str) -> float | None:
    """The charging power when the row prints exactly one figure and no multiplier ('240W/10A'); None for a row that gives the
    power per supply or per channel ('AC 400W / DC 600W ×2')."""
    figures = _WATTS.findall(value)
    if len(figures) != 1 or _MULTIPLIER.search(value):
        return None
    return float(figures[0])


class ISDTAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """'charger' for a card the menu files under the Hobby group's AC Charger, AC+DC Charger or DC Charger subcategory (the product
        type `index_entries` writes, 'Hobby / DC Charger'); None for everything else. Assumes nothing from a title or URL alone (see
        the module docstring: ISDT's titles name chargers of other batteries, and power banks, in the same words)."""
        group, _, sub = (product_type or "").partition(" / ")
        return "charger" if group.strip() == HOBBY and sub.strip() in CHARGER_SUBCATEGORIES else None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The model name: the menu card's model, or a page title's part before ' - ' ('K4 - ISDT', '608PD - Power bank for laptop'),
        upper case with spaces as hyphens ('Q6 Retro' gives 'Q6-RETRO'). None for a title that names two models ('B80 / B60') or a
        series ('Q SERIES'), is no model code (one to three words, a digit among them), or is absent. ISDT publishes no SKU, and a
        URL slug names nothing (WordPress suffixes duplicates: 'd2-2' is the D2), so `sku` and `handle` are not read."""
        if not title or not title.strip():
            return None
        model = _text(title.split(" - ")[0])
        if "/" in model or re.search(r"\bseries\b", model, re.I) or not MODEL.fullmatch(model) or not re.search(r"\d", model):
            return None
        return model.upper().replace(" ", "-")

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """The Hobby group's cards of the home page's menu, each an English product page with its title (model and description),
        model, product type, category and MPN; the first card of a URL wins. The other groups are not filed (module docstring).
        Relative links resolve against `base`, the URL that served the page (the seed when None: the page was not redirected); the seed names the page."""
        seen: dict[str, dict] = {}
        for card in menu_cards(body, base or seed):
            if card.group != HOBBY or card.url in seen or not self.is_product_url(card.url):
                continue
            seen[card.url] = {"title": card.title, "model": card.model, "product_type": card.product_type,
                              "category": self.category_of(card.url, card.product_type, card.title), "mpn": self.mpn_of(card.model)}
        return list(seen.items())

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The page's specification table through the engine's HTML parser, then the charger readings of the module docstring.
        Assumes an English HTML product page of ISDT's 2026 theme. Held (a `held:` note) for a PDF (a Support-menu manual), a page in
        another language, a page without a table, a table whose Model No is not the part's, or a record without a field its
        category's schema requires."""
        brand = self.brand or self.publisher
        if not _is_html(cap):
            src = make_source(cap.url, self.publisher, self.publisher_class, self.licence, retrieved_at=cap.fetched_at)
            return CandidateRecord(category=category, brand=brand, mpn=mpn, name=name or f"{brand} {mpn}", source=src, capture=cap,
                                   notes=[HELD_PREFIX + MANUAL_PDF])
        html = content.decode("utf-8", "replace")
        locale = opengraph(html).get("og:locale")
        if locale and not locale.lower().startswith("en"):
            rec = ingest_capture(cap, b"", category, brand, mpn, self.publisher, self.publisher_class, self.licence, name)
            rec.notes.append(f"{HELD_PREFIX}the page is the {locale} version (og:locale): a URL without ?lang=en serves the Chinese page, "
                             "whose specification keys the engine's parser does not read")
            return rec
        table = spec_table(html)
        rec = ingest_capture(cap, (table or "").encode("utf-8"), category, brand, mpn, self.publisher, self.publisher_class, self.licence, name)
        if table is None:
            rec.notes.append(HELD_PREFIX + NO_SPEC_TABLE)
            return rec
        pairs = spec_pairs(table)
        printed = next((v for k, v in pairs.items() if _key(k).startswith("model no")), None)
        if printed is not None and self.mpn_of(printed) != mpn:
            rec.notes.append(f"{HELD_PREFIX}the table's Model No '{printed}' is not the part's MPN '{mpn}'")
            return rec
        self._mass_in_kilograms(rec, pairs, category)
        if category == Category.CHARGER.value:
            self._charger_readings(rec, pairs)
        missing = [f for f in REQUIRED_FIELDS[Category(category)] if f not in rec.fields]
        if missing:
            rec.notes.append(HELD_PREFIX + (NO_LIPO_CELLS if missing == ["cells_max"] else
                                            f"the specification table prints no {', '.join(missing)}, which the {category} schema requires"))
        return rec

    @staticmethod
    def _mass_in_kilograms(rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """A weight printed in kilograms ('About 3.5kg') as grams: the engine's normaliser reads the bare number as grams."""
        for k, v in pairs.items():
            if canonical_key(k, category) == "mass_g" and _KILOGRAMS.search(v) and "mass_g" in rec.fields:
                kg = number(v)
                if kg is None:
                    return
                rec.fields["mass_g"] = round(kg * 1000.0, 3)
                rec.notes.append(f"mass_g {rec.fields['mass_g']:g} from '{_label(k)}: {v}' (printed in kilograms)")
                return

    @staticmethod
    def _charger_readings(rec: CandidateRecord, pairs: dict[str, str]) -> None:
        """cells_max, channels and power_w from the charger's specification rows (module docstring); a field already filled stays."""
        for k, v in pairs.items():
            key = _key(k)
            if "cells_max" not in rec.fields and is_cell_count_key(key):
                cells = lipo_cells_max(v)
                if cells is not None:
                    rec.fields["cells_max"] = cells
                    rec.notes.append(f"cells_max {cells} from '{_label(k)}: {v}' (the range printed after the chemistries that name LiPo)")
                    rec.unmapped.pop(k, None)
            elif "channels" not in rec.fields and key == "charging current":
                n = channels_of(v)
                if n is not None:
                    rec.fields["channels"] = n
                    rec.field_derivation["channels"] = Derivation.COMPUTED
                    rec.notes.append(f"channels {n} from '{_label(k)}: {v}' (the charging current printed per channel, times {n})")
                    rec.unmapped.pop(k, None)
            elif "power_w" not in rec.fields and key in POWER_KEYS:
                w = single_power(v)
                if w is not None:
                    rec.fields["power_w"] = w
                    rec.notes.append(f"power_w {w:g} from '{_label(k)}: {v}'")
                    rec.unmapped.pop(k, None)
                else:
                    rec.notes.append(f"power_w not filed: '{_label(k)}: {v}' gives the charging power per supply or per channel, which "
                                     "the schema's one power_w does not state")


def _is_html(cap: RawCapture) -> bool:
    ctype = cap.content_type.split(";")[0].strip().lower()
    return ctype in ("text/html", "application/xhtml+xml") or (ctype in ("", "application/octet-stream") and cap.path.lower().endswith((".html", ".htm")))


ISDT = register(ISDTAdapter(
    name="isdt", hosts=("isdt.co",), publisher="ISDT", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(HOME,), product_url_patterns=(PRODUCT_URL,), brand="ISDT", status="built",
    extra={"sitemap": "https://www.isdt.co/sitemap_index.xml (named by robots.txt; bare URLs that serve the Chinese page, no product types: not a seed)",
           "shop": "https://isdtshop.com (the menu's 'Shop'; another host with no register row, not read)",
           "manuals": "https://www.isdt.co/down/pdf/<model>.pdf (linked from the Support menu of every page; held when filed)"},
    note="WordPress site; terms: none published (no terms, conditions or privacy page in any page's footer; the After-sales service policy "
         "covers the warranty only), no licence published (footer 'Copyright © 2025 Isdt Inc. All rights reserved.': licence unknown), robots "
         "allow every path (register 2026-11-09). Discovery: the English home page's product menu, Hobby group; the AC, AC+DC and DC charger "
         "subcategories name chargers, the rest is held. Specification table: mass_g and dims by the engine's parser; cells_max (the LiPo "
         "range), channels (per-channel current times N, computed) and power_w (one printed figure only) by the adapter, each with the printed "
         "row in the notes; no pack connector is printed. Support-menu manual PDFs are held."))
