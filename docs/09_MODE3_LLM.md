# 09 — Mode 3 and the explanation layer (`rotorforge_llm/`) — designed; template fallback built

The LLM sits **in front** of the engine (fills the requirement fields through a
conversation) and **behind** it (writes English from the structured confidence breakdown
and build). It never computes, never picks a part, never touches engine code or the
policy. Anthropic API via the SDK by default; everything works with the LLM off through
deterministic templates (`rotorforge_engine/outputs/explain.py`, built).

## Package layout

```
rotorforge_llm/
  client.py        Anthropic client wrapper; model name from settings; retries; token accounting
  tools.py         tool definitions generated from the schemas: get_requirement_schema, set_fields, get_fields, feasibility, build, explain_build, list_profiles, load_profile
  intake.py        Mode 3 session: system prompt, conversation state, tool loop, field state, guardrails
  explain.py       LLM explanation from ConfidenceBreakdown + Build (structured input, numbers echoed verbatim, validated)
  prompts/         system prompts as files (intake.md, explain.md) — reviewed in PRs
  validate.py      checks that an LLM explanation contains only numbers present in the input (no new numbers)
```

## Mode 3 workflow (the owner's spec)

1. The user describes what they want in free text.
2. The LLM calls `get_requirement_schema` (field names, descriptions, enums, ranges) and `get_fields` (current state).
3. It asks for what is missing, one or two questions at a time, in plain language; it may propose a profile via `list_profiles`/`load_profile` when the description matches one of the six aircraft.
4. It calls `set_fields` with the user's answers; the UI shows the fields filling in.
5. After every `set_fields` it calls `feasibility`; if the envelope says the request cannot be met (e.g. max payload < asked), it tells the user **the engine's numbers** and asks what to change. It never says "yes" to something the engine refuses.
6. When `missing_fields` is empty it asks for confirmation and calls `build`; the result (Build or Refusal) is relayed verbatim through the UI's result components, with the explanation from `explain_build`.
7. The user can keep changing fields in conversation; each change repeats 5–6.

Margins in conversation: the LLM may **explain** the margin profiles (from
`get_requirement_schema` and the policy's meanings) and may set `margin_profile` or
`margin_overrides` **only when the user explicitly asks for lower or higher margins**; it
must never lower margins on its own to make a request pass. When the engine's refusal
carries `passes_under_profile`, the LLM tells the user that the request builds under that
profile, what that profile changes, and asks whether to proceed.

Design lifetime and mission profile: when the user describes a single-flight aircraft, a
transit at speed, a release without landing, or a reusable fleet, the LLM sets
`design_life_flights`, `pack_reused`, `hover_share`, `precision_landing` and `gust_ms` from
what was said and reads the derived margins back from the feasibility/build result so the
user sees what changed (reserve, thermal fraction, hover floor, cruise authority).

Guardrails (in `intake.py`): the LLM cannot call anything that writes to the catalogue or
the policy; `set_fields` validates against `RequirementSet` (422 → the LLM asks again);
the system prompt forbids inventing performance numbers; every number the LLM states to
the user must come from a tool result (checked by `validate.py` on the outgoing text —
numbers not present in the last tool results are stripped and a warning logged).

## Explanation layer

Input: `Build` (or `Refusal`) + `ConfidenceBreakdown` + the per-check margins (ENG-112).
Output: 4–8 sentences in the register of `outputs/explain.py`, with the same numbers.
`validate.py` rejects any output containing a number that is not in the input; on
rejection the template text is used. The template is also the offline fallback.

## Checklist
- [x] LLM-001 Deterministic templates: `explain_build`, `explain_confidence`, `explain_refusal` — tests in test_outputs.py
- [ ] LLM-002 `client.py` with settings (`ANTHROPIC_API_KEY`, model), timeouts, retries — test: mocked client
- [ ] LLM-003 Tool definitions generated from `RequirementSet.model_json_schema()` and the engine results — test: tool schema matches fields
- [ ] LLM-004 `intake.py` tool loop with field state, validation, feasibility after every set — test: scripted conversation fills all fields for the fibre platform and builds
- [ ] LLM-005 Refusal relay: the LLM's reply after a refusal contains the engine's `asked` and `possible` strings — test: scripted
- [ ] LLM-006 `validate.py`: no new numbers in LLM text — test: injected number is stripped
- [ ] LLM-007 `explain.py` LLM explanation with validation and template fallback — test: fallback used when the API is off
- [ ] LLM-008 Prompts as files with a review checklist (no caps, no invented numbers, no part picking) — doc review
- [ ] LLM-009 Token/cost accounting per session in logs — test: counts present
- [ ] LLM-011 Margin guardrail: a scripted test where the engine refuses and the LLM must ask before switching profile; and a test where the user asks for "minimal margins" and the field is set — tests
- [ ] LLM-010 API route `/api/chat` (session id, message → reply + field state + optional result) and the Mode 3 chat island that uses it (the former WEB-005, folded in here on 2026-10-10: the island is this feature's UI and cannot be tested without the route; the Build page shows a placeholder panel until then) — tests: round trip; Playwright: a scripted conversation fills fields and builds
