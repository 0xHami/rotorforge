"""Mode 3 session (LLM-004, LLM-005, LLM-009, LLM-011): the tool loop with field state, validation and guardrails.

One `IntakeSession` per conversation. `handle(user_text)` appends the user's message, lets the model call tools until
it answers in text (bounded rounds), validates the text (no numbers that are not in a tool result or the user's own
words), and returns a `Turn` with the reply, the field state, the latest feasibility and result, warnings and the
token usage so far. The margin guardrail is enforced in the executor from `mentions_margins(user_text)`: the model can
only set margin fields in a turn where the user asked about margins.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rotorforge_engine import Engine, RequirementSet
from rotorforge_engine.schema import Build, Refusal

from .client import LLMClient, LLMSettings, Usage
from .tools import ToolExecutor, result_dict, tool_definitions, tool_result_block
from .validate import collect_numbers, strip_unknown_numbers

PROMPTS = Path(__file__).parent / "prompts"
_MARGIN_WORDS = re.compile(r"\b(margins?|margin profile|conservative|standard profile|minimal|aggressive|less safety|more safety|headroom|override|derate)\b", re.IGNORECASE)


def mentions_margins(text: str) -> bool:
    """Did the user bring up margins in this message? Only then may the model touch margin fields."""
    return bool(_MARGIN_WORDS.search(text or ""))


def load_prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text()


@dataclass
class Turn:
    reply: str
    fields: dict[str, Any]
    missing_fields: list[str]
    feasibility: dict[str, Any] | None
    result: dict[str, Any] | None
    tool_calls: list[str]
    warnings: list[str] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    stripped_numbers: list[str] = field(default_factory=list)


class IntakeSession:
    """The conversation state for one user. Assumes the client follows the messages/tools contract of `client.py`."""

    def __init__(self, client: LLMClient, engine: Engine, profiles: Callable[[], list[dict[str, Any]]] | None = None,
                 on_result: Callable[[Build | Refusal, RequirementSet], None] | None = None, load_build: Callable[[str], Build | None] | None = None,
                 settings: LLMSettings | None = None, system_prompt: str | None = None, max_tool_rounds: int = 8) -> None:
        self.client = client
        self.settings = settings or LLMSettings()
        self.executor = ToolExecutor(engine, profiles, on_result, load_build)
        self.system = system_prompt if system_prompt is not None else load_prompt("intake")
        self.tools = tool_definitions()
        self.messages: list[dict[str, Any]] = []
        self.turns: list[Turn] = []
        self.usage = Usage()
        self.max_tool_rounds = max_tool_rounds
        self._pool: set[float] = set()  # every number any tool result or user message has carried

    @property
    def fields(self) -> dict[str, Any]:
        return self.executor.fields

    def handle(self, user_text: str) -> Turn:
        user_asked_margins = mentions_margins(user_text)
        collect_numbers(user_text, self._pool)
        self.messages.append({"role": "user", "content": user_text})
        tool_calls: list[str] = []
        warnings: list[str] = []
        text = ""
        for _ in range(self.max_tool_rounds):
            reply = self.client.create(self.system, self.messages, self.tools)
            self.usage.add(reply.usage)
            self.messages.append(reply.as_message())
            if not reply.tool_uses:
                text = reply.text
                break
            results = []
            for tu in reply.tool_uses:
                out = self.executor.execute(tu.name, tu.input, user_asked_margins)
                tool_calls.append(tu.name)
                if out.get("error"):
                    warnings.append(f"{tu.name}: {out['error']}")
                collect_numbers(out, self._pool)
                results.append(tool_result_block(tu.id, out))
            self.messages.append({"role": "user", "content": results})
            if reply.text:
                text = reply.text  # text that came with the tool call; replaced by the final answer when one follows
        else:
            text = text or "I could not finish that in one go; please rephrase or tell me the fields directly."
            warnings.append(f"tool loop stopped after {self.max_tool_rounds} rounds")
        clean, stripped = strip_unknown_numbers(text, self._pool)
        if stripped:
            warnings.append("numbers not in any tool result were removed from the reply: " + ", ".join(stripped))
        result = result_dict(self.executor.last_result) if self.executor.last_result is not None and "build" in tool_calls else None
        turn = Turn(reply=clean, fields=dict(self.executor.fields), missing_fields=self.executor.missing_fields(),
                    feasibility=self.executor.last_feasibility, result=result, tool_calls=tool_calls, warnings=warnings,
                    usage=self.usage.as_dict(self.settings), stripped_numbers=stripped)
        self.turns.append(turn)
        return turn

    def transcript(self) -> list[dict[str, Any]]:
        """User and assistant text only (tool traffic left out), for the page."""
        out: list[dict[str, Any]] = []
        for m in self.messages:
            c = m.get("content")
            if m["role"] == "user" and isinstance(c, str):
                out.append({"role": "user", "text": c})
            elif m["role"] == "assistant" and isinstance(c, list):
                texts = [b["text"] for b in c if b.get("type") == "text" and b.get("text")]
                if texts:
                    out.append({"role": "assistant", "text": "\n".join(texts)})
        return out
