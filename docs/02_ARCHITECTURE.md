# 02 — Architecture

## Packages (monorepo)

```
rotorforge/
  rotorforge_engine/        BUILT   pure Python engine; no web, DB or LLM dependency
  rotorforge_api/           TODO    FastAPI service (async), WebSocket for Mode 2, admin endpoints
  rotorforge_db/            TODO    SQLAlchemy 2 (async) models + Alembic migrations; SQLite and Postgres
  rotorforge_llm/           TODO    Mode 3 intake (tool-using LLM) and explanation generation
  rotorforge_web/           TODO    Jinja2 pages with Vue 3 islands, Tailwind, Vite (not a SPA)
  rotorforge_workshop/      TODO    workshop rules layer (may live inside the engine as outputs/workshop.py)
  rotorforge_sitl/          TODO    SITL harness + companion-computer software scaffold
  catalog_data/             data: policy, candidates, sourced catalogue, raw captures
  tests/                    BUILT   engine tests + synthetic fixture
  tests_api/ tests_web/     TODO
  docs/                     this documentation
```

Dependency direction (never reversed):

```
web  ->  api  ->  engine
llm  ->  api/engine
db   <-  api  (engine reads a Catalogue object built from the DB or from JSON files)
```

## Data flow

```
sources (manufacturer pages/PDFs, pro databases, eCalc UI)      stores (listings scraper)
        |  ingest: fetch -> save raw -> parse -> normalise            |
        v                                                             v
catalog_data/candidates/*.json  ---- validate + promote ---->  catalog_data/sourced/ (or DB tables)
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
| Engine | Python 3.12, numpy, scipy, Pydantic v2 | 20–600 ms per build on the synthetic catalogue; keep it under 1 s on a 2,000-part catalogue (ROADMAP M3 has the performance work) |
| API | FastAPI (async), uvicorn | REST for build/feasibility/catalogue/policy; WebSocket `/ws/live` for Mode 2; OpenAPI from the Pydantic schemas |
| DB | SQLAlchemy 2 async + Alembic; SQLite (aiosqlite) and Postgres (asyncpg) | ORM-only features; JSON columns for spec payloads; both dialects in CI |
| Web | server-rendered Jinja2 templates + Vue 3 components mounted per page; Tailwind; Vite bundling | pages: Home, Build Drone (modes 1/2/3), Build result, Catalogue browser, Policy admin, Workshop |
| LLM | Anthropic API via SDK, tool use | tools: `get_requirement_schema`, `set_fields`, `feasibility`, `build`, `explain`; deterministic template fallback |
| 3D visual | three.js (vendored r160) from the scene JSON | GLB export later via trimesh |
| Scrapers | requests + BeautifulSoup/lxml, pdfplumber, Playwright (eCalc), vision model (images) | run on KRC machines; raw captures saved |
| SITL | ArduPilot SITL (Docker) + MAVSDK/pymavlink | tests the generated parameters and the companion stack |

## Environments

- **Dev**: Docker Compose with `api`, `web` (Vite dev server), `db` (Postgres) and a SQLite
  profile for laptops. `.env` holds `DATABASE_URL`, `ANTHROPIC_API_KEY`, `CATALOG_DIR`.
- **Test**: pytest for engine; pytest + httpx for API; Playwright for web; matrix over
  SQLite and Postgres.
- **KRC machine**: where scrapers and the eCalc extractor run (network access to sources).

## Key design decisions reflected in code

- One `RequirementSet` schema for all three modes (`rotorforge_engine/schema/requirements.py`).
- One engine entry (`Engine.build`, `Engine.feasibility`).
- Two data layers: spec records with per-field provenance; listings attached by component id.
- Policy table as a Pydantic model with per-value meaning, saved as JSON, editable from the admin page.
- Confidence by Monte Carlo over provenance-graded inputs; English written from the breakdown.
- Frame specification emitted when no off-the-shelf frame fits (reliability 0, flagged).
