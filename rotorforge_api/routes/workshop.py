"""The workshop parts picker over HTTP (WSH-013): POST /api/workshop with stored runs and the workshop variables -> the list."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import BuildRepo
from rotorforge_engine.outputs.workshop import workshop
from rotorforge_engine.schema import Build

from ..deps import get_session
from ..util import respond

router = APIRouter(prefix="/api/workshop", tags=["workshop"])


class WorkshopIn(BaseModel):
    run_ids: list[str] = Field(..., min_length=1, description="Stored builds the shop must be able to build and maintain.")
    quantity: int | None = Field(None, ge=1, description="Aircraft per build; defaults to each requirement's own quantity.")
    technicians: int = Field(1, ge=1)
    throughput_per_week: float | None = Field(None, gt=0)
    in_house_parts: bool = False
    charge_time_min: float = Field(60.0, gt=0)


@router.post("")
async def post_workshop(body: WorkshopIn, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    repo = BuildRepo(session)
    builds = []
    for rid in body.run_ids:
        row = await repo.get(rid)
        if row is None:
            raise HTTPException(404, f"no run {rid}")
        result = BuildRepo.result_model(row)
        if not isinstance(result, Build):
            raise HTTPException(409, f"run {rid} is a refusal; a workshop needs builds")
        builds.append((result, BuildRepo.requirement_model(row)))
    ws = await asyncio.to_thread(workshop, builds, request.app.state.policy, request.app.state.cat, body.quantity, body.technicians, body.throughput_per_week,
                                 body.in_house_parts, body.charge_time_min)
    out = ws.as_dict()
    out["run_ids"] = body.run_ids
    return respond(out)
