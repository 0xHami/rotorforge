# 14 — Deployment and environments — designed

## Dev with Docker Compose

```
services:
  api:   build: .  command: uvicorn rotorforge_api.main:app --reload --host 0.0.0.0 --port 8000
         env: DATABASE_URL, CATALOG_DIR=/data/catalog_data, POLICY_PATH, ANTHROPIC_API_KEY, LLM_ENABLED
         volumes: ./:/app, ./catalog_data:/data/catalog_data
  web:   image: node:20  command: npm run dev (Vite, proxies /api and /ws to api)   ports: 5173
  db:    image: postgres:16   env: POSTGRES_DB=rotorforge ...   volumes: pgdata
  sitl:  (profile: sitl) ArduPilot SITL image for 12_DRONE_SOFTWARE_SITL
```
Profiles: `sqlite` (no db service; `DATABASE_URL=sqlite+aiosqlite:///./rotorforge.db`) and `postgres`.

## Environment variables

| Var | Meaning | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy async URL | `sqlite+aiosqlite:///./rotorforge.db` |
| `CATALOG_DIR` | JSON catalogue directory (used until the DB is the source of truth, and as export) | `catalog_data/sourced` |
| `POLICY_PATH` | policy JSON | `catalog_data/policy/default.json` |
| `ANTHROPIC_API_KEY` | Mode 3 and explanations; image transcription in ingestion | unset (LLM off) |
| `LLM_ENABLED` | toggle | `false` |
| `API_KEY` | optional header gate | unset |
| `RAW_DIR` | saved captures | `catalog_data/raw` |
| `CHROME_BINARY` | Chrome/Chromium that UC drives on the scrape host (snap Chromium needs it set) | auto-detect |
| `UC_PROFILE_DIR` | persistent browser profile (cookies, logins) for UC | `~/.rotorforge/chrome-profile` |
| `SCRAPE_WINDOW` | hours of day acquisition may run on the KRC machine | `22-06` |
| `FX_SOURCE` | daily exchange-rate source for listings | `ecb` |

## Migrations
Alembic in `rotorforge_db/alembic/`; `alembic upgrade head` on start (api lifespan runs it in dev; explicit in prod). Both dialects tested in CI (TST-007).

## Production (private use, one box)
Single VM or container host: `api` behind nginx (TLS), Postgres, the built web assets served by the api (static), a cron/`systemd` timer for CAT-021 (validation) and the listing scraper. Backups: Postgres dump nightly + `catalog_data/raw` rsync. No public exposure until the licence audit (CAT-022) is in place.

The **scrape host** is a KRC machine (not the server): Chrome, the UC profile with the
membership logins, the night window, and `rotorforge_scrape` jobs on a timer; it syncs
captures, frontier files and listings to the shared `catalog_data/` or pushes candidates
to the api's ingest endpoints (17 §17.11).

## Checklist
- [ ] DEP-001 Dockerfile for the api (python 3.12-slim, `pip install -e ".[api,ingest]"`) — test: image builds, `/health` 200
- [ ] DEP-002 docker-compose with sqlite and postgres profiles, web dev service — test: `docker compose --profile sqlite up` serves the home page
- [ ] DEP-003 Settings module and `.env.example` — test: settings load
- [ ] DEP-004 Alembic wired into the api lifespan (dev) and a `rotorforge-db upgrade` command — test
- [ ] DEP-005 nginx config and TLS notes for the KRC box — doc + smoke test
- [ ] DEP-006 Scheduled jobs: validation (CAT-021), listing refresh, backup — timer files + test that jobs run once
- [ ] DEP-007 Makefile/justfile: `install`, `test`, `demo`, `api`, `web`, `sitl`, `ingest`, `scrape` targets — present
- [ ] DEP-008 Scrape host setup: Chrome, `UC_PROFILE_DIR` created by a first headed login run, window, timers for discovery / spec refresh / listing refresh / FX, sync to `catalog_data/` — doc + smoke test: `python -m rotorforge_scrape.cli status` runs on a fresh checkout
