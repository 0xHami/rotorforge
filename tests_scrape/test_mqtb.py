"""SCR-038: the miniquadtestbench reader and the 3 to 7 inch leg of the propulsion validation, on saved pages.

Every page here was fetched once on 2026-11-07 through the acquisition layer (register, robots at its 10 s crawl delay, pacing,
capture) and is kept as a verbatim excerpt under fixtures/miniquadtestbench.com/ (README there): the motors index, three motor
test pages (one linking its full results page, one linking a Google spreadsheet, one dyno test) and four full results pages.
Discovery walks the index to each test page; a test page links its full results page; each results page yields one table per
propeller with the propeller, voltage and points as printed; what the page does not state is held with the reason, one test per
reason; the tables join `physics.validation.residual_report` with the page's stated atmosphere, and the residuals are pinned by
size class. Pages changed in a test (a propeller name blanked, a row repeated, a table added from the page's own header and row,
cells emptied, a chart removed or renamed, a title blanked, the tables cut out) are built here from the saved ones. Nothing here
opens the network (the conftest blocks sockets)."""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine import Policy
from rotorforge_engine.catalog.access import check_access
from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page
from rotorforge_engine.catalog.ingest.kde_pdf import parse_kde_performance
from rotorforge_engine.catalog.ingest.mqtb_html import TABLE_HELD, motor_identity, page_air_density, prop_size, results_page, validation_cases
from rotorforge_engine.physics.motor import MotorModel
from rotorforge_engine.physics.validation import PointResidual, coefficient_residuals, diameter_class, fallback_residuals, residual_report, summarise
from rotorforge_engine.schema.components import parse_component
from rotorforge_engine.schema.provenance import Derivation, PublisherClass
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import adapter_for_url, host_class_of
from rotorforge_scrape.adapters.databases import MQTB
from rotorforge_scrape.adapters.databases.mqtb import INDEX, maker_brands
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

HOST = "miniquadtestbench.com"
WWW = f"www.{HOST}"
SITE = f"https://{WWW}/"
NOW = datetime(2026, 11, 8, 12, 0, tzinfo=UTC)
FETCHED = date(2026, 11, 7)
FIVE33 = SITE + "five33-headsup-2207-1950kv.html"
EMAX_SHEET = SITE + "emax-rs2205-2600kv.html"
ROTORX_DYNO = SITE + "rotorx-rx1404-3600kv.html"
PAGE_2 = SITE + "motors/?page=2"
ENGINE_FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ingest"


def results_url(uid: int) -> str:
    return f"{SITE}assets/components/motordata/motorinfo.php?uid={uid}"


def results_html(uid: int) -> str:
    return fixture_text(HOST, f"motorinfo_uid{uid}_excerpt.html")


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=FETCHED, content_type="text/html; charset=UTF-8", sha256="0" * 64, path="/tmp/x.html")


def blank_name(html: str, row: str) -> str:
    """The page with the propeller name of one saved row blanked; `row` is the row's opening as the page prints it."""
    assert html.count(row) == 1, row
    return html.replace(row, row.replace(row[row.index("<td>") + 4:row.index("</td>")], "", 1))


ROW = re.compile(r"<tr>(?:(?!</tr>).)*</tr>", re.S)  # a data row as the results pages print it (their header rows carry a class)


def swap(html: str, old: str, new: str) -> str:
    """The page with the one occurrence of `old` replaced by `new`."""
    assert html.count(old) == 1, old
    return html.replace(old, new)


def chart_div(us: int) -> str:
    """The chart div a results page prints above a throttle table, as printed."""
    return f'<div id="summaryChart{us}" class="chart"><!-- Plotly chart will be drawn inside this DIV --></div>'


def drop_charts(html: str, *us: int) -> str:
    """The page without the chart divs named by their microseconds."""
    for u in us:
        html = swap(html, chart_div(u), "")
    return html


def row_with(html: str, opening: str) -> str:
    """The one data row (`<tr>` to `</tr>`) of the page that holds `opening` as printed."""
    [row] = [r for r in ROW.findall(html) if opening in r]
    assert html.count(row) == 1
    return row


def edit_rows(html: str, prop: str, edit: Callable[[str], str]) -> str:
    """The page with `edit` applied to each data row whose propeller cell prints `prop` as the page does (double spaces kept): its
    one row in each of the page's five throttle tables."""
    rows = [r for r in ROW.findall(html) if r.split("</td>", 1)[0].endswith(f"<td>{prop}")]
    assert len(rows) == 5, (prop, len(rows))
    for r in rows:
        html = swap(html, r, edit(r))
    return html


def blank_cells(css: str) -> Callable[[str], str]:
    """An edit that empties every `<td class="<css>">` cell of a row."""
    return lambda row: re.sub(rf'(<td class="{css}">)[^<]*(</td>)', r"\1\2", row)


# the motors index, page 1 (saved 2026-11-07): each post's test page, title and 'KV - Weight - Stator' line as printed
INDEX_POSTS = [
    ("five33-headsup-2207-1950kv.html", "Five33 Headsup 2207 1950KV", "KV: 1845kv - Weight: 29.3g - Stator Width: 22mm - Stator Height: 7mm"),
    ("quadstandardlabs-cinematic-2207-1750kv.html", "Quad Standard Labs Cinematic 2207 1750KV", "KV: 1702kv - Weight: 33g - Stator Width: 22mm - Stator Height: 7mm"),
    ("hypetrain-cricket-2306.6-2550kv.html", 'Hypetrain "Cricket" 2306.6 2550kv', "KV: 2550kv - Weight: 32.2g - Stator Width: 23mm - Stator Height: 6.6mm"),
    ("amaxinno-2207.5-2500kv-1800kv.html", "AMAXInno 2207.5 2500kv/1800kv", "KV: 2480kv - Weight: 32.4g - Stator Width: 22mm - Stator Height: 7.5mm"),
    ("hglrc-forward-fd2408-2500kv.html", "HGLRC Forward FD2408 2500kv", "KV: 2480kv - Weight: 38.4g - Stator Width: 24mm - Stator Height: 8mm"),
    ("t-motor-f60-pro-ii-pro-iii-2500kv.html", "T-Motor F60 Pro II/Pro III 2500kv", "KV: 2425kv - Weight: 33.2g - Stator Width: 22mm - Stator Height: 7mm"),
    ("rcinpower-gts-v2-pro-2207-2750kv.html", "RCINPower GTS v2 Pro 2207.5 2750kv", "KV: 2800kv - Weight: 32.4g - Stator Width: 22mm - Stator Height: 7.65mm"),
    ("karearea-toa-2207-2650kv.html", "Karearea Toa 2207 2650kv", "KV: 2700kv - Weight: 33.8g - Stator Width: 22mm - Stator Height: 7mm"),
    ("geprc-speedx-gr2306-2450kv.html", "GepRC SpeedX GR2306 2450kv", "KV: 2430kv - Weight: 33.9g - Stator Width: 23mm - Stator Height: 6mm"),
    ("dys-sunfun-2207-2400kv.html", "DYS SunFun 2207 2400kv", "KV: 2325kv - Weight: 33.4g - Stator Width: 22mm - Stator Height: 7mm"),
]

# each saved full results page: the name, Tested KV, Weight, Stator, and its tables as printed: (propeller, diameter, pitch, blades,
# the propeller's Max(V) on the 100 % table, the 100 % table's Avg Max(g)*), in the 100 % table's order
PAGES = {
    287: ("Five33 Headsup 2207 1950kv", 1845.0, 29.3, (22.0, 7.0), [
        ("Gemfan Hurricane 5.1x4.66x3", 5.1, 4.66, 3, 24.28, 1786.0), ("HQ R38 5.1x3.8x3", 5.1, 3.8, 3, 24.3, 1864.0), ("HQ 5x4x3GF", 5.0, 4.0, 3, 24.28, 1943.0),
        ("HQ v1s 5x4.3x3PC", 5.0, 4.3, 3, 24.3, 1960.0), ("HQ v1s 5x4.5x3", 5.0, 4.5, 3, 24.28, 2021.0)]),
    95: ("T-Motor F80 2408 2200kv 4S", 2135.0, 42.0, (24.0, 8.0), [
        ("GemFan 5x4.6BN", 5.0, 4.6, 2, 16.11, 1310.0), ("DAL 5x4.5x3HBN", 5.0, 4.5, 3, 16.1, 1317.0), ("Lumenier Buttercutter 5x5x3", 5.0, 5.0, 3, 16.09, 1319.0),
        ("HQ 5x4x4", 5.0, 4.0, 4, 16.07, 1339.0), ("HQ 5x4x6", 5.0, 4.0, 6, 16.09, 1497.0), ("HQ 6x4.5", 6.0, 4.5, 2, 16.09, 1617.0),
        ("KingKong 6x4", 6.0, 4.0, 2, 16.08, 1655.0), ("HQ 6x4.5x3", 6.0, 4.5, 3, 16.09, 1887.0)]),
    32: ("Emax RS2205S 2600kv", 2600.0, 29.0, (22.0, 5.0), [
        ("HQ 4x4BN", 4.0, 4.0, 2, 16.1, 854.0), ("HQ 4x4.5BN", 4.0, 4.5, 2, 16.1, 973.0), ("HQ 4x4x3BN", 4.0, 4.0, 3, 16.09, 1013.0), ("DAL 4x4.5x3BN", 4.0, 4.5, 3, 16.11, 1143.0),
        ("HQ 5x4GF", 5.0, 4.0, 2, 16.12, 1244.0), ("GemFan 5x4.5HBN", 5.0, 4.5, 2, 16.1, 1362.0), ("HQ 5x4x3GF", 5.0, 4.0, 3, 16.09, 1400.0),
        ("DAL 5x4.5x3HBN", 5.0, 4.5, 3, 16.11, 1457.0), ("Lumenier Buttercutter 5x5x3", 5.0, 5.0, 3, 16.11, 1516.0)]),
    102: ("Turnigy D2826-6 2200kv 3S", 2140.0, 45.0, (22.0, 12.0), [
        ("GemFan 5x4.6BN", 5.0, 4.6, 2, 12.19, 814.0), ("Lumenier Buttercutter 5x5x3", 5.0, 5.0, 3, 12.18, 816.0), ("DAL 5x4.5x3HBN", 5.0, 4.5, 3, 12.17, 818.0),
        ("HQ 5x4x4", 5.0, 4.0, 4, 12.18, 856.0), ("APC Electric 6x5.5E", 6.0, 5.5, 2, 12.18, 886.0), ("HQ 5x4x6", 5.0, 4.0, 6, 12.15, 935.0),
        ("KingKong 6x4", 6.0, 4.0, 2, 12.15, 952.0), ("HQ 6x4.5", 6.0, 4.5, 2, 12.19, 1026.0), ("HQ 6x4.5x3", 6.0, 4.5, 3, 12.18, 1188.0)]),
}

# one propeller per page with every row as printed: (throttle %, thrust g, amps, volts, RPM, watts, g/W); the 100 % row is the
# averaged columns (Avg Max(g)*, Avg Max(A)*, Avg Min(V)*, RPM Avg Max*) with its watts and g/W; IDLE is 10 %
ROWS = {
    (287, "HQ v1s 5x4.3x3PC"): [(10, 71, 1.92, 24.27, 6724, 47, 1.5), (25, 251, 3.76, 24.26, 12733, 91, 2.8), (50, 720, 10.55, 24.16, 21541, 255, 2.8),
                                (75, 1352, 24.27, 23.94, 29822, 581, 2.3), (100, 1960, 42.79, 23.74, 36535, 1016, 1.9)],
    (95, "KingKong 6x4"): [(10, 39, 1.06, 16.06, 4775, 17, 2.3), (25, 160, 2.52, 16.03, 9325, 40, 3.9), (50, 497, 7.76, 15.94, 15720, 124, 4),
                           (75, 1004, 18.28, 15.75, 21565, 288, 3.5), (100, 1655, 37.24, 15.41, 26888, 574, 2.9)],
    (32, "HQ 4x4x3BN"): [(10, 28, 1.06, 16.06, 5705, 17, 1.6), (25, 109, 2.41, 16.03, 11149, 39, 2.8), (50, 326, 7.02, 15.93, 19237, 112, 2.9),
                         (75, 635, 15.93, 15.75, 26834, 251, 2.5), (100, 1013, 29.94, 15.46, 34209, 463, 2.2)],
    (102, "APC Electric 6x5.5E"): [(10, 24, 0.73, 12.12, 3565, 9, 2.7), (25, 101, 2.2, 12.1, 6898, 27, 3.8), (50, 307, 6.79, 12.01, 11596, 82, 3.8),
                                   (75, 589, 14.97, 11.86, 15864, 178, 3.3), (100, 886, 28.46, 11.68, 19261, 332, 2.7)],
}
FIELDS = ("throttle_pct", "thrust_g", "current_a", "voltage_v", "rpm", "power_w", "efficiency_g_w")
BRAND_HELD = ("the page prints the motor as one name, '{}', and its leading words are no brand of the registered manufacturer adapters, so the brand cannot "
              "be told from the model; capture saved, a human names the part")


def serve(sess: FakeSession, *urls: str) -> None:
    """The saved pages at their own URLs; anything else answers the fake's 404."""
    pages = {INDEX: "motors_excerpt.html", FIVE33: "five33-headsup-2207-1950kv_excerpt.html", EMAX_SHEET: "emax-rs2205-2600kv_excerpt.html",
             ROTORX_DYNO: "rotorx-rx1404-3600kv_excerpt.html", **{results_url(u): f"motorinfo_uid{u}_excerpt.html" for u in PAGES}}
    for u in urls:
        sess.add(u, 200, fixture_bytes(HOST, pages[u]), "text/html; charset=UTF-8")


def runtime(tmp_path, sess):
    return make_runtime(tmp_path, sess, now=NOW, robots_texts={WWW: fixture_text(HOST, "robots.txt")})


def test_the_adapter_is_built_on_the_index_seed_and_the_register_and_robots_let_it_read():
    """Built with the motors index as its one seed; the register row (terms silent, robots allowed, free) permits the host; the saved
    robots.txt allows every path for every agent and asks for the 10 s crawl delay the pacer honours."""
    assert MQTB.status == "built" and MQTB.seeds == (INDEX,) == ("https://www.miniquadtestbench.com/motors/",) and MQTB.kind == "database"
    assert MQTB.publisher_class is PublisherClass.PRO_DATABASE and MQTB.extra["crawl_delay_s"] == 10.0 and host_class_of(WWW) == "database"
    rule = Register().check(INDEX)
    assert rule.terms.value == "silent" and rule.robots.value == "allowed" and rule.cost.value == "free"
    assert check_access(results_url(287)).terms.value == "silent"
    robots = Robots.parse(fixture_text(HOST, "robots.txt"))
    assert robots.crawl_delay() == 10.0 and robots.allowed(INDEX) and robots.allowed(results_url(287))
    assert MQTB.is_product_url(FIVE33) and MQTB.is_product_url(results_url(95)) and not MQTB.is_product_url("https://docs.google.com/spreadsheets/d/x/edit")
    assert adapter_for_url(results_url(95)) is MQTB and adapter_for_url(FIVE33) is MQTB


def test_discovery_walks_the_saved_index_to_each_motor_test_page(tmp_path):
    """The saved first index page lists ten motor test pages: each is filed as a product record with the index's title and its
    'KV - Weight - Stator' line, the index as its parent. The page's '>>' control names page 2, which discovery asks for next
    (the fake answers 404, so the walk stops there and says why); a page without the control ends the walk."""
    sess = FakeSession()
    serve(sess, INDEX)
    rt = runtime(tmp_path, sess)
    rep = jobs.discover("mqtb", rt=rt)
    assert rep["added"] == 10 and rep["errors"] == [f"{PAGE_2}: HTTP 404"] and sess.urls() == [INDEX, PAGE_2]
    fr = Frontier(rt.settings.frontier_dir, "mqtb")
    assert sorted(fr.records) == sorted(SITE + slug for slug, _, _ in INDEX_POSTS)
    for slug, title, line in INDEX_POSTS:
        rec = fr.records[SITE + slug]
        assert rec.kind == "product" and rec.parent_url == INDEX, slug
        assert rec.meta == {"category": "motor", "mpn": title.upper(), "title": title, "index_page": INDEX, "index_line": line}, slug
    html = fixture_text(HOST, "motors_excerpt.html")
    assert MQTB.pager(html, INDEX, 1) == PAGE_2
    last = html.replace('<li class="control"><a href="motors/?page=2">&gt;&gt;</a></li>', "")
    assert MQTB.pager(last, INDEX, 1) is None and len(MQTB.index_entries(last, INDEX)) == 10


def test_a_test_page_links_its_full_results_page_and_the_others_say_why_they_file_nothing():
    """The Five33 test page links its full results page (motorinfo.php?uid=287) and files nothing itself; the Emax RS2205 page links a
    Google spreadsheet and the RotorX RX1404 page is a dyno test: each gives one held record naming why."""
    five33 = fixture_text(HOST, "five33-headsup-2207-1950kv_excerpt.html")
    assert MQTB.linked_pages(five33, FIVE33) == [results_url(287)]
    assert MQTB.parse_many(capture(FIVE33), five33.encode(), "motor", "FIVE33 HEADSUP 2207 1950KV", "Five33 Headsup 2207 1950KV") == []
    sheet = fixture_bytes(HOST, "emax-rs2205-2600kv_excerpt.html")
    assert MQTB.linked_pages(sheet.decode(), EMAX_SHEET) == []
    [held] = MQTB.parse_many(capture(EMAX_SHEET), sheet, "motor", "EMAX RS2205 2600KV", "Emax RS2205 2600kv")
    assert is_held(held) == ("the test page links its full results on docs.google.com "
                             "(https://docs.google.com/spreadsheets/d/1SWG84xFVaz3w1P0SbiI9JtoIXjKydGsAaVgPbavu6sg/edit?usp=sharing), not on miniquadtestbench.com; nothing is filed from it")
    dyno = fixture_bytes(HOST, "rotorx-rx1404-3600kv_excerpt.html")
    [held] = MQTB.parse_many(capture(ROTORX_DYNO), dyno, "motor", "ROTORX RX1404 3600KV", "RotorX RX1404 3600kv")
    assert is_held(held) == ("a dyno test page: its chart (https://www.miniquadtestbench.com/assets/dyno/dyno_results/RotorX RX1404 3600.html) draws torque and thrust "
                             "against RPM with no voltage or current; the reader files bench tables of thrust, current, power and RPM")


@pytest.mark.parametrize("uid", sorted(PAGES))
def test_each_saved_results_page_yields_its_tables_with_the_propeller_voltage_and_points_as_printed(uid):
    """One table per propeller of the page's 100 % table, in its order: the name as printed (spaces collapsed), diameter, pitch and
    blades from the name, the propeller's Max(V) as the table voltage, five points from IDLE (10 %) to 100 %; one propeller per page
    is checked row by row against the page. Nothing is held on the four saved pages."""
    name, tested_kv, weight, stator, tables = PAGES[uid]
    page = results_page(results_html(uid))
    assert (page["name"], page["tested_kv"], page["weight_g"], page["stator_mm"]) == (name, tested_kv, weight, stator)
    assert page["held"] == [] and page["notes"] == []
    assert page["atmosphere"] == {"pressure_inhg": (29.0, 30.0), "temperature_f": (70.0, 74.0), "humidity_pct": (50.0, 60.0)}
    assert page["environment"][:6] == ["XRotor 40A ESC", "Timing: Med-high", "Dither: 7", "PWM: Damped Light", "Venom 60A Power Supply", "2Farad Caps x2 in Series"]
    got = [(t["prop_name"], t["prop_diameter_in"], t["prop_pitch_in"], t["prop_blades"], t["voltage_v"], t["points"][-1]["thrust_g"]) for t in page["tables"]]
    assert got == tables
    assert all([p["throttle_pct"] for p in t["points"]] == [10.0, 25.0, 50.0, 75.0, 100.0] for t in page["tables"])
    [(_, prop)] = [k for k in ROWS if k[0] == uid]
    table = next(t for t in page["tables"] if t["prop_name"] == prop)
    assert table["points"] == [dict(zip(FIELDS, map(float, row), strict=True)) for row in ROWS[(uid, prop)]]


def test_the_four_pages_hold_31_tables_of_155_points_from_4_to_6_inches():
    """Across the four saved pages: 31 tables (5, 8, 9 and 9), 155 points, diameters 4.0, 5.0, 5.1 and 6.0 in; two, three, four and six
    blades; a name that prints diameter x pitch only is two-blade, a third factor is the blade count."""
    tables = [t for uid in PAGES for t in results_page(results_html(uid))["tables"]]
    assert [len(results_page(results_html(uid))["tables"]) for uid in PAGES] == [5, 8, 9, 9]
    assert len(tables) == 31 and sum(len(t["points"]) for t in tables) == 155
    assert sorted({t["prop_diameter_in"] for t in tables}) == [4.0, 5.0, 5.1, 6.0] and sorted({t["prop_blades"] for t in tables}) == [2, 3, 4, 6]
    assert prop_size("HQ v1s 5x4.3x3PC") == (5.0, 4.3, 3) and prop_size("GemFan 5x4.6BN") == (5.0, 4.6, 2) and prop_size("APC Electric 6x5.5E") == (6.0, 5.5, 2)
    assert prop_size("HQ 5x4x6") == (5.0, 4.0, 6) and prop_size("RotorX 3044T") is None and prop_size("HQ R38") is None


def test_records_take_brand_model_and_kv_from_the_page_and_hold_a_name_without_a_registered_brand():
    """T-Motor F80 and Emax RS2205S begin with brands of registered manufacturer adapters: one motor record each, the MPN the rest of the
    name without the test's cell count, kv from the name, the tested KV unmapped, mass and stator from the motorInfo block, the tables
    with the page as source (professional_database, parsed_html). Five33 and Turnigy are no registered brand: held with the reason."""
    [tm] = MQTB.parse_many(capture(results_url(95)), results_html(95).encode(), "motor", "T-MOTOR F80 2408 2200KV 4S", None)
    assert is_held(tm) is None and (tm.brand, tm.mpn, tm.name) == ("T-Motor", "F80 2408 2200kv", "T-Motor F80 2408 2200kv 4S")
    assert tm.fields == {"kv": 2200.0, "mass_g": 42.0, "stator_dia_mm": 24.0, "stator_len_mm": 8.0} and len(tm.thrust_tables) == 8
    assert tm.unmapped["Tested KV"] == "2135kv" and tm.unmapped["test cells"] == "4S" and tm.unmapped["test environment"].startswith("XRotor 40A ESC; Timing: Med-high")
    assert tm.derivation is Derivation.PARSED_HTML and tm.source is not None and tm.source.url == results_url(95) and tm.source.publisher == "miniquadtestbench"
    assert tm.source.publisher_class is PublisherClass.PRO_DATABASE and tm.source.title == "MQTB - Motor Data: T-Motor F80 2408 2200kv 4S"
    assert "kv 2200 from the page's name 'T-Motor F80 2408 2200kv 4S'; the bench measured 2135 (Tested KV, unmapped)" in tm.notes
    comp = tm.to_component_dict()
    assert {k: v["derivation"] for k, v in comp["provenance"].items()} == dict.fromkeys(("kv", "mass_g", "stator_dia_mm", "stator_len_mm", "thrust_tables"), "parsed_html")
    assert comp["datasheet_url"] == results_url(95) and {t["provenance"]["source_id"] for t in comp["thrust_tables"]} == {tm.source.id}
    motor = parse_component(comp)
    assert motor.kv == 2200.0 and len(motor.thrust_tables) == 8 and motor.thrust_tables[6].prop_name == "KingKong 6x4" and motor.thrust_tables[6].voltage_v == 16.08
    [emax] = MQTB.parse_many(capture(results_url(32)), results_html(32).encode(), "motor", "EMAX RS2205S 2600KV", None)
    assert (emax.brand, emax.mpn, emax.fields["kv"], len(emax.thrust_tables)) == ("EMAX", "RS2205S 2600kv", 2600.0, 9) and "test cells" not in emax.unmapped
    for uid in (287, 102):
        [rec] = MQTB.parse_many(capture(results_url(uid)), results_html(uid).encode(), "motor", None, None)
        assert is_held(rec) == BRAND_HELD.format(PAGES[uid][0]) and rec.fields == {} and rec.thrust_tables == [], uid
    brands = maker_brands()
    assert {"T-Motor", "EMAX", "GEPRC", "KDE Direct"} <= set(brands) and "Five33" not in brands
    assert motor_identity("GepRC SpeedX GR2306 2450kv", brands) == {"brand": "GEPRC", "mpn": "SpeedX GR2306 2450kv", "kv": 2450.0, "cells": None}
    assert motor_identity("T-Motor F60 Pro II/Pro III 2500kv", brands) == {"brand": "T-Motor", "mpn": "F60 Pro II/Pro III 2500kv", "kv": 2500.0, "cells": None}
    assert motor_identity("Quad Standard Labs Cinematic 2207 1750KV", brands) == {"held": BRAND_HELD.format("Quad Standard Labs Cinematic 2207 1750KV")}
    assert motor_identity("AMAXInno 2207.5 2500kv/1800kv", ["AMAXInno"]) == {"held": "the name 'AMAXInno 2207.5 2500kv/1800kv' states 2 KVs; a record names one KV"}


def test_a_page_missing_a_propeller_name_is_held():
    """A row whose propeller name is blank cannot be joined to any table: it is held with its numbers and the reason, and the
    propeller's other rows still make its table; a page whose every name is blank states no table and its record is held; a name
    that states no diameter x pitch holds that propeller's table."""
    html = results_html(95)
    one = blank_name(html, '<tr><td>KingKong  6x4</td><td class="thrust">1004</td>')
    page = results_page(one)
    assert page["held"] == ["a row of the 75% table names no propeller (thrust (g) 1004, amps 18.28, volts 15.75, rpms 21565, watts 288, g/w 3.5): its run is not joined to any table"]
    king = next(t for t in page["tables"] if t["prop_name"] == "KingKong 6x4")
    assert len(page["tables"]) == 8 and [p["throttle_pct"] for p in king["points"]] == [10.0, 25.0, 50.0, 100.0]
    [rec] = MQTB.parse_many(capture(results_url(95)), one.encode(), "motor", None, None)
    assert is_held(rec) is None and len(rec.thrust_tables) == 8 and TABLE_HELD + page["held"][0] in rec.notes
    every = html
    for prop in ("GemFan  5x4.6BN", "DAL  5x4.5x3HBN", "Lumenier Buttercutter 5x5x3", "HQ  5x4x4", "HQ  5x4x6", "HQ  6x4.5", "KingKong  6x4", "HQ  6x4.5x3"):
        assert every.count(f"<td>{prop}</td>") == 5, prop
        every = every.replace(f"<td>{prop}</td>", "<td></td>")
    blank = results_page(every)
    assert blank["tables"] == [] and len(blank["held"]) == 40 and all(h.startswith("a row of the ") for h in blank["held"])
    [rec] = MQTB.parse_many(capture(results_url(95)), every.encode(), "motor", None, None)
    why = is_held(rec)
    assert why is not None and why.startswith("no thrust table the page states in full: a row of the 100% table names no propeller (") and rec.fields == {}
    unsized = results_page(html.replace("<td>KingKong  6x4</td>", "<td>KingKong</td>"))
    assert "KingKong: the name states no diameter x pitch" in unsized["held"] and len(unsized["tables"]) == 7


IDLE_NO_LINE = ("the IDLE table states no throttle: its title is no percentage and its chart (summaryChart1100) is on no line the titled tables' "
                "charts draw: {}; its rows are not filed")


def test_a_table_without_a_chart_of_its_own_is_held_and_never_takes_an_earlier_tables_chart():
    """The T-Motor F80 page with the chart above its IDLE table removed: the chart above the 25 % table is that table's, so IDLE
    states no throttle and its rows are held with the reason; every propeller keeps its four runs at 25, 50, 75 and 100 % as
    printed and the record still files its eight tables. With the title blank as well, the held table is the untitled one. With
    IDLE's chart kept, IDLE is held when the titled tables' charts are off one line, when fewer than two of them carry a chart, or
    when they all name one signal."""
    html = results_html(95)
    no_chart = drop_charts(html, 1100)
    page = results_page(no_chart)
    held = "the IDLE table states no throttle: its title is no percentage and no chart of its own is drawn above it; its rows are not filed"
    assert page["held"] == [held] and page["notes"] == [] and len(page["tables"]) == 8
    assert all([p["throttle_pct"] for p in t["points"]] == [25.0, 50.0, 75.0, 100.0] for t in page["tables"])
    king = next(t for t in page["tables"] if t["prop_name"] == "KingKong 6x4")
    assert king["points"] == [dict(zip(FIELDS, map(float, row), strict=True)) for row in ROWS[(95, "KingKong 6x4")][1:]]
    [rec] = MQTB.parse_many(capture(results_url(95)), no_chart.encode(), "motor", None, None)
    assert is_held(rec) is None and len(rec.thrust_tables) == 8 and TABLE_HELD + held in rec.notes
    # the 25 % table wrapped in a div: the walk from IDLE ends at the div that holds it and never reaches its chart
    start = html.index("<table>", html.index(chart_div(1250)))
    end = html.index("</table>", start) + len("</table>")
    wrapped = results_page(drop_charts(html[:start] + '<div class="wrap">' + html[start:end] + "</div>" + html[end:], 1100))
    assert wrapped["held"] == [held] and [len(t["points"]) for t in wrapped["tables"]] == [4] * 8
    untitled = results_page(swap(no_chart, '<td class="title">IDLE</td>', '<td class="title"></td>'))
    assert untitled["held"] == [held.replace("the IDLE table", "the untitled table")] and len(untitled["tables"]) == 8
    off_line = results_page(swap(html, 'id="summaryChart1250"', 'id="summaryChart1260"'))
    assert off_line["held"] == [IDLE_NO_LINE.format("their charts are not on one straight line")] and len(off_line["tables"]) == 8
    lone = results_page(drop_charts(html, 2000, 1750, 1500))
    assert lone["held"] == [IDLE_NO_LINE.format("fewer than two titled tables carry a chart of their own")] and len(lone["tables"]) == 8
    one_signal = html
    for us in (1750, 1500, 1250):
        one_signal = swap(one_signal, f'id="summaryChart{us}"', 'id="summaryChart2000"')
    same = results_page(one_signal)
    assert same["held"] == [IDLE_NO_LINE.format("every titled table's chart names the same signal")] and len(same["tables"]) == 8
    assert all(len(t["points"]) == 4 for p in (untitled, off_line, lone, same) for t in p["tables"])


def test_a_propeller_printed_twice_in_one_table_is_held():
    """KingKong's 75 % row printed a second time in the 75 % table (the saved row, repeated): its two runs at one throttle cannot be
    told apart, so its table is held and the seven others stand; repeated in the 50 % table as well, both tables are named."""
    html = results_html(95)
    r75 = row_with(html, '<td>KingKong  6x4</td><td class="thrust">1004</td>')
    page = results_page(swap(html, r75, r75 + r75))
    assert page["held"] == ["KingKong 6x4: printed more than once in the 75% table; its runs cannot be told apart"]
    assert len(page["tables"]) == 7 and "KingKong 6x4" not in {t["prop_name"] for t in page["tables"]}
    r50 = row_with(html, '<td>KingKong  6x4</td><td class="thrust">497</td>')
    both = results_page(swap(swap(html, r75, r75 + r75), r50, r50 + r50))
    assert both["held"] == ["KingKong 6x4: printed more than once in the 75% and 50% tables; its runs cannot be told apart"] and len(both["tables"]) == 7


def test_a_propeller_whose_rows_fall_at_one_throttle_is_held():
    """A sixth table after IDLE, the 50 % table's header over KingKong's 50 % row (both as saved): KingKong has two rows at 50 % and
    its table is held, the seven others stand. IDLE's chart renamed to the 25 % table's (summaryChart1250) puts IDLE at 25 %: every
    propeller has two rows there, so every table is held and so is the record."""
    html = results_html(95)
    start = html.index("<table>", html.index(chart_div(1500)))
    header = html[start:html.index("</tr>", start) + len("</tr>")]
    r50 = row_with(html, '<td>KingKong  6x4</td><td class="thrust">497</td>')
    end = html.rindex("</table>") + len("</table>")
    page = results_page(html[:end] + header + r50 + "</table>" + html[end:])
    assert page["held"] == ["KingKong 6x4: the 50% and 50% tables each put a row at 50% throttle; its runs cannot be told apart"]
    assert len(page["tables"]) == 7 and "KingKong 6x4" not in {t["prop_name"] for t in page["tables"]}
    idle25 = swap(html, 'id="summaryChart1100"', 'id="summaryChart1250"')
    page = results_page(idle25)
    shared = [f"{prop}: the 25% and IDLE tables each put a row at 25% throttle; its runs cannot be told apart" for prop, *_ in PAGES[95][4]]
    assert page["tables"] == [] and page["held"] == shared
    [rec] = MQTB.parse_many(capture(results_url(95)), idle25.encode(), "motor", None, None)
    assert is_held(rec) == "no thrust table the page states in full: " + "; ".join(shared) and rec.fields == {} and rec.thrust_tables == []


def test_a_propeller_with_no_voltage_printed_is_held():
    """KingKong's volts cells emptied in all five tables (Avg Min(V)* and Max(V) on the 100 % row, Volts on the others): the page
    prints no voltage for its runs, so its table is held and the seven others stand. With only its Max(V) emptied, the table's
    voltage is the highest loaded volts it prints (16.06 V, at IDLE)."""
    html = results_html(95)
    page = results_page(edit_rows(html, "KingKong  6x4", blank_cells("volts")))
    assert page["held"] == ["KingKong 6x4: the page prints no voltage for its runs"]
    assert len(page["tables"]) == 7 and "KingKong 6x4" not in {t["prop_name"] for t in page["tables"]}
    r100 = row_with(html, '<td>KingKong  6x4</td><td class="thrust">1672</td>')
    page = results_page(swap(html, r100, swap(r100, '<td class="volts">16.08</td>', '<td class="volts"></td>')))
    king = next(t for t in page["tables"] if t["prop_name"] == "KingKong 6x4")
    assert page["held"] == [] and len(page["tables"]) == 8 and king["voltage_v"] == 16.06 and [p["voltage_v"] for p in king["points"]] == [16.06, 16.03, 15.94, 15.75, 15.41]


def test_a_propeller_whose_rows_print_no_thrust_is_held():
    """KingKong's thrust cells emptied in all five tables (Max(g) and Avg Max(g)* on the 100 % row, Thrust (g) on the others): no row
    prints its thrust, so its table is held and the seven others stand. One row without thrust (its 75 % row) is left out with a
    note, and the table keeps its four other points."""
    html = results_html(95)
    page = results_page(edit_rows(html, "KingKong  6x4", blank_cells("thrust")))
    assert page["held"] == ["KingKong 6x4: no row prints a thrust figure"]
    assert len(page["tables"]) == 7 and "KingKong 6x4" not in {t["prop_name"] for t in page["tables"]}
    r75 = row_with(html, '<td>KingKong  6x4</td><td class="thrust">1004</td>')
    page = results_page(swap(html, r75, blank_cells("thrust")(r75)))
    king = next(t for t in page["tables"] if t["prop_name"] == "KingKong 6x4")
    assert page["held"] == [] and page["notes"] == ["KingKong 6x4: 1 row(s) without a thrust figure left out"] and len(page["tables"]) == 8
    assert [p["throttle_pct"] for p in king["points"]] == [10.0, 25.0, 50.0, 100.0]


def test_a_page_that_prints_no_throttle_table_is_held():
    """The T-Motor F80 page with its five throttle tables cut out (the name, the motorInfo block and the environment kept): no table
    has a thrust column, so nothing is filed and the record is held with the reason."""
    html = results_html(95)
    cut = html[:html.index("<table")] + html[html.rindex("</table>") + len("</table>"):]
    page = results_page(cut)
    assert page["tables"] == [] and page["held"] == ["the page prints no throttle table with a thrust column"]
    assert (page["name"], page["weight_g"], page["stator_mm"]) == ("T-Motor F80 2408 2200kv 4S", 42.0, (24.0, 8.0))
    [rec] = MQTB.parse_many(capture(results_url(95)), cut.encode(), "motor", None, None)
    assert is_held(rec) == "no thrust table the page states in full: the page prints no throttle table with a thrust column"
    assert rec.fields == {} and rec.thrust_tables == []


def test_the_spec_refresh_reads_a_test_page_then_its_results_page_and_files_the_record(tmp_path):
    """Discovery files the ten test pages; the first refresh reads them (nine answer 404 in the fake), files the Five33 page's full results
    page under its name and writes nothing; the second refresh reads the results page, whose name begins with no registered brand: held.
    A results page of a registered brand (the T-Motor F80, put on the frontier as its test page would) is filed as a candidate with the
    register row's terms; a reparse of the saved captures gives the same, without a request."""
    sess = FakeSession()
    serve(sess, INDEX, FIVE33, results_url(287), results_url(95))
    rt = runtime(tmp_path, sess)
    assert jobs.discover("mqtb", rt=rt)["added"] == 10
    first = jobs.refresh_specs("mqtb", rt=rt)
    assert (first["fetched"], first["gone"], first["linked"], first["candidates"], first["held"], first["errors"]) == (1, 9, 1, 0, [], [])
    fr = Frontier(rt.settings.frontier_dir, "mqtb")
    linked = fr.records[results_url(287)]
    assert linked.kind == "product" and linked.parent_url == FIVE33 and linked.meta == {"category": "motor", "mpn": "FIVE33 HEADSUP 2207 1950KV", "title": "Five33 Headsup 2207 1950KV"}
    second = jobs.refresh_specs("mqtb", rt=rt)
    assert second["fetched"] == 1 and second["candidates"] == 0 and second["held"] == [{"url": results_url(287), "why": BRAND_HELD.format("Five33 Headsup 2207 1950kv")}]
    fr = Frontier(rt.settings.frontier_dir, "mqtb")
    fr.add(results_url(95), "product", parent_url=SITE + "t-motor-f80-2408-2200kv.html", meta={"category": "motor", "mpn": "T-MOTOR F80 2408 2200KV 4S", "title": "T-Motor F80 2408 2200kv 4S"})
    fr.save()
    third = jobs.refresh_specs("mqtb", rt=rt)
    assert third["fetched"] == 1 and third["candidates"] == 1 and third["held"] == [] and third["errors"] == []
    sources, [comp] = read_candidates(third["candidates_file"])
    [src] = sources
    assert (comp["brand"], comp["mpn"], comp["kv"], comp["mass_g"], len(comp["thrust_tables"])) == ("T-Motor", "F80 2408 2200kv", 2200.0, 42.0, 8)
    assert src.url == results_url(95) and src.publisher_class is PublisherClass.PRO_DATABASE and src.terms.value == "silent" and src.cost.value == "free"
    assert comp["capture"]["url"] == results_url(95) and Path(comp["capture"]["path"]).read_bytes() == fixture_bytes(HOST, "motorinfo_uid95_excerpt.html")
    calls = len(sess.calls)
    again = jobs.reparse("mqtb", rt=rt)
    assert len(sess.calls) == calls and again["candidates"] == 1 and again["held"] == second["held"] and again["errors"] == []
    _, [comp2] = read_candidates(again["candidates_file"])
    assert comp2["thrust_tables"] == comp["thrust_tables"] and comp2["id"] == comp["id"]


def _phy002_tables() -> list[tuple[str, dict]]:
    """The PHY-002 inputs of tests/test_physics_validation.py: KDE6213XF-108's published tables and T-Motor U8II Pro's (2026-10-10)."""
    kde, _ = parse_kde_performance((ENGINE_FIX / "kde_6213xf_108_performance.txt").read_text())
    _, _, tm = parse_component_page((ENGINE_FIX / "tmotor_u8ii_pro_tables.html").read_text(), "motor", "T-Motor", "U8II Pro KV100")
    return [(f"KDE6213XF-108 {t['prop_name']} {t['voltage_v']:g} V", t) for t in kde] + [(f"T-Motor U8II Pro {t['prop_diameter_in']:g}x{t['prop_pitch_in']:g} {t['voltage_v']:g} V", t) for t in tm]


def test_the_validation_join_reads_the_saved_tables_and_pins_the_residuals_by_size_class():
    """The 31 saved tables join the PHY-002 report beside KDE's and T-Motor's 19, each at the air density its page states (29-30 inHg and
    70-74 F: 1.178 kg/m^3 at the middle; the manufacturers state none, 1.225). A bench's watts, like a maker's, are supply V x I at the
    ESC input, the point the table path takes as pack power, so each is compared with the model's pack power, ESC loss included
    (PHY-004). The fallback's figure of merit takes each propeller's pitch from its name (PHY-011: the diameter table times the pitch
    factor, which the UIUC files fitted at tip speeds up to 84 m/s at 4 to 6 in, where these points run at 80 to 243 m/s): at the
    bench's pitch ratios, 0.667 to 1.125 (median 0.9, factor 0.779 to 1.069, median 0.915), it lowers the figure of merit of most tables
    and the fallback asks for more power, on the pessimistic side. At 40 % throttle and above (the 50, 75 and 100 % rows): 4 to 6 in, 24
    tables of 120 points, 72 compared: the fallback +36.7 % (p10 +11.6 %, p90 +64.9 %), the coefficient path calibrated from each table
    +16.5 %; 6 to 8 in, 7 tables of 35 points, 21 compared: +27.3 % and +14.7 %; 10 in and over, PHY-002's 19 tables (pitch ratios 0.32
    to 0.33, factor 1): +9.6 % and +3.7 %. Every residual is (1 + r) / 0.97 - 1 of the one taken with the ESC loss off the model, which
    gives PHY-011's figures (+32.6 %, +13.0 %, +23.5 %, +11.3 %, +6.3 %, +0.6 %); by the diameter table alone the fallback's classes are
    +30.0 % (p10 +8.5 %, p90 +47.3 %) and +25.7 %, the overall +13.7 % and the bench alone +28.9 % (tests/test_fm_pitch.py pins both).
    The coefficient path does not read the fallback, so the pitch factor leaves it as it was. No saved page has a propeller under 4 in
    or over 6 in: the under 4 in class is empty and 6 to 8 in holds 6.0 in tables only, so 3 and 7 inch stay unmeasured until a results
    page at each size is saved."""
    cases = [c for uid in PAGES for c in validation_cases(results_html(uid))]
    assert len(cases) == 31 and len({rho for _, _, rho in cases}) == 1 and cases[0][2] == pytest.approx(1.17823, abs=1e-5)
    assert page_air_density(results_page(results_html(95))) == pytest.approx(29.5 * 3386.389 / (287.05 * ((72 - 32) * 5 / 9 + 273.15)))
    report = residual_report(_phy002_tables() + cases, Policy())
    empty = {"tables": 0, "points": 0, "fallback": {"n": 0, "median": None, "median_abs": None}, "coefficient": {"n": 0, "median": None, "median_abs": None}}
    assert report["classes"] == {
        "under 4 in": empty,
        "4 to 6 in": {"tables": 24, "points": 120, "fallback": {"n": 72, "median": 0.367, "median_abs": 0.367, "p10": 0.116, "p90": 0.649},
                      "coefficient": {"n": 72, "median": 0.165, "median_abs": 0.165, "p10": 0.031, "p90": 0.346}},
        "6 to 8 in": {"tables": 7, "points": 35, "fallback": {"n": 21, "median": 0.273, "median_abs": 0.273, "p10": 0.03, "p90": 0.37},
                      "coefficient": {"n": 21, "median": 0.147, "median_abs": 0.147, "p10": 0.031, "p90": 0.327}},
        "8 to 10 in": empty,
        "10 in and over": {"tables": 19, "points": 134, "fallback": {"n": 102, "median": 0.096, "median_abs": 0.096, "p10": 0.028, "p90": 0.167},
                           "coefficient": {"n": 102, "median": 0.037, "median_abs": 0.037, "p10": 0.008, "p90": 0.083}},
    }
    assert {t["diameter_in"] for t in report["tables"].values() if t["class"] == "6 to 8 in"} == {6.0}
    assert report["overall"] == {"n": 195, "median": 0.15, "median_abs": 0.15, "p10": 0.036, "p90": 0.487}
    assert report["coefficient"] == {"n": 195, "median": 0.056, "median_abs": 0.056, "p10": 0.013, "p90": 0.277}
    alone = residual_report(cases, Policy())
    assert alone["overall"] == {"n": 93, "median": 0.344, "median_abs": 0.344, "p10": 0.111, "p90": 0.606}
    assert alone["coefficient"] == {"n": 93, "median": 0.164, "median_abs": 0.164, "p10": 0.031, "p90": 0.345}
    # the same points with the ESC loss taken off the model (x 0.97, the comparison before PHY-004 moved it to the pack): PHY-011's figures
    esc = MotorModel(kv=1000.0).esc_efficiency
    every = [(label, t, 1.225) for label, t in _phy002_tables()] + cases  # the manufacturers state no atmosphere: the report's 1.225

    def esc_off(cls: str, path: Callable[..., list[PointResidual]]) -> dict:
        return summarise([PointResidual(r.throttle_pct, r.thrust_g, r.published_w, r.predicted_w * esc) for _, t, rho in every
                          if diameter_class(t["prop_diameter_in"]) == cls for r in path(t, Policy(), rho)])

    assert {(cls, p.__name__): esc_off(cls, p)["median"] for cls in ("4 to 6 in", "6 to 8 in", "10 in and over") for p in (fallback_residuals, coefficient_residuals)} == {
        ("4 to 6 in", "fallback_residuals"): 0.326, ("4 to 6 in", "coefficient_residuals"): 0.13, ("6 to 8 in", "fallback_residuals"): 0.235,
        ("6 to 8 in", "coefficient_residuals"): 0.113, ("10 in and over", "fallback_residuals"): 0.063, ("10 in and over", "coefficient_residuals"): 0.006}
    king = report["tables"]["T-Motor F80 2408 2200kv 4S | KingKong 6x4 | 16.08 V"]
    assert (king["class"], king["points"], king["n"], king["coefficient"]["n"]) == ("6 to 8 in", 5, 3, 3) and king["rho"] == pytest.approx(1.17823, abs=1e-5)
    # the coefficient path takes ct0 and cp0 from the table's median row (50 %), so that row is off by the motor model's ESC term alone
    # (the calibration takes the policy's fallback efficiency out, the model puts it back and then divides by the ESC efficiency: PHY-016)
    # and 75 % and 100 % run high
    table = next(t for _, t, _ in cases if t["prop_name"] == "KingKong 6x4" and t["voltage_v"] == 16.08)
    rows = [r.residual for r in coefficient_residuals(table, Policy(), cases[0][2])]
    assert [round(r, 3) for r in rows] == [0.031, 0.274, 0.353] and rows[0] == pytest.approx(1.0 / MotorModel(kv=1000.0).esc_efficiency - 1.0, abs=1e-12)
    assert residual_report(_phy002_tables(), Policy())["overall"] == {"n": 102, "median": 0.096, "median_abs": 0.096, "p10": 0.028, "p90": 0.167}
