"""Matek Systems (mateksys.com): a WordPress site on the Enfold theme served by IIS, no shop (product pages are the theme's portfolio
post type, `?portfolio=<slug>`). Terms: none published (the menu and the footer name no terms, privacy or legal page; the footer's
only statement is '© Copyright - Matek Systems'); robots.txt answers IIS's 404 page (none); licence unknown (register row read
2026-11-09). The plain HTTP client gets every page whole: the 2026-10-10 'JavaScript-only shell' verdict was the block detector
reading the first 20,000 bytes of the home page, whose head alone runs to byte 23,766 of inline script and style (9 visible words
in that prefix; the detector reads the whole body since 2026-11-07). So the route is http, ahead of the browser in the order of
access.

Discovery is the Products page (`?page_id=2270`): one tab per Matek category (All, NEW, PDB & BEC, Flight Controller, GNSS,
AirSpeed, CAN Peripherals, mLRS & ELRS, Current sensor, HV, EOL), each a portfolio grid whose entries carry the product link, the
title and the product's Matek categories as sort classes (`regulator_sort` is 'PDB & BEC', `fc_sort` 'Flight Controllers',
`gnss_sort` 'GNSS', `sensors_sort` 'Sensors', `dronecan_sort`, `elrs_sort`, `mlrs_sort`, `others_sort`, `hv_sort`, `new_sort`,
`ardupilot_sort`, `discontinued_sort`). The category tabs are complete on the first page; only the All and EOL tabs page on. A
product Matek lists as discontinued (the `discontinued` category, most titles also marked '(EOL)') is not filed: the publisher no
longer offers it. The only optical-flow product, '(EOL) Optical Flow 3901-L0X', is one of them, and no rangefinder is listed.

Category: from the title, and it must agree with Matek's own category when the listing gives one ('PDB & BEC' holds regulators and
PDBs, GNSS holds GNSS receivers and a magnetometer, Sensors the airspeed sensors, the receiver series receivers, DroneCAN a CAN
GNSS). 'Flight Controller' names a flight controller; GNSS or GPS a gps; airspeed, optical flow, lidar, rangefinder, magnetometer
or compass a sensor; a BEC that is the product itself (not 'w/ ... BEC') a regulator; the word PDB a pdb, except a servo PDB (it
carries a BEC's output to servos, not the pack to the ESCs); 'Receiver' a receiver. Power modules, current sensors, CAN nodes and
adapters, TX modules and the CAN PDB name no part. MPN: the title's model code (a hyphenated token that starts with a letter and
holds a digit: BEC12S-PRO, H7A3-SLIM, M9N-5883, R24-D), else the portfolio slug, which is Matek's own key for the page
(pdb-hex, mbec12s, svpdb-12s, can-l431).

What a product page publishes: the specification as `<ul>` lists inside `<main>` (no table, no JSON-LD), mostly 'Key: value'
lines and some bare phrases. The engine's key/value parser is trusted there for mass and dimensions ('Weight: 7g', 'Dimensions:
36 x 36 x 5 mm') and a flight controller's mounting, MCU (the part number before the first comma) and IMU, each field kept with
the 'Key: value' line it was read from in the notes; a GNSS page's 'UART baudrate: 38400' is not a UART count. Everything else
the parser read goes back to the unmapped lines, and a link line it cuts at the URL's colon ('ArduPlane https://firmware...')
is made whole again (label -> URL). A cell range comes only from a line that prints a cell count, through the engine's
`cells_range`: 'Input voltage range: 6~60V (2~12S LiPo)', or Matek's own key 'Vbat Input: 6~36V (2~8S LiPo)', which the
adapter maps (the normaliser does not); a supply voltage is never turned into cells. The adapter reads, each with the printed
line in the notes: mass and size from 'Size & Weight: 35 x 24 x 5.5mm, 5g' or bare lines ('14.5g',
'32mm*32mm*10mm'); a regulator's input range ('Wide 9V to 55V Operating Input Range'), its default output voltage ('3x Output
voltage options, 5.2V, 8V or 12V. Default 5.2V.') and continuous current ('continuous output current of up to 5A'); a PDB's
continuous rating ('PDB/current sense resistor: 140A cont, 264A burst.') and its BEC's default output ('Vx= 5V by default,
Continuous 5 Amps'); a GNSS module's constellations ('GNSS NEO-M9N (GPS, GLONASS, Galileo and BeiDou)'), compass ('Magnetic
Compass QMC5883L/QMC5883P') and receiver interface ('UART(TX, RX) interface for GNSS NEO-M9N'); a flight controller's UART, PWM
output and CAN counts from the specification lines ('6x Uarts (1,2,3,4, 5, 6) ...', '11x PWM outputs', '1x CAN'; never from the
ArduPilot mapping table, where '8 UART' is a table cell beside a row label), its barometer, OSD and blackbox lines, its BEC
outputs ('BEC: 5V 2A cont. (Max.3A)') and the firmware its lines name ('ArduPilot: MATEKH7A3 (4.6 or newer)'). A page from
whose specification the adapter reads no value for a field that a record of its category requires is held with the reason: the
fields the sourced gate requires (`REQUIRED_FIELDS`: the mass of every category read here; a regulator's input range, output
voltage and current; a PDB's rating and cell count) and those the schema model requires, so no candidate is written that promote's
gate would refuse. Receiver and sensor pages are held unread, and so is a linked manual PDF: no saved Matek receiver page, sensor
page or manual is tested, so the adapter claims nothing about what one prints. Discovery still names those parts and the crawl
saves their pages verbatim, where `reparse` can read them without a new request."""
from __future__ import annotations

import html as htmllib
import re
from collections.abc import Iterable
from urllib.parse import parse_qs, urljoin, urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key, cells_range, normalise_record
from rotorforge_engine.schema.components import CATEGORY_MODEL, REQUIRED_FIELDS, Category
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, page_text

SITE = "https://www.mateksys.com/"
PRODUCTS_PAGE = SITE + "?page_id=2270"

NO_MAIN = "the page carries no <main> element, where Matek's product pages print their specification"
PDF_NOT_READ = "a Matek manual PDF: not read, since no saved Matek manual is tested; the product page carries the specification"
# categories Matek lists whose product pages are not read: no saved page of either is tested (module docstring)
NOT_READ: dict[str, str] = {
    "receiver": "a Matek receiver page: not read, since no saved Matek receiver page is tested (a receiver record needs its protocol and band)",
    "sensor": "a Matek sensor page: not read, since no saved Matek sensor page is tested (a sensor record needs its kind)",
}

# ---------------------------------------------------------------- the listing: Matek's categories and the grid entries
# Matek's portfolio categories (sort-class slugs on the Products page) and the engine categories each may hold
MATEK_CATEGORIES: dict[str, tuple[str, ...]] = {
    "fc": ("flight_controller",), "gnss": ("gps", "sensor"), "sensors": ("sensor",), "regulator": ("regulator", "pdb"), "dronecan": ("gps",),
    "elrs": ("receiver",), "mlrs": ("receiver",), "others": (),
}
DISCONTINUED = "discontinued"
_GRID_ENTRY = re.compile(r"<div\s+data-ajax-id='\d+'\s+class='([^']*\bgrid-entry\b[^']*)'\s*>(.*?)</article>", re.S)
_ENTRY_TITLE = re.compile(r"<h3\b[^>]*>\s*<a\b[^>]*?\bhref=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S)

# ---------------------------------------------------------------- naming rules on Matek's titles
_FLIGHT_CONTROLLER = re.compile(r"\bflight\s+controller\b", re.I)
_GNSS = re.compile(r"\b(?:GNSS|GPS)\b", re.I)
SENSOR_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("airspeed", re.compile(r"\bair\s?speed\b", re.I)), ("optical_flow", re.compile(r"\boptical\s+flow\b", re.I)),
    ("rangefinder", re.compile(r"\blidar\b|\brange\s?finder\b", re.I)), ("compass", re.compile(r"\bmagnetometer\b|\bcompass\b", re.I)),
)
_BEC = re.compile(r"\bU?BEC")
_WITH = re.compile(r"\bw/", re.I)
_PDB = re.compile(r"\bPDB\b")
_SERVO = re.compile(r"\bservo\b", re.I)
_RECEIVER = re.compile(r"\breceiver\b", re.I)
_EOL = re.compile(r"^\s*\(EOL\)", re.I)
_CODE = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+$")
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# ---------------------------------------------------------------- what the generic parser is trusted for on Matek's spec lines
TRUSTED: dict[str, frozenset[str]] = {
    "flight_controller": frozenset({"mass_g", "dims", "mount_mm", "mcu", "imus"}),
}
TRUSTED_DEFAULT = frozenset({"mass_g", "dims"})
_PRODUCES = {"cells": ("cells_min", "cells_max"), "stator": ("stator_dia_mm", "stator_len_mm"), "prop_range": ("prop_min_in", "prop_max_in"),
             "prop_max_only": ("prop_min_in", "prop_max_in"), "mount_patterns": ("mount_patterns", "mount_screw")}
# a cell range is read from a line the normaliser keys as one, or from Matek's own key for the pack a flight controller takes
# ('Vbat Input: 6~36V (2~8S LiPo)'), which the engine's normaliser does not map: on another publisher's page a 'Vbat Input' line
# that prints volts only would go through its volts-to-cells estimate
CELL_KEYS = frozenset({"vbat input"})
_CELL_COUNT = re.compile(r"\b\d{1,2}\s*S\b", re.I)
_KEY_END = re.compile(r":(?!//)")  # the colon that ends a key: a URL's 'https://' ends none
_SPLIT_LINK = re.compile(r"^(.*?)\s*\b(https?)$", re.I)  # a key the engine's parser cut at a URL's colon: 'ArduPlane https'

# ---------------------------------------------------------------- the adapter's readings of Matek's spec lines
_NUM = r"(\d+(?:\.\d+)?)"
MASS_KEYS = frozenset({"weight", "size & weight", "size and weight", "weight & size", "dimensions & weight"})  # keys of a line that prints the part's mass
SIZE_KEYS = frozenset({"size", "dimension", "dimensions", "size & weight", "size and weight", "weight & size", "dimensions & weight"})
_GRAMS = re.compile(_NUM + r"\s*g\b", re.I)
_BARE_GRAMS = re.compile(r"^" + _NUM + r"\s*g$", re.I)
_SIZE3 = re.compile(_NUM + r"\s*(?:mm)?\s*[x*×]\s*" + _NUM + r"\s*(?:mm)?\s*[x*×]\s*" + _NUM + r"\s*mm\b", re.I)
_BARE_SIZE3 = re.compile(r"^" + _SIZE3.pattern + r"$", re.I)
_INPUT = re.compile(r"\binput\b", re.I)
_VOLT_RANGE = re.compile(_NUM + r"\s*V?\s*(?:to|~|-|–)\s*" + _NUM + r"\s*V\b", re.I)
_OUTPUT = re.compile(r"\boutput\b", re.I)
_DEFAULT_V = re.compile(r"\bdefault\s+" + _NUM + r"\s*V\b", re.I)
_ONE_VOLT = re.compile(r"^\s*" + _NUM + r"\s*V\s*$", re.I)
_CONTINUOUS = re.compile(r"\bcontinuous\b[^.;]*?" + _NUM + r"\s*(?:A|amps?)\b|" + _NUM + r"\s*A\s*cont\b", re.I)
_A_CONT = re.compile(_NUM + r"\s*A\s*cont\b", re.I)
_V_BY_DEFAULT = re.compile(_NUM + r"\s*V\s+by\s+default\b", re.I)
_CONT_AMPS = re.compile(r"\bcontinuous\s+" + _NUM + r"\s*(?:A|amps?)\b", re.I)
_CONSTELLATION = re.compile(r"\b(GPS|GLONASS|Galileo|BeiDou|QZSS|NavIC|SBAS)\b")
_COMPASS_LINE = re.compile(r"^(?:magnetic\s+)?(?:compass|magnetometer)\s+([A-Za-z0-9][A-Za-z0-9/-]*\d[A-Za-z0-9/-]*)", re.I)
_GNSS_INTERFACE = re.compile(r"^(UART|DroneCAN|CAN|I2C)\b.*\binterface\s+for\s+(?:the\s+)?GNSS\b", re.I)
_UART_LINE = re.compile(r"^(\d{1,2})\s*x\s*us?arts?\b", re.I)
_PWM_LINE = re.compile(r"^(\d{1,2})\s*x\s*PWM\s+outputs?\s*\.?$", re.I)
_CAN_LINE = re.compile(r"^(\d{1,2})\s*x\s*CAN\b(?!-)", re.I)
_BEC_LINE = re.compile(r"^" + _NUM + r"\s*V\s+" + _NUM + r"\s*A\s+cont\b", re.I)
_NEGATIVE = re.compile(r"^\s*(?:no|none|n/?a|-)\b", re.I)
PRESENCE_KEYS = {"baro": "has_baro", "barometer": "has_baro", "osd": "has_osd", "blackbox": "has_blackbox"}
FIRMWARE_KEYS = {"ardupilot": "ardupilot", "inav": "inav", "betaflight": "betaflight", "px4": "px4"}


def portfolio_slug(url_or_slug: str | None) -> str | None:
    """The `?portfolio=` value of a Matek product URL, or the text itself when it is already a slug; None otherwise."""
    if not url_or_slug:
        return None
    text = url_or_slug.strip()
    if "portfolio=" in text:
        q = parse_qs(urlsplit(text).query if "://" in text else text.split("?", 1)[-1])
        text = (q.get("portfolio") or [""])[0]
    text = text.lower()
    return text if _SLUG.match(text) else None


def is_discontinued(title: str | None, matek_categories: Iterable[str] = ()) -> bool:
    """True when Matek lists the product as discontinued: its `discontinued` category, or a title opening '(EOL)'."""
    return DISCONTINUED in {c.strip().lower() for c in matek_categories} or bool(title and _EOL.match(title))


def title_category(title: str | None) -> str | None:
    """The engine category a Matek title names (rules in the module docstring); None when it names none of them."""
    text = page_text(title) or ""
    if not text or _EOL.match(text):
        return None
    if _FLIGHT_CONTROLLER.search(text):
        return "flight_controller"
    if _GNSS.search(text):
        return "gps"
    if any(rx.search(text) for _, rx in SENSOR_KINDS):
        return "sensor"
    if _BEC.search(text) and not _WITH.search(text) and not _PDB.search(text):
        return "regulator"
    if _PDB.search(text) and not _SERVO.search(text):
        return "pdb"
    if _RECEIVER.search(text):
        return "receiver"
    return None


def title_code(title: str | None) -> str | None:
    """The first model code in a Matek title: a hyphenated token of letters and digits that starts with a letter and holds a digit.
    Voltage ranges ('9-55V'), output lists ('5V/8V/12V-5A'), frequencies and bare chip names ('RM3100', 'L431') are not codes."""
    for token in re.split(r"[\s,;()]+", page_text(title) or ""):
        token = token.strip(".:")
        if _CODE.match(token) and any(ch.isdigit() for ch in token):
            return token.upper()
    return None


def model_required(category: str) -> list[str]:
    """Spec fields the category's schema model requires (no default): a candidate without one is refused by `parse_component`."""
    model = CATEGORY_MODEL[Category(category)]
    return [n for n, f in model.model_fields.items() if f.is_required() and n not in ("id", "category", "brand", "mpn", "name")]


def required_fields(category: str) -> list[str]:
    """Every field a candidate of the category must carry to be written: those the sourced gate requires (`REQUIRED_FIELDS`, read
    as `ComponentBase.is_sourced` reads it, mass alone for a category the table does not list), then those the schema model
    requires (`model_required`), each once. A record without one would be refused at promote, so it is held here instead."""
    return list(dict.fromkeys(REQUIRED_FIELDS.get(Category(category), ["mass_g"]) + model_required(category)))


def product_main(html: str) -> str | None:
    """The product page's `<main>` element, where Matek prints the specification; None when the page has none."""
    m = re.search(r"<main\b.*?</main>", html, re.S | re.I)
    return m.group(0) if m else None


def spec_lines(main: str) -> list[str]:
    """The visible text of every list item in `<main>`, in page order; a nested list's items come as their own lines, not inside
    their parent's. Tables are not read (the flight controllers' ArduPilot mapping table puts numbers beside row labels)."""
    from bs4 import BeautifulSoup
    from bs4.element import Comment, NavigableString, Tag

    soup = BeautifulSoup(main, "lxml")
    out: list[str] = []
    for li in soup.find_all("li"):
        parts: list[str] = []
        for child in li.children:
            if isinstance(child, Tag):
                if child.name not in ("ul", "ol"):
                    parts.append(child.get_text(" "))
            elif isinstance(child, NavigableString) and not isinstance(child, Comment):
                parts.append(str(child))
        text = re.sub(r"\s+", " ", htmllib.unescape(" ".join(parts))).strip()
        if text:
            out.append(text)
    return out


def keyed(line: str) -> tuple[str, str] | None:
    """('Key', 'value') for a 'Key: value' line whose key is short; None otherwise. The colon of a URL's scheme ends no key, so
    'ArduPlane https://firmware.ardupilot.org/Plane/beta/MatekH7A3/' is no keyed line."""
    m = _KEY_END.search(line)
    if m is None:
        return None
    key, value = line[: m.start()].strip(), line[m.end():].strip()
    if not key or not value or len(key) > 40:
        return None
    return key, value


def rejoin_links(pairs: dict[str, str]) -> dict[str, str]:
    """The pairs with every link line whole again. The engine's key/value parser cuts a line such as 'ArduPlane
    https://firmware.ardupilot.org/Plane/beta/MatekH7A3/' at the URL's colon ('ArduPlane https': '//firmware...'); such a line is a
    label and its URL, kept as label -> URL, and a line that is only a URL is kept under the URL. Other pairs are kept as given."""
    out: dict[str, str] = {}
    for k, v in pairs.items():
        m = _SPLIT_LINK.match(k)
        if m and v.startswith("//"):
            url = f"{m.group(2)}:{v}"
            out.setdefault(m.group(1).strip() or url, url)
        else:
            out.setdefault(k, v)
    return out


def shown(value: object) -> str:
    """A field value as the notes print it: 7.0 as '7', a size as '36 x 36 x 5 mm', a list as its items joined by commas."""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int | float):
        return f"{value:g}"
    if isinstance(value, dict) and {"l_mm", "w_mm", "h_mm"} <= set(value):
        return f"{value['l_mm']:g} x {value['w_mm']:g} x {value['h_mm']:g} mm"
    if isinstance(value, list):
        return ", ".join(shown(v) for v in value)
    return str(value)


def _num(text: str) -> float:
    return float(text)


class MatekAdapter(SourceAdapter):
    # ------------------------------------------------------------ discovery
    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """Every product of the Products page that Matek still offers, once, with its title, its Matek categories (the union of
        the sort classes wherever it appears), the engine category and the MPN. Discontinued products are not filed.
        Relative links resolve against `base`, the URL that served the page (the seed when None: the page was not redirected); the seed names the page."""
        seen: dict[str, dict] = {}
        for m in _GRID_ENTRY.finditer(body):
            classes, inner = m.groups()
            a = _ENTRY_TITLE.search(inner)
            if a is None:
                continue
            url = urljoin(base or seed, htmllib.unescape(a.group(1)))
            if not self.is_product_url(url):
                continue
            entry = seen.setdefault(url, {"title": None, "tags": set()})
            entry["title"] = entry["title"] or page_text(a.group(2))
            entry["tags"] |= {c[: -len("_sort")] for c in classes.split() if c.endswith("_sort") and c != "all_sort"}
        out: list[tuple[str, dict]] = []
        for url, entry in seen.items():
            title, tags = entry["title"], sorted(entry["tags"])
            if is_discontinued(title, tags):
                continue
            out.append((url, {"title": title, "tags": tags, "category": self.category_of(url, None, title, tags), "mpn": self.mpn_of(title, None, url)}))
        return out

    # ------------------------------------------------------------ naming
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The title's category, which must be one Matek's own category holds when the listing gives one (module docstring)."""
        cats = [t.strip().lower() for t in tags]
        if is_discontinued(title, cats):
            return None
        found = title_category(title)
        primary = [c for c in cats if c in MATEK_CATEGORIES]
        if found and primary and not any(found in MATEK_CATEGORIES[c] for c in primary):
            return None
        return found

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The title's model code, else the portfolio slug (from a slug or a product URL), else the SKU; None when none is given."""
        code = title_code(title)
        if code:
            return code
        slug = portfolio_slug(handle)
        if slug:
            return slug.upper()
        return sku.strip().upper() if sku and sku.strip() else None

    def handle_from_url(self, url: str) -> str | None:
        """A product page names its product in the query ('https://www.mateksys.com/?portfolio=h743-slim' gives 'h743-slim',
        SCR-047): discovery and `name_from_page` hand this slug to `mpn_of`, which names a page whose title carries no code by
        it. The site's paths name no product, so any other URL gives None."""
        return portfolio_slug(url) if url and "portfolio=" in url else None

    # ------------------------------------------------------------ specifications
    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One product page through the engine's key/value parser under the field policy above, then the cell range and the
        adapter's readings for the category: every field with the line it was read from in the notes. Assumes an HTML product page
        of the 2026 Enfold theme (specification as lists inside `<main>`). A PDF, a receiver page and a sensor page are held unread
        (`PDF_NOT_READ`, `NOT_READ`), whatever they print; a page without `<main>`, or one from which no value is read for a field
        the record requires (`required_fields`), is held with the reason."""
        brand = self.brand or self.publisher
        is_pdf = cap.content_type.split(";")[0].strip() == "application/pdf" or cap.path.endswith(".pdf")
        unread = PDF_NOT_READ if is_pdf else NOT_READ.get(category)
        if unread is not None:
            src = make_source(cap.url, self.publisher, self.publisher_class, self.licence, retrieved_at=cap.fetched_at)
            rec = CandidateRecord(category=category, brand=brand, mpn=mpn, name=name or f"{brand} {mpn}", source=src, capture=cap)
            rec.notes.append(HELD_PREFIX + unread)
            return rec
        main = product_main(content.decode("utf-8", "replace"))
        rec = ingest_capture(cap, (main or "").encode("utf-8"), category, brand, mpn, self.publisher, self.publisher_class, self.licence, name)
        if main is None:
            rec.notes.append(HELD_PREFIX + NO_MAIN)
            return rec
        rec.unmapped = rejoin_links(rec.unmapped)
        lines, pairs = spec_lines(main), spec_pairs(main)
        self._field_policy(rec, pairs, category)
        self._cells(rec, pairs, category)
        self._mass_and_size(rec, lines)
        reader = {"regulator": self._regulator, "pdb": self._pdb, "gps": self._gps, "flight_controller": self._flight_controller}.get(category)
        if reader is not None:
            reader(rec, lines)
        missing = [f for f in required_fields(category) if f not in rec.fields]
        if missing and not any(n.startswith(HELD_PREFIX) for n in rec.notes):
            rec.notes.append(f"{HELD_PREFIX}the adapter reads no {', '.join(missing)} from the page's specification, which a {category} record requires")
        return rec

    @staticmethod
    def _field_policy(rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """Keep what the generic parser reads right on Matek's spec lines, each field with the 'Key: value' line it was read from in
        the notes (one note per line, in page order), and return the rest to the unmapped lines. An MCU line keeps its part number
        (before the first comma). No cell range is kept from the parser: `_cells` reads one only from a line that prints a cell count.
        Only a field that one line gives is kept (every trusted field is one). Assumes `rec.fields` came from these `pairs` through
        the engine's normaliser, whose last write of a field wins."""
        trusted = TRUSTED.get(category, TRUSTED_DEFAULT) & set(CATEGORY_MODEL[Category(category)].model_fields)
        source: dict[str, tuple[str, str]] = {}
        for k, v in pairs.items():
            for f in normalise_record({k: v}, category)[0]:
                source[f] = (k, v)
        for f in [f for f in rec.fields if f not in trusted or f not in source]:
            del rec.fields[f]
        for k, v in pairs.items():
            canon = canonical_key(k, category)
            if canon is not None and not set(_PRODUCES.get(canon, (canon,))) & set(rec.fields):
                rec.unmapped.setdefault(k, v)
        mcu = rec.fields.get("mcu")
        cut = isinstance(mcu, str) and "," in mcu
        if cut:
            rec.fields["mcu"] = str(mcu).split(",", 1)[0].strip()
        by_line: dict[tuple[str, str], list[str]] = {}
        for f in rec.fields:
            by_line.setdefault(source[f], []).append(f)
        order = list(pairs)
        for (k, v), fields in sorted(by_line.items(), key=lambda item: order.index(item[0][0])):
            note = ", ".join(f"{f} {shown(rec.fields[f])}" for f in fields) + f" from '{k}: {v}'"
            rec.notes.append(note + (" (the part number before the first comma)" if cut and "mcu" in fields else ""))

    @staticmethod
    def _cells(rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """The cell range of a category whose schema has one, from the first line that prints a cell count ('Vbat Input: 6~36V
        (2~8S LiPo)', 'Input voltage range: 6~60V (2~12S LiPo)'), through the engine's `cells_range`: a line the normaliser keys as
        a cell range, or one under Matek's own key `CELL_KEYS`. A line that prints volts only is never turned into cells; the note
        says so and the line stays unmapped."""
        wanted = [f for f in ("cells_min", "cells_max") if f in CATEGORY_MODEL[Category(category)].model_fields]
        cell_lines = {k: v for k, v in pairs.items() if canonical_key(k, category) == "cells" or k.strip().lower() in CELL_KEYS}
        if not wanted or not cell_lines:
            return
        for k, v in cell_lines.items():
            r = cells_range(v) if _CELL_COUNT.search(v) else None
            if r:
                got = dict(zip(("cells_min", "cells_max"), r, strict=True))
                rec.fields.update({f: got[f] for f in wanted})
                rec.notes.append(", ".join(f"{f} {got[f]}" for f in wanted) + f" from '{k}: {v}'")
                rec.unmapped.pop(k, None)
                return
        rec.notes.append("no cell range: " + ", ".join(f"'{k}: {v}'" for k, v in cell_lines.items()) + " prints no cell count")

    @staticmethod
    def _mass_and_size(rec: CandidateRecord, lines: list[str]) -> None:
        """Mass and size where the generic parser read none: a 'Size & Weight: ...' line, or a bare '14.5g' or '32mm*32mm*10mm' line."""
        for line in lines:
            kv = keyed(line)
            key = kv[0].lower() if kv else ""
            value = kv[1] if kv else line
            if "mass_g" not in rec.fields:
                m = _GRAMS.search(value) if key in MASS_KEYS else None if kv else _BARE_GRAMS.match(line)
                if m:
                    rec.fields["mass_g"] = _num(m.group(1))
                    rec.notes.append(f"mass_g {m.group(1)} from '{line}'")
            if "dims" not in rec.fields:
                m = _SIZE3.search(value) if key in SIZE_KEYS else None if kv else _BARE_SIZE3.match(line)
                if m:
                    rec.fields["dims"] = {"l_mm": _num(m.group(1)), "w_mm": _num(m.group(2)), "h_mm": _num(m.group(3))}
                    rec.notes.append(f"dims {m.group(1)} x {m.group(2)} x {m.group(3)} mm from '{line}'")

    @staticmethod
    def _regulator(rec: CandidateRecord, lines: list[str]) -> None:
        """Input range, default output voltage and continuous current of a BEC."""
        for line in lines:
            m = _VOLT_RANGE.search(line)
            if "input_v_min" not in rec.fields and m and _INPUT.search(line):
                lo, hi = sorted((_num(m.group(1)), _num(m.group(2))))
                rec.fields["input_v_min"], rec.fields["input_v_max"] = lo, hi
                rec.notes.append(f"input_v_min {lo:g}, input_v_max {hi:g} from '{line}'")
            if "output_v" not in rec.fields and _OUTPUT.search(line):
                kv = keyed(line)
                d = _DEFAULT_V.search(line)
                found = d or (_ONE_VOLT.match(kv[1]) if kv and "output voltage" in kv[0].lower() else None)
                if found:
                    rec.fields["output_v"] = _num(found.group(1))
                    rec.notes.append(f"output_v {found.group(1)} from '{line}'" + (" (the default of the printed options)" if d else ""))
                    if kv:
                        rec.unmapped.pop(kv[0], None)
            if "cont_current_a" not in rec.fields:
                c = _CONTINUOUS.search(line)
                if c:
                    v = c.group(1) or c.group(2)
                    rec.fields["cont_current_a"] = _num(v)
                    rec.notes.append(f"cont_current_a {v} from '{line}'")

    @staticmethod
    def _pdb(rec: CandidateRecord, lines: list[str]) -> None:
        """The board's continuous rating (a 'PDB...' line) and its BEC's default output."""
        for line in lines:
            kv = keyed(line)
            if "cont_current_a" not in rec.fields and kv and "pdb" in kv[0].lower():
                m = _A_CONT.search(kv[1])
                if m:
                    rec.fields["cont_current_a"] = _num(m.group(1))
                    rec.notes.append(f"cont_current_a {m.group(1)} from '{line}'")
                    rec.unmapped.pop(kv[0], None)
            if "bec" not in rec.fields:
                v, a = _V_BY_DEFAULT.search(line), _CONT_AMPS.search(line)
                if v and a:
                    rec.fields["bec"] = [{"voltage_v": _num(v.group(1)), "current_a": _num(a.group(1))}]
                    rec.notes.append(f"bec {v.group(1)} V {a.group(1)} A from '{line}' (the default setting; a jumper setting replaces it)")

    @staticmethod
    def _gps(rec: CandidateRecord, lines: list[str]) -> None:
        """Constellations, compass and the GNSS receiver's interface."""
        for line in lines:
            if "constellations" not in rec.fields and line.upper().startswith("GNSS") and "(" in line:
                names = list(dict.fromkeys(_CONSTELLATION.findall(line[line.index("("):])))
                if names:
                    rec.fields["constellations"] = names
                    rec.notes.append(f"constellations {', '.join(names)} from '{line}'")
            if "has_compass" not in rec.fields:
                m = _COMPASS_LINE.match(line)
                if m:
                    rec.fields["has_compass"] = True
                    rec.notes.append(f"has_compass from '{line}'")
            if "interface" not in rec.fields:
                m = _GNSS_INTERFACE.match(line)
                if m:
                    rec.fields["interface"] = m.group(1).upper() if m.group(1).upper() != "DRONECAN" else "CAN"
                    rec.notes.append(f"interface {rec.fields['interface']} from '{line}'")

    @staticmethod
    def _flight_controller(rec: CandidateRecord, lines: list[str]) -> None:
        """UART, PWM output and CAN counts, barometer, OSD and blackbox, BEC outputs and firmware, from the specification lines."""
        becs: list[dict] = []
        firmware: list[str] = []
        bec_lines: list[str] = []
        firmware_lines: list[str] = []
        for line in lines:
            for field, rx in (("uarts", _UART_LINE), ("motor_outputs", _PWM_LINE), ("can_ports", _CAN_LINE)):
                m = rx.match(line)
                if field not in rec.fields and m:
                    rec.fields[field] = int(m.group(1))
                    rec.notes.append(f"{field} {m.group(1)} from '{line}'")
            kv = keyed(line)
            if kv is None:
                continue
            key, value = kv[0].strip().lower(), kv[1]
            flag = PRESENCE_KEYS.get(key)
            if flag and flag not in rec.fields and not _NEGATIVE.match(value):
                rec.fields[flag] = True
                rec.notes.append(f"{flag} from '{line}'")
                rec.unmapped.pop(kv[0], None)
            if key == "bec":
                m = _BEC_LINE.match(value)
                if m:
                    becs.append({"voltage_v": _num(m.group(1)), "current_a": _num(m.group(2))})
                    bec_lines.append(line)
                    rec.unmapped.pop(kv[0], None)
            fw = FIRMWARE_KEYS.get(key)
            if fw and fw not in firmware:
                firmware.append(fw)
                firmware_lines.append(line)
                rec.unmapped.pop(kv[0], None)
        if becs and "bec" not in rec.fields:
            rec.fields["bec"] = becs
            rec.notes.append("bec " + ", ".join(f"{b['voltage_v']:g} V {b['current_a']:g} A" for b in becs) + " from " + ", ".join(f"'{x}'" for x in bec_lines))
        if firmware and "firmware_support" not in rec.fields:
            rec.fields["firmware_support"] = firmware
            rec.notes.append(f"firmware_support {', '.join(firmware)} from " + ", ".join(f"'{x}'" for x in firmware_lines))


MATEK = register(MatekAdapter(
    name="matek", hosts=("mateksys.com",), publisher="Matek Systems", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(PRODUCTS_PAGE,), product_url_patterns=(r"mateksys\.com/\?portfolio=[a-z0-9_-]+$",), brand="Matek",
    status="built", extra={"platform_detail": "wordpress (Enfold theme, IIS), no shop", "products_page": PRODUCTS_PAGE, "matek_categories": MATEK_CATEGORIES},
    note="WordPress site served whole to the HTTP client (the 2026-10-10 'JavaScript shell' verdict was the detector's 20 KB prefix); terms: none "
         "published, licence unknown, robots.txt 404 (register 2026-11-09). Discovery: the Products page's category tabs, discontinued (EOL) products "
         "not filed. Pages print their specification as lists in <main>: flight controllers, regulators (BECs), PDBs and GNSS modules are read with "
         "the printed line behind each field, and a page from which a required field (mass included) is not read is held; receiver and sensor "
         "pages are held unread (no saved one is tested), and Matek lists no optical-flow or rangefinder product that is not discontinued"))

ADAPTERS = (MATEK,)
