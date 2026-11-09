"""Package pub-foxtech: Foxtech (www.foxtechfpv.com), wanted for heavy-lift hexa and octo frames and payload droppers, is a placeholder
adapter. Two requests reached the host on 2026-11-09 (UTC), 125 s apart (its robots.txt sets 'Crawl-delay: 120'): robots.txt answered
200 at 03:02:49, and the home page, read to find the terms link, answered HTTP 403 at 03:04:54 with a Cloudflare managed challenge. A
challenge stops the host (docs/ACQUISITION.md), so the terms page was never requested: the register row says terms `unknown`, the
register refuses the host and any subdomain (which inherits the row) before any request, the adapter has no seeds and names no part,
and discovery never fetches, until the owner reads the terms in a browser, sets the row and decides the route (docs/TODO.md GAT-014).

Saved inputs: robots.txt whole and the challenge page as eight verbatim passages (tests_scrape/fixtures/foxtechfpv.com/). No other page
of the site was read, so no product text of Foxtech is kept here. The index page, product page and file behind the open-gate test are
synthetic and name no Foxtech product; their URLs only take the site's host. The test marked `on_the_captures` checks that both
fixtures are verbatim excerpts of their captures, on the machine that holds them (catalog_data/raw/www.foxtechfpv.com, git-ignored);
elsewhere it is skipped, and no other test depends on it. No test opens the network."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine.schema.components import Category
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers import foxtech
from rotorforge_scrape.adapters.manufacturers.foxtech import FOXTECH, HTML_SITE_MAP, ROBOTS_URL
from rotorforge_scrape.browser import detect_block
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeClock, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
HOST = "www.foxtechfpv.com"
SITE = f"https://{HOST}/"
INDEX = SITE + "a-category.html"  # synthetic: an index page under the site's host; no Foxtech category
PAGE = SITE + "a-product.html"  # synthetic: a page under the site's host; no Foxtech product
FILE = SITE + "media/a-product-manual.pdf"  # synthetic: a file under the /media/ path robots.txt allows by name
ROBOTS = ("foxtechfpv.com", "robots.txt")
CHALLENGE = ("foxtechfpv.com", "home_403_challenge_excerpt.html")
OMITTED = "\n<!-- [passage omitted] -->\n"
RAY = "a57997be7b4bac18"  # the challenge's ray id, in the page's challenge-platform URL
CHALLENGE_QUOTES = ("Just a moment...", "Enable JavaScript and cookies to continue", "cType: 'managed'", "cZone: 'www.foxtechfpv.com'", RAY)
CRAWL_DELAY_S = 120.0
REFUSED = "terms not read yet"
HELD_PAGE = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.py names a page from the page first (SCR-040)
HELD_FILE = f"category and MPN unknown; {HUMAN_NAMES_IT}"  # a file is named only by its frontier entry

# The two captures of 2026-11-09 the fixtures are excerpts of, named by their sha256 as CaptureStore filed them
HOME_SHA = "ec73aa18107404330d217fd67997c6676ccd76dedbd5a95e603d77e7ebf0c277"
ROBOTS_SHA = "70d0e0695d6b713b81329872d8d33b08467e710a093373261821e24bc7980fae"
CAPTURE_NAMES = (f"{HOME_SHA}.html", f"{ROBOTS_SHA}.txt")


def captures_dir() -> Path | None:
    """The folder that holds both captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / HOST
        if all((folder / n).is_file() for n in CAPTURE_NAMES):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.foxtechfpv.com (git-ignored) on the machine that read them")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def visible_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag and comment read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def robots_block(text: str, heading: str, next_heading: str) -> list[str]:
    """The rule lines of one commented block of the robots file: from its heading comment to the next heading, comments left out."""
    block = text[text.index(heading) + len(heading):text.index(next_heading)]
    return [line.strip() for line in block.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose foxtechfpv.com row carries a synthetic owner override: the gate open for one test."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] == "foxtechfpv.com":
            r["override"] = {"by": "test", "date": "2026-11-09", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def discover_with_the_gate_open(rt, seed: str) -> dict:
    saved = FOXTECH.status, FOXTECH.seeds
    try:
        FOXTECH.status, FOXTECH.seeds = "built", (seed,)
        return jobs.discover("foxtech", rt=rt)
    finally:
        FOXTECH.status, FOXTECH.seeds = saved


def test_foxtech_is_a_registered_placeholder_without_seeds():
    a = FOXTECH
    assert REGISTRY["foxtech"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == ("foxtechfpv.com",) and a.file_hosts == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route.value, a.licence.value) == ("Foxtech", "Foxtech", "manufacturer", "magento", "http", "unknown")
    assert a.product_url_patterns == () and a.describe()["status"] == "placeholder"
    assert "HTTP 403" in a.note and "managed challenge" in a.note and "'Crawl-delay: 120'" in a.note and "GAT-014" in a.note and "no part is named" in a.note
    assert a.extra["robots_url"] == ROBOTS_URL == SITE + "robots.txt" and a.extra["html_site_map"].startswith(SITE + "catalog/seo_sitemap/category/ ")
    for u in (SITE, "https://foxtechfpv.com/", PAGE, INDEX, FILE, ROBOTS_URL, HTML_SITE_MAP):
        assert adapter_for_url(u) is a, u
    assert [x.name for x in adapters_for_host(HOST)] == ["foxtech"] == [x.name for x in adapters_for_host("foxtechfpv.com")]


def test_the_register_row_records_the_block_and_refuses_the_host_before_any_fetch():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    hosts = [r["host"] for r in data["hosts"]]
    assert hosts.count("foxtechfpv.com") == 1 and not any(h.endswith(".foxtechfpv.com") for h in hosts)  # one row: a subdomain inherits it
    reg = Register()
    row = reg.rule_for_host(HOST)
    assert row is not None and row.host == "foxtechfpv.com" and row.publisher == "Foxtech" and row.publisher_class == "manufacturer"
    assert (row.terms.value, row.cost.value, row.robots.value, row.access.value, row.licence.value) == ("unknown", "free", "allowed", "http", "unknown")
    assert row.read_on is None and row.override is None  # the terms were never read; no owner decision yet
    assert "BLOCKED 2026-11-09 03:04:54 UTC" in row.note and "read 2026-11-09 03:02:49 UTC" in row.note and "GAT-014" in row.note
    assert "the browser is not used on a host that challenged the HTTP client" in row.note and "The adapter `foxtech` is a placeholder" in row.note
    for url in (SITE, "https://foxtechfpv.com/", ROBOTS_URL, PAGE, INDEX, FILE, HTML_SITE_MAP, "https://a-subdomain.foxtechfpv.com/a-file.pdf"):
        with pytest.raises(AccessDenied, match=REFUSED):
            reg.check(url)
    assert all(reg.rule_for_host(h) is not None for h in FOXTECH.hosts + FOXTECH.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_block_rests_on_the_saved_challenge():
    """The verdict rests on the saved page, not on the note: every quote of the challenge the note and the docstring carry is in the
    excerpt, and the project's own block detector calls the excerpt a challenge from its markup alone, before the status is known.
    The page holds no word of the site's own: the challenge replaced the home page whole."""
    markup = fixture_text(*CHALLENGE)
    note = Register().rule_for_host("foxtechfpv.com").note
    doc = " ".join((foxtech.__doc__ or "").split())
    assert markup.startswith('<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>') and markup.endswith("</script></body></html>")
    for quote in CHALLENGE_QUOTES:
        assert quote in note and quote in markup, quote
    for quote in ("'Just a moment...'", "'Enable JavaScript and cookies to continue'", "cType 'managed'", "HTTP 403 at 03:04:54", "200 at 03:02:49"):
        assert quote in doc, quote
    assert "/cdn-cgi/challenge-platform/h/" in markup and "_cf_chl_opt" in markup and f"?ray={RAY}" in markup
    assert detect_block(None, None, markup) == "challenge interstitial" and detect_block(403, None, markup) == "HTTP 403"
    pieces = markup.split(OMITTED)
    assert len(pieces) == 8 and pieces[2].count("Enable JavaScript and cookies to continue") == 1
    assert visible_text(markup) == "Just a moment... Enable JavaScript and cookies to continue"  # the challenge's two lines; nothing of the home page
    assert "HTTP 403" in note and "managed challenge" in note and "never requested" in note and "not retried" in note


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed': the saved file gives our token its 'User-agent: *' group (the other group is MegaIndex's alone),
    which allows the two reads of 2026-11-09, the home page and the .html pages outside the barred paths, and sets 'Crawl-delay: 120'.
    Its rules are Magento 1's sample file in four commented blocks, counted here as the note counts them: fourteen directories, sixteen
    storefront routes, eight files and four query traps, after four paths allowed by name. Both Sitemap lines are comments, so the file
    advertises no sitemap."""
    text = fixture_text(*ROBOTS)
    parsed = Robots.parse(text)
    assert [g.agents for g in parsed.groups] == [["*"], ["megaindex.ru/2.0"]] and parsed.group_for("Rotorforge") is parsed.groups[0]
    assert [(r.allow, r.pattern) for r in parsed.groups[1].rules] == [(False, "/")] and not parsed.allowed(SITE, "MegaIndex.ru/2.0")
    assert parsed.groups[0].crawl_delay == CRAWL_DELAY_S and parsed.sitemaps == []
    rules = parsed.groups[0].rules
    assert [r.pattern for r in rules if r.allow] == ["/*?p=", "/catalog/seo_sitemap/category/", "/catalogsearch/result/", "/media/"]
    blocks = {"directories": robots_block(text, "# Directories", "# Paths (clean URLs)"), "routes": robots_block(text, "# Paths (clean URLs)", "# Files"),
              "files": robots_block(text, "# Files", "# Paths (no clean URLs)"), "traps": robots_block(text, "# Paths (no clean URLs)", "# Uncomment")}
    assert {k: len(v) for k, v in blocks.items()} == {"directories": 14, "routes": 16, "files": 8, "traps": 4}
    assert all(line.startswith("Disallow: ") for lines in blocks.values() for line in lines) and len(rules) == 4 + 14 + 16 + 8 + 4
    assert blocks["traps"] == ["Disallow: /*.php$", "Disallow: /*?p=*&", "Disallow: /*?SID=", "Disallow: /*?limit=all"]
    for path in ("/app/", "/downloader/", "/pkginfo/", "/catalog/seo_sitemap/", "/catalog/product/view/", "/LICENSE_AFL.txt"):  # Magento 1's paths, as the note names them
        assert path in text, path
    for line in ("#Sitemap: https://www.foxtechfpv.com/sitemap.xml", "# Sitemap: http://www.mywebsite.com/sitemap.xml"):
        assert line in text, line
    rc = RobotsCache(None)
    rc.load_text(HOST, text)
    for u in (ROBOTS_URL, SITE, PAGE, INDEX, INDEX + "?p=2", FILE, HTML_SITE_MAP, SITE + "catalogsearch/result/?q=a"):
        assert rc.allowed(u), u
    for u in (SITE + "catalog/product/view/id/1", SITE + "index.php/a-product.html", SITE + "catalogsearch/advanced/", SITE + "checkout/cart/", SITE + "contacts/",
              SITE + "customer/account/login/", SITE + "review/product/list/id/1/", SITE + "app/etc/local.xml", SITE + "downloader/", SITE + "LICENSE_AFL.txt",
              SITE + "a-page.php", INDEX + "?p=2&limit=36", INDEX + "?limit=all", PAGE + "?SID=1"):
        assert not rc.allowed(u), u
    assert rc.sitemaps(HOST) == [] and rc.crawl_delay(HOST) == CRAWL_DELAY_S
    assert rc.verdict(SITE).value == "allowed" == Register().rule_for_host("foxtechfpv.com").robots.value
    note = Register().rule_for_host("foxtechfpv.com").note
    for quote in ("'Crawl-delay: 120'", "'User-agent: MegaIndex.ru/2.0'", "'/catalog/seo_sitemap/category/'", "'/catalogsearch/result/'", "'/media/'",
                  "fourteen Magento directories", "sixteen storefront routes", "'/*.php$', '/*?p=*&', '/*?SID=' and '/*?limit=all'",
                  "'#Sitemap: https://www.foxtechfpv.com/sitemap.xml'", "2,911 bytes"):
        assert quote in note, quote
    assert len(fixture_bytes(*ROBOTS)) == 2911


def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={HOST: fixture_text(*ROBOTS)})
    rep = jobs.discover("foxtech", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and FOXTECH.note in rep["skipped"]
    # records that reached the frontier some other way, named by hand, are still refused by the register (no override on the row) before any request
    fr = Frontier(rt.settings.frontier_dir, "foxtech")
    fr.add(PAGE, "product", meta={"category": "frame", "mpn": "A-PRODUCT"})
    fr.add(FILE, "pdf", meta={"category": "release", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("foxtech", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (2, 0, 2, 0) and len(out["errors"]) == 2 and all(REFUSED in e for e in out["errors"])
    assert sess.calls == []


def test_the_placeholder_names_no_part():
    """No page of Foxtech could be read, so no rule names a part: any text, URL, SKU or handle gives no category and no MPN, and no URL is
    a product URL, not even one under the shared default's /products/ path. The texts are the schema's own category names, alone and in
    pairs, and generic shapes a first-keyword rule files wrongly, as the docstring says: a frame kit that lists its motors or propellers,
    a payload release that names the GPS or the camera it works beside, a telescopic landing gear (the 'esc' inside 'telescopic'). The
    shared defaults the placeholder overrides name such texts."""
    names = [c.value.replace("_", " ") for c in Category]
    shapes = {"Hexacopter Frame Kit with Motors": "motor", "Octocopter Frame Kit with Propellers": "propeller", "Payload Release for GPS Drones": "gps",
              "Payload Dropper with Camera Mount": "camera", "Telescopic Landing Gear": "esc", "Frame with Battery Mount": "battery"}
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b), *shapes, "Frame Arm", "Payload Release", "Landing Gear Kit"]
    for t in texts:
        page = SITE + slug(t) + ".html"
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert FOXTECH.category_of(*args) is None, args
        assert FOXTECH.mpn_of(t) is None and FOXTECH.mpn_of(t, t, slug(t)) is None and FOXTECH.mpn_of(None, None, page) is None, t
        assert FOXTECH.mpn_of(None, None, slug(t) + ".html") is None and FOXTECH.mpn_of(None, None, slug(t)) is None, t
    urls = (SITE, "https://foxtechfpv.com/a-product.html", PAGE, PAGE + "?___store=default", PAGE + "#product-reviews", INDEX, INDEX + "?p=2", FILE, HTML_SITE_MAP,
            ROBOTS_URL, SITE + "products/a-product", "https://other.example/a-product.html")
    assert not any(FOXTECH.is_product_url(u) for u in urls)
    assert SourceAdapter("default", ("foxtechfpv.com",), "Foxtech", "manufacturer").is_product_url(SITE + "products/a-product")  # the shared default pattern the placeholder drops
    assert {t: SourceAdapter.category_of(FOXTECH, None, None, t) for t in shapes} == shapes  # what the override replaces
    assert SourceAdapter.mpn_of(FOXTECH, "A Product", "SKU-1", "a-product") == "SKU-1"


def test_with_the_gate_open_discovery_and_refresh_file_nothing_at_the_crawl_delay(tmp_path):
    """Were the gate opened (a synthetic owner override in a temporary copy of the register) and an index page set as the seed, discovery
    would file no page, because no URL shape says which page is a product, and would file the index's linked file without a name. A page a
    person filed by hand without a name would be fetched and held, since the page names nothing either, and the file would be fetched and
    held too: no candidate. Every request after the first waits robots.txt's 120 s, the pacer's delay for the host (its own delay for a
    manufacturer is 3 to 8 s). The index page, the product page and the file are synthetic and name no Foxtech product."""
    sess = FakeSession()
    sess.add(INDEX, 200, f'<!doctype html><html><head><title>A Category</title></head><body><a href="{PAGE}">A Product</a> <a href="{FILE}">Manual</a></body></html>')
    sess.add(PAGE, 200, "<!doctype html><html><head><title>A Product</title></head><body><h1>A Product</h1></body></html>")
    sess.add(FILE, 200, b"%PDF-1.4 synthetic", "application/pdf")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={HOST: fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    clock = FakeClock()
    rt.fetcher.pacer.clock, rt.fetcher.pacer.sleep = clock, clock.sleep
    assert rt.fetcher.pacer.settings.delay_range("manufacturer")[1] < CRAWL_DELAY_S
    rep = discover_with_the_gate_open(rt, INDEX)
    assert rep["errors"] == [] and rep["added"] == 1 and sess.urls() == [INDEX] and clock.slept == []
    fr = Frontier(rt.settings.frontier_dir, "foxtech")
    assert {u: (r.kind, r.parent_url, r.meta.get("category"), r.meta.get("mpn")) for u, r in fr.records.items()} == {FILE: ("pdf", INDEX, None, None)}
    fr.add(PAGE, "product")
    fr.save()
    out = jobs.refresh_specs("foxtech", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (2, 2, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted([(PAGE, HELD_PAGE), (FILE, HELD_FILE)])
    assert sess.urls()[0] == INDEX and sorted(sess.urls()[1:]) == sorted([PAGE, FILE])
    assert clock.slept == [CRAWL_DELAY_S, CRAWL_DELAY_S]  # the second and third requests to the host, each at the robots crawl delay
    assert FOXTECH.status == "placeholder" and FOXTECH.seeds == ()


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its row in
    index.jsonl gives the URL, the status, the time of the read and the server), the two reads are 125 s apart, the challenge excerpt is
    eight passages of the capture in page order, and the robots fixture is the capture whole."""
    for name in CAPTURE_NAMES:
        assert hashlib.sha256((CAPTURES / name).read_bytes()).hexdigest() == name.split(".")[0]
    index = {r["sha256"]: r for r in reversed(list(map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row
    home, robots = index[HOME_SHA], index[ROBOTS_SHA]
    assert (home["url"], home["status"], home["fetched_at"], home["size"], home["headers"]["server"]) == (SITE, 403, "2026-11-09T03:04:54+00:00", 5590, "cloudflare")
    assert (robots["url"], robots["status"], robots["fetched_at"], robots["size"], robots["headers"]["server"]) == (ROBOTS_URL, 200, "2026-11-09T03:02:49+00:00", 2911, "cloudflare")
    gap = datetime.fromisoformat(home["fetched_at"]) - datetime.fromisoformat(robots["fetched_at"])
    assert gap.total_seconds() >= CRAWL_DELAY_S
    page = (CAPTURES / f"{HOME_SHA}.html").read_bytes()
    pieces = fixture_bytes(*CHALLENGE).split(OMITTED.encode())
    assert len(pieces) == 8 and all(page.count(p) == 1 for p in pieces)
    assert [page.index(p) for p in pieces] == sorted(page.index(p) for p in pieces)  # in page order
    assert page.startswith(pieces[0]) and page.endswith(pieces[-1])
    assert (CAPTURES / f"{ROBOTS_SHA}.txt").read_bytes() == fixture_bytes(*ROBOTS)  # whole and verbatim
