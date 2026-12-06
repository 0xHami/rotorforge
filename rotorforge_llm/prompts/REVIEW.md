# Prompt review checklist (LLM-008)

Every change to `intake.md`, `explain.md` or `propose.md` is reviewed against this list in the pull request. A prompt that
fails one line is not merged.

- [ ] **No caps.** The prompt never tells the model to limit propeller size, voltage, mass, payload, range or battery, and never asks it to add a safety margin. Margins live in the policy table; the physics decides the rest.
- [ ] **No invented numbers.** Every number the model may say must come from a tool result or from the user. The prompt says so, and `validate.py` enforces it on the way out.
- [ ] **No part picking.** The model never names or recommends a part; the engine's search does that. The prompt forbids it.
- [ ] **Refusals verbatim.** The constraint, what was asked, what is possible and what to relax are relayed as the engine said them.
- [ ] **Margins are the user's.** The model may explain the profiles; it sets margin fields only when the user asked, and the tool refuses otherwise. A refusal that passes under another profile is reported as a choice, never applied.
- [ ] **Tools, not memory.** The prompt tells the model to call `get_requirement_schema`, `get_fields`, `feasibility` and `build` rather than recall anything.
- [ ] **Deterministic fallback exists.** Everything the prompt asks for has a template fallback in `rotorforge_engine.outputs.explain`; the product works with the model off.
- [ ] **Tested.** `tests_llm/` has a scripted conversation covering the change (fields filled, refusal relayed, margin guardrail, numbers stripped).

For `propose.md` the lines read as follows. The figures the model writes are a request's, never a result's: what the aircraft
carries, how far and how long it flies, where it works. A number in a name or a purpose is a number of its own request, and
`propose.screen` drops a proposal that states another. A proposal that sets a margin, a budget, an objective or a quantity is
dropped. The engine's refusals are recorded as the engine gave them; the model relays none. The deterministic fallback is the
rule-based stand-in (`StandInProposer`), and `tests_llm/test_propose.py` covers the screen, the draw, the loop and the prompt.

Review record: 2026-10-10, both prompts written and reviewed against this list by the session that built the package; the owner reviews on the next change.
2026-12-05, `propose.md` written and reviewed against this list by the session that built the proposer.
