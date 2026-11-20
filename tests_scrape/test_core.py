"""The acquisition framework on saved pages and fakes (SCR-001..011): settings, the register as the fetch run sees it, robots,
pacing on a fake clock, the capture store, the HTTP fetcher, block detection, the frontier, discovery and platform parsing."""
from __future__ import annotations

import gzip
import json
import os
import re
import threading
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from rotorforge_engine.schema.provenance import CostClass, RobotsState
from rotorforge_scrape import browser, discovery, platforms
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.browser import Blocked, FakeBrowser, detect_block
from rotorforge_scrape.capture import CaptureStore, ext_for
from rotorforge_scrape.frontier import CADENCE_DAYS, Frontier, FrontierRecord
from rotorforge_scrape.http import HttpFetcher, RobotsDisallowed, fetch_and_ingest
from rotorforge_scrape.pacing import BudgetExhausted, HostBlocked, HostPaused, Pacer
from rotorforge_scrape.robots import NO_RESPONSE, STATUS_FILE, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeClock, FakeSession, fixture_bytes, fixture_text, settings_for

KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"
CHALLENGE = "<html><head><title>Just a moment...</title></head><body><div id='cf-wrapper'><script src='/cdn-cgi/challenge-platform/h/b/orchestrate/jsch/v1'></script></div></body></html>"
LEGIT_WITH_RECAPTCHA = "<html><head><title>KDE6213XF-108 | KDE Direct</title><script src='https://www.google.com/recaptcha/api.js'></script></head><body>" + " ".join(
    f"word{i}" for i in range(400)) + "<table><tr><td>Kv</td><td>108</td></tr></table></body></html>"


# ---------------------------------------------------------------- settings (SCR-001)
def test_settings_from_env_and_night_window():
    s = ScrapeSettings.from_env({"RAW_DIR": "/tmp/x/raw", "SCRAPE_WINDOW": "22-06", "CHROME_BINARY": "/snap/bin/chromium", "SCRAPE_BUDGET_STORE": "50", "UC_HEADLESS": "false"})
    assert str(s.raw_dir) == "/tmp/x/raw" and s.chrome_binary == "/snap/bin/chromium" and s.daily_budget["store"] == 50 and s.headless is False
    assert s.in_window(datetime(2026, 10, 10, 23, 30)) and s.in_window(datetime(2026, 10, 11, 5, 59)) and not s.in_window(datetime(2026, 10, 11, 12, 0))
    assert ScrapeSettings(window="08-17").in_window(datetime(2026, 10, 11, 12, 0))
    assert s.user_agent.startswith("Rotorforge/") and "kohihamed3@gmail.com" in s.user_agent
    assert s.delay_range("store") == (8.0, 20.0) and s.delay_range("manufacturer") == (3.0, 8.0) and s.delay_range("database") == (5.0, 10.0)
    assert s.budget("manufacturer") == 500 and s.budget("database") == 200 and s.backoff_s == (60.0, 240.0, 960.0) and s.pause_s == 86400.0


# ---------------------------------------------------------------- register (SCR-002, SCR-032)
def test_register_flags_cost_and_refuses_unread_or_prohibiting_stores():
    reg = Register()
    assert reg.check(KDE_PRODUCT).publisher == "KDE Direct" and reg.cost_flag(KDE_PRODUCT) is None
    assert reg.cost_flag("https://www.ecalc.ch/motorcalc.php").startswith("membership")
    with pytest.raises(AccessDenied, match="prohibit"):
        reg.check("https://www.racedayquads.com/products.json")
    with pytest.raises(AccessDenied, match="not read yet"):
        reg.check("https://www.getfpv.com/products/x")
    with pytest.raises(AccessDenied, match="no row"):
        reg.check("https://nowhere.example/x")
    assert {r.host for r in reg.paid_rows()} >= {"ecalc.ch", "amazon.com"}
    with pytest.raises(AccessDenied, match="register"):
        reg.require_row_for_paid(CostClass.PAID_API, "nowhere.example")
    reg.require_row_for_paid(CostClass.PAID_DATA, "amazon.com")  # has its row
    assert reg.rule_for_host("www.kdedirect.com").host == "kdedirect.com" and reg.robots_override("kdedirect.com") is None


# ---------------------------------------------------------------- robots (SCR-003)
def test_robots_verdicts_crawl_delay_sitemaps_and_ttl():
    rc = RobotsCache(None)
    rc.load_text("www.kdedirect.com", fixture_text("kdedirect.com", "robots.txt"))
    assert rc.allowed("https://www.kdedirect.com/products.json") and not rc.allowed("https://www.kdedirect.com/checkout") and not rc.allowed("https://www.kdedirect.com/cart/")
    assert rc.allowed("https://www.kdedirect.com/cart")  # the rule is '/cart/', so the bare path is allowed, as the standard says
    assert rc.verdict("https://www.kdedirect.com/checkout") == RobotsState.DISALLOWED and rc.verdict(KDE_PRODUCT) == RobotsState.ALLOWED
    assert rc.sitemaps("www.kdedirect.com") == ["https://www.kdedirect.com/sitemap.xml"] and rc.crawl_delay("www.kdedirect.com") is None
    rc.load_text("www.readymaderc.com", fixture_text("readymaderc.com", "robots.txt"))
    assert rc.crawl_delay("www.readymaderc.com") == 1.0 and rc.sitemaps("www.readymaderc.com")[0].endswith(".xml.gz")
    # no robots.txt → everything allowed, verdict none
    calls = []

    def fetch_text(url):
        calls.append(url)
        return 404, ""

    clock = FakeClock()
    rc2 = RobotsCache(fetch_text, ttl_s=100, clock=clock)
    assert rc2.allowed("https://silent.example/anything") and rc2.verdict("https://silent.example/x") == RobotsState.NONE
    rc2.allowed("https://silent.example/again")
    assert calls == ["https://silent.example/robots.txt"]  # cached
    clock.advance(101)
    rc2.allowed("https://silent.example/again")
    assert len(calls) == 2  # refetched after the TTL


def _refused(url):
    """A read that gets no response (synthetic): the server refuses the connection."""
    raise ConnectionRefusedError(111, "Connection refused")


REFUSED = "ConnectionRefusedError: [Errno 111] Connection refused"
RULES = "User-agent: *\nDisallow: /private/\nCrawl-delay: 4\nSitemap: https://x.example/sitemap.xml\n"  # synthetic


def test_a_robots_txt_that_cannot_be_read_disallows_every_path_until_it_is_read_again():
    """RFC 9309 section 2.3.1.4: a server error or no response leaves the file undefined, so every path of the host is disallowed,
    with no Crawl-delay or sitemap read from it, until the next read; a 4xx means there is no file and allows everything
    (section 2.3.1.3); a 2xx body is the file. The answers are synthetic."""
    def cache(answer) -> RobotsCache:
        return RobotsCache(answer if callable(answer) else lambda url: answer)

    for answer, status, error in (((503, "<html>Service Unavailable</html>"), 503, None), ((500, ""), 500, None), ((502, "Bad Gateway"), 502, None),
                                  (_refused, NO_RESPONSE, REFUSED)):
        rc = cache(answer)
        e = rc.entry("x.example")
        assert (e.status, e.error, e.unreachable, e.exists) == (status, error, True, False), status
        assert not rc.allowed("https://x.example/") and not rc.allowed("https://x.example/products/a") and rc.verdict("https://x.example/a") == RobotsState.DISALLOWED
        assert rc.crawl_delay("x.example") is None and rc.sitemaps("x.example") == []
        why = f"no response ({REFUSED})" if error else f"HTTP {status}"
        assert rc.refusal("https://x.example/a") == f"robots.txt of x.example could not be read: {why}; RFC 9309 reads that as a complete disallow until it is read again"
    for status in (404, 403, 410, 401):
        rc = cache((status, "<html>Not here</html>"))
        assert rc.allowed("https://x.example/private/a") and rc.verdict("https://x.example/a") == RobotsState.NONE and not rc.entry("x.example").unreachable, status
    for status in (200, 203):
        rc = cache((status, RULES))
        assert rc.allowed("https://x.example/a") and not rc.allowed("https://x.example/private/a") and rc.crawl_delay("x.example") == 4.0, status
    assert rc.refusal("https://x.example/private/a") == "robots.txt disallows it for our user agent"
    # the disallow holds until the next read, which the TTL brings; the unreachable host is not asked again before it
    answers = [(503, ""), (200, RULES)]
    calls: list[str] = []

    def fetch_text(url):
        calls.append(url)
        return answers.pop(0)

    clock = FakeClock()
    rc = RobotsCache(fetch_text, ttl_s=100, clock=clock)
    assert not rc.allowed("https://x.example/a") and not rc.allowed("https://x.example/b") and calls == ["https://x.example/robots.txt"]
    clock.advance(101)
    assert rc.allowed("https://x.example/a") and not rc.allowed("https://x.example/private/a") and len(calls) == 2


def test_the_robots_disk_cache_keeps_the_status_of_every_read(tmp_path):
    """Each read is kept with its status (`STATUS_FILE`), so another process inside the TTL reads back the same verdicts without a
    read of its own: a file's rules, no file (a 4xx allows everything) and an unreachable file (a 5xx or no response disallows
    everything). A body its status file does not vouch for (an older cache without one, another body's sha256, an unreadable
    status) or a read older than the TTL is read again. The answers are synthetic."""
    raw = tmp_path / "raw"
    answers = {"rules.example": (200, RULES), "none.example": (404, "<html>Not Found</html>"), "down.example": (503, "<html>busy</html>")}

    def fetch_text(url):
        host = url.split("/")[2]
        return _refused(url) if host == "refused.example" else answers[host]

    first = RobotsCache(fetch_text, cache_dir=raw)
    hosts = ("rules.example", "none.example", "down.example", "refused.example")

    def state(rc: RobotsCache, host: str) -> tuple:
        e = rc.entry(host)
        return (e.status, e.error, rc.allowed(f"https://{host}/open"), rc.allowed(f"https://{host}/private/a"), rc.verdict(f"https://{host}/private/a"),
                rc.crawl_delay(host), rc.sitemaps(host))

    expected = {"rules.example": (200, None, True, False, RobotsState.DISALLOWED, 4.0, ["https://x.example/sitemap.xml"]),
                "none.example": (404, None, True, True, RobotsState.NONE, None, []),
                "down.example": (503, None, False, False, RobotsState.DISALLOWED, None, []),
                "refused.example": (NO_RESPONSE, REFUSED, False, False, RobotsState.DISALLOWED, None, [])}
    assert {h: state(first, h) for h in hosts} == expected
    assert (raw / "rules.example" / "robots.txt").read_text() == RULES and all((raw / h / "robots.txt").read_text() == "" for h in hosts[1:])
    kept = json.loads((raw / "refused.example" / STATUS_FILE).read_text())
    assert (kept["status"], kept["error"]) == (NO_RESPONSE, REFUSED)
    assert {h: (s["fetches"], s["files"]) for h, s in CaptureStore(raw).stats().items()} == dict.fromkeys(hosts, (0, 0)), "the robots cache is no capture"
    reads: list[str] = []

    def no_read(url):
        reads.append(url)
        return 200, ""

    second = RobotsCache(no_read, cache_dir=raw)  # another process on the same day
    assert {h: state(second, h) for h in hosts} == expected and reads == []
    # what the status file does not vouch for is read again
    (raw / "old.example").mkdir()
    (raw / "old.example" / "robots.txt").write_text("")  # an older cache: an empty file and no status, which could have been any failed read
    (raw / "rules.example" / "robots.txt").write_text("User-agent: *\nDisallow: /\n")  # a body another read wrote, under this read's status
    (raw / "down.example" / STATUS_FILE).write_text("{not json")
    third = RobotsCache(lambda url: (reads.append(url), (503, ""))[1], cache_dir=raw)
    assert not third.allowed("https://old.example/a") and not third.allowed("https://rules.example/open") and not third.allowed("https://down.example/a")
    assert reads == ["https://old.example/robots.txt", "https://rules.example/robots.txt", "https://down.example/robots.txt"]
    # and a read older than the TTL
    old = time.time() - 2 * 24 * 3600
    os.utime(raw / "none.example" / STATUS_FILE, (old, old))
    assert not RobotsCache(lambda url: (reads.append(url), (503, ""))[1], cache_dir=raw).allowed("https://none.example/a") and reads[-1] == "https://none.example/robots.txt"


def test_a_robots_read_whose_status_was_not_written_is_never_read_back(tmp_path, monkeypatch):
    """A 404 read is on disk; another process changed the body inside the TTL, so its status no longer vouches for it; the next
    read answers 503 and its status cannot be written (constructed: the disk refuses the write). The old status was removed
    before the new body was written, so a later process does not read the 503's empty body back as the 404's: it reads again,
    and the host stays disallowed. The answers are synthetic."""
    raw = tmp_path / "raw"
    RobotsCache(lambda url: (404, ""), cache_dir=raw).entry("x.example")
    (raw / "x.example" / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    write_text = Path.write_text

    def disk_refuses_the_status(self, *args, **kwargs):
        if self.name == STATUS_FILE:
            raise OSError(28, "No space left on device")
        return write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", disk_refuses_the_status)
    assert not RobotsCache(lambda url: (503, ""), cache_dir=raw).allowed("https://x.example/a")
    monkeypatch.setattr(Path, "write_text", write_text)
    reads: list[str] = []
    later = RobotsCache(lambda url: (reads.append(url), (503, ""))[1], cache_dir=raw)
    assert not later.allowed("https://x.example/a") and reads == ["https://x.example/robots.txt"] and later.entry("x.example").status == 503


def _robots_read_by(tmp_path, session, register: Register | None = None) -> HttpFetcher:
    """A fetcher that reads robots.txt through its own session, as the runtime's does, on a fake clock."""
    s = settings_for(tmp_path)
    f = HttpFetcher(s, CaptureStore(s.raw_dir), None, None, register or Register(), session)
    clock = FakeClock()
    f.pacer = Pacer(s, f.robots, clock=clock, sleep=clock.sleep)
    return f


def test_the_fetcher_requests_nothing_from_a_host_whose_robots_txt_cannot_be_read(tmp_path):
    """KDE's robots.txt refuses the connection, or answers 503 (synthetic): the product page is refused before it is requested and
    takes no pacing turn, the refusal says why, and the read is in the fetcher's log. The owner's robots_override on the row still
    lets the page through."""
    robots_url, page = "https://www.kdedirect.com/robots.txt", "<html><body><main>KDE6213XF-108</main></body></html>"  # synthetic
    for route, why, logged in ((_refused, f"no response ({REFUSED})", {"error": REFUSED}),
                               ((503, b"Service Unavailable", {"Content-Type": "text/plain"}), "HTTP 503", {"action": "backoff 60"})):  # the pacer counts the answer
        sess = FakeSession({robots_url: route})
        sess.add(KDE_PRODUCT, 200, page)
        f = _robots_read_by(tmp_path, sess)
        with pytest.raises(RobotsDisallowed) as err:
            f.fetch(KDE_PRODUCT)
        assert str(err.value) == (f"{KDE_PRODUCT}: robots.txt of www.kdedirect.com could not be read: {why}; RFC 9309 reads that as a complete disallow until it is "
                                  "read again; the owner may record a robots_override in the register row")
        assert sess.urls() == [robots_url] and f.pacer.state("www.kdedirect.com").requests == 0, "the page was never asked for and took no turn"
        assert f.log == [{"url": robots_url, "status": None if "error" in logged else 503, "checks": False, **logged}]
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for row in data["hosts"]:
        if row["host"] == "kdedirect.com":
            row["robots_override"] = {"by": "test", "date": "2026-11-19", "reason": "synthetic: the owner's exception, for this test only"}
    (tmp_path / "access_register.json").write_text(json.dumps(data))
    sess = FakeSession({robots_url: _refused})
    sess.add(KDE_PRODUCT, 200, page)
    r = _robots_read_by(tmp_path, sess, Register(tmp_path / "access_register.json")).fetch(KDE_PRODUCT)
    assert r.status == 200 and sess.urls() == [robots_url, KDE_PRODUCT]


def test_a_robots_txt_read_that_answers_a_block_stops_its_host(tmp_path):
    """KDE's robots.txt answers 403, 401 or 429 (synthetic): the answer reaches the pacer as a page's would, so the host is
    stopped for the day with the evidence kept and the product page is never requested; another process that finds the same read
    in the disk cache stops the host too, with no request of its own. A 404 is no file (the page is read) and a 503, which leaves
    the file unreachable, backs the host off."""
    robots_url, page = "https://www.kdedirect.com/robots.txt", "<html><body><main>KDE6213XF-108</main></body></html>"  # synthetic

    def fetcher_on(raw: Path, session: FakeSession) -> HttpFetcher:
        s = settings_for(raw)
        f = HttpFetcher(s, CaptureStore(s.raw_dir), None, None, Register(), session)
        f.robots = RobotsCache(f.text_no_checks, cache_dir=s.raw_dir)
        clock = FakeClock()
        f.pacer = Pacer(s, f.robots, clock=clock, sleep=clock.sleep)
        return f

    for status in (403, 401, 429):
        sess = FakeSession()
        sess.add(robots_url, status, "<html><body>Forbidden</body></html>", **{"X-Final-URL": "https://www.dji.com/some/page", "X-Redirect-Chain": "[]",
                                                                                 "X-Rotorforge-Route": "browser", "X-Rotorforge-Blocked": "none"})  # synthetic forged names
        sess.add(KDE_PRODUCT, 200, page)
        f = fetcher_on(tmp_path / str(status), sess)
        why = f"robots.txt answered HTTP {status}"
        with pytest.raises(HostBlocked) as err:
            f.fetch(KDE_PRODUCT)
        assert str(err.value) == f"www.kdedirect.com is blocked for the day: {why}; a human decides (docs/ACQUISITION.md)", status
        st = f.pacer.state("www.kdedirect.com")
        assert sess.urls() == [robots_url] and (st.blocked, st.blocked_reason, st.requests) == (True, why, 0), status
        [evidence] = f.store.index("www.kdedirect.com")
        assert (evidence["url"], evidence["status"], evidence["headers"]["x-rotorforge-blocked"]) == (robots_url, status, why), "Rotorforge's reason, not the server's"
        assert not {"x-final-url", "x-redirect-chain", "x-rotorforge-route"} & set(evidence["headers"]), "no own-named header a server sent"
        assert f.log == [{"url": robots_url, "status": status, "checks": False, "action": "blocked"}]
        again = FakeSession()
        later = fetcher_on(tmp_path / str(status), again)  # another process on the same day, the same disk cache
        with pytest.raises(HostBlocked, match=re.escape(why)):
            later.fetch(KDE_PRODUCT)
        assert again.urls() == [] and later.pacer.state("www.kdedirect.com").blocked
    sess = FakeSession()
    sess.add(robots_url, 404, "<html><body>Not Found</body></html>")
    sess.add(KDE_PRODUCT, 200, page)
    f = fetcher_on(tmp_path / "404", sess)
    assert f.fetch(KDE_PRODUCT).status == 200 and sess.urls() == [robots_url, KDE_PRODUCT] and not f.pacer.state("www.kdedirect.com").blocked
    sess = FakeSession()
    sess.add(robots_url, 503, "<html><body>busy</body></html>")
    f = fetcher_on(tmp_path / "503", sess)
    with pytest.raises(RobotsDisallowed, match="could not be read: HTTP 503"):
        f.fetch(KDE_PRODUCT)
    assert f.pacer.state("www.kdedirect.com").paused_until is not None and not f.pacer.state("www.kdedirect.com").blocked


def test_a_robots_txt_read_made_for_a_turn_is_counted_without_waiting_on_the_hosts_own_lock(tmp_path):
    """A turn asks robots.txt for the host's Crawl-delay; with no read held yet it reads the file then, and the answer goes to
    the pacer, which takes the host's lock to count it (a 403 there blocks the host). The read is made before the turn takes
    that lock, so the turn ends: HostBlocked naming robots.txt's 403, after exactly one request. Run on a thread joined with a
    timeout, since a read made under the lock would wait on it for ever. The answer is synthetic."""
    robots_url = "https://www.kdedirect.com/robots.txt"
    sess = FakeSession()
    sess.add(robots_url, 403, "<html><body>Forbidden</body></html>")
    f = _robots_read_by(tmp_path, sess)
    outcome: list[BaseException] = []

    def turn() -> None:
        try:
            f.pacer.acquire("www.kdedirect.com")
        except BaseException as e:  # what the turn raised, for the test thread to read
            outcome.append(e)

    worker = threading.Thread(target=turn, daemon=True)
    worker.start()
    worker.join(10.0)
    assert not worker.is_alive(), "the turn waited on the host's own lock"
    [raised] = outcome
    assert isinstance(raised, HostBlocked) and str(raised) == ("www.kdedirect.com is blocked for the day: robots.txt answered HTTP 403; a human decides "
                                                               "(docs/ACQUISITION.md)")
    assert sess.urls() == [robots_url] and f.pacer.state("www.kdedirect.com").requests == 0


# ---------------------------------------------------------------- pacing (SCR-004)
def test_pacing_serialises_jitters_backs_off_blocks_and_budgets():
    s = ScrapeSettings()
    s.daily_budget["manufacturer"] = 3
    clock = FakeClock()
    rc = RobotsCache(None)
    rc.load_text("slow.example", "User-agent: *\nCrawl-delay: 10\n")
    import random

    p = Pacer(s, rc, clock=clock, sleep=clock.sleep, today=lambda: date(2026, 10, 10), rng=random.Random(1))
    assert p.acquire("a.example") == 0.0  # first request: no wait
    waited = p.acquire("a.example")
    assert 3.0 <= waited <= 8.0 and clock.slept[-1] == waited
    p.acquire("slow.example")
    assert p.acquire("slow.example") >= 10.0  # robots' Crawl-delay overrides the shorter jitter
    assert p.record("a.example", 200) == "ok"
    assert p.record("a.example", 429) == "backoff 60"
    with pytest.raises(HostPaused):
        p.acquire("a.example")
    clock.advance(61)
    p.acquire("a.example")  # third request of the day
    assert p.record("a.example", 503) == "backoff 240" and p.record("a.example", 503) == "backoff 960" and p.record("a.example", 503) == "paused"
    assert p.state("a.example").paused_until - clock() == pytest.approx(86400.0)
    clock.advance(86401)
    with pytest.raises(BudgetExhausted):
        p.acquire("a.example")
    p.today = lambda: date(2026, 10, 11)  # a new day resets the budget
    p.acquire("a.example")
    assert p.record("b.example", 403) == "blocked"
    with pytest.raises(HostBlocked):
        p.acquire("b.example")
    rep = {r["host"]: r for r in p.report()}
    assert rep["b.example"]["blocked_reason"] == "HTTP 403" and rep["a.example"]["requests"] == 4


# ---------------------------------------------------------------- capture store (SCR-007)
def test_capture_store_dedupes_bodies_and_indexes_every_fetch(tmp_path):
    store = CaptureStore(tmp_path / "raw")
    body = fixture_bytes("kdedirect.com", "products_limit3.json")
    c1 = store.save("https://www.kdedirect.com/products.json?limit=3", body, "application/json; charset=utf-8", 200, {"ETag": '"abc"', "X-Request-Id": "drop me"})
    c2 = store.save("https://www.kdedirect.com/products.json?limit=3&page=1", body, "application/json", 200, {})
    assert c1.path.endswith(f"{c1.sha256}.json") and not c1.duplicate and c2.duplicate and c1.sha256 == c2.sha256
    assert c1.headers == {"etag": '"abc"'} and c1.host == "www.kdedirect.com"
    assert len(list((tmp_path / "raw" / "www.kdedirect.com").glob("*.json"))) == 1 and len(store.index("www.kdedirect.com")) == 2
    assert store.find(c1.sha256).url == c1.url and store.stats()["www.kdedirect.com"]["fetches"] == 2
    raw = CaptureStore.as_raw_capture(c1)
    assert raw.sha256 == c1.sha256 and isinstance(raw.fetched_at, date) and raw.path == c1.path
    assert ext_for("application/octet-stream", "https://www.apcprop.com/files/PER3_10x45MR.dat") == "dat" and ext_for(None, "https://x/y.PDF") == "pdf" and ext_for("text/html", "https://x/") == "html"
    shot = store.save("https://www.kdedirect.com/p", b"<html></html>", "text/html", 200, {}, screenshot=b"\x89PNG")
    assert shot.screenshot_path.endswith(".png")


# ---------------------------------------------------------------- http fetcher (SCR-006)
def _fetcher(tmp_path, session, robots_text=None):
    s = settings_for(tmp_path)
    rc = RobotsCache(None)
    if robots_text:
        rc.load_text("www.kdedirect.com", robots_text)
    clock = FakeClock()
    f = HttpFetcher(s, CaptureStore(s.raw_dir), Pacer(s, rc, clock=clock, sleep=clock.sleep), rc, Register(), session)
    return f


def test_http_fetch_goes_register_robots_pacing_capture(tmp_path):
    sess = FakeSession()
    sess.add(KDE_PRODUCT, 200, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"), ETag='"v1"', **{"Last-Modified": "Fri, 09 Oct 2026 10:00:00 GMT"})
    sess.add("https://www.kdedirect.com/gone", 404, "nope")
    sess.add("https://www.kdedirect.com/forbidden", 403, "<html><title>Access Denied</title></html>")
    sess.add("https://www.kdedirect.com/challenge", 200, CHALLENGE)
    f = _fetcher(tmp_path, sess, fixture_text("kdedirect.com", "robots.txt"))
    r = f.fetch(KDE_PRODUCT)
    assert r.status == 200 and r.capture is not None and r.rule.publisher == "KDE Direct" and not r.unchanged
    assert sess.calls[0][1]["User-Agent"].startswith("Rotorforge/") and "If-None-Match" not in sess.calls[0][1]
    sess.add(KDE_PRODUCT, 304, b"", ETag='"v1"')
    r2 = f.fetch(KDE_PRODUCT, etag='"v1"', last_modified="Fri, 09 Oct 2026 10:00:00 GMT")
    assert r2.unchanged and r2.capture is None and sess.calls[-1][1]["If-None-Match"] == '"v1"' and sess.calls[-1][1]["If-Modified-Since"].startswith("Fri")
    assert f.fetch("https://www.kdedirect.com/gone").status == 404 and f.fetch("https://www.kdedirect.com/gone").capture is None
    with pytest.raises(Blocked, match="HTTP 403"):
        f.fetch("https://www.kdedirect.com/forbidden")
    assert f.pacer.state("www.kdedirect.com").blocked
    with pytest.raises(HostBlocked):
        f.fetch("https://www.kdedirect.com/challenge")  # the host is stopped for the day; nothing more is requested
    assert sess.urls().count("https://www.kdedirect.com/challenge") == 0
    with pytest.raises(RobotsDisallowed):
        f.fetch("https://www.kdedirect.com/checkout")
    with pytest.raises(AccessDenied):
        f.fetch("https://www.racedayquads.com/products.json")
    assert not any("racedayquads" in u for u in sess.urls())
    assert [e["status"] for e in f.log][:3] == [200, 304, 404]


def test_challenge_page_is_a_block_even_with_http_200(tmp_path):
    sess = FakeSession()
    sess.add("https://www.kdedirect.com/challenge", 200, CHALLENGE)
    f = _fetcher(tmp_path, sess)
    with pytest.raises(Blocked, match="challenge"):
        f.fetch("https://www.kdedirect.com/challenge")
    assert f.pacer.state("www.kdedirect.com").blocked_reason == "challenge interstitial"


def test_fetch_and_ingest_hands_the_capture_to_the_engine_parsers(tmp_path):
    sess = FakeSession()
    sess.add(KDE_PRODUCT, 200, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"))
    f = _fetcher(tmp_path, sess)
    rec = fetch_and_ingest(f, KDE_PRODUCT, "motor", "KDE Direct", "KDE6213XF-108", "KDE Direct")
    assert rec.fields["kv"] == 108 and rec.fields["mass_g"] > 0 and rec.derivation.value == "parsed_html"
    assert rec.source.terms.value == "silent" and rec.source.cost == CostClass.FREE and rec.source.robots == RobotsState.ALLOWED
    assert rec.capture.path.startswith(str(tmp_path / "raw" / "www.kdedirect.com"))


# ---------------------------------------------------------------- block detection and the browser interface (SCR-005)
def test_block_detection_on_saved_pages():
    assert detect_block(200, "Just a moment...", CHALLENGE) == "challenge interstitial"
    assert detect_block(None, None, CHALLENGE) == "challenge interstitial"  # the title is read from the HTML
    assert detect_block(403, "x", "<html></html>") == "HTTP 403" and detect_block(429, None, None) == "HTTP 429"
    assert detect_block(200, "Access Denied", "<html><body>Access Denied. Reference #18.x</body></html>") == "access denied"
    assert detect_block(200, "", "<html><body><div id='app'></div><script src='/bundle.js'></script></body></html>") == "empty shell (JavaScript-only page)"
    assert detect_block(200, "Shop", "<html><body><p>Please complete the CAPTCHA to continue</p><script></script></body></html>") == "CAPTCHA"
    assert detect_block(200, "KDE6213XF-108 | KDE Direct", LEGIT_WITH_RECAPTCHA) is None  # a shop page that loads reCAPTCHA for a form is content
    assert detect_block(200, None, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html")) is None
    assert detect_block(200, None, fixture_text("apcprop.com", "performance-data_excerpt.html")) is None


def test_fake_browser_raises_on_challenge_and_make_browser_names_fallbacks(monkeypatch):
    fb = FakeBrowser({"https://a.example/p": (LEGIT_WITH_RECAPTCHA, "KDE6213XF-108", 200), "https://a.example/c": (CHALLENGE, "Just a moment...", 200)})
    assert "<table>" in fb.get("https://a.example/p").html
    with pytest.raises(Blocked):
        fb.get("https://a.example/c")
    assert fb.visited == ["https://a.example/p", "https://a.example/c"]

    def boom(self, settings, headed=False):
        raise RuntimeError("no chrome here")

    monkeypatch.setattr(browser.UCSession, "__init__", boom)
    monkeypatch.setattr(browser.SeleniumBaseSession, "__init__", boom)
    with pytest.raises(RuntimeError, match="nodriver"):
        browser.make_browser(ScrapeSettings())
    assert browser.chrome_major_version("/nonexistent/chrome") is None and browser.chrome_major_version(None) is None


def test_uc_session_close_asks_chrome_to_exit_before_quit():
    # a snap-confined Chromium refuses the signal quit() falls back on and would stay alive holding the profile lock
    calls: list[str] = []

    class Driver:
        def execute_cdp_cmd(self, cmd, params):
            calls.append(cmd)

        def quit(self):
            calls.append("quit")
            raise RuntimeError("browser already gone")

    sess = browser.UCSession.__new__(browser.UCSession)
    sess.driver = Driver()
    sess.close()
    assert calls == ["Browser.close", "quit"]

    class DeadDriver(Driver):  # chromedriver gone, the browser still up: Browser.close goes straight to its DevTools socket
        options = type("O", (), {"debugger_address": "127.0.0.1:9"})()

        def execute_cdp_cmd(self, cmd, params):
            raise ConnectionError("remote end closed")

    calls.clear()
    sess.driver = DeadDriver()
    sess.close()
    assert calls == ["quit"] and browser.devtools_close("127.0.0.1:9") is False  # nothing listens there; no exception escapes


# ---------------------------------------------------------------- frontier (SCR-008)
def test_frontier_cadence_states_and_roundtrip(tmp_path):
    now = datetime(2026, 10, 10, 23, 0, tzinfo=UTC)
    fr = Frontier(tmp_path / "frontier", "kde")
    fr.add("https://www.kdedirect.com/sitemap.xml", "sitemap")
    p = fr.add(KDE_PRODUCT, "product", meta={"title": "KDE6213XF-108", "category": "motor", "mpn": "KDE6213XF-108"})
    fr.add("https://cdn.shopify.com/s/files/KDE6213XF-108.pdf", "pdf", parent_url=KDE_PRODUCT)
    fr.add("https://www.kdedirect.com/products.json?limit=250&page=1", "listing")
    with pytest.raises(ValueError):
        fr.add("https://x/y", "nonsense")
    assert len(fr.due(now)) == 4 and p.status == "discovered"
    fr.mark_fetched("https://www.kdedirect.com/sitemap.xml", "sha1", now=now)
    fr.mark_fetched(KDE_PRODUCT, "sha2", etag='"e"', now=now)
    fr.mark_fetched("https://www.kdedirect.com/products.json?limit=250&page=1", None, now=now, hot=True)
    fr.mark_blocked("https://cdn.shopify.com/s/files/KDE6213XF-108.pdf", "HTTP 403")
    assert fr.due(now) == [] and fr.records[KDE_PRODUCT].next_due == (now + timedelta(days=CADENCE_DAYS["product"])).isoformat(timespec="seconds")
    assert fr.records["https://www.kdedirect.com/sitemap.xml"].next_due == (now + timedelta(days=7)).isoformat(timespec="seconds")
    assert fr.records["https://www.kdedirect.com/products.json?limit=250&page=1"].next_due == (now + timedelta(days=1)).isoformat(timespec="seconds")
    assert [r.url for r in fr.due(now + timedelta(days=8))] == ["https://www.kdedirect.com/products.json?limit=250&page=1", "https://www.kdedirect.com/sitemap.xml"]
    assert not fr.records["https://cdn.shopify.com/s/files/KDE6213XF-108.pdf"].is_due(now + timedelta(days=400))  # blocked: never due until a human clears it
    fr.mark_gone(KDE_PRODUCT, 410)
    assert not fr.records[KDE_PRODUCT].is_due(now + timedelta(days=400))
    fr.add(KDE_PRODUCT, "product", meta={"sku": "KDE6213XF-108"})  # re-discovery keeps the state, merges meta
    assert fr.records[KDE_PRODUCT].status == "gone" and fr.records[KDE_PRODUCT].meta["title"] == "KDE6213XF-108" and fr.records[KDE_PRODUCT].meta["sku"] == "KDE6213XF-108"
    fr.mark_failed("https://www.kdedirect.com/sitemap.xml", "timeout", now)
    fr.mark_failed("https://www.kdedirect.com/sitemap.xml", "timeout", now)
    assert fr.records["https://www.kdedirect.com/sitemap.xml"].failures == 2 and fr.records["https://www.kdedirect.com/sitemap.xml"].next_due == (now + timedelta(hours=48)).isoformat(timespec="seconds")
    fr.save()
    again = Frontier(tmp_path / "frontier", "kde")
    assert {u: r.status for u, r in again.records.items()} == {u: r.status for u, r in fr.records.items()} and again.records[KDE_PRODUCT].etag == '"e"'
    assert again.counts() == {"discovered": 0, "due": 0, "fetched": 2, "blocked": 1, "gone": 1, "total": 4}
    assert FrontierRecord("kde", "u", "product").is_due(now)


# ---------------------------------------------------------------- discovery (SCR-009, SCR-011, SCR-018)
def test_sitemap_index_gzip_and_filing():
    pages, children = discovery.parse_sitemap(fixture_bytes("kdedirect.com", "sitemap.xml"))
    assert pages == [] and children and all(c.startswith("https://www.kdedirect.com/sitemap_") for c in children)
    urlset = b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://www.kdedirect.com/products/kde6213xf-108</loc></url><url><loc>https://www.kdedirect.com/pages/about</loc></url><url><loc>https://cdn.shopify.com/s/files/x.pdf</loc></url></urlset>'
    pages, children = discovery.parse_sitemap(gzip.compress(urlset))
    assert len(pages) == 3 and children == []
    assert discovery.parse_sitemap(b"<not xml") == ([], [])
    first_child = discovery.parse_sitemap(fixture_bytes("kdedirect.com", "sitemap.xml"))[1][0]
    bodies = {"https://www.kdedirect.com/sitemap.xml": fixture_bytes("kdedirect.com", "sitemap.xml"), first_child: gzip.compress(urlset)}
    fetched = []

    def fetch(u):
        fetched.append(u)
        return bodies.get(u)

    urls = discovery.discover_sitemaps("https://www.kdedirect.com/", fetch, seeds=["https://www.kdedirect.com/sitemap.xml"])
    assert KDE_PRODUCT in urls and fetched[0] == "https://www.kdedirect.com/sitemap.xml" and first_child in fetched
    fr = Frontier("/nonexistent-dir-never-saved", "kde")
    n = discovery.file_urls(fr, urls, lambda u: "/products/" in u)
    assert n == 2 and fr.records[KDE_PRODUCT].kind == "product" and fr.records["https://cdn.shopify.com/s/files/x.pdf"].kind == "pdf" and "https://www.kdedirect.com/pages/about" not in fr.records
    assert discovery.kind_for_url("https://www.apcprop.com/files/PER3_10x45MR.dat") == "dat" and discovery.kind_for_url("https://x/products.json?page=2") == "json"


def test_category_pagination_stops_at_the_last_page_and_on_loops():
    def page(n, next_n):
        nxt = f"<a class='next' href='/collections/motors?page={next_n}'>Next</a>" if next_n else ""
        return (f"<html><body><a href='/products/m{n}a'>A</a><a href='/products/m{n}b'>B</a><a href='/pages/faq'>faq</a>{nxt}</body></html>", f"page {n}", 200)

    fb = FakeBrowser({"https://s.example/collections/motors": page(1, 2), "https://s.example/collections/motors?page=2": page(2, 3), "https://s.example/collections/motors?page=3": page(3, None)})

    def next_page(html, url, i):
        import re

        m = re.search(r"class='next' href='([^']+)'", html)
        return "https://s.example" + m.group(1) if m else None

    found = discovery.paginate("https://s.example/collections/motors", fb, lambda u: "/products/" in u, next_page)
    assert found == [f"https://s.example/products/m{n}{s}" for n in (1, 2, 3) for s in "ab"] and len(fb.visited) == 3
    looping = FakeBrowser({"https://s.example/c": ("<a href='/products/x'>x</a><a class='next' href='/c'>n</a>", "c", 200)})
    assert discovery.paginate("https://s.example/c", looping, lambda u: "/products/" in u, next_page) == ["https://s.example/products/x"] and len(looping.visited) == 1


def test_linked_files_from_a_product_page():
    html = fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html")
    files = discovery.linked_files(html, KDE_PRODUCT)
    assert files and all(f.lower().split("?")[0].endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp", ".dat")) for f in files)
    apc = discovery.linked_files(fixture_text("apcprop.com", "performance-data_excerpt.html"), "https://www.apcprop.com/technical-information/performance-data/", (".dat",))
    assert len(apc) > 50 and all(u.startswith("https://www.apcprop.com/files/PER") for u in apc)


# ---------------------------------------------------------------- platforms (SCR-010)
def test_platform_detection_and_structured_products():
    assert platforms.detect("<link href='https://cdn.shopify.com/s/x.css'>") == "shopify"
    assert platforms.detect(fixture_text("apcprop.com", "performance-data_excerpt.html") + "<script src='/wp-content/plugins/woocommerce/x.js'>") == "woocommerce"
    assert platforms.detect("<script type='text/x-magento-init'>") == "magento" and platforms.detect("<meta name='generator' content='mkdocs'>") == "docs" and platforms.detect("<html></html>") == "custom"
    prods = platforms.shopify_products(fixture_bytes("kdedirect.com", "products_limit3.json"), "https://www.kdedirect.com/")
    assert [p.product_type for p in prods] == ["KDECAN Bus Wires", "Brushless Motors", "Electronic Speed Controllers"]
    motor = prods[1]
    assert motor.url == "https://www.kdedirect.com/products/kde6213xf-108" and motor.vendor == "KDE Direct" and motor.variants[0].sku == "KDE6213XF-108"
    assert isinstance(motor.variants[0].price, float) and motor.variants[0].price > 0 and isinstance(motor.variants[0].available, bool)
    assert platforms.shopify_products_url("https://www.kdedirect.com", 2) == "https://www.kdedirect.com/products.json?limit=250&page=2"
    woo = [{"id": 7, "name": "Prop 10x4.5", "slug": "prop-10x45", "sku": "P1045", "permalink": "https://w.example/product/prop-10x45", "prices": {"price": "1299", "currency_minor_unit": 2}, "is_in_stock": True, "categories": [{"name": "Propellers"}], "tags": [], "images": []}]
    wp = platforms.woocommerce_products(json.dumps(woo).encode(), "https://w.example/")
    assert wp[0].variants[0].price == 12.99 and wp[0].product_type == "Propellers" and wp[0].variants[0].available is True
    html = ('<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"WebSite"},{"@type":"Product","name":"X","offers":{"@type":"Offer","price":"9.5"}}]}</script>'
            '<script type="application/ld+json">{broken</script><meta property="og:title" content="X"><meta property="product:price:amount" content="9.50">')
    assert [p["name"] for p in platforms.jsonld_products(html)] == ["X"] and len(platforms.jsonld_blocks(html)) == 2
    assert platforms.opengraph(html) == {"og:title": "X", "product:price:amount": "9.50"}


# ---------------------------------------------------------------- hardening from the adapter batches (SCR-035, SCR-036, SCR-018)
def test_robots_normalises_unicode_hyphens_and_caches_on_disk(tmp_path):
    rc = RobotsCache(None)
    rc.load_text("shop.emaxmodel.com", fixture_text("shop.emaxmodel.com", "robots.txt"))  # 'User‑agent' with U+2011 in the live file
    assert rc.allowed("https://shop.emaxmodel.com/products.json") and not rc.allowed("https://shop.emaxmodel.com/checkout") and not rc.allowed("https://shop.emaxmodel.com/cart/")
    calls: list[str] = []

    def fetch_text(url):
        calls.append(url)
        return 200, "User-agent: *\nDisallow: /private/\n"

    first = RobotsCache(fetch_text, cache_dir=tmp_path / "raw")
    assert not first.allowed("https://cached.example/private/x") and first.allowed("https://cached.example/open")
    second = RobotsCache(fetch_text, cache_dir=tmp_path / "raw")  # another process on the same day
    assert not second.allowed("https://cached.example/private/y") and calls == ["https://cached.example/robots.txt"]
    assert (tmp_path / "raw" / "cached.example" / "robots.txt").read_text().startswith("User-agent")
    absent = RobotsCache(lambda url: (404, ""), cache_dir=tmp_path / "raw")
    assert absent.allowed("https://none.example/anything") and (tmp_path / "raw" / "none.example" / "robots.txt").read_text() == ""
    assert RobotsCache(lambda url: (_ for _ in ()).throw(AssertionError("must read the disk")), cache_dir=tmp_path / "raw").verdict("https://none.example/x") == RobotsState.NONE


def test_a_block_page_body_is_kept_as_evidence(tmp_path):
    sess = FakeSession()
    sess.add("https://www.kdedirect.com/challenge", 200, CHALLENGE)
    f = _fetcher(tmp_path, sess)
    with pytest.raises(Blocked, match="saved"):
        f.fetch("https://www.kdedirect.com/challenge")
    rows = f.store.index("www.kdedirect.com")
    assert len(rows) == 1 and rows[0]["headers"]["x-rotorforge-blocked"] == "challenge interstitial" and rows[0]["url"].endswith("/challenge")


def test_linked_images_with_cdn_query_strings_are_found():
    html = '<img src="https://cdn.iflight.com/oss/thrust.png?x-oss-process=image/format,webp"><img src="/img/plain.jpg"><a href="/files/sheet.pdf?v=3">sheet</a><img src="/not-an-image.php?x=1.png">'
    found = discovery.linked_files(html, "https://shop.iflight.com/p")
    assert "https://cdn.iflight.com/oss/thrust.png?x-oss-process=image/format,webp" in found and "https://shop.iflight.com/img/plain.jpg" in found
    assert "https://shop.iflight.com/files/sheet.pdf?v=3" in found and not any("not-an-image" in u for u in found)


def test_http_fetch_judges_the_whole_body_not_a_prefix(tmp_path):
    """A Shopify page opens with tens of kilobytes of inline script before its first visible word: the empty-shell rule must read
    the whole body, or a normal product page is called a block (KDE, 2026-11-07)."""
    sess = FakeSession()
    body = "<!doctype html><html><head><script>" + "x" * 30000 + "</script></head><body>" + " ".join(f"word{i}" for i in range(400)) + "</body></html>"
    sess.add("https://www.kdedirect.com/products/kde-cf125-dp", 200, body)
    f = _fetcher(tmp_path, sess, fixture_text("kdedirect.com", "robots.txt"))
    r = f.fetch("https://www.kdedirect.com/products/kde-cf125-dp")
    assert r.status == 200 and r.capture is not None and not f.pacer.state("www.kdedirect.com").blocked


def test_http_empty_shell_marks_the_page_not_the_host(tmp_path):
    """A page that is really a JavaScript shell is refused and kept as evidence, but the host is not stopped: the next page fetches."""
    from rotorforge_scrape.browser import EmptyShell

    sess = FakeSession()
    sess.add("https://www.kdedirect.com/products/shell", 200, "<html><head><script>app()</script></head><body><div id=app></div></body></html>")
    sess.add(KDE_PRODUCT, 200, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"))
    f = _fetcher(tmp_path, sess, fixture_text("kdedirect.com", "robots.txt"))
    with pytest.raises(EmptyShell):
        f.fetch("https://www.kdedirect.com/products/shell")
    assert not f.pacer.state("www.kdedirect.com").blocked
    assert f.fetch(KDE_PRODUCT).status == 200


def test_cloudflare_passive_script_on_a_normal_page_is_not_a_block():
    """Cloudflare injects /cdn-cgi/challenge-platform/scripts/jsd/main.js into ordinary pages (APC's performance-data index, 2026-11-07);
    only the challenge orchestrator under /cdn-cgi/challenge-platform/h/ marks an interstitial."""
    page = ("<html><head><title>Performance Data</title></head><body>" + " ".join(f"PER3_{i}x4.dat" for i in range(300))
            + "<script>(function(){var a=document.createElement('script');a.src='/cdn-cgi/challenge-platform/scripts/jsd/main.js';})();</script></body></html>")
    assert detect_block(200, None, page) is None
    assert detect_block(200, None, CHALLENGE) == "challenge interstitial"
