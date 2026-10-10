"""DEP-008: the scrape-host setup (deploy/scrape-host). setup.sh is checked with `bash -n`, a dry run and a real install into a temporary XDG_CONFIG_HOME; the status smoke test skips until rotorforge_scrape.cli exists (SCR-031)."""
from __future__ import annotations

import importlib.util
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

from .conftest import ROOT, run

SETUP = ROOT / "deploy" / "scrape-host" / "setup.sh"
README = ROOT / "deploy" / "scrape-host" / "README.md"


def _bash() -> str:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not installed")
    return bash


def test_setup_script_is_valid_bash_and_executable() -> None:
    cp = run([_bash(), "-n", str(SETUP)], check=True)
    assert cp.returncode == 0
    assert SETUP.stat().st_mode & stat.S_IXUSR, "setup.sh must be executable"
    assert SETUP.read_text().startswith("#!/usr/bin/env bash")


def test_setup_dry_run_prints_the_actions_and_the_status_command(tmp_path: Path) -> None:
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path / "cfg"), "CHROME_BINARY": ""}
    cp = run([_bash(), str(SETUP), "--dry-run", "--profile-dir", str(tmp_path / "profile")], env=env, check=True)
    out = cp.stdout
    assert "would: mkdir -p" in out and str(tmp_path / "profile") in out
    for job in ("discover", "specs", "listings", "fx"):
        assert f"rotorforge-{job}.service" in out and f"rotorforge-{job}.timer" in out, f"{job} timer not planned"
    assert "rotorforge_scrape.cli browser" in out, "the one-time headed login command"
    assert "would: systemctl --user enable --now rotorforge-listings.timer" in out
    assert "python -m rotorforge_scrape.cli status" in out, "the status command to run before and after each night"
    assert "chrome:" in out
    assert not (tmp_path / "profile").exists() and not (tmp_path / "cfg").exists(), "a dry run writes nothing"


def test_setup_installs_the_timers_with_the_checkout_path_and_is_idempotent(tmp_path: Path) -> None:
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path / "cfg")}
    args = [_bash(), str(SETUP), "--no-enable", "--jobs", "all", "--profile-dir", str(tmp_path / "profile")]
    first = run(args, env=env, check=True)
    unit_dir = tmp_path / "cfg" / "systemd" / "user"
    for job in ("validation", "discover", "specs", "listings", "fx", "backup"):
        service = (unit_dir / f"rotorforge-{job}.service").read_text()
        assert f"WorkingDirectory={ROOT}" in service and "%h/rotorforge" not in service, service
        assert f"scripts/jobs.py {job} --once" in service
        assert (unit_dir / f"rotorforge-{job}.timer").exists()
    profile = tmp_path / "profile"
    assert profile.is_dir() and stat.S_IMODE(profile.stat().st_mode) == 0o700
    assert "not enabled" in first.stdout and "rotorforge_scrape.cli status" in first.stdout
    second = run(args, env=env, check=True)
    assert "profile dir exists" in second.stdout, "running it again must not recreate the profile"
    assert sorted(p.name for p in unit_dir.iterdir()) == sorted(f"rotorforge-{j}.{e}" for j in ("validation", "discover", "specs", "listings", "fx", "backup") for e in ("service", "timer"))


def test_setup_rejects_an_unknown_argument() -> None:
    cp = run([_bash(), str(SETUP), "--bogus"])
    assert cp.returncode == 2 and "unknown argument" in cp.stderr


def test_scrape_cli_status_runs_on_this_checkout() -> None:
    if importlib.util.find_spec("rotorforge_scrape.cli") is None:
        pytest.skip("rotorforge_scrape.cli not built yet")
    cp = run([sys.executable, "-m", "rotorforge_scrape.cli", "status"], check=True)
    assert cp.stdout.strip()


def test_gated_status_runs_on_this_checkout() -> None:
    """The gates command the README names (`python -m rotorforge_scrape.gated status`) exists today and runs without any secret."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ECALC_", "KEEPA_", "AMAZON_", "ALIEXPRESS_", "TYTO_", "ANTHROPIC_"))}
    cp = run([sys.executable, "-m", "rotorforge_scrape.gated", "status"], env=env, check=True)
    assert "gates open" in cp.stdout


def test_readme_covers_chrome_profile_window_timers_and_sync() -> None:
    text = README.read_text()
    for needed in ("CHROME_BINARY", "snap", "UC_PROFILE_DIR", "headed", "SCRAPE_WINDOW", "22-06", "rotorforge-discover.timer", "rotorforge-specs.timer",
                   "rotorforge-listings.timer", "rotorforge-fx.timer", "rotorforge-validation.timer", "rotorforge-backup.timer", "catalog_data/raw",
                   "catalog_data/frontier", "rsync", "/api/ingest/candidates", "loginctl enable-linger", "rotorforge_scrape.cli browser", "snap/chromium/common"):
        assert needed in text, f"README lacks {needed}"
