# CLAUDE.md

Rotorforge is a deterministic, physics-based drone parts picker (quad and hexa, any size) plus a
workshop parts picker, a product of Kohi Research Corporation (KRC). This file is read first.

## 1. Read first

1. `DECISIONS.md`: the rules in force. It wins on conflicts. Change a decision there first, then the code.
2. `docs/ARCHITECTURE.md`: packages, dependency direction, data flow, stack.
3. The document for the area you work on: `docs/ENGINE.md`, `docs/DATA.md`, `docs/ACQUISITION.md`,
   `docs/SOURCES.md`, `docs/SERVICE.md`, `docs/TESTING.md`.
4. `docs/TODO.md`: the open items. Pick work there.
5. `docs/SOURCES.md` before touching any source that needs a membership, a key or a registration.

## 2. Rules that are never broken

1. **The engine is deterministic physics.** No LLM, heuristic text or guess inside `rotorforge_engine/`.
   The LLM sits in front (Mode 3 intake) and behind (English explanations) and never changes a number
   or picks a part.
2. **No caps on anything.** Not propeller size, voltage, mass, payload, range or battery. The only
   limits are physics and what the catalogue contains. Never add a numeric cap "for safety"; add a
   policy value with a meaning instead.
3. **Nothing unsourced enters a build.** Every spec field carries provenance (source id, derivation,
   date). Reliable = the manufacturer's own documentation or a professional database (eCalc under
   private use). Reseller pages, forums, video, memory and conversation are not sources.
   `Catalogue.is_sourced()` is the gate; do not bypass it.
4. **Every margin lives in the policy table** (`rotorforge_engine/policy.py`,
   `catalog_data/policy/default.json`) with a one-line meaning. No hard-coded margins. Margins are
   defaults the user may change per build (profiles `conservative` / `standard` / `minimal` and
   `margin_overrides` inside `Policy.override_limits`); physics constants are not user-adjustable.
   Margins are also derived from the design lifetime and mission profile; every result records the
   margins it used and where each derived value came from.
5. **A missing figure is UNVERIFIED, never a silent pass.** Compatibility proofs compare field against
   field and say when a field is absent.
6. **Refusals carry numbers**: the constraint, what was asked, what is possible, the nearest build, what
   to relax. A build the numbers do not support is never returned.
7. **No invented spares, failure rates or prices.** Spares are user policy; battery count is computed
   from the sortie schedule; prices come from listings or are "unpriced".
8. **Quad and hexa only. Payload means cargo only.** Spool, compute, cameras, release and lights are
   aircraft mass, itemised.
9. **USD, US shipping, no regulatory layer.** The store criterion is "ships to the US" only.
10. **Tests prove behaviour.** Every built behaviour has a test; `docs/TESTING.md` lists the suites and
    `tests/test_acceptance.py` is the definition of "the engine works". A TODO item names the test to write.
11. **Acquisition respects the source and is recorded** (`docs/ACQUISITION.md`). Official APIs and
    structured endpoints before a browser; the browser is undetected-chromedriver on real Chrome, one
    request at a time per host; robots.txt is honoured unless the owner records an exception on the
    register row; a block is stopped and flagged, never fought (no CAPTCHA services, no proxy pools);
    every paid source is flagged with its cost; every fetched page is saved verbatim. A site whose terms
    are silent is read at the robots pacing and nobody is asked. Playwright is for UI tests only.

## 3. Documentation rules

- The docs describe the current state of the system and nothing else: what exists and how it behaves.
  No history, no change logs, no struck items, no round narratives, no dates except the date a fact was
  read from a publisher.
- `docs/TODO.md` holds the future: every open item as `- [ ] <PREFIX>-<nnn>` with its acceptance test.
  A finished item is removed from TODO.md and the area doc is updated to describe the result.
- One file per area, as listed in `README.md`. No new file unless an area is new. Short sentences, no
  filler, tables where they are denser than prose.
- Prefixes: ENG engine, PHY physics, DAT data, CAT catalogue and ingestion, API, WEB, LLM, OUT outputs,
  WSH workshop, SIT simulator, TST testing, DEP deployment, SCR acquisition, GAT gated sources (the
  owner's actions). A new item takes the next free number in its prefix. `python scripts/checklist.py`
  lists the open items.

## 4. Working method

- Pick an item from `docs/TODO.md`; reference its ID in the commit.
- Docs before code: describe the behaviour in the area doc, write the test, then the code. `pytest -q`
  before and after.
- When done: remove the item from `docs/TODO.md`; the area doc describes the current state;
  `DECISIONS.md` changes only when a decision changed.
- Synthetic data lives only under `tests/fixtures/`. Never copy fixture values into `catalog_data/`.
- Scrapers run on KRC machines, never in a sandbox. Acquisition code is tested on saved pages under
  `tests_scrape/fixtures/`; no test opens the network.
- Keep `rotorforge_engine` free of web, database and LLM dependencies.
- The owner names one area per round: check the doc against the code, make sure the tests exist and
  pass, build the open items with their tests, update the doc, summarise in chat.

## 5. Commands

```
pip install -e ".[dev,ingest,api]"               # engine, ingestion tooling, API; requirements.txt has everything
pytest -q                                        # every suite; the simulator and Docker-backed tests run when Docker and the images exist
ruff check . && python scripts/typecheck.py      # the CI lint gate and the mypy ratchet (--update lowers .mypy-budget)
ROTORFORGE_TEST_PG_URL=postgresql+asyncpg://postgres:rotorforge@localhost:55432/rotorforge pytest tests_db tests_api   # Postgres leg
#   docker run -d --rm --name rotorforge-pg -e POSTGRES_PASSWORD=rotorforge -e POSTGRES_DB=rotorforge -p 55432:5432 postgres:16
playwright install chromium                      # browser for tests_web
(cd rotorforge_web && npm ci && npm run build)   # Vite assets (node 22; on the dev machine in ~/.local/bin)
uvicorn rotorforge_api.main:app --reload         # API and pages on http://127.0.0.1:8000, serving catalog_data/sourced only
LLM_PROVIDER=fake uvicorn rotorforge_api.main:app        # Mode 3 on the rule-based stand-in; LLM_ENABLED=true + ANTHROPIC_API_KEY for the model
pytest tests/test_golden.py --update-golden      # approve a changed acceptance result; commit the golden file
make sitl && make sitl-test                      # ArduPilot SITL image and the simulator-backed tests
python -m rotorforge_engine.catalog.ingest.cli --help      # file | validate | promote | audit | nightly | listings | measured
python -m rotorforge_scrape.cli --help           # discover | specs | fetch | listings | fx | match | status | robots | sources; --dry-run
python -m rotorforge_scrape.gated status         # which gated sources are open here; `steps <key>` prints the owner's to-do list
pytest tests_scrape --live                       # the three live acquisition tests (KRC machine)
python demo.py                                   # the acceptance scenarios on the synthetic fixture
python scripts/checklist.py                      # open items in docs/TODO.md
python scripts/designs.py --help                 # the design library: verify | check | generate | pictures | status (docs/ENGINE.md, Designs)
python scripts/designs.py check                  # the 27 seeded profiles built on catalog_data/sourced, one line each, against the library
python scripts/trace_logo.py                     # rotorforge_logo.png to the logo's vector paths (run when the picture changes; --check measures them)
```

## 6. Conventions

- Python 3.12+, type hints everywhere, Pydantic v2 models for anything that crosses a boundary,
  dataclasses inside the engine.
- Units: SI inside the physics (N, W, m, kg, s); grams, mm, inches, mAh at the boundaries. Convert at
  the edge, never mid-calculation.
- Component ids are `RF-<CAT>-<hash8>` from `sha1(brand|mpn)`. Never reuse the contractor's `KRC-` ids.
- Every public function has a docstring stating what it assumes; a fallback (momentum theory, policy
  mass estimate) is named in the returned notes.
- Small pure functions; the search loop is the only place with branching state. No print statements in
  library code.
- User interface copy and look (`docs/SERVICE.md`): every user-visible string starts with a capital
  letter and reads as professional, complete wording; no em dashes, emojis, arrow or bullet glyphs; icons
  are Lucide SVGs; the logo is the one mark `rotorforge_engine/outputs/brand.py` draws from `rotorforge_logo.png`'s traced paths,
  never redrawn by hand; colours only from the theme tokens in `rotorforge_web/src/styles.css`; fonts Geist and
  Geist Mono from Google Fonts; sentence case with no forced capitals (labels, table headers and badges
  included); a page shows labels (`rotorforge_web/src/lib/labels.ts`), never engine identifiers. No page
  carries a catalogue status line. Missing values read `n/a`.

## 7. When the docs and the code disagree

The test decides. Fix whichever is wrong. If a doc describes unbuilt behaviour that turns out to be
impossible, change the doc first, then build.
