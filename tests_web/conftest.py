"""tests_web fixtures (docs/SERVICE.md "Tests", TST-011).

- builds the front-end assets with `npm run build` when the Vite manifest is missing or older than any source
  or template (node from /home/hamy/.local/bin or PATH; the whole suite is skipped with a reason when node is
  missing);
- starts the API in a subprocess on a free port, on the synthetic fixture catalogue with a temporary SQLite
  database, waits for /health, exposes it as `base_url` (pytest-playwright reads that fixture for page.goto)
  and stops it afterwards;
- runs headless Chromium through pytest-playwright's `page` fixture and saves a screenshot plus the browser
  console log under tests_web/artifacts/ when a test fails.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "rotorforge_web"
MANIFEST = WEB / "static" / "dist" / ".vite" / "manifest.json"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
NODE_BIN = Path("/home/hamy/.local/bin")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "web: Playwright tests of the Rotorforge pages (headless Chromium, live API on the fixture)")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Run the Playwright tests after every other test of the session. Once a browser starts, Playwright's sync API keeps an
    event loop running in the main thread for the rest of the session, and pytest groups tests by their parametrized fixtures,
    which put this suite between tests_db's SQLite legs: every pytest-asyncio test after it then fails with 'Runner.run() cannot
    be called from a running event loop'."""
    here = Path(__file__).resolve().parent
    web = [item for item in items if Path(str(item.path)).resolve().is_relative_to(here)]
    if web:
        chosen = {id(item) for item in web}
        items[:] = [item for item in items if id(item) not in chosen] + web


# ----------------------------------------------------------------------------- assets
def _node_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PATH"] = f"{NODE_BIN}{os.pathsep}{env.get('PATH', '')}"
    return env


def _find_node() -> str | None:
    return shutil.which("node", path=_node_env()["PATH"])


def _newest_source_mtime() -> float:
    newest = 0.0
    for d in (WEB / "src", WEB / "templates"):
        for p in d.rglob("*"):
            if p.is_file():
                newest = max(newest, p.stat().st_mtime)
    for f in ("package.json", "package-lock.json", "vite.config.ts", "tsconfig.json"):
        p = WEB / f
        if p.exists():
            newest = max(newest, p.stat().st_mtime)
    return newest


def assets_stale() -> bool:
    return not MANIFEST.exists() or _newest_source_mtime() > MANIFEST.stat().st_mtime


def _run_npm(*args: str) -> None:
    npm = shutil.which("npm", path=_node_env()["PATH"]) or "npm"
    proc = subprocess.run([npm, *args], cwd=WEB, env=_node_env(), capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        tail = "\n".join((proc.stdout + "\n" + proc.stderr).strip().splitlines()[-40:])
        pytest.fail(f"`npm {' '.join(args)}` failed in {WEB}:\n{tail}", pytrace=False)


@pytest.fixture(scope="session")
def web_assets() -> Path:
    """The built Vite manifest; builds the assets first when they are missing or stale."""
    if _find_node() is None:
        pytest.skip("node is not installed (looked in /home/hamy/.local/bin and PATH); the web suite needs it to build rotorforge_web")
    if assets_stale():
        if not (WEB / "node_modules").exists():
            _run_npm("install", "--no-audit", "--no-fund", "--loglevel=error")
        _run_npm("run", "build")
    assert MANIFEST.exists(), "npm run build produced no manifest"
    return MANIFEST


def vite_tags(manifest_path: Path, entry: str) -> str:
    """The tags the API's `vite()` helper emits for an entry, for pages a test fabricates (same-origin, same assets)."""
    m = json.loads(manifest_path.read_text())[entry]
    css = "".join(f'<link rel="stylesheet" href="/static/{c}">' for c in m.get("css", []))
    return css + f'<script type="module" src="/static/{m["file"]}"></script>'


# ----------------------------------------------------------------------------- API server
def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_health(url: str, proc: subprocess.Popen, timeout: float = 90.0) -> None:
    deadline = time.monotonic() + timeout
    last: str = ""
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the API process exited early with code {proc.returncode}")
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=2) as r:
                if r.status == 200:
                    return
                last = f"status {r.status}"
        except (urllib.error.URLError, ConnectionError, OSError) as e:  # not up yet
            last = str(e)
        time.sleep(0.25)
    raise RuntimeError(f"the API did not answer /health within {timeout:.0f} s ({last})")


@pytest.fixture(scope="session")
def models_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The 3D model asset store the test server reads (OUT-016): a temporary directory, so no test file ever lands in catalog_data/."""
    d = tmp_path_factory.mktemp("models")
    return d


FIXTURE_PROFILES = ROOT / "tests" / "fixtures" / "profiles"


@pytest.fixture(scope="session")
def designs_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The design library the test server reads: the fixture profiles that ask a confidence, built on the fixture catalogue into a
    temporary directory (tests/fixtures/design_library.py), so no test file ever lands in catalog_data/."""
    sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
    from design_library import write_library
    from synthetic_catalogue import synthetic_catalogue

    from rotorforge_engine import Policy

    d = tmp_path_factory.mktemp("designs")
    write_library(d, synthetic_catalogue(), Policy(), FIXTURE_PROFILES)
    return d


@pytest.fixture(scope="session")
def api_server(web_assets: Path, tmp_path_factory: pytest.TempPathFactory, models_dir: Path, designs_dir: Path):
    """uvicorn on a free port serving tests_web/fixture_app.py (create_app() with the synthetic fixture injected; the service itself
    never loads the fixture), a temporary SQLite database, the rule-based Mode 3 stand-in, the fixture's own profiles (the six
    reference requests as plain missions and two that ask a confidence, tests/fixtures/profiles/README.md) and its own design library."""
    tmp = tmp_path_factory.mktemp("web")
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env.update({
        "DATABASE_URL": f"sqlite+aiosqlite:///{tmp / 'web.db'}",
        "MODELS_DIR": str(models_dir),
        "PROFILES_DIR": str(FIXTURE_PROFILES),
        "DESIGNS_DIR": str(designs_dir),
        "LLM_PROVIDER": "fake",
        "PYTHONUNBUFFERED": "1",
    })
    env.pop("API_KEY", None)
    env.pop("VITE_DEV_URL", None)
    log_path = tmp / "uvicorn.log"
    log = open(log_path, "w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "tests_web.fixture_app:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        _wait_health(url, proc)
    except RuntimeError as e:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        pytest.fail(f"{e}\n--- uvicorn log ---\n{log_path.read_text()[-4000:]}", pytrace=False)
    yield url
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


@pytest.fixture(scope="session")
def base_url(api_server: str) -> str:
    """Overrides pytest-playwright's base_url so page.goto("/build") hits the live server."""
    return api_server


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict, base_url: str) -> dict:
    return {**browser_context_args, "base_url": base_url, "viewport": {"width": 1280, "height": 900}}


# ----------------------------------------------------------------------------- failure artifacts
@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    rep = outcome.get_result()
    setattr(item, f"rep_{rep.when}", rep)


@pytest.fixture(autouse=True)
def failure_artifacts(request: pytest.FixtureRequest, page):
    """Screenshot and browser console log under tests_web/artifacts/ when the test fails (TST-011)."""
    logs: list[str] = []
    page.on("console", lambda m: logs.append(f"[{m.type}] {m.text}"))
    page.on("pageerror", lambda e: logs.append(f"[pageerror] {e}"))
    page.on("requestfailed", lambda r: logs.append(f"[requestfailed] {r.method} {r.url} {r.failure}"))
    yield
    rep = getattr(request.node, "rep_call", None)
    if rep is None or not rep.failed:
        return
    ARTIFACTS.mkdir(exist_ok=True)
    name = re.sub(r"[^\w.-]+", "_", request.node.name)[:120]
    try:
        page.screenshot(path=str(ARTIFACTS / f"{name}.png"), full_page=True)
    except Exception as e:  # the page may already be gone
        logs.append(f"[screenshot failed] {e}")
    (ARTIFACTS / f"{name}.console.log").write_text("\n".join(logs) + "\n")
