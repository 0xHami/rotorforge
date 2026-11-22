"""Ingestion queue over HTTP: upload candidates, list held ones, promote (API-011)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.models import utcnow
from rotorforge_db.repo import CandidateRepo, ComponentRepo, SourceRepo
from rotorforge_engine.catalog.access import load_register, with_register_licence
from rotorforge_engine.catalog.ingest.base import parse_written_at, utc_iso
from rotorforge_engine.catalog.ingest.promote import describe_parse_error, identity_gap, strip_ingest_keys, synthetic_reason
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Source, parse_component

from ..deps import get_session
from ..util import respond

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.post("/candidates")
async def upload_candidates(request: Request, payload: Any = Body(...), file: str | None = None,
                            session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """A list of candidate component dicts, or a candidates file as the ingest CLI writes it ({"written_at": ..., "sources": [...],
    "components": [...]}; an older file has "source" or no `written_at`). Each record is validated and queued with its capture,
    and the upload is one candidates file to promote (CAT-041): `written_at` dates it, else the timestamp in the file name given
    as `?file=` (`<source>_<YYYYMMDDTHHMMSS>[_reparse].json`), else it is undated. Each source is stored with the licence of its
    access-register row, not the one the upload carries (SCR-048), as promote does. The synthetic test fixture's source is never
    stored (`refused_sources`), and a record citing it is rejected with the reason (CAT-052): test data never reaches the queue."""
    cat = request.app.state.cat
    items = payload
    sources: list[dict] = []
    written_at: str | None = None
    if isinstance(payload, dict):
        items = payload.get("components", [])
        if payload.get("source"):
            sources.append(payload["source"])
        sources += payload.get("sources", [])
        try:
            stated = parse_written_at(payload.get("written_at"))
        except ValueError as e:
            raise HTTPException(422, f"written_at is no ISO 8601 time: {e}") from e
        written_at = utc_iso(stated) if stated is not None else None
    if not isinstance(items, list):
        raise HTTPException(422, "expected a list of components or {source, components}")
    srepo = SourceRepo(session)
    register = load_register() if sources else {}
    known: dict[str, Source] = dict(cat.sources)  # the register a record's citations are read against: the live catalogue's and the upload's
    refused: list[str] = []
    for s in sources:
        try:
            src = with_register_licence(Source.model_validate(s), register)
        except ValidationError as e:
            raise HTTPException(422, e.errors()) from e
        known[src.id] = src
        if src.is_synthetic:  # the test fixture's source never enters the service's register (CAT-052)
            refused.append(src.id)
            continue
        await srepo.upsert(src)
        cat.add_source(src)
    publisher_of = {**cat.publisher_of, **(await srepo.publisher_of())}
    crepo = CandidateRepo(session)
    uploaded_at = utcnow()  # one time for the whole upload: promote counts it as one candidates file
    report: dict[str, Any] = {"accepted": 0, "held": 0, "rejected": 0, "items": [], "refused_sources": refused}
    for d in items:
        gap = identity_gap(d)
        if gap is None:
            gap = synthetic_reason(d, known)  # a record resting on test data is never queued
        if gap is not None:  # names no part, or cites the synthetic test fixture: nothing could ever be promoted from it
            report["rejected"] += 1
            report["items"].append({"id": d.get("id") if isinstance(d, dict) else None, "state": "rejected", "reason": gap})
            continue
        queued = {k: v for k, v in d.items() if k not in ("sources", "source", "candidates_file")}  # the capture stays: it names the document
        upload = {"capture_sha": (d.get("capture") or {}).get("sha256"), "file_name": file, "written_at": written_at, "uploaded_at": uploaded_at}
        try:
            comp = parse_component(strip_ingest_keys(d))
        except (ValidationError, KeyError, ValueError, TypeError) as e:
            # a document of a named part the schema refuses alone (a performance sheet without the KV its page states) is kept
            # held, so the promote plan can merge it with the other documents of the part (DAT-028)
            reason = describe_parse_error(e)
            validation = {"findings": [{"severity": "error", "check": "schema", "detail": reason}], "unsourced_fields": [], "sourced": False,
                          "held_reason": [reason]}
            await crepo.add(queued, validation=validation, state="held", **upload)
            report["held"] += 1
            report["items"].append({"id": d.get("id"), "state": "held", "reason": reason})
            continue
        rep = validate_all([comp])
        findings = [{"severity": f.severity, "check": f.check, "detail": f.detail} for f in rep.findings]
        unsourced = comp.unsourced_fields(publisher_of)
        sourced = comp.is_sourced(publisher_of) and not rep.errors(comp.id)
        validation = {"findings": findings, "unsourced_fields": unsourced, "sourced": sourced}
        if not sourced:
            validation["held_reason"] = [f"unsourced: {f}" for f in unsourced] + [f"error: {f.detail}" for f in rep.errors(comp.id)]
        await crepo.add(queued, validation=validation, state="new" if sourced else "held", **upload)
        report["accepted" if sourced else "held"] += 1
        report["items"].append({"id": comp.id, "state": "new" if sourced else "held", "unsourced_fields": unsourced, "errors": [f for f in findings if f["severity"] == "error"]})
    await session.commit()
    return respond(report, 201)


@router.get("/held")
async def held(session: AsyncSession = Depends(get_session)) -> JSONResponse:
    rows = await CandidateRepo(session).held()
    return respond([{"id": r.id, "component_id": r.component_id, "state": r.state, "validation": r.validation, "record": r.record} for r in rows])


@router.post("/promote")
async def promote(request: Request, full: bool = False, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """Run the promote plan (`CandidateRepo.promote`: the candidates that arrived since the last pass with the parts and documents
    they touch, or every live candidate with `?full=true`; each document's newest read standing, documents of one part merged,
    calculator records joined to their manufacturer motor) and bring the live catalogue in line, whether a component it serves
    came from the database or from the sourced directory the service loaded at startup. The pass read only the rows the
    database holds, so it changes a served component only on what those rows state. A sourced component the live catalogue
    lacks is added. For a part the pass promoted, the component stored for it replaces the served one, which keeps its
    listings, when the pass wrote it or the served one differs from it, and the served one carries a stale value (a value a
    superseded row states, from the same source by the same derivation, that no row that stands states) or every value it
    states is stated by a row of the part the pass read, so it was built from documents the database holds
    (`PromotionResult.replaces`); a served component that states a value no such row states (a performance sheet the database
    never received) and carries no stale value is kept as served, since the stored one would lose that value. A later pass
    that brings the superseded row showing a kept component stale replaces it, whether or not it rewrites the part. A component
    the pass retired (no document of it left) or withdrew (its part held now while a superseded row of it left stale values)
    leaves when the served one carries one of those stale values, and is kept as served when it carries none. The reply counts
    each: added, updated, retired and withdrawn from the live catalogue, and `kept_in_live_catalogue` for the served components
    of parts the pass promoted, retired or withdrew that stay as served. Only the components the live catalogue takes are read
    back."""
    cat = request.app.state.cat
    publisher_of = {**cat.publisher_of, **(await SourceRepo(session).publisher_of())}
    result = await CandidateRepo(session).promote(publisher_of, full=full)
    await session.commit()
    written = set(result.written)
    standing = set(result.promoted)  # a part the pass promotes has a read that stands: it stays served

    def stale(cid: str) -> bool:
        """Whether the live catalogue serves `cid` with a value only a superseded read stated."""
        live = cat.components.get(cid)
        return live is not None and cid not in standing and bool(result.stale[cid].fields_in(live))

    comps = ComponentRepo(session)
    added = updated = retired = withdrawn = kept = 0
    for cid in result.retired:
        if stale(cid):
            cat.remove_component(cid)
            retired += 1
        elif cid in cat.components:
            kept += 1
    for cid in result.withdrawn:
        if stale(cid):
            cat.remove_component(cid)
            withdrawn += 1
        elif cid in cat.components:
            kept += 1
    for cid in result.promoted:  # a part the pass promoted that the live catalogue serves: replaced on the pass's evidence
        served = cat.components.get(cid)
        if served is None or (cid not in written and served.model_dump(mode="json") == result.built.get(cid)):
            continue  # added below, or serving what the database stores
        if not result.replaces(cid, served):
            kept += 1  # built from a document the database never received, and nothing the pass read says it is stale
            continue
        c = await comps.get(cid)
        if c is None:
            continue
        listings = list(cat.listings.get(cid, []))
        cat.remove_component(cid)
        cat.add_component(c)
        for listing in listings:
            cat.add_listing(listing)
        updated += 1
    stored_sources: dict | None = None
    for cid in await comps.ids(statuses=["sourced"]):  # a sourced component the live catalogue lacks, never one citing the test fixture
        if cid in cat.components:
            continue
        c = await comps.get(cid)
        if c is None:
            continue
        if stored_sources is None:
            stored_sources = {**{s.id: s for s in await SourceRepo(session).all()}, **cat.sources}
        if synthetic_reason(c.model_dump(mode="json"), stored_sources) is None:
            cat.add_component(c)
            added += 1
    if added or updated or retired or withdrawn:
        cat.rebuild_summaries()
        request.app.state.engine.cat = cat
    out = result.summary() if hasattr(result, "summary") else dict(result)
    out["added_to_live_catalogue"] = added
    out["updated_in_live_catalogue"] = updated
    out["retired_from_live_catalogue"] = retired
    out["withdrawn_from_live_catalogue"] = withdrawn
    out["kept_in_live_catalogue"] = kept
    out["catalogue_hash"] = cat.hash()
    return respond(out)
