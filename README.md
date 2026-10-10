# Rotorforge engine — milestone 1

Deterministic, physics-based multirotor parts picker for quad and hexa aircraft of any
size. A product of Kohi Research Corporation.

**Start here:** `CLAUDE.md` (working rules) → `DECISIONS.md` (the spec) → `docs/00_INDEX.md`
(map of the documentation: every part of the app, built and unbuilt, with checklists) →
`docs/15_MILESTONE_1_REPORT.md` → `docs/16_ROADMAP.md`.

**Status:** engine, database, API, web pages, Mode 3 conversation layer, outputs (guide, drawings, CAD, GLB), workshop picker and the drone-side software with an ArduPilot simulator harness are built and tested (331 tests green locally, Postgres legs and simulator included; CI runs them without the simulator) on a synthetic fixture catalogue; the first two real sourced motors are in `catalog_data/sourced`; the acquisition layer and the real catalogue are milestone 3; sources that need the owner's membership, key or permission are listed in `docs/18_GATED_SOURCES.md`.
**No real part data is in the catalogue yet.** The contractor's 73 components are in
`catalog_data/candidates/` as unsourced candidates that cannot enter a build until
re-sourced. The ingestion pipeline is written and tested on sample files; it has to be
run on a KRC machine (the build sandbox cannot reach manufacturer or store sites).

## Layout

```
rotorforge_engine/
  policy.py              admin-editable policy table (65 values, each with its meaning)
  schema/                components, provenance, listings, requirements (one schema for all 3 modes), results
  physics/               atmosphere, motor (KV/Rm/Io), propeller (CT/CP + calibration), battery, rotor, performance
  geometry/              wheelbase from prop + arm count, tip clearance, frame fit
  electrical/            ESC headroom, pack discharge, wire gauge, connectors, BEC and UART budgets
  margins.py             floors derived from design lifetime and mission profile
  assembly.py            selection of parts -> physical aircraft (mass table, rotor unit, pack, drag area)
  compat/                16 field-vs-field proofs; a missing figure is UNVERIFIED, never a pass
  optimise/              control-system-first avionics plan, candidate search, reliability index, ranking
  confidence/            Monte Carlo over graded inputs -> probability every requirement is met
  engine.py              Engine.build(req) -> Build | Refusal ; Engine.feasibility(req)
  outputs/               BOM in three buckets, firmware params, wiring, 3D visual (three.js, self-contained), English explanations
  catalog/               in-memory catalogue, plausibility validator, ingestion (HTML/PDF/APC .dat/image/eCalc), contractor migration
catalog_data/
  policy/default.json    the policy defaults
  candidates/            unsourced candidates (contractor migration) + seller URL seeds + workshop seed
  sourced/               (empty) the catalogue the engine runs on; filled by `ingest promote`
tests/                   unit, physics, ingestion and acceptance tests (synthetic fixture under tests/fixtures)
```

## Run

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,ingest]"
pytest
```

Margins are defaults, not limits: `RequirementSet(margin_profile="minimal")` or
`margin_overrides={"thrust_derate": 0.85}` change them per build; every result records the
margins used (`Build.margins`), and a refusal names the profile under which it would build.
`design_life_flights=1`, `hover_share`, `precision_landing` and `gust_ms` derive the floors from
the design lifetime and the mission profile (single-flight transit vs reusable hover), with
every derived value and its origin on the result; every build is checked for cruise authority.

```python
from rotorforge_engine import Engine, Catalogue, Policy, RequirementSet
cat = Catalogue.load_dir("catalog_data/sourced")      # or the synthetic fixture in tests
eng = Engine(cat, Policy.load("catalog_data/policy/default.json"))
r = eng.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate"))
```

`r` is a `Build` (parts, mass table, performance, proofs, costs, confidence, alternatives)
or a `Refusal` (constraint, what was asked, what is possible, the nearest build, what to
relax). `eng.feasibility(partial)` gives the envelope for Mode 2 and Mode 3.

## Ingestion

```
python -m rotorforge_engine.catalog.ingest.cli url --url <manufacturer page> --category motor \
    --brand T-Motor --mpn "MN6007 II KV160" --publisher T-Motor --publisher-class manufacturer \
    --out catalog_data/candidates/tmotor_mn6007ii.json
python -m rotorforge_engine.catalog.ingest.cli promote --candidates catalog_data/candidates --out catalog_data/sourced
python -m rotorforge_engine.catalog.ingest.cli validate --catalogue catalog_data/sourced
python -m rotorforge_engine.catalog.ingest.ecalc_playwright --out ecalc_motors.json --headed   # private use, your membership
```

Every fetched page is saved verbatim under `catalog_data/raw/` and every field records
its source id, derivation (parsed_html, parsed_pdf, parsed_dat, extracted_image,
read_calculator, computed) and date. `promote` only moves records whose required fields
are present, reliably sourced and pass the plausibility validator; conflicts between
sources are flagged and keep a part out of "best reliable".

## What is deliberately not here yet

FastAPI service and WebSocket for Mode 2, the Vue 3 pages, Mode 3 (LLM intake), the
workshop rules layer (seed data is migrated), parametric CAD, SITL harness for the
drone-side software, Docker Compose. The engine package has no web dependency so all of
these sit on top of it unchanged.
