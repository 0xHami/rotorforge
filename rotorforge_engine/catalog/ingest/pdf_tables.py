"""Specification and thrust tables from manufacturer PDFs (datasheets, test reports).

Uses pdfplumber when installed; falls back to `pdftotext -layout` text parsing so
the pipeline still runs on a bare machine. Text PDFs only: a scanned PDF is an image
and goes through image_table.py.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .normalise import normalise_record, number, prop_size, thrust_column


def pdf_text(path: str | Path) -> str:
    try:
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages)
    except ImportError:
        if shutil.which("pdftotext"):
            return subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True).stdout
        raise RuntimeError("install pdfplumber or poppler's pdftotext") from None


def pdf_tables(path: str | Path) -> list[list[list[str]]]:
    try:
        import pdfplumber
    except ImportError:
        return []
    out = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            for t in page.extract_tables() or []:
                out.append([[(c or "").strip() for c in row] for row in t])
    return out


def spec_pairs_from_text(text: str) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z][A-Za-z .()/%\-]{1,40}?)\s*[:：]\s*(.{1,80}?)\s*$", line)
        if m:
            pairs.setdefault(m.group(1).strip(), m.group(2).strip())
        else:
            # two-column layout: "Weight            34g"
            m = re.match(r"^\s*([A-Za-z][A-Za-z .()/%\-]{1,40}?)\s{3,}(\S.{0,60}?)\s*$", line)
            if m:
                pairs.setdefault(m.group(1).strip(), m.group(2).strip())
    return pairs


def thrust_tables_from_rows(rows: list[list[str]]) -> list[dict]:
    """Same grouping logic as the HTML parser, on a list of string rows."""
    rows = [r for r in rows if any(c for c in r)]
    if len(rows) < 3:
        return []
    header = rows[0]
    cols = [thrust_column(h) for h in header]
    if "thrust_g" not in cols:
        return []
    groups: dict[tuple, list[dict]] = {}
    v, ps = None, None
    for r in rows[1:]:
        if len([c for c in r if c]) <= 2:
            txt = " ".join(r)
            n = number(txt) if "v" in txt.lower() else None
            p = prop_size(txt)
            if n:
                v = n
            if p:
                ps = p
            continue
        point: dict = {}
        for c, val in zip(cols, r):
            if c == "voltage_v":
                n = number(val)
                if n:
                    v = n
                    point["voltage_v"] = n
            elif c == "prop":
                p = prop_size(val)
                if p:
                    ps = p
            elif c is not None:
                n = number(val)
                if n is not None:
                    point[c] = n
        if "thrust_g" in point:
            if "power_w" not in point and "current_a" in point and v:
                point["power_w"] = round(v * point["current_a"], 1)
            groups.setdefault((v, ps), []).append(point)
    return [{"voltage_v": k[0], "prop_diameter_in": k[1][0], "prop_pitch_in": k[1][1], "prop_blades": k[1][2], "points": pts}
            for k, pts in groups.items() if k[0] is not None and k[1] is not None]


def thrust_tables_from_text(text: str) -> list[dict]:
    """Thrust tables from layout text: a header line with the column names, then numeric rows."""
    lines = text.splitlines()
    out: list[dict] = []
    i = 0
    while i < len(lines):
        header = re.split(r"\s{2,}|\t|\|", lines[i].strip())
        cols = [thrust_column(h) for h in header if h.strip()]
        if "thrust_g" in cols and sum(c is not None for c in cols) >= 3:
            rows = [[h for h in header if h.strip()]]
            j = i + 1
            while j < len(lines) and (re.match(r"^\s*-?\d", lines[j]) or re.search(r"\d\s*V\b|\d+x\d", lines[j])):
                rows.append(re.split(r"\s{2,}|\t|\|", lines[j].strip()))
                j += 1
            out += thrust_tables_from_rows(rows)
            i = j
        else:
            i += 1
    return out


def parse_pdf(path: str | Path, category: str) -> tuple[dict, dict[str, str], list[dict], list[str]]:
    """(fields, unmapped, thrust tables, notes). Publisher layouts with their own parser (KDE Direct performance sheets) are detected from the text."""
    from .kde_pdf import is_kde_performance_sheet, parse_kde_performance

    text = pdf_text(path)
    fields, unmapped = normalise_record(spec_pairs_from_text(text), category)
    tables: list[dict] = []
    notes: list[str] = []
    if category == "motor":
        if is_kde_performance_sheet(text):
            tables, notes = parse_kde_performance(text)
            notes.append("parsed as a KDE Direct performance data sheet")
        else:
            for t in pdf_tables(path):
                tables += thrust_tables_from_rows(t)
            if not tables:
                tables = thrust_tables_from_text(text)
    return fields, unmapped, tables, notes
