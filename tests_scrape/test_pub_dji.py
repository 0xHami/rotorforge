"""Package pub-dji: DJI (www.dji.com and its store, store.dji.com) is a placeholder adapter, terms unknown. Two plain GETs went to
www.dji.com on 2026-11-07 with the Rotorforge user agent, 12 s apart: robots.txt, then /terms. robots.txt bars /terms under any path
prefix (`Disallow: /*/terms`) and /terms was redirected to /ca/terms, so a client that honours robots.txt could not read the terms.
Both register rows say `unknown`, the register refuses every DJI host before any request, and the adapter has no seeds and names no
part until the owner reads the terms in a browser and sets the rows (GAT-014). The plain GET followed the redirect into /ca/terms,
which robots.txt disallows: that body is kept under catalog_data/raw/www.dji.com/ as the record of the request, and nothing here
reads or copies it.

Saved input: robots.txt, whole and verbatim (tests_scrape/fixtures/dji.com/robots.txt). The sitemap, pages, titles and names behind
the naming and open-gate tests are synthetic and name no DJI product. The test marked `on_the_captures` checks the capture index of
the two reads (the URLs, the times, where /terms was redirected) on the machine that holds it (catalog_data/raw/www.dji.com,
git-ignored); elsewhere it is skipped, and no other test depends on it. No test opens the network."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.access import load_register
from rotorforge_engine.schema.components import Category
from rotorforge_engine.schema.provenance import Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.dji import DJI
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings
from rotorforge_scrape.status import status

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime, settings_for

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
WWW = "https://www.dji.com"
STORE = "https://store.dji.com"
ROBOTS = ("dji.com", "robots.txt")
SITEMAP = WWW + "/sitemap.xml"  # the robots file's Sitemap line
ASKED = WWW + "/terms"  # the second GET
REDIRECTED = WWW + "/ca/terms"  # where that request ended (x-final-url)
PAGE, STORE_PAGE = WWW + "/a-page", STORE + "/a-page"  # placeholders of the hosts' shape; no DJI page
HELD = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.py names a page from the page first (SCR-040)

# The two captures of 2026-11-07, named by their sha256 as CaptureStore filed them; the robots capture is the fixture byte for byte
ROBOTS_SHA = "3bfa5a9c5f17dbc07cec815bf7ed1ce011b2f43653f27654494566a277eb93a2"
TERMS_SHA = "b60c96e35f44439ed8054b783ffa8935c05f55a03db0c98b395d14267f201f9b"


def captures_dir() -> Path | None:
    """The folder that holds the index and both captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "www.dji.com"
        if all((folder / n).is_file() for n in ("index.jsonl", f"{ROBOTS_SHA}.html", f"{TERMS_SHA}.html")):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-07 live under catalog_data/raw/www.dji.com (git-ignored) on the machine that read them")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def sitemap(urls: tuple[str, ...]) -> str:
    """A synthetic sitemap listing `urls`."""
    return ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>")


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose dji.com row carries a synthetic owner override: the gate open for one test."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] == "dji.com":
            r["override"] = {"by": "test", "date": "2026-11-08", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def discover_with_the_gate_open(rt) -> dict:
    saved = DJI.status, DJI.seeds
    try:
        DJI.status, DJI.seeds = "built", (DJI.extra["sitemap_in_robots"],)
        return jobs.discover("dji", rt=rt)
    finally:
        DJI.status, DJI.seeds = saved


# ---------------------------------------------------------------- the placeholder and the register rows

def test_dji_is_a_registered_placeholder_without_seeds():
    a = DJI
    assert REGISTRY["dji"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.product_url_patterns == () and a.hosts == ("dji.com", "store.dji.com") and a.file_hosts == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route.value, a.licence.value, a.publisher_class.value) == (
        "DJI", "DJI", "manufacturer", "custom", "http", "unknown", "manufacturer")
    for words in ("terms unknown", "/*/terms", "/ca/terms", "could not read them", "store.dji.com was asked nothing", "GAT-014", "no part is named"):
        assert words in a.note, words
    assert a.describe()["status"] == "placeholder" and a.describe()["seeds"] == []
    assert a.extra["sitemap_in_robots"] == SITEMAP and ASKED in a.extra["terms_page"] and REDIRECTED in a.extra["terms_page"]
    assert {x.name for x in adapters_for_host("www.dji.com")} == {x.name for x in adapters_for_host("store.dji.com")} == {"dji"}


def test_the_register_rows_say_unknown_and_refuse_every_dji_host_before_any_fetch():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    hosts = [r["host"] for r in data["hosts"]]
    assert hosts.count("dji.com") == 1 and hosts.count("store.dji.com") == 1
    reg = Register()
    www = reg.rule_for_host("www.dji.com")
    assert www is not None and www is reg.rule_for_host("dji.com") and www.host == "dji.com" and (www.publisher, www.publisher_class) == ("DJI", "manufacturer")
    assert (www.terms.value, www.cost.value, www.robots.value, www.access.value, www.licence.value, www.read_on) == ("unknown", "free", "allowed", "http", "unknown", None)
    assert www.override is None and reg.robots_override("www.dji.com") is None  # no owner exception, for the terms or for robots
    for words in ("Terms unknown: a client that honours robots.txt could not read them", ROBOTS_SHA, TERMS_SHA, "42 Disallow lines and no Allow line",
                  "/*/terms bars /terms under any path prefix", "x-final-url https://www.dji.com/ca/terms", "that request broke the robots rule",
                  "nothing on this row, in the adapter or in the fixtures rests on it", f"Sitemap: {SITEMAP}", "no Crawl-delay", "GAT-014"):
        assert words in www.note, words
    store = reg.rule_for_host("store.dji.com")
    assert store is not None and store is not www and store.host == "store.dji.com" and (store.publisher, store.publisher_class) == ("DJI", "manufacturer")
    assert (store.terms.value, store.cost.value, store.robots, store.access, store.licence.value, store.read_on, store.override) == (
        "unknown", "free", None, None, "unknown", None, None)  # never asked: terms, robots and route unread
    assert "No request was made to this host" in store.note and "GAT-014" in store.note
    for url in (WWW + "/", SITEMAP, ASKED, REDIRECTED, "https://dji.com/", PAGE, STORE + "/", STORE_PAGE,
                "https://forum.dji.com/"):  # a DJI host without a row of its own inherits the dji.com refusal
        with pytest.raises(AccessDenied, match="terms not read yet"):
            reg.check(url)
    rows = load_register(REPO_ROOT / "catalog_data" / "access_register.json")  # the engine reads the same rows
    assert rows["dji.com"].terms == rows["store.dji.com"].terms == Terms.UNKNOWN
    assert all(reg.rule_for_host(h) is not None and reg.rule_for_host(h).host == h for h in DJI.hosts + DJI.file_hosts)  # each host has its own row


def test_the_robots_fixture_is_the_capture_and_bars_where_the_terms_url_was_redirected():
    """The rows say robots 'allowed' and the terms unknown. The fixture is the capture byte for byte (its sha256 is the capture's
    name) and its only group is `*` (our token has none of its own): 42 Disallow lines, no Allow. It allows the home page, robots.txt,
    the sitemap it names and /terms, the URL asked for, and bars /ca/terms, where that request was redirected, and /terms under any
    other prefix, so a client that honours it could not read the terms."""
    raw = fixture_bytes(*ROBOTS)
    assert hashlib.sha256(raw).hexdigest() == ROBOTS_SHA and len(raw) == 926
    text = raw.decode()
    lines = text.splitlines()
    assert sum(line.startswith("Disallow: ") for line in lines) == 42 and not any(line.startswith("Allow:") for line in lines)
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    rc.load_text("www.dji.com", text)
    for u in (WWW + "/", WWW + "/robots.txt", SITEMAP, ASKED, PAGE):
        assert rc.allowed(u), u
    for u in (REDIRECTED, WWW + "/a-prefix/terms", WWW + "/a/b/terms"):
        assert not rc.allowed(u), u
    assert rc.sitemaps("www.dji.com") == [SITEMAP] and rc.crawl_delay("www.dji.com") is None
    assert rc.verdict(WWW + "/").value == "allowed" == Register().rule_for_host("dji.com").robots.value and rc.verdict(REDIRECTED).value == "disallowed"


# ---------------------------------------------------------------- nothing is fetched, nothing is named

def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.dji.com": fixture_text(*ROBOTS)})
    rep = jobs.discover("dji", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and DJI.note in rep["skipped"]
    # records that reached the frontier some other way, named by hand, are still refused by the register (no override on the rows) before any request
    fr = Frontier(rt.settings.frontier_dir, "dji")
    fr.add(PAGE, "product", meta={"category": "vtx", "mpn": "A-PART"})
    fr.add(STORE_PAGE, "product", meta={"category": "goggles", "mpn": "ANOTHER-PART"})
    fr.save()
    out = jobs.refresh_specs("dji", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (2, 0, 2, 0) and len(out["errors"]) == 2
    assert all("terms not read yet" in e for e in out["errors"])
    for url in (SITEMAP, ASKED, STORE + "/"):  # a fetch typed by hand stops at the register too
        with pytest.raises(AccessDenied, match="terms not read yet"):
            rt.fetcher.fetch(url)
    assert sess.calls == [] and not (tmp_path / "raw").exists()


def test_the_placeholder_names_no_part():
    """No DJI text was read, so no rule names a part: any text, URL, SKU or handle gives no category and no MPN, and no URL is a
    product URL. The texts are the schema's own category names, alone and in pairs, and the shapes a first-keyword rule files
    wrongly (an antenna that names its receiver or VTX, a board that names its VTX, an ESC that names the motor); the URLs are the
    ones the saved inputs name and placeholders of the hosts' shape. The shared defaults the placeholder overrides name such texts
    and take such URLs."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Receiver Antenna", "VTX Antenna (2PCS)", "AIO Camera", "AIO Flight Controller with VTX", "4in1 ESC for Motors", "GPS Receiver"]
    for t in texts:
        for page in (WWW + "/" + slug(t), STORE + "/products/" + slug(t)):
            for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
                assert DJI.category_of(*args) is None, args
            assert DJI.mpn_of(None, None, page) is None, page
        assert DJI.mpn_of(t) is None and DJI.mpn_of(t, t, slug(t)) is None, t
    urls = (WWW + "/", SITEMAP, ASKED, REDIRECTED, PAGE, PAGE + "?x=1", PAGE + "#y", STORE + "/", STORE_PAGE, STORE + "/products/a-product", "https://dji.com/a-page")
    for u in urls:
        assert not DJI.is_product_url(u) and adapter_for_url(u) is DJI, u  # the host's adapter by the registry's fallback, never as a product
        assert DJI.category_of(u) is None and DJI.mpn_of(None, None, u) is None and DJI.mpn_of(None, None, u.rstrip("/").rsplit("/", 1)[-1]) is None, u
    named = [SourceAdapter.category_of(DJI, None, None, t) for t in ("Receiver Antenna", "VTX Antenna (2PCS)", "4in1 ESC for Motors", "GPS Receiver", "camera")]
    assert all(named) and SourceAdapter.mpn_of(DJI, "A Product", "SKU-1", "a-product") == "SKU-1"  # what the overrides replace
    assert SourceAdapter.__dataclass_fields__["product_url_patterns"].default == (r"/products/",)  # the shared pattern would take STORE/products/a-product


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override on the dji.com row of a temporary copy of the register) and the sitemap that
    robots.txt names set as the seed, discovery would read the sitemap and file none of its pages, since no URL is a DJI product URL;
    pages filed by hand without a name would be fetched and held for a human by the spec refresh: no candidate. The sitemap and the
    pages are synthetic and name no DJI product."""
    pages = {PAGE: "Receiver Antenna", WWW + "/ca/a-page": "AIO Flight Controller with VTX", WWW + "/a-page/a-subpage": "Motor"}
    sess = FakeSession()
    sess.add(SITEMAP, 200, sitemap(tuple(pages)), "application/xml")
    for u, t in pages.items():
        sess.add(u, 200, f"<!doctype html><html><head><title>{t}</title></head><body><h1>{t}</h1></body></html>")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.dji.com": fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 0 and sess.urls() == [SITEMAP]
    fr = Frontier(rt.settings.frontier_dir, "dji")
    assert fr.records == {}
    for u in pages:
        fr.add(u, "product")  # filed by hand, without a name
    fr.save()
    out = jobs.refresh_specs("dji", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (3, 3, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted((u, HELD) for u in pages)
    assert sorted(sess.urls()[1:]) == sorted(pages)
    assert DJI.status == "placeholder" and DJI.seeds == ()


def test_the_status_report_lists_both_hosts_as_refused_and_the_placeholder_with_its_reason(tmp_path):
    rep = status(settings_for(tmp_path), NOW)
    assert {"dji.com", "store.dji.com"} <= set(rep["refused_hosts"])
    row = next(r for r in rep["sources"] if r["source"] == "dji")
    assert row["status"] == "placeholder" and row["kind"] == "manufacturer" and row["hosts"] == ["dji.com", "store.dji.com"] and row["note"] == DJI.note
    assert row["frontier"] is None and row["captures"] == {}


@on_the_captures
def test_the_capture_index_records_the_two_reads_and_where_the_terms_url_was_redirected():
    """Provenance on the machine that read DJI: index.jsonl holds the two reads and nothing else, robots.txt (its capture is the
    fixture byte for byte) and /terms 12 s later, whose request ended at /ca/terms (`x-final-url`). The /ca/terms body is the record
    of that request: this test checks that the file is the one the dji.com row names (its sha256 is its name) and reads nothing in it."""
    index = [json.loads(line) for line in (CAPTURES / "index.jsonl").read_text().splitlines() if line.strip()]
    assert [(r["url"], r["host"], r["fetched_at"]) for r in index] == [(WWW + "/robots.txt", "www.dji.com", "2026-11-07T18:40:05+00:00"),
                                                                      (ASKED, "www.dji.com", "2026-11-07T18:40:17+00:00")]
    robots, terms = index
    assert (robots["sha256"], robots["status"], robots["size"], robots["content_type"]) == (ROBOTS_SHA, 200, 926, "text/html; charset=utf-8")
    assert (CAPTURES / f"{ROBOTS_SHA}.html").read_bytes() == fixture_bytes(*ROBOTS)
    assert terms["sha256"] == TERMS_SHA and terms["headers"]["x-final-url"] == REDIRECTED
    assert hashlib.sha256((CAPTURES / f"{TERMS_SHA}.html").read_bytes()).hexdigest() == TERMS_SHA
