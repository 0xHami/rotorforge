"""rotorforge_llm: the language model in front of the engine (Mode 3 intake) and behind it (English explanations).

It never computes, never picks a part, never touches the policy or the catalogue. Every number it says comes from a
tool result or from the user; `validate.py` strips any other number before the reply leaves the session. Everything
works with the model off: the deterministic templates in `rotorforge_engine.outputs.explain` are the fallback, and a
rule-based stand-in (`RuleBasedClient`) drives the same tool loop without an API key so the loop, the guardrails and
the UI can be tested (docs/09_MODE3_LLM.md).
"""
from .client import (
           AnthropicClient,
           LLMClient,
           LLMSettings,
           Reply,
           RuleBasedClient,
           ScriptedClient,
           TextOut,
           ToolUse,
           Usage,
           make_client,
)
from .explain import explain_with_llm
from .intake import IntakeSession, Turn, mentions_margins
from .tools import TOOL_NAMES, ToolExecutor, tool_definitions
from .validate import collect_numbers, numbers_in, strip_unknown_numbers

__all__ = [
           "TOOL_NAMES",
           "AnthropicClient",
           "IntakeSession",
           "LLMClient",
           "LLMSettings",
           "Reply",
           "RuleBasedClient",
           "ScriptedClient",
           "TextOut",
           "ToolExecutor",
           "ToolUse",
           "Turn",
           "Usage",
           "collect_numbers",
           "explain_with_llm",
           "make_client",
           "mentions_margins",
           "numbers_in",
           "strip_unknown_numbers",
           "tool_definitions",
]
