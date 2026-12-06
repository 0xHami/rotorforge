"""Mode 1 profiles: saved RequirementSets, seeded with the six reference aircraft and the 21 foundational types (API-008). A seeded
profile carries what the engine answers to it and who checked it (`verification`, from the design library, API-018)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import ProfileRepo

from ..deps import get_session
from ..schemas import ProfileIn
from ..util import respond
from .designs import profile_verification

router = APIRouter(prefix="/api", tags=["profiles"])


def _row(r, request: Request) -> dict:
    """A profile as the picker reads it. A shared profile whose request is the one the library verified carries its verification;
    a user's own profile, or a shared one edited since, carries None."""
    return {"id": r.id, "name": r.name, "requirement": r.requirement, "owner": r.owner,
            "verification": profile_verification(request, r.name, r.requirement) if r.owner is None else None}


@router.get("/profiles")
async def list_profiles(request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    rows = await ProfileRepo(session).list(request.headers.get("X-User"), include_shared=True)
    return respond([_row(r, request) for r in rows])


@router.get("/profiles/{name}")
async def get_profile(name: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    repo = ProfileRepo(session)
    row = await repo.get(name, request.headers.get("X-User")) or await repo.get(name, None)
    if row is None:
        raise HTTPException(404, f"no profile {name}")
    return respond(_row(row, request))


@router.post("/profiles")
async def save_profile(body: ProfileIn, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    try:
        row = await ProfileRepo(session).save(body.name, body.requirement, body.owner or request.headers.get("X-User"))
    except ValidationError as e:
        raise HTTPException(422, e.errors()) from e
    await session.commit()
    return respond(_row(row, request), 201)


@router.delete("/profiles/{name}")
async def delete_profile(name: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    owner = request.headers.get("X-User")
    if not owner:
        raise HTTPException(404, "shared profiles cannot be deleted through the API; send X-User to delete your own")
    repo = ProfileRepo(session)
    row = await repo.get(name, owner)
    if row is None:
        raise HTTPException(404, f"no profile {name} for user {owner}")
    await session.delete(row)
    await session.commit()
    return respond({"deleted": name})
