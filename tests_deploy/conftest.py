"""tests_deploy fixtures (docs/SERVICE.md, DEP-001…DEP-008).

* `docker` marker: tests that need a working Docker daemon. They build the api image, start the compose stack and run
  `nginx -t` inside nginx:alpine, pulling the base images on first use. They are skipped with the reason when
  `docker info` fails (or ROTORFORGE_SKIP_DOCKER is set); every other test runs anywhere.
* Nothing here opens the network except Docker itself during `docker build` / `compose up` / image pulls, which is the
  deployment step under test.
* Compose runs use their own project name and free host ports, so a developer's own `docker compose up` on 8000 is
  left alone, and `down -v` removes everything the test created.
"""
from __future__ import annotations

import functools
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
COMPOSE_PROJECT = f"rotorforge-deploytest-{os.getpid()}"  # one project per test process: concurrent runs never share a network
TEST_IMAGE = "rotorforge-api:deploytest"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "docker: needs a working Docker daemon (builds the image, runs compose and nginx:alpine); skipped with the reason otherwise")


@functools.cache
def docker_status() -> tuple[bool, str]:
    """(available, reason): `docker info` must answer within 30 s; ROTORFORGE_SKIP_DOCKER skips on purpose."""
    if os.environ.get("ROTORFORGE_SKIP_DOCKER"):
        return False, "ROTORFORGE_SKIP_DOCKER is set"
    if shutil.which("docker") is None:
        return False, "docker is not installed"
    try:
        cp = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"docker info failed: {e}"
    if cp.returncode != 0:
        return False, f"docker daemon not reachable: {(cp.stderr or cp.stdout).strip().splitlines()[-1] if (cp.stderr or cp.stdout).strip() else 'no output'}"
    return True, f"docker {cp.stdout.strip()}"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    docker_items = [it for it in items if it.get_closest_marker("docker") is not None]
    if not docker_items:
        return
    ok, why = docker_status()
    if not ok:
        marker = pytest.mark.skip(reason=f"Docker unavailable: {why}")
        for it in docker_items:
            it.add_marker(marker)


def run(argv: Sequence[str], *, cwd: Path = ROOT, env: Mapping[str, str] | None = None, timeout: float = 600, check: bool = False) -> subprocess.CompletedProcess[str]:
    """Run a command from the checkout with captured text output; `check` fails the test with the output when it exits non-zero."""
    cp = subprocess.run(list(argv), cwd=cwd, env=dict(env) if env is not None else None, capture_output=True, text=True, timeout=timeout)
    if check and cp.returncode != 0:
        pytest.fail(f"`{' '.join(argv)}` exited {cp.returncode}\n--- stdout ---\n{cp.stdout[-4000:]}\n--- stderr ---\n{cp.stderr[-4000:]}", pytrace=False)
    return cp


def free_port() -> int:
    """A TCP port nothing listens on right now (the usual bind-to-zero trick)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_get(url: str, timeout: float = 10) -> tuple[int, str]:
    """(status, body) for a GET; HTTP errors come back as their status instead of raising."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # a local test server
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def wait_http(url: str, timeout: float = 120) -> tuple[int, str]:
    """Poll `url` until it answers (any status) or `timeout` seconds pass; returns the last (status, body)."""
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        try:
            return http_get(url, timeout=5)
        except (urllib.error.URLError, ConnectionError, OSError, TimeoutError) as e:
            last_error = str(e)
            time.sleep(0.5)
    raise AssertionError(f"{url} did not answer within {timeout:.0f} s ({last_error})")


def has_sourced_parts() -> bool:
    """What the api's `load_catalogue` checks: components in catalog_data/sourced (the image bakes that directory)."""
    d = ROOT / "catalog_data" / "sourced"
    return (d / "components.json").exists() or (d / "components").exists()


@pytest.fixture(scope="session")
def api_image() -> str:
    """The api image built from the checkout's Dockerfile (DEP-001), tagged for the tests; the tag is removed afterwards."""
    ok, why = docker_status()
    if not ok:
        pytest.skip(f"Docker unavailable: {why}")
    cp = run(["docker", "build", "-t", TEST_IMAGE, "."], timeout=1800)
    if cp.returncode != 0:
        pytest.fail(f"docker build failed\n{(cp.stdout + cp.stderr)[-6000:]}", pytrace=False)
    size = run(["docker", "image", "inspect", TEST_IMAGE, "--format", "{{.Size}}"]).stdout.strip()
    print(f"\n[tests_deploy] built {TEST_IMAGE}: {int(size) / 1e6:.0f} MB content size" if size.isdigit() else f"\n[tests_deploy] built {TEST_IMAGE}")
    yield TEST_IMAGE
    run(["docker", "image", "rm", "--no-prune", TEST_IMAGE])
