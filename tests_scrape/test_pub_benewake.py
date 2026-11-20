"""Benewake (en.benewake.com), package pub-benewake: the register row and the evidence behind it (terms silent: none published, the
footer's 'Privacy Terms' is a privacy policy; licence unknown: none published; robots allow everything), discovery from the saved
product menu, category and MPN naming from the menu card's family and title, and `parse_specs` on four saved product pages: TF-Luna,
TFmini-S, TF02-Pro and TF03 each give a rangefinder's kind, mass, dimensions, interface (the printed list as it stands) and power
from the page's own menu card, and nothing from the other cards, the JSON-LD or the page body. TF-Luna and TFmini-S also file the
card's range; TF02-Pro's is withheld (its page states the figure at 90 % reflectivity) and so is TF03's (its page names the variants
TF03-100 and TF03-180, which one printed Range does not describe each of). Eight GETs on 2026-11-09 (UTC), plain requests with the
Rotorforge user agent at least eighteen seconds apart, each body saved verbatim under catalog_data/raw/en.benewake.com
(tests_scrape/fixtures/README.md lists the excerpts). TF02-Pro-W's page, saved by the acquisition run the same day, prints its weight
as a span ('90 ~ 92 g'), which the adapter files at its upper end. The inputs edited inside a test are labelled synthetic. No test opens the
network (the conftest blocks sockets) or starts a browser."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Category, Sensor, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.manufacturers.benewake import (
    BENEWAKE,
    menu_cards,
    model_variants,
    own_card,
    page_text,
    power_of,
    range_condition,
    range_of,
    weight_of,
)
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
READ = date(2026, 11, 9)
FX = "en.benewake.com"
SITE = "https://en.benewake.com"
INDEX = f"{SITE}/IndustrialProduct/index.html"
LUNA, MINIS, TF02PRO, TF03 = (f"{SITE}/{p}/index.html" for p in ("TFLuna", "TFminiS", "TF02Pro", "TF03"))
TF02PROW = f"{SITE}/TF02ProW/index.html"
SPAN_PAGE = "TF02ProW_index_excerpt.html"  # the acquisition run's capture of TF02-Pro-W, whose card prints its weight as a span
PAGES = {LUNA: "TFLuna_index_excerpt.html", MINIS: "TFminiS_index_excerpt.html", TF02PRO: "TF02Pro_index_excerpt.html", TF03: "TF03_index_excerpt.html"}
LISTING = "IndustrialProduct_index_excerpt.html"
PRIVACY = "Privacyclause_index_excerpt.html"
OMITTED = "\n<!-- [passage omitted] -->\n"
SINGLE_POINT = '<div class="pro1_tit"><a href="javascript:;" id="tz64">Single-point..</a></div>'

# every card of the saved product menu, page -> (category, MPN), named by hand from the card's family heading and title
NAMED: dict[str, tuple[str | None, str]] = {
    f"{SITE}/tfuw500-underwater-lidar": ("sensor", "TF-UW500"),
    f"{SITE}/tf-nova": ("sensor", "TF-NOVA"),
    LUNA: ("sensor", "TF-Luna"),
    MINIS: ("sensor", "TFmini-S"),
    f"{SITE}/TFminiPlus/index.html": ("sensor", "TFmini Plus"),
    f"{SITE}/TFminii/index.html": ("sensor", "TFmini-i"),
    f"{SITE}/TFS20L/index.html": ("sensor", "TFS20-L"),
    TF02PRO: ("sensor", "TF02-Pro"),
    f"{SITE}/TF02i/index.html": ("sensor", "TF02-i"),
    TF02PROW: ("sensor", "TF02-Pro-W"),
    f"{SITE}/TFA170L/index.html": ("sensor", "TFA170-L"),
    TF03: ("sensor", "TF03"),
    f"{SITE}/TFA300/index.html": ("sensor", "TFA300 Series"),
    f"{SITE}/TF350/index.html": ("sensor", "TF350"),
    f"{SITE}/tfa1200-kilometer-level-lidar": ("sensor", "TFA1200-L"),
    f"{SITE}/tfa1500-kilometer-level-lidar": ("sensor", "TFA1500-L"),
    # the 2D and 3D scanning LiDARs: no sensor kind a build uses, so no part (held at naming)
    f"{SITE}/NOVA20/index.html": (None, "NOVA20 LiDAR"),
    f"{SITE}/VLSH5/index.html": (None, "VLS-H5"),
    f"{SITE}/tr-serise": (None, "TR Serise"),
    f"{SITE}/SR18/index.html": (None, "SR18"),
    f"{SITE}/LR10series-shortrange-LiDAR": (None, "LR10 series"),
    f"{SITE}/AD2-S-X3": (None, "AD2-S-X3"),
    f"{SITE}/hornx2pro/index.html": (None, "Horn-X2 Pro"),
    f"{SITE}/hornrt/index.html": (None, "Horn-RT"),
}

# what each saved page's own card gives, field by field (TF02-Pro and TF03 file no range: RANGE_NOTE says why)
EXPECTED: dict[str, dict] = {
    LUNA: {"dims": {"l_mm": 35.0, "w_mm": 21.25, "h_mm": 13.5}, "mass_g": 5.0, "kind": "rangefinder", "range_m": 8.0, "interface": "UART, I/O, I²C", "power_w": 0.35},
    MINIS: {"dims": {"l_mm": 42.0, "w_mm": 15.0, "h_mm": 16.0}, "mass_g": 5.0, "kind": "rangefinder", "range_m": 12.0, "interface": "UART, I/O, I²C", "power_w": 0.7},
    TF02PRO: {"dims": {"l_mm": 69.0, "w_mm": 41.5, "h_mm": 26.0}, "mass_g": 50.0, "kind": "rangefinder", "interface": "UART, I/O, I²C", "power_w": 1.0},
    TF03: {"dims": {"l_mm": 44.0, "w_mm": 43.0, "h_mm": 32.0}, "mass_g": 86.0, "kind": "rangefinder", "interface": "UART, CAN, RS-232, RS-485", "power_w": 1.0},
}
# the card rows behind each record, as printed (the notes quote them)
PRINTED = {
    LUNA: {"Range": "0.2 ~ 8 m", "Power Consumption": "≤ 0.35 W", "Weight": "< 5 g"},
    MINIS: {"Range": "0.1 ~ 12 m", "Power Consumption": "≤ 0.7 W", "Weight": "5 ± 0.3 g"},
    TF02PRO: {"Range": "0.1 ~ 40 m", "Power Consumption": "≤ 1 W", "Weight": "50 g"},
    TF03: {"Range": "0.1 ~ 180 m", "Power Consumption": "≤ 1 W", "Weight": "86 ± 3 g"},
}
# each record's range note: the card's figure filed when no condition follows it on the page, else withheld with the reason
RANGE_NOTE = {
    LUNA: "range_m 8 from 'Range: 0.2 ~ 8 m' (the far end of the printed span; no condition follows it on the page)",
    MINIS: "range_m 12 from 'Range: 0.1 ~ 12 m' (the far end of the printed span; no condition follows it on the page)",
    TF02PRO: "range_m not read: the page states 'Range: 0.1 ~ 40 m' under a condition, '0.1 ~ 40 m @ 90% reflectivity'; a range under a condition is not filed",
    TF03: ("range_m not read: the card prints one Range, '0.1 ~ 180 m', for the variants TF03-100 and TF03-180, so the figure is not stated for each "
           "part the MPN 'TF03' covers"),
}
VARIANTS_NOTE = ("the page names 'TF03' in variants, 'TF03-100/180' (TF03-100, TF03-180): the MPN 'TF03' covers each of them, and the card prints its "
                 "figures once for the model")


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=READ, content_type="text/html; charset=utf-8", sha256="0" * 64, path="/tmp/benewake.html")


def page(url: str) -> str:
    return fixture_text(FX, PAGES[url])


def parse(url: str, html: str | None = None, mpn: str | None = None, at: str | None = None):
    return BENEWAKE.parse_specs(capture(at or url), (html if html is not None else page(url)).encode("utf-8"), "sensor", mpn or NAMED[url][1], NAMED[url][1])


def card_block(html: str, href: str) -> str:
    """One card's markup in a saved page (synthetic edits are made inside it only)."""
    start = html.index(f'<div class="pro2_ci">\n<a href="{href}" ')
    depth = 0
    for m in re.finditer(r"<div\b|</div>", html[start:]):
        depth += 1 if m.group(0) == "<div" else -1
        if depth == 0:
            return html[start: start + m.end()]
    raise AssertionError(href)


def edit_card(html: str, href: str, old: str, new: str) -> str:
    block = card_block(html, href)
    assert block.count(old) == 1, old
    return html.replace(block, block.replace(old, new))


def runtime(tmp_path, sess):
    return make_runtime(tmp_path, sess, NOW, robots_texts={FX: fixture_text(FX, "robots.txt")})


# ---------------------------------------------------------------- the register row and its evidence

def test_benewake_is_a_built_http_adapter_with_its_register_row():
    a = BENEWAKE
    assert REGISTRY["benewake"] is a and a in adapters(kind="manufacturer", status="built")
    assert (a.publisher, a.brand, a.kind, a.platform, a.route, a.licence, a.publisher_class) == (
        "Benewake", "Benewake", "manufacturer", "custom", AccessRoute.HTTP, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    assert a.hosts == ("en.benewake.com",) and a.file_hosts == () and a.seeds == (INDEX,) and a.note and a.describe()["status"] == "built"
    assert a in adapters_for_host("en.benewake.com") and adapter_for_url(LUNA, kind="manufacturer") is a
    assert adapters_for_host("www.benewake.com") == []  # the Chinese site is no host of this adapter and has no row
    reg = Register()
    rule = reg.check(LUNA)  # the register permits the product pages and the index
    assert reg.check(INDEX).host == "en.benewake.com" and reg.cost_flag(INDEX) is None
    assert (rule.publisher, rule.publisher_class, rule.terms, rule.robots, rule.access, rule.licence, rule.cost, rule.read_on, rule.override) == (
        "Benewake (Beijing) Co., Ltd.", "manufacturer", Terms.SILENT, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, CostClass.FREE, "2026-11-09", None)
    assert reg.rule_for_host("www.benewake.com") is None and reg.rule_for_host("benewake.com") is None
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("en.benewake.com") == 1
    # the registry consistency rule for this adapter (tests_scrape/test_adapters.py checks every built adapter the same way)
    for host in a.hosts + a.file_hosts:
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")


def test_the_saved_robots_txt_allows_every_page_the_adapter_reads():
    """The row says robots 'allowed': the saved file, whole and verbatim (CR LF line ends), gives every agent an empty Disallow, sets
    no crawl delay and names the sitemap; so the three reads behind the row, the index and every product page are allowed."""
    raw = fixture_bytes(FX, "robots.txt")
    assert raw == b"User-agent: *\r\nDisallow:  \r\n\r\nSitemap: https://en.benewake.com/sitemap.xml" and len(raw) == 74
    text = fixture_text(FX, "robots.txt")
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    rc.load_text(FX, text)
    for u in (f"{SITE}/", f"{SITE}/Privacyclause/index.html", f"{SITE}/robots.txt", INDEX, *NAMED, f"{SITE}/sitemap.xml", f"{SITE}/DataDownload/index.aspx?pid=20&lcid=21"):
        assert rc.allowed(u), u
    assert rc.sitemaps(FX) == [f"{SITE}/sitemap.xml"] and rc.crawl_delay(FX) is None
    assert rc.verdict(LUNA).value == "allowed" == Register().rule_for_host(FX).robots.value


def test_the_saved_privacy_terms_carry_the_rows_terms_and_licence_claims():
    """No terms of use: the footer's legal links are the site map, the privacy policy and the warranty terms; the privacy policy is
    about personal information; the footer's rights line grants nothing. Every quote of the register note is on the saved page."""
    markup = fixture_text(FX, PRIVACY)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", markup.replace("&#39;", "'")))
    note = Register().rule_for_host(FX).note
    footer = markup[markup.index('<div class="link_list">'):markup.index('<div class="desc">')]
    assert re.findall(r"<a href='([^']+)'>([^<]+)</a>", footer) == [
        ("/SiteMap/index.html", "Website map"), ("/Privacyclause/index.html", "Privacy Terms"), ("/Warrantyterms/index.html", "Warranty terms")]
    for quote in ("'Website map' (/SiteMap/index.html)", "'Privacy Terms' (/Privacyclause/index.html)", "'Warranty terms' (/Warrantyterms/index.html, not read)"):
        assert quote in note, quote
    for quote in ("Privacy Policy of Benewake", "Last updated: Day Month 2022",
                  "This Policy applies to the products/services we provide to you through Benewake APP, WeChat Mini Program, WeChat Official Account, official website, etc.",
                  "Benewake (Beijing) Co., Ltd. All Rights Reserved."):
        assert quote in note and quote in text, quote
    assert '<link rel="canonical" href="https://en.benewake.com/Privacyclause/index.html" />' in markup
    assert BENEWAKE.extra["privacy_terms"] == f"{SITE}/Privacyclause/index.html"
    assert not re.search(r"licen[cs]e|terms of (?:use|service)|crawl|scrap|spider|robot|data mining", text, re.I)  # nothing granted, nothing forbidden
    assert "so the licence is unknown" in note and "Silent: read at the robots pacing" in note


# ---------------------------------------------------------------- discovery and naming

def test_discovery_files_every_card_of_the_saved_product_menu(tmp_path):
    sess = FakeSession()
    sess.add(INDEX, 200, fixture_bytes(FX, LISTING))
    rt = runtime(tmp_path, sess)
    rep = jobs.discover("benewake", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(NAMED) == 24 and sess.urls() == [INDEX]  # one request: the menu lists every product
    fr = Frontier(rt.settings.frontier_dir, "benewake")
    assert set(fr.records) == set(NAMED) and all(r.kind == "product" and r.parent_url == INDEX for r in fr.records.values())
    assert fr.records[LUNA].meta == {"title": "TF-Luna", "product_type": "Single-point..", "group": "Short Distance Series Product Model", "category": "sensor", "mpn": "TF-Luna"}
    assert {u: (r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == NAMED
    assert sum(1 for c, _ in NAMED.values() if c == "sensor") == 16  # the single-point LiDARs; the eight 2D and 3D scanners are held
    # the product grid is a client-side template filled by a POST, which discovery never makes: the menu in the server's HTML lists the products
    listing = fixture_text(FX, LISTING)
    assert "{{item.Title}}" in listing and "$.post('/Ajax/AjaxData.ashx',{action:\"GetListByColumnId\"" in listing


def test_category_comes_from_the_menu_family_and_the_mpn_from_the_card_title():
    cards = menu_cards(fixture_text(FX, LISTING), INDEX)
    assert len(cards) == 24 and {c.url for c in cards} == set(NAMED)
    assert {c.family for c in cards} == {"Single-point..", "2D Series..", "3D Series.."}
    for c in cards:
        assert (BENEWAKE.category_of(c.url, c.family, c.name), BENEWAKE.mpn_of(c.name)) == NAMED[c.url], c.url
        assert [label for label, _ in c.rows] == ["Dimensions (L*W*H)", "Interface", "Protection Level", "Range", "Frame Rate", "Power Consumption", "Weight"]
    # neither a URL nor a title states the family: alone they name no category
    for url, (_, mpn) in NAMED.items():
        assert BENEWAKE.category_of(url) is None and BENEWAKE.category_of(url, None, mpn) is None
    # the URL does not spell the model, and the pages carry no SKU: neither names an MPN
    for url in (LUNA, MINIS, f"{SITE}/tf-nova", "index.html", "TFLuna"):
        assert BENEWAKE.mpn_of(None, None, url) is None and BENEWAKE.mpn_of(None, url, url) is None
    # page titles, JSON-LD names and headings are no card titles
    for title in ("TF-Luna LiDAR, Low Cost Distance Sensor - Benewake", "Benewake TFmini-S Micro Lidar | Original Brand Manufacturer",
                  "TF02-Pro LiDAR, 40m IP65 LiDAR - Benewake", "TF03 IP67 Long Range LiDAR Sensor", "TF03-100/180", "TFmini-S 12 m LiDAR Ranging Module"):
        assert BENEWAKE.mpn_of(title) is None, title
    assert BENEWAKE.mpn_of("  TFmini   Plus ") == "TFmini Plus"
    # product pages have two URL shapes, which section pages share; discovery files a URL only because a menu card links it
    for url in (*NAMED, f"{SITE}/TFLuna/"):
        assert BENEWAKE.is_product_url(url), url
    for url in ("https://www.benewake.com/TFLuna/index.html", f"{SITE}/ApplicationCases/info_itemid_884.html", f"{SITE}/ContactUs/index.aspx", f"{SITE}/",
                "https://other.example/TFLuna/index.html"):
        assert not BENEWAKE.is_product_url(url), url
    assert BENEWAKE.is_product_url(f"{SITE}/About/index.html")  # the shape alone cannot tell: the menu decides


def test_each_saved_product_page_names_itself_from_its_own_menu_card():
    for url in PAGES:
        category, mpn = NAMED[url]
        got = BENEWAKE.name_from_page(page(url), url)
        assert got == {"title": mpn, "category": category, "mpn": mpn, "held": None,
                       "named_by": {"category": "product menu card's family heading 'Single-point..'", "mpn": f"product menu card's title {mpn!r}"}}, url
    # synthetic: the same TF-Luna page with its card's family heading edited is a 2D scanner's page, which names no part
    html = page(LUNA).replace(SINGLE_POINT, SINGLE_POINT.replace("Single-point..", "2D Series.."))
    got = BENEWAKE.name_from_page(html, LUNA)
    assert got["category"] is None and got["held"].startswith("the page's own menu card sits under '2D Series..', a family that names no part")


# ---------------------------------------------------------------- parse_specs on the four saved product pages

@pytest.mark.parametrize("url", list(PAGES))
def test_parse_specs_reads_each_rangefinders_own_card(url):
    _, mpn = NAMED[url]
    rec = parse(url)
    assert rec.fields == EXPECTED[url] and is_held(rec) is None
    assert set(REQUIRED_FIELDS[Category.SENSOR]) <= set(rec.fields)  # kind and mass_g: the sourced gate's fields
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {"kind": Derivation.COMPUTED}
    assert (rec.brand, rec.mpn, rec.name, rec.category, rec.source.publisher, rec.source.url) == ("Benewake", mpn, f"Benewake {mpn}", "sensor", "Benewake", url)
    printed = PRINTED[url]
    withheld = "range_m" not in EXPECTED[url]
    # the rows no schema field takes stay unmapped and travel in the notes, and so does a Range that is not filed
    assert set(rec.unmapped) == {"Protection Level", "Frame Rate", *(["Range"] if withheld else [])} and rec.unmapped.get("Range", printed["Range"]) == printed["Range"]
    span = re.match(r"[\d.]+ ~ ([\d.]+) m$", printed["Range"])
    assert span and (withheld or float(span.group(1)) == rec.fields["range_m"])
    weight_note = {"< 5 g": "mass_g 5 from 'Weight: < 5 g' (an upper bound)", "5 ± 0.3 g": "mass_g 5 from 'Weight: 5 ± 0.3 g' (the nominal figure)",
                   "86 ± 3 g": "mass_g 86 from 'Weight: 86 ± 3 g' (the nominal figure)", "50 g": None}[printed["Weight"]]
    assert rec.notes == [
        f"read from the page's own product menu card {mpn!r} (Single-point.. / {menu_group(url)}); the page body's figures are not read",
        *([VARIANTS_NOTE] if url == TF03 else []),
        "kind 'rangefinder' from the menu family 'Single-point..' (a single-point LiDAR measures the distance along one beam)",
        RANGE_NOTE[url],
        f"interface '{rec.fields['interface']}' from 'Interface: {rec.fields['interface']}', the interfaces as printed",
        f"power_w {rec.fields['power_w']:g} from 'Power Consumption: {printed['Power Consumption']}' (an upper bound)",
        *([weight_note] if weight_note else []),
    ]
    # every field carries provenance; the record is a sourced sensor the schema and the validator accept
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields) and all(p["source_id"] == rec.source.id and p["retrieved_at"] == "2026-11-09" for p in d["provenance"].values())
    assert {f: p["derivation"] for f, p in d["provenance"].items()} == {f: ("computed" if f == "kind" else "parsed_html") for f in rec.fields}
    assert d["datasheet_url"] == url and rec.source.title
    sensor = parse_component(d)
    assert isinstance(sensor, Sensor) and (sensor.kind, sensor.range_m, sensor.interface, sensor.power_w, sensor.mass_g) == (
        "rangefinder", EXPECTED[url].get("range_m"), EXPECTED[url]["interface"], EXPECTED[url]["power_w"], EXPECTED[url]["mass_g"])
    assert sensor.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([sensor]).errors(sensor.id) == []


def menu_group(url: str) -> str:
    card = own_card(page(url), url)
    assert not isinstance(card, str)
    return card.group or ""


def test_other_cards_the_json_ld_and_the_page_body_never_give_a_value():
    """Each saved page carries another product's card beside its own, and some carry figures of their own outside the card; the
    record takes its values from the page's own card only (the page's text can only withhold a range, as the next two tests show)."""
    luna = page(LUNA)
    nova = next(c for c in menu_cards(luna, LUNA) if c.name == "TF-NOVA")
    assert dict(nova.rows)["Range"] == "14 m" and dict(nova.rows)["Power Consumption"] == "TBD"  # the card before TF-Luna's
    assert "≤ 5 g" in luna and "≤ 0.35 W" in luna  # the body's unlabelled figures (the record quotes the card's '< 5 g' instead)
    tf03 = page(TF03)
    custom = "There is also a custom version without an outer shell that is lighter (10 g) and smaller (31.0 mm × 30.2 mm × 19.2 mm)."
    assert custom in tf03  # another variant's figures in the body, which are also the TFA170-L card's
    tfa170 = dict(next(c for c in menu_cards(tf03, TF03) if c.name == "TFA170-L").rows)
    assert (tfa170["Weight"], tfa170["Dimensions (L*W*H)"]) == ("~ 10 g", "31.0 mm × 30.2 mm × 19.2 mm")
    rec = parse(TF03)
    assert rec.fields["mass_g"] == 86.0 and rec.fields["dims"] == {"l_mm": 44.0, "w_mm": 43.0, "h_mm": 32.0} and rec.mpn == "TF03"
    # TFmini-S: the JSON-LD block is not valid JSON and its 'weight' says 11 GRM beside its own 'Weight' of '5 g'; the card says '5 ± 0.3 g'
    minis = page(MINIS)
    ld = minis[minis.index('<script type="application/ld+json">') + len('<script type="application/ld+json">'):minis.index("</script>")]
    with pytest.raises(json.JSONDecodeError):
        json.loads(ld)
    assert '"value": "11",\n        "unitCode": "GRM"' in ld and '"name": "Weight",\n          "value": "5 g"' in ld
    assert parse(MINIS).fields["mass_g"] == 5.0
    # the page's text the range checks read holds neither the menu's cards nor the JSON-LD
    for url in PAGES:
        text = page_text(page(url))
        assert "Learn More" not in text and "Add to Comparison" not in text and "Dimensions (L*W*H)" not in text and "@context" not in text and "GRM" not in text, url
    assert "TF03-100/180 180 m" in page_text(tf03) and "TF-Luna 8 m Low Cost LiDAR Distance Sensor" in page_text(luna)


def test_a_range_its_page_states_under_a_condition_is_not_filed():
    """TF02-Pro: the card prints 'Range: 0.1 ~ 40 m' with no condition, and the same page's body states that figure as '0.1 ~ 40 m @
    90% reflectivity', a best case. The schema's single range cannot carry the condition and the engine turns the range into the
    flow-navigation ceiling and RNGFND1_MAX, so the range is withheld with the passage quoted, as the menu's '30 m @10%' is; the
    record's other values are the card's. A filed range's note says that no condition follows the figure on the page."""
    tf02 = page(TF02PRO)
    card = own_card(tf02, TF02PRO)
    assert not isinstance(card, str) and dict(card.rows)["Range"] == "0.1 ~ 40 m"
    assert "renowned for its exceptional range of 0.1 ~ 40 m @ 90% reflectivity. With an impressive blind zone of just 10 cm" in tf02
    assert range_condition(page_text(tf02), "0.1 ~ 40 m") == "0.1 ~ 40 m @ 90% reflectivity"
    rec = parse(TF02PRO)
    assert "range_m" not in rec.fields and rec.unmapped["Range"] == "0.1 ~ 40 m" and RANGE_NOTE[TF02PRO] in rec.notes
    assert parse_component(rec.to_component_dict()).range_m is None and rec.fields["mass_g"] == 50.0
    assert range_of("30 m @10%") is None  # the menu's own conditioned figure (SR18): the TF02-Pro passage is treated the same way
    # the other pages state their range under no condition: TF-Luna's body says '0.2 ~ 8 m,', and its '@' belongs to the accuracy figure
    assert "It offers a range of 0.2 ~ 8 m, an impressive resolution of 1 cm, and ± 6 cm @ (0.2 ~ 3 m) accuracy" in page(LUNA)
    for url in (LUNA, MINIS, TF03):
        assert range_condition(page_text(page(url)), PRINTED[url]["Range"]) is None, url
    # synthetic: TF-Luna's body sentence edited to state its range under a condition, '@' or bracketed, withholds the range
    luna = page(LUNA)
    sentence = "It offers a range of 0.2 ~ 8 m, an impressive"
    for edited, quoted in (("It offers a range of 0.2 ~ 8 m @ 90% reflectivity, an impressive", "0.2 ~ 8 m @ 90% reflectivity"),
                           ("It offers a range of 0.2 ~ 8 m (90% reflectivity), an impressive", "0.2 ~ 8 m (90% reflectivity)"),
                           ("It offers a range of 8 m@90%. An impressive", "8 m@90%")):
        rec = parse(LUNA, luna.replace(sentence, edited))
        assert "range_m" not in rec.fields and rec.unmapped["Range"] == "0.2 ~ 8 m", edited
        assert f"range_m not read: the page states 'Range: 0.2 ~ 8 m' under a condition, '{quoted}'; a range under a condition is not filed" in rec.notes
    # synthetic: the same condition printed in the TF-NOVA card beside TF-Luna's is a menu row, not the page's text: TF-Luna's range stands
    rec = parse(LUNA, edit_card(luna, "/tf-nova", "<span>14 m</span>", "<span>0.2 ~ 8 m @ 90%</span>"))
    assert rec.fields["range_m"] == 8.0 and RANGE_NOTE[LUNA] in rec.notes


def test_a_card_for_a_model_its_page_names_in_variants_files_no_range():
    """TF03: the card is titled 'TF03' and prints 'Range: 0.1 ~ 180 m', while the page's heading is 'TF03-100/180', its JSON-LD
    describes 'TF03-100/180' as 'featuring up to 180 m operating range' under the SKU 'TF03', and its 'Buy now' button links a TF03-100
    listing. The MPN 'TF03' covers a TF03-100 as well as a TF03-180, so the one printed Range is not filed for it; the record says so,
    and keeps what the card prints once for the model (mass, size, interfaces, power)."""
    tf03 = page(TF03)
    assert '<div class="tit">TF03-100/180</div>' in tf03 and '"sku": "TF03"' in tf03
    assert '"description": "TF03-100/180 is a high-performance, long-range LiDAR sensor from Benewake featuring up to 180 m operating range' in tf03
    assert "href='https://www.mouser.com/en/ProductDetail/Benewake/TF03-100-Uart?" in tf03 and ">Buy now</a>" in tf03
    assert model_variants(page_text(tf03), "TF03") == ("TF03-100/180", ["TF03-100", "TF03-180"])
    rec = parse(TF03)
    assert rec.mpn == "TF03" and "range_m" not in rec.fields and rec.unmapped["Range"] == "0.1 ~ 180 m"
    assert rec.notes[1] == VARIANTS_NOTE and RANGE_NOTE[TF03] in rec.notes and is_held(rec) is None
    assert {k: rec.fields[k] for k in ("mass_g", "power_w", "interface")} == {"mass_g": 86.0, "power_w": 1.0, "interface": "UART, CAN, RS-232, RS-485"}
    for url in (LUNA, MINIS, TF02PRO):
        assert model_variants(page_text(page(url)), NAMED[url][1]) is None, url
    # synthetic: TF-Luna's heading edited to name two variants of the model, spelled in full, withholds its range the same way
    luna = page(LUNA).replace('<div class="title"><span>TF-Luna</span> 8 m', '<div class="title"><span>TF-Luna-A / TF-Luna-B</span> 8 m')
    rec = parse(LUNA, luna)
    assert "range_m" not in rec.fields and rec.notes[1].startswith("the page names 'TF-Luna' in variants, 'TF-Luna-A / TF-Luna-B' (TF-Luna-A, TF-Luna-B)")
    assert "range_m not read: the card prints one Range, '0.2 ~ 8 m', for the variants TF-Luna-A and TF-Luna-B" in rec.notes[3]
    assert model_variants("TF03-100 is sold alone", "TF03") is None and model_variants("the XTF03-100/180", "TF03") is None


def test_card_readings_on_every_printed_value_of_the_saved_menu():
    """The readings of each Range, Power Consumption and Weight the saved menu prints: a bound is filed only in the direction that
    never flatters the part (a mass or power at most the figure, a range at least the figure), kilograms in grams, and what the rules
    do not read stays absent."""
    printed = {c.name: dict(c.rows) for c in menu_cards(fixture_text(FX, LISTING), INDEX)}
    assert {n: range_of(r["Range"]) for n, r in printed.items()} == {
        "TF-UW500": (5.0, "a lower bound"), "TF-NOVA": (14.0, None), "TF-Luna": (8.0, "the far end of the printed span"), "TFmini-S": (12.0, "the far end of the printed span"),
        "TFmini Plus": (12.0, "the far end of the printed span"), "TFmini-i": (12.0, "the far end of the printed span"), "TFS20-L": (20.0, "the far end of the printed span"),
        "TF02-Pro": (40.0, "the far end of the printed span"), "TF02-i": (40.0, "the far end of the printed span"), "TF02-Pro-W": (25.0, "the far end of the printed span"),
        "TFA170-L": (170.0, "the far end of the printed span"), "TF03": (180.0, "the far end of the printed span"), "TFA300 Series": (290.0, "the far end of the printed span"),
        "TF350": (350.0, "the far end of the printed span"), "TFA1200-L": (1200.0, "the far end of the printed span"), "TFA1500-L": (1500.0, "the far end of the printed span"),
        "NOVA20 LiDAR": None, "VLS-H5": (5.0, None), "TR Serise": (40.0, None), "SR18": None, "LR10 series": (18.0, "the far end of the printed span"),
        "AD2-S-X3": None, "Horn-X2 Pro": None, "Horn-RT": None}
    assert {n: power_of(r["Power Consumption"]) for n, r in printed.items()} == {
        "TF-UW500": None, "TF-NOVA": None, "TF-Luna": (0.35, "an upper bound"), "TFmini-S": (0.7, "an upper bound"), "TFmini Plus": (0.55, None),
        "TFmini-i": (0.8, "an upper bound, at 12 V"), "TFS20-L": (0.35, "an upper bound"), "TF02-Pro": (1.0, "an upper bound"), "TF02-i": (0.85, "an upper bound, at 12 V"),
        "TF02-Pro-W": (2.0, "an upper bound"), "TFA170-L": (1.0, "an upper bound"), "TF03": (1.0, "an upper bound"), "TFA300 Series": (0.45, "an upper bound"),
        "TF350": (1.0, "an upper bound"), "TFA1200-L": (1.1, "an upper bound"), "TFA1500-L": (1.8, "an upper bound"), "NOVA20 LiDAR": (1.0, "an upper bound"),
        "VLS-H5": None, "TR Serise": None, "SR18": (5.0, "an upper bound"), "LR10 series": None, "AD2-S-X3": (15.0, "an upper bound"), "Horn-X2 Pro": (35.0, "an upper bound"),
        "Horn-RT": (35.0, "an upper bound")}
    assert {n: weight_of(r["Weight"]) for n, r in printed.items()} == {
        "TF-UW500": (5.0, "an upper bound"), "TF-NOVA": (5.0, "an upper bound"), "TF-Luna": (5.0, "an upper bound"), "TFmini-S": (5.0, "the nominal figure"),
        "TFmini Plus": (12.0, "the nominal figure"), "TFmini-i": (52.0, None), "TFS20-L": (1.35, "approximately"), "TF02-Pro": (50.0, None), "TF02-i": (60.0, None),
        "TF02-Pro-W": (92.0, "the upper end of the printed span"), "TFA170-L": (10.0, "approximately"), "TF03": (86.0, "the nominal figure"), "TFA300 Series": (10.5, None),
        "TF350": (224.0, "the nominal figure"), "TFA1200-L": (11.0, None), "TFA1500-L": (11.0, None), "NOVA20 LiDAR": (3.0, "an upper bound"), "VLS-H5": (125.0, None),
        "TR Serise": None, "SR18": (190.0, None), "LR10 series": (460.0, None), "AD2-S-X3": (1200.0, "kilograms in grams"), "Horn-X2 Pro": (3800.0, "an upper bound, kilograms in grams"),
        "Horn-RT": (3300.0, "an upper bound, kilograms in grams")}
    # lower bounds of a mass or a power would flatter the part: not read
    assert weight_of("> 5 g") == (None, "a lower bound") and weight_of("≥ 5 g") == (None, "a lower bound") and power_of("> 1 W") is None


def test_a_weight_the_card_prints_as_a_span_is_filed_at_its_upper_end_and_leaves_no_raw_row():
    """TF02-Pro-W's card prints 'Weight: 90 ~ 92 g', a span. The engine's normaliser files no figure of a range of weights and keeps the
    row raw; the adapter reads the card's span at its upper end (`weight_of`: the light end would understate the part), says so in the
    notes, and takes the row out of the unmapped rows, so the record never carries its filed mass beside a raw row that states none. The
    other rows read as on every card. The excerpt is the acquisition run's capture of the page (tests_scrape/fixtures/README.md)."""
    card = own_card(fixture_text(FX, SPAN_PAGE), TF02PROW)
    assert not isinstance(card, str) and dict(card.rows)["Weight"] == "90 ~ 92 g"
    assert normalise_record({"Weight": "90 ~ 92 g"}, "sensor") == ({}, {"Weight": "90 ~ 92 g"})
    rec = parse(TF02PROW, fixture_text(FX, SPAN_PAGE))
    assert rec.fields == {"dims": {"l_mm": 85.0, "w_mm": 59.0, "h_mm": 43.0}, "kind": "rangefinder", "range_m": 25.0, "interface": "UART, RS-485, I/O, I²C",
                          "power_w": 2.0, "mass_g": 92.0} and is_held(rec) is None
    assert set(rec.unmapped) == {"Protection Level", "Frame Rate"}
    assert rec.notes[-1] == "mass_g 92 from 'Weight: 90 ~ 92 g' (the upper end of the printed span)"
    assert "mass_g left out" not in rec.to_component_dict()["notes"]


def test_what_a_card_does_not_print_stays_absent():
    """Synthetic: the saved TF-Luna page with one row of its own card edited. A power or range the rules do not read leaves the field
    absent and says why; a weight that is a lower bound leaves no mass (the record is no longer sourced); kilograms are filed in
    grams; the other card on the page is never consulted."""
    luna = page(LUNA)
    rec = parse(LUNA, edit_card(luna, "/TFLuna/index.html", "<span>≤ 0.35 W</span>", "<span>TBD</span>"))
    assert "power_w" not in rec.fields and is_held(rec) is None and "power_w not read: 'Power Consumption: TBD' states no power in W or mW" in rec.notes
    assert rec.unmapped["Power Consumption"] == "TBD"
    rec = parse(LUNA, edit_card(luna, "/TFLuna/index.html", "<span>0.2 ~ 8 m</span>", "<span>8 m @ 90%</span>"))
    assert "range_m" not in rec.fields and "range_m not read: 'Range: 8 m @ 90%' is no span or single figure in metres" in rec.notes
    rec = parse(LUNA, edit_card(luna, "/TFLuna/index.html", "<span>< 5 g</span>", "<span>> 5 g</span>"))
    assert "mass_g" not in rec.fields and "mass_g not read: 'Weight: > 5 g' is a lower bound" in rec.notes and is_held(rec) is None
    sensor = parse_component(rec.to_component_dict())
    assert not sensor.is_sourced({rec.source.id: PublisherClass.MANUFACTURER})  # mass_g is one of the sensor's required fields
    rec = parse(LUNA, edit_card(luna, "/TFLuna/index.html", "<span>< 5 g</span>", "<span>0.005 kg</span>"))
    assert rec.fields["mass_g"] == 5.0 and "mass_g 5 from 'Weight: 0.005 kg' (kilograms in grams)" in rec.notes
    rec = parse(LUNA, edit_card(luna, "/TFLuna/index.html", "<span>UART, I/O, I²C</span>", "<span></span>"))
    assert "interface" not in rec.fields and "Interface" not in rec.unmapped  # an empty row prints nothing
    # a card under a family that names no sensor kind gives no kind, which the schema requires: held
    rec = parse(LUNA, luna.replace(SINGLE_POINT, SINGLE_POINT.replace("Single-point..", "2D Series..")))
    assert "kind" not in rec.fields and is_held(rec) == "the card sits under '2D Series..', and only 'Single-point..' names a sensor kind (rangefinder), which the sensor schema requires"


def test_a_page_without_its_card_or_with_another_models_card_is_held():
    luna = page(LUNA)
    own = card_block(luna, "/TFLuna/index.html")
    no_card = "the page's product menu has no card that links this page, and the page body's figures are unlabelled"
    rec = parse(LUNA, luna.replace(own, ""))  # synthetic: the menu without TF-Luna's card (TF-NOVA's stays)
    assert rec.fields == {} and is_held(rec) == no_card and rec.name == "Benewake TF-Luna"
    assert BENEWAKE.name_from_page(luna.replace(own, ""), LUNA)["held"] == f"{no_card}; capture saved, a human names the part"
    rec = parse(LUNA, luna.replace(own, own.replace('<div class="pro2_ct">TF-Luna</div>', '<div class="pro2_ct">TF-Luna Pro</div>')))
    assert rec.fields == {} and is_held(rec) == "the page's own menu card is titled 'TF-Luna Pro', which names 'TF-Luna Pro', not 'TF-Luna'"
    rec = parse(LUNA, luna.replace(own, own + "\n" + own.replace('<div class="pro2_ct">TF-Luna</div>', '<div class="pro2_ct">TF-Luna SE</div>')))
    assert is_held(rec) == "several menu cards link this page ('TF-Luna', 'TF-Luna SE'): which one is this product is not stated"
    # the page is known by its URL or by its canonical link: a capture filed under another spelling of the URL finds its card through
    # the canonical link; without one, only the URL the card links (a query, a fragment or a trailing slash aside) is the page
    for at in (f"{SITE}/TFLuna/", f"{SITE}/tfluna/index.html", f"{SITE}/TFLuna/index.html", f"{SITE}/a-page-the-menu-does-not-link"):
        assert parse(LUNA, at=at).fields == EXPECTED[LUNA], at
    no_canonical = luna.replace('<link rel="canonical" href="https://en.benewake.com/TFLuna/index.html" />', "")
    for at in (LUNA, f"{LUNA}/", f"{LUNA}?from=menu", f"{LUNA}#specs", "http://www.en.benewake.com/TFLuna/index.html"):
        assert parse(LUNA, no_canonical, at=at).fields == EXPECTED[LUNA], at
    for at in (f"{SITE}/TFLuna/", f"{SITE}/tfluna/index.html", f"{SITE}/a-page-the-menu-does-not-link"):
        assert is_held(parse(LUNA, no_canonical, at=at)) == no_card, at


def test_the_interface_row_is_filed_whole_as_printed():
    """The Interface row of every single-point card of the saved menu, as the card reader gives it (whitespace collapsed, 'I²C' kept):
    each page read carries the same menu, and the four saved pages' own cards print the rows given here. The adapter files the row
    whole, never one port picked from it, so a record keeps every interface its card lists, with a UART or without one (synthetic:
    TF-Luna's own row edited to TFmini-i's 'CAN, RS-485' files that list); an empty row files nothing
    (test_what_a_card_does_not_print_stays_absent)."""
    cards = menu_cards(fixture_text(FX, LISTING), INDEX)
    assert {c.name: dict(c.rows)["Interface"] for c in cards if c.family == "Single-point.."} == {
        "TF-UW500": "UART, I²C", "TF-NOVA": "UART, I/O, I²C", "TF-Luna": "UART, I/O, I²C", "TFmini-S": "UART, I/O, I²C", "TFmini Plus": "UART, I/O, I²C",
        "TFmini-i": "CAN, RS-485", "TFS20-L": "UART, I²C", "TF02-Pro": "UART, I/O, I²C", "TF02-i": "CAN, RS-485", "TF02-Pro-W": "UART, RS-485, I/O, I²C",
        "TFA170-L": "RS-232", "TF03": "UART, CAN, RS-232, RS-485", "TFA300 Series": "UART, CAN", "TF350": "UART, CAN, RS-232, RS-485", "TFA1200-L": "UART",
        "TFA1500-L": "UART"}
    for url in PAGES:
        card = own_card(page(url), url)
        assert not isinstance(card, str) and parse(url).fields["interface"] == EXPECTED[url]["interface"] == dict(card.rows)["Interface"], url
    rec = parse(LUNA, edit_card(page(LUNA), "/TFLuna/index.html", "<span>UART, I/O, I²C</span>", "<span>CAN, RS-485</span>"))
    assert rec.fields["interface"] == "CAN, RS-485" and "interface 'CAN, RS-485' from 'Interface: CAN, RS-485', the interfaces as printed" in rec.notes


# ---------------------------------------------------------------- the whole route on the fake session

def test_refresh_writes_the_four_rangefinders(tmp_path):
    sess = FakeSession()
    sess.add(INDEX, 200, fixture_bytes(FX, LISTING))
    for url, name in PAGES.items():
        sess.add(url, 200, fixture_bytes(FX, name))
    rt = runtime(tmp_path, sess)
    jobs.discover("benewake", rt=rt)
    rep = jobs.refresh_specs("benewake", rt=rt)
    assert rep["errors"] == [] and rep["blocked"] == 0 and rep["fetched"] == 4 and rep["gone"] == len(NAMED) - 4  # the other product pages answer 404 here
    assert rep["candidates"] == 4 and rep["held"] == [] and rep["linked"] == 0  # no PDF is linked from the pages
    sources, comps = read_candidates(rep["candidates_file"])
    by_mpn = {c["mpn"]: c for c in comps}
    assert set(by_mpn) == {"TF-Luna", "TFmini-S", "TF02-Pro", "TF03"}
    for url in PAGES:
        c = by_mpn[NAMED[url][1]]
        assert c["category"] == "sensor" and {k: c[k] for k in EXPECTED[url]} == EXPECTED[url] and c["datasheet_url"] == url
        assert c.get("range_m") == EXPECTED[url].get("range_m") and RANGE_NOTE[url] in c["notes"]  # TF02-Pro and TF03 file no range
    assert {(s.publisher, s.terms, s.licence, s.access, s.robots, s.cost) for s in sources} == {
        ("Benewake", Terms.SILENT, Licence.UNKNOWN, AccessRoute.HTTP, RobotsState.ALLOWED, CostClass.FREE)}
    assert sorted(s.url for s in sources) == sorted(PAGES) and all(s.publisher_class == PublisherClass.MANUFACTURER for s in sources)


def test_a_page_its_frontier_entry_does_not_name_is_named_from_its_own_card(tmp_path):
    sess = FakeSession()
    sess.add(TF02PRO, 200, fixture_bytes(FX, PAGES[TF02PRO]))
    rt = runtime(tmp_path, sess)
    fr = Frontier(rt.settings.frontier_dir, "benewake")
    fr.add(TF02PRO, "product")  # filed without a name (by hand, or by a route that read only the URL)
    fr.save()
    rep = jobs.refresh_specs("benewake", rt=rt)
    assert (rep["fetched"], rep["candidates"], rep["named_from_page"], rep["errors"]) == (1, 1, 1, [])
    _, comps = read_candidates(rep["candidates_file"])
    assert comps[0]["mpn"] == "TF02-Pro" and comps[0]["mass_g"] == 50.0 and "range_m" not in comps[0]
    assert comps[0]["notes"].startswith("Named from the page: category sensor from the product menu card's family heading 'Single-point..', "
                                        "MPN TF02-Pro from the product menu card's title 'TF02-Pro'")


# ---------------------------------------------------------------- provenance of the fixtures, on the machine that holds the captures

CAPTURE_OF = {  # fixture -> (capture file, URL, time of the read), as CaptureStore filed them
    "robots.txt": ("80a14a5948e08291eac61da04bcd3a156a7cab65fb849e760236cda5c7ae235e.txt", f"{SITE}/robots.txt", "2026-11-09T02:09:55+00:00"),
    PRIVACY: ("0669b4f9d266476592c62f05ec78b39e004e2e4a14681ad383e94f149dddaec1.html", f"{SITE}/Privacyclause/index.html", "2026-11-09T02:10:49+00:00"),
    LISTING: ("8741e5c08bd481809d0006aeba6a46883a5fefafdf2beacb78072e7f6b5c9d71.html", INDEX, "2026-11-09T02:13:14+00:00"),
    PAGES[LUNA]: ("44f76d9f35d72b337581d20e8408d5073a18fe34585b4b106a05526476a04eb8.html", LUNA, "2026-11-09T02:14:22+00:00"),
    PAGES[MINIS]: ("8e2264d4c0c993466b4d86b8cd5ffe2b083f2548920ee31a0fd60d9d00952c4d.html", MINIS, "2026-11-09T02:16:26+00:00"),
    PAGES[TF02PRO]: ("fdf2cd202b0bbe7785d3e819528023d6e477b4f9d0130b8a56b9e7a450fa7f64.html", TF02PRO, "2026-11-09T02:16:46+00:00"),
    PAGES[TF03]: ("8ac5f9f946218604ce381ca9602004e8a4556567e66fba9140e04278c1831bec.html", TF03, "2026-11-09T02:17:04+00:00"),
    SPAN_PAGE: ("9f66c12306caa83e6363ea81c221aa420d989e98487cd1bb7430eb4506b8288c.html", TF02PROW, "2026-11-09T04:42:54+00:00"),
}
HOME = ("34f8452d27302db1eb43b621c30f4c36045694c752186bd6b6443cc0d95e11f5.html", f"{SITE}/", "2026-11-09T02:10:19+00:00")


def captures_dir() -> Path | None:
    """The folder that holds every capture on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / FX
        if all((folder / name).is_file() for name, _, _ in (*CAPTURE_OF.values(), HOME)):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/en.benewake.com (git-ignored) on the machine that read them")


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Each capture is the file CaptureStore filed (its sha256 is its name, its index row gives the URL, status and time); robots.txt
    is the capture whole; every other fixture is passages of its capture in page order, byte for byte from its first byte to its last
    (no newline added); the five records (the ranges withheld for a condition or for variants, and TF02-Pro-W's span weight, included)
    parse the same on the whole capture as on the excerpt; the whole privacy policy says nothing on automated access; the home page's footer, where the
    terms link was found, is the privacy page's; and the reads were at least 18 seconds apart."""
    assert CAPTURES is not None
    index = {r["sha256"]: r for r in reversed(list(map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row
    for fixture, (name, url, at) in (*CAPTURE_OF.items(), ("home page (raw store only)", HOME)):
        body = (CAPTURES / name).read_bytes()
        sha = name.split(".")[0]
        assert hashlib.sha256(body).hexdigest() == sha and (index[sha]["url"], index[sha]["status"], index[sha]["fetched_at"]) == (url, 200, at), fixture
        if fixture == "robots.txt":
            assert fixture_bytes(FX, fixture) == body
        elif fixture in (PRIVACY, LISTING, SPAN_PAGE, *PAGES.values()):
            pieces = fixture_bytes(FX, fixture).split(OMITTED.encode())  # byte for byte, to the capture's last byte
            assert all(body.count(p) == 1 for p in pieces) and [body.index(p) for p in pieces] == sorted(body.index(p) for p in pieces), fixture
            assert body.startswith(pieces[0]) and body.endswith(pieces[-1]), fixture
    for url, fixture in (*PAGES.items(), (TF02PROW, SPAN_PAGE)):
        whole = (CAPTURES / CAPTURE_OF[fixture][0]).read_text(encoding="utf-8")
        a, b = parse(url, whole), parse(url, fixture_text(FX, fixture))
        assert (a.fields, a.unmapped, a.notes) == (b.fields, b.unmapped, b.notes), url
        assert len(menu_cards(whole, url)) == 24
    privacy = (CAPTURES / CAPTURE_OF[PRIVACY][0]).read_text(encoding="utf-8")
    policy = privacy[privacy.index("Privacy Policy of Benewake"):privacy.index('<div class="foot">')]
    words = re.sub(r"<[^>]+>", " ", policy)
    assert not re.search(r"crawl|scrap|spider|robot|automat|data mining|harvest|licen[cs]|terms of (?:use|service)|reproduc|intellectual property", words, re.I)
    assert "Your Rights in Personal Information Processing Activities" in words and "Protection Of Personal Information of Minors" in words
    home = (CAPTURES / HOME[0]).read_text(encoding="utf-8")
    footer = '<a href=\'/SiteMap/index.html\'>Website map</a>\n<a href=\'/Privacyclause/index.html\'>Privacy Terms</a>\n<a href=\'/Warrantyterms/index.html\'>Warranty terms</a>'
    assert footer in home and footer in privacy and "terms of use" not in home.lower()
    times = sorted(datetime.fromisoformat(at) for _, _, at in (*CAPTURE_OF.values(), HOME))
    assert min((b - a).total_seconds() for a, b in zip(times, times[1:])) >= 18
