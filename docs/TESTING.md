# Testing

`pytest -q` from the repository root runs every suite. The synthetic fixture (`tests/fixtures/synthetic_catalogue.py`)
is generated from the engine's own physics with values where real part classes sit; it is not data and never enters
`catalog_data/`. `tests/fixtures/large_catalogue.py` clones it to 2,000 parts for the performance test.

## Suites

| Directory | Covers | Notes |
|---|---|---|
| `tests/` | physics, geometry, electrical, schema and catalogue, confidence, ingestion on samples and on saved real documents, calculator records matched to manufacturer motors and promoted with them, margins and lifetime, outputs, guide, workshop, search, proofs, avionics that pair (a stack's own receiver and VTX, GPS ports, closed links and the handset's screen), reliability, policy version, the acceptance set, golden files, Hypothesis property tests, the fallback-model validation on real tables, the UIUC wind-tunnel sweep (the saved report rebuilt from its own records and pinned), the engine against eCalc's xcopterCalc on the saved results (the report recomputed, every row pinned, the acceptance from published tolerances), the evidence bundle per build (every number traced on the six reference profiles; unsourced, absent and zero-counted figures; the cross-checks and joins; the CLI), the 2,000-part performance bound | the engine coverage gate is 85 %; excerpts of real candidates files under `fixtures/ingest/calc_match/` with a README line per file; the evidence bundle's simulator run under `fixtures/evidence/` with a README line per file; the synthetic avionics parts under `fixtures/avionics_links/` with a README |
| `tests_db/` | engine and sessions, migrate up and down, catalogue round trip, index, listings, builds, profiles, policies, candidates, captures, history variance, hash, presets, frontier, workshop items, users, the CLI | each test on SQLite and again on Postgres when `ROTORFORGE_TEST_PG_URL` is set |
| `tests_api/` | every route, the WebSocket (last message wins), OpenAPI and tools, the API key, margins and presets, chat, outputs, workshop, each uploaded or merged source with its register row's licence | Starlette `TestClient` on `create_app()` with the fixture and a temporary SQLite database |
| `tests_llm/` | settings and client selection, tools from the schema, scripted conversations, refusal relay, number stripping, the margin guardrail, the stand-in end to end, explanation fallback, usage, prompts | sockets blocked; the Anthropic client is constructed, never called |
| `tests_scrape/` | settings, the register, RFC 9309 robots, pacing on a fake clock, captures, the HTTP fetcher, redirects through the register, robots and pacing (HTTP, the browser guard, the eCalc session; headers a server cannot forge; escaped dot segments, merged slashes, user info and backslash hosts; frames, service workers and speculative loads; robots.txt that cannot be read or answers a block), block detection, the frontier, discovery, platforms, every adapter on its saved excerpt, every adapter's category rule reading only a URL's path, a prohibiting publisher's placeholder naming no part and keeping no copied product text, the register's licences (a `commercial_ok` row with its saved grant on record, read whole as a licence link; every source with its row's licence at promote), listings extraction, units, FX, shipping, matching, the writer, jobs, the CLI, provenance re-verification (offline on saved captures, online on fake sessions and a fake browser), the eCalc reader on a fake page (its targeted list from the motors held, on eCalc's saved labels and field strings), the eCalc calculator driver on a fake page (inputs filled and read back, results with label and unit, a logout or challenge stops the run) and its pacing, the gated registry | fixtures under `fixtures/<host>/` with a README per file; sockets blocked and gated variables cleared; `--live` runs the three live tests on a KRC machine |
| `tests_sitl/` | parameters and frame JSON, the companion link, the state machine, perception, the input bridge, the Betaflight check; `sitl`-marked integration against the simulator | integration skips without Docker or the image |
| `tests_web/` | one Playwright test per page behaviour: islands, the schema-driven form, Mode 1 to the result, Mode 2 refusal with the possible number, result sections, "Use this", the 3D legend, BOM quantity, component sources, policy versioning, ingest promote, units, placeholders, 390 px layout, margins and lifetime panels, no status line, price date and stale marker, themes, the collapsing header, fonts and icons, the static copy guard, chat, workshop, the visual page; an unpriced build reads "Unpriced" on every total (its run and BOM served unpriced through `page.route`), a partly priced bucket names what its total leaves out, the mass breakdown adds up to the all-up mass, no snake_case word on a result page, the form's group headings inside their cards, the 3D callouts clear of the aircraft at 1440 and 390 px, the explanation's source in words | `conftest.py` serves `fixture_app.py` on a free port; screenshot and console log under `artifacts/` on failure; the suite runs after every other test, because Playwright's sync API keeps an event loop running in the main thread once a browser starts, and a pytest-asyncio test after it (`tests_db`'s SQLite legs) cannot run its loop |
| `tests_deploy/` | the Dockerfile, compose profiles, settings from the example environment, the database CLI, nginx, the six jobs and their systemd units, every Makefile target in dry run, the scrape-host setup and README | the four Docker-backed tests skip in CI (`ROTORFORGE_SKIP_DOCKER=1`) |

## Acceptance set (`tests/test_acceptance.py`)

| Request | Expected (class level) |
|---|---|
| Radio, 3 in | quad, 3 in, 4S, Betaflight, full avionics, ground kit |
| Radio, 5 in, cheapest | quad, 5.1 in, TWR above 3, under $400 |
| Radio, 7 in, 10 km | quad, 7 in, 6S, range ≥ 10 km |
| Fibre human, 3 kg, 10 km, moderate wind | hexa ≥ 21 in, 12S, TWR ≥ 2.1, range ≥ 10 km, ArduPilot, kit, release, receiver, camera, radio and monitor |
| Fibre AI ground, same | the same aircraft; no ground computer, input bridge or monitor is picked: the AI ground station is the owner's custom ground system (DECISIONS.md section 2) |
| Autonomous, no payload, 1 km, 15 min | 5 to 10 in, ArduPilot, compute, two cameras, rangefinder, flow; no VTX, fibre or GPS; hover ≥ 15 min |
| Autonomous, 2 kg, 12 km | built at the range-optimal speed with range ≥ 12 km, or refused on range with a number; 2 kg over 20 km refused |
| Fibre, 5 kg, 15 km | refused (range, payload or both) with the nearest build and what to relax |
| Radio, 3 in carrying 1 kg; 5 kg on a 3 in | refused on payload with the possible kg |
| Strong wind | refused or TWR ≥ 2.5 |
| Budget $800 cargo | refused on budget with the cheapest price |
| Missing fibre length | refused on inputs, naming the field |
| Motor-out tolerance | hexa; ESC channels proof OK |
| Partial inputs | a feasibility envelope |
| Provenance | every mass item is spec or policy |
| Altitude and heat | lower margin or refusal |
| Cargo in strong wind | refused under `conservative` with `passes_under_profile`; builds under that profile with the margins recorded |

The acceptance tests and the golden files run on the synthetic fixture only; the six reference requests are not pinned
on `catalog_data/sourced` yet (CAT-034).

## Foundational types (`tests/test_foundational_types.py`)

The 21 types of `Rotorforge_Reference_Drone_Types.pdf` are profiles (`catalog_data/profiles/tNN-*.json`), each a whole
request asking a confidence of 0.90. The test builds every one on `catalog_data/sourced` with the saved policy, three at a
time, and `python scripts/foundational_types.py` prints the same table.

| Types | Expected |
|---|---|
| 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 17, 18, 19, 20, 21 | a build at 0.90 or more with no failed proof, its propulsion, controller and battery, a take-off mass inside the type's range, a workshop list of 30 lines or more, and every output the service gives of it made as its routes make them (`service_outputs`: the parts list, firmware, wiring, guide, placement, visual, printed parts, explanation) |
| 1, 2 | refused on the catalogue (CAT-064) |
| 3 | refused on thrust-to-weight: the racer asks 12 on published thrust, the figure the book defines it by, and the refusal names the highest the catalogue reaches on a 5 in propeller |
| 13 | refused on confidence, with the highest confidence the catalogue reaches |
| 15 | refused on payload, with the heaviest cargo the catalogue lifts |

The lists are a ratchet: a type that starts to build moves to the first row, and none moves back.

## Gates and tools

- CI (`.github/workflows/ci.yml`) on every push and pull request: `ruff check` with the rules in `pyproject.toml`;
  the mypy ratchet `python scripts/typecheck.py` (the engine may not report more errors than `.mypy-budget`;
  `--update` lowers it); pytest on Python 3.12 and 3.14 with Postgres, node and Chromium and
  `--cov=rotorforge_engine --cov-fail-under=85`. CadQuery is not installed in CI; its tests skip with a reason.
- Golden files: `pytest tests/test_golden.py --update-golden` rewrites `tests/golden/*.json`; the diff in the commit
  is the approval. Assertions are never edited to match a new number.
- Property tests state a direction of effect, never a number. A physics change needs one plus a round trip or a
  sanity bound.
- The performance test's bound is 1.5 s locally and 10× under `CI`: it guards against an order-of-magnitude
  regression, not a slow runner.

## Adding a test

Engine tests in `tests/` (an excerpt of a real file with a README line naming its origin), database in `tests_db/`,
API in `tests_api/` (the module-scoped `client` fixture), pages in `tests_web/` (role- and label-based locators,
never CSS paths), acquisition in `tests_scrape/` (saved pages only, one README line per fixture with its date and
method), Mode 3 in `tests_llm/`, drone-side software in `tests_sitl/` (`@pytest.mark.sitl` for the simulator).
Every TODO item names its test before the code is written.
