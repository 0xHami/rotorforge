"""Outputs of a stored build (API-009 and the 10_OUTPUTS items): BOM, firmware, wiring (+ SVG), guide (md, html, pdf), visual
(json, html, glb), placement drawings (svg), printed parts (specs, STEP, STL), explanation."""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import BuildRepo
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
    scene_to_glb,
    wiring,
    wiring_svg,
)
from rotorforge_engine.schema import Build, RequirementSet
from rotorforge_llm import explain_with_llm

from ..deps import get_session
from ..util import respond

router = APIRouter(prefix="/api/builds", tags=["outputs"])


async def _load(run_id: str, session: AsyncSession) -> tuple[Build, RequirementSet]:
    row = await BuildRepo(session).get(run_id)
    if row is None:
        raise HTTPException(404, f"no run {run_id}")
    result = BuildRepo.result_model(row)
    if not isinstance(result, Build):
        raise HTTPException(409, "that run is a refusal; it has no outputs")
    return result, BuildRepo.requirement_model(row)


def _scene(request: Request, b: Build, req: RequirementSet) -> dict:
    s = request.app.state.settings
    return scene_from_build(b, req, request.app.state.cat, request.app.state.policy, models_dir=s.path(s.models_dir))


@router.get("/{run_id}/bom")
async def get_bom(run_id: str, quantity: int = 1, prop_sets: float = 0.0, extra_packs: int = 0, sorties_per_day: int = 1, charge_time_min: float = 60.0,
                  session: AsyncSession = Depends(get_session)) -> JSONResponse:
    b, _ = await _load(run_id, session)
    lines, totals = bom(b, quantity, SparesPolicy(prop_sets_per_aircraft=prop_sets, extra_packs_per_aircraft=extra_packs, sorties_per_day=sorties_per_day, charge_time_min=charge_time_min))
    return respond({"lines": [l.__dict__ for l in lines], "totals": totals})


@router.get("/{run_id}/firmware")
async def get_firmware(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """The parameter set for the build's firmware (ArduPilot, PX4 or Betaflight, OUT-021/022) plus every set for comparison."""
    b, req = await _load(run_id, session)
    cat, policy = request.app.state.cat, request.app.state.policy
    out = firmware_params(b, req, cat, policy)
    out.update({"ardupilot": ardupilot_params(b, req, cat, policy), "betaflight": betaflight_cli(b, req, cat, policy), "bench_steps": bench_steps(b, req)})
    return respond(out)


@router.get("/{run_id}/wiring")
async def get_wiring(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    b, req = await _load(run_id, session)
    return respond([w.__dict__ for w in wiring(b, req, request.app.state.policy, request.app.state.cat)])


@router.get("/{run_id}/wiring.svg")
async def get_wiring_svg(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> Response:
    b, req = await _load(run_id, session)
    return Response(wiring_svg(wiring(b, req, request.app.state.policy, request.app.state.cat)), media_type="image/svg+xml")


@router.get("/{run_id}/guide")
async def get_guide(run_id: str, request: Request, format: str = "md", quantity: int = 1, session: AsyncSession = Depends(get_session)):
    b, req = await _load(run_id, session)
    md = guide_markdown(b, req, request.app.state.policy, request.app.state.cat, quantity)
    if format == "html":
        return HTMLResponse(guide_html(md))
    if format == "pdf":
        from ..pdf import guide_pdf

        data = await asyncio.to_thread(guide_pdf, md)
        return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="rotorforge-guide-{run_id}.pdf"'})
    return PlainTextResponse(md, media_type="text/markdown")


@router.get("/{run_id}/placement.svg")
async def get_placement_svg(run_id: str, request: Request, view: str = "top", session: AsyncSession = Depends(get_session)) -> Response:
    """Top or side view with dimensions and the CG inside its envelope (OUT-013)."""
    b, req = await _load(run_id, session)
    if view not in ("top", "side"):
        raise HTTPException(422, "view is 'top' or 'side'")
    pl = placement(b, req, request.app.state.cat, request.app.state.policy)
    return Response(placement_svg(pl, view), media_type="image/svg+xml")


@router.get("/{run_id}/visual.json")
async def get_visual_json(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    b, req = await _load(run_id, session)
    return respond(_scene(request, b, req))


@router.get("/{run_id}/visual.html")
async def get_visual_html(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    b, req = await _load(run_id, session)
    return HTMLResponse(html_page(_scene(request, b, req)))


@router.get("/{run_id}/visual.glb")
async def get_visual_glb(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> Response:
    """The scene as binary glTF (OUT-017); 501 when trimesh is not installed."""
    b, req = await _load(run_id, session)
    try:
        data = await asyncio.to_thread(scene_to_glb, _scene(request, b, req))
    except RuntimeError as e:
        raise HTTPException(501, str(e)) from e
    return Response(data, media_type="model/gltf-binary", headers={"Content-Disposition": f'attachment; filename="rotorforge-{run_id}.glb"'})


@router.get("/{run_id}/cad")
async def get_cad(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """The printed and machined parts this build needs, with dimensions, their sources and print settings (OUT-018/019)."""
    b, req = await _load(run_id, session)
    specs = planned_parts(b, req, request.app.state.cat, request.app.state.policy)
    return respond({"parts": [s.as_dict() for s in specs], "formats": ["step", "stl"]})


@router.get("/{run_id}/cad/{name}")
async def get_cad_file(run_id: str, name: str, request: Request, session: AsyncSession = Depends(get_session)) -> Response:
    """`<kind>.step` or `<kind>.stl` generated with CadQuery (501 when it is not installed)."""
    b, req = await _load(run_id, session)
    if "." not in name:
        raise HTTPException(404, "ask for <part>.step or <part>.stl")
    kind, ext = name.rsplit(".", 1)
    if ext not in ("step", "stl"):
        raise HTTPException(404, "formats: step, stl")
    spec = next((s for s in planned_parts(b, req, request.app.state.cat, request.app.state.policy) if s.kind == kind), None)
    if spec is None:
        raise HTTPException(404, f"this build has no part {kind!r}")
    from rotorforge_engine.outputs.cad import export_part

    def run() -> bytes:
        with tempfile.TemporaryDirectory() as d:
            info = export_part(spec, d)
            return Path(info[ext]).read_bytes()

    try:
        data = await asyncio.to_thread(run)
    except RuntimeError as e:
        raise HTTPException(501, str(e)) from e
    media = "application/step" if ext == "step" else "model/stl"
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{kind}.{ext}"'})


@router.get("/{run_id}/explain")
async def get_explain(run_id: str, request: Request, llm: bool = False, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """The explanation: the deterministic template, or the model's text when `llm=true` and a provider is configured and the
    text passed validation (every number in the input, four to eight sentences); otherwise the template with the reason (LLM-007)."""
    b, _ = await _load(run_id, session)
    client = getattr(request.app.state, "llm_client", None) if llm else None
    if not llm:
        return respond({"text": explain_build(b), "source": "template", "note": None, "warnings": [], "provider": None})
    text, source, warnings = await asyncio.to_thread(explain_with_llm, b, client)
    note = None if client is not None else "LLM explanations are off (no provider: set LLM_ENABLED=true with ANTHROPIC_API_KEY, or LLM_PROVIDER=fake); this is the deterministic template"
    return respond({"text": text, "source": source, "note": note, "warnings": warnings, "provider": client.model if client is not None else None})
