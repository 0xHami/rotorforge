"""Measured data from KRC's own thrust stand (CAT-023): CSV -> a thrust table with publisher class measured_inhouse.

Columns (header names, any order, case-insensitive): throttle (% or 0-1), thrust_g, current_a,
voltage_v, rpm, temperature_c (optional), power_w (optional; computed as V x I when absent).
Metadata that is not in the file — motor, propeller, pack voltage, who measured and when — is
given on the command line and recorded on the source, so a measured table carries the same
provenance as any published one and the Monte Carlo gives it the measured-data band (3 %).
"""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from ...schema.provenance import (
    Derivation,
    Licence,
    PublisherClass,
    Source,
    relative_uncertainty,
)
from .base import CandidateRecord, make_source
from .normalise import prop_size

_ALIASES = {"throttle": ("throttle", "throttle_pct", "throttle %", "thr"), "thrust_g": ("thrust_g", "thrust", "thrust (g)"), "current_a": ("current_a", "current", "amps", "a"),
            "voltage_v": ("voltage_v", "voltage", "v", "volts"), "rpm": ("rpm", "speed"), "temperature_c": ("temperature_c", "temp", "temperature", "motor_temp_c"),
            "power_w": ("power_w", "power", "watts", "w")}


def _col(header: list[str], key: str) -> int | None:
    low = [h.strip().lower() for h in header]
    for alias in _ALIASES[key]:
        if alias in low:
            return low.index(alias)
    return None


def read_thrust_stand_csv(path: str | Path) -> list[dict]:
    """Rows as thrust points; throttle given as 0-1 is scaled to percent; power computed when absent."""
    rows = list(csv.reader(Path(path).read_text().splitlines()))
    rows = [r for r in rows if r and any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("a thrust stand CSV needs a header and at least one row")
    header = rows[0]
    idx = {k: _col(header, k) for k in _ALIASES}
    for required in ("throttle", "thrust_g", "current_a", "voltage_v"):
        if idx[required] is None:
            raise ValueError(f"missing column {required}; header was {header}")
    pts: list[dict] = []
    for r in rows[1:]:
        def val(k, r=r):  # bound per row
            i = idx[k]
            if i is None or i >= len(r) or not r[i].strip():
                return None
            return float(r[i])
        thr = val("throttle")
        if thr is not None and thr <= 1.0:
            thr *= 100.0
        v, i_a = val("voltage_v"), val("current_a")
        pt = {"throttle_pct": thr, "thrust_g": val("thrust_g"), "current_a": i_a, "voltage_v": v, "rpm": val("rpm"),
              "power_w": val("power_w") if val("power_w") is not None else (round(v * i_a, 1) if v is not None and i_a is not None else None)}
        if val("temperature_c") is not None:
            pt["temperature_c"] = val("temperature_c")
        if pt["thrust_g"] and pt["thrust_g"] > 0:
            pts.append(pt)
    return pts


def import_thrust_stand(path: str | Path, brand: str, mpn: str, prop: str, measured_by: str, measured_on: date | None = None,
                        stand: str = "KRC thrust stand", category: str = "motor") -> tuple[CandidateRecord, Source]:
    """A candidate record carrying one measured thrust table for `brand mpn` on propeller `prop` (e.g. '27.5x8.9x2')."""
    pts = read_thrust_stand_csv(path)
    ps = prop_size(prop)
    if ps is None:
        raise ValueError(f"cannot read a propeller size from {prop!r}")
    volts = [p["voltage_v"] for p in pts if p.get("voltage_v")]
    v = round(sum(volts) / len(volts), 1) if volts else 0.0
    src = make_source(f"file://{Path(path).resolve()}", f"{stand} ({measured_by})", PublisherClass.MEASURED_INHOUSE, Licence.COMMERCIAL_OK,
                      title=f"thrust stand run {brand} {mpn} on {prop}", retrieved_at=measured_on or date.today())
    table = {"voltage_v": v, "prop_diameter_in": ps[0], "prop_pitch_in": ps[1], "prop_blades": ps[2], "prop_name": prop,
             "points": [{k: val for k, val in p.items() if k in ("throttle_pct", "thrust_g", "current_a", "power_w", "rpm", "voltage_v")} for p in pts]}
    rec = CandidateRecord(category=category, brand=brand, mpn=mpn, name=f"{brand} {mpn}", fields={}, derivation=Derivation.MEASURED,
                          thrust_tables=[table], source=src, notes=[f"measured on {stand} by {measured_by}; {len(pts)} points; relative uncertainty {relative_uncertainty(PublisherClass.MEASURED_INHOUSE, Derivation.MEASURED):.0%}"])
    return rec, src
