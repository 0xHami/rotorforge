"""APC PER3_*.dat performance files -> propeller coefficients.

APC publishes computed performance for every propeller as plain-text files
(apcprop.com/technical-information/performance-data). Each file holds blocks, one
per RPM, with columns V (mph), J, Pe, Ct, Cp, PWR (Hp), Torque (In-Lbf), Thrust (Lbf)
and more. The static (J = 0) row of each block gives ct0 / cp0; the median across RPM
blocks is used, and the spread is reported. The format is parsed defensively because
APC has changed column sets between software versions; validate against a real file.
"""
from __future__ import annotations

import re
from statistics import median


def parse_per3(text: str) -> dict:
    blocks: list[dict] = []
    rpm = None
    header: list[str] | None = None
    for line in text.splitlines():
        m = re.search(r"PROP RPM\s*=\s*(\d+)", line)
        if m:
            rpm = int(m.group(1))
            header = None
            continue
        if rpm is None:
            continue
        if re.search(r"\bJ\b", line) and re.search(r"\bCt\b", line) and re.search(r"\bCp\b", line):
            header = re.split(r"\s{2,}|\t", line.strip())
            header = [h.strip() for h in header if h.strip()]
            continue
        if header and re.match(r"^\s*-?\d", line):
            vals = re.split(r"\s+", line.strip())
            if len(vals) < len(header):
                continue
            row = {h: _f(v) for h, v in zip(header, vals)}
            if row.get("J") is not None and abs(row["J"]) < 1e-9:
                blocks.append({"rpm": rpm, "ct0": row.get("Ct"), "cp0": row.get("Cp"), "thrust_lbf": row.get("Thrust"), "pwr_hp": row.get("PWR")})
    cts = [b["ct0"] for b in blocks if b.get("ct0")]
    cps = [b["cp0"] for b in blocks if b.get("cp0")]
    return {
        "ct0": median(cts) if cts else None,
        "cp0": median(cps) if cps else None,
        "ct_spread": (max(cts) - min(cts)) / median(cts) if cts else None,
        "cp_spread": (max(cps) - min(cps)) / median(cps) if cps else None,
        "blocks": len(blocks),
        "rpm_range": (min(b["rpm"] for b in blocks), max(b["rpm"] for b in blocks)) if blocks else None,
    }


def _f(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


def prop_from_filename(name: str) -> tuple[float, float, str] | None:
    """'PER3_18x6E.dat' -> (18.0, 6.0, 'E'); 'PER3_10x45MR.dat' -> (10.0, 4.5, 'MR')."""
    m = re.search(r"PER3_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)([A-Za-z-]*)", name)
    if not m:
        return None
    d, p, suffix = m.group(1), m.group(2), m.group(3)
    pitch = float(p)
    if "." not in p and len(p) == 2 and pitch > 20:  # '45' means 4.5
        pitch = pitch / 10.0
    return float(d), pitch, suffix
