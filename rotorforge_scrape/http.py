"""Plain HTTP fetching (SCR-006): a `requests` session with the descriptive user agent, conditional GET (ETag / If-Modified-Since),
the access register, robots and pacing in front of every request, and the capture store behind it. This is the network half
that used to sit in the engine's `catalog/ingest/fetch.py`; the engine keeps only the parsers (`ingest_capture`) and the
acquisition layer hands it captures. `fetch_and_ingest` is the one-URL path the ingest CLI used to offer."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from rotorforge_engine.catalog.ingest.base import CandidateRecord
from rotorforge_engine.catalog.ingest.fetch import ingest_capture
from rotorforge_engine.schema.provenance import Licence, PublisherClass

from .access import AccessDenied, AccessRule, Register
from .browser import EMPTY_SHELL, Blocked, EmptyShell, detect_block
from .capture import Capture, CaptureStore
from .pacing import Pacer
from .robots import RobotsCache, host_of
from .settings import ScrapeSettings


class RobotsDisallowed(RuntimeError):
    pass


@dataclass
class FetchResult:
    url: str
    status: int
    content: bytes
    content_type: str | None
    headers: dict[str, str] = field(default_factory=dict)
    capture: Capture | None = None
    unchanged: bool = False  # 304: the stored body is still current
    elapsed_s: float = 0.0
    rule: AccessRule | None = None

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", "replace")


class HttpFetcher:
    """`fetch(url)` goes through register → robots → pacing → GET → capture. `session` is any object with `get(url, headers=, timeout=)`
    returning `status_code`, `content`, `headers` (a `requests.Session` in production, a fake in tests)."""

    def __init__(self, settings: ScrapeSettings | None = None, store: CaptureStore | None = None, pacer: Pacer | None = None, robots: RobotsCache | None = None,
                 register: Register | None = None, session=None) -> None:
        self.settings = settings or ScrapeSettings.from_env()
        self.store = store or CaptureStore(self.settings.raw_dir)
        self.register = register
        self.robots = robots if robots is not None else RobotsCache(self.text_no_checks)
        self.pacer = pacer or Pacer(self.settings, self.robots)
        self._session = session
        self.log: list[dict] = []

    @property
    def session(self):
        if self._session is None:
            import requests

            s = requests.Session()
            s.headers["User-Agent"] = self.settings.user_agent
            self._session = s
        return self._session

    def text_no_checks(self, url: str) -> tuple[int, str]:
        """GET without register/robots/pacing (robots.txt itself, exchange-rate files): still our user agent, still logged."""
        r = self.session.get(url, headers={"User-Agent": self.settings.user_agent}, timeout=self.settings.timeout_s)
        self.log.append({"url": url, "status": r.status_code, "checks": False})
        return r.status_code, r.content.decode("utf-8", "replace")

    def fetch(self, url: str, *, etag: str | None = None, last_modified: str | None = None, check: bool = True, save: bool = True) -> FetchResult:
        host = host_of(url)
        rule = None
        if check:
            if self.register is not None:
                rule = self.register.check(url)  # AccessDenied propagates: the run stops with the row to add
            if self.robots is not None and not self.robots.allowed(url):
                override = self.register.robots_override(host) if self.register is not None else None
                if not override:
                    raise RobotsDisallowed(f"{url}: robots.txt disallows it for our user agent; the owner may record a robots_override in the register row")
            self.pacer.acquire(host)
        headers = {"User-Agent": self.settings.user_agent}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        t0 = time.monotonic()
        r = self.session.get(url, headers=headers, timeout=self.settings.timeout_s)
        elapsed = time.monotonic() - t0
        status = int(r.status_code)
        hdrs = {k: v for k, v in dict(r.headers).items()}
        ctype = hdrs.get("Content-Type") or hdrs.get("content-type")
        action = self.pacer.record(host, status) if check else "ok"
        self.log.append({"url": url, "status": status, "action": action, "elapsed_s": round(elapsed, 3)})
        if status == 304:
            return FetchResult(url, status, b"", ctype, hdrs, None, True, elapsed, rule)
        content = r.content
        # the whole body, never a prefix: a Shopify page opens with tens of kilobytes of inline script before its first visible word,
        # and a prefix made the empty-shell rule call a normal product page a block (KDE, 2026-11-07)
        reason = detect_block(status, None, content.decode("utf-8", "replace") if ctype and "html" in ctype else None)
        if reason:
            evidence = self.store.save(url, content, ctype, status, {**hdrs, "x-rotorforge-blocked": reason}) if save and content else None  # the page is kept: a human reads it
            where = f" (saved {evidence.path})" if evidence else ""
            if reason == EMPTY_SHELL:
                raise EmptyShell(f"{url}: {reason}{where}")  # one page that needs the browser; the host is not stopped
            self.pacer.block(host, reason)
            raise Blocked(f"{url}: {reason}{where}")
        if status >= 400:
            return FetchResult(url, status, content, ctype, hdrs, None, False, elapsed, rule)
        cap = self.store.save(url, content, ctype, status, hdrs) if save else None
        return FetchResult(url, status, content, ctype, hdrs, cap, False, elapsed, rule)


def apply_rule(rec: CandidateRecord, rule: AccessRule | None) -> None:
    """Copy the register row's terms, cost, robots and route onto the candidate's source (the engine's `_apply_rule`)."""
    if rec.source is None or rule is None:
        return
    src = rec.source
    src.terms, src.cost, src.cost_note, src.robots, src.access = rule.terms, rule.cost, rule.cost_note, rule.robots, rule.access
    if src.licence.value == "unknown":
        src.licence = rule.licence


def fetch_and_ingest(fetcher: HttpFetcher, url: str, category: str, brand: str, mpn: str, publisher: str, publisher_class: PublisherClass = PublisherClass.MANUFACTURER,
                     licence: Licence = Licence.UNKNOWN, name: str | None = None) -> CandidateRecord:
    """One URL → one candidate: the register and robots are consulted, the body saved, the engine's parsers run on the capture."""
    res = fetcher.fetch(url)
    if res.capture is None:
        raise AccessDenied(f"{url}: HTTP {res.status}, nothing to parse") if res.status >= 400 else RuntimeError(f"{url}: no capture (304 without a stored body?)")
    rec = ingest_capture(CaptureStore.as_raw_capture(res.capture), res.content, category, brand, mpn, publisher, publisher_class, licence, name)
    apply_rule(rec, res.rule)
    return rec
