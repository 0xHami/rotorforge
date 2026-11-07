"""Acquisition settings (SCR-001): where captures, frontier files, listings and rates live; the browser profile; pacing
defaults per host class (docs/ACQUISITION.md); how many network failures in a row take a host out of the run; the night
window on the KRC machine; the FX source. Read from the environment with the documented defaults; nothing here touches the
network."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, time
from pathlib import Path

from rotorforge_engine import __version__

REPO_ROOT = Path(__file__).resolve().parents[1]
HOST_CLASSES = ("manufacturer", "store", "database")
DEFAULT_CONTACT = "kohihamed3@gmail.com"


def _env(e: Mapping[str, str], name: str, default: str | None = None) -> str | None:
    v = e.get(name)
    return default if v is None or v == "" else v


@dataclass
class ScrapeSettings:
    raw_dir: Path = REPO_ROOT / "catalog_data" / "raw"
    frontier_dir: Path = REPO_ROOT / "catalog_data" / "frontier"
    listings_dir: Path = REPO_ROOT / "catalog_data" / "listings"
    fx_dir: Path = REPO_ROOT / "catalog_data" / "fx"
    candidates_dir: Path = REPO_ROOT / "catalog_data" / "candidates"
    register_path: Path = REPO_ROOT / "catalog_data" / "access_register.json"
    status_dir: Path = REPO_ROOT / "catalog_data" / "reports"
    catalogue_dir: Path = REPO_ROOT / "catalog_data" / "sourced"  # the parts listings are matched against
    database_url: str | None = None  # when set, saved builds define the hot parts (daily listings)
    uc_profile_dir: Path = Path.home() / ".rotorforge" / "chrome-profile"
    chrome_binary: str | None = None  # snap Chromium on the dev machine needs it set (docs/SERVICE.md)
    headless: bool = True
    contact: str = DEFAULT_CONTACT
    # politeness (docs/ACQUISITION.md): one request at a time per host; jittered delay by host class; a daily page budget per host
    delays_s: dict[str, tuple[float, float]] = field(default_factory=lambda: {"manufacturer": (3.0, 8.0), "store": (8.0, 20.0), "database": (5.0, 10.0)})
    daily_budget: dict[str, int] = field(default_factory=lambda: {"manufacturer": 500, "store": 300, "database": 200})
    backoff_s: tuple[float, ...] = (60.0, 240.0, 960.0)  # on 429 / 503, then a 24 h pause
    pause_s: float = 24 * 3600.0
    # requests in a row to one host that got no HTTP response (dropped, reset, timed out; each after its one retry) before the
    # host sits out the rest of the run (SCR-039)
    max_network_failures: int = 5
    window: str = "22-06"  # hours of the day acquisition may run on the KRC machine (local time)
    fx_source: str = "ecb"
    timeout_s: float = 60.0

    @property
    def user_agent(self) -> str:
        return f"Rotorforge/{__version__} (+{self.contact}; catalogue research)"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> ScrapeSettings:
        e = os.environ if env is None else env
        s = cls()
        for attr, name in (("raw_dir", "RAW_DIR"), ("frontier_dir", "FRONTIER_DIR"), ("listings_dir", "LISTINGS_DIR"), ("fx_dir", "FX_DIR"),
                           ("candidates_dir", "CANDIDATES_DIR"), ("register_path", "ACCESS_REGISTER"), ("uc_profile_dir", "UC_PROFILE_DIR"), ("status_dir", "STATUS_DIR"),
                           ("catalogue_dir", "CATALOG_DIR")):
            v = _env(e, name)
            if v:
                setattr(s, attr, Path(v).expanduser())
        s.database_url = _env(e, "DATABASE_URL")
        s.chrome_binary = _env(e, "CHROME_BINARY")
        s.headless = (_env(e, "UC_HEADLESS", "true") or "true").strip().lower() in ("1", "true", "yes", "on")
        s.contact = _env(e, "SCRAPE_CONTACT", s.contact) or s.contact
        s.window = _env(e, "SCRAPE_WINDOW", s.window) or s.window
        s.fx_source = _env(e, "FX_SOURCE", s.fx_source) or s.fx_source
        for cls_name in HOST_CLASSES:
            b = _env(e, f"SCRAPE_BUDGET_{cls_name.upper()}")
            if b:
                s.daily_budget[cls_name] = int(b)
        n = _env(e, "SCRAPE_MAX_NETWORK_FAILURES")
        if n:
            s.max_network_failures = int(n)
        return s

    def window_hours(self) -> tuple[int, int]:
        a, b = self.window.split("-")
        return int(a), int(b)

    def in_window(self, now: datetime | None = None) -> bool:
        """True when acquisition may run: inside the local window, which may span midnight (22-06)."""
        now = now or datetime.now()
        start, end = self.window_hours()
        t = now.time()
        if start == end:
            return True
        if start < end:
            return time(start) <= t < time(end)
        return t >= time(start) or t < time(end)

    def delay_range(self, host_class: str) -> tuple[float, float]:
        return self.delays_s.get(host_class, self.delays_s["manufacturer"])

    def budget(self, host_class: str) -> int:
        return self.daily_budget.get(host_class, self.daily_budget["manufacturer"])
