# Rotorforge API image (docs/14_DEPLOYMENT.md, DEP-001).
#
# Stage `web`  node:22-slim builds the Vite assets (rotorforge_web/static/dist) so the image serves the pages itself.
# Stage `api`  python:3.12-slim with the engine, database, API, LLM and scrape packages installed editable at /app, so
#              the settings' relative paths (catalog_data/..., rotorforge_web, tests/fixtures for the synthetic
#              fallback catalogue) resolve exactly as in a checkout (REPO_ROOT = /app). The `api`, `ingest` and `llm`
#              extras are installed; Playwright's browsers, CadQuery and the SITL are not in the image.
#
# Runs as the non-root user `app` (UID/GID from APP_UID/APP_GID, default 1000, so a bind-mounted ./catalog_data owned
# by the host user stays writable for promote and the nightly report). The SQLite database lives on /data (a volume);
# DATABASE_URL overrides it (Postgres in the compose `postgres` profile).
#
#   docker build -t rotorforge-api:latest .
#   docker run --rm -p 8000:8000 -v "$PWD/catalog_data:/app/catalog_data" -v rotorforge-sqlite:/data rotorforge-api:latest
#   curl -s localhost:8000/health
# docker-compose.yml wires this image into the sqlite / postgres / web profiles.

FROM node:22-slim AS web
WORKDIR /web
COPY rotorforge_web/package.json rotorforge_web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY rotorforge_web/ ./
RUN npm run build

FROM python:3.12-slim AS api
ARG APP_UID=1000
ARG APP_GID=1000
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATABASE_URL=sqlite+aiosqlite:////data/rotorforge.db
WORKDIR /app

# Dependencies first, read from pyproject.toml (the authority), so this layer is reused until a dependency group changes.
COPY pyproject.toml README.md ./
RUN python -c "import pathlib, tomllib; p = tomllib.loads(pathlib.Path('pyproject.toml').read_text())['project']; reqs = list(p['dependencies']) + [r for e in ('api', 'ingest', 'llm') for r in p['optional-dependencies'][e]]; pathlib.Path('/tmp/requirements.txt').write_text('\n'.join(dict.fromkeys(reqs)) + '\n')" \
 && pip install -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt

# The packages, installed editable without re-resolving dependencies (REPO_ROOT = /app).
COPY rotorforge_engine ./rotorforge_engine
COPY rotorforge_db ./rotorforge_db
COPY rotorforge_api ./rotorforge_api
COPY rotorforge_llm ./rotorforge_llm
COPY rotorforge_scrape ./rotorforge_scrape
RUN pip install --no-deps -e . \
 && groupadd --gid "${APP_GID}" app \
 && useradd --uid "${APP_UID}" --gid app --create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data \
 && chown app:app /data

# Pages: the Jinja2 templates and the assets built in the node stage (served at /static by the api).
COPY rotorforge_web/templates ./rotorforge_web/templates
COPY --from=web /web/static/dist ./rotorforge_web/static/dist

# Data and tools: the policy, profiles and sourced catalogue (bind-mounted over by compose), the synthetic fallback
# catalogue the api uses while the sourced directory is empty, the scripts (jobs, checklist) and the demo.
COPY --chown=app:app catalog_data ./catalog_data
COPY tests/fixtures ./tests/fixtures
COPY scripts ./scripts
COPY demo.py ./

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
CMD ["uvicorn", "rotorforge_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
