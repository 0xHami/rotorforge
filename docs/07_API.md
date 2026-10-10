# 07 — API service (`rotorforge_api/`) — designed, not built

FastAPI, async, Pydantic v2 schemas reused from the engine. The service owns the
catalogue in memory (loaded from the DB or `catalog_data/sourced`), the policy, and the
engine instance; it exposes REST for builds and catalogue queries and a WebSocket for the
live form (Mode 2). No LLM calls here except the explanation endpoint delegating to
`rotorforge_llm` with the template fallback.

Milestone 2 ships this service early, on the JSON catalogue, with file persistence
(`data/builds/<run_id>.json`, `catalog_data/profiles/*.json`) until the database arrives
in M5. The routes do not change when the store behind them changes.

## Package layout

```
rotorforge_api/
  main.py              create_app(): lifespan loads Catalogue + Policy, mounts routers, CORS, static
  deps.py              get_engine(), get_catalogue(), get_policy(), get_session()
  settings.py          pydantic-settings: DATABASE_URL, CATALOG_DIR, POLICY_PATH, ANTHROPIC_API_KEY, LLM_ENABLED
  routes/build.py      POST /api/build, POST /api/feasibility, POST /api/reevaluate, GET /api/builds/{run_id}
  routes/catalogue.py  GET /api/components, GET /api/components/{id}, GET /api/listings/{component_id}, GET /api/stats
  routes/policy.py     GET /api/policy, PUT /api/policy, GET /api/policy/history
  routes/profiles.py   GET/POST/DELETE /api/profiles
  routes/outputs.py    GET /api/builds/{run_id}/bom?quantity=N, /firmware, /wiring, /guide, /visual.json, /visual.html, /explain
  routes/workshop.py   POST /api/workshop (build run_id + quantity + technicians) -> workshop list
  routes/ingest.py     POST /api/ingest/candidates (upload candidate JSON), POST /api/ingest/promote, GET /api/ingest/held
  ws/live.py           WebSocket /ws/live: Mode 2 session
  schemas.py           request/response wrappers (RunResult = Build | Refusal with run_id, engine_version, policy_hash, catalogue_hash)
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
| POST | `/api/workshop` | `{run_id, quantity, technicians, throughput_per_week}` | workshop list | 11_WORKSHOP |
| POST | `/api/ingest/candidates` | candidate JSON | validation report | |
| POST | `/api/ingest/promote` | | promoted/held counts | |
| GET | `/api/ingest/held` | | held candidates with reasons | |
| GET | `/health` | | version, catalogue hash, policy hash | |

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

## Checklist
- [ ] API-001 `create_app()` with lifespan loading Catalogue + Policy; `/health` — test: tests_api/test_health.py
- [ ] API-002 settings from env; SQLite default, Postgres when `DATABASE_URL` says so — test: both
- [ ] API-003 `POST /api/build` + persistence (JSON file store under `data/builds/` until DAT-015) + `GET /api/builds/{run_id}` — test: build returns Build or Refusal; stored and re-read
- [ ] API-004 `POST /api/feasibility` — test: envelope on partial input
- [ ] API-005 `POST /api/reevaluate` (after ENG-123) — test: swap recomputes
- [ ] API-006 catalogue endpoints with paging and filters — test: filter by category/cells
- [ ] API-007 policy GET/PUT with versioning (DAT-017) — test: PUT creates version; engine uses the new values on the next build
- [ ] API-008 profiles CRUD + seeds — test: six profiles present
- [ ] API-009 outputs endpoints (bom, firmware, wiring, guide, visual, explain) — test each returns 200 with the expected shape
- [ ] API-010 workshop endpoint (after WSH-010) — test
- [ ] API-011 ingest endpoints — test: upload candidate → held/promoted
- [ ] API-012 WebSocket `/ws/live` with seq, debounce-tolerant cancellation — test: send 5 rapid messages, last result wins
- [ ] API-013 OpenAPI + generated Mode 3 tool definitions from the same schemas — test: schema contains RequirementSet fields with descriptions
- [ ] API-014 API key gate toggle — test: 401 when enabled and missing
- [ ] API-016 `GET /api/policy/margins` and margin presets CRUD; `RequirementSet.margin_profile/margin_overrides` accepted by build/feasibility/ws (they already are fields of the schema) — test: a build with `margin_profile=minimal` returns `margins.profile == "minimal"`; a bad override returns the engine's inputs refusal (not a 500)
- [ ] API-015 Run metadata on every result: run_id, engine_version, policy_hash, catalogue_hash (ENG-121, DAT-021) — test
- [ ] API-017 `/health` and `GET /api/stats` report `catalogue_kind` (`synthetic_fixture` | `sourced`), the catalogue hash and listing freshness (oldest and newest `retrieved_at`) so the page banner is truthful (WEB-019) — test: the fixture reports `synthetic_fixture`
