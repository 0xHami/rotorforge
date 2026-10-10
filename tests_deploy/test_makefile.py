"""DEP-007: the Makefile targets. `make -n` prints each target's command without running it."""
from __future__ import annotations

import shutil

import pytest

from .conftest import run

TARGETS = {
    "install": "requirements.txt",
    "test": "pytest",
    "demo": "demo.py",
    "api": "uvicorn rotorforge_api.main:app",
    "web": "npm run dev",
    "ingest": "rotorforge_engine.catalog.ingest.cli --help",
    "scrape": "rotorforge_scrape.cli status",
    "db-upgrade": "rotorforge_db upgrade",
    "db-current": "rotorforge_db current",
    "docker-build": "docker build",
    "compose-up": "docker compose --profile sqlite up -d --build",
    "compose-down": "docker compose --profile sqlite down",
    "jobs-validation": "scripts/jobs.py validation --once",
    "sitl": "docker build --build-arg ARDUPILOT_SITL_URL",
    "sitl-test": "pytest tests_sitl -m sitl",
    "sitl-unit": "pytest tests_sitl -m \"not sitl\"",
}


def _make() -> str:
    make = shutil.which("make")
    if make is None:
        pytest.skip("make is not installed")
    return make


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_make_dry_run_prints_the_command(target: str) -> None:
    cp = run([_make(), "-n", target], check=True)
    assert cp.stdout.strip(), f"make -n {target} printed nothing"
    assert TARGETS[target] in cp.stdout, f"make -n {target}:\n{cp.stdout}"


def test_make_profile_variable_switches_the_compose_profile() -> None:
    cp = run([_make(), "-n", "compose-up", "PROFILE=postgres"], check=True)
    assert "--profile postgres up -d --build" in cp.stdout


def test_make_help_lists_every_target() -> None:
    cp = run([_make(), "help"], check=True)
    for target in TARGETS:
        assert f"  {target} " in cp.stdout or f"  {target}\t" in cp.stdout or cp.stdout.count(target), f"{target} missing from make help"
