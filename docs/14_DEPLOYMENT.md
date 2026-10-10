# 14 — Deployment and environments — built 2026-10-10 (14–18 round)

Two machines (DECISIONS §8): the **server box** (one VM or container host, private use) runs
the api, the database, the nightly validation and the backup; the **scrape host** (a KRC
machine with Chrome and the owner's logins) runs the acquisition jobs at night and ships what
it fetched to the server. Files: `Dockerfile`, `.dockerignore`, `docker-compose.yml`,
`Makefile`, `.env.example`, `scripts/jobs.py`, `deploy/` (README, `nginx/`, `systemd/`,
`scrape-host/`, `web/`, `backup.sh`). Tests: `tests_deploy/` — 54 on the dev box with Docker
on 2026-10-10 (image built, container healthy, both compose profiles up, `nginx -t`,
`systemd-analyze verify`), plus the jobs added at the end of the round; the four Docker-backed
tests skip in CI with a reason (`ROTORFORGE_SKIP_DOCKER=1`) and run with `make test` here.

## The image (DEP-001)

`python:3.12-slim`; a `node:22` stage builds the Vite assets; `pip install -e ".[api,ingest,llm]"`
at `/app`; a non-root `app` user (`APP_UID` / `APP_GID`, default 1000: set them to the owner of
`./catalog_data` on the host); `HEALTHCHECK` on `/health`; `catalog_data/` (policy, profiles,
the sourced catalogue) is baked in and bind-mounted over by compose. Built on 2026-10-10:
229 MB content; `/health` answered with the sourced catalogue (2 components), `/` served the
home page and its built assets, the container ran as `uid=1000(app)` and reported `healthy`.

## Compose (DEP-002)

```
docker compose --profile sqlite up -d --build          # api on 127.0.0.1:${API_PORT:-8000}, SQLite on the sqlite-data volume (/data/rotorforge.db)
docker compose --profile postgres up -d --build        # api-postgres (network alias `api`) + healthchecked postgres:16 on 127.0.0.1:${DB_PORT:-55432}
VITE_DEV_URL=http://localhost:5173/static docker compose --profile sqlite --profile web up    # + the Vite dev server (node:22) on ${WEB_PORT:-5173}
docker compose --profile sitl build                    # the ArduPilot SITL harness image (the runner starts its own containers, docs/12)
```

| Service | Profile | What |
|---|---|---|
| `api` | `sqlite` | the image, `DATABASE_URL=sqlite+aiosqlite:////data/rotorforge.db`, volume `sqlite-data`; `./catalog_data` mounted read-write so promote and the nightly report write to the host checkout |
| `api-postgres` | `postgres` | the same image against `db`, network alias `api` (one service cannot carry two `DATABASE_URL`s per profile, hence two definitions sharing YAML anchors) |
| `db` | `postgres` | `postgres:16` with a healthcheck, user `rotorforge`, `POSTGRES_PASSWORD` |
| `web` | `web` | `node:22` running Vite with `deploy/web/vite.compose.config.ts` (proxy to the `api` service; the project's own `vite.config.ts` proxies to 127.0.0.1); `node_modules` on a volume, first `npm ci` ~3 min |
| `sitl` | `sitl` | builds `rotorforge-sitl:latest` (docs/12) |

Verified 2026-10-10: `--profile sqlite up --wait` → `/` 200 and `/health` 200, `/data/rotorforge.db`
owned by `app`, `down -v` removes the volume; `--profile postgres` → `db` and `api-postgres`
healthy, migrations ran on Postgres; the `web` profile served `@vite/client` and proxied
`/api/stats`. `VITE_DEV_URL` carries `/static` because `rotorforge_web/vite.config.ts` sets
`base: "/static/"` (without it the tags 404).

## Environment variables (DEP-003; names in `.env.example`, values never committed)

Read by `rotorforge_api.settings.Settings.from_env()` (an empty value counts as unset):

| Var | Meaning | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy async URL | `sqlite+aiosqlite:///./rotorforge.db` |
| `CATALOG_DIR` | the sourced JSON catalogue directory | `catalog_data/sourced` |
| `ROTORFORGE_CATALOGUE` | `auto` (the sourced directory when it has parts, else the fixture with a banner) · `fixture` · `dir` | `auto` |
| `POLICY_PATH` | policy JSON | `catalog_data/policy/default.json` |
| `PROFILES_DIR`, `MODELS_DIR` | reference-aircraft profiles seeded into the database; manufacturer 3D models with their licences | `catalog_data/profiles`, `catalog_data/models` |
| `API_KEY` | when set, `/api*` and `/ws*` need it in `X-API-Key`; pages and `/health` stay open | unset |
| `LLM_ENABLED`, `LLM_PROVIDER`, `ANTHROPIC_API_KEY`, `ROTORFORGE_LLM_MODEL` | Mode 3 and explanations (docs/09) | off |
| `WEB_DIR`, `VITE_DEV_URL` | templates and built assets; the Vite dev server (`http://localhost:5173/static`) | `rotorforge_web`, unset (built assets) |
| `MIGRATE_ON_START`, `SEED_ON_START` | Alembic to head and profile seeding in the api lifespan | `true`, `true` |
| `CORS_ORIGINS` | comma-separated | `http://localhost:5173,http://127.0.0.1:5173` |

Compose only (interpolated, never read by the application): `API_PORT` 8000, `WEB_PORT` 5173,
`DB_PORT` 55432, `POSTGRES_PASSWORD`, `APP_UID` / `APP_GID` 1000, `SITL_URL`.

Scrape host, read by `rotorforge_scrape.settings.ScrapeSettings.from_env()` (docs/17 §17.2):
`RAW_DIR`, `FRONTIER_DIR`, `LISTINGS_DIR`, `FX_DIR`, `CANDIDATES_DIR`, `STATUS_DIR`,
`CATALOG_DIR` (the catalogue listings are matched against), `DATABASE_URL` (the builds table
defines the hot parts refreshed daily), `ACCESS_REGISTER`, `CHROME_BINARY` (snap Chromium needs
it set), `UC_PROFILE_DIR` (`~/.rotorforge/chrome-profile`; under `~/snap/chromium/common/` with
the snap), `UC_HEADLESS` (`true`), `SCRAPE_WINDOW` (`22-06`), `SCRAPE_CONTACT`,
`SCRAPE_BUDGET_MANUFACTURER` / `_STORE` / `_DATABASE` (500 / 300 / 200), `FX_SOURCE` (`ecb`).
Jobs: `BACKUP_DIR` (`backups/`). Gated-source credentials: docs/18.

## Migrations (DEP-004)

Alembic in `rotorforge_db/alembic/`; the api lifespan runs `upgrade head` when
`MIGRATE_ON_START` is true (the default); for a controlled migration set it false and run
`python -m rotorforge_db upgrade` (`current` shows the revision; `make db-upgrade`,
`make db-current`). Both dialects are tested (TST-007, DEP-004's test on a temporary SQLite URL).

## Production: the server box (DEP-005, DEP-006)

`api` behind nginx with TLS (`deploy/nginx/rotorforge.conf`: HTTP → HTTPS, the ACME webroot,
`/ws/` upgrade for Mode 2, `/static/` with an immutable cache, 64 MB uploads for candidate
files; certbot and self-signed steps in `deploy/nginx/README.md`; `nginx -t` in `nginx:alpine`
is the test), Postgres, the built web assets served by the api. Timers (`deploy/systemd/`, user
units installed by `deploy/scrape-host/setup.sh --jobs all` or by hand): `rotorforge-validation`
nightly 02:00 (`scripts/jobs.py validation --once` → the CAT-021 report), `rotorforge-backup`
nightly 03:30 (`pg_dump` custom format, or the SQLite online backup, plus `rsync` of
`catalog_data/raw` into `BACKUP_DIR`, keeping 30 dumps; `deploy/backup.sh` for cron). No public
exposure until the licence audit (CAT-022) is in place.

## The scrape host (DEP-008; runbook docs/17 §17.11, `deploy/scrape-host/README.md`)

`make install`, `.env` from the example, `deploy/scrape-host/setup.sh` (idempotent: the UC
profile directory, the Chrome check with the snap hint, the four user timers), one headed
`python -m rotorforge_scrape.cli browser` to put the membership logins into the profile,
`python -m rotorforge_scrape.cli status` before and after each night. Timers, all inside the
window and each a `scripts/jobs.py <job> --once`: `rotorforge-discover` weekly Sunday 22:30
(every built adapter with seeds → the frontier), `rotorforge-listings` nightly 23:00,
`rotorforge-specs` nightly 00:30 (due pages, PDFs and `.dat` files → captures → candidate
files), `rotorforge-fx` daily 18:00. A blocked source makes its unit fail so it is read; a block
is never retried by a timer. Results (raw captures, frontier, candidates, listings, rates) go to
the server by `rsync` of `catalog_data/` or through `POST /api/ingest/candidates`.

## Makefile (DEP-007)

`help install test demo api web ingest scrape db-upgrade db-current docker-build compose-up
compose-down compose-logs jobs-validation jobs-backup jobs-discover jobs-specs jobs-listings
jobs-fx sitl sitl-test sitl-unit`; `make -n <target>` shows a command, `PROFILE=postgres`
switches the compose profile, `PYTHON=` the interpreter.

## Findings of the round

- The venv's editable install only mapped `rotorforge_engine` (installed before the other
  packages existed), so `scripts/jobs.py` puts the checkout on `sys.path`; `pip install -e .`
  was run again on the dev box.
- docs/07 and docs/08 named `ROTORFORGE_`-prefixed settings and a `VITE_DEV_URL` without the
  Vite base; the code reads unprefixed names and needs `/static`: both docs were corrected to
  the code (CLAUDE.md §6: the test decides).
- Postgres backups from the host need `postgresql-client` (`pg_dump`), absent on the dev box,
  so that path was proven in dry run only; nginx ≥ 1.25.1 prefers `http2 on;` (the config
  keeps the portable `listen … http2` form for distro nginx 1.24).

## Checklist

- [x] DEP-001 Dockerfile: `python:3.12-slim`, dependencies from pyproject then `".[api,ingest,llm]"` editable at `/app`, `node:22` stage builds the Vite assets, non-root `app` (`APP_UID`), `HEALTHCHECK /health`, `.dockerignore` — tests: `test_dockerfile.py::test_dockerfile_declares_the_base_images_user_healthcheck_and_command`, `test_dockerignore_keeps_the_venv_git_node_modules_captures_and_secrets_out`, `test_image_builds_and_a_container_answers_health_with_the_catalogue_kind` (docker; 229 MB image, `/health` 200 on 2026-10-10)
- [x] DEP-002 `docker-compose.yml` profiles `sqlite` (api, `sqlite-data` volume) / `postgres` (`api-postgres` + healthchecked `postgres:16`, alias `api`) / `web` (`node:22` Vite via `deploy/web/vite.compose.config.ts`, 5173) / `sitl` (harness build); `./catalog_data` read-write — tests: `test_compose.py::test_compose_file_declares_the_profiles_volumes_and_database_urls`, `test_compose_config_is_valid_for_every_profile` (docker), `test_compose_sqlite_profile_serves_the_home_page_and_health` (docker)
- [x] DEP-003 `Settings.from_env()` and `.env.example` (every deployment, compose, scrape-host and jobs variable, names only, one comment each) — tests: `test_settings_env.py::test_env_example_lists_every_deployment_and_scrape_host_variable_with_a_comment`, `test_settings_load_from_the_example_environment_with_the_documented_defaults`, `test_settings_take_values_from_the_environment`
- [x] DEP-004 Alembic on start (`MIGRATE_ON_START`) and `python -m rotorforge_db upgrade | current` with `make db-upgrade` / `db-current` — tests: `test_db_cli.py::test_rotorforge_db_upgrade_then_current_on_a_temporary_sqlite_url`, `test_rotorforge_db_reads_database_url_from_the_environment`, `test_make_db_targets_wrap_the_cli`
- [x] DEP-005 `deploy/nginx/rotorforge.conf` (TLS, HTTP → HTTPS, ACME webroot, `/ws/` upgrade, `/static/` immutable cache, `client_max_body_size 64m`) + README with the certbot steps — tests: `test_nginx.py::test_nginx_conf_covers_proxy_websocket_static_cache_tls_and_upload_limit`, `test_nginx_t_accepts_the_config_in_the_official_image` (docker)
- [x] DEP-006 `scripts/jobs.py validation | discover | specs | listings | fx | backup --once [--dry-run]`, `deploy/systemd` timers (validation 02:00, backup 03:30, discover Sun 22:30, listings 23:00, specs 00:30, fx 18:00), `deploy/backup.sh` — tests: `test_jobs.py::test_validation_once_writes_a_dated_report_into_the_directory_given`, `test_validation_refuses_a_missing_catalogue_directory`, `test_validation_default_catalogue_is_the_sourced_directory_from_the_environment`, `test_backup_dry_run_prints_the_commands_and_touches_nothing`, `test_backup_dry_run_for_postgres_uses_pg_dump_and_hides_the_password`, `test_backup_once_copies_the_sqlite_database_and_the_raw_captures`, `test_backup_prunes_the_oldest_dumps_beyond_keep`, `test_backup_refuses_a_missing_sqlite_file_when_not_dry`, `test_listings_and_fx_exit_3_with_a_message_while_the_scrape_jobs_are_not_built`, `test_listings_and_fx_call_the_scrape_jobs_with_the_agreed_signatures`, `test_discover_and_specs_run_every_built_source_with_the_agreed_signatures`, `test_scrape_jobs_run_once_in_dry_run_when_built` (four jobs, sockets blocked), `test_systemd_units_exist_for_the_six_jobs_and_parse`, `test_systemd_units_verify`
- [x] DEP-007 Makefile: `install test demo api web ingest scrape db-upgrade db-current docker-build compose-up compose-down compose-logs jobs-*` + `sitl sitl-test sitl-unit`, `make help` — tests: `test_makefile.py::test_make_dry_run_prints_the_command`, `test_make_profile_variable_switches_the_compose_profile`, `test_make_help_lists_every_target`
- [x] DEP-008 Scrape host setup: `deploy/scrape-host/README.md` (Chrome, snap `CHROME_BINARY` and profile location, `UC_PROFILE_DIR` by the headed `cli browser` run, the 22–06 window, the four timers, rsync or `POST /api/ingest/candidates`) + idempotent `setup.sh` — tests: `test_scrape_host.py::test_setup_script_is_valid_bash_and_executable`, `test_setup_dry_run_prints_the_actions_and_the_status_command`, `test_setup_installs_the_timers_with_the_checkout_path_and_is_idempotent`, `test_setup_rejects_an_unknown_argument`, `test_scrape_cli_status_runs_on_this_checkout` (the SCR-034 smoke: `cli status` on a fresh checkout), `test_gated_status_runs_on_this_checkout`, `test_readme_covers_chrome_profile_window_timers_and_sync`
- [x] DEP-009 Discovery and spec-refresh jobs on the scrape host (`jobs.py discover | specs` over every built adapter with seeds, exit 1 on a block; `rotorforge-discover` and `rotorforge-specs` units; `setup.sh` installs four timers by default) and the one-time headed login command `python -m rotorforge_scrape.cli browser` — tests: `test_jobs.py::test_discover_and_specs_run_every_built_source_with_the_agreed_signatures`, `test_scrape_host.py::test_setup_dry_run_prints_the_actions_and_the_status_command`, `test_setup_installs_the_timers_with_the_checkout_path_and_is_idempotent`
