"""Image-only tables read by a Claude model through the Anthropic API: the transcription call is gated by ANTHROPIC_API_KEY; the agreement check is not.

Many manufacturers publish thrust tables and spec blocks only as pictures (T-Motor's older uav-en pages, most FPV motor
pages). `rotorforge_engine.catalog.ingest.image_table.transcribe_image` sends one picture to the model with a strict
JSON prompt. The route is enabled for a publisher only after a validation run (CAT-012): pictures of tables we also hold as
parsed HTML or PDF are transcribed and at least 98 percent of the numeric cells must agree within 2 percent.
`agreement()` is that comparison and runs on any two table lists; `validation_run()` needs the key.

Pairing rules in `agreement()`: tables are matched on the propeller (diameter, pitch, blades) and a voltage within
VOLTAGE_TOLERANCE of each other, because a parsed HTML table with a voltage column per row is split by the engine's parser
at every sag of the supply (48.00, 47.96, 47.95 ... become separate tables) while the picture is one table; points are
matched on the throttle percentage, nearest voltage first. A picture of a different propeller or voltage than the parsed
side is listed under `unmatched_tables`, never scored: that is a pairing error, not a transcription error.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from . import require

DEFAULT_MODEL = "claude-sonnet-5-5"
ACCEPTANCE_FRACTION = 0.98  # CAT-012: cells that agree
CELL_TOLERANCE = 0.02  # relative, per numeric cell
VOLTAGE_TOLERANCE = 0.10  # relative: a 47 V row and a 48 V table are the same test; 16.8 V and 22.2 V are not
POINT_FIELDS = ("thrust_g", "current_a", "power_w", "rpm", "efficiency_g_w", "voltage_v")


def model_name(env: Mapping[str, str] | None = None) -> str:
    e = os.environ if env is None else env
    return e.get("ROTORFORGE_IMAGE_TABLE_MODEL") or DEFAULT_MODEL


def transcribe(image_path: str | Path, env: Mapping[str, str] | None = None) -> dict:
    """One picture -> {"tables": [...], "specs": {...}} through the engine's image_table prompt. Gated."""
    require("anthropic_api", env)
    from rotorforge_engine.catalog.ingest.image_table import transcribe_image

    return transcribe_image(image_path, model=model_name(env))


def _prop_key(t: dict) -> tuple:
    return (float(t.get("prop_diameter_in") or 0), float(t.get("prop_pitch_in") or 0), int(t.get("prop_blades") or 0))


def _key(t: dict) -> tuple:
    return (round(float(t.get("voltage_v") or 0), 1), *_prop_key(t))


def _close(a: float, b: float, tolerance: float) -> bool:
    return abs(a - b) <= tolerance * max(abs(a), abs(b), 1e-9)


def agreement(transcribed: list[dict], parsed: list[dict], tolerance: float = CELL_TOLERANCE) -> dict:
    """Pure: compare transcribed tables with parsed ones for the same part.

    Tables are matched on (diameter, pitch, blades) and a table voltage within VOLTAGE_TOLERANCE; points on throttle percent
    (the parsed point with the nearest voltage when the parser split one picture's table into several); every POINT_FIELDS cell
    present on both sides is compared relatively. Returns the fraction within tolerance, counts, the disagreements and
    `passes` against the CAT-012 acceptance fraction. Tables or points present on one side only are listed, not scored.
    """
    by_prop: dict[tuple, list[dict]] = {}
    for p in parsed:
        by_prop.setdefault(_prop_key(p), []).append(p)
    cells = 0
    agree = 0
    disagreements: list[dict] = []
    unmatched_tables: list[tuple] = []
    unmatched_points = 0
    for t in transcribed:
        tv = float(t.get("voltage_v") or 0)
        candidates = [p for p in by_prop.get(_prop_key(t), []) if _close(float(p.get("voltage_v") or 0), tv, VOLTAGE_TOLERANCE)]
        if not candidates:
            unmatched_tables.append(_key(t))
            continue
        for pt in t.get("points", []):
            thr = round(float(pt.get("throttle_pct") or 0))
            same_throttle = [(abs(float(p.get("voltage_v") or 0) - tv), q) for p in candidates for q in p.get("points", []) if round(float(q.get("throttle_pct") or 0)) == thr]
            if not same_throttle:
                unmatched_points += 1
                continue
            q = min(same_throttle, key=lambda x: x[0])[1]
            for f in POINT_FIELDS:
                a, b = pt.get(f), q.get(f)
                if a is None or b is None or b == 0:
                    continue
                cells += 1
                rel = abs(float(a) - float(b)) / abs(float(b))
                if rel <= tolerance:
                    agree += 1
                else:
                    disagreements.append({"table": _key(t), "throttle_pct": pt.get("throttle_pct"), "field": f, "transcribed": a, "parsed": b, "rel": rel})
    disagreements.sort(key=lambda d: -d["rel"])
    frac = (agree / cells) if cells else None
    return {"cells": cells, "agree": agree, "fraction": frac, "tolerance": tolerance, "passes": bool(cells) and frac >= ACCEPTANCE_FRACTION,
            "unmatched_tables": unmatched_tables, "unmatched_points": unmatched_points, "disagreements": disagreements[:50]}


def validation_run(images: list[tuple[str | Path, list[dict]]], env: Mapping[str, str] | None = None, transcriber=None) -> dict:
    """CAT-012 harness: for each (image path, parsed tables of the same part) transcribe and score; aggregate agreement. Gated
    unless a `transcriber(path) -> dict` is injected (tests)."""
    from rotorforge_engine.catalog.ingest.image_table import to_schema_tables

    if transcriber is None:
        require("anthropic_api", env)
        transcriber = lambda p: transcribe(p, env)
    per_image = []
    total_cells = total_agree = 0
    for path, parsed in images:
        tr = to_schema_tables(transcriber(path))
        a = agreement(tr, parsed)
        per_image.append({"image": str(path), "transcribed_tables": [_key(t) for t in tr], "parsed_tables": sorted({_prop_key(p) for p in parsed}),
                          **{k: v for k, v in a.items() if k != "disagreements"}, "disagreements": a["disagreements"][:10]})
        total_cells += a["cells"]
        total_agree += a["agree"]
    frac = (total_agree / total_cells) if total_cells else None
    return {"images": per_image, "cells": total_cells, "agree": total_agree, "fraction": frac, "passes": bool(total_cells) and frac >= ACCEPTANCE_FRACTION,
            "model": model_name(env)}
