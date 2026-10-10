# 16 — Roadmap

Milestones are ordered so that every step produces something usable. Each lists the
checklist items it closes (IDs in the area docs) and the acceptance criterion that
declares it done. Pick work top-down; within a milestone the items are in dependency order.

## M1 — Engine core on synthetic data — DONE
Acceptance: `pytest -q` green (61); `python demo.py` runs the fourteen scenarios, including the margin-profile and design-lifetime ones. ✔

## M2 — Real catalogue for the six reference aircraft
Items: CAT-011, CAT-012, CAT-013, CAT-014 (T-Motor, Hobbywing, Holybro, Tattu, iFlight, GEPRC, HQProp, Gemfan, APC), CAT-016, CAT-017, CAT-018, CAT-019, CAT-020, CAT-023, PHY-002, PHY-003, PHY-004, TST-005.
Acceptance: `demo.py --catalogue catalog_data/sourced` builds all six aircraft from sourced parts; the training aircraft need no frame spec; every number traceable to a source URL; residual report in 15 updated.

## M3 — Engine hardening and performance
Items: ENG-002, ENG-029, ENG-035, ENG-132, ENG-133, ENG-030, ENG-031, ENG-032, ENG-033, ENG-034, ENG-041, ENG-042, ENG-054, ENG-055, ENG-063, ENG-064, ENG-071…075, ENG-081…083, ENG-091, ENG-103…107, ENG-111, ENG-112, ENG-121…123, PHY-005, PHY-006, TST-003, TST-004, TST-006.
Acceptance: < 1 s per build on a 2,000-part fixture; alternatives include both layouts when feasible; swap-and-reevaluate works; run metadata on every result.

## M4 — Database, API and deployment
Items: DAT-010…022, API-001…016, DEP-001…007, TST-007, TST-009, TST-010.
Acceptance: `docker compose --profile sqlite up` serves `/api/build`; same suite green on Postgres; builds persisted with run ids; policy versioned from the API.

## M5 — Front end (Modes 1 and 2) and outputs
Items: WEB-001…004, WEB-006…012, WEB-014…018, OUT-010…015, OUT-020…022, WSH-002, WSH-003, WSH-010…014, TST-008.
Acceptance: a user builds the fibre platform in Mode 2 with live feasibility, swaps a part, downloads the BOM for 10 aircraft and the guide; the workshop list for 10 aircraft and 2 technicians is produced.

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
