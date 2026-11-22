"""Orqa (orqafpv.com), package pub-orqa: the register rows and the evidence behind them (terms silent and licence unknown: Orqa publishes
neither terms of use nor a licence, only the privacy policy of its FPV.Connect app and a copyright line; robots.txt bars nothing; the
store shop.orqafpv.com and the four other sites a web search lists on Orqa's domain have rows of their own, unread, so none inherits
the site's verdict), discovery from the home page's product menu, category from Orqa's product
families and MPN from Orqa's own product names (a product page names itself through the menu entry it marks as the current page),
and `parse_specs` on three saved product pages: the FPV.One Pilot files a sourced
goggles record (mass, size and its HDMI input), the H7 WingCore a sourced flight controller (mass, size, mounting, motor outputs, MCU,
barometer; the IMU row counts its sensors and stays unmapped, and no UART count is printed), and the FPV.Ctrl page prints no
specification, so the handset is held.

Six plain GETs on 2026-11-09 between 03:59 and 04:04 UTC with the Rotorforge user agent, one at a time and at least 10 s apart,
redirects not followed (none came): robots.txt, the home page and the privacy policy (the three reads behind the register row), then
three product pages. Each body is saved verbatim under catalog_data/raw/orqafpv.com/ (git-ignored); tests_scrape/fixtures/README.md
lists the excerpts. The test marked `on_the_captures` checks that every fixture is a verbatim excerpt of its capture on the machine
that holds them; elsewhere it is skipped and no other test depends on it. Inputs edited inside a test are labelled synthetic. No test
opens the network (the conftest blocks sockets) or starts a browser."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema.components import FlightController, GroundItem, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.orqa import (
    NO_FAMILY,
    NO_SPEC_ROWS,
    NOT_NAMED_BY_PAGE,
    ORQA,
    OWN_ENTRY,
    Row,
    distinct_rows,
    family_category,
    filed_fields,
    menu_entries,
    own_menu_name,
    product_menu,
    required,
    spec_rows,
    video_inputs,
)
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import PAGE_NOTE
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 5, 0, tzinfo=UTC)
FX = "orqafpv.com"
SITE = "https://orqafpv.com/"
GOGGLES, CTRL, WINGCORE = SITE + "products/fpvonepilot", SITE + "products/fpvctrl", SITE + "products/h7-wingcore"
PAGES = {GOGGLES: "product_fpvonepilot_excerpt.html", CTRL: "product_fpvctrl_excerpt.html", WINGCORE: "product_h7-wingcore_excerpt.html"}
HOME, POLICY = "home_excerpt.html", "privacy-policy_excerpt.html"
OMITTED = "\n<!-- [passage omitted] -->\n"
SHOP = "https://shop.orqafpv.com/"
# the other sites a web search lists on Orqa's domain, which no saved page links; for developer.orqafpv.com it lists a terms page of its own
OWN_ROWS = ("developer.orqafpv.com", "enterprise.orqafpv.com", "ace.orqafpv.com", "skydive.orqafpv.com")

# every entry of the saved home page's product menu: slug -> (Orqa's name for the product, category, MPN); None: no part, held
NAMED: dict[str, tuple[str, str | None, str]] = {
    "mrm1-5": ("MRM1-5", None, "MRM1-5"),  # drones
    "mrm2-10": ("MRM2-10", None, "MRM2-10"),
    "h7-wingcore": ("H7 Wingcore", "flight_controller", "H7 WINGCORE"),
    "fpvonepilot": ("FPV.One Pilot", "goggles", "FPV.ONE PILOT"),
    "fpvctrl": ("FPV.Ctrl", "radio", "FPV.CTRL"),
    "skydive": ("SkyDive", None, "SKYDIVE"),  # a simulator
    "drone-soccer": ("Drone Soccer", None, "DRONE SOCCER"),
    "fpv-ace": ("FPV.Ace", None, "FPV.ACE"),  # a bundle; the mobile menu spells it 'FPV Ace'
    "rapid-fire": ("rapidFIRE", None, "RAPIDFIRE"),  # a drone detector ('RF Drone Detection Product')
    "power-meter-v2": ("Power Meter v2", None, "POWER METER V2"),  # an RF power meter
}
MENU = [(SITE + "products/" + slug, name) for slug, (name, _, _) in NAMED.items()]

# the six captures of 2026-11-09, named by their sha256 as CaptureStore filed them: (url requested, time of the read, fixture, passages)
CAPTURES = {
    "e5c4b84484ee4216e9373be99380320c25dd94805f99f0a805846f087636553f.txt": (SITE + "robots.txt", "2026-11-09T03:59:07+00:00", "robots.txt", 1),
    "43225bff25f9831e1c5d7ac0b47f17647c0ad13fe65daeb9446a71fc6237f5c3.html": (SITE, "2026-11-09T03:59:18+00:00", HOME, 4),
    "611cb6dc890e1708679e83387d11ff1bc51acb0dcfa5f068e07013914961a88d.html": (SITE + "privacy-policy", "2026-11-09T04:00:12+00:00", POLICY, 4),
    "7d1b5860ee1c31be3b2a86a0e02fa091a1d97f2fa3744aef795a6cd3d2c9bae4.html": (GOGGLES, "2026-11-09T04:02:06+00:00", PAGES[GOGGLES], 4),
    "e16f6d6017e44cfda229b4b4f1e026ddd67d42d1c2d9d06241029cb50faa12f9.html": (CTRL, "2026-11-09T04:03:26+00:00", PAGES[CTRL], 4),
    "cd09a79fa9d0c905982684f95163b01b72b58aec1d6cfbfc3826d0f3ca0e1f6e.html": (WINGCORE, "2026-11-09T04:03:46+00:00", PAGES[WINGCORE], 4),
}


def captures_dir() -> Path | None:
    """The folder that holds the six captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / FX
        if all((folder / n).is_file() for n in CAPTURES):
            return folder
    return None


CAPTURE_DIR = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURE_DIR is None, reason="the captures of 2026-11-09 live under catalog_data/raw/orqafpv.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type="text/html; charset=utf-8", sha256="0" * 64, path="/tmp/orqa.html")


def parse(url: str, category: str, html: str | None = None):
    name = next(n for u, n in MENU if u == url)
    body = html if html is not None else fixture_text(FX, PAGES[url])
    return ORQA.parse_specs(capture(url), body.encode("utf-8"), category, ORQA.mpn_of(name) or "", name)


def main_part(url: str) -> str:
    """A saved product page from its main content on (the head and the site's menu left out)."""
    html = fixture_text(FX, PAGES[url])
    return html[html.index('<main class="container__children">'):]


def home_session(**pages: str) -> FakeSession:
    sess = FakeSession()
    sess.add(SITE, 200, fixture_text(FX, HOME))
    for url, name in pages.items():
        sess.add(url, 200, fixture_text(FX, name))
    return sess


# ---------------------------------------------------------------- the register rows and their evidence

def test_orqa_is_a_built_adapter_with_its_register_rows():
    assert REGISTRY["orqa"] is ORQA and ORQA in adapters(kind="manufacturer", status="built")
    assert (ORQA.publisher, ORQA.brand, ORQA.kind, ORQA.platform, ORQA.route, ORQA.licence) == ("Orqa", "Orqa", "manufacturer", "custom", AccessRoute.HTTP, Licence.UNKNOWN)
    assert ORQA.seeds == (SITE,) and ORQA.hosts == ("orqafpv.com",) and ORQA.file_hosts == () and ORQA.publisher_class == PublisherClass.MANUFACTURER and ORQA.note
    assert {a.name for a in adapters_for_host("www.orqafpv.com")} == {"orqa"} and adapter_for_url(GOGGLES, kind="manufacturer") is ORQA
    reg = Register()
    rule = reg.check(GOGGLES)  # the register permits the product pages and the home page
    assert reg.check(SITE).host == "orqafpv.com" and reg.cost_flag(SITE) is None
    assert (rule.publisher, rule.publisher_class, rule.terms, rule.robots, rule.access, rule.licence, rule.cost, rule.read_on, rule.override) == (
        "Orqa", "manufacturer", Terms.SILENT, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, CostClass.FREE, "2026-11-09", None)
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    hosts = [r["host"] for r in data["hosts"]]
    assert all(hosts.count(host) == 1 for host in ("orqafpv.com", "shop.orqafpv.com", *OWN_ROWS))
    # the registry consistency rule for this adapter (tests_scrape/test_adapters.py checks every built adapter the same way)
    for host in ORQA.hosts + ORQA.file_hosts:
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")
    # the store the header links has a row of its own, so it does not inherit the site's verdict: refused until its terms are read
    shop = reg.rule_for_host("shop.orqafpv.com")
    assert shop is not None and shop.host == "shop.orqafpv.com" and shop.terms == Terms.UNKNOWN and shop.read_on is None and shop.robots is None
    assert shop.publisher == "Orqa" and shop.publisher_class == "store" and "no request was made to this host" in shop.note and "'Shop'" in shop.note
    for url in (SHOP, SHOP + "products/orqa-h7-wingcore", SHOP + "pages/terms-of-service"):
        with pytest.raises(AccessDenied, match="terms not read yet"):
            reg.check(url)
        assert not ORQA.is_product_url(url)  # the store's /products/ pages are not this adapter's product pages
    assert reg.rule_for_host("cdn.orqafpv.com") is rule  # the site's own video host inherits the site's row
    # the other sites a web search lists on the domain are not the site: each has an unread row of its own and is refused, so none
    # inherits the site's verdict; the site's row names them, and no saved page links them
    for host in OWN_ROWS:
        own = reg.rule_for_host(host)
        assert own is not None and own is not rule and own.host == host and own.publisher == "Orqa", host
        assert (own.terms, own.robots, own.access, own.licence, own.read_on, own.override) == (Terms.UNKNOWN, None, None, Licence.UNKNOWN, None, None), host
        assert "found by a web search" in own.note and "no request was made to this host" in own.note and host in rule.note, host
        for url in (f"https://{host}/", f"https://www.{host}/a/page?q=1"):  # any page of the host, with or without www.
            with pytest.raises(AccessDenied, match="terms not read yet"):
                reg.check(url)
        assert not any(host in fixture_text(FX, name) for name in (HOME, POLICY, *PAGES.values())), host
    assert "a terms page of its own, /index.php/terms-conditions-and-privacy-policy" in reg.rule_for_host("developer.orqafpv.com").note
    with pytest.raises(AccessDenied, match="no row"):  # the footer's Support link leads to another publisher's host, which has no row
        reg.check("https://orqafpv.freshdesk.com/support/solutions")


def test_the_saved_robots_carries_the_rows_claim():
    """The row says robots 'allowed': the saved file is one '*' group whose empty Disallow bars nothing, so the six reads and every
    product page are allowed; no Crawl-delay and no Sitemap line (discovery reads the home page's product menu instead)."""
    text = fixture_text(FX, "robots.txt")
    assert text == "User-agent: *\nDisallow:\n" and len(fixture_bytes(FX, "robots.txt")) == 24
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    rc.load_text(FX, text)
    for url in [SITE, SITE + "robots.txt", SITE + "privacy-policy", *(u for u, _ in MENU), SITE + "downloads", SITE + "a/b?c=d"]:
        assert rc.allowed(url), url
    assert rc.crawl_delay(FX) is None and rc.sitemaps(FX) == []
    note = Register().rule_for_host(FX).note
    assert rc.verdict(GOGGLES) == RobotsState.ALLOWED == Register().rule_for_host(FX).robots
    assert "'User-agent: *' with an empty 'Disallow:', which bars nothing" in note and "no Crawl-delay and no Sitemap line" in note


def test_the_register_note_quotes_the_saved_policy_and_home_pages():
    """Terms silent: no terms of use are published. The home page's footer links one legal page, the Privacy Policy, which covers the
    personal data of Orqa's FPV.Connect app and says nothing on automated access, crawling or copying. The only rights statement is the
    footer's copyright line, so the licence is unknown. Every quote of the note is on the saved pages."""
    note = Register().rule_for_host(FX).note
    home, policy_markup = fixture_text(FX, HOME), fixture_text(FX, POLICY)
    assert "<title>Privacy Policy - Orqa</title>" in policy_markup and '<h1 class="correct-page-title">Privacy Policy</h1>' in policy_markup
    policy = page_text(policy_markup[policy_markup.index('<main class="container__children">'):policy_markup.index(OMITTED, policy_markup.index("<main"))])
    for quote in ("Last updated: June 6th, 2023", "Service refers to the Application.", "Orqa d.o.o., J.J. Strossmayera 341 31000 Osijek, Croatia",
                  "Application means the software program provided by the Company downloaded by You on any electronic device, named Orqa FPV.Connect"):
        assert quote in policy and quote in note, quote
    assert not any(w in policy.lower() for w in ("scrap", "crawl", "spider", "robot", "data mining", "harvest", "extract", "reproduc", "terms of"))
    assert '<meta content="noindex" name="robots" data-rh="true">' in policy_markup  # the policy page asks search engines not to index it; no access rule
    # the home page's footer: the one legal link is the Privacy Policy; nothing names terms or conditions anywhere on the saved home page
    footer = home[home.index('<footer class="footer"'):]
    legal = re.findall(r'<a href="([^"]+)"[^>]*>([^<]*)</a>', footer)
    assert ("/privacy-policy", "Privacy Policy") in legal and not any(re.search(r"terms|conditions|legal|imprint", t, re.I) for _, t in legal)
    assert not re.search(r"terms|conditions", page_text(home), re.I) and "'Privacy Policy' (/privacy-policy" in note
    # the copyright line is the only rights statement; no saved page grants a licence
    line = '<p class="t-zeta">Copyright © 2026 Orqa Ltd. All rights reserved.</p>'
    assert line in home and line in policy_markup and "'Copyright © 2026 Orqa Ltd. All rights reserved.', so the licence is unknown" in note
    for name in (HOME, POLICY, *PAGES.values()):
        assert "licen" not in fixture_text(FX, name).lower(), name
    # the header's Shop link and the footer's Support link lead off the site, to hosts this row does not cover
    assert '<a href="https://shop.orqafpv.com/" class="btn btn--secondary btn--sml" rel="noopener noreferrer" target="_blank">Shop</a>' in home
    assert '<a href="https://orqafpv.freshdesk.com/support/solutions"' in footer and "orqafpv.freshdesk.com (not read, no row)" in note
    # the store's row names the 'buy now' links of the saved product pages
    shop_note = Register().rule_for_host("shop.orqafpv.com").note
    for url, handle in ((GOGGLES, "orqa-orqa-fpv-one-pilot"), (CTRL, "orqa-orqa-fpv-ctrl-radio-controller"), (WINGCORE, "orqa-h7-wingcore")):
        assert f'href="https://shop.orqafpv.com/products/{handle}"' in fixture_text(FX, PAGES[url]) and f"/products/{handle}" in shop_note
    # what the note says of the product pages holds page by page: two of the three read print spec items, the FPV.Ctrl prints none
    assert [bool(spec_rows(fixture_text(FX, PAGES[url]))) for url in (GOGGLES, WINGCORE, CTRL)] == [True, True, False]
    assert "the FPV.One Pilot and the H7 WingCore print their specifications as label and value pairs" in note and "the FPV.Ctrl prints none" in note


# ---------------------------------------------------------------- discovery and naming

def test_discovery_files_the_ten_products_of_the_home_pages_menu(tmp_path):
    sess = home_session()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={FX: fixture_text(FX, "robots.txt")})
    rep = jobs.discover("orqa", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(NAMED) == 10
    assert sess.urls() == [SITE]  # the home page alone: its menu lists every product
    fr = Frontier(rt.settings.frontier_dir, "orqa")
    assert set(fr.records) == {u for u, _ in MENU} and all(r.kind == "product" for r in fr.records.values())
    assert {u: r.meta for u, r in fr.records.items()} == {SITE + "products/" + s: {"title": n, "category": c, "mpn": m} for s, (n, c, m) in NAMED.items()}


def test_category_and_mpn_come_from_orqas_product_names():
    home = fixture_text(FX, HOME)
    assert product_menu(home, SITE) == MENU  # the desktop menu's entries, in page order
    assert home.count('class="nav__mobile__item"') == 10 and "<span class=\"nav__mobile__title\" style=\"font-size:16px\">FPV Ace</span>" in home  # the mobile copy: its spelling is not read
    for url, name in MENU:
        slug = url.rsplit("/", 1)[-1]
        _, category, mpn = NAMED[slug]
        assert ORQA.category_of(url, title=name) == ORQA.category_of(url) == ORQA.category_of(title=name) == category, slug
        assert ORQA.mpn_of(name) == mpn and ORQA.mpn_of(None, None, slug) is None and ORQA.mpn_of(None, None, url) is None, slug
    assert family_category("FPV.One Pilot") == family_category("fpvonepilot") == "goggles" and family_category("H7 WingCore") == "flight_controller"
    assert family_category("FPV.Ace") is None and family_category("") is None and family_category(None) is None
    assert ORQA.mpn_of("Orqa FPV.One  Pilot ") == "FPV.ONE PILOT" and ORQA.mpn_of("  ") is None and ORQA.mpn_of(None, sku="SKU-1") is None
    # a URL decides when given: a page that is not on the site's /products/ path names nothing, whatever the title says
    for url in (SITE, SITE + "privacy-policy", SITE + "products", SHOP + "products/orqa-orqa-fpv-one-pilot", "https://other.example/products/fpvonepilot"):
        assert ORQA.category_of(url, title="FPV.One Pilot") is None, url
    for url in (GOGGLES, GOGGLES + "/", "https://www.orqafpv.com/products/fpvonepilot", WINGCORE):
        assert ORQA.is_product_url(url), url
    for url in (GOGGLES + "?variant=1", GOGGLES + "#specs", GOGGLES + "/extra", SITE, SITE + "products/", SITE + "privacy-policy", SITE + "news",
                SHOP + "products/orqa-h7-wingcore", "https://cdn.orqafpv.com/products/x", "https://other.example/products/fpvonepilot"):
        assert not ORQA.is_product_url(url), url


def test_a_product_page_names_itself_in_its_own_menu():
    """Every page read carries the product menu, and a product page marks its own entry as the current page, so `name_from_page` names it
    from that entry: the category from the URL, the MPN from the entry's name. The title tag and the Open Graph title are a
    description and the H7 WingCore's first heading is its category, so neither is read; the shared reading would have taken the
    description for the MPN."""
    titles = {GOGGLES: "Drone Goggles - Immersive Goggle Experience - Orqa", CTRL: "FPV Controller - Best Remote Drone Radio Transmitter - Orqa",
              WINGCORE: "H7 WingCore - NDAA-Compliant Fixed-Wing Flight Controller"}
    first_heading = {GOGGLES: "FPV.One Pilot", CTRL: "FPV.Ctrl", WINGCORE: "FLIGHT CONTROLLER"}
    for url, fixture in PAGES.items():
        html = fixture_text(FX, fixture)
        slug = url.rsplit("/", 1)[-1]
        name, category, mpn = NAMED[slug]
        assert product_menu(html, SITE) == MENU, url  # the same ten entries as the home page's menu
        assert [(u, n) for u, n, current in menu_entries(html, url) if current] == [(url, name)], url  # one entry marked, the page's own
        assert f'<a href="/products/{slug}" class="products__dropdown__nav active" aria-current="page">' in html
        assert own_menu_name(html, url) == own_menu_name(html, url + "/") == name
        assert f"<title>{titles[url]}</title>" in html and f'<meta content="{titles[url]}" data-rh="true" property="og:title">' in html
        assert page_text(re.search(r"<h1\b[^>]*>(.*?)</h1>", html, re.S).group(1)) == first_heading[url]
        assert ORQA.name_from_page(html, url) == {"title": name, "category": category, "mpn": mpn, "named_by": {"category": "URL", "mpn": OWN_ENTRY}, "held": None}
    assert SourceAdapter.name_from_page(ORQA, fixture_text(FX, PAGES[GOGGLES]), GOGGLES)["mpn"] == "DRONE GOGGLES - IMMERSIVE GOGGLE EXPERIENCE - ORQA"  # what the override prevents
    # the home page marks no entry, and a page's mark names no other page: nothing names the part, the record is held
    home = fixture_text(FX, HOME)
    assert not any(current for _, _, current in menu_entries(home, SITE)) and own_menu_name(home, GOGGLES) is None
    assert ORQA.name_from_page(home, GOGGLES) == {"title": None, "category": "goggles", "mpn": None, "named_by": {}, "held": NOT_NAMED_BY_PAGE}
    assert own_menu_name(fixture_text(FX, PAGES[GOGGLES]), WINGCORE) is None
    # synthetic: a page marking the MRM2-10 drone names it, and its family names no part of the catalogue
    mrm = '<a href="/products/mrm2-10" class="products__dropdown__nav active" aria-current="page"><span>MRM2-10</span></a>'
    assert ORQA.name_from_page(mrm, SITE + "products/mrm2-10")["held"] == NO_FAMILY


# ---------------------------------------------------------------- parse_specs: the goggles page

def test_the_fpv_one_pilot_page_files_a_sourced_goggles_record():
    rows = spec_rows(fixture_text(FX, PAGES[GOGGLES]))
    assert len(rows) == 29 and len(distinct_rows(rows)) == 18  # three feature blocks repeat rows of the Technical specifications block
    main = main_part(GOGGLES)
    compare = main[main.index('<section class="fpv-pilot-compare-section">'):]
    assert "Technical specifications" in compare and len(spec_rows(compare)) == 15 and set(spec_rows(compare)) <= set(rows)
    cuts = [main.index(f'<section class="fpv-pilot-{s}"') for s in ("visual-container", "power-section", "measurements-section", "compare-section")]
    assert [len(spec_rows(main[a:b])) for a, b in zip(cuts, [*cuts[1:], len(main)], strict=True)] == [6, 4, 4, 15]  # the three feature blocks, then the specifications
    rec = parse(GOGGLES, "goggles")
    assert rec.fields == {"mass_g": 256.0, "dims": {"l_mm": 177.0, "w_mm": 107.0, "h_mm": 72.0}, "video_systems": ["hdmi"], "protocol": "hdmi"}
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {"video_systems": Derivation.PARSED_HTML, "protocol": Derivation.PARSED_HTML}
    assert is_held(rec) is None and (rec.brand, rec.mpn, rec.name, rec.source.publisher, rec.source.url) == ("Orqa", "FPV.ONE PILOT", "Orqa FPV.One Pilot", "Orqa", GOGGLES)
    assert rec.notes == ["read 29 spec items (18 distinct rows) from the page's spec blocks",
                         "'Standard receiver bay: 5V, High power' names no video system: none is filed for it",
                         "video_systems ['hdmi'] and protocol 'hdmi' from 'HDMI video input: Micro HDMI': the one video input the page names"]
    # every row a note quotes is a row the page prints, as quoted; the page says nothing more of its bays than their two rows
    quoted = [q for n in rec.notes for q in re.findall(r"'[^']+: [^']+'", n)]
    assert quoted == ["'Standard receiver bay: 5V, High power'", "'HDMI video input: Micro HDMI'"] and set(quoted) <= {r.printed() for r in rows}
    assert [r for r in distinct_rows(rows) if "bay" in r.label.lower()] == [Row("Standard receiver bay", "5V, High power"), Row("Secondary bay", "5V, SDIO, Uart"),
                                                                          Row("Secondary bay for additional modules", "5V, SDIO, Uart")]
    # every other printed row travels unmapped, once; the HDMI row was read, Weight and Dimensions went through the normaliser
    assert rec.unmapped == {
        "Screen resolution": "1280 x 960 pixels", "Aspect ratio": "4:3 Native or 16:9 (720p)", "Integrated DVR": "1280x960, 50/60fps, H.264, mp4",
        "Viewing angle": "37°", "Focus adjust": "-4D - +4D", "Standard receiver bay": "5V, High power", "barrel connector": "2.1 x 5.5mm barrel connector",
        "Power supply": "6-26VDC (2-6S Li-ion Battery)", "Secondary bay": "5V, SDIO, Uart", "IPD Range": "56-74 mm", "Head Tracker Output": "3.5mm jack",
        "Power consumption": "2.6W, typical", "Integrated Head Tracker output": "3.5mm jack", "Battery connector": "2.1 x 5.5mm barrel connector",
        "Secondary bay for additional modules": "5V, SDIO, Uart"}
    # the page names no video system but its HDMI input: no analog, DJI, Walksnail or HDZero anywhere in its content
    content = page_text(main_part(GOGGLES)).lower()
    assert not any(w in content for w in ("analog", "dji", "walksnail", "hdzero")) and "digital ready" in content
    # every field carries provenance and the record is sourced goggles the validator accepts
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields) and all(p["source_id"] == rec.source.id and p["retrieved_at"] == "2026-11-09" for p in d["provenance"].values())
    assert {p["derivation"] for p in d["provenance"].values()} == {"parsed_html"} and d["datasheet_url"] == GOGGLES
    gog = parse_component(d)
    assert isinstance(gog, GroundItem) and gog.protocol == "hdmi" and gog.video_systems == ["hdmi"] and gog.mass_g == 256.0 and gog.cells_max is None
    assert gog.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([gog]).errors(gog.id) == []


def test_what_a_goggles_page_does_not_print_stays_absent():
    """Synthetic: the saved FPV.One Pilot page with rows edited. Without its HDMI rows the goggles name no video input and are held; a
    row naming two inputs gives both systems and no protocol; two weights that disagree give no mass; a cell range is never filed on
    goggles (on that schema it is a charger's figure)."""
    html = fixture_text(FX, PAGES[GOGGLES])
    hdmi = ('<h3 class="fpv-pilot-visual-spec-subtitle">HDMI video input</h3><p class="fpv-pilot-visual-spec-description">Micro HDMI</p>',
            '<h3 class="fpv-pilot-compare-spec-title">HDMI video input</h3><p class="fpv-pilot-compare-spec-description">micro HDMI</p>')
    assert all(h in html for h in hdmi)
    no_hdmi = html.replace(hdmi[0], hdmi[0].replace("HDMI video input", "Display").replace("Micro HDMI", "OLED")).replace(
        hdmi[1], hdmi[1].replace("HDMI video input", "Display").replace("micro HDMI", "OLED"))
    rec = parse(GOGGLES, "goggles", no_hdmi)
    assert "protocol" not in rec.fields and "video_systems" not in rec.fields and rec.fields["mass_g"] == 256.0
    assert is_held(rec) == "the page prints no protocol, which a goggles record requires: the page prints no video input the goggles schema names (analog, dji, hdmi, hdzero, walksnail)"
    two = html.replace(hdmi[1], hdmi[1].replace("micro HDMI", "micro HDMI, analog AV"))
    rec = parse(GOGGLES, "goggles", two)
    assert rec.fields["video_systems"] == ["hdmi", "analog"] and "protocol" not in rec.fields
    assert is_held(rec) == "the page prints no protocol, which a goggles record requires: the page names 2 video inputs (hdmi, analog) and the goggles schema's protocol holds one"
    weight = '<h3 class="fpv-pilot-compare-spec-title">Weight</h3><p class="fpv-pilot-compare-spec-description">256g</p>'
    assert weight in html
    rec = parse(GOGGLES, "goggles", html.replace(weight, weight.replace("256g", "259g")))
    assert "mass_g" not in rec.fields and rec.fields["protocol"] == "hdmi" and is_held(rec) is None  # goggles require a protocol, not a mass
    assert "mass_g not filed: the rows disagree ('Weight: 256g' gives 256; 'Weight: 259g' gives 259)" in rec.notes
    item = f'<div class="fpv-pilot-compare-spec">{weight}</div>'
    cells = '<div class="fpv-pilot-compare-spec"><h3 class="fpv-pilot-compare-spec-title">Input voltage</h3><p class="fpv-pilot-compare-spec-description">2-6S</p></div>'
    assert html.count(item) == 1
    rec = parse(GOGGLES, "goggles", html.replace(item, item + cells))
    assert "cells_min" not in rec.fields and "cells_max" not in rec.fields and rec.unmapped["Input voltage"] == "2-6S"
    # two HDMI rows that differ beyond case are both read and both leave the unmapped rows; the label is kept twice until then
    other = html.replace(hdmi[0], hdmi[0].replace("Micro HDMI", "HDMI type D"))
    rec = parse(GOGGLES, "goggles", other)
    assert rec.fields["video_systems"] == ["hdmi"] and rec.fields["protocol"] == "hdmi" and not any(k.startswith("HDMI video input") for k in rec.unmapped)
    assert "video_systems ['hdmi'] and protocol 'hdmi' from 'HDMI video input: HDMI type D', 'HDMI video input: micro HDMI': the one video input the page names" in rec.notes


def test_video_inputs_reads_only_rows_that_name_a_video_input():
    rows = [Row("HDMI video input", "micro HDMI"), Row("Camera Inputs", "Twin analog switchable inputs"), Row("Standard receiver bay", "5V, High power")]
    assert video_inputs(rows) == (["hdmi"], [rows[0]])
    assert video_inputs([Row("Video inputs", "Analogue and HDMI")]) == (["analog", "hdmi"], [Row("Video inputs", "Analogue and HDMI")])
    assert video_inputs([Row("Video input", "USB-C")]) == ([], [])


# ---------------------------------------------------------------- parse_specs: the handset and the flight controller

def test_the_fpv_ctrl_page_prints_no_specification_and_is_held():
    """The FPV.Ctrl page is prose: no spec item, so no protocol, band, mass or size; it names the Ghost Uberlite radio module as what
    connects to the drone, with a 'buy now' link of its own to the store."""
    html = fixture_text(FX, PAGES[CTRL])
    assert spec_rows(html) == []
    content = page_text(main_part(CTRL))
    assert "all you need is the Ghost Uberlite radio module that connects to your drone, and you’re ready to fly. buy now" in content
    assert re.search(r'href="https://shop\.orqafpv\.com/products/ghost-uberlite-tx-module\?_pos=1&_sid=2b2a24383&_ss=r"[^>]*>buy now<', html)
    assert not re.search(r"weight|dimension|\bmhz\b|\bghz\b|elrs|crossfire|protocol", content, re.I)
    rec = parse(CTRL, "radio")
    assert rec.fields == {} and rec.unmapped == {} and is_held(rec) == NO_SPEC_ROWS and rec.source.url == CTRL and rec.mpn == "FPV.CTRL"


def test_the_h7_wingcore_page_files_a_sourced_flight_controller():
    rows = spec_rows(fixture_text(FX, PAGES[WINGCORE]))
    assert len(rows) == len(distinct_rows(rows)) == 16
    rec = parse(WINGCORE, "flight_controller")
    # the shared normaliser's readings (CAT-031): 'BAROMETER: DPS310' is a bare part number, so the board has a barometer (has_baro True)
    # and the part's name stays unmapped beside the fact; 'IMU: Twin (orthogonal) ICM-42688' counts two sensors ('Twin'), so imu_names
    # leaves the statement unread and unmapped rather than filing a one-sensor list for a two-sensor board
    assert rec.fields == {"mass_g": 36.6, "dims": {"l_mm": 54.0, "w_mm": 39.0, "h_mm": 17.0}, "mount_mm": "30.5x30.5", "motor_outputs": 4.0,
                          "mcu": "STM32H743", "has_baro": True}
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {} and is_held(rec) is None
    assert (rec.mpn, rec.name) == ("H7 WINGCORE", "Orqa H7 Wingcore") and rec.notes == ["read 16 spec items (16 distinct rows) from the page's spec blocks"]
    # printed rows no field of the schema takes whole from the normaliser; the interfaces name a UART but print no count, so no uarts is filed
    assert rec.unmapped == {"BEC": "5V/8A, 6/7.2V/10A", "Power Supply": "11.1VDC - 44.4VDC (3 - 12s LiIon)", "Buzzer": "On-Board Integrated",
                            "Current Sensor": "160A On-Board", "BAROMETER": "DPS310", "IMU": "Twin (orthogonal) ICM-42688",
                            "OSD": "Orqa’s custom NDAA-Compliant OSD (Text+Graphics)", "FC Software": "iNav, ArduPilot, PX4", "Telemetry": "SIK Radio",
                            "Camera Inputs": "Twin analog switchable inputs", "Interfaces": "UART, GPIO, ADC, PWM, i2c CAN bus, USB-C"}
    assert "uarts" not in rec.fields and "imus" not in rec.fields
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields) and {p["derivation"] for p in d["provenance"].values()} == {"parsed_html"}
    fc = parse_component(d)
    assert isinstance(fc, FlightController) and fc.motor_outputs == 4 and fc.mount_mm == "30.5x30.5" and fc.uarts is None and fc.firmware_support == []
    assert fc.has_baro is True and fc.imus == []
    assert '"BAROMETER": "DPS310"' in fc.notes and '"IMU": "Twin (orthogonal) ICM-42688"' in fc.notes  # both statements travel in the record's notes
    assert fc.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([fc]).errors(fc.id) == []
    # synthetic: a UART count, were the page to print one, goes through the normaliser like any row
    html = fixture_text(FX, PAGES[WINGCORE])
    mcu = '<div class="wingcore-secondspecs-text"><h2 class="wingcore-secondspecs-title">MCU</h2><p class="wingcore-secondspecs-subtitle">STM32H743</p></div>'
    assert mcu in html
    uarts = mcu.replace(">MCU<", ">UARTs<").replace("STM32H743", "8")
    assert parse(WINGCORE, "flight_controller", html.replace(mcu, mcu + uarts)).fields["uarts"] == 8
    # synthetic: the barometer and IMU rows as other boards print them (CAT-031). A negative answer is has_baro False with nothing kept
    # beside it; a remark leaves the field unread and the row unmapped; an IMU row naming one sensor is read whole, with nothing kept
    baro = '<h2 class="wingcore-secondspecs-title">BAROMETER</h2><p class="wingcore-secondspecs-subtitle">DPS310</p>'
    imu = '<h2 class="wingcore-secondspecs-title">IMU</h2><p class="wingcore-secondspecs-subtitle">Twin (orthogonal) ICM-42688</p>'
    assert baro in html and imu in html
    none = parse(WINGCORE, "flight_controller", html.replace(baro, baro.replace("DPS310", "None")))
    assert none.fields["has_baro"] is False and "BAROMETER" not in none.unmapped
    unfitted = parse(WINGCORE, "flight_controller", html.replace(baro, baro.replace("DPS310", "DPS310 (not fitted)")))
    assert "has_baro" not in unfitted.fields and unfitted.unmapped["BAROMETER"] == "DPS310 (not fitted)"
    one = parse(WINGCORE, "flight_controller", html.replace(imu, imu.replace("Twin (orthogonal) ICM-42688", "ICM-42688")))
    assert one.fields["imus"] == ["ICM-42688"] and "IMU" not in one.unmapped


def test_required_and_filed_fields_follow_the_schema():
    assert required("goggles") == ["protocol"] and required("radio") == ["protocol"] and required("flight_controller") == ["mass_g"]
    assert required("esc") == ["cont_current_a", "channels", "mass_g"] and required("stack") == ["fc", "esc", "mass_g"]
    # a GroundItem's cells figures are a charger's: filed on a charger, never on goggles or a handset; other models keep theirs
    assert {"cells_min", "cells_max"} & filed_fields("goggles") == set() and "cells_max" not in filed_fields("radio") and "cells_max" in filed_fields("charger")
    assert {"cells_min", "cells_max", "uarts", "mass_g"} <= filed_fields("flight_controller") and {"protocol", "video_systems"} <= filed_fields("goggles")


# ---------------------------------------------------------------- the whole route on the fake session

def test_refresh_writes_the_goggles_and_the_flight_controller_and_holds_the_handset(tmp_path):
    sess = home_session(**{url: name for url, name in PAGES.items()})
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={FX: fixture_text(FX, "robots.txt")})
    jobs.discover("orqa", rt=rt)
    rep = jobs.refresh_specs("orqa", rt=rt)
    assert rep["errors"] == [] and rep["blocked"] == 0 and rep["fetched"] == 3 and rep["gone"] == len(NAMED) - 3  # the other product pages answer 404 here
    assert rep["candidates"] == 2 and rep["linked"] == 0
    assert {h["url"]: h["why"] for h in rep["held"]} == {CTRL: NO_SPEC_ROWS}
    sources, comps = read_candidates(rep["candidates_file"])
    by_mpn = {c["mpn"]: c for c in comps}
    assert set(by_mpn) == {"FPV.ONE PILOT", "H7 WINGCORE"}
    assert (by_mpn["FPV.ONE PILOT"]["category"], by_mpn["FPV.ONE PILOT"]["name"], by_mpn["FPV.ONE PILOT"]["protocol"]) == ("goggles", "Orqa FPV.One Pilot", "hdmi")
    assert (by_mpn["H7 WINGCORE"]["category"], by_mpn["H7 WINGCORE"]["name"], by_mpn["H7 WINGCORE"]["mass_g"]) == ("flight_controller", "Orqa H7 Wingcore", 36.6)
    assert {(s.publisher, s.publisher_class, s.terms, s.licence, s.access, s.robots) for s in sources} == {
        ("Orqa", PublisherClass.MANUFACTURER, Terms.SILENT, Licence.UNKNOWN, AccessRoute.HTTP, RobotsState.ALLOWED)}
    assert sorted(s.url for s in sources) == sorted([GOGGLES, WINGCORE])
    assert sess.urls()[0] == SITE and set(sess.urls()[1:]) == {u for u, _ in MENU} and not any(u.startswith(SHOP) for u in sess.urls())


def test_a_record_discovery_did_not_name_is_named_from_its_page(tmp_path):
    """A product page that reached the frontier without a name (filed by hand, no meta) is named from its own menu entry when it is
    fetched, and the candidate's notes say which page fields named it."""
    sess = home_session(**{WINGCORE: PAGES[WINGCORE]})
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={FX: fixture_text(FX, "robots.txt")})
    fr = Frontier(rt.settings.frontier_dir, "orqa")
    fr.add(WINGCORE, "product")
    fr.save()
    rep = jobs.refresh_specs("orqa", rt=rt)
    assert rep["errors"] == [] and (rep["fetched"], rep["candidates"], rep["named_from_page"], rep["held"]) == (1, 1, 1, [])
    _, comps = read_candidates(rep["candidates_file"])
    assert [(c["category"], c["mpn"], c["name"]) for c in comps] == [("flight_controller", "H7 WINGCORE", "Orqa H7 Wingcore")]
    found = f"category flight_controller from the URL, MPN H7 WINGCORE from the {OWN_ENTRY}"
    assert comps[0]["notes"].startswith(PAGE_NOTE.format(found=found)) and sess.urls() == [WINGCORE]


# ---------------------------------------------------------------- provenance of the fixtures

@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its row in
    index.jsonl gives the URL, the status and the time of the read), robots.txt is the capture byte for byte, and each page excerpt is
    its passages of the capture, verbatim and in page order."""
    index = [json.loads(line) for line in (CAPTURE_DIR / "index.jsonl").read_text().splitlines()]
    for name, (url, when, fixture, passages) in CAPTURES.items():
        body = (CAPTURE_DIR / name).read_bytes()
        sha = name.split(".")[0]
        reads = {(r["url"], r["status"], r["fetched_at"]) for r in index if r["sha256"] == sha}  # a later read of the same bytes adds a row
        assert hashlib.sha256(body).hexdigest() == sha and (url, 200, when) in reads, fixture
        assert not any(host.encode() in body for host in OWN_ROWS), fixture  # no page read links the hosts that have unread rows of their own
        if name.endswith(".html"):  # every page read, whole: no JSON-LD, no table, and the product menu's ten entries
            assert b"application/ld+json" not in body and b"<table" not in body.lower() and body.count(b'class="products__dropdown__nav') == 10, fixture
        saved = fixture_bytes(FX, fixture)
        if passages == 1:
            assert saved == body
            continue
        pieces = saved.rstrip(b"\n").split(OMITTED.encode())
        assert len(pieces) == passages and all(body.count(p) == 1 for p in pieces), fixture
        assert [body.index(p) for p in pieces] == sorted(body.index(p) for p in pieces), fixture
