"""DEP-002: docker-compose.yml with the sqlite, postgres, web and sitl profiles.

The docker-marked tests validate the file with the real `docker compose config` and bring the sqlite profile up on a
free port under the project name rotorforge-deploytest-<pid> (then `down -v`). The structural test reads the YAML.
"""
from __future__ import annotations

import json
import os

import pytest

from .conftest import COMPOSE_PROJECT, ROOT, free_port, http_get, run

COMPOSE_FILE = ROOT / "docker-compose.yml"
ALL_PROFILES = ["--profile", "sqlite", "--profile", "postgres", "--profile", "web", "--profile", "sitl"]


def test_compose_file_declares_the_profiles_volumes_and_database_urls() -> None:
    """sqlite: api alone on a named volume; postgres: api + healthchecked db; web: node:22 on 5173; sitl: the harness build, no ports; ./catalog_data mounted read-write."""
    yaml = pytest.importorskip("yaml", reason="PyYAML is not installed; test_compose_config_is_valid_for_every_profile covers the file with docker compose")
    doc = yaml.safe_load(COMPOSE_FILE.read_text())
    services = doc["services"]
    assert services["api"]["profiles"] == ["sqlite"]
    assert services["api"]["environment"]["DATABASE_URL"] == "sqlite+aiosqlite:////data/rotorforge.db"
    assert "sqlite-data:/data" in services["api"]["volumes"] and "sqlite-data" in doc["volumes"]
    assert services["api-postgres"]["profiles"] == ["postgres"] and services["db"]["profiles"] == ["postgres"]
    assert services["api-postgres"]["environment"]["DATABASE_URL"].startswith("postgresql+asyncpg://rotorforge:") and "@db:5432/rotorforge" in services["api-postgres"]["environment"]["DATABASE_URL"]
    assert services["api-postgres"]["depends_on"]["db"]["condition"] == "service_healthy"
    assert services["api-postgres"]["networks"]["default"]["aliases"] == ["api"], "the Vite proxy and nginx reach the postgres-backed api as `api` too"
    assert services["db"]["image"] == "postgres:16" and "healthcheck" in services["db"]
    for name in ("api", "api-postgres"):
        assert "./catalog_data:/app/catalog_data" in services[name]["volumes"], f"{name}: promote and the nightly report write into the checkout"
        assert "healthcheck" in services[name]
    assert services["web"]["profiles"] == ["web"] and services["web"]["image"] == "node:22"
    assert any(p.endswith(":5173") for p in services["web"]["ports"])
    web_command = " ".join(services["web"]["command"])
    assert "npm ci" in web_command and "npm run dev" in web_command and "vite.compose.config.ts" in web_command
    assert (ROOT / "deploy" / "web" / "vite.compose.config.ts").exists()
    assert services["sitl"]["profiles"] == ["sitl"] and "ports" not in services["sitl"]
    assert services["sitl"]["build"]["context"] == "rotorforge_sitl/harness" and services["sitl"]["image"] == "rotorforge-sitl:latest"


@pytest.mark.docker
def test_compose_config_is_valid_for_every_profile() -> None:
    """`docker compose config` renders the file (anchors, merge keys, interpolation defaults) and lists the five services."""
    cp = run(["docker", "compose", *ALL_PROFILES, "config", "--quiet"], check=True)
    assert cp.returncode == 0
    names = set(run(["docker", "compose", *ALL_PROFILES, "config", "--services"], check=True).stdout.split())
    assert names == {"api", "api-postgres", "db", "web", "sitl"}


@pytest.mark.docker
def test_compose_sqlite_profile_serves_the_home_page_and_health() -> None:
    """`docker compose --profile sqlite up -d --build --wait`, GET / is 200 and contains "Rotorforge", GET /health is 200; then `down -v`."""
    port = free_port()
    env = {**os.environ, "API_PORT": str(port)}
    base = ["docker", "compose", "-p", COMPOSE_PROJECT, "--profile", "sqlite"]
    run(base + ["down", "-v", "--remove-orphans"], env=env)
    try:
        up = run(base + ["up", "-d", "--build", "--wait", "--wait-timeout", "300"], env=env, timeout=1800)
        assert up.returncode == 0, f"compose up failed\n{(up.stdout + up.stderr)[-4000:]}"
        status, html = http_get(f"http://127.0.0.1:{port}/")
        assert status == 200 and "Rotorforge" in html
        status, body = http_get(f"http://127.0.0.1:{port}/health")
        assert status == 200
        health = json.loads(body)
        assert health["catalogue_kind"] == "sourced" and health["status"] == "ok"  # the service serves the sourced directory and nothing else
        print(f"\n[tests_deploy] compose sqlite: / {len(html)} bytes, /health {json.dumps(health)}")
        ps = run(base + ["ps", "--format", "{{.Name}} {{.Status}}"], env=env)
        assert "healthy" in ps.stdout, ps.stdout
    finally:
        logs = run(base + ["logs", "--no-color", "--tail", "10"], env=env)
        print("\n[tests_deploy] compose log tail:\n" + (logs.stdout + logs.stderr)[-2000:])
        down = run(base + ["down", "-v", "--remove-orphans"], env=env)
    assert down.returncode == 0, down.stderr
    assert "Removed" in down.stderr + down.stdout or "Removing" in down.stderr + down.stdout
