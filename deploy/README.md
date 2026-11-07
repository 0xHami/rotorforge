# deploy/ — how Rotorforge is run (docs/SERVICE.md)

Two machines (docs/ARCHITECTURE.md, docs/SERVICE.md): the **server box** (one VM or container
host, private use) that runs the api, the database and the nightly validation and backup, and
the **scrape host** (a KRC machine with Chrome and the owner's logins) that runs the
acquisition jobs at night and ships what it fetched to the server.

| Path | What | Item |
|---|---|---|
| `../Dockerfile`, `../.dockerignore` | the api image: python:3.12-slim, the Vite assets built in a node stage, non-root, HEALTHCHECK on /health | DEP-001 |
| `../docker-compose.yml` | profiles `sqlite`, `postgres`, `web`, `sitl`; `./catalog_data` bind-mounted read-write | DEP-002 |
| `web/vite.compose.config.ts` | the Vite config the `web` profile mounts (proxy to the `api` service) | DEP-002 |
| `../.env.example` | every variable, names only, one comment each | DEP-003 |
| `../Makefile` | `install test demo api web ingest scrape db-upgrade db-current docker-build compose-up compose-down jobs-* sitl*` | DEP-004, DEP-007 |
| `nginx/` | reverse proxy with TLS, WebSocket upgrade, asset cache, upload limit; TLS steps | DEP-005 |
| `systemd/` | four service/timer pairs for `scripts/jobs.py` (validation, listings, fx, backup) | DEP-006 |
| `backup.sh` | `scripts/jobs.py backup --once` for cron or by hand (reads `.env`) | DEP-006 |
| `scrape-host/` | `setup.sh` (profile dir, Chrome check, timers) and the scrape-host README | DEP-008 |
| `../tests_deploy/` | the tests for all of the above (`pytest tests_deploy`; Docker-marked tests skip without Docker) | |

## Server box, step by step

```
git clone <repo> ~/rotorforge && cd ~/rotorforge
cp .env.example .env            # POSTGRES_PASSWORD, API_KEY, ANTHROPIC_API_KEY/LLM_ENABLED if Mode 3 is wanted
docker compose --profile postgres up -d --build        # api on 127.0.0.1:8000 (API_PORT), Postgres on 127.0.0.1:55432 (DB_PORT)
curl -s localhost:8000/health
# nginx + TLS: deploy/nginx/README.md
# timers (validation 02:00, backup 03:30): deploy/systemd/README.md
#   the backup job runs on the host: python3 -m venv .venv && .venv/bin/pip install -e ".[db]"; apt install postgresql-client
#   DATABASE_URL=postgresql+asyncpg://rotorforge:<password>@127.0.0.1:55432/rotorforge in .env for jobs.py
```

The api image bakes `catalog_data/` (policy, profiles, the sourced catalogue) and the compose
file mounts the checkout's `catalog_data/` over it, so promote (`POST /api/ingest/promote`, the
admin page) and the nightly report write to the host checkout. The container runs as
`APP_UID` (default 1000): set it to the owner of `catalog_data/` on the host.

SQLite instead of Postgres (`--profile sqlite`): the database file sits on the named volume
`sqlite-data` at `/data/rotorforge.db`; `jobs.py backup` on the host then needs that path
(`docker compose cp api:/data/rotorforge.db ./rotorforge.db` or run the backup inside the
container). Postgres is the production choice (docs/SERVICE.md).

Updating: `git pull && docker compose --profile postgres up -d --build` (migrations run on
start, `MIGRATE_ON_START=true`; set it false and run `make db-upgrade` yourself for a controlled
migration).

## Developer laptop

```
make install && make test                                # .venv, the whole suite (tests_deploy included)
make api                                                 # uvicorn --reload on 127.0.0.1:8000, SQLite file ./rotorforge.db
make web                                                 # Vite on 5173; VITE_DEV_URL=http://localhost:5173/static make api in another shell
docker compose --profile sqlite up -d --build            # or the container
VITE_DEV_URL=http://localhost:5173/static docker compose --profile sqlite --profile web up   # container + Vite container
```

`VITE_DEV_URL` carries `/static` because `rotorforge_web/vite.config.ts` sets `base: "/static/"`:
the dev server serves `@vite/client` and the entries under that prefix, and the api's `vite()`
template helper appends `/@vite/client` and `/<entry>` to the URL as given.

```
```

## Checks the tests run (`pytest tests_deploy`)

`docker build` + a container answering `/health` 200 with `catalogue_kind`; `docker compose
--profile sqlite up -d --build --wait`, `/` 200 containing "Rotorforge", `/health` 200, `down -v`;
`Settings.from_env()` on the `.env.example` names; `python -m rotorforge_db upgrade` then
`current` on a temporary SQLite URL; `nginx -t` in `nginx:alpine` with a self-signed pair;
`jobs.py validation --once` writing a report into a temp dir and `backup --once --dry-run`
printing the commands; `systemd-analyze verify` on the units; `make -n` for every target;
`bash -n setup.sh` plus a dry run and an install into a temporary `XDG_CONFIG_HOME`.
