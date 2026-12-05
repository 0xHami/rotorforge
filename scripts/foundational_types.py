"""The 21 foundational types (Rotorforge_Reference_Drone_Types.pdf) on the sourced catalogue: each type's profile
(catalog_data/profiles/tNN-*.json) through the engine, with its workshop list.

    python scripts/foundational_types.py [--only 3,5] [--json FILE] [--workers N]

Prints one line per type (the build's figures and how many of the service's outputs were made of it, or the refusal with what was
asked and what is possible) and how many build at the confidence their profile asks. `--json` writes every result in full. `tests/test_foundational_types.py` reads the same
functions, so the table printed here is what the test proves.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROFILE_FILE = re.compile(r"^t(\d{2})-.+\.json$")


def type_profiles(root: Path = ROOT) -> list[dict]:
    """The type profiles in number order: {"n", "name", "requirement"} from catalog_data/profiles/tNN-*.json."""
    out = []
    for f in sorted((root / "catalog_data" / "profiles").glob("t*.json")):
        m = PROFILE_FILE.match(f.name)
        if not m:
            continue
        data = json.loads(f.read_text())
        out.append({"n": int(m.group(1)), "name": str(data["name"]), "requirement": dict(data["requirement"])})
    return out


def service_outputs(build, req, cat, pol) -> dict[str, str]:
    """Every output the service gives of a build, made as its routes make them (`rotorforge_api/routes/outputs.py`): the parts list,
    the firmware sets with the bench steps, the wiring list and its drawing, the guide in Markdown and HTML, the placement drawings,
    the 3D scene and its page, the printed parts and the explanation. Each is 'ok' or the error it raised: a crash is a finding."""
    from rotorforge_engine.outputs import (
        SparesPolicy,
        ardupilot_params,
        bench_steps,
        betaflight_cli,
        bom,
        explain_build,
        firmware_params,
        guide_html,
        guide_markdown,
        html_page,
        placement,
        placement_svg,
        planned_parts,
        scene_from_build,
        wiring,
        wiring_svg,
    )

    makers = {
        "parts list": lambda: bom(build, req.quantity, SparesPolicy(sorties_per_day=req.sorties_per_day)),
        "firmware": lambda: (firmware_params(build, req, cat, pol), ardupilot_params(build, req, cat, pol), betaflight_cli(build, req, cat, pol), bench_steps(build, req)),
        "wiring": lambda: wiring_svg(wiring(build, req, pol, cat)),
        "guide": lambda: guide_html(guide_markdown(build, req, pol, cat, req.quantity)),
        "placement": lambda: [placement_svg(placement(build, req, cat, pol), view) for view in ("top", "side")],
        "visual": lambda: html_page(scene_from_build(build, req, cat, pol)),
        "printed parts": lambda: [s.as_dict() for s in planned_parts(build, req, cat, pol)],
        "explanation": lambda: explain_build(build),
    }
    out: dict[str, str] = {}
    for name, make in makers.items():
        try:
            out[name] = "ok" if make() else "empty"
        except Exception as e:
            out[name] = f"{type(e).__name__}: {e}"
    return out


def build_type(profile: dict, root: str = str(ROOT)) -> dict:
    """One type built on the sourced catalogue with the saved policy: the build's figures, parts, workshop list and service outputs
    (`service_outputs`), or the refusal with its numbers. A crash is returned as a result (kind 'crash'), never raised: it is a
    finding."""
    from rotorforge_engine import Catalogue, Engine, Policy, RequirementSet
    from rotorforge_engine.outputs.workshop import workshop
    from rotorforge_engine.schema import Build, ProofState

    base = Path(root)
    out: dict = {"n": profile["n"], "name": profile["name"], "requirement": profile["requirement"]}
    t0 = time.time()
    try:
        cat = Catalogue.load_dir(str(base / "catalog_data" / "sourced"), allow_unsourced=False)
        pol = Policy.load(str(base / "catalog_data" / "policy" / "default.json"))
        req = RequirementSet(**profile["requirement"])
        result = Engine(cat, pol).build(req)
    except Exception as e:
        import traceback

        out.update(kind="crash", error=f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-2000:], seconds=round(time.time() - t0, 1))
        return out
    out["seconds"] = round(time.time() - t0, 1)
    if not isinstance(result, Build):
        near = result.nearest_feasible
        out.update(kind="refusal", constraint=result.constraint, asked=str(result.asked), possible=str(result.possible), reason=result.reason,
                   what_to_relax=[str(x) for x in result.what_to_relax],
                   nearest=None if near is None else {"layout": near.layout, "prop_in": near.prop_in, "cells": near.cells, "auw_g": round(near.auw_g),
                                                      "hover_min": round(near.hover_min, 1), "range_km": round(near.range_km, 2), "confidence": near.confidence})
        return out
    p = result.performance
    ws = workshop([(result, req)], pol, cat, quantity=req.quantity, technicians=req.technicians)
    states: dict[str, int] = {}
    for proof in result.proofs:
        states[proof.state.value] = states.get(proof.state.value, 0) + 1
    out.update(
        kind="build", layout=str(result.layout), rotors=p.rotors, prop_in=p.prop_in, cells=p.cells, packs_series=p.packs_series, auw_g=round(p.auw_g),
        hover_min=round(p.hover_min, 1), range_km=round(p.range_km, 2), twr=round(p.twr_derated, 2), confidence=result.confidence.score, tethered=p.tethered,
        confidence_by_check=result.confidence.pass_fraction_by_check, firmware=result.firmware,
        parts=[{"role": x.role, "name": x.name, "quantity": x.quantity, "priced": x.unit_price_usd is not None, "component_id": x.component_id} for x in result.parts],
        proofs=states, unverified=[x.interface for x in result.proofs if x.state == ProofState.UNVERIFIED],
        failed=[x.interface for x in result.proofs if x.state == ProofState.FAIL], warnings=list(result.warnings),
        cost_aircraft_usd=result.cost_aircraft_usd, unpriced_parts=len(result.unpriced_parts),
        frame_is_specification=bool(result.selection and result.selection.get("frame_spec")),
        workshop={"lines": ws.totals["lines"], "priced": sum(1 for line in ws.lines if line.line_usd is not None), "usd": ws.totals["usd"],
                  "must": sum(1 for line in ws.lines if line.priority == "must"),
                  "must_unpriced": [f"{line.name} ({line.spec})" for line in ws.lines if line.line_usd is None and line.priority == "must" and line.subtype != "service"]},
        outputs=service_outputs(result, req, cat, pol))
    return out


def run(profiles: list[dict], workers: int = 3) -> list[dict]:
    """Every profile built, `workers` at a time, in the profiles' order."""
    if workers <= 1:
        return [build_type(p) for p in profiles]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(build_type, profiles))


def floor_of(result: dict) -> float:
    """The confidence the type's profile asks: its `confidence_refuse_below` override, else 0."""
    return float((result["requirement"].get("margin_overrides") or {}).get("confidence_refuse_below", 0.0))


def line(result: dict) -> str:
    """One type in one line."""
    head = f"{result['n']:02d} {result['name'].split(': ', 1)[-1]}"
    if result["kind"] == "build":
        w = result["workshop"]
        series = f" ({result['packs_series']} batteries in series)" if result["packs_series"] > 1 else ""
        flight = (f"on ground power, {result['hover_min']:g} min of reserve on the pack" if result.get("tethered")
                  else f"hover {result['hover_min']:g} min, range {result['range_km']:g} km")
        made = result.get("outputs") or {}
        failed = [name for name, state in made.items() if state != "ok"]
        outputs = f", outputs {len(made) - len(failed)} of {len(made)}" + (f" (failed: {', '.join(failed)})" if failed else "")
        return (f"{head}: built. {result['layout']}, {result['prop_in']:g} in, {result['cells']}S{series}, {result['auw_g'] / 1000:.2f} kg, {flight}, "
                f"confidence {result['confidence'] * 100:.1f} %, "
                f"{result['proofs'].get('unverified', 0)} proofs unverified, workshop {w['lines']} lines ({w['priced']} priced){outputs}, {result['seconds']:g} s")
    if result["kind"] == "refusal":
        return f"{head}: refused on {result['constraint']}. Asked: {result['asked']}. Possible: {result['possible']}. {result['seconds']:g} s"
    return f"{head}: crashed. {result['error']}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", help="type numbers, comma separated")
    ap.add_argument("--json", help="write the full results to this file")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args(argv)
    only = {int(x) for x in a.only.split(",")} if a.only else None
    profiles = [p for p in type_profiles() if only is None or p["n"] in only]
    results = run(profiles, a.workers)
    for r in results:
        sys.stdout.write(line(r) + "\n")
    built = [r for r in results if r["kind"] == "build"]
    at_floor = [r for r in built if r["confidence"] >= floor_of(r)]
    sys.stdout.write(f"{len(built)} of {len(results)} types build; {len(at_floor)} at the confidence their profile asks\n")
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1, default=str) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
