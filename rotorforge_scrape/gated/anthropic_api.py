"""Image-only tables read by a Claude model through the Anthropic API (CAT-012): the transcription call is gated by ANTHROPIC_API_KEY; the agreement check is not.

Many manufacturers publish thrust tables and spec blocks only as pictures (T-Motor's uav-en pages, most FPV motor
pages). `rotorforge_engine.catalog.ingest.image_table.transcribe_image` sends one picture to the model with a strict
JSON prompt. Before that route is allowed into the ingest CLI, CAT-012 demands a validation run: transcribe pictures of
tables we also have as parsed PDF or HTML, and show that at least 98 percent of the numeric cells agree within 2 percent.
`agreement()` is that comparison and runs today on any two table lists; `validation_run()` needs the key.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from . import require

DEFAULT_MODEL = "claude-sonnet-5-5"
ACCEPTANCE_FRACTION = 0.98  # CAT-012: cells that agree
CELL_TOLERANCE = 0.02  # relative, per numeric cell
POINT_FIELDS = ("thrust_g", "current_a", "power_w", "rpm", "efficiency_g_w")


def model_name(env: Mapping[str, str] | None = None) -> str:
    e = os.environ if env is None else env
    return e.get("ROTORFORGE_IMAGE_TABLE_MODEL") or DEFAULT_MODEL


def transcribe(image_path: str | Path, env: Mapping[str, str] | None = None) -> dict:
    """One picture -> {"tables": [...], "specs": {...}} through the engine's image_table prompt. Gated."""
    require("anthropic_api", env)
    from rotorforge_engine.catalog.ingest.image_table import transcribe_image

    return transcribe_image(image_path, model=model_name(env))


def _key(t: dict) -> tuple:
    return (round(float(t.get("voltage_v") or 0), 1), float(t.get("prop_diameter_in") or 0), float(t.get("prop_pitch_in") or 0), int(t.get("prop_blades") or 0))


def agreement(transcribed: list[dict], parsed: list[dict], tolerance: float = CELL_TOLERANCE) -> dict:
    """Pure: compare transcribed tables with parsed ones for the same part.

    Tables are matched on (voltage, diameter, pitch, blades); points on throttle percent; every POINT_FIELDS cell present on
    both sides is compared relatively. Returns the fraction within tolerance, counts, and the disagreements, plus
    `passes` against the CAT-012 acceptance fraction. Tables or points present on one side only are listed, not scored.
    """
    by_key = {_key(t): t for t in parsed}
    cells = 0
    agree = 0
    disagreements: list[dict] = []
    unmatched_tables: list[tuple] = []
    unmatched_points = 0
    for t in transcribed:
        p = by_key.get(_key(t))
        if p is None:
            unmatched_tables.append(_key(t))
            continue
        ppts = {round(float(pt.get("throttle_pct") or 0)): pt for pt in p.get("points", [])}
        for pt in t.get("points", []):
            q = ppts.get(round(float(pt.get("throttle_pct") or 0)))
            if q is None:
                unmatched_points += 1
                continue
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
    frac = (agree / cells) if cells else None
    return {"cells": cells, "agree": agree, "fraction": frac, "tolerance": tolerance, "passes": bool(cells) and frac >= ACCEPTANCE_FRACTION,
            "unmatched_tables": unmatched_tables, "unmatched_points": unmatched_points, "disagreements": disagreements[:50]}


def validation_run(images: list[tuple[str | Path, list[dict]]], env: Mapping[str, str] | None = None) -> dict:
    """CAT-012 harness: for each (image path, parsed tables of the same part) transcribe and score; aggregate agreement. Gated."""
    require("anthropic_api", env)
    from rotorforge_engine.catalog.ingest.image_table import to_schema_tables

    per_image = []
    total_cells = total_agree = 0
    for path, parsed in images:
        tr = to_schema_tables(transcribe(path, env))
        a = agreement(tr, parsed)
        per_image.append({"image": str(path), **{k: v for k, v in a.items() if k != "disagreements"}, "disagreements": a["disagreements"][:5]})
        total_cells += a["cells"]
        total_agree += a["agree"]
    frac = (total_agree / total_cells) if total_cells else None
    return {"images": per_image, "cells": total_cells, "agree": total_agree, "fraction": frac, "passes": bool(total_cells) and frac >= ACCEPTANCE_FRACTION,
            "model": model_name(env)}
