"""CubePilot (docs.cubepilot.org): the maker of the Cube autopilots, the Here GNSS units and the Herelink ground station.

Hosts (register rows read 2026-11-07). cubepilot.org is the company site (cubepilot.com answers with a redirect to it): an Angular
app whose robots.txt answers with the app's HTML shell, which the block detector calls an empty shell. Its main bundle names every
route (home, about, news, accessory, carrier-board, cube, cube-red, here, herelink, herepro, reseller, ecosystem,
irukandji, cubevision, product; no terms, privacy or legal route, and no such string anywhere in the bundle), and its API on
erp.cubepilot.org serves resellers, blog pages, posters and the autopilot order form, no specification. The app's 'Docs' button
opens docs.cubepilot.org, CubePilot's own documentation on GitBook: the specification source. Neither host publishes terms
(silent); the docs' /licences page licenses the Cube's hardware design files (schematics CC-BY-SA 3.0, the IMU and PSM boards
CC-BY-NC 3.0), not the documentation, so the licence is unknown. robots.txt of the docs allows everything and names the sitemap
index (/sitemap.xml, whose child /sitemap-pages.xml lists 213 pages): discovery is that sitemap.

What the pages publish. The documentation is server-rendered (the page body is in the HTML), but GitBook writes its tables as ARIA
grids (`role="table"`, `"row"`, `"columnheader"`, `"cell"` on divs), which the engine's key/value parser does not read: it reads
`<table>`, `<dl>` and 'Key: value' lines. `gitbook_grids` reads each grid's cells as their visible text, and `parse_specs` hands
the two-column tables to the engine's parser as one HTML table (pin tables left out), so every typed field comes from the engine's
normaliser. A cell the normaliser would misread is set aside, never guessed: one that prints several values ('|' between them) or
opens with a product version label ('Herlink 1.0 ：95g' would read as 1.0). Read on the saved pages:
  * Here 4 Manual (gps): the Specifications and 'Pinout with Case' tables. The engine reads mass_g ('Weight: 60g (with cable)');
    the adapter reads `constellations` from 'GNSS systems'. Left absent: power_w (not printed) and has_compass (no table row
    states a compass: the 'IMU sensor' row lists the parts ICM42688+RM3100, and a compass read from a part number would be a
    guess). 'Size: 16 x 68 mm' has two figures and the schema's dims three, so it stays unmapped.
  * Herelink Overview: several parts on one page (`parse_many`): the controller, a handset with its own screen (the ground kit's
    radio and its monitor in one, filed under radio), and the air unit (receiver: it takes the controller's link, gives the flight
    controller S.bus and takes the camera's HD video; the telemetry it also carries has no field on the receiver schema), each in
    version 1.0 and 1.1. The shared table '1. Airunit and Controller', the '2. Controller' table and the 'Airunit1.0' and 'Airunit1.1' tables
    are scoped to each part; a cell that names a version or a part ('(herlink1.0) 516g… | Here Link 1.1: 536g', 'Airunit LPDDR3
    1GB | Controller LPDDR3 2GB') keeps only the segment of the part's own version and part. The engine reads mass_g and dims;
    the adapter reads the band from 'Frequency Band: 2.4GHz ISM' (2400 MHz: `bands_mhz` on the controller, `band_mhz` on the air
    unit), `power_w` from 'Power Consumption' (the published ceiling of the average draw, 4 W), on the controller `screen_in` from its
    'Screen' row ('5.46 inch，1080P，...': the screen the link's HD video is shown on, ENG-142), on the air unit `output_protocol`
    SBUS from its 'S.bus Interface' row and `video_in` ['HDMI'] from its two rows 'Micro HDMI 1' and 'Micro HDMI 2', whose values
    say 'Camera video signal input' (the HDMI interface on Micro HDMI connectors; the 'ETH Interface' row of the 1.1 air unit says
    'Network protocol device access', no camera input, and stays unmapped), and `protocol`: the link's own name with the part's
    version, 'Herelink 1.0' or 'Herelink 1.1'. The opening sentence calls Herelink a 'wireless digital transmission system' and the next says it carries RC control, HD
    video and telemetry 'between the ground station and air unit'; the page names the versions apart ('Herelink 1.1 is based on
    the original platform and functions of Herelink 1.0') and nowhere says that one version's controller pairs with the other
    version's air unit. That sentence is the maker's pairing statement: each part also carries the closed link 'CubePilot
    Herelink 1.0' or 'CubePilot Herelink 1.1' (ENG-142), so the air unit is the closed link's air unit in the engine and each
    controller pairs with the air unit of its own version only.
  * The Cube's specifications page (/autopilot/the-cube/introduction/specifications) is the family's ('applies to all The Cubes':
    Black, Green, Blue, Orange, Yellow), no single part, and prints no mass and no processor: it is not filed. The sitemap has no
    page of the Cube Orange+ or the Cube Blue H7; the one Cube with its own specifications page is the Cube Red, named from its
    folder (not read here).
Every reading the normaliser does not make is filed as parsed_html with the printed row in the record's notes. A record without a
field its schema model requires (a receiver's protocol or band) is held with the reason, so promote never meets a record the schema
refuses.

Naming. Product pages are the Here GNSS manuals (Here 3, Here+ V2, Here 4, HerePro; the Here 4 Base is a ground station, the
firmware pages are no products), the Here 4 Blue page, the Herelink overview and a Cube's own specifications page. The category
comes from the page's place in the docs; the MPN from the page's slug, which is the page title as GitBook writes it in the URL
('Here 4 Manual' is /here-4/here-4-manual: HERE-4), or, for a specifications page, from its folder (/autopilot/cube-red/
specifications: CUBE-RED), which `name_from_page` reads when discovery handed `mpn_of` only the last segment. The Herelink parts are
HERELINK-<version>-CONTROLLER and HERELINK-<version>-AIRUNIT, after the page's own names (Herelink 1.0 and 1.1, '2. Controller',
'Airunit1.0', 'Airunit1.1')."""
from __future__ import annotations

import html as htmllib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.firmware_targets import board_page_facts
from rotorforge_engine.catalog.ingest.normalise import canonical_key, normalise_record
from rotorforge_engine.schema.components import CATEGORY_MODEL, Category
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

DOCS = "https://docs.cubepilot.org"
SITEMAP = DOCS + "/sitemap.xml"
HERELINK_PAGE = "/herelink/herelink-overview"

# docs paths of product pages → category; the same paths make `product_url_patterns`
PAGES: tuple[tuple[str, str], ...] = (
    (r"/autopilot/(?!the-cube/)[a-z0-9-]+/specifications", "flight_controller"),  # a Cube's own specifications page; The Cube's is the family's
    (r"/here[a-z0-9+-]*/here[a-z0-9+-]*-manual", "gps"),  # the Here GNSS manuals: Here 3, Here+ V2, Here 4, HerePro
    (r"/here-4/here-4-blue", "gps"),  # Here 4 Blue
    (r"/herelink/herelink-overview", "radio"),  # the Herelink controller and air unit of 1.0 and 1.1 (parse_many)
)
_PAGE_RES = tuple((re.compile(rf"^{p}$", re.I), c) for p, c in PAGES)
_FC_FOLDER = re.compile(r"^/autopilot/([a-z0-9-]+)/specifications$", re.I)
LEAF_SUFFIXES = ("-user-manual", "-manual", "-overview")  # the page kind GitBook slugs carry after the product's name

_SEVERAL = re.compile(r"[|｜]")
_LEADING_LABEL = re.compile(r"^\(?\s*(?:here\s*-?\s*link|herlink|herelink|airunit|here)\s*\+?\s*\d", re.I)
_VERSION_LABEL = re.compile(r"^\(?\s*(?:here\s*-?\s*link|herlink|herelink|airunit)\s*(\d+\.\d+)\s*\)?\s*[:：]?\s*", re.I)
_PART_LABEL = re.compile(r"^(air\s*unit|airunit|controller)\b\s*[:：]?\s*", re.I)
_AIRUNIT_HEADING = re.compile(r"^airunit\s*(\d+\.\d+)$", re.I)
_PIN_HEADER = re.compile(r"^pin\b", re.I)
_LINK_NAME = re.compile(r"^Herelink\b[^.]*?\bwireless digital transmission system\b")
_PAIRING = re.compile(r"\bHerelink allows\b[^.]*?\bbetween the ground station and air unit\b")  # the page's statement of the pair
_CAMERA_INPUT = re.compile(r"\bcamera video signal input\b", re.I)  # an air unit row's value: 'Camera video signal input (Recommend)'
_VIDEO_INTERFACE = re.compile(r"\b(HDMI|ethernet|CVBS)\b", re.I)  # the interface a camera-input row's label names ('Micro HDMI 1')
_VIDEO_SPELLING = {"hdmi": "HDMI", "ethernet": "Ethernet", "cvbs": "CVBS"}  # as the camera and fibre-kit records spell them
_VERSIONS_NAMED = re.compile(r"\bHerelink (\d+\.\d+)\b[^.]*?\bHerelink (\d+\.\d+)\b")  # two versions named in one sentence
_BAND = re.compile(r"(\d+(?:\.\d+)?)\s*(GHz|MHz)\b", re.I)
_WATTS = re.compile(r"(\d+(?:\.\d+)?)\s*W\b")
_INCHES = re.compile(r"^(\d+(?:\.\d+)?)\s*-?\s*(?:inch(?:es)?|in)\b", re.I)  # a screen's diagonal as the cell opens: '5.46 inch，1080P，...'
_LIST_SPLIT = re.compile(r"\s*(?:,|、|/|\+|\band\b)\s*", re.I)
HELD_SEVERAL_PARTS = "the Herelink overview holds several parts: parse_many splits it into the controller and the air unit of each version"


def doc_path(url_or_path: str) -> str:
    """The docs path of a URL or a bare path, lower-case, without query, fragment or trailing slash: '/here-4/here-4-manual'."""
    path = urlsplit(url_or_path).path if "://" in url_or_path else url_or_path.split("?")[0].split("#")[0]
    return "/" + path.strip("/").lower() if path.strip("/") else "/"


def page_category(url: str) -> str | None:
    """The category of a product page on the docs host by its path (PAGES); None for every other page."""
    if "://" in url and urlsplit(url).netloc.lower().removeprefix("www.") != "docs.cubepilot.org":
        return None
    path = doc_path(url)
    return next((c for rx, c in _PAGE_RES if rx.match(path)), None)


def leaf_name(leaf: str) -> str | None:
    """A Here or Herelink page's slug without its page kind: 'here-4-manual' → HERE-4, 'here+v2-user-manual' → HERE+V2,
    'herelink-overview' → HERELINK, 'here-4-blue' → HERE-4-BLUE. None for a slug that names no product ('specifications')."""
    s = leaf.split("?")[0].split("#")[0].strip().strip("/").lower()
    if not s.startswith("here"):
        return None
    for suffix in LEAF_SUFFIXES:
        if s.endswith(suffix):
            s = s[: -len(suffix)]
            break
    return s.upper() or None


# ------------------------------------------------------------------ GitBook tables
@dataclass
class Grid:
    """One GitBook table as cell texts: the nearest heading above it, its header row and its body rows."""

    heading: str
    header: list[str]
    rows: list[list[str]] = field(default_factory=list)

    @property
    def is_pinout(self) -> bool:
        """A connector pin table ('PIN | Name', 'Pin # | Name | Description'): pins, not specifications."""
        return bool(self.header) and bool(_PIN_HEADER.match(self.header[0]))

    @property
    def two_columns(self) -> bool:
        return (len(self.header) == 2 or not self.header) and bool(self.rows) and all(len(r) == 2 for r in self.rows)

    def pairs(self) -> list[tuple[str, str]]:
        """The key/value pairs of a two-column table: the header row when both its cells hold text (GitBook keeps a header row,
        and an author whose table has no column titles writes the first pair there: 'Case Material | Plastic'), then every body
        row whose two cells hold text. Empty for any other table."""
        if not self.two_columns:
            return []
        rows = ([self.header] if len(self.header) == 2 and all(self.header) else []) + self.rows
        return [(k, v) for k, v in rows if k and v]


def _text(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()


def gitbook_grids(html: str) -> list[Grid]:
    """Every GitBook table on a page, in page order, as cell texts (tags dropped, entities decoded, whitespace collapsed). GitBook
    renders a table as `role="table"` holding `role="row"` divs of `role="columnheader"` or `role="cell"` divs; `heading` is the
    text of the nearest h1 to h4 above the table. Pure: reads saved pages."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    out: list[Grid] = []
    for table in soup.find_all(attrs={"role": "table"}):
        h = table.find_previous(["h1", "h2", "h3", "h4"])
        grid = Grid(_text(h) if h is not None else "", [])
        for row in table.find_all(attrs={"role": "row"}):
            heads = row.find_all(attrs={"role": "columnheader"}, recursive=False)
            cells = row.find_all(attrs={"role": "cell"}, recursive=False)
            if heads and not grid.header and not grid.rows:
                grid.header = [_text(c) for c in heads]
            elif cells:
                grid.rows.append([_text(c) for c in cells])
        out.append(grid)
    return out


def spec_grids(html: str) -> list[Grid]:
    """The page's two-column specification tables: every GitBook table but the pin tables and the wider ones."""
    return [g for g in gitbook_grids(html) if g.two_columns and not g.is_pinout]


def as_table(pairs: Iterable[tuple[str, str]]) -> str:
    """Pairs as the two-column `<table>` the engine's key/value parser reads; each cell's text escaped, otherwise verbatim."""
    return "<table>" + "".join(f"<tr><td>{htmllib.escape(k)}</td><td>{htmllib.escape(v)}</td></tr>" for k, v in pairs) + "</table>"


def figure_ambiguity(value: str) -> str | None:
    """Why a cell cannot be read as one figure, or None: it prints several values ('|' between them, one per product version),
    or it opens with a product version label whose number the engine's normaliser would take for the figure ('Herlink 1.0 ：95g'
    reads as 1.0)."""
    if _SEVERAL.search(value):
        return "it prints several values"
    if _LEADING_LABEL.match(value):
        return "it opens with a product version label"
    return None


def _part_of(word: str) -> str:
    return "airunit" if word.lower().replace(" ", "") == "airunit" else "controller"


def select_cell(value: str, part: str, version: str) -> str | None:
    """The text of a Herelink cell that belongs to one part ('controller' or 'airunit') of one version ('1.0', '1.1'). The cell's
    '|'-separated segments that open with a version label ('(herlink1.0) 516g…', 'Here Link 1.1: 536g', 'Herlink 1.0 ：95g') or a
    part word ('Airunit LPDDR3 1GB', 'Controller EMMC：8G') are kept for that version or part only, label removed; a segment
    without a label belongs to every part and version. None when no segment is left (the cell speaks of the other part only)."""
    kept: list[str] = []
    for seg in (s.strip() for s in _SEVERAL.split(value)):
        if not seg:
            continue
        m = _VERSION_LABEL.match(seg)
        if m:
            if m.group(1) != version:
                continue
            seg = seg[m.end():].strip()
        p = _PART_LABEL.match(seg)
        if p:
            if _part_of(p.group(1)) != part:
                continue
            seg = seg[p.end():].strip()
        if seg:
            kept.append(seg)
    return " | ".join(kept) or None


def cell_versions(grid: Grid) -> list[str]:
    """The product versions a table's cells name by label ('(herlink1.0) …', 'Here Link 1.1: …'), in order."""
    found: list[str] = []
    for _k, v in grid.pairs():
        for seg in _SEVERAL.split(v):
            m = _VERSION_LABEL.match(seg.strip())
            if m and m.group(1) not in found:
                found.append(m.group(1))
    return sorted(found)


def model_required(category: str) -> list[str]:
    """Spec fields the category's schema model requires (no default): a candidate without one is refused by `parse_component`."""
    model = CATEGORY_MODEL[Category(category)]
    return [n for n, f in model.model_fields.items() if f.is_required() and n not in ("id", "category", "brand", "mpn", "name")]


def model_fields(category: str) -> set[str]:
    return set(CATEGORY_MODEL[Category(category)].model_fields)


def constellations_of(value: str) -> list[str]:
    """The names a 'GNSS systems' row lists, as printed and in order: 'GPS, GLONASS, Galileo and BeiDou + SBAS and QZSS' →
    GPS, GLONASS, Galileo, BeiDou, SBAS, QZSS (the publisher calls all six its GNSS systems)."""
    return [t for t in (x.strip() for x in _LIST_SPLIT.split(value)) if t]


def bands_mhz(value: str) -> list[float]:
    """The RF bands a row prints, in MHz: '2.4GHz ISM' → [2400.0]; MHz figures as printed."""
    return [round(float(n) * (1000.0 if unit.lower() == "ghz" else 1.0), 3) for n, unit in _BAND.findall(value)]


def watts(value: str) -> float | None:
    """The one figure in W a row prints ('The average power consumption does not exceed 4W (…)' → 4.0); None for none or several."""
    found = _WATTS.findall(value)
    return float(found[0]) if len(found) == 1 else None


def _key(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", k.lower())


def _first(pairs: Iterable[tuple[str, str]], key: str) -> tuple[str, str] | None:
    """The first pair whose key reads `key` once case, spaces and punctuation are aside ('GNSS systems', 'S.bus Interface')."""
    want = _key(key)
    return next(((k, v) for k, v in pairs if _key(k) == want), None)


def _main(html: str):
    """The page's <main> element (GitBook's document body without the navigation), or None."""
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "lxml").find("main")


def prose(html: str) -> list[str]:
    """The text of each paragraph of the page's <main> outside its tables, in page order (GitBook writes table cells as paragraphs
    too); empty without a <main>."""
    main = _main(html)
    if main is None:
        return []
    return [_text(p) for p in main.find_all("p") if p.find_parent(attrs={"role": "table"}) is None]


def link_clause(html: str) -> str | None:
    """The page's own words naming the Herelink link: the opening of the first paragraph of <main> that calls Herelink a 'wireless
    digital transmission system' ('Herelink is an integrated remote controller, ground station and wireless digital transmission
    system'); None when the page does not say so."""
    return next((m.group(0) for m in (_LINK_NAME.match(t) for t in prose(html)) if m), None)


def pairing_clause(html: str) -> str | None:
    """The page's own words pairing the Herelink ground station with its air unit ('Herelink allows RC control, HD video and
    telemetry data to be transmitted upto 20km between the ground station and air unit'); None when no paragraph of <main> says so."""
    return next((m.group(0) for m in (_PAIRING.search(t) for t in prose(html)) if m), None)


def versions_clause(html: str) -> str | None:
    """The page's own words naming two Herelink versions apart, within one sentence of a paragraph of <main> ('Herelink 1.1 is based
    on the original platform and functions of Herelink 1.0'); None when no paragraph names two different versions so."""
    for text in prose(html):
        m = next((m for m in _VERSIONS_NAMED.finditer(text) if m.group(1) != m.group(2)), None)
        if m:
            return m.group(0)
    return None


def protocol_note(protocol: str, version: str, clause: str, named: str | None) -> str:
    """Where a Herelink part's protocol comes from: the link's own name in the page's opening sentence (`clause`) and, for a part
    with a version, that version, quoting the page's sentence that names the versions apart (`named`) when it has one. A radio and
    a receiver pair by protocol, so the version in the name pairs a part with the other part of its own version only: no pairing
    across versions is assumed."""
    note = f"protocol '{protocol}': the link's own name from the page's opening sentence '{clause}'"
    if version:
        note += (", with the part's version" + (f", as the page names the versions apart ('{named}')" if named else "")
                 + "; a radio and a receiver pair by protocol, so this part pairs only with the other part of its own version: no pairing"
                 " across versions is assumed")
    return note


class CubePilotDocsAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The category of a product page by its place in the docs (PAGES); no keyword guess on prose pages, and None for every page
        that is not a product page (guides, firmware pages, the Cube family's page, the ecosystem and partner pages)."""
        return page_category(url) if url else None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The MPN from the docs path: a full URL or path names a Cube's specifications page by its folder (CUBE-RED) and a Here or
        Herelink page by its slug (HERE-4, HERELINK); a bare last segment, as discovery hands it, names the Here and Herelink pages
        only ('specifications' names nothing). The slug is the page title as GitBook writes it in the URL; the title itself ('Here 4
        Manual | CubePilot') is not read, so a title and its slug never give two spellings of one part. No SKU is published."""
        if not handle:
            return None
        if "/" in handle:
            path = doc_path(handle)
            m = _FC_FOLDER.match(path)
            if m and page_category(handle) == "flight_controller":
                return m.group(1).upper()
            return leaf_name(path.rsplit("/", 1)[-1]) if page_category(handle) else None
        return leaf_name(handle)

    def name_from_page(self, html: str, url: str) -> dict:
        """The base reading (the page's titles and its last path segment), then the docs path for an MPN still missing: a Cube's
        specifications page is named by its folder (/autopilot/cube-red/specifications → CUBE-RED), which its title ('Specifications |
        CubePilot') and its last segment cannot do."""
        out = super().name_from_page(html, url)
        if out.get("held") is None and out.get("mpn") is None:
            mpn = self.mpn_of(None, None, url)
            if mpn:
                out = {**out, "mpn": mpn, "named_by": {**(out.get("named_by") or {}), "mpn": "URL"}}
        return out

    # ------------------------------------------------------------------ parsing
    def parse_many(self, cap: RawCapture, content: bytes, category: str, mpn: str | None, name: str | None = None) -> list[CandidateRecord]:
        """The Herelink overview → its parts (`herelink_parts`); any other page → `parse_specs`, one candidate."""
        if doc_path(cap.url) == HERELINK_PAGE:
            return self.herelink_parts(cap, content.decode("utf-8", "replace"))
        return [self.parse_specs(cap, content, category, mpn or self.mpn_of(None, None, cap.url) or "", name)]

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One part's page: its two-column GitBook tables through the engine's parser, then the readings of the category (gps:
        constellations; any category with the field: power_w from 'Power Consumption'; a flight controller's counts from its prose
        through the engine's `board_page_facts`). The Herelink overview is several parts and is held here (`parse_many` splits it).
        Held when a field the category's schema model requires is absent."""
        html = content.decode("utf-8", "replace")
        grids = spec_grids(html)
        pairs = [p for g in grids for p in g.pairs()]
        rec = self._record(cap, category, mpn, name, pairs, grids)
        if doc_path(cap.url) == HERELINK_PAGE:
            rec.notes.append(HELD_PREFIX + HELD_SEVERAL_PARTS)
            return rec
        if category == "gps":
            row = _first(pairs, "GNSS systems")
            if row and "constellations" not in rec.fields:
                self._reading(rec, "constellations", constellations_of(row[1]), row)
        if category == "flight_controller":
            self._prose_counts(rec, html)
        self._power(rec, pairs, category)
        self._hold_if_refused(rec, category)
        return rec

    def herelink_parts(self, cap: RawCapture, html: str) -> list[CandidateRecord]:
        """The Herelink overview's parts: per version, the controller (radio) from the shared '1. Airunit and Controller' table and
        the '2. Controller' table, and the air unit (receiver) from the shared table and its own 'Airunit<version>' table. The
        controller's versions are the ones its cells name by label; the air units', their tables' headings. Each part's protocol is
        the link's own name with its version ('Herelink 1.0') when the page names the link (`link_clause`, `protocol_note`). One
        held candidate, with the reason, when the page no longer has these tables."""
        grids = spec_grids(html)
        squashed = [(re.sub(r"\s+", "", g.heading.lower()), g) for g in grids]
        shared = next((g for h, g in squashed if "airunit" in h and "controller" in h), None)
        controller = next((g for h, g in squashed if "controller" in h and "airunit" not in h), None)
        airunits = {m.group(1): g for h, g in squashed if (m := _AIRUNIT_HEADING.match(h))}
        if shared is None or controller is None or not airunits:
            rec = ingest_capture(cap, b"", "radio", self.brand or self.publisher, "HERELINK", self.publisher, self.publisher_class, self.licence, "Herelink")
            rec.notes.append(f"{HELD_PREFIX}the Herelink overview's tables were not found (shared: {shared is not None}, controller: {controller is not None}, "
                             f"air units: {sorted(airunits)}); the capture is saved for a human")
            return [rec]
        clause, named, pairing = link_clause(html), versions_clause(html), pairing_clause(html)
        out: list[CandidateRecord] = []
        for version in cell_versions(controller) or [""]:
            out.append(self._herelink_part(cap, "radio", "controller", version, [shared, controller], clause, named, pairing))
        for version, own in sorted(airunits.items()):
            out.append(self._herelink_part(cap, "receiver", "airunit", version, [shared, own], clause, named, pairing))
        return out

    def _herelink_part(self, cap: RawCapture, category: str, part: str, version: str, grids: list[Grid], clause: str | None,
                       named: str | None, pairing: str | None = None) -> CandidateRecord:
        """One Herelink part of one version ('' when the page names none) from its tables' cells of that part and version; the
        protocol only when the page names the link (`clause`), then the link's name with the version; the closed link (ENG-142)
        when the page also pairs the ground station with the air unit (`pairing`), named 'CubePilot <protocol>'."""
        word = "CONTROLLER" if part == "controller" else "AIRUNIT"
        mpn = f"HERELINK-{version}-{word}" if version else f"HERELINK-{word}"
        name = f"Herelink {version} {'Controller' if part == 'controller' else 'Airunit'}".replace("  ", " ")
        pairs: list[tuple[str, str]] = []
        for g in grids:
            for k, v in g.pairs():
                text = select_cell(v, part, version)
                if text:
                    pairs.append((k, text))
        rec = self._record(cap, category, mpn, name, pairs, grids)
        rec.notes.insert(0, f"the {'controller' if part == 'controller' else 'air unit'} of Herelink {version or '(no version named)'}: cells naming another version or "
                            f"the other part left out, their labels removed")
        if clause:
            protocol = f"Herelink {version}" if version else "Herelink"
            rec.fields["protocol"] = protocol
            rec.field_derivation["protocol"] = Derivation.PARSED_HTML
            rec.notes.append(protocol_note(protocol, version, clause, named))
            if pairing:
                link = f"{self.brand or self.publisher} {protocol}"
                rec.fields["closed_link"] = link
                rec.field_derivation["closed_link"] = Derivation.PARSED_HTML
                rec.notes.append(f"closed_link '{link}': the page pairs the parts of one Herelink ('{pairing}'), a closed link of their own; a part of it "
                                 "pairs only with the other part of its own version")
        band = _first(pairs, "Frequency Band")
        if band:
            mhz = bands_mhz(band[1])
            if category == "radio" and mhz:
                self._reading(rec, "bands_mhz", mhz, band)
            elif category == "receiver" and len(mhz) == 1:
                self._reading(rec, "band_mhz", mhz[0], band)
        if category == "receiver":
            sbus = _first(pairs, "S.bus Interface")
            if sbus and re.search(r"s\.?bus", sbus[1], re.I):
                self._reading(rec, "output_protocol", "SBUS", sbus)
            self._video_inputs(rec, pairs)
            rec.notes.append("the air unit also carries telemetry (its 'UART Interface' row), which the receiver schema has no field for")
        else:
            screen = _first(pairs, "Screen")
            inches = _INCHES.match(screen[1].strip()) if screen else None
            if screen and inches:
                self._reading(rec, "screen_in", float(inches.group(1)), screen)
            rec.notes.append("the controller has its own screen (its 'Screen' row) and is the ground station the page's HD video reaches: the ground kit's radio and monitor in one")
        self._power(rec, pairs, category)
        self._hold_if_refused(rec, category)
        return rec

    def _record(self, cap: RawCapture, category: str, mpn: str, name: str | None, pairs: list[tuple[str, str]], grids: list[Grid]) -> CandidateRecord:
        """The engine's parser on the pairs (as one HTML table): fields the category's schema model has are kept; a cell the
        normaliser would misread (`figure_ambiguity`) is set aside; every pair that gave no field the record keeps is unmapped."""
        usable: list[tuple[str, str]] = []
        aside: dict[str, str] = {}
        for k, v in pairs:
            why = figure_ambiguity(v) if canonical_key(k, category) else None
            if why:
                aside[k] = f"{v} (set aside: {why})"
            else:
                usable.append((k, v))
        rec = ingest_capture(cap, as_table(usable).encode("utf-8"), category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, name)
        allowed = model_fields(category)
        dropped = sorted(f for f in rec.fields if f not in allowed)
        for f in dropped:
            rec.fields.pop(f)
        unmapped: dict[str, str] = {}
        for k, v in usable:
            gave = set(normalise_record({k: v}, category)[0])
            if not gave & set(rec.fields):
                unmapped.setdefault(k, v)
        rec.unmapped = {**unmapped, **aside}
        tables = ", ".join(f"'{g.heading}'" for g in grids) or "none"
        rec.notes.append(f"GitBook page: two-column tables read as cell text ({tables}); the engine's parser gave {', '.join(sorted(rec.fields)) or 'no field'}")
        if dropped:
            rec.notes.append(f"the parser also gave {', '.join(dropped)}, which the {category} schema has no field for: left in the unmapped fields")
        for k in aside:
            rec.notes.append(f"'{k}' set aside: {aside[k]}")
        return rec

    @staticmethod
    def _video_inputs(rec: CandidateRecord, pairs: list[tuple[str, str]]) -> None:
        """The air unit's camera inputs (ENG-142, `video_in`): the rows whose value says 'Camera video signal input', by the interface their
        label names ('Micro HDMI 1: Camera video signal input (Recommend)' is HDMI, on its Micro HDMI connector), each interface once.
        parsed_html, the rows in the notes; nothing when no row says so or a label names no interface the schema's inputs use."""
        rows = [(k, v) for k, v in pairs if _CAMERA_INPUT.search(v)]
        kinds = list(dict.fromkeys(_VIDEO_SPELLING[m.group(1).lower()] for k, _ in rows if (m := _VIDEO_INTERFACE.search(k))))
        if not rows or len(kinds) != 1:
            return
        rec.fields["video_in"] = kinds
        rec.field_derivation["video_in"] = Derivation.PARSED_HTML
        for k, _ in rows:
            rec.unmapped.pop(k, None)
        rec.notes.append(f"video_in {kinds!r} from {' and '.join(f'{k!r}: {v!r}' for k, v in rows)}: the {kinds[0]} interface, on the connectors the labels name")

    def _reading(self, rec: CandidateRecord, name: str, value: object, row: tuple[str, str]) -> None:
        """A field the engine's normaliser has no synonym for, read from the printed row: parsed_html, the row in the notes."""
        rec.fields[name] = value
        rec.field_derivation[name] = Derivation.PARSED_HTML
        rec.unmapped.pop(row[0], None)
        rec.notes.append(f"{name} {value!r} from '{row[0]}: {row[1]}'")

    def _power(self, rec: CandidateRecord, pairs: list[tuple[str, str]], category: str) -> None:
        row = _first(pairs, "Power Consumption")
        if row and "power_w" in model_fields(category) and "power_w" not in rec.fields:
            w = watts(row[1])
            if w is not None:
                self._reading(rec, "power_w", w, row)

    def _prose_counts(self, rec: CandidateRecord, html: str) -> None:
        """A flight controller's counts from the page's prose through the engine's `board_page_facts` ('14 PWM servo outputs'),
        for the fields the tables did not give; the phrase each count came from goes to the notes, and so does the reason a sensor list
        or a count the prose gives stays unread."""
        main = _main(html)
        facts = board_page_facts(str(main) if main is not None else html)
        computed = facts.get("computed", {})  # a count worked out from stated figures: derivation computed, with what and how (DECISIONS 6)
        for k in ("motor_outputs", "uarts", "mcu", "imus"):
            if k in facts and k not in rec.fields:
                rec.fields[k] = facts[k]
                rec.field_derivation[k] = Derivation.PARSED_HTML
                rec.notes.append(f"{k} {facts[k]!r} from the page's prose" + (f" ('{facts[k + '_from']}')" if k + "_from" in facts else ""))
                if k in computed:
                    rec.field_derivation[k] = Derivation.COMPUTED
                    rec.field_derived_from[k], rec.field_note[k] = list(computed[k][0]), computed[k][1]
                    rec.notes.append(f"{k} {computed[k][1]}")
            elif k + "_unread" in facts and k not in rec.fields:  # alternatives, versions, products, a sum: the reason stays with the record (CAT-048)
                rec.notes.append(f"{k} not read from the page's prose: {facts[k + '_unread']}")

    def _hold_if_refused(self, rec: CandidateRecord, category: str) -> None:
        missing = [f for f in model_required(category) if f not in rec.fields]
        if missing:
            rec.notes.append(f"{HELD_PREFIX}the page prints no {', '.join(missing)}, which the {category} schema requires")


CUBEPILOT = register(CubePilotDocsAdapter(
    name="cubepilot", hosts=("docs.cubepilot.org",), publisher="CubePilot", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="docs",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(SITEMAP,),
    product_url_patterns=tuple(rf"^https?://docs\.cubepilot\.org{p}/?$" for p, _ in PAGES), brand="CubePilot", status="built",
    extra={"site_host": "cubepilot.org (cubepilot.com redirects there): a JavaScript-only Angular app, register row, no specification; not read",
           "markdown_route": "every docs page also at <path>.md (llms.txt lists them)", "multi_part_pages": {HERELINK_PAGE: "the controller (radio) and the air unit (receiver) of Herelink 1.0 and 1.1"}},
    note="GitBook docs; terms silent (neither host publishes terms; /licences licenses the Cube's hardware design files, not the documentation), licence unknown, "
         "robots allow (register 2026-11-07). The tables are ARIA grids the adapter reads as cell text for the engine's parser. Here 4: mass_g, constellations. "
         "Herelink: four parts (controller as radio, air unit as receiver, 1.0 and 1.1) with mass_g, dims, band, power_w, the protocol 'Herelink 1.0' or "
         "'Herelink 1.1' and the closed link 'CubePilot Herelink 1.0' or '1.1' (each controller pairs with its own version's air unit; no pairing across "
         "versions is assumed), the air unit's S.bus output and its camera inputs (video_in HDMI, two Micro HDMI rows). The Cube's specifications page is "
         "the family's and prints no mass: not filed; no Cube Orange+ or Cube Blue H7 page exists in the sitemap"))

ADAPTERS = (CUBEPILOT,)
