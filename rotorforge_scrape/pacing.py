"""Politeness by construction (SCR-004): one request at a time per host, a jittered delay (never shorter than the host's
Crawl-delay), exponential backoff on 429 / 503 then a 24 h pause, a daily page budget per host, and a block counter that
stops a host for the day on 403 or a challenge page. The clock, the sleep and the random source are injected so tests run
on a fake clock (docs/ACQUISITION.md)."""
from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from .robots import RobotsCache
from .settings import ScrapeSettings


class PacingError(RuntimeError):
    """The host must not be fetched now; the message says why and until when."""


class HostPaused(PacingError):
    pass


class BudgetExhausted(PacingError):
    pass


class HostBlocked(PacingError):
    pass


@dataclass
class HostState:
    host: str
    host_class: str
    last_request_at: float | None = None
    failures: int = 0  # consecutive 429/503
    paused_until: float | None = None
    budget_day: date | None = None
    budget_used: int = 0
    blocked: bool = False
    blocked_reason: str | None = None
    requests: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def as_dict(self) -> dict:
        return {"host": self.host, "host_class": self.host_class, "requests": self.requests, "failures": self.failures, "paused_until": self.paused_until,
                "budget_used_today": self.budget_used, "blocked": self.blocked, "blocked_reason": self.blocked_reason}


class Pacer:
    def __init__(self, settings: ScrapeSettings, robots: RobotsCache | None = None, host_class_of: Callable[[str], str] | None = None,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep, today: Callable[[], date] = date.today,
                 rng: random.Random | None = None) -> None:
        self.settings = settings
        self.robots = robots
        self.host_class_of = host_class_of or (lambda host: "manufacturer")
        self.clock, self.sleep, self.today = clock, sleep, today
        self.rng = rng or random.Random()
        self.hosts: dict[str, HostState] = {}

    def state(self, host: str) -> HostState:
        st = self.hosts.get(host)
        if st is None:
            st = HostState(host, self.host_class_of(host))
            self.hosts[host] = st
        return st

    def delay_for(self, st: HostState) -> float:
        lo, hi = self.settings.delay_range(st.host_class)
        d = self.rng.uniform(lo, hi)
        if self.robots is not None:
            cd = self.robots.crawl_delay(st.host)
            if cd is not None and cd > d:
                d = cd  # robots' Crawl-delay overrides when longer
        return d

    def acquire(self, host: str) -> float:
        """Wait for the host's turn; raises when it is blocked, paused or over budget. Returns the delay waited."""
        st = self.state(host)
        with st.lock:
            now = self.clock()
            if st.blocked:
                raise HostBlocked(f"{host} is blocked for the day: {st.blocked_reason}; a human decides (docs/ACQUISITION.md)")
            if st.paused_until is not None and now < st.paused_until:
                raise HostPaused(f"{host} is paused for {st.paused_until - now:.0f} s after repeated 429/503")
            today = self.today()
            if st.budget_day != today:
                st.budget_day, st.budget_used = today, 0
            budget = self.settings.budget(st.host_class)
            if st.budget_used >= budget:
                raise BudgetExhausted(f"{host}: daily page budget of {budget} reached; the rest waits for the next window")
            waited = 0.0
            if st.last_request_at is not None:
                d = self.delay_for(st)
                elapsed = now - st.last_request_at
                if elapsed < d:
                    waited = d - elapsed
                    self.sleep(waited)
            st.last_request_at = self.clock()
            st.budget_used += 1
            st.requests += 1
            return waited

    def record(self, host: str, status: int | None) -> str:
        """Account for a response: 'ok', 'backoff <s>', 'paused', or 'blocked'."""
        st = self.state(host)
        with st.lock:
            if status in (429, 503):
                st.failures += 1
                if st.failures > len(self.settings.backoff_s):
                    st.paused_until = self.clock() + self.settings.pause_s
                    return "paused"
                wait = self.settings.backoff_s[st.failures - 1]
                st.paused_until = self.clock() + wait
                return f"backoff {wait:.0f}"
            if status == 403:
                st.blocked, st.blocked_reason = True, "HTTP 403"
                return "blocked"
            st.failures = 0
            return "ok"

    def block(self, host: str, reason: str) -> None:
        st = self.state(host)
        with st.lock:
            st.blocked, st.blocked_reason = True, reason

    def report(self) -> list[dict]:
        return [st.as_dict() for st in self.hosts.values()]
