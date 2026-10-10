# 07 — API service (`rotorforge_api/`) — built (05–08 round, 2026-10-10)

FastAPI, async, Pydantic v2 schemas reused from the engine. The service owns the
catalogue in memory (loaded from `catalog_data/sourced`, merged with the components the
database holds; an empty catalogue when the sourced directory has no parts yet (every build then refuses; the synthetic fixture is test-only and reaches the service only through `create_app(catalogue=...)`), and every result
and page says so), the policy (the database's latest version wins when it is newer than the
file), and the engine instance; it exposes REST for builds and catalogue queries and a
WebSocket for the live form (Mode 2). No LLM calls here except the explanation endpoint,
which reports `source: template` until the LLM layer exists (docs/09).

Persistence is the database package from the start (`rotorforge_db`, SQLite by default,
Postgres when the URL says so; migrations run on startup when `MIGRATE_ON_START` is true, the
default): builds, policy versions, profiles, margin presets, candidates. Profiles are seeded
from `catalog_data/profiles/*.json`. The routes do not change when the store behind them
changes. Tests: `tests_api/test_api.py` (16 tests; the Postgres leg runs when
`ROTORFORGE_TEST_PG_URL` is set, otherwise skipped with a reason).

## Package layout

```
rotorforge_api/
  main.py              create_app(settings, catalogue, policy): startup loads Catalogue + Policy, migrates, seeds profiles,
                       mounts routers, CORS, static; API-key middleware for /api* when a key is configured
  deps.py              get_engine(), get_catalogue(), get_policy(), get_session()
  settings.py          dataclass Settings.from_env(), unprefixed names (docs/14, .env.example): DATABASE_URL, CATALOG_DIR,
                       POLICY_PATH, PROFILES_DIR, MODELS_DIR, API_KEY, LLM_ENABLED, LLM_PROVIDER,
                       ANTHROPIC_API_KEY, ROTORFORGE_LLM_MODEL, WEB_DIR, VITE_DEV_URL, MIGRATE_ON_START, SEED_ON_START, CORS_ORIGINS
  routes/health.py     GET /health
  routes/build.py      POST /api/build (+ alternatives, max_candidates), POST /api/feasibility, POST /api/reevaluate,
                       GET /api/builds, GET /api/builds/{run_id}
  routes/catalogue.py  GET /api/components, GET /api/components/{id}, GET /api/listings/{component_id}, GET /api/stats
  routes/policy.py     GET/PUT /api/policy, GET /api/policy/history, GET /api/policy/margins, margin presets CRUD
  routes/profiles.py   GET/POST/DELETE /api/profiles (delete needs X-User and ownership)
  routes/outputs.py    GET /api/builds/{run_id}/bom?quantity=N, /firmware, /wiring, /guide (md|html), /visual.json, /visual.html, /explain
  routes/ingest.py     POST /api/ingest/candidates (list or {sources, components}), GET /api/ingest/held, POST /api/ingest/promote
  routes/tools.py      GET /api/tools: the Mode 3 tool definitions generated from the RequirementSet schema
  routes/pages.py      Jinja2 pages (templates in rotorforge_web/templates; Vite manifest or dev server); no catalogue status line on the pages since 2026-10-10 (the state is /health)
  ws/live.py           WebSocket /ws/live: Mode 2 session (seq, cancellation, stale drop, results persisted)
  schemas.py           request/response wrappers; util.py json_safe/respond
  (workshop endpoint)  not here: API-010 is built with the workshop layer as WSH-013 (docs/11)
```

## Endpoints

| Method | Path | Body / params | Returns | Notes |
|---|---|---|---|---|
| POST | `/api/build` | `RequirementSet` | `RunResult` (Build or Refusal + run metadata) | persists to `builds` |
| POST | `/api/feasibility` | partial `RequirementSet` | `Feasibility` | used by Mode 2 and 3 |
| POST | `/api/reevaluate` | `{run_id, swaps: {role: component_id}}` | `RunResult` | needs ENG-123 |
| GET | `/api/builds/{run_id}` | | `RunResult` | |
| GET | `/api/components` | `category, q, cells, prop_in, sourced_only=true, limit, offset` | page of components with summaries | |
| GET | `/api/components/{id}` | | component + provenance + listings + validation findings | |
| GET | `/api/listings/{component_id}` | | listings (latest per store) | |
| GET | `/api/stats` | | catalogue stats, sourced counts by category | |
| GET/PUT | `/api/policy` | `Policy` | `Policy` with `describe()` | PUT creates a new version |
| GET | `/api/policy/history` | | versions | |
| GET | `/api/policy/margins` | | the three profiles' values, `user_adjustable` keys with meanings and allowed ranges | what the Margins panel renders |
| GET/POST/DELETE | `/api/margin-presets` | `{name, profile, overrides}` | | a user's saved margin choices (DAT-022) |
| GET/POST/DELETE | `/api/profiles` | `Profile{name, requirement}` | | seeded with the six aircraft |
| GET | `/api/builds/{run_id}/bom` | `quantity, prop_sets, extra_packs, sorties_per_day, charge_time_min` | BOM lines + totals | |
| GET | `/api/builds/{run_id}/firmware` | | `{ardupilot: {...}, betaflight: [...], bench_steps: [...]}` | |
| GET | `/api/builds/{run_id}/wiring` | | wiring rows | |
| GET | `/api/builds/{run_id}/guide` | | the build guide (10_OUTPUTS) | |
| GET | `/api/builds/{run_id}/visual.json` / `.html` | | scene JSON / self-contained page | |
| GET | `/api/builds/{run_id}/explain` | `llm=true|false` | English explanation | template fallback when LLM off |
| POST | `/api/workshop` | `{run_id, quantity, technicians, throughput_per_week}` | workshop list | built with the workshop layer (WSH-013, docs/11) |
| POST | `/api/ingest/candidates` | candidate JSON (list, or `{sources, components}` as the CLI writes) | validation report: accepted / held (with reasons) / rejected | held candidates are queued in state `held` |
| POST | `/api/ingest/promote` | | promoted/held counts, components added to the live catalogue, new catalogue hash | |
| GET | `/api/ingest/held` | | held candidates with reasons | |
| GET | `/api/tools` | | the Mode 3 tool definitions (8) generated from the RequirementSet schema | API-013 |
| GET | `/health` | | version, catalogue kind and hash, listing freshness, policy version and hash | |
| GET | `/`, `/build`, `/builds/{run_id}`, `/catalogue`, `/policy` | | server-rendered pages with Vue islands (docs/08); the pages carry no catalogue status line (owner's instruction, 2026-10-10) | API-017 / WEB-019 |

## WebSocket `/ws/live` (Mode 2)

Client sends `{"type": "fields", "fields": {...partial RequirementSet...}}` on every change
(the page debounces at ~200 ms). Server replies:
- `{"type": "feasibility", "data": Feasibility}` immediately on every message;
- `{"type": "result", "data": RunResult}` when `missing_fields` is empty, with the full build or refusal;
- `{"type": "error", "constraint": ..., "asked": ..., "possible": ...}` for refusals is **not** a separate type — refusals are results with `ok=false` so the UI treats them uniformly.
Each message carries a client `seq`; the server echoes it and drops stale responses. One engine run per message, cancelled if a newer message arrives (asyncio task per connection).

## Conventions
- All responses are the Pydantic models' JSON; `inf`/`nan` never appear (engine clamps).
- Errors: 422 for validation; 409 for policy version conflicts; 404 for unknown run_id/component.
- Auth: none in v1 (private use); a single API key header for the KRC deployment (`X-API-Key`) toggled by settings.
- OpenAPI served at `/docs`; the Mode 3 tool definitions are generated from the same schemas.

## Checklist (all tests in `tests_api/test_api.py`)
- [x] API-001 `create_app()` with startup loading Catalogue + Policy; `/health` — test: test_health_reports_catalogue_kind_hashes_and_freshness
- [x] API-002 settings from env; SQLite default, Postgres when the URL says so — tests: test_settings_from_env_and_sqlite_default; test_app_runs_on_postgres_when_configured (runs against the Docker `postgres:16` when `ROTORFORGE_TEST_PG_URL` is set, skipped with a reason otherwise)
- [x] API-003 `POST /api/build` + persistence (`rotorforge_db` builds table; the database existed before the API, so no file store) + `GET /api/builds`, `GET /api/builds/{run_id}` — test: test_build_is_persisted_with_run_metadata_and_read_back
- [x] API-004 `POST /api/feasibility` — test: test_feasibility_on_partial_input
- [x] API-005 `POST /api/reevaluate` (ENG-123) — test: test_reevaluate_swaps_a_part (404 unknown run, 409 on a refusal, 422 on a bad role)
- [x] API-006 catalogue endpoints with paging and filters (category, q, cells, prop_in) and the detail with sources, listings and validation findings — test: test_catalogue_endpoints_filter_and_detail
- [x] API-007 policy GET/PUT with versioning (DAT-017): PUT bumps the version, 409 on a stale `expected_version`, 422 on an invalid table; the engine uses the new values on the next build — test: test_policy_put_creates_a_version_the_engine_uses
- [x] API-008 profiles CRUD + seeds (six aircraft from `catalog_data/profiles/`) — test: test_profiles_seeded_and_crud
- [x] API-009 outputs endpoints (bom, firmware, wiring, guide md and html, visual json and html, explain; 409 for a refusal) — test: test_outputs_endpoints
- [x] API-010 ~~workshop endpoint (after WSH-010) — test~~ — struck 2026-10-10: the same box as WSH-013 (docs/11), which carries the endpoint and its test with the workshop layer
- [x] API-011 ingest endpoints: upload (list or `{sources, components}`), held with reasons, promote into the database and the live catalogue — test: test_ingest_upload_held_and_promote
- [x] API-012 WebSocket `/ws/live` with seq, cancellation of the running build when a newer message arrives, stale drop — test: test_ws_live_last_message_wins (five rapid messages, the last one's result wins)
- [x] API-013 OpenAPI + generated Mode 3 tool definitions (`GET /api/tools`) from the same schemas — test: test_openapi_and_mode3_tools_come_from_the_same_schema
- [x] API-014 API key gate toggle (`X-API-Key` on `/api*` when `API_KEY` is set; pages and `/health` stay open) — test: test_api_key_gate
- [x] API-016 `GET /api/policy/margins` (three profiles' values from the live table, `user_adjustable` with meanings and ranges) and margin presets CRUD with `X-User`; `margin_profile` / `margin_overrides` accepted by build, feasibility and the socket — test: test_margins_endpoint_presets_and_profile_builds (`minimal` recorded; a bad override is the engine's inputs refusal, not a 500)
- [x] API-015 Run metadata on every result: run_id, engine_version, policy_hash, catalogue_hash (ENG-121, DAT-021) — test: test_build_is_persisted_with_run_metadata_and_read_back
- [x] API-017 `/health` and `GET /api/stats` report `catalogue_kind` (`sourced`; `synthetic_fixture` only when a test injects the fixture, since 2026-10-10 the service never loads it), the catalogue hash and listing freshness (oldest and newest `retrieved_at`); the pages themselves carry no catalogue status line since 2026-10-10 (owner's instruction; the former banner is struck in docs/08 WEB-019) — tests: test_health_reports_catalogue_kind_hashes_and_freshness, test_pages_carry_the_catalogue_banner
