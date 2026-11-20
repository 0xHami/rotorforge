"""Catalogue queries: components with filters and paging, one component with provenance and findings, listings, stats (API-006, API-017)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Battery, Frame, Motor, Propeller

from ..util import respond

router = APIRouter(prefix="/api", tags=["catalogue"])


def _matches(c, category: str | None, q: str | None, cells: int | None, prop_in: float | None) -> bool:
    if category and c.category.value != category:
        return False
    if q and q.lower() not in f"{c.brand} {c.mpn} {c.name}".lower():
        return False
    if cells is not None:
        if isinstance(c, Battery):
            if c.cells != cells:
                return False
        else:
            lo, hi = getattr(c, "cells_min", None), getattr(c, "cells_max", None)
            if lo is None or hi is None or not (lo <= cells <= hi):
                return False
    if prop_in is not None:
        if isinstance(c, Propeller):
            if abs(c.diameter_in - prop_in) > 0.5:
                return False
        elif isinstance(c, Motor):  # a stated range, or a maximum stated alone: any propeller up to it
            low = c.prop_min_in if c.prop_min_in is not None else 0.0
            if c.prop_max_in is None or not (low - 0.5 <= prop_in <= c.prop_max_in + 0.5):
                return False
        elif isinstance(c, Frame):
            if c.max_prop_in < prop_in:
                return False
        else:
            return False
    return True


def _card(cat, c) -> dict:
    s = cat.summary(c.id)
    return {"id": c.id, "category": c.category.value, "brand": c.brand, "mpn": c.mpn, "name": c.name, "mass_g": c.mass_g,
            "sourced": cat.is_sourced(c), "best_price_usd": s.best_price_usd, "best_store": s.best_store, "seller_count": s.seller_count,
            "weighted_rating": s.weighted_rating, "review_count": s.review_count, "price_stability": s.price_stability,
            "newest_price_date": s.newest_retrieved_at.isoformat() if s.newest_retrieved_at else None}


@router.get("/components")
async def components(request: Request, category: str | None = None, q: str | None = None, cells: int | None = None, prop_in: float | None = None,
                     sourced_only: bool = True, limit: int = 50, offset: int = 0) -> JSONResponse:
    cat = request.app.state.cat
    items = [c for c in cat.components.values() if (not sourced_only or cat.is_sourced(c)) and _matches(c, category, q, cells, prop_in)]
    items.sort(key=lambda c: (c.category.value, c.brand.lower(), c.name.lower()))
    page = items[offset: offset + max(1, min(limit, 500))]
    return respond({"total": len(items), "offset": offset, "limit": limit, "items": [_card(cat, c) for c in page]})


@router.get("/components/{component_id}")
async def component(component_id: str, request: Request) -> JSONResponse:
    cat = request.app.state.cat
    c = cat.components.get(component_id)
    if c is None:
        raise HTTPException(404, f"no component {component_id}")
    rep = validate_all([c])
    sources = {p.source_id for p in c.provenance.values()} | {t.provenance.source_id for t in getattr(c, "thrust_tables", [])}
    return respond({"component": c.model_dump(mode="json"), "sourced": cat.is_sourced(c), "unsourced_fields": c.unsourced_fields(cat.publisher_of),
                    "sources": [cat.sources[s].model_dump(mode="json") for s in sorted(sources) if s in cat.sources],
                    "listings": [l.model_dump(mode="json") for l in cat.listings.get(c.id, [])], "summary": cat.summary(c.id).model_dump(mode="json"),
                    "findings": [{"severity": f.severity, "check": f.check, "detail": f.detail} for f in rep.findings],
                    "failure_reports": [r.model_dump(mode="json") for r in cat.failure_reports.get(c.id, [])]})


@router.get("/listings/{component_id}")
async def listings(component_id: str, request: Request) -> JSONResponse:
    cat = request.app.state.cat
    if component_id not in cat.components:
        raise HTTPException(404, f"no component {component_id}")
    latest: dict[tuple[str, str], object] = {}
    for l in cat.listings.get(component_id, []):
        k = (l.store, l.url)
        if k not in latest or l.retrieved_at > latest[k].retrieved_at:
            latest[k] = l
    return respond([l.model_dump(mode="json") for l in latest.values()])


@router.get("/stats")
async def stats(request: Request) -> JSONResponse:
    cat = request.app.state.cat
    oldest, newest = cat.listing_freshness()
    out = cat.stats()
    out.update({"catalogue_kind": getattr(cat, "kind", "injected"), "listing_freshness": {"oldest": oldest, "newest": newest},
                "paid_sources": [s.model_dump(mode="json") for s in cat.paid_sources()]})
    return respond(out)
