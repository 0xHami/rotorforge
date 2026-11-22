"""UIUC Propeller Database text files -> propeller coefficients (CAT-030).

The UIUC Propeller Data Site (m-selig.ae.illinois.edu/props) publishes wind-tunnel measurements of small propellers as
plain-text files, one per propeller and run, linked from four volume pages. A data file is one header line of column names
over whitespace-separated numbers (APC PER3 files hold one block per RPM with a dozen columns; this parser reads the header
and the columns it names, nothing else). Two layouts are read, both checked on saved files:

    <prop>_static_<run>.txt   RPM  CT  CP          static thrust and power coefficients against RPM
    <prop>_<run>_<rpm>.txt    J  CT  CP  eta       an advance-ratio sweep at the RPM the file name ends in

A third name, <prop>_geom.txt, is the digitised blade geometry the volume page links as "Geometry"; it is recognised by its
name only, its body is not read (the schema has no field for it).

<prop> is mostly <family>_<D>x<P> with D and P in inches as the volume pages state ("the propeller size is given in inches,
e.g. APC 10x4.7 is a 10-inch diameter propeller with a pitch of 4.7 inch/revolution"): apcsf_8x3.8 is the APC Slow Flyer
8 x 3.8. Not always (the whole archive, below), so a record's size comes from the volume page (`page_size`). <run> is a run
number with the operator's initials (2777rd, kt1032); the volume page says the four-digit numbers are the RPM of each run.
Assumed: CT and CP are the standard coefficients with n in rev/s, the schema's convention for ct0 and cp0
(T = CT rho n^2 D^4, P = CP rho n^3 D^5). The saved files fit it: the static CT is about 0.1 (with n in rad/s it would be
about forty times smaller) and a sweep's eta column equals J CT / CP within the rounding of the published figures. The
volume 1 notes say the power coefficient was obtained from the measured torque coefficient and advance ratio. A static
file's ct0 and cp0 are the median over its RPM points, the APC parser's rule, with the spread and the RPM range reported
next to them. The volume page parser reads the brand heading, the series line and the size line above each "Data" line, so
every file is filed under the propeller UIUC lists it for. Every record cites UIUC the way the index page asks (`citation`).

The whole archive (PHY-010, `static_records`): a static file's name does not always print the size in inches. Volume 2 prints
millimetres for five propellers (kpf_96x70 is "96 mm X 70 mm" on its page), volumes 3 and 4 drop the decimal point for seven
(ancf_125x6 is "12.5 x 6"), and fourteen names print no size at all ("Tractor (1.85 in)" is on the page). So the size of a
static file is taken only when the volume page's size line above its link confirms it (`static_size`); the blade count only
where a name ('3b'), a page line ('(3 blade)', '2-Blade') or a volume's introduction ('2-bladed') states it (`static_blades`).

Candidates (CAT-039): a propeller record takes its size from the volume page's line above the file's link, never from the name
alone (`page_size`, the rule `static_size` applies); a page that cannot settle a size (no size line above the link, a diameter
without a pitch, a line that disagrees with the name, a file it does not link) leaves the record held with the reason. Every
data-file name is read by `data_file_name` (static, sweep and geometry, with the '3b' and 'spec2' infixes), and
`propeller_candidate` builds the record the uiuc adapter files for one crawled file and `archive_candidates` files for every
static file of the saved zip, so both routes give the same record. The MPN is UIUC's key for the propeller: the name without
the run, the kind and a 'specN' infix (a specimen is another sample of the same propeller).
"""
from __future__ import annotations

import re
import zipfile
from datetime import date
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING

from ...schema.provenance import Derivation, PublisherClass, Source
from .base import CandidateRecord, RawCapture, make_source
from .fetch import HELD_PREFIX, is_held

if TYPE_CHECKING:
    from ..access import AccessRule

INDEX_URL = "https://m-selig.ae.illinois.edu/props/propDB.html"
CITATION = ("J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig ({downloaded}), UIUC Propeller Database, Vols 1-4, "
            "University of Illinois at Urbana-Champaign, Department of Aerospace Engineering, retrieved from " + INDEX_URL)

_FILE = re.compile(r"(?:^|/)(?P<stem>(?P<family>[a-z][a-z0-9]*)_(?P<d>\d+(?:\.\d+)?)x(?P<p>\d+(?:\.\d+)?))_(?P<rest>[A-Za-z0-9_]+)\.txt$", re.I)
_SWEEP_REST = re.compile(r"^(?P<run>[A-Za-z0-9]+)_(?P<rpm>\d+)$")
_VOLUME = re.compile(r"/volume-(\d+)/")
_H3 = re.compile(r"<h3>\s*<span>([^<]*)</span>", re.I)
_SERIES = re.compile(r"<font color=['\"]#047['\"]>\s*<b>([^<]*)</b>\s*</font>", re.I)
_SIZE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[xX]\s*(\d+(?:\.\d+)?)\s*$")
_REF = re.compile(r"<b>\[(\d+)\]</b>")
_DATA = re.compile(r"<b>\s*Data\s*:\s*</b>(.*)", re.I)
_LINK = re.compile(r"""<a\s+href=["']([^"'#]+\.txt)["']\s*>([^<]*)</a>""", re.I)
_LAYOUTS = (("static", {"RPM", "CT", "CP"}), ("sweep", {"J", "CT", "CP"}))  # the header columns that name each layout


def citation(downloaded: date) -> str:
    """The citation the index page asks for, with the capture date in the slot it leaves ('insert date downloaded')."""
    return CITATION.format(downloaded=downloaded.isoformat())


def volume_of(url: str) -> str | None:
    """'.../props/volume-1/data/x.txt' -> '1'; None when the URL is not under a volume."""
    m = _VOLUME.search(url)
    return m.group(1) if m else None


def prop_from_filename(name: str) -> dict | None:
    """'apcsf_8x3.8_static_2777rd.txt' -> stem apcsf_8x3.8, family apcsf, diameter 8.0 in, pitch 3.8 in, kind static, run 2777rd;
    'apcsf_8x3.8_2778rd_4007.txt' -> kind sweep, run 2778rd, rpm 4007; 'ma_9x4_geom.txt' -> kind geometry. A URL or a path works
    (the last segment is read, a query string ignored); any other name -> None. Diameter and pitch are the name's numbers read
    as inches, which twelve names misstate (millimetres, a dropped decimal point): no record takes its size from here, only
    from the volume page (`page_size`, CAT-039). A suffix this layout does not name reads as kind unknown with the suffix kept
    as the run."""
    m = _FILE.search(name.split("?")[0].split("#")[0])
    if not m:
        return None
    rest = m.group("rest")
    out: dict = {"stem": m.group("stem").lower(), "family": m.group("family").lower(), "diameter_in": float(m.group("d")), "pitch_in": float(m.group("p")),
                 "kind": "unknown", "run": None, "rpm": None}
    if rest.lower() == "geom":
        out["kind"] = "geometry"
    elif rest.lower().startswith("static_") and len(rest) > 7:
        out["kind"], out["run"] = "static", rest[7:]
    else:
        s = _SWEEP_REST.match(rest)
        if s:
            out["kind"], out["run"], out["rpm"] = "sweep", s.group("run"), int(s.group("rpm"))
        else:
            out["run"] = rest
    return out


def propeller_name(brand: str, series: str | None, stem: str) -> str:
    """'APC', 'Slow Flyer', 'apcsf_8x3.8' -> 'APC Slow Flyer 8x3.8': the page's own way of naming a propeller (brand, series, D x P
    in inches); a blank series is left out ('Zingali 9x6')."""
    size = stem.split("_", 1)[1] if "_" in stem else stem
    return " ".join(p for p in (brand, series, size) if p)


def _num(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


def parse_uiuc(text: str) -> dict:
    """A UIUC data file -> {"kind", "columns", "rows"}. The first non-blank line is the header and names the columns; kind is
    static (RPM, CT and CP among them) or sweep (J, CT and CP), and a later line is a row when it holds exactly as many numbers
    as there are columns (a short or broken line is skipped, not padded). Anything else is kind unknown with no rows: a numeric
    first line or an empty file (no columns), or a header naming neither layout (its columns). A geometry file is unknown here
    whatever its body holds. Nothing is guessed."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    columns = re.split(r"\s+", lines[0]) if lines else []
    if not columns or any(_num(c) is not None for c in columns):
        return {"kind": "unknown", "columns": [], "rows": []}
    upper = {c.upper() for c in columns}
    kind = next((k for k, need in _LAYOUTS if need <= upper), "unknown")
    if kind == "unknown":
        return {"kind": "unknown", "columns": columns, "rows": []}
    rows: list[list[float]] = []
    for ln in lines[1:]:
        vals = [_num(v) for v in re.split(r"\s+", ln)]
        nums = [v for v in vals if v is not None]
        if len(nums) == len(columns) == len(vals):
            rows.append(nums)
    return {"kind": kind, "columns": columns, "rows": rows}


def _spread(vals: list[float], mid: float) -> float | None:
    return (max(vals) - min(vals)) / mid if mid else None


def static_coefficients(text: str) -> dict:
    """A static file -> ct0 and cp0 as the median over its RPM points (the APC parser's rule), the spread of each as (max - min) /
    median, the number of points, the RPM range and the points themselves; None and 0 when the text is not a static file."""
    d = parse_uiuc(text)
    if d["kind"] != "static" or not d["rows"]:
        return {"ct0": None, "cp0": None, "ct_spread": None, "cp_spread": None, "points": 0, "rpm_range": None, "rows": []}
    col = {c.upper(): i for i, c in enumerate(d["columns"])}
    rows = [{"rpm": r[col["RPM"]], "ct": r[col["CT"]], "cp": r[col["CP"]]} for r in d["rows"]]
    cts, cps, rpms = [r["ct"] for r in rows], [r["cp"] for r in rows], [r["rpm"] for r in rows]
    ct0, cp0 = median(cts), median(cps)
    return {"ct0": ct0, "cp0": cp0, "ct_spread": _spread(cts, ct0), "cp_spread": _spread(cps, cp0), "points": len(rows), "rpm_range": (min(rpms), max(rpms)), "rows": rows}


def sweep_curves(text: str) -> dict:
    """A sweep file -> the parallel j_curve, ct_curve and cp_curve the schema holds, every row as published (negative thrust past
    the windmill point included), the efficiency column when the file has one (eta_curve), the number of points and the J range;
    None and 0 when the text is not a sweep file."""
    d = parse_uiuc(text)
    if d["kind"] != "sweep" or not d["rows"]:
        return {"j_curve": None, "ct_curve": None, "cp_curve": None, "eta_curve": None, "points": 0, "j_range": None}
    col = {c.upper(): i for i, c in enumerate(d["columns"])}
    j = [r[col["J"]] for r in d["rows"]]
    eta = [r[col["ETA"]] for r in d["rows"]] if "ETA" in col else None
    return {"j_curve": j, "ct_curve": [r[col["CT"]] for r in d["rows"]], "cp_curve": [r[col["CP"]] for r in d["rows"]], "eta_curve": eta,
            "points": len(j), "j_range": (min(j), max(j))}


def parse_volume_index(html: str) -> list[dict]:
    """A volume page -> one dict per data-file link, in page order: brand (the <h3> heading, an underscore read as a space), series
    (the line above the sizes; None when the page leaves it blank), size (the page's 'D X P' text) with diameter_in, pitch_in and
    reference (the test-period number in brackets) read from it, href and label of the link, the file-name reading (stem, family,
    kind, run, rpm) and size_matches_name (the page's size against the file name's). A link whose name does not parse, or that
    appears before any brand heading, is left out."""
    out: list[dict] = []
    brand: str | None = None
    series: str | None = None
    size: dict | None = None
    for line in html.splitlines():
        h = _H3.search(line)
        if h:
            brand = h.group(1).replace("_", " ").strip() or None
            series, size = None, None
            continue
        s = _SERIES.search(line)
        if s:
            text = s.group(1).strip()
            m = _SIZE.match(text)
            if m:
                ref = _REF.search(line)
                size = {"size": text, "diameter_in": float(m.group(1)), "pitch_in": float(m.group(2)), "reference": int(ref.group(1)) if ref else None}
            else:
                series, size = text or None, None
            continue
        d = _DATA.search(line)
        if not d or not brand:
            continue
        for href, label in _LINK.findall(d.group(1)):
            info = prop_from_filename(href)
            if info is None:
                continue
            page = size or {"size": None, "diameter_in": None, "pitch_in": None, "reference": None}
            out.append({"brand": brand, "series": series, "href": href, "label": label.strip(), **page, "stem": info["stem"], "family": info["family"],
                        "kind": info["kind"], "run": info["run"], "rpm": info["rpm"],
                        "size_matches_name": (page["diameter_in"], page["pitch_in"]) == (info["diameter_in"], info["pitch_in"])})
    return out


# --- every static file of the archive, with the size its volume page confirms (PHY-010) ------------------------------------

ARCHIVE_URL = "https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip"  # the whole database as one zip, linked from the index page
PUBLISHER = "UIUC Applied Aerodynamics Group"
MM_PER_IN = 25.4
_STATIC_NAME = re.compile(r"(?:^|/)(?P<prop>[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9.]+)*?)_static_(?P<run>[A-Za-z0-9]+)\.txt$")
_DATA_NAME = re.compile(r"(?:^|/)(?P<stem>[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9.]+)+)\.txt$")
_SWEEP_RUN = re.compile(r"^(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]+$")
_NAME_SIZE = re.compile(r"^(?P<d>\d+(?:\.\d+)?)x(?P<p>\d+(?:\.\d+)?)$", re.I)
_NAME_BLADES = re.compile(r"^(\d+)b$", re.I)
_NAME_SPECIMEN = re.compile(r"^spec(\d+)$", re.I)
_LINE_IN = re.compile(r"^\s*(?P<d>\d+(?:\.\d+)?)\s*[xX]\s*(?P<p>\d+(?:\.\d+)?)(?P<rest>(?:\s.*)?)$")
_LINE_MM = re.compile(r"^\s*(?P<d>\d+(?:\.\d+)?)\s*mm\s*[xX]\s*(?P<p>\d+(?:\.\d+)?)\s*mm\s*$", re.I)
_LINE_DIAMETER = re.compile(r"(?:^|\()\s*(?P<d>\d+(?:\.\d+)?)\s*in\s*(?:\)|$)", re.I)
_LINE_BLADES = re.compile(r"\b(?P<n>\d+)[\s-]*blade", re.I)
_UNIT_WORD = re.compile(r"\b(?:mm|cm|m|in)\b", re.I)
_BLADED = re.compile(r"\b(\d+)-bladed\b", re.I)
_PARAGRAPH = re.compile(r"<p\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")


def static_file_name(name: str) -> dict | None:
    """'da4022_5x3.75_3b_static_0690md.txt' -> prop da4022_5x3.75_3b, family da4022, size '5x3.75', blades 3 (the '3b' infix),
    run 0690md; 'gwsdd_5x4.3_spec2_static_0420rd.txt' -> specimen 2, key gwsdd_5x4.3 (a specimen is another sample of the same
    propeller, so the key leaves it out); 'union_u80_static_0481rd.txt' -> size None, 'u80' unread. A URL or path works; any name
    that is not '<prop>_static_<run>.txt' -> None. The size is the text the name prints: whether its numbers are inches,
    millimetres or inches without the decimal point is the volume page's to say (`static_size`). A segment this reader does not
    know ('15deg', a lone '5') is kept in `unread`, never interpreted."""
    m = _STATIC_NAME.search(name.split("?")[0].split("#")[0])
    if not m:
        return None
    return {**_prop_segments(m.group("prop").split("_")), "run": m.group("run")}


def _prop_segments(segs: list[str]) -> dict:
    """The propeller part of a data-file name, split at '_' -> prop, key (without a 'specN' segment), family (the first segment),
    size (the second segment when it reads D x P, as printed), blades ('3b'), specimen ('spec2') and the segments nothing here
    reads (`unread`), in this order."""
    out: dict = {"prop": "_".join(segs).lower(), "key": None, "family": segs[0].lower(), "size": None, "blades": None, "specimen": None, "unread": []}
    for i, seg in enumerate(segs[1:]):
        if i == 0 and _NAME_SIZE.match(seg):
            out["size"] = seg.lower()
        elif (b := _NAME_BLADES.match(seg)) and out["blades"] is None:
            out["blades"] = int(b.group(1))
        elif (s := _NAME_SPECIMEN.match(seg)) and out["specimen"] is None:
            out["specimen"] = int(s.group(1))
        else:
            out["unread"].append(seg)
    out["key"] = "_".join(seg for seg in segs if not _NAME_SPECIMEN.match(seg)).lower()
    return out


def data_file_name(name: str) -> dict | None:
    """Any data-file name of a volume page -> kind, the propeller part (`_prop_segments`: prop, key, family, size as printed,
    blades, specimen, unread), run and rpm. 'apcsf_8x3.8_static_2777rd.txt' is kind static, run 2777rd; 'da4022_5x3.75_3b_0692md_4028.txt'
    kind sweep, prop da4022_5x3.75_3b, run 0692md, rpm 4028 (a sweep ends in its run, which holds a letter and a digit, and the
    RPM); 'gwsdd_5x4.3_spec2_geom.txt' kind geometry, key gwsdd_5x4.3; 'cfnq_45t1_static_1320rd.txt' prints no size. Any other
    ending is kind unknown with that last segment kept as the run ('ance_8.5x6_oddsuffix.txt': prop ance_8.5x6, run oddsuffix).
    A URL, a path or an archive member works; a name without '_' or not ending in .txt -> None. Checked on every one of the
    1,986 data links of the four volume pages of the 2026-11-07 archive: 262 static, 1,596 sweep, 128 geometry, none unknown."""
    m = _DATA_NAME.search(name.split("?")[0].split("#")[0])
    if not m:
        return None
    segs = m.group("stem").split("_")
    if len(segs) >= 3 and segs[-2].lower() == "static":
        kind, prop, run, rpm = "static", segs[:-2], segs[-1], None
    elif segs[-1].lower() == "geom":
        kind, prop, run, rpm = "geometry", segs[:-1], None, None
    elif len(segs) >= 3 and segs[-1].isdigit() and _SWEEP_RUN.match(segs[-2]):
        kind, prop, run, rpm = "sweep", segs[:-2], segs[-2], int(segs[-1])
    else:
        kind, prop, run, rpm = "unknown", segs[:-1], segs[-1], None
    return {"kind": kind, **_prop_segments(prop), "run": run, "rpm": rpm}


def size_line(text: str | None) -> dict:
    """A volume page's size or series line -> what it states: unit 'in' with diameter and pitch ('8 X 3.8', '12.5 x 6', and with a
    qualifier after them, '5 X 3.75 (3 blade)', '2.5 X 0.8 Specimen 2', '5 X 1.58 (-10 deg)'), unit 'mm' converted at 25.4 mm per
    inch ('130 mm X 70 mm', '57 mm X 20mm'), or a diameter alone ('Tri-Turbofan (2.55 in)', '5 in'); `d` and `p` keep the printed
    numbers. The blade count when the line says '(3 blade)' or '2-Blade'. A line that states none gives None throughout ('Slow
    Flyer', 'Specimen 1', '15 deg': an angle is not a pitch in inches). A unit word after an inch-style size ('9 X 6 mm') makes it
    no size: the line is then not read as inches."""
    out: dict = {"unit": None, "d": None, "p": None, "diameter_in": None, "pitch_in": None, "blades": None}
    t = (text or "").strip()
    if not t:
        return out
    if b := _LINE_BLADES.search(t):
        out["blades"] = int(b.group("n"))
    if m := _LINE_MM.match(t):
        out.update(unit="mm", d=m.group("d"), p=m.group("p"), diameter_in=float(m.group("d")) / MM_PER_IN, pitch_in=float(m.group("p")) / MM_PER_IN)
    elif (m := _LINE_IN.match(t)) and not _UNIT_WORD.search(m.group("rest")):
        out.update(unit="in", d=m.group("d"), p=m.group("p"), diameter_in=float(m.group("d")), pitch_in=float(m.group("p")))
    elif not _LINE_IN.match(t) and (m := _LINE_DIAMETER.search(t)):
        out.update(unit="in", d=m.group("d"), diameter_in=float(m.group("d")))
    return out


def page_files(html: str) -> dict[str, dict]:
    """A volume page -> {href: {"brand", "series", "size", "label"}} for every data-file link of a "Data" line: the brand heading
    above it ('_' read as a space), the last line under that heading that states no size (series) and the last that states one
    (size, `size_line`). A brand heading clears both; a series line does not clear the size above it, because the pages nest a
    qualifier under a size ('Tractor (1.85 in)' over 'Specimen 1', '5 in' over '15 deg'; checked on all four volumes of the
    2026-11-07 archive: the only twelve links whose last line states no size are these, and the size above them is theirs).
    A 'Static' printed without a link links nothing, so that file is absent."""
    return {href: {k: v for k, v in e.items() if k != "reference"} for href, e in page_links(html).items()}


def page_links(html: str) -> dict[str, dict]:
    """`page_files` with the reference the size line names ('8 X 3.8 [4]': 4, the page's list of publications; None when the
    line names none), in page order: {href: {"brand", "series", "size", "label", "reference"}}. The first link to a file wins."""
    out: dict[str, dict] = {}
    brand: str | None = None
    series: str | None = None
    size: str | None = None
    reference: int | None = None
    for line in html.splitlines():
        if h := _H3.search(line):
            brand, series, size, reference = h.group(1).replace("_", " ").strip() or None, None, None, None
            continue
        if s := _SERIES.search(line):
            text = s.group(1).strip()
            if size_line(text)["diameter_in"] is not None:
                ref = _REF.search(line)
                size, reference = text, int(ref.group(1)) if ref else None
            else:
                series = text or None
            continue
        d = _DATA.search(line)
        if not d or not brand:
            continue
        for href, label in _LINK.findall(d.group(1)):
            out.setdefault(href, {"brand": brand, "series": series, "size": size, "label": label.strip(), "reference": reference})
    return out


def page_blades(html: str) -> tuple[int, str] | None:
    """The blade count a volume page states for all of its propellers in a paragraph above its first brand heading, with the
    sentence that states it: volume 4, (2, 'This webpage includes wind tunnel measurements for 17 APC Thin Electric 2-bladed, fixed
    propellers with diameters of 12 to 21 in with various pitch values.'). None when the introduction states no count."""
    h = _H3.search(html)
    for para in _PARAGRAPH.split(html[: h.start()] if h else html):
        text = " ".join(_TAG.sub(" ", para).split())
        if m := _BLADED.search(text):
            for sentence in re.split(r"(?<=\.)\s+", text):
                if _BLADED.search(sentence):
                    return int(m.group(1)), sentence
    return None


def static_size(name: dict, page: dict | None) -> dict:
    """The size of a static file from its name (`static_file_name`) and the page's lines above its link (`page_files`) ->
    {"diameter_in", "pitch_in", "size_from"} or {"excluded": reason}. Taken when: the page's inches equal the name's numbers
    (both agree); the page states millimetres equal to the name's numbers (the page's, converted); the page's inches are the
    name's digits with the decimal point the name leaves out ('12.5 x 6' over 125x6: the page's); the name prints no size and
    the page states a diameter (the page's; its pitch only when it states one in inches or millimetres). Otherwise the file is
    left out with the reason, and a file the page does not link is left out: nothing is guessed."""
    if page is None:
        return {"excluded": "not linked from its volume page"}
    line = page.get("size")
    s = size_line(line)
    size = name.get("size")
    if size:
        m = _NAME_SIZE.match(size)
        assert m is not None  # static_file_name only keeps a size this pattern reads
        nd, np_ = m.group("d"), m.group("p")
        same = s["d"] is not None and s["p"] is not None and float(nd) == float(s["d"]) and float(np_) == float(s["p"])
        if s["unit"] == "in" and s["p"] is not None:
            if same:
                return {"diameter_in": float(nd), "pitch_in": float(np_), "size_from": f"file name {size} and volume page '{line}' agree (inches)"}
            if nd == s["d"].replace(".", "") and np_ == s["p"].replace(".", ""):
                return {"diameter_in": s["diameter_in"], "pitch_in": s["pitch_in"], "size_from": f"volume page '{line}' (inches); the file name prints {size} without the decimal point"}
            return {"excluded": f"the file name's {size} and the volume page's '{line}' disagree"}
        if s["unit"] == "mm":
            if same:
                return {"diameter_in": s["diameter_in"], "pitch_in": s["pitch_in"],
                        "size_from": f"volume page '{line}' in millimetres, converted at 25.4 mm per inch; the file name prints the millimetres ({size})"}
            return {"excluded": f"the file name's {size} and the volume page's '{line}' disagree"}
        return {"excluded": f"the volume page states no D x P above the link to confirm the file name's {size}" + (f" (size line '{line}')" if line else "")}
    if s["diameter_in"] is not None:
        unit = "millimetres, converted at 25.4 mm per inch" if s["unit"] == "mm" else "inches"
        return {"diameter_in": s["diameter_in"], "pitch_in": s["pitch_in"], "size_from": f"volume page '{line}' ({unit}); the file name prints no size"}
    return {"excluded": "neither the file name nor the volume page above the link states a diameter"}


def static_blades(name: dict, page: dict | None, volume: tuple[int, str] | None) -> dict:
    """The blade count of a static file from every statement there is: the name's infix ('3b'), the page's size and series lines
    above the link ('(3 blade)', '2-Blade'), the volume introduction (`page_blades`). -> {"blades", "blades_from"}: the count
    and the statements when they agree, None and the conflict when they do not, None and None when nothing states one (most
    propellers: a two-bladed propeller is not called so, and an unstated count is not assumed)."""
    said: list[tuple[int, str]] = []
    if name.get("blades"):
        said.append((name["blades"], f"file name infix '{name['blades']}b'"))
    for key in ("size", "series"):
        text = page.get(key) if page else None
        if text and (n := size_line(text)["blades"]):
            said.append((n, f"volume page line '{text}'"))
    if volume:
        said.append((volume[0], f"volume introduction: '{volume[1]}'"))
    if not said:
        return {"blades": None, "blades_from": None}
    if len({n for n, _ in said}) > 1:
        return {"blades": None, "blades_from": "conflict: " + "; ".join(f"{n} ({w})" for n, w in said)}
    return {"blades": said[0][0], "blades_from": "; ".join(w for _, w in said)}


def static_records(root: str | Path) -> tuple[list[dict], list[dict]]:
    """The extracted archive's UIUC-propDB folder (volume-N/propDB-volume-N.html and volume-N/data/) -> (records, excluded). Every
    '*_static_*.txt' file of every volume: its size (`static_size`), blade count (`static_blades`) and ct0 / cp0 as the median
    over its points (`static_coefficients`). A record keeps the paths of its data file and volume page relative to the root, the
    page's brand, series and size lines, where its size and blade count came from, the points as published (rows: RPM, CT, CP)
    and the spread. A file whose size the page does not confirm, that the page does not link, or that holds no RPM / CT / CP
    rows is excluded with the reason. Assumes the archive's layout; reads files only."""
    base = Path(root)
    records: list[dict] = []
    excluded: list[dict] = []
    for vol in sorted(p for p in base.glob("volume-*") if p.is_dir()):
        page_path = vol / f"propDB-{vol.name}.html"
        html = page_path.read_text(encoding="utf-8", errors="replace") if page_path.is_file() else ""
        links, said = page_files(html), page_blades(html)
        for f in sorted((vol / "data").glob("*_static_*.txt")):
            rel = f.relative_to(base).as_posix()
            name = static_file_name(f.name)
            if name is None:
                excluded.append({"file": rel, "reason": "the name is not <prop>_static_<run>.txt"})
                continue
            page = links.get(f"data/{f.name}")
            size = static_size(name, page)
            if "excluded" in size or page is None:
                excluded.append({"file": rel, "reason": size.get("excluded", "not linked from its volume page")})
                continue
            c = static_coefficients(f.read_text(encoding="utf-8", errors="replace"))
            if c["ct0"] is None or c["cp0"] is None:
                excluded.append({"file": rel, "reason": "no RPM / CT / CP rows"})
                continue
            records.append({"file": rel, "page": page_path.relative_to(base).as_posix(), "volume": vol.name.split("-", 1)[1], "brand": page["brand"],
                            "series": page["series"], "size_line": page["size"], "prop": name["prop"], "key": name["key"], "run": name["run"],
                            "diameter_in": size["diameter_in"], "pitch_in": size["pitch_in"], "size_from": size["size_from"], **static_blades(name, page, said),
                            "ct0": c["ct0"], "cp0": c["cp0"], "ct_spread": c["ct_spread"], "cp_spread": c["cp_spread"], "points": c["points"],
                            "rpm_range": list(c["rpm_range"]), "rows": [[r["rpm"], r["ct"], r["cp"]] for r in c["rows"]]})
    return records, excluded


def catalogue_readiness(records: list[dict], retrieved: date) -> dict:
    """Which static records could enter the catalogue as propellers: how many state each of the propeller's required fields
    (`REQUIRED_FIELDS`), one of each required group (its mass, `REQUIRED_ANY_FIELDS`) and all of them, and what the schema says when each is filed as the adapter would file it (a candidate
    citing the archive member, publisher class professional_database, derivation parsed_dat, with its stated size, blade count,
    ct0 and cp0 and nothing else): refused by the schema (a required field it cannot default, keyed by field), or parsed and then
    sourced or not (`is_sourced`) with the fields the gate finds without provenance."""
    from pydantic import ValidationError

    from ...schema.components import REQUIRED_FIELDS, Category, parse_component, required_any_for

    required = list(REQUIRED_FIELDS[Category.PROPELLER])
    groups = required_any_for(Category.PROPELLER)
    stating = {k: sum(r.get(k) is not None for r in records) for k in required}
    stating_one_of = {" or ".join(g): sum(any(r.get(k) is not None for k in g) for r in records) for g in groups}
    refuses: dict[str, int] = {}
    unsourced: dict[str, int] = {}
    parsed = sourced = 0
    for r in records:
        fields = {k: r[k] for k in ("diameter_in", "pitch_in", "blades", "ct0", "cp0") if r.get(k) is not None}
        src = make_source(f"{ARCHIVE_URL}#UIUC-propDB/{r['file']}", PUBLISHER, PublisherClass.PRO_DATABASE, retrieved_at=retrieved)
        cand = CandidateRecord(category="propeller", brand=r["brand"], mpn=r["key"].upper(), name=f"{r['brand']} {r['key']}", fields=fields, derivation=Derivation.PARSED_DAT,
                               source=src)
        try:
            comp = parse_component(cand.to_component_dict())
        except ValidationError as e:
            for err in e.errors():
                if err.get("type") == "missing":
                    key = str(err["loc"][-1])
                    refuses[key] = refuses.get(key, 0) + 1
            continue
        parsed += 1
        pub = {src.id: src.publisher_class}
        sourced += comp.is_sourced(pub)
        for k in comp.unsourced_fields(pub):
            unsourced[k] = unsourced.get(k, 0) + 1
    states_all = sum(all(r.get(k) is not None for k in required) and all(any(r.get(k) is not None for k in g) for g in groups) for r in records)
    return {"required": required, "required_one_of": [list(g) for g in groups], "records": len(records), "stating": stating, "stating_one_of": stating_one_of,
            "stating_all_required": states_all, "schema_refuses": refuses, "parsed": parsed, "sourced": sourced, "unsourced_fields": unsourced}


# --- propeller candidates sized by the volume page: one crawled file, or every static file of the saved zip (CAT-039) ---------

MEMBER_ROOT = "UIUC-propDB"  # the archive's top folder: UIUC-propDB/volume-N/propDB-volume-N.html and UIUC-propDB/volume-N/data/<file>
SIZE_UNSETTLED = "size unsettled: "
NOT_DISCOVERED = ("the volume page's line for this file is not known (the record was not discovered from its volume page); "
                  "the file name alone never gives the size")
_PAGE_MEMBER = re.compile(MEMBER_ROOT + r"/volume-(\d+)/propDB-volume-\1\.html")
_SPECIMEN_TEXT = re.compile(r"\s*\bSpecimen\s+\d+\b\s*", re.I)


def page_size(name: dict, page: dict) -> dict:
    """The size a propeller record files for a data file (`data_file_name`) from the volume page's lines above its link (`page_files`)
    -> {"diameter_in", "pitch_in", "size_from"} or {"held": reason}. The page decides as in `static_size`: a name it agrees with, its
    millimetres, its inches where the name drops the decimal point, its size where the name prints none. Held, never guessed: no
    size line above the link, whatever the name prints (read as inches, kpf_96x70 would be a 96 x 70 in propeller and ancf_125x6
    a 125 x 6 in one), a line that disagrees with the name, a diameter without a pitch (a propeller record needs both), a
    diameter alone over a name's D x P, or nothing stated at all."""
    s = static_size(name, page)
    if "excluded" in s:
        return {"held": SIZE_UNSETTLED + s["excluded"]}
    if s["pitch_in"] is None:
        return {"held": SIZE_UNSETTLED + f"the volume page's '{page['size']}' states the diameter ({s['diameter_in']:g} in) and no pitch; a propeller record needs both"}
    return s


def page_title(brand: str, series: str | None, line: str | None, name: dict) -> str:
    """The propeller as its volume page names it: brand heading, series line and size line, with D x P in the page's own numbers
    ('APC Slow Flyer 8x3.8', 'Aeronaut Carbon Electric 12.5x6', 'KP Folding 96x70 mm', 'DA4022 5x3.75 (3 blade)'). A 'Specimen N'
    line or qualifier is left out, because a specimen is another sample of the same propeller ('GWS Direct Drive 5x4.3'); a size
    line without D x P is kept as printed ('Crazyflie Nano Quadcopter Tractor (1.85 in)'); without a size line, the size the file
    name prints, as a name only (`page_size` holds such a record, so no size is filed from it)."""
    words = [brand]
    if series and not _SPECIMEN_TEXT.fullmatch(series):
        words.append(series)
    s = size_line(line)
    if s["unit"] == "mm":
        words.append(f"{s['d']}x{s['p']} mm")
    elif s["unit"] == "in" and s["p"] is not None and (m := _LINE_IN.match(line or "")):
        words += [f"{s['d']}x{s['p']}", _SPECIMEN_TEXT.sub(" ", m.group("rest")).strip()]
    else:
        words.append(line or name.get("size") or "")
    return " ".join(w for w in words if w)


def _two(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def propeller_candidate(file_name: str, text: str, entry: dict | None, source: Source, capture: RawCapture | None = None, name: str | None = None,
                        brand: str | None = None, series: str | None = None) -> CandidateRecord:
    """One UIUC data file -> one propeller candidate: the record the uiuc adapter files for a crawled file and `archive_candidates`
    for a static file of the saved zip. `entry` is what the volume page says above the file's link: {"page": the page's URL or
    archive member, "brand", "series", "size" (its size line), "intro" ([count, sentence] from `page_blades`, or None)}; None
    when the page's line is not known, and the record is then held. Size and pitch come from `page_size`, the blade count from
    `static_blades` (the name's infix, the page's lines, the volume introduction), ct0 and cp0 from a static file (the median
    over its points), the J curves from a sweep; a geometry file or an unknown layout gives the size only. Every field cites
    `source`, derivation parsed_dat; the notes start with the citation UIUC asks for (dated the day the source was retrieved, also
    the source's note), then size_from and blades_from naming the page, then what was read, then the volume, kind and run. A held
    record carries a 'held: ' note and no field and is never written. The MPN is UIUC's key (`data_file_name`); `name` replaces
    the page's title (`page_title`); `brand` and `series` stand in for the page's when it is not known. Raises ValueError for a
    name that is not a UIUC data file."""
    fn = data_file_name(file_name)
    if fn is None:
        raise ValueError(f"{file_name}: not a UIUC data file name (<prop>_static_<run>.txt, <prop>_<run>_<rpm>.txt or <prop>_geom.txt)")
    unmapped = {"volume": volume_of(file_name) or "", "file": fn["kind"], "run": fn["run"] or ""}
    if fn["kind"] == "sweep":
        unmapped["rpm"] = str(fn["rpm"])
    page = {"brand": entry["brand"], "series": entry.get("series"), "size": entry.get("size")} if entry else None
    who = entry["brand"] if entry else (brand or fn["family"].upper())
    line = entry.get("series") if entry else series
    title = name or (page_title(who, line, page["size"], fn) if page else " ".join(w for w in (who, line, fn["key"].upper()) if w))
    source.note = "cite as: " + citation(source.retrieved_at)
    rec = CandidateRecord(category="propeller", brand=who, mpn=fn["key"].upper(), name=title, derivation=Derivation.PARSED_DAT, unmapped=unmapped, source=source,
                          capture=capture, notes=[source.note])
    if page is None or entry is None:
        rec.notes.append(HELD_PREFIX + SIZE_UNSETTLED + NOT_DISCOVERED)
        return rec
    size = page_size(fn, page)
    if "held" in size:
        rec.notes.append(HELD_PREFIX + size["held"])
        return rec
    rec.fields = {"diameter_in": size["diameter_in"], "pitch_in": size["pitch_in"]}
    rec.notes.append(f"size_from {entry['page']}: {size['size_from']}")
    intro = entry.get("intro")
    b = static_blades(fn, page, (int(intro[0]), str(intro[1])) if intro else None)
    if b["blades"] is not None:
        rec.fields["blades"] = b["blades"]
        rec.notes.append(f"blades_from: {b['blades_from']}")
    elif b["blades_from"]:
        rec.notes.append(f"blades_from: {b['blades_from']}; no count filed")
    if fn["kind"] == "static":
        s = static_coefficients(text)
        if s["ct0"] is not None and s["cp0"] is not None:
            rec.fields["ct0"], rec.fields["cp0"] = s["ct0"], s["cp0"]
            lo, hi = s["rpm_range"]
            rec.notes.append(f"static CT0 and CP0: median of {s['points']} wind-tunnel points from {lo:.0f} to {hi:.0f} RPM (run {fn['run']}), spread ct {_two(s['ct_spread'])} "
                             f"cp {_two(s['cp_spread'])}, coefficients with n in rev/s (T = CT rho n^2 D^4, P = CP rho n^3 D^5)")
        else:
            rec.notes.append("static file without readable RPM / CT / CP rows: no coefficients filed")
    elif fn["kind"] == "sweep":
        c = sweep_curves(text)
        if c["j_curve"]:
            rec.fields["j_curve"], rec.fields["ct_curve"], rec.fields["cp_curve"] = c["j_curve"], c["ct_curve"], c["cp_curve"]
            lo, hi = c["j_range"]
            rec.notes.append(f"advance-ratio sweep at {fn['rpm']} RPM (run {fn['run']}): {c['points']} points, J {lo:.3f} to {hi:.3f}, every row as published, "
                             "the efficiency column stays in the capture")
        else:
            rec.notes.append("sweep file without readable J / CT / CP rows: no curves filed")
    elif fn["kind"] == "geometry":
        rec.notes.append("digitised blade geometry (the volume page's Geometry link): the schema has no field for it, only the size from the volume page is filed")
    else:
        rec.notes.append("file layout not recognised: only the size from the volume page is filed")
    return rec


def archive_source(member: str, rule: AccessRule, retrieved: date) -> Source:
    """The source of a value read from an archive member: ARCHIVE_URL#<member>, retrieved the day the zip was captured, with the
    publisher, publisher class and licence of the register row and its terms, cost, robots and route."""
    src = make_source(f"{ARCHIVE_URL}#{member}", rule.publisher, PublisherClass(rule.publisher_class), rule.licence, title=member, retrieved_at=retrieved)
    src.terms, src.cost, src.cost_note, src.robots, src.access = rule.terms, rule.cost, rule.cost_note, rule.robots, rule.access
    return src


def archive_candidates(zip_path: str | Path, rule: AccessRule, retrieved: date, sha256: str = "") -> tuple[list[CandidateRecord], list[dict]]:
    """The saved UIUC-propDB.zip (the capture of ARCHIVE_URL) -> (candidates, held), without a request: one propeller candidate
    (`propeller_candidate`) for every static file of every volume, in its volume page's order, sized through that page inside the
    zip. Each record's source is its archive member (`archive_source`, the register row `rule` of the archive's host) and its
    capture is the zip (`sha256` as the capture index names it). A static file its page does not link, or whose size the page
    cannot settle, is held: {"member", "why"}, never returned as a candidate. Reads the zip only; assumes the archive's layout."""
    records: list[CandidateRecord] = []
    held: list[dict] = []
    cap = RawCapture(url=ARCHIVE_URL, fetched_at=retrieved, content_type="application/zip", sha256=sha256, path=str(zip_path))
    with zipfile.ZipFile(zip_path) as z:
        members = z.namelist()
        pages = sorted((int(m.group(1)), m.group(0)) for m in map(_PAGE_MEMBER.fullmatch, members) if m)
        for _, page_member in pages:
            folder = page_member.rsplit("/", 1)[0]
            html = z.read(page_member).decode("utf-8", "replace")
            links, intro = page_files(html), page_blades(html)
            statics = {"data/" + m.rsplit("/", 1)[1]: m for m in members
                       if m.startswith(folder + "/data/") and (fn := data_file_name(m)) is not None and fn["kind"] == "static"}
            for href in [h for h in links if h in statics] + sorted(h for h in statics if h not in links):
                member = statics[href]
                if href not in links:
                    held.append({"member": member, "why": "not linked from its volume page"})
                    continue
                entry = {**links[href], "page": page_member, "intro": list(intro) if intro else None}
                rec = propeller_candidate(member, z.read(member).decode("utf-8", "replace"), entry, archive_source(member, rule, retrieved), cap)
                why = is_held(rec)
                if why:
                    held.append({"member": member, "why": why})
                    continue
                records.append(rec)
    return records, held


def promotion_readiness(records: list[CandidateRecord]) -> dict:
    """What `promote` would do with these propeller candidates alone: how many records state each of the propeller's required
    fields (`REQUIRED_FIELDS`), one of each required group (its mass, `REQUIRED_ANY_FIELDS`) and all of them; then the records merged by brand and MPN as promote merges them, each checked as
    promote checks it (sourced against the records' own sources, no validation error): how many components, how many flagged as a
    source conflict, how many would promote, and per field and per validation check how many components fail it."""
    from ...schema.components import REQUIRED_FIELDS, Category, parse_component, required_any_for
    from ..validate import validate_all
    from .merge import merge_candidates

    required = list(REQUIRED_FIELDS[Category.PROPELLER])
    groups = required_any_for(Category.PROPELLER)
    pub = {r.source.id: r.source.publisher_class for r in records if r.source is not None}
    merged, conflicts = merge_candidates([r.to_component_dict() for r in records], pub)
    promote = 0
    unsourced: dict[str, int] = {}
    errors: dict[str, int] = {}
    for d in merged:
        comp = parse_component({k: v for k, v in d.items() if k not in ("capture", "sources", "source")})
        errs = validate_all([comp]).errors(comp.id)
        promote += bool(comp.is_sourced(pub) and not errs)
        for k in comp.unsourced_fields(pub):
            unsourced[k] = unsourced.get(k, 0) + 1
        for f in errs:
            errors[f.check] = errors.get(f.check, 0) + 1
    def states(r: CandidateRecord, k: str) -> bool:
        return r.fields.get(k) is not None

    return {"required": required, "required_one_of": [list(g) for g in groups], "records": len(records),
            "stating": {k: sum(states(r, k) for r in records) for k in required},
            "stating_one_of": {" or ".join(g): sum(any(states(r, k) for k in g) for r in records) for g in groups},
            "stating_all_required": sum(all(states(r, k) for k in required) and all(any(states(r, k) for k in g) for g in groups) for r in records),
            "components": len(merged),
            "source_conflicts": len({c.component_id for c in conflicts}), "promote": promote, "unsourced_fields": unsourced, "validation_errors": errors}
