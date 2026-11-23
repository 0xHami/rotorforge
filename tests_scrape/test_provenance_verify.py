"""Package provenance-verify (CAT-042) on saved pages and fake sessions, no network: every sourced field is checked against the
capture its provenance names (offline) or against its source read again on its own route (online).

The pages are the saved excerpts of tests_scrape/fixtures (their README names each one's date and method): the KDE6213XF-108
page with `products_limit3.json`, the T-Motor U8II Pro store page with its two thrust tables (one per throttle sweep), ArduPilot's index of 171 boards
(one capture, many parts), RunCam's Phoenix 2 SP page with the two values its adapter computes, T-Motor's MN601-S page, whose
tables are pictures, UIUC's volume pages with their data files, and Holybro's llms.txt with the Pixhawk 6C specification page
(the Markdown route, one record per case). The KDE record of a second page, the T-Motor U8II Pro record and the eCalc motor
reads are the verbatim excerpts of real candidates files under tests/fixtures/ingest/calc_match/. A changed page is a saved page
with one printed value replaced or one row or table cut inside the test, a changed record one value or provenance edited inside
the test, a refusal a register row, robots.txt or server answer written inside the test, a redirect a server answer or a fake
browser's next address written inside the test, and a browser failure an exception of selenium's shape raised inside the test;
each is marked constructed where it is made."""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import requests

from rotorforge_engine.catalog.ingest.base import RawCapture, write_candidates
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX
from rotorforge_engine.schema.provenance import AccessRoute
from rotorforge_scrape import cli, jobs, verify
from rotorforge_scrape.adapters import REGISTRY, adapters_for_host
from rotorforge_scrape.adapters.databases.uiuc import VOLUME_PAGES
from rotorforge_scrape.adapters.manufacturers import runcam
from rotorforge_scrape.browser import FakeBrowser, NoBrowser
from rotorforge_scrape.capture import CaptureStore, redirect_note
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.http import RedirectError
from rotorforge_scrape.robots import RobotsCache
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import FIXTURES, FakeResponse, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)  # the crawl that saved the capture
LATER = NOW + timedelta(days=1)  # the verification
READ_ON = "2026-11-07"
TODAY = "2026-11-08"
KDE_HOST = "www.kdedirect.com"
KDE_PJ1 = "https://www.kdedirect.com/products.json?limit=250&page=1"
KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"
KDE_PAGE = ("kdedirect.com", "product_kde6213xf-108_excerpt.html")
KDE_TITLE = "KDE6213XF-108 | UAS BLDC Brushless Motor | KDE Direct"  # the saved page's <title>
# what the kde adapter reads off the saved page: kv, Rm, Io and its test voltage (CAT-037), current, power, cells, stator, shaft, screw,
# mass and the largest propeller ('Up to 30.5"-TP ( 24.5"-DP Maximum on 14S)' bounds the size and states no smallest)
KDE_FIELDS = 14
TMOTOR_PAGE = "https://store.tmotor.com/goods.php?id=1197"  # the URL the sourced U8II Pro record cites
RUNCAM_PAGE = "https://runcam.com/products/runcam-phoenix-2-sp"
ARDUPILOT_INDEX = "https://ardupilot.org/copter/docs/common-autopilots.html"
UAV_PAGE = "https://uav-en.tmotor.com/2018/navigato_0402/41.html"  # T-Motor's MN601-S page: its tables are ten pictures
CALC_MATCH = REPO_ROOT / "tests" / "fixtures" / "ingest" / "calc_match"
KDE_SECOND = "https://www.kdedirect.com/products/kde2315xf-885"  # the page of the real record in tests/fixtures/ingest/calc_match/kde.json
# the KDE6213XF-108 datasheet the saved page links, on the CDN that both the emax and the kde adapters claim
DATASHEET = "https://cdn.shopify.com/s/files/1/0496/8205/files/KDE_Direct_6213XF-28P-108Kv_07022025.pdf?v=1751908883"
UIUC_HOST = "m-selig.ae.illinois.edu"
# what the register says once KDE's row reads as refusing (constructed in `refused_register`)
KDE_REFUSED = ("AccessDenied: kdedirect.com: terms prohibit automated access; use the API or paid route in docs/SOURCES.md, or record an "
               "owner override")
# a JavaScript-only page as a single-page store answers it (constructed): a script and an empty root element, no text of its own
SHELL = '<html><head><script src="/app.js"></script></head><body><div id="root"></div></body></html>'
LOOP = "TooManyRedirects: Exceeded 30 redirects."  # what `redirect_loop` raises, as the run names it


class ClockedStore(CaptureStore):
    """The capture store on the run's clock: a body saved without a time takes the runtime's `now` (the store itself takes the wall
    clock), so the read dates and the re-read dates of these tests are the ones they state."""

    def __init__(self, raw_dir: Path, at: datetime) -> None:
        super().__init__(raw_dir)
        self.at = at

    def save(self, url, content, content_type, status=None, headers=None, screenshot=None, fetched_at=None, route=None, user_agent=None):
        return super().save(url, content, content_type, status, headers, screenshot, fetched_at or self.at, route, user_agent)


def runtime_at(tmp_path: Path, session, at: datetime, **over):
    rt = make_runtime(tmp_path, session, at, **over)
    rt.store = rt.fetcher.store = ClockedStore(rt.settings.raw_dir, at)
    return rt


class NoNetwork:
    """A session that fails the test on any use: an offline verification reads the capture store and nothing else."""

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        raise AssertionError(f"an offline verification must not request anything; it asked for {url}")


class Conditional(FakeSession):
    """KDE's server as a conditional GET meets it: the product page answers 304 to the ETag it gave."""

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        if url == KDE_PRODUCT and (headers or {}).get("If-None-Match") == '"v1"':
            self.calls.append((url, dict(headers or {})))
            return FakeResponse(304, b"", {"ETag": '"v1"'})
        return super().get(url, headers, timeout, allow_redirects)


class WebDriverException(Exception):
    """A stand-in of selenium's exception of that name, which CI does not install (selenium comes with the scrape extra): like it, a
    subclass of Exception that is neither RuntimeError nor OSError, whose message runs on past its first line with the session's details
    and a stack trace."""


class TimeoutException(WebDriverException):
    """A stand-in of selenium's page-load timeout."""


# what chromedriver says when the connection is reset and when the page does not load in time (constructed, of its shape)
RESET = "Message: unknown error: net::ERR_CONNECTION_RESET\n  (Session info: chrome=154.0.0.0)\nStacktrace:\n#0 0x5581f7b5ff83 <unknown>\n#1 0x5581f784a3b7 <unknown>\n"
TIMED_OUT = "Message: timeout: Timed out receiving message from renderer: 59.421\n  (Session info: chrome=154.0.0.0)\n"


class FailingBrowser(FakeBrowser):
    """FakeBrowser with pages the browser itself fails on: `failing[url]` is raised from `get` (constructed), every other page is served
    as FakeBrowser serves it."""

    def __init__(self, pages: dict[str, tuple[str, str, int | None]], failing: dict[str, Exception]) -> None:
        super().__init__(pages)
        self.failing = failing

    def get(self, url, wait_for=None, scroll=True, timeout_s=45.0, gate=None):
        if url in self.failing:
            self.visited.append(url)
            raise self.failing[url]
        return super().get(url, wait_for, scroll, timeout_s, gate)


def redirect_loop(url: str):
    """A URL that redirects in a loop, as requests meets it (constructed): neither a response nor a missing one."""
    raise requests.exceptions.TooManyRedirects("Exceeded 30 redirects.")


def kde_session(page: str | None = None, status: int = 200, session: FakeSession | None = None) -> FakeSession:
    s = session or FakeSession()
    s.add(KDE_PJ1, 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    s.add(KDE_PRODUCT, status, fixture_text(*KDE_PAGE) if page is None else page, ETag='"v1"')
    return s


def crawl_kde(tmp_path: Path) -> Path:
    """The acquisition run as it happens: discovery through products.json, the product page fetched and saved, the candidates file
    written (the two other products of the page answer 404 and are gone)."""
    rt = runtime_at(tmp_path, kde_session(), NOW)
    jobs.discover("kde", rt=rt)
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["candidates"] == 1
    return Path(rep["candidates_file"])


def promoted(cands: Path, out: Path) -> Path:
    """The candidates file as a promoted catalogue directory holds it: `sources.json` and `components.json`, the record without the
    `capture` the candidates file gives it (promote keeps none on a record)."""
    data = json.loads(cands.read_text())
    out.mkdir(parents=True, exist_ok=True)
    (out / "sources.json").write_text(json.dumps(data["sources"]))
    (out / "components.json").write_text(json.dumps([{k: v for k, v in c.items() if k != "capture"} for c in data["components"]]))
    return out


def checks_of(run: verify.Run) -> dict[str, verify.FieldCheck]:
    return {c.field: c for c in run.checks}


def report_name(catalogue: Path, tail: str = "") -> str:
    """The report a run of today writes: the catalogue's directory or file name and the first eight hex digits of the SHA-1 of its
    resolved path, then `tail` (the source filter, the online mode)."""
    where = catalogue.resolve()
    return f"provenance_{TODAY}_{where.name.removesuffix('.json')}_{hashlib.sha1(str(where).encode()).hexdigest()[:8]}{tail}.json"


def refused_register(tmp_path: Path) -> Path:
    """The access register as it stands with KDE's row refusing (constructed: its terms read as prohibiting automated access), as
    when the owner changes a row after the fetch."""
    reg = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    [row] = [r for r in reg["hosts"] if r["host"] == "kdedirect.com"]
    row["terms"] = "prohibits_automation"
    path = tmp_path / "access_register_refused.json"
    path.write_text(json.dumps(reg))
    return path


def with_second_kde_part(cands: Path, out: Path, first: bool = False) -> Path:
    """The crawl's candidates file with the real KDE2315XF-885 record of tests/fixtures/ingest/calc_match/kde.json and its source added
    (first or last in the file): two parts on one host."""
    data = json.loads(cands.read_text())
    other = json.loads((CALC_MATCH / "kde.json").read_text())
    comp = other["components"][0]
    data["components"].insert(0 if first else len(data["components"]), comp)
    data["sources"] += [s for s in other["sources"] if s["id"] == comp["provenance"]["kv"]["source_id"]]
    out.write_text(json.dumps(data))
    return out


def runcam_record(tmp_path: Path) -> tuple[jobs.Runtime, Path]:
    """RunCam's Phoenix 2 SP page saved on the crawl's date and the candidates file its adapter makes of it."""
    page = fixture_bytes("runcam.com", "product_runcam-phoenix-2-sp_excerpt.html")
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    cap = rt.store.save(RUNCAM_PAGE, page, "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    path = tmp_path / "runcam.json"
    write_candidates([REGISTRY["runcam"].parse_specs(CaptureStore.as_raw_capture(cap), page, "camera", "PHOENIX2-SPV3", "RunCam Phoenix 2 SP V3")], path)
    return rt, path


def source_id(url: str) -> str:
    """A source's id as `make_source` gives it: the URL names the source."""
    return "src-" + hashlib.sha1(url.encode()).hexdigest()[:10]


def uiuc_session() -> FakeSession:
    """UIUC's four volume pages and their data files as the saved excerpts hold them (tests/fixtures/ingest/uiuc for volume 1 and the
    PHY-010 subset, tests_scrape/fixtures/m-selig.ae.illinois.edu/UIUC-propDB for volumes 2 to 4); every other link answers 404."""
    subset, sizes = REPO_ROOT / "tests" / "fixtures" / "ingest" / "uiuc", FIXTURES / UIUC_HOST / "UIUC-propDB"
    sess = FakeSession()
    for v, page in enumerate(VOLUME_PAGES, start=1):
        sess.add(page, 200, ((subset if v == 1 else sizes) / f"volume-{v}" / f"propDB-volume-{v}.html").read_bytes())
        for tree in (subset,) if v == 1 else (subset, sizes):
            for f in sorted((tree / f"volume-{v}" / "data").glob("*.txt")):
                sess.add(f"https://{UIUC_HOST}/props/volume-{v}/data/{f.name}", 200, f.read_bytes(), "text/plain")
    return sess


# ================================================================= offline: the saved capture re-parsed
def test_offline_every_field_of_a_saved_page_verifies_and_nothing_is_requested(tmp_path):
    cands = crawl_kde(tmp_path)
    later = runtime_at(tmp_path, NoNetwork(), LATER)
    rep = verify.verify(cands, rt=later)
    assert rep["mode"] == "offline" and rep["records"] == rep["components"] == 1 and rep["fields"] == KDE_FIELDS and rep["captures"] == 1
    assert rep["counts"] == {"verified": KDE_FIELDS} and rep["by_source"] == {"kde": {"fields": KDE_FIELDS, "verified": KDE_FIELDS}}
    assert rep["not_verified"] == []
    report = Path(rep["report"])
    assert report == later.settings.status_dir / report_name(cands) and json.loads(report.read_text())["counts"] == rep["counts"]
    assert later.fetcher.log == []
    kv = checks_of(verify.run_checks(cands, rt=later))["kv"]
    assert (kv.status, kv.capture["how"], kv.checked_on, kv.read_on, kv.source) == ("verified", "sha256", READ_ON, READ_ON, "kde")
    # promote keeps no capture on the record: the candidates file of that source and read date names it by its sha256
    sourced = promoted(cands, tmp_path / "sourced")
    rep = verify.verify(sourced, rt=later)
    assert rep["counts"] == {"verified": KDE_FIELDS}
    assert checks_of(verify.run_checks(sourced, rt=later))["kv"].capture["how"] == "sha256"
    # with no candidates file to name it, the store's capture of the URL on the read date is the one
    bare = runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=tmp_path / "no-candidates")
    run = verify.run_checks(sourced, rt=bare)
    assert {c.status for c in run.checks} == {"verified"} and checks_of(run)["kv"].capture["how"] == "read date"


def test_a_changed_value_is_reported_with_both_numbers(tmp_path):
    """The store's capture of the read date prints Rm 0.198 Ω where the catalogue holds 0.202 (constructed: the saved page with that
    one value replaced). The field is `different` with both numbers; the thirteen others verify."""
    sourced = promoted(crawl_kde(tmp_path / "crawl"), tmp_path / "sourced")
    rt = runtime_at(tmp_path / "verify", NoNetwork(), LATER)
    changed = fixture_text(*KDE_PAGE).replace("0.202 Ω", "0.198 Ω")
    rt.store.save(KDE_PRODUCT, changed.encode(), "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    rep = verify.verify(sourced, rt=rt)
    assert rep["counts"] == {"different": 1, "verified": KDE_FIELDS - 1} and rep["by_source"]["kde"] == {"different": 1, "fields": KDE_FIELDS, "verified": KDE_FIELDS - 1}
    [d] = rep["not_verified"]
    assert (d["field"], d["status"], d["stored"], d["found"]) == ("rm_ohm", "different", 0.202, 0.198)
    assert d["url"] == KDE_PRODUCT and d["source"] == "kde" and d["checked_on"] == READ_ON and d["capture"]["how"] == "read date"
    assert d["component"] == "RF-MOT-934037FA" and d["derivation"] == "parsed_html"


def test_a_field_the_reparse_no_longer_gives_is_absent(tmp_path):
    """A field the capture of the read date no longer gives is `absent` with the stored value, never a pass: the KDE page without its
    Rm row (constructed: the saved page with that row cut), and the T-Motor U8II Pro page without its test-data table (constructed: the
    saved page with that table cut), whose two thrust tables (one per throttle sweep) are then absent, each named."""
    sourced = promoted(crawl_kde(tmp_path / "crawl"), tmp_path / "sourced")
    rt = runtime_at(tmp_path / "verify", NoNetwork(), LATER)
    no_rm = re.sub(r"<tr>\s*<td>Rm \(Phase to Phase Resistance Delta Wound\)</td>\s*<td>0\.202 Ω</td>\s*</tr>\s*", "", fixture_text(*KDE_PAGE))
    assert "Rm (Phase" not in no_rm
    rt.store.save(KDE_PRODUCT, no_rm.encode(), "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    rep = verify.verify(sourced, rt=rt)
    assert rep["counts"] == {"absent": 1, "verified": KDE_FIELDS - 1} and rep["by_source"]["kde"] == {"absent": 1, "fields": KDE_FIELDS, "verified": KDE_FIELDS - 1}
    [d] = rep["not_verified"]
    assert (d["field"], d["status"], d["stored"], d["checked_on"], d["capture"]["how"]) == ("rm_ohm", "absent", 0.202, READ_ON, "read date") and "found" not in d
    # a thrust table: the page without its test-data table gives no table of this source
    page = fixture_bytes("store.tmotor.com", "product_u8ii_pro_excerpt.html")
    at = datetime(2026, 10, 10, 7, 0, tzinfo=UTC)
    crawl = runtime_at(tmp_path / "tm-crawl", NoNetwork(), LATER)
    cap = crawl.store.save(TMOTOR_PAGE, page, "text/html; charset=utf-8", 200, {}, fetched_at=at)
    write_candidates([REGISTRY["tmotor"].parse_specs(CaptureStore.as_raw_capture(cap), page, "motor", "U8II Pro KV100", "T-Motor U8II Pro KV100")], tmp_path / "tmotor.json")
    tmotor = promoted(tmp_path / "tmotor.json", tmp_path / "tm-sourced")
    spec_table, test_table = re.findall(rb"<table>.*?</table>", page, re.S)
    assert b"Thrust<br/>(g)" in test_table and b"Thrust" not in spec_table
    rt = runtime_at(tmp_path / "tm-verify", NoNetwork(), LATER)
    rt.store.save(TMOTOR_PAGE, page.replace(test_table, b""), "text/html; charset=utf-8", 200, {}, fetched_at=at)
    rep = verify.verify(tmotor, rt=rt)
    # 8 fields with io_at_v 24 from the page's 'Idle Current(24V) 1.0A' (CAT-037); 'Internal Resistance: 134-141mΩ' prints a range, no one figure
    assert rep["counts"] == {"absent": 1, "verified": 8}
    [d] = rep["not_verified"]
    assert (d["field"], d["status"], d["checked_on"]) == ("thrust_tables", "absent", "2026-10-10") and "found" not in d
    assert d["stored"] == {"tables": 2, "labels": ["47 V, 27x8.8 in, 2 blades, 11 points", "47 V, 28x9.2 in, 2 blades, 11 points"]}


def test_a_missing_capture_is_reported_and_an_older_capture_is_used_and_named(tmp_path):
    sourced = promoted(crawl_kde(tmp_path / "crawl"), tmp_path / "sourced")
    rt = runtime_at(tmp_path / "verify", NoNetwork(), LATER)
    rep = verify.verify(sourced, rt=rt)
    assert rep["counts"] == {"no_capture": KDE_FIELDS} and len(rep["not_verified"]) == KDE_FIELDS
    first = rep["not_verified"][0]
    assert first["status"] == "no_capture" and first["note"] == f"the store holds no capture of {KDE_PRODUCT}" and "capture" not in first
    page = fixture_bytes(*KDE_PAGE)
    rt.store.save(KDE_PRODUCT, page, "text/html; charset=utf-8", 200, {}, fetched_at=NOW + timedelta(days=2))
    rep = verify.verify(sourced, rt=rt)
    assert rep["counts"] == {"no_capture": KDE_FIELDS}
    assert rep["not_verified"][0]["note"] == f"no capture of {KDE_PRODUCT} on or before the read date {READ_ON}; the store's first is of 2026-11-09"
    # a block's evidence on the read date is never the capture, whether the status said so or only the page did (constructed: a challenge
    # page answered with 200), and neither is an error answer the store kept (constructed: a 404 line); an older body is, and the result
    # says it is older
    rt.store.save(KDE_PRODUCT, b"<html><title>Just a moment...</title></html>", "text/html", 403, {"x-rotorforge-blocked": "HTTP 403"}, fetched_at=NOW)
    rt.store.save(KDE_PRODUCT, b"<html><title>Just a moment...</title><body>Checking your browser</body></html>", "text/html", 200,
                  {"x-rotorforge-blocked": "challenge interstitial"}, fetched_at=NOW + timedelta(minutes=1))
    rt.store.save(KDE_PRODUCT, b"<html><title>404 Not Found</title><body>Page not found</body></html>", "text/html", 404, {}, fetched_at=NOW + timedelta(minutes=2))
    rt.store.save(KDE_PRODUCT, page, "text/html; charset=utf-8", 200, {}, fetched_at=NOW - timedelta(days=6))
    run = verify.run_checks(sourced, rt=rt)
    kv = checks_of(run)["kv"]
    assert {c.status for c in run.checks} == {"verified"} and kv.capture["how"] == "before the read date" and kv.checked_on == "2026-11-01"
    assert kv.note == f"no capture of the read date {READ_ON}; the newest before it, of 2026-11-01, is used"


def test_the_newest_capture_of_the_read_date_is_used_else_the_newest_before_it(tmp_path):
    """Several captures of the page and none that a candidates file names (the promoted record, and a store without the crawl's
    candidates file): the newest capture of the read date is the one, else the newest before it, whatever order the index lists them
    in and whichever of them would verify (constructed: copies of the saved page, as it is and printing Rm 0.198 Ω, saved at stated
    times, the newer of each pair first)."""
    sourced = promoted(crawl_kde(tmp_path / "crawl"), tmp_path / "sourced")
    page, other = fixture_bytes(*KDE_PAGE), fixture_text(*KDE_PAGE).replace("0.202 Ω", "0.198 Ω").encode()
    rt = runtime_at(tmp_path / "verify", NoNetwork(), LATER)

    def save(body: bytes, at: datetime) -> None:
        rt.store.save(KDE_PRODUCT, body, "text/html; charset=utf-8", 200, {}, fetched_at=at)

    def rm() -> verify.FieldCheck:
        checks = checks_of(verify.run_checks(sourced, rt=rt))
        assert {c.status for f, c in checks.items() if f != "rm_ohm"} == {"verified"} and len(checks) == KDE_FIELDS
        return checks["rm_ohm"]

    save(page, NOW - timedelta(days=3))
    save(other, NOW - timedelta(days=6))
    c = rm()
    assert (c.status, c.checked_on, c.capture["how"], c.capture["fetched_at"]) == ("verified", "2026-11-04", "before the read date", "2026-11-04T23:00:00+00:00")
    assert c.note == f"no capture of the read date {READ_ON}; the newest before it, of 2026-11-04, is used"
    save(other, NOW - timedelta(days=1))  # a newer capture before the read date is the one, though it no longer verifies
    c = rm()
    assert (c.status, c.stored, c.found, c.checked_on, c.capture["how"]) == ("different", 0.202, 0.198, "2026-11-06", "before the read date")
    save(page, NOW - timedelta(hours=1))  # captures of the read date come before any older one, and the newest of them is the one
    save(other, NOW - timedelta(hours=2))
    c = rm()
    assert (c.status, c.checked_on, c.capture["how"], c.capture["fetched_at"], c.note) == ("verified", READ_ON, "read date", "2026-11-07T22:00:00+00:00", None)
    save(other, NOW)
    c = rm()
    assert (c.status, c.stored, c.found, c.capture["how"], c.capture["fetched_at"]) == ("different", 0.202, 0.198, "read date", "2026-11-07T23:00:00+00:00")


def test_a_records_own_capture_is_used_for_the_source_of_its_url_alone(tmp_path):
    """A record whose fields cite two sources (constructed: the KDE record's KV attributed to the datasheet its page links, which the
    store does not hold): the record's own capture is of the page, so it checks the page's thirteen fields and never the datasheet's
    KV, which has no capture; the same from the promoted record, whose capture only the crawl's candidates file names, under the
    page's source."""
    cands = crawl_kde(tmp_path)
    data = json.loads(cands.read_text())
    [page_source] = data["sources"]
    data["sources"].append({**page_source, "id": source_id(DATASHEET), "url": DATASHEET, "title": "KDE6213XF-108 Design Geometry Dimensions Specification Sheet"})
    data["components"][0]["provenance"]["kv"]["source_id"] = source_id(DATASHEET)
    own = data["components"][0]["capture"]
    assert own["url"] == KDE_PRODUCT
    two = tmp_path / "two_sources.json"
    two.write_text(json.dumps(data))
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    for catalogue in (two, promoted(two, tmp_path / "sourced")):
        rep = verify.verify(catalogue, rt=rt)
        assert rep["counts"] == {"no_capture": 1, "verified": KDE_FIELDS - 1}, catalogue.name
        [kv] = rep["not_verified"]
        assert (kv["field"], kv["url"], kv["source"], kv["note"]) == ("kv", DATASHEET, "kde", f"the store holds no capture of {DATASHEET}") and "capture" not in kv
        assert {c.capture["sha256"] for c in verify.run_checks(catalogue, rt=rt).checks if c.field != "kv"} == {own["sha256"]}


def test_a_read_date_the_provenance_omits_is_the_sources_else_the_newest_capture_is_used_and_named(tmp_path):
    """A field's provenance without its read date (constructed: every `retrieved_at` removed) takes the source's; with neither (constructed:
    the source's removed too) the newest capture is used and the result says so, never an older one (constructed: an older capture of the
    page printing another Rm)."""
    cands = crawl_kde(tmp_path)
    data = json.loads(cands.read_text())
    assert [s["retrieved_at"] for s in data["sources"]] == [READ_ON]
    for p in data["components"][0]["provenance"].values():
        del p["retrieved_at"]
    edited = tmp_path / "no-read-dates.json"
    edited.write_text(json.dumps(data))
    rt = runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=tmp_path / "no-candidates")
    rt.store.save(KDE_PRODUCT, fixture_text(*KDE_PAGE).replace("0.202 Ω", "0.198 Ω").encode(), "text/html; charset=utf-8", 200, {}, fetched_at=NOW - timedelta(days=6))
    run = verify.run_checks(promoted(edited, tmp_path / "sourced"), rt=rt)
    assert {(c.status, c.read_on, c.capture["how"], c.checked_on) for c in run.checks} == {("verified", READ_ON, "read date", READ_ON)}
    del data["sources"][0]["retrieved_at"]
    edited.write_text(json.dumps(data))
    run = verify.run_checks(promoted(edited, tmp_path / "sourced-undated"), rt=rt)
    kv = checks_of(run)["kv"]
    assert {c.status for c in run.checks} == {"verified"} and kv.read_on is None and (kv.capture["fetched_at"], kv.capture["how"]) == ("2026-11-07T23:00:00+00:00", "newest")
    assert kv.note == "the provenance states no read date; the newest capture is used"


def test_an_indexed_capture_whose_file_is_gone_is_no_capture(tmp_path):
    """The index names the capture of the read date, whose file was since deleted (constructed): no capture, and the result names the line."""
    sourced = promoted(crawl_kde(tmp_path), tmp_path / "sourced")
    rt = runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=tmp_path / "no-candidates")
    [row] = [r for r in rt.store.index(KDE_HOST) if r["url"] == KDE_PRODUCT]
    Path(row["path"]).unlink()
    rep = verify.verify(sourced, rt=rt)
    assert rep["counts"] == {"no_capture": KDE_FIELDS}
    assert {d["note"] for d in rep["not_verified"]} == {f"the capture of {READ_ON} (sha256 {row['sha256'][:12]}) is indexed but its file is missing"}


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its permissions")
def test_a_capture_the_run_cannot_read_is_not_reparsed_with_the_reason(tmp_path):
    """The capture of the read date is there but cannot be read (constructed: its permissions removed): not re-parsed, with the reason."""
    sourced = promoted(crawl_kde(tmp_path), tmp_path / "sourced")
    rt = runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=tmp_path / "no-candidates")
    [row] = [r for r in rt.store.index(KDE_HOST) if r["url"] == KDE_PRODUCT]
    body = Path(row["path"])
    body.chmod(0)
    try:
        rep = verify.verify(sourced, rt=rt)
    finally:
        body.chmod(0o644)
    assert rep["counts"] == {"not_reparsed": KDE_FIELDS}
    assert {d["note"] for d in rep["not_verified"]} == {f"the saved capture is not readable: PermissionError: [Errno 13] Permission denied: '{body}'"}


def test_a_capture_outside_the_index_is_found_by_the_sha256_its_candidates_file_names(tmp_path):
    """A capture file under its host's directory with no index line (constructed: the body written and its line lost), which the
    candidates file names by its full sha256 and a repository-relative path, is found by that name and taken only when its bytes
    hash to the sha256 named. A file at the raw directory's root is no capture of the store: every capture is filed under its host."""
    page = fixture_bytes(*KDE_PAGE)
    sha = hashlib.sha256(page).hexdigest()
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    (rt.settings.raw_dir / "www.kdedirect.com").mkdir(parents=True)
    legacy = rt.settings.raw_dir / "www.kdedirect.com" / f"{sha[:16]}.html"
    legacy.write_bytes(page)
    cap = RawCapture(url=KDE_PRODUCT, fetched_at=date(2026, 10, 10), content_type="text/html", sha256=sha,
                     path=f"catalog_data/raw/www.kdedirect.com/{sha[:16]}.html")
    rt.settings.candidates_dir.mkdir(parents=True)
    cands = rt.settings.candidates_dir / "kde_6213xf_108_page.json"
    write_candidates([REGISTRY["kde"].parse_specs(cap, page, "motor", "KDE6213XF-108", "KDE6213XF-108")], cands)
    sourced = promoted(cands, tmp_path / "sourced")
    run = verify.run_checks(sourced, rt=rt)
    kv = checks_of(run)["kv"]
    assert {c.status for c in run.checks} == {"verified"} and len(run.checks) == KDE_FIELDS
    assert kv.capture == {"sha256": sha, "fetched_at": "2026-10-10", "how": "sha256"} and kv.checked_on == "2026-10-10"
    assert kv.note == f"the capture file {sha[:16]}.html is in no index of the store; the candidates file names it by its sha256"
    legacy.write_bytes(page.replace("0.202 Ω".encode(), "0.198 Ω".encode()))  # constructed: the file no longer holds the body the record names
    rep = verify.verify(sourced, rt=rt)
    assert rep["counts"] == {"no_capture": KDE_FIELDS}
    assert rep["not_verified"][0]["note"] == f"the capture the record names (sha256 {sha[:12]}) is not in the store; the store holds no capture of {KDE_PRODUCT}"
    legacy.unlink()
    (rt.settings.raw_dir / f"{sha[:16]}.html").write_bytes(page)  # the body at the store's root
    assert verify.verify(sourced, rt=rt)["counts"] == {"no_capture": KDE_FIELDS}


def test_a_record_is_checked_against_the_capture_its_own_entry_names(tmp_path):
    """Two candidates files name captures of the KDE page for the same source and read date: the crawl's, for this part, and a later
    file's, for another part (constructed: the page saved again that day with another Rm, under another component id). The promoted
    record is checked against the capture its own entry names, never the later file's."""
    cands = crawl_kde(tmp_path)
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    changed = fixture_text(*KDE_PAGE).replace("0.202 Ω", "0.198 Ω")
    other = rt.store.save(KDE_PRODUCT, changed.encode(), "text/html; charset=utf-8", 200, {}, fetched_at=NOW + timedelta(minutes=30))
    data = json.loads(cands.read_text())
    comp = data["components"][0]
    own = comp["capture"]["sha256"]
    comp.update(id="RF-MOT-00000000", capture={**comp["capture"], "sha256": other.sha256, "path": other.path, "fetched_at": other.fetched_at})
    later_file = rt.settings.candidates_dir / "kde_20261107T233000.json"
    later_file.write_text(json.dumps(data))
    assert sorted(p.name for p in rt.settings.candidates_dir.glob("*.json")) == [cands.name, later_file.name]
    run = verify.run_checks(promoted(cands, tmp_path / "sourced"), rt=rt)
    assert {c.status for c in run.checks} == {"verified"} and {c.capture["sha256"] for c in run.checks} == {own}


def test_a_body_indexed_under_two_urls_is_taken_from_the_line_of_the_sources_own_url(tmp_path):
    """The store indexes one body once per URL that served it (constructed: the KDE page's bytes saved again later that day under a
    collection path, as a Shopify store serves one product at two URLs). The capture a record names by its sha256 is taken from the
    index line of the source's own URL, so its date is the date that URL served it."""
    cands = crawl_kde(tmp_path)
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    body = fixture_text(*KDE_PAGE).encode()
    twin = rt.store.save("https://www.kdedirect.com/collections/motors/products/kde6213xf-108", body, "text/html; charset=utf-8", 200, {},
                         fetched_at=NOW + timedelta(minutes=30))
    own = json.loads(cands.read_text())["components"][0]["capture"]
    assert twin.sha256 == own["sha256"] == hashlib.sha256(body).hexdigest()
    run = verify.run_checks(cands, rt=rt)
    assert {c.status for c in run.checks} == {"verified"}
    assert {json.dumps(c.capture) for c in run.checks} == {json.dumps({"sha256": own["sha256"], "fetched_at": "2026-11-07T23:00:00+00:00", "how": "sha256"})}


def test_the_ledger_files_a_capture_under_its_own_urls_source_and_reads_past_files_that_are_not_candidates(tmp_path):
    """A candidates record that also cites another source (constructed: the KDE record's Rm joined from the eCalc read, as calc_match joins
    it) files its page's capture under the page's source only. The directory's other files are skipped: a list that is not a candidates
    file and a file cut short (both constructed, of the shapes catalog_data/candidates holds beside the job files: seller and workshop
    seed lists)."""
    cands = crawl_kde(tmp_path)
    data = json.loads(cands.read_text())
    ecalc = json.loads((CALC_MATCH / "ecalc_motors.json").read_text())["sources"][0]
    data["components"][0]["provenance"]["rm_ohm"] = {"source_id": ecalc["id"], "derivation": "read_calculator", "retrieved_at": READ_ON}
    data["sources"].append(ecalc)
    cands.write_text(json.dumps(data))
    (cands.parent / "seller_seeds.json").write_text(json.dumps([{"component_id": "RF-MOT-934037FA", "store": "kdedirect", "url": KDE_PRODUCT}]))
    (cands.parent / "cut_short.json").write_text('{"sources": [')
    page_source = data["sources"][0]["id"]
    assert verify.capture_ledger(cands.parent) == {(page_source, READ_ON): [{**data["components"][0]["capture"], "component": "RF-MOT-934037FA"}]}
    run = verify.run_checks(promoted(cands, tmp_path / "sourced"), rt=runtime_at(tmp_path, NoNetwork(), LATER))
    assert {c.status for c in run.checks} == {"verified"} and checks_of(run)["kv"].capture["how"] == "sha256"


def test_a_catalogue_is_read_from_a_directory_or_a_candidates_file_of_either_format(tmp_path):
    """The record verifies alike from a catalogue directory whose components sit in `components/<category>.json`, from a candidates file in
    the list format (each record with its own `source`) and from one with a single `source` key: the formats `read_candidates` reads, each
    made of the crawl's file."""
    cands = crawl_kde(tmp_path)
    data = json.loads(cands.read_text())
    [src], [comp] = data["sources"], data["components"]
    split = tmp_path / "split"
    (split / "components").mkdir(parents=True)
    (split / "sources.json").write_text(json.dumps([src]))
    (split / "components" / "motor.json").write_text(json.dumps([comp]))
    as_list, single = tmp_path / "as_list.json", tmp_path / "single_source.json"
    as_list.write_text(json.dumps([{**comp, "source": src}]))
    single.write_text(json.dumps({"source": src, "components": [comp]}))
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    for path in (split, as_list, single):
        rep = verify.verify(path, rt=rt)
        assert (rep["records"], rep["counts"]) == (1, {"verified": KDE_FIELDS}), path.name


def test_each_catalogue_gets_its_own_report_on_the_same_day(tmp_path):
    """Runs on one day over four catalogues write four reports, none replacing another: the crawl's candidates file, a copy of it with one
    value edited (constructed: a mass the page does not print), the sourced directory promoted from the first and a directory of the same
    name promoted from the second in another place (as an evidence run snapshots catalog_data/sourced). A source filter writes its own
    report beside them; a run again over a catalogue with the same filter and mode replaces that day's report of it."""
    cands = crawl_kde(tmp_path)
    data = json.loads(cands.read_text())
    data["components"][0]["mass_g"] = 365.0  # constructed: a mass the page does not print
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps(data))
    sourced, snapshot = promoted(cands, tmp_path / "sourced"), promoted(edited, tmp_path / "snapshot" / "sourced")
    rt, out = runtime_at(tmp_path, NoNetwork(), LATER), tmp_path / "out"
    reports = {p: Path(verify.verify(p, rt=rt, reports_dir=out)["report"]) for p in (cands, edited, sourced, snapshot)}
    assert {p: r.name for p, r in reports.items()} == {p: report_name(p) for p in reports} and len(set(reports.values())) == 4
    assert sorted(out.iterdir()) == sorted(reports.values())
    assert reports[sourced].name.startswith(f"provenance_{TODAY}_sourced_") and reports[snapshot].name.startswith(f"provenance_{TODAY}_sourced_")
    saved = {p: json.loads(r.read_text()) for p, r in reports.items()}
    assert {p: rep["counts"] for p, rep in saved.items()} == {cands: {"verified": KDE_FIELDS}, edited: {"different": 1, "verified": KDE_FIELDS - 1},
                                                              sourced: {"verified": KDE_FIELDS}, snapshot: {"different": 1, "verified": KDE_FIELDS - 1}}
    assert {p: rep["catalogue"] for p, rep in saved.items()} == {p: str(p) for p in reports}
    filtered = verify.verify(cands, source="kde", rt=rt, reports_dir=out)
    assert Path(filtered["report"]).name == report_name(cands, "_kde") and len(list(out.iterdir())) == 5
    assert verify.verify(cands, rt=rt, reports_dir=out)["report"] == str(reports[cands]) and len(list(out.iterdir())) == 5


def test_a_field_whose_source_the_catalogue_does_not_hold_is_unknown_source(tmp_path):
    """One field's provenance names a source id the catalogue's sources lack, another a source row without its URL (both constructed).
    Neither field is checked, each says why, and the other fields still verify against the page."""
    cands = crawl_kde(tmp_path)
    data = json.loads(cands.read_text())
    comp = data["components"][0]
    comp["provenance"]["mass_g"]["source_id"] = "src-0000000000"
    data["sources"].append({**{k: v for k, v in data["sources"][0].items() if k != "url"}, "id": "src-no-url"})
    comp["provenance"]["shaft_mm"]["source_id"] = "src-no-url"
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps(data))
    rep = verify.verify(edited, rt=runtime_at(tmp_path, NoNetwork(), LATER))
    assert rep["counts"] == {"unknown_source": 2, "verified": KDE_FIELDS - 2}
    assert rep["by_source"] == {"kde": {"fields": KDE_FIELDS - 2, "verified": KDE_FIELDS - 2}, "unknown source": {"fields": 2, "unknown_source": 2}}
    assert {d["field"]: (d["status"], d["note"]) for d in rep["not_verified"]} == {
        "mass_g": ("unknown_source", "the provenance names src-0000000000, which the catalogue's sources do not hold"),
        "shaft_mm": ("unknown_source", "the catalogue's source src-no-url names no URL to read it from")}
    assert all("capture" not in d for d in rep["not_verified"])


def test_thrust_tables_are_compared_table_for_table(tmp_path):
    page = fixture_bytes("store.tmotor.com", "product_u8ii_pro_excerpt.html")
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    cap = rt.store.save(TMOTOR_PAGE, page, "text/html; charset=utf-8", 200, {}, fetched_at=datetime(2026, 10, 10, 7, 0, tzinfo=UTC))
    path = tmp_path / "tmotor.json"
    write_candidates([REGISTRY["tmotor"].parse_specs(CaptureStore.as_raw_capture(cap), page, "motor", "U8II Pro KV100", "T-Motor U8II Pro KV100")], path)
    rep = verify.verify(path, rt=rt)
    # io_at_v 24 (CAT-037) is the ninth; 'Internal Resistance: 134-141mΩ' prints a range of resistances, so the page states no one Rm
    assert rep["counts"] == {"verified": 9} and rep["by_source"] == {"tmotor": {"fields": 9, "verified": 9}}
    data = json.loads(path.read_text())
    assert [len(t["points"]) for t in data["components"][0]["thrust_tables"]] == [11, 11]  # one table per throttle sweep (CAT-040)
    label = "47 V, 27x8.8 in, 2 blades, 11 points"
    # one table held twice (constructed: the 27x8.8 table copied into the record again): the tables are compared as a multiset, so the
    # copy the page does not print is reported, never passed as a set would pass it
    twice = json.loads(json.dumps(data))
    twice["components"][0]["thrust_tables"].append(twice["components"][0]["thrust_tables"][0])
    doubled = tmp_path / "tmotor_doubled.json"
    doubled.write_text(json.dumps(twice))
    rep = verify.verify(doubled, rt=rt)
    [d] = rep["not_verified"]
    assert (d["field"], d["status"]) == ("thrust_tables", "different") and rep["counts"] == {"different": 1, "verified": 8}
    assert (d["stored"]["tables"], d["stored"]["not_in_the_reparse"]) == (3, [label]) and d["found"] == {"tables": 2, "not_stored": [], "first": None}
    assert (d["stored"]["first"]["voltage_v"], d["stored"]["first"]["prop_diameter_in"], len(d["stored"]["first"]["points"])) == (47.0, 27.0, 11)
    data["components"][0]["thrust_tables"][0]["points"][4]["thrust_g"] = 4000.0  # constructed: the page prints 3956 g at 60 % on 47 V
    path.write_text(json.dumps(data))
    rep = verify.verify(path, rt=rt)
    [d] = rep["not_verified"]
    assert (d["field"], d["status"]) == ("thrust_tables", "different") and rep["counts"] == {"different": 1, "verified": 8}
    assert d["stored"]["tables"] == d["found"]["tables"] == 2 and d["stored"]["not_in_the_reparse"] == [label] and d["found"]["not_stored"] == [label]
    assert d["stored"]["first"]["points"][4]["thrust_g"] == 4000.0 and d["found"]["first"]["points"][4]["thrust_g"] == 3956.0
    # the first stored table that differs is shown beside the re-parsed table of its voltage and size, wherever each list holds it
    # (constructed: the stored tables in reverse order, the first point of each changed)
    data = json.loads(path.read_text())
    tables = data["components"][0]["thrust_tables"]
    tables[0]["points"][4]["thrust_g"] = 3956.0
    tables[0]["points"][0]["thrust_g"], tables[1]["points"][0]["thrust_g"] = 2100.0, 2300.0
    data["components"][0]["thrust_tables"] = tables[::-1]
    path.write_text(json.dumps(data))
    [d] = verify.verify(path, rt=rt)["not_verified"]
    g28, g27 = "47 V, 28x9.2 in, 2 blades, 11 points", "47 V, 27x8.8 in, 2 blades, 11 points"
    assert d["stored"]["not_in_the_reparse"] == [g28, g27] and d["found"]["not_stored"] == [g27, g28]
    assert (d["stored"]["first"]["prop_diameter_in"], d["stored"]["first"]["points"][0]["thrust_g"]) == (28.0, 2300.0)
    assert (d["found"]["first"]["prop_diameter_in"], d["found"]["first"]["points"][0]["thrust_g"]) == (28.0, 2260.0)
    # the tables as the input of a computed field (constructed: the maximum power read as computed from the tables, whose highest power
    # is the 1450 W the page prints) verify when the tables do, and do not when a table differs
    data["components"][0]["thrust_tables"] = tables
    tables[0]["points"][0]["thrust_g"], tables[1]["points"][0]["thrust_g"] = 2038.0, 2260.0
    data["components"][0]["provenance"]["max_power_w"].update(derivation="computed", derived_from=["thrust_tables"])
    path.write_text(json.dumps(data))
    power = checks_of(verify.run_checks(path, rt=rt))["max_power_w"]
    assert (power.status, power.inputs, power.note) == ("verified", {"thrust_tables": "verified"}, "computed from thrust_tables (derivation computed): thrust_tables verified")
    data["components"][0]["thrust_tables"][1]["points"][0]["thrust_g"] = 2300.0
    path.write_text(json.dumps(data))
    power = checks_of(verify.run_checks(path, rt=rt))["max_power_w"]
    assert (power.status, power.inputs) == ("input_not_verified", {"thrust_tables": "different"})


def test_a_page_that_holds_many_parts_gives_each_part_only_its_own_record(tmp_path, monkeypatch):
    """ArduPilot's index is one capture for 171 boards (`parse_many`): every board's fields verify against it, a record of a board the
    index does not list (constructed: one record renamed) gets no other board's values, and a board the engine cannot file (constructed:
    the re-parse's record of one board under a category without a component id) or the parser holds (constructed: a hold note on one
    board's candidate, as an adapter writes one) is named in the reason its record is missing while every other board still verifies.
    Whatever the parser step says of the page reaches that reason, its errors too (constructed: the step wrapped to report one), and
    so it does when the page leaves no record at all (constructed: the index cut to two boards, one held, one the engine cannot file)."""
    page = fixture_bytes("ardupilot.org", "common-autopilots_excerpt.html")
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    cap = rt.store.save(ARDUPILOT_INDEX, page, "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    a = REGISTRY["ardupilot_hw"]
    path = tmp_path / "ardupilot.json"
    write_candidates(a.parse_many(CaptureStore.as_raw_capture(cap), page, "flight_controller", None, "Choosing an Autopilot"), path)
    rep = verify.verify(path, rt=rt)
    assert rep["components"] == 171 and rep["counts"] == {"verified": 342} and rep["captures"] == 1
    # online, the one page is read once for all 171 boards
    sess = FakeSession()
    sess.add(ARDUPILOT_INDEX, 200, page)
    rep = verify.verify(path, online=True, rt=runtime_at(tmp_path / "online", sess, LATER))
    assert sess.urls() == [ARDUPILOT_INDEX] and rep["counts"] == {"verified": 342} and rep["requests"] == 1
    data = json.loads(path.read_text())
    first, second = data["components"][:2]
    # the index of the read date listing a single board (constructed: the saved index cut to its first board link): that board verifies,
    # and the record of another board gets none of its values though the page gives one record only
    links = re.findall(rb'<a class="reference internal" href="common-[^"]+">[^<]*</a>', page)
    one_board = page
    for link in links[1:]:
        one_board = one_board.replace(link, b"", 1)
    assert len(links) > 171 and one_board.count(b'class="reference internal"') == 1
    pair = tmp_path / "pair.json"
    pair.write_text(json.dumps({**data, "components": [first, second]}))
    cut = runtime_at(tmp_path / "cut", NoNetwork(), LATER)
    cut.store.save(ARDUPILOT_INDEX, one_board, "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    rep = verify.verify(promoted(pair, tmp_path / "pair-sourced"), rt=cut)
    assert rep["counts"] == {"not_reparsed": 2, "verified": 2} and {d["component"] for d in rep["not_verified"]} == {second["id"]}
    assert {d["note"] for d in rep["not_verified"]} == {f"the re-parse gives no record of {second['id']} (it gives {first['id']})"}
    data["components"][0].update(id="RF-FC-00000000", mpn="NOT-ON-THE-INDEX")
    path.write_text(json.dumps(data))
    rep = verify.verify(path, rt=rt)
    assert rep["counts"] == {"not_reparsed": 2, "verified": 340}
    assert {d["note"] for d in rep["not_verified"]} == {"the re-parse gives no record of RF-FC-00000000 (it gives 171 records, none of this id)"}
    write_candidates(a.parse_many(CaptureStore.as_raw_capture(cap), page, "flight_controller", None, "Choosing an Autopilot"), path)
    parse_many = type(a).parse_many

    def one_unfiled(self, *args, **kwargs):
        recs = parse_many(self, *args, **kwargs)
        for r in recs:
            if r.mpn == second["mpn"]:
                r.category = "not_a_category"
        return recs

    monkeypatch.setattr(type(a), "parse_many", one_unfiled)
    rep = verify.verify(path, rt=rt)
    assert rep["counts"] == {"not_reparsed": 2, "verified": 340} and {d["component"] for d in rep["not_verified"]} == {second["id"]}
    why = (f"the re-parse gives no record of {second['id']} (it gives 170 records, none of this id); the re-parse gives candidates the catalogue cannot "
           f"file: {second['brand']} {second['mpn']} (not_a_category): KeyError: 'not_a_category'")
    assert {d["note"] for d in rep["not_verified"]} == {why}
    # the parser holding one board: its record is told the hold, which the parser gives for the page read, not for a board
    reason = "the board's row names no processor (constructed)"

    def one_held(self, *args, **kwargs):
        recs = parse_many(self, *args, **kwargs)
        for r in recs:
            if r.mpn == second["mpn"]:
                r.notes.append(HELD_PREFIX + reason)
        return recs

    monkeypatch.setattr(type(a), "parse_many", one_held)
    rep = verify.verify(path, rt=rt)
    assert rep["counts"] == {"not_reparsed": 2, "verified": 340} and {d["component"] for d in rep["not_verified"]} == {second["id"]}
    missing = f"the re-parse gives no record of {second['id']} (it gives 170 records, none of this id)"
    assert {d["note"] for d in rep["not_verified"]} == {f"{missing}; held by the parser: {ARDUPILOT_INDEX}: {reason}"}
    # the parser step reporting an error while it keeps the other boards: the error reaches the reason too
    parse_capture = verify._parse_capture
    error = f"{ARDUPILOT_INDEX}: reading one board failed: ValueError: no processor row (constructed)"

    def reports_an_error(*args):
        parsed = parse_capture(*args)
        args[-1]["errors"].append(error)
        return parsed

    monkeypatch.setattr(verify, "_parse_capture", reports_an_error)
    rep = verify.verify(path, rt=rt)
    assert rep["counts"] == {"not_reparsed": 2, "verified": 340}
    assert {d["note"] for d in rep["not_verified"]} == {f"{missing}; {error}; held by the parser: {ARDUPILOT_INDEX}: {reason}"}
    monkeypatch.setattr(verify, "_parse_capture", parse_capture)
    # the index of the read date listing two boards, the first held and the second a candidate the engine cannot file: the page leaves
    # no record, and each board's record is told everything the parser said, never one reason in place of the other
    two_boards = page
    for link in links[2:]:
        two_boards = two_boards.replace(link, b"", 1)
    assert two_boards.count(b'class="reference internal"') == 2
    boards = json.loads(pair.read_text())["components"]  # the first two boards' records as the crawl gave them (the first is renamed above)

    def held_and_unfiled(self, *args, **kwargs):
        recs = parse_many(self, *args, **kwargs)
        assert [r.mpn for r in recs] == [b["mpn"] for b in boards]
        recs[0].notes.append(HELD_PREFIX + reason)
        recs[1].category = "not_a_category"
        return recs

    monkeypatch.setattr(type(a), "parse_many", held_and_unfiled)
    two = runtime_at(tmp_path / "two", NoNetwork(), LATER)
    two.store.save(ARDUPILOT_INDEX, two_boards, "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    rep = verify.verify(tmp_path / "pair-sourced", rt=two)
    assert rep["counts"] == {"not_reparsed": 4}
    said = (f"held by the parser: {ARDUPILOT_INDEX}: {reason}; the re-parse gives candidates the catalogue cannot file: {boards[1]['brand']} {boards[1]['mpn']} "
            "(not_a_category): KeyError: 'not_a_category'")
    assert {(d["component"], d["note"]) for d in rep["not_verified"]} == {(b["id"], f"the re-parse gives no record of {b['id']}; {said}") for b in boards}


def test_a_capture_the_reparse_cannot_read_is_not_reparsed_with_the_reason(tmp_path, monkeypatch):
    """The re-parse passes the gates `jobs.reparse` passes, and each stops it with `not_reparsed` and its reason, never a pass: the register
    as it stands (constructed: KDE's row refusing since the fetch), a record nothing names (constructed: one board's MPN removed from
    ArduPilot's index of 171 boards, which names no single board), a page whose tables are pictures (T-Motor's MN601-S page: each
    picture is a paid transcription request, which a re-parse never makes) and the adapter's picture hook failing (constructed)."""
    cands = crawl_kde(tmp_path / "kde")
    rep = verify.verify(cands, rt=runtime_at(tmp_path / "kde", NoNetwork(), LATER, register_path=refused_register(tmp_path)))
    assert rep["counts"] == {"not_reparsed": KDE_FIELDS} and {d["note"] for d in rep["not_verified"]} == {f"refused by the register: {KDE_REFUSED}"}
    assert {d["capture"]["how"] for d in rep["not_verified"]} == {"sha256"}, "the capture is there; the register refuses its re-parse"
    # nothing names the part
    page = fixture_bytes("ardupilot.org", "common-autopilots_excerpt.html")
    rt = runtime_at(tmp_path / "ardupilot", NoNetwork(), LATER)
    cap = rt.store.save(ARDUPILOT_INDEX, page, "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    path = tmp_path / "ardupilot.json"
    write_candidates(REGISTRY["ardupilot_hw"].parse_many(CaptureStore.as_raw_capture(cap), page, "flight_controller", None, "Choosing an Autopilot"), path)
    data = json.loads(path.read_text())
    del data["components"][0]["mpn"]
    path.write_text(json.dumps(data))
    rep = verify.verify(path, rt=rt)
    assert rep["counts"] == {"not_reparsed": 2, "verified": 340}
    assert {d["note"] for d in rep["not_verified"]} == {"held: MPN unknown to the frontier entry and to the page; capture saved, a human names the part"}
    # tables that are pictures: the record the image route made (a stand-in transcriber gives two of the values the real MN601-S
    # picture prints, read by eye on 2026-11-07 as in test_tmotor.py) is held by the re-parse, which sends no picture anywhere
    html = fixture_bytes("uav-en.tmotor.com", "product_mn601-s_excerpt.html")
    rt = runtime_at(tmp_path / "uav", NoNetwork(), LATER)
    cap = rt.store.save(UAV_PAGE, html, "text/html", 200, {}, fetched_at=NOW)
    uav = REGISTRY["tmotor_uav"]
    monkeypatch.setattr(uav, "transcriber", lambda p: {"tables": [], "specs": {"kv": 170, "weight_g": 250}})
    path = tmp_path / "mn601s.json"
    write_candidates([uav.parse_specs(CaptureStore.as_raw_capture(cap), html, "motor", "MN601-S", "MN601-S", images=["spec.jpg"])], path)
    assert {k: p["derivation"] for k, p in json.loads(path.read_text())["components"][0]["provenance"].items()} == {"kv": "extracted_image", "mass_g": "extracted_image"}
    sent: list[str] = []
    monkeypatch.setattr(uav, "transcriber", lambda p: sent.append(p) or {"tables": [], "specs": {}})
    rep = verify.verify(path, rt=rt)
    assert rep["counts"] == {"not_reparsed": 2} and {d["note"] for d in rep["not_verified"]} == {"held: " + jobs.PICTURES_HELD.format(n=10)}
    assert sent == [] and rt.fetcher.log == [], "no picture is transcribed or fetched"

    def broken(self, html, url):
        raise ValueError("no Parameter tab")

    monkeypatch.setattr(type(uav), "table_images", broken)
    rep = verify.verify(path, rt=rt)
    assert rep["counts"] == {"not_reparsed": 2} and {d["note"] for d in rep["not_verified"]} == {"listing the table pictures failed: ValueError: no Parameter tab"}
    # online, a source whose adapter is not built (tmotor_uav is a placeholder until its image route passes) is not read again
    sess = FakeSession()
    rep = verify.verify(path, online=True, rt=runtime_at(tmp_path / "uav", sess, LATER))
    assert rep["counts"] == {"not_reread": 2} and sess.urls() == []
    assert {d["note"] for d in rep["not_verified"]} == {f"the tmotor_uav adapter is placeholder, so its source is not read online ({uav.note})"}


def test_a_page_the_parser_holds_or_fails_on_is_not_reparsed_with_the_reason(tmp_path, monkeypatch):
    """The parser's own verdict reaches the field: RunCam's page of the read date without its Specs section (constructed: the section cut)
    gives a held candidate, the parser raising on the page (constructed) a parse failure, and a candidate of a category the engine gives
    no component id (constructed: the re-parse's record filed under an unknown category, as a new adapter's category met an engine that
    lacked its code) a candidate the catalogue cannot file; every field says which, and the run goes on to the next part."""
    rt, path = runcam_record(tmp_path / "runcam")
    sourced = promoted(path, tmp_path / "sourced")
    parse_specs = type(REGISTRY["runcam"]).parse_specs
    page = fixture_text("runcam.com", "product_runcam-phoenix-2-sp_excerpt.html")
    no_specs, cut = re.subn(r'<section\s+id="specs".*?</section>', "", page, flags=re.S)
    assert cut == 1
    held = runtime_at(tmp_path / "held", NoNetwork(), LATER)
    held.store.save(RUNCAM_PAGE, no_specs.encode(), "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    rep = verify.verify(sourced, rt=held)
    assert rep["counts"] == {"not_reparsed": 5} and all(d["note"].startswith("held: " + runcam.NO_SPECS_TABLE) for d in rep["not_verified"])

    def parser_fails(self, cap, content, category, mpn, name=None):
        raise ValueError("unexpected table layout")

    monkeypatch.setattr(type(REGISTRY["runcam"]), "parse_specs", parser_fails)
    rep = verify.verify(sourced, rt=rt)
    assert rep["counts"] == {"not_reparsed": 5}
    assert all(d["note"].startswith(f"{RUNCAM_PAGE}: parse failed: ValueError: unexpected table layout") for d in rep["not_verified"])

    def unfiled(self, cap, content, category, mpn, name=None):
        rec = parse_specs(self, cap, content, category, mpn, name)
        rec.category = "not_a_category"
        return rec

    monkeypatch.setattr(type(REGISTRY["runcam"]), "parse_specs", unfiled)
    kde = crawl_kde(tmp_path / "kde")  # a second part, of another source, after the RunCam part in one catalogue
    both = tmp_path / "both.json"
    runcam_data, kde_data = json.loads(path.read_text()), json.loads(kde.read_text())
    both.write_text(json.dumps({"sources": runcam_data["sources"] + kde_data["sources"], "components": runcam_data["components"] + kde_data["components"]}))
    rt.store.save(KDE_PRODUCT, fixture_bytes(*KDE_PAGE), "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    rep = verify.verify(both, rt=rt)
    assert rep["counts"] == {"not_reparsed": 5, "verified": KDE_FIELDS} and rep["by_source"]["runcam"] == {"fields": 5, "not_reparsed": 5}
    unfiled = "the re-parse gives candidates the catalogue cannot file: RunCam PHOENIX2-SPV3 (not_a_category): KeyError: 'not_a_category'"
    assert all(d["note"].startswith(unfiled) for d in rep["not_verified"])


def test_a_parser_that_reads_its_frontier_entry_gets_it_on_the_reparse(tmp_path):
    """A UIUC data file states no size; the volume page's line above its link does, and discovery files that line in the file's frontier
    entry, which the parser reads. The 21 records the crawl makes of the saved volume pages and data files verify against their captures
    because the re-parse is given the same entry (without it every size is held as unsettled)."""
    crawl = runtime_at(tmp_path, uiuc_session(), NOW)
    jobs.discover("uiuc", rt=crawl)
    rep = jobs.refresh_specs("uiuc", rt=crawl)
    assert rep["candidates"] == 21
    rep = verify.verify(rep["candidates_file"], rt=runtime_at(tmp_path, NoNetwork(), LATER))
    assert (rep["components"], rep["captures"], rep["counts"]) == (21, 21, {"verified": 89}) and set(rep["by_source"]) == {"uiuc"}


def test_a_page_read_at_its_spec_url_verifies_and_keeps_its_frontier_entry(tmp_path):
    """Holybro's documentation on the Markdown route (CAT-031): the crawl of the saved llms.txt and Pixhawk 6C specification page gives
    one record per case (`parse_many`, derivation parsed_markdown), and every field of both verifies against the saved .md capture. An
    entry filed at the page's own URL is read at its `.md` (the adapter's `spec_url`), which the capture and the source carry; its
    re-parse is named by that entry as `jobs.reparse` names it, so the entry's hold (constructed: the page's entry moved to the page URL
    and held, as llms.txt's reader holds a page documenting several products) holds the re-parse, never a pass."""
    host = "https://docs.holybro.com"
    llms, page = host + "/llms.txt", host + "/autopilot/pixhawk-6c/technical-specification"
    md = page + ".md"
    sess = FakeSession()
    sess.add(llms, 200, fixture_bytes("docs.holybro.com", "llms.txt"), "text/markdown; charset=utf-8")
    sess.add(md, 200, fixture_bytes("docs.holybro.com", "page_pixhawk-6c_technical-specification.md"), "text/markdown; charset=utf-8")
    crawl = runtime_at(tmp_path, sess, NOW, robots_texts={"docs.holybro.com": fixture_text("docs.holybro.com", "robots.txt")})
    jobs.discover("holybro", rt=crawl)
    rep = jobs.refresh_specs("holybro", rt=crawl)
    assert rep["candidates"] == 2
    cands = Path(rep["candidates_file"])
    data = json.loads(cands.read_text())
    assert [s["url"] for s in data["sources"]] == [md] and {p["derivation"] for c in data["components"] for p in c["provenance"].values()} == {"parsed_markdown"}
    fields = sum(len(c["provenance"]) for c in data["components"])
    later = runtime_at(tmp_path, NoNetwork(), LATER)
    rep = verify.verify(cands, rt=later)
    assert (rep["components"], rep["fields"], rep["captures"], rep["counts"]) == (2, fields, 1, {"verified": fields}) and set(rep["by_source"]) == {"holybro"}
    fr = Frontier(later.settings.frontier_dir, "holybro")
    entry = fr.records.pop(md)
    entry.url = page
    entry.meta["held"] = "the page documents several products (constructed)"
    fr.records[page] = entry
    fr.save()
    assert REGISTRY["holybro"].spec_url(page) == md
    rep = verify.verify(cands, rt=later)
    assert rep["counts"] == {"not_reparsed": fields} and {d["note"] for d in rep["not_verified"]} == {"held: the page documents several products (constructed)"}


def test_the_adapter_that_reparses_a_source_is_named_never_guessed(tmp_path):
    """cdn.shopify.com serves several makers' datasheets (the emax and the kde adapters claim it, among others). The KDE6213XF-108
    datasheet the saved page links (constructed: the record's KV attributed to it) is re-parsed by kde because the crawl filed it in
    kde's frontier; without that entry, because the source's publisher is KDE Direct; without a publisher, because the record's brand
    is; with none of these nobody is named and the plan says why, naming every adapter that claims the host, as for a host no adapter
    claims (constructed: a copy of the page on example.com)."""
    claimants = sorted(a.name for a in adapters_for_host(DATASHEET) if a.kind != "store")
    assert {"emax", "kde"} <= set(claimants)
    cands = crawl_kde(tmp_path)
    data = json.loads(cands.read_text())
    [page_source] = data["sources"]
    sheet = {**page_source, "id": source_id(DATASHEET), "url": DATASHEET, "title": "KDE6213XF-108 Design Geometry Dimensions Specification Sheet"}
    data["sources"].append(sheet)
    data["components"][0]["provenance"]["kv"]["source_id"] = sheet["id"]
    path = tmp_path / "with_datasheet.json"

    def plan(publisher: str | None, brand: str | None, frontier: bool) -> dict:
        sheet["publisher"], data["components"][0]["brand"] = publisher, brand
        path.write_text(json.dumps(data))
        rt = runtime_at(tmp_path, NoNetwork(), LATER, **({} if frontier else {"frontier_dir": tmp_path / "no-frontier"}))
        return {e["url"]: e for e in verify.verify(path, dry_run=True, rt=rt)["would_check"]}[DATASHEET]

    by_kde = {"url": DATASHEET, "source": "kde", "route": "http"}
    assert plan(None, None, frontier=True) == by_kde, "the crawl filed the datasheet the page links under kde"
    assert plan("KDE Direct", None, frontier=False) == by_kde and plan(None, "KDE Direct", frontier=False) == by_kde
    assert plan(None, None, frontier=False) == {"url": DATASHEET, "source": None, "route": None,
                                                "why": f"cdn.shopify.com is claimed by {', '.join(claimants)}; neither the source's publisher nor the record's brand tells them apart"}
    # a host no adapter claims: not re-parsed offline, not read again online, and nothing is asked of it
    elsewhere = "https://www.example.com/products/kde6213xf-108"
    data["sources"] = [{**page_source, "id": source_id(elsewhere), "url": elsewhere}]
    for p in data["components"][0]["provenance"].values():
        p["source_id"] = source_id(elsewhere)
    path.write_text(json.dumps(data))
    rt = runtime_at(tmp_path / "elsewhere", NoNetwork(), LATER)
    rt.store.save(elsewhere, fixture_bytes(*KDE_PAGE), "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    why = "no adapter claims www.example.com and no frontier holds the URL"
    rep = verify.verify(path, rt=rt)
    assert rep["counts"] == {"not_reparsed": KDE_FIELDS} and {d["note"] for d in rep["not_verified"]} == {why}
    assert rep["by_source"] == {"www.example.com": {"fields": KDE_FIELDS, "not_reparsed": KDE_FIELDS}}
    sess = FakeSession()
    rep = verify.verify(path, online=True, rt=runtime_at(tmp_path / "elsewhere", sess, LATER))
    assert rep["counts"] == {"not_reread": KDE_FIELDS} and sess.urls() == []
    assert {d["note"] for d in rep["not_verified"]} == {f"{why}; a source is read again on its adapter's route only"}


def test_a_computed_field_is_checked_through_its_inputs_and_says_so(tmp_path):
    """RunCam's adapter computes the body width from the printed dimensions (a square face) and the analog system from 'Signal
    System: NTSC / PAL'. The re-parse computes both again from the page; when the provenance names the inputs (constructed:
    `derived_from` dims) and the catalogue's dims no longer verify (constructed: a length the page does not print), the width does
    not verify either."""
    rt, path = runcam_record(tmp_path)
    checks = checks_of(verify.run_checks(path, rt=rt))
    assert {f: c.status for f, c in checks.items()} == dict.fromkeys(("mass_g", "dims", "system", "shutter", "body_width_mm"), "verified")
    width = checks["body_width_mm"]
    assert width.derivation == "computed" and width.via == "reparse" and width.note.startswith("computed by the adapter from the page's printed values")
    data = json.loads(path.read_text())
    comp = data["components"][0]
    comp["provenance"]["body_width_mm"]["derived_from"] = ["dims"]
    comp["dims"]["l_mm"] = 20.0
    path.write_text(json.dumps(data))
    checks = checks_of(verify.run_checks(path, rt=rt))
    width = checks["body_width_mm"]
    assert checks["dims"].status == "different" and width.status == "input_not_verified" and width.inputs == {"dims": "different"}
    assert width.note == "computed from dims (derivation computed): dims different; its own re-parse: verified"


def ardupilot_record(tmp_path: Path, page_name: str, url: str, mpn: str, edit=None) -> tuple:
    """A saved ArduPilot board page (tests_scrape/fixtures/ardupilot.org/) through the board adapter into a candidates file, offline, its
    capture saved at NOW; `edit` changes the component dict (a constructed record)."""
    page = fixture_bytes("ardupilot.org", page_name)
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    cap = rt.store.save(url, page, "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    path = tmp_path / f"{mpn}.json"
    write_candidates([REGISTRY["ardupilot_hw"].parse_specs(CaptureStore.as_raw_capture(cap), page, "flight_controller", mpn, None)], path)
    if edit:
        data = json.loads(path.read_text())
        edit(data["components"][0])
        path.write_text(json.dumps(data))
    return rt, path, page


def test_a_count_computed_from_the_pages_statements_verifies_only_as_its_reparse_computes_it(tmp_path, monkeypatch, capsys):
    """ArduPilot's SDMODELH7V2 page (saved 2026-11-07) gives '9x PWM outputs (9th pwm output is for NeoPixel LED string via the LED pad)':
    the board adapter files motor_outputs 8, computed, its `derived_from` the two statements, which are the page's words and no field of
    the record. Read offline, the field verifies because its re-parse works the same value out from the same statements, and says so.
    A computed field's statements are checked as the re-parse files them: (a) statements on no page of the board (constructed on the
    same record) are `different`, both lists kept, and the CLI exits 1; (b) a count the re-parse files as stated (the SP Racing H7 RF
    page's 8) relabelled computed is `different`; (c) a mixed list, a field and a statement, on a record whose re-parse gives no
    motor_outputs (the Orbit H743 page) is `absent`, never verified through the field alone. An entry is a field's name only in a
    field name's shape; a bare number or a phrase that opens with a word is a statement (constructed checks)."""
    sd_url = "https://ardupilot.org/copter/docs/common-SDMODELH7V2.html"
    statements = ["9x PWM outputs", "(9th pwm output is for NeoPixel LED string via the LED pad)"]
    rt, path, _page = ardupilot_record(tmp_path / "real", "common-SDMODELH7V2_excerpt.html", sd_url, "SDMODELH7V2")
    assert json.loads(path.read_text())["components"][0]["provenance"]["motor_outputs"]["derived_from"] == statements
    checks = checks_of(verify.run_checks(path, rt=rt))
    motors = checks["motor_outputs"]
    assert (motors.status, motors.derivation, motors.via, motors.inputs) == ("verified", "computed", "reparse", None)
    assert motors.note == ("computed from the page's statements '9x PWM outputs', '(9th pwm output is for NeoPixel LED string via the LED pad)' "
                           "(derivation computed): its own re-parse gives the value computed from the same statements: verified")
    assert {f: c.status for f, c in checks.items()} == dict.fromkeys(checks, "verified") and "reparsed" not in motors.as_dict()
    # (a) statements on no page of this board
    fake = ["12x PWM outputs", "(PWM12 defaults to serial LED)"]

    def swap(c: dict) -> None:
        c["provenance"]["motor_outputs"]["derived_from"] = fake

    rt, path, page = ardupilot_record(tmp_path / "a", "common-SDMODELH7V2_excerpt.html", sd_url, "SDMODELH7V2", swap)
    assert all(s.encode() not in page for s in fake)
    motors = checks_of(verify.run_checks(path, rt=rt))["motor_outputs"]
    assert (motors.status, motors.stored, motors.found) == ("different", {"derived_from": fake}, {"derivation": "computed", "derived_from": statements})
    assert motors.note == ("computed from the page's statements '12x PWM outputs', '(PWM12 defaults to serial LED)' (derivation computed), but its re-parse "
                           "gives the value computed from '9x PWM outputs', '(9th pwm output is for NeoPixel LED string via the LED pad)'")
    for var, attr in (("RAW_DIR", "raw_dir"), ("FRONTIER_DIR", "frontier_dir"), ("CANDIDATES_DIR", "candidates_dir"), ("STATUS_DIR", "status_dir")):
        monkeypatch.setenv(var, str(getattr(rt.settings, attr)))
    monkeypatch.setattr(verify, "runtime", lambda settings=None: rt)
    assert cli.main(["verify", "--catalogue", str(path), "--reports-dir", str(tmp_path / "out")]) == 1
    assert json.loads(capsys.readouterr().out)["counts"]["different"] == 1
    # (b) a count the re-parse files as stated, relabelled computed
    relabelled = ["9x PWM Outputs", "(PWM9 for the LED)"]

    def relabel(c: dict) -> None:
        assert c["motor_outputs"] == 8 and c["provenance"]["motor_outputs"]["derivation"] == "parsed_html"
        c["provenance"]["motor_outputs"].update({"derivation": "computed", "derived_from": relabelled, "note": "constructed"})

    rt, path, page = ardupilot_record(tmp_path / "b", "common-spracingh7-rf_excerpt.html", "https://ardupilot.org/copter/docs/common-spracingh7-rf.html",
                                      "SPRACINGH7-RF", relabel)
    motors = checks_of(verify.run_checks(path, rt=rt))["motor_outputs"]
    assert (motors.status, motors.found) == ("different", {"derivation": "parsed_html", "derived_from": []})
    assert motors.note == ("computed from the page's statements '9x PWM Outputs', '(PWM9 for the LED)' (derivation computed), but its re-parse gives the value "
                           "as parsed_html from no statement")
    # (c) a field and a statement, on a record whose re-parse gives no motor_outputs
    mixed = ["uarts", "13x PWM outputs(one for serial LED by default)"]

    def add(c: dict) -> None:
        assert "motor_outputs" not in c
        c["motor_outputs"] = 12
        c["provenance"]["motor_outputs"] = {**c["provenance"]["uarts"], "derivation": "computed", "derived_from": mixed, "note": "constructed"}

    rt, path, page = ardupilot_record(tmp_path / "c", "common-orbith743_excerpt.html", "https://ardupilot.org/copter/docs/common-orbith743.html", "ORBITH743", add)
    checks = checks_of(verify.run_checks(path, rt=rt))
    motors = checks["motor_outputs"]
    assert (checks["uarts"].status, motors.status, motors.via, motors.inputs) == ("verified", "absent", "reparse", {"uarts": "verified"})
    assert motors.note == ("computed from uarts and the page's statements '13x PWM outputs(one for serial LED by default)' (derivation computed): its own "
                           "re-parse gives no such value: absent; uarts verified")

    # which entries are a field's name (constructed checks): a bare number and a phrase that opens with a word are statements
    def check(derived_from: list[str], reparsed: list[str], derivation: str = "computed", **fields: verify.FieldCheck) -> verify.FieldCheck:
        c = verify.FieldCheck(component="RF-FC-X", brand="ArduPilot", mpn="X", field="motor_outputs", source_id="s", url=sd_url, source="ardupilot_hw",
                              derivation="computed", read_on="2026-11-07", status="verified", derived_from=derived_from,
                              reparsed={"derivation": derivation, "derived_from": reparsed})
        verify._resolve_inputs([c, *fields.values()])
        return c

    for entries in (["12", "(PWM12 for LED)"], ["up to 11 outputs", "(PWM11 for LED)"]):
        c = check(entries, entries)
        assert (c.status, c.inputs) == ("verified", None) and c.note.startswith(f"computed from the page's statements {', '.join(map(repr, entries))}"), entries
    # a mixed list needs both: its field must verify, whatever the re-parse gives
    uarts = verify.FieldCheck(component="RF-FC-X", brand="ArduPilot", mpn="X", field="uarts", source_id="s", url=sd_url, source="ardupilot_hw",
                              derivation="parsed_html", read_on="2026-11-07", status="different")
    c = check(["uarts", "(PWM11 for LED)"], ["uarts", "(PWM11 for LED)"], uarts=uarts)
    assert (c.status, c.inputs) == ("input_not_verified", {"uarts": "different"})
    assert c.note == "computed from uarts and the page's statements '(PWM11 for LED)' (derivation computed): uarts different; its own re-parse: verified"
    # the re-parse's own derivation and list, in order: the same statements filed as stated, or in another order, are another derivation
    for c in (check(statements, statements, derivation="parsed_html"), check(statements, statements[::-1])):
        assert c.status == "different" and c.stored == {"derived_from": statements}, c.found


def test_a_computed_field_passes_through_its_inputs_only_when_its_own_reparse_gives_nothing(tmp_path, monkeypatch):
    """With its inputs named (constructed: `derived_from` dims) and verifying, a computed width that the re-parse computes to another value
    (constructed: a stored 20 mm where the page's 19×19×21 mm gives 19) stays `different` with both values, never a pass through its
    inputs; a width the re-parse does not compute at all (constructed: the adapter's square-face rule switched off) verifies through its
    inputs and says the computation was not run again. An input without provenance, or a cycle of inputs, never verifies."""
    rt, path = runcam_record(tmp_path)
    data = json.loads(path.read_text())
    comp = data["components"][0]
    assert comp["body_width_mm"] == 19.0 and comp["dims"] == {"l_mm": 19.0, "w_mm": 19.0, "h_mm": 21.0}

    def checks_with(width: float, **derived: list[str]) -> dict[str, verify.FieldCheck]:
        edited = json.loads(json.dumps(data))
        edited["components"][0]["body_width_mm"] = width
        for name, inputs in derived.items():
            edited["components"][0]["provenance"][name]["derived_from"] = inputs
        path.write_text(json.dumps(edited))
        return checks_of(verify.run_checks(path, rt=rt))

    width = checks_with(20.0, body_width_mm=["dims"])["body_width_mm"]
    assert (width.status, width.stored, width.found, width.via, width.inputs) == ("different", 20.0, 19.0, "reparse", {"dims": "verified"})
    assert width.note == "computed from dims (derivation computed): dims verified"
    with monkeypatch.context() as m:
        m.setattr(runcam, "square_face_width", lambda dims: None)
        checks = checks_with(19.0, body_width_mm=["dims"])
    width = checks["body_width_mm"]
    assert checks["dims"].status == "verified" and (width.status, width.via, width.inputs, width.found) == ("verified", "inputs", {"dims": "verified"}, None)
    assert width.note == "computed from dims (derivation computed), which verify (dims verified); the computation is not run again here (its own re-parse: absent)"
    width = checks_with(19.0, body_width_mm=["dims", "resolution"])["body_width_mm"]
    assert (width.status, width.inputs) == ("input_not_verified", {"dims": "verified", "resolution": "no provenance"})
    checks = checks_with(19.0, body_width_mm=["system"], system=["body_width_mm"])
    assert checks["body_width_mm"].status == checks["system"].status == "input_not_verified"
    assert {checks["body_width_mm"].inputs["system"], checks["system"].inputs["body_width_mm"]} == {"cyclic inputs", "input_not_verified"}


def test_a_calculator_readout_is_checked_through_its_inputs(tmp_path):
    """A calculator readout leaves no page to re-parse. Joined to a manufacturer motor (constructed: the KDE record's Rm attributed to
    the eCalc source of the real read of 2026-11-07, as calc_match joins a field the maker's page lacks), it is checked through the
    join key's KV, read from the maker's page; a calculator-only record (the real eCalc motor reads) has no input from a document."""
    cands = crawl_kde(tmp_path)
    ecalc = json.loads((CALC_MATCH / "ecalc_motors.json").read_text())
    data = json.loads(cands.read_text())
    comp = data["components"][0]
    comp["provenance"]["rm_ohm"] = {"source_id": ecalc["sources"][0]["id"], "derivation": "read_calculator", "retrieved_at": READ_ON,
                                    "note": "calculator entry KDE Direct KDE6213XF-108"}
    data["sources"].append(ecalc["sources"][0])
    merged = tmp_path / "merged.json"
    merged.write_text(json.dumps(data))
    later = runtime_at(tmp_path, NoNetwork(), LATER)
    rep = verify.verify(merged, rt=later)
    assert rep["counts"] == {"verified": KDE_FIELDS} and rep["by_source"] == {"ecalc": {"fields": 1, "verified": 1}, "kde": {"fields": KDE_FIELDS - 1, "verified": KDE_FIELDS - 1}}
    rm = checks_of(verify.run_checks(merged, rt=later))["rm_ohm"]
    assert (rm.status, rm.via, rm.inputs, rm.capture, rm.checked_on) == ("verified", "inputs", {"kv": "verified"}, None, READ_ON)
    assert rm.note.startswith("read from a calculator (derivation read_calculator), whose readout leaves no page to re-parse: checked through its inputs")
    assert verify.verify(merged, dry_run=True, rt=later)["would_check"] == [
        {"url": KDE_PRODUCT, "source": "kde", "route": "structured, then http"}, {"url": ecalc["sources"][0]["url"], "source": "ecalc", "route": "through its inputs"}]
    # a calculator's thrust table goes through the same inputs (constructed: one table attributed to the eCalc read), never through a capture
    calc = {"source_id": ecalc["sources"][0]["id"], "derivation": "read_calculator", "retrieved_at": READ_ON}
    with_table = json.loads(json.dumps(data))
    with_table["components"][0]["thrust_tables"] = [{"voltage_v": 44.4, "prop_diameter_in": 22.0, "prop_pitch_in": 7.4, "prop_blades": 2,
                                                     "points": [{"throttle_pct": 100.0, "thrust_g": 5000.0}], "provenance": calc}]
    with_table["components"][0]["provenance"]["thrust_tables"] = calc
    table_file = tmp_path / "with_table.json"
    table_file.write_text(json.dumps(with_table))
    table = checks_of(verify.run_checks(table_file, rt=later))["thrust_tables"]
    assert (table.status, table.via, table.inputs, table.capture, table.source) == ("verified", "inputs", {"kv": "verified"}, None, "ecalc")
    assert table.note.startswith("read from a calculator (derivation read_calculator), whose readout leaves no page to re-parse: checked through its inputs")
    # a merged record keeps tables of two sources: the page's are compared with the page's re-parse alone (constructed: the same eCalc
    # table added to the T-Motor U8II Pro record of tests/fixtures/ingest/calc_match/tmotor.json, whose page is saved, its page tables
    # the two the page gives, one per throttle sweep, CAT-040, where the record holds the earlier read's three)
    page = fixture_bytes("store.tmotor.com", "product_u8ii_pro_excerpt.html")
    tm_rt = runtime_at(tmp_path / "tmotor", NoNetwork(), LATER)
    tm_cap = tm_rt.store.save(TMOTOR_PAGE, page, "text/html; charset=utf-8", 200, {}, fetched_at=datetime(2026, 10, 10, 7, 0, tzinfo=UTC))
    tm = json.loads((CALC_MATCH / "tmotor.json").read_text())
    read = REGISTRY["tmotor"].parse_specs(CaptureStore.as_raw_capture(tm_cap), page, "motor", "U8II Pro KV100", "T-Motor U8II Pro KV100")
    own = tm["components"][0]["provenance"]["thrust_tables"]
    assert len(tm["components"][0]["thrust_tables"]) == 3 and len(read.thrust_tables) == 2
    tm["components"][0]["thrust_tables"] = [{**t, "provenance": own} for t in read.thrust_tables]
    tm["components"][0]["thrust_tables"].append(with_table["components"][0]["thrust_tables"][0])
    tm["sources"].append(ecalc["sources"][0])
    tm_file = tmp_path / "tmotor_merged.json"
    tm_file.write_text(json.dumps(tm))
    checks = [c for c in verify.run_checks(tm_file, rt=tm_rt).checks if c.field == "thrust_tables"]
    assert sorted((c.source, c.status, c.via) for c in checks) == [("ecalc", "verified", "inputs"), ("tmotor", "verified", "reparse")]
    comp["kv"] = 110.0  # constructed: the KV it joined on no longer verifies
    merged.write_text(json.dumps(data))
    rep = verify.verify(merged, rt=later)
    assert rep["counts"] == {"different": 1, "input_not_verified": 1, "verified": KDE_FIELDS - 2}
    assert next(d for d in rep["not_verified"] if d["field"] == "rm_ohm")["inputs"] == {"kv": "different"}
    # limited to the calculator's source, the KV is not checked in that run, and the readout says so instead of verifying
    rep = verify.verify(merged, source="ecalc", rt=later)
    assert rep["fields"] == 1 and rep["counts"] == {"input_not_verified": 1} and Path(rep["report"]).name == report_name(merged, "_ecalc")
    assert rep["not_verified"][0]["inputs"] == {"kv": "not checked in a run limited to ecalc"}
    rep = verify.verify(CALC_MATCH / "ecalc_motors.json", rt=later)
    assert rep["counts"] == {"no_inputs": 96} and rep["by_source"] == {"ecalc": {"fields": 96, "no_inputs": 96}} and rep["components"] == 16
    assert rep["not_verified"][0]["note"].startswith("read from a calculator (derivation read_calculator): its readout leaves no page to re-parse")
    assert later.fetcher.log == []


# ================================================================= online: each source read again on its own route (fake sessions)
def test_online_an_unchanged_page_verifies_with_todays_date_after_the_structured_route(tmp_path):
    cands = crawl_kde(tmp_path)
    sess = kde_session()
    later = runtime_at(tmp_path, sess, LATER)
    run = verify.run_checks(cands, online=True, rt=later)
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT], "the store's products.json, the structured route, before the product page"
    assert sess.calls[1][1].get("If-None-Match") == '"v1"', "the GET is conditional on the stored capture's ETag"
    kv = checks_of(run)["kv"]
    assert {c.status for c in run.checks} == {"verified"} and {c.checked_on for c in run.checks} == {TODAY}
    assert kv.capture["how"] == "re-read, unchanged" and kv.note == ("products.json lists kde6213xf-108 (updated_at 2026-10-10T00:45:51-07:00); "
                                                                     f"unchanged since the capture of {READ_ON} (same sha256)")
    rows = [r for r in later.store.index(KDE_HOST) if r["url"] == KDE_PRODUCT]
    assert len(rows) == 2 and rows[-1]["fetched_at"].startswith(TODAY) and rows[-1]["duplicate"], "the re-read is saved as every fetch is"
    # the report of an online run
    rep = verify.verify(cands, online=True, rt=runtime_at(tmp_path, kde_session(), LATER))
    assert rep["mode"] == "online" and rep["counts"] == {"verified": KDE_FIELDS} and rep["requests"] == 2 and rep["captures_saved"] == 2
    assert rep["blocked_hosts"] == {} and rep["gone"] == [] and rep["browser_unavailable"] is None and Path(rep["report"]).name == report_name(cands, "_online")
    # a 304 to the conditional GET: the stored body is today's, and it verifies with today's date
    sess = kde_session(session=Conditional())
    run = verify.run_checks(cands, online=True, rt=runtime_at(tmp_path, sess, LATER))
    kv = checks_of(run)["kv"]
    assert {c.status for c in run.checks} == {"verified"} and kv.checked_on == TODAY and kv.capture["how"] == "304, the stored capture"
    assert kv.note.endswith(f"HTTP 304: unchanged since the capture of {READ_ON}")
    # products.json answering something else (constructed: the store front's HTML): it was not read, and the product page still is
    sess = kde_session()
    sess.add(KDE_PJ1, 200, "<html><head><title>KDE Direct</title></head><body><p>Store front</p></body></html>")
    run = verify.run_checks(cands, online=True, rt=runtime_at(tmp_path, sess, LATER))
    kv = checks_of(run)["kv"]
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT] and {c.status for c in run.checks} == {"verified"}
    assert kv.note == (f"products.json was not read (not a products.json page (JSONDecodeError: Expecting value: line 1 column 1 (char 0))); "
                       f"unchanged since the capture of {READ_ON} (same sha256)")
    # JSON of another shape (constructed: an array, a null product list, a product that is not an object, a handle that is a list) is no
    # products.json page either: the run is not stopped and goes on to the product page
    try:  # the interpreter's own words for a list as a key (Python 3.14 words it otherwise than 3.12)
        unhashable = str({h: None for h in [["kde6213xf-108"]]})
    except TypeError as e:
        unhashable = f"TypeError: {e}"
    for body, error in ((b"[]", "ValueError: the JSON holds list, not a products list"), (b'{"products": null}', "ValueError: the JSON holds products: NoneType, not a products list"),
                        (b'{"products": ["kde6213xf-108"]}', "ValueError: the products list holds a str, not a product object"),
                        (b'{"products": [{"handle": ["kde6213xf-108"]}]}', unhashable)):
        sess = kde_session()
        sess.add(KDE_PJ1, 200, body, "application/json")
        run = verify.run_checks(cands, online=True, rt=runtime_at(tmp_path, sess, LATER))
        assert sess.urls() == [KDE_PJ1, KDE_PRODUCT] and {c.status for c in run.checks} == {"verified"}, body
        assert checks_of(run)["kv"].note == f"products.json was not read (not a products.json page ({error})); unchanged since the capture of {READ_ON} (same sha256)"
    # products.json answering a JavaScript-only shell (constructed): a block that stops nothing; it was not read, and the product page
    # still is
    sess = kde_session()
    sess.add(KDE_PJ1, 200, SHELL)
    shell = runtime_at(tmp_path, sess, LATER)
    run = verify.run_checks(cands, online=True, rt=shell)
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT] and {c.status for c in run.checks} == {"verified"}
    assert run.online is not None and run.online.blocked == {} and not shell.fetcher.pacer.state(KDE_HOST).blocked
    assert re.fullmatch(rf"products\.json was not read \(EmptyShell: {re.escape(KDE_PJ1)}: empty shell \(JavaScript-only page\) \(saved [^)]+\)\); "
                        rf"unchanged since the capture of {READ_ON} \(same sha256\)", checks_of(run)["kv"].note)
    # products.json redirecting in a loop (constructed): it was not read, the request is logged and counted, and the product page still is
    sess = kde_session()
    sess.routes[KDE_PJ1] = redirect_loop
    loop = runtime_at(tmp_path, sess, LATER)
    run = verify.run_checks(cands, online=True, rt=loop)
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT] and {c.status for c in run.checks} == {"verified"}
    assert checks_of(run)["kv"].note == f"products.json was not read ({LOOP}); unchanged since the capture of {READ_ON} (same sha256)"
    assert run.requests == 2 and [(e["url"], e["status"], e["action"]) for e in loop.fetcher.log] == [(KDE_PJ1, None, "request failed"), (KDE_PRODUCT, 200, "ok")]
    assert loop.fetcher.log[0]["error"] == LOOP and loop.fetcher.pacer.state(KDE_HOST).network_failures == 0
    # an unchanged page is still re-parsed and compared: a value the catalogue holds that the page does not print (constructed: a mass
    # of 365 g) differs, with today's date, never verified because the page did not change
    data = json.loads(cands.read_text())
    mass = data["components"][0]["mass_g"]
    data["components"][0]["mass_g"] = 365.0
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps(data))
    rep = verify.verify(edited, online=True, rt=runtime_at(tmp_path, kde_session(), LATER))
    [d] = rep["not_verified"]
    assert rep["counts"] == {"different": 1, "verified": KDE_FIELDS - 1} and mass != 365.0
    assert (d["field"], d["stored"], d["found"], d["checked_on"], d["capture"]["how"]) == ("mass_g", 365.0, mass, TODAY, "re-read, unchanged")


def test_online_products_json_is_searched_for_the_handle_without_the_urls_query(tmp_path):
    """A source cited with a query (constructed: the KDE record's page cited as a store links one variant, `?variant=1`, its source id
    made of that URL as `make_source` makes it): products.json is searched for the URL's handle without the query (SCR-047's
    `url_handle`), so it lists the product, and the page is read at the URL as cited."""
    cands = crawl_kde(tmp_path)
    data = json.loads(cands.read_text())
    cited = KDE_PRODUCT + "?variant=1"
    data["sources"][0].update(id=source_id(cited), url=cited)
    for p in data["components"][0]["provenance"].values():
        p["source_id"] = source_id(cited)
    edited = tmp_path / "variant.json"
    edited.write_text(json.dumps(data))
    sess = kde_session()
    sess.add(cited, 200, fixture_text(*KDE_PAGE))
    run = verify.run_checks(edited, online=True, rt=runtime_at(tmp_path, sess, LATER))
    kv = checks_of(run)["kv"]
    assert sess.urls() == [KDE_PJ1, cited] and {c.status for c in run.checks} == {"verified"} and (kv.source, kv.url) == ("kde", cited)
    sha = hashlib.sha256(fixture_text(*KDE_PAGE).encode()).hexdigest()
    assert kv.note == (f"the store holds no capture of {cited}; products.json lists kde6213xf-108 (updated_at 2026-10-10T00:45:51-07:00); "
                       f"no stored capture to compare with; today's body (sha256 {sha[:12]}) re-parsed")


def test_online_a_changed_page_is_reparsed_and_diffed_field_by_field(tmp_path):
    cands = crawl_kde(tmp_path)
    changed = fixture_text(*KDE_PAGE).replace("0.202 Ω", "0.198 Ω")  # constructed: KDE prints another Rm
    later = runtime_at(tmp_path, kde_session(changed), LATER)
    rep = verify.verify(cands, online=True, rt=later)
    assert rep["counts"] == {"different": 1, "verified": KDE_FIELDS - 1}
    [d] = rep["not_verified"]
    assert (d["field"], d["status"], d["stored"], d["found"], d["checked_on"]) == ("rm_ohm", "different", 0.202, 0.198, TODAY)
    old, new = hashlib.sha256(fixture_text(*KDE_PAGE).encode()).hexdigest(), hashlib.sha256(changed.encode()).hexdigest()
    assert d["capture"] == {"sha256": new, "fetched_at": "2026-11-08T23:00:00+00:00", "how": "re-read, changed"}
    assert d["note"].endswith(f"changed since the capture of {READ_ON} (sha256 {old[:12]} to {new[:12]}); re-parsed")
    # a store without the capture the record names: today's body is re-parsed and compared, and the result says there was none to compare
    sess = kde_session()
    fresh = runtime_at(tmp_path / "fresh", sess, LATER)
    run = verify.run_checks(cands, online=True, rt=fresh)
    kv = checks_of(run)["kv"]
    assert {c.status for c in run.checks} == {"verified"} and (kv.checked_on, kv.capture["sha256"], kv.capture["how"]) == (TODAY, old, "re-read")
    assert kv.note.endswith(f"no stored capture to compare with; today's body (sha256 {old[:12]}) re-parsed")
    assert "If-None-Match" not in sess.calls[-1][1], "with no stored capture the GET is not conditional"


def test_online_a_404_or_a_410_is_gone(tmp_path):
    """The page answering 404 or 410 (constructed answers) is gone; another error status (constructed: 500) says nothing about the page, so
    its fields are not read again, never gone."""
    cands = crawl_kde(tmp_path)
    own = json.loads(cands.read_text())["components"][0]["capture"]["sha256"]
    for status in (404, 410):
        rep = verify.verify(cands, online=True, rt=runtime_at(tmp_path, kde_session(status=status), LATER))
        assert rep["counts"] == {"gone": KDE_FIELDS} and rep["gone"] == [KDE_PRODUCT] and rep["blocked_hosts"] == {}, status
        assert {d["note"].rsplit("; ", 1)[-1] for d in rep["not_verified"]} == {f"HTTP {status}"}
        assert {(d["checked_on"], d["capture"]["sha256"]) for d in rep["not_verified"]} == {(TODAY, own)}, "today's answer, the stored capture named"
    rep = verify.verify(cands, online=True, rt=runtime_at(tmp_path, kde_session(status=500), LATER))
    assert rep["counts"] == {"not_reread": KDE_FIELDS} and rep["gone"] == [] and rep["blocked_hosts"] == {}
    assert {d["note"].rsplit("; ", 1)[-1] for d in rep["not_verified"]} == {"HTTP 500"}


def test_online_a_refusal_or_no_response_leaves_the_source_not_reread(tmp_path, monkeypatch, capsys):
    """The register (constructed: KDE's row refusing), robots (constructed: a robots.txt that bars /products/), a page that gets no response
    (constructed: the connection reset on the request and on its retry), a page that redirects in a loop (constructed) and the pacer
    (constructed: products.json answering 503, so the host backs off) each keep the page from being read again: every field is
    `not_reread` with the reason, today's date and the stored capture it was not compared with, never verified."""
    cands = crawl_kde(tmp_path)
    own = {"sha256": json.loads(cands.read_text())["components"][0]["capture"]["sha256"], "fetched_at": "2026-11-07T23:00:00+00:00", "how": "sha256"}
    listed = "products.json lists kde6213xf-108 (updated_at 2026-10-10T00:45:51-07:00); "
    runs: list[jobs.Runtime] = []

    def online(sess: FakeSession, **over) -> tuple[dict, list[str]]:
        runs.append(runtime_at(tmp_path, sess, LATER, **over))
        rep = verify.verify(cands, online=True, rt=runs[-1])
        assert rep["counts"] == {"not_reread": KDE_FIELDS} and rep["gone"] == [] and rep["blocked_hosts"] == {}
        assert all(d["capture"] == own and d["checked_on"] == TODAY for d in rep["not_verified"])
        notes = {d["note"] for d in rep["not_verified"]}
        assert len(notes) == 1
        return rep, sess.urls() + [notes.pop()]

    def actions() -> list[tuple[str, str]]:
        return [(e["url"], e["action"]) for e in runs[-1].fetcher.log]

    rep, [note] = online(kde_session(), register_path=refused_register(tmp_path))
    assert note == f"products.json was not read ({KDE_REFUSED}); {KDE_REFUSED}" and rep["requests"] == 0
    rep, [pj, note] = online(kde_session(), robots_texts={KDE_HOST: "User-agent: *\nDisallow: /products/\n"})
    assert pj == KDE_PJ1 and rep["requests"] == 1
    assert note == listed + f"RobotsDisallowed: {KDE_PRODUCT}: robots.txt disallows it for our user agent; the owner may record a robots_override in the register row"

    def reset(url):
        raise ConnectionError("connection reset by peer")

    sess = kde_session()
    sess.routes[KDE_PRODUCT] = reset
    rep, [pj, first, retry, note] = online(sess)
    assert (pj, first, retry) == (KDE_PJ1, KDE_PRODUCT, KDE_PRODUCT) and rep["requests"] == 3 and rep["paused_hosts"] == {}
    assert note == listed + f"NetworkError: {KDE_PRODUCT}: ConnectionError: connection reset by peer (no response after one retry)"
    # a request that fails otherwise (constructed: the product page redirecting in a loop) is not retried, and neither charges nor stops
    # the host; the fetcher lets it pass unlogged, so the run logs it and counts it among its requests
    sess = kde_session()
    sess.routes[KDE_PRODUCT] = redirect_loop
    rep, [pj, page, note] = online(sess)
    assert (pj, page) == (KDE_PJ1, KDE_PRODUCT) and rep["paused_hosts"] == {} and note == listed + LOOP
    assert rep["requests"] == 2 and actions() == [(KDE_PJ1, "ok"), (KDE_PRODUCT, "request failed")] and runs[-1].fetcher.log[-1]["error"] == LOOP
    assert runs[-1].fetcher.pacer.state(KDE_HOST).network_failures == 0
    # the same on the retry after a request that got no response (constructed: the connection reset, then a redirect loop): the fetcher
    # logs the first request and its retry is logged by the run, once
    sess = kde_session()
    first_reset = [ConnectionError("connection reset by peer")]

    def reset_then_loop(url):
        if first_reset:
            raise first_reset.pop()
        return redirect_loop(url)

    sess.routes[KDE_PRODUCT] = reset_then_loop
    rep, [pj, first, retry, note] = online(sess)
    assert (pj, first, retry) == (KDE_PJ1, KDE_PRODUCT, KDE_PRODUCT) and note == listed + LOOP and rep["requests"] == 3
    assert actions() == [(KDE_PJ1, "ok"), (KDE_PRODUCT, "retry"), (KDE_PRODUCT, "request failed")] and rep["paused_hosts"] == {}
    # a fetch that fails after its answer was logged (constructed: saving the page's body fails, as on a full disk) is that one request,
    # never counted twice
    full = runtime_at(tmp_path, kde_session(), LATER)
    save = full.store.save

    def disk_full(url, *args, **kwargs):
        if url == KDE_PRODUCT:
            raise OSError(28, "No space left on device")
        return save(url, *args, **kwargs)

    full.store.save = disk_full
    rep = verify.verify(cands, online=True, rt=full)
    assert rep["counts"] == {"not_reread": KDE_FIELDS} and rep["requests"] == 2 and [e["action"] for e in full.fetcher.log] == ["ok", "ok"]
    assert {d["note"] for d in rep["not_verified"]} == {listed + "OSError: [Errno 28] No space left on device"}
    # at the run's limit of requests in a row without a response (constructed: a limit of one) the host sits out the run, and the
    # report names it; the CLI exits 2 as for a block
    sess = kde_session()
    sess.routes[KDE_PRODUCT] = reset
    rt = runtime_at(tmp_path, sess, LATER, max_network_failures=1)
    monkeypatch.setattr(verify, "runtime", lambda settings=None: rt)
    assert cli.main(["verify", "--catalogue", str(cands), "--online", "--reports-dir", str(tmp_path / "out")]) == 2
    rep = json.loads(capsys.readouterr().out)
    sits_out = "1 requests in a row got no response (SCRAPE_MAX_NETWORK_FAILURES=1); the last: ConnectionError: connection reset by peer"
    assert rep["paused_hosts"] == {KDE_HOST: sits_out} and rep["counts"] == {"not_reread": KDE_FIELDS}
    saved = json.loads(Path(rep["report"]).read_text())
    assert {d["note"] for d in saved["not_verified"]} == {listed + f"NetworkError: {KDE_PRODUCT}: ConnectionError: connection reset by peer (no response after one retry); "
                                                          f"{KDE_HOST} sits out the rest of this run: {sits_out}"}
    sess = kde_session()
    sess.add(KDE_PJ1, 503, b"Service Unavailable", "text/plain")
    rep, [pj, note] = online(sess)
    assert pj == KDE_PJ1 and re.fullmatch(r"products\.json was not read \(HTTP 503\); HostPaused: www\.kdedirect\.com is paused for \d+ s after repeated 429/503", note)


def test_online_a_403_stops_the_host_and_nothing_more_is_asked_of_it(tmp_path, monkeypatch, capsys):
    """Two parts on one host: the first page answers 403, so the host is stopped for the run and the second page (a real KDE record,
    from tests/fixtures/ingest/calc_match/kde.json) is never asked for; both are reported blocked and the CLI exits 2."""
    both = with_second_kde_part(crawl_kde(tmp_path), tmp_path / "both.json")
    other = json.loads((CALC_MATCH / "kde.json").read_text())
    sess = kde_session(status=403)
    sess.add(KDE_SECOND, 200, "<html><title>never asked</title></html>")
    later = runtime_at(tmp_path, sess, LATER)
    monkeypatch.setattr(verify, "runtime", lambda settings=None: later)
    assert cli.main(["verify", "--catalogue", str(both), "--online", "--reports-dir", str(tmp_path / "out")]) == 2
    rep = json.loads(capsys.readouterr().out)
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT], "no request to the host after the block"
    assert rep["counts"] == {"blocked": rep["fields"]} and rep["fields"] == KDE_FIELDS + 14 and list(rep["blocked_hosts"]) == [KDE_HOST]
    assert rep["not_verified"] == rep["fields"], "the CLI prints the count; the report file holds the list"
    saved = json.loads(Path(rep["report"]).read_text())
    second = [d for d in saved["not_verified"] if d["component"] == "RF-MOT-19BB52C3"]
    named = other["components"][0]["capture"]["sha256"]  # the record names its capture of the acquisition run, which this store does not hold
    assert len(second) == 14 and second[0]["note"].startswith(f"the capture the record names (sha256 {named[:12]}) is not in the store; "
                                                              f"the store holds no capture of {KDE_SECOND}; "
                                                              f"{KDE_HOST} was stopped earlier in this run: ")
    assert later.fetcher.pacer.state(KDE_HOST).blocked, "the pacer holds the block for the day"


def test_online_an_empty_shell_stops_nothing_and_the_next_page_of_the_host_is_read(tmp_path):
    """A JavaScript-only page (constructed: KDE2315XF-885's page answering an empty shell) needs the browser route; it is reported and the
    host is not stopped, so the next page of the host (the crawl's KDE6213XF-108) is read and verifies."""
    both = with_second_kde_part(crawl_kde(tmp_path), tmp_path / "both.json", first=True)
    sess = kde_session()
    sess.add(KDE_SECOND, 200, SHELL)
    later = runtime_at(tmp_path, sess, LATER)
    rep = verify.verify(both, online=True, rt=later)
    assert sess.urls() == [KDE_PJ1, KDE_SECOND, KDE_PRODUCT], "the host is asked for its next page after the shell"
    assert rep["blocked_hosts"] == {} and not later.fetcher.pacer.state(KDE_HOST).blocked
    assert rep["counts"] == {"not_reread": 14, "verified": KDE_FIELDS} and rep["by_source"] == {"kde": {"fields": KDE_FIELDS + 14, "not_reread": 14, "verified": KDE_FIELDS}}
    notes = {d["note"] for d in rep["not_verified"]}
    assert {d["component"] for d in rep["not_verified"]} == {"RF-MOT-19BB52C3"} and len(notes) == 1
    assert re.fullmatch(rf".*products\.json \(3 products on 1 pages\) does not list kde2315xf-885; {re.escape(KDE_SECOND)}: empty shell \(JavaScript-only page\) "
                        r"\(saved [^)]+\): this page needs the browser route; the host is not stopped", notes.pop())


def test_online_a_browser_route_source_goes_through_the_headless_browser_path(tmp_path, monkeypatch):
    cands = crawl_kde(tmp_path)
    monkeypatch.setattr(REGISTRY["kde"], "route", AccessRoute.BROWSER)
    sess = FakeSession()
    later = runtime_at(tmp_path, sess, LATER)
    later.browser = FakeBrowser({KDE_PRODUCT: (fixture_text(*KDE_PAGE), KDE_TITLE, 200)})
    run = verify.run_checks(cands, online=True, rt=later)
    assert sess.urls() == [] and later.browser.visited == [KDE_PRODUCT]
    assert {c.status for c in run.checks} == {"verified"} and checks_of(run)["kv"].capture["how"] == "re-read, unchanged"
    assert [r["headers"].get("x-rotorforge-route") for r in later.store.index(KDE_HOST) if r["url"] == KDE_PRODUCT] == [None, "browser"]
    # the browser route reads the page's own HTTP status (SCR-055): a page that is gone (constructed: the browser shows a
    # not-found page answering 404) is gone there too, none of its fields verifies and the not-found page is not kept
    not_found = "<html><head><title>404 Not Found</title></head><body><h1>Page not found</h1><p>The page you asked for does not exist.</p></body></html>"
    gone = runtime_at(tmp_path, FakeSession(), LATER)
    gone.browser = FakeBrowser({KDE_PRODUCT: (not_found, "404 Not Found", 404)})
    kept = len(gone.store.index(KDE_HOST))
    rep = verify.verify(cands, online=True, rt=gone)
    assert rep["gone"] == [KDE_PRODUCT] and "verified" not in rep["counts"] and len(gone.store.index(KDE_HOST)) == kept


def test_online_a_page_the_browser_gives_nothing_for_is_not_reread_and_the_host_is_not_stopped(tmp_path, monkeypatch):
    """On the browser route a page that does not load (constructed: the browser raising chromedriver's net::ERR_CONNECTION_RESET for
    KDE2315XF-885's page) is a request that got no response, as on HTTP: its fields are not read again, each with the error's first line,
    the request is logged and counted, the report is written, and the host is not stopped, so its next page (the crawl's KDE6213XF-108)
    is read and verifies."""
    both = with_second_kde_part(crawl_kde(tmp_path), tmp_path / "both.json", first=True)
    monkeypatch.setattr(REGISTRY["kde"], "route", AccessRoute.BROWSER)
    later = runtime_at(tmp_path, FakeSession(), LATER)
    later.browser = FailingBrowser({KDE_PRODUCT: (fixture_text(*KDE_PAGE), KDE_TITLE, 200)}, {KDE_SECOND: WebDriverException(RESET)})
    rep = verify.verify(both, online=True, rt=later)
    assert later.browser.visited == [KDE_SECOND, KDE_PRODUCT], "the host is asked for its next page after the failure"
    assert rep["counts"] == {"not_reread": 14, "verified": KDE_FIELDS} and rep["requests"] == 2 and rep["captures_saved"] == 1
    assert rep["blocked_hosts"] == rep["paused_hosts"] == {} and rep["browser_unavailable"] is None
    state = later.fetcher.pacer.state(KDE_HOST)
    assert not state.blocked and state.network_failures == 0, "the next page's answer ends the run of failures"
    assert json.loads(Path(rep["report"]).read_text())["counts"] == rep["counts"]
    error = "WebDriverException: Message: unknown error: net::ERR_CONNECTION_RESET"
    notes = {d["note"] for d in rep["not_verified"]}
    assert {d["component"] for d in rep["not_verified"]} == {"RF-MOT-19BB52C3"} and len(notes) == 1
    assert notes.pop().endswith(f"; {KDE_SECOND}: {error} (the browser gave no page)")
    assert [e for e in later.fetcher.log if e["url"] == KDE_SECOND] == [{"url": KDE_SECOND, "status": None, "action": "network error", "route": "browser", "error": error}]


def test_online_pages_the_browser_gives_nothing_for_in_a_row_make_the_host_sit_out_the_run(tmp_path, monkeypatch, capsys):
    """The pacer counts a page the browser gives nothing for as it counts a request without a response on HTTP: at the run's limit of such
    requests in a row (constructed: a limit of one, and a page-load timeout on KDE2315XF-885's page) the host sits out the rest of the run,
    its next page is never asked for, the report names it and the CLI exits 2."""
    both = with_second_kde_part(crawl_kde(tmp_path), tmp_path / "both.json", first=True)
    monkeypatch.setattr(REGISTRY["kde"], "route", AccessRoute.BROWSER)
    rt = runtime_at(tmp_path, FakeSession(), LATER, max_network_failures=1)
    rt.browser = FailingBrowser({KDE_PRODUCT: (fixture_text(*KDE_PAGE), KDE_TITLE, 200)}, {KDE_SECOND: TimeoutException(TIMED_OUT)})
    monkeypatch.setattr(verify, "runtime", lambda settings=None: rt)
    assert cli.main(["verify", "--catalogue", str(both), "--online", "--reports-dir", str(tmp_path / "out")]) == 2
    rep = json.loads(capsys.readouterr().out)
    error = "TimeoutException: Message: timeout: Timed out receiving message from renderer: 59.421"
    sits_out = f"1 requests in a row got no response (SCRAPE_MAX_NETWORK_FAILURES=1); the last: {error}"
    assert rt.browser.visited == [KDE_SECOND] and rep["paused_hosts"] == {KDE_HOST: sits_out} and rep["blocked_hosts"] == {}
    assert rep["counts"] == {"not_reread": KDE_FIELDS + 14} and rep["requests"] == 1 and rep["browser_unavailable"] is None
    notes: dict[str, set[str]] = {}
    for d in json.loads(Path(rep["report"]).read_text())["not_verified"]:
        notes.setdefault(d["component"], set()).add(d["note"])
    [second] = notes["RF-MOT-19BB52C3"]
    assert second.endswith(f"; {KDE_SECOND}: {error} (the browser gave no page); {KDE_HOST} sits out the rest of this run: {sits_out}")
    assert notes["RF-MOT-934037FA"] == {f"HostPaused: {KDE_HOST} sits out the rest of this run: {sits_out}"}


def test_online_a_browser_that_cannot_start_is_tried_once_and_named_in_the_report(tmp_path, monkeypatch, capsys):
    """No browser session can be started (constructed: `make_browser` raising `NoBrowser`, what it raises on a machine with neither
    undetected-chromedriver nor SeleniumBase): the browser route is tried once in the run, every page of it is not read again with the
    reason, no request is counted or paced and no host is charged or stopped for it, the report names it and the CLI exits 2."""
    both = with_second_kde_part(crawl_kde(tmp_path), tmp_path / "both.json")
    monkeypatch.setattr(REGISTRY["kde"], "route", AccessRoute.BROWSER)
    no_chrome = ("no browser session could be started; undetected-chromedriver: undetected-chromedriver is not importable (on Python 3.12+ it needs "
                 "`pip install setuptools` for distutils); fallbacks: SeleniumBase UC mode, nodriver; seleniumbase-uc: seleniumbase is not installed; "
                 "nodriver is the third option (pip install nodriver; not wired yet)")
    starts: list[object] = []

    def make_browser(settings, headed=False):
        starts.append(settings)
        raise NoBrowser(no_chrome)

    monkeypatch.setattr(jobs, "make_browser", make_browser)
    rt = runtime_at(tmp_path, FakeSession(), LATER)
    assert rt.browser is None
    monkeypatch.setattr(verify, "runtime", lambda settings=None: rt)
    assert cli.main(["verify", "--catalogue", str(both), "--online", "--reports-dir", str(tmp_path / "out")]) == 2
    rep = json.loads(capsys.readouterr().out)
    assert len(starts) == 1, "one attempt at starting a browser in the run"
    assert rep["browser_unavailable"] == f"NoBrowser: {no_chrome}" and rep["counts"] == {"not_reread": KDE_FIELDS + 14}
    assert rep["requests"] == 0 and rep["blocked_hosts"] == rep["paused_hosts"] == {}
    state = rt.fetcher.pacer.state(KDE_HOST)
    assert not state.blocked and state.network_failures == 0 and state.requests == 0
    notes: dict[str, set[str]] = {}
    for d in json.loads(Path(rep["report"]).read_text())["not_verified"]:
        notes.setdefault(d["component"], set()).add(d["note"])
    assert notes["RF-MOT-934037FA"] == {f"NoBrowser: {no_chrome}: no browser session could be started, so the browser route is not read in this run"}
    [second] = notes["RF-MOT-19BB52C3"]
    assert second.endswith(f"; no browser session could be started earlier in this run (NoBrowser: {no_chrome}), so the browser route is not read")


# ================================================================= every request and every redirect through the checks (SCR-049)
CHECKOUT = "https://www.kdedirect.com/checkout"  # the saved KDE robots.txt bars /checkout
KDE_MOVED = "https://www.kdedirect.com/collections/uas-motors/products/kde6213xf-108"  # constructed: the page's address under a collection, which robots.txt allows
STORE_PAGE = "https://readymaderc.com/products/kde6213xf-108"  # constructed: a store's page for the motor; readymaderc.com has a store row with silent terms
NOWHERE_PJ = "https://kde.example/products.json?limit=250&page=1"  # constructed: a host without a register row
LISTED = "products.json lists kde6213xf-108 (updated_at 2026-10-10T00:45:51-07:00); "
FOREIGN = (f"{KDE_PRODUCT}: the request ended at {STORE_PAGE}, a host under the register row of readymaderc.com (ReadyMadeRC, store), which does not speak "
           f"for the publisher of {KDE_HOST}; nothing it served is attributed to that publisher (the capture is kept)")


class Told(FakeSession):
    """FakeSession that keeps what each request told it about redirects; like FakeSession it never follows one itself."""

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.flags: list[bool] = []

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        self.flags.append(allow_redirects)
        return super().get(url, headers, timeout, allow_redirects)


def moved_to(to: str, status: int = 302) -> tuple[int, bytes, dict[str, str]]:
    """A redirect as the server answers it (constructed)."""
    return status, b"<html><body>Moved</body></html>", {"Content-Type": "text/html", "Location": to}


def kde_robots() -> dict[str, str]:
    return {KDE_HOST: fixture_text("kdedirect.com", "robots.txt")}


def test_online_every_redirect_passes_the_register_robots_and_pacing(tmp_path):
    """The online run reads through `HttpFetcher`, which follows each redirect itself and checks its target before requesting it:
    the session is told never to follow one. A product page sent on to /checkout, which robots.txt bars, and a products.json sent
    on to a host without a register row are never requested; a page moved within KDE is read at its new address on its own pacing
    turn, with the same conditional headers, and verifies; a page sent on to a store is kept as the store served it and never
    compared; a redirect loop stops at requests' own limit; a request that raises at a redirect target is logged there. None of
    them charges the host with a missing response. Every redirect is constructed."""
    cands = crawl_kde(tmp_path)

    def online(sess: Told) -> tuple[jobs.Runtime, verify.Run]:
        rt = runtime_at(tmp_path, sess, LATER, robots_texts=kde_robots())
        return rt, verify.run_checks(cands, online=True, rt=rt)

    def logged(rt: jobs.Runtime) -> list[tuple]:
        return [(e["url"], e["status"], e.get("redirect") or e.get("error")) for e in rt.fetcher.log]

    # robots.txt bars the target: refused before it is requested
    sess = kde_session(session=Told())
    sess.routes[KDE_PRODUCT] = moved_to("/checkout")
    rt, run = online(sess)
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT] and sess.flags == [False, False], "the session was told never to follow, and /checkout was never asked for"
    assert {c.status for c in run.checks} == {"not_reread"} and {c.note for c in run.checks} == {
        LISTED + f"RobotsDisallowed: {CHECKOUT}: robots.txt disallows it for our user agent; the owner may record a robots_override in the register row; "
                 f"{CHECKOUT} was reached by a redirect from {KDE_PRODUCT} (HTTP 302) and was not requested"}
    assert logged(rt) == [(KDE_PJ1, 200, None), (KDE_PRODUCT, 302, CHECKOUT)] and rt.fetcher.pacer.state(KDE_HOST).requests == 2
    # products.json sent on to a host without a register row: refused before it is requested, and the product page is still read
    sess = kde_session(session=Told())
    sess.routes[KDE_PJ1] = moved_to(NOWHERE_PJ, 301)
    rt, run = online(sess)
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT] and {c.status for c in run.checks} == {"verified"} and "kde.example" not in rt.fetcher.pacer.hosts
    note = checks_of(run)["kv"].note
    assert note.startswith("products.json was not read (AccessDenied: kde.example: no row in the access register")
    assert note.endswith(f"; {NOWHERE_PJ} was reached by a redirect from {KDE_PJ1} (HTTP 301) and was not requested); unchanged since the capture of {READ_ON} (same sha256)")
    # moved within KDE: the new address on its own turn, with the stored capture's ETag, verifies; the capture names where it ended
    sess = kde_session(session=Told())
    sess.routes[KDE_PRODUCT] = moved_to(KDE_MOVED, 301)
    sess.add(KDE_MOVED, 200, fixture_text(*KDE_PAGE), ETag='"v1"')
    rt, run = online(sess)
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT, KDE_MOVED] and sess.flags == [False] * 3 and sess.calls[2][1].get("If-None-Match") == '"v1"'
    assert {c.status for c in run.checks} == {"verified"} and checks_of(run)["kv"].capture["how"] == "re-read, unchanged" and rt.fetcher.pacer.state(KDE_HOST).requests == 3
    row = rt.store.index(KDE_HOST)[-1]  # this run's capture of the page
    assert (row["url"], row["fetched_at"][:10], row["headers"]["x-final-url"]) == (KDE_PRODUCT, TODAY, KDE_MOVED) and json.loads(row["headers"]["x-redirect-chain"]) == [[KDE_PRODUCT, 301], [KDE_MOVED, 200]]
    # moved within KDE to a page that names another part (constructed: the page's MPN replaced): read as that page, so it is held
    # with both MPNs and never verified
    sess = kde_session(session=Told())
    sess.routes[KDE_PRODUCT] = moved_to(KDE_MOVED, 301)
    sess.add(KDE_MOVED, 200, fixture_text(*KDE_PAGE).replace("KDE6213XF-108", "KDE6215XF-135"))
    rt, run = online(sess)
    assert {c.status for c in run.checks} == {"not_reparsed"} and checks_of(run)["kv"].note.endswith(
        f"held: the request ended at {KDE_MOVED}, whose page names KDE6215XF-135, not the KDE6213XF-108 its frontier entry names; capture saved, a human names the part")
    # sent on to a store: the store's turn, its body kept as it came, and nothing of it compared as KDE's
    sess = kde_session(session=Told())
    sess.routes[KDE_PRODUCT] = moved_to(STORE_PAGE)
    sess.add(STORE_PAGE, 200, fixture_text(*KDE_PAGE))
    rt, run = online(sess)
    assert sess.urls() == [KDE_PJ1, KDE_PRODUCT, STORE_PAGE] and rt.fetcher.pacer.state("readymaderc.com").requests == 1
    assert {c.status for c in run.checks} == {"not_reread"} and {c.note for c in run.checks} == {LISTED + FOREIGN}
    assert run.online is not None and run.online.captures_saved == 2 and [r["headers"].get("x-final-url") for r in rt.store.index(KDE_HOST)][-1] == STORE_PAGE
    # products.json sent on to the store's own catalogue (constructed, listing the product): another publisher's catalogue says
    # nothing of KDE's products, and the product page is still read
    store_pj = "https://readymaderc.com/products.json?limit=250&page=1"  # constructed
    sess = kde_session(session=Told())
    sess.routes[KDE_PJ1] = moved_to(store_pj)
    sess.add(store_pj, 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    rt, run = online(sess)
    assert sess.urls() == [KDE_PJ1, store_pj, KDE_PRODUCT] and {c.status for c in run.checks} == {"verified"}
    assert checks_of(run)["kv"].note == (f"products.json was not read ({KDE_PJ1}: the request ended at {store_pj}, a host under the register row of readymaderc.com "
                                         f"(ReadyMadeRC, store), which does not speak for the publisher of {KDE_HOST}; nothing it served is attributed to that publisher "
                                         f"(the capture is kept)); unchanged since the capture of {READ_ON} (same sha256)")
    # a redirect loop: requests' own limit, then nothing more; every hop is logged, none is charged as a missing response
    sess = kde_session(session=Told())
    sess.routes[KDE_PRODUCT] = moved_to(KDE_PRODUCT)
    rt, run = online(sess)
    assert sess.urls() == [KDE_PJ1] + [KDE_PRODUCT] * 31 and {c.status for c in run.checks} == {"not_reread"} and run.requests == 32
    assert checks_of(run)["kv"].note.startswith(LISTED + f"RedirectError: {KDE_PRODUCT}: more than 30 redirects (requests' own limit); {KDE_PRODUCT} was not requested")
    assert "request failed" not in {e.get("action") for e in rt.fetcher.log} and rt.fetcher.pacer.state(KDE_HOST).network_failures == 0
    # a request that raises past any response at the redirect target: logged under the target, counted once, the host not charged
    sess = kde_session(session=Told())
    sess.routes[KDE_PRODUCT] = moved_to(KDE_MOVED, 301)

    def undecodable(url):
        raise requests.exceptions.ContentDecodingError("Received response with content-encoding: gzip, but failed to decode it.")

    sess.routes[KDE_MOVED] = undecodable
    rt, run = online(sess)
    error = "ContentDecodingError: Received response with content-encoding: gzip, but failed to decode it."
    assert {c.note for c in run.checks} == {LISTED + error} and run.requests == 3 and rt.fetcher.pacer.state(KDE_HOST).network_failures == 0
    assert logged(rt) == [(KDE_PJ1, 200, None), (KDE_PRODUCT, 301, KDE_MOVED), (KDE_MOVED, None, error)] and rt.fetcher.log[-1]["action"] == "request failed"
    # the same at a target on another host, whose robots.txt the checks read on the way, as the runtime reads it (constructed: KDE's
    # file host): the robots.txt read is logged and is not the request that failed, which is logged under the target
    sheet = "https://cdn.shopify.com/s/files/1/0496/8205/files/kde6213xf-108.html"  # constructed
    sess = kde_session(session=Told())
    sess.routes[KDE_PRODUCT] = moved_to(sheet, 301)
    sess.routes[sheet] = undecodable
    sess.add("https://cdn.shopify.com/robots.txt", 200, "User-agent: *\nAllow: /\n", "text/plain")  # constructed
    rt = runtime_at(tmp_path, sess, LATER)
    rt.fetcher.robots = rt.fetcher.pacer.robots = RobotsCache(rt.fetcher.text_no_checks)
    run = verify.run_checks(cands, online=True, rt=rt)
    assert {c.note for c in run.checks} == {LISTED + error} and rt.fetcher.pacer.state("cdn.shopify.com").requests == 1
    assert logged(rt) == [("https://www.kdedirect.com/robots.txt", 404, None), (KDE_PJ1, 200, None), (KDE_PRODUCT, 301, sheet), ("https://cdn.shopify.com/robots.txt", 200, None),
                          (sheet, None, error)] and run.requests == 5


class Unheld(FakeBrowser):
    """A browser whose page's navigations cannot be held for the checks (constructed: UCSession's refusal when the page's DevTools
    cannot be reached): nothing is requested."""

    def get(self, url, wait_for=None, scroll=True, timeout_s=45.0, gate=None):
        raise RedirectError(f"{url}: not requested: the browser follows redirects by itself, and without its page's DevTools Fetch domain they cannot "
                            "be held for the register and robots checks (ConnectionRefusedError: [Errno 111] Connection refused)")


def test_online_the_browser_route_takes_every_navigation_through_the_checks(tmp_path, monkeypatch):
    """On the browser route every navigation after the URL asked passes the same checks before the browser makes it: the page sent
    on to /checkout is never visited, a page that ended on a store's host is kept as it came and never compared, and a page whose
    navigations cannot be held is never requested. None of them is a page the browser gave nothing for, so the host is never
    charged with one. The navigations are constructed."""
    cands = crawl_kde(tmp_path)
    monkeypatch.setattr(REGISTRY["kde"], "route", AccessRoute.BROWSER)
    page = (fixture_text(*KDE_PAGE), KDE_TITLE, 200)

    def online(browser: FakeBrowser) -> tuple[jobs.Runtime, verify.Run]:
        rt = runtime_at(tmp_path, FakeSession(), LATER, robots_texts=kde_robots())
        rt.browser = browser
        return rt, verify.run_checks(cands, online=True, rt=rt)

    def charged(rt: jobs.Runtime) -> tuple:
        return rt.fetcher.pacer.state(KDE_HOST).network_failures, [e["action"] for e in rt.fetcher.log if e.get("action") in ("network error", "paused")]

    rt, run = online(FakeBrowser({CHECKOUT: page}, {KDE_PRODUCT: CHECKOUT}))
    assert rt.browser.visited == [KDE_PRODUCT] and {c.status for c in run.checks} == {"not_reread"} and charged(rt) == (0, [])
    assert {c.note for c in run.checks} == {(f"RobotsDisallowed: {CHECKOUT}: robots.txt disallows it for our user agent; the owner may record a robots_override in the "
                                             f"register row; the browser was sent on from {KDE_PRODUCT} to {CHECKOUT}, which was not requested")}
    rt, run = online(FakeBrowser({STORE_PAGE: page}, {KDE_PRODUCT: STORE_PAGE}))
    assert rt.browser.visited == [KDE_PRODUCT, STORE_PAGE] and {c.status for c in run.checks} == {"not_reread"} and {c.note for c in run.checks} == {FOREIGN}
    assert [r["headers"].get("x-final-url") for r in rt.store.index(KDE_HOST)][-1] == STORE_PAGE and charged(rt) == (0, [])
    rt, run = online(Unheld({}))
    assert {c.status for c in run.checks} == {"not_reread"} and charged(rt) == (0, []) and run.online is not None and run.online.no_browser is None
    assert {c.note for c in run.checks} == {(f"RedirectError: {KDE_PRODUCT}: not requested: the browser follows redirects by itself, and without its page's DevTools "
                                             "Fetch domain they cannot be held for the register and robots checks (ConnectionRefusedError: [Errno 111] Connection refused)")}


def test_online_a_block_after_a_redirect_stops_the_host_that_served_it(tmp_path):
    """KDE2315XF-885's page is sent on to a store page that answers 403 (constructed): the store is the host stopped for the run and
    the report names it, and KDE is not, so its next page (the crawl's KDE6213XF-108) is read and verifies."""
    both = with_second_kde_part(crawl_kde(tmp_path), tmp_path / "both.json", first=True)
    store = "https://readymaderc.com/products/kde2315xf-885"  # constructed
    sess = kde_session()
    sess.routes[KDE_SECOND] = moved_to(store)
    sess.add(store, 403, "<html><head><title>Forbidden</title></head><body>Forbidden</body></html>")
    rt = runtime_at(tmp_path, sess, LATER)
    rep = verify.verify(both, online=True, rt=rt)
    assert sess.urls() == [KDE_PJ1, KDE_SECOND, store, KDE_PRODUCT], "KDE is asked for its next page after the store's block"
    assert list(rep["blocked_hosts"]) == ["readymaderc.com"] and rep["counts"] == {"blocked": 14, "verified": KDE_FIELDS}
    assert rt.fetcher.pacer.state("readymaderc.com").blocked and not rt.fetcher.pacer.state(KDE_HOST).blocked
    [note] = {d["note"] for d in rep["not_verified"]}
    assert note.endswith(": readymaderc.com is stopped for the rest of the run; a human decides (docs/ACQUISITION.md)") and f"at {store}" in note


def test_online_products_json_its_adapters_file_host_served_is_read(tmp_path):
    """KDE's products.json answers 301 to a copy on cdn.shopify.com (constructed), the kde adapter's file host under a register row
    of its own: that host speaks for KDE (`redirect_refusal` with the adapter's hosts and file hosts), so the catalogue it served is
    read and lists the product, and the page verifies."""
    cands = crawl_kde(tmp_path)
    cdn_pj = "https://cdn.shopify.com/s/files/1/0496/8205/products.json?limit=250&page=1"  # constructed
    sess = kde_session(session=Told())
    sess.routes[KDE_PJ1] = moved_to(cdn_pj, 301)
    sess.add(cdn_pj, 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    run = verify.run_checks(cands, online=True, rt=runtime_at(tmp_path, sess, LATER, robots_texts=kde_robots()))
    assert sess.urls() == [KDE_PJ1, cdn_pj, KDE_PRODUCT] and {c.status for c in run.checks} == {"verified"}
    assert checks_of(run)["kv"].note == LISTED + f"unchanged since the capture of {READ_ON} (same sha256)"


def test_online_a_redirect_to_a_host_the_pacer_holds_blocked_stops_that_host_only(tmp_path):
    """cdn.shopify.com is blocked for the day (constructed: an earlier 403) when KDE2315XF-885's page sends the request there: the
    refusal names cdn.shopify.com, the host it stops and the report names, never KDE, whose next page (the crawl's KDE6213XF-108)
    is read and verifies."""
    both = with_second_kde_part(crawl_kde(tmp_path), tmp_path / "both.json", first=True)
    cdn = "https://cdn.shopify.com/s/files/1/0496/8205/kde2315xf-885.html"  # constructed
    sess = kde_session()
    sess.routes[KDE_SECOND] = moved_to(cdn)
    rt = runtime_at(tmp_path, sess, LATER)
    rt.fetcher.pacer.block("cdn.shopify.com", "HTTP 403")
    rep = verify.verify(both, online=True, rt=rt)
    assert sess.urls() == [KDE_PJ1, KDE_SECOND, KDE_PRODUCT] and list(rep["blocked_hosts"]) == ["cdn.shopify.com"]
    assert rep["counts"] == {"blocked": 14, "verified": KDE_FIELDS} and not rt.fetcher.pacer.state(KDE_HOST).blocked
    [note] = {d["note"] for d in rep["not_verified"]}
    assert note.endswith(": cdn.shopify.com is stopped for the rest of the run; a human decides (docs/ACQUISITION.md)") and f"{cdn} was reached by a redirect" in note


def test_offline_a_redirected_record_is_checked_against_the_capture_that_served_it(tmp_path):
    """The spec run read KDE6213XF-108 at an old address that answered 301 to the product page (constructed): the record names the
    product page, where its body came from, while its capture is filed under the old address with the product page as its
    x-final-url. Offline, every field verifies against that capture as `jobs.reparse` reads it (the old address's frontier entry,
    the body served by the product page): through the record's own capture, through the candidates ledger for a promoted record
    that keeps none, and through the store's index when no candidates file names it. The entry read is the old address's as it
    stands: once it holds the page (constructed), no field verifies."""
    old = "https://www.kdedirect.com/pages/old/kde6213xf-108"  # constructed
    sess = kde_session()
    sess.add(old, 301, "<html><body>Moved</body></html>", Location=KDE_PRODUCT)
    rt = runtime_at(tmp_path, sess, NOW)
    fr = Frontier(rt.settings.frontier_dir, "kde")
    fr.add(old, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
    fr.save()
    rep = jobs.refresh_specs("kde", rt=rt)
    cands = Path(rep["candidates_file"])
    data = json.loads(cands.read_text())
    assert sess.urls() == [old, KDE_PRODUCT] and [s["url"] for s in data["sources"]] == [KDE_PRODUCT] and data["components"][0]["capture"]["url"] == old
    alone = tmp_path / "no-candidates"  # a run whose candidates directory names nothing: each route below stands alone
    run = verify.run_checks(cands, rt=runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=alone))
    assert len(run.checks) == KDE_FIELDS and {c.status for c in run.checks} == {"verified"} and {c.capture["how"] for c in run.checks} == {"sha256"}, "its own capture"
    sourced = promoted(cands, tmp_path / "sourced")  # its records keep no capture: the candidates file names it
    run = verify.run_checks(sourced, rt=runtime_at(tmp_path, NoNetwork(), LATER))
    assert len(run.checks) == KDE_FIELDS and {c.status for c in run.checks} == {"verified"} and {c.capture["how"] for c in run.checks} == {"sha256"}, "the ledger"
    run = verify.run_checks(sourced, rt=runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=alone))
    assert len(run.checks) == KDE_FIELDS and {c.status for c in run.checks} == {"verified"} and {c.capture["how"] for c in run.checks} == {"read date"}, "the index line that ended there"
    # without the record's own note of the redirect (constructed: the note removed), the store's index line, which ended at the
    # product page, vouches for the capture: through the record's own capture, and through the ledger
    unnoted = tmp_path / "unnoted" / cands.name
    unnoted.parent.mkdir()
    edited = json.loads(cands.read_text())
    note = f"Requested as {old}; the request ended at {KDE_PRODUCT}, which served this content"
    assert note in edited["components"][0]["notes"]
    edited["components"][0]["notes"] = edited["components"][0]["notes"].replace(note, "").strip("; ")
    unnoted.write_text(json.dumps(edited))
    run = verify.run_checks(unnoted, rt=runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=alone))
    assert {c.status for c in run.checks} == {"verified"} and {c.capture["how"] for c in run.checks} == {"sha256"}, "its own capture, by the index"
    run = verify.run_checks(sourced, rt=runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=unnoted.parent))
    assert {c.status for c in run.checks} == {"verified"} and {c.capture["how"] for c in run.checks} == {"sha256"}, "the ledger, by the index"
    fr = Frontier(rt.settings.frontier_dir, "kde")
    fr.records[old].meta["held"] = "the old address is held for a human (constructed)"
    fr.save()
    run = verify.run_checks(cands, rt=runtime_at(tmp_path, NoNetwork(), LATER))
    assert {c.status for c in run.checks} == {"not_reparsed"} and {c.note for c in run.checks} == {"held: the old address is held for a human (constructed)"}


def test_offline_a_record_redirected_to_another_host_of_its_row_is_checked_against_its_capture(tmp_path):
    """The spec run read KDE6213XF-108 at the bare host, which answered 301 to www (constructed): the capture is filed under
    kdedirect.com while the record names the page on www.kdedirect.com, a host of the same register row. Offline every field
    verifies by URL alone (a promoted record, no candidates file naming it), the line read from the directory it is filed in;
    and so it does once the store's index has lost the line: the capture file is found by the sha256 and the URL the record's
    capture names, which the record's own note of the redirect vouches for."""
    bare = "https://kdedirect.com/products/kde6213xf-108"  # constructed
    sess = kde_session()
    sess.add(bare, 301, "<html><body>Moved</body></html>", Location=KDE_PRODUCT)
    rt = runtime_at(tmp_path, sess, NOW)
    fr = Frontier(rt.settings.frontier_dir, "kde")
    fr.add(bare, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
    fr.save()
    cands = Path(jobs.refresh_specs("kde", rt=rt)["candidates_file"])
    data = json.loads(cands.read_text())
    assert [s["url"] for s in data["sources"]] == [KDE_PRODUCT] and data["components"][0]["capture"]["url"] == bare
    assert sorted(p.name for p in rt.store.raw_dir.iterdir() if p.is_dir()) == ["kdedirect.com"], "filed under the host asked"
    alone = tmp_path / "no-candidates"
    sourced = promoted(cands, tmp_path / "sourced")
    run = verify.run_checks(sourced, rt=runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=alone))
    assert len(run.checks) == KDE_FIELDS and {c.status for c in run.checks} == {"verified"} and {c.capture["how"] for c in run.checks} == {"read date"}
    (rt.store.raw_dir / "kdedirect.com" / "index.jsonl").unlink()  # constructed: the index is lost, the capture file is not
    run = verify.run_checks(cands, rt=runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=alone))
    name = Path(data["components"][0]["capture"]["path"]).name
    assert len(run.checks) == KDE_FIELDS and {c.status for c in run.checks} == {"verified"} and {c.capture["how"] for c in run.checks} == {"sha256"}
    assert {c.note for c in run.checks} == {f"the capture file {name} is in no index of the store; the candidates file names it by its sha256"}


def test_offline_a_redirect_note_vouches_only_for_the_capture_it_names(tmp_path):
    """With the store's index lost (constructed), only a record's own note of the redirect says which capture served its source:
    (a) a promoted record verifies through the ledger's reading of the note, and has no capture once the note is gone; (b) a
    note that names another pair, another URL asked or another URL that served it, vouches for nothing, through the record's
    own capture or the ledger; (c) the capture found so is filed under the URL asked, with the source's URL as where its request
    ended, while a capture of the source's own URL names no such address."""
    bare, other = "https://kdedirect.com/products/kde6213xf-108", "https://kdedirect.com/products/kde2315xf-885"  # constructed
    sess = kde_session()
    sess.add(bare, 301, "<html><body>Moved</body></html>", Location=KDE_PRODUCT)
    rt = runtime_at(tmp_path, sess, NOW)
    fr = Frontier(rt.settings.frontier_dir, "kde")
    fr.add(bare, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": KDE_TITLE})
    fr.save()
    cands = Path(jobs.refresh_specs("kde", rt=rt)["candidates_file"])
    (rt.store.raw_dir / "kdedirect.com" / "index.jsonl").unlink()
    sourced = promoted(cands, tmp_path / "sourced")
    note = redirect_note(bare, KDE_PRODUCT)

    def noted(label: str, written: str) -> Path:
        """The candidates file again with the record's redirect note replaced by `written` (constructed), in a directory of its own."""
        data = json.loads(cands.read_text())
        assert note in data["components"][0]["notes"]
        data["components"][0]["notes"] = data["components"][0]["notes"].replace(note, written)
        out = tmp_path / label / cands.name
        out.parent.mkdir()
        out.write_text(json.dumps(data))
        return out

    def statuses(catalogue: Path, candidates: Path) -> set[str]:
        return {c.status for c in verify.run_checks(catalogue, rt=runtime_at(tmp_path, NoNetwork(), LATER, candidates_dir=candidates)).checks}

    alone = tmp_path / "no-candidates"
    assert statuses(sourced, cands.parent) == {"verified"}, "(a) the ledger reads the note"
    assert statuses(sourced, noted("unnoted", "").parent) == {"no_capture"}, "(a) and without it there is nothing to go by"
    for label, written in (("other-asked", redirect_note(other, KDE_PRODUCT)), ("other-served", redirect_note(bare, "https://www.kdedirect.com/products/kde2315xf-885"))):
        file = noted(label, written)
        assert statuses(file, alone) == {"no_capture"}, f"(b) {label}: the record's own capture"
        assert statuses(sourced, file.parent) == {"no_capture"}, f"(b) {label}: the ledger"
    capture = json.loads(cands.read_text())["components"][0]["capture"]
    finder = verify.CaptureFinder(CaptureStore(rt.settings.raw_dir))
    found = finder.find(KDE_PRODUCT, READ_ON, capture).capture
    assert found is not None and (found.url, found.host, found.headers) == (bare, "kdedirect.com", {"x-final-url": KDE_PRODUCT}), "(c) filed under the URL asked"
    own = finder.find(bare, READ_ON, capture).capture
    assert own is not None and (own.url, own.headers) == (bare, {}), "(c) a capture of the source's own URL"


def test_offline_a_body_only_another_publishers_host_served_is_held(tmp_path):
    """The store a run is given holds the record's body (by its sha256) only as a request of the source's URL that ended on a store
    page (constructed: the crawl's body filed in a store of its own with that x-final-url): it is re-parsed as `jobs.reparse` reads
    it, held with the reason, never verified. Where the store also holds the line the source's URL served, that one is read."""
    cands = crawl_kde(tmp_path / "crawl")
    [crawled] = [r for r in runtime_at(tmp_path / "crawl", NoNetwork(), LATER).store.index(KDE_HOST) if r["url"] == KDE_PRODUCT and r["status"] == 200]
    body = Path(crawled["path"]).read_bytes()
    rt = runtime_at(tmp_path / "other", NoNetwork(), LATER)
    rt.store.save(KDE_PRODUCT, body, crawled["content_type"], 200, {"x-final-url": STORE_PAGE}, fetched_at=NOW + timedelta(minutes=30))
    run = verify.run_checks(cands, rt=rt)
    assert {c.status for c in run.checks} == {"not_reparsed"} and {c.note for c in run.checks} == {"held: " + FOREIGN}
    rt.store.save(KDE_PRODUCT, body, crawled["content_type"], 200, {}, fetched_at=NOW)
    run = verify.run_checks(cands, rt=runtime_at(tmp_path / "other", NoNetwork(), LATER))
    assert {c.status for c in run.checks} == {"verified"} and {c.capture["fetched_at"] for c in run.checks} == {"2026-11-07T23:00:00+00:00"}, "the line KDE served"


# ================================================================= the command line
def test_verify_from_the_cli_offline_with_a_dry_run_and_its_exit_codes(tmp_path, monkeypatch, capsys):
    cands = crawl_kde(tmp_path)
    rt = runtime_at(tmp_path, NoNetwork(), LATER)
    for var, attr in (("RAW_DIR", "raw_dir"), ("FRONTIER_DIR", "frontier_dir"), ("CANDIDATES_DIR", "candidates_dir"), ("STATUS_DIR", "status_dir")):
        monkeypatch.setenv(var, str(getattr(rt.settings, attr)))
    monkeypatch.setenv("CATALOG_DIR", str(cands))
    assert cli.main(["verify", "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["dry_run"] and plan["would_check"] == [{"url": KDE_PRODUCT, "source": "kde", "route": "structured, then http"}]
    assert not rt.settings.status_dir.exists() or not list(rt.settings.status_dir.glob("provenance_*")), "a dry run writes no report"
    assert cli.main(["verify", "--source", "kde"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["counts"] == {"verified": KDE_FIELDS} and rep["not_verified"] == 0 and Path(rep["report"]).parent == rt.settings.status_dir
    data = json.loads(cands.read_text())
    data["components"][0]["mass_g"] = 365.0  # constructed: a mass the page does not print
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps(data))
    assert cli.main(["verify", "--catalogue", str(edited), "--reports-dir", str(tmp_path / "out")]) == 1
    rep = json.loads(capsys.readouterr().out)
    assert rep["counts"] == {"different": 1, "verified": KDE_FIELDS - 1} and Path(rep["report"]).parent == tmp_path / "out"
    assert cli.main(["verify", "--catalogue", str(tmp_path / "nowhere")]) == 3
    assert capsys.readouterr().out.startswith("no catalogue to verify: FileNotFoundError")
    empty = tmp_path / "empty.json"  # constructed: a candidates file with no record
    empty.write_text(json.dumps({"sources": [], "components": []}))
    assert cli.main(["verify", "--catalogue", str(empty), "--reports-dir", str(tmp_path / "out")]) == 3
    assert json.loads(capsys.readouterr().out)["fields"] == 0
