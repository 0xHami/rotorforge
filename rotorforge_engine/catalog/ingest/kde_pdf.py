"""KDE Direct performance data sheets (one PDF per motor) -> thrust tables.

KDE publishes, for every multirotor motor, a one-page sheet with rows per throttle step and
blocks per (propeller, blade count, voltage): throttle %, amperage, input power [W, HP],
measured thrust [g, N, lb], the estimated thrust at sea level [g, N, lb], RPM, torque and
efficiency. The labels (propeller size, DUAL/TRIPLE blades, voltage, cell count) sit in merged
cells whose text lands on some row inside each block, so they are collected per block; the
voltage of a block is also recovered from the sheet's own numbers (input watts / amps), which
is exact, and snapped to the nearest voltage label when one exists.

Used by the ingest pipeline on the PDF's text (pdfplumber); tested on the saved text of a real
sheet under tests/fixtures/ingest/.
"""
from __future__ import annotations

import re
from statistics import median

ROW = re.compile(r"(\d+(?:\.\d+)?)%\s+(\d+(?:\.\d+)?)\s+(\d+)\s+(\d+(?:\.\d+)?)\s+(\d+)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s*$", re.MULTILINE)
PROP = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)"\s*x\s*(\d+(?:\.\d+)?)')  # each figure whole (CLAUDE.md section 2: no digit caps)
BLADES = {"SINGLE": 1, "DUAL": 2, "TRIPLE": 3, "QUAD": 4}
VOLT = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)V\b")
CELLS = re.compile(r"\[(\d+)S\]")


def parse_kde_performance(text: str, use_sea_level: bool = True) -> tuple[list[dict], list[str]]:
    """(thrust tables in the schema's shape, notes). `use_sea_level` takes KDE's sea-level thrust estimate as thrust_g
    (comparable with other manufacturers' sea-level figures) and keeps the measured value in `thrust_measured_g`."""
    blocks: list[dict] = []
    cur: dict | None = None
    last_throttle = None
    label_voltages: list[float] = []
    for raw in text.splitlines():
        line = raw.strip()
        m = ROW.search(line)
        prefix = line[: m.start()] if m else line
        prop = PROP.search(prefix)
        blade = next((b for w, b in BLADES.items() if w in prefix.upper()), None)
        volt = VOLT.search(prefix)
        cells = CELLS.search(prefix)
        if volt:
            label_voltages.append(float(volt.group(1)))
        if not m:
            if cur is not None and (prop or blade):
                _label(cur, prop, blade)
            continue
        throttle = float(m.group(1))
        if cur is None or (last_throttle is not None and throttle <= last_throttle):
            cur = {"prop": None, "pitch": None, "blades": None, "cells": None, "points": []}
            blocks.append(cur)
        last_throttle = throttle
        _label(cur, prop, blade)
        if cells:
            cur["cells"] = int(cells.group(1))
        g = m.group
        amps, watts = float(g(2)), float(g(3))
        pt = {"throttle_pct": throttle, "current_a": amps, "power_w": watts, "thrust_g": float(g(8)) if use_sea_level else float(g(5)),
              "thrust_measured_g": float(g(5)), "rpm": float(g(11)), "efficiency_g_w": float(g(13)), "torque_nm": float(g(12))}
        if amps > 0:
            pt["voltage_v"] = round(watts / amps, 1)
        cur["points"].append(pt)
    notes: list[str] = []
    out: list[dict] = []
    volts = sorted(set(label_voltages))
    for b in blocks:
        if not b["points"] or b["prop"] is None:
            notes.append("KDE sheet: a block without a propeller label was skipped")
            continue
        vs = [p["voltage_v"] for p in b["points"] if "voltage_v" in p]
        v = median(vs) if vs else None
        if v is not None:
            if volts:
                near = min(volts, key=lambda x: abs(x - v))
                if abs(near - v) / near < 0.06:
                    v = near
            cells_v = round(v / 4.2) * 4.2  # KDE tests at full-charge LiPo voltages: snap to a whole cell count within 2 %
            if cells_v > 0 and abs(cells_v - v) / cells_v < 0.02:
                v = round(cells_v, 1)
        if v is None:
            notes.append(f"KDE sheet: no voltage for the {b['prop']} in block; skipped")
            continue
        pts = [{k: val for k, val in p.items() if k not in ("voltage_v",)} | {"voltage_v": v} for p in b["points"]]
        out.append({"voltage_v": v, "prop_diameter_in": b["prop"], "prop_pitch_in": b["pitch"], "prop_blades": b["blades"] or 2, "prop_name": f"{b['prop']:g}x{b['pitch']:g} {b['blades'] or 2}-blade (KDE)",
                    "points": pts})
    if use_sea_level and out:
        notes.append("KDE sheet: thrust_g is KDE's estimated thrust at sea level; the measured value is kept as thrust_measured_g")
    return out, notes


def _label(block: dict, prop, blade) -> None:
    if prop and block["prop"] is None:
        block["prop"], block["pitch"] = float(prop.group(1)), float(prop.group(2))
    if blade and block["blades"] is None:
        block["blades"] = blade


def is_kde_performance_sheet(text: str) -> bool:
    return "THRUST OUTPUT" in text and "EST. THRUST AT SEALEVEL" in text and bool(ROW.search(text))
