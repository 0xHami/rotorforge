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


def test_no_test_outside_the_web_suite_takes_an_argument_named_page() -> None:
    """pytest-playwright defines a `page` fixture for the session; a parametrized argument of that name in another suite shadows
    it and makes pytest regroup the session's tests around it, so the other suites name the argument otherwise."""
    import ast

    named = []
    for path in sorted(ROOT.glob("tests*/**/test_*.py")):
        if path.relative_to(ROOT).parts[0] == "tests_web":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            test = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test")
            if test and any(a.arg == "page" for a in node.args.args + node.args.kwonlyargs):
                named.append(f"{path.relative_to(ROOT)}::{node.name}")
    assert named == []
