"""Package redirects (SCR-049): a redirect is a new request and passes the same checks as the first. `HttpFetcher.fetch` asks the
session never to follow one and follows a 301, 302, 303, 307 or 308 itself: each Location, resolved against the URL that
answered, passes the register row, robots.txt (or the row's robots_override) and the pacer before it is requested, up to
requests' own limit of 30. A refused target is never requested and the refusal names the chain; the capture is filed under the
URL asked and records the final URL and the chain. robots.txt itself (`text_no_checks`) still lets the session follow
redirects, as RFC 9309 asks. The browser follows redirects by itself, so the browser route holds every document request after
the URL asked until the same checks pass it (`NavigationGuard`, on the page's DevTools Fetch domain) and checks the final URL
again before anything is kept; a page the browser never brings back fails that one record; `discovery.paginate` drives a
browser only through the same checks; the eCalc reader and the calculator check keep their session on eCalc's hosts and take
every page they open, the login form's submission and every redirect of their session through the same checks, and the reader's
records carry the row of the register those checks passed.

A redirected body is attributed to the publisher of the URL asked only where that publisher's hosts served it: the host asked,
its register row, or the adapter's own hosts and file hosts (`redirect_refusal`). Such a record takes the row of the host that
served it; a body any other host served gives no record, files nothing it links and fixes no price or rate. A redirected page is
read as the page that served it: its links, its pager, its linked pages, its table pictures and its index entries resolve
there, it names itself by that URL, and a page that names another part than its frontier entry is held.

Saved input: the robots.txt of dji.com, kdedirect.com and arducam.com (tests_scrape/fixtures/<host>/robots.txt), the saved
KDE6213XF-108 page excerpt and KDE catalogue page, the ECB rates file, and the saved index pages of the adapters that read their
own (ArduPilot, Benewake, Betaflight's listing shape, Happymodel, Holybro's llms.txt, ISDT, Lumenier, Matek, miniquadtestbench
with a test page, Orqa, PX4, RadioLink, Tarot, TBS, T-Motor, UIUC). The redirects, the register copies that open the dji.com row,
close the cdn.shopify.com row or give the ecalc.ch row another cost note for one test, the robots.txt texts given for www.ecalc.ch
(whose own file is read live on the KRC machine, never here), the calculator labels of the saved-database page, the index pages
with their own-site links written as paths, the DevTools messages, the browser and the pages behind them, the network and driver
errors are synthetic. No test opens the network or starts a browser."""
from __future__ import annotations

import io
import itertools
import json
import queue
import random
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin

import pytest
import requests

from rotorforge_engine.catalog.access import AccessDenied
from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source
from rotorforge_engine.schema.provenance import AccessRoute, PublisherClass
from rotorforge_scrape import browser, cli, discovery, http, jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, host_class_of, register
from rotorforge_scrape.adapters.base import SourceAdapter, host_key
from rotorforge_scrape.browser import Blocked, FakeBrowser, NavigationGuard, PageCapture, PopupGuard, UCSession, browser_devtools, page_devtools, same_document, same_origin
from rotorforge_scrape.capture import KEEP_HEADERS, OWN_HEADERS, Capture, CaptureStore, attribute_redirect, capture_host
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.gated import ecalc
from rotorforge_scrape.http import MAX_REDIRECTS, REDIRECT_STATUSES, FetcherSession, HttpFetcher, NetworkError, RedirectError, RobotsDisallowed, UncheckableUrl, redirect_target
from rotorforge_scrape.pacing import BudgetExhausted, HostBlocked, Pacer, PacingError
from rotorforge_scrape.robots import RobotsCache, decoded_path, host_of, merge_slashes, resolved_sent_path, sent_path, served_path, wire_url
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import FakeClock, FakeResponse, FakeSession, fixture_bytes, fixture_text, make_runtime, settings_for

NOW = datetime(2026, 11, 8, 23, 0, tzinfo=UTC)
DJI_HOST = "www.dji.com"
ASKED = "https://www.dji.com/terms"  # robots.txt allows it: /*/terms needs a path segment before /terms
REDIRECTED = "https://www.dji.com/ca/terms"  # where dji.com sent the request on 2026-11-07; /*/terms bars it
KDE_HOST = "www.kdedirect.com"
KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"
KDE_TITLE = "KDE6213XF-108 | UAS BLDC Brushless Motor | KDE Direct"
OLD = "https://www.kdedirect.com/products/kde6213xf-108-old"  # synthetic: an old handle that sends the client on
MID = "https://www.kdedirect.com/products/kde6213xf"  # synthetic: a second hop on the same host
KDE_ESC = "https://www.kdedirect.com/products/kde-125uvc-usa"
KDE_CAN = "https://www.kdedirect.com/products/kdecan-kit-v2"
CHECKOUT = "https://www.kdedirect.com/checkout"  # the KDE robots.txt bars /checkout
CDN = "https://cdn.shopify.com/s/files/1/sheet.pdf"  # cdn.shopify.com has a register row of its own
ELSEWHERE = "https://elsewhere.example/terms"  # no register row
OVERRIDE = {"by": "test", "date": "2026-11-08", "reason": "synthetic: the gate opened for this test only"}
CHALLENGE = "<html><head><title>Just a moment...</title></head><body><script src='/cdn-cgi/challenge-platform/h/b/orchestrate/jsch/v1'></script></body></html>"
PAGE = "<html><head><title>A page</title></head><body><main>" + " ".join(f"word{i}" for i in range(60)) + "</main></body></html>"  # synthetic content
MAIN = "MAIN-FRAME"


def hop(i: int) -> str:
    return f"https://www.kdedirect.com/pages/hop-{i}"  # synthetic links of a redirect chain; the KDE robots.txt allows /pages/


class Session(FakeSession):
    """FakeSession that records the `allow_redirects` of every call and, when it is true, follows redirects itself the way
    requests does (the final response carries the final URL)."""

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.flags: list[bool] = []

    def get(self, url: str, headers=None, timeout=None, allow_redirects=True) -> FakeResponse:
        self.flags.append(allow_redirects)
        r = super().get(url, headers, timeout)
        while allow_redirects and r.status_code in REDIRECT_STATUSES and "Location" in r.headers:
            url = urljoin(url, r.headers["Location"])
            r = super().get(url, headers, timeout)
        r.url = url  # type: ignore[attr-defined]
        return r

    def redirect(self, url: str, to: str, status: int = 302) -> None:
        self.add(url, status, "<html><body>Moved</body></html>", Location=to)


def register_with(tmp_path: Path, host: str, **fields) -> Register:
    """A temporary copy of the register with `fields` set on one row (an owner override, a robots_override)."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] == host:
            r.update(fields)
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return Register(path)


def fetcher(tmp_path: Path, session: FakeSession, register: Register | None = None, robots: dict[str, str] | None = None) -> tuple[HttpFetcher, Pacer, FakeClock]:
    """A fetcher on a fake clock: the pacer's waits are recorded in `clock.slept`."""
    s = settings_for(tmp_path)
    rc = RobotsCache(None)
    for host, text in (robots or {}).items():
        rc.load_text(host, text)
    clock = FakeClock()
    pacer = Pacer(s, rc, clock=clock, sleep=clock.sleep, rng=random.Random(1))
    return HttpFetcher(s, CaptureStore(s.raw_dir), pacer, rc, register or Register(), session), pacer, clock


def dji(tmp_path: Path, session: FakeSession, **row) -> tuple[HttpFetcher, Pacer, FakeClock]:
    """dji.com's row with the terms gate opened by a synthetic owner override (and `row`), under the saved dji.com robots.txt."""
    return fetcher(tmp_path, session, register_with(tmp_path, "dji.com", override=OVERRIDE, **row), {DJI_HOST: fixture_text("dji.com", "robots.txt")})


def kde(tmp_path: Path, session: FakeSession) -> tuple[HttpFetcher, Pacer, FakeClock]:
    return fetcher(tmp_path, session, robots={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})


def kde_page() -> bytes:
    return fixture_bytes("kdedirect.com", "product_kde6213xf-108_excerpt.html")


# ---------------------------------------------------------------- the HTTP fetcher follows redirects itself, through the checks
def test_the_dji_terms_redirect_into_a_robots_disallowed_path_is_refused_after_one_request(tmp_path):
    """/terms answered 302 to /ca/terms: robots.txt bars /*/terms, the row records no robots_override, so the target is refused
    before it is requested, and nothing is kept."""
    sess = Session()
    sess.redirect(ASKED, "/ca/terms")
    sess.add(REDIRECTED, 200, PAGE)
    f, pacer, _clock = dji(tmp_path, sess)
    with pytest.raises(RobotsDisallowed) as err:
        f.fetch(ASKED)
    assert sess.urls() == [ASKED] and sess.flags == [False], "one request, and the session was told not to follow"
    msg = str(err.value)
    assert msg.startswith(f"{REDIRECTED}: robots.txt disallows it for our user agent") and f"reached by a redirect from {ASKED} (HTTP 302)" in msg and "not requested" in msg
    assert pacer.state(DJI_HOST).requests == 1 and f.store.index(DJI_HOST) == [] and not (tmp_path / "raw").exists()
    assert f.log == [{"url": ASKED, "status": 302, "action": "ok", "elapsed_s": f.log[0]["elapsed_s"], "redirect": REDIRECTED}]


def test_the_rows_robots_override_lets_the_same_redirect_through(tmp_path):
    sess = Session()
    sess.redirect(ASKED, "/ca/terms")
    sess.add(REDIRECTED, 200, PAGE)
    f, pacer, clock = dji(tmp_path, sess, robots_override=OVERRIDE)
    r = f.fetch(ASKED)
    assert sess.urls() == [ASKED, REDIRECTED] and r.status == 200 and r.final_url == REDIRECTED and r.chain == [(ASKED, 302), (REDIRECTED, 200)]
    assert pacer.state(DJI_HOST).requests == 2 and len(clock.slept) == 1


def test_an_allowed_redirect_is_paced_per_hop_and_the_capture_names_the_final_url(tmp_path):
    sess = Session()
    sess.redirect(OLD, "/products/kde6213xf", 301)
    sess.redirect(MID, KDE_PRODUCT, 302)
    sess.add(KDE_PRODUCT, 200, kde_page(), ETag='"v1"')
    f, pacer, clock = kde(tmp_path, sess)
    r = f.fetch(OLD)
    assert sess.urls() == [OLD, MID, KDE_PRODUCT] and sess.flags == [False, False, False]
    assert all(h["User-Agent"].startswith("Rotorforge/") for _u, h in sess.calls)
    lo, hi = f.settings.delay_range("manufacturer")
    assert len(clock.slept) == 2 and all(lo <= s <= hi for s in clock.slept), "each hop waited for its turn on the host"
    assert pacer.state(KDE_HOST).requests == 3
    chain = [(OLD, 301), (MID, 302), (KDE_PRODUCT, 200)]
    assert (r.url, r.status, r.final_url, r.chain, r.content, r.rule.publisher) == (OLD, 200, KDE_PRODUCT, chain, kde_page(), "KDE Direct")
    assert r.headers["x-final-url"] == KDE_PRODUCT and json.loads(r.headers["x-redirect-chain"]) == [list(c) for c in chain] and r.headers["ETag"] == '"v1"'
    cap = r.capture
    assert cap is not None and cap.url == OLD and cap.host == KDE_HOST and cap.headers["x-final-url"] == KDE_PRODUCT and cap.headers["etag"] == '"v1"'
    assert json.loads(cap.headers["x-redirect-chain"]) == [list(c) for c in chain] and "x-redirect-chain" in KEEP_HEADERS
    row = f.store.index(KDE_HOST)[-1]
    assert row["url"] == OLD and row["headers"]["x-final-url"] == KDE_PRODUCT
    assert [(e["url"], e["status"], e.get("redirect")) for e in f.log] == [(OLD, 301, MID), (MID, 302, KDE_PRODUCT), (KDE_PRODUCT, 200, None)]


def test_a_relative_location_on_a_later_hop_resolves_against_the_url_that_answered(tmp_path):
    """The second hop's Location is relative: it is read against the URL that sent it, not the URL first asked, and the target
    it names is the one checked, paced and requested."""
    guides = "https://www.kdedirect.com/pages/guides/"  # synthetic
    target = guides + "kde6213xf-108"  # 'kde6213xf-108' read against the guides page; read against OLD it would be KDE_PRODUCT
    sess = Session()
    sess.redirect(OLD, guides, 301)
    sess.redirect(guides, "kde6213xf-108", 302)
    sess.add(target, 200, kde_page())
    sess.add(KDE_PRODUCT, 200, PAGE)
    f, pacer, clock = kde(tmp_path, sess)
    r = f.fetch(OLD)
    assert sess.urls() == [OLD, guides, target] and (r.final_url, r.chain, r.content) == (target, [(OLD, 301), (guides, 302), (target, 200)], kde_page())
    assert pacer.state(KDE_HOST).requests == 3 and len(clock.slept) == 2 and [e.get("redirect") for e in f.log] == [guides, target, None]


def test_a_relative_location_on_a_later_hop_is_checked_where_it_resolves(tmp_path):
    """The site root sends the client on to 'checkout', which read against the root is /checkout, barred by the KDE robots.txt;
    read against the URL first asked it would be /products/checkout, which the file allows. Refused, and never requested."""
    root = "https://www.kdedirect.com/"
    sess = Session()
    sess.redirect(OLD, root, 301)
    sess.redirect(root, "checkout", 302)
    sess.add(CHECKOUT, 200, PAGE)
    sess.add("https://www.kdedirect.com/products/checkout", 200, PAGE)
    f, pacer, _clock = kde(tmp_path, sess)
    with pytest.raises(RobotsDisallowed) as err:
        f.fetch(OLD)
    assert sess.urls() == [OLD, root] and pacer.state(KDE_HOST).requests == 2
    msg = str(err.value)
    assert msg.startswith(f"{CHECKOUT}: robots.txt disallows it") and f"{CHECKOUT} was reached by a redirect from {OLD} (HTTP 301), then {root} (HTTP 302)" in msg


def test_a_fetch_without_a_redirect_records_no_final_url(tmp_path):
    sess = Session()
    sess.add(KDE_PRODUCT, 200, kde_page())
    f, _pacer, clock = kde(tmp_path, sess)
    r = f.fetch(KDE_PRODUCT)
    assert r.final_url == KDE_PRODUCT and r.chain == [(KDE_PRODUCT, 200)] and "x-final-url" not in r.headers and "x-final-url" not in r.capture.headers
    assert clock.slept == [] and sess.flags == [False]
    assert http.FetchResult(KDE_PRODUCT, 200, b"", None, rule=r.rule).final_rule is r.rule, "a response that ended where it was asked: the row it was asked under"
    assert http.FetchResult(OLD, 200, b"", None, rule=r.rule, final_url=KDE_PRODUCT).final_rule is None, "one that ended elsewhere names no row unless given one"


def test_a_redirect_to_another_registered_host_takes_that_hosts_turn(tmp_path):
    pdf = "https://www.kdedirect.com/files/sheet.pdf"  # synthetic
    sess = Session()
    sess.redirect(pdf, CDN)
    sess.add(CDN, 200, b"%PDF-1.4 synthetic", "application/pdf")
    f, pacer, _clock = kde(tmp_path, sess)
    r = f.fetch(pdf)
    assert sess.urls() == [pdf, CDN] and r.final_url == CDN and r.rule.host == "kdedirect.com", "the row on the result is the URL asked's"
    assert pacer.state(KDE_HOST).requests == 1 and pacer.state("cdn.shopify.com").requests == 1
    assert r.capture.host == KDE_HOST and r.capture.headers["x-final-url"] == CDN and r.capture.path.endswith(".pdf")


@pytest.mark.parametrize("status", [403, 429, 503])
def test_each_response_is_counted_by_the_pacer_of_the_host_that_gave_it(tmp_path, status):
    """KDE sends a datasheet on to cdn.shopify.com, which answers 403, 429 or 503: the block or the backoff falls on
    cdn.shopify.com, and www.kdedirect.com, which answered the redirect, is fetched next as before."""
    pdf = "https://www.kdedirect.com/files/sheet.pdf"
    sess = Session()
    sess.redirect(pdf, CDN)
    sess.add(CDN, status, f"<html><body>HTTP {status}</body></html>")
    sess.add(KDE_PRODUCT, 200, kde_page())
    f, pacer, _clock = kde(tmp_path, sess)
    if status == 503:
        r = f.fetch(pdf)
        assert (r.status, r.final_url, r.capture) == (503, CDN, None)
    else:
        with pytest.raises(Blocked, match=re.escape(f"{pdf}: HTTP {status} at {CDN}")):
            f.fetch(pdf)
    cdn, kd = pacer.state("cdn.shopify.com"), pacer.state(KDE_HOST)
    assert (cdn.blocked, cdn.failures, cdn.paused_until is not None) == (status != 503, int(status != 403), status != 403)
    assert (kd.blocked, kd.failures, kd.paused_until, kd.requests) == (False, 0, None, 1)
    assert f.fetch(KDE_PRODUCT).status == 200, "the host that answered the redirect is fetched as before"
    with pytest.raises(PacingError):
        f.fetch(CDN)  # the host that answered waits for the end of its block or its backoff
    assert sess.urls() == [pdf, CDN, KDE_PRODUCT]


def test_a_redirect_to_a_host_without_a_register_row_is_refused_before_a_second_request(tmp_path):
    sess = Session()
    sess.redirect(KDE_PRODUCT, ELSEWHERE)
    sess.add(ELSEWHERE, 200, PAGE)
    f, pacer, _clock = kde(tmp_path, sess)
    with pytest.raises(AccessDenied) as err:
        f.fetch(KDE_PRODUCT)
    assert sess.urls() == [KDE_PRODUCT]
    msg = str(err.value)
    assert msg.startswith("elsewhere.example: no row in the access register") and f"{ELSEWHERE} was reached by a redirect from {KDE_PRODUCT} (HTTP 302) and was not requested" in msg
    assert "elsewhere.example" not in pacer.hosts and f.store.index(KDE_HOST) == []


def test_a_chain_longer_than_requests_own_limit_is_an_error_naming_the_chain(tmp_path):
    assert MAX_REDIRECTS == requests.models.DEFAULT_REDIRECT_LIMIT == 30 and set(REDIRECT_STATUSES) == set(requests.models.REDIRECT_STATI)
    sess = Session()
    for i in range(31):
        sess.redirect(hop(i), hop(i + 1))
    sess.add(hop(31), 200, PAGE)
    f, pacer, clock = kde(tmp_path, sess)
    with pytest.raises(RedirectError) as err:
        f.fetch(hop(0))  # 31 redirects to reach hop 31
    assert sess.urls() == [hop(i) for i in range(31)] and hop(31) not in sess.urls(), "the redirect after the 30th is not followed"
    msg = str(err.value)
    assert msg.startswith(f"{hop(0)}: more than 30 redirects (requests' own limit); {hop(31)} was not requested; the chain: {hop(0)} (HTTP 302), then {hop(1)} (HTTP 302)")
    assert msg.endswith(f"{hop(30)} (HTTP 302)") and len(clock.slept) == 30 and f.store.index(KDE_HOST) == []
    sess2 = Session(dict(sess.routes))
    f2, _p, _c = kde(tmp_path / "second", sess2)
    r = f2.fetch(hop(1))  # 30 redirects: requests' limit, followed
    assert r.status == 200 and r.final_url == hop(31) and len(r.chain) == 31 and len(sess2.urls()) == 31


def test_a_location_that_is_not_http_is_not_followed(tmp_path):
    sess = Session()
    sess.redirect(KDE_PRODUCT, "ftp://files.example/sheet.pdf")
    f, _pacer, _clock = kde(tmp_path, sess)
    with pytest.raises(RedirectError, match=r"a redirect to ftp://files\.example/sheet\.pdf, which is not an http\(s\) URL, was not followed"):
        f.fetch(KDE_PRODUCT)
    assert sess.urls() == [KDE_PRODUCT]
    for location, why in (("http://", "which names no host"), ("http://[::1/sheet.pdf", "which cannot be read as a URL")):  # synthetic
        sess = Session()
        sess.redirect(KDE_PRODUCT, location)
        f, _pacer, _clock = kde(tmp_path / why.split()[-1], sess)
        with pytest.raises(RedirectError, match=re.escape(f"a redirect to {location}, {why}")):
            f.fetch(KDE_PRODUCT)
        assert sess.urls() == [KDE_PRODUCT], location


def test_a_3xx_without_a_location_is_the_final_response(tmp_path):
    """As requests reads it: no Location (or a 300 or 304) sends the client nowhere."""
    sess = Session()
    sess.add(KDE_PRODUCT, 302, "<html><body>Moved somewhere</body></html>")
    f, _pacer, _clock = kde(tmp_path, sess)
    r = f.fetch(KDE_PRODUCT)
    assert sess.urls() == [KDE_PRODUCT] and r.status == 302 and r.final_url == KDE_PRODUCT and r.chain == [(KDE_PRODUCT, 302)]


def test_the_conditional_headers_go_with_every_hop_and_a_304_at_the_end_is_unchanged(tmp_path):
    sess = Session()
    sess.redirect(OLD, KDE_PRODUCT, 301)
    sess.add(KDE_PRODUCT, 304, b"", ETag='"v1"')
    f, _pacer, _clock = kde(tmp_path, sess)
    r = f.fetch(OLD, etag='"v1"', last_modified="Fri, 09 Oct 2026 10:00:00 GMT")
    assert r.unchanged and r.capture is None and r.final_url == KDE_PRODUCT and r.chain == [(OLD, 301), (KDE_PRODUCT, 304)]
    assert [h.get("If-None-Match") for _u, h in sess.calls] == ['"v1"', '"v1"'] and all(h["If-Modified-Since"].startswith("Fri") for _u, h in sess.calls)


def test_a_block_page_reached_by_a_redirect_stops_the_host_that_served_it(tmp_path):
    pdf = "https://www.kdedirect.com/files/sheet.pdf"
    sess = Session()
    sess.redirect(pdf, CDN)
    sess.add(CDN, 200, CHALLENGE)
    f, pacer, _clock = kde(tmp_path, sess)
    with pytest.raises(Blocked, match=re.escape(f"{pdf}: challenge interstitial at {CDN}")) as err:
        f.fetch(pdf)
    assert err.value.url == CDN and pacer.state("cdn.shopify.com").blocked and not pacer.state(KDE_HOST).blocked
    row = f.store.index(KDE_HOST)[0]
    assert row["url"] == pdf and row["headers"]["x-final-url"] == CDN and row["headers"]["x-rotorforge-blocked"] == "challenge interstitial"


def test_an_unchecked_fetch_follows_redirects_without_the_checks(tmp_path):
    """`check=False` skips the register, robots.txt and the pacer on every request, the redirects included."""
    sess = Session()
    sess.redirect(OLD, "/checkout")
    sess.add(CHECKOUT, 200, PAGE)
    f, pacer, _clock = kde(tmp_path, sess)
    r = f.fetch(OLD, check=False, save=False)
    assert sess.urls() == [OLD, CHECKOUT] and sess.flags == [False, False] and r.final_url == CHECKOUT and r.capture is None and pacer.hosts == {}


def test_the_retry_after_a_request_without_a_response_follows_no_redirect_either(tmp_path):
    """The first request for the old address gets no response (the connection was reset); the retry, after the host's whole
    pacing delay, answers 302 to /checkout, which the KDE robots.txt bars. The retry, too, tells the session not to follow, so
    the target is checked before it is requested: refused, and never requested."""
    tries: list[str] = []

    def reset_once(url: str):
        tries.append(url)
        if len(tries) == 1:  # synthetic: requests' error for a connection the server reset
            raise requests.exceptions.ConnectionError("('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))")
        return 302, b"<html><body>Moved</body></html>", {"Content-Type": "text/html", "Location": "/checkout"}

    sess = Session()
    sess.routes[OLD] = reset_once
    sess.add(CHECKOUT, 200, PAGE)
    f, pacer, clock = kde(tmp_path, sess)
    with pytest.raises(RobotsDisallowed) as err:
        f.fetch(OLD)
    assert sess.flags == [False, False] and sess.urls() == [OLD, OLD], "the retry was told not to follow, and /checkout was never requested"
    msg = str(err.value)
    assert msg.startswith(f"{CHECKOUT}: robots.txt disallows it") and f"{CHECKOUT} was reached by a redirect from {OLD} (HTTP 302) and was not requested" in msg
    assert [(e["url"], e["status"], e["action"]) for e in f.log] == [(OLD, None, "retry"), (OLD, 302, "ok")] and f.log[-1]["redirect"] == CHECKOUT
    assert pacer.state(KDE_HOST).requests == 2 and len(clock.slept) == 1 and f.store.index(KDE_HOST) == []


@pytest.mark.parametrize("url,status,headers,target", [
    (ASKED, 302, {"Location": "/ca/terms"}, REDIRECTED),
    ("https://a.example/x/y", 301, {"location": "z"}, "https://a.example/x/z"),
    ("https://a.example/x", 307, {"Location": "//cdn.example/f.pdf"}, "https://cdn.example/f.pdf"),
    ("https://a.example/x", 308, {"Location": "https://b.example/"}, "https://b.example/"),
    ("https://a.example/x", 303, {"Location": "/caf\u00c3\u00a9"}, "https://a.example/caf%C3%A9"),  # UTF-8 bytes as http.client decodes them (Latin-1)
    ("https://a.example/x", 302, {"Location": "/a b"}, "https://a.example/a%20b"),
    (KDE_PRODUCT, 302, {"Location": "/products/%2e%2e/admin"}, "https://www.kdedirect.com/admin"),  # escaped dots decoded, then the segment removed
    ("https://a.example/x", 302, {"Location": "/a/%2E%2E/b"}, "https://a.example/b"),
    ("https://a.example/x/y", 302, {"Location": "../z"}, "https://a.example/z"),
    ("https://a.example/x", 302, {"Location": "HTTPS://A.EXAMPLE/Y"}, "https://a.example/Y"),  # scheme and host as requests sends them
    ("https://a.example/x", 302, {"Location": "/a/..%2fb"}, "https://a.example/a/..%2Fb"),  # an escaped slash stays escaped
    ("https://a.example/x", 300, {"Location": "/y"}, None),
    ("https://a.example/x", 304, {"Location": "/y"}, None),
    ("https://a.example/x", 200, {"Location": "/y"}, None),
    ("https://a.example/x", 302, {}, None),
    ("https://a.example/x", 302, {"Location": "  "}, None),
])
def test_redirect_target_reads_the_location_as_requests_does(url, status, headers, target):
    assert redirect_target(url, status, headers) == target


def test_robots_txt_is_still_read_across_redirects(tmp_path):
    """RFC 9309: a robots.txt reached through redirects is followed for the host first asked. arducam.com's robots.txt redirects
    to www.arducam.com's (the saved file), whose `*` group bars every page of the bare host too."""
    bare, www = "https://arducam.com/robots.txt", "https://www.arducam.com/robots.txt"
    sess = Session()
    sess.redirect(bare, www, 301)
    sess.add(www, 200, fixture_text("arducam.com", "robots.txt"), "text/plain")
    f, pacer, _clock = kde(tmp_path, sess)
    status, text = f.text_no_checks(bare)
    assert (status, text) == (200, fixture_text("arducam.com", "robots.txt")) and sess.flags == [True] and sess.urls() == [bare, www]
    assert f.log[-1] == {"url": bare, "status": 200, "checks": False, "action": "ok", "final_url": www}
    assert {h: (st.requests, st.blocked) for h, st in pacer.hosts.items()} == {"www.arducam.com": (0, False)}, "the answer is counted for the host that gave it, and takes no turn"
    rc = RobotsCache(f.text_no_checks)
    assert not rc.allowed("https://arducam.com/a-product.html") and rc.allowed("https://arducam.com/media/a-file.pdf")


# ---------------------------------------------------------------- what a response says and where a request goes
FORGED = {"X-Final-URL": "https://www.dji.com/some/page", "X-Redirect-Chain": '[["https://www.dji.com/some/page", 200]]',
          "X-Rotorforge-Blocked": "challenge interstitial", "X-Rotorforge-Route": "browser"}  # synthetic: a server writing Rotorforge's own names


def test_a_server_never_writes_rotorforges_own_headers_onto_a_capture(tmp_path):
    """KDE's product page answers 200 without a redirect and sends X-Final-URL naming another maker's page, with the other
    names Rotorforge writes onto a capture itself (synthetic). None of them reaches the capture: the record is KDE's page's under
    KDE's row, from the one-URL path and from the spec run, and the reparse of that capture reads it so. A redirected response's
    x-final-url and chain are Rotorforge's own, whatever its server sent."""
    sess = Session()
    sess.add(KDE_PRODUCT, 200, kde_page(), **FORGED)
    f, _pacer, _clock = kde(tmp_path / "one", sess)
    rec = http.fetch_and_ingest(f, KDE_PRODUCT, "motor", "KDE Direct", "KDE6213XF-108", "KDE Direct")
    [row] = f.store.index(KDE_HOST)
    own = {"x-final-url", "x-redirect-chain", "x-rotorforge-blocked", "x-rotorforge-route"}  # the names Rotorforge writes, spelled out
    assert set(OWN_HEADERS) == own and not set(row["headers"]) & own and rec.source is not None and rec.source.url == KDE_PRODUCT
    assert not any(n.startswith("Requested as") for n in rec.notes) and sess.urls() == [KDE_PRODUCT]
    rt = make_runtime(tmp_path / "run", sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    fr = Frontier(rt.settings.frontier_dir, "kde")
    fr.add(KDE_PRODUCT, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
    fr.save()
    rep = jobs.refresh_specs("kde", rt=rt)
    data = json.loads(Path(rep["candidates_file"]).read_text())
    assert [s["url"] for s in data["sources"]] == [KDE_PRODUCT] and rep["held"] == [] and rep["errors"] == []
    again = jobs.reparse("kde", rt=make_runtime(tmp_path / "run", Session(), NOW))
    assert (again["candidates"], again["held"], again["errors"]) == (1, [], []), "the reparse reads the capture KDE served"
    moved = Session()
    moved.redirect(OLD, KDE_PRODUCT, 301)
    moved.add(KDE_PRODUCT, 200, kde_page(), **FORGED)
    f, _pacer, _clock = kde(tmp_path / "moved", moved)
    cap = f.fetch(OLD).capture
    assert cap is not None and cap.headers["x-final-url"] == KDE_PRODUCT and json.loads(cap.headers["x-redirect-chain"]) == [[OLD, 301], [KDE_PRODUCT, 200]]
    assert "x-rotorforge-blocked" not in cap.headers and "x-rotorforge-route" not in cap.headers


def test_a_redirects_escaped_dot_segments_are_checked_where_the_request_goes(tmp_path):
    """KDE's page answers 302 to /products/%2e%2e/admin (synthetic). requests decodes the escaped dots and drops the segment as it
    sends, so the request would go to /admin, which the saved KDE robots.txt bars: the target is checked as /admin and refused
    after one request. On a real requests.Session whose transport records what it is handed (no socket), nothing but the URL
    asked goes out. robots.txt reads a path as a server resolves it, its dot segments removed, escaped or not."""
    sess = Session()
    sess.add(KDE_PRODUCT, 302, "<html><body>Moved</body></html>", Location="/products/%2e%2e/admin")
    sess.add("https://www.kdedirect.com/admin", 200, PAGE)
    f, pacer, _clock = kde(tmp_path / "fake", sess)
    with pytest.raises(RobotsDisallowed) as err:
        f.fetch(KDE_PRODUCT)
    assert str(err.value).startswith("https://www.kdedirect.com/admin: robots.txt disallows it for our user agent") and sess.urls() == [KDE_PRODUCT]
    assert pacer.state(KDE_HOST).requests == 1 and f.store.index(KDE_HOST) == []
    sent: list[str] = []

    class Recording(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):  # type: ignore[override]
            sent.append(request.url)
            r = requests.models.Response()
            r.url, r.request = request.url, request
            if request.url == KDE_PRODUCT:
                r.status_code, r._content = 302, b"moved"
                r.headers["Location"] = "/products/%2e%2e/admin"
            else:
                r.status_code, r._content = 200, PAGE.encode()
                r.headers["Content-Type"] = "text/html"
            return r

        def close(self) -> None:
            return None

    real = requests.Session()
    real.mount("https://", Recording())
    f, _pacer, _clock = kde(tmp_path / "real", real)
    with pytest.raises(RobotsDisallowed):
        f.fetch(KDE_PRODUCT)
    assert sent == [KDE_PRODUCT], "/admin never went on the wire"
    rc = f.robots
    for path in ("/products/../admin", "/products/%2e%2e/admin", "/products/%2E%2E/admin", "/products/./../admin", "/products/..%2fadmin", "/a/b/../../admin"):
        assert not rc.allowed("https://www.kdedirect.com" + path), path
    assert rc.allowed("https://www.kdedirect.com/products/./kde6213xf-108") and rc.allowed("https://www.kdedirect.com/pages/../products/kde6213xf-108")
    rc.load_text(DJI_HOST, fixture_text("dji.com", "robots.txt"))
    assert not rc.allowed("https://www.dji.com/mavic/%2e%2e/register") and not rc.allowed("https://www.dji.com/a/%2E%2E/wp-admin/x")


def test_an_escaped_slash_never_walks_a_request_out_of_a_disallowed_prefix(tmp_path):
    """robots.txt allows a URL only when every reading of its path is allowed, for the URL as written and for the URL as
    requests puts it on the wire: as the request names it (RFC 9309's form, only unreserved escapes decoded, dot segments kept)
    and the same resolved, decoded as written (every escape decoded, dot segments kept) and decoded then resolved.
    '/checkout%2F..%2Fproducts/x' stays under /checkout as sent, where requests keeps the escaped slash, so the saved KDE
    robots.txt bars it, as it bars a dot segment that walks out only once decoded, and an escaped slash that builds dot segments
    under a prefix only once decoded; '/pages%2Fa/../admin' goes out as '/admin' (requests resolves the dot segments of the path
    as written, where an escaped slash is no separator), and is barred too; each reading is the only one that bars one of the
    URLs. Each reading is also taken with runs of '/' merged, as nginx serves a path by default: '//checkout/x' is barred,
    '/products//x' allowed as /products/x is; and a '/./' or a trailing '..' that requests sends as written is barred where it
    resolves. Its language-picker trap (`Disallow: /*?*ls%3*ls%3*`) still matches the escaped query it names; a rule for a path
    outside US-ASCII allows it in either escape case, and a rule on a query matches its escaped form. On a real
    requests.Session whose transport records what it is handed (no socket), a 302 to that URL and the URLs asked directly are
    each refused before anything more goes out. The paths and the other files are synthetic."""
    rc = RobotsCache(None)
    rc.load_text(KDE_HOST, fixture_text("kdedirect.com", "robots.txt"))
    for path in ("/checkout%2F..%2Fproducts/x", "/admin%2F..%2Fproducts/x", "/account%2f..%2fpages/x", "/products/%2e%2e/admin", "/products/..%2fadmin",
                 "/products/kde6213xf-108?ls%3Den%3Fls%3Dfr"):
        assert not rc.allowed("https://www.kdedirect.com" + path), path
    assert rc.allowed(KDE_PRODUCT) and rc.allowed("https://www.kdedirect.com/products/./kde6213xf-108")
    rc.load_text("x.example", "User-agent: *\nDisallow: /\nAllow: /caf%C3%A9\nAllow: /thé\nAllow: /shop/\nDisallow: /*?SID=\n")
    assert rc.allowed("https://x.example/caf%C3%A9") and rc.allowed("https://x.example/caf%c3%a9") and not rc.allowed("https://x.example/cafe")
    assert rc.allowed("https://x.example/th%C3%A9") and rc.allowed("https://x.example/thé"), "a rule written in UTF-8 compares encoded"
    assert not rc.allowed("https://x.example/shop/a?SID%3D1") and not rc.allowed("https://x.example/shop/a?SID=1") and rc.allowed("https://x.example/shop/a?x=1")
    assert sent_path("https://www.kdedirect.com/checkout%2f..%2fproducts/x") == "/checkout%2F..%2Fproducts/x"
    assert sent_path("https://www.kdedirect.com/products/%2e%2e/admin?a=%3d") == "/products/../admin?a=%3D", "the dot segments the request names are kept"
    assert sent_path("https://x.example/thé") == "/th%C3%A9"
    assert served_path("https://www.kdedirect.com/products/..%2fadmin?a=%3d") == "/admin?a=="
    walked = "https://www.kdedirect.com/checkout%2F..%2Fproducts/x"
    sent: list[str] = []

    class Recording(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):  # type: ignore[override]
            sent.append(request.url)
            r = requests.models.Response()
            r.url, r.request = request.url, request
            r.status_code, r._content = (302, b"moved") if request.url == KDE_PRODUCT else (200, PAGE.encode())
            r.headers["Location" if request.url == KDE_PRODUCT else "Content-Type"] = "/checkout%2F..%2Fproducts/x" if request.url == KDE_PRODUCT else "text/html"
            return r

        def close(self) -> None:
            return None

    real = requests.Session()
    real.mount("https://", Recording())
    f, _pacer, _clock = kde(tmp_path, real)
    with pytest.raises(RobotsDisallowed, match=re.escape(f"{walked}: robots.txt disallows it for our user agent")):
        f.fetch(KDE_PRODUCT)
    with pytest.raises(RobotsDisallowed, match=re.escape(f"{walked}: robots.txt disallows it for our user agent")):
        f.fetch(walked)  # a sitemap's or a page's link to it
    assert sent == [KDE_PRODUCT] and f.store.index(KDE_HOST) == []
    # asked directly, a URL whose escaped dots requests decodes, and sends as dot segments, is checked as it goes out: under the
    # disallowed prefix it names (on the redirect route the Location is resolved before it is checked and sent)
    for path in ("/checkout/%2e%2e/products/x", "/admin/%2E%2E/products/x", "/account/.%2e/pages/x", "/4968205/%2e%2e/x", "/checkout/%2e./products/x"):
        with pytest.raises(RobotsDisallowed, match=re.escape(f"https://www.kdedirect.com{path}: robots.txt disallows it for our user agent")):
            f.fetch("https://www.kdedirect.com" + path)
        assert not rc.allowed("https://www.kdedirect.com" + path), path
    # requests resolves the dot segments of the path as written first, where an escaped slash is no separator, so a '..' after a
    # segment holding one takes the whole segment: each goes out under a disallowed prefix (/admin, /services/, /sf_private,
    # /cdn/wpm/*.js, /4968205/; /zz%2Fyy/%2e%2e/admin as /zz%2Fyy/../admin, which resolved is /admin) and is refused as it goes
    # out; and since it decodes only after, a '..' takes an escaped dot segment: /cdn/%2e%2e/../wpm/a.js goes out as
    # /cdn/wpm/a.js, though no reading of the URL as written is under a rule
    assert wire_url("https://www.kdedirect.com/pages%2Fa/../admin") == "https://www.kdedirect.com/admin"
    assert wire_url("https://www.kdedirect.com/zz%2Fyy/%2e%2e/admin") == "https://www.kdedirect.com/zz%2Fyy/../admin"
    assert wire_url("https://www.kdedirect.com/cdn/%2e%2e/../wpm/a.js") == "https://www.kdedirect.com/cdn/wpm/a.js"
    assert resolved_sent_path("https://www.kdedirect.com/zz%2fyy/../admin?a=%3d") == "/admin?a=%3D"
    for path in ("/pages%2Fa/../admin", "/products%2Fx/./../services/x", "/blogs%2Fnews/../sf_private", "/pages%2Fx/../cdn/wpm/a.js", "/pages%2Fx/../4968205/x",
                 "/zz%2Fyy/%2e%2e/admin", "/cdn/%2e%2e/../wpm/a.js"):
        with pytest.raises(RobotsDisallowed, match=re.escape(f"https://www.kdedirect.com{path}: robots.txt disallows it for our user agent")):
            f.fetch("https://www.kdedirect.com" + path)
        assert not rc.allowed("https://www.kdedirect.com" + path), path
    # an empty segment goes out as written, and a server that merges slashes (nginx by default) serves the merged path: '//checkout/x'
    # is /checkout/x, '/a//../checkout' merged then resolved is /checkout, '/%2F%2Fcheckout/x' decoded then merged too; and a
    # '/./' goes out as written, /admin resolved
    assert merge_slashes("//checkout//x") == "/checkout/x" and merge_slashes("/a//../checkout") == "/a/../checkout"
    for path in ("//checkout/x", "/a//../checkout", "/%2F%2Fcheckout/x", "/%2e/admin"):
        with pytest.raises(RobotsDisallowed, match=re.escape(f"https://www.kdedirect.com{path}: robots.txt disallows it for our user agent")):
            f.fetch("https://www.kdedirect.com" + path)
        assert not rc.allowed("https://www.kdedirect.com" + path), path
    assert sent == [KDE_PRODUCT], "nothing more went on the wire"
    assert rc.allowed("https://www.kdedirect.com/products//x") and rc.allowed("https://www.kdedirect.com/products/x"), "merged, it is /products/x, allowed"
    # the URL as written decides as well: requests would send /products/x, but the URL names /checkout
    assert wire_url("https://www.kdedirect.com/checkout/../products/x") == "https://www.kdedirect.com/products/x"
    assert not rc.allowed("https://www.kdedirect.com/checkout/../products/x")
    # as the request names it, dot segments kept, is the one reading under a rule that names an escape no decoded form keeps
    rc.load_text("sent.example", "User-agent: *\nDisallow: /ls%3\n")
    assert not rc.allowed("https://sent.example/ls%3D/%2e%2e/x"), "it goes out as /ls%3D/../x, under /ls%3"
    assert rc.allowed("https://sent.example/x") and rc.allowed("https://sent.example/ls=/x")
    rc.load_text(DJI_HOST, fixture_text("dji.com", "robots.txt"))
    rc.load_text("store.tmotor.com", fixture_text("store.tmotor.com", "robots.txt"))
    assert not rc.allowed("https://www.dji.com/wp-admin/%2e%2e/mavic") and not rc.allowed("https://store.tmotor.com/affiche.php/%2e%2e/x")
    # which rule decides: the longest in each form, an Allow winning a tie; a rule's sent form is measured in its own octets
    rc.load_text("tie.example", "User-agent: *\nDisallow: /shop\nAllow: /shop\n")
    rc.load_text("octets.example", "User-agent: *\nDisallow: /caf%C3%A9\nAllow: /caf*s-m\n")
    rc.load_text("tie-first.example", "User-agent: *\nAllow: /shop\nDisallow: /shop\n")
    assert rc.allowed("https://tie.example/shop") and rc.allowed("https://tie-first.example/shop"), "Allow wins a tie (RFC 9309), wherever it is written"
    assert not rc.allowed("https://octets.example/caf%C3%A9s-menu"), "the Disallow's ten octets beat the Allow's eight as the request names the path"
    # decoded as written: an escaped slash puts dot segments under the prefix (as sent it is not under /private/, resolved it is /public)
    rc.load_text("decodes.example", "User-agent: *\nDisallow: /private/\nDisallow: /caf%C3%A9/\n")
    assert decoded_path("https://decodes.example/private%2F..%2Fpublic?a=%3d") == "/private/../public?a=="
    assert not rc.allowed("https://decodes.example/private%2F..%2Fpublic"), "decoded, the path is /private/../public, under /private/"
    assert not rc.allowed("https://decodes.example/caf%C3%A9%2F..%2Fmenu"), "decoded, it is /café/../menu, under the rule decoded"
    assert rc.allowed("https://decodes.example/public") and rc.allowed("https://decodes.example/private")
    # a trailing '..' takes the segment before it: '/a/b/%2e%2e' goes out as /a/b/.., which is /a/, under Disallow: /a/
    rc.load_text("trail.example", "User-agent: *\nDisallow: /a/\nAllow: /a/b/\n")
    assert not rc.allowed("https://trail.example/a/b/%2e%2e") and rc.allowed("https://trail.example/a/b/x")
    # merged as the request names it: '//ls%3D/x' is /ls%3D/x, under a rule that names an escape no decoded form keeps; with its
    # dot segments kept ('//ls%3D/%2e%2e/x') or resolved after the merge ('/a//..//ls%3D', which unmerged resolves to /a//ls%3D)
    assert not rc.allowed("https://sent.example//ls%3D/x")
    assert not rc.allowed("https://sent.example//ls%3D/%2e%2e/x") and not rc.allowed("https://sent.example/a//..//ls%3D")
    # under a plain Disallow: /checkout (KDE's file bars '/*/checkout' too, which reads the unmerged paths as well): merged as
    # written, decoded then merged, merged then resolved, and decoded, merged and resolved; one empty segment inside an allowed
    # path stays allowed; and decoded and merged with its dot segments kept, under Disallow: /a/b
    rc.load_text("merge.example", "User-agent: *\nDisallow: /checkout\nDisallow: /a/b\n")
    for path in ("//checkout/x", "/%2F%2Fcheckout/x", "/a//../checkout", "/a/%2F%2e%2e/checkout", "/a/%2Fb/../c"):
        assert not rc.allowed("https://merge.example" + path), path
    assert rc.allowed("https://merge.example/products//x") and rc.allowed("https://merge.example/a/c")


class LocationRecording(requests.adapters.BaseAdapter):
    """A transport that records what it is handed (no socket): KDE_PRODUCT answers 302 to `location`, anything else 200."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[str] = []
        self.location = ""

    def send(self, request, **kwargs):  # type: ignore[override]
        self.sent.append(request.url)
        r = requests.models.Response()
        r.url, r.request = request.url, request
        moved = request.url == KDE_PRODUCT
        r.status_code, r._content = (302, b"moved") if moved else (200, PAGE.encode())
        r.headers["Location" if moved else "Content-Type"] = self.location if moved else "text/html"
        return r

    def close(self) -> None:
        return None


def test_a_wildcard_matches_a_decoded_newline_and_an_anchor_only_the_very_end(tmp_path):
    """RFC 9309's '*' matches any character: decoded, '/x%0A%2Fcheckout' is '/x\\n/checkout', under the saved KDE robots.txt's
    '/*/checkout' as '/x%2Fcheckout' is, and so are '/x%0A%2Fcart/' and '/x%0D%0A%2Fcheckouts/'. Each is refused asked directly
    and as a 302's Location, with nothing more on a real requests.Session whose transport records what it is handed. A final
    '$' anchors a rule at the very end of the path: 'Disallow: /a$' bars /a, not /a%0A, another path. Paths and rule synthetic."""
    transport = LocationRecording()
    real = requests.Session()
    real.mount("https://", transport)
    f, _pacer, _clock = kde(tmp_path, real)
    for path in ("/x%0A%2Fcheckout", "/x%0A%2Fcart/", "/x%0D%0A%2Fcheckouts/"):
        url = "https://www.kdedirect.com" + path
        transport.sent.clear()
        with pytest.raises(RobotsDisallowed, match=re.escape(f"{url}: robots.txt disallows it for our user agent")):
            f.fetch(url)
        assert transport.sent == [], path
        transport.location = path
        with pytest.raises(RobotsDisallowed, match=re.escape(f"{url}: robots.txt disallows it for our user agent")):
            f.fetch(KDE_PRODUCT)
        assert transport.sent == [KDE_PRODUCT], path
    assert f.store.index(KDE_HOST) == []
    f.robots.load_text("anchor.example", "User-agent: *\nDisallow: /a$\n")
    assert not f.robots.allowed("https://anchor.example/a") and f.robots.allowed("https://anchor.example/a%0A") and f.robots.allowed("https://anchor.example/ab")


def test_a_url_requests_would_send_to_another_host_is_never_requested(tmp_path):
    """A backslash in the authority: a URL parser, and with it the register, robots.txt and the pacer, reads
    'www.kdedirect.com\\x.kdedirect.com' as one host name (a subdomain of kdedirect.com's row), while requests ends the authority
    at the backslash and sends the request to www.kdedirect.com, the rest moved into its path (/../admin goes out as /admin), or
    to evil.example for 'evil.example\\.kdedirect.com'. A host requests spells otherwise (an IDN, sent as its xn-- name) is
    another host to the pacer too; a port that is no number cannot be sent at all, and an unclosed IPv6 bracket names no host.
    Each is refused before any other check: on the production wiring (the fetcher's own session and its own robots.txt reads,
    over a transport that records what it is handed, no socket) nothing goes out, robots.txt is not read and no host takes a
    turn. URLs synthetic."""
    s = settings_for(tmp_path)
    f = HttpFetcher(s, CaptureStore(s.raw_dir), register=Register())
    transport = LocationRecording()
    f.session.mount("https://", transport)
    f.session.mount("http://", transport)
    sends = "the host the register, robots.txt and the pacer read; not requested"
    for url, why in (("https://www.kdedirect.com\\x.kdedirect.com/../admin", f"requests sends it to www.kdedirect.com, not to www.kdedirect.com\\x.kdedirect.com, {sends}"),
                     ("https://www.kdedirect.com\\x.kdedirect.com/products/x/../../../checkout/x.pdf", "requests sends it to www.kdedirect.com, not to"),
                     ("https://evil.example\\.kdedirect.com/products/kde6213xf-108", f"requests sends it to evil.example, not to evil.example\\.kdedirect.com, {sends}"),
                     ("https://bücher.example/x", "requests sends it to xn--bcher-kva.example, not to bücher.example"),
                     ("https://www.kdedirect.com:443\\x/products/x", "its authority holds a backslash, where requests ends the authority and the checks do not"),
                     ("https://www.kdedirect.com:abc/x", "requests cannot send it (InvalidURL"),
                     ("https://[::1/x", "no host can be read from it")):
        with pytest.raises(UncheckableUrl, match=re.escape(f"{url}: {why}")):
            f.fetch(url)
    assert issubclass(UncheckableUrl, AccessDenied), "a job fails that one record and goes on"
    assert transport.sent == [] and f.store.index(KDE_HOST) == [] and not f.pacer.hosts


def test_a_location_that_cannot_be_read_is_not_followed_on_the_fetchers_own_session(tmp_path):
    """requests computes Response.next for every response, even when told not to follow redirects, and a Location it cannot
    read raises there, inside `get`, before `fetch` has the answer. The fetcher's own session (`FetcherSession`) yields nothing
    for it, so `fetch` reads the Location: a 302 to '//[', to 'http://[::1/sheet.pdf' (an unclosed IPv6 bracket) or to
    'https://www.kdedirect.com:abc/x' (a port that is no number) is a RedirectError that names it, the 302 logged and counted,
    and nothing more goes out, on a real transport that records what it is handed (no socket). Locations synthetic."""
    s = settings_for(tmp_path)
    rc = RobotsCache(None)
    rc.load_text(KDE_HOST, fixture_text("kdedirect.com", "robots.txt"))
    clock = FakeClock()
    pacer = Pacer(s, rc, clock=clock, sleep=clock.sleep, rng=random.Random(1))
    f = HttpFetcher(s, CaptureStore(s.raw_dir), pacer, rc, Register())
    assert isinstance(f.session, FetcherSession)
    transport = LocationRecording()
    f.session.mount("https://", transport)
    f.session.mount("http://", transport)
    for location in ("//[", "http://[::1/sheet.pdf", "https://www.kdedirect.com:abc/x"):
        transport.sent.clear()
        transport.location = location
        with pytest.raises(RedirectError, match=re.escape(f"{KDE_PRODUCT}: a redirect to {location}, which cannot be read as a URL")):
            f.fetch(KDE_PRODUCT)
        assert transport.sent == [KDE_PRODUCT] and f.log[-1]["url"] == KDE_PRODUCT and f.log[-1]["status"] == 302, location
    assert pacer.state(KDE_HOST).requests == 3 and f.store.index(KDE_HOST) == [], "one turn for each page asked, none for a Location"


def test_user_info_never_makes_a_host_of_its_own(tmp_path):
    """KDE's page answers 302 to https://a@www.kdedirect.com/pages/hop-1, which answers 302 to a b@ address (synthetic). Followed,
    the session would send credentials a server chose, and the user info would have named a host of its own for robots.txt,
    pacing, budgets and blocks: the target is refused before it is requested. The gate refuses such a URL however it comes (the
    URL asked, a browser navigation), before any turn; and a host is its host name whatever user info or port a URL writes."""
    a1, b2 = hop(1).replace("https://", "https://a@"), hop(2).replace("https://", "https://b@")
    sess = Session()
    sess.redirect(KDE_PRODUCT, a1)
    sess.redirect(a1, b2)
    sess.add(b2, 200, kde_page())
    f, pacer, clock = kde(tmp_path, sess)
    with pytest.raises(http.CredentialsInUrl) as err:
        f.fetch(KDE_PRODUCT)
    assert str(err.value) == (f"{a1}: the URL carries user info, credentials Rotorforge never sends; it was reached by a redirect from {KDE_PRODUCT} (HTTP 302) "
                              "and was not requested") and isinstance(err.value, AccessDenied)
    assert sess.urls() == [KDE_PRODUCT] and list(pacer.hosts) == [KDE_HOST] and pacer.state(KDE_HOST).requests == 1
    with pytest.raises(http.CredentialsInUrl, match=re.escape(f"{a1}: the URL carries user info")):
        f.gate(a1)
    with pytest.raises(http.CredentialsInUrl, match="the browser was sent on"):
        f.gate_next(b2, "the browser was sent on from the page to it, which was not requested")
    assert pacer.state(KDE_HOST).requests == 1, "no turn for a refused URL"
    assert host_of("https://a:b@WWW.KDEdirect.com:443/x") == KDE_HOST and capture_host("https://a@www.kdedirect.com:8443/x") == KDE_HOST
    assert Register().check("https://a@kdedirect.com:8443/x").host == "kdedirect.com" and host_key("https://a@www.kdedirect.com:443/x") == "kdedirect.com"
    assert host_key("WWW.KDEdirect.com:443") == "kdedirect.com", "a bare host with a port"
    with pytest.raises(http.CredentialsInUrl):  # refused for its user info before the register is asked, which has no row for the host
        f.gate("https://a@nowhere.example/x")
    f.gate("https://www.kdedirect.com:443/pages/hop-1")
    f.gate("https://WWW.KDEDIRECT.COM/pages/hop-2")
    lo, hi = f.settings.delay_range("manufacturer")
    assert list(pacer.hosts) == [KDE_HOST] and pacer.state(KDE_HOST).requests == 3 and len(clock.slept) == 2 and all(lo <= s <= hi for s in clock.slept)


# ---------------------------------------------------------------- the spec run: a refused hop fails one record, the run goes on
def test_a_refused_redirect_in_a_spec_run_fails_that_record_and_the_run_goes_on(tmp_path):
    sess = Session()
    sess.redirect(KDE_ESC, "/checkout")
    sess.add(CHECKOUT, 200, PAGE)
    for i in range(31):
        sess.redirect(hop(i), hop(i + 1))
    sess.redirect(KDE_CAN, hop(0))
    sess.add(KDE_PRODUCT, 200, kde_page())
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    fr = Frontier(rt.settings.frontier_dir, "kde")
    for u in (KDE_ESC, KDE_PRODUCT, KDE_CAN):
        fr.add(u, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
    fr.save()
    rep = jobs.refresh_specs("kde", rt=rt)
    assert (rep["fetched"], rep["failed"], rep["candidates"], rep["blocked"]) == (1, 2, 1, 0)
    assert CHECKOUT not in sess.urls() and hop(31) not in sess.urls()
    robots_error = next(e for e in rep["errors"] if e.startswith(CHECKOUT))
    assert f"{CHECKOUT} was reached by a redirect from {KDE_ESC} (HTTP 302) and was not requested" in robots_error
    assert any(e.startswith(f"{KDE_CAN}: more than 30 redirects") for e in rep["errors"])
    recs = Frontier(rt.settings.frontier_dir, "kde").records
    assert recs[KDE_ESC].failures == 1 and recs[KDE_ESC].note.startswith("RobotsDisallowed: ")
    assert recs[KDE_CAN].failures == 1 and recs[KDE_CAN].note.startswith("RedirectError: ") and recs[KDE_PRODUCT].status == "fetched"


def test_a_redirect_to_a_host_that_must_wait_fails_that_record_and_the_run_goes_on(tmp_path):
    """The ESC's page sends the client on to cdn.shopify.com, which is blocked for the day: that record fails with no request to
    the CDN, and the run goes on to the next KDE page, since www.kdedirect.com itself may be fetched. When the record's own host
    must wait, the run stops there as before and its records stay due."""

    def run(where: Path, blocked: str) -> tuple[dict, Session, Path]:
        sess = Session()
        sess.redirect(KDE_ESC, CDN)
        sess.add(CDN, 200, b"%PDF-1.4 synthetic", "application/pdf")
        sess.add(KDE_PRODUCT, 200, kde_page())
        rt = make_runtime(where, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
        rt.fetcher.pacer.block(blocked, "HTTP 403")
        fr = Frontier(rt.settings.frontier_dir, "kde")
        for u in (KDE_ESC, KDE_PRODUCT):  # due in this order
            fr.add(u, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
        fr.save()
        return jobs.refresh_specs("kde", rt=rt), sess, rt.settings.frontier_dir

    rep, sess, frontier_dir = run(tmp_path / "target", "cdn.shopify.com")
    assert (rep["fetched"], rep["failed"], rep["candidates"]) == (1, 1, 1) and sess.urls() == [KDE_ESC, KDE_PRODUCT]
    recs = Frontier(frontier_dir, "kde").records
    assert recs[KDE_ESC].failures == 1 and recs[KDE_ESC].note.startswith("HostBlocked: cdn.shopify.com is blocked for the day: HTTP 403")
    assert f"{CDN} was reached by a redirect from {KDE_ESC} (HTTP 302) and was not requested" in recs[KDE_ESC].note and recs[KDE_PRODUCT].status == "fetched"
    rep, sess, frontier_dir = run(tmp_path / "own", KDE_HOST)
    assert (rep["fetched"], rep["failed"]) == (0, 0) and sess.urls() == [] and rep["errors"][0].startswith(f"{KDE_HOST} is blocked for the day")
    assert all(r.failures == 0 and r.status == "discovered" for r in Frontier(frontier_dir, "kde").records.values()), "the records wait for the next run"


def test_a_redirected_pages_links_and_its_records_source_name_the_url_that_served_it(tmp_path):
    """A product page asked at an old address in another directory is served by /products/kde6213xf-108: its relative datasheet
    link is read against the page that served it, and the candidate's source names that page, with a note of the URL asked;
    the capture stays filed under the URL asked."""
    moved = "https://www.kdedirect.com/pages/old/kde6213xf-108"  # synthetic
    page = PAGE.replace("</main>", "<a href='files/KDE6213XF-108.pdf'>Datasheet</a></main>")  # synthetic: a relative link
    sess = Session()
    sess.redirect(moved, KDE_PRODUCT, 301)
    sess.add(KDE_PRODUCT, 200, page)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    fr = Frontier(rt.settings.frontier_dir, "kde")
    fr.add(moved, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
    fr.save()
    rep = jobs.refresh_specs("kde", rt=rt)
    assert (rep["fetched"], rep["linked"], rep["candidates"]) == (1, 1, 1)
    recs = Frontier(rt.settings.frontier_dir, "kde").records
    assert "https://www.kdedirect.com/products/files/KDE6213XF-108.pdf" in recs and "https://www.kdedirect.com/pages/old/files/KDE6213XF-108.pdf" not in recs
    data = json.loads(Path(rep["candidates_file"]).read_text())
    (comp,) = data["components"]
    assert [s["url"] for s in data["sources"]] == [KDE_PRODUCT] and data["sources"][0]["id"] == make_source(KDE_PRODUCT, "KDE Direct", PublisherClass.MANUFACTURER).id
    assert comp["datasheet_url"] == KDE_PRODUCT and comp["capture"]["url"] == moved
    assert f"Requested as {moved}; the request ended at {KDE_PRODUCT}, which served this content" in comp["notes"]


def test_attribute_redirect_moves_only_a_source_named_after_the_url_asked():
    """A record parsed from a redirected capture names the final URL as its source, the id derived from that URL, and notes the
    URL asked; a source the parser built for another page keeps its URL (the note still says where the request ended); a
    capture the URL asked served, whether or not its headers name that URL as the final one, changes nothing."""

    def capture(headers: dict[str, str]) -> Capture:
        return Capture("0" * 64, "/tmp/x.html", OLD, KDE_HOST, "2026-11-08T23:00:00+00:00", 200, "text/html", headers)

    def record(url: str) -> CandidateRecord:
        return CandidateRecord(category="motor", brand="KDE Direct", mpn="KDE6213XF-108", name="KDE Direct KDE6213XF-108",
                               source=make_source(url, "KDE Direct", PublisherClass.MANUFACTURER, title="KDE6213XF-108"))

    note = f"Requested as {OLD}; the request ended at {KDE_PRODUCT}, which served this content"
    moved = record(OLD)
    attribute_redirect(moved, capture({"x-final-url": KDE_PRODUCT}))
    assert moved.source is not None and (moved.source.url, moved.source.title, moved.notes) == (KDE_PRODUCT, "KDE6213XF-108", [note])
    assert moved.source.id == make_source(KDE_PRODUCT, "KDE Direct", PublisherClass.MANUFACTURER).id != make_source(OLD, "KDE Direct", PublisherClass.MANUFACTURER).id
    other = record("https://www.kdedirect.com/pages/catalogue")  # synthetic: a source the parser built for another page
    attribute_redirect(other, capture({"x-final-url": KDE_PRODUCT}))
    assert other.source is not None and (other.source.url, other.notes) == ("https://www.kdedirect.com/pages/catalogue", [note])
    same = record(OLD)
    attribute_redirect(same, capture({"x-final-url": OLD}))
    attribute_redirect(same, capture({}))
    assert same.source is not None and (same.source.url, same.notes) == (OLD, [])


class PictureAdapter(SourceAdapter):
    """A synthetic adapter whose `table_images` hook names one picture relative to the page it is given."""

    def table_images(self, html: str, url: str) -> list[str]:
        return [urljoin(url, "tables/thrust.png")]

    def parse_specs(self, cap, content, category, mpn, name=None, images=None):  # type: ignore[override]
        return super().parse_specs(cap, content, category, mpn, name)


def test_a_redirected_pages_table_pictures_are_read_against_the_page_that_served_it(tmp_path):
    moved = "https://www.kdedirect.com/pages/old/kde6213xf-108"  # synthetic
    picture = "https://www.kdedirect.com/products/tables/thrust.png"  # 'tables/thrust.png' read against the page that served it
    sess = Session()
    sess.redirect(moved, KDE_PRODUCT, 301)
    sess.add(KDE_PRODUCT, 200, PAGE)
    sess.add(picture, 200, b"\x89PNG synthetic", "image/png")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    register(PictureAdapter(name="kde_pictures_redirects", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", brand="KDE Direct",
                            product_url_patterns=(r"kdedirect\.com/products/",)))
    try:
        fr = Frontier(rt.settings.frontier_dir, "kde_pictures_redirects")
        fr.add(moved, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
        fr.save()
        rep = jobs.refresh_specs("kde_pictures_redirects", rt=rt)
    finally:
        REGISTRY.pop("kde_pictures_redirects", None)
    assert sess.urls() == [moved, KDE_PRODUCT, picture] and (rep["fetched"], rep["candidates"], rep["errors"]) == (1, 1, [])


class PictureKept(PictureAdapter):
    """PictureAdapter that keeps the saved pictures its parser was handed."""

    handed: list[list[str]] = []

    def parse_specs(self, cap, content, category, mpn, name=None, images=None):  # type: ignore[override]
        self.handed.append(list(images or []))
        return super().parse_specs(cap, content, category, mpn, name)


def test_a_table_picture_its_adapters_file_host_served_is_handed_to_the_parser(tmp_path):
    """KDE's table picture answers 302 to cdn.shopify.com (synthetic), the adapter's own file host under a register row of its
    own: that host speaks for KDE (`redirect_refusal` with the adapter's hosts and file hosts), so the picture it served is
    saved and handed to the parser, with no error."""
    picture, served = "https://www.kdedirect.com/products/tables/thrust.png", "https://cdn.shopify.com/s/files/1/0496/8205/thrust.png"  # synthetic
    sess = Session()
    sess.add(KDE_PRODUCT, 200, PAGE)
    sess.redirect(picture, served)
    sess.add(served, 200, b"\x89PNG synthetic", "image/png")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    PictureKept.handed = []
    register(PictureKept(name="kde_pictures_cdn", hosts=("kdedirect.com",), file_hosts=("cdn.shopify.com",), publisher="KDE Direct", kind="manufacturer",
                         brand="KDE Direct", product_url_patterns=(r"kdedirect\.com/products/",)))
    try:
        fr = Frontier(rt.settings.frontier_dir, "kde_pictures_cdn")
        fr.add(KDE_PRODUCT, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
        fr.save()
        rep = jobs.refresh_specs("kde_pictures_cdn", rt=rt)
    finally:
        REGISTRY.pop("kde_pictures_cdn", None)
    [row] = [r for r in rt.store.index(KDE_HOST) if r["url"] == picture]
    assert sess.urls() == [KDE_PRODUCT, picture, served] and rep["errors"] == [] and row["headers"]["x-final-url"] == served
    assert PictureKept.handed == [[row["path"]]], "the picture the file host served reached the parser"


class PictureNames(PictureAdapter):
    """PictureAdapter that keeps every picture its `table_images` hook named."""

    named: list[str] = []

    def table_images(self, html: str, url: str) -> list[str]:
        found = super().table_images(html, url)
        self.named.extend(found)
        return found


def test_reparse_reads_a_redirected_pages_table_pictures_against_the_page_that_served_it(tmp_path):
    """The reparse of the same redirected capture names the page's table picture where the spec run did: read against the page
    that served it (its x-final-url), never against the old address the capture is filed under. The record is held for the paid
    transcriber, and no request is made."""
    moved = "https://www.kdedirect.com/pages/old/kde6213xf-108"  # synthetic
    picture = "https://www.kdedirect.com/products/tables/thrust.png"  # 'tables/thrust.png' read against the page that served it
    sess = Session()
    sess.redirect(moved, KDE_PRODUCT, 301)
    sess.add(KDE_PRODUCT, 200, PAGE)
    sess.add(picture, 200, b"\x89PNG synthetic", "image/png")
    robots = {KDE_HOST: fixture_text("kdedirect.com", "robots.txt")}
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots)
    PictureNames.named = []
    register(PictureNames(name="kde_pictures_reparse", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", brand="KDE Direct",
                          product_url_patterns=(r"kdedirect\.com/products/",)))
    again = Session()
    try:
        fr = Frontier(rt.settings.frontier_dir, "kde_pictures_reparse")
        fr.add(moved, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
        fr.save()
        assert jobs.refresh_specs("kde_pictures_reparse", rt=rt)["candidates"] == 1 and PictureNames.named == [picture]
        rep = jobs.reparse("kde_pictures_reparse", rt=make_runtime(tmp_path, again, NOW, robots_texts=robots))
    finally:
        REGISTRY.pop("kde_pictures_reparse", None)
    assert PictureNames.named == [picture, picture], "the reparse read the picture where the page was served, as the spec run did"
    assert (rep["reparsed"], rep["candidates"], rep["held"], rep["errors"]) == (1, 0, [{"url": moved, "why": jobs.PICTURES_HELD.format(n=1)}], []) and again.calls == []


def test_discovery_reads_a_redirected_index_pages_links_against_the_page_that_served_it(tmp_path):
    """The index page moved to the site root: its relative product link is read there (as /products/...), never against the
    seed's directory, where it would name no product page; the entry is filed under the seed that found it."""
    seed, root = "https://www.kdedirect.com/pages/motors", "https://www.kdedirect.com/"  # synthetic
    sess = Session()
    sess.redirect(seed, root, 301)
    sess.add(root, 200, "<html><body><a href='products/kde6213xf-108'>KDE6213XF-108</a></body></html>")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    register(SourceAdapter(name="kde_index_redirects", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", brand="KDE Direct",
                           product_url_patterns=(r"kdedirect\.com/products/",), seeds=(seed,)))
    try:
        rep = jobs.discover("kde_index_redirects", rt=rt)
    finally:
        REGISTRY.pop("kde_index_redirects", None)
    recs = Frontier(rt.settings.frontier_dir, "kde_index_redirects").records
    assert (rep["errors"], rep["added"], list(recs)) == ([], 1, [KDE_PRODUCT]) and recs[KDE_PRODUCT].parent_url == seed


def test_a_browser_page_that_never_comes_back_fails_that_record_and_the_run_goes_on(tmp_path):
    """The driver's page-load timeout on one page (a guard's pacing waits run inside it) is a request without a response: that
    record fails on the frontier backoff with the reason, the pacer counts it for the host, and the next page is fetched. At
    SCRAPE_MAX_NETWORK_FAILURES in a row the host sits out the rest of the run, as on HTTP (SCR-039)."""
    exceptions = pytest.importorskip("selenium.common.exceptions")
    renderer = "timeout: Timed out receiving message from renderer: 59.990"

    class Stalls(FakeBrowser):
        def get(self, url, wait_for=None, scroll=True, timeout_s=45.0, gate=None):
            if url == KDE_ESC:
                self.visited.append(url)
                raise exceptions.TimeoutException(f"{renderer}\n  (Session info: chrome=140.0.0.0)", None, ["#0 0x5f3c chromedriver"])
            return super().get(url, wait_for, scroll, timeout_s, gate)

    def run(where: Path, **over) -> tuple[dict, jobs.Runtime]:
        rt = make_runtime(where, Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")}, **over)
        rt.browser = Stalls({KDE_PRODUCT: (kde_page().decode(), KDE_TITLE, 200)})
        fr = Frontier(rt.settings.frontier_dir, "kde_browser_redirects")
        for u in (KDE_ESC, KDE_PRODUCT):  # due in this order
            fr.add(u, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
        fr.save()
        return jobs.refresh_specs("kde_browser_redirects", rt=rt), rt

    register(SourceAdapter(name="kde_browser_redirects", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", route=AccessRoute.BROWSER,
                           brand="KDE Direct", product_url_patterns=(r"kdedirect\.com/products/",), wait_for="table", status="built", seeds=()))
    try:
        rep, rt = run(tmp_path / "goes-on")
        assert (rep["fetched"], rep["failed"], rep["candidates"], rep["blocked"]) == (1, 1, 1, 0) and rt.browser.visited == [KDE_ESC, KDE_PRODUCT]
        why = f"NetworkError: {KDE_ESC}: TimeoutException: {renderer} (the browser brought no page back)"
        recs = Frontier(rt.settings.frontier_dir, "kde_browser_redirects").records
        assert rep["errors"] == [why] and recs[KDE_ESC].note == why and recs[KDE_ESC].failures == 1 and recs[KDE_PRODUCT].status == "fetched"
        assert {"url": KDE_ESC, "status": None, "action": "network error", "route": "browser", "error": f"TimeoutException: {renderer}"} in rt.fetcher.log
        assert rt.fetcher.pacer.state(KDE_HOST).network_failures == 0 and rep["paused_hosts"] == {}, "the next page's response ended the run of failures"
        rep, rt = run(tmp_path / "sits-out", max_network_failures=1)
        assert (rep["fetched"], rep["failed"], rep["left_due"]) == (0, 1, 1) and rt.browser.visited == [KDE_ESC]
        assert rep["paused_hosts"][KDE_HOST].startswith("1 requests in a row got no response") and "sits out the rest of this run" in rep["errors"][0]
    finally:
        REGISTRY.pop("kde_browser_redirects", None)


# ---------------------------------------------------------------- the browser route
def test_the_browser_route_never_requests_a_navigation_the_checks_refuse(tmp_path):
    rt = make_runtime(tmp_path, Session(), NOW, robots_texts={DJI_HOST: fixture_text("dji.com", "robots.txt")},
                      register_path=register_with(tmp_path, "dji.com", override=OVERRIDE).path)
    rt.browser = FakeBrowser({REDIRECTED: (PAGE, "A page", 200)}, redirects={ASKED: REDIRECTED})
    with pytest.raises(RobotsDisallowed) as err:
        jobs.browser_fetch(rt, ASKED)
    assert rt.browser.visited == [ASKED], "the redirect target was never requested"
    assert str(err.value).startswith(f"{REDIRECTED}: robots.txt disallows it") and f"the browser was sent on from {ASKED} to {REDIRECTED}, which was not requested" in str(err.value)
    assert rt.store.index(DJI_HOST) == [] and rt.fetcher.pacer.state(DJI_HOST).requests == 1


def test_the_browser_route_paces_an_allowed_navigation_and_records_the_final_url(tmp_path):
    rt = make_runtime(tmp_path, Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    clock = FakeClock()
    rt.fetcher.pacer = Pacer(rt.settings, rt.fetcher.robots, clock=clock, sleep=clock.sleep, rng=random.Random(1))
    rt.browser = FakeBrowser({KDE_PRODUCT: (kde_page().decode(), KDE_TITLE, 200)}, redirects={OLD: KDE_PRODUCT})
    res = jobs.browser_fetch(rt, OLD)
    assert rt.browser.visited == [OLD, KDE_PRODUCT] and rt.fetcher.pacer.state(KDE_HOST).requests == 2 and len(clock.slept) == 1
    assert (res.url, res.final_url, res.headers["x-final-url"]) == (OLD, KDE_PRODUCT, KDE_PRODUCT)
    assert res.capture.url == OLD and res.capture.headers == {"x-rotorforge-route": "browser", "x-final-url": KDE_PRODUCT}
    assert rt.fetcher.log[-1]["final_url"] == KDE_PRODUCT


def test_a_capture_records_the_route_and_the_user_agent_its_request_carried(tmp_path, monkeypatch):
    """SCR-054: every capture's index line names the route its request went out on and the User-Agent it carried: Rotorforge's
    own on HTTP (the one `HttpFetcher` sends), the browser's own on the browser route (`navigator.userAgent`, which `UCSession`
    reads once per session); an index line written before the fields existed still loads, with neither."""
    sess = Session()
    sess.add(KDE_PRODUCT, 200, kde_page(), ETag='"v1"')
    f, _pacer, _clock = kde(tmp_path, sess)
    cap = f.fetch(KDE_PRODUCT).capture
    row = f.store.index(KDE_HOST)[-1]
    carried = [h["User-Agent"] for _u, h in sess.calls] == [f.settings.user_agent]
    recorded = cap is not None and cap.user_agent == row["user_agent"] == f.settings.user_agent
    assert cap is not None and cap.route == row["route"] == "http" and carried and recorded, "the capture names the agent the request carried"
    older = {k: v for k, v in row.items() if k not in ("route", "user_agent")}  # an index line from before SCR-054
    assert (Capture(**older).route, Capture(**older).user_agent) == (None, None)
    # the browser route, on the fake browser and on UCSession over a driver that answers navigator.userAgent
    rt = make_runtime(tmp_path / "fake", Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    rt.browser = FakeBrowser({KDE_PRODUCT: (kde_page().decode(), KDE_TITLE, 200)}, user_agent="Mozilla/5.0 (synthetic)")
    res = jobs.browser_fetch(rt, KDE_PRODUCT)
    assert res.capture is not None and (res.capture.route, res.capture.user_agent) == ("browser", "Mozilla/5.0 (synthetic)")
    assert [(r["route"], r["user_agent"]) for r in rt.store.index(KDE_HOST)] == [("browser", "Mozilla/5.0 (synthetic)")]
    pytest.importorskip("selenium")
    rt, driver = read_runtime(tmp_path, monkeypatch, "uc", FakeDriver)
    res = jobs.browser_fetch(rt, READ_AT, wait_for="main")
    assert res.capture is not None and (res.capture.route, res.capture.user_agent) == ("browser", FakeDriver.user_agent)


@pytest.mark.parametrize("status,outcome", [(404, "gone"), (410, "gone"), (403, "blocked"), (401, "blocked"), (429, "blocked"), (503, "failed")])
def test_the_browser_route_reads_the_pages_own_http_status(tmp_path, status, outcome):
    """SCR-055: a browser page carries its document's status: a 404 or 410 is gone with no capture kept; a 401, 403 or 429 is a
    block that stops the host; a 503 backs the host off and fails the record, with no capture kept; the response is logged with
    its status before anything is saved. The spec refresh reads them as it reads HTTP's."""
    adapter = SourceAdapter(name="kde_status_test", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", route=AccessRoute.BROWSER, brand="KDE Direct",
                            product_url_patterns=(r"kdedirect\.com/products/",), status="built", seeds=())
    register(adapter)
    try:
        rt = make_runtime(tmp_path, Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
        rt.browser = FakeBrowser({KDE_PRODUCT: ("<html><head><title>Not here</title></head><body><h1>Not here</h1><p>" + "word " * 300 + "</p></body></html>", "Not here", status)})
        fr = Frontier(rt.settings.frontier_dir, "kde_status_test")
        fr.add(KDE_PRODUCT, "product", meta={"category": "motor", "mpn": "KDE6213XF-108"})
        fr.save()
        rep = jobs.refresh_specs("kde_status_test", rt=rt)
        rec = Frontier(rt.settings.frontier_dir, "kde_status_test").records[KDE_PRODUCT]
        state = rt.fetcher.pacer.state(KDE_HOST)
        if outcome == "gone":
            assert rep["gone"] == 1 and rec.status == "gone" and rt.store.index(KDE_HOST) == []
            assert rt.fetcher.log[-1] == {"url": KDE_PRODUCT, "status": status, "action": "browser", "elapsed_s": 0.0}
        elif outcome == "blocked":
            assert rep["blocked"] == 1 and rec.status == "blocked" and state.blocked and state.blocked_reason == f"HTTP {status} in the browser"
        else:
            assert rep["failed"] == 1 and rec.failures == 1 and rt.store.index(KDE_HOST) == [] and state.paused_until is not None
    finally:
        REGISTRY.pop("kde_status_test", None)


def test_ucsession_reads_the_status_from_navigation_timing_and_a_page_without_one_is_not_kept(tmp_path, monkeypatch):
    """SCR-055: `UCSession` reads the document's status from Navigation Timing (`responseStatus`): a 404 there makes the page
    gone; a page whose entry gives none (an older Chrome, a script that fails) is not kept and fails as a request that failed,
    with no host charged, since a not-found page would read as content."""
    pytest.importorskip("selenium")

    class NotFound(FakeDriver):
        status = 404

    rt, _driver = read_runtime(tmp_path, monkeypatch, "404", NotFound)
    res = jobs.browser_fetch(rt, READ_AT, wait_for="main")
    assert res.status == 404 and res.capture is None and rt.store.index(KDE_HOST) == []

    class Untold(FakeDriver):
        status = 0  # what responseStatus gives when the browser cannot tell

    rt, _driver = read_runtime(tmp_path, monkeypatch, "untold", Untold)
    with pytest.raises(http.RequestFailed, match=re.escape(f"{READ_AT}: the browser gave no HTTP status for the page (Navigation Timing has none); nothing was kept")):
        jobs.browser_fetch(rt, READ_AT, wait_for="main")
    assert rt.store.index(KDE_HOST) == [] and rt.fetcher.log[-1]["action"] == "no status" and rt.fetcher.pacer.state(KDE_HOST).network_failures == 0

def test_a_session_that_does_not_hold_navigations_keeps_nothing_from_a_refused_final_url(tmp_path):
    """The final URL is checked again before anything is saved: a session that followed a redirect without asking keeps nothing."""

    class Unguarded(FakeBrowser):
        def get(self, url, wait_for=None, scroll=True, timeout_s=45.0, gate=None):
            return super().get(url, wait_for, scroll, timeout_s, None)

    rt = make_runtime(tmp_path, Session(), NOW, robots_texts={DJI_HOST: fixture_text("dji.com", "robots.txt")},
                      register_path=register_with(tmp_path, "dji.com", override=OVERRIDE).path)
    rt.browser = Unguarded({REDIRECTED: (PAGE, "A page", 200)}, redirects={ASKED: REDIRECTED})
    with pytest.raises(RobotsDisallowed, match=re.escape(f"the browser ended at {REDIRECTED} from {ASKED}; nothing it read was kept")):
        jobs.browser_fetch(rt, ASKED)
    assert rt.store.index(DJI_HOST) == [] and rt.fetcher.pacer.state(DJI_HOST).requests == 1, "the second check takes no turn"


def test_paginate_runs_the_checks_before_each_page_and_drives_no_real_session_without_them():
    first, second = "https://s.example/c", "https://s.example/c?page=2"
    pages = {first: (f"<a href='/products/a'>a</a><a class='next' href='{second}'>n</a>", "c", 200), second: ("<a href='/products/b'>b</a>", "c2", 200)}

    def next_page(html, url, i):
        return second if "class='next'" in html else None

    asked: list[str] = []
    fb = FakeBrowser(pages)
    assert discovery.paginate(first, fb, lambda u: "/products/" in u, next_page, gate=asked.append) == ["https://s.example/products/a", "https://s.example/products/b"]
    assert asked == [first, second]

    def refuse_second(url):
        if url == second:
            raise RobotsDisallowed(f"{url}: robots.txt disallows it for our user agent")

    fb2 = FakeBrowser(pages)
    with pytest.raises(RobotsDisallowed):
        discovery.paginate(first, fb2, lambda u: "/products/" in u, next_page, gate=refuse_second)
    assert fb2.visited == [first]

    class Network:
        name = "undetected-chromedriver"

        def get(self, *a, **k):
            raise AssertionError("never driven without the checks")

    with pytest.raises(ValueError, match="paginate drives undetected-chromedriver only through the fetcher's checks"):
        discovery.paginate(first, Network(), lambda u: True, next_page)  # type: ignore[arg-type]


def test_paginate_hands_its_gate_to_the_browser_for_the_pages_own_navigations(tmp_path):
    """A category page the checks allow sends the browser on to /checkout, which the saved KDE robots.txt bars (synthetic
    redirect): paginate checks the page itself and hands the same checks (`HttpFetcher.gate`) to the browser for every
    navigation after it, so /checkout is refused and never visited, and only the page asked took a turn."""
    seed = "https://www.kdedirect.com/collections/uas-motors"  # synthetic
    fb = FakeBrowser({CHECKOUT: (PAGE, "Checkout", 200)}, redirects={seed: CHECKOUT})
    f, pacer, _clock = kde(tmp_path, Session())
    with pytest.raises(RobotsDisallowed, match=re.escape(f"{CHECKOUT}: robots.txt disallows it for our user agent")):
        discovery.paginate(seed, fb, lambda u: "/products/" in u, lambda html, url, i: None, gate=f.gate)
    assert fb.visited == [seed] and pacer.state(KDE_HOST).requests == 1


# ---------------------------------------------------------------- the navigation guard on the page's DevTools
class FakeDevTools:
    """A DevTools connection, the page's or the browser's: messages queued for `recv`, every command kept in `sent`, the commands
    a guard waits for (Page.getFrameTree, Network.enable, Network.setBypassServiceWorker, Fetch.enable, Fetch.disable,
    Target.setAutoAttach) answered at once. `enabled` is whether Chrome holds the page's document requests: from its
    Fetch.enable reply to its Fetch.disable reply."""

    def __init__(self, main_frame: str = MAIN) -> None:
        self.inbox: queue.Queue[dict] = queue.Queue()
        self.sent: list[dict] = []
        self.main_frame = main_frame
        self.closed = False
        self.enabled = False
        self.lock = threading.Lock()

    def send(self, message: dict) -> None:
        with self.lock:
            self.sent.append(message)
        if message["method"] == "Page.getFrameTree":
            self.inbox.put({"id": message["id"], "result": {"frameTree": {"frame": {"id": self.main_frame}}}})
        elif message["method"] in ("Fetch.enable", "Fetch.disable", "Target.setAutoAttach", "Network.enable", "Network.setBypassServiceWorker"):
            if message["method"].startswith("Fetch."):
                self.enabled = message["method"] == "Fetch.enable"
            self.inbox.put({"id": message["id"], "result": {}})

    def open_page(self, target: str, url: str, opener: str = "TARGET-ID", kind: str = "page", waiting: bool = True) -> None:
        """Chrome's browser-level auto-attach reporting a target: a new one is held before its first request (`waiting`)."""
        info = {"targetId": target, "type": kind, "url": url, "attached": True, "openerId": opener}
        self.inbox.put({"method": "Target.attachedToTarget", "params": {"sessionId": f"S-{target}", "targetInfo": info, "waitingForDebugger": waiting}})

    def wait_for(self, method: str, wait_s: float = 5.0) -> None:
        deadline = time.monotonic() + wait_s
        while method not in self.methods():
            if time.monotonic() > deadline:
                raise AssertionError(f"{method} was never sent")
            time.sleep(0.005)

    def recv(self, timeout_s: float) -> dict | None:
        try:
            return self.inbox.get(timeout=max(timeout_s, 0.0))
        except queue.Empty:
            return None

    def close(self) -> None:
        self.closed = True

    def pause(self, rid: str, url: str, frame: str | None = None, redirected_from: str | None = None, kind: str = "Document",
              headers: dict[str, str] | None = None) -> dict:
        params = {"requestId": rid, "request": {"url": url, "method": "GET", "headers": dict(headers or {})}, "frameId": frame or self.main_frame,
                  "resourceType": kind}
        if redirected_from:
            params["redirectedRequestId"] = redirected_from
        msg = {"method": "Fetch.requestPaused", "params": params}
        self.inbox.put(msg)
        return msg

    def answers(self) -> dict[str, str]:
        with self.lock:
            return {m["params"]["requestId"]: m["method"] for m in self.sent if m["method"] in ("Fetch.continueRequest", "Fetch.failRequest")}

    def methods(self) -> list[str]:
        with self.lock:
            return [m["method"] for m in self.sent]

    def answer_to(self, rid: str, wait_s: float = 5.0) -> str:
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            if rid in (got := self.answers()):
                return got[rid]
            time.sleep(0.005)
        raise AssertionError(f"the guard never answered {rid}")


class HeldDevTools(FakeDevTools):
    """Chrome slow to turn interception on: the Fetch.enable reply, and the holding it confirms, wait for `release`."""

    def __init__(self) -> None:
        super().__init__()
        self.held: dict | None = None

    def send(self, message: dict) -> None:
        if message["method"] != "Fetch.enable":
            return super().send(message)
        with self.lock:
            self.sent.append(message)
        self.held = {"id": message["id"], "result": {}}

    def release(self) -> None:
        self.enabled = True
        self.inbox.put(self.held)


def devtools_on(monkeypatch, page: FakeDevTools, popups: FakeDevTools | None = None) -> FakeDevTools:
    """The session's DevTools connections: `page` for the driver's page (target TARGET-ID), `popups` (a new fake when None) for
    the browser; returns the browser's."""
    popups = popups or FakeDevTools()
    monkeypatch.setattr(browser, "page_devtools", lambda d, timeout_s=10.0: (page, "TARGET-ID"))
    monkeypatch.setattr(browser, "browser_devtools", lambda d, timeout_s=10.0: popups)
    return popups


def refuse(*urls: str, error: type[Exception] = RobotsDisallowed):
    """A gate that refuses `urls` (with `error`) and records every URL it is asked about."""
    asked: list[str] = []

    def gate(url: str) -> None:
        asked.append(url)
        if url in urls:
            raise error(f"{url}: robots.txt disallows it for our user agent") if error is RobotsDisallowed else error(f"{url}: refused by the pacer")

    gate.asked = asked  # type: ignore[attr-defined]
    return gate


def test_the_guard_lets_the_asked_document_through_and_holds_every_other_one():
    dt = FakeDevTools()
    gate = refuse(REDIRECTED)
    guard = NavigationGuard(dt, gate, ASKED, MAIN)
    guard.handle(dt.pause("1", ASKED))
    guard.handle(dt.pause("2", REDIRECTED, redirected_from="1"))
    guard.handle(dt.pause("3", "https://www.dji.com/elsewhere"))  # the page's script sends the main frame on: checked, and let through
    guard.handle({"method": "Network.requestWillBeSent", "params": {"requestId": "5"}})
    assert dt.answers() == {"1": "Fetch.continueRequest", "2": "Fetch.failRequest", "3": "Fetch.continueRequest"}
    assert all(m["params"]["errorReason"] == "BlockedByClient" for m in dt.sent if m["method"] == "Fetch.failRequest")
    assert gate.asked == [REDIRECTED, "https://www.dji.com/elsewhere"], "the URL asked was checked by the caller already"
    assert isinstance(guard.refusal, RobotsDisallowed) and str(guard.refusal).startswith(REDIRECTED), "a main-frame refusal stands in for the page"
    assert guard.passed == ["https://www.dji.com/elsewhere"] and guard.current == "https://www.dji.com/elsewhere" and guard.blocked_frames == []


def test_no_frames_document_is_ever_requested():
    """A cross-site frame runs in a process of its own, and the page's Fetch domain never sees the navigations it makes there
    (on Chromium 157 a frame from another host that sent itself on reached the server unheld). The page's domain does hold
    each frame's own first request, so every frame's document is failed there without the gate, whatever its host: no frame
    loads, so none can navigate itself, and the capture, the main document's DOM, holds no frame's content anyway."""
    dt = FakeDevTools()
    gate = refuse()
    guard = NavigationGuard(dt, gate, ASKED, MAIN)
    guard.handle(dt.pause("1", ASKED))
    child, same_site = "http://localhost:8000/child", "https://www.dji.com/terms-frame"  # synthetic: a frame of another site, one of the page's own
    guard.handle(dt.pause("2", child, frame="FRAME-2"))
    guard.handle(dt.pause("3", same_site, frame="FRAME-3"))
    guard.handle(dt.pause("4", ASKED, frame="FRAME-4"))  # a frame's document for the URL asked
    assert dt.answers() == {"1": "Fetch.continueRequest", "2": "Fetch.failRequest", "3": "Fetch.failRequest", "4": "Fetch.failRequest"}
    assert gate.asked == [] and guard.passed == [] and guard.refusal is None and guard.current == ASKED
    assert guard.blocked_frames == [(child, browser.FRAME_NOT_REQUESTED), (same_site, browser.FRAME_NOT_REQUESTED), (ASKED, browser.FRAME_NOT_REQUESTED)]


def test_the_guard_keeps_the_first_main_frame_refusal():
    """The redirect robots.txt bars is refused; then the main frame is sent on again, to a host without a register row (the page's
    script, or a refresh), and that is refused too. Both requests are failed, and the refusal that stands in for the page is the
    first, the one that stopped it."""
    dt = FakeDevTools()
    raised: list[Exception] = []

    def gate(url: str) -> None:
        raised.append(RobotsDisallowed(f"{url}: robots.txt disallows it for our user agent") if url == REDIRECTED else AccessDenied("elsewhere.example: no row in the access register"))
        raise raised[-1]

    guard = NavigationGuard(dt, gate, ASKED, MAIN)
    guard.handle(dt.pause("1", ASKED))
    guard.handle(dt.pause("2", REDIRECTED, redirected_from="1"))
    guard.handle(dt.pause("3", ELSEWHERE))
    assert dt.answers() == {"1": "Fetch.continueRequest", "2": "Fetch.failRequest", "3": "Fetch.failRequest"} and len(raised) == 2 and guard.blocked_frames == []
    assert guard.refusal is raised[0] and guard.stop() is raised[0], "the first refusal, not the last"


def test_a_second_request_for_the_asked_url_is_checked_like_any_other():
    dt = FakeDevTools()
    gate = refuse()
    guard = NavigationGuard(dt, gate, "https://Www.Example.com:443", MAIN)
    guard.handle(dt.pause("1", "https://www.example.com/"))  # Chrome's spelling of the URL asked
    guard.handle(dt.pause("2", "https://www.example.com/"))  # a reload by the page
    assert dt.answers() == {"1": "Fetch.continueRequest", "2": "Fetch.continueRequest"} and gate.asked == ["https://www.example.com/"]


def test_a_guard_kept_across_navigations_lets_only_the_announced_request_through_unchecked():
    """`expect(url)` is the caller's word that it checked `url`: the next main-frame request for it goes on without the gate,
    once; one not announced, a repeat, or one withdrawn with `expect(None)` is checked."""
    dt = FakeDevTools()
    gate = refuse()
    guard = NavigationGuard(dt, gate, None, MAIN)
    guard.handle(dt.pause("1", ASKED))
    guard.expect(ASKED)
    guard.handle(dt.pause("2", ASKED))
    guard.handle(dt.pause("3", ASKED))
    guard.expect(REDIRECTED)
    guard.expect(None)
    guard.handle(dt.pause("4", REDIRECTED))
    assert gate.asked == [ASKED, ASKED, REDIRECTED] and dt.answers() == dict.fromkeys("1234", "Fetch.continueRequest")


@pytest.mark.parametrize("a,b,same", [
    ("HTTPS://WWW.Example.com:443", "https://www.example.com/", True),
    ("https://a.example/x#part", "https://a.example/x", True),
    ("https://a.example/x?q=1", "https://a.example/x", False),
    ("http://a.example/", "https://a.example/", False),
    ("https://a.example:8443/", "https://a.example/", False),
])
def test_same_document(a, b, same):
    assert same_document(a, b) is same


@pytest.mark.parametrize("a,b,same", [
    ("https://a.example/x", "https://a.example:443/y", True),
    ("HTTPS://A.example/x", "https://a.example/y", True),
    ("https://a.example/x", "https://a.example:8443/x", False),
    ("http://a.example/x", "https://a.example/x", False),
    ("http://a.example:8080/x", "https://a.example:8080/x", False),
    ("https://a.example/x", "https://b.example/x", False),
])
def test_same_origin(a, b, same):
    """An origin is the scheme, the host and the port: in any case, and with the scheme's default port written or not."""
    assert same_origin(a, b) is same


def test_the_guard_reads_the_main_frame_and_holds_requests_before_any_navigation_until_it_is_stopped():
    dt = FakeDevTools(main_frame="FROM-THE-TREE")
    gate = refuse(REDIRECTED)
    guard = NavigationGuard(dt, gate, ASKED, "TARGET-ID").start()
    assert guard.main_frame == "FROM-THE-TREE" and dt.methods() == ["Page.getFrameTree", "Network.enable", "Network.setBypassServiceWorker", "Fetch.enable"]
    assert dt.sent[2]["params"] == {"bypass": True}
    assert dt.sent[3]["params"] == {"patterns": [{"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"},
                                                 {"urlPattern": "*", "resourceType": "Fetch", "requestStage": "Request"}]}
    dt.pause("1", ASKED)
    assert dt.answer_to("1") == "Fetch.continueRequest"
    dt.pause("2", REDIRECTED, redirected_from="1")
    assert dt.answer_to("2") == "Fetch.failRequest"
    dt.pause("3", "https://www.dji.com/after-the-page")  # still held after the page: answered on the way out
    refusal = guard.stop()
    assert isinstance(refusal, RobotsDisallowed) and dt.answers()["3"] == "Fetch.continueRequest" and dt.methods()[-1] == "Fetch.disable" and dt.closed


class RefusesBypass(FakeDevTools):
    """Chrome refusing to take the page's requests off service workers (synthetic error reply)."""

    def send(self, message: dict) -> None:
        if message["method"] != "Network.setBypassServiceWorker":
            return super().send(message)
        with self.lock:
            self.sent.append(message)
        self.inbox.put({"id": message["id"], "error": {"code": -32000, "message": "Not supported"}})


def test_the_guard_takes_the_pages_requests_off_service_workers_before_it_holds_them(tmp_path, monkeypatch):
    """A service worker a site installed in the persistent profile answers the page's navigations off the Fetch domain (on
    Chromium 157 a worker's redirect reached the server unheld), so the guard has Chrome bypass service workers, and waits for
    its reply, before it enables the domain: the bypass precedes Fetch.enable. When Chrome refuses it the guard does not start,
    the popup guard is stopped, and the session requests nothing."""
    dt = FakeDevTools()
    NavigationGuard(dt, refuse(), ASKED, MAIN).start().stop()
    methods = dt.methods()
    assert methods.index("Network.enable") < methods.index("Network.setBypassServiceWorker") < methods.index("Fetch.enable")
    popups = FakeDevTools()
    refused = RefusesBypass()
    with pytest.raises(RuntimeError, match=re.escape("DevTools Network.setBypassServiceWorker: {'code': -32000, 'message': 'Not supported'}")):
        NavigationGuard(refused, refuse(), ASKED, MAIN, PopupGuard(popups, "TARGET-ID")).start()
    assert "Fetch.enable" not in refused.methods() and popups.closed
    pytest.importorskip("selenium")
    refused = RefusesBypass()
    devtools_on(monkeypatch, refused)
    driver = FakeDriver(refused, {ASKED: PAGE})
    with pytest.raises(RedirectError, match="not requested: the browser follows redirects by itself"):
        uc_session(tmp_path, driver).get(ASKED, wait_for="main", scroll=False, gate=refuse())
    assert driver.visited == [] and driver.requested == []


def test_the_guard_fails_a_speculative_load_and_lets_the_pages_own_fetches_go():
    """A load the page only guesses at carries Sec-Purpose: a link prefetch (Chrome 157 sends it as a Fetch request, and refuses
    a Prefetch filter in Fetch.enable) or a speculation rule's prefetch or prerender. It is failed unsent and listed; the page's
    own fetch and XHR go on unchecked, and none of them asks the gate. The requests are synthetic."""
    dt = FakeDevTools()
    gate = refuse()
    guard = NavigationGuard(dt, gate, ASKED, MAIN)
    guard.handle(dt.pause("1", ASKED))
    prefetch, prerender, api = "https://www.dji.com/link-prefetch", "https://www.dji.com/spec-prerender", "https://www.dji.com/api/stock"
    guard.handle(dt.pause("2", prefetch, kind="Fetch", headers={"Sec-Purpose": "prefetch"}))
    guard.handle(dt.pause("3", api, kind="Fetch", headers={"Accept": "application/json"}))
    guard.handle(dt.pause("4", prerender, headers={"sec-purpose": "prefetch;prerender"}))
    assert dt.answers() == {"1": "Fetch.continueRequest", "2": "Fetch.failRequest", "3": "Fetch.continueRequest", "4": "Fetch.failRequest"}
    assert guard.speculative == [prefetch, prerender] and gate.asked == [] and guard.refusal is None


def test_the_browser_sessions_start_chrome_with_its_network_prediction_off(tmp_path, monkeypatch):
    """Chrome's network prediction (`net.network_prediction_options` = 2, read from the profile's Preferences) stops the prefetch
    and prerender a page's speculation rules ask for (Chromium 157): both sessions set it in the persistent profile before
    Chrome starts, keeping every other setting there, and a profile that cannot take it starts no Chrome. The browser modules
    are fakes that read the profile as Chrome would."""
    import sys
    import types

    seen: list[object] = []

    def prediction(profile: Path) -> object:
        return json.loads((profile / "Default" / "Preferences").read_text())["net"]["network_prediction_options"]

    class Driver:
        def set_page_load_timeout(self, s: int) -> None:
            return None

    def chrome(**kw):
        seen.append(prediction(Path(kw["user_data_dir"])))  # what Chrome finds as it starts
        return Driver()

    class ChromeOptions:
        def add_argument(self, a: str) -> None:
            return None

    s = settings_for(tmp_path)
    profile = Path(s.uc_profile_dir)
    (profile / "Default").mkdir(parents=True)
    (profile / "Default" / "Preferences").write_text(json.dumps({"profile": {"name": "KRC"}, "net": {"other": 1}}))  # synthetic settings
    monkeypatch.setitem(sys.modules, "undetected_chromedriver", types.SimpleNamespace(ChromeOptions=ChromeOptions, Chrome=chrome))
    UCSession(s)
    prefs = json.loads((profile / "Default" / "Preferences").read_text())
    assert seen == [2] and prefs == {"profile": {"name": "KRC"}, "net": {"other": 1, "network_prediction_options": 2}}
    (profile / "Default" / "Preferences").write_text("{not json")  # a file Chrome would reset
    monkeypatch.setitem(sys.modules, "seleniumbase", types.SimpleNamespace(Driver=lambda **kw: seen.append(prediction(Path(kw["user_data_dir"]))) or Driver()))
    browser.SeleniumBaseSession(s)
    assert seen == [2, 2]
    (profile / "Default" / "Preferences").unlink()
    (profile / "Default" / "Preferences").mkdir()  # a profile that cannot take the setting
    with pytest.raises(RuntimeError, match="network prediction could not be turned off"):
        UCSession(s)
    assert seen == [2, 2], "no Chrome was started"


def test_a_guard_that_loses_its_connection_vouches_for_nothing():
    class Broken(FakeDevTools):
        def recv(self, timeout_s: float) -> dict | None:
            if self.methods()[-1:] == ["Fetch.enable"] and self.inbox.empty():
                raise ConnectionResetError(104, "Connection reset by peer")
            return super().recv(timeout_s)

    dt = Broken()
    guard = NavigationGuard(dt, refuse(), ASKED, MAIN).start()
    refusal = guard.stop()
    assert isinstance(refusal, RedirectError) and str(refusal).startswith(f"{ASKED}: the navigation guard lost its DevTools connection (ConnectionResetError")
    assert "nothing it read is kept" in str(refusal) and dt.closed


def test_the_guard_holds_the_page_only_once_chrome_has_enabled_interception():
    """`start` returns only on Chrome's reply to Fetch.enable: before it, Chrome would send a navigation unheld. When no reply
    comes it raises, with the popup guard it had started stopped, and while the reply is late a request paused in the meantime
    still waits for the gate."""
    gate = refuse(REDIRECTED)
    popups = FakeDevTools()
    with pytest.raises(TimeoutError, match=re.escape("DevTools Fetch.enable: no reply within 0.2 s")):
        NavigationGuard(HeldDevTools(), gate, ASKED, MAIN, PopupGuard(popups, "TARGET-ID")).start(wait_s=0.2)
    assert [m["params"]["autoAttach"] for m in popups.sent if m["method"] == "Target.setAutoAttach"] == [True, False] and popups.closed
    dt = HeldDevTools()
    guard = NavigationGuard(dt, gate, ASKED, MAIN)
    starting = threading.Thread(target=guard.start, kwargs={"wait_s": 5.0})
    starting.start()
    dt.wait_for("Fetch.enable")
    dt.pause("1", REDIRECTED, redirected_from="0")
    assert dt.answer_to("1") == "Fetch.failRequest", "a request paused before the reply waited for the gate"
    starting.join(0.2)
    assert starting.is_alive(), "start has not returned: Chrome has not answered Fetch.enable"
    dt.release()
    starting.join(5.0)
    assert not starting.is_alive() and isinstance(guard.stop(), RobotsDisallowed)


def test_only_the_main_frames_own_request_for_the_asked_url_skips_the_gate():
    """The pass is the main frame's, for the request the caller announced. A frame's document for the same URL is never
    requested, and a redirect that lands on it before the announced request has come (the page's own script went elsewhere
    just before, and the server sent it back) waits for the gate, so a turn the pacer refuses keeps it unrequested; the
    announced request still goes on, once."""
    dt = FakeDevTools()
    gate = refuse(KDE_PRODUCT, error=BudgetExhausted)
    guard = NavigationGuard(dt, gate, KDE_PRODUCT, MAIN)
    guard.handle(dt.pause("1", KDE_PRODUCT, frame="FRAME-2"))  # a frame's document for the URL asked comes first
    guard.handle(dt.pause("2", KDE_PRODUCT))  # the main frame's own request
    assert dt.answers() == {"1": "Fetch.failRequest", "2": "Fetch.continueRequest"} and gate.asked == []
    assert guard.refusal is None and guard.blocked_frames == [(KDE_PRODUCT, browser.FRAME_NOT_REQUESTED)] and guard.current == KDE_PRODUCT
    dt = FakeDevTools()
    gate = refuse(KDE_PRODUCT, error=BudgetExhausted)
    guard = NavigationGuard(dt, gate, None, MAIN)
    guard.expect(KDE_PRODUCT)  # the caller has checked it and is about to go there
    guard.handle(dt.pause("1", OLD))  # the page's script went to an old address just before
    guard.handle(dt.pause("2", KDE_PRODUCT, redirected_from="1"))  # which the server sends on to the URL announced
    guard.handle(dt.pause("3", KDE_PRODUCT))  # the caller's own request
    assert dt.answers() == {"1": "Fetch.continueRequest", "2": "Fetch.failRequest", "3": "Fetch.continueRequest"}
    assert gate.asked == [OLD, KDE_PRODUCT] and isinstance(guard.refusal, BudgetExhausted)


def test_the_popup_guard_closes_every_other_page_before_it_loads():
    """Chrome's browser-level auto-attach reports each page: the guarded page is left alone, a window its script opened is closed
    while Chrome still holds it before its first request (it is never told to run), a page that was open already is closed the
    same way, a target that is not a page is ignored. A broken connection to the browser vouches for nothing: the page guard's
    refusal says so."""
    dt = FakeDevTools()
    popups = PopupGuard(dt, "target-id").start()
    assert dt.sent[1] == {"id": 2, "method": "Target.setAutoAttach", "params": {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True, "filter": [{"type": "page"}]}}
    dt.open_page("TARGET-ID", ASKED, opener="", waiting=False)  # the guarded page, attached as it is
    dt.open_page("TAB-0", KDE_PRODUCT, opener="", waiting=False)  # another page that was open already
    dt.open_page("SW-1", "https://www.dji.com/sw.js", kind="service_worker")
    dt.open_page("POPUP-1", REDIRECTED)  # a window the page's script opened, held before its first request
    deadline = time.monotonic() + 5.0
    while popups.closed != [KDE_PRODUCT, REDIRECTED] and time.monotonic() < deadline:
        time.sleep(0.005)
    popups.stop()
    assert [m["params"] for m in dt.sent if m["method"] == "Target.closeTarget"] == [{"targetId": "TAB-0"}, {"targetId": "POPUP-1"}]
    assert popups.closed == [KDE_PRODUCT, REDIRECTED]
    assert "Runtime.runIfWaitingForDebugger" not in dt.methods() and popups.refusal is None
    assert dt.sent[-2]["params"] == {"autoAttach": False, "waitForDebuggerOnStart": False, "flatten": True} and dt.methods()[-1] == "Fetch.disable" and dt.closed

    class Broken(FakeDevTools):
        def recv(self, timeout_s: float) -> dict | None:
            if self.methods()[-1:] == ["Target.setAutoAttach"] and self.inbox.empty():
                raise ConnectionResetError(104, "Connection reset by peer")
            return super().recv(timeout_s)

    refusal = NavigationGuard(FakeDevTools(), refuse(), ASKED, MAIN, PopupGuard(Broken(), "TARGET-ID")).start().stop()
    assert isinstance(refusal, RedirectError) and str(refusal).startswith("the popup guard lost its DevTools connection (ConnectionResetError")


def test_the_popup_guard_fails_a_prerender_the_browsers_own_fetch_domain_holds():
    """A `<link rel=prerender>` loads in a context of its own, which neither the page's Fetch domain nor the page auto-attach sees
    and which Chrome's network-prediction setting does not stop (on Chromium 157 it sent GET /checkout with Sec-Purpose:
    prefetch). The popup guard enables the browser's own Fetch domain for documents, waiting for Chrome's reply, before it turns
    the auto-attach on: a document held there whose Sec-Purpose names prefetch is failed unsent and listed; any other goes on to
    its own page's checks. Stopping turns the domain off. The paused requests are synthetic."""
    dt = FakeDevTools()
    popups = PopupGuard(dt, "TARGET-ID").start()
    assert dt.sent[0] == {"id": 1, "method": "Fetch.enable", "params": {"patterns": [{"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"}]}}
    assert dt.methods() == ["Fetch.enable", "Target.setAutoAttach"]
    dt.pause("p1", CHECKOUT, frame="PRERENDERED", headers={"Sec-Purpose": "prefetch"})
    dt.pause("p2", KDE_PRODUCT, frame="ANY-PAGE")
    assert dt.answer_to("p1") == "Fetch.failRequest" and dt.answer_to("p2") == "Fetch.continueRequest"
    popups.stop()
    assert popups.speculative == [CHECKOUT] and popups.closed == [] and dt.methods()[-1] == "Fetch.disable" and dt.closed
    assert all(m["params"]["errorReason"] == "BlockedByClient" for m in dt.sent if m["method"] == "Fetch.failRequest")


class RefusesBrowserFetch(FakeDevTools):
    """The browser's connection, where Chrome refuses Fetch.enable (synthetic error reply)."""

    def send(self, message: dict) -> None:
        if message["method"] != "Fetch.enable":
            return super().send(message)
        with self.lock:
            self.sent.append(message)
        self.inbox.put({"id": message["id"], "error": {"code": -32601, "message": "'Fetch.enable' wasn't found"}})


def test_a_guard_whose_browser_level_fetch_domain_is_refused_does_not_start(tmp_path, monkeypatch):
    """The popup guard waits for Chrome's reply to the browser's Fetch.enable: without that domain a `<link rel=prerender>` would
    go out unheld, so a refusal stops the guard before the page's own domain is set up, and the session requests nothing, with
    both connections closed."""
    browser_side, page_side = RefusesBrowserFetch(), FakeDevTools()
    with pytest.raises(RuntimeError, match=r"DevTools Fetch\.enable: .*-32601.*wasn't found"):
        NavigationGuard(page_side, refuse(), ASKED, MAIN, PopupGuard(browser_side, "TARGET-ID")).start(wait_s=1.0)
    assert page_side.methods() == ["Page.getFrameTree"] and browser_side.methods() == ["Fetch.enable"]
    pytest.importorskip("selenium")
    browser_side, page_side = RefusesBrowserFetch(), FakeDevTools()
    devtools_on(monkeypatch, page_side, browser_side)
    driver = FakeDriver(page_side, {ASKED: PAGE})
    with pytest.raises(RedirectError, match="not requested: the browser follows redirects by itself"):
        uc_session(tmp_path, driver).get(ASKED, wait_for="main", scroll=False, gate=refuse())
    assert driver.requested == [] and driver.visited == [] and page_side.closed and browser_side.closed


class ChromeNetError(Exception):
    """What chromedriver raises when a navigation fails at the network level."""


class FakeDriver:
    """Chrome as the guard sees it: `get(url)` pauses the document request on the DevTools fake and waits for the guard's answer,
    follows `redirects` the same way (each redirected request names the one before) and raises the net error of a failed one;
    about:blank is no network request. Before Chrome has confirmed that interception is on (`FakeDevTools.enabled`) a request
    goes out unheld. A request in `stalls` goes out and never answers: the driver raises the error the factory makes (its
    page-load timeout). A page in `opens` opens a window for the URL given as soon as its request has gone out: Chrome reports
    the new page on `popups`, the browser's connection, and the window waits there until the guard closes it. `requested` lists
    what went out."""

    def __init__(self, devtools: FakeDevTools, pages: dict[str, str], redirects: dict[str, str] | None = None, address: str | None = "127.0.0.1:9222") -> None:
        self.devtools, self.pages, self.redirects = devtools, pages, dict(redirects or {})
        self.capabilities = {"goog:chromeOptions": {"debuggerAddress": address}} if address else {}
        self.current_window_handle = "TARGET-ID"
        self.current_url = "about:blank"
        self.visited: list[str] = []
        self.requested: list[str] = []
        self.stalls: dict[str, Callable[[], BaseException]] = {}
        self.opens: dict[str, str] = {}
        self.popups: FakeDevTools | None = None
        self._ids = itertools.count(1)

    def get(self, url: str) -> None:
        self.visited.append(url)
        self.navigate(url)

    def navigate(self, url: str, raises: bool = True) -> None:
        """One navigation, each request held until the guard answers; a failed one leaves Chrome's error page and raises its net
        error for `get` (`raises=False`: a click that started the navigation has returned already)."""
        before: str | None = None
        while url != "about:blank":
            rid = f"r{next(self._ids)}"
            if self.devtools.enabled:
                self.devtools.pause(rid, url, redirected_from=before)
                if self.devtools.answer_to(rid) == "Fetch.failRequest":
                    self.current_url = url
                    if raises:
                        raise ChromeNetError("unknown error: net::ERR_BLOCKED_BY_CLIENT")
                    return
            self.requested.append(url)
            if url in self.stalls:
                self.current_url = url
                raise self.stalls[url]()
            if url in self.opens and self.popups is not None:
                self.popups.open_page(f"POPUP-{rid}", self.opens[url])
                self.popups.wait_for("Target.closeTarget")
            if url not in self.redirects:
                break
            before, url = rid, self.redirects[url]
        self.current_url = url

    @property
    def page_source(self) -> str:
        return self.pages.get(self.current_url, "<html><body>chrome error page</body></html>")

    @property
    def title(self) -> str:
        return "A page"

    def get_screenshot_as_png(self) -> bytes:
        return b"\x89PNG synthetic"

    status = 200  # what Navigation Timing's responseStatus gives for the page shown
    user_agent = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"  # synthetic

    def execute_script(self, script: str):
        if "readyState" in script:
            return "complete"
        if "responseStatus" in script:
            return self.status
        if "navigator.userAgent" in script:
            return self.user_agent
        return 0

    def find_element(self, by, value):
        return object()


def uc_session(tmp_path: Path, driver: FakeDriver) -> UCSession:
    sess = UCSession.__new__(UCSession)  # the session around a fake driver: no Chrome is started
    sess.driver, sess.settings = driver, settings_for(tmp_path)
    return sess


def test_ucsession_raises_the_refusal_in_place_of_the_page_and_never_requests_the_refused_hop(tmp_path, monkeypatch):
    pytest.importorskip("selenium")
    dt = FakeDevTools()
    driver = FakeDriver(dt, {REDIRECTED: PAGE}, {ASKED: REDIRECTED})
    devtools_on(monkeypatch, dt)
    f, pacer, _clock = dji(tmp_path, Session())
    with pytest.raises(RobotsDisallowed) as err:
        uc_session(tmp_path, driver).get(ASKED, wait_for="main", scroll=False, gate=lambda u: f.gate_next(u, f"the browser was sent on from {ASKED} to {u}"))
    assert isinstance(err.value.__cause__, ChromeNetError) and str(err.value).startswith(REDIRECTED)
    assert driver.requested == [ASKED] and driver.visited == [ASKED, "about:blank"], "the hop never went out; the page was left before the guard was lifted"
    assert dt.answers() == {"r1": "Fetch.continueRequest", "r2": "Fetch.failRequest"} and dt.methods()[-1] == "Fetch.disable" and dt.closed
    assert DJI_HOST not in pacer.hosts, "the refusal came before the hop's turn"


def test_a_navigation_refused_after_the_page_loaded_still_stands_in_for_the_page(tmp_path, monkeypatch):
    """The page loads, and while its DOM is read its script sends the main frame on to /ca/terms, which the saved dji.com
    robots.txt bars (synthetic). The navigation is failed unsent, and the page that did load is not returned: the refusal is
    raised in its place. The same when the guard loses its DevTools connection after the load: nothing the page read is kept."""
    pytest.importorskip("selenium")

    class LateScript(FakeDriver):
        @property
        def page_source(self) -> str:
            self.devtools.pause("late", REDIRECTED)
            assert self.devtools.answer_to("late") == "Fetch.failRequest"
            return super().page_source

    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = LateScript(dt, {ASKED: PAGE})
    f, _pacer, _clock = dji(tmp_path, Session())
    with pytest.raises(RobotsDisallowed) as err:
        uc_session(tmp_path, driver).get(ASKED, wait_for="main", scroll=False, gate=lambda u: f.gate_next(u, f"the browser was sent on from {ASKED} to {u}"))
    assert str(err.value).startswith(f"{REDIRECTED}: robots.txt disallows it") and driver.requested == [ASKED] and driver.visited == [ASKED, "about:blank"]

    class Breaks(FakeDevTools):
        """The page's DevTools connection, broken once the page has loaded."""

        broken = False

        def recv(self, timeout_s: float) -> dict | None:
            if self.broken:
                raise ConnectionResetError(104, "Connection reset by peer")
            return super().recv(timeout_s)

    class LostAfterLoad(FakeDriver):
        @property
        def page_source(self) -> str:
            self.devtools.broken = True  # type: ignore[attr-defined]
            deadline = time.monotonic() + 5.0  # the guard's thread has met the broken connection and said so
            while any(t.name == "navigation-guard" and t.is_alive() for t in threading.enumerate()) and time.monotonic() < deadline:
                time.sleep(0.005)
            return super().page_source

    dt = Breaks()
    devtools_on(monkeypatch, dt)
    driver = LostAfterLoad(dt, {ASKED: PAGE})
    with pytest.raises(RedirectError, match="the navigation guard lost its DevTools connection"):
        uc_session(tmp_path, driver).get(ASKED, wait_for="main", scroll=False, gate=lambda u: f.gate_next(u, "the browser was sent on"))
    assert driver.requested == [ASKED]


def test_a_page_that_moves_while_it_is_read_is_not_kept(tmp_path, monkeypatch):
    """The page's address and its document's token (`performance.timeOrigin`, which only a new document changes) are read
    before and after its DOM, title and screenshot. A new document committed in between, or another origin, may have made
    what was read another page's: the page is refused and nothing is saved. An address a script rewrites in the same document
    (history.replaceState: a collection keeping its scroll position in its query) is no navigation: the page is kept, named
    by the address it ended at; so is one that only gains a fragment. When the page cannot tell its document, an address
    that names another document is taken as a navigation. The addresses and tokens are synthetic."""
    pytest.importorskip("selenium")
    collection = "https://www.kdedirect.com/collections/uas-motors?page=6"  # synthetic
    rewritten = "https://www.kdedirect.com/collections/uas-motors"
    other = "https://www.kdedirect.com/products/kde2315xf-885"

    class Moves(FakeDriver):
        """Chrome whose page, while its DOM is read, shows `moves_to` and, when `new_document`, a new document's token."""

        moves_to, new_document, tells = rewritten, False, True
        token = 1763600000000.25

        @property
        def page_source(self) -> str:
            html = super().page_source
            self.current_url = self.moves_to
            if self.new_document:
                self.token += 1.0
            return html

        def execute_script(self, script: str):
            if "performance.timeOrigin" in script:
                if not self.tells:
                    raise RuntimeError("javascript error: performance is not defined")  # synthetic
                return self.token
            return super().execute_script(script)

    def read(label: str, moves_to: str, new_document: bool = False, tells: bool = True):
        rt = make_runtime(tmp_path / label, Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
        dt = FakeDevTools()
        devtools_on(monkeypatch, dt)
        driver = Moves(dt, {collection: PAGE})
        driver.moves_to, driver.new_document, driver.tells = moves_to, new_document, tells
        rt.browser = uc_session(tmp_path, driver)
        return rt, driver

    for label, moves_to, tells in (("rewritten", rewritten, True), ("fragment", collection + "#top", True), ("untold", collection + "#top", False)):
        rt, driver = read(label, moves_to, tells=tells)
        res = jobs.browser_fetch(rt, collection, wait_for="main")
        assert res.capture is not None and res.final_url == moves_to and len(rt.store.index(KDE_HOST)) == 1, label
        assert rt.store.index(KDE_HOST)[0]["headers"]["x-final-url"] == moves_to and driver.requested == [collection], label
    for label, moves_to, new_document, tells in (("new document", other, True, True), ("other origin", "https://kdedirect.com/collections/uas-motors", False, True),
                                                 ("untold move", rewritten, False, False)):
        rt, driver = read(label, moves_to, new_document, tells)
        with pytest.raises(RedirectError, match=re.escape(f"{collection}: the page moved from {collection} to {moves_to} while it was read")):
            jobs.browser_fetch(rt, collection, wait_for="main")
        assert rt.store.index(KDE_HOST) == [] and driver.requested == [collection], label


READ_AT = "https://www.kdedirect.com/collections/uas-motors"  # synthetic
READ_OTHER = "https://www.kdedirect.com/products/kde2315xf-885"


def read_runtime(tmp_path: Path, monkeypatch, label: str, driver_cls: type[FakeDriver]):
    """A runtime whose browser is `driver_cls` on the DevTools fake, showing PAGE at READ_AT and another product's at READ_OTHER."""
    rt = make_runtime(tmp_path / label, Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = driver_cls(dt, {READ_AT: PAGE, READ_OTHER: PAGE.replace("<main>", "<main>KDE2315XF-885 ")})
    rt.browser = uc_session(tmp_path, driver)
    return rt, driver


def test_a_new_document_during_the_screenshot_is_caught(tmp_path, monkeypatch):
    """The second reads of the address and the token come after the screenshot as well as after the DOM: a document that commits
    while the screenshot is taken (another product, synthetic) refuses the page, and nothing is saved."""
    pytest.importorskip("selenium")

    class ShotMoves(FakeDriver):
        token = 1.0

        def get_screenshot_as_png(self) -> bytes:
            self.current_url, self.token = READ_OTHER, 2.0
            return super().get_screenshot_as_png()

        def execute_script(self, script: str):
            return self.token if "performance.timeOrigin" in script else super().execute_script(script)

    rt, _driver = read_runtime(tmp_path, monkeypatch, "shot", ShotMoves)
    with pytest.raises(RedirectError, match=re.escape(f"{READ_AT}: the page moved from {READ_AT} to {READ_OTHER} while it was read")):
        jobs.browser_fetch(rt, READ_AT, wait_for="main")
    assert rt.store.index(KDE_HOST) == []


def test_one_untold_token_falls_back_to_the_addresses(tmp_path, monkeypatch):
    """A page whose first token read fails and whose second answers cannot tell whether its document changed: the addresses
    decide, and two that name the same document keep the page."""
    pytest.importorskip("selenium")

    class OneUntold(FakeDriver):
        calls = 0

        def execute_script(self, script: str):
            if "performance.timeOrigin" in script:
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("javascript error: synthetic")
                return 5.0
            return super().execute_script(script)

    rt, _driver = read_runtime(tmp_path, monkeypatch, "one", OneUntold)
    res = jobs.browser_fetch(rt, READ_AT, wait_for="main")
    assert res.capture is not None and len(rt.store.index(KDE_HOST)) == 1


@pytest.mark.parametrize("during", ["dom", "screenshot"])
def test_a_page_that_leaves_and_comes_back_while_it_is_read_is_not_kept(tmp_path, monkeypatch, during):
    """While its DOM is read, or its screenshot taken, the page's script sends the main frame to another product, which the
    checks pass, and what is read then is that page's; then it goes back, and Chrome restores the first page from its
    back/forward cache: the same document, so the same `performance.timeOrigin`, at the same address. The guard's count of the
    main-frame navigations it let through, read with the address and the token, tells: the page is refused and nothing is
    saved. Addresses synthetic."""
    pytest.importorskip("selenium")

    class LeavesAndComesBack(FakeDriver):
        def away(self) -> None:
            self.devtools.pause("away", READ_OTHER)
            assert self.devtools.answer_to("away") == "Fetch.continueRequest", "the checks passed it"
            self.requested.append(READ_OTHER)  # then history.back(): the first page from the cache, with no request

        @property
        def page_source(self) -> str:
            if during == "dom":
                self.away()
                return self.pages[READ_OTHER]
            return super().page_source

        def get_screenshot_as_png(self) -> bytes:
            if during == "screenshot":
                self.away()
            return super().get_screenshot_as_png()

        def execute_script(self, script: str):
            return 1763600000000.25 if "performance.timeOrigin" in script else super().execute_script(script)

    rt, driver = read_runtime(tmp_path, monkeypatch, during, LeavesAndComesBack)
    with pytest.raises(RedirectError, match=re.escape(f"{READ_AT}: the page navigated to {READ_OTHER} and shows {READ_AT} again while it was read")):
        jobs.browser_fetch(rt, READ_AT, wait_for="main")
    assert rt.store.index(KDE_HOST) == [] and driver.requested == [READ_AT, READ_OTHER]


def test_ucsession_passes_an_allowed_redirect_after_its_turn_and_returns_the_final_url(tmp_path, monkeypatch):
    pytest.importorskip("selenium")
    dt = FakeDevTools()
    driver = FakeDriver(dt, {KDE_PRODUCT: PAGE}, {OLD: KDE_PRODUCT})
    devtools_on(monkeypatch, dt)
    f, pacer, _clock = kde(tmp_path, Session())
    page = uc_session(tmp_path, driver).get(OLD, wait_for="main", scroll=False, gate=lambda u: f.gate_next(u, "via the browser"))
    assert isinstance(page, PageCapture) and (page.url, page.final_url, page.html) == (OLD, KDE_PRODUCT, PAGE)
    assert driver.requested == [OLD, KDE_PRODUCT] and driver.visited == [OLD, "about:blank"] and pacer.state(KDE_HOST).requests == 1
    assert dt.answers() == {"r1": "Fetch.continueRequest", "r2": "Fetch.continueRequest"} and dt.closed


def test_without_its_pages_devtools_the_browser_requests_nothing(tmp_path):
    driver = FakeDriver(FakeDevTools(), {ASKED: PAGE}, address=None)
    with pytest.raises(RedirectError, match=re.escape(f"{ASKED}: not requested: the browser follows redirects by itself")) as err:
        uc_session(tmp_path, driver).get(ASKED, gate=lambda u: None)
    assert driver.visited == [] and "names no DevTools address" in str(err.value)


def test_page_devtools_finds_the_drivers_page_on_chromes_own_port(monkeypatch):
    listed: list[str] = []
    targets = [{"id": "AAA", "type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/AAA"},
               {"id": "BBB", "type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/BBB"},
               {"id": "CCC", "type": "service_worker", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/CCC"}]

    def urlopen(url, timeout=None):
        listed.append(url)
        return io.BytesIO(json.dumps(targets).encode())

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    monkeypatch.setattr(browser, "WebSocketDevTools", lambda ws_url, timeout_s=10.0: ws_url)
    driver = FakeDriver(FakeDevTools(), {})
    driver.current_window_handle = "CDwindow-bbb"
    assert page_devtools(driver) == ("ws://127.0.0.1:9222/devtools/page/BBB", "BBB") and listed == ["http://127.0.0.1:9222/json/list"]
    driver.current_window_handle = "ZZZ"
    with pytest.raises(RuntimeError, match=re.escape("no page among the 2 at 127.0.0.1:9222 is the window ZZZ")):
        page_devtools(driver)
    targets[:] = targets[:1]
    assert page_devtools(driver) == ("ws://127.0.0.1:9222/devtools/page/AAA", "AAA"), "the only page is the driver's"


def test_browser_devtools_connects_to_the_browser_on_chromes_own_port(monkeypatch):
    listed: list[str] = []

    def urlopen(url, timeout=None):
        listed.append(url)
        return io.BytesIO(json.dumps({"Browser": "Chrome/140.0.0.0", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/XYZ"}).encode())

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    monkeypatch.setattr(browser, "WebSocketDevTools", lambda ws_url, timeout_s=10.0: ws_url)
    assert browser_devtools(FakeDriver(FakeDevTools(), {})) == "ws://127.0.0.1:9222/devtools/browser/XYZ" and listed == ["http://127.0.0.1:9222/json/version"]


def test_the_browser_navigates_only_once_chrome_has_enabled_interception(tmp_path, monkeypatch):
    """The session asks for the page only after Chrome has confirmed that it holds document requests: while the Fetch.enable
    reply is late nothing is navigated, and once it comes the refused redirect is held and never requested."""
    pytest.importorskip("selenium")
    dt = HeldDevTools()
    devtools_on(monkeypatch, dt)
    driver = FakeDriver(dt, {REDIRECTED: PAGE}, {ASKED: REDIRECTED})
    f, _pacer, _clock = dji(tmp_path, Session())
    raised: list[BaseException] = []

    def load() -> None:
        try:
            uc_session(tmp_path, driver).get(ASKED, wait_for="main", scroll=False, gate=lambda u: f.gate_next(u, "via the browser"))
        except BaseException as e:
            raised.append(e)

    loading = threading.Thread(target=load)
    loading.start()
    dt.wait_for("Fetch.enable")
    loading.join(0.3)
    assert loading.is_alive() and driver.visited == [], "no navigation before Chrome confirmed that interception is on"
    dt.release()
    loading.join(5.0)
    assert not loading.is_alive() and len(raised) == 1 and isinstance(raised[0], RobotsDisallowed) and driver.requested == [ASKED]


def test_the_browser_closes_a_window_the_page_opens_and_requests_nothing_without_the_browsers_devtools(tmp_path, monkeypatch):
    """The page's script opens a window as it loads: the popup guard, on the browser's own connection from before the first
    navigation, closes it while Chrome holds it, and the page is read as usual. When the browser's connection cannot be made,
    nothing is requested and the page's connection is closed."""
    pytest.importorskip("selenium")
    dt = FakeDevTools()
    popups = devtools_on(monkeypatch, dt)
    driver = FakeDriver(dt, {KDE_PRODUCT: PAGE})
    driver.opens, driver.popups = {KDE_PRODUCT: REDIRECTED}, popups
    f, _pacer, _clock = kde(tmp_path, Session())
    page = uc_session(tmp_path, driver).get(KDE_PRODUCT, wait_for="main", scroll=False, gate=lambda u: f.gate_next(u, "via the browser"))
    assert (page.final_url, page.html, driver.requested) == (KDE_PRODUCT, PAGE, [KDE_PRODUCT])
    assert popups.methods() == ["Fetch.enable", "Target.setAutoAttach", "Target.closeTarget", "Target.setAutoAttach", "Fetch.disable"]
    assert popups.sent[2]["params"] == {"targetId": "POPUP-r1"} and popups.sent[1]["params"]["waitForDebuggerOnStart"] is True
    assert popups.sent[-2]["params"]["autoAttach"] is False and popups.closed

    def unreachable(driver, timeout_s=10.0):
        raise ConnectionRefusedError(111, "Connection refused")

    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    monkeypatch.setattr(browser, "browser_devtools", unreachable)
    driver = FakeDriver(dt, {KDE_PRODUCT: PAGE})
    with pytest.raises(RedirectError, match=re.escape(f"{KDE_PRODUCT}: not requested: the browser follows redirects by itself")):
        uc_session(tmp_path, driver).get(KDE_PRODUCT, wait_for="main", scroll=False, gate=lambda u: None)
    assert driver.visited == [] and dt.closed and "Fetch.enable" not in dt.methods()


# ---------------------------------------------------------------- the browser route through the UC session: each host accounted where it answered
def test_a_block_page_reached_in_the_browser_stops_the_host_that_served_it(tmp_path, monkeypatch):
    """The browser twin of the HTTP test: KDE sends the browser on to cdn.shopify.com, which serves a challenge. The block falls
    on cdn.shopify.com, and www.kdedirect.com, which answered the redirect, is fetched next as before. The same through the UC
    session, whose block names the page where the browser ended."""
    pytest.importorskip("selenium")
    rt = make_runtime(tmp_path / "fake", Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    rt.browser = FakeBrowser({CDN: (CHALLENGE, "Just a moment...", 200), KDE_PRODUCT: (kde_page().decode(), KDE_TITLE, 200)}, redirects={OLD: CDN})
    with pytest.raises(Blocked, match=re.escape(f"{OLD}: challenge interstitial at {CDN}")) as err:
        jobs.browser_fetch(rt, OLD)
    assert err.value.url == CDN and rt.fetcher.pacer.state("cdn.shopify.com").blocked and not rt.fetcher.pacer.state(KDE_HOST).blocked
    assert jobs.browser_fetch(rt, KDE_PRODUCT).final_url == KDE_PRODUCT, "the host that answered the redirect is fetched as before"
    with pytest.raises(HostBlocked):
        jobs.browser_fetch(rt, CDN)  # the host that served the challenge waits for a human
    rt = make_runtime(tmp_path / "uc", Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = FakeDriver(dt, {CDN: CHALLENGE}, {OLD: CDN})
    rt.browser = uc_session(tmp_path, driver)
    with pytest.raises(Blocked, match=re.escape(f"{OLD}: challenge interstitial at {CDN}")) as err:
        jobs.browser_fetch(rt, OLD, wait_for="main")
    assert err.value.url == CDN and driver.requested == [OLD, CDN]
    assert rt.fetcher.pacer.state("cdn.shopify.com").blocked and not rt.fetcher.pacer.state(KDE_HOST).blocked


def test_a_browser_page_that_never_came_back_counts_for_the_host_whose_request_was_out_unless_the_pacer_held_it(tmp_path, monkeypatch):
    """Through the UC session, the pacer on a fake clock. KDE sends the browser on to cdn.shopify.com, whose request never
    answers: the driver's page-load timeout counts for cdn.shopify.com, not for the host that answered the redirect. A KDE page
    sent on within KDE waits for its turn inside the page-load timeout before its request goes out: when that page never comes
    back, Rotorforge's own wait is part of the timeout, so the record fails and no host is counted. A page that came back is a
    response from the host asked and from the host where it ended, which ends each one's run of failures."""
    exceptions = pytest.importorskip("selenium.common.exceptions")
    renderer = "timeout: Timed out receiving message from renderer: 59.990"
    stalled = "https://cdn.shopify.com/s/files/1/stalls.html"  # synthetic
    rt = make_runtime(tmp_path, Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    clock = FakeClock()
    pacer = rt.fetcher.pacer = Pacer(rt.settings, rt.fetcher.robots, clock=clock, sleep=clock.sleep, rng=random.Random(1))
    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = FakeDriver(dt, {CDN: PAGE}, {hop(1): stalled, hop(2): KDE_PRODUCT, hop(3): CDN})
    driver.stalls = dict.fromkeys((stalled, KDE_PRODUCT), lambda: exceptions.TimeoutException(f"{renderer}\n  (Session info: chrome=140.0.0.0)"))
    rt.browser = uc_session(tmp_path, driver)

    with pytest.raises(NetworkError) as err:
        jobs.browser_fetch(rt, hop(1), wait_for="main")
    assert str(err.value) == f"{hop(1)}: TimeoutException: {renderer} at {stalled} (the browser brought no page back)" and err.value.host == "cdn.shopify.com"
    assert (pacer.state("cdn.shopify.com").network_failures, pacer.state(KDE_HOST).network_failures, clock.slept) == (1, 0, [])
    assert rt.fetcher.log[-1] == {"url": hop(1), "status": None, "route": "browser", "error": f"TimeoutException: {renderer}", "at": stalled, "action": "network error"}

    with pytest.raises(NetworkError) as err:
        jobs.browser_fetch(rt, hop(2), wait_for="main")
    turn = clock.slept[-1]  # the redirect's turn on KDE, inside the page-load timeout; the first wait was hop 2's own, before the browser
    assert len(clock.slept) == 2 and err.value.paused is None and pacer.state(KDE_HOST).network_failures == 0
    assert str(err.value) == (f"{hop(2)}: TimeoutException: {renderer} at {KDE_PRODUCT} (the browser brought no page back after the guard held its navigations "
                              f"inside the page-load timeout: {turn:.1f} s of pacing waits; {KDE_HOST} is not counted for it)")
    assert rt.fetcher.log[-1] == {"url": hop(2), "status": None, "route": "browser", "error": f"TimeoutException: {renderer}", "at": KDE_PRODUCT,
                                  "action": "held by the guard", "held_s": round(turn, 3), "holding": False}

    pacer.state(KDE_HOST).network_failures = 2  # two KDE pages went unanswered earlier in the run
    assert jobs.browser_fetch(rt, hop(3), wait_for="main").final_url == CDN
    assert (pacer.state("cdn.shopify.com").network_failures, pacer.state(KDE_HOST).network_failures) == (0, 0), "both hosts answered"
    assert driver.requested == [hop(1), stalled, hop(2), KDE_PRODUCT, hop(3), CDN]


def test_a_browser_timeout_while_the_guard_still_holds_a_navigation_counts_for_no_host(tmp_path, monkeypatch):
    """The page-load timeout runs out while the guard is still holding KDE's redirect for its checks (cdn.shopify.com's
    robots.txt is being read): that request was with Rotorforge, not out at a host, so neither host is counted and the record
    fails with the reason."""
    exceptions = pytest.importorskip("selenium.common.exceptions")
    renderer = "timeout: Timed out receiving message from renderer: 59.990"
    checking, lifted = threading.Event(), threading.Event()

    class SlowRobots(RobotsCache):
        def allowed(self, url: str) -> bool:
            if url == CDN:
                checking.set()  # the read of cdn.shopify.com's robots.txt has begun
                lifted.wait(5.0)
            return super().allowed(url)

    class GivesUp(FakeDriver):
        """chromedriver whose page-load timeout runs out while the guard holds the redirect; leaving for about:blank ends the read."""

        def get(self, url: str) -> None:
            self.visited.append(url)
            if url == "about:blank":
                lifted.set()
                return
            self.devtools.pause("r1", url)
            assert self.devtools.answer_to("r1") == "Fetch.continueRequest"
            self.requested.append(url)
            self.devtools.pause("r2", CDN, redirected_from="r1")
            checking.wait(5.0)
            raise exceptions.TimeoutException(renderer)

    rt = make_runtime(tmp_path, Session(), NOW)
    robots = SlowRobots(None)
    robots.load_text(KDE_HOST, fixture_text("kdedirect.com", "robots.txt"))
    rt.fetcher.robots = rt.fetcher.pacer.robots = robots
    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = GivesUp(dt, {})
    rt.browser = uc_session(tmp_path, driver)
    with pytest.raises(NetworkError) as err:
        jobs.browser_fetch(rt, OLD, wait_for="main")
    assert str(err.value) == (f"{OLD}: TimeoutException: {renderer} (the browser brought no page back after the guard held its navigations inside the "
                              f"page-load timeout: a navigation still held for its checks when the time ran out; {KDE_HOST} is not counted for it)")
    pacer = rt.fetcher.pacer
    assert err.value.paused is None and (pacer.state(KDE_HOST).network_failures, pacer.state("cdn.shopify.com").network_failures) == (0, 0)
    assert (rt.fetcher.log[-1]["action"], rt.fetcher.log[-1]["holding"], driver.requested) == ("held by the guard", True, [OLD])


def test_a_browser_error_that_is_not_a_timeout_counts_for_the_host_after_a_pacing_wait_too(tmp_path, monkeypatch):
    """Only a timeout can be Rotorforge's own time running out. A KDE page sent on within KDE waits for its turn inside the
    page-load timeout, then KDE refuses the connection (net::ERR_CONNECTION_REFUSED): the request was out at KDE and got no
    response, so KDE is counted for it and the log says network error, not held by the guard."""
    exceptions = pytest.importorskip("selenium.common.exceptions")
    refused = "unknown error: net::ERR_CONNECTION_REFUSED"  # synthetic, in chromedriver's words
    rt = make_runtime(tmp_path, Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    clock = FakeClock()
    pacer = rt.fetcher.pacer = Pacer(rt.settings, rt.fetcher.robots, clock=clock, sleep=clock.sleep, rng=random.Random(1))
    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = FakeDriver(dt, {}, {OLD: KDE_PRODUCT})
    driver.stalls = {KDE_PRODUCT: lambda: exceptions.WebDriverException(f"{refused}\n  (Session info: chrome=140.0.0.0)")}
    rt.browser = uc_session(tmp_path, driver)
    with pytest.raises(NetworkError) as err:
        jobs.browser_fetch(rt, OLD, wait_for="main")
    assert len(clock.slept) == 1 and pacer.waited_s == clock.slept[0] > 0, "the redirect waited for its turn on KDE inside the page-load timeout"
    assert str(err.value) == f"{OLD}: WebDriverException: {refused} at {KDE_PRODUCT} (the browser brought no page back)" and (err.value.host, err.value.paused) == (KDE_HOST, None)
    assert pacer.state(KDE_HOST).network_failures == 1 and driver.requested == [OLD, KDE_PRODUCT]
    assert rt.fetcher.log[-1] == {"url": OLD, "status": None, "route": "browser", "error": f"WebDriverException: {refused}", "at": KDE_PRODUCT, "action": "network error"}


def test_a_tab_that_crashes_while_the_guard_holds_a_navigation_counts_for_the_host_of_the_page(tmp_path, monkeypatch):
    """KDE's page has answered and the guard holds the redirect it sent the main frame on, to cdn.shopify.com, for its checks
    (that host's robots.txt is being read) when the tab crashes. A crash is not Rotorforge's time running out, held or not: the
    request that was out is KDE's, KDE is counted for it, and the log says network error."""
    exceptions = pytest.importorskip("selenium.common.exceptions")
    crashed = "unknown error: session deleted because of page crash"  # synthetic, in chromedriver's words
    target = "https://cdn.shopify.com/s/files/1/kde6213xf-108.html"  # synthetic
    checking, lifted = threading.Event(), threading.Event()

    class SlowRobots(RobotsCache):
        def allowed(self, url: str) -> bool:
            if url == target:
                checking.set()  # the read of cdn.shopify.com's robots.txt has begun
                lifted.wait(5.0)
            return super().allowed(url)

    class Crashes(FakeDriver):
        """Chrome whose tab crashes while the guard holds the page's redirect; leaving for about:blank ends the read."""

        def get(self, url: str) -> None:
            self.visited.append(url)
            if url == "about:blank":
                lifted.set()
                return
            self.devtools.pause("r1", url)
            assert self.devtools.answer_to("r1") == "Fetch.continueRequest"
            self.requested.append(url)
            self.devtools.pause("r2", target, redirected_from="r1")
            checking.wait(5.0)
            raise exceptions.WebDriverException(f"{crashed}\nfrom tab crashed\n  (Session info: chrome=140.0.0.0)")

    rt = make_runtime(tmp_path, Session(), NOW)
    robots = SlowRobots(None)
    robots.load_text(KDE_HOST, fixture_text("kdedirect.com", "robots.txt"))
    rt.fetcher.robots = rt.fetcher.pacer.robots = robots
    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = Crashes(dt, {})
    rt.browser = uc_session(tmp_path, driver)
    with pytest.raises(NetworkError) as err:
        jobs.browser_fetch(rt, KDE_PRODUCT, wait_for="main")
    assert str(err.value) == f"{KDE_PRODUCT}: WebDriverException: {crashed} (the browser brought no page back)" and (err.value.host, err.value.paused) == (KDE_HOST, None)
    pacer = rt.fetcher.pacer
    assert (pacer.state(KDE_HOST).network_failures, pacer.state("cdn.shopify.com").network_failures, driver.requested) == (1, 0, [KDE_PRODUCT])
    assert rt.fetcher.log[-1] == {"url": KDE_PRODUCT, "status": None, "route": "browser", "error": f"WebDriverException: {crashed}", "action": "network error"}


# ---------------------------------------------------------------- the eCalc reader's session
ECALC_HOST = "www.ecalc.ch"
FORM_ACTION = "https://www.ecalc.ch/calcmember/login.php"  # synthetic: where the member form posts
ECALC_LINK = f"https://www.ecalc.ch/calcmember/login.php?{ecalc.ECALC_HOME_URL}"  # the home page's Login link, shaped as the module's notes say
ECALC_ROBOTS = "User-agent: *\nDisallow: /members/\n"  # synthetic


class EcalcDriver(FakeDriver):
    """ecalc.ch's login as Chrome meets it (synthetic), every document request held on the DevTools fake until the guard
    answers: the calculator, with the Logout link once logged in; the home page, with its Login link (`link`); the member form,
    whose submission posts to FORM_ACTION and is sent on to `after_login`; a good post sets the login cookie. No alert opens."""

    def __init__(self, devtools: FakeDevTools, link: str = ECALC_LINK, after_login: str = ecalc.ECALC_URL, address: str | None = "127.0.0.1:9222") -> None:
        super().__init__(devtools, {}, {FORM_ACTION: after_login}, address)
        self.link, self.logged_in, self.quit_called = link, False, False
        self.typed: dict[str, str] = {}

    def present(self, selector: str) -> bool:
        s, url = ecalc.ECALC_LOGIN_SELECTORS, self.current_url
        form = url.startswith(FORM_ACTION + "?")
        return {s["logged_in"]: self.logged_in and url == ecalc.ECALC_URL, s["login_link"]: url == ecalc.ECALC_HOME_URL,
                s["form"]: form, s["username"]: form, s["password"]: form, s["submit"]: form}.get(selector, False)

    def find_elements(self, by, selector: str) -> list[EcalcElement]:
        return [EcalcElement(self, selector)] if self.present(selector) else []

    def find_element(self, by, selector: str) -> EcalcElement:
        found = self.find_elements(by, selector)
        if not found:
            raise LookupError(f"no {selector} at {self.current_url}")
        return found[0]

    def submit(self) -> None:
        s = ecalc.ECALC_LOGIN_SELECTORS
        self.navigate(FORM_ACTION, raises=False)
        self.logged_in = FORM_ACTION in self.requested and (self.typed.get(s["username"]), self.typed.get(s["password"])) == ("member", "secret")

    @property
    def switch_to(self):
        raise LookupError("no alert is open")

    @property
    def title(self) -> str:
        return "eCalc Login" if self.present(ecalc.ECALC_LOGIN_SELECTORS["form"]) else "eCalc - reliable electric drive simulations"

    @property
    def page_source(self) -> str:
        return f"<html><head><title>{self.title}</title></head><body>{'xcopterCalc the most used setup tool ' * 60}</body></html>"

    def quit(self) -> None:
        self.quit_called = True


class EcalcElement:
    def __init__(self, driver: EcalcDriver, selector: str) -> None:
        self.driver, self.selector = driver, selector

    def get_attribute(self, name: str) -> str | None:
        return self.driver.link if name == "href" else None

    def clear(self) -> None:
        self.driver.typed.pop(self.selector, None)

    def send_keys(self, text: str) -> None:
        self.driver.typed[self.selector] = text

    def click(self) -> None:
        if self.selector == ecalc.ECALC_LOGIN_SELECTORS["submit"]:
            self.driver.submit()


def ecalc_checks(tmp_path: Path, robots: str = ECALC_ROBOTS) -> tuple[HttpFetcher, Pacer, FakeClock]:
    """The acquisition fetcher the reader runs behind: the register's ecalc.ch row, a robots.txt for www.ecalc.ch, the pacer of a
    database host on a fake clock."""
    s = settings_for(tmp_path)
    rc = RobotsCache(None)
    rc.load_text(ECALC_HOST, robots)
    clock = FakeClock()
    pacer = Pacer(s, rc, host_class_of, clock=clock, sleep=clock.sleep, rng=random.Random(1))
    return HttpFetcher(s, CaptureStore(s.raw_dir), pacer, rc, Register(), Session()), pacer, clock


def test_the_ecalc_login_takes_every_page_and_every_navigation_through_the_checks(tmp_path, monkeypatch):
    """The pages the reader opens pass the register, robots.txt and a pacing turn before they are requested; the member form's
    post and the redirect after it, which Chrome makes by itself, are held until the same checks pass them: one turn per
    request, at the database pacing. Closing leaves the page for about:blank before the guard is lifted."""
    pytest.importorskip("selenium")
    dt = FakeDevTools()
    driver = EcalcDriver(dt)
    devtools_on(monkeypatch, dt)
    f, pacer, clock = ecalc_checks(tmp_path)
    page = ecalc.UCCalculatorPage(uc_session(tmp_path, driver), f, sleep=lambda s: None)
    assert ecalc.login(page, "member", "secret", sleep=lambda s: None) is False and driver.logged_in
    calc, home, form = ecalc.ECALC_URL, ecalc.ECALC_HOME_URL, ecalc.ECALC_LOGIN_URL
    assert driver.visited == [calc, home, form, calc], "the pages the reader opened"
    assert driver.requested == [calc, home, form, FORM_ACTION, calc, calc], "and the form's post and its redirect, which Chrome made"
    lo, hi = f.settings.delay_range("database")
    assert pacer.state(ECALC_HOST).requests == 6 and len(clock.slept) == 5 and all(lo <= s <= hi for s in clock.slept)
    assert dt.answers() == {f"r{i}": "Fetch.continueRequest" for i in range(1, 7)}
    page.close()
    assert driver.visited[-1] == "about:blank" and dt.methods()[-1] == "Fetch.disable" and dt.closed and driver.quit_called


def test_the_ecalc_reader_requests_nothing_the_checks_refuse(tmp_path, monkeypatch):
    """The session stays on eCalc's hosts and passes the register and robots.txt: a login link read off the home page that
    leads to another host, one with a register row included, is not opened and takes that host no turn; robots.txt barring the
    form refuses it; the form's post sent on to a page robots.txt bars, or to another registered host, is never requested."""
    pytest.importorskip("selenium")
    calc, home, form = ecalc.ECALC_URL, ecalc.ECALC_HOME_URL, ecalc.ECALC_LOGIN_URL
    runs = itertools.count()
    pacers: list[Pacer] = []

    def login(driver: EcalcDriver, robots: str = ECALC_ROBOTS) -> None:
        devtools_on(monkeypatch, driver.devtools)
        f, pacer, _clock = ecalc_checks(tmp_path / f"run{next(runs)}", robots)
        pacers.append(pacer)
        page = ecalc.UCCalculatorPage(uc_session(tmp_path, driver), f, sleep=lambda s: None)
        try:
            ecalc.login(page, "member", "secret", sleep=lambda s: None)
        finally:
            page.close()

    for link in ("https://login.example/calcmember/login.php?https://www.ecalc.ch/", "https://www.kdedirect.com/calcmember/login.php?https://www.ecalc.ch/"):
        elsewhere = EcalcDriver(FakeDevTools(), link=link)  # the link read off the home page (synthetic); kdedirect.com has a register row
        host = link.split("/")[2]
        with pytest.raises(http.ForeignBody, match=re.escape(f"{link.split('?')[0]}?{calc}: {host} is not a host of eCalc (ecalc.ch) and does not speak for it; it was not opened")):
            login(elsewhere)
        assert elsewhere.requested == [calc, home] and host not in pacers[-1].hosts
    barred = EcalcDriver(FakeDevTools())
    with pytest.raises(RobotsDisallowed, match=re.escape(f"{form}: robots.txt disallows it for our user agent")):
        login(barred, robots="User-agent: *\nDisallow: /calcmember/\n")
    assert barred.requested == [calc, home]
    welcome = "https://www.ecalc.ch/members/welcome.php"  # where the form's post sends the page; ECALC_ROBOTS bars it
    sent_on = EcalcDriver(FakeDevTools(), after_login=welcome)
    with pytest.raises(RobotsDisallowed) as err:
        login(sent_on)
    assert sent_on.requested == [calc, home, form, FORM_ACTION], "the redirect target was never requested, nor anything after it"
    assert str(err.value).startswith(f"{welcome}: robots.txt disallows it") and f"the eCalc page was sent on to {welcome}, which was not requested" in str(err.value)
    away = "https://www.kdedirect.com/pages/welcome"  # synthetic: the post sent on to another registered host, whose robots.txt is not barred here
    sent_away = EcalcDriver(FakeDevTools(), after_login=away)
    with pytest.raises(http.ForeignBody, match=re.escape(f"{away}: www.kdedirect.com is not a host of eCalc (ecalc.ch) and does not speak for it; "
                                                         f"the eCalc page was sent on to {away}, which was not requested")):
        login(sent_away)
    assert sent_away.requested == [calc, home, form, FORM_ACTION] and KDE_HOST not in pacers[-1].hosts


def test_the_ecalc_reader_reads_nothing_on_a_page_that_ended_where_the_checks_refuse(tmp_path, monkeypatch):
    """The calculator page changed its own address to a members page with no request the guard could hold (a script's
    history.replaceState): `open` checks the page where it ended, robots.txt bars it, and the refusal stands for every later
    call, so nothing on that page is read and nothing more is opened. The second check takes no turn."""
    pytest.importorskip("selenium")
    calc, welcome = ecalc.ECALC_URL, "https://www.ecalc.ch/members/welcome.php"  # ECALC_ROBOTS bars /members/

    class Moves(EcalcDriver):
        def get(self, url: str) -> None:
            super().get(url)
            if url == calc:
                self.current_url = welcome

    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = Moves(dt)
    f, pacer, _clock = ecalc_checks(tmp_path)
    page = ecalc.UCCalculatorPage(uc_session(tmp_path, driver), f, sleep=lambda s: None)
    with pytest.raises(RobotsDisallowed, match=re.escape(f"{welcome}: robots.txt disallows it for our user agent")) as err:
        page.open(calc)
    assert f"the eCalc page ended at {welcome} from {calc}; nothing it shows is read" in str(err.value) and pacer.state(ECALC_HOST).requests == 1
    for later in (page.html, page.title, page.current_url, page.screenshot, lambda: page.exists(ecalc.ECALC_LOGIN_SELECTORS["logged_in"]),
                  lambda: page.open(ecalc.ECALC_HOME_URL)):
        with pytest.raises(RobotsDisallowed):
            later()
    assert driver.requested == [calc] and pacer.state(ECALC_HOST).requests == 1
    page.close()
    assert driver.quit_called and dt.closed


def test_the_ecalc_reader_takes_one_turn_for_a_page_that_ended_at_another_allowed_address(tmp_path, monkeypatch):
    """The calculator page changed its own address to the home page with no request the guard could hold (a script's
    history.replaceState): `open` checks the page where it ended against the register and robots.txt, which allow it, without
    a second pacing turn. One request, one turn from the day's budget and no wait, and the page is read."""
    pytest.importorskip("selenium")
    calc, home = ecalc.ECALC_URL, ecalc.ECALC_HOME_URL  # ECALC_ROBOTS allows both

    class Moves(EcalcDriver):
        def get(self, url: str) -> None:
            super().get(url)
            if url == calc:
                self.current_url = home

    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = Moves(dt)
    f, pacer, clock = ecalc_checks(tmp_path)
    page = ecalc.UCCalculatorPage(uc_session(tmp_path, driver), f, sleep=lambda s: None)
    page.open(calc)
    st = pacer.state(ECALC_HOST)
    assert (st.requests, st.budget_used, clock.slept, driver.requested) == (1, 1, [], [calc]), "the turn `open` took for the calculator, and no other"
    assert page.refusal is None and page.current_url() == home and "xcopterCalc" in page.html() and page.screenshot() == b"\x89PNG synthetic"
    page.close()
    assert driver.quit_called and dt.closed


def test_the_ecalc_reader_checks_the_page_where_an_open_ended_only_at_a_web_address(tmp_path, monkeypatch):
    """The calculator page's script left for about:blank, an address no request fetched: that page came from no host, so there
    is no register row, robots.txt or host of eCalc's to check it against; nothing is refused, no turn is taken, and nothing of
    eCalc's is found there."""
    pytest.importorskip("selenium")
    calc = ecalc.ECALC_URL

    class Blank(EcalcDriver):
        def get(self, url: str) -> None:
            super().get(url)
            if url == calc:
                self.current_url = "about:blank"

    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = Blank(dt)
    f, pacer, clock = ecalc_checks(tmp_path)
    page = ecalc.UCCalculatorPage(uc_session(tmp_path, driver), f, sleep=lambda s: None)
    page.open(calc)
    assert page.refusal is None and page.current_url() == "about:blank" and not page.exists(ecalc.ECALC_LOGIN_SELECTORS["logged_in"])
    assert (pacer.state(ECALC_HOST).requests, clock.slept, driver.requested) == (1, [], [calc])
    page.close()


def test_ecalc_only_lets_only_ecalcs_hosts_through():
    """eCalc's host and its subdomains pass; a name that only ends in eCalc's, a host under another domain and an address with no
    host are refused, each naming the host and what became of the request."""
    for url in ("https://www.ecalc.ch/xcoptercalc.php", "https://ecalc.ch/", "https://calc.ECALC.ch/a"):  # synthetic subdomain
        ecalc.ecalc_only(url, "not refused")
    for url, host in (("https://notecalc.ch/a", "notecalc.ch"), ("https://www.notecalc.ch/a", "www.notecalc.ch"), ("https://ecalc.ch.example/a", "ecalc.ch.example"),
                      ("about:blank", "no host")):  # synthetic
        with pytest.raises(http.ForeignBody, match=re.escape(f"{url}: {host} is not a host of eCalc (ecalc.ch) and does not speak for it; it was not opened")):
            ecalc.ecalc_only(url, "it was not opened")


def test_the_ecalc_reader_reads_nothing_on_a_page_that_ended_off_ecalcs_hosts(tmp_path, monkeypatch):
    """The calculator page reports an address on another host with a register row, which the register and robots.txt would let
    through: it is not eCalc's, so `open` refuses it without a turn on that host, keeps the refusal, and nothing on the page is
    read. eCalc's hosts are its register row's and the ecalc adapter's."""
    pytest.importorskip("selenium")
    assert REGISTRY["ecalc"].hosts == ecalc.ECALC_HOSTS and Register().check(ecalc.ECALC_URL).host in ecalc.ECALC_HOSTS
    calc, away = ecalc.ECALC_URL, "https://www.kdedirect.com/pages/welcome"  # synthetic

    class Elsewhere(EcalcDriver):
        def get(self, url: str) -> None:
            super().get(url)
            if url == calc:
                self.current_url = away

    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = Elsewhere(dt)
    f, pacer, _clock = ecalc_checks(tmp_path)
    page = ecalc.UCCalculatorPage(uc_session(tmp_path, driver), f, sleep=lambda s: None)
    with pytest.raises(http.ForeignBody, match=re.escape(f"{away}: www.kdedirect.com is not a host of eCalc (ecalc.ch) and does not speak for it; "
                                                         f"the eCalc page ended at {away} from {calc}; nothing it shows is read")):
        page.open(calc)
    for later in (page.html, page.title, page.screenshot, lambda: page.value(ecalc.ECALC_SELECTORS["kv"])):
        with pytest.raises(http.ForeignBody):
            later()
    assert driver.requested == [calc] and KDE_HOST not in pacer.hosts and pacer.state(ECALC_HOST).requests == 1
    page.close()


def test_the_login_window_is_behind_the_same_checks(tmp_path, monkeypatch, capsys):
    """`cli browser` opens the profile headed for the operator's login, and every page it loads passes the register, robots.txt
    and pacing: a URL the register refuses starts no Chrome; the eCalc home page passes and is opened, and a page the operator
    then opens that robots.txt bars (synthetic: /members/) is never requested, the refusal is printed and the command exits 2;
    with nothing refused it exits 0. The window is closed and the guard lifted either way."""
    pytest.importorskip("selenium")
    rt = make_runtime(tmp_path, Session(), NOW, robots_texts={ECALC_HOST: ECALC_ROBOTS})
    monkeypatch.setattr(jobs, "runtime", lambda settings=None: rt)
    started: list[EcalcDriver] = []

    def session(settings, headed: bool = False) -> UCSession:
        assert headed, "the operator's window is headed"
        started.append(EcalcDriver(FakeDevTools()))
        devtools_on(monkeypatch, started[-1].devtools)
        return uc_session(tmp_path, started[-1])

    monkeypatch.setattr(browser, "UCSession", session)
    assert cli.main(["browser", "--url", "https://nowhere.example/login"]) == 2 and started == []  # synthetic host without a row
    assert capsys.readouterr().out.startswith("refused: nowhere.example: no row in the access register")
    members = "https://www.ecalc.ch/members/area"  # synthetic: a path the robots.txt given here bars

    def operator(prompt: str) -> str:  # the operator follows a link while the window is open
        started[-1].navigate(members, raises=False)
        return ""

    monkeypatch.setattr("builtins.input", operator)
    assert cli.main(["browser", "--url", ecalc.ECALC_HOME_URL]) == 2
    out = capsys.readouterr().out
    driver = started[-1]
    assert driver.requested == [ecalc.ECALC_HOME_URL] and out.startswith(f"refused: {members}: robots.txt disallows it for our user agent")
    assert driver.quit_called and driver.devtools.closed and rt.fetcher.pacer.state(ECALC_HOST).requests == 1
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    assert cli.main(["browser", "--url", ecalc.ECALC_HOME_URL]) == 0 and started[-1].requested == [ecalc.ECALC_HOME_URL] and started[-1].quit_called
    capsys.readouterr()

    def redirected(settings, headed: bool = False) -> UCSession:  # the first page itself is sent on where robots.txt bars
        uc = session(settings, headed)
        started[-1].redirects[ecalc.ECALC_HOME_URL] = members
        return uc

    monkeypatch.setattr(browser, "UCSession", redirected)
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("no prompt once the first page did not load"))
    assert cli.main(["browser", "--url", ecalc.ECALC_HOME_URL]) == 2, "a refusal, never a traceback"
    out = capsys.readouterr().out
    assert out.startswith(f"refused: {members}: robots.txt disallows it for our user agent") and started[-1].requested == [ecalc.ECALC_HOME_URL]
    assert started[-1].quit_called and started[-1].devtools.closed

    class Unresolved(EcalcDriver):
        """Chrome that cannot reach the first page at all (synthetic: the name does not resolve), no check refusing anything."""

        def navigate(self, url: str, raises: bool = True) -> None:
            if url != "about:blank":
                raise ChromeNetError("unknown error: net::ERR_NAME_NOT_RESOLVED\n  (Session info: chrome=157.0.8103.50)")

    def unresolved(settings, headed: bool = False) -> UCSession:
        started.append(Unresolved(FakeDevTools()))
        devtools_on(monkeypatch, started[-1].devtools)
        return uc_session(tmp_path, started[-1])

    monkeypatch.setattr(browser, "UCSession", unresolved)
    assert cli.main(["browser", "--url", ecalc.ECALC_HOME_URL]) == 2, "an error, never a traceback or a silent exit"
    out = capsys.readouterr().out
    assert out == "the page did not load: ChromeNetError: unknown error: net::ERR_NAME_NOT_RESOLVED\n" and started[-1].requested == []
    assert started[-1].quit_called and started[-1].devtools.closed


class CheckedCalculator(ecalc.FakeCalculatorPage):
    """A saved-database page (synthetic labels, no field values) behind the acquisition fetcher, as `UCCalculatorPage` carries
    it (`fetcher`)."""

    def __init__(self, checks: HttpFetcher | None = None) -> None:
        super().__init__({"EMAX": {"BL2210-25 (1560)": {}}}, batteries={"LiPo 1300mAh - 80/120C": {}})
        if checks is not None:
            self.fetcher = checks


def test_ecalc_records_carry_the_row_of_the_register_their_session_passed(tmp_path):
    """The records of a read carry the ecalc.ch row of the register the session's checks passed (the page's fetcher: the
    acquisition register, ACCESS_REGISTER on the KRC machine), never a row of another register file; a register the caller
    names still decides, and a page without the fetcher's checks reads the register file (SCR-044). The register copy's cost
    note is synthetic."""
    note = "membership: the register copy the session ran behind (synthetic)"
    f, _pacer, _clock = fetcher(tmp_path, Session(), register_with(tmp_path, "ecalc.ch", cost_note=note))
    page = CheckedCalculator(f)
    rec = ecalc.read_motor_records(page, motors=["BL2210-25"], sleep=lambda s: None)[0]
    cell = ecalc.read_battery_records(page, types=["LiPo 1300mAh - 80/120C"], sleep=lambda s: None)[0]
    assert rec.source.cost_note == cell.source.cost_note == note and (rec.source.cost.value, rec.source.terms.value) == ("membership", "api_only")
    for read in (lambda: ecalc.read_motor_records(page, motors=["BL2210-25"], sleep=lambda s: None, register={}),
                 lambda: ecalc.read_battery_records(page, types=["LiPo 1300mAh - 80/120C"], sleep=lambda s: None, register={})):
        with pytest.raises(AccessDenied, match=r"ecalc\.ch: no row"):
            read()
    plain = ecalc.read_motor_records(CheckedCalculator(), motors=["BL2210-25"], sleep=lambda s: None)[0]
    assert plain.source.cost_note == Register().check(ecalc.ECALC_URL).cost_note != note


def test_the_real_calculator_page_hands_the_register_of_its_checks_to_its_records(tmp_path, monkeypatch):
    pytest.importorskip("selenium")
    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    f, _pacer, _clock = ecalc_checks(tmp_path)
    page = ecalc.UCCalculatorPage(uc_session(tmp_path, EcalcDriver(dt)), f, sleep=lambda s: None)
    try:
        assert ecalc._checked_rows(page, None) is f.register.rules and ecalc._checked_rows(page, {}) == {}
    finally:
        page.close()


def test_an_alert_left_open_is_accepted_before_the_ecalc_reader_opens_a_page(tmp_path, monkeypatch):
    """eCalc says 'you are logged in' in an alert; one still open when the reader opens the next page (it may come up during the
    pacing wait) is accepted first, since the driver refuses to navigate past an open alert."""
    exceptions = pytest.importorskip("selenium.common.exceptions")
    calc = ecalc.ECALC_URL

    class Alert:
        text = "You are logged in"

        def __init__(self, driver: Alerting) -> None:
            self.driver = driver

        def accept(self) -> None:
            self.driver.alert_open = False
            self.driver.accepted.append(self.text)

    class Alerting(EcalcDriver):
        alert_open = True
        accepted: list[str] = []

        @property
        def switch_to(self):
            if not self.alert_open:
                raise LookupError("no alert is open")
            return type("SwitchTo", (), {"alert": Alert(self)})()

        def get(self, url: str) -> None:
            if self.alert_open:
                raise exceptions.UnexpectedAlertPresentException("unexpected alert open: {Alert text : You are logged in}")
            super().get(url)

    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = Alerting(dt)
    f, _pacer, _clock = ecalc_checks(tmp_path)
    page = ecalc.UCCalculatorPage(uc_session(tmp_path, driver), f, sleep=lambda s: None)
    page.open(calc)
    assert driver.accepted == ["You are logged in"] and driver.requested == [calc]
    page.close()


def test_an_ecalc_page_the_driver_never_requested_leaves_no_pass_behind(tmp_path, monkeypatch):
    """`open` checked the calculator and took its turn, then the driver refused the navigation before Chrome sent anything (an
    alert had come up). The guard's pass for that URL goes with the call: when the page's script goes there later, the request
    waits for the checks, which now refuse it (the host was stopped meanwhile), so it is never requested."""
    exceptions = pytest.importorskip("selenium.common.exceptions")
    calc = ecalc.ECALC_URL

    class AlertFirst(EcalcDriver):
        def get(self, url: str) -> None:
            self.visited.append(url)
            if url == calc and self.visited.count(calc) == 1:
                raise exceptions.UnexpectedAlertPresentException("unexpected alert open: {Alert text : You are logged in}")
            self.navigate(url)

    dt = FakeDevTools()
    devtools_on(monkeypatch, dt)
    driver = AlertFirst(dt)
    f, pacer, _clock = ecalc_checks(tmp_path)
    page = ecalc.UCCalculatorPage(uc_session(tmp_path, driver), f, sleep=lambda s: None)
    with pytest.raises(exceptions.UnexpectedAlertPresentException):
        page.open(calc)
    assert driver.requested == [] and pacer.state(ECALC_HOST).requests == 1
    pacer.block(ECALC_HOST, "HTTP 403")  # a block elsewhere stopped the host since
    driver.navigate(calc, raises=False)  # the page's script goes to the calculator
    assert driver.requested == [] and dt.answers() == {"r1": "Fetch.failRequest"}
    assert isinstance(page.guard.refusal, HostBlocked) and page.guard.refusal.host == ECALC_HOST
    with pytest.raises(HostBlocked):
        page.html()
    page.close()


def test_open_calculator_drives_its_session_through_the_fetchers_checks(tmp_path, monkeypatch):
    pytest.importorskip("selenium")
    dt = FakeDevTools()
    drivers = [EcalcDriver(dt)]

    class Chrome(UCSession):
        def __init__(self, settings, headed=False) -> None:  # the session around a fake driver: no Chrome is started
            self.settings, self.driver = settings, drivers[-1]

    monkeypatch.setattr(browser, "UCSession", Chrome)
    devtools_on(monkeypatch, dt)
    f, pacer, _clock = ecalc_checks(tmp_path)
    env = {"ECALC_USER": "member", "ECALC_PASSWORD": "secret"}
    page = ecalc.open_calculator(env=env, settings=settings_for(tmp_path), fetcher=f, sleep=lambda s: None)
    assert isinstance(page, ecalc.UCCalculatorPage) and page.fetcher is f and drivers[0].logged_in
    assert pacer.state(ECALC_HOST).requests == len(drivers[0].requested) == 6
    page.close()
    monkeypatch.undo()
    drivers.append(EcalcDriver(FakeDevTools(), address=None))  # no DevTools address: the guard cannot be set up
    monkeypatch.setattr(browser, "UCSession", Chrome)
    with pytest.raises(RedirectError, match="not requested: the browser follows redirects by itself"):
        ecalc.open_calculator(env=env, settings=settings_for(tmp_path), fetcher=f, sleep=lambda s: None)
    assert drivers[-1].visited == [] and drivers[-1].quit_called, "nothing requested, Chrome closed"


def test_the_calculator_check_drives_its_session_through_the_fetchers_checks(tmp_path, monkeypatch):
    """PHY-004's calculator check makes its xcopterCalc page with the reader's maker: by default behind the acquisition runtime's
    fetcher, every page through its checks; a navigation the checks refuse stands for every later read, the result spans
    included; and when the guard cannot be set up nothing is requested and Chrome is closed."""
    pytest.importorskip("selenium")
    import argparse

    from rotorforge_scrape.gated import ecalc_check

    dt = FakeDevTools()
    drivers = [EcalcDriver(dt)]

    class Chrome(UCSession):
        def __init__(self, settings, headed=False) -> None:  # the session around a fake driver: no Chrome is started
            self.settings, self.driver = settings, drivers[-1]

    monkeypatch.setattr(browser, "UCSession", Chrome)
    devtools_on(monkeypatch, dt)
    f, pacer, _clock = ecalc_checks(tmp_path)
    given, _pacer, _clock = ecalc_checks(tmp_path / "given")
    first = ecalc_check._uc_factory(argparse.Namespace(), fetcher=given)()
    assert first.fetcher is given, "a fetcher the caller names"
    first.close()
    monkeypatch.setattr(jobs, "runtime", lambda settings=None, **k: type("Runtime", (), {"fetcher": f})())
    page = ecalc_check._uc_factory(argparse.Namespace())()
    assert isinstance(page, ecalc.UCXcopterPage) and page.fetcher is f, "else the runtime's"
    page.open(ecalc.ECALC_URL)
    assert page.results() == [] and drivers[0].requested == [ecalc.ECALC_URL] and pacer.state(ECALC_HOST).requests == 1
    welcome = "https://www.ecalc.ch/members/welcome.php"  # ECALC_ROBOTS bars /members/
    drivers[0].navigate(welcome, raises=False)  # the page's script goes there
    for later in (page.results, lambda: page.click("input[name='btnCalculate']"), lambda: page.fill("input[name='inGWeight']", "900")):
        with pytest.raises(RobotsDisallowed, match=re.escape(f"{welcome}: robots.txt disallows it")):
            later()
    assert drivers[0].requested == [ecalc.ECALC_URL]
    page.close()
    monkeypatch.undo()
    drivers.append(EcalcDriver(FakeDevTools(), address=None))  # no DevTools address: the guard cannot be set up
    monkeypatch.setattr(browser, "UCSession", Chrome)
    with pytest.raises(RedirectError, match="not requested: the browser follows redirects by itself"):
        ecalc_check._uc_factory(argparse.Namespace(), fetcher=f)()
    assert drivers[-1].visited == [] and drivers[-1].quit_called, "nothing requested, Chrome closed"


# ---------------------------------------------------------------- what a redirected body is attributed to: only where the publisher's hosts served it
STORE_PAGE = "https://readymaderc.com/products/kde6213xf-108"  # synthetic: a store's page for the motor; readymaderc.com has a store row
DJI_PAGE = "https://www.dji.com/mavic-3/specs"  # synthetic: another maker's page; the saved dji.com robots.txt allows it
CDN_PAGE = "https://cdn.shopify.com/s/files/1/kde6213xf-108.html"  # synthetic: a page on KDE's own file host


def refusal_text(asked: str, served: str, row: str, asked_host: str = KDE_HOST) -> str:
    return (f"{asked}: the request ended at {served}, a host under {row}, which does not speak for the publisher of {asked_host}; "
            "nothing it served is attributed to that publisher (the capture is kept)")


STORE_ROW = "the register row of readymaderc.com (ReadyMadeRC, store)"


def test_redirect_refusal_lets_only_the_publishers_own_hosts_speak_for_it():
    """The URL asked speaks for its publisher through its own host, its register row (a subdomain inherits it) and the adapter's
    hosts and file hosts; any other host speaks for its own row's publisher, never for the one asked."""
    reg = Register()
    kde_row, cdn_row, store_row = reg.check(KDE_PRODUCT), reg.check(CDN), reg.check(STORE_PAGE)
    assert http.redirect_refusal(KDE_PRODUCT, KDE_PRODUCT, kde_row, kde_row) is None
    assert http.redirect_refusal(OLD, KDE_PRODUCT, kde_row, kde_row) is None and http.redirect_refusal(OLD, KDE_PRODUCT, None, None) is None, "the same host"
    assert http.redirect_refusal("https://kdedirect.com/products/a", KDE_PRODUCT, kde_row, reg.check(KDE_PRODUCT)) is None, "the same row: www. inherits it"
    assert http.redirect_refusal(KDE_PRODUCT, CDN, kde_row, cdn_row, ("kdedirect.com", "cdn.shopify.com")) is None, "the adapter's file host"
    assert http.redirect_refusal(KDE_PRODUCT, CDN, kde_row, cdn_row) == refusal_text(KDE_PRODUCT, CDN, "the register row of cdn.shopify.com (Shopify CDN (files linked from KDE Direct and EMAX product pages), manufacturer)")
    assert http.redirect_refusal(KDE_PRODUCT, STORE_PAGE, kde_row, store_row, ("kdedirect.com", "cdn.shopify.com")) == refusal_text(KDE_PRODUCT, STORE_PAGE, STORE_ROW)
    assert http.redirect_refusal(KDE_PRODUCT, "https://shop.kdedirect.com/a", None, None, ("kdedirect.com",)) is None, "a subdomain of an adapter host"
    assert http.redirect_refusal("https://kdedirect.com/a", KDE_PRODUCT, None, None, ("www.kdedirect.com",)) is None, "an adapter host as it is spelled"
    for lookalike in ("https://notkdedirect.com/a", "https://www.notkdedirect.com/a"):  # synthetic: names that end in the adapter host's name, not under it
        assert http.redirect_refusal(KDE_PRODUCT, lookalike, None, None, ("kdedirect.com",)) == refusal_text(KDE_PRODUCT, lookalike, "no register row"), "a subdomain only at a dot"
    assert http.redirect_refusal(KDE_PRODUCT, STORE_PAGE, None, None) == refusal_text(KDE_PRODUCT, STORE_PAGE, "no register row"), "without a register only the host itself"
    assert issubclass(http.ForeignBody, RedirectError), "the fetch command refuses it as it refuses a redirect"


def test_a_manufacturer_page_sent_on_to_a_store_is_not_attributed_to_the_manufacturer(tmp_path):
    """The review's case on the real register: KDE's product URL answers 302 to a ReadyMadeRC page (a store row whose silent terms
    let the redirect itself pass). The store's page is saved as it came, under the URL asked with its final URL, but neither
    one-URL path makes a record of it under KDE's name, class, licence or terms: ForeignBody names the host and its row."""
    sess = Session()
    sess.redirect(KDE_PRODUCT, STORE_PAGE)
    sess.add(STORE_PAGE, 200, kde_page())
    f, _pacer, _clock = kde(tmp_path, sess)
    for ingest in (http.fetch_and_ingest, http.fetch_and_ingest_variants):
        with pytest.raises(http.ForeignBody) as err:
            ingest(f, KDE_PRODUCT, "motor", "KDE Direct", "KDE6213XF-108", "KDE Direct")
        assert str(err.value) == refusal_text(KDE_PRODUCT, STORE_PAGE, STORE_ROW)
    assert [r["headers"]["x-final-url"] for r in f.store.index(KDE_HOST)] == [STORE_PAGE, STORE_PAGE], "the body is kept as it came"


def test_a_redirected_record_takes_the_row_of_the_host_that_served_it_or_none_at_all(tmp_path):
    """A spec run on the real register (the dji.com row opened for the test). KDE's page sent on to cdn.shopify.com, KDE's own file
    host, gives a record whose source is the CDN page under the CDN row: route http, where KDE's own row says structured. KDE's
    pages sent on to the ReadyMadeRC store and to DJI give no record: each is held with the host and its row, and nothing the
    store's page links is filed. The one-URL path, told the adapter's hosts, gives the CDN record the same row; told none, it
    refuses the CDN page, since only the host asked and its row speak for the publisher then."""
    store_page = PAGE.replace("</main>", "<a href='/files/kde6213xf-108.pdf'>Datasheet</a></main>")  # synthetic: the store links its own copy
    sess = Session()
    sess.redirect(KDE_CAN, CDN_PAGE)
    sess.add(CDN_PAGE, 200, kde_page())
    sess.redirect(KDE_PRODUCT, STORE_PAGE)
    sess.add(STORE_PAGE, 200, store_page)
    sess.redirect(KDE_ESC, DJI_PAGE, 301)
    sess.add(DJI_PAGE, 200, kde_page())
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt"), DJI_HOST: fixture_text("dji.com", "robots.txt")},
                      register_path=register_with(tmp_path, "dji.com", override=OVERRIDE).path)
    fr = Frontier(rt.settings.frontier_dir, "kde")
    for u in (KDE_CAN, KDE_PRODUCT, KDE_ESC):
        fr.add(u, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
    fr.save()
    rep = jobs.refresh_specs("kde", rt=rt)
    assert (rep["fetched"], rep["candidates"]) == (3, 1) and sorted(sess.urls()) == sorted([KDE_CAN, CDN_PAGE, KDE_PRODUCT, STORE_PAGE, KDE_ESC, DJI_PAGE])
    assert sorted(rep["held"], key=lambda h: h["url"]) == [{"url": KDE_ESC, "why": refusal_text(KDE_ESC, DJI_PAGE, "the register row of dji.com (DJI, manufacturer)")},
                                                           {"url": KDE_PRODUCT, "why": refusal_text(KDE_PRODUCT, STORE_PAGE, STORE_ROW)}]
    linked = {u: r for u, r in Frontier(rt.settings.frontier_dir, "kde").records.items() if r.parent_url}
    assert rep["linked"] == len(linked) > 0 and {r.parent_url for r in linked.values()} == {KDE_CAN}, "only the page KDE's hosts served passes on its files"
    assert "https://readymaderc.com/files/kde6213xf-108.pdf" not in linked
    data = json.loads(Path(rep["candidates_file"]).read_text())
    (src,) = data["sources"]
    assert (src["url"], src["publisher"], src["publisher_class"], src["access"], src["licence"], src["terms"]) == (CDN_PAGE, "KDE Direct", "manufacturer", "http", "unknown", "silent")  # the CDN row's licence (SCR-048)
    assert Register().check(KDE_CAN).access.value == "structured", "the row of the URL asked would have said structured"
    rec = http.fetch_and_ingest(rt.fetcher, KDE_CAN, "motor", "KDE Direct", "KDE6213XF-108", "KDE Direct", own_hosts=REGISTRY["kde"].hosts + REGISTRY["kde"].file_hosts)
    assert rec.source is not None and (rec.source.url, rec.source.access.value) == (CDN_PAGE, "http") and rec.notes[-1].startswith(f"Requested as {KDE_CAN}")
    with pytest.raises(http.ForeignBody, match=re.escape(f"{KDE_CAN}: the request ended at {CDN_PAGE}, a host under the register row of cdn.shopify.com")):
        http.fetch_and_ingest(rt.fetcher, KDE_CAN, "motor", "KDE Direct", "KDE6213XF-108", "KDE Direct")


def test_reparse_checks_the_row_of_the_host_that_served_a_redirected_capture(tmp_path):
    """reparse (SCR-042) reads the register as it stands for the host that served a redirected capture as well as for the URL
    asked: KDE's page served by cdn.shopify.com gives its record under the CDN row, as the spec run did; once that row refuses
    automated access the capture gives no candidate and the error names the CDN host, though KDE's own row is open. A capture KDE's
    page found at the store stays held. No request is made."""
    sess = Session()
    sess.redirect(KDE_CAN, CDN_PAGE)
    sess.add(CDN_PAGE, 200, kde_page())
    sess.redirect(KDE_PRODUCT, STORE_PAGE)
    sess.add(STORE_PAGE, 200, PAGE)
    robots = {KDE_HOST: fixture_text("kdedirect.com", "robots.txt")}
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots)
    fr = Frontier(rt.settings.frontier_dir, "kde")
    for u in (KDE_CAN, KDE_PRODUCT):
        fr.add(u, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
    fr.save()
    assert jobs.refresh_specs("kde", rt=rt)["candidates"] == 1
    store_held = {"url": KDE_PRODUCT, "why": refusal_text(KDE_PRODUCT, STORE_PAGE, STORE_ROW)}
    again = Session()
    rep = jobs.reparse("kde", rt=make_runtime(tmp_path, again, NOW, robots_texts=robots))
    assert (rep["reparsed"], rep["candidates"], rep["held"], rep["errors"]) == (2, 1, [store_held], [])
    (src,) = json.loads(Path(rep["candidates_file"]).read_text())["sources"]
    assert (src["url"], src["access"]) == (CDN_PAGE, "http")
    (tmp_path / "closed").mkdir()
    closed = register_with(tmp_path / "closed", "cdn.shopify.com", terms="prohibits_automation")
    rep = jobs.reparse("kde", rt=make_runtime(tmp_path, again, NOW, robots_texts=robots, register_path=closed.path))
    assert (rep["reparsed"], rep["candidates"], rep["held"]) == (1, 0, [store_held])
    assert rep["errors"] == [f"{KDE_CAN}: AccessDenied: cdn.shopify.com: terms prohibit automated access; use the API or paid route in docs/SOURCES.md, or record an owner override"]
    assert again.calls == []


def test_a_product_page_sent_on_to_another_part_is_held_and_a_page_names_itself_by_the_url_that_served_it(tmp_path):
    """A KDE entry names KDE7215XF-135 at an old address that now sends the client to a page whose heading names KDE6213XF-108:
    the page names another part than its entry, so the record is held with both and nothing is filed under the entry's MPN. An
    entry that names the category alone is named from the page that served the body, whose words name no part: the MPN that
    page's handle gives (KDE6213XF-108), never the one the old address would give ('KDE6213XF-108-OLD'). reparse reads both the
    same way."""
    other_old = "https://www.kdedirect.com/products/kde7215xf-135-old"  # synthetic
    kde = REGISTRY["kde"]
    assert (kde.mpn_of(None, None, "kde6213xf-108-old"), kde.mpn_of(None, None, "kde6213xf-108"), kde.mpn_of(None, None, "kde6213xf")) == ("KDE6213XF-108-OLD", "KDE6213XF-108", None)
    sess = Session()
    sess.redirect(other_old, MID, 301)
    sess.add(MID, 200, PAGE.replace("<main>", "<main><h1>KDE6213XF-108</h1>"))  # its handle names nothing; its heading names the part
    sess.redirect(OLD, KDE_PRODUCT, 301)
    sess.add(KDE_PRODUCT, 200, PAGE)  # its words name no part; its handle does
    robots = {KDE_HOST: fixture_text("kdedirect.com", "robots.txt")}
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots)
    fr = Frontier(rt.settings.frontier_dir, "kde")
    fr.add(other_old, "product", meta={"category": "motor", "mpn": "KDE7215XF-135", "title": "KDE7215XF-135"})
    fr.add(OLD, "product", meta={"category": "motor"})
    fr.save()
    held = {"url": other_old, "why": f"the request ended at {MID}, whose page names KDE6213XF-108, not the KDE7215XF-135 its frontier entry names; capture saved, a human names the part"}
    for rep in (jobs.refresh_specs("kde", rt=rt), jobs.reparse("kde", rt=make_runtime(tmp_path, Session(), NOW, robots_texts=robots))):
        assert rep["held"] == [held] and rep["candidates"] == 1 and rep["named_from_page"] == 1
        (comp,) = json.loads(Path(rep["candidates_file"]).read_text())["components"]
        assert comp["mpn"] == "KDE6213XF-108" and comp["capture"]["url"] == OLD and "MPN KDE6213XF-108 from the URL" in comp["notes"]


def test_discovery_files_nothing_from_a_page_another_publisher_served(tmp_path):
    """An index seed, a sitemap and a Shopify catalogue page of KDE each sent on to the ReadyMadeRC store: what the store's pages
    list (a KDE product link, the store's own datasheet, its catalogue's products) is never filed under KDE; each read is
    reported with the host and its row, and the run goes on."""
    index, sitemap = "https://www.kdedirect.com/pages/motors", "https://www.kdedirect.com/sitemap.xml"  # synthetic seeds
    catalogue = "https://www.kdedirect.com/products.json"
    listing = "<html><body><a href='https://www.kdedirect.com/products/kde6213xf-108'>KDE6213XF-108</a><a href='/files/kde6213xf-108.pdf'>Datasheet</a></body></html>"
    urlset = ("<?xml version='1.0'?><urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'><url><loc>https://www.kdedirect.com/products/kde6213xf-108</loc></url>"
              "<url><loc>https://readymaderc.com/files/kde6213xf-108.pdf</loc></url></urlset>")
    page1 = f"{catalogue}?limit=250&page=1"
    sess = Session()
    sess.redirect(index, "https://readymaderc.com/collections/kde-direct", 301)
    sess.add("https://readymaderc.com/collections/kde-direct", 200, listing)
    sess.redirect(sitemap, "https://readymaderc.com/sitemap.xml", 301)
    sess.add("https://readymaderc.com/sitemap.xml", 200, urlset, "application/xml")
    sess.redirect(page1, "https://readymaderc.com/products.json?limit=250&page=1", 301)
    sess.add("https://readymaderc.com/products.json?limit=250&page=1", 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    register(SourceAdapter(name="kde_foreign_redirects", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", brand="KDE Direct",
                           product_url_patterns=(r"kdedirect\.com/products/",), seeds=(index, sitemap, f"{catalogue}"), file_hosts=("cdn.shopify.com",)))
    try:
        rep = jobs.discover("kde_foreign_redirects", rt=rt)
    finally:
        REGISTRY.pop("kde_foreign_redirects", None)
    assert rep["added"] == 0 and Frontier(rt.settings.frontier_dir, "kde_foreign_redirects").records == {}
    assert rep["errors"] == [refusal_text(index, "https://readymaderc.com/collections/kde-direct", STORE_ROW),
                             refusal_text(sitemap, "https://readymaderc.com/sitemap.xml", STORE_ROW),
                             refusal_text(page1, "https://readymaderc.com/products.json?limit=250&page=1", STORE_ROW)]


class PictureRecorder(PictureAdapter):
    """PictureAdapter that keeps the saved pictures its parser was handed."""

    handed: list[list[str]] = []

    def parse_specs(self, cap, content, category, mpn, name=None, images=None):  # type: ignore[override]
        self.handed.append(list(images or []))
        return super().parse_specs(cap, content, category, mpn, name)


def test_a_table_picture_another_publisher_served_is_left_out(tmp_path):
    """The page's table picture, on KDE's host, is sent on to the store: the picture is not handed to the parser as the page's
    table, and the run reports why."""
    picture = "https://www.kdedirect.com/products/tables/thrust.png"
    sess = Session()
    sess.add(KDE_PRODUCT, 200, PAGE)
    sess.redirect(picture, "https://readymaderc.com/images/thrust.png")
    sess.add("https://readymaderc.com/images/thrust.png", 200, b"\x89PNG synthetic", "image/png")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    PictureRecorder.handed = []
    register(PictureRecorder(name="kde_pictures_foreign", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", brand="KDE Direct",
                             product_url_patterns=(r"kdedirect\.com/products/",)))
    try:
        fr = Frontier(rt.settings.frontier_dir, "kde_pictures_foreign")
        fr.add(KDE_PRODUCT, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
        fr.save()
        rep = jobs.refresh_specs("kde_pictures_foreign", rt=rt)
    finally:
        REGISTRY.pop("kde_pictures_foreign", None)
    assert PictureRecorder.handed == [[]] and rep["candidates"] == 1
    assert rep["errors"] == [refusal_text(picture, "https://readymaderc.com/images/thrust.png", STORE_ROW)]


def test_a_stores_catalogue_another_publisher_served_gives_no_listing(tmp_path):
    """KDE's store catalogue sent on to ReadyMadeRC's: none of its prices is filed as KDE's, the store is reported with the host
    and its row, and its seed is not marked read."""
    page1 = "https://www.kdedirect.com/products.json?limit=250&page=1"
    there = "https://readymaderc.com/products.json?limit=250&page=1"
    sess = Session()
    sess.redirect(page1, there)
    sess.add(there, 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.refresh_listings(store="kde_store", rt=rt)
    (store,) = rep["stores"]
    assert (store["pages"], store["attached"], store["errors"]) == (0, 0, [refusal_text(page1, there, STORE_ROW)])
    assert not (rt.settings.listings_dir / "listings_latest.jsonl").exists() and Frontier(rt.settings.frontier_dir, "kde_store").records[page1].status != "fetched"


def test_an_exchange_rate_file_another_publisher_served_is_not_kept(tmp_path):
    ecb = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
    there = "https://www.kdedirect.com/eurofxref-daily.xml"  # synthetic: a host of another row
    sess = Session()
    sess.redirect(ecb, there)
    sess.add(there, 200, fixture_bytes("ecb.europa.eu", "eurofxref-daily.xml"), "text/xml")
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.refresh_fx(rt=rt)
    assert rep["error"] == refusal_text(ecb, there, "the register row of kdedirect.com (KDE Direct, manufacturer)", "www.ecb.europa.eu")
    assert "path" not in rep and not list(rt.settings.fx_dir.glob("*.json"))


# ---------------------------------------------------------------- an index reader reads a redirected page's links where the page was served
def as_relative(body: str, seed: str) -> str:
    """The saved page with every link to its own site written as a path ('/x' for 'https://www.<site>/x'), as many sites print them:
    synthetic, so a reader whose saved page spells its links in full shows how it reads a relative one."""
    origin = re.match(r"https?://[^/]+", seed)
    assert origin is not None
    bare = origin.group(0).split("://")[1].removeprefix("www.")
    for host in (bare, "www." + bare):
        for scheme in ("https", "http"):
            body = body.replace(f'="{scheme}://{host}/', '="/').replace(f"='{scheme}://{host}/", "='/")
    return body


def without_base_tag(body: str, seed: str) -> str:
    """The saved page without its `<base href>`: synthetic, so its links resolve against the page's own URL."""
    return re.sub(r"<base\b[^>]*>", "", body, flags=re.I)


def other_scheme(url: str) -> str:
    """The same address under the other scheme: a URL that served the page which no link of the page spells out."""
    return "http://" + url.removeprefix("https://") if url.startswith("https://") else "https://" + url.removeprefix("http://")


INDEX_PAGES = [  # (adapter, fixture directory, saved page, the seed it was read for, how the saved page is given)
    ("ardupilot_hw", "ardupilot.org", "common-autopilots_excerpt.html", "https://ardupilot.org/copter/docs/common-autopilots.html", None),
    ("benewake", "en.benewake.com", "IndustrialProduct_index_excerpt.html", "https://en.benewake.com/IndustrialProduct/index.html", None),
    ("lumenier", "lumenier.com", "collections_fiber-optic-solutions_excerpt.html", "https://www.lumenier.com/collections/fiber-optic-solutions", None),
    ("orqa", "orqafpv.com", "home_excerpt.html", "https://orqafpv.com/", None),
    ("px4_hw", "docs.px4.io", "flight_controller_index_excerpt.html", "https://docs.px4.io/main/en/flight_controller/", None),
    ("tbs", "team-blacksheep.com", "shop_cat_antennas-5g8-omni_excerpt.html", "https://www.team-blacksheep.com/shop/cat:fpv-equipment-antennas-5g8-omni-directional", None),
    ("uiuc", "m-selig.ae.illinois.edu", "propDB-volume-1_excerpt.html", "https://m-selig.ae.illinois.edu/props/volume-1/propDB-volume-1.html", None),
    ("happymodel", "happymodel.cn", "news-2_excerpt.html", "https://www.happymodel.cn/index.php/news-2/", as_relative),
    ("isdt", "isdt.co", "home_en_excerpt.html", "https://www.isdt.co/?lang=en", as_relative),
    ("matek", "mateksys.com", "products_excerpt.html", "https://www.mateksys.com/?page_id=2270", as_relative),
    ("radiolink", "radiolink.com", "home_excerpt.html", "https://www.radiolink.com/en", as_relative),
    ("mqtb", "miniquadtestbench.com", "motors_excerpt.html", "https://www.miniquadtestbench.com/motors/", without_base_tag),
]
# where a case's page was served, when not at the seed under the other scheme: mqtb's links are paths from the site root, which its
# own <base href> names; without it they lead to test pages only from a page served there
SERVED_AT = {"mqtb": "https://www.miniquadtestbench.com/"}


def test_every_index_reader_takes_the_url_that_served_its_page():
    """discovery hands each `index_entries` the URL that served the page as `base`, so every registered reader takes it."""
    import inspect

    readers = {name: a for name, a in REGISTRY.items() if getattr(a, "index_entries", None) is not None}
    assert len(readers) >= len(INDEX_PAGES) and all("base" in inspect.signature(a.index_entries).parameters for a in readers.values()), \
        [name for name, a in readers.items() if "base" not in inspect.signature(a.index_entries).parameters]
    assert {name for name, *_ in INDEX_PAGES} | {"holybro", "betaflight_targets", "tmotor_uav", "tarot"} >= set(readers), "a reader with no case here"


@pytest.mark.parametrize("name,fx,saved,seed,given", INDEX_PAGES, ids=[c[0] for c in INDEX_PAGES])  # not `page`: pytest-playwright's fixture
def test_an_index_reader_reads_relative_links_against_the_url_that_served_the_page(name, fx, saved, seed, given):
    """Each reader's saved index page (its own-site links written as paths where the saved page spells them in full; mqtb's
    without the `<base href>` that would decide instead): given `base`, every relative link resolves as it would on a page served
    at `base`, the entry for the page itself, where the reader files one, stays the seed's; without it they resolve against the
    seed. The served address is the seed under the other scheme (mqtb's: the site root), so the page's own identity (its listing,
    collection or volume) is the same and only the links can differ."""
    a = REGISTRY[name]
    body = fixture_text(fx, saved)
    body = given(body, seed) if given else body
    served = SERVED_AT.get(name) or other_scheme(seed)
    plain = [u for u, _ in a.index_entries(body, seed)]
    based = [u for u, _ in a.index_entries(body, seed, base=served)]
    assert based != plain, "the page has relative links, and base decides them"
    assert based == [seed if u == served else u for u, _ in a.index_entries(body, served)]


def test_the_readers_whose_links_are_full_urls_read_no_base():
    """Holybro's llms.txt, Betaflight's GitHub listings and T-Motor's UAV listing give every link in full (T-Motor's anchors are
    matched as full URLs), so `base` changes nothing; Tarot reads its listing's paths against `base` and keeps only tarotrc.com's
    English product pages, so on a page served elsewhere none is filed."""
    for name, fx, page, seed in (("holybro", "docs.holybro.com", "llms.txt", "https://docs.holybro.com/llms.txt"),
                                 ("tmotor_uav", "uav-en.tmotor.com", "listing_navigator_excerpt.html", "https://uav-en.tmotor.com/Multirotor/Motors/navigato/")):
        body = fixture_text(fx, page)
        a = REGISTRY[name]
        assert a.index_entries(body, seed, base="https://moved.example/a/") == a.index_entries(body, seed) != []
    betaflight = REGISTRY["betaflight_targets"]
    listing = json.dumps([{"type": "file", "name": "SPBE-SPEEDYBEEF405V4.config", "download_url": "https://raw.githubusercontent.com/betaflight/unified-targets/master/configs/default/SPBE-SPEEDYBEEF405V4.config"}])  # synthetic
    seed = "https://api.github.com/repos/betaflight/unified-targets/contents/configs/default"
    assert betaflight.index_entries(listing, seed, base="https://moved.example/a/") == betaflight.index_entries(listing, seed) != []
    tarot, frames = REGISTRY["tarot"], "http://www.tarotrc.com/Product/?Lang=en&CategoryId=5a531110-420e-421e-b99c-10265983987d"
    listing = fixture_text("tarotrc.com", "product-list_multi-copter-frame_excerpt.html")
    assert tarot.index_entries(listing, frames) != [] and tarot.index_entries(listing, frames, base="https://moved.example/Product/") == []


def test_discovery_hands_an_index_reader_the_url_that_served_the_page(tmp_path):
    """PX4's index seed answered from the same host under the other scheme: the boards it lists are filed where the page's links
    lead from there, and the index itself, PX4's list page, stays filed under its seed."""
    seed = "https://docs.px4.io/main/en/flight_controller/"
    served = other_scheme(seed)
    sess = Session()
    sess.redirect(seed, served, 301)
    sess.add(served, 200, fixture_text("docs.px4.io", "flight_controller_index_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("px4_hw", rt=rt)
    recs = Frontier(rt.settings.frontier_dir, "px4_hw").records
    boards = [u for u, r in recs.items() if not r.meta.get("list")]
    assert rep["errors"] == [] and len(boards) == 62 and all(u.startswith("http://docs.px4.io/main/en/flight_controller/") for u in boards)
    assert [u for u, r in recs.items() if r.meta.get("list")] == [seed] and {recs[u].parent_url for u in boards} == {seed}


# ---------------------------------------------------------------- the browser route, the fetch command and the hooks that read a redirected page
def test_a_browser_page_takes_the_row_of_the_host_where_it_ended_or_gives_no_record(tmp_path):
    """The browser twin of the spec-run case: a page the browser was sent on to cdn.shopify.com (the adapter's file host) gives a
    record under the CDN row (route http); one it was sent on to the ReadyMadeRC store is held with the host and its row."""
    rt = make_runtime(tmp_path, Session(), NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    rt.browser = FakeBrowser({CDN_PAGE: (kde_page().decode(), KDE_TITLE, 200), STORE_PAGE: (kde_page().decode(), KDE_TITLE, 200)},
                             redirects={KDE_CAN: CDN_PAGE, KDE_PRODUCT: STORE_PAGE})
    register(SourceAdapter(name="kde_browser_rows", hosts=("kdedirect.com",), file_hosts=("cdn.shopify.com",), publisher="KDE Direct", kind="manufacturer",
                           route=AccessRoute.BROWSER, brand="KDE Direct", product_url_patterns=(r"kdedirect\.com/products/",), wait_for="table", seeds=()))
    try:
        fr = Frontier(rt.settings.frontier_dir, "kde_browser_rows")
        for u in (KDE_CAN, KDE_PRODUCT):
            fr.add(u, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
        fr.save()
        rep = jobs.refresh_specs("kde_browser_rows", rt=rt)
    finally:
        REGISTRY.pop("kde_browser_rows", None)
    assert (rep["fetched"], rep["candidates"], rep["held"]) == (2, 1, [{"url": KDE_PRODUCT, "why": refusal_text(KDE_PRODUCT, STORE_PAGE, STORE_ROW)}])
    (src,) = json.loads(Path(rep["candidates_file"]).read_text())["sources"]
    assert (src["url"], src["access"]) == (CDN_PAGE, "http") and sorted(rt.browser.visited) == sorted([KDE_CAN, CDN_PAGE, KDE_PRODUCT, STORE_PAGE])


def test_the_fetch_command_lets_the_adapters_hosts_speak_for_its_publisher(tmp_path, monkeypatch, capsys):
    """`fetch` names the hosts of the adapter that reads the URL: KDE's page sent on to cdn.shopify.com, KDE's file host, is
    written as KDE's under the CDN row; one sent on to the store is refused and nothing is written. The variants path
    re-points each record to the URL that served it."""
    sess = Session()
    sess.redirect(KDE_CAN, CDN_PAGE)
    sess.add(CDN_PAGE, 200, kde_page())
    sess.redirect(KDE_PRODUCT, STORE_PAGE)
    sess.add(STORE_PAGE, 200, kde_page())
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={KDE_HOST: fixture_text("kdedirect.com", "robots.txt")})
    monkeypatch.setattr(jobs, "runtime", lambda *args, **kwargs: rt)
    args = ["--category", "motor", "--brand", "KDE Direct", "--mpn", "KDE6213XF-108", "--publisher", "KDE Direct"]
    from rotorforge_engine.catalog.ingest.base import read_candidates
    from rotorforge_scrape import cli

    out = tmp_path / "cdn.json"
    assert cli.main(["fetch", "--url", KDE_CAN, *args, "--out", str(out)]) == 0
    srcs, items = read_candidates(out)
    assert [(s.url, s.access.value) for s in srcs] == [(CDN_PAGE, "http")] and [c["mpn"] for c in items] == ["KDE6213XF-108"]
    capsys.readouterr()
    refused = tmp_path / "store.json"
    assert cli.main(["fetch", "--url", KDE_PRODUCT, *args, "--out", str(refused)]) == 2
    assert capsys.readouterr().out.strip() == f"refused: {refusal_text(KDE_PRODUCT, STORE_PAGE, STORE_ROW)}" and not refused.exists()
    sess.redirect(OLD, KDE_PRODUCT, 301)
    sess.add(KDE_PRODUCT, 200, kde_page())
    recs = http.fetch_and_ingest_variants(rt.fetcher, OLD, "motor", "KDE Direct", "KDE6213XF-108", "KDE Direct")
    assert recs and all(r.source is not None and r.source.url == KDE_PRODUCT and r.source.access.value == "structured" for r in recs)
    assert all(f"Requested as {OLD}; the request ended at {KDE_PRODUCT}, which served this content" in r.notes for r in recs)


def test_the_hooks_that_read_a_redirected_page_get_the_url_that_served_it(tmp_path):
    """miniquadtestbench's motors index and a test page, each answered from the same host under the other scheme (their saved
    pages with their links written as paths and no `<base href>`): the index's next page, which its pager names, and the
    full-results page the test page links, which `linked_pages` names, are read against the URL that served the page."""
    from rotorforge_scrape.adapters.databases.mqtb import INDEX

    five33 = "https://www.miniquadtestbench.com/five33-headsup-2207-1950kv.html"
    index_page = without_base_tag(as_relative(fixture_text("miniquadtestbench.com", "motors_excerpt.html"), INDEX), INDEX)
    test_page = without_base_tag(as_relative(fixture_text("miniquadtestbench.com", "five33-headsup-2207-1950kv_excerpt.html"), five33), five33)
    sess = Session()
    sess.redirect(INDEX, other_scheme(INDEX), 301)
    sess.add(other_scheme(INDEX), 200, index_page)
    sess.redirect(five33, other_scheme(five33), 301)
    sess.add(other_scheme(five33), 200, test_page)
    rt = make_runtime(tmp_path, sess, NOW)
    next_page = REGISTRY["mqtb"].pager(index_page, other_scheme(INDEX), 1)
    assert next_page is not None and next_page.startswith("http://") and REGISTRY["mqtb"].pager(index_page, INDEX, 1) == "https://" + next_page.removeprefix("http://")
    jobs.discover("mqtb", rt=rt)
    assert sess.urls()[:3] == [INDEX, other_scheme(INDEX), next_page], "the next page is the one the served page names"
    fr = Frontier(rt.settings.frontier_dir, "mqtb")
    fr.add(five33, "product", meta={"category": "motor", "mpn": "HEADSUP-2207-1950KV", "title": "Five33 Headsup 2207 1950KV"})
    fr.save()
    jobs.refresh_specs("mqtb", rt=rt)
    linked = [u for u, r in Frontier(rt.settings.frontier_dir, "mqtb").records.items() if r.parent_url == five33]
    assert linked == ["http://www.miniquadtestbench.com/assets/components/motordata/motorinfo.php?uid=287"]
