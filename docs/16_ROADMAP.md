# 16 — Roadmap

Milestones are ordered so that every step produces something usable and — at the owner's
instruction (2026-10-09) — so that the **web UI arrives early**: Rotorforge is a web tool,
and every later milestone is then visible and testable through its pages. Each milestone
lists the checklist items it closes (IDs in the area docs) and the acceptance criterion
that declares it done. Pick work top-down; within a milestone the items are in dependency
order.

Testing standard throughout: `pytest` runs everything; the pages are tested with Playwright
through `pytest-playwright`; the API with httpx (curl for smoke checks); acquisition on
saved fixtures with no network (13, 17).

## M1 — Engine core on synthetic data — DONE
Acceptance: `pytest -q` green (61); `python demo.py` runs the fourteen scenarios, including the margin-profile and design-lifetime ones. ✔

## M2 — Web UI and API on the JSON catalogue (Modes 1 and 2) — API DONE 2026-10-10 (05–08 round); web pages in the same round
Items: DEP-003, DEP-007, API-001…017 (all closed 2026-10-10, persistence through `rotorforge_db` since the database package already existed; API-010 folded into WSH-013), WEB-001, WEB-002, WEB-003, WEB-004, WEB-006, WEB-008, WEB-009, WEB-014, WEB-015, WEB-017, WEB-018, WEB-019, TST-011, TST-007 (closed), TST-008.
Runs on the synthetic fixture until M3 fills the catalogue, and every page says so (WEB-019).
Acceptance: `make api` serves the pages; in Mode 1 a user loads the fibre profile and lands on a result page with parts, proofs, performance, confidence, margins and the 3D visual; in Mode 2 typing 5 kg on a 3-inch shows the refusal with the possible number as they type; the BOM for 10 aircraft downloads; the fixture banner is visible; `pytest tests_api tests_web` green in headless Chromium.

## M3 — Acquisition and the real catalogue for the six reference aircraft
Items: SCR-001…029, SCR-031, SCR-033, SCR-034, DAT-023, DAT-025, TST-005, WEB-010, WEB-012, WEB-020, DEP-008, and the owner-gated items GAT-007…013 (docs/18). Closed in the 05–08 round (2026-10-10): CAT-011 (first two real sourced motors), CAT-016…019, CAT-021…024, PHY-002 (19 real tables), PHY-005, PHY-006, API-011, TST-012; CAT-012, CAT-013 and PHY-004 moved to docs/18 (gated); CAT-014, CAT-015, CAT-020 and PHY-003 struck with reasons (duplicates of SCR items, or the milestone itself).
Acceptance: the access and cost register has no `unknown` row (true on 2026-10-10: thirteen rows, every host's terms read); `demo.py --catalogue catalog_data/sourced` and the web UI build all six aircraft from sourced parts (≥ 150 sourced components, the former CAT-020); the training aircraft need no frame spec; every number traceable to a source URL; every sourced part has at least one US listing with a dated price; the residual report in 15 extended to 3–10 inch propellers once GAT-008 or GAT-012 opens; KRC flight logs (speed, power, mass) imported through the measured-data path to validate the drag-area scaling (the former PHY-003), owner data.

## M4 — Engine hardening and performance — engine items DONE 2026-10-09 (03/04 round)
Items: ENG-002, ENG-029, ENG-035, ENG-132, ENG-133, ENG-030, ENG-031, ENG-032, ENG-033, ENG-034, ENG-041, ENG-042, ENG-043, ENG-054, ENG-055, ENG-063, ENG-064, ENG-071…075, ENG-081…083, ENG-091, ENG-103…107, ENG-111, ENG-112, ENG-121…123, TST-003 (all closed), PHY-005 and PHY-006 (closed 2026-10-10); remaining: TST-004, TST-006.
Acceptance: < 1 s per build on a 2,000-part fixture (measured 0.2–0.9 s ✔); alternatives include both layouts when feasible ✔; swap-and-reevaluate works ✔; run metadata on every result ✔.

## M5 — Database, deployment, admin, remaining outputs and the workshop
Items: DAT-010…027 and ENG-092 (closed 2026-10-09 in the 03/04 round), API-002, API-005, API-007, API-014, API-015, CAT-021, CAT-022 and OUT-010 (closed 2026-10-10 in the 05–08 round), DEP-001, DEP-002, DEP-004, DEP-005, DEP-006 (the timer for `jobs.nightly_validation`), TST-009, TST-010, SCR-030, SCR-032, WEB-007, WEB-011, WEB-013, WEB-016, OUT-011…015, OUT-020…022, WSH-002, WSH-003, WSH-010…014 (WSH-013 carries the workshop endpoint, formerly API-010).
Acceptance: `docker compose --profile sqlite up` serves the app; the same suites green on Postgres; builds persisted with run ids; policy versioned from the admin page; listing history and the scheduled refresh running with the status report; a user swaps a part and everything recomputes; the build guide downloads; the workshop list for 10 aircraft and 2 technicians is produced.

## M6 — Mode 3 and explanations
Items: LLM-002…011, WEB-005.
Acceptance: a scripted conversation fills every field for each reference aircraft and builds; no number in the LLM's text is absent from tool results; the engine's refusals are relayed verbatim.

## M7 — CAD, 3D models and drone-side software
Items: OUT-016…019, SIT-001…010.
Acceptance: STEP/STL for the spool mount and release bracket of the fibre build; SITL flies the generated parameters with failsafe = land; the Model 3 state machine passes its unit tests and a simulated mission.

## Standing items (any milestone)
- Keep DECISIONS.md the authority; record every deliberate deviation in 15's change log.
- Re-run the acceptance set after any physics or policy change.
- Never let a fixture value into `catalog_data/`.
- Never fetch a source whose access register row is `unknown`; never leave a paid source unflagged (17). The ingest CLI enforces the first half (CAT-024).
- Gated sources (docs/18) are opened by the owner, in the order 18 §18.5; each opening turns a GAT item into ordinary engineering items (SCR-017, CAT-012, SCR-024, SCR-016).
