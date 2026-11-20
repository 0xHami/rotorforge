"""Read specification tables and thrust tables out of a manufacturer's HTML page.

Works on the two shapes manufacturers actually use:
  * key/value spec tables (two columns, or <dt>/<dd>, or "Key: value" lines)
  * thrust tables with a header row (throttle, thrust, current, power, rpm, efficiency)
No site-specific code: a site adapter only decides which URL to fetch and which
category the page is, then calls these functions.
"""
from __future__ import annotations

import re

from .normalise import normalise_record, number, prop_size, split_kv_variants, thrust_column


def _soup(html: str):
    try:
        from bs4 import BeautifulSoup
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install beautifulsoup4 lxml") from e
    return BeautifulSoup(html, "lxml")


def _cell_text(td) -> str:
    return re.sub(r"\s+", " ", td.get_text(" ", strip=True))


def spec_pairs(html: str) -> dict[str, str]:
    """Collect key/value pairs from two-column tables, definition lists and 'Key: value' lines."""
    soup = _soup(html)
    pairs: dict[str, str] = {}
    for table in soup.find_all("table"):
        for tr in table.find_all("tr"):
            cells = [_cell_text(c) for c in tr.find_all(["td", "th"])]
            if len(cells) == 2 and cells[0] and cells[1]:
                pairs.setdefault(cells[0], cells[1])
            elif len(cells) == 4 and cells[0] and cells[1] and cells[2] and cells[3] and not any(c.endswith("%") for c in cells):
                # two key/value pairs side by side (T-Motor's store, 2026-10-10)
                pairs.setdefault(cells[0], cells[1])
                pairs.setdefault(cells[2], cells[3])
    for dl in soup.find_all("dl"):
        dts, dds = dl.find_all("dt"), dl.find_all("dd")
        for dt, dd in zip(dts, dds):
            pairs.setdefault(_cell_text(dt), _cell_text(dd))
    for li in soup.find_all(["li", "p"]):
        t = _cell_text(li)
        m = re.match(r"^([A-Za-z][A-Za-z .()/%-]{1,40}?)\s*[:：]\s*(.{1,80})$", t)
        if m:
            pairs.setdefault(m.group(1), m.group(2))
    return pairs


def thrust_tables(html: str) -> list[dict]:
    """Find tables whose header names thrust columns; return schema-shaped tables."""
    soup = _soup(html)
    out: list[dict] = []
    for table in soup.find_all("table"):
        rows = [[_cell_text(c) for c in tr.find_all(["td", "th"])] for tr in table.find_all("tr")]
        rows = [r for r in rows if r]
        if len(rows) < 3:
            continue
        header = rows[0]
        cols = [thrust_column(h) for h in header]
        if "thrust_g" not in cols:
            continue
        # a table may carry several voltages / props; group by (voltage, prop) carried in cells or in rows
        groups: dict[tuple, list[dict]] = {}
        current_v, current_prop = None, None
        throttle_idx = cols.index("throttle_pct") if "throttle_pct" in cols else None
        for r in rows[1:]:
            aligned_cols = cols
            if len(r) != len(header):
                # rows under a row-spanned "type / propeller" cell come up short (T-Motor's store): align them on the
                # throttle column when the first cell is a percentage, else on the trailing columns
                if len(r) < len(header) and len(r) >= 3 and throttle_idx is not None and r[0].strip().endswith("%"):
                    aligned_cols = cols[throttle_idx: throttle_idx + len(r)]
                elif len(r) < len(header) and len(r) >= 3 and all(c in (None, "prop") for c in cols[: len(header) - len(r)]):
                    aligned_cols = cols[len(header) - len(r):]
                else:
                    # single-cell section rows like "22.2V 5.1x4.6x3"
                    txt = " ".join(r)
                    v = number(txt) if "v" in txt.lower() else None
                    ps = prop_size(txt)
                    if v:
                        current_v = v
                    if ps:
                        current_prop = ps
                    continue
            point: dict = {}
            v, ps = current_v, current_prop
            for _h, c, val in zip(header, aligned_cols, r):
                if c == "voltage_v":
                    n = number(val)
                    if n:
                        v = n
                        point["voltage_v"] = n
                elif c == "prop":
                    p = prop_size(val)
                    if p:
                        ps = p
                        current_prop = p
                elif c is not None:
                    n = number(val)
                    if n is not None:
                        point[c] = n
            if "thrust_g" not in point:
                continue
            if "power_w" not in point and "current_a" in point and v:
                point["power_w"] = round(v * point["current_a"], 1)
            if v is not None:
                current_v = v
            groups.setdefault((v, ps), []).append(point)
        for (v, ps), pts in groups.items():
            if v is None or ps is None:
                continue
            out.append({"voltage_v": v, "prop_diameter_in": ps[0], "prop_pitch_in": ps[1], "prop_blades": ps[2], "points": pts})
    return out


def parse_component_page(html: str, category: str, brand: str, mpn: str, name: str | None = None,
                         pairs: dict[str, str] | None = None) -> tuple[dict, dict[str, str], list[dict]]:
    """(typed fields, unmapped raw pairs, thrust tables) for one product page; `pairs` are its `spec_pairs` when the caller has them. A
    motor's largest tabulated current stands in for a maximum the page does not state, unless the page lists several KV variants: its
    tables then name no KV (`split_kv_variants`), so no variant's current stands in for the part's."""
    fields, unmapped = normalise_record(spec_pairs(html) if pairs is None else pairs, category)
    tables = thrust_tables(html) if category == "motor" else []
    if category == "motor" and tables and "max_current_a" not in fields and len(split_kv_variants(unmapped).labels) < 2:
        cur = [p["current_a"] for t in tables for p in t["points"] if "current_a" in p]
        if cur:
            fields["max_current_a"] = max(cur)
    return fields, unmapped, tables
