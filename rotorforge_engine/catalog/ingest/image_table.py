"""Thrust tables and spec blocks that a manufacturer publishes only as an image.

The image is sent to a Claude model through the Anthropic API with a strict JSON schema and the result is
recorded with derivation EXTRACTED_IMAGE (a wider uncertainty band), then run through
the plausibility validator like any other record. The raw image is saved with the
capture so the transcription can be audited by eye. Requires ANTHROPIC_API_KEY on the
machine that runs it; the sandbox that wrote this could not call the API.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

PROMPT = """You are transcribing a manufacturer's published motor test table from an image.
Return ONLY JSON of this shape, with numbers as numbers and nothing invented:
{"tables": [{"voltage_v": 22.2, "prop": "5.1x4.6x3", "points": [{"throttle_pct": 50, "thrust_g": 621, "current_a": 12.3, "power_w": 273, "rpm": 16042, "efficiency_g_w": 2.27}]}],
 "specs": {"kv": 1755, "weight_g": 34, "max_current_a": 36, "shaft_mm": 5, "mount_pattern": "16x16", "cells": "4-6S"}}
Leave out any field you cannot read with certainty. Do not estimate. If a cell is unreadable, omit that point."""


DEFAULT_MODEL = "claude-sonnet-5-5"  # overridable with ROTORFORGE_IMAGE_TABLE_MODEL; the gated harness in rotorforge_scrape.gated.anthropic_api picks it up


def transcribe_image(path: str | Path, model: str | None = None) -> dict:
    """Send one image to the Claude model and return the parsed JSON dict. Gated by ANTHROPIC_API_KEY (docs/SOURCES.md)."""
    model = model or os.environ.get("ROTORFORGE_IMAGE_TABLE_MODEL") or DEFAULT_MODEL
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install anthropic") from e
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY is not set")
    data = Path(path).read_bytes()
    media = "image/png" if str(path).lower().endswith("png") else "image/jpeg"
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=model, max_tokens=4000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media, "data": base64.b64encode(data).decode()}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    text = "".join(getattr(b, "text", "") for b in msg.content)
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def to_schema_tables(transcribed: dict) -> list[dict]:
    from .normalise import prop_size

    out = []
    for t in transcribed.get("tables", []):
        ps = prop_size(str(t.get("prop", "")))
        if ps is None or not t.get("voltage_v"):
            continue
        pts = [p for p in t.get("points", []) if p.get("thrust_g")]
        if pts:
            out.append({"voltage_v": float(t["voltage_v"]), "prop_diameter_in": ps[0], "prop_pitch_in": ps[1], "prop_blades": ps[2], "points": pts})
    return out
