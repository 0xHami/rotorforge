"""Package acq-jobs on the fake session and saved pages, no network: a request that gets no response fails one record, never
the run, and a host that stops answering sits out the rest of it (SCR-039); a page whose frontier entry lacks the category or
the MPN is named from the page, another maker's page is held, and an exception in an adapter's own code holds one record
(SCR-040); a reparse runs the parsers again over the saved captures without a single request, paid or not (SCR-042). The
network failures are the ones the live run of 2026-11-07 met: the server closing the connection without a response
(shop.emaxmodel.com), a reset (raw.githubusercontent.com) and timeouts; the APC index is the body that run saved."""
from __future__ import annotations

import importlib.util
import json
import random
import sys
from datetime import UTC, datetime, timedelta
from http.client import RemoteDisconnected
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests
import urllib3

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_scrape import cli, jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, register
from rotorforge_scrape.adapters.base import SourceAdapter, same_brand
from rotorforge_scrape.capture import CaptureStore
from rotorforge_scrape.frontier import Frontier, FrontierRecord
from rotorforge_scrape.http import HttpFetcher, NetworkError
from rotorforge_scrape.pacing import HostPaused, Pacer
from rotorforge_scrape.robots import RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FIXTURES, FakeClock, FakeSession, fixture_bytes, fixture_text, make_runtime, settings_for

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
KDE_HOST = "www.kdedirect.com"
KDE_PJ1 = "https://www.kdedirect.com/products.json?limit=250&page=1"
KDE_PJ1_OF3 = "https://www.kdedirect.com/products.json?limit=3&page=1"  # kdedirect.com/products_limit3.json was read at this page size
KDE_PJ2_OF3 = "https://www.kdedirect.com/products.json?limit=3&page=2"
KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"
KDE_TITLE = "KDE6213XF-108 | UAS BLDC Brushless Motor | KDE Direct"  # the saved page's <title>; it carries no JSON-LD, Open Graph title or <h1>
KDE_SHEET = "https://cdn.shopify.com/s/files/1/0496/8205/files/KDE6213-108kV.pdf?v=1751908581"  # the performance sheet, one of five datasheets the page links
KDE_ESC = "https://www.kdedirect.com/products/kde-125uvc-usa"  # due first (URL order); the fake answers 404 unless a test says otherwise
KDE_CAN = "https://www.kdedirect.com/products/kdecan-kit-v2"  # due last
EMAX_PJ1 = "https://shop.emaxmodel.com/products.json?limit=250&page=1"
APC_INDEX = "https://www.apcprop.com/technical-information/performance-data/"
IFLIGHT_PAGE = "https://shop.iflight.com/xing2-2207-4s-6s-fpv-motor-unibell-pro1464"
IFLIGHT_VARIANT = "https://shop.iflight.com/index.php?route=product/product&product_id=3371"  # listed in the page's ProductGroup; the URL names nothing
TMOTOR_CATEGORY = "https://store.tmotor.com/categorys/agricultural-uav-motor-p-type"
UAV_PRODUCT = "https://uav-en.tmotor.com/2018/navigato_0402/41.html"  # the MN601-S page: its test tables are pictures
CNHL_PJ1 = "https://chinahobbyline.com/products.json?limit=250&page=1"
CNHL_6S = "https://chinahobbyline.com/products/cnhl-speedy-pizza-2200mah-6s-120c-lipo-battery"
SB_FC = "https://www.speedybee.com/speedybee-f7-v3-flight-controller/"
UAV_META = {"title": "MN601-S", "mpn": "MN601-S", "category": "motor"}  # what the listing page names it (tmotor_uav.index_entries)
KDE_PAGE_NOTE = "category motor from the page title, MPN KDE6213XF-108 from the page title"  # what the KDE page's markup names


# ---------------------------------------------------------------- the network failures of the live run, as a session raises them
def dropped(url: str):
    """shop.emaxmodel.com, 2026-11-07: the server closed the connection without a response."""
    raise requests.exceptions.ConnectionError(urllib3.exceptions.ProtocolError("Connection aborted.", RemoteDisconnected("Remote end closed connection without response")))


def reset(url: str):
    """raw.githubusercontent.com, 2026-11-07: urllib3's ProtocolError for a connection reset by the peer."""
    raise urllib3.exceptions.ProtocolError("Connection aborted.", ConnectionResetError(104, "Connection reset by peer"))


def timed_out(url: str):
    raise requests.exceptions.ReadTimeout(f"HTTPSConnectionPool(host='{urlsplit(url).netloc}', port=443): Read timed out. (read timeout=60.0)")


def chunked(url: str):
    raise requests.exceptions.ChunkedEncodingError("Connection broken: IncompleteRead(0 bytes read)")


def socket_timeout(url: str):
    raise TimeoutError("timed out")


def fails_once(fail, then):
    """A route that fails with `fail` on its first request and answers `then` (status, body, headers) afterwards."""
    seen: list[str] = []

    def route(url: str):
        seen.append(url)
        if len(seen) == 1:
            fail(url)
        return then

    return route


class NoNetwork:
    """A session that fails the test on any use: a reparse reads the capture store and nothing else."""

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        raise AssertionError(f"a reparse must not request anything; it asked for {url}")


def kde_session() -> FakeSession:
    s = FakeSession()
    s.add(KDE_PJ1, 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    s.add(KDE_PRODUCT, 200, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"), ETag='"v1"')
    return s


def kde_fetcher(tmp_path, session, **over) -> tuple[HttpFetcher, Pacer, FakeClock]:
    s = settings_for(tmp_path, **over)
    rc = RobotsCache(None)
    clock = FakeClock()
    pacer = Pacer(s, rc, clock=clock, sleep=clock.sleep, rng=random.Random(1))
    return HttpFetcher(s, CaptureStore(s.raw_dir), pacer, rc, Register(), session), pacer, clock


def file_one(rt, source: str, url: str, meta: dict) -> None:
    fr = Frontier(rt.settings.frontier_dir, source)
    fr.add(url, "product", meta=meta)
    fr.save()


def blank_pdf() -> bytes:
    """A one-page PDF with nothing on its page, built here because no datasheet is saved: it states no figure, so the candidate
    the engine makes of it has no fields, and only its naming is under test."""
    objects = (b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>")
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(pdf)


# ================================================================= SCR-039: network errors fail one record, not the run
def test_a_dropped_connection_is_retried_once_after_the_hosts_pacing_delay(tmp_path):
    sess = FakeSession()
    sess.routes[KDE_PRODUCT] = fails_once(dropped, (200, fixture_bytes("kdedirect.com", "product_kde6213xf-108_excerpt.html"), {"Content-Type": "text/html"}))
    f, pacer, clock = kde_fetcher(tmp_path, sess)
    r = f.fetch(KDE_PRODUCT)
    assert r.status == 200 and r.capture is not None and sess.urls() == [KDE_PRODUCT, KDE_PRODUCT]
    assert len(clock.slept) == 1 and 3.0 <= clock.slept[0] <= 8.0, "the retry waits the manufacturer delay from the failure, through the injected sleep"
    assert f.log[0]["action"] == "retry" and f.log[0]["status"] is None and "RemoteDisconnected" in f.log[0]["error"] and f.log[1]["status"] == 200
    st = pacer.state(KDE_HOST)
    assert st.requests == 2 and st.network_failures == 0 and st.run_paused is None  # the retry is a request like any other; it answered


@pytest.mark.parametrize("fail,name", [(dropped, "ConnectionError"), (timed_out, "ReadTimeout"), (chunked, "ChunkedEncodingError"), (reset, "ProtocolError"),
                                       (socket_timeout, "TimeoutError")])
def test_every_kind_of_missing_response_becomes_one_network_error_after_one_retry(tmp_path, fail, name):
    sess = FakeSession({KDE_PRODUCT: fail})
    f, pacer, _clock = kde_fetcher(tmp_path, sess)
    with pytest.raises(NetworkError) as err:
        f.fetch(KDE_PRODUCT)
    e = err.value
    assert e.url == KDE_PRODUCT and e.host == KDE_HOST and e.paused is None and str(e).startswith(f"{KDE_PRODUCT}: {name}: ") and "no response after one retry" in str(e)
    assert type(e.__cause__).__name__ == name and sess.urls() == [KDE_PRODUCT, KDE_PRODUCT] and pacer.state(KDE_HOST).network_failures == 1
    assert [x["action"] for x in f.log] == ["retry", "network error"]


def test_an_unchecked_fetch_retries_once_too_without_robots_or_the_count(tmp_path):
    sess = FakeSession({KDE_PRODUCT: dropped})
    f, pacer, clock = kde_fetcher(tmp_path, sess)
    robots_reads: list[str] = []
    f.robots = pacer.robots = RobotsCache(lambda url: robots_reads.append(url) or (404, ""))
    with pytest.raises(NetworkError) as err:
        f.fetch(KDE_PRODUCT, check=False)
    assert err.value.paused is None and sess.urls() == [KDE_PRODUCT, KDE_PRODUCT] and len(clock.slept) == 1 and 3.0 <= clock.slept[0] <= 8.0 and robots_reads == []
    assert pacer.state(KDE_HOST).network_failures == 0 and pacer.state(KDE_HOST).requests == 0  # outside the pacer, as unchecked fetches are


def test_network_failures_in_a_row_take_the_host_out_of_the_run(tmp_path):
    other = "https://www.kdedirect.com/products/kde-other"
    sess = kde_session()
    sess.routes[KDE_ESC] = timed_out
    sess.routes[other] = dropped
    f, pacer, _clock = kde_fetcher(tmp_path, sess, max_network_failures=2)
    with pytest.raises(NetworkError):
        f.fetch(KDE_ESC)
    assert pacer.state(KDE_HOST).network_failures == 1
    assert f.fetch(KDE_PRODUCT).status == 200 and pacer.state(KDE_HOST).network_failures == 0, "a response ends the run of failures"
    with pytest.raises(NetworkError) as first:
        f.fetch(other)
    assert first.value.paused is None
    with pytest.raises(NetworkError) as second:
        f.fetch(KDE_ESC)
    paused = second.value.paused
    assert paused.startswith("2 requests in a row got no response (SCRAPE_MAX_NETWORK_FAILURES=2); the last: ReadTimeout: ") and f"{KDE_HOST} sits out the rest of this run" in str(second.value)
    calls = len(sess.calls)
    with pytest.raises(HostPaused, match="sits out the rest of this run"):
        f.fetch(KDE_PRODUCT)
    assert len(sess.calls) == calls, "nothing more is requested from a paused host"
    assert {r["host"]: r for r in pacer.report()}[KDE_HOST]["run_paused"] == paused


def test_the_limit_is_a_setting_with_its_environment_name_in_env_example():
    assert ScrapeSettings().max_network_failures == 5 and ScrapeSettings.from_env({}).max_network_failures == 5
    assert ScrapeSettings.from_env({"SCRAPE_MAX_NETWORK_FAILURES": "3"}).max_network_failures == 3
    assert ScrapeSettings.from_env({"SCRAPE_MAX_NETWORK_FAILURES": ""}).max_network_failures == 5  # empty means unset, as for every variable
    lines = (REPO_ROOT / ".env.example").read_text().splitlines()
    i = lines.index("SCRAPE_MAX_NETWORK_FAILURES=")
    assert lines[i - 1].startswith("# ") and "default 5" in lines[i - 1]


def test_refresh_specs_fails_one_record_per_network_error_and_goes_on(tmp_path):
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("kde", rt=rt)
    sess.routes[KDE_ESC] = dropped  # due first: the connection drops on both attempts
    sess.routes[KDE_CAN] = timed_out  # due last: times out on both attempts
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 1 and rep["failed"] == 2 and rep["blocked"] == 0 and rep["left_due"] == 0 and rep["paused_hosts"] == {}
    assert len(rep["errors"]) == 2 and rep["errors"][0].startswith(f"NetworkError: {KDE_ESC}: ConnectionError: ") and "Remote end closed connection without response" in rep["errors"][0]
    assert rep["errors"][1].startswith(f"NetworkError: {KDE_CAN}: ReadTimeout: ")
    fr = Frontier(rt.settings.frontier_dir, "kde")
    for u in (KDE_ESC, KDE_CAN):
        r = fr.records[u]
        assert r.status == "discovered" and r.failures == 1 and r.note.startswith("NetworkError: ") and r.next_due == (NOW + timedelta(hours=24)).isoformat(timespec="seconds")
        assert sess.urls().count(u) == 2  # one retry each, no more
    assert fr.records[KDE_PRODUCT].status == "fetched"
    # within the backoff the next run asks for neither (a record that never got a first answer waits too); after it, both are due
    assert not fr.records[KDE_ESC].is_due(NOW + timedelta(hours=23)) and fr.records[KDE_ESC].is_due(NOW + timedelta(hours=24))
    rt.now = NOW + timedelta(hours=23)
    before = len(sess.calls)
    jobs.refresh_specs("kde", rt=rt)
    assert not {KDE_ESC, KDE_CAN} & set(sess.urls()[before:])


def test_a_failed_record_waits_out_its_backoff_even_before_its_first_fetch(tmp_path):
    """The frontier's rule for every failure (a refusal, an error status, no response), as the `crawl_frontier` table has it: a
    discovered record is due at once; once failed it waits 24 h times its failure count, though it was never fetched."""
    fr = Frontier(tmp_path, "kde")
    rec = fr.add(KDE_PRODUCT, "product")
    assert rec.is_due(NOW)
    fr.mark_failed(KDE_PRODUCT, "AccessDenied: www.kdedirect.com has no register row", NOW)
    assert rec.status == "discovered" and not rec.is_due(NOW + timedelta(hours=23)) and rec.is_due(NOW + timedelta(hours=24))
    fr.mark_failed(KDE_PRODUCT, "HTTP 503", NOW + timedelta(hours=24))
    assert not rec.is_due(NOW + timedelta(hours=71)) and rec.is_due(NOW + timedelta(hours=72))
    fr.mark_blocked(KDE_PRODUCT, "HTTP 403")
    assert not rec.is_due(NOW + timedelta(days=365))


def test_a_host_that_stops_answering_sits_out_the_run_and_the_report_says_so(tmp_path, monkeypatch, capsys):
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW, max_network_failures=2)
    jobs.discover("kde", rt=rt)
    for u in (KDE_ESC, KDE_PRODUCT, KDE_CAN):
        sess.routes[u] = reset
    monkeypatch.setattr(jobs, "runtime", lambda settings=None, session=None, now=None: rt)
    assert cli.main(["specs", "--source", "kde"]) == 2, "the CLI ends with the report and exit 2, never a traceback"
    rep = json.loads(capsys.readouterr().out)
    assert rep["failed"] == 2 and rep["left_due"] == 1 and rep["candidates"] == 0 and list(rep["paused_hosts"]) == [KDE_HOST]
    assert "2 requests in a row got no response" in rep["paused_hosts"][KDE_HOST] and "Connection reset by peer" in rep["paused_hosts"][KDE_HOST]
    assert sess.urls().count(KDE_CAN) == 0 and len([u for u in sess.urls() if "/products/" in u]) == 4  # two records, two attempts each
    can = Frontier(rt.settings.frontier_dir, "kde").records[KDE_CAN]
    assert can.status == "discovered" and can.failures == 0 and can.is_due(NOW), "a record of the paused host waits for the next run"


def undecodable(url: str):
    """requests' ContentDecodingError: a body its server says is gzip that does not decode. Neither answered nor missing a
    response, so none of the network errors."""
    raise requests.exceptions.ContentDecodingError("Received response with content-encoding: gzip, but failed to decode it.")


UNDECODABLE = "ContentDecodingError: Received response with content-encoding: gzip, but failed to decode it."


def test_a_request_that_fails_past_the_network_errors_fails_its_record_and_the_run_goes_on(tmp_path, monkeypatch, capsys):
    """SCR-058: a request requests fails otherwise than with a network error is logged ('request failed', requests' own words),
    never retried and never counted against the host; the spec refresh fails that record with the frontier's backoff and goes on
    to the next (exit 0, the failure listed), and discovery names the URL and the reason (exit 2), never a traceback."""
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("kde", rt=rt)
    sess.routes[KDE_PRODUCT] = undecodable
    monkeypatch.setattr(jobs, "runtime", lambda settings=None, session=None, now=None: rt)
    assert cli.main(["specs", "--source", "kde"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["failed"] == 1 and f"RequestFailed: {KDE_PRODUCT}: {UNDECODABLE} (the request failed; not retried)" in rep["errors"]
    assert sess.urls().count(KDE_PRODUCT) == 1 and KDE_CAN in sess.urls(), "not retried, and the record after it is read"
    assert [e for e in rt.fetcher.log if e["url"] == KDE_PRODUCT] == [{"url": KDE_PRODUCT, "status": None, "action": "request failed", "error": UNDECODABLE}]
    assert rt.fetcher.pacer.state(KDE_HOST).network_failures == 0 and not rt.fetcher.pacer.state(KDE_HOST).blocked
    rec = Frontier(rt.settings.frontier_dir, "kde").records[KDE_PRODUCT]
    assert rec.status == "discovered" and rec.failures == 1 and not rec.is_due(NOW + timedelta(hours=23)) and rec.is_due(NOW + timedelta(hours=24))
    sess.routes[KDE_PJ1] = undecodable
    assert cli.main(["discover", "--source", "kde"]) == 2
    rep = json.loads(capsys.readouterr().out)
    assert rep["errors"] == [f"RequestFailed: {KDE_PJ1}: {UNDECODABLE} (the request failed; not retried)"] and sess.urls().count(KDE_PJ1) == 2


def test_whatever_ends_refresh_specs_the_records_already_read_are_kept(tmp_path):
    """A fault outside every handled case (here the session raising ValueError on the last record) still leaves the frontier and
    the candidates of the records already read saved together, so nothing read is lost or read again."""
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("kde", rt=rt)

    def fault(url: str):
        raise ValueError("a fault in our own code")

    sess.routes[KDE_CAN] = fault  # due last, after the ESC (404) and the motor page
    with pytest.raises(ValueError, match="a fault in our own code"):
        jobs.refresh_specs("kde", rt=rt)
    fr = Frontier(rt.settings.frontier_dir, "kde")
    assert (fr.records[KDE_ESC].status, fr.records[KDE_PRODUCT].status, fr.records[KDE_CAN].status) == ("gone", "fetched", "discovered")
    files = list(rt.settings.candidates_dir.glob("kde_*.json"))
    assert len(files) == 1 and [c["mpn"] for c in read_candidates(files[0])[1]] == ["KDE6213XF-108"]


def test_discover_reports_why_a_url_was_not_read_and_goes_on(tmp_path, monkeypatch, capsys):
    # EMAX: the shop's products.json drops the connection on both attempts; the directory sitemap answers, so the second seed is filed
    sess = FakeSession()
    sess.routes[EMAX_PJ1] = dropped
    sess.add("https://emaxmodel.com/sitemap.xml", 200, fixture_bytes("emaxmodel.com", "sitemap_excerpt.xml"), "application/xml")
    sess.add(APC_INDEX, 200, fixture_bytes("apcprop.com", "performance-data_2026-11-07_excerpt.html"), "text/html; charset=UTF-8")
    sess.add(KDE_PJ1, 403, b"")
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("emax", rt=rt)
    assert rep["added"] == 21 and len(rep["errors"]) == 1 and rep["paused_hosts"] == {}
    assert rep["errors"][0].startswith(f"NetworkError: {EMAX_PJ1}: ConnectionError: ") and "RemoteDisconnected" in rep["errors"][0] and sess.urls().count(EMAX_PJ1) == 2
    # APC: the body the live run saved and reported as "not fetched". Cloudflare's passive script on it is no challenge (only
    # /cdn-cgi/challenge-platform/h/ marks one), so the page is read and its PER3 links are filed
    rep = jobs.discover("apc", rt=rt)
    apc = Frontier(rt.settings.frontier_dir, "apc").records.values()
    assert rep["errors"] == [] and rep["added"] == 24 and all(r.kind == "dat" and r.parent_url == APC_INDEX for r in apc)
    # KDE: products.json is refused with a 403; the CLI prints the report, which names the block, and exits 2
    monkeypatch.setattr(jobs, "runtime", lambda settings=None, session=None, now=None: rt)
    assert cli.main(["discover", "--source", "kde"]) == 2
    rep = json.loads(capsys.readouterr().out)
    assert rep["added"] == 0 and rep["errors"] == [f"Blocked: {KDE_PJ1}: HTTP 403"] and rep["frontier"]["total"] == 0


@pytest.mark.parametrize("fail,name", [(timed_out, "ReadTimeout"), (socket_timeout, "TimeoutError")])
def test_discover_reports_a_timeout_and_goes_on(tmp_path, monkeypatch, capsys, fail, name):
    """A timeout during discovery (requests' read timeout, or the socket's own): a products.json page and an index-page seed
    that time out on both attempts are each reported with the exception's type and message, discovery goes on with the next
    seed, and the CLI ends with the report and exit 2."""
    sess = FakeSession({EMAX_PJ1: fail, APC_INDEX: fail})
    sess.add("https://emaxmodel.com/sitemap.xml", 200, fixture_bytes("emaxmodel.com", "sitemap_excerpt.xml"), "application/xml")
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("emax", rt=rt)
    assert rep["added"] == 21 and len(rep["errors"]) == 1 and rep["paused_hosts"] == {} and sess.urls().count(EMAX_PJ1) == 2, "the directory sitemap, the second seed, is read"
    assert rep["errors"][0].startswith(f"NetworkError: {EMAX_PJ1}: {name}: ") and rep["errors"][0].endswith("(no response after one retry)")
    monkeypatch.setattr(jobs, "runtime", lambda settings=None, session=None, now=None: rt)
    assert cli.main(["discover", "--source", "apc"]) == 2
    rep = json.loads(capsys.readouterr().out)
    assert rep["added"] == 0 and rep["frontier"]["total"] == 0 and sess.urls().count(APC_INDEX) == 2
    assert len(rep["errors"]) == 1 and rep["errors"][0].startswith(f"NetworkError: {APC_INDEX}: {name}: ")


def test_a_host_that_stops_answering_during_discovery_sits_out_the_run(tmp_path):
    """T-Motor's category seeds all time out: the first two are each asked for twice, the host then sits out the rest of the
    run, and every later seed is reported with that reason without a request."""
    sess = FakeSession({"https://store.tmotor.com/*": timed_out})
    rt = make_runtime(tmp_path, sess, NOW, max_network_failures=2)
    seeds = REGISTRY["tmotor"].seeds
    rep = jobs.discover("tmotor", rt=rt)
    assert len(seeds) > 2 and sess.urls() == [seeds[0], seeds[0], seeds[1], seeds[1]] and rep["added"] == 0 and len(rep["errors"]) == len(seeds)
    paused = rep["paused_hosts"]["store.tmotor.com"]
    assert paused.startswith("2 requests in a row got no response (SCRAPE_MAX_NETWORK_FAILURES=2); the last: ReadTimeout: ")
    assert rep["errors"][0].startswith(f"NetworkError: {seeds[0]}: ReadTimeout: ") and rep["errors"][1].endswith(f"store.tmotor.com sits out the rest of this run: {paused}")
    assert rep["errors"][2:] == [f"{s}: HostPaused: store.tmotor.com sits out the rest of this run: {paused}" for s in seeds[2:]]


@pytest.mark.parametrize("fail,line,asks", [((500, b"", {}), "{url}: HTTP 500", 1), (timed_out, "NetworkError: {url}: ReadTimeout: ", 2)], ids=["error-status", "timeout"])
def test_discovery_reports_a_failing_child_sitemap_but_not_one_that_does_not_exist(tmp_path, fail, line, asks):
    """A child sitemap that answers an error status, or times out on both attempts, is reported; the six other children answer
    404 here and are no error, and each of them is still asked for."""
    products_child = "https://www.kdedirect.com/sitemap_products_1.xml?from=368759651&to=9738641342689"
    sess = FakeSession({products_child: fail})
    sess.add("https://www.kdedirect.com/sitemap.xml", 200, fixture_bytes("kdedirect.com", "sitemap.xml"), "application/xml")
    rt = make_runtime(tmp_path, sess, NOW)
    register(SourceAdapter(name="kde_sitemap_test", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", seeds=("https://www.kdedirect.com/sitemap.xml",),
                           product_url_patterns=(r"kdedirect\.com/products/",), brand="KDE Direct"))
    try:
        rep = jobs.discover("kde_sitemap_test", rt=rt)
    finally:
        REGISTRY.pop("kde_sitemap_test", None)
    assert len(rep["errors"]) == 1 and rep["errors"][0].startswith(line.format(url=products_child)) and rep["paused_hosts"] == {}
    assert sess.urls().count(products_child) == asks and len(set(sess.urls())) == 8  # the index and its seven children


def test_refresh_listings_fails_the_store_not_the_run_on_a_network_error(tmp_path):
    sess = FakeSession({KDE_PJ1: timed_out})
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.refresh_listings(store="kde_store", rt=rt)
    store = rep["stores"][0]
    assert store["pages"] == 0 and len(store["errors"]) == 1 and store["errors"][0].startswith(f"NetworkError: {KDE_PJ1}: ReadTimeout: ") and rep["paused_hosts"] == {}
    seed = Frontier(rt.settings.frontier_dir, "kde_store").records[KDE_PJ1]
    assert seed.status == "discovered" and seed.failures == 1 and seed.next_due == (NOW + timedelta(hours=24)).isoformat(timespec="seconds")
    assert not (rt.settings.listings_dir / "listings_latest.jsonl").exists()


def test_a_store_read_in_part_is_not_marked_fetched(tmp_path, monkeypatch):
    """KDE's saved catalogue page was read with `limit=3` and holds three products: at a page size of 3 it is a full page, so
    page 2 is asked for, and page 2 never answers. The store waits out the backoff, the listings matched on page 1 are kept, and
    no listing is judged stale from a catalogue read in part."""
    monkeypatch.setattr(jobs, "SHOPIFY_PAGE_SIZE", 3)
    sess = FakeSession({KDE_PJ2_OF3: dropped})
    sess.add(KDE_PJ1_OF3, 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.refresh_listings(store="kde_store", rt=rt)
    store = rep["stores"][0]
    # two of the page's three products are served parts: the KDE6213XF-108 motor and the KDE-125UVC-USA ESC (CAT-071)
    assert sess.urls() == [KDE_PJ1_OF3, KDE_PJ2_OF3, KDE_PJ2_OF3] and store["pages"] == 1 and store["candidates"] == 3 and store["attached"] == 2
    assert len(store["errors"]) == 1 and store["errors"][0].startswith(f"NetworkError: {KDE_PJ2_OF3}: ConnectionError: ") and store["write"]["newly_stale"] == 0
    seed = Frontier(rt.settings.frontier_dir, "kde_store").records[KDE_PJ1_OF3]
    assert seed.status != "fetched" and seed.failures == 1 and seed.next_due == (NOW + timedelta(hours=24)).isoformat(timespec="seconds")
    kept = [json.loads(line) for line in (rt.settings.listings_dir / "listings_latest.jsonl").read_text().splitlines()]
    assert sorted((r["store"], r["url"]) for r in kept) == [("kde_store", "https://www.kdedirect.com/products/kde-125uvc-usa"), ("kde_store", KDE_PRODUCT)]



@pytest.mark.parametrize("body,error", [(b"<html><body>Shop</body></html>", "JSONDecodeError: Expecting value: line 1 column 1 (char 0)"),
                                        (b"[]", "ValueError: the JSON holds list, not a products list"),
                                        (b'{"products": null}', "ValueError: the JSON holds products: NoneType, not a products list")])
def test_discovery_survives_a_products_json_of_another_shape(tmp_path, monkeypatch, capsys, body, error):
    """SCR-057: at a page size of 3 KDE's saved page 1 is full, so page 2 is asked for; an HTML page, a bare list or a null product
    list there is one error line naming the URL and the reason, the walk stops (no page 3), page 1's three products are filed and
    saved, and the CLI exits 2 with the report, never a traceback. The listings walk of the same store stops on it the same way."""
    monkeypatch.setattr(jobs, "SHOPIFY_PAGE_SIZE", 3)
    sess = FakeSession()
    sess.add(KDE_PJ1_OF3, 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    sess.add(KDE_PJ2_OF3, 200, body, "application/json")
    rt = make_runtime(tmp_path, sess, NOW)
    monkeypatch.setattr(jobs, "runtime", lambda settings=None, session=None, now=None: rt)
    assert cli.main(["discover", "--source", "kde"]) == 2
    rep = json.loads(capsys.readouterr().out)
    assert rep["errors"] == [f"{KDE_PJ2_OF3}: not a products.json page ({error})"] and sess.urls() == [KDE_PJ1_OF3, KDE_PJ2_OF3]
    assert rep["added"] == 3 and len(Frontier(rt.settings.frontier_dir, "kde").records) == 3
    store = jobs.refresh_listings(store="kde_store", rt=rt)["stores"][0]
    assert store["pages"] == 1 and store["errors"] == [f"{KDE_PJ2_OF3}: not a products.json page ({error})"] and store["attached"] == 2

# ================================================================= SCR-040: name a page from the page
def test_name_from_page_reads_the_saved_iflight_page():
    a = REGISTRY["iflight"]
    html = fixture_text("shop.iflight.com", "product_xing2-2207_excerpt.html")
    assert a.category_of(IFLIGHT_VARIANT) is None and a.mpn_of(None, None, "index.php") is None  # the URL alone names nothing
    named = a.name_from_page(html, IFLIGHT_VARIANT)
    assert named == {"title": "XING2 2207 4S 6S FPV Motor", "category": "motor", "mpn": "XING2 2207",
                     "named_by": {"category": "JSON-LD Product name", "mpn": "JSON-LD Product name"}, "held": None}


def test_refresh_specs_names_the_saved_iflight_page_from_an_empty_frontier_entry(tmp_path):
    sess = FakeSession()
    sess.add(IFLIGHT_PAGE, 200, fixture_text("shop.iflight.com", "product_xing2-2207_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"shop.iflight.com": fixture_text("shop.iflight.com", "robots.txt")})
    file_one(rt, "iflight", IFLIGHT_PAGE, {})
    rep = jobs.refresh_specs("iflight", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 2 and rep["named_from_page"] == 1 and rep["held"] == [] and rep["errors"] == []  # one per KV (CAT-033)
    sources, comps = read_candidates(rep["candidates_file"])
    c = comps[0]
    assert [x["mpn"] for x in comps] == ["XING2 2207 1855KV", "XING2 2207 2755KV"]
    assert (c["brand"], c["category"], c["mpn"], c["name"]) == ("iFlight", "motor", "XING2 2207 1855KV", "XING2 2207 4S 6S FPV Motor 1855KV")
    assert c["kv"] == 1855 and c["mass_g"] == 31.6 and c["provenance"]["kv"]["derivation"] == "parsed_html" and sources[0].url == IFLIGHT_PAGE
    assert c["notes"].startswith("Named from the page: category motor from the JSON-LD Product name, MPN XING2 2207 from the JSON-LD Product name; one of 2 KV variants")
    assert Frontier(rt.settings.frontier_dir, "iflight").records[IFLIGHT_PAGE].meta == {}, "the frontier keeps what discovery knew; the page is read again next time"


def test_the_naming_note_is_written_once_whatever_the_engine_writer_copies(tmp_path, monkeypatch):
    """The engine's writer may fill a component's `notes` with the unmapped keys only or with the record's notes ahead of them;
    either way the candidates file carries the naming note once, at the head."""
    from rotorforge_engine.catalog.ingest.base import CandidateRecord

    def notes_written(run: str) -> str:
        sess = FakeSession()
        sess.add(IFLIGHT_PAGE, 200, fixture_text("shop.iflight.com", "product_xing2-2207_excerpt.html"))
        rt = make_runtime(tmp_path / run, sess, NOW)
        file_one(rt, "iflight", IFLIGHT_PAGE, {})
        return read_candidates(jobs.refresh_specs("iflight", rt=rt)["candidates_file"])[1][0]["notes"]

    plain = CandidateRecord.to_component_dict
    as_is = notes_written("as-is")

    def with_record_notes(self):
        d = plain(self)
        notes = [*self.notes, *([f"unmapped fields: {json.dumps(self.unmapped)[:500]}"] if self.unmapped else [])]
        if notes:
            d["notes"] = "; ".join(notes)
        return d

    monkeypatch.setattr(CandidateRecord, "to_component_dict", with_record_notes)
    copied = notes_written("copied")
    note = "Named from the page: category motor from the JSON-LD Product name, MPN XING2 2207 from the JSON-LD Product name"
    assert as_is == copied and copied.startswith(f"{note}; one of 2 KV variants on the page (1855KV, 2755KV): ") and copied.count(jobs.NAMED_PREFIX) == 1
    assert "; unmapped fields: " in copied


def test_only_what_the_frontier_entry_lacks_comes_from_the_page():
    a = REGISTRY["iflight"]
    page = fixture_bytes("shop.iflight.com", "product_xing2-2207_excerpt.html")
    rec = FrontierRecord("iflight", IFLIGHT_PAGE, "product", meta={"category": "motor", "mpn": None, "title": "XING2 2207 (sitemap)"})
    n = jobs.name_record(a, rec, "text/html; charset=utf-8", page)
    assert (n.category, n.mpn, n.title, n.held) == ("motor", "XING2 2207", "XING2 2207 (sitemap)", None)
    assert n.note == "Named from the page: MPN XING2 2207 from the JSON-LD Product name"
    named = FrontierRecord("iflight", IFLIGHT_PAGE, "product", meta={"category": "motor", "mpn": "XING2 2207"})
    assert jobs.name_record(a, named, "text/html", b"<html><title>never read</title></html>") == jobs.Naming("motor", "XING2 2207", None)
    pdf = FrontierRecord("iflight", "https://cdn.iflight.com/manual.pdf", "pdf", meta={})
    assert jobs.name_record(a, pdf, "application/pdf", b"%PDF-1.4").held == "category and MPN unknown; capture saved, a human names the part"


def test_a_page_without_product_markup_is_still_held(tmp_path):
    html = fixture_text("store.tmotor.com", "category_excerpt.html")  # a category page: a <title>, no JSON-LD, no Open Graph title, no <h1>
    named = REGISTRY["tmotor"].name_from_page(html, TMOTOR_CATEGORY)
    assert named["category"] == "motor" and named["mpn"] is None and named["named_by"] == {"category": "page title"} and named["held"] is None
    sess = FakeSession()
    sess.add(TMOTOR_CATEGORY, 200, html)
    rt = make_runtime(tmp_path, sess, NOW)
    file_one(rt, "tmotor", TMOTOR_CATEGORY, {})
    rep = jobs.refresh_specs("tmotor", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 0 and rep["named_from_page"] == 0 and "candidates_file" not in rep
    assert rep["held"] == [{"url": TMOTOR_CATEGORY, "why": "MPN unknown to the frontier entry and to the page; capture saved, a human names the part"}]


def test_a_page_whose_json_ld_brand_is_another_makers_is_held(tmp_path):
    """HQProp's saved page stands in for another maker's product on the iFlight shop: the iFlight adapter would call it an iFlight
    propeller numbered by HQProp's GTIN; the JSON-LD brand holds it instead, with the reason."""
    a = REGISTRY["iflight"]
    hq = fixture_text("hqprop.com", "product_ethix-p2_excerpt.html")
    assert a.category_of(IFLIGHT_VARIANT, None, "Ethix P2 Pickle Prop (2CW+2CCW)-Poly Carbonate") == "propeller" and a.mpn_of("Ethix P2 Pickle Prop", "9313448340470") == "9313448340470"
    held = "the page's JSON-LD brand 'HQProp' is not 'iFlight'; capture saved, a human names the part"
    assert a.name_from_page(hq, IFLIGHT_VARIANT) == {"title": "Ethix P2 Pickle Prop (2CW+2CCW)-Poly Carbonate", "category": None, "mpn": None, "named_by": {}, "held": held}
    assert REGISTRY["hqprop"].name_from_page(hq, "https://hqprop.com/ethix-p2-pickle-prop-2cw2ccw-poly-carbonate-p0459.html")["held"] is None  # its own maker
    sess = FakeSession()
    sess.add(IFLIGHT_VARIANT, 200, hq)
    rt = make_runtime(tmp_path, sess, NOW)
    file_one(rt, "iflight", IFLIGHT_VARIANT, {})
    rep = jobs.refresh_specs("iflight", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 0 and rep["named_from_page"] == 0 and rep["held"] == [{"url": IFLIGHT_VARIANT, "why": held}]
    assert same_brand("KDE Direct", "KDEDirect") and same_brand("T-Motor", "TMOTOR") and not same_brand("iFlight", "iFlight RC") and not same_brand("", "")


def test_the_note_credits_the_page_field_the_adapters_rule_read(tmp_path):
    """`named_by` credits the field from which the adapter's own rule makes the value, never a field that merely holds the same
    words. SpeedyBee's `mpn_of` reads the sku or the URL slug and never the title, though the saved page's title holds the
    slug's words; the MN601-S page's category comes from its URL series (the title alone carries no T-Motor keyword, so
    tmotor_uav's rule gives no category from it); a rule that needs two fields at once is credited to both and to no field it does not need."""
    html = fixture_text("speedybee.com", "product_f7-v3-flight-controller_excerpt.html")
    sb = REGISTRY["speedybee"].name_from_page(html, SB_FC)
    assert (sb["title"], sb["category"], sb["mpn"]) == ("SpeedyBee F7 V3 Flight Controller - Speedy Bee", "flight_controller", "F7-V3-FLIGHT-CONTROLLER")
    assert sb["named_by"] == {"category": "page title", "mpn": "URL"}
    uav = REGISTRY["tmotor_uav"].name_from_page(fixture_text("uav-en.tmotor.com", "product_mn601-s_excerpt.html"), UAV_PRODUCT)
    assert (uav["category"], uav["mpn"], uav["named_by"]) == ("motor", "MN601-S", {"category": "URL", "mpn": "page title"})

    class NeedsBoth(SourceAdapter):
        def category_of(self, url=None, product_type=None, title=None, tags=()):
            return "motor" if title and "2207" in title and url and "-motor-" in url else None

    both = NeedsBoth(name="needs_both_test", hosts=("shop.iflight.com",), publisher="iFlight", kind="manufacturer", brand="iFlight")
    named = both.name_from_page(fixture_text("shop.iflight.com", "product_xing2-2207_excerpt.html"), IFLIGHT_PAGE)
    assert named["named_by"] == {"category": "JSON-LD Product name and the URL together", "mpn": "JSON-LD Product sku"}  # the base `mpn_of` takes the sku
    # the candidate's note says the same
    sess = FakeSession()
    sess.add(SB_FC, 200, html)
    rt = make_runtime(tmp_path, sess, NOW)
    file_one(rt, "speedybee", SB_FC, {})
    rep = jobs.refresh_specs("speedybee", rt=rt)
    _sources, comps = read_candidates(rep["candidates_file"])
    assert comps[0]["notes"].startswith("Named from the page: category flight_controller from the page title, MPN F7-V3-FLIGHT-CONTROLLER from the URL")


def test_a_file_linked_from_a_page_its_markup_named_carries_the_note(tmp_path):
    """The KDE page filed without a name is named from its title; the five datasheets it links join the frontier under that
    name with the note, so the performance sheet's candidate, from the next run or from a reparse, says which page and which
    page fields named it."""
    sess = FakeSession()
    sess.add(KDE_PRODUCT, 200, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW)
    file_one(rt, "kde", KDE_PRODUCT, {})
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["named_from_page"] == 1 and rep["candidates"] == 1 and rep["linked"] == 5
    note = f"Named from the page that links it ({KDE_PRODUCT}): {KDE_PAGE_NOTE}"
    files = [r for r in Frontier(rt.settings.frontier_dir, "kde").records.values() if r.kind == "pdf"]
    assert len(files) == 5 and KDE_SHEET in {r.url for r in files}
    assert all(r.parent_url == KDE_PRODUCT and r.meta == {"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE, "named_from": note} for r in files)
    sess.add(KDE_SHEET, 200, blank_pdf(), "application/pdf")  # the four other datasheets answer 404 and are gone
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["fetched"] == 1 and rep["gone"] == 4 and rep["named_from_page"] == 0 and rep["candidates"] == 1 and rep["held"] == [] and rep["errors"] == []
    sources, comps = read_candidates(rep["candidates_file"])
    assert (comps[0]["category"], comps[0]["mpn"], comps[0]["name"], comps[0]["notes"], sources[0].url) == ("motor", "KDE6213XF-108", KDE_TITLE, note, KDE_SHEET)
    rep = jobs.reparse("kde", rt=make_runtime(tmp_path, NoNetwork(), NOW + timedelta(days=1)))
    _sources, comps = read_candidates(rep["candidates_file"])
    assert rep["named_from_page"] == 1 and [c["capture"]["url"] for c in comps] == [KDE_PRODUCT, KDE_SHEET]
    # the page's 'Motor Weight: 360 g (415 g with Wires/Bullets)': the motor as delivered, 415 g, its 360 g named (DECISIONS.md section 6)
    weight = ("mass_g 415 as printed in 'Motor Weight: 360 g (415 g with Wires/Bullets)', the part's weight with its cables; the line's 360 g "
              "weighs it without them; weights the page states: 360 g, 415 g")
    assert comps[0]["notes"].startswith(f"Named from the page: {KDE_PAGE_NOTE}; {weight}; unmapped fields: ") and comps[1]["notes"] == note


def test_only_a_named_page_passes_its_name_to_the_files_it_links(tmp_path, monkeypatch):
    """The performance sheet carries the name and the note the KDE page's markup gave it. Read again while held (its naming code
    raises), the page leaves the sheet both and files the datasheets it links for the first time without a name; named by its
    frontier entry, as discovery names it from products.json, the page gives the sheet that name and takes the note away."""
    sess = FakeSession()
    sess.add(KDE_PRODUCT, 200, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW)
    named = {"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE, "named_from": f"Named from the page that links it ({KDE_PRODUCT}): {KDE_PAGE_NOTE}"}
    fr = Frontier(rt.settings.frontier_dir, "kde")
    fr.add(KDE_PRODUCT, "product")
    fr.add(KDE_SHEET, "pdf", parent_url=KDE_PRODUCT, meta=named)
    fr.mark_fetched(KDE_SHEET, "0" * 64, now=NOW + timedelta(days=60))  # read; not due again within this test
    fr.save()
    kde = REGISTRY["kde"]
    category_of = type(kde).category_of

    def raises(self, url=None, product_type=None, title=None, tags=()):
        raise TypeError("a fault in the naming code")

    monkeypatch.setattr(type(kde), "category_of", raises)
    rep = jobs.refresh_specs("kde", rt=rt)
    assert sess.urls() == [KDE_PRODUCT] and rep["linked"] == 5 and [h["url"] for h in rep["held"]] == [KDE_PRODUCT] and "TypeError: a fault in the naming code" in rep["held"][0]["why"]
    fr = Frontier(rt.settings.frontier_dir, "kde")
    others = [r for r in fr.records.values() if r.kind == "pdf" and r.url != KDE_SHEET]
    assert fr.records[KDE_SHEET].meta == named and len(others) == 4 and all(r.meta == {} and r.parent_url == KDE_PRODUCT for r in others)
    monkeypatch.setattr(type(kde), "category_of", category_of)
    fr.records[KDE_PRODUCT].meta = {"category": "motor", "mpn": "KDE6213XF-108"}
    fr.save()
    rt.now = NOW + timedelta(days=31)  # the page is due again; the four new datasheets answer 404 and are gone
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["fetched"] == 1 and rep["gone"] == 4 and rep["named_from_page"] == 0 and rep["held"] == []
    fr = Frontier(rt.settings.frontier_dir, "kde")
    assert fr.records[KDE_SHEET].meta == {"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE}
    assert all(fr.records[r.url].meta == {"category": "motor", "mpn": "KDE6213XF-108"} for r in others)


def test_cnhl_pages_give_a_product_line_as_brand_so_only_discovery_names_them(tmp_path):
    """CNHL's pages carry the Shopify vendor as their JSON-LD brand: a product line ("Pizza Series"), the long company name
    ("ChinaHobbyLine") or a category as often as "CNHL" (36 of the 53 records the live discovery of 2026-11-07 left unnamed
    carry "ChinaHobbyLine"). The gate holds such a page when discovery left it unnamed; a page `products.json` named is
    never asked, so its candidate is written."""
    a = REGISTRY["cnhl"]
    html = fixture_text("chinahobbyline.com", "product_speedy-pizza-2200mah-6s_excerpt.html")
    held = "the page's JSON-LD brand 'Pizza Series' is not 'CNHL'; capture saved, a human names the part"
    assert a.name_from_page(html, CNHL_6S)["held"] == held
    assert jobs.name_record(a, FrontierRecord("cnhl", CNHL_6S, "product", meta={}), "text/html", html.encode()).held == held
    sess = FakeSession()
    sess.add(CNHL_PJ1, 200, fixture_bytes("chinahobbyline.com", "products_limit5.json"), "application/json")
    sess.add(CNHL_6S, 200, html)
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("cnhl", rt=rt)
    assert Frontier(rt.settings.frontier_dir, "cnhl").records[CNHL_6S].meta["mpn"] == "2201206PZ"
    rep = jobs.refresh_specs("cnhl", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 1 and rep["named_from_page"] == 0 and rep["held"] == [] and rep["errors"] == []
    _sources, comps = read_candidates(rep["candidates_file"])
    assert (comps[0]["brand"], comps[0]["category"], comps[0]["mpn"]) == ("CNHL", "battery", "2201206PZ")


def test_an_exception_in_the_adapters_naming_holds_one_record_and_the_run_goes_on(tmp_path, monkeypatch):
    """An adapter's naming code that raises on one page (as tmotor_uav's `category_of` did before its fix of 2026-11-07, raising this
    TypeError for a title without a T-Motor keyword on a URL whose series it does not list) holds that record with the reason and lists it
    under `errors`; the next record is named and parsed, the frontier and the candidates file are written, and a reparse after
    the fix names both from the saved captures."""
    a = REGISTRY["iflight"]
    category_of = type(a).category_of
    error = "super(type, obj): obj (instance of TMotorUavAdapter) is not an instance or subtype of type (TMotorAdapter)."

    def raises_on_the_variant(self, url=None, product_type=None, title=None, tags=()):
        if url == IFLIGHT_VARIANT:
            raise TypeError(error)
        return category_of(self, url, product_type, title, tags)

    monkeypatch.setattr(type(a), "category_of", raises_on_the_variant)
    page = fixture_text("shop.iflight.com", "product_xing2-2207_excerpt.html")
    sess = FakeSession()
    sess.add(IFLIGHT_VARIANT, 200, page)  # due first (URL order): the page the naming code fails on
    sess.add(IFLIGHT_PAGE, 200, page)
    rt = make_runtime(tmp_path, sess, NOW)
    file_one(rt, "iflight", IFLIGHT_VARIANT, {})
    file_one(rt, "iflight", IFLIGHT_PAGE, {})
    rep = jobs.refresh_specs("iflight", rt=rt)
    held = {"url": IFLIGHT_VARIANT, "why": f"naming the part from the page failed (TypeError: {error}); the capture is saved for a reparse"}
    # the saved page lists two KV variants, so each named page gives two candidates (CAT-033)
    assert sess.urls() == [IFLIGHT_VARIANT, IFLIGHT_PAGE] and rep["fetched"] == 2 and rep["named_from_page"] == 1 and rep["candidates"] == 2
    assert rep["held"] == [held] and rep["errors"] == [f"{IFLIGHT_VARIANT}: naming the part from the page failed: TypeError: {error}"]
    assert {r.status for r in Frontier(rt.settings.frontier_dir, "iflight").records.values()} == {"fetched"}
    later = make_runtime(tmp_path, NoNetwork(), NOW + timedelta(days=1))
    rep = jobs.reparse("iflight", rt=later)
    assert rep["held"] == [held] and len(rep["errors"]) == 1 and rep["candidates"] == 2
    monkeypatch.setattr(type(a), "category_of", category_of)  # the adapter fixed
    rep = jobs.reparse("iflight", rt=later)
    assert rep["held"] == [] and rep["errors"] == [] and rep["named_from_page"] == 2 and rep["candidates"] == 4


# ================================================================= SCR-042: reparse saved captures
def test_reparse_makes_no_request_and_yields_the_candidates_of_the_original_refresh(tmp_path, monkeypatch):
    rt = make_runtime(tmp_path, kde_session(), NOW)
    jobs.discover("kde", rt=rt)
    first = jobs.refresh_specs("kde", rt=rt)
    assert first["candidates"] == 1
    frontier_file = rt.settings.frontier_dir / "kde.jsonl"
    frontier_before = frontier_file.read_text()
    saved = Frontier(rt.settings.frontier_dir, "kde").records[KDE_PRODUCT].content_sha
    later = make_runtime(tmp_path, NoNetwork(), NOW + timedelta(days=3))
    kde = REGISTRY["kde"]
    parsed: list[str] = []
    parse_specs = type(kde).parse_specs

    def spy(self, cap, content, category, mpn, name=None):
        parsed.append(cap.sha256)
        return parse_specs(self, cap, content, category, mpn, name)

    monkeypatch.setattr(type(kde), "parse_specs", spy)
    plan = jobs.reparse("kde", rt=later, dry_run=True)
    assert plan["would_parse"] == [KDE_PRODUCT] and plan["captures"] == 1 and plan["no_capture"] == plan["records"] - 1 and parsed == []
    assert not list(rt.settings.candidates_dir.glob("*_reparse.json"))
    rep = jobs.reparse("kde", rt=later)
    assert rep["reparsed"] == 1 and rep["candidates"] == 1 and rep["held"] == [] and rep["errors"] == [] and rep["candidates_file"].endswith("_reparse.json")
    assert parsed == [saved], "the parser ran again on the saved capture"
    assert later.fetcher.log == [] and frontier_file.read_text() == frontier_before
    assert read_candidates(rep["candidates_file"]) == read_candidates(first["candidates_file"])


def test_reparse_names_pages_as_refresh_does_and_reads_the_newest_usable_capture(tmp_path):
    page = fixture_text("shop.iflight.com", "product_xing2-2207_excerpt.html")
    sess = FakeSession()
    sess.add(IFLIGHT_PAGE, 200, page)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"shop.iflight.com": fixture_text("shop.iflight.com", "robots.txt")})
    file_one(rt, "iflight", IFLIGHT_PAGE, {})
    first = jobs.refresh_specs("iflight", rt=rt)
    good = Frontier(rt.settings.frontier_dir, "iflight").records[IFLIGHT_PAGE].content_sha
    later = make_runtime(tmp_path, NoNetwork(), NOW + timedelta(days=1))
    assert jobs.newest_captures(later.store, [IFLIGHT_PAGE])[IFLIGHT_PAGE].sha256 == good
    rep = jobs.reparse("iflight", rt=later)
    assert rep["named_from_page"] == 1 and rep["candidates"] == 2 and rep["held"] == [] and rep["errors"] == []  # one per KV (CAT-033)
    assert read_candidates(rep["candidates_file"]) == read_candidates(first["candidates_file"])
    # two real bodies of the APC index, as the live run left its capture index: the body of 2026-10-10, then the body of
    # 2026-11-07 kept as block evidence. The newest usable capture is the older one; the same body read as content is newest
    store = later.store
    old = store.save(APC_INDEX, fixture_bytes("apcprop.com", "performance-data_excerpt.html"), "text/html; charset=UTF-8", 200, {},
                     fetched_at=datetime(2026, 10, 10, 7, 45, 59, tzinfo=UTC))
    evidence = store.save(APC_INDEX, fixture_bytes("apcprop.com", "performance-data_2026-11-07_excerpt.html"), "text/html; charset=UTF-8", 200,
                          {"x-rotorforge-blocked": "challenge interstitial"}, fetched_at=datetime(2026, 11, 7, 15, 20, 49, tzinfo=UTC))
    assert jobs.newest_captures(store, [APC_INDEX])[APC_INDEX].sha256 == old.sha256
    again = store.save(APC_INDEX, fixture_bytes("apcprop.com", "performance-data_2026-11-07_excerpt.html"), "text/html; charset=UTF-8", 200, {},
                       fetched_at=datetime(2026, 11, 8, 23, 0, tzinfo=UTC))
    assert jobs.newest_captures(store, [APC_INDEX])[APC_INDEX].sha256 == again.sha256 == evidence.sha256 != old.sha256


def test_reparse_holds_a_page_whose_tables_are_pictures_and_never_calls_the_paid_transcriber(tmp_path, monkeypatch):
    """tmotor_uav reads its table pictures through the gated transcriber, one paid request per picture, whenever ANTHROPIC_API_KEY
    is set. With the key set and the transcriber watched, the adapter hands it a picture; a reparse of the saved MN601-S page
    holds the record with the reason and sends nothing, through the session or the transcriber."""
    from rotorforge_scrape.gated import anthropic_api

    sent: list[str] = []

    def transcribe(path, env=None):
        sent.append(str(path))
        raise AssertionError("a paid transcription request")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")
    monkeypatch.setattr(anthropic_api, "transcribe", transcribe)
    a = REGISTRY["tmotor_uav"]
    page = FIXTURES / "uav-en.tmotor.com" / "product_mn601-s_excerpt.html"
    cap = RawCapture(url=UAV_PRODUCT, fetched_at=NOW.date(), content_type="text/html", sha256="0" * 64, path=str(page))
    with pytest.raises(AssertionError, match="a paid transcription request"):
        a.parse_specs(cap, page.read_bytes(), "motor", "MN601-S", "MN601-S", images=["picture.jpg"])
    assert sent == ["picture.jpg"], "the adapter would send its pictures to the watched transcriber"
    rt = make_runtime(tmp_path, NoNetwork(), NOW)
    file_one(rt, "tmotor_uav", UAV_PRODUCT, UAV_META)
    rt.store.save(UAV_PRODUCT, page.read_bytes(), "text/html", 200, {})
    rep = jobs.reparse("tmotor_uav", rt=rt)
    assert sent == ["picture.jpg"] and rt.fetcher.log == [] and rep["reparsed"] == 1 and rep["candidates"] == 0 and rep["errors"] == []
    assert rep["held"] == [{"url": UAV_PRODUCT, "why": jobs.PICTURES_HELD.format(n=10)}] and "10 table pictures" in rep["held"][0]["why"]


def test_an_exception_in_the_picture_hook_holds_one_record(tmp_path, monkeypatch):
    """The adapter's `table_images` raising on a page holds that record in refresh_specs and in reparse alike: no picture is asked
    for, the reason is reported, and the run goes on."""
    a = REGISTRY["tmotor_uav"]

    def broken(self, html, url):
        raise ValueError("no Parameter tab")

    monkeypatch.setattr(type(a), "table_images", broken)
    sess = FakeSession()
    sess.add(UAV_PRODUCT, 200, fixture_text("uav-en.tmotor.com", "product_mn601-s_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW)
    file_one(rt, "tmotor_uav", UAV_PRODUCT, UAV_META)
    held = [{"url": UAV_PRODUCT, "why": "listing the table pictures failed (ValueError: no Parameter tab); the capture is saved for a reparse"}]
    errors = [f"{UAV_PRODUCT}: listing the table pictures failed: ValueError: no Parameter tab"]
    rep = jobs.refresh_specs("tmotor_uav", rt=rt)
    assert sess.urls() == [UAV_PRODUCT] and rep["fetched"] == 1 and rep["held"] == held and rep["errors"] == errors and rep["candidates"] == 0
    rep = jobs.reparse("tmotor_uav", rt=make_runtime(tmp_path, NoNetwork(), NOW + timedelta(days=1)))
    assert rep["held"] == held and rep["errors"] == errors and rep["candidates"] == 0


def test_reparse_from_the_cli_and_the_scheduled_jobs_script(tmp_path, monkeypatch, capsys):
    rt = make_runtime(tmp_path, kde_session(), NOW)
    jobs.discover("kde", rt=rt)
    jobs.refresh_specs("kde", rt=rt)
    for var, attr in (("RAW_DIR", "raw_dir"), ("FRONTIER_DIR", "frontier_dir"), ("CANDIDATES_DIR", "candidates_dir"), ("LISTINGS_DIR", "listings_dir"), ("FX_DIR", "fx_dir"),
                      ("STATUS_DIR", "status_dir")):
        monkeypatch.setenv(var, str(getattr(rt.settings, attr)))
    assert cli.main(["reparse", "--source", "kde", "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["dry_run"] and plan["would_parse"] == [KDE_PRODUCT] and not list(rt.settings.candidates_dir.glob("*_reparse.json"))
    assert cli.main(["reparse", "--source", "kde"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["candidates"] == 1 and Path(rep["candidates_file"]).exists()
    assert cli.main(["reparse", "--source", "apc"]) == 3, "no saved capture for the source: nothing could run"
    capsys.readouterr()
    spec = importlib.util.spec_from_file_location("rotorforge_jobs_script_acq", REPO_ROOT / "scripts" / "jobs.py")
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = script
    spec.loader.exec_module(script)
    assert "reparse" in script.JOBS and script.main(["reparse", "--once", "--source", "kde", "--dry-run"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [r["source"] for r in out] == ["kde"] and out[0]["would_parse"] == [KDE_PRODUCT]


def test_tmotor_uav_names_a_page_under_an_unlisted_series_without_raising(tmp_path):
    """The bug the acquisition round found and the round fixed: tmotor_uav's `category_of` called the store adapter's method on its
    own object, so `super()` raised TypeError for a title without a T-Motor keyword. Both adapters now share `keyword_category`:
    a title without a keyword gets the shared keyword rule's answer, and the saved MN601-S page under a URL series the adapter
    does not list is held as unnamed, never as a naming failure."""
    uav = REGISTRY["tmotor_uav"]
    assert uav.category_of(None, None, "MN601-S") is None and uav.category_of(None, None, "U8 Lite L motor") == "motor"
    unlisted = "https://uav-en.tmotor.com/2019/unknownseries_0101/41.html"
    named = uav.name_from_page(fixture_text("uav-en.tmotor.com", "product_mn601-s_excerpt.html"), unlisted)
    assert named["category"] is None and named["mpn"] == "MN601-S"
    sess = FakeSession()
    sess.add(unlisted, 200, fixture_text("uav-en.tmotor.com", "product_mn601-s_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW)
    file_one(rt, "tmotor_uav", unlisted, {})
    rep = jobs.refresh_specs("tmotor_uav", rt=rt)
    assert rep["errors"] == [] and rep["candidates"] == 0
    assert len(rep["held"]) == 1 and "naming the part from the page failed" not in rep["held"][0]["why"]
