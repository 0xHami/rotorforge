"""Outputs of a stored build: BOM, firmware, wiring, guide, visual, explanation (API-009)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import BuildRepo
from rotorforge_engine.outputs import (SparesPolicy, ardupilot_params, bench_steps, betaflight_cli, bom, explain_build, guide_html,
                                       guide_markdown, html_page, scene_from_build, wiring)
from rotorforge_engine.schema import Build, RequirementSet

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


@router.get("/{run_id}/bom")
async def get_bom(run_id: str, quantity: int = 1, prop_sets: float = 0.0, extra_packs: int = 0, sorties_per_day: int = 1, charge_time_min: float = 60.0,
                  session: AsyncSession = Depends(get_session)) -> JSONResponse:
    b, _ = await _load(run_id, session)
    lines, totals = bom(b, quantity, SparesPolicy(prop_sets_per_aircraft=prop_sets, extra_packs_per_aircraft=extra_packs, sorties_per_day=sorties_per_day, charge_time_min=charge_time_min))
    return respond({"lines": [l.__dict__ for l in lines], "totals": totals})


@router.get("/{run_id}/firmware")
async def get_firmware(run_id: str, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    b, req = await _load(run_id, session)
    return respond({"firmware": b.firmware, "ardupilot": ardupilot_params(b, req), "betaflight": betaflight_cli(b, req), "bench_steps": bench_steps(b, req)})


@router.get("/{run_id}/wiring")
async def get_wiring(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    b, req = await _load(run_id, session)
    return respond([w.__dict__ for w in wiring(b, req, request.app.state.policy, request.app.state.cat)])


@router.get("/{run_id}/guide")
async def get_guide(run_id: str, request: Request, format: str = "md", quantity: int = 1, session: AsyncSession = Depends(get_session)):
    b, req = await _load(run_id, session)
    md = guide_markdown(b, req, request.app.state.policy, request.app.state.cat, quantity)
    if format == "html":
        return HTMLResponse(guide_html(md))
    return PlainTextResponse(md, media_type="text/markdown")


@router.get("/{run_id}/visual.json")
async def get_visual_json(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    b, req = await _load(run_id, session)
    return respond(scene_from_build(b, req, request.app.state.cat))


@router.get("/{run_id}/visual.html")
async def get_visual_html(run_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    b, req = await _load(run_id, session)
    return HTMLResponse(html_page(scene_from_build(b, req, request.app.state.cat)))


@router.get("/{run_id}/explain")
async def get_explain(run_id: str, request: Request, llm: bool = False, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    b, _ = await _load(run_id, session)
    note = None
    if llm and not request.app.state.settings.llm_enabled:
        note = "LLM explanations are disabled (LLM_ENABLED=false); this is the deterministic template"
    return respond({"text": explain_build(b), "source": "template", "note": note})
