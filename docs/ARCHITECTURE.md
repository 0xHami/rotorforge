# Architecture

## Packages

```
rotorforge_engine/   pure Python engine: schema, policy, physics, geometry, electrical, assembly, proofs, search,
                     confidence, margins, outputs, catalogue store and ingestion parsers (docs/ENGINE.md, docs/DATA.md)
rotorforge_api/      FastAPI service: REST, WebSocket for Mode 2, pages, ingest queue, policy admin (docs/SERVICE.md)
rotorforge_db/       SQLAlchemy 2 async models, Alembic migrations, repositories; SQLite and Postgres (docs/DATA.md)
rotorforge_llm/      Mode 3 intake (tool loop, guardrails, number validation), explanations and design proposals
                     (docs/SERVICE.md)
rotorforge_web/      Jinja2 templates with Vue 3 islands, Tailwind, Vite; served by the API (docs/SERVICE.md)
rotorforge_scrape/   acquisition: access register, robots, pacing, HTTP and browser fetchers, captures, frontier,
                     discovery, adapters, listings, jobs, status, CLI; gated/ for sources behind a membership or key
                     (docs/ACQUISITION.md, docs/SOURCES.md)
rotorforge_sitl/     ArduPilot SITL harness (Docker), companion-computer and ground-station scaffolds, Betaflight check
catalog_data/        policy, access register, profiles, candidates, the sourced catalogue, the design library, models,
                     reports; raw captures and frontier files (git-ignored)
tests/ tests_db/ tests_api/ tests_llm/ tests_scrape/ tests_sitl/ tests_web/ tests_deploy/   docs/TESTING.md
deploy/              nginx, systemd timers, scrape-host setup, backup script; Dockerfile, docker-compose.yml, Makefile
```

Dependency direction, never reversed:

```
web -> api -> engine        llm -> api, engine        db <- api
scrape -> engine (schema and parsers only; the engine never imports the scraper, a browser or an HTTP client)
sitl -> engine (firmware output and the Betaflight target parser)
```

## Data flow

```
publishers (pages, PDFs, .dat, images, calculator UI)          stores (products.json, JSON-LD, APIs)
   | rotorforge_scrape: register -> robots -> pacing -> fetch (API | structured | HTTP | browser) -> raw capture
   | engine parsers: parse -> normalise -> CandidateRecord        | extract -> match -> FX -> listings
   v                                                             v
catalog_data/candidates/*.json -- validate + merge + promote --> catalog_data/sourced/ (+ database) + listings
                                                                 |
                                                   Catalogue (in memory, indexed, summaries)
                                                                 |
RequirementSet (Mode 1 | 2 | 3) --> Engine.build / feasibility / reevaluate --> Build | Refusal | Feasibility
                                                                 |
                      outputs: BOM, firmware, wiring, placement, 3D scene, guide, CAD, explanations, workshop
                                                                 |
library draws --> a model proposes requests --> Engine.build --> design records with their verifications
                                                (catalog_data/designs/: kept at the confidence asked, refusals in the run report)
```

## Runtime

| Component | Technology | Notes |
|---|---|---|
| Engine | Python 3.12+, numpy, scipy, Pydantic v2 | under 1 s per build on a 2,000-part catalogue; search breadth is policy |
| API | FastAPI, uvicorn | REST for build, feasibility, catalogue, policy, outputs, ingest; WebSocket `/ws/live`; OpenAPI from the schemas |
| Database | SQLAlchemy 2 async + Alembic; SQLite (aiosqlite) or Postgres (asyncpg) | JSON columns for spec payloads; indexed columns duplicated for queries |
| Web | Jinja2 pages + Vue 3 islands, Tailwind 4, Vite 6, three.js | pages: home, build (three modes), result, catalogue, policy and ingest admin, workshop, designs |
| LLM | Anthropic SDK with tool use; scripted and rule-based clients for tests | tools generated from the requirement schema; the design proposer's one tool is forced |
| Acquisition | requests, undetected-chromedriver on real Chrome, BeautifulSoup, lxml, pdfplumber, Claude through the Anthropic API for image-only tables | runs on KRC machines; tested on saved pages |
| Simulator | ArduCopter SITL in Docker, pymavlink, MAVProxy | flies the generated parameters; companion and ground-station scaffolds |

## Environments

- Dev: `.venv`, SQLite by default; Docker Compose profiles `sqlite`, `postgres`, `web` (Vite dev server), `sitl`.
- Test: `pytest` runs everything; Postgres legs when `ROTORFORGE_TEST_PG_URL` is set; Playwright Chromium for the
  pages; sockets blocked in the acquisition and LLM suites; simulator and Docker-backed tests skip without Docker.
- Server box: the image behind nginx with TLS, Postgres, nightly validation and backup timers.
- Scrape host: a KRC machine with Chrome, a persistent browser profile holding the membership logins, the night
  window and the acquisition timers; results reach the server by rsync or the ingest endpoint.

## Design decisions reflected in code

- One `RequirementSet` for all three modes; one engine entry (`build`, `feasibility`, `reevaluate`).
- Spec records with per-field provenance; listings attached by component id.
- The policy table is a Pydantic model with a meaning per value, saved as JSON, editable from the admin page.
- Confidence by Monte Carlo over provenance-graded inputs; English written from the breakdown.
- A frame specification is emitted when no off-the-shelf frame fits (reliability 0, flagged).
- Placement is the single source of truth for the scene, the drawings, the printed parts and wire lengths.
- A design record is a build's figures copied with what computed them and who verified them; a later verifier adds an
  entry and none is rewritten.
