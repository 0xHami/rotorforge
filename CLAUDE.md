# CLAUDE.md — how to work in the Rotorforge repository

Rotorforge is a deterministic, physics-based drone parts picker (quad and hexa, any size)
plus a workshop parts picker. It is a product of Kohi Research Corporation (KRC).
This file is read first by Claude Code. It tells you what the project is, where the
specification lives, the rules that are never broken, and how to pick up work.

## 1. Read these before doing anything

Read in this order. Each file is the authority for its area; `DECISIONS.md` wins on conflicts.

| Order | File | What it is |
|---|---|---|
| 1 | `DECISIONS.md` | The decisions register. Product scope and rules agreed with the owner. Change a decision here first, then the code. |
| 2 | `docs/00_INDEX.md` | Map of all documents, the ID scheme for checklist items, and how to update them. |
| 3 | `docs/15_MILESTONE_1_REPORT.md` | What exists today, what was learned, known limitations. |
| 4 | `docs/16_ROADMAP.md` | Milestones 2 onward with acceptance criteria. Pick work from here. |
| 5 | `docs/02_ARCHITECTURE.md` | Packages, data flow, stack, environments. |
| 6 | The document for the area you are working on (`docs/03`–`docs/14`, `docs/17`). Every function in the app is listed there with its status and checklist ID. |
| 7 | `docs/18_GATED_SOURCES.md` before touching any source that needs a membership, API key, account or permission: what the owner has to buy or do, and which items wait on it. |

`docs/SOURCES.md` is the register of where catalogue data comes from. `README.md` is the
quick start for humans.

## 2. Rules that are never broken

1. **The engine is deterministic physics.** No LLM, heuristic text, or guess inside
   `rotorforge_engine/`. The LLM sits in front (Mode 3 intake) and behind (English
   explanations) and never changes a number or picks a part.
2. **No caps on anything.** Not propeller size, voltage, mass, payload, range or battery.
   The only limits are physics and what the catalogue contains. Never add a numeric cap
   "for safety"; add a policy value with a meaning instead.
3. **Nothing unsourced enters a build.** Every spec field carries provenance (source id,
   derivation, date). Reliable = the manufacturer's own documentation or a professional
   database (eCalc included under private use). Reseller pages, forums, video, memory and
   conversation are not sources. `Catalogue.is_sourced()` is the gate; do not bypass it.
4. **Every margin lives in the policy table** (`rotorforge_engine/policy.py`,
   `catalog_data/policy/default.json`), with a one-line meaning. No hard-coded margins.
   Margins are defaults the user may change per build (margin profiles `conservative` /
   `standard` / `minimal` and `margin_overrides`, inside `Policy.override_limits`); physics
   constants are not user-adjustable. Margins are also derived from the design lifetime and
   mission profile (`rotorforge_engine/margins.py`); every result records the margins it used
   and where each derived value came from.
5. **A missing figure is UNVERIFIED, never a silent pass.** Compatibility proofs compare
   field against field and say when a field is absent.
6. **Refusals carry numbers**: the constraint, what was asked, what is possible, the
   nearest build, what to relax. A build the numbers do not support is never returned.
7. **No invented spares, failure rates or prices.** Spares are user policy; battery count
   is computed from the sortie schedule; prices come from listings or are "unpriced".
8. **Quad and hexa only. Payload means cargo only.** Spool, compute, cameras, release and
   lights are aircraft mass, itemised.
9. **USD, US shipping, no regulatory layer** in v1 (owner holds permits). Store criterion
   is "ships to the US" only.
10. **Tests prove behaviour.** Every function listed in the docs has a checklist item that
    is ticked only when its test passes. The acceptance tests in
    `tests/test_acceptance.py` are the definition of "the engine works".
11. **Acquisition respects the source and is recorded** (`docs/17_ACQUISITION.md`). Official
    APIs and structured endpoints before a browser; the browser is undetected-chromedriver
    (UC) on real Chrome, one request at a time per host; robots.txt is honoured unless the
    owner records an exception in `docs/SOURCES.md`; a block is stopped and flagged, never
    fought (no CAPTCHA services, no proxy pools by default); every paid source is flagged
    with its cost; every fetched page is saved verbatim. Playwright is for UI tests, not
    for scraping.

## 3. Working method

- Pick an item from `docs/16_ROADMAP.md` (or an unticked `- [ ]` item in the area doc).
  Items have IDs like `API-007`. Reference the ID in commits.
- Before writing code, read the area doc's section for that item: it gives the file, the
  signature, the behaviour and the acceptance test to write.
- Write the test first when the item lists one. Run `pytest -q` before and after.
- When the item is done: tick it (`- [x]`) in the area doc, add a line to the milestone
  report's change log if behaviour changed, and keep `DECISIONS.md` in sync if a decision
  was touched.
- Synthetic data lives only under `tests/fixtures/`. **Never copy fixture values into
  `catalog_data/`.** Real data enters only through the ingestion pipeline with provenance.
- Scrapers and the eCalc extractor run on KRC machines, not in a sandbox. Save every
  fetched page verbatim under `catalog_data/raw/`. Acquisition code is tested on saved
  pages under `tests_scrape/fixtures/`; no test opens the network.
- **Development cadence (the owner's method).** The owner names one area doc per round.
  For that doc: 1. analyse what is built; 2. cross-reference its checklist with the code
  and correct whichever is wrong; 3. make sure tests exist for everything built and run
  them (pytest; Playwright for pages, curl for endpoints when useful); 4. build the
  remaining checklist items with their tests and run them; 5. when something missing,
  better or worth adding comes up, build it and add a checklist item for it; 6. update
  the doc and the milestone report, then summarise in chat what was done. Docs are
  updated before code is written, never after.
- Keep `rotorforge_engine` free of web, database and LLM dependencies. FastAPI, SQLAlchemy,
  Vue and the Anthropic SDK live in their own packages on top of it (see architecture).

## 4. Commands

```
pip install -e ".[dev,ingest,api]"    # engine + ingestion tooling + API
pip install -r requirements.txt       # everything (mirrors the pyproject extras)
pytest -q                             # 484 tests after the 14–18 round (engine, database, API, LLM, acquisition, deployment, SITL, web; the 8 simulator tests and the 4 Docker-backed deployment tests run when Docker and the image exist); must stay green
ruff check . && python scripts/typecheck.py      # the CI lint gate (pinned rules in pyproject) and the mypy ratchet
ROTORFORGE_TEST_PG_URL=postgresql+asyncpg://postgres:rotorforge@localhost:55432/rotorforge pytest tests_db tests_api   # Postgres leg; skipped otherwise
#   docker run -d --rm --name rotorforge-pg -e POSTGRES_PASSWORD=rotorforge -e POSTGRES_DB=rotorforge -p 55432:5432 postgres:16   (then docker stop rotorforge-pg)
playwright install chromium           # browser for the web UI tests (pytest-playwright)
(cd rotorforge_web && npm ci && npm run build)   # Vite assets for the pages and tests_web (node 22; on the dev machine it is in ~/.local/bin)
uvicorn rotorforge_api.main:app --reload         # the API and the pages on http://127.0.0.1:8000, serving catalog_data/sourced and nothing else (every build refuses until the acquisition runs fill it; the synthetic fixture is test-only)
LLM_PROVIDER=fake uvicorn rotorforge_api.main:app        # Mode 3 with the rule-based stand-in (no key); LLM_ENABLED=true + ANTHROPIC_API_KEY for the model (09)
python scripts/typecheck.py [--update]           # mypy ratchet on the engine against .mypy-budget (TST-009); --update lowers the budget
pytest tests/test_golden.py --update-golden      # approve a changed acceptance result (TST-006); commit the golden file
make sitl && make sitl-test                      # ArduPilot SITL image and the simulator-backed tests (12); plain `pytest tests_sitl` for the unit tests
python -m rotorforge_engine.catalog.ingest.cli --help      # file | validate | promote | audit | nightly | listings | measured (url only checks the register and points to the scrape CLI: the engine never fetches)
python -m rotorforge_scrape.gated status         # which gated sources (docs/18) are open on this machine; `steps <key>` prints the owner's to-do list
python -m rotorforge_scrape.cli --help           # acquisition CLI (17): discover | specs | fetch | listings | fx | match | status | robots | sources; --dry-run plans without the network
pytest tests_scrape --live                       # the three live acquisition tests (KRC machine; CHROME_BINARY and UC_PROFILE_DIR for the browser one; snap Chromium: profile under ~/snap/chromium/common)
python demo.py                        # the fourteen acceptance scenarios on the synthetic fixture
python scripts/checklist.py --open ENG           # checklist progress; open items for an area
python -m rotorforge_engine.catalog.ingest.migrate_contractor --src <dir> --out catalog_data/candidates
```

## 5. Conventions

- Python 3.12+, type hints everywhere, Pydantic v2 models for anything that crosses a
  boundary, dataclasses inside the engine.
- Units: SI inside the physics (N, W, m, kg, s); grams, mm, inches, mAh at the boundaries
  because that is how parts are published. Convert at the edge, never mid-calculation.
- Component ids are `RF-<CAT>-<hash8>` from `sha1(brand|mpn)`. Never reuse the contractor's
  `KRC-` ids.
- Every public function has a docstring that states what it assumes. If it uses a fallback
  (momentum theory, policy mass estimate), it must say so in its returned notes.
- Prefer small pure functions; the search loop is the only place with branching state.
- No print statements in library code; return structured results.
- **User-interface copy and look (docs/08 §8.2, owner's instructions 2026-10-10).** Every user-visible string starts with a
  capital letter and reads as professional, complete wording; no em dashes, no emojis, no arrow or bullet glyphs: icons are
  Lucide SVGs (inline macro in the templates, `lucide-vue-next` in the islands). Colours come only from the theme tokens in
  `rotorforge_web/src/styles.css` (the owner's light and dark palettes); fonts are Inter and JetBrains Mono from Google
  Fonts. The pages carry no catalogue status line: the catalogue state is `/health` and the documentation. Missing values
  read `n/a`. The synthetic fixture never reaches the service except through a test's `create_app(catalogue=...)`.

## 6. If something in the docs and the code disagree

The docs describe both the built and the intended state. If code and doc disagree on a
built item, the test decides; fix whichever is wrong and note it in the milestone report.
If a doc describes an unbuilt item in a way that turns out to be impossible, change the
doc first (with the reason), then build.
