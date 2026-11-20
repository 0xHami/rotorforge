"""Test doubles for the acquisition layer: a canned HTTP session, a fake clock, and a runtime wired to temporary directories
with sleeping disabled. Nothing here opens a socket."""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from rotorforge_scrape.jobs import Runtime, runtime
from rotorforge_scrape.robots import RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

FIXTURES = Path(__file__).parent / "fixtures"
Route = tuple[int, bytes, dict[str, str]]


class FakeResponse:
    def __init__(self, status: int, content: bytes, headers: dict[str, str]) -> None:
        self.status_code, self.content, self.headers = status, content, headers


class FakeSession:
    """`routes` maps a URL (exact) or a prefix ending in '*' to (status, body, headers); a callable route receives the URL. A route
    answers what it is given: the fake never follows a redirect itself, whatever `allow_redirects` says."""

    def __init__(self, routes: dict[str, Route | Callable[[str], Route]] | None = None, default: Route = (404, b"not found", {"Content-Type": "text/plain"})) -> None:
        self.routes = dict(routes or {})
        self.default = default
        self.calls: list[tuple[str, dict]] = []

    def add(self, url: str, status: int, content: bytes | str, content_type: str = "text/html; charset=utf-8", **headers: str) -> None:
        body = content.encode() if isinstance(content, str) else content
        self.routes[url] = (status, body, {"Content-Type": content_type, **headers})

    def get(self, url: str, headers=None, timeout=None, allow_redirects=True) -> FakeResponse:
        self.calls.append((url, dict(headers or {})))
        route = self.routes.get(url)
        if route is None:
            for key, r in self.routes.items():
                if key.endswith("*") and url.startswith(key[:-1]):
                    route = r
                    break
        if route is None:
            route = self.default
        if callable(route):
            route = route(url)
        status, body, hdrs = route
        return FakeResponse(status, body, hdrs)

    def urls(self) -> list[str]:
        return [u for u, _ in self.calls]


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.t = start
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s

    def advance(self, s: float) -> None:
        self.t += s


def settings_for(tmp_path: Path, **over) -> ScrapeSettings:
    s = ScrapeSettings(raw_dir=tmp_path / "raw", frontier_dir=tmp_path / "frontier", listings_dir=tmp_path / "listings", fx_dir=tmp_path / "fx",
                       candidates_dir=tmp_path / "candidates", status_dir=tmp_path / "reports", catalogue_dir=REPO_ROOT / "catalog_data" / "sourced",
                       register_path=REPO_ROOT / "catalog_data" / "access_register.json", uc_profile_dir=tmp_path / "profile")
    for k, v in over.items():
        setattr(s, k, v)
    return s


def make_runtime(tmp_path: Path, session: FakeSession | None = None, now: datetime | None = None, robots_texts: dict[str, str] | None = None, **over) -> Runtime:
    """A runtime on temporary directories: the fake session, no sleeping, robots from the given texts (none = no robots.txt)."""
    s = settings_for(tmp_path, **over)
    rt = runtime(s, session=session or FakeSession(), now=now or datetime(2026, 10, 10, 23, 0, tzinfo=UTC))
    rc = RobotsCache(None)
    for host, text in (robots_texts or {}).items():
        rc.load_text(host, text)
    rt.fetcher.robots = rc
    rt.fetcher.pacer.robots = rc
    rt.fetcher.pacer.sleep = lambda _s: None
    return rt


def fixture_bytes(*parts: str) -> bytes:
    return FIXTURES.joinpath(*parts).read_bytes()


def fixture_text(*parts: str) -> str:
    return FIXTURES.joinpath(*parts).read_text()
