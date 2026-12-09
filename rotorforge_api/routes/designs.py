"""The design library over HTTP (API-018, API-019): the verified designs with their descriptions, each record, its card, and what the
engine answers to a seeded profile, with the description of the design it names.

The library is `Settings.designs_dir` (`catalog_data/designs`): one record per design and `profiles.json`. It is read when first
asked for and again when its directories or its profile table change on disk, so a `scripts/designs.py` run shows without a restart.
A record states the catalogue and the policy it was computed on; `current` says whether they are the ones this service serves.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from rotorforge_engine.designs import ORIGIN_DIRS, PROFILES_FILE, DesignLibrary, aircraft_line, requirement_hash
from rotorforge_engine.outputs.card import card_svg
from rotorforge_engine.schema.designs import DesignRecord, ProfileVerification

from ..util import respond

router = APIRouter(prefix="/api", tags=["designs"])
THEMES = ("auto", "light", "dark")


def _stamp(root) -> tuple:
    """What changes when the library changes on disk: the profile table's and each origin directory's modification time."""
    paths = [root / PROFILES_FILE, *(root / sub for sub in ORIGIN_DIRS.values())]
    return tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in paths)


def library(request: Request) -> DesignLibrary:
    """The design library of this service, loaded once and again when it changes on disk."""
    st = request.app.state
    root = st.settings.path(st.settings.designs_dir)
    stamp = _stamp(root)
    cached = getattr(st, "designs", None)
    if cached is None or cached[0] != stamp:
        cached = (stamp, DesignLibrary.load(root))
        st.designs = cached
    return cached[1]


def is_current(request: Request, catalogue_hash: str | None, policy_hash: str | None) -> bool:
    """Whether a figure computed on that catalogue under that policy is one this service would compute today."""
    st = request.app.state
    return catalogue_hash == st.cat.hash() and policy_hash == st.policy.hash()


def profile_verification(request: Request, name: str, requirement: dict[str, Any]) -> dict[str, Any] | None:
    """What the engine answered to a seeded profile and who checked it, for the picker, with the description of the design it names
    (None for a refusal or a record without one); None when the library has no answer to this name, or the profile's request is no
    longer the one that was checked."""
    lib = library(request)
    row: ProfileVerification | None = lib.profile_by_name().get(name)
    if row is None:
        return None
    try:
        if requirement_hash(requirement) != row.requirement_hash:
            return None
    except ValueError:
        return None
    out = row.model_dump(mode="json", exclude={"file", "requirement_hash", "catalogue_hash", "policy_hash"})
    record = lib.designs.get(row.design) if row.design else None
    out["description"] = record.description if record else None
    out["current"] = is_current(request, row.catalogue_hash, row.policy_hash)
    return out


def summary(request: Request, d: DesignRecord) -> dict[str, Any]:
    """A design in a list: its name, its description, its aircraft in figures and in one line, its confidence and who verified it."""
    last = d.verified()
    lineage = d.lineage or {}
    return {"id": d.id, "name": d.name, "origin": d.origin.value, "purpose": d.purpose, "description": d.description, "line": aircraft_line(d.aircraft),
            "aircraft": {k: d.aircraft.get(k) for k in ("layout", "rotors", "prop_in", "cells", "packs_series", "auw_g", "hover_min", "range_km", "twr_derated", "tethered")},
            "confidence": last.confidence, "confidence_asked": d.confidence_asked, "verified": {"by": last.by, "kind": last.kind.value, "on": last.on.isoformat()},
            "verifications": len(d.verifications), "proposed_by": lineage.get("proposed_by"), "parents": lineage.get("parents"),
            "current": is_current(request, d.computed.get("catalogue_hash"), d.computed.get("policy_hash"))}


@router.get("/designs")
async def list_designs(request: Request, origin: str | None = None) -> JSONResponse:
    lib = library(request)
    if origin is not None and origin not in ("reference", "type", "generated"):
        raise HTTPException(422, "origin is reference, type or generated")
    order = {"reference": 0, "type": 1, "generated": 2}
    designs = sorted((d for d in lib.designs.values() if origin is None or d.origin.value == origin), key=lambda d: (order[d.origin.value], d.id))
    return respond({"designs": [summary(request, d) for d in designs], "counts": {o: len(lib.of_origin(o)) for o in order}})


def _record(request: Request, design_id: str) -> DesignRecord:
    record = library(request).designs.get(design_id)
    if record is None:
        raise HTTPException(404, f"no design {design_id}")
    return record


@router.get("/designs/{design_id}")
async def get_design(design_id: str, request: Request) -> JSONResponse:
    record = _record(request, design_id)
    data = record.model_dump(mode="json")
    data["current"] = is_current(request, record.computed.get("catalogue_hash"), record.computed.get("policy_hash"))
    return respond(data)


@router.get("/designs/{design_id}/card.svg")
async def design_card(design_id: str, request: Request, theme: str = "auto") -> Response:
    if theme not in THEMES:
        raise HTTPException(422, "theme is auto, light or dark")
    return Response(card_svg(_record(request, design_id).model_dump(mode="json"), theme), media_type="image/svg+xml")
