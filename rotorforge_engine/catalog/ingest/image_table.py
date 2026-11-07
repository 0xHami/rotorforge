"""Thrust tables and spec blocks that a manufacturer publishes only as an image.

The image is sent to a Claude model through the Anthropic API with a strict JSON schema and the result is recorded with
derivation EXTRACTED_IMAGE (a wider uncertainty band), then run through the plausibility validator like any other record.
The raw image is saved with the capture so the transcription can be audited by eye. Requires ANTHROPIC_API_KEY on the
machine that runs it; `fetch.ingest_capture` takes the transcriber as a callable so the engine never imports the client
itself. The route is validated (CAT-012, `rotorforge_scrape.gated.anthropic_api.validation_run`) before a publisher's
image-only pages are read with it.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

PROMPT = """You are transcribing a manufacturer's published motor test table or specification block from an image.
Return ONLY JSON of this shape, with numbers as numbers and nothing invented:
{"tables": [{"motor": "MN601S KV170", "voltage_v": 48, "prop": "P21x6.3",
             "points": [{"throttle_pct": 50, "voltage_v": 47.9, "thrust_g": 1957, "current_a": 4.3, "power_w": 206, "rpm": 3851, "efficiency_g_w": 9.5}]}],
 "specs": {"kv": 170, "weight_g": 250, "max_current_a": 30, "max_power_w": 1500, "idle_current_a": 0.8, "resistance_mohm": 115, "shaft_mm": 6, "mount_pattern": "25x25", "cells": "6-12S"}}
Rules: one entry in "tables" per propeller (a row-spanned propeller cell starts a new table, and so does a change of the
motor's KV or of the nominal test voltage); "motor" is the type label written in the table when there is one; read the
column headings, they may be in any order and in any language; copy the voltage column into each point's "voltage_v" when
the table has one, and put the nominal test voltage (the first row's, rounded to the volt) in the table's "voltage_v";
"throttle_pct" is the throttle percentage of the row. Leave out any field you cannot read with certainty. Do not
estimate. If a cell is unreadable, omit that point. A graph or a photograph has no tables and no specs: return
{"tables": [], "specs": {}}."""


DEFAULT_MODEL = "claude-sonnet-5-5"  # overridable with ROTORFORGE_IMAGE_TABLE_MODEL; the gated harness in rotorforge_scrape.gated.anthropic_api picks it up
MAX_TOKENS = 16000  # a three-propeller table is about 4,000 tokens of JSON; the cap is never the thing that cuts a table

# transcribed spec keys -> the synonym the normaliser already knows (normalise.SYNONYMS), with the unit the value is in
SPEC_KEYS: dict[str, tuple[str, str]] = {
    "kv": ("kv", ""), "weight_g": ("weight (g)", " g"), "max_current_a": ("max current (a)", " A"), "max_power_w": ("max power (w)", " W"),
    "idle_current_a": ("idle current", " A"), "resistance_mohm": ("internal resistance (mω)", " mΩ"), "shaft_mm": ("shaft diameter", " mm"),
    "mount_pattern": ("mount pattern", ""), "cells": ("cells", ""),
}


def transcribe_image(path: str | Path, model: str | None = None) -> dict:
    """Send one image to the Claude model and return the parsed JSON dict. Gated by ANTHROPIC_API_KEY (docs/SOURCES.md).

    Raises RuntimeError when the model stops for a refusal or at the token cap, or when the reply holds no JSON object:
    a transcription that is not a complete table is never recorded."""
    model = model or os.environ.get("ROTORFORGE_IMAGE_TABLE_MODEL") or DEFAULT_MODEL
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install anthropic") from e
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY is not set")
    data = Path(path).read_bytes()
    suffix = str(path).lower().rsplit(".", 1)[-1]
    media = {"png": "image/png", "webp": "image/webp", "gif": "image/gif"}.get(suffix, "image/jpeg")
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=model, max_tokens=MAX_TOKENS,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media, "data": base64.b64encode(data).decode()}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    if msg.stop_reason == "refusal":
        details = getattr(msg, "stop_details", None)
        raise RuntimeError(f"{path}: the model declined to read the image ({getattr(details, 'category', None) or 'no category'})")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError(f"{path}: the transcription hit the {MAX_TOKENS}-token cap and is incomplete")
    text = "".join(getattr(b, "text", "") for b in msg.content)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise RuntimeError(f"{path}: no JSON object in the model's reply")
    return json.loads(text[start:end + 1])


def to_schema_tables(transcribed: dict) -> list[dict]:
    """Transcribed tables -> the schema's thrust tables (voltage, prop size and the points that carry a thrust)."""
    from .normalise import prop_size

    out = []
    for t in transcribed.get("tables", []):
        ps = prop_size(str(t.get("prop", "")))
        if ps is None or not t.get("voltage_v"):
            continue
        pts = [p for p in t.get("points", []) if p.get("thrust_g")]
        if pts:
            table = {"voltage_v": float(t["voltage_v"]), "prop_diameter_in": ps[0], "prop_pitch_in": ps[1], "prop_blades": ps[2], "points": pts}
            if t.get("motor"):
                table["motor"] = str(t["motor"])
            out.append(table)
    return out


def specs_to_raw(transcribed: dict) -> dict[str, str]:
    """The transcribed spec block as the 'Key: value' strings the normaliser reads (`normalise_record`); unknown keys pass through."""
    raw: dict[str, str] = {}
    for k, v in (transcribed.get("specs") or {}).items():
        if v in (None, ""):
            continue
        syn, unit = SPEC_KEYS.get(k, (k, ""))
        raw[syn] = f"{v}{unit}"
    return raw
