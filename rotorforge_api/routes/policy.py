"""Policy: read, edit with versioning, history, the margins panel data, margin presets (API-007, API-016)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import DEFAULT_POLICY_NAME, MarginPresetRepo, PolicyRepo
from rotorforge_engine import Engine, Policy

from ..deps import get_session
from ..schemas import MarginPresetIn, PolicyPut
from ..util import respond

router = APIRouter(prefix="/api", tags=["policy"])


def _policy_payload(p: Policy) -> dict:
    return {"version": p.version, "hash": p.hash(), "changelog": p.changelog, "values": p.model_dump(mode="json"), "describe": p.describe()}


@router.get("/policy")
async def get_policy(request: Request) -> JSONResponse:
    return respond(_policy_payload(request.app.state.policy))


@router.put("/policy")
async def put_policy(body: PolicyPut, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """Apply changed values; a new version is stored and the engine uses it on the next build. 409 on a stale editor."""
    st = request.app.state
    current: Policy = st.policy
    if body.expected_version is not None and body.expected_version != current.version:
        raise HTTPException(409, f"policy moved to version {current.version}; reload and edit again")
    merged = current.model_dump()
    merged.update({k: v for k, v in body.policy.items() if k not in ("version", "changelog")})
    try:
        new = Policy.model_validate(merged)
    except ValidationError as e:
        raise HTTPException(422, e.errors()) from e
    diff = current.diff(new)
    if not diff:
        return respond(_policy_payload(current))
    new = new.bump(body.change or ("changed " + ", ".join(sorted(diff))), who=body.who)
    row = await PolicyRepo(session).save(new, created_by=body.who)
    await session.commit()
    st.policy = new
    st.policy_row_id = row.id
    st.engine = Engine(st.cat, new)
    return respond(_policy_payload(new))


@router.get("/policy/history")
async def policy_history(session: AsyncSession = Depends(get_session)) -> JSONResponse:
    rows = await PolicyRepo(session).history(DEFAULT_POLICY_NAME)
    return respond([{"id": r.id, "version": r.version, "created_at": r.created_at.isoformat() if r.created_at else None, "created_by": r.created_by,
                     "hash": PolicyRepo.load(r).hash(), "changelog_tail": (r.values.get("changelog") or [])[-1:]} for r in rows])


@router.get("/policy/margins")
async def policy_margins(request: Request) -> JSONResponse:
    """What the Margins panel renders: the three profiles, every adjustable value with its default, range and meaning."""
    p: Policy = request.app.state.policy
    meanings = {d["name"]: d["meaning"] for d in p.describe()}
    adjustable = []
    for k in p.user_adjustable:
        lo_hi = p.override_limits.get(k)
        adjustable.append({"key": k, "default": getattr(p, k), "min": lo_hi[0] if lo_hi else None, "max": lo_hi[1] if lo_hi else None,
                           "choices": ["nominal", "full"] if k == "twr_at_voltage" else None, "meaning": meanings.get(k)})
    return respond({"profiles": {name: p.profile_values(name) for name in p.margin_profiles}, "profile_meanings": {
        "conservative": "the policy defaults: margins for a recoverable aircraft flown near people",
        "standard": "a careful builder's margins for a recoverable aircraft",
        "minimal": "expendable one-way missions, test platforms, cost-driven designs; the aircraft keeps little authority in reserve"},
        "user_adjustable": adjustable, "hard_floor_twr": 1.15})


@router.get("/margin-presets")
async def list_presets(request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    owner = request.headers.get("X-User")
    rows = await MarginPresetRepo(session).list(owner)
    return respond([{"name": r.name, "profile": r.profile, "overrides": r.overrides or {}, "owner": r.owner} for r in rows])


@router.post("/margin-presets")
async def save_preset(body: MarginPresetIn, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    try:
        request.app.state.policy.effective(body.profile, body.overrides)  # validated like a build would
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    owner = body.owner or request.headers.get("X-User")
    r = await MarginPresetRepo(session).save(owner, body.name, body.profile, body.overrides)
    await session.commit()
    return respond({"name": r.name, "profile": r.profile, "overrides": r.overrides or {}, "owner": r.owner, "fields": MarginPresetRepo.apply(r)}, 201)


@router.delete("/margin-presets/{name}")
async def delete_preset(name: str, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    ok = await MarginPresetRepo(session).delete(request.headers.get("X-User"), name)
    await session.commit()
    if not ok:
        raise HTTPException(404, f"no preset {name}")
    return respond({"deleted": name})
