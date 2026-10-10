"""Builds: run the engine, persist every run, read runs back, re-evaluate with swapped parts (API-003, 004, 005, 015, 016)."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import BuildRepo
from rotorforge_engine.schema import Build, Refusal, RequirementSet

from ..deps import get_session
from ..schemas import ReevaluateIn
from ..util import respond

router = APIRouter(prefix="/api", tags=["build"])


async def persist(request: Request, session: AsyncSession, req: RequirementSet, result: Build | Refusal) -> None:
    """Every run with a run id is stored (an inputs refusal has none: nothing was computed)."""
    if result.run is None:
        return
    await BuildRepo(session).save(result.run.run_id, req.model_dump(mode="json"), result.model_dump(mode="json"),
                                  policy_id=request.app.state.policy_row_id, catalogue_hash=result.run.catalogue_hash,
                                  owner=request.headers.get("X-User"))
    await session.commit()


@router.post("/build")
async def post_build(req: RequirementSet, request: Request, alternatives: int | None = None, max_candidates: int | None = None,
                     session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """Build or Refusal for a RequirementSet; `alternatives` and `max_candidates` are the engine's knobs (ENG-107)."""
    eng = request.app.state.engine
    result = await asyncio.to_thread(eng.build, req, alternatives, max_candidates)
    await persist(request, session, req, result)
    return respond(result)


@router.post("/feasibility")
async def post_feasibility(req: RequirementSet, request: Request) -> JSONResponse:
    """The envelope for partial inputs (Mode 2 and Mode 3)."""
    env = await asyncio.to_thread(request.app.state.engine.feasibility, req)
    return respond(env)


@router.get("/builds")
async def list_builds(limit: int = 50, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    rows = await BuildRepo(session).list(limit=limit)
    return respond([{"run_id": r.run_id, "created_at": r.created_at.isoformat() if r.created_at else None, "ok": bool(r.result.get("ok")),
                     "layout": r.result.get("layout"), "constraint": r.result.get("constraint"), "owner": r.owner} for r in rows])


@router.get("/builds/{run_id}")
async def get_build(run_id: str, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    row = await BuildRepo(session).get(run_id)
    if row is None:
        raise HTTPException(404, f"no run {run_id}")
    out = dict(row.result)
    if getattr(row, "requirement", None) and "requirement" not in out:  # a stored refusal carries no requirement; the page needs it to offer "re-run under <profile>"
        out["requirement"] = row.requirement
    return respond(out)


@router.post("/reevaluate")
async def post_reevaluate(body: ReevaluateIn, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """Swap parts by role on a stored build and recompute without a search (ENG-123)."""
    row = await BuildRepo(session).get(body.run_id)
    if row is None:
        raise HTTPException(404, f"no run {body.run_id}")
    stored = BuildRepo.result_model(row)
    if not isinstance(stored, Build):
        raise HTTPException(409, "that run is a refusal; there is no build to re-evaluate")
    req = BuildRepo.requirement_model(row)
    try:
        result = await asyncio.to_thread(request.app.state.engine.reevaluate, stored, body.swaps, req)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    await persist(request, session, req, result)
    return respond(result)
