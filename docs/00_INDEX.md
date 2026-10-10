# 00 — Index of the Rotorforge documentation

These documents describe the **entire** application: what is built (milestone 1) and what
remains, down to the function. Each area document ends with a checklist. An item is
`- [x]` only when its code exists **and** its listed test passes.

## Documents

| # | File | Area | State at milestone 1 |
|---|---|---|---|
| — | `../CLAUDE.md` | Working rules for Claude Code | current |
| — | `../DECISIONS.md` | Decisions register (the spec) | current |
| 00 | `00_INDEX.md` | this map and the checklist conventions | current |
| 01 | `01_PRODUCT.md` | what Rotorforge is, users, modes, non-negotiables | current |
| 02 | `02_ARCHITECTURE.md` | packages, data flow, stack, environments | engine built; service/web designed |
| 03 | `03_ENGINE.md` | the engine package, function by function | built, tested; every item closed in the 03/04 round (2026-10-09) |
| 04 | `04_DATA_MODEL.md` | Pydantic schema and database schema | schema built; DB package built in the 03/04 round (see the doc for the test state) |
| 05 | `05_PHYSICS.md` | equations, assumptions, fallbacks, validation | built, tested; fallback model validated on 19 real published tables (2026-10-10); every box closed |
| 06 | `06_CATALOGUE_INGESTION.md` | source policy, pipeline, extractors, validator, promote | built; run live 2026-10-10 (first two real sourced motors); every box closed, three moved to 18 |
| 07 | `07_API.md` | FastAPI service, WebSocket for Mode 2, admin | built, tested (05–08 round) |
| 08 | `08_FRONTEND.md` | Vue 3 + Tailwind pages (not a SPA), 3D viewer | built in the 05–08 round (see the doc for the test state) |
| 09 | `09_MODE3_LLM.md` | LLM intake and explanation layer | built and tested with scripted replies and a rule-based stand-in (09–13 round); the real model's first run waits on the owner's key |
| 10 | `10_OUTPUTS.md` | BOM, firmware, wiring, build guide, placement, visual, CAD, explanations | built, every box closed (09–13 round) |
| 11 | `11_WORKSHOP.md` | workshop parts picker rules layer | built on synthetic tools; the sourced tool catalogue is the M5 acceptance |
| 12 | `12_DRONE_SOFTWARE_SITL.md` | companion software, SITL harness, unit tests | built in the 09–13 round (see the doc for the simulator run and the test state) |
| 13 | `13_TESTING.md` | test strategy, acceptance tests, CI, how to add | built; CI workflow, golden files, property tests, coverage gate |
| 14 | `14_DEPLOYMENT.md` | Docker image and Compose profiles, env, SQLite/Postgres, migrations, nginx, timers, the scrape host | built in the 14–18 round (2026-10-10): image and both profiles run, 54 deployment tests; every box closed |
| 15 | `15_MILESTONE_1_REPORT.md` | what was built, findings, limitations, change log | current |
| 16 | `16_ROADMAP.md` | milestones 2–7 with acceptance criteria (web UI early, then acquisition) | current |
| 17 | `17_ACQUISITION.md` | discovery, crawling, UC browser sessions, source and store adapters, listing matching — the scraper as owned work | built in the 14–18 round (2026-10-10); run live against the permitted hosts; every box closed (SCR-001…037) |
| 18 | `18_GATED_SOURCES.md` | sources behind a membership, key, account or permission: what the owner buys or does, exact steps, what waits (prefix GAT) | groundwork built (register, placeholders, the eCalc reader, tests); GAT-007…014 are owner actions (014: store permissions) |
| — | `SOURCES.md` | where catalogue data lives, per publisher; the access and cost register | current |

## Checklist item IDs

Every checklist item has an ID: `<AREA>-<nnn>`.

| Prefix | Area | Doc |
|---|---|---|
| ENG | engine package (schema, physics code, geometry, electrical, assembly, compat, optimise, confidence, engine) | 03 |
| PHY | physics validation against real data and physics-specific behaviour | 05 |
| DAT | data model and database | 04 |
| CAT | catalogue and ingestion | 06 |
| API | FastAPI service | 07 |
| WEB | front end | 08 |
| LLM | Mode 3 and explanations | 09 |
| OUT | outputs (BOM, firmware, wiring, guide, visual, CAD) | 10 |
| WSH | workshop layer | 11 |
| SIT | drone software and SITL | 12 |
| TST | testing | 13 |
| DEP | deployment | 14 |
| SCR | acquisition: crawling, browser sessions, source and store adapters, listing matching | 17 |
| GAT | gated sources: the register in code, placeholders, and the owner's actions that open each gate | 18 |

Item format:

```
- [ ] XXX-000  `POST /api/example`  — (format example) runs Engine.build on a RequirementSet; returns Build or Refusal
      file: rotorforge_api/routes/build.py   test: tests_api/test_build.py::test_build_returns_build_or_refusal
```

The line above is the format, not work: `XXX-000` is the only unticked box in this document and
`scripts/checklist.py` ignores the `XXX` prefix.

Rules: tick only with a passing test; never delete an item (strike it through with the
reason if it is dropped); add new items at the end of the list with the next number. A round
on a document ends with every box in it either ticked or struck through with the reason;
an item opened during a round is built in that round or struck, never left open for the owner.
A struck item keeps its ticked box and its id, with `~~` around the old text and the reason
after it, so `scripts/checklist.py` counts it as resolved. The one exception to "never left
open for the owner" is docs/18: its `GAT-007` onward are actions only the owner can take
(buying a membership, creating an account, asking a publisher), written there at the owner's
request on 2026-10-10; they stay open until the owner does them.

## Reading order for a new session

1. `CLAUDE.md` → 2. `DECISIONS.md` → 3. `15_MILESTONE_1_REPORT.md` → 4. `16_ROADMAP.md` →
5. the area doc for the chosen item (03–14, 17); 18 before touching any gated source.
