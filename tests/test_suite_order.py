"""The Playwright suite runs after every other test of a session.

Assumes `pytest` from the repository root collects every suite in `testpaths`. Once a browser starts, Playwright's sync API keeps
an event loop running in the main thread for the rest of the session, so a pytest-asyncio test collected after it (tests_db's
SQLite legs) fails with 'Runner.run() cannot be called from a running event loop'; tests_web/conftest.py moves its tests last.
"""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_the_web_suite_is_collected_after_every_other_test() -> None:
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-o", "addopts="],
                         cwd=ROOT, capture_output=True, text=True, timeout=600).stdout
    ids = [line for line in out.splitlines() if "::" in line]
    web = [i for i, line in enumerate(ids) if line.startswith("tests_web/")]
    if not web:
        pytest.skip("no Playwright test collected here")
    assert web == list(range(len(ids) - len(web), len(ids))), "a test of another suite is collected after a Playwright test"
    assert any(line.startswith("tests_db/") for line in ids)
