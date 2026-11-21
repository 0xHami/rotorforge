"""Tarot (tarotrc.com), package pub-tarot: the register row and the saved pages behind it (no terms published, robots.txt 404,
licence unknown), discovery on the saved Multi-copter Frame listing, category and MPN naming on Tarot's own product names, and
`parse_specs` on three saved English product pages: the X6 frame (TL6X001) gives arms, wheelbase, largest propeller, mass and the
maximum take-off weight; the TL2965 thrower gives its rated load and mass; the T960 frame (TL960A) prints no propeller size and a
motor-to-motor distance that exceeds its own frame diameter, so it is held. The X6's Chinese page (Lang=zh), the same product in the site's
other language, states the same four figures.

Eight plain GETs with the Rotorforge user agent on 2026-11-09 (UTC), one at a time and at least six seconds apart, no redirect
followed, every body filed verbatim by `CaptureStore.save` under catalog_data/raw/www.tarotrc.com/ (git-ignored): robots.txt, the
home page without and with `Lang=en`, the frames listing and four product pages. The fixtures are verbatim passages of those
captures (tests_scrape/fixtures/README.md); the test marked `on_the_captures` checks that on the machine that holds them. Inputs
edited inside a test are labelled synthetic. No test opens the network (the conftest blocks sockets) or starts a browser."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urljoin

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.normalise import canonical_key
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Category, Frame, Release, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.manufacturers.tarot import (
    CATEGORY_IDS,
    FRAME_TYPE,
    ORDERINGS,
    RELEASE_TYPE,
    SEEDS,
    TAROT,
    detail_html,
    grams_of,
    listing_url,
    mass_figure,
    product_url,
    spec_lines,
    text_lines,
)
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
FX = "tarotrc.com"
SITE = "http://www.tarotrc.com/"
OMITTED = "\n<!-- [passage omitted] -->\n"


def page(guid: str) -> str:
    return f"{SITE}Product/Detail.aspx?Lang=en&Id={guid}"


X6 = page("d85af58f-eb22-45ee-ad9e-3cbd1c6782bb")
T960 = page("f86fa22e-c589-41df-8c14-d9886f804a05")
TL2965 = page("310fa991-87d4-4286-85a2-84693daf1d67")
X6_ZH = f"{SITE}Product/Detail.aspx?Lang=zh&Id=d85af58f-eb22-45ee-ad9e-3cbd1c6782bb"
FRAMES = listing_url(CATEGORY_IDS[FRAME_TYPE])
PAGES = {X6: "product_tl6x001_excerpt.html", T960: "product_tl960a_excerpt.html", TL2965: "product_tl2965_excerpt.html"}

# page id -> (title, category, MPN) for every card of the saved listing, named by hand from Tarot's product name and the listing's category
NAMED: dict[str, tuple[str, str | None, str | None]] = {
    "c4f8bd59-3207-410c-9587-09ca1ec99de2": ("Tarot Multirotor Frame/Quadcopter/Plastic/Lateral folding TL718", "frame", "TL718"),
    "2e46687f-8247-4e00-ad7c-5b1f4bdd292a": ("Tarot Multi-rotor Frame/Quadrotor/All Aluminum Body/ With empty battery compartment M690B", "frame", "M690B"),
    "4c1e4f44-b9a4-4716-97ec-d124edaff07f": ("Tarot Multi-rotor/Hexacopter/15KG/IV Training Drone/Empty frame TL16H00", "frame", "TL16H00"),
    "d75355bf-3ce7-4a2d-9850-638836ae450d": ("Tarot Multi-Rotor Frame/Non-Folding Quadcopter 680/Plastic Model TL680B", "frame", "TL680B"),
    "2e556afc-84be-4944-8569-57d99f606df9": ("Tarot Multi-Rotor Frame/Non-Folding Quadcopter 680/Metal Model TL680A", "frame", "TL680A"),
    "72de10ed-6aab-42ac-a41c-e0ec785f1f6d": ("Tarot Multi-rotor Frame/Quadrotor/All Aluminum Body/ With special battery M690A", None, "M690A"),  # sold with its battery
    "5c9211ad-8e7c-4bdd-a12d-ba330f295909": ("Tarot Multi-rotor Frame/Quadrotor/All Aluminum Body/With empty battery compartment M860B", "frame", "M860B"),
    "f6b6d8ea-fd06-423d-a71d-664cd4d6914e": ("Tarot Multirotor/Quadcopter/Long Endurance/H-Shape/All Aluminum Fuselage H720B", "frame", "H720B"),
    "b1940a59-cdad-4e47-b9d2-ca76ce6a568b": ("Tarot Multirotor/Quadcopter/Long Endurance/H-Shape/All Aluminum Fuselage/With special Battery H720A", None, "H720A"),
    "921106db-7d58-4b6b-94cb-2688f5918710": ("Tarot Multi-rotor Frame/Quadrotor/All Aluminum Body/ With special battery M860A", None, "M860A"),
    "1b6bf56c-30eb-4393-8eb3-9640d3544bc6": ("5KG", None, None),  # names no maker, and a quantity is no stock code
    "9ecf1afd-1a76-467e-8cb9-c94b0d5fc9a9": ("Tarot Multi-rotor Frame/Quadrotor/Lateral folding TL4Q990", "frame", "TL4Q990"),
    "7b251a42-24fd-4b9a-b8c0-165494e7faaa": ("Tarot Multi-rotor Frame/Quadrotor/Lateral folding TL4Q770", "frame", "TL4Q770"),
    "843569d9-f91b-4081-9282-be1a1ddce583": ("Tarot multi-rotor drones/Octorotor/training drone/practice drone/Ready to fly X8-Lite-RTF", None, "X8-LITE-RTF"),
    "2e52d6d5-c7ba-4d82-9ffe-28f141a4fbf6": ("Tarot Multi-rotor Frame/Octorotor/Training Exercise frame X8-Lite", None, "X8-LITE"),  # quad and hexa only
    "349a785a-619a-4bd2-bf4b-4e2d52c130b0": ("Tarot Multi-rotor Frame/Octorotor/X8-II TL8X000-PRO", None, "TL8X000-PRO"),
    "f63d995f-d050-4c03-a35b-795290709175": ("Tarot FPV Racing drone/High Speed Competition Spinnable/290 Set TL4A02", None, "TL4A02"),
    "db95f7a6-cb9b-4d89-9093-1bbed432e1e3": ("Tarot Peeper I long-time drone come with gimbal / combo set TL750S2", None, "TL750S2"),
    "60c02d39-2b6e-4a9e-9eac-e05e88695c40": ("Tarot Peeper I long-time drone / combo set TL750S1", None, "TL750S1"),
    "bd40dbdf-e81b-404b-834a-729b8f6a39ca": ("Tarot 140 FPV Drone /kit TL140H2", None, "TL140H2"),
}
# seven of the eight related products the saved TL2965 page lists: Tarot's own names, every one a release (the stage hold is parse_specs');
# the eighth, 'Tarot Parabolic device /B TL2961-02', says neither thrower nor dropper and names no part
PARABOLIC = "Tarot Parabolic device /B TL2961-02"
RELATED_THROWERS = {
    "Tarot Thrower/Air Thrower/Electronic Thrower/Quick Press/Large Load 20KG TL2962": "TL2962",
    "Tarot Thrower/Air Thrower/Electronic Thrower/Quick Press/Large Load 60KG TL2963": "TL2963",
    "Tarot Thrower/Air Thrower/Electronic Thrower/Quick Press/Large Load 120KG TL2964": "TL2964",
    "Tarot Thrower/Aerial Dropper\\Servo Dropper/14KG/Double Throw TL2961-03": "TL2961-03",
    "Tarot Thrower/433mhz Remote Control/Large Load 80KG/Quick Press/4-Stage TL6103": "TL6103",
    "Tarot thrower/Dji PSDK mount/quick release type/large load 20KG/Two-stage Thrower TL6102": "TL6102",
    "Tarot thrower/Dji OSDK mount/quick release type/large load 20KG/Two-stage Thrower TL6104": "TL6104",
}

# the captures of 2026-11-09 the fixtures are cut from, by sha256 as CaptureStore filed them, with the URL and the time of the read
CAPTURES_READ = {
    "robots_404_excerpt.html": ("4dd2ac3c358c48bf2176860e424b3492a4d09690c1a8ae951f0bf6f8d42d5807", SITE + "robots.txt", 404, "2026-11-09T03:14:10+00:00"),
    "home_500_excerpt.html": ("418a7dee06013900fba10f33b2966ad7cee59b05c09cec711c0867f2d0fe8caf", SITE, 500, "2026-11-09T03:14:32+00:00"),
    "home_en_excerpt.html": ("2c48120a3d612e1716f092d5d8dc2c9f5e1da7920a92bce48973ad8a917e96ec", SITE + "?Lang=en", 200, "2026-11-09T03:16:13+00:00"),
    "product-list_multi-copter-frame_excerpt.html": ("832067b12511b7c163a46e2bec60e5dece1f1759209b1e77daae5929d05fb45a", FRAMES, 200, "2026-11-09T03:19:45+00:00"),
    "product_tl6x001_excerpt.html": ("665f46a762fdee3c6cc3228efe503782d6729e3685dcba1f922f2b15ddca55f9", X6, 200, "2026-11-09T03:20:13+00:00"),
    "product_tl960a_excerpt.html": ("71225d5ef854c91d56af841883351ca80cfcdf4b5390d15f0cac159cbb2a0d5f", T960, 200, "2026-11-09T03:22:30+00:00"),
    "product_tl2965_excerpt.html": ("72669df2aca9e03001bde4d42b661205051633eeb4e6fc40806be0ffbed16af3", TL2965, 200, "2026-11-09T03:23:06+00:00"),
    "product_tl6x001_zh_excerpt.html": ("40e20117d1d796cba9af645396a74b24526eccc6525094cfd7a2a1cb16a09158", X6_ZH, 200, "2026-11-09T03:24:01+00:00"),
}


def captures_dir() -> Path | None:
    """The folder that holds every capture on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "www.tarotrc.com"
        if all((folder / f"{sha}.html").is_file() for sha, *_ in CAPTURES_READ.values()):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.tarotrc.com (git-ignored) on the machine that read them")


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type="text/html; charset=utf-8", sha256="0" * 64, path="/tmp/tarot.html")


def parse(url: str, category: str, mpn: str, name: str | None = None, body: bytes | None = None):
    return TAROT.parse_specs(capture(url), body if body is not None else fixture_bytes(FX, PAGES[url]), category, mpn, name)


def visible(markup: str) -> str:
    """The text a reader sees: scripts dropped, tags read as spaces, entities decoded, whitespace collapsed."""
    import html as htmllib

    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


# ---------------------------------------------------------------- the register row and its evidence

def test_tarot_is_a_built_adapter_with_its_register_row():
    a = TAROT
    assert REGISTRY["tarot"] is a and a in adapters(kind="manufacturer", status="built") and a.file_hosts == () and a.hosts == ("tarotrc.com",)
    assert (a.publisher, a.brand, a.platform, a.route, a.licence, a.publisher_class) == ("Tarot", "Tarot", "custom", AccessRoute.HTTP, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    assert a.seeds == SEEDS and len(SEEDS) == 14 and adapter_for_url(X6, kind="manufacturer") is a and {x.name for x in adapters_for_host("tarotrc.com")} == {"tarot"}
    reg = Register()
    rule = reg.check(X6)
    assert (rule.host, rule.publisher, rule.publisher_class) == ("tarotrc.com", "Tarot", "manufacturer")
    assert (rule.terms, rule.robots, rule.access, rule.licence, rule.cost, rule.read_on, rule.override) == (
        Terms.SILENT, RobotsState.NONE, AccessRoute.HTTP, Licence.UNKNOWN, CostClass.FREE, "2026-11-09", None)
    assert reg.check(FRAMES).host == "tarotrc.com" and reg.check("http://tarotrc.com/Product/?Lang=en").host == "tarotrc.com" and reg.cost_flag(X6) is None
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("tarotrc.com") == 1
    for host in a.hosts + a.file_hosts:  # the registry consistency rule (tests_scrape/test_adapters.py checks every built adapter so)
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")


def test_the_register_note_rests_on_the_saved_pages():
    """robots.txt answered IIS's own 404 page (the static-file handler found no file); `/` answered 500 to a client that names no
    language; `/?Lang=en`, the target of the site's own 'English' link, answered with a menu and a footer that carry no terms of use,
    privacy policy or licence. Every quote of the register note is on a saved page."""
    note = Register().rule_for_host("tarotrc.com").note
    robots = fixture_text(FX, "robots_404_excerpt.html")
    assert "404.0 - Not Found" in robots and "<td>StaticFile</td>" in robots and "<td>0x80070002</td>" in robots and "<td>http://www.tarotrc.com:80/robots.txt</td>" in robots
    root = fixture_text(FX, "home_500_excerpt.html")
    assert "<title>Object reference not set to an instance of an object.</title>" in root and "Default.Page_Load(Object sender, EventArgs e)" in root
    home = fixture_text(FX, "home_en_excerpt.html")
    menu = home[home.index('<ol id="main-menu"'):home.index("</ol>", home.index('<ol id="main-menu"'))]
    items = re.findall(r'<li[^>]*><a href="[^"]*">([^<]+)</a>', menu)
    assert items == ["Home", "New Products", "Products", "News", "Downloads", "Videos", "Payment", "About Us"]
    assert '<a href="?Lang=en">English</a>' in home and '<a href="/About.aspx?Lang=en&Invariant=Payment">Payment</a>' in home
    footer = home[home.index('<div id="footer">'):]
    assert "版权所有&#169;2011 温州飞越航空科技有限公司" in footer and "浙ICP备2021005743号-1" in footer and "地址：浙江省温州市鹿城区蒲州三期工业区1号" in footer
    for text in (menu, footer):
        assert not re.search(r"terms|privacy|policy|polic|licen|conditions|legal|条款|隐私|协议", text, re.I), text[:80]
    for quote in ("'Object reference not set to an instance of an object.'", "Default.Page_Load", "'版权所有©2011 温州飞越航空科技有限公司'", "浙ICP备2021005743号-1",
                  "(Home, New Products, Products, News, Downloads, Videos, Payment, About Us)", "StaticFile", "RFC 9309", "__doPostBack"):
        assert quote in note, quote
    rc = RobotsCache(None)  # no robots.txt: RFC 9309 reads an unavailable file as no rule at all
    rc.load_text("www.tarotrc.com", "", 404)
    for url in (SITE + "?Lang=en", FRAMES, X6, SEEDS[-1]):
        assert rc.allowed(url) and rc.verdict(url) == RobotsState.NONE
    assert rc.crawl_delay("www.tarotrc.com") is None and rc.sitemaps("www.tarotrc.com") == []


# ---------------------------------------------------------------- discovery

def test_the_seeds_are_the_listing_pages_the_site_links():
    """Each category is seeded with its listing's first page in the default order and in the six orders its sort menu links: the
    pager is an ASP.NET postback a GET client cannot follow. The frames category id is the saved listing's own; the throwers' is the
    one the home page's menu links as 'Drone App Expansion', the category the TL2965 page names."""
    listing = fixture_text(FX, "product-list_multi-copter-frame_excerpt.html")
    sort_menu = listing[listing.index('<div id="sort-menu"'):listing.index("</div>", listing.index('<div id="sort-menu"'))]
    linked = {urljoin(FRAMES, h.replace("&amp;", "&")) for h in re.findall(r'href="([^"]+)"', sort_menu)}
    frame_seeds = [listing_url(CATEGORY_IDS[FRAME_TYPE], o) for o in ORDERINGS]
    assert frame_seeds[0] == FRAMES and set(frame_seeds[1:]) == linked and len(linked) == 6
    assert "javascript:__doPostBack('ctl00$MainContent$AspNetPager1','2')" in listing  # the pager: postbacks, no address to GET
    home = fixture_text(FX, "home_en_excerpt.html")
    assert f'<a href="/Product/?Lang=en&CategoryId={CATEGORY_IDS[RELEASE_TYPE]}">Drone App Expansion </a>' in home
    assert "<p><b>Category：</b>Drone App Expansion </p>" in fixture_text(FX, PAGES[TL2965])
    release_seeds = [listing_url(CATEGORY_IDS[RELEASE_TYPE], o) for o in ORDERINGS]
    assert list(SEEDS) == frame_seeds + release_seeds


def test_discovery_files_every_card_of_the_saved_listing(tmp_path):
    sess = FakeSession()
    sess.add(FRAMES, 200, fixture_bytes(FX, "product-list_multi-copter-frame_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW)  # no robots texts: no robots.txt, as on the site
    saved = TAROT.seeds
    try:
        TAROT.seeds = (FRAMES,)  # the one listing saved; the other thirteen seeds are the same page in other orders or the throwers' category
        rep = jobs.discover("tarot", rt=rt)
    finally:
        TAROT.seeds = saved
    assert rep["errors"] == [] and rep["added"] == len(NAMED) == 20 and sess.urls() == [FRAMES]
    fr = Frontier(rt.settings.frontier_dir, "tarot")
    assert set(fr.records) == {page(g) for g in NAMED} and all(r.kind == "product" and r.parent_url == FRAMES for r in fr.records.values())
    for g, (title, category, mpn) in NAMED.items():
        assert fr.records[page(g)].meta == {"title": title, "product_type": "Multi-copter Frame", "category": category, "mpn": mpn}, g
    assert sum(1 for _, c, _ in NAMED.values() if c == "frame") == 9


# ---------------------------------------------------------------- naming

def test_category_and_mpn_come_from_tarots_product_names():
    listing = fixture_text(FX, "product-list_multi-copter-frame_excerpt.html")
    entries = TAROT.index_entries(listing, FRAMES)
    assert [u for u, _ in entries] == [page(g) for g in NAMED]  # in the listing's order, each card once (its picture links the same page)
    for u, meta in entries:
        g = u.rsplit("=", 1)[1]
        assert (meta["title"], meta["category"], meta["mpn"]) == NAMED[g], g
        assert TAROT.is_product_url(u)
    # a product page names itself from its 'Product：' and 'Category：' lines
    named = {u: TAROT.name_from_page(fixture_text(FX, f), u) for u, f in PAGES.items()}
    assert {u: (n["title"], n["category"], n["mpn"], n["held"]) for u, n in named.items()} == {
        X6: ("Tarot Multi-rotor Frame/Hexarotor/X6 TL6X001", "frame", "TL6X001", None),
        T960: ("Tarot Multi-rotor Frame/Hexarotor/T960 TL960A", "frame", "TL960A", None),
        TL2965: ("Tarot Thrower/Air Thrower/Electronic Thrower/Quick Press/Large Load 20KG/Insurance Version TL2965", "release", "TL2965", None)}
    assert named[X6]["named_by"] == {"category": "Product line and the Category line together", "mpn": "Product line"}
    assert named[TL2965]["named_by"] == {"category": "Product line", "mpn": "Product line"}
    # the <title> carries the name upper-cased with the site's name after it; the stock code still comes out
    assert TAROT.mpn_of("TAROT  MULTI-ROTOR FRAME/HEXAROTOR/X6 TL6X001 - 温州飞越航空科技有限公司") == "TL6X001"
    related = visible(fixture_text(FX, PAGES[TL2965]))
    for title, mpn in RELATED_THROWERS.items():
        assert title in related  # Tarot's own names, as the saved page lists them
        assert (TAROT.category_of(None, RELEASE_TYPE, title), TAROT.mpn_of(title)) == ("release", mpn), title
        assert TAROT.category_of(None, None, title) == "release"  # the name alone says thrower
    assert PARABOLIC in related and TAROT.category_of(None, RELEASE_TYPE, PARABOLIC) is None and TAROT.mpn_of(PARABOLIC) == "TL2961-02"
    # another maker's part under Tarot's stock code (the home page's new-products strip) names no category, whatever its category
    amass = "Amass XT90E-M Gold-Plated Plug with Dust Cover/Fixed Style/Male 2 pcs TL10154"
    assert amass in visible(fixture_text(FX, "home_en_excerpt.html")) and TAROT.category_of(None, FRAME_TYPE, amass) is None
    # synthetic names: 'quick release' is a prop adapter's or a landing gear's, no payload release
    assert TAROT.category_of(None, "Motor Mount/Quick Release/Fixing Parts", "Tarot quick release CW prop adapter TL68B35") is None
    assert TAROT.category_of(None, "X-Series Parts", "Tarot X6 integrated lower frame TL6X004") is None  # a frame's spare part, outside the frames category
    assert TAROT.category_of(None, None, "Tarot Multi-rotor Frame/Hexarotor/X6 TL6X001") is None  # a frame needs the site's category
    assert TAROT.mpn_of("Tarot Multi-rotor Frame/Quadrotor/Lateral folding") is None and TAROT.mpn_of(None) is None
    assert TAROT.mpn_of(None, None, "Detail.aspx?Lang=en&Id=d85af58f-eb22-45ee-ad9e-3cbd1c6782bb") is None  # a page id is no stock code


def test_product_urls_are_the_english_pages_in_one_form():
    assert all(TAROT.is_product_url(u) for u in (X6, X6.replace("www.", "")))
    for u in (X6_ZH, FRAMES, SITE, SITE + "?Lang=en", f"{SITE}Download/Detail.aspx?Lang=en&Id=73af2a07-06a6-4ee9-a1af-902e7a203990",
              X6.replace("http://", "https://other.example/"), X6 + "#detail"):
        assert not TAROT.is_product_url(u), u
    guid = "d85af58f-eb22-45ee-ad9e-3cbd1c6782bb"
    for href in (f"/Product/Detail.aspx?Lang=en&amp;Id={guid}", f"/Product/Detail.aspx?Id={guid}&Lang=en", f"http://tarotrc.com/Product/Detail.aspx?Lang=en&Id={guid.upper()}"):
        assert product_url(href, FRAMES) == X6, href
    assert product_url(f"/Product/Detail.aspx?Lang=zh&Id={guid}") is None and product_url("/Product/Detail.aspx?Lang=en&Id=not-a-guid") is None


# ---------------------------------------------------------------- parse_specs

def test_the_x6_page_gives_every_field_a_frame_requires():
    rec = parse(X6, "frame", "TL6X001", "Tarot Multi-rotor Frame/Hexarotor/X6 TL6X001")
    assert rec.fields == {"wheelbase_mm": 960.0, "max_prop_in": 18.0, "mass_g": 2000.0, "arms": 6, "max_takeoff_mass_g": 9000.0}
    assert set(REQUIRED_FIELDS[Category.FRAME]) <= set(rec.fields) and is_held(rec) is None
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {"arms": Derivation.COMPUTED}
    assert (rec.brand, rec.mpn, rec.source.publisher, rec.source.publisher_class) == ("Tarot", "TL6X001", "Tarot", PublisherClass.MANUFACTURER)
    assert "mass_g 2000 from 'Net weight: 2.0KG', read in its printed unit" in rec.notes
    assert "arms 6 from the product name 'Tarot Multi-rotor Frame/Hexarotor/X6 TL6X001' ('Hexarotor': 6 rotors, one to an arm)" in rec.notes
    assert "max_takeoff_mass_g 9000 from 'Max takeoff weight: 9 KG.'" in rec.notes
    # the accessory list above the specifications names another part's propeller under the same key: never read as this frame's
    assert "Rotor specifications: Tarot T-series 1855 higher carbon CW/CCW TL2848" in text_lines(detail_html(fixture_text(FX, PAGES[X6])))
    # what the frame schema has no field for stays unmapped, the power figure the normaliser would file as max_power_w among them
    assert {"Single arm length": "392MM", "Landing gear headroom": "395MM", "Maximum power consumption": "4000W", "Full weight": "2.7KG"}.items() <= rec.unmapped.items()
    assert "kept raw: 'Maximum power consumption' reads as max_power_w, which a frame does not carry" in rec.notes  # the engine's typing keeps it raw
    frame = parse_component(rec.to_component_dict())
    assert isinstance(frame, Frame) and frame.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([frame]).errors(frame.id) == []


def test_the_t960_page_is_held_with_its_contradiction():
    """The T960 page prints no rotor or propeller size among its specifications (the related list names two propellers it is sold
    beside) and a motor-to-motor distance of 9600MM beside a frame diameter of 1000MM: no figure of the two is filed and the record is
    held. Its weight (1050G) and the rotor count of its name (Hexarotor) are read."""
    lines = spec_lines(text_lines(detail_html(fixture_text(FX, PAGES[T960]))))
    assert lines[:4] == ["Weight : 1050G", "Tube diameter : 25MM", "Distance from motor to motor : 9600MM", "Frame diameter : 1000MM"]
    assert not any(re.search(r"rotor|propeller|prop\b|inch", line, re.I) for line in lines)
    rec = parse(T960, "frame", "TL960A", "Tarot Multi-rotor Frame/Hexarotor/T960 TL960A")
    assert rec.fields == {"mass_g": 1050.0, "arms": 6} and rec.unmapped["Distance from motor to motor"] == "9600MM"
    assert is_held(rec) == ("the page prints no max_prop_in, which the frame schema requires; its motor-to-motor distance 'Distance from motor to motor: 9600MM' "
                            "exceeds its 'Frame diameter: 1000MM'; the page contradicts itself and neither figure is filed")


def test_the_tl2965_page_gives_the_load_and_mass_a_release_requires():
    rec = parse(TL2965, "release", "TL2965", "Tarot Thrower/Air Thrower/Electronic Thrower/Quick Press/Large Load 20KG/Insurance Version TL2965")
    assert rec.fields == {"mass_g": 103.0, "rated_load_kg": 20.0} and is_held(rec) is None and set(REQUIRED_FIELDS[Category.RELEASE]) <= set(rec.fields)
    assert rec.field_derivation == {} and rec.derivation == Derivation.PARSED_HTML
    assert ("rated_load_kg 20 from the product name 'Tarot Thrower/Air Thrower/Electronic Thrower/Quick Press/Large Load 20KG/Insurance Version TL2965' "
            "('Large Load 20KG')") in rec.notes
    # the parameters are read under their heading only; the operating voltage the normaliser reads as a cell count is no release field
    assert {"Operating Voltage": "DC5-12V", "Product Size": "82*51*18mm", "Control Method": "PWM", "Mounting Position": "11mm * 75mm (M3 * 10-4)"}.items() <= rec.unmapped.items()
    assert not {"cells_min", "cells_max", "mount_mm"} & set(rec.fields)
    release = parse_component(rec.to_component_dict())
    assert isinstance(release, Release) and release.is_sourced({rec.source.id: PublisherClass.MANUFACTURER})


def test_a_thrower_of_several_stages_is_held():
    """Synthetic: the saved TL2965 page with its 'Product：' line replaced by the name of a four-stage thrower the same page lists as a
    related product. Its 80KG may be the four stages together and no load per release is printed, so nothing is filed for the load."""
    four = "Tarot Thrower/433mhz Remote Control/Large Load 80KG/Quick Press/4-Stage TL6103"
    body = fixture_text(FX, PAGES[TL2965]).replace(
        "<p><b>Product：</b>Tarot Thrower/Air Thrower/Electronic Thrower/Quick Press/Large Load 20KG/Insurance Version TL2965 </p>", f"<p><b>Product：</b>{four} </p>")
    rec = parse(TL2965, "release", "TL6103", four, body.encode("utf-8"))
    assert "rated_load_kg" not in rec.fields and rec.fields["mass_g"] == 103.0
    assert is_held(rec) == (f"the product name '{four}' names several stages or throws ('4-Stage'): its load figure may be their sum, and no load per release is printed")


def test_the_normaliser_knows_tarots_frame_keys_on_frames_only():
    """The three synonyms this package adds: two names of the wheelbase and the rotor size a frame is specified for, each on a frame
    only; on a motor page 'Rotor specifications' (the propeller the motor is sold for) names no field of a frame's."""
    for key, field in (("Symmetric motor axis distance", "wheelbase_mm"), ("Distance from motor to motor", "wheelbase_mm"), ("Rotor specifications", "max_prop_in")):
        assert canonical_key(key, "frame") == field and canonical_key(key + ":", "frame") == field
        assert canonical_key(key, "motor") is None and canonical_key(key) is None and canonical_key(key, "release") is None


def test_figures_are_read_in_their_printed_units_or_not_at_all():
    """Synthetic edits of the saved X6 page, one at a time: a weight is read in its printed unit and two weights that differ hold the
    record; a wheelbase without mm, or a rotor size that is a propeller code rather than inches, is not filed, and the record is held."""
    assert (mass_figure("2.0KG"), mass_figure("1050G"), mass_figure("103g"), grams_of("9 KG."), grams_of("n/a"), grams_of("2.0")) == (
        (2000.0, "kg"), (1050.0, "g"), (103.0, "g"), 9000.0, None, None)
    body = fixture_text(FX, PAGES[X6])

    def edited(old: str, new: str):
        assert body.count(old) == 1, old
        return parse(X6, "frame", "TL6X001", None, body.replace(old, new).encode("utf-8"))

    two = edited("Net weight: 2.0KG<br />", "Net weight: 2.0KG<br />Weight: 1950G<br />")
    assert "mass_g" not in two.fields and is_held(two) == "the page prints different weights: 'Net weight: 2.0KG', 'Weight: 1950G'"
    code = edited("Rotor specifications: 18 inch<br />", "Rotor specifications: 1855<br />")
    assert "max_prop_in" not in code.fields and code.unmapped["Rotor specifications"] == "1855"
    assert is_held(code) == "max_prop_in not filed: 'Rotor specifications: 1855' states no single figure in inches"
    bare = edited("Symmetric motor axis distance: 960MM<br />", "Symmetric motor axis distance: 960<br />")
    assert "wheelbase_mm" not in bare.fields and is_held(bare) == "wheelbase_mm not filed: 'Symmetric motor axis distance: 960' states no single figure in mm"


def test_a_page_without_the_description_block_is_held():
    body = fixture_text(FX, PAGES[X6])
    start = body.index('<div id="detail">')
    rec = parse(X6, "frame", "TL6X001", None, (body[:start] + "</td>").encode("utf-8"))  # synthetic: the page cut before its description block
    assert rec.fields == {} and is_held(rec) == "the page carries no description block (div#detail), where Tarot prints a product's specification lines"


def test_the_x6s_chinese_page_states_the_same_figures():
    """The X6's Chinese page prints the four figures the English page gives: the symmetric motor axis distance, the
    rotor size, the net weight, and six rotors in its name (六轴, six axes)."""
    zh = fixture_text(FX, "product_tl6x001_zh_excerpt.html")
    lines = text_lines(detail_html(zh))
    block = lines[lines.index("产品规格："):lines.index("相关配件参考编号：")]
    assert {"对称电机轴距：960MM", "旋翼规格：18寸", "净重：2.0KG"} <= set(block) and "<p><b>产品名称：</b>Tarot 多旋翼无人机飞行器/六轴/X6 TL6X001 </p>" in zh
    en = parse(X6, "frame", "TL6X001")
    assert (en.fields["wheelbase_mm"], en.fields["max_prop_in"], en.fields["mass_g"], en.fields["arms"]) == (960.0, 18.0, 2000.0, 6)


# ---------------------------------------------------------------- the spec refresh, end to end on the saved pages

def test_refresh_names_parses_and_holds_on_the_saved_pages(tmp_path):
    sess = FakeSession()
    for u, f in PAGES.items():
        sess.add(u, 200, fixture_bytes(FX, f))
    rt = make_runtime(tmp_path, sess, NOW)
    fr = Frontier(rt.settings.frontier_dir, "tarot")
    for u in PAGES:
        fr.add(u, "product", meta={})  # nothing named them yet: each page names itself
    fr.save()
    out = jobs.refresh_specs("tarot", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["named_from_page"], out["errors"]) == (3, 3, 2, 3, [])
    assert [h["url"] for h in out["held"]] == [T960] and "9600MM" in out["held"][0]["why"] and sorted(sess.urls()) == sorted(PAGES)
    sources, comps = read_candidates(out["candidates_file"])
    by_mpn = {c["mpn"]: c for c in comps}
    assert set(by_mpn) == {"TL6X001", "TL2965"} and {c["brand"] for c in comps} == {"Tarot"}
    x6 = by_mpn["TL6X001"]
    assert (x6["category"], x6["arms"], x6["wheelbase_mm"], x6["max_prop_in"], x6["mass_g"]) == ("frame", 6, 960.0, 18.0, 2000.0)
    assert x6["provenance"]["arms"]["derivation"] == "computed" and x6["provenance"]["mass_g"]["derivation"] == "parsed_html" and x6["datasheet_url"] == X6
    assert x6["notes"].startswith("Named from the page: category frame from the Product line and the Category line together, MPN TL6X001 from the Product line")
    src = next(s for s in sources if s.url == X6)
    assert (src.terms, src.robots, src.access, src.cost, src.licence, src.publisher) == (Terms.SILENT, RobotsState.NONE, AccessRoute.HTTP, CostClass.FREE, Licence.UNKNOWN, "Tarot")
    assert (by_mpn["TL2965"]["category"], by_mpn["TL2965"]["rated_load_kg"], by_mpn["TL2965"]["mass_g"]) == ("release", 20.0, 103.0)


# ---------------------------------------------------------------- provenance of the fixtures

@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """On the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name; its row in index.jsonl
    gives the URL, the status and the time of the read, and says no redirect was followed), and each fixture is passages of it, each
    once and in page order."""
    index = {r["sha256"]: r for r in reversed(list(map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row
    for name, (sha, url, status, when) in CAPTURES_READ.items():
        raw = (CAPTURES / f"{sha}.html").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == sha
        row = index[sha]
        assert (row["url"], row["status"], row["fetched_at"], row["headers"]["x-final-url"]) == (url, status, when, url), name
        pieces = fixture_bytes(FX, name).rstrip(b"\n").split(OMITTED.encode())
        assert all(raw.count(p) == 1 for p in pieces), name
        assert [raw.index(p) for p in pieces] == sorted(raw.index(p) for p in pieces), name
