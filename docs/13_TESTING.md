# 13 — Testing

`pytest -q` from the repo root. 61 tests at milestone 1; after the 03/04 round 110 engine
tests in `tests/` plus 18 database tests in `tests_db/`, each run on SQLite and again on
Postgres when `ROTORFORGE_TEST_PG_URL` points at a server (otherwise that leg is skipped with
a reason), all green. The 05–08 round (2026-10-10) added the API suite (`tests_api/`, 16),
the gated-source suite (`tests_scrape/`, 12, no network), the real-document parser tests and
the catalogue round (`tests/test_ingest_real.py`, `tests/test_catalogue_round.py`,
`tests/test_physics_validation.py`), and the Playwright web suite (`tests_web/`). The 09–13
round (2026-10-10) added the Mode 3 suite (`tests_llm/`, scripted and rule-based, no network),
the outputs and workshop rounds, Hypothesis property tests (TST-004), golden-file regression
with an explicit approval step (TST-006), the SITL and companion suite (`tests_sitl/`, unit
always, `sitl`-marked integration against the Docker simulator), the CI workflow with the
ruff gate, the mypy ratchet and the engine coverage gate (TST-009, TST-010). The 14–18 round
(2026-10-10) filled `tests_scrape/` with the acquisition suite on saved excerpts (111 tests, three
of them `live` and skipped without `--live`) and added the deployment suite (`tests_deploy/`, 57;
four Docker-backed tests skip in CI with a reason and run on the dev box). The counts after
each round are in `docs/15`. The synthetic fixture (`tests/fixtures/synthetic_catalogue.py`) is generated from the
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
| `tests_scrape/test_gated.py` (12) | the gated-source register (docs/18): closed gates refuse with the owner's steps, open gates reach the placeholder naming its item (the eCalc reader now asks for a headed login instead), the pure CAT-012 and PHY-004 helpers, doc 18 and `.env.example` kept in sync; sockets blocked and secrets cleared by the conftest |
| `tests_scrape/test_core.py` (18) | SCR-001…011, SCR-035/036: settings and the night window, the register as the fetch run sees it (paid flags, refused stores), RFC 9309 robots on the saved KDE / APC / ReadyMadeRC / EMAX files (Unicode hyphens normalised, disk cache shared between runs), pacing on a fake clock (jitter, Crawl-delay, backoff, 24 h pause, budget, block), the capture store, the HTTP fetcher (conditional GET, 403 and challenge blocks with the block body kept as evidence, robots and register refusals), block detection on saved pages, the browser interface, the frontier's cadence and states, sitemap discovery incl. index and gzip, browser pagination, linked files incl. CDN query strings, platform detection and structured products |
| `tests_scrape/test_adapters.py` (6), `test_tmotor.py` (3), `test_databases.py` (7), `test_manufacturers_a.py` (14), `test_manufacturers_b.py` (12) | SCR-012…016, SCR-022…023: every built adapter's host has a register row and every gated store is refused; KDE, APC and T-Motor classify and name parts and parse their saved pages through the engine; the Shopify store yields listing candidates; ArduPilot, PX4 and Betaflight board lists and pages through discovery and refresh; UIUC placeholder; iFlight, EMAX, HQProp, CNHL and SpeedyBee on their saved excerpts (parse, URL rules, discovery through `jobs.discover`), the placeholders never fetched, the saved robots files against the register's claims |
| `tests_scrape/test_listings.py` (23) | SCR-020…029: JSON-LD, Open Graph and selector extraction, 14 unit-count cases, variant fields, ECB rates and cross rates with provenance, shipping rules, the matching thresholds (nine cases incl. ambiguity, KV disagreement, alias, category gating) and a match against the real sourced catalogue, `to_listing`, the writer's history / latest / stale / gone |
| `tests_scrape/test_jobs_cli.py` (9) | SCR-005, SCR-018, SCR-019, SCR-030…034: discovery from products.json and an index page, spec refresh with conditional GET, linked PDFs filed and fetched, a block stopping the run, the browser route for JavaScript pages (rendered DOM parsed, a challenge stops the host), listings against the sourced catalogue (due / not due / force / gated stores skipped), FX, the status report and its rendering, every CLI command that never fetches |
| `tests_scrape/test_ecalc_port.py` (4) | SCR-017: the eCalc reader on a fake calculator page (targeted lists enforced, pacing, private-use records, screenshots), the candidates file, the gate and the headed-login rule, the Playwright script gone |
| `tests_scrape/test_live.py` (3, `live`) | the fetcher on `products.json`, the ECB fetch and an undetected-chromedriver session reading the KDE page; `pytest tests_scrape --live` on a KRC machine |
| `tests_deploy/` (57; `test_dockerfile.py` 3, `test_compose.py` 3, `test_settings_env.py` 3, `test_db_cli.py` 4, `test_nginx.py` 2, `test_jobs.py` 17, `test_makefile.py` 18, `test_scrape_host.py` 7) | DEP-001…009: the image builds and answers `/health` (docker), compose profiles valid and the sqlite profile serving pages (docker), settings from the example environment, `python -m rotorforge_db upgrade | current`, `nginx -t` in the official image (docker), the six jobs of `scripts/jobs.py` (validation report, backups incl. dry runs and pruning, the four acquisition jobs with the agreed signatures and exit codes, systemd units parsed and verified), every Makefile target in dry run, the scrape-host setup script and README |
| `tests_web/test_web.py` (22, Playwright) | one test per WEB item: island mounts, schema-driven form, Mode 1 profile → result, Mode 2 live refusal with the possible number, result sections, "Use this" alternative, 3D legend, BOM quantity, component page sources, policy editor versioning, ingest admin promote, units toggle, placeholder page, 390 px layout, margins panel, lifetime panel, no catalogue status line on any page (WEB-019 struck), price date and stale marker, theme toggle, collapsing header, fonts / icons / no glyphs, the static copy guard (WEB-021…024) |
| `test_guide.py` (1) | OUT-010/SIT-010: the fibre build guide has all nine sections and every part by name; HTML has a title and tables |
| `test_outputs_round.py` (10) | OUT-011 per-part steps with real values, OUT-013 placement SVG with the CG inside the envelope, OUT-014 scene from placement, OUT-016 model asset store, OUT-017 GLB, OUT-018/019 part specifications and CadQuery exports (skips without CadQuery), OUT-020 wiring SVG, OUT-021 PX4 parameters, OUT-022 Betaflight resources, SIT-010 software section |
| `test_workshop.py` (10) | WSH-002 tool model and gate, one test per workshop rule (WSH-010), consumables scale with quantity (WSH-011), charger channels (WSH-012), the workshop list and layout, budget scope workshop (WSH-014) |
| `test_properties.py` (9, Hypothesis) | TST-004: direction of effects that must hold for every input: thinner air higher and warmer, density inversion, thicker wire for more current, bigger motor circle for bigger propellers, mass aft moves the CG aft, bigger packs have lower resistance, charger channels grow with packs, number stripping is idempotent |
| `test_golden.py` (10, parametrised) | TST-006: every acceptance scenario's result summary against `tests/golden/*.json`; a change fails with the diff until approved with `--update-golden` |
| `tests_llm/test_llm.py` (12) | LLM-002…011 without an API call: settings and client selection, tool definitions from the schema, a scripted conversation that fills the fibre fields and builds, refusal relay, numbers stripped, margins only when asked, the rule-based stand-in end to end, explanation fallback, usage accounting, prompts and review checklist, executor refusals |
| `tests_api/test_chat.py` (3), `test_outputs_round.py` (4), `test_workshop.py` (1) | `/api/chat` round trip with the stand-in and 503 without a provider; PDF guide, GLB and SVGs, CAD specs and exports, firmware bundle and the model store; `/api/workshop` |
| `tests_web/test_visual_round.py` (2), `test_chat.py` (1), `test_workshop.py` (1) | OUT-015 callouts never overlap and legend hover highlights on the standalone page; OUT-016 a manufacturer model replaces the motor primitive in the island; the Mode 3 conversation fills fields and builds; the Workshop page lists tools for the selected builds |
| `tests_sitl/` (unit always; `sitl`-marked integration) | SIT-001…009: see docs/12 for the files and what each proves |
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

## CI, lint, types and coverage (TST-009, TST-010)

`.github/workflows/ci.yml` runs on every push to `main` and every pull request:

- **lint-and-types**: `ruff check` over every package and test directory with the rules in `pyproject.toml`
  (`[tool.ruff]`: defects kept, style that fights the codebase's long lines left out), then the **mypy ratchet**
  `python scripts/typecheck.py`: `mypy rotorforge_engine` must not report more errors than `.mypy-budget` holds. The
  budget only goes down: fix errors, then `python scripts/typecheck.py --update` records the lower count. On
  2026-10-10 the budget is 172 with the pydantic mypy plugin (without the plugin mypy demands every field at `Policy()`
  and reports 476, all noise). The engine was written before mypy was in the loop; a faked-green run with every error
  code disabled would say nothing, the ratchet says "no worse".
- **tests** on Python 3.12 and 3.14 with a Postgres 16 service (so the database legs run), node 22 (the Vite build) and
  Playwright's Chromium: `pytest` over every suite with `--cov=rotorforge_engine --cov-fail-under=85`. CadQuery is not
  installed in CI (a 300 MB kernel); its tests skip with a reason, the part specifications are tested everywhere. SITL
  integration tests skip without the Docker image; the four Docker-backed deployment tests skip with a reason
  (`ROTORFORGE_SKIP_DOCKER=1`) and run on the dev box with `make test`; the three `live` acquisition tests skip without
  `--live`. Failing Playwright runs upload `tests_web/artifacts/`.

Golden files: `pytest tests/test_golden.py --update-golden` rewrites `tests/golden/*.json`; the diff in the commit is
the approval. Coverage locally: `pytest tests --cov=rotorforge_engine --cov-report=term`.

## How to add a test
Every checklist item names its test. Put engine tests in `tests/`, API tests in
`tests_api/` (Starlette `TestClient` on `create_app()` with a temporary SQLite database; the
module-scoped `client` fixture in `tests_api/conftest.py`), web tests in `tests_web/`
(Playwright), acquisition tests in `tests_scrape/` (no network; saved pages only), Mode 3 tests
in `tests_llm/` (scripted replies or the rule-based stand-in; sockets blocked), drone-side
software tests in `tests_sitl/` (unit tests always; `@pytest.mark.sitl` for the simulator).
Property tests (Hypothesis) state a direction of effect, never a number; a changed acceptance
result is approved through the golden files, never by editing an assertion in a hurry. A physics change
needs a property-style test (direction of effect) and a round-trip or sanity bound, not a
magic number copied from the output.

## Checklist
- [x] TST-001 61 engine tests green on the synthetic fixture
- [x] TST-002 Acceptance set encoded with class-level expectations
- [x] TST-003 Fixture generator for a large synthetic catalogue (2,000 parts) for performance tests (ENG-103) — `tests/fixtures/large_catalogue.py`; test: tests/test_performance_large.py::test_large_catalogue_builds_quickly (measured 0.17–0.9 s; bound 1.5 s locally, 10× on a CI runner where the `CI` variable is set: the test guards against an order-of-magnitude regression, not a slow shared runner, which took 6.7 s for one build on 2026-10-10 with no engine change)
- [x] TST-004 Property tests with Hypothesis for the direction of effects (density with altitude and temperature, wire gauge with current, motor circle with propeller size, CG with mass placement, pack resistance with capacity, charger channels, number stripping) — tests: tests/test_properties.py (9)
- [x] TST-005 ~~Acceptance set re-run on `catalog_data/sourced` with number-level bands recorded from the first real results — after CAT-020~~ — struck 2026-10-10 as a checklist box: it is the milestone 3 acceptance itself (docs/16: `demo.py --catalogue catalog_data/sourced` builds the six aircraft from sourced parts); the sourced catalogue holds two motors today, so there is nothing to band yet. The golden-file mechanism (TST-006) is how those bands will be recorded when the catalogue exists
- [x] TST-006 Golden-file regression: each acceptance scenario's summary under `tests/golden/`, a diff on change, approval only through `--update-golden` — test: tests/test_golden.py (10 scenarios)
- [x] TST-007 API test suite (`tests_api/`, Starlette `TestClient` in-process; SQLite always, Postgres when `ROTORFORGE_TEST_PG_URL` is set) — tests: tests_api/test_api.py (16), Postgres leg test_app_runs_on_postgres_when_configured
- [x] TST-008 Web tests (`tests_web/`, pytest-playwright, headless Chromium): Modes 1, 2 and 3, the result page and its islands, catalogue, admin pages, workshop page, units, margins, lifetime, prices, themes and the responsive shell, the standalone visual page and manufacturer models — 26 tests (22 in test_web.py, one per WEB item; test_chat.py, test_workshop.py, test_visual_round.py from the 09–13 round); the server is `tests_web/fixture_app.py` with the synthetic fixture injected
- [x] TST-009 CI workflow (GitHub Actions `.github/workflows/ci.yml`): ruff over every package and suite, the mypy ratchet on the engine (`scripts/typecheck.py`, `.mypy-budget`), pytest on Python 3.12 and 3.14 with Postgres, node and Chromium — green on 2026-10-10 (run 38033955915: lint-and-types, tests 3.12, tests 3.14; 339 passed, 87.7 % engine coverage); the three failed runs before it are in docs/15's change log
- [x] TST-010 Coverage gate ≥ 85 % on the engine (`--cov=rotorforge_engine --cov-fail-under=85` in CI; measured locally over every suite on 2026-10-10, see docs/15) — pytest-cov in CI
- [x] TST-011 pytest-playwright harness (`tests_web/conftest.py`): uvicorn on a free port serving `tests_web/fixture_app.py` (`create_app()` with the synthetic fixture injected; the service itself never loads it) with a temporary SQLite database and the built Vite assets, `base_url`, screenshot and console log under `tests_web/artifacts/` on failure — tests: test_page_renders_with_mounted_island, test_catalogue_banner_on_every_page
- [x] TST-012 `tests_scrape/` with the no-network guard (sockets blocked, gated secrets cleared; SCR-033 reuses it; `--live` lifts it for the three live tests) — test: tests_scrape/test_gated.py::test_network_is_blocked_here; `tests_scrape/fixtures/<host>/` holds the saved excerpts of the 14–18 round with a README naming each file's date and method
