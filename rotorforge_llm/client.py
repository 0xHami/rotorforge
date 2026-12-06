"""Model clients (LLM-002, LLM-009): one protocol, three implementations.

`AnthropicClient` talks to the Anthropic API (model, timeout and retries from `LLMSettings`; token accounting on every
call). `ScriptedClient` replays prepared replies for unit tests. `RuleBasedClient` is a deterministic stand-in that
reads `field: value` pairs and a few words from the user's text and drives the same tools; it is not a language model,
says so in every reply, and exists so Mode 3 can be exercised end to end without an API key (`LLM_PROVIDER=fake`).

Cost is reported only when the owner has configured the price per million tokens (`ROTORFORGE_LLM_PRICE_IN_PER_MTOK`,
`ROTORFORGE_LLM_PRICE_OUT_PER_MTOK`); otherwise the usage carries token counts and `cost_usd` is None, never a guess.
"""
from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

DEFAULT_MODEL = "claude-sonnet-5-5"
FAKE_MODEL = "rule-based-fake"
FAKE_PREFIX = "[rule-based assistant, not a language model] "


@dataclass
class ToolUse:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class TextOut:
    text: str


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.calls += other.calls

    def cost_usd(self, price_in_per_mtok: float | None, price_out_per_mtok: float | None) -> float | None:
        """Dollars at the configured prices, or None when a price is not configured (no invented prices)."""
        if price_in_per_mtok is None or price_out_per_mtok is None:
            return None
        return round(self.input_tokens / 1e6 * price_in_per_mtok + self.output_tokens / 1e6 * price_out_per_mtok, 6)

    def as_dict(self, settings: LLMSettings | None = None) -> dict[str, Any]:
        cost = self.cost_usd(settings.price_in_per_mtok, settings.price_out_per_mtok) if settings else None
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens, "calls": self.calls,
                "cost_usd": cost, "cost_note": None if cost is not None else "unpriced: set ROTORFORGE_LLM_PRICE_IN_PER_MTOK and ROTORFORGE_LLM_PRICE_OUT_PER_MTOK"}


@dataclass
class Reply:
    blocks: list[TextOut | ToolUse]
    stop_reason: str = "end_turn"
    usage: Usage = field(default_factory=Usage)

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks if isinstance(b, TextOut)).strip()

    @property
    def tool_uses(self) -> list[ToolUse]:
        return [b for b in self.blocks if isinstance(b, ToolUse)]

    def as_message(self) -> dict[str, Any]:
        """The assistant turn in the messages format the API expects."""
        content: list[dict[str, Any]] = []
        for b in self.blocks:
            if isinstance(b, TextOut):
                if b.text:
                    content.append({"type": "text", "text": b.text})
            else:
                content.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        return {"role": "assistant", "content": content or [{"type": "text", "text": ""}]}


class LLMClient(Protocol):
    model: str

    def create(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]], max_tokens: int = 1500,
               tool_choice: dict[str, Any] | None = None) -> Reply: ...


@dataclass
class LLMSettings:
    provider: str = "off"  # anthropic | fake | off
    model: str = DEFAULT_MODEL
    api_key: str | None = None
    timeout_s: float = 60.0
    max_retries: int = 2
    price_in_per_mtok: float | None = None
    price_out_per_mtok: float | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> LLMSettings:
        e = os.environ if env is None else env
        key = e.get("ANTHROPIC_API_KEY") or None
        enabled = (e.get("LLM_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")
        provider = (e.get("LLM_PROVIDER") or "").strip().lower()
        if not provider:
            provider = "anthropic" if (enabled and key) else "off"
        if provider == "anthropic" and not key:
            provider = "off"

        def price(name: str) -> float | None:
            v = e.get(name)
            try:
                return float(v) if v else None
            except ValueError:
                return None

        return cls(provider=provider, model=e.get("ROTORFORGE_LLM_MODEL") or DEFAULT_MODEL, api_key=key,
                   timeout_s=float(e.get("ROTORFORGE_LLM_TIMEOUT_S") or 60.0), max_retries=int(e.get("ROTORFORGE_LLM_MAX_RETRIES") or 2),
                   price_in_per_mtok=price("ROTORFORGE_LLM_PRICE_IN_PER_MTOK"), price_out_per_mtok=price("ROTORFORGE_LLM_PRICE_OUT_PER_MTOK"))


class AnthropicClient:
    """The real model through the Anthropic SDK. Assumes `anthropic` is installed and the key is set; the SDK handles
    retries with backoff (`max_retries`) and the timeout."""

    def __init__(self, settings: LLMSettings) -> None:
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("pip install anthropic") from e
        if not settings.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        self.settings = settings
        self.model = settings.model
        self._client = anthropic.Anthropic(api_key=settings.api_key, timeout=settings.timeout_s, max_retries=settings.max_retries)

    def create(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]], max_tokens: int = 1500,
               tool_choice: dict[str, Any] | None = None) -> Reply:
        """One Messages call. `tool_choice` forces a tool (`{"type": "tool", "name": ...}`) where the caller needs a structured answer."""
        kwargs: dict[str, Any] = {"model": self.model, "max_tokens": max_tokens, "system": system, "messages": messages}
        if tools:
            kwargs["tools"] = tools
            if tool_choice:
                kwargs["tool_choice"] = tool_choice
        resp = self._client.messages.create(**kwargs)
        blocks: list[TextOut | ToolUse] = []
        for b in resp.content:
            if getattr(b, "type", None) == "text":
                blocks.append(TextOut(b.text))
            elif getattr(b, "type", None) == "tool_use":
                blocks.append(ToolUse(b.id, b.name, dict(b.input or {})))
        usage = Usage(getattr(resp.usage, "input_tokens", 0) or 0, getattr(resp.usage, "output_tokens", 0) or 0, 1)
        return Reply(blocks, resp.stop_reason or "end_turn", usage)


class ScriptedClient:
    """Replays prepared replies in order (unit tests). Each entry is a Reply or a callable (system, messages, tools) -> Reply."""

    model = "scripted"

    def __init__(self, script: list[Reply | Callable[[str, list[dict[str, Any]], list[dict[str, Any]]], Reply]]) -> None:
        self.script = list(script)
        self.calls: list[list[dict[str, Any]]] = []

    def create(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]], max_tokens: int = 1500,
               tool_choice: dict[str, Any] | None = None) -> Reply:
        self.calls.append([dict(m) for m in messages])
        if not self.script:
            return Reply([TextOut("(script exhausted)")], usage=Usage(10, 5, 1))
        item = self.script.pop(0)
        reply = item(system, messages, tools) if callable(item) else item
        if reply.usage.calls == 0:
            reply.usage = Usage(len(json.dumps(messages, default=str)) // 4, len(reply.text) // 4 + 20, 1)
        return reply


# ----------------------------------------------------------------------------- the rule-based stand-in
_FIELD_WORDS: dict[str, str] = {
    "payload": "payload_kg", "cargo": "payload_kg", "equipment": "equipment_kg", "tether": "tether_m", "range": "range_km", "distance": "range_km", "endurance": "endurance_min",
    "flight time": "endurance_min", "fibre": "fibre_length_km", "fiber": "fibre_length_km", "spool": "fibre_length_km", "wind": "wind",
    "control": "control_system", "control system": "control_system", "prop": "prop_size_in", "propeller": "prop_size_in", "cells": "cells",
    "budget": "budget_usd", "quantity": "quantity", "altitude": "altitude_m", "temperature": "temperature_c", "speed": "cruise_speed_kmh",
    "cruise": "cruise_speed_kmh", "reserve": "reserve_pct", "layout": "layout", "objective": "objective", "flights": "design_life_flights",
    "hover share": "hover_share", "gust": "gust_ms", "margin profile": "margin_profile", "margins": "margin_profile", "profile": "__profile__",
}
_ENUM_WORDS: dict[str, tuple[str, str]] = {
    "radio_fpv": ("control_system", "radio_fpv"), "radio fpv": ("control_system", "radio_fpv"), "fpv": ("control_system", "radio_fpv"),
    "gps_autopilot": ("control_system", "gps_autopilot"), "gps autopilot": ("control_system", "gps_autopilot"), "waypoint": ("control_system", "gps_autopilot"),
    "fibre_human": ("control_system", "fibre_human"), "fibre human": ("control_system", "fibre_human"),
    "fibre_ai_ground": ("control_system", "fibre_ai_ground"), "fibre ai": ("control_system", "fibre_ai_ground"),
    "autonomous_onboard": ("control_system", "autonomous_onboard"), "autonomous": ("control_system", "autonomous_onboard"),
    "calm": ("wind", "calm"), "moderate": ("wind", "moderate"), "strong": ("wind", "strong"),
    "hexa": ("layout", "hexa"), "quad": ("layout", "quad"), "cheap": ("objective", "cheap"), "cheapest": ("objective", "cheap"),
    "single flight": ("design_life_flights", "1"), "one way": ("one_way", "true"), "motor out": ("motor_out_tolerance", "true"),
    "minimal margins": ("margin_profile", "minimal"), "standard margins": ("margin_profile", "standard"), "conservative margins": ("margin_profile", "conservative"),
}
_NUM = r"([-+]?\d+(?:\.\d+)?)"


def parse_user_fields(text: str) -> tuple[dict[str, Any], str | None, bool]:
    """(fields, profile name, wants_build) read from the user's words with simple rules. Not language understanding."""
    t = text.lower().replace("’", "'")
    fields: dict[str, Any] = {}
    profile: str | None = None
    m = re.search(r"\b(?:load|use)\s+(?:the\s+)?profile\s*[:=]?\s*[\"']?([\w][\w ,.\-]*?)[\"']?\s*(?:$|[.;])", t)
    if m:
        profile = m.group(1).strip()
    for phrase, (key, val) in sorted(_ENUM_WORDS.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(phrase)}\b", t) and key not in fields:
            fields[key] = val
    for word, key in sorted(_FIELD_WORDS.items(), key=lambda kv: -len(kv[0])):
        if key == "__profile__" or key in fields:
            continue
        m = re.search(rf"\b{re.escape(word)}\b\s*(?:of|is|to|at|=|:)?\s*{_NUM}", t) or re.search(rf"{_NUM}\s*(?:kg|km|min|minutes|m|c|s|in|inch|\")?\s*(?:of\s+)?\b{re.escape(word)}\b", t)
        if m:
            fields[key] = m.group(1)
    for key in ("payload_kg", "range_km", "endurance_min", "fibre_length_km", "prop_size_in", "budget_usd", "altitude_m", "temperature_c",
                "cruise_speed_kmh", "reserve_pct", "hover_share", "gust_ms"):
        if key in fields:
            fields[key] = float(fields[key])
    for key in ("cells", "quantity", "design_life_flights"):
        if key in fields:
            fields[key] = int(float(fields[key]))
    for key in ("one_way", "motor_out_tolerance"):
        if key in fields:
            fields[key] = True
    wants_build = bool(re.search(r"\b(build it|build now|go ahead|run the build|^build$|build the|please build|yes,? build|build\b)", t)) and not re.search(r"\bbuild (?:page|guide)\b", t)
    return fields, profile, wants_build


def _last_user_text(messages: list[dict[str, Any]]) -> str:
    for m in reversed(messages):
        if m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            return c
        texts = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
        if texts:
            return "\n".join(texts)
    return ""


def _last_tool_results(messages: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """[(tool name, result dict)] for the tool_result blocks of the last message, matched to the assistant's tool_use ids."""
    last = messages[-1]
    if last.get("role") != "user" or not isinstance(last.get("content"), list):
        return []
    names: dict[str, str] = {}
    for m in reversed(messages[:-1]):
        if m.get("role") == "assistant" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if b.get("type") == "tool_use":
                    names[b["id"]] = b["name"]
            break
    out: list[tuple[str, dict[str, Any]]] = []
    for b in last["content"]:
        if b.get("type") == "tool_result":
            try:
                data = json.loads(b.get("content") or "{}")
            except (TypeError, ValueError):
                data = {"raw": b.get("content")}
            out.append((names.get(b.get("tool_use_id", ""), "?"), data if isinstance(data, dict) else {"value": data}))
    return out


def _cost_text(data: dict) -> str:
    """A build's aircraft cost as the stand-in relays it (ENG-159): unpriced when no part has a price, the priced sum naming the parts
    left out otherwise; never $0 for a missing price."""
    cost, unpriced = data.get("cost_aircraft_usd"), len(data.get("unpriced_parts") or [])
    if cost is None:
        return "unpriced"
    return f"${cost:,.0f}" + (f" for the priced parts, {unpriced} without a price" if unpriced else "")


def _fmt(v: Any, unit: str = "", nd: int = 1) -> str:
    if v is None:
        return "unknown"
    if isinstance(v, (int, float)):
        return f"{v:.{nd}f}{unit}" if isinstance(v, float) else f"{v}{unit}"
    return str(v)


class RuleBasedClient:
    """A deterministic stand-in for the model. It understands `field: value` pairs, a few words (calm/moderate/strong,
    hexa/quad, the control-system names, 'load profile X', 'build') and nothing else. It drives exactly the same tools
    through exactly the same loop as the real model, so the guardrails, the number validation and the UI are tested for
    real; only the language is fake, and every reply says so."""

    model = FAKE_MODEL

    def __init__(self) -> None:
        self._n = 0

    def _id(self) -> str:
        self._n += 1
        return f"fake-{self._n}"

    def create(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]], max_tokens: int = 1500,
               tool_choice: dict[str, Any] | None = None) -> Reply:
        usage = Usage(len(json.dumps(messages, default=str)) // 4, 40, 1)
        if not tools:  # the explanation call: echo the template's first sentences, nothing of its own
            try:
                template = str(json.loads(_last_user_text(messages)).get("template", ""))
            except (TypeError, ValueError):
                template = ""
            sentences = [s for s in re.split(r"(?<=[.!?])\s+", template.strip()) if s]
            return Reply([TextOut(" ".join(sentences[:6]))], "end_turn", usage)
        results = _last_tool_results(messages)
        user_text = _last_user_text(messages)
        fields_asked, profile, wants_build = parse_user_fields(user_text)
        if not results:  # a fresh user message: decide the first tool call
            if profile:
                return Reply([ToolUse(self._id(), "load_profile", {"name": profile})], "tool_use", usage)
            if fields_asked:
                return Reply([ToolUse(self._id(), "set_fields", fields_asked)], "tool_use", usage)
            if wants_build:
                return Reply([ToolUse(self._id(), "build", {})], "tool_use", usage)
            if re.search(r"\b(profiles?|aircraft|reference)\b", user_text.lower()) and re.search(r"\b(list|which|what|show)\b", user_text.lower()):
                return Reply([ToolUse(self._id(), "list_profiles", {})], "tool_use", usage)
            if re.search(r"\b(explain|why|confidence)\b", user_text.lower()):
                return Reply([ToolUse(self._id(), "explain_build", {})], "tool_use", usage)
            return Reply([ToolUse(self._id(), "get_fields", {})], "tool_use", usage)
        name, data = results[-1]
        return Reply([TextOut(FAKE_PREFIX + self._reply_for(name, data, wants_build, user_text))], "end_turn", usage) if not (
            name in ("set_fields", "load_profile") and wants_build and not data.get("error") and not data.get("missing_fields")
        ) else Reply([ToolUse(self._id(), "build", {})], "tool_use", usage)

    def _reply_for(self, name: str, data: dict[str, Any], wants_build: bool, user_text: str) -> str:
        if data.get("error"):
            rejected = data.get("rejected_fields") or []
            return f"I could not set {', '.join(rejected) if rejected else 'that'}: {data['error']} Please tell me again."
        if name in ("set_fields", "load_profile", "get_fields", "feasibility"):
            parts: list[str] = []
            fields = data.get("fields") or {}
            if fields:
                parts.append("Fields so far: " + ", ".join(f"{k} = {v}" for k, v in fields.items()) + ".")
            env = data.get("feasibility") or (data if name == "feasibility" else {})
            if env:
                bits = []
                if env.get("max_payload_g") is not None:
                    bits.append(f"max payload {env['max_payload_g'] / 1000:.1f} kg")
                if env.get("max_range_km") is not None:
                    bits.append(f"max range {env['max_range_km']:.1f} km")
                if env.get("max_endurance_min") is not None:
                    bits.append(f"max endurance {env['max_endurance_min']:.0f} min")
                if env.get("min_cost_usd") is not None:
                    bits.append(f"from ${env['min_cost_usd']:,.0f}")
                if bits:
                    parts.append("The engine's envelope for these inputs: " + "; ".join(bits) + ".")
                for n in env.get("notes") or []:
                    parts.append(str(n))
            missing = data.get("missing_fields") or []
            if missing:
                parts.append("Still needed: " + ", ".join(missing) + ". Tell me, for example 'range 10 km'.")
            else:
                parts.append("Nothing is missing. Say 'build' and I will run the engine.")
            return " ".join(parts)
        if name == "build":
            if data.get("ok"):
                p = data.get("performance") or {}
                return (f"Built: a {data.get('layout')} on {_fmt(p.get('prop_in'), ' in', 1)} propellers and a {p.get('cells')}S pack, "
                        f"{_fmt((p.get('auw_g') or 0) / 1000, ' kg', 2)} all-up; hover {_fmt(p.get('hover_min'), ' min', 0)}, range {_fmt(p.get('range_km'), ' km', 1)}, "
                        f"thrust-to-weight {_fmt(p.get('twr_derated'), '', 2)}; aircraft {_cost_text(data)}. "
                        f"Run {data.get('run', {}).get('run_id', '')}. Confidence {round((data.get('confidence') or {}).get('score', 0) * 100)} %.")
            return (f"The engine refused on {data.get('constraint')}: asked {data.get('asked')}; {data.get('possible')}. {data.get('reason', '')} "
                    + ("What would change the answer: " + ", ".join(data.get("what_to_relax") or []) + ". " if data.get("what_to_relax") else "")
                    + (f"Under the '{data['passes_under_profile']}' margin profile it builds; shall I switch? (I will only change margins when you ask.)" if data.get("passes_under_profile") else ""))
        if name == "explain_build":
            return str(data.get("text") or data.get("error") or "no build to explain yet")
        if name == "list_profiles":
            names = [p.get("name") for p in (data.get("profiles") or [])]
            return "Saved profiles: " + ", ".join(str(n) for n in names) + ". Say 'load profile <name>'."
        if name == "get_requirement_schema":
            return "I have the field list. Tell me what the aircraft must do, for example 'control fibre_human, payload 3 kg, range 10 km, fibre 10 km, wind moderate'."
        return json.dumps(data)[:500]


def make_client(settings: LLMSettings) -> LLMClient | None:
    """The client for the configured provider, or None when Mode 3 is off."""
    if settings.provider == "anthropic":
        return AnthropicClient(settings)
    if settings.provider == "fake":
        return RuleBasedClient()
    return None
