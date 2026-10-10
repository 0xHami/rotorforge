"""Ingestion queue over HTTP: upload candidates, list held ones, promote (API-011)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import CandidateRepo, ComponentRepo, SourceRepo
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Source, parse_component

from ..deps import get_session
from ..util import respond

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.post("/candidates")
async def upload_candidates(request: Request, payload: Any = Body(...), session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """A list of candidate component dicts, or {"source": {...}, "components": [...]} as the ingest CLI writes. Each is validated and queued."""
    cat = request.app.state.cat
    items = payload
    sources: list[dict] = []
    if isinstance(payload, dict):
        items = payload.get("components", [])
        if payload.get("source"):
            sources.append(payload["source"])
        sources += payload.get("sources", [])
    if not isinstance(items, list):
        raise HTTPException(422, "expected a list of components or {source, components}")
    srepo = SourceRepo(session)
    for s in sources:
        try:
            src = Source.model_validate(s)
        except ValidationError as e:
            raise HTTPException(422, e.errors()) from e
        await srepo.upsert(src)
        cat.add_source(src)
    publisher_of = {**cat.publisher_of, **(await srepo.publisher_of())}
    crepo = CandidateRepo(session)
    report = {"accepted": 0, "held": 0, "rejected": 0, "items": []}
    for d in items:
        d2 = {k: v for k, v in d.items() if k not in ("capture", "sources", "source")}
        try:
            comp = parse_component(d2)
        except (ValidationError, KeyError, ValueError) as e:
            report["rejected"] += 1
            report["items"].append({"id": d.get("id"), "state": "rejected", "reason": str(e)[:300]})
            continue
        rep = validate_all([comp])
        findings = [{"severity": f.severity, "check": f.check, "detail": f.detail} for f in rep.findings]
        unsourced = comp.unsourced_fields(publisher_of)
        sourced = comp.is_sourced(publisher_of) and not rep.errors(comp.id)
        validation = {"findings": findings, "unsourced_fields": unsourced, "sourced": sourced}
        if not sourced:
            validation["held_reason"] = [f"unsourced: {f}" for f in unsourced] + [f"error: {f.detail}" for f in rep.errors(comp.id)]
        await crepo.add(d2, capture_sha=(d.get("capture") or {}).get("sha256"), validation=validation, state="new" if sourced else "held")
        report["accepted" if sourced else "held"] += 1
        report["items"].append({"id": comp.id, "state": "new" if sourced else "held", "unsourced_fields": unsourced, "errors": [f for f in findings if f["severity"] == "error"]})
    await session.commit()
    return respond(report, 201)


@router.get("/held")
async def held(session: AsyncSession = Depends(get_session)) -> JSONResponse:
    rows = await CandidateRepo(session).held()
    return respond([{"id": r.id, "component_id": r.component_id, "state": r.state, "validation": r.validation, "record": r.record} for r in rows])


@router.post("/promote")
async def promote(request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """Promote every queued candidate whose gate passes into the components table and the live catalogue."""
    cat = request.app.state.cat
    publisher_of = {**cat.publisher_of, **(await SourceRepo(session).publisher_of())}
    result = await CandidateRepo(session).promote(publisher_of)
    await session.commit()
    added = 0
    for c in await ComponentRepo(session).list(statuses=["sourced"]):
        if c.id not in cat.components:
            cat.add_component(c)
            added += 1
    if added:
        cat.rebuild_summaries()
        request.app.state.engine.cat = cat
    out = result.summary() if hasattr(result, "summary") else dict(result)
    out["added_to_live_catalogue"] = added
    out["catalogue_hash"] = cat.hash()
    return respond(out)
