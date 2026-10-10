"""/health: version, catalogue kind and hash, policy version and hash, listing freshness (API-001, API-017)."""
from __future__ import annotations

from fastapi import APIRouter, Request

from rotorforge_engine import __version__

router = APIRouter()


def health_payload(request: Request) -> dict:
    st = request.app.state
    oldest, newest = st.cat.listing_freshness()
    return {
        "status": "ok", "version": __version__,
        "catalogue_kind": getattr(st.cat, "kind", "injected"), "catalogue_hash": st.cat.hash(), "components": len(st.cat.components),
        "sourced_components": sum(1 for c in st.cat.components.values() if st.cat.is_sourced(c)),
        "listing_freshness": {"oldest": oldest, "newest": newest},
        "policy_version": st.policy.version, "policy_hash": st.policy.hash(),
        "llm_enabled": st.settings.llm_enabled, "notes": list(st.notes),
    }


@router.get("/health")
async def health(request: Request) -> dict:
    return health_payload(request)
