"""miniquadtestbench full-results pages (SCR-038): one motor's bench test, read into one thrust table per propeller.

A motor test page of miniquadtestbench.com (`/<slug>.html`, listed on the motors index) links its "Full Results" page,
`/assets/components/motordata/motorinfo.php?uid=<n>`, which this module reads. That page prints:

- the motor's name once, as the `<h1>` (and in the `<title>` after "MQTB - Motor Data: "): brand, model, stator size, KV and
  sometimes the cell count of the test ("T-Motor F80 2408 2200kv 4S"). No field of the page sets the brand apart from the model;
- "Tested KV", "Weight" and "Stator: <w>mm x <h>mm" in its motorInfo block, then the test environment: the ESC and its
  settings, the bench supply, the datalogger and the typical atmosphere ("Barometric pressure: 29-30 in", "Ambient Temperature:
  70-74 deg F", "Humidity: 50-60%");
- one table per throttle step, a row per propeller tested, each table drawn under a chart named for the throttle signal in
  microseconds (`summaryChart2000` above the 100 % table, 1750, 1500 and 1250 above the 75, 50 and 25 % tables, 1100 above the
  IDLE table). The 75, 50, 25 % and IDLE tables print thrust (g), amps, volts, RPM, watts and g/W; the 100 % table prints a peak
  and an average of each (Max(g) and Avg Max(g)*, Max (A) and Avg Max(A)*, Avg Min(V)* and Max(V), RPM Max, Min and Avg Max*)
  with watts and g/W. Its watts are the product of the averaged current and volts (49.47 A x 23.43 V = 1,159 W on the Five33
  page), so the averaged columns are the point; Max(V), the highest voltage of the run, is the bench supply at the lightest load.

`results_page` pivots the throttle tables into one `ThrustTable`-shaped dict per propeller: every row is a point with the
throttle its table states (the title's percentage; IDLE takes the throttle the page's own chart names imply: the titled tables
pair 2000, 1750, 1500 and 1250 microseconds with 100, 75, 50 and 25 %, a straight line that puts IDLE's 1100 at 10 %), and the
thrust, current, volts, RPM, watts and g/W the row prints. A table's chart is the one drawn directly above it, between the table
before it and itself; a chart above an earlier table is that table's, never this one's. A table's voltage is the highest the
page prints for that propeller (its 100 % row's Max(V), the supply at the lightest load); each point keeps the loaded volts its
row prints. Diameter, pitch and blade count come from the propeller's name as printed ("HQ v1s 5x4.3x3PC" is 5 x 4.3 with three
blades): a third factor is the blade count, and a name that prints diameter x pitch only is a two-blade propeller, the form these
pages give every two-blade propeller while every three-, four- and six-blade one prints its third factor (5x4x3, 5x4x4, 5x4x6).
What the page does not state is held with the reason, never filed with a guess: the rows of a table whose throttle it does not
state (a title that is no percentage, with no chart of its own or a chart on no line the titled tables' charts draw); a row that
names no propeller; and a propeller's table when its name states no diameter x pitch, when it is printed twice in one throttle
table, when two of its rows fall at one throttle (two tables stating the same throttle), when no row prints its thrust, or when
no voltage is printed for any of its runs. A page that prints no throttle table with a thrust column gives no table.

`motor_candidate` files one motor record per page: the brand only when the name's leading words are the name of a brand a
registered manufacturer adapter reads (compared as `calc_match.brand_key` compares brands, so 'Emax' is EMAX and 'TMotor' is
T-Motor), the MPN the rest of the name without a trailing cell count, kv the one KV the name states; the tested KV, the test
cells and the environment stay as unmapped fields. Weight and stator come from the motorInfo block. Every field and table cites
the page, derivation parsed_html. A name whose brand is not settled that way, a name stating no KV or more than one, and a page
whose every table is held give a held record. `validation_cases` hands the tables to `physics.validation.residual_report` with
the air density the page's typical atmosphere gives (`page_air_density`).
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from ...physics.atmosphere import density_at
from ...schema.provenance import Derivation, Source
from .base import CandidateRecord, RawCapture
from .calc_match import brand_key
from .fetch import HELD_PREFIX

PUBLISHER = "miniquadtestbench"
TITLE_PREFIX = "MQTB - Motor Data:"
RESULTS_URL = re.compile(r"^https?://(?:www\.)?miniquadtestbench\.com/assets/components/motordata/motorinfo\.php\?uid=(\d+)$", re.I)
INHG_PA = 3386.389  # pascals in one conventional inch of mercury: the page prints the barometric pressure in inches
TABLE_HELD = "table held: "  # a note on a filed record for one table the page does not state in full (not the record's `held: `)

# A table's header labels as the page prints them (lower case, spaces collapsed) -> the point field. The 100 % table's averaged
# columns are the point (its watts are their product); its peaks (Max(g), Max (A), RPM Max and Min) are not filed.
POINT_COLUMNS: dict[str, str] = {
    "thrust (g)": "thrust_g", "amps": "current_a", "volts": "voltage_v", "rpms": "rpm", "watts": "power_w", "g/w": "efficiency_g_w",
    "avg max(g)*": "thrust_g", "avg max(a)*": "current_a", "avg min(v)*": "voltage_v", "avg max*": "rpm",
}
SUPPLY_COLUMN = "max(v)"  # the 100 % table's highest voltage of the run: the bench supply at the lightest load
_SIZE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)(?:\s*x\s*(\d+))?[A-Za-z]*\s*$", re.I)
_PCT = re.compile(r"^(\d+(?:\.\d+)?)\s*%$")
_CHART = re.compile(r"^summaryChart(\d+)$")
_KV = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*kv\b|\bkv\s*(\d+(?:\.\d+)?)\b", re.I)
_CELLS = re.compile(r"^(\d+)s$", re.I)  # each figure whole: no digit caps
_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


def _soup(html: str) -> Any:
    try:
        from bs4 import BeautifulSoup
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install beautifulsoup4 lxml") from e
    return BeautifulSoup(html, "lxml")


def _text(el: Any) -> str:
    """An element's visible text with whitespace collapsed (the page pads names with double spaces: 'HQ  5x4x3GF')."""
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el is not None else ""


def _number(cell: str) -> float | None:
    return float(cell) if _NUMBER.match(cell) else None


def _range(text: str, label: str, unit: str) -> tuple[float, float] | None:
    """'<label>: <a>-<b> <unit>' (or one value) from the environment block, as printed."""
    m = re.search(rf"{label}:\s*(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?))?\s*{unit}", text, re.I)
    if not m:
        return None
    lo = float(m.group(1))
    return lo, float(m.group(2)) if m.group(2) else lo


def prop_size(name: str) -> tuple[float, float, int] | None:
    """(diameter in, pitch in, blades) from a propeller name as printed: the trailing 'D x P' or 'D x P x B' with an optional maker
    suffix ('5x4.3x3PC', '5x4.6BN', '6x5.5E'). Two blades when the name prints diameter x pitch only (see the module note); None
    when the name states no diameter x pitch."""
    m = _SIZE.search(name)
    if not m:
        return None
    return float(m.group(1)), float(m.group(2)), int(m.group(3)) if m.group(3) else 2


def _and(words: list[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _throttles(found: list[tuple[str, int | None]]) -> tuple[list[float | None], list[str]]:
    """The throttle of each table from its title and its own chart: a title 'n%' gives n; a table titled otherwise (IDLE) takes its
    chart's microseconds on the line the titled tables' (microseconds, percent) pairs draw, when at least two titled tables carry a
    chart of their own at different microseconds and every titled table with a chart is on that line (the 1e-9 is float rounding,
    the pages' pairs lie on it exactly). Returns the throttles (None where the page states none) and the reason for each table
    whose throttle is not stated."""
    pairs = [(us, float(m.group(1))) for title, us in found if us is not None and (m := _PCT.match(title))]
    line: tuple[float, float] | None = None
    no_line = "fewer than two titled tables carry a chart of their own" if len(pairs) < 2 else "every titled table's chart names the same signal"
    if pairs and min(pairs)[0] != max(pairs)[0]:
        (u0, p0), (u1, p1) = min(pairs), max(pairs)
        a = (p1 - p0) / (u1 - u0)
        b = p0 - a * u0
        if all(abs(a * u + b - p) < 1e-9 for u, p in pairs):
            line = (a, b)
        else:
            no_line = "their charts are not on one straight line"
    out: list[float | None] = []
    why: list[str] = []
    for title, us in found:
        m = _PCT.match(title)
        if m:
            out.append(float(m.group(1)))
        elif line is not None and us is not None:
            out.append(round(line[0] * us + line[1], 6))
        else:
            out.append(None)
            chart = "no chart of its own is drawn above it" if us is None else f"its chart (summaryChart{us}) is on no line the titled tables' charts draw: {no_line}"
            why.append(f"the {title or 'untitled'} table states no throttle: its title is no percentage and {chart}")
    return out, why


def _chart_above(table: Any) -> int | None:
    """The microseconds of the chart drawn directly above a table: the nearest `summaryChart<n>` div among the table's earlier
    siblings, back to the table before it (a sibling that is or holds a table ends the walk). A chart above an earlier table is
    that table's, so a table with no chart of its own gives None."""
    for sib in table.previous_siblings:
        if not hasattr(sib, "find_all"):
            continue  # text or a comment between the elements (a string, which has str.find but no find_all)
        if sib.name == "table" or sib.find("table") is not None:
            return None
        if m := _CHART.match(sib.get("id") or ""):
            return int(m.group(1))
    return None


def _throttle_tables(soup: Any) -> list[dict]:
    """Every table whose header names a thrust column: its title, the microseconds of its own chart (`_chart_above`; None when it
    has none), the label of each column and its data rows as cell texts."""
    found = []
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue
        head = [r for r in rows if "header" in (r.get("class") or []) or "subheader" in (r.get("class") or [])]
        body = [r for r in rows if r not in head]
        if not head:
            continue
        sub = next((r for r in head if "subheader" in (r.get("class") or [])), None)
        labels = [_text(c).lower() for c in (sub or head[0]).find_all("td")]
        if not any(POINT_COLUMNS.get(lb) == "thrust_g" for lb in labels[1:]):
            continue
        found.append({"title": _text(head[0].find("td")), "us": _chart_above(table), "labels": labels,
                      "rows": [[_text(c) for c in r.find_all("td")] for r in body]})
    return found


def results_page(html: str) -> dict:
    """A full-results page -> {"name", "title", "tested_kv", "weight_g", "stator_mm", "environment", "atmosphere", "tables", "held",
    "notes"}: the motor's name as the `<h1>` prints it; the motorInfo figures (None where not printed); the environment lines;
    the atmosphere ranges ({"pressure_inhg", "temperature_f", "humidity_pct"}: (low, high) as printed, None where not); one
    table per propeller (ThrustTable-shaped dicts, points ascending in throttle) for every propeller the page states in full;
    the reason for each table or row held; and the notes on what was read. Assumes the page's layout as described in the module
    note; a page without throttle tables gives no table and says so in `held`."""
    soup = _soup(html)
    name = _text(soup.find("h1"))
    title = _text(soup.find("title"))
    info = soup.find(id="motorInfo")
    head = _text(info.find("h2")) if info is not None else ""
    env_el = info.find("div", class_="indent") if info is not None else None
    environment = [ln for ln in (re.sub(r"\s+", " ", s).strip() for s in env_el.get_text("\n").split("\n")) if ln] if env_el is not None else []
    env_text = " ".join(environment)
    kv = re.search(r"Tested KV:\s*(\d+(?:\.\d+)?)\s*kv", head, re.I)
    wt = re.search(r"Weight:\s*(\d+(?:\.\d+)?)\s*g\b", head, re.I)
    st = re.search(r"Stator:\s*(\d+(?:\.\d+)?)\s*mm\s*x\s*(\d+(?:\.\d+)?)\s*mm", head, re.I)
    page: dict = {"name": name, "title": title, "tested_kv": float(kv.group(1)) if kv else None, "weight_g": float(wt.group(1)) if wt else None,
                  "stator_mm": (float(st.group(1)), float(st.group(2))) if st else None, "environment": environment,
                  "atmosphere": {"pressure_inhg": _range(env_text, "Barometric pressure", "in"), "temperature_f": _range(env_text, "Ambient Temperature", "deg F"),
                                 "humidity_pct": _range(env_text, "Humidity", "%")},
                  "tables": [], "held": [], "notes": []}
    found = _throttle_tables(soup)
    if not found:
        page["held"].append("the page prints no throttle table with a thrust column")
        return page
    throttles, why = _throttles([(t["title"], t["us"]) for t in found])
    page["held"] += [w + "; its rows are not filed" for w in why]
    props: dict[str, dict] = {}
    for t, pct in zip(found, throttles):
        if pct is None:
            continue
        table_name = t["title"] or "untitled"
        cols = {i: POINT_COLUMNS[lb] for i, lb in enumerate(t["labels"]) if i and lb in POINT_COLUMNS}
        supply_col = next((i for i, lb in enumerate(t["labels"]) if i and lb == SUPPLY_COLUMN), None)
        seen: set[str] = set()
        for cells in t["rows"]:
            if not cells:
                continue
            prop = cells[0]
            if not prop:
                printed = ", ".join(f"{t['labels'][i]} {cells[i]}" for i in sorted(cols) if i < len(cells) and cells[i])
                page["held"].append(f"a row of the {table_name} table names no propeller ({printed}): its run is not joined to any table")
                continue
            entry = props.setdefault(prop, {"points": [], "tables": [], "supply": None, "twice": []})
            if prop in seen:
                entry["twice"].append(table_name)
                continue
            seen.add(prop)
            point: dict[str, float] = {"throttle_pct": pct}
            for i, field in cols.items():
                v = _number(cells[i]) if i < len(cells) else None
                if v is not None:
                    point[field] = v
            if supply_col is not None and supply_col < len(cells) and (s := _number(cells[supply_col])) is not None:
                entry["supply"] = s
            entry["points"].append(point)
            entry["tables"].append(table_name)
    for prop, entry in props.items():
        if entry["twice"]:
            twice = list(dict.fromkeys(entry["twice"]))
            page["held"].append(f"{prop}: printed more than once in the {_and(twice)} table{'s' if len(twice) > 1 else ''}; its runs cannot be told apart")
            continue
        at: dict[float, list[str]] = {}
        for p, table_name in zip(entry["points"], entry["tables"], strict=True):
            at.setdefault(p["throttle_pct"], []).append(table_name)
        shared = [f"the {_and(ts)} tables each put a row at {pct:g}% throttle" for pct, ts in sorted(at.items()) if len(ts) > 1]
        if shared:
            page["held"].append(f"{prop}: {'; '.join(shared)}; its runs cannot be told apart")
            continue
        size = prop_size(prop)
        if size is None:
            page["held"].append(f"{prop}: the name states no diameter x pitch")
            continue
        points = [p for p in entry["points"] if "thrust_g" in p]
        if not points:
            page["held"].append(f"{prop}: no row prints a thrust figure")
            continue
        if len(points) < len(entry["points"]):
            page["notes"].append(f"{prop}: {len(entry['points']) - len(points)} row(s) without a thrust figure left out")
        volts = [v for v in [entry["supply"], *(p.get("voltage_v") for p in points)] if v is not None]
        if not volts:
            page["held"].append(f"{prop}: the page prints no voltage for its runs")
            continue
        d, pitch, blades = size
        page["tables"].append({"voltage_v": max(volts), "prop_diameter_in": d, "prop_pitch_in": pitch, "prop_blades": blades, "prop_name": prop,
                               "points": sorted(points, key=lambda p: p["throttle_pct"])})
    return page


def page_air_density(page: dict) -> float | None:
    """kg/m^3 of dry air at the middle of the typical barometric pressure and temperature the page prints ('29-30 in', '70-74 deg
    F': 29.5 inHg and 72 F give 1.178), through `atmosphere.density_at`; humidity is not modelled, as nowhere in the engine. None
    when the page prints either figure not at all."""
    atm = page.get("atmosphere") or {}
    p, t = atm.get("pressure_inhg"), atm.get("temperature_f")
    if not p or not t:
        return None
    return density_at(sum(p) / 2 * INHG_PA, (sum(t) / 2 - 32.0) * 5.0 / 9.0)


def motor_identity(name: str, brands: Iterable[str]) -> dict:
    """{"brand", "mpn", "kv", "cells"} from the motor's name as the page prints it, or {"held": reason}. The brand is the longest
    run of leading words whose `brand_key` equals that of one of `brands` (the registered manufacturer adapters' brands), filed in
    that brand's spelling; the MPN is the rest of the name without a trailing cell count ('4S'), which is the test's (`cells`); kv
    is the one KV the name states ('2200kv', 'KV2200'). Nothing else splits a name: a page that prints no brand of `brands` first
    is held, as is a name stating no KV or two ('2500kv/1800kv')."""
    words = name.split()
    keys = {brand_key(b): b for b in brands if brand_key(b)}
    brand, rest = None, words
    for k in range(len(words) - 1, 0, -1):
        hit = keys.get(brand_key(" ".join(words[:k])))
        if hit:
            brand, rest = hit, words[k:]
            break
    if brand is None:
        return {"held": f"the page prints the motor as one name, '{name}', and its leading words are no brand of the registered manufacturer adapters, "
                        "so the brand cannot be told from the model; capture saved, a human names the part"}
    kvs = [float(a or b) for a, b in _KV.findall(name)]
    if len(kvs) != 1:
        return {"held": f"the name '{name}' states {'no KV' if not kvs else str(len(kvs)) + ' KVs'}; a record names one KV"}
    cells = None
    if len(rest) > 1 and (m := _CELLS.match(rest[-1])):
        cells, rest = int(m.group(1)), rest[:-1]
    return {"brand": brand, "mpn": " ".join(rest), "kv": kvs[0], "cells": cells}


def motor_candidate(url: str, html: str, source: Source, capture: RawCapture | None = None, brands: Iterable[str] = ()) -> CandidateRecord:
    """One full-results page -> one motor candidate: identity from `motor_identity` over the page's name, kv from the name, mass_g
    from 'Weight', stator_dia_mm and stator_len_mm from 'Stator: <w>mm x <h>mm', one thrust table per propeller the page states in
    full (`results_page`), every field citing `source`, derivation parsed_html. The tested KV, the test's cell count and the
    environment are unmapped fields; each table held is a note starting 'table held: '. A held record (identity not settled, or
    no table stated in full) carries a 'held: ' note and is never written."""
    page = results_page(html)
    name = page["name"] or page["title"].removeprefix(TITLE_PREFIX).strip() or url
    ident = motor_identity(name, brands)
    unmapped = {k: v for k, v in (("Tested KV", f"{page['tested_kv']:g}kv" if page["tested_kv"] is not None else ""),
                                  ("test environment", "; ".join(page["environment"]))) if v}
    rec = CandidateRecord(category="motor", brand=ident.get("brand", ""), mpn=ident.get("mpn", name), name=name, derivation=Derivation.PARSED_HTML,
                          unmapped=unmapped, source=source, capture=capture)
    if "held" in ident:
        rec.notes.append(HELD_PREFIX + ident["held"])
        return rec
    if ident["cells"]:
        rec.unmapped["test cells"] = f"{ident['cells']}S"
    if not page["tables"]:
        rec.notes.append(HELD_PREFIX + "no thrust table the page states in full: " + "; ".join(page["held"]))
        return rec
    rec.fields["kv"] = ident["kv"]
    if page["weight_g"] is not None:
        rec.fields["mass_g"] = page["weight_g"]
    if page["stator_mm"] is not None:
        rec.fields["stator_dia_mm"], rec.fields["stator_len_mm"] = page["stator_mm"]
    rec.thrust_tables = page["tables"]
    tested = f"; the bench measured {page['tested_kv']:g} (Tested KV, unmapped)" if page["tested_kv"] is not None else ""
    rec.notes.append(f"kv {ident['kv']:g} from the page's name '{name}'{tested}")
    rec.notes.append(f"{len(page['tables'])} thrust tables, one per propeller, from the page's throttle tables: each point is a row as printed (the 100 % table's averaged "
                     "columns, whose product is its watts); IDLE at the throttle its chart's microseconds put on the titled tables' line; a table's voltage is the "
                     "propeller's highest printed (Max(V), the supply at the lightest load), each point keeps its loaded volts; blades from a third factor in the name, "
                     "two where the name prints diameter x pitch only")
    rec.notes += page["notes"]
    rec.notes += [TABLE_HELD + h for h in page["held"]]
    return rec


def validation_cases(html: str) -> list[tuple[str, dict, float | None]]:
    """(label, table, air density) for every table of a full-results page, the input `physics.validation.residual_report` takes: the
    label names the motor, the propeller and the table's voltage; the density is `page_air_density` (None: the report's own)."""
    page = results_page(html)
    rho = page_air_density(page)
    return [(f"{page['name']} | {t['prop_name']} | {t['voltage_v']:g} V", t, rho) for t in page["tables"]]
