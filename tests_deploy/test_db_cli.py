"""DEP-004: migrations from the command line (`python -m rotorforge_db upgrade|current`) and the make targets that wrap them."""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

import pytest

from .conftest import run


def _revision(stdout: str) -> str:
    """The revision `current` prints after the redacted URL."""
    return stdout.strip().rsplit(": ", 1)[-1]


def test_rotorforge_db_upgrade_then_current_on_a_temporary_sqlite_url(tmp_path: Path) -> None:
    url = f"sqlite+aiosqlite:///{tmp_path / 'deploy.db'}"
    before = run([sys.executable, "-m", "rotorforge_db", "current", "--url", url], check=True)
    assert _revision(before.stdout) == "not migrated"
    up = run([sys.executable, "-m", "rotorforge_db", "upgrade", "--url", url], check=True)
    assert "upgraded to head" in up.stdout
    after = run([sys.executable, "-m", "rotorforge_db", "current", "--url", url], check=True)
    rev = _revision(after.stdout)
    assert rev != "not migrated" and re.fullmatch(r"[0-9a-f]+", rev), after.stdout
    assert (tmp_path / "deploy.db").stat().st_size > 0


def test_rotorforge_db_reads_database_url_from_the_environment(tmp_path: Path) -> None:
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'env.db'}"}
    run([sys.executable, "-m", "rotorforge_db", "upgrade"], env=env, check=True)
    cur = run([sys.executable, "-m", "rotorforge_db", "current"], env=env, check=True)
    assert "env.db" in cur.stdout and _revision(cur.stdout) != "not migrated"


@pytest.mark.parametrize("target,snippet", [("db-upgrade", "rotorforge_db upgrade"), ("db-current", "rotorforge_db current")])
def test_make_db_targets_wrap_the_cli(target: str, snippet: str) -> None:
    make = shutil.which("make")
    if make is None:
        pytest.skip("make is not installed")
    cp = run([make, "-n", target], check=True)
    assert snippet in cp.stdout
