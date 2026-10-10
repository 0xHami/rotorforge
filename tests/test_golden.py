"""TST-006: golden-file regression. Every acceptance scenario's result summary is stored under tests/golden/; a run that changes
any of them fails with the diff. Approval is explicit: `pytest tests/test_golden.py --update-golden` rewrites the files, and the
change shows in the commit. The summaries hold class-level numbers (parts, masses, times, costs), not run ids or hashes."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from rotorforge_engine import RequirementSet
from rotorforge_engine.schema import Build, Refusal

GOLDEN = Path(__file__).parent / "golden"

SCENARIOS: dict[str, dict] = {
    "3_inch_trainer": {"control_system": "radio_fpv", "prop_size_in": 3, "wind": "calm"},
    "5_inch_trainer_cheapest": {"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm", "objective": "cheap"},
    "7_inch_long_range_10km": {"control_system": "radio_fpv", "prop_size_in": 7, "range_km": 10, "wind": "calm"},
    "fibre_human_3kg_10km": {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"},
    "fibre_ai_ground_3kg_10km": {"control_system": "fibre_ai_ground", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"},
    "autonomous_no_payload_1km_15min": {"control_system": "autonomous_onboard", "endurance_min": 15, "range_km": 1, "wind": "calm"},
    "autonomous_2kg_12km": {"control_system": "autonomous_onboard", "payload_kg": 2, "range_km": 12, "wind": "calm"},
    "refused_fibre_5kg_15km": {"control_system": "fibre_human", "payload_kg": 5, "range_km": 15, "fibre_length_km": 15, "wind": "moderate"},
    "refused_3_inch_1kg": {"control_system": "radio_fpv", "prop_size_in": 3, "payload_kg": 1, "wind": "calm"},
    "refused_budget_800": {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate", "budget_usd": 800},
}


def summarise(result: Build | Refusal) -> dict:
    if isinstance(result, Refusal):
        return {"ok": False, "constraint": result.constraint, "asked": result.asked, "possible": result.possible, "what_to_relax": result.what_to_relax,
                "passes_under_profile": result.passes_under_profile,
                "nearest": None if result.nearest_feasible is None else {"layout": result.nearest_feasible.layout, "prop_in": result.nearest_feasible.prop_in, "cells": result.nearest_feasible.cells}}
    p = result.performance
    return {"ok": True, "layout": result.layout, "firmware": result.firmware, "parts": {pt.role: pt.component_id for pt in result.parts},
            "prop_in": p.prop_in, "cells": p.cells, "rotors": p.rotors, "auw_g": round(p.auw_g, 1), "hover_min": round(p.hover_min, 2), "range_km": round(p.range_km, 2),
            "cruise_speed_kmh": p.cruise_speed_kmh, "twr_derated": round(p.twr_derated, 3), "climb_rate_ms": round(min(p.climb_rate_ms, 40), 2), "landing_cell_v": round(p.landing_cell_v, 3),
            "cost_aircraft_usd": round(result.cost_aircraft_usd, 2), "cost_ground_kit_usd": round(result.cost_ground_kit_usd, 2), "confidence": round(result.confidence.score, 3),
            "proof_states": {x.interface: x.state.value for x in result.proofs}, "warnings": len(result.warnings)}


def _diff(a: dict, b: dict, prefix: str = "") -> list[str]:
    out: list[str] = []
    for k in sorted(set(a) | set(b)):
        va, vb = a.get(k, "<missing>"), b.get(k, "<missing>")
        if isinstance(va, dict) and isinstance(vb, dict):
            out += _diff(va, vb, f"{prefix}{k}.")
        elif va != vb:
            out.append(f"{prefix}{k}: golden {va!r} -> now {vb!r}")
    return out


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_golden_result_is_unchanged(engine, request, name):
    result = engine.build(RequirementSet(**SCENARIOS[name]))
    now = summarise(result)
    path = GOLDEN / f"{name}.json"
    if request.config.getoption("--update-golden"):
        GOLDEN.mkdir(exist_ok=True)
        path.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n")
        return
    assert path.exists(), f"no golden file for {name}; run `pytest tests/test_golden.py --update-golden` to record it"
    golden = json.loads(path.read_text())
    diff = _diff(golden, now)
    assert not diff, f"{name} changed:\n  " + "\n  ".join(diff) + "\n(approve with `pytest tests/test_golden.py --update-golden` and commit the file)"
