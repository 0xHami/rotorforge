"""DEP-001: the api image. The docker-marked test builds it and runs a container; the other checks read the files."""
from __future__ import annotations

import json
import re

import pytest

from .conftest import ROOT, free_port, has_sourced_parts, run, wait_http

DOCKERFILE = (ROOT / "Dockerfile").read_text()
DOCKERIGNORE = (ROOT / ".dockerignore").read_text().splitlines()


def test_dockerfile_declares_the_base_images_user_healthcheck_and_command() -> None:
    """python:3.12-slim with the api/ingest/llm extras, a node stage that builds the assets, a non-root user, HEALTHCHECK on /health, uvicorn on 0.0.0.0:8000."""
    assert "FROM node:22-slim AS web" in DOCKERFILE and "npm ci" in DOCKERFILE and "npm run build" in DOCKERFILE
    assert "FROM python:3.12-slim AS api" in DOCKERFILE
    assert re.search(r"\('api', 'ingest', 'llm'\)", DOCKERFILE), "the three extras the image installs"
    assert "COPY --from=web /web/static/dist ./rotorforge_web/static/dist" in DOCKERFILE
    assert "USER app" in DOCKERFILE
    assert "HEALTHCHECK" in DOCKERFILE and "/health" in DOCKERFILE
    assert 'CMD ["uvicorn", "rotorforge_api.main:app", "--host", "0.0.0.0", "--port", "8000"]' in DOCKERFILE
    instructions = "\n".join(l for l in DOCKERFILE.splitlines() if l.strip() and not l.lstrip().startswith("#"))
    assert "rotorforge_sitl" not in instructions and "cadquery" not in instructions.lower(), "CadQuery and the SITL are not in the image"
    assert "playwright install" not in instructions, "Playwright's browsers stay out"


def test_dockerignore_keeps_the_venv_git_node_modules_captures_and_secrets_out() -> None:
    patterns = {line.strip() for line in DOCKERIGNORE if line.strip() and not line.startswith("#")}
    for needed in (".git", ".venv", "**/node_modules", "catalog_data/raw", ".env", "*.db", ".mypy_cache", "rotorforge_web/static"):
        assert needed in patterns, f"{needed} missing from .dockerignore"
    assert "!.env.example" in patterns


@pytest.mark.docker
def test_image_builds_and_a_container_answers_health_with_the_catalogue_kind(api_image: str) -> None:
    """`docker build` succeeded (fixture); a container answers /health 200 with `catalogue_kind` matching what the build context held, serves the home page with the built assets, runs as non-root and carries the HEALTHCHECK."""
    port = free_port()
    name = f"rotorforge-deploytest-{port}"
    run(["docker", "rm", "-f", name])
    run(["docker", "run", "-d", "--name", name, "-p", f"127.0.0.1:{port}:8000", api_image], check=True)
    try:
        status, body = wait_http(f"http://127.0.0.1:{port}/health", timeout=120)
        assert status == 200, body
        health = json.loads(body)
        expected_kind = "sourced" if has_sourced_parts() else "synthetic_fixture"
        assert health["catalogue_kind"] == expected_kind, health
        assert health["components"] >= 1 and health["status"] == "ok"
        assert "policy_version" in health and "catalogue_hash" in health
        print(f"\n[tests_deploy] /health: {json.dumps(health)}")

        status, html = wait_http(f"http://127.0.0.1:{port}/", timeout=30)
        assert status == 200 and "Rotorforge" in html
        asset = re.search(r'/static/assets/[\w.-]+\.js', html)
        assert asset, "the home page references no built asset: the node stage did not produce the manifest"
        status, _ = wait_http(f"http://127.0.0.1:{port}{asset.group(0)}", timeout=30)
        assert status == 200, "a built asset is not served at /static"

        uid = run(["docker", "exec", name, "id", "-u"], check=True).stdout.strip()
        assert uid.isdigit() and uid != "0", f"the container runs as uid {uid}; it must be non-root"
        inspect = json.loads(run(["docker", "inspect", name], check=True).stdout)[0]
        assert "/health" in " ".join(inspect["Config"]["Healthcheck"]["Test"])
        assert inspect["Config"]["User"] == "app"
    finally:
        logs = run(["docker", "logs", "--tail", "15", name])
        print("\n[tests_deploy] container log tail:\n" + (logs.stdout + logs.stderr)[-2000:])
        run(["docker", "rm", "-f", name])
