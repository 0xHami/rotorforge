"""RadioLink (pub-radiolink): radiolink.com is RadioLink's own site (https://www.radiolink.com/ answers 302 to /en): a site builder's
server-rendered pages behind nginx, no store platform, no JSON-LD. Terms: none published. The home page links no terms, conditions,
privacy or legal page, every page read closes with 'Copyright © 2025 RadioLink All Rights Reserved.', and the one page the site calls
a policy, 'After-Sales Service Policies' (/en/service), covers support only. So the terms are silent and the licence unknown: no page
grants one and the footer reserves all rights. robots.txt is 'User-agent: *' with an empty 'Disallow:', so every path is allowed. It
names no sitemap, and /sitemap.xml answers 200 with the site's catch-all page, which is what the site answers for any path it does not
have (register row read 2026-11-09).

Discovery reads the home page's mega-menu (`ul#title-ul`), which lists every product under the publisher's headings (RADIO, FC SYSTEM,
AIRCRAFT, ENTERPRISE, CHARGER, ESC, RECEIVER, then the support, about and comparison menus). Inside a heading, the subheadings and the
product lists are separate blocks that the site builder places by absolute position, so a list belongs to the subheading at its left
edge, the nearest one above it. The 'NEW' badges are left aside. Filed: RADIO > Aircraft Transmitters (-AT Series, -T Series) as radio;
RECEIVER > Receivers (both families) and ELRS Receiver as receiver; FC SYSTEM > Flight Controller(Mission Planner) as flight_controller;
FC SYSTEM > GPS as gps. Not filed: Surface Transmitters (pistol grips for cars and boats), ELRS Long-range Module (a module for a
handset's bay; the schema has no such part), Wireless Trainer System, Telemetry Module, FC for Fixed Wing (the catalogue builds quads
and hexas), RTK Kit (its links name a rover and a ground base station), 12C Boards, Digital Video Transmission Adapter Board, the
complete aircraft and ENTERPRISE. The ESC headings, the battery chargers and the ultrasonic sensors wait for a saved page of their own:
their schemas require channels, cells_max and kind, and no reader here has been checked against a RadioLink page of them.

A product's specification sits on its Specs tab. Discovery files '<product page>_specifications', the tab the saved T8S page and the
ELRS 915MHz Receiver page name. `parse_specs` files a page only when the page's own Specs tab names that page. The F722's tab names
f722_new_specifications, a page set the menu does not link, so f722_specifications is held with that link in the reason; so is the
site's catch-all page, which has no Specs tab. The MPN is the menu's name for the product in upper case ('T8S(BT)', 'ELRS(915MHZ)');
RadioLink publishes no SKU, and a URL slug is not a model ('rover' is the ANT-M7).

What a specification page publishes: its first table is the product's (the T8S page's second table is its bundled R8EF receiver's).
Rows of two cells (key, value) and of three (section, key, value) go as key and value to the engine's HTML parser, which reads Weight
(mass_g), Dimension (dims), Processor (mcu), UART Port (uarts), Input Voltage (cells) and, on a flight controller, Barometer (has_baro
from a part number or a yes or no alone: 'SPL06' on the F722, the part name kept unmapped). The adapter reads, from the same rows, what the
normaliser has no reader for. On a radio: protocol is the 'Spread Spectrum' line verbatim when it names FHSS or DSSS (RadioLink's own
link: a handset and its receivers print the same line), bands_mhz are the bands 'Output Frequency' prints inside the limits it prints,
and channels is the count 'Channels' starts with. On a receiver: an ELRS receiver (its name or its compatible transmitters name ELRS
or ExpressLRS) takes protocol ELRS, and its 'Protocol' row (CRSF, the serial line to the flight controller) goes to output_protocol;
any other receiver takes the 'Spread Spectrum' line as protocol and 'Signals' as output_protocol. band_mhz is the one band 'Output
Frequency' prints, or the one band among several that the product's name prints ('ELRS 915MHz Receiver' against '915MHz FCC/ 868MHz
EU'); otherwise it is left out and the record is held. On a flight controller: firmware_support from 'Firmware Type', motor_outputs
from 'Channel Output: M1 - M8', bec from 'BEC: 3.3V/300mA; ...'. Guards: dims are left out unless the row prints three millimetre
figures ('20*11mm(0.79"*0.43")' would give an inch figure as the third side). imus are left out when the gyro row joins two models with
a slash, which can name alternatives. Only the category's own fields are kept: a handset's 'Operating Voltage: 3.7- 4.2V' is no pack.
RF output power is printed ('Transmitter Power: <100mW(20dBm)') but neither the radio nor the receiver schema has a field for it, so it
stays in the record's unmapped fields. A page that lacks a field its category requires is held with the reason."""
from __future__ import annotations

import html as htmllib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.normalise import canonical_key
from rotorforge_engine.schema.components import CATEGORY_MODEL, REQUIRED_FIELDS, Category, ComponentBase
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SITE = "https://www.radiolink.com/"
HOME = SITE + "en"  # the seed: https://www.radiolink.com/ answers 302 to it
SPECS_SUFFIX = "_specifications"
PRODUCT_PAGE = re.compile(r"https://www\.radiolink\.com/en/[A-Za-z0-9_.-]+")  # (fullmatch) a menu link to a product's own page
SPECS_PAGE = r"(?<![\w.])(?:www\.)?radiolink\.com/en/[A-Za-z0-9_.-]+_specifications/?$"

# (menu heading, start of the subheading) -> catalogue category, lower case; every other heading names no part (module docstring)
MENU_CATEGORY: tuple[tuple[str, str, str], ...] = (
    ("radio", "aircraft transmitters", "radio"),  # '-AT Series', '-T Series'
    ("receiver", "receivers", "receiver"),  # 'Receivers - compatible with AT10II, ...', 'Receivers - T16D, T12D, T8FB, T8S; ...'
    ("receiver", "elrs receiver", "receiver"),
    ("fc system", "flight controller", "flight_controller"),  # 'Flight Controller(Mission Planner)'
    ("fc system", "gps", "gps"),
)
# a list sits under its subheading's left edge give or take the builder's rounding (3.51 rem under 3.6 on the saved menu); the closest
# two subheadings of one heading stand 0.74 rem apart (FC SYSTEM's 12C Boards at 12.86, FC for Fixed Wing at 13.6)
LEFT_EDGE_SLACK_REM = 0.15
# the fields this adapter files for a ground item (GroundItem also carries a charger's cells_max and a misc part's kind) and a receiver
OWN_FIELDS: dict[str, frozenset[str]] = {
    "radio": frozenset({"protocol", "bands_mhz", "channels", "mass_g", "dims"}),
    "receiver": frozenset({"protocol", "band_mhz", "output_protocol", "mass_g", "dims"}),
}
FIRMWARE = {"betaflight": "betaflight", "inav": "inav", "ardupilot": "ardupilot", "px4": "px4"}  # the schema's names, as printed
# the engine normaliser's key behind a field it files under another name ('Input Voltage: 3-6S' is its key cells, filed as two fields)
PARSER_KEY = {"cells_min": "cells", "cells_max": "cells", "stator_dia_mm": "stator", "stator_len_mm": "stator", "prop_min_in": "prop_range",
              "prop_max_in": "prop_range", "mount_screw": "mount_patterns"}
RADIOLINK_LINK = re.compile(r"\b(?:FHSS|DSSS)\b")
ELRS_WORD = re.compile(r"\b(?:ELRS|ExpressLRS)\b", re.I)
# the figures a dimension row prints before its millimetre unit: '162.5*95.5*57mm(6.4 "*3.76"*2.24")' -> 162.5, 95.5, 57
MILLIMETRE_FIGURES = re.compile(r"\s*((?:\d+(?:\.\d+)?\s*[x×*]\s*)*\d+(?:\.\d+)?)\s*mm\b", re.I)

NO_SPECS_TAB = ("the page has no Specs tab, so it is no product's specification page (the site answers a path it does not have with "
                "its catch-all page)")
NO_TABLE = "the page carries no specification table"
NAMED_BY_MENU = ("a RadioLink part is named by the home page's menu, which discovery files with the part's specification page; this "
                 "record carries no menu entry; capture saved, a human names the part")


@dataclass(frozen=True)
class MenuEntry:
    """One product link of the home page's menu: its heading, the subheading above its list, its page and the menu's name for it."""

    heading: str
    subheading: str | None
    url: str
    name: str

    @property
    def product_type(self) -> str:
        """'RADIO > Aircraft Transmitters -T Series': the menu path `category_of` reads."""
        return f"{self.heading} > {self.subheading}" if self.subheading else self.heading


def _text(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el is not None else ""


def _key(text: str) -> str:
    """A printed label or heading as compared here: lower case, whitespace collapsed, a trailing colon (ASCII or full width) dropped."""
    return re.sub(r"\s+", " ", text.strip().lower()).rstrip(":：").strip()


def _said(label: str, value: str) -> str:
    """A row as a note quotes it, 'Label: value', whether the page prints the label with its colon or without."""
    return f"'{label.strip().rstrip(':：').strip()}: {value}'"


def _rem(style: str | None, prop: str) -> float | None:
    m = re.search(rf"(?:^|;)\s*{prop}:\s*(-?\d+(?:\.\d+)?)rem", style or "")
    return float(m.group(1)) if m else None


def _position(style: str | None) -> tuple[float, float] | None:
    left, top = _rem(style, "left"), _rem(style, "top")
    return (left, top) if left is not None and top is not None else None


def subheading_for(position: tuple[float, float], subheadings: list[tuple[tuple[float, float], str]]) -> str | None:
    """The subheading a product list sits under: of those above the list whose left edge is the list's or left of it (give or take
    `LEFT_EDGE_SLACK_REM`), the one furthest right, then the lowest. None when no subheading is above the list. Assumes the builder's
    layout of the saved menu: each column of lists starts at its subheading's left edge."""
    left, top = position
    above = [(pos, text) for pos, text in subheadings if pos[1] < top and pos[0] <= left + LEFT_EDGE_SLACK_REM]
    if not above:
        return None
    return max(above, key=lambda h: (h[0][0], h[0][1]))[1]


def menu_entries(html: str, base: str = HOME) -> list[MenuEntry]:
    """Every product link of the page's mega-menu with its heading and subheading, in menu order; [] when the page has no menu.
    Assumes RadioLink's 2026 builder markup: `ul#title-ul` holds one `li` per heading, whose first `a.nav-top-text` is the heading and
    whose `div.context` holds the subheadings (`div.pfont.bookDiv`) and the product lists (`div.ImageUlList`), each placed by the
    `left` and `top` of its style; a product's name is its `ImageList_description` text."""
    soup = BeautifulSoup(html, "lxml")
    menu = soup.find("ul", id="title-ul")
    if menu is None:
        return []
    out: list[MenuEntry] = []
    for li in menu.find_all("li", recursive=False):
        top = li.find("a", class_="nav-top-text")
        context = li.find("div", class_="context")
        if top is None or context is None:
            continue
        subheadings: list[tuple[tuple[float, float], str]] = []
        lists: list[tuple[tuple[float, float], list[tuple[str, str]]]] = []
        for div in context.find_all("div"):
            classes = div.get_attribute_list("class")
            pos = _position(str(div.get("style") or ""))
            if pos is None:
                continue
            if "bookDiv" in classes:
                text = _text(div)
                if text and text.upper() != "NEW":
                    subheadings.append((pos, text))
            elif "ImageUlList" in classes:
                lists.append((pos, [(str(a["href"]), _text(a.find(class_="ImageList_description"))) for a in div.find_all("a", href=True)]))
        for pos, items in lists:
            sub = subheading_for(pos, subheadings)
            out += [MenuEntry(_text(top), sub, urljoin(base, href), name) for href, name in items if name]
    return out


def spec_rows(html: str) -> list[tuple[str, str]]:
    """The key/value rows of the page's first table, as printed: a row of two cells is (key, value), a row of three (section, key,
    value) gives its last two; empty cells and other rows are left out. [] when the page has no table. Assumes the first table is
    the product's own (on the saved T8S page the second is its bundled receiver's)."""
    table = BeautifulSoup(html, "lxml").find("table")
    if table is None:
        return []
    rows: list[tuple[str, str]] = []
    for tr in table.find_all("tr"):
        cells = [_text(c) for c in tr.find_all(["td", "th"])]
        if len(cells) not in (2, 3):
            continue
        key, value = cells[-2], cells[-1]
        if key and value:
            rows.append((key, value))
    return rows


def two_column(rows: list[tuple[str, str]]) -> str:
    """The rows as a two-column table, the layout the engine's HTML parser reads; the text is the page's, escaped."""
    return "<table>" + "".join(f"<tr><td>{htmllib.escape(k)}</td><td>{htmllib.escape(v)}</td></tr>" for k, v in rows) + "</table>"


def specs_tabs(html: str) -> list[str]:
    """The links of the page's own 'Specs' tab (the product tab bar's `a.nav-top-text`); [] when the page has none."""
    soup = BeautifulSoup(html, "lxml")
    return [str(a["href"]) for a in soup.find_all("a", class_="nav-top-text", href=True) if _text(a).lower() in ("specs", "specifications")]


def same_page(a: str, b: str) -> bool:
    """The same page with scheme, www., letter case and a trailing slash aside."""
    def k(u: str) -> tuple[str, str]:
        s = urlsplit(u)
        return s.netloc.lower().removeprefix("www."), s.path.rstrip("/").lower()
    return k(a) == k(b)


# ------------------------------------------------------------------ frequencies, as printed
_RANGE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(ghz|mhz)?\s*(?:~|–|-|\bto\b)\s*(\d+(?:\.\d+)?)\s*(ghz|mhz)\b", re.I)
_LIST = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)+)\s*(ghz|mhz)\b", re.I)
_BAND = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(ghz|mhz)\b", re.I)


def _mhz(figure: str, unit: str) -> float:
    return float(figure) * (1000.0 if unit.lower() == "ghz" else 1.0)


def frequencies(text: str) -> tuple[list[float], list[tuple[float, float]]]:
    """(bands, limits) in MHz, each figure in the unit printed with it: a range ('2400MHz~2483.5MHz', '2400~2483.5MHz') gives limits,
    a list sharing one unit ('868/915MHz') or a figure with its unit ('2.4GHz', '915MHz FCC/ 868MHz EU') gives bands, in printed
    order without repeats. A figure without a unit is no frequency."""
    limits: list[tuple[float, float]] = []
    for m in _RANGE.finditer(text):
        lo, hi = _mhz(m.group(1), m.group(2) or m.group(4)), _mhz(m.group(3), m.group(4))
        limits.append((min(lo, hi), max(lo, hi)))
    rest = _RANGE.sub(" ", text)
    bands: list[float] = []
    for m in _LIST.finditer(rest):
        bands += [_mhz(f, m.group(2)) for f in re.split(r"\s*/\s*", m.group(1))]
    bands += [_mhz(m.group(1), m.group(2)) for m in _BAND.finditer(_LIST.sub(" ", rest))]
    return list(dict.fromkeys(bands)), limits


def _mhz_text(values: Iterable[float]) -> str:
    return ", ".join(f"{v:g}" for v in values)


# ------------------------------------------------------------------ what a category's record needs
def required_fields(category: str) -> list[str]:
    """The fields a record of the category cannot be filed without: those its model requires and those the sourced gate requires
    (`REQUIRED_FIELDS`), identity fields aside."""
    model = CATEGORY_MODEL[Category(category)]
    needed = [k for k, f in model.model_fields.items() if f.is_required() and k not in ComponentBase.model_fields]
    return list(dict.fromkeys(needed + REQUIRED_FIELDS.get(Category(category), [])))


def own_fields(category: str) -> frozenset[str]:
    """The fields this adapter files for the category: `OWN_FIELDS`, else every field of the category's model."""
    return OWN_FIELDS.get(category) or frozenset(CATEGORY_MODEL[Category(category)].model_fields)


class RadioLinkAdapter(SourceAdapter):
    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """The specification pages of the products the home page's menu names under a filed heading, with the menu's name, the menu
        path, the category and the MPN; other menu entries are left out. Assumes each product's Specs tab is its page with
        '_specifications' appended, as on the saved pages; `parse_specs` checks that tab on the page it reads. Relative links resolve against `base`, the URL that served the page (the seed when None: the page was not redirected); the seed names the page."""
        found: dict[str, dict] = {}
        for e in menu_entries(body, base or seed):
            if not PRODUCT_PAGE.fullmatch(e.url):
                continue
            category = self.category_of(e.url, e.product_type, e.name)
            if category is None:
                continue
            found.setdefault(e.url + SPECS_SUFFIX, {"title": e.name, "product_type": e.product_type, "category": category,
                                                    "mpn": self.mpn_of(e.name), "product_page": e.url})
        return list(found.items())

    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The category of a menu entry from its heading and subheading (`product_type`, 'RADIO > Aircraft Transmitters -T Series', as
        `index_entries` writes it): `MENU_CATEGORY`, else None. Assumes the publisher's menu is the only naming source: a URL, a
        title or a tag alone names nothing. Overrides the shared keyword guess, which would file a trainer cable or a telemetry
        module by a keyword in its name."""
        if not product_type or ">" not in product_type:
            return None
        heading, _, sub = product_type.partition(">")
        h, s = _key(heading), _key(sub)
        return next((cat for mh, start, cat in MENU_CATEGORY if h == mh and s.startswith(start)), None)

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The menu's name for the product, whitespace collapsed, in upper case ('T8S(BT)', 'AT9S PRO'); None without one. Assumes
        `title` is that name: RadioLink publishes no SKU, and a page's slug is not its model ('rover' is the ANT-M7, '15a_esc' the
        RE15A 2S). Overrides the shared default, which takes any SKU it is given."""
        name = re.sub(r"\s+", " ", title or "").strip()
        return name.upper() or None

    def name_from_page(self, html: str, url: str) -> dict:
        """Nothing: a RadioLink part is named by the menu entry discovery files it under, never by a page's own titles, which carry
        no model code of their own ('T8S Specifications-Radiolink Electronic Limited'). The record is held with the reason."""
        return {"title": None, "category": None, "mpn": None, "named_by": {}, "held": NAMED_BY_MENU}

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The product's specification table through the engine's HTML parser, then the readings and guards the module docstring
        lists. Assumes a specification page of RadioLink's 2026 site. Held (a `held:` note) when the page's own Specs tab is not
        this page, when it has no table, or when a field the category requires is absent; the fields read are kept on the record
        either way, so the reason can be checked."""
        html = content.decode("utf-8", "replace")
        rows = spec_rows(html)
        label = name if not name or name.lower().startswith((self.brand or "").lower()) else f"{self.brand} {name}"
        rec = ingest_capture(cap, two_column(rows).encode("utf-8"), category, self.brand or self.publisher, mpn, self.publisher,
                             self.publisher_class, self.licence, label)
        tabs = specs_tabs(html)
        if not tabs:
            rec.notes.append(HELD_PREFIX + NO_SPECS_TAB)
        elif not any(same_page(t, cap.url) for t in tabs):
            rec.notes.append(f"{HELD_PREFIX}the page's own Specs tab names {tabs[0]}, not this page, so this page is not filed as the "
                             "product's specification")
        if not rows:
            rec.notes.append(HELD_PREFIX + NO_TABLE)
            return rec
        pairs: dict[str, str] = {}
        for k, v in rows:
            pairs.setdefault(k, v)  # the first row of a label wins, as in the engine's parser
        self._dims_guard(rec, pairs, category)
        reader = {"radio": self._radio, "receiver": self._receiver, "flight_controller": self._flight_controller}.get(category)
        if reader is not None:
            reader(rec, pairs, name)
        self._keep_own_fields(rec, pairs, category)
        self._keep_unread_rows(rec, pairs, category)
        missing = [f for f in required_fields(category) if f not in rec.fields]
        if missing:
            rec.notes.append(f"{HELD_PREFIX}the page gives no {', '.join(missing)}, which a {category.replace('_', ' ')} record needs")
        return rec

    # -------------------------------------------------------------- readings
    @staticmethod
    def _row(pairs: dict[str, str], *labels: str) -> tuple[str, str] | None:
        """The first row whose label is one of `labels` (compared by `_key`), as (printed label, value)."""
        for k, v in pairs.items():
            if _key(k) in labels:
                return k, v
        return None

    @staticmethod
    def _set(rec: CandidateRecord, field: str, value: object, note: str, label: str | None = None) -> None:
        """File a value the page prints, with the note naming its row; the row it was read from leaves the unmapped fields."""
        rec.fields[field] = value
        rec.field_derivation[field] = Derivation.PARSED_HTML  # a printed value, in the schema's unit or vocabulary
        rec.notes.append(note)
        if label is not None:
            rec.unmapped.pop(label, None)

    @staticmethod
    def _drop(rec: CandidateRecord, pairs: dict[str, str], category: str, fields: Iterable[str], note: str) -> None:
        """Leave fields out with the note; the rows the engine's parser read them from go back to the unmapped fields, as printed, so
        nothing the page prints is lost."""
        fields = list(fields)
        for f in fields:
            rec.fields.pop(f, None)
            rec.field_derivation.pop(f, None)
        keys = {PARSER_KEY.get(f, f) for f in fields}
        for k, v in pairs.items():
            if canonical_key(k, category) in keys:
                rec.unmapped.setdefault(k, v)
        rec.notes.append(note)

    def _dims_guard(self, rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """Leave out dims unless the row they came from prints three figures before its millimetre unit, the three the parser read."""
        if "dims" not in rec.fields:
            return
        keys = [k for k in pairs if canonical_key(k, category) == "dims"]
        if not keys:
            return
        printed = pairs[keys[-1]]  # the parser keeps the last dimension row
        mm = MILLIMETRE_FIGURES.match(printed)
        figures = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", mm.group(1))] if mm else []
        d = rec.fields["dims"]
        if figures != [d.get("l_mm"), d.get("w_mm"), d.get("h_mm")]:
            self._drop(rec, pairs, category, ["dims"], f"dims left out: {_said(keys[-1], printed)} prints {len(figures)} millimetre figures, "
                       "so the parser's third side would not be one")

    def _protocol_from_spread_spectrum(self, rec: CandidateRecord, pairs: dict[str, str]) -> None:
        row = self._row(pairs, "spread spectrum")
        if row and RADIOLINK_LINK.search(row[1]):
            self._set(rec, "protocol", row[1].strip(), f"protocol '{row[1].strip()}' from {_said(*row)} (RadioLink's own link, printed alike "
                      "by a handset and the receivers it binds)", row[0])

    def _radio(self, rec: CandidateRecord, pairs: dict[str, str], name: str | None) -> None:
        self._protocol_from_spread_spectrum(rec, pairs)
        row = self._row(pairs, "output frequency", "frequency")
        if row:
            bands, limits = frequencies(row[1])
            inside = [b for b in bands if all(lo <= b <= hi for lo, hi in limits)]
            if inside:
                self._set(rec, "bands_mhz", inside, f"bands_mhz {_mhz_text(inside)} from {_said(*row)}", row[0])
        row = self._row(pairs, "channels", "channel")
        m = re.match(r"\s*(\d+)\s*-?\s*channels?\b", row[1], re.I) if row else None
        if row and m:
            self._set(rec, "channels", int(m.group(1)), f"channels {m.group(1)} from {_said(*row)}", row[0])

    def _receiver(self, rec: CandidateRecord, pairs: dict[str, str], name: str | None) -> None:
        product = self._row(pairs, "product name")
        product_name = product[1] if product else (name or "")
        compatible = self._row(pairs, "compatible transmitter", "compatible transmitters")
        said = ([_said(*product) if product else f"the menu's name '{name}'"] if ELRS_WORD.search(product_name) else [])
        if compatible and ELRS_WORD.search(compatible[1]):
            said.append(_said(*compatible))
        if said:
            self._set(rec, "protocol", "ELRS", f"protocol ELRS from {' and '.join(said)}")
            out = self._row(pairs, "protocol")
            if out and not ELRS_WORD.search(out[1]):
                self._set(rec, "output_protocol", out[1].strip(), f"output_protocol '{out[1].strip()}' from {_said(*out)} (the serial line an "
                          "ELRS receiver speaks to the flight controller; the link itself is ELRS)", out[0])
        else:
            self._protocol_from_spread_spectrum(rec, pairs)
            out = self._row(pairs, "signals", "signal output")
            if out and "protocol" in rec.fields:
                self._set(rec, "output_protocol", out[1].strip(), f"output_protocol '{out[1].strip()}' from {_said(*out)}", out[0])
        row = self._row(pairs, "output frequency", "frequency")
        if row is None:
            return
        bands, limits = frequencies(row[1])
        inside = [b for b in bands if all(lo <= b <= hi for lo, hi in limits)]
        if len(inside) == 1:
            self._set(rec, "band_mhz", inside[0], f"band_mhz {inside[0]:g} from {_said(*row)}", row[0])
        elif inside:
            named = [b for b in frequencies(product_name)[0] if b in inside]
            if len(named) == 1:
                self._set(rec, "band_mhz", named[0], f"band_mhz {named[0]:g}: of the {len(inside)} bands {_said(*row)} prints, the one the "
                          f"product's name prints ('{product_name}')", row[0])
            else:
                rec.notes.append(f"band_mhz left out: {_said(*row)} prints {len(inside)} bands ({_mhz_text(inside)} MHz) and the product's "
                                 "name prints none of them alone")
        else:
            rec.notes.append(f"band_mhz left out: {_said(*row)} prints no band inside the limits it prints")

    def _flight_controller(self, rec: CandidateRecord, pairs: dict[str, str], name: str | None) -> None:
        row = self._row(pairs, "firmware type", "firmware")
        if row:
            names = [t.strip().lower() for t in re.split(r",|/|&|\band\b", row[1]) if t.strip()]
            known = list(dict.fromkeys(FIRMWARE[n] for n in names if n in FIRMWARE))
            if known:
                self._set(rec, "firmware_support", known, f"firmware_support {', '.join(known)} from {_said(*row)}", row[0])
        row = self._row(pairs, "channel output", "motor output", "motor outputs")
        m = re.fullmatch(r"\s*M1\s*(?:-|~|–|to)\s*M(\d+)\s*", row[1], re.I) if row else None
        if row and m:
            self._set(rec, "motor_outputs", int(m.group(1)), f"motor_outputs {m.group(1)} from {_said(*row)}", row[0])
        row = self._row(pairs, "bec")
        if row:
            outputs = [{"voltage_v": float(v), "current_a": float(a) / (1000.0 if unit.lower() == "ma" else 1.0)}
                       for v, a, unit in re.findall(r"(\d+(?:\.\d+)?)\s*V\s*/\s*(\d+(?:\.\d+)?)\s*(mA|A)\b", row[1], re.I)]
            if outputs:
                said = "; ".join(f"{o['voltage_v']:g} V {o['current_a']:g} A" for o in outputs)
                self._set(rec, "bec", outputs, f"bec {said} from {_said(*row)}", row[0])
        gyro = self._row(pairs, "gyro", "imu", "gyroscope")
        if "imus" in rec.fields and gyro and "/" in gyro[1]:
            self._drop(rec, pairs, "flight_controller", ["imus"], f"imus left out: {_said(*gyro)} joins models with a slash, which can name "
                       "alternatives as well as two parts on the board")

    @staticmethod
    def _keep_unread_rows(rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """Keep unmapped, as printed, every row whose label the engine's parser knows but from which no field was filed (the
        normaliser takes 'Operating Voltage: 3-15V' as a cell count it cannot read and keeps it nowhere)."""
        filed = {PARSER_KEY.get(f, f) for f in rec.fields}
        for k, v in pairs.items():
            key = canonical_key(k, category)
            if key is not None and key not in filed:
                rec.unmapped.setdefault(k, v)

    def _keep_own_fields(self, rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """Leave out what the engine's parser read into a field this adapter does not file for the category (a handset's own supply
        voltage read as cells), the printed rows kept unmapped."""
        own = own_fields(category)
        dropped = {k: v for k, v in rec.fields.items() if k not in own}
        if dropped:
            self._drop(rec, pairs, category, dropped, f"left out, not fields this adapter files for a {category.replace('_', ' ')}: "
                       + ", ".join(f"{k} {v}" for k, v in dropped.items()))


RADIOLINK = register(RadioLinkAdapter(
    name="radiolink", hosts=("radiolink.com",), publisher="RadioLink", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(HOME,), product_url_patterns=(SPECS_PAGE,), brand="RadioLink", status="built",
    extra={"menu": "the home page's mega-menu (ul#title-ul): products under the publisher's headings",
           "specs_tab": "<product page>_specifications, filed only when the page's own Specs tab names it",
           "not_read": "radiolink.com.cn (the Chinese site, linked for the animated manual; no register row)"},
    note="terms: none published (no terms, privacy or legal page; footer 'Copyright © 2025 RadioLink All Rights Reserved.'; the After-Sales "
         "Service Policies page covers support only), licence unknown, robots allow every path (register 2026-11-09). Discovery: the home "
         "page's menu (aircraft transmitters, receivers, multirotor flight controllers, GPS) and each product's Specs tab; a page whose own "
         "Specs tab names another page is held (the F722's names f722_new_specifications). Read: protocol, bands_mhz, channels and mass_g on a "
         "radio; protocol, band_mhz, output_protocol and mass_g on a receiver (an ELRS receiver's 'Protocol: CRSF' is its output); mass_g, "
         "mcu, uarts, cells, firmware_support, motor_outputs and bec on a flight controller. RF output power is printed, but no schema field "
         "takes it"))

ADAPTERS = (RADIOLINK,)
