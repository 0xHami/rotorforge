"""Package acq-jobs on the fake session and saved pages, no network: a request that gets no response fails one record, never
the run, and a host that stops answering sits out the rest of it (SCR-039); a page whose frontier entry lacks the category or
the MPN is named from the page, another maker's page is held (SCR-040); a reparse runs the parsers again over the saved
captures without a single request (SCR-042). The network failures are the ones the live run of 2026-11-07 met: the server
closing the connection without a response (shop.emaxmodel.com), a reset (raw.githubusercontent.com) and timeouts."""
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

from rotorforge_engine.catalog.ingest.base import read_candidates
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

from .fakes import FakeClock, FakeSession, fixture_bytes, fixture_text, make_runtime, settings_for

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
KDE_HOST = "www.kdedirect.com"
KDE_PJ1 = "https://www.kdedirect.com/products.json?limit=250&page=1"
KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"
KDE_ESC = "https://www.kdedirect.com/products/kde-125uvc-usa"  # due first (URL order); the fake answers 404 unless a test says otherwise
KDE_CAN = "https://www.kdedirect.com/products/kdecan-kit-v2"  # due last
EMAX_PJ1 = "https://shop.emaxmodel.com/products.json?limit=250&page=1"
APC_INDEX = "https://www.apcprop.com/technical-information/performance-data/"
IFLIGHT_PAGE = "https://shop.iflight.com/xing2-2207-4s-6s-fpv-motor-unibell-pro1464"
IFLIGHT_VARIANT = "https://shop.iflight.com/index.php?route=product/product&product_id=3371"  # listed in the page's ProductGroup; the URL names nothing
TMOTOR_CATEGORY = "https://store.tmotor.com/categorys/agricultural-uav-motor-p-type"
CHALLENGE = "<html><head><title>Just a moment...</title></head><body><script src='/cdn-cgi/challenge-platform/h/b/orchestrate/jsch/v1'></script></body></html>"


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

    def get(self, url, headers=None, timeout=None):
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


def test_discover_reports_why_a_url_was_not_read_and_goes_on(tmp_path, monkeypatch, capsys):
    # EMAX: the shop's products.json drops the connection on both attempts; the directory sitemap answers, so the second seed is filed
    sess = FakeSession()
    sess.routes[EMAX_PJ1] = dropped
    sess.add("https://emaxmodel.com/sitemap.xml", 200, fixture_bytes("emaxmodel.com", "sitemap_excerpt.xml"), "application/xml")
    sess.add(APC_INDEX, 200, CHALLENGE)
    sess.routes[KDE_PJ1] = timed_out
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("emax", rt=rt)
    assert rep["added"] == 21 and len(rep["errors"]) == 1 and rep["paused_hosts"] == {}
    assert rep["errors"][0].startswith(f"NetworkError: {EMAX_PJ1}: ConnectionError: ") and "RemoteDisconnected" in rep["errors"][0] and sess.urls().count(EMAX_PJ1) == 2
    # APC (2026-11-07): the index page was a 200 the block detector stopped; the report says so instead of "not fetched"
    rep = jobs.discover("apc", rt=rt)
    assert rep["added"] == 0 and len(rep["errors"]) == 1 and rep["errors"][0].startswith(f"Blocked: {APC_INDEX}: challenge interstitial (saved ")
    # KDE: products.json times out; the CLI prints the report and exits 2
    monkeypatch.setattr(jobs, "runtime", lambda settings=None, session=None, now=None: rt)
    assert cli.main(["discover", "--source", "kde"]) == 2
    rep = json.loads(capsys.readouterr().out)
    assert rep["added"] == 0 and rep["errors"][0].startswith(f"NetworkError: {KDE_PJ1}: ReadTimeout: ") and rep["frontier"]["total"] == 0


def test_discovery_reports_a_failing_child_sitemap_but_not_one_that_does_not_exist(tmp_path):
    products_child = "https://www.kdedirect.com/sitemap_products_1.xml?from=368759651&to=9738641342689"
    sess = FakeSession()
    sess.add("https://www.kdedirect.com/sitemap.xml", 200, fixture_bytes("kdedirect.com", "sitemap.xml"), "application/xml")
    sess.add(products_child, 500, "<html><body>Internal Server Error</body></html>")
    rt = make_runtime(tmp_path, sess, NOW)
    register(SourceAdapter(name="kde_sitemap_test", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", seeds=("https://www.kdedirect.com/sitemap.xml",),
                           product_url_patterns=(r"kdedirect\.com/products/",), brand="KDE Direct"))
    try:
        rep = jobs.discover("kde_sitemap_test", rt=rt)
    finally:
        REGISTRY.pop("kde_sitemap_test", None)
    assert rep["errors"] == [f"{products_child}: HTTP 500"], "the six other children answer 404 here and are no error"
    assert len(sess.urls()) == 8  # the index and its seven children


def test_refresh_listings_fails_the_store_not_the_run_on_a_network_error(tmp_path):
    sess = FakeSession({KDE_PJ1: timed_out})
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.refresh_listings(store="kde_store", rt=rt)
    store = rep["stores"][0]
    assert store["pages"] == 0 and len(store["errors"]) == 1 and store["errors"][0].startswith(f"NetworkError: {KDE_PJ1}: ReadTimeout: ") and rep["paused_hosts"] == {}
    seed = Frontier(rt.settings.frontier_dir, "kde_store").records[KDE_PJ1]
    assert seed.status == "discovered" and seed.failures == 1 and seed.next_due == (NOW + timedelta(hours=24)).isoformat(timespec="seconds")
    assert not (rt.settings.listings_dir / "listings_latest.jsonl").exists()


def test_a_store_read_in_part_is_not_marked_fetched(tmp_path):
    """Page 1 of the catalogue answers (a full page, so page 2 is asked for), page 2 never does: the store waits out the backoff,
    and no listing is judged stale from a catalogue read in part."""
    full_page = {"products": [{"id": i, "handle": f"part-{i}", "title": f"Part {i}", "vendor": "Synthetic", "product_type": "Motors",
                               "variants": [{"id": 10_000 + i, "title": "Default", "sku": f"SYN-{i}", "price": "1.00", "available": True}]} for i in range(250)]}
    sess = FakeSession({"https://www.kdedirect.com/products.json?limit=250&page=2": dropped})
    sess.add(KDE_PJ1, 200, json.dumps(full_page), "application/json")
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.refresh_listings(store="kde_store", rt=rt)
    store = rep["stores"][0]
    assert store["pages"] == 1 and store["candidates"] == 250 and store["errors"][0].startswith("NetworkError: ") and store["write"]["newly_stale"] == 0
    seed = Frontier(rt.settings.frontier_dir, "kde_store").records[KDE_PJ1]
    assert seed.status != "fetched" and seed.failures == 1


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
    assert rep["fetched"] == 1 and rep["candidates"] == 1 and rep["named_from_page"] == 1 and rep["held"] == [] and rep["errors"] == []
    sources, comps = read_candidates(rep["candidates_file"])
    c = comps[0]
    assert (c["brand"], c["category"], c["mpn"], c["name"]) == ("iFlight", "motor", "XING2 2207", "XING2 2207 4S 6S FPV Motor")
    assert c["kv"] == 1855 and c["mass_g"] == 31.6 and c["provenance"]["kv"]["derivation"] == "parsed_html" and sources[0].url == IFLIGHT_PAGE
    assert c["notes"].startswith("Named from the page: category motor from the JSON-LD Product name, MPN XING2 2207 from the JSON-LD Product name; unmapped fields: ")
    assert Frontier(rt.settings.frontier_dir, "iflight").records[IFLIGHT_PAGE].meta == {}, "the frontier keeps what discovery knew; the page is read again next time"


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
    # a later fetch met a challenge: its body is kept as evidence and is never parsed
    rt.store.save(IFLIGHT_PAGE, CHALLENGE.encode(), "text/html", 200, {"x-rotorforge-blocked": "challenge interstitial"})
    later = make_runtime(tmp_path, NoNetwork(), NOW + timedelta(days=1))
    assert jobs.newest_captures(later.store, [IFLIGHT_PAGE])[IFLIGHT_PAGE].sha256 == good
    rep = jobs.reparse("iflight", rt=later)
    assert rep["named_from_page"] == 1 and rep["candidates"] == 1 and rep["held"] == [] and rep["errors"] == []
    assert read_candidates(rep["candidates_file"]) == read_candidates(first["candidates_file"])
    # a newer good body is the one parsed next time
    newer = rt.store.save(IFLIGHT_PAGE, page.replace("<!doctype html>", "<!doctype html><!-- fetched again -->").encode(), "text/html", 200, {})
    assert jobs.newest_captures(later.store, [IFLIGHT_PAGE])[IFLIGHT_PAGE].sha256 == newer.sha256 != good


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
