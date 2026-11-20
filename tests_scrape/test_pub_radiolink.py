"""Package pub-radiolink: RadioLink (radiolink.com). The register row (terms silent: no terms published; robots allowed; licence
unknown) agrees with the saved home page, After-Sales Service Policies page and robots.txt. The `radiolink` adapter is built and
registered; its seed is the home page, whose saved menu files 39 specification pages under the publisher's own headings (aircraft
transmitters, receivers, multirotor flight controllers, GPS), directly and through `jobs.discover`, and leaves every other heading
out. `parse_specs` files a page only when the page's own Specs tab names it: the saved T8S and ELRS 915MHz Receiver pages give a radio
(protocol, bands, channels, mass, dimensions) and a receiver (protocol ELRS, its CRSF as the output, the band its name prints, mass);
the saved F722 page is read (mass, processor, UARTs, cells, firmware, outputs, BEC) and held, because its own Specs tab names
f722_new_specifications; a product page and the site's catch-all page are held too. Through `jobs.refresh_specs` and the engine's
promote the radio and the receiver reach the sourced catalogue.

The saved pages are listed with their provenance in tests_scrape/fixtures/README.md. The tests marked `on_the_captures` check them
against the captures where those live (catalog_data/raw/www.radiolink.com under RAW_DIR, else the repository's catalog_data/raw;
git-ignored) and are skipped elsewhere; no other test depends on them. Rows, handsets and pages built inside a test are labelled
synthetic. No test opens the network."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page, spec_pairs
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.optimise.avionics import _radio_fits
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Category, ComponentBase, FlightController, GroundItem, Receiver, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.radiolink import (
    HOME,
    MENU_CATEGORY,
    NO_SPECS_TAB,
    RADIOLINK,
    frequencies,
    menu_entries,
    required_fields,
    same_page,
    spec_rows,
    specs_tabs,
    subheading_for,
)
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.http import apply_rule
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

HOST = "radiolink.com"
NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
SITE = "https://www.radiolink.com/"
EN = SITE + "en/"
T8S_SPECS = EN + "t8s_specifications"
ELRS_SPECS = EN + "elrs_915mhz_specifications"
F722_SPECS = EN + "f722_specifications"
CATCH_ALL = SITE + "sitemap.xml"
OMITTED = "\n<!-- [passage omitted] -->\n"

# the eight reads of 2026-11-09, in read order: fixture -> (capture sha256, the URL read, its time, the capture's size, the final URL).
# The first three are the register row's (robots.txt, the home page for the terms link, the one policy page), the other five the
# fixture pass (a product page, three specification pages, the conventional sitemap path).
CAPTURES = {
    "robots.txt": ("2c0f76ae2d26f13dbdfc883e6814ac8b7d67f808fd3ab15f182b33327f72427f", SITE + "robots.txt", "2026-11-09T03:10:22+00:00", 24, SITE + "robots.txt"),
    "home_excerpt.html": ("a0c7bbf57c3eaf35c1cd81a8e3bede6c7693098fb63e722f56fe330f507d6026", SITE, "2026-11-09T03:10:32+00:00", 191522, SITE + "en"),
    "service_excerpt.html": ("b5372b3a6ff3e24b29f0c2ac8d16f3949212f747bb998974008762f49886bc18", EN + "service", "2026-11-09T03:11:29+00:00", 163680, EN + "service"),
    "t8s_excerpt.html": ("044aba6a680361e9c661e2c74802e1287d59dde69381f6e694fba8ba01fa65bf", EN + "t8s", "2026-11-09T03:13:50+00:00", 267941, EN + "t8s"),
    "t8s_specifications_excerpt.html": ("98f1d32099a5efda8e7438d3d541ffc4ff5b0cc7aece418e5467183d8b43a5d4", T8S_SPECS, "2026-11-09T03:16:29+00:00", 174604, T8S_SPECS),
    "elrs_915mhz_specifications_excerpt.html": ("7cd59e9fbc714dc065d0244abbfc6f1ac914d8493458f8223d6ef9c26bf73895", ELRS_SPECS, "2026-11-09T03:19:09+00:00", 169150,
                                                ELRS_SPECS),
    "f722_specifications_excerpt.html": ("daf2c943eebb8cb2748c87df95c17b217f138a9f15c1e361afca2a36ed9b4ae9", F722_SPECS, "2026-11-09T03:20:43+00:00", 171567, F722_SPECS),
    "sitemap-xml_catch-all_excerpt.html": ("36aedc31dc1f8fd410565f40332ca225e7250062dfe7e2e43aaefc6f587d7335", CATCH_ALL, "2026-11-09T03:21:32+00:00", 183263, CATCH_ALL),
}
# what discovery files each saved specification page under: (fixture, category, the menu's name)
PAGES = {T8S_SPECS: ("t8s_specifications_excerpt.html", "radio", "T8S(BT)"),
         ELRS_SPECS: ("elrs_915mhz_specifications_excerpt.html", "receiver", "ELRS(915MHz)"),
         F722_SPECS: ("f722_specifications_excerpt.html", "flight_controller", "F722")}
F722_HELD = ("the page's own Specs tab names https://www.radiolink.com/en/f722_new_specifications, not this page, so this page is not filed "
             "as the product's specification")
F722_BEC = [{"voltage_v": 3.3, "current_a": 0.3}, {"voltage_v": 4.5, "current_a": 0.5}, {"voltage_v": 5.0, "current_a": 3.0}, {"voltage_v": 12.0, "current_a": 3.0}]

# the saved menu's products by catalogue category, as `index_entries` files them (the menu's names, in menu order)
FILED = {
    "radio": ["AT10 II", "AT9S Pro", "T16D", "T12D", "T8FB(BT)", "T8S(BT)"],
    "flight_controller": ["PIX6", "CrossFlight-CE", "CrossFlight", "F405", "F722", "CrossRace Pro", "CrossRace", "Mini Pix", "PIXHAWK"],
    "gps": ["SE100(M10N)", "TS100(M10N)", "TS100(M8N)"],
    "receiver": ["R12DS", "R12DSE", "R9DS", "R6DS", "R6DSM", "R16F", "R16SM", "R12F", "R12FL", "R8FGH", "R8EF", "R8FG", "R8FM", "R8SM", "R8XM", "R7FG",
                 "R6FG", "R6F", "R4FGM", "ER16(2.4G)", "ELRS(915MHz)"],
}
# menu paths of the saved menu that name no part, with the products listed there
LEFT_OUT = {
    "RADIO > Surface Transmitters": ["RC8P", "RC8X", "RC6GS V3", "RC4GS V3"],
    "RADIO > Wireless Trainer System": ["Trainer Cable", "TWC"],
    "RADIO > ELRS Long-range Module": ["2.4G Nano", "915MHz Nano", "2.4G Micro"],
    "FC SYSTEM > FC for Fixed Wing": ["Byme-DB", "Byme-A", "Byme-D"],
    "FC SYSTEM > RTK Kit": ["RTK F9P", "ANT-M7", "ANT-B10"],
    "FC SYSTEM > 12C Boards": ["12C Expansion Board", "l2C Transfer Board"],
    "FC SYSTEM > Ultrasonic Sensor": ["SUI04", "SU04"],
    "FC SYSTEM > Digital Video Transmission Adapter Board": ["DiViT"],
    "CHARGER > BATTERY CHARGER": ["CB86-PLUS", "CM210", "CM120"],
    "ESC > ESC for Fixed-Wings": ["RE15A 2S"],
    "ESC > ESC for Drones": ["AM32-70A"],
    "ESC > ESC for Cars/Boats": ["CL9030"],
    "RECEIVER > Telemetry Module": ["PRM-01", "PRM-03"],
}


def captures_dir() -> Path | None:
    """The folder that holds the eight captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "www.radiolink.com"
        if all(any(folder.glob(f"{sha}.*")) for sha, *_ in CAPTURES.values()):
            return folder
    return None


RAW = captures_dir()
on_the_captures = pytest.mark.skipif(RAW is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.radiolink.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def capture(url: str, fixture: str) -> RawCapture:
    sha = CAPTURES[fixture][0]
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type="text/html; charset=utf-8", sha256=sha, path=f"/raw/www.radiolink.com/{sha}.html")


def parse(url: str) -> CandidateRecord:
    """A saved specification page through the adapter, named as discovery names it, with the register row applied as jobs.py does."""
    fixture, category, name = PAGES[url]
    mpn = RADIOLINK.mpn_of(name)
    assert mpn is not None
    rec = RADIOLINK.parse_specs(capture(url, fixture), fixture_bytes(HOST, fixture), category, mpn, name)
    apply_rule(rec, Register().rule_for_host(HOST))
    return rec


def gate(rec: CandidateRecord) -> tuple[ComponentBase, bool]:
    """The candidate as promote builds it (`parse_component`), and whether it passes the validator and the sourced gate."""
    cat = Catalogue()
    assert rec.source is not None
    cat.add_source(rec.source)
    comp = parse_component(rec.to_component_dict())
    cat.add_component(comp)
    return comp, cat.is_sourced(comp) and not validate_all([comp]).errors(comp.id)


def runtime(tmp_path: Path, sess: FakeSession):
    return make_runtime(tmp_path, sess, NOW, robots_texts={h: fixture_text(HOST, "robots.txt") for h in ("radiolink.com", "www.radiolink.com")})


def synthetic_page(url: str, rows: dict[str, str]) -> bytes:
    """Synthetic: a specification page of the saved layout, a two-column table and a tab bar whose Specs tab names `url`."""
    table = "".join(f"<tr><td><div>{htmllib.escape(k)}</div></td><td><div>{htmllib.escape(v)}</div></td></tr>" for k, v in rows.items())
    return (f'<!doctype html><html><body><table class="TableClass"><tbody>{table}</tbody></table><div class="nav-bar-h-3"><ul class="title">'
            f'<li><a class="nav-top-text" href="{url}">Specs</a></li></ul></div></body></html>').encode()


def parse_synthetic(rows: dict[str, str], category: str, name: str = "Synthetic Part") -> CandidateRecord:
    url = EN + "synthetic_specifications"
    cap = RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type="text/html", sha256="0" * 64, path="/synthetic.html")
    mpn = RADIOLINK.mpn_of(name)
    assert mpn is not None
    return RADIOLINK.parse_specs(cap, synthetic_page(url, rows), category, mpn, name)


# ---------------------------------------------------------------- the register row and the adapter
def test_the_adapter_is_built_registered_and_its_seed_is_the_home_page_the_register_and_robots_permit():
    a = RADIOLINK
    assert REGISTRY["radiolink"] is a and a in adapters(kind="manufacturer", status="built")
    assert (a.hosts, a.file_hosts, a.seeds, a.publisher, a.brand, a.platform, a.route, a.licence, a.publisher_class) == (
        ("radiolink.com",), (), (SITE + "en",), "RadioLink", "RadioLink", "custom", AccessRoute.HTTP, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    reg = Register()
    rc = RobotsCache(None)
    rc.load_text("www.radiolink.com", fixture_text(HOST, "robots.txt"))
    for host in a.hosts + a.file_hosts:  # the registry rule (test_adapters.py): a built adapter's hosts have rows that permit its seeds
        assert reg.rule_for_host(host) is not None and reg.check(f"https://{host}/").host == HOST
    for seed in a.seeds:
        assert reg.check(seed).host == HOST and rc.allowed(seed) and adapter_for_url(seed) is a
    assert {x.name for x in adapters_for_host("www.radiolink.com")} == {"radiolink"} and adapter_for_url(T8S_SPECS, kind="manufacturer") is a
    assert all(a.is_product_url(u) for u in (T8S_SPECS, ELRS_SPECS, "https://radiolink.com/en/elrs_2.4g_nano_specifications", T8S_SPECS + "/"))
    assert not any(a.is_product_url(u) for u in (SITE, HOME, EN + "t8s", EN + "t8s_certificate", CATCH_ALL, T8S_SPECS + "?a=1",
                                                  "https://www.radiolink.com.cn/en/t8s_specifications", "https://other.example/en/t8s_specifications"))
    assert "licence unknown" in a.note and "f722_new_specifications" in a.note and a.describe()["status"] == "built"


def test_the_register_row_says_terms_silent_robots_allowed_licence_unknown_and_the_saved_pages_agree():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count(HOST) == 1
    reg = Register()
    row = reg.rule_for_host("www.radiolink.com")
    assert row is not None and row.host == HOST and row.publisher == "RadioLink" and row.publisher_class == "manufacturer"
    assert (row.terms, row.cost, row.robots, row.access, row.licence, row.read_on, row.override) == (
        Terms.SILENT, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, "2026-11-09", None)
    assert row.allowed and reg.cost_flag(T8S_SPECS) is None and row not in reg.paid_rows()
    home, service = (page_text(fixture_text(HOST, f)) for f in ("home_excerpt.html", "service_excerpt.html"))
    rights = "Copyright © 2025 RadioLink All Rights Reserved."
    policy = "If any problems are found when using RadioLink products, you are very welcome to choose either ways listed below for tech support."
    assert rights in row.note and rights in home and rights in service and rights in page_text(fixture_text(HOST, "sitemap-xml_catch-all_excerpt.html"))
    assert policy in row.note and service.index("After-Sales Service Policies") < service.index(policy)
    assert "'User-agent: *' and an empty 'Disallow:'" in row.note and fixture_bytes(HOST, "robots.txt") == b"User-agent: *\r\nDisallow:"
    for phrase in ("the home page links no terms, conditions, privacy or legal page", "Silent: read at the robots pacing, nobody is asked",
                   "Licence unknown: no page states a licence for the published facts, and the footer reserves all rights", "no Sitemap line, no Crawl-delay",
                   "/sitemap.xml answers 200 with the site's catch-all page", "f722_new_specifications", "radiolink.com.cn", "tests_scrape/fixtures/radiolink.com/"):
        assert phrase in row.note, phrase
    reads = ("robots.txt (03:10:22 UTC)", "the home page (03:10:32 UTC)", "the After-Sales Service Policies page (/en/service, 03:11:29 UTC)")
    for (_sha, _url, at, _size, _final), read in zip(list(CAPTURES.values())[:3], reads, strict=True):  # the three reads behind the row
        assert read in row.note and at[11:19] in read, read


def test_robots_fixture_allows_every_path_and_names_no_sitemap():
    """The row says robots 'allowed': the saved file is 'User-agent: *' and an empty 'Disallow:' (CRLF kept), so our token falls
    under '*', which bars nothing: every read behind the row and the fixtures is allowed. No sitemap is named and no delay set."""
    text = fixture_text(HOST, "robots.txt")
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    for h in ("radiolink.com", "www.radiolink.com"):
        rc.load_text(h, text)
    for _sha, url, _at, _size, final in CAPTURES.values():
        assert rc.allowed(url) and rc.allowed(final), url
    assert rc.sitemaps("www.radiolink.com") == [] and rc.crawl_delay("www.radiolink.com") is None
    assert rc.verdict(T8S_SPECS) == Register().rule_for_host(HOST).robots == RobotsState.ALLOWED


# ---------------------------------------------------------------- discovery and naming
def test_the_saved_menu_files_39_specification_pages_under_the_publishers_headings():
    entries = RADIOLINK.index_entries(fixture_text(HOST, "home_excerpt.html"), HOME)
    by_category: dict[str, list[str]] = defaultdict(list)
    for url, meta in entries:
        by_category[meta["category"]].append(meta["title"])
        assert url == meta["product_page"] + "_specifications" and RADIOLINK.is_product_url(url), url
        assert meta["mpn"] == RADIOLINK.mpn_of(meta["title"]) and RADIOLINK.category_of(url, meta["product_type"], meta["title"]) == meta["category"]
    assert dict(by_category) == FILED and len(entries) == 39 == len(dict(entries))
    meta = dict(entries)
    assert meta[T8S_SPECS] == {"title": "T8S(BT)", "product_type": "RADIO > Aircraft Transmitters -T Series", "category": "radio", "mpn": "T8S(BT)",
                               "product_page": EN + "t8s"}
    assert meta[ELRS_SPECS] == {"title": "ELRS(915MHz)", "product_type": "RECEIVER > ELRS Receiver", "category": "receiver", "mpn": "ELRS(915MHZ)",
                                "product_page": EN + "elrs_915mhz"}
    assert (meta[F722_SPECS]["category"], meta[F722_SPECS]["product_type"]) == ("flight_controller", "FC SYSTEM > Flight Controller(Mission Planner)")
    listed = {(e.product_type, e.name) for e in menu_entries(fixture_text(HOST, "home_excerpt.html"))}
    for path, names in LEFT_OUT.items():
        assert {(path, n) for n in names} <= listed, path  # the saved menu lists them there, and none is filed
    assert {m["title"] for m in meta.values()}.isdisjoint(n for names in LEFT_OUT.values() for n in names)


def test_each_product_list_sits_under_the_subheading_at_its_left_edge():
    """The builder places subheadings and product lists by absolute position, not by nesting: on the saved menu a list belongs to the
    subheading at its left edge, the nearest one above it, and a 'NEW' badge is no subheading. The positions at the end are synthetic."""
    path = {e.name: e.product_type for e in menu_entries(fixture_text(HOST, "home_excerpt.html"))}
    assert path["AT9S Pro"] == "RADIO > Aircraft Transmitters -AT Series" and path["RC8X"] == "RADIO > Surface Transmitters"  # one column, two rows
    assert path["TWC"] == "RADIO > Wireless Trainer System" and path["2.4G Micro"] == "RADIO > ELRS Long-range Module"
    assert path["ANT-M7"] == "FC SYSTEM > RTK Kit"  # a 'NEW' badge at 6.39 rem, right of RTK Kit's 6.33 and above its list, is passed over
    assert path["SE100(M10N)"] == "FC SYSTEM > GPS" and path["PIX6"] == "FC SYSTEM > Flight Controller(Mission Planner)"
    assert path["CM210"] == "CHARGER > BATTERY CHARGER"  # the heading's one subheading, left of its list (3.6 and 7.76 rem)
    assert path["AM32-70A"] == "ESC > ESC for Drones" and path["CL9030"] == "ESC > ESC for Cars/Boats" and path["RE15A 2S"] == "ESC > ESC for Fixed-Wings"
    assert path["R9DS"] == "RECEIVER > Receivers - compatible with AT10II, AT10, AT9S Pro, AT9S, AT9"
    assert path["R8XM"].startswith("RECEIVER > Receivers - T16D, T12D, T8FB, T8S;") and path["PRM-03"] == "RECEIVER > Telemetry Module"
    heads = [((3.6, 0.2), "A"), ((3.6, 2.2), "B"), ((12.3, 2.2), "C")]
    assert subheading_for((3.51, 2.75), heads) == "B" and subheading_for((3.6, 0.6), heads) == "A" and subheading_for((12.31, 2.6), heads) == "C"
    assert subheading_for((7.76, 0.6), heads) == "A" and subheading_for((3.0, 0.6), heads) is None and subheading_for((3.6, 0.1), heads) is None
    assert menu_entries("<html><body><p>no menu</p></body></html>") == []


def test_discovery_through_jobs_reads_the_home_page_once_and_files_the_menu(tmp_path):
    sess = FakeSession()
    sess.add(HOME, 200, fixture_bytes(HOST, "home_excerpt.html"))
    rt = runtime(tmp_path, sess)
    rep = jobs.discover("radiolink", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 39 and sess.urls() == [HOME]
    fr = Frontier(rt.settings.frontier_dir, "radiolink")
    assert len(fr.records) == 39 and all(r.kind == "product" and r.parent_url == HOME for r in fr.records.values())
    t8s = fr.records[T8S_SPECS].meta
    assert (t8s["category"], t8s["mpn"], t8s["title"], t8s["product_type"]) == ("radio", "T8S(BT)", "T8S(BT)", "RADIO > Aircraft Transmitters -T Series")


def test_category_and_mpn_come_from_the_menu_only():
    for heading, start, category in MENU_CATEGORY:
        assert RADIOLINK.category_of(None, f"{heading.upper()} > {start.title()} Synthetic", "A Part") == category
    assert RADIOLINK.category_of(None, "RADIO > Aircraft Transmitters -T Series", "T8S(BT)") == "radio"
    for path in [*LEFT_OUT, "RADIO", "AIRCRAFT > Multirotors - Brushless Motor", "SUPPORT > Download Center", "RECEIVER > Receiver Antenna"]:
        assert RADIOLINK.category_of(None, path, "A Part") is None, path
    for text in ("Flight Controller", "Receiver", "ELRS Receiver", "GPS Module", "Receiver Antenna", "Trainer Cable", "T8S(BT)"):
        assert RADIOLINK.category_of(None, None, text) is None and RADIOLINK.category_of(EN + "t8s", None, text, (text,)) is None, text
        assert SourceAdapter.category_of(RADIOLINK, None, None, text) is not None or text in ("Trainer Cable", "T8S(BT)")  # what the override replaces
    assert RADIOLINK.category_of(T8S_SPECS) is None
    assert RADIOLINK.mpn_of("T8S(BT)") == "T8S(BT)" and RADIOLINK.mpn_of(" AT9S  Pro ") == "AT9S PRO" and RADIOLINK.mpn_of("ELRS(915MHz)") == "ELRS(915MHZ)"
    assert RADIOLINK.mpn_of(None, "SKU-1", "rover") is None and RADIOLINK.mpn_of("", None, "t8s") is None
    assert SourceAdapter.mpn_of(RADIOLINK, None, "SKU-1") == "SKU-1"  # the shared default takes any SKU
    named = RADIOLINK.name_from_page(fixture_text(HOST, "t8s_specifications_excerpt.html"), T8S_SPECS)
    assert (named["category"], named["mpn"]) == (None, None) and named["held"].startswith("a RadioLink part is named by the home page's menu")


# ---------------------------------------------------------------- what each saved page yields
def test_the_t8s_page_yields_protocol_bands_channels_mass_and_dims():
    rec = parse(T8S_SPECS)
    assert not is_held(rec) and (rec.category, rec.brand, rec.mpn, rec.name) == ("radio", "RadioLink", "T8S(BT)", "RadioLink T8S(BT)")
    assert rec.fields == {"dims": {"l_mm": 162.5, "w_mm": 95.5, "h_mm": 57.0}, "mass_g": 142.0, "protocol": "FHSS 67 channels pseudo-random frequency hopping",
                          "bands_mhz": [2400.0], "channels": 8}
    assert set(required_fields("radio")) == set(REQUIRED_FIELDS[Category.RADIO]) <= set(rec.fields)
    assert "bands_mhz 2400 from 'Output Frequency: 2.4GHz ISM band(2400MHz~2483.5MHz)'" in rec.notes
    assert "channels 8 from 'Channels: 8 Channels, 5-8 channels can be programmed'" in rec.notes
    assert not any("cells_min" in n for n in rec.notes) and "cells_min" not in rec.fields  # the handset's supply voltage names no cell count (CAT-028)
    assert rec.unmapped["Operating Voltage:"] == "3.7- 4.2V" and rec.unmapped["Transmitter Power:"] == "<100mW(20dBm)"  # no radio field for RF power
    assert {"Spread Spectrum:", "Output Frequency:", "Channels:"}.isdisjoint(rec.unmapped)
    # the page's second table is the bundled R8EF receiver's (7 g, 210 mm antenna): none of it is in the handset's record, and it
    # prints the handset's link line, read by the engine's own parser
    r8ef = spec_pairs(fixture_text(HOST, "t8s_specifications_excerpt.html").split(OMITTED)[3])
    assert r8ef["Weight:"] == "7g (0.25oz)" and "Antenna Length:" not in rec.unmapped and len(spec_rows(fixture_text(HOST, "t8s_specifications_excerpt.html"))) == 25
    assert r8ef["Spread Spectrum:"] == rec.fields["protocol"] and "T8S" in r8ef["Compatible transmitter:"]
    comp, ok = gate(rec)
    assert ok and isinstance(comp, GroundItem) and comp.bands_mhz == [2400.0] and comp.channels == 8 and comp.cells_max is None


def test_the_elrs_receiver_page_yields_protocol_elrs_band_915_and_mass_and_its_crsf_is_the_output():
    rec = parse(ELRS_SPECS)
    assert not is_held(rec) and (rec.category, rec.mpn, rec.name) == ("receiver", "ELRS(915MHZ)", "RadioLink ELRS(915MHz)")
    assert rec.fields == {"mass_g": 0.9, "protocol": "ELRS", "output_protocol": "CRSF", "band_mhz": 915.0}
    assert set(required_fields("receiver")) == {"protocol", "band_mhz", "mass_g"} <= set(rec.fields)
    notes = "\n".join(rec.notes)
    assert ("protocol ELRS from 'Product Name: ELRS 915MHz Receiver' and 'Compatible Transmitter: All transmitters are compatible with 915MHz FCC/ "
            "868MHz EU ExpressLRS high-frequency modules'") in notes
    assert "output_protocol 'CRSF' from 'Protocol: CRSF' (the serial line an ELRS receiver speaks to the flight controller" in notes
    assert ("band_mhz 915: of the 2 bands 'Output Frequency: 915MHz FCC/ 868MHz EU' prints, the one the product's name prints ('ELRS 915MHz "
            "Receiver')") in notes
    # 'Dimensions: 20*11mm(0.79"*0.43")' prints two sides and no box (the normaliser's dims_mm reads none): the row stays unmapped
    assert "dims" not in rec.fields and rec.unmapped["Dimensions:"] == '20*11mm(0.79"*0.43")'
    assert rec.unmapped["Transmission Power:"] == "100mW(20dBm)" and rec.unmapped["Input Voltage:"] == "4-9V DC"  # RF power and the supply stay unmapped
    assert {"Protocol:", "Output Frequency:"}.isdisjoint(rec.unmapped) and rec.unmapped["Spread Spectrum:"] == "LoRa(CSS)"
    comp, ok = gate(rec)
    assert ok and isinstance(comp, Receiver) and (comp.protocol, comp.band_mhz, comp.output_protocol) == ("ELRS", 915.0, "CRSF")


def test_the_f722_page_is_read_and_held_because_its_own_specs_tab_names_another_page():
    """The engine's parser reads nothing from the page as published (every row has three cells: section, key, value); handed the key
    and value of each row it reads mass, processor, UARTs, cells and the barometer, and the adapter firmware, outputs and BEC. The
    record is held: the page's own Specs tab names f722_new_specifications, not the page discovery filed from the menu's F722 link."""
    markup = fixture_text(HOST, "f722_specifications_excerpt.html")
    assert parse_component_page(markup, "flight_controller", "RadioLink", "F722")[0] == {}
    rec = parse(F722_SPECS)
    assert is_held(rec) == F722_HELD and specs_tabs(markup) == [EN + "f722_new_specifications"]
    # has_baro from 'Barometer: SPL06', a barometer's part number alone (the shared normaliser's reading, CAT-031); the part name stays unmapped
    assert rec.fields == {"mass_g": 9.5, "mcu": "STM32F722RET6", "uarts": 5.0, "cells_min": 3, "cells_max": 6, "firmware_support": ["betaflight", "inav"],
                          "motor_outputs": 8, "bec": F722_BEC, "has_baro": True}
    assert set(REQUIRED_FIELDS[Category.FLIGHT_CONTROLLER]) <= set(rec.fields)
    assert "imus left out: 'Gyro: ICM42688/ST LSM6DSK320X' joins models with a slash" in "\n".join(rec.notes) and rec.unmapped["Gyro"] == "ICM42688/ST LSM6DSK320X"
    assert rec.unmapped["Dimension"] == "30.5*30.5mm(1.2″*1.2″)"  # two sides and no box: no dims, the row unmapped
    assert {"Firmware Type", "Channel Output", "BEC"}.isdisjoint(rec.unmapped) and rec.unmapped["Barometer"] == "SPL06"


def test_the_f722_markup_under_the_url_its_own_tab_names_is_filed():
    """Synthetic: the saved F722 markup handed over as if read at the URL its own Specs tab names. Then the page is its own Specs tab,
    so the record is filed, and it passes the validator and the sourced gate with the outputs, rails and firmware it prints."""
    url = EN + "f722_new_specifications"
    rec = RADIOLINK.parse_specs(capture(url, "f722_specifications_excerpt.html"), fixture_bytes(HOST, "f722_specifications_excerpt.html"), "flight_controller",
                                "F722", "F722")
    assert not is_held(rec)
    comp, ok = gate(rec)
    assert ok and isinstance(comp, FlightController) and (comp.mcu, comp.uarts, comp.motor_outputs, comp.cells_min, comp.cells_max) == ("STM32F722RET6", 5, 8, 3, 6)
    assert comp.firmware_support == ["betaflight", "inav"] and [(b.voltage_v, b.current_a) for b in comp.bec] == [(3.3, 0.3), (4.5, 0.5), (5.0, 3.0), (12.0, 3.0)]


def test_a_product_page_and_a_path_the_site_does_not_have_are_held():
    overview = fixture_text(HOST, "t8s_excerpt.html")
    assert specs_tabs(overview) == [T8S_SPECS]  # the T8S page's Specs tab: the page discovery files for the menu's T8S(BT)
    rec = RADIOLINK.parse_specs(capture(EN + "t8s", "t8s_excerpt.html"), fixture_bytes(HOST, "t8s_excerpt.html"), "radio", "T8S(BT)", "T8S(BT)")
    assert is_held(rec) == f"the page's own Specs tab names {T8S_SPECS}, not this page, so this page is not filed as the product's specification"
    catch = RADIOLINK.parse_specs(capture(CATCH_ALL, "sitemap-xml_catch-all_excerpt.html"), fixture_bytes(HOST, "sitemap-xml_catch-all_excerpt.html"),
                                  "radio", "T8S(BT)", "T8S(BT)")
    assert is_held(catch) == NO_SPECS_TAB and catch.fields == {} and "<title>RadioLink-Official Website</title>" in fixture_text(HOST, "sitemap-xml_catch-all_excerpt.html")
    assert same_page("https://radiolink.com/en/T8S_specifications/", T8S_SPECS) and not same_page(EN + "t8s", T8S_SPECS)


# ---------------------------------------------------------------- the readings' rules, on synthetic rows
def test_frequencies_are_read_by_their_printed_units_and_a_band_is_read_never_chosen():
    assert frequencies("2.4GHz ISM band(2400MHz~2483.5MHz)") == ([2400.0], [(2400.0, 2483.5)])
    assert frequencies("915MHz FCC/ 868MHz EU") == ([915.0, 868.0], [])
    assert frequencies("868/915MHz") == ([868.0, 915.0], []) and frequencies("2400~2483.5MHz") == ([], [(2400.0, 2483.5)])
    assert frequencies("5.8GHz, 5.8 GHz") == ([5800.0], []) and frequencies("67 channels, 400KHz, 38kbps, -104dBm") == ([], [])
    fhss = "FHSS 67 channels pseudo-random frequency hopping"
    one = parse_synthetic({"Weight:": "5g", "Spread Spectrum:": fhss, "Signals:": "SBUS&PPM&PWM", "Output Frequency:": "2.4GHz ISM band(2400MHz~2483.5MHz)"}, "receiver")
    assert not is_held(one) and one.fields == {"mass_g": 5.0, "protocol": fhss, "output_protocol": "SBUS&PPM&PWM", "band_mhz": 2400.0}
    named = parse_synthetic({"Product Name:": "ELRS 868MHz Receiver", "Weight:": "1g", "Output Frequency:": "915MHz FCC/ 868MHz EU", "Protocol:": "CRSF"}, "receiver")
    assert not is_held(named) and named.fields == {"mass_g": 1.0, "protocol": "ELRS", "output_protocol": "CRSF", "band_mhz": 868.0}
    unnamed = parse_synthetic({"Product Name:": "ELRS Receiver", "Weight:": "1g", "Output Frequency:": "915MHz FCC/ 868MHz EU"}, "receiver")
    assert "band_mhz" not in unnamed.fields and is_held(unnamed) == "the page gives no band_mhz, which a receiver record needs"
    assert ("band_mhz left out: 'Output Frequency: 915MHz FCC/ 868MHz EU' prints 2 bands (915, 868 MHz) and the product's name prints none of them "
            "alone") in unnamed.notes
    limits = parse_synthetic({"Weight:": "1g", "Spread Spectrum:": "DSSS & FHSS", "Output Frequency:": "2400MHz~2483.5MHz"}, "receiver")
    assert "band_mhz left out: 'Output Frequency: 2400MHz~2483.5MHz' prints no band inside the limits it prints" in limits.notes and is_held(limits)
    outside = parse_synthetic({"Weight:": "1g", "Spread Spectrum:": fhss, "Output Frequency:": "5.8GHz (2400MHz~2483.5MHz)"}, "receiver")
    assert "band_mhz" not in outside.fields and is_held(outside)
    radio = parse_synthetic({"Spread Spectrum:": fhss, "Output Frequency:": "915MHz FCC/ 868MHz EU"}, "radio")
    assert radio.fields == {"protocol": fhss, "bands_mhz": [915.0, 868.0]} and not is_held(radio)  # a handset's list holds every band it prints


def test_a_receiver_whose_page_names_no_link_is_held_and_its_crsf_is_never_filed_as_the_link():
    """Synthetic: an ELRS receiver page whose name and compatible transmitters do not say ELRS (the saved menu's ER16(2.4G) could print
    so): 'Protocol: CRSF' is the serial line to the flight controller, never the link, and 'LoRa(CSS)' is a modulation, so no protocol
    is filed and the record is held; a handset whose spread spectrum names neither FHSS nor DSSS gets no protocol either."""
    rec = parse_synthetic({"Weight:": "1g", "Protocol:": "CRSF", "Spread Spectrum:": "LoRa(CSS)", "Output Frequency:": "2.4GHz"}, "receiver", "ER16(2.4G)")
    assert "protocol" not in rec.fields and "output_protocol" not in rec.fields and is_held(rec) == "the page gives no protocol, which a receiver record needs"
    assert rec.unmapped["Protocol:"] == "CRSF" and rec.fields["band_mhz"] == 2400.0
    handset = parse_synthetic({"Weight:": "300g", "Spread Spectrum:": "LoRa(CSS)", "Output Frequency:": "2.4GHz"}, "radio")
    assert "protocol" not in handset.fields and is_held(handset) == "the page gives no protocol, which a radio record needs"


def test_a_dimension_row_gives_the_one_box_it_prints_in_millimetres():
    """Synthetic rows: a box in millimetres or centimetres, bare figures beside their inches, words before it; a row of two sides
    ('20*11mm(0.79"*0.43")', the ELRS receiver's) gives none and stays unmapped."""
    for printed, box in (('41.5*21.5*11.5mm (1.63” *0.85” *0.45”)', (41.5, 21.5, 11.5)), ("41.5x21.5x11.5 mm", (41.5, 21.5, 11.5)),
                         ('20*11mm(0.79"*0.43")', None), ("4.2*3.1*1.5cm", (42.0, 31.0, 15.0)), ("About 162.5*95.5*57mm", (162.5, 95.5, 57.0)),
                         ('45*32*15(1.77"*1.26"*0.59")', (45.0, 32.0, 15.0)), ("L*W*H =35*24*13.5mm (1.38” *0.94” *0.53”)", (35.0, 24.0, 13.5))):
        rec = parse_synthetic({"Size:": printed, "Weight:": "7g", "Spread Spectrum:": "FHSS", "Output Frequency:": "2.4GHz"}, "receiver")
        assert rec.fields.get("dims") == (None if box is None else dict(zip(("l_mm", "w_mm", "h_mm"), box))), printed
        assert (rec.unmapped.get("Size:") == printed) is (box is None), printed


def test_only_the_fields_of_the_category_are_kept_and_the_rows_behind_the_rest_stay_unmapped():
    """Synthetic: a receiver's supply voltage ('4-9V DC', '3-15V'), which names no cell count (CAT-028), is no receiver field and stays
    unmapped as printed; a GPS keeps the fields of its model only."""
    rec = parse_synthetic({"Weight:": "7g", "Input Voltage:": "4-9V DC", "Operating Voltage:": "3-15V", "Spread Spectrum:": "FHSS", "Output Frequency:": "2.4GHz"},
                          "receiver")
    assert set(rec.fields) == {"mass_g", "protocol", "band_mhz"} and not is_held(rec)
    assert (rec.unmapped["Input Voltage:"], rec.unmapped["Operating Voltage:"]) == ("4-9V DC", "3-15V")
    assert not any("cells_min" in n for n in rec.notes)  # nothing read from the voltages, so nothing to leave out
    gps = parse_synthetic({"Weight:": "23g", "Input Voltage:": "5V", "Processor:": "a chip"}, "gps", "SE100(M10N)")
    assert gps.fields == {"mass_g": 23.0} and not is_held(gps) and {"Input Voltage:", "Processor:"} <= set(gps.unmapped)


# ---------------------------------------------------------------- end to end
def test_refresh_specs_and_promote_take_the_saved_pages_into_the_sourced_catalogue(tmp_path, capsys):
    """Discovery on the saved home page, then `jobs.refresh_specs` over the 39 pages it files (fake session: the three saved
    specification pages; every other URL answers 404 and is marked gone), then the engine's promote: the T8S radio and the ELRS
    receiver reach the sourced catalogue with RadioLink provenance; the F722 is reported held with its reason and never written."""
    sess = FakeSession()
    sess.add(HOME, 200, fixture_bytes(HOST, "home_excerpt.html"))
    for url, (fixture, _category, _name) in PAGES.items():
        sess.add(url, 200, fixture_bytes(HOST, fixture))
    rt = runtime(tmp_path, sess)
    assert jobs.discover("radiolink", rt=rt)["added"] == 39
    rep = jobs.refresh_specs("radiolink", rt=rt)
    assert (rep["due"], rep["fetched"], rep["gone"], rep["candidates"], rep["errors"]) == (39, 3, 36, 2, [])
    assert [(h["url"], h["why"]) for h in rep["held"]] == [(F722_SPECS, F722_HELD)]
    out = tmp_path / "sourced"
    assert ingest_main(["promote", "--candidates", str(Path(rep["candidates_file"]).parent), "--out", str(out)]) == 0
    assert "promoted 2, held 0" in capsys.readouterr().out
    cat = Catalogue.load_dir(out, allow_unsourced=False)
    assert sorted(cat.components) == sorted(parse(u).component_id() for u in (T8S_SPECS, ELRS_SPECS)) and all(cat.is_sourced(c) for c in cat.components.values())
    assert {s.licence.value for s in cat.sources.values()} == {"unknown"} and not cat.licence_audit()


def test_every_field_carries_the_radiolink_page_as_its_source_and_the_rows_terms():
    for url in (T8S_SPECS, ELRS_SPECS):
        rec = parse(url)
        d = rec.to_component_dict()
        assert rec.source is not None and rec.capture is not None and rec.source.url == url and rec.source.publisher == "RadioLink"
        assert rec.source.publisher_class == PublisherClass.MANUFACTURER and rec.capture.sha256 == CAPTURES[PAGES[url][0]][0]
        assert (rec.source.terms.value, rec.source.licence.value, rec.source.cost.value, rec.source.robots.value) == ("silent", "unknown", "free", "allowed")
        assert set(d["provenance"]) == set(rec.fields), url
        for field, p in d["provenance"].items():
            assert p == {"source_id": rec.source.id, "derivation": "parsed_html", "retrieved_at": "2026-11-09"}, (url, field)


def test_the_elrs_receiver_pairs_with_an_elrs_handset_on_its_band_and_never_with_a_crossfire_one():
    """The planner's pairing rule (`_radio_fits`: the same protocol, a band within 5 %) on the saved receiver and synthetic handsets:
    filed as CRSF, the receiver would pair with a Crossfire handset on 868/915 MHz, which cannot bind it."""
    rx = gate(parse(ELRS_SPECS))[0]
    assert isinstance(rx, Receiver)

    def handset(protocol: str, bands: list[float]) -> GroundItem:
        return GroundItem(id="RF-RAD-SYNTH01", category=Category.RADIO, brand="Synthetic", mpn="H1", name="Synthetic handset", protocol=protocol, bands_mhz=bands)

    assert _radio_fits(handset("ELRS", [915.0]), rx) and _radio_fits(handset("ELRS", []), rx)
    assert not _radio_fits(handset("CRSF", [868.0, 915.0]), rx) and not _radio_fits(handset("ELRS", [2400.0]), rx)
    assert not _radio_fits(gate(parse(T8S_SPECS))[0], rx)  # the T8S speaks RadioLink's FHSS link


# ---------------------------------------------------------------- the saved pages
def test_the_fixture_folder_holds_the_saved_pages_each_with_its_readme_row():
    assert sorted(p.name for p in (FIXTURES / HOST).iterdir()) == sorted(CAPTURES)
    rows = [line for line in (FIXTURES / "README.md").read_text().splitlines() if line.startswith("| `radiolink.com/")]
    assert [r.split("`")[1] for r in rows] == [f"radiolink.com/{name}" for name in CAPTURES]  # in read order
    for row, (name, (sha, url, at, size, _final)) in zip(rows, CAPTURES.items(), strict=True):
        assert f"`catalog_data/raw/www.radiolink.com/{sha[:8]}…" in row and f"{at[:10]} {at[11:19]} UTC" in row and url in row, name
        assert f"({len(fixture_bytes(HOST, name)):,} B" in row and (name == "robots.txt" or f"{size:,} B" in row), name
    for name in CAPTURES:
        if name != "robots.txt":
            kept = fixture_text(HOST, name)
            assert kept.startswith("<!doctype html>" + OMITTED + "<title>") and "<script" not in kept, name


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name; its row in
    index.jsonl gives the URL, the status, the time, the size and the final URL), robots.txt is kept whole, and every other fixture is
    passages of its capture, each found once, in page order."""
    assert RAW is not None
    index = {r["sha256"]: r for r in reversed(list(map(json.loads, (RAW / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row
    for name, (sha, url, at, size, final) in CAPTURES.items():
        body = next(RAW.glob(f"{sha}.*")).read_bytes()
        assert hashlib.sha256(body).hexdigest() == sha and len(body) == size, name
        row = index[sha]
        assert (row["url"], row["status"], row["fetched_at"], row["size"], row["headers"]["x-final-url"]) == (url, 200, at, size, final), name
        kept = fixture_bytes(HOST, name)
        if name == "robots.txt":
            assert kept == body
            continue
        pieces = kept.split(OMITTED.encode())
        assert all(body.count(p) == 1 for p in pieces), name
        assert [body.index(p) for p in pieces] == sorted(body.index(p) for p in pieces), name


@on_the_captures
def test_the_saved_home_page_links_no_terms_and_the_saved_sitemap_path_is_the_catch_all_page():
    """The terms verdict on the whole captures: no link of the home page names terms, conditions, privacy, a legal page, a disclaimer or
    cookies, by its text or its URL, and its footer's rights line is the one the row quotes; /sitemap.xml gave the catch-all page,
    with no urlset, no table and no Specs tab. The menu read from the whole home page files what its excerpt files."""
    assert RAW is not None
    home = (RAW / f"{CAPTURES['home_excerpt.html'][0]}.html").read_text(encoding="utf-8")
    links = re.findall(r"<a\b[^>]*?href=\"([^\"]*)\"[^>]*>(.*?)</a>", home, flags=re.S)
    assert len(links) > 150
    for href, text in links:
        assert not re.search(r"terms|privacy|legal|condition|disclaim|cookie", f"{href} {page_text(text)}", re.I), href
    assert page_text(home).count("Copyright © 2025 RadioLink All Rights Reserved.") == 1
    assert RADIOLINK.index_entries(home, HOME) == RADIOLINK.index_entries(fixture_text(HOST, "home_excerpt.html"), HOME)
    catch = (RAW / f"{CAPTURES['sitemap-xml_catch-all_excerpt.html'][0]}.html").read_text(encoding="utf-8")
    assert "<urlset" not in catch and "<table" not in catch and ">Specs</a>" not in catch
