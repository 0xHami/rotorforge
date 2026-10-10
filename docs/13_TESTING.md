# 13 — Testing

`pytest -q` from the repo root. 61 tests at milestone 1; after the 03/04 round 110 engine
tests in `tests/` plus 18 database tests in `tests_db/`, each run on SQLite and again on
Postgres when `ROTORFORGE_TEST_PG_URL` points at a server (otherwise that leg is skipped with
a reason), all green. The 05–08 round (2026-10-10) added the API suite (`tests_api/`, 16),
the gated-source suite (`tests_scrape/`, 12, no network), the real-document parser tests and
the catalogue round (`tests/test_ingest_real.py`, `tests/test_catalogue_round.py`,
`tests/test_physics_validation.py`), and the Playwright web suite (`tests_web/`); the counts
after the round are in `docs/15`. The synthetic fixture (`tests/fixtures/synthetic_catalogue.py`) is generated from the
engine's own physics with values placed where real part classes sit; it is **not data** and
never enters `catalog_data/`. `tests/fixtures/large_catalogue.py` clones it to 2,000 parts
for the performance test (TST-003).

## Suites (built)

| File | Covers |
|---|---|
| `test_physics.py` (13) | atmosphere, motor DC model, coefficient calibration round trip, momentum fallback, battery sag, payload/spool/headwind effects, Glauert bowl, density altitude, table interpolation |
| `test_geometry_electrical.py` (6) | spacing, min wheelbase, overlap rejection, spec mode, wire/connector sizing, ESC headroom |
| `test_schema_catalogue.py` (5) | requirement derivations, motor-out forbids quad, sourced gate, listing summary, uncertainty grades |
| `test_confidence.py` (3) | certainty with zero uncertainty, monotonic with uncertainty, marginal ≈ half |
| `test_ingest.py` (6) | normaliser, HTML page, candidate → sourced, APC .dat, PDF layout text, validator |
| `test_outputs.py` (2) | BOM, firmware, wiring, visual, explanations |
| `test_margins.py` (4) | profiles and overrides validation, profile changes the answer and is recorded, bad overrides refused, defaults unchanged |
| `test_lifetime.py` (5) | single-flight releases life insurance not physics; per-flight heat by flight length; transit floor and cruise authority; visible on the build; cruise authority is a real check |
| `test_acceptance.py` (17) | the six aircraft, the contractor's seven requests, refusals, missing fields, motor-out, feasibility, provenance labelling, altitude |
| `test_policy_version.py` (2) | version, changelog, diff, hash; the saved default policy equals the code defaults |
| `test_physics_round.py` (5) | display clamps, return-leg-empty range, range-optimal cruise speed, tip Mach proof |
| `test_geometry_round.py` (4) | CG estimate and proof, cargo bay and landing gear, footprint and folded dims |
| `test_electrical_round.py` (3) | regulator added for the computer, wiring gauges per run, dual-channel ESC units |
| `test_avionics_round.py` (7) | handset band, goggles video system, charger, GPS placement, video by objective, input bridge, development video |
| `test_margins_heat.py` (3) | ambient derate, cumulative heat model |
| `test_reliability_round.py` (3) | index bounds and parts, failure reports, price stability |
| `test_search_round.py` (12) | 2P packs, powertrain without prop, diverse alternatives, pin tolerance, pins in refusals, search knobs, correlation, sigma margins, run ids, catalogue hash, reevaluate, packs over life |
| `test_proofs_explicit.py` (5) | explicit tests for ENG-052/053/062/070/102 |
| `test_schema_round.py` (4) | acquisition fields round trip, stale listings, source cost flags, regulator and gtin gate |
| `test_performance_large.py` (1) | a 2,000-part catalogue builds in under the time budget |
| `test_physics_validation.py` (3) | PHY-005 cold pack sags more, PHY-006 motor-out check, PHY-002 fallback model against 19 real published tables (median residual < 15 %) |
| `test_ingest_real.py` (6) | real documents saved as excerpts: KDE performance sheet (16 tables), KDE page normaliser facts, the T-Motor page through candidate → promote (CAT-011), Betaflight unified targets, ArduPilot/PX4 board lists |
| `test_catalogue_round.py` (6) | merge (CAT-018), listing loader (CAT-019), nightly job (CAT-021), licence audit and public view (CAT-022), measured CSV import (CAT-023), access gate incl. the CLI refusing before a fetch (CAT-024) |
| `tests_api/test_api.py` (16; the Postgres leg × env) | API-001…017 against the in-process app on the fixture and a temporary SQLite database: health, settings, build persistence and run metadata, feasibility, reevaluate, catalogue filters, policy versioning, profiles, outputs, ingest queue, WebSocket last-wins, OpenAPI and tools, API key, margins and presets, page banner |
| `tests_scrape/test_gated.py` (12) | the gated-source register (docs/18): closed gates refuse with the owner's steps, open gates reach the placeholder naming its item, the pure CAT-012 and PHY-004 helpers, doc 18 and `.env.example` kept in sync; sockets blocked and secrets cleared by the conftest |
| `tests_web/test_web.py` (18, Playwright) | one test per WEB item: island mounts, schema-driven form, Mode 1 profile → result, Mode 2 live refusal with the possible number, result sections, "use this" alternative, 3D legend, BOM quantity, component page sources, policy editor versioning, ingest admin promote, units toggle, placeholder pages, 390 px layout, margins panel, lifetime panel, banner on every page, price date and stale marker |
| `test_guide.py` (1) | OUT-010: the fibre build guide has all eight sections and every part by name; HTML has a title and tables |
| `tests_db/test_db.py` (14 × 2 dialects) | engine and sessions, migrate up/down, catalogue round trip, component index, listings append-only, builds, profiles, policy versions, candidates promote, raw captures, listing history variance, catalogue hash, margin presets, frontier due query |
| `tests_db/test_cli.py` (2, one × 2 dialects) | `python -m rotorforge_db` help; upgrade → seed (idempotent) → downgrade on a fresh database |
| `tests_db/test_repos_extra.py` (2 × 2 dialects) | workshop items seed, filter and upsert; users with unique email and roles |

## Acceptance set (definition of "the engine works")

| Request | Expected (class-level) | Test |
|---|---|---|
| Radio, 3 in | quad, 3 in, 4S, Betaflight, full avionics, ground kit present | test_3_inch_trainer |
| Radio, 5 in, cheapest | quad, 5.1 in, TWR > 3, < $400 | test_5_inch_trainer_cheapest_is_6s_quad |
| Radio, 7 in, 10 km | quad, 7 in, 6S, range ≥ 10 km | test_7_inch_long_range |
| Fibre human, 3 kg, 10 km, moderate | hexa, ≥ 21 in, 12S, TWR ≥ 2.1, range ≥ 10, ArduPilot, kit/release/receiver/camera, radio+monitor | test_fibre_human_3kg_10km |
| Fibre AI ground, same | same aircraft parts; ground kit adds the AI computer; higher ground cost | test_fibre_ai_ground_same_aircraft_different_ground_kit |
| Autonomous, no payload, 1 km, 15 min | 5–10 in, ArduPilot, compute + 2 cameras + rangefinder + flow, no VTX/fibre/GPS, hover ≥ 15 | test_autonomous_model3_small_platform |
| Autonomous, 2 kg, 12 km | either refused on range with a number and a nearest build, or built at the range-optimal speed with range ≥ 12 km (ENG-033); 2 kg over 20 km is refused with a number | test_autonomous_2kg_12km_refused_on_range_with_a_number |
| Fibre, 5 kg, 15 km | refused (range / payload / payload_and_range) with nearest and what-to-relax | test_fibre_5kg_15km_refused_with_nearest |
| Radio, 3 in, carry 1 kg | refused: payload, with the possible kg | test_3_inch_cannot_carry_a_kilo |
| Any build, strong wind | refused or TWR ≥ 2.5 | test_strong_wind_demands_more_thrust |
| 5 kg on a 3 in | refused: payload | test_impossible_demand_is_refused_not_built |
| Budget $800 cargo | refused: budget with the cheapest price | test_budget_is_a_hard_constraint |
| Missing fibre length | refused: inputs, lists the field | test_missing_fields_are_asked_for |
| Motor-out tolerance | hexa, ESC channels proof OK | test_motor_out_tolerance_forces_hexa |
| Partial inputs | feasibility envelope | test_feasibility_envelope_on_partial_inputs |
| Provenance | every mass item is spec or policy | test_every_number_has_a_source_or_is_labelled_policy |
| Altitude + heat | lower margin or refusal | test_altitude_and_heat_reduce_margin |
| Cargo in strong wind, conservative | refused; `passes_under_profile` names standard/minimal | test_margins::test_profile_changes_the_answer_and_is_recorded |
| Same under that profile | builds; `margins` recorded; first warning says so | same |

When the real catalogue exists, the same tests run against `catalog_data/sourced` with the
class-level expectations unchanged; number-level expectations are added then (e.g. the
5-inch trainer's hover time within a band around the owner's reference build).

## Web UI, API and acquisition tests (the owner's standard)

Everything runs under `pytest`. Pages are tested with Playwright through `pytest-playwright`
(headless Chromium; `playwright install chromium` once per machine — the dev machine already
has it). API routes are tested with httpx's `AsyncClient` against the app in-process; curl
smoke checks go in the dev runbook for manual verification. Acquisition code
(`tests_scrape/`) is tested only on saved pages, sitemaps, JSON and robots files under
`tests_scrape/fixtures/<host>/`; a conftest guard fails any test that opens a network
socket unless it is marked `live` (run by hand on the KRC machine). Every area doc's items
name their test; each milestone's acceptance names the suites that must be green.

## How to add a test
Every checklist item names its test. Put engine tests in `tests/`, API tests in
`tests_api/` (Starlette `TestClient` on `create_app()` with a temporary SQLite database; the
module-scoped `client` fixture in `tests_api/conftest.py`), web tests in `tests_web/`
(Playwright), acquisition tests in `tests_scrape/` (no network; saved pages only). A physics change
needs a property-style test (direction of effect) and a round-trip or sanity bound, not a
magic number copied from the output.

## Checklist
- [x] TST-001 61 engine tests green on the synthetic fixture
- [x] TST-002 Acceptance set encoded with class-level expectations
- [x] TST-003 Fixture generator for a large synthetic catalogue (2,000 parts) for performance tests (ENG-103) — `tests/fixtures/large_catalogue.py`; test: tests/test_performance_large.py::test_large_catalogue_builds_quickly (measured 0.17–0.9 s; bound 1.5 s)
- [ ] TST-004 Property tests with Hypothesis for the physics (monotonic effects of mass, density, voltage) — tests
- [ ] TST-005 Acceptance set re-run on `catalog_data/sourced` with number-level bands recorded from the first real results — after CAT-020
- [ ] TST-006 Golden-file regression: store each acceptance result's JSON; diff on change with an explicit approval step — tests
- [x] TST-007 API test suite (`tests_api/`, Starlette `TestClient` in-process; SQLite always, Postgres when `ROTORFORGE_TEST_PG_URL` is set) — tests: tests_api/test_api.py (16), Postgres leg test_app_runs_on_postgres_when_configured
- [x] TST-008 Web tests (`tests_web/test_web.py`, pytest-playwright, headless Chromium): Modes 1 and 2, the result page and its islands, catalogue, admin pages, units, margins, lifetime, banner, prices — 18 tests, one per WEB item (Mode 3 arrives with LLM-010)
- [ ] TST-009 CI workflow (GitHub Actions): lint (ruff), type check (mypy on the engine), pytest matrix — workflow file present and green
- [ ] TST-010 Coverage gate ≥ 85 % on the engine — pytest-cov in CI
- [x] TST-011 pytest-playwright harness (`tests_web/conftest.py`): uvicorn on a free port serving `create_app()` on the synthetic fixture with a temporary SQLite database and the built Vite assets, `base_url`, screenshot and console log under `tests_web/artifacts/` on failure — tests: test_page_renders_with_mounted_island, test_catalogue_banner_on_every_page
- [x] TST-012 `tests_scrape/` with the no-network guard (sockets blocked, gated secrets cleared; SCR-033 reuses it) — test: tests_scrape/test_gated.py::test_network_is_blocked_here; the `tests_scrape/fixtures/<host>/` layout fills with SCR-012 onward
