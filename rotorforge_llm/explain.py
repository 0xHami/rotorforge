"""LLM explanation of a build (LLM-007): structured input, numbers echoed verbatim, validated, template fallback.

The model receives the deterministic template text and the numbers behind it as JSON and is asked for four to eight
sentences in the same register. The output is accepted only if every number in it is in the input and the sentence
count is within bounds; otherwise the template is returned and the reason recorded. With the model off, the template
is the answer.
"""
from __future__ import annotations

import json
import re
from typing import Any

from rotorforge_engine.outputs import explain_build, explain_confidence, explain_refusal
from rotorforge_engine.schema import Build, Refusal

from .client import LLMClient
from .intake import load_prompt
from .validate import collect_numbers, is_allowed, numbers_in

MIN_SENTENCES, MAX_SENTENCES = 4, 8


def explanation_input(result: Build | Refusal) -> dict[str, Any]:
    """What the model is given: the template and the structured numbers it must not depart from."""
    if isinstance(result, Refusal):
        return {"kind": "refusal", "template": explain_refusal(result), "constraint": result.constraint, "asked": result.asked, "possible": result.possible,
                "reason": result.reason, "what_to_relax": result.what_to_relax, "passes_under_profile": result.passes_under_profile}
    p = result.performance
    return {"kind": "build", "template": explain_build(result), "confidence_template": explain_confidence(result),
            "layout": result.layout, "prop_in": p.prop_in, "cells": p.cells, "auw_kg": round(p.auw_g / 1000, 2), "cargo_kg": round(p.cargo_g / 1000, 2),
            "hover_min": round(p.hover_min), "hover_current_a": round(p.hover_current_a, 1), "hover_throttle_pct": round(p.hover_throttle_fraction * 100),
            "cruise_speed_kmh": p.cruise_speed_kmh, "range_km": round(p.range_km, 1), "twr_derated": round(p.twr_derated, 2), "twr_published": round(p.twr_published, 2),
            "climb_rate_ms": round(min(p.climb_rate_ms, 30)), "landing_cell_v": round(p.landing_cell_v, 2), "cost_aircraft_usd": round(result.cost_aircraft_usd) if result.cost_aircraft_usd is not None else "unpriced",
            "parts_without_a_price": len(result.unpriced_parts),
            "cost_ground_kit_usd": round(result.cost_ground_kit_usd) if result.cost_ground_kit_usd is not None else "unpriced", "confidence_pct": round(result.confidence.score * 100),
            "proofs_attention": [{"interface": x.interface, "state": x.state.value, "result": x.result} for x in result.proofs if x.state.value != "ok"],
            "dominant_inputs": result.confidence.dominant_inputs, "margins_differ": result.margins.differs() if result.margins else {}}


def sentence_count(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()])


def explain_with_llm(result: Build | Refusal, client: LLMClient | None) -> tuple[str, str, list[str]]:
    """(text, source, warnings): source is 'llm' when the model's text passed validation, else 'template'."""
    data = explanation_input(result)
    template = data["template"]
    if client is None:
        return template, "template", ["LLM off: deterministic template"]
    try:
        reply = client.create(load_prompt("explain"), [{"role": "user", "content": json.dumps(data, default=str)}], tools=[], max_tokens=700)
    except Exception as e:
        return template, "template", [f"LLM call failed, template used: {e}"]
    text = reply.text.strip()
    pool = collect_numbers(data)
    bad = [lit for lit, v in numbers_in(text) if not is_allowed(lit, v, pool)]
    if bad:
        return template, "template", ["LLM text rejected: numbers not in the input: " + ", ".join(bad)]
    n = sentence_count(text)
    if not text or n < MIN_SENTENCES or n > MAX_SENTENCES:
        return template, "template", [f"LLM text rejected: {n} sentences (need {MIN_SENTENCES}-{MAX_SENTENCES})"]
    return text, getattr(client, "model", "llm"), []
