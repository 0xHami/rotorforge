"""UIUC Propeller Database text files -> propeller coefficients (CAT-030).

The UIUC Propeller Data Site (m-selig.ae.illinois.edu/props) publishes wind-tunnel measurements of small propellers as
plain-text files, one per propeller and run, linked from four volume pages. A data file is one header line of column names
over whitespace-separated numbers (APC PER3 files hold one block per RPM with a dozen columns; this parser reads the header
and the columns it names, nothing else). Two layouts are read, both checked on saved files:

    <prop>_static_<run>.txt   RPM  CT  CP          static thrust and power coefficients against RPM
    <prop>_<run>_<rpm>.txt    J  CT  CP  eta       an advance-ratio sweep at the RPM the file name ends in

A third name, <prop>_geom.txt, is the digitised blade geometry the volume page links as "Geometry"; it is recognised by its
name only, its body is not read (the schema has no field for it).

<prop> is <family>_<D>x<P> with D and P in inches as the volume pages state ("the propeller size is given in inches, e.g.
APC 10x4.7 is a 10-inch diameter propeller with a pitch of 4.7 inch/revolution"): apcsf_8x3.8 is the APC Slow Flyer 8 x 3.8.
<run> is a run number with the operator's initials (2777rd, kt1032); the volume page says the four-digit numbers are the RPM
of each run. Assumed: CT and CP are the standard coefficients with n in rev/s, the schema's convention for ct0 and cp0
(T = CT rho n^2 D^4, P = CP rho n^3 D^5). The saved files fit it: the static CT is about 0.1 (with n in rad/s it would be
about forty times smaller) and a sweep's eta column equals J CT / CP within the rounding of the published figures. The
volume 1 notes say the power coefficient was obtained from the measured torque coefficient and advance ratio. A static
file's ct0 and cp0 are the median over its RPM points, the APC parser's rule, with the spread and the RPM range reported
next to them. The volume page parser reads the brand heading, the series line and the size line above each "Data" line, so
every file is filed under the propeller UIUC lists it for. Every record cites UIUC the way the index page asks (`citation`).
"""
from __future__ import annotations

import re
from datetime import date
from statistics import median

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
    (the last segment is read, a query string ignored); any other name -> None. Diameter and pitch are inches, as the volume
    pages state; a suffix this layout does not name reads as kind unknown with the suffix kept as the run."""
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
