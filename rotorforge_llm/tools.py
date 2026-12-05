"""Tool definitions from the schemas (LLM-003) and the executor that runs them against the engine (LLM-004 guardrails).

The eight tools are the only things the model can do. None writes to the catalogue or the policy. `set_fields`
validates against `RequirementSet` and refuses margin fields unless the user asked for margins in their last message;
every successful `set_fields` returns the engine's feasibility envelope so the model always sees the numbers it may
quote. `build` runs the engine and hands the result (Build or Refusal) back verbatim.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import ValidationError

from rotorforge_engine import Engine, RequirementSet
from rotorforge_engine.outputs import explain_build, explain_refusal
from rotorforge_engine.schema import Build, Refusal, schema_for_llm

TOOL_NAMES = ("get_requirement_schema", "get_fields", "set_fields", "feasibility", "build", "explain_build", "list_profiles", "load_profile")
MARGIN_FIELDS = ("margin_profile", "margin_overrides")


def tool_definitions() -> list[dict[str, Any]]:
    """Tool-use definitions: every input schema is the RequirementSet JSON schema (with field descriptions) or a trivial object."""
    req_schema = schema_for_llm()
    fields = dict(req_schema.get("properties", {}))
    partial = {"type": "object", "properties": fields, "additionalProperties": False, "$defs": req_schema.get("$defs", {})}
    empty = {"type": "object", "properties": {}, "additionalProperties": False}
    return [
        {"name": "get_requirement_schema", "description": "Every RequirementSet field with its description, type, enum values and range.", "input_schema": empty},
        {"name": "get_fields", "description": "The requirement fields set so far in this session, the missing ones, and the engine's feasibility envelope.", "input_schema": empty},
        {"name": "set_fields", "description": "Set one or more requirement fields from the user's answers. Values are validated; invalid values are returned as errors to ask again. "
                                              "Margin fields (margin_profile, margin_overrides) are accepted only when the user explicitly asked to change margins. "
                                              "Returns the fields, what is still missing and the engine's feasibility envelope.", "input_schema": partial},
        {"name": "feasibility", "description": "The engine's envelope for the fields set so far (plus any given here): max payload, range, endurance, cost, feasible layouts and prop sizes, "
                                               "missing fields. Never computed by you.", "input_schema": partial},
        {"name": "build", "description": "Run the engine on the complete requirement set. Returns a Build or a Refusal with numbers; relay them verbatim.",
         "input_schema": {"type": "object", "properties": {"alternatives": {"type": "integer", "minimum": 0}}, "additionalProperties": False}},
        {"name": "explain_build", "description": "The deterministic English explanation of the last build in this session (or a stored build by run id).",
         "input_schema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "additionalProperties": False}},
        {"name": "list_profiles", "description": "The saved requirement profiles (the six reference aircraft, the 21 foundational types and the user's own).", "input_schema": empty},
        {"name": "load_profile", "description": "Fill the fields from a saved profile by name.",
         "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"], "additionalProperties": False}},
    ]


def compact_schema() -> list[dict[str, Any]]:
    """The requirement fields as a short list for the model: name, type, description, enum, range, default."""
    s = schema_for_llm()
    defs = s.get("$defs", {})
    out: list[dict[str, Any]] = []
    for name, prop in s.get("properties", {}).items():
        p = dict(prop)
        enum = None
        typ = p.get("type")
        for variant in [p] + list(p.get("anyOf", [])):
            ref = variant.get("$ref")
            if ref:
                d = defs.get(ref.split("/")[-1], {})
                enum = d.get("enum", enum)
                typ = typ or d.get("type")
            typ = typ or variant.get("type")
        entry = {"name": name, "type": typ or "object", "description": p.get("description", "")}
        if enum:
            entry["enum"] = enum
        for k in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):  # an optional field holds its bounds in its anyOf variant
            found = next((v[k] for v in [p, *p.get("anyOf", [])] if k in v), None)
            if found is not None:
                entry[k] = found
        if "default" in p:
            entry["default"] = p["default"]
        out.append(entry)
    return out


def result_dict(result: Build | Refusal) -> dict[str, Any]:
    d = result.model_dump(mode="json")
    d["ok"] = isinstance(result, Build)
    return d


class ToolExecutor:
    """Runs the tools against one engine for one session. `profiles` is a callable returning [{"name", "requirement"}];
    `on_result` is called with every Build or Refusal so the caller can persist it (the API stores runs)."""

    def __init__(self, engine: Engine, profiles: Callable[[], list[dict[str, Any]]] | None = None,
                 on_result: Callable[[Build | Refusal, RequirementSet], None] | None = None,
                 load_build: Callable[[str], Build | None] | None = None) -> None:
        self.engine = engine
        self.profiles = profiles or (list)
        self.on_result = on_result
        self.load_build = load_build
        self.fields: dict[str, Any] = {}
        self.last_result: Build | Refusal | None = None
        self.last_requirement: RequirementSet | None = None
        self.last_feasibility: dict[str, Any] | None = None
        self.calls: list[str] = []

    # ------------------------------------------------------------------ helpers
    def requirement(self, extra: Mapping[str, Any] | None = None) -> RequirementSet:
        return RequirementSet.model_validate({**self.fields, **(extra or {})})

    def missing_fields(self) -> list[str]:
        try:
            return self.requirement().missing_fields()
        except ValidationError:
            return ["control_system"]

    def _feasibility(self, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
        env = self.engine.feasibility(self.requirement(extra))
        d = env.model_dump(mode="json")
        self.last_feasibility = d
        return d

    def _state(self) -> dict[str, Any]:
        return {"fields": dict(self.fields), "missing_fields": self.missing_fields(), "feasibility": self._feasibility()}

    @staticmethod
    def _errors(e: ValidationError) -> list[str]:
        return [f"{'.'.join(str(x) for x in err.get('loc', ()))}: {err.get('msg')}" for err in e.errors()]

    # ------------------------------------------------------------------ dispatch
    def execute(self, name: str, args: Mapping[str, Any], user_asked_for_margins: bool = False) -> dict[str, Any]:
        self.calls.append(name)
        if name not in TOOL_NAMES:
            return {"error": f"unknown tool {name}; the tools are {', '.join(TOOL_NAMES)}"}
        try:
            return getattr(self, f"_t_{name}")(dict(args), user_asked_for_margins)
        except ValidationError as e:
            return {"error": "invalid values: " + "; ".join(self._errors(e)), "rejected_fields": sorted({str(err.get("loc", ("?",))[0]) for err in e.errors()})}

    def _t_get_requirement_schema(self, args: dict[str, Any], _: bool) -> dict[str, Any]:
        return {"fields": compact_schema(), "missing_fields": self.missing_fields()}

    def _t_get_fields(self, args: dict[str, Any], _: bool) -> dict[str, Any]:
        return self._state()

    def _t_set_fields(self, args: dict[str, Any], user_asked_for_margins: bool) -> dict[str, Any]:
        rejected = [k for k in args if k in MARGIN_FIELDS and not user_asked_for_margins]
        clean = {k: v for k, v in args.items() if k not in rejected}
        unknown = [k for k in clean if k not in RequirementSet.model_fields]
        if unknown:
            return {"error": f"unknown fields {', '.join(unknown)}", "rejected_fields": unknown}
        candidate = {**self.fields, **clean}
        try:
            RequirementSet.model_validate(candidate)
        except ValidationError as e:
            bad = sorted({str(err.get("loc", ("?",))[0]) for err in e.errors()})
            return {"error": "invalid values: " + "; ".join(self._errors(e)), "rejected_fields": bad}
        self.fields = {k: v for k, v in candidate.items() if v is not None}
        out = self._state()
        if rejected:
            out["error"] = ("the user has not asked to change margins; margins are the policy's defaults and only the user may lower or raise them. "
                            "Explain the profiles (conservative, standard, minimal) and ask before setting " + ", ".join(rejected) + ".")
            out["rejected_fields"] = rejected
        return out

    def _t_feasibility(self, args: dict[str, Any], _: bool) -> dict[str, Any]:
        clean = {k: v for k, v in args.items() if k in RequirementSet.model_fields}
        d = self._feasibility(clean)
        d["fields"] = {**self.fields, **clean}
        return d

    def _t_build(self, args: dict[str, Any], _: bool) -> dict[str, Any]:
        req = self.requirement()
        missing = req.missing_fields()
        if missing:
            return {"error": "fields are missing: " + ", ".join(missing), "missing_fields": missing}
        alts = args.get("alternatives")
        result = self.engine.build(req, alternatives=int(alts) if alts is not None else None) if alts is not None else self.engine.build(req)
        self.last_result, self.last_requirement = result, req
        if self.on_result is not None:
            self.on_result(result, req)
        return result_dict(result)

    def _t_explain_build(self, args: dict[str, Any], _: bool) -> dict[str, Any]:
        target: Build | Refusal | None = self.last_result
        if args.get("run_id") and self.load_build is not None:
            target = self.load_build(str(args["run_id"])) or target
        if target is None:
            return {"error": "no build in this session yet; call build first"}
        return {"text": explain_build(target) if isinstance(target, Build) else explain_refusal(target), "run_id": target.run.run_id if target.run else None}

    def _t_list_profiles(self, args: dict[str, Any], _: bool) -> dict[str, Any]:
        return {"profiles": [{"name": p.get("name"), "requirement": p.get("requirement", {})} for p in self.profiles()]}

    def _t_load_profile(self, args: dict[str, Any], user_asked_for_margins: bool) -> dict[str, Any]:
        want = str(args.get("name", "")).strip().lower()
        for p in self.profiles():
            name = str(p.get("name", ""))
            if name.lower() == want or want in name.lower():
                req = dict(p.get("requirement", {}))
                RequirementSet.model_validate(req)
                self.fields = {k: v for k, v in req.items() if v is not None}
                out = self._state()
                out["loaded_profile"] = name
                return out
        return {"error": f"no profile named {args.get('name')!r}", "profiles": [p.get("name") for p in self.profiles()]}


def tool_result_block(tool_use_id: str, result: Mapping[str, Any]) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": json.dumps(result, default=str)}
