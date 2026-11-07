# 02 — Architecture

## Packages (monorepo)

```
rotorforge/
  rotorforge_engine/        BUILT   pure Python engine; no web, DB or LLM dependency
  rotorforge_api/           BUILT   FastAPI service (async), WebSocket for Mode 2, pages, ingest queue, policy admin endpoints (07)
  rotorforge_db/            BUILT   SQLAlchemy 2 (async) models + Alembic migrations; SQLite and Postgres; from_db/to_db; repositories (04)
  rotorforge_llm/           BUILT   Mode 3 intake (tool loop, guardrails, number validation) and explanations; Anthropic client, scripted client, rule-based stand-in (09)
  rotorforge_web/           BUILT   Jinja2 templates with Vue 3 islands, Tailwind, Vite (not a SPA); served by rotorforge_api (08)
  (workshop)                BUILT   the workshop rules layer lives in the engine as outputs/workshop.py; the API route and the page sit in api and web (11)
  rotorforge_sitl/          BUILT   ArduPilot SITL harness (Docker, prebuilt binary), companion-computer scaffold, fibre AI ground station scaffold, Betaflight check (12)
  rotorforge_scrape/        BUILT   the acquisition layer (17): access register wrapper, RFC 9309 robots, pacing, requests fetcher with conditional GET,
                                    undetected-chromedriver sessions behind an interface, verbatim capture store, frontier, discovery (sitemaps, platform JSON,
                                    index pages, browser pagination), adapters (manufacturers / databases / stores), listings (extract, variants, match, fx,
                                    shipping, writer), jobs, status report and CLI; gated/ holds the sources that wait on the owner (18), incl. the eCalc reader
  catalog_data/             data: policy, access register, candidates, sourced catalogue (first real parts 2026-10-10), reports, raw captures (git-ignored)
  tests/                    BUILT   engine tests + synthetic fixture (+ a 2,000-part generator for timing); real-document parser tests
  tests_db/                 BUILT   database tests, each on SQLite and Postgres (Postgres via Docker; skipped with a reason when absent)
  tests_api/                BUILT   API tests on the in-process app (Starlette TestClient; Postgres leg by env)
  tests_scrape/             BUILT   acquisition tests on saved excerpts under fixtures/<host>/ (fakes for the session and the clock); sockets blocked and
                                    secrets cleared by the conftest; three `live` tests run only with --live on a KRC machine
  tests_llm/                BUILT   Mode 3 tests with scripted replies and the rule-based stand-in; sockets blocked
  tests_sitl/               BUILT   drone-side software unit tests; `sitl`-marked integration tests against the Docker simulator
  tests_web/                BUILT   pytest-playwright against a live server on the fixture (08, 13)
  .github/workflows/ci.yml  BUILT   ruff, the mypy ratchet, pytest on 3.12 and 3.14 with Postgres, node and Chromium, the engine coverage gate (13)
  docs/                     this documentation
```

Dependency direction (never reversed):

```
web  ->  api  ->  engine
llm  ->  api/engine
db   <-  api  (engine reads a Catalogue object built from the DB or from JSON files)
scrape -> engine  (schema and parsers only; the engine never imports the scraper, a browser or an HTTP client)
```

## Data flow

```
sources (manufacturer pages/PDFs, pro databases, eCalc UI)      stores (product pages, products.json, APIs)
        |  rotorforge_scrape: discover -> fetch (API | structured | HTTP | UC) -> save raw (17)   |
        |  engine parsers: parse -> normalise (06)                     |  extract -> match -> FX -> listings (17)
        v                                                             v
catalog_data/candidates/*.json  ---- validate + promote ---->  catalog_data/sourced/ (or DB tables) + listings
                                                                      |
                                                     Catalogue (in memory, indexed, summaries)
                                                                      |
RequirementSet (Mode 1/2/3)  --->  Engine.build / Engine.feasibility  --->  Build | Refusal | Feasibility
                                                                      |
                                      outputs: BOM, firmware, wiring, guide, visual, explanations, workshop
```

## Runtime components

| Component | Tech | Notes |
|---|---|---|
| Engine | Python 3.12, numpy, scipy, Pydantic v2 | 0.2–0.9 s per build on a 2,000-part synthetic catalogue (ENG-103 done 2026-10-09; the search breadth is a policy value) |
| API | FastAPI (async), uvicorn | REST for build/feasibility/catalogue/policy; WebSocket `/ws/live` for Mode 2; OpenAPI from the Pydantic schemas |
| DB | SQLAlchemy 2 async + Alembic; SQLite (aiosqlite) and Postgres (asyncpg) | built (`rotorforge_db/`); ORM-only features; JSON columns for spec payloads; both dialects tested, Postgres through a Docker container |
| Web | server-rendered Jinja2 templates + Vue 3 components mounted per page; Tailwind; Vite bundling | pages: Home, Build Drone (modes 1/2/3), Build result, Catalogue browser, Policy admin, Workshop |
| LLM | Anthropic API via SDK, tool use | tools: `get_requirement_schema`, `set_fields`, `feasibility`, `build`, `explain`; deterministic template fallback |
| 3D visual | three.js (vendored r160) from the scene JSON | GLB export later via trimesh |
| Acquisition | requests (sitemaps, JSON, PDFs), undetected-chromedriver on real Chrome (pages without an API; eCalc), BeautifulSoup/lxml, pdfplumber, Claude through the Anthropic API (image-only tables) | run on KRC machines; robots and pacing per 17; raw captures saved; Playwright is not used for scraping |
| SITL | ArduPilot SITL (Docker) + MAVSDK/pymavlink | tests the generated parameters and the companion stack |

## Environments

- **Dev**: Docker Compose with `api`, `web` (Vite dev server), `db` (Postgres) and a SQLite
  profile for laptops. `.env` holds `DATABASE_URL`, `ANTHROPIC_API_KEY`, `CATALOG_DIR`.
- **Test**: pytest runs everything: the engine suite; httpx for the API; pytest-playwright
  (headless Chromium) for the pages; `tests_scrape` on saved pages with a no-network guard;
  matrix over SQLite and Postgres from M5.
- **KRC machine**: where acquisition runs: Chrome with a persistent UC profile, logins for
  membership sources (eCalc), the night window, network access to sources (17 §17.11).

## Key design decisions reflected in code

- One `RequirementSet` schema for all three modes (`rotorforge_engine/schema/requirements.py`).
- One engine entry (`Engine.build`, `Engine.feasibility`).
- Two data layers: spec records with per-field provenance; listings attached by component id.
- Policy table as a Pydantic model with per-value meaning, saved as JSON, editable from the admin page.
- Confidence by Monte Carlo over provenance-graded inputs; English written from the breakdown.
- Frame specification emitted when no off-the-shelf frame fits (reliability 0, flagged).
