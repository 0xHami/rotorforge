"""Mode 3 tool definitions generated from the same schemas the API uses (API-013; consumed by LLM-003)."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from rotorforge_engine.schema import RequirementSet, schema_for_llm

from ..util import respond

router = APIRouter(prefix="/api", tags=["tools"])


def tool_definitions() -> list[dict]:
    """Tool-use definitions: every input schema is the RequirementSet JSON schema (with field descriptions) or a trivial object."""
    req_schema = schema_for_llm()
    fields = {k: v for k, v in req_schema.get("properties", {}).items()}
    partial = {"type": "object", "properties": fields, "additionalProperties": False, "$defs": req_schema.get("$defs", {})}
    empty = {"type": "object", "properties": {}, "additionalProperties": False}
    return [
        {"name": "get_requirement_schema", "description": "Every RequirementSet field with its description, type, enum values and range.", "input_schema": empty},
        {"name": "get_fields", "description": "The requirement fields set so far in this session.", "input_schema": empty},
        {"name": "set_fields", "description": "Set one or more requirement fields from the user's answers. Values are validated; invalid values are returned as errors to ask again.", "input_schema": partial},
        {"name": "feasibility", "description": "The engine's envelope for the fields set so far: max payload, range, endurance, cost, feasible layouts and prop sizes, missing fields. Never computed by you.", "input_schema": partial},
        {"name": "build", "description": "Run the engine on the complete requirement set. Returns a Build or a Refusal with numbers; relay them verbatim.",
         "input_schema": {"type": "object", "properties": {"alternatives": {"type": "integer", "minimum": 0}}, "additionalProperties": False}},
        {"name": "explain_build", "description": "The deterministic English explanation of a stored build by run id.",
         "input_schema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"], "additionalProperties": False}},
        {"name": "list_profiles", "description": "The saved requirement profiles (the six reference aircraft and the user's own).", "input_schema": empty},
        {"name": "load_profile", "description": "Fill the fields from a saved profile by name.",
         "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"], "additionalProperties": False}},
    ]


@router.get("/tools")
async def tools() -> JSONResponse:
    return respond({"tools": tool_definitions(), "requirement_fields": sorted(RequirementSet.model_fields)})
