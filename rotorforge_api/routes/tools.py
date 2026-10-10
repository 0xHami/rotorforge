"""Mode 3 tool definitions (API-013): generated from the same schemas the API serves, by `rotorforge_llm.tools` (LLM-003)."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from rotorforge_engine.schema import RequirementSet
from rotorforge_llm.tools import tool_definitions

from ..util import respond

router = APIRouter(prefix="/api", tags=["tools"])

__all__ = ["router", "tool_definitions"]


@router.get("/tools")
async def tools() -> JSONResponse:
    return respond({"tools": tool_definitions(), "requirement_fields": sorted(RequirementSet.model_fields)})
