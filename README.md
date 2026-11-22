# Rotorforge

Deterministic, physics-based parts picker for multirotor aircraft (quad and hexa, any size) with a
workshop parts picker. A product of Kohi Research Corporation (KRC).

A mission ("carry 3 kg over 10 km on a fibre link in moderate wind") becomes a complete, compatible,
sourced aircraft: parts with store listings, mass and performance, field-by-field compatibility proofs,
a Monte Carlo confidence score, wiring, placement and CG drawings, a 3D view, firmware parameters, a
build guide, the workshop for N aircraft and, for autonomy, the drone-side software with unit tests and
a simulator run. Every number is sourced or labelled as a policy estimate. A request the numbers do not
support is refused with the numbers.

Three input modes, one engine: saved profiles (Mode 1), a live form that recomputes as you type
(Mode 2), and a conversation in which a language model fills the fields and relays the engine's
answers (Mode 3). The model never computes and never picks a part.

## Documentation

| File | Content |
|---|---|
| `DECISIONS.md` | the product rules in force; it wins on conflicts |
| `CLAUDE.md` | how to work in the repository |
| `docs/ARCHITECTURE.md` | packages, dependency direction, data flow, stack, environments |
| `docs/ENGINE.md` | policy, physics, margins, proofs, search, confidence, outputs, workshop |
| `docs/DATA.md` | schema and provenance, catalogue store, ingestion, promote rules, database |
| `docs/ACQUISITION.md` | the scraper: access register, robots and pacing, discovery, listings, matching, operating |
| `docs/SOURCES.md` | every source: what Rotorforge needs, what exists, what is blocked and how to get it; accounts and keys |
| `docs/SERVICE.md` | API, WebSocket, pages and design system, Mode 3, settings, deployment, simulator |
| `docs/TESTING.md` | suites, acceptance set, CI gates, how to add a test |
| `docs/TODO.md` | open items with IDs, including the owner's actions |

## Run

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,ingest,api]"               # or: pip install -r requirements.txt (everything)
(cd rotorforge_web && npm ci && npm run build)   # Vite assets (node 22)
playwright install chromium                      # browser for the web tests
pytest -q                                        # every suite
uvicorn rotorforge_api.main:app --reload         # API and pages on http://127.0.0.1:8000
```

The service serves `catalog_data/sourced` and nothing else. It holds two sourced motors today, so every
build refuses until the acquisition jobs fill it (`docs/SOURCES.md`, `docs/TODO.md`). The synthetic
fixture under `tests/fixtures/` is test data and never reaches a page.

## The engine from Python

```python
from rotorforge_engine import Engine, Catalogue, Policy, RequirementSet
cat = Catalogue.load_dir("catalog_data/sourced")
eng = Engine(cat, Policy.load("catalog_data/policy/default.json"))
r = eng.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate"))
```

`r` is a `Build` (parts, mass table, performance, proofs, costs, confidence, alternatives) or a
`Refusal` (constraint, what was asked, what is possible, the nearest build, what to relax).
`eng.feasibility(partial)` gives the envelope on partial input. Margins are defaults, not limits:
`margin_profile` and `margin_overrides` change them per build and every result records what it used.

## Acquisition and ingestion

```
python -m rotorforge_scrape.cli discover --source kde     # seeds -> frontier
python -m rotorforge_scrape.cli specs --source kde        # due pages -> captures -> candidate files
python -m rotorforge_scrape.cli listings --dry-run        # store listings
python -m rotorforge_scrape.cli status                    # fetched, blocked, held, matched; paid sources
python -m rotorforge_scrape.gated status                  # which gated sources are open on this machine
python -m rotorforge_engine.catalog.ingest.cli promote --candidates catalog_data/candidates --out catalog_data/sourced
```

Every fetched page is saved verbatim under `catalog_data/raw/`; every field records its source,
derivation and date; `promote` admits only records whose required fields are sourced and plausible.
