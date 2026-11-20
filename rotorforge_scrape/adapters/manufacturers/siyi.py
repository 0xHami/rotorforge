"""SIYI (siyi.biz), package pub-siyi: the own site of SIYI Technology (Shenzhen) Co., Ltd., a statically generated Next.js site served
by Tengine, Chinese under /zh/ and English under /en/ (the x-default); the English pages are read. Register row read 2026-11-09: no
terms of use are published (the footer's one policy, 'After-sale Service' at /en/privacyPolicy/, is SIYI's After-Sale Policy on
returns, exchanges, warranty and repairs, silent on automated access), no licence is published (the footer's 'Copyright @ 2017-2026
SIYI Technology All Rights Reserved.' only, so the licence is unknown), and robots.txt bars only /*/agency, /*/preview and /preview.

Discovery is the sitemap: /sitemap.xml is an index with one child, /sitemap-0.xml (703 URLs on 2026-11-09). A product has a main page
and sub-pages (spec, comparison, download, faq, gallery, list); only the English spec page, /en/product/<type>/<slug>/spec/, carries
the specification, so only it is a product page here (34 products had one). A product without a spec page is not filed.

What a spec page publishes: a 'Technical Specifications' block (`section.product-param-part`) of titled groups (`section.param-group`
with an `<h3>`), each a list of rows (`div.param-row`: a `product-param-label` span and a `product-param-value` span whose lines are
`<div>`s); rows SIYI left empty are not rendered. No JSON-LD, no `<h1>`, no Open Graph title; the `<title>` is '<product> -
Specifications' or '<product> - Specs - SIYI'. The page renders the rows a second time for small screens and carries them again in its
Next.js data; the adapter reads the first rendered block.

A page describes more than one part. The MK32's (a handheld ground station) has the handset's groups ('Overall', 'Ground Station -
Basic Spes', 'Ground Station - Transmission & Interfaces'), the air unit packed with it ('Air Unit') and accessories sold in combos
('R1M Recording FPV Camera (Optional, packed with both HM30 combos)'); the HM30's (a datalink) has 'Overall', 'Ground Unit', 'Air
Unit' and three optional accessories. `parse_specs` reads the groups of the part its category names: never a group whose title says
Optional (another product, sold in a combo), on a radio's page never a group titled 'Air Unit ...' (it names the paired air unit
only), on a receiver's or vtx's page never a group titled 'Ground ...'. A value that lists configurations under sub-labels (lines ending in ':', such as 'HM30 Air Unit:' / '74 g' /
'HM30 Air Unit + 4S to 18S Power Module:' / '109 g') is read under the one sub-label that names neither a combination ('+') nor an
option; with none or several such sub-labels the row is not read. Read whole, the joined text gives the engine no mass: its first
figure is the 30 of 'HM30', in no mass unit.

Each row goes through the engine's normaliser; the adapter files `mass_g` and `dims` from it, the two fields the saved pages show it
reading correctly, and keeps every other row unmapped: the normaliser would file a handset's 'Battery Capacity' as a battery's
capacity (a camera's 'Operating Voltage: 12V' names no cell count and stays unmapped). The same field read from two rows with different values is not
filed. A camera's system and interface come from its video output row ('Video Output Port', 'Video Output Interface') when the row
names one output and that output is Ethernet: system 'ethernet' (the schema's word for an Ethernet camera) and interface 'Ethernet',
filed as parsed_html with the printed row in the notes. A row naming several outputs gives neither, because the schema's system holds
one value. The notes list the groups read and those not read, and name the printed row of every reading the normaliser does not make
alone (a value under a sub-label, a camera's system); the record's name is 'SIYI <product>' from the page title.

Closed links (ENG-142). SIYI's handsets and datalinks print no open RF protocol or band (the MK32's Frequency row is empty, the HM30
names no video system the vtx schema knows): each is one end of a closed digital link, named from the pages' own pairing statement.
A handset's page prints the air unit SIYI packs and pairs with it in its 'Air Unit' group, under sub-labels that name it ('HM30 Air
Unit:'); a datalink's page prints its own air unit the same way. The radio record (the handset) and the receiver record (the air
unit: a datalink files its air end, which gives the flight controller S.Bus and takes the camera's video) carry the closed link
'SIYI <air unit>', so the MK32 and the HM30 air unit pair. The 'Overall' group's transmission row ('Transmission: 15 km',
'Max Transmission Range: 20 km', each '(Unobstructed, free of interference)') gives `max_range_km`; the air unit's video input line
('Video Input / Network Communication: LAN (GH1.25 8-Pin)') gives `video_in`, Ethernet because the page itself names its LAN port
an Ethernet port ('Ethernet Port: LAN (GH1.25 4-pin)'); its RC signal output line ('S.Bus RC Signal Output: S.Bus Out (GH1.25
3-Pin)') gives `output_protocol` SBUS; a handset's 'Monitor Size' row ('Monitor Size: 7-inch' in 'Ground Station - Basic Spes')
gives `screen_in`, the screen the link's video is shown on (a datalink's ground unit is never read, so the HM30's 'Monitor:
0.96-inch OLED Display', a status display, is no handset's screen). Each reading is parsed_html with the printed rows in the notes, except
`video_in`: the air unit prints 'LAN', so 'Ethernet' is computed from the two lines, its provenance names them (and the packed
camera's line) as what it is derived from, and its note also quotes the camera SIYI packs with the link ('Video Output Port:
Ethernet' in 'R1M Recording FPV Camera (Optional, packed with both HM30 combos)'). A handset
or datalink page that names no single air unit is held for the open protocol it then requires.

What the saved pages give: the MK32 files a sourced radio (1440 g, 308 x 148 x 72 mm, closed link SIYI HM30, 15 km, a 7 in screen); the HM30
files a sourced air unit (74 g, 70 x 55 x 16 mm, closed link SIYI HM30, 20 km, video in Ethernet, S.Bus out); the R1M FPV HD Camera files a
sourced camera (system ethernet, interface Ethernet, 39 g, 42 x 42 x 25 mm), which the HM30 air unit takes; the A8 mini names three
video outputs (Ethernet, CVBS, Micro-HDMI) and is held. A record that lacks a field its category requires is held with the reason,
so promote never meets a record the schema refuses or the sourced gate cannot pass.

Category comes from the URL's product type: hand-gcs (Handheld Ground Control Station) is a radio; image-digital-link (Datalink) a
receiver (its air unit), except the 2.4G Datalink, whose slug says 'data-transmission-radio' (a data radio, no video); the three gimbal camera types and,
under accessories, a slug that names a camera, a camera; flight-control a flight controller; gps-rtk a gps; all-in-one-propulsion-kit
a powertrain (held: the schema nests a motor and an ESC record). RC Hobby (FT24, FM30), the converters, the power modules, the
airspeed sensors, the AI tracking module and the software name no part. The MPN is the product's name as the page title prints it,
upper-cased, without the page suffix and a leading 'SIYI': the site publishes no SKU, and a slug is not always that name
('mk15-industry' is the 'MK15 Enterprise'), so a URL alone names no MPN and each page is named from its title when fetched."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, get_args
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX
from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_engine.schema.components import CATEGORY_MODEL, AirUnit, Category, required_for
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, page_text

SITE = "https://siyi.biz/"
# the English spec page of a product; the same page with a query or a fragment is not another product
SPEC_PAGE = r"(?<![\w.])(?:www\.)?siyi\.biz/en/product/[A-Za-z0-9-]+/[A-Za-z0-9-]+/spec/?$"
_PRODUCT_PATH = re.compile(r"/product/([A-Za-z0-9-]+)/([A-Za-z0-9-]+)(?:/|$)")
_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.S | re.I)
_PAGE_SUFFIX = re.compile(r"(?:^|\s+)-\s+(?:Spec(?:ification)?s(?:\s+-\s+SIYI)?|SIYI)\s*$", re.I)

# SIYI's product types (the URL segment after /product/, sitemap of 2026-11-09) that name one category for every product they hold
TYPE_CATEGORY: dict[str, str] = {
    "hand-gcs": "radio",  # Handheld Ground Control Station: UniRC 10 Pro, UniRC 7, MK32, MK15 Enterprise, MK15 Agriculture
    "image-digital-link": "receiver",  # Datalink: DK32S, HM30, the air unit of a closed link (the 2.4G Datalink excepted, DATA_RADIO)
    "tri-axis-single-camera-gimbal": "camera",  # A8 mini, ZR30, ZR10
    "tri-axis-multi-sensor-gimbal-pod": "camera",  # ZT30, ZT6
    "single-axis-agri-camera": "camera",  # A2 mini
    "flight-control": "flight_controller",  # UniFC 6 PICO, N7
    "gps-rtk": "gps",  # UniGNSS M10, RTK Positioning & Orientation Module, F9P RTK
    "all-in-one-propulsion-kit": "powertrain",  # E8, E6, E3, D6
}
DATA_RADIO = "data-transmission"  # the 2.4G Datalink's slug, '2dot4g-data-transmission-radio': a data radio, no video
ACCESSORIES = "accessories"  # a camera when its slug names one (R1M FPV HD Camera, Industrial-Grade HD FPV Camera); else no part
READ_FIELDS = ("mass_g", "dims")  # the normaliser's fields this adapter files (module docstring)
_AIR_END = re.compile(r"^air unit\b", re.I)
_GROUND_END = re.compile(r"^ground\b", re.I)
_VIDEO_OUTPUT = re.compile(r"^video output\b", re.I)
_AIR_UNIT_LABEL = re.compile(r"^(?P<name>.+?)\s+Air Unit\s*:$", re.I)  # 'HM30 Air Unit:', the sub-label that names an air unit
_RANGE_LABEL = re.compile(r"^(?:max(?:imum)?\s+)?transmission(?:\s+(?:range|distance))?$", re.I)  # 'Transmission', 'Max Transmission Range'
_KM = re.compile(r"^(\d+(?:\.\d+)?)\s*km$", re.I)
_VIDEO_INPUT_LINE = re.compile(r"^video input\b[^:]*:\s*(?P<port>[^(]+?)\s*(?:\(.*\))?$", re.I)  # 'Video Input / Network Communication: LAN (GH1.25 8-Pin)'
_LAN_IS_ETHERNET = re.compile(r"^ethernet port\s*:\s*lan\b|\blan\s*\(ethernet\)", re.I)  # 'Ethernet Port: LAN (GH1.25 4-pin)', 'LAN (Ethernet)'
_PACKED = re.compile(r"\bpacked with\b", re.I)  # a group of a part SIYI packs with the product: 'R1M Recording FPV Camera (Optional, packed with both HM30 combos)'
_RC_OUTPUT_LINE = re.compile(r"^[^:]*\bRC signal output\s*:", re.I)  # 'S.Bus RC Signal Output: S.Bus Out (GH1.25 3-Pin)'
_SBUS = re.compile(r"\bs\.?\s?bus\b", re.I)
_SCREEN_LABEL = re.compile(r"^monitor size$", re.I)  # a handheld ground station's screen: 'Monitor Size: 7-inch' (the MK32's 'Ground Station - Basic Spes')
_INCHES = re.compile(r"^(\d+(?:\.\d+)?)\s*-?\s*(?:inch(?:es)?|in)\b", re.I)  # '7-inch', '5.46 inch'
NO_SPEC_BLOCK = "the page carries no Technical Specifications block (section.product-param-part)"
ZERO_WIDTH_SPACE = chr(0x200B)  # SIYI's CMS leaves one in some labels ('\u200bOperating Temperature' on the MK32 page)


@dataclass
class Row:
    label: str
    lines: list[str]  # the value's lines as printed, empty lines dropped


@dataclass
class Group:
    name: str
    rows: list[Row]


def _text(el: Any) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True).replace(ZERO_WIDTH_SPACE, "")).strip()


def spec_groups(html: str) -> list[Group] | None:
    """The groups of the page's first rendered 'Technical Specifications' block, in page order; None when the page has no block.
    Assumes SIYI's 2026 markup (module docstring); a value span without `<div>` lines is one line."""
    from bs4 import BeautifulSoup, Tag

    block = BeautifulSoup(html, "lxml").find("section", class_="product-param-part")
    if not isinstance(block, Tag):
        return None
    groups: list[Group] = []
    for sec in block.find_all("section", class_="param-group"):
        h3 = sec.find("h3")
        rows: list[Row] = []
        for div in sec.find_all("div", class_="param-row"):
            label, value = div.find("span", class_="product-param-label"), div.find("span", class_="product-param-value")
            if not isinstance(label, Tag) or not isinstance(value, Tag):
                continue
            lines = [t for t in (_text(d) for d in value.find_all("div", recursive=False)) if t] or [t for t in [_text(value)] if t]
            rows.append(Row(_text(label), lines))
        groups.append(Group(_text(h3) if isinstance(h3, Tag) else "", rows))
    return groups


def not_this_part(group: str, category: str) -> str | None:
    """Why a group of a spec page does not describe the part `category` names, or None when it does: a group titled Optional is
    another product sold in a combo; a radio (or goggles) is the ground end of a link, so a group titled 'Air Unit ...' is not it; a
    vtx (or receiver) is the air end, so a group titled 'Ground ...' is not it."""
    if "optional" in group.lower():
        return "an optional accessory"
    if category in ("radio", "goggles") and _AIR_END.match(group):
        return "the air end of the link"
    if category in ("vtx", "receiver") and _GROUND_END.match(group):
        return "the ground end of the link"
    return None


def own_value(lines: list[str]) -> tuple[str | None, str | None]:
    """(value text, sub-label) for one row. Without sub-labels (lines ending in ':') the value is the lines joined and the sub-label
    None. With sub-labels the value is the lines under the one sub-label that names neither a combination ('+') nor an option; when
    none or several qualify, (None, None): the row names configurations and no rule says which is the part."""
    subs = [i for i, line in enumerate(lines) if line.endswith(":")]
    if not subs:
        return (" ".join(lines) or None), None
    plain = [i for i in subs if "+" not in lines[i] and "optional" not in lines[i].lower()]
    if len(plain) != 1:
        return None, None
    i = plain[0]
    end = next((j for j in subs if j > i), len(lines))
    return (" ".join(lines[i + 1:end]) or None), lines[i]


def video_output(rows: list[Row]) -> tuple[dict[str, str], str, str | None]:
    """({'system': 'ethernet', 'interface': 'Ethernet'}, note, the row's label) when the camera's video output row names one output
    and it is Ethernet; else ({}, the reason, None). The outputs are the row's lines, each split at '/' and ','."""
    found = [r for r in rows if _VIDEO_OUTPUT.match(r.label)]
    if not found:
        return {}, "the page prints no video output row", None
    if len(found) > 1:
        return {}, f"the page prints {len(found)} video output rows ({', '.join(repr(r.label) for r in found)})", None
    row = found[0]
    outputs = [o.strip() for line in row.lines for o in re.split(r"[/,]", line) if o.strip()]
    if len(outputs) != 1:
        return {}, f"the {row.label!r} row names {len(outputs)} outputs ({', '.join(outputs)}) and the camera schema's system holds one", None
    if not re.search(r"\bethernet\b", outputs[0], re.I):
        return {}, f"the {row.label!r} row names {outputs[0]!r}, which this adapter reads as no camera system", None
    return {"system": "ethernet", "interface": "Ethernet"}, f"system 'ethernet' and interface 'Ethernet' from '{row.label}: {' / '.join(row.lines)}'", row.label


def air_unit_names(groups: list[Group]) -> dict[str, list[str]]:
    """The air units the groups' value sub-labels name ('HM30 Air Unit:' names 'HM30'), each with the labels of the rows that
    print it, in page order; a sub-label of a combination ('HM30 Air Unit + 4S to 18S Power Module:') names none."""
    found: dict[str, list[str]] = {}
    for g in groups:
        for row in g.rows:
            for line in row.lines:
                m = _AIR_UNIT_LABEL.match(line)
                if m and "+" not in line and row.label not in found.get(m.group("name").strip(), []):
                    found.setdefault(m.group("name").strip(), []).append(row.label)
    return found


def closed_link_name(groups: list[Group], product: str | None, category: str) -> tuple[str | None, str]:
    """(the closed link's name, the note) from the page's own pairing statement (ENG-142). A handset's page (radio) prints the
    air unit SIYI pairs and packs with it in its 'Air Unit' group, the air end of its link; a datalink's page (receiver) prints
    its own air unit in its own 'Air Unit' group, which must be the page's product. The link is named 'SIYI <air unit>', so the
    handset and the air unit the pages name alike pair. (None, the reason) when the groups name no air unit, several, or, on a
    datalink's page, another product's."""
    air = [g for g in groups if _AIR_END.match(g.name) and "optional" not in g.name.lower()]
    names = air_unit_names(air)
    where = ", ".join(repr(g.name) for g in air) or "no 'Air Unit' group"
    if len(names) != 1:
        return None, (f"the page's {where} names no air unit by a sub-label ('<name> Air Unit:')" if not names
                      else f"the page's {where} names {len(names)} air units ({', '.join(names)}) and a closed link pairs with one")
    (name, rows), = names.items()
    printed = f"'{name} Air Unit:' in {', '.join(repr(r) for r in rows)} of {where}"
    if category == "receiver":
        if not product or name.casefold() != product.casefold():
            return None, f"the page's air unit is the '{name} Air Unit' ({printed}), not the page's product {product!r}"
        return f"SIYI {name}", (f"closed_link 'SIYI {name}' from {printed}: the page's own air unit; a handset whose page names the '{name} Air Unit' "
                                "as its air unit pairs with it")
    return f"SIYI {name}", (f"closed_link 'SIYI {name}' from {printed}, the air end of the handset's link: SIYI pairs and packs the handset with the "
                            f"'{name} Air Unit'")


def stated_range(groups: list[Group]) -> tuple[float | None, str]:
    """(km, the note) from the 'Overall' group's transmission row ('Transmission: 15 km / (Unobstructed, free of interference)',
    'Max Transmission Range: 20 km / ...'): the range SIYI states for the link, under the condition printed with it. (None, the
    reason) when the group prints no such row, several, or a first line that is not one distance in km."""
    rows = [(g.name, r) for g in groups if g.name.strip().lower() == "overall" for r in g.rows if _RANGE_LABEL.match(r.label)]
    if len(rows) != 1:
        return None, ("the 'Overall' group prints no transmission range" if not rows else f"the 'Overall' group prints {len(rows)} transmission rows")
    group, row = rows[0]
    m = _KM.match(row.lines[0]) if row.lines else None
    if not m:
        return None, f"'{row.label}: {' / '.join(row.lines)}' prints no single distance in km"
    return float(m.group(1)), f"max_range_km {float(m.group(1)):g} from '{row.label}: {' / '.join(row.lines)}' in {group!r}: the range SIYI states for the link, under its printed condition"


def video_input(groups: list[Group], all_groups: list[Group]) -> tuple[list[str], str, Derivation, list[str]]:
    """(the air unit's video inputs, the note, the derivation, what a computed value is derived from) from its group's video input
    line ('Video Input / Network Communication: LAN (GH1.25 8-Pin)'): the port as printed (parsed_html), except that a LAN port reads
    as Ethernet when the page itself names its LAN port an Ethernet port (a line 'Ethernet Port: LAN (...)' or '... LAN (Ethernet)' in
    any group). The air unit prints 'LAN', not 'Ethernet', so that value is computed from the two lines (each '<group> / <row>: <line>'
    in the derived-from list), and the note also quotes the video output of a part SIYI packs with the link ('Video Output Port:
    Ethernet' of the R1M camera, 'packed with both HM30 combos') when the page prints one. ([], the reason, parsed_html, []) when the
    group prints no video input line or several."""
    found = [(g.name, r.label, line, m.group("port").strip()) for g in groups if _AIR_END.match(g.name) for r in g.rows for line in r.lines
             if (m := _VIDEO_INPUT_LINE.match(line))]
    if len(found) != 1:
        return [], ("the air unit prints no video input" if not found else f"the air unit prints {len(found)} video input lines"), Derivation.PARSED_HTML, []
    group, label, line, port = found[0]
    printed = f"'{line}' in '{label}' of {group!r}"
    if port.upper() == "LAN":
        same = next(((g.name, r.label, x) for g in all_groups for r in g.rows for x in r.lines if _LAN_IS_ETHERNET.search(x)), None)
        if same is not None:
            packed = next(((g.name, r.label) for g in all_groups if _PACKED.search(g.name) for r in g.rows
                           if _VIDEO_OUTPUT.match(r.label) and [x.strip().lower() for x in r.lines] == ["ethernet"]), None)
            sources = [f"{group} / {label}: {line}", f"{same[0]} / {same[1]}: {same[2]}"] + ([f"{packed[0]} / {packed[1]}: Ethernet"] if packed else [])
            return ["Ethernet"], (f"video_in ['Ethernet'] computed from {printed}, which prints the port as LAN, and the page's own name for its LAN port, "
                                  f"an Ethernet port ('{same[2]}' in '{same[1]}' of {same[0]!r})"
                                  + (f"; the part SIYI packs with the link gives Ethernet video ('{packed[1]}: Ethernet' in {packed[0]!r})" if packed else "")), Derivation.COMPUTED, sources
    return [port], f"video_in [{port!r}] from {printed}, the port as printed", Derivation.PARSED_HTML, []


def rc_output(groups: list[Group]) -> tuple[str | None, str]:
    """(the air unit's RC output to the flight controller, the note) from its group's RC signal output line ('S.Bus RC Signal Output: S.Bus
    Out (GH1.25 3-Pin)'): SBUS when the line names S.Bus, the spelling the receiver records use. (None, the reason) when the group prints no
    such line, several, or one that names another output."""
    found = [(g.name, r.label, line) for g in groups if _AIR_END.match(g.name) for r in g.rows for line in r.lines if _RC_OUTPUT_LINE.match(line)]
    if len(found) != 1:
        return None, ("the air unit prints no RC signal output line" if not found else f"the air unit prints {len(found)} RC signal output lines")
    group, label, line = found[0]
    if not _SBUS.search(line):
        return None, f"'{line}' in '{label}' of {group!r} names no S.Bus output"
    return "SBUS", f"output_protocol 'SBUS' from '{line}' in '{label}' of {group!r}: the RC signal the air unit gives the flight controller"


def screen_size(groups: list[Group]) -> tuple[float | None, str, str | None]:
    """(inches, the note, the row's label) from a handset's 'Monitor Size' row ('Monitor Size: 7-inch' in 'Ground Station - Basic Spes'):
    the diagonal of the screen the handset shows a closed link's video on (ENG-142). (None, the reason, None) when the groups print no
    such row, several, or a value that opens with no size in inches."""
    rows = [(g.name, r) for g in groups for r in g.rows if _SCREEN_LABEL.match(r.label)]
    if len(rows) != 1:
        return None, ("the handset prints no screen size" if not rows else f"the handset prints {len(rows)} screen size rows"), None
    group, row = rows[0]
    text = " ".join(row.lines)
    m = _INCHES.match(text)
    if not m:
        return None, f"'{row.label}: {text}' prints no size in inches", None
    return float(m.group(1)), f"screen_in {float(m.group(1)):g} from '{row.label}: {text}' in {group!r}: the handset's own screen", row.label


def _either(values: list[str]) -> str:
    """'a', 'a or b', 'a, b or c'."""
    return values[0] if len(values) == 1 else ", ".join(values[:-1]) + " or " + values[-1]


def _shown(v: object) -> str:
    return f"{v:g}" if isinstance(v, float) else repr(v)


def product_name(title: str | None) -> str | None:
    """The product's name as a spec page's `<title>` prints it: 'MK32 - Specifications' gives 'MK32', 'A8 mini - Specs - SIYI' gives
    'A8 mini'; a leading 'SIYI ' is the brand, not the name. None when nothing is left."""
    if not title:
        return None
    name = _PAGE_SUFFIX.sub("", re.sub(r"\s+", " ", title).strip()).strip()
    name = re.sub(r"^SIYI(?:\s+|$)", "", name, flags=re.I).strip()
    return name or None


def required(category: str, closed_link: bool = False) -> list[str]:
    """The fields a record of this category must carry: those its schema model requires (no default) and those the sourced gate
    requires (`required_for`), in that order. A receiver or handset of a closed link (ENG-142) is the closed link's model: it
    names the link in place of an open protocol and band."""
    cat = Category(category)
    model = AirUnit if closed_link and cat == Category.RECEIVER else CATEGORY_MODEL[cat]
    named = [n for n, f in model.model_fields.items() if f.is_required() and n not in ("id", "category", "brand", "mpn", "name")]
    return list(dict.fromkeys(named + required_for(cat, closed_link)))


def system_vocabulary(category: str) -> list[str]:
    """The values the category's schema allows for `system` (a Literal), [] when it has none."""
    f = CATEGORY_MODEL[Category(category)].model_fields.get("system")
    return [str(v) for v in get_args(f.annotation)] if f is not None else []


class SIYIAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The category SIYI's product type names (the URL segment after /product/; TYPE_CATEGORY, DATA_RADIO, ACCESSORIES); None
        without a product URL: a title alone ('MK32 - Specifications') does not say which part it is."""
        m = _PRODUCT_PATH.search(urlsplit(url).path) if url else None
        if not m:
            return None
        ptype, slug = m.group(1).lower(), m.group(2).lower()
        if ptype == ACCESSORIES:
            return "camera" if "camera" in slug.split("-") else None
        if ptype == "image-digital-link" and DATA_RADIO in slug:
            return None
        return TYPE_CATEGORY.get(ptype)

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The product's name from a page title, upper-cased (`product_name`); None without a title. Assumes no SKU: the site
        publishes none, and a URL slug is not always the product's name, so `sku` and `handle` name nothing."""
        name = product_name(title)
        return name.upper() if name else None

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The rows of the groups that describe the part (module docstring) through the engine's normaliser, `mass_g` and `dims`
        kept; a camera's system and interface from its video output row. Assumes an HTML spec page of SIYI's 2026 site. Held (a
        `held:` note) when the page has no Technical Specifications block or lacks a field the category requires."""
        html = content.decode("utf-8", "replace")
        title = _TITLE.search(html)
        product = product_name(page_text(title.group(1)) if title else None) or product_name(name)  # the title as `name_from_page` reads it
        src = make_source(cap.url, self.publisher, self.publisher_class, self.licence, retrieved_at=cap.fetched_at)
        rec = CandidateRecord(category=category, brand=self.brand or self.publisher, mpn=mpn, name=f"{self.brand} {product}" if product else (name or f"{self.brand} {mpn}"),
                              derivation=Derivation.PARSED_HTML, source=src, capture=cap)
        groups = spec_groups(html)
        if groups is None:
            rec.notes.append(HELD_PREFIX + NO_SPEC_BLOCK)
            return rec
        own = [g for g in groups if not_this_part(g.name, category) is None]
        skipped = [f"{g.name!r} ({not_this_part(g.name, category)})" for g in groups if g not in own]
        rec.notes.append(f"read the groups {', '.join(repr(g.name) for g in own) or 'none'}" + (f"; not read: {', '.join(skipped)}" if skipped else ""))
        self._read_rows(rec, own, category)
        why = ""
        if category == "camera":
            values, note, label = video_output([r for g in own for r in g.rows])
            for f, v in values.items():
                rec.fields[f] = v
                rec.field_derivation[f] = Derivation.PARSED_HTML  # the printed output, in the schema's vocabulary
            if values:
                rec.notes.append(note)
                rec.unmapped.pop(label or "", None)
            else:
                why = note
        closed = False
        if category in ("radio", "receiver"):
            closed, why = self._closed_link(rec, groups, own, category, product)
        if category == "radio":
            inches, screen_note, label = screen_size(own)
            if inches is not None:
                rec.fields["screen_in"] = inches
                rec.field_derivation["screen_in"] = Derivation.PARSED_HTML
                rec.notes.append(screen_note)
                rec.unmapped.pop(label or "", None)
        missing = [f for f in required(category, closed) if f not in rec.fields]
        if missing:
            if not why and "system" in missing and system_vocabulary(category):
                why = f"the {category} schema's system takes {_either(system_vocabulary(category))} and the page names none of them"
            rec.notes.append(f"{HELD_PREFIX}the spec page prints no {', '.join(missing)}, which a {category} record requires" + (f": {why}" if why else ""))
        return rec

    @staticmethod
    def _closed_link(rec: CandidateRecord, groups: list[Group], own: list[Group], category: str, product: str | None) -> tuple[bool, str]:
        """A handset's or a datalink's closed link (ENG-142) from the page's own pairing statement (`closed_link_name`), with the
        range SIYI states for the link (`stated_range`) and, for the air unit, its video input (`video_input`); each filed with the
        printed rows in the notes, parsed_html, the video input computed when it is not printed as filed (LAN read as Ethernet).
        (True, '') when the page names the link; (False, the reason) else, and the record falls back to the open protocol it then
        requires."""
        name, note = closed_link_name(groups if category == "radio" else own, product, category)
        if name is None:
            return False, f"no open protocol is printed and {note}"
        readings: list[tuple[str, object, str, Derivation]] = [("closed_link", name, note, Derivation.PARSED_HTML)]
        km, range_note = stated_range(own)
        if km is not None:
            readings.append(("max_range_km", km, range_note, Derivation.PARSED_HTML))
        if category == "receiver":
            ports, video_note, how, sources = video_input(own, groups)
            if ports:
                readings.append(("video_in", ports, video_note, how))
            if sources:  # a computed value carries what it comes from and how in its own provenance
                rec.field_derived_from["video_in"] = sources
                rec.field_note["video_in"] = "the air unit prints its video input as LAN; the page names its LAN port an Ethernet port"
            out, out_note = rc_output(own)
            if out:
                readings.append(("output_protocol", out, out_note, Derivation.PARSED_HTML))
        for field_name, value, why, how in readings:
            rec.fields[field_name] = value
            rec.field_derivation[field_name] = how
            rec.notes.append(why)
        for label in [r.label for g in own if g.name.strip().lower() == "overall" for r in g.rows if _RANGE_LABEL.match(r.label)] if km is not None else []:
            rec.unmapped.pop(label, None)
        return True, ""

    @staticmethod
    def _read_rows(rec: CandidateRecord, groups: list[Group], category: str) -> None:
        """Each row through the engine's normaliser; `mass_g` and `dims` filed, every other row unmapped. A field two rows give
        different values is filed from neither."""
        read: dict[str, tuple[object, str]] = {}  # field -> (value, the printed row)
        conflicts: dict[str, list[str]] = {}
        for g in groups:
            for row in g.rows:
                key = row.label if row.label not in rec.unmapped else f"{row.label} ({g.name})"
                value, sub = own_value(row.lines)
                fields = normalise_record({row.label: value}, category)[0] if value else {}
                kept = {f: v for f, v in fields.items() if f in READ_FIELDS}
                if not kept:
                    rec.unmapped[key] = " / ".join(row.lines)
                    continue
                printed = f"'{row.label}: {' / '.join(row.lines)}' in {g.name!r}"
                for f, v in kept.items():
                    if f in read and read[f][0] != v:
                        conflicts.setdefault(f, [read[f][1]]).append(printed)
                    read.setdefault(f, (v, printed))
                    if sub is not None:
                        rec.notes.append(f"{f} {_shown(v)} from {printed}: the lines under {sub!r}, the configuration that names the part alone")
        for f, (v, _) in read.items():
            if f in conflicts:
                rec.notes.append(f"{f} not filed: the rows disagree ({'; '.join(conflicts[f])})")
            else:
                rec.fields[f] = v


SIYI = register(SIYIAdapter(
    name="siyi", hosts=("siyi.biz",), publisher="SIYI", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(SITE + "sitemap.xml",), product_url_patterns=(SPEC_PAGE,), brand="SIYI", status="built",
    extra={"spec_block": "section.product-param-part", "store": "shop.siyi.biz (the footer's 'Online Stores'; its own register row: terms not read)"},
    note="SIYI Technology (Shenzhen) Co., Ltd.'s own site (Next.js, English under /en/); terms: none published (the footer's one policy is "
         "the After-Sale Policy, silent on automated access), no licence published (footer 'Copyright @ 2017-2026 SIYI Technology All Rights "
         "Reserved.' only: licence unknown), robots allow (register 2026-11-09). Discovery: the sitemap's English spec pages. The parser "
         "reads the part's own groups of the Technical Specifications block: mass_g and dims through the engine's normaliser, a camera's "
         "system and interface from a single Ethernet video output, a handset's and a datalink's closed link from the air unit their "
         "pages name (ENG-142) with the stated range and the air unit's video input and S.Bus output. The MK32 (radio) and the HM30 (its air unit) file "
         "one closed link, SIYI HM30; the R1M FPV HD Camera is filed; the A8 mini names three video outputs and is held"))

ADAPTERS = (SIYI,)
