# 09 — Mode 3 and the explanation layer (`rotorforge_llm/`) — built (09–13 round, 2026-10-10)

The LLM sits **in front** of the engine (fills the requirement fields through a
conversation) and **behind** it (writes English from the structured confidence breakdown
and build). It never computes, never picks a part, never touches engine code or the
policy. Anthropic API via the SDK when a key is configured; everything works with the LLM
off through deterministic templates (`rotorforge_engine/outputs/explain.py`), and the whole
tool loop, the guardrails and the page can be exercised without a key through a rule-based
stand-in that is not a language model and says so in every reply.

**What has and has not been run.** Every item below is built and tested with scripted replies
and the stand-in (`tests_llm/`, `tests_api/test_chat.py`, `tests_web/test_chat.py`); the
Anthropic path is constructed in tests but never called (sockets are blocked there). The first
real conversation runs when the owner sets the key (docs/18 GAT-008). The prompts were
reviewed against `prompts/REVIEW.md` once; the owner reviews on the next change.

## Package layout (as built)

```
rotorforge_llm/
  client.py        LLMClient protocol; AnthropicClient (SDK, model/timeout/retries from LLMSettings, token usage per call);
                   ScriptedClient (prepared replies, tests); RuleBasedClient (the stand-in: `field: value` text -> the same tools);
                   LLMSettings.from_env; Usage with cost only when prices are configured (never a guessed price)
  tools.py         tool definitions from RequirementSet.model_json_schema() (the eight tools) and ToolExecutor: validation,
                   margin guardrail, feasibility after every set_fields, build, explain, profiles
  intake.py        IntakeSession: messages, bounded tool loop, number validation on the way out, Turn with fields/missing/
                   feasibility/result/warnings/usage; mentions_margins()
  explain.py       explain_with_llm(result, client): structured input, 4-8 sentences, every number from the input, template fallback
  validate.py      numbers_in, collect_numbers, is_allowed, strip_unknown_numbers
  prompts/         intake.md, explain.md (system prompts), REVIEW.md (the review checklist, LLM-008)
rotorforge_api/routes/chat.py   POST /api/chat, GET/DELETE /api/chat/{session_id} (LLM-010)
rotorforge_web/src/islands/ModeChat.vue   the conversation island on /build?mode=chat
```

## Providers and settings

| Variable | Meaning |
|---|---|
| `LLM_PROVIDER` | `anthropic`, `fake` (the rule-based stand-in) or `off`. Unset: `anthropic` when `LLM_ENABLED=true` and a key is set, else `off`. |
| `LLM_ENABLED`, `ANTHROPIC_API_KEY` | turn the real model on (docs/18 GAT-008 is the owner's step) |
| `ROTORFORGE_LLM_MODEL` | model id; default `claude-sonnet-5-5` |
| `ROTORFORGE_LLM_TIMEOUT_S`, `ROTORFORGE_LLM_MAX_RETRIES` | SDK timeout and retries (60 s, 2) |
| `ROTORFORGE_LLM_PRICE_IN_PER_MTOK`, `ROTORFORGE_LLM_PRICE_OUT_PER_MTOK` | dollars per million tokens; without them usage reports tokens and `cost_usd: null` with a note |

With the provider off, `POST /api/chat` answers 503 and says how to turn it on; the Build page's Mode 3 tab shows the
same. The stand-in exists for development and tests: it reads `field: value` pairs, a few words (calm / moderate /
strong, hexa / quad, the control-system names, "load profile <name>", "build", "explain", "which profiles") and nothing
else, and drives exactly the same tools through exactly the same loop as the model, so what the tests prove about the
guardrails and the relay holds for the real model too. It is not a substitute for the model's language understanding
and every reply says so.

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

Guardrails (as built, in `tools.py` and `intake.py`): the eight tools are the only things the model can do and none
writes to the catalogue or the policy; `set_fields` validates against `RequirementSet` and returns the errors for the
model to ask again (the fields that did validate are kept); margin fields are refused unless the user's own message
in that turn mentions margins (`mentions_margins`), with an explanation the model must relay; every `set_fields` and
`load_profile` result carries the engine's feasibility envelope, so the model always has the numbers it may quote;
the tool loop is bounded (eight rounds); on the way out `validate.py` strips every number that is not in a tool result
or in the user's own words (integers 0–10 are allowed as ordinals; a known number re-rounded or rescaled by 1000 or 100
is not invention) and the turn carries a warning naming what was removed.

## Explanation layer (as built)

Input: `Build` (or `Refusal`) → `explanation_input()`: the template text plus the structured numbers (layout, propeller,
cells, all-up mass, hover, range, thrust-to-weight, climb, landing voltage, costs, confidence, proofs needing attention).
Output: 4–8 sentences in the register of `outputs/explain.py`. The text is accepted only if every number in it is in the
input and the sentence count is within bounds; otherwise the template is returned with the reason. `GET
/api/builds/{run_id}/explain?llm=true` reports `source` (`template`, the model id, or `rule-based-fake`), `provider` and
the warnings.

## Checklist
- [x] LLM-001 Deterministic templates: `explain_build`, `explain_confidence`, `explain_refusal` — tests in test_outputs.py
- [x] LLM-002 `client.py` with settings (`LLM_PROVIDER`, `ANTHROPIC_API_KEY`, model, timeout, retries, optional prices), the Anthropic client constructed but never called in tests, the scripted client and the rule-based stand-in — test: tests_llm/test_llm.py::test_settings_and_client_selection
- [x] LLM-003 Tool definitions generated from `RequirementSet.model_json_schema()` (the API's `/api/tools` now imports them) and the compact field list for the model — test: test_tool_definitions_come_from_the_requirement_schema
- [x] LLM-004 `intake.py` tool loop with field state, validation, feasibility after every set — test: test_scripted_conversation_fills_the_fibre_fields_and_builds (two turns fill the fibre platform and build a hexa)
- [x] LLM-005 Refusal relay: the reply after a refusal contains the engine's `asked` and `possible` strings — tests: test_refusal_is_relayed_with_asked_and_possible; the stand-in does the same in test_rule_based_client_fills_fields_builds_and_explains
- [x] LLM-006 `validate.py`: no new numbers in the model's text — test: test_numbers_not_in_any_tool_result_are_stripped (an invented "42 minutes" and "$77" are removed and reported)
- [x] LLM-007 `explain.py` LLM explanation with validation and template fallback — test: test_explanation_falls_back_to_the_template_unless_the_text_is_clean (off → template; invented number → template; too short → template; clean → the model's text)
- [x] LLM-008 Prompts as files with a review checklist (no caps, no invented numbers, no part picking, refusals verbatim, margins are the user's) — `prompts/REVIEW.md`, reviewed 2026-10-10; test: test_prompts_are_files_with_a_review_checklist
- [x] LLM-009 Token/cost accounting per session (tokens, calls, cost only when prices are configured) in every turn and in `/api/chat` — test: test_usage_is_accounted_per_session_and_priced_only_when_configured
- [x] LLM-011 Margin guardrail: the model's attempt to set `margin_profile` without being asked is refused and reported; "use minimal margins" sets it; a refusal that passes under another profile is reported as a question, never applied — tests: test_margins_are_only_set_when_the_user_asked, test_rule_based_stand_in_reports_passes_under_profile_without_switching
- [x] LLM-010 API route `/api/chat` (session id, message → reply, fields, missing, feasibility, result persisted as a run, tool calls, warnings, usage, transcript; 503 with instructions when off) and the Mode 3 chat island on `/build?mode=chat` (the former WEB-005) — tests: tests_api/test_chat.py (round trip, refusal relay and margins over HTTP, 503 without a provider, the explain route through the stand-in); Playwright: tests_web/test_chat.py::test_mode3_conversation_fills_fields_and_builds
