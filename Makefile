# Rotorforge make targets (docs/SERVICE.md, DEP-007). `make help` lists them; `make -n <target>` shows a command
# without running it. The SITL targets at the bottom belong to docs/SERVICE.md (rotorforge_sitl/).
#
#   make install          create .venv and install everything in requirements.txt (CadQuery included: a large download)
#   make test             the whole pytest suite (pyproject testpaths) plus tests_deploy
#   make api              uvicorn with reload on 127.0.0.1:8000          make web    Vite dev server for the pages (port 5173)
#   make docker-build     the api image                                  make compose-up PROFILE=sqlite|postgres  (compose-down to stop)
#   make jobs-validation  the nightly catalogue validation, once         make scrape the acquisition status report
#   make jobs-discover    source discovery, once (scrape host)           make jobs-specs  the spec refresh, once (scrape host)
#
# Override the interpreter or the compose profile:  make test PYTHON=python3   make compose-up PROFILE=postgres

PYTHON ?= .venv/bin/python
VENV_PYTHON ?= python3
NPM ?= npm
COMPOSE ?= docker compose
PROFILE ?= sqlite
API_HOST ?= 127.0.0.1
API_PORT ?= 8000
API_IMAGE ?= rotorforge-api:latest
SITL_IMAGE ?= rotorforge-sitl:latest
SITL_URL ?= https://firmware.ardupilot.org/Copter/stable/SITL_x86_64_linux_gnu

.PHONY: help install test demo api web ingest scrape db-upgrade db-current docker-build compose-up compose-down compose-logs \
        jobs-validation jobs-backup jobs-discover jobs-specs jobs-listings jobs-fx sitl sitl-test sitl-unit

help:  ## list the targets
	@grep -hE '^[a-z][a-z-]*:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{ printf "  %-16s %s\n", $$1, $$2 }'

# --- development ---------------------------------------------------------------------------------------------------
install:  ## create .venv and install requirements.txt (engine, api, db, llm, ingest, scrape, sitl, cad, dev tools)
	$(VENV_PYTHON) -m venv .venv
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -r requirements.txt

test:  ## pytest: every suite in pyproject's testpaths, then the deployment tests
	$(PYTHON) -m pytest -q
	$(PYTHON) -m pytest -q tests_deploy

demo:  ## the fourteen acceptance scenarios on the synthetic fixture
	$(PYTHON) demo.py

api:  ## the FastAPI service with reload (settings from .env / the environment)
	$(PYTHON) -m uvicorn rotorforge_api.main:app --reload --host $(API_HOST) --port $(API_PORT)

web:  ## the Vite dev server for the pages (set VITE_DEV_URL=http://localhost:5173/static on the api: it serves under the Vite base /static/)
	cd rotorforge_web && $(NPM) run dev

ingest:  ## the ingestion CLI's help (file | validate | promote | audit | nightly | listings | measured; fetching is the scrape CLI)
	$(PYTHON) -m rotorforge_engine.catalog.ingest.cli --help

scrape:  ## the acquisition status report (python -m rotorforge_scrape.cli status; `--help` lists discover | specs | fetch | listings | fx | match | robots | sources | browser)
	$(PYTHON) -m rotorforge_scrape.cli status

# --- database (rotorforge_db; URL from --url, else DATABASE_URL, else sqlite+aiosqlite:///./rotorforge.db) ---------
db-upgrade:  ## Alembic migrations to head
	$(PYTHON) -m rotorforge_db upgrade

db-current:  ## the database's current Alembic revision
	$(PYTHON) -m rotorforge_db current

# --- containers (Dockerfile, docker-compose.yml) -------------------------------------------------------------------
docker-build:  ## build the api image
	docker build -t $(API_IMAGE) .

compose-up:  ## build and start the stack for PROFILE (sqlite | postgres); add web with: make compose-up PROFILE="sqlite --profile web"
	$(COMPOSE) --profile $(PROFILE) up -d --build

compose-down:  ## stop the stack for PROFILE (volumes are kept; `docker compose --profile $(PROFILE) down -v` removes them)
	$(COMPOSE) --profile $(PROFILE) down

compose-logs:  ## follow the stack's logs
	$(COMPOSE) --profile $(PROFILE) logs -f

# --- scheduled jobs (scripts/jobs.py; the systemd timers in deploy/systemd run the same commands) ------------------
jobs-validation:  ## nightly catalogue validation, once (CAT-021)
	$(PYTHON) scripts/jobs.py validation --once

jobs-backup:  ## database dump + catalog_data/raw copy, once (BACKUP_DIR or backups/)
	$(PYTHON) scripts/jobs.py backup --once

jobs-discover:  ## source discovery for every built adapter with seeds, once (rotorforge_scrape.jobs.discover; scrape host)
	$(PYTHON) scripts/jobs.py discover --once

jobs-specs:  ## spec refresh: due pages, PDFs and .dat files → candidates, once (rotorforge_scrape.jobs.refresh_specs; scrape host)
	$(PYTHON) scripts/jobs.py specs --once

jobs-listings:  ## listing refresh, once (rotorforge_scrape.jobs.refresh_listings; stores whose terms prohibit crawling are skipped)
	$(PYTHON) scripts/jobs.py listings --once

jobs-fx:  ## exchange rates, once (rotorforge_scrape.jobs.refresh_fx: the ECB daily file)
	$(PYTHON) scripts/jobs.py fx --once

# --- SITL (docs/SERVICE.md, rotorforge_sitl/) -------------------------------------------------------------------------------
#   make sitl        build the ArduPilot SITL harness image (downloads the prebuilt Copter binary; the only network step)
#   make sitl-test   run the simulator-backed tests (tests_sitl -m sitl); they skip with a reason without Docker or the image
#   Override the image name or the firmware URL:  make sitl SITL_URL=https://firmware.ardupilot.org/Copter/stable-4.7.1/SITL_x86_64_linux_gnu
sitl:  ## build the ArduPilot SITL harness image
	docker build --build-arg ARDUPILOT_SITL_URL=$(SITL_URL) -t $(SITL_IMAGE) rotorforge_sitl/harness

sitl-test:  ## the simulator-backed tests (need Docker and the image)
	ROTORFORGE_SITL_IMAGE=$(SITL_IMAGE) $(PYTHON) -m pytest tests_sitl -m sitl -v -s

sitl-unit:  ## the drone-side software unit tests
	$(PYTHON) -m pytest tests_sitl -m "not sitl" -q
