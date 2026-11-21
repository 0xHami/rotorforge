"""Matek Systems (mateksys.com), package pub-matek: the register row and the evidence behind it (terms silent: none published;
robots none: IIS answers robots.txt with its own 404 page; licence unknown; route http, because the HTTP client gets every page
whole and the 2026-10-10 'JavaScript-only shell' verdict was the block detector reading a 20 KB prefix), discovery from the saved
Products page (the products Matek offers, filed with Matek's own categories; discontinued ones not), category and MPN naming on
Matek's titles and slugs, and `parse_specs` on four saved product pages: a flight controller, a BEC (regulator), a PDB and a GNSS
module, each yielding the fields its category requires, every field named in a note that quotes the printed line it was read
from. A page from which a required field is not read, mass included, is held (each saved page with its weight line removed).
Receiver and sensor pages are held unread: no saved Matek receiver or sensor page exists, so the adapter claims nothing about one.
Nine requests on 2026-11-09 (UTC), one at a time and at least six seconds apart, every body saved verbatim under catalog_data/raw/
(tests_scrape/fixtures/README.md lists the excerpts): robots.txt, the home page twice (headless browser, then plain HTTP), the two
Products pages and the four product pages. Inputs edited inside a test are labelled synthetic. No test opens the network (the
conftest blocks sockets) or starts a browser."""
from __future__ import annotations

import hashlib
import re
from datetime import UTC, date, datetime

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import ingest_capture, is_held
from rotorforge_engine.catalog.ingest.firmware_targets import board_page_facts
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key, cells_range, normalise_record
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema.components import GPS, PDB, REQUIRED_FIELDS, Category, FlightController, Regulator, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters_for_host
from rotorforge_scrape.adapters.base import page_text
from rotorforge_scrape.adapters.manufacturers.matek import (
    MATEK,
    NO_MAIN,
    NOT_READ,
    PDF_NOT_READ,
    is_discontinued,
    keyed,
    model_required,
    product_main,
    rejoin_links,
    required_fields,
    spec_lines,
    title_code,
)
from rotorforge_scrape.browser import EMPTY_SHELL, detect_block, visible_words
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import RobotsCache

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
FX = "mateksys.com"
SITE = "https://www.mateksys.com/"
PRODUCTS = SITE + "?page_id=2270"
PAGE2 = SITE + "?page_id=2270&avia-element-paging=2"
FC = SITE + "?portfolio=h7a3-slim-2"
BEC = SITE + "?portfolio=bec12s-pro"
PDB_HEX = SITE + "?portfolio=pdb-hex"
GNSS = SITE + "?portfolio=m9n-5883"
PAGES = {FC: "product_h7a3-slim_excerpt.html", BEC: "product_bec12s-pro_excerpt.html", PDB_HEX: "product_pdb-hex_excerpt.html",
         GNSS: "product_m9n-5883_excerpt.html"}
# each saved page's one weight line, as the excerpt holds it (the BEC page spaces with a non-breaking space), and the part it names
WEIGHT_LINES = {FC: ("flight_controller", "H7A3-SLIM", "<li>Weight: 7g</li>"), BEC: ("regulator", "BEC12S-PRO", "<li>Size &amp; Weight: 35 x 24 x 5.5mm,\xa0 5g</li>"),
                PDB_HEX: ("pdb", "PDB-HEX", "<li>Weight: 12g</li>"), GNSS: ("gps", "M9N-5883", "<li>14.5g</li>")}
HTML = "text/html; charset=UTF-8"

# slug -> (category, MPN) for every product the saved Products excerpt lists and Matek still offers, named by hand from the titles,
# Matek's categories and the slugs
NAMED: dict[str, tuple[str | None, str]] = {
    "bec20s-pro": ("regulator", "BEC20S-PRO"),  # 'BEC20S-PRO, 7-85V to 5V/8V/12V-5A'
    "canpdb-3a": (None, "CANPDB-3A"),  # 'CANPDB w/ 3A BEC & JST-GH Splitter': a CAN hub with a BEC, no code in the title (JST-GH holds no digit)
    "pm12s-4a": (None, "PM12S-4A"),  # power modules: current and voltage sensing with a BEC, neither a PDB nor a stand-alone regulator
    "pm20s-2": (None, "PM20S-2"),
    "svpdb-12s": (None, "SVPDB-12S"),  # 'Servo PDB, w/ 12A BEC 9-55V to 5/6/8V': the BEC's output to servos, not the pack to the ESCs
    "pm12s-3": (None, "PM12S-3"),
    "bec12s-pro": ("regulator", "BEC12S-PRO"),
    "svpdb-8s": (None, "SVPDB-8S"),
    "mbec12s": ("regulator", "MBEC12S"),  # 'Micro BEC 6-60V to 5V/9V/12V-ADJ': no code in the title, the slug names it
    "pdb-hex": ("pdb", "PDB-HEX"),  # 'PDB-HEX, 12S compatible': the code holds no digit, the slug names it
    "fchub-12s": ("pdb", "FCHUB-12S"),  # 'PDB FCHUB-12S for XCLASS'
    "mbec6s": ("regulator", "MBEC6S"),
    "h7a3-slim-2": ("flight_controller", "H7A3-SLIM"),  # the slug carries WordPress's '-2'; the title's code wins
    "m9n-g4-3100": ("gps", "M9N-G4-3100"),  # 'AP_Periph CAN GNSS, M9N-G4-3100', also in DroneCAN
    "m9n-5883": ("gps", "M9N-5883"),
    "can-l4-3100": ("sensor", "CAN-L4-3100"),  # 'AP_Periph CAN Magnetometer RM3100' under GNSS: a compass; RM3100 is the chip, the slug the product
    "aspd-auav": ("sensor", "ASPD-AUAV"),
    "aspd-4525": ("sensor", "ASPD-4525"),
    "can-g474": (None, "CAN-G474"),  # a CAN node
    "can-l4-pwm": (None, "CAN-L4-PWM"),  # a CAN to PWM adapter
    "mr900-30-tx": (None, "MR900-30-TX"),  # a TX module for a handset, not a handset
    "elrs-r24-p6v": ("receiver", "R24-P6V"),
    "elrs-r24": ("receiver", "R24-D"),  # the title's code, not the slug
    "crsf-pwm": (None, "CRSF-PWM"),  # a protocol converter
    "hcs-150a": (None, "HCS-150A"),  # 'Hall effect Current sensor 150A' under Others: no engine category
}
DISCONTINUED = ("h743-slim-v4", "m10q-5883", "f411-wte")  # the EOL entries of the excerpt; F411-WTE's title carries no '(EOL)', its category says so


def capture(url: str, content_type: str = HTML, path: str = "/tmp/matek.html") -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type=content_type, sha256="0" * 64, path=path)


def parse(url: str, category: str, mpn: str, name: str | None = None, html: str | None = None):
    body = html if html is not None else fixture_text(FX, PAGES[url])
    return MATEK.parse_specs(capture(url), body.encode("utf-8"), category, mpn, name)


def sourced(rec: CandidateRecord):
    """The record as the catalogue parses it, its provenance in full, whether the sourced gate and the validator pass it, and its
    notes: every field is named in a note ('<field> <value>[, <field> <value>] from ...') that quotes the line it was read from,
    and every line a note quotes is a list item printed on the saved page. The engine's typing notes ('kept raw: ...', 'left out:
    ...', `html_tables.typed_fields`) name the lines it kept raw and the fields the part does not carry; they read no field."""
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields)
    assert all(p["source_id"] == rec.source.id and p["retrieved_at"] == "2026-11-09" and p["derivation"] == "parsed_html" for p in d["provenance"].values())
    assert d["datasheet_url"] == rec.source.url and rec.source.publisher == "Matek Systems" and rec.brand == "Matek"
    comp = parse_component(d)
    assert comp.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([comp]).errors(comp.id) == []
    assert all(f in rec.fields for f in REQUIRED_FIELDS[Category(rec.category)])
    printed = spec_lines(product_main(fixture_text(FX, PAGES[rec.source.url])) or "")
    named: set[str] = set()
    for note in rec.notes:
        if note.startswith(("kept raw: ", "left out: ")):
            continue
        head, sep, tail = note.partition(" from ")
        quotes = re.findall(r"'([^']*)'", tail)
        assert sep and quotes and all(q in printed for q in quotes), note
        named |= set(re.findall(r"(?:^|, )([a-z][a-z_]*)\b", head))
    assert named == set(rec.fields), named ^ set(rec.fields)
    return comp


# ---------------------------------------------------------------- the register row and its evidence

def test_matek_is_a_built_http_adapter_with_its_register_row():
    assert REGISTRY["matek"] is MATEK and MATEK.status == "built" and MATEK.kind == "manufacturer" and MATEK.route == AccessRoute.HTTP
    assert MATEK.seeds == (PRODUCTS,) and MATEK.file_hosts == () and MATEK.wait_for is None and MATEK.platform == "custom"
    assert MATEK.brand == "Matek" and MATEK.publisher == "Matek Systems" and MATEK.publisher_class == PublisherClass.MANUFACTURER and MATEK.licence == Licence.UNKNOWN
    assert MATEK in adapters_for_host("www.mateksys.com") and adapter_for_url(BEC, kind="manufacturer") is MATEK
    reg = Register()
    rule = reg.check(BEC)  # the register permits the product pages and the listing
    assert reg.check(PRODUCTS).host == "mateksys.com" and reg.cost_flag(PRODUCTS) is None and rule.override is None and reg.robots_override("www.mateksys.com") is None
    assert (rule.terms, rule.robots, rule.access, rule.licence, rule.cost, rule.read_on) == (
        Terms.SILENT, RobotsState.NONE, AccessRoute.HTTP, Licence.UNKNOWN, CostClass.FREE, "2026-11-09")
    for quote in ("'© Copyright - Matek Systems'", "'404 - 找不到文件或目录。'", "45,497 bytes", "byte 23,766", "its first 20,000 bytes show 9 visible words",
                  "'do whatever is needed'", "Silent: read at the robots pacing, nobody is asked", "so the licence is unknown"):
        assert quote in rule.note, quote
    # the registry consistency rule for this adapter (tests_scrape/test_adapters.py checks every built adapter the same way)
    for host in MATEK.hosts + MATEK.file_hosts:
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")


def test_the_saved_robots_answer_and_home_page_carry_the_rows_claims(tmp_path):
    raw = fixture_bytes(FX, "robots_404.html")
    page = raw.decode("gb2312")
    assert len(raw) == 1163 and "charset=gb2312" in page and "<title>404 - 找不到文件或目录。</title>" in page and "User-agent" not in page
    rc = RobotsCache(None)
    rc.load_text("www.mateksys.com", "", 404)  # a 404 is no robots.txt: every path allowed, no delay, no sitemap
    for url in (PRODUCTS, PAGE2, FC, BEC, SITE + "?page_id=2845", SITE + "wp-admin/"):
        assert rc.allowed(url), url
    assert rc.crawl_delay("www.mateksys.com") is None and rc.sitemaps("www.mateksys.com") == []
    # terms: the menu and the footer name no terms, privacy, legal or conditions page; the footer's only statement is the copyright line
    home = fixture_text(FX, "home_excerpt.html")
    nav = home[home.index("<nav class='main_menu'"):home.index("</nav>")]
    labels = [page_text(x) for x in re.findall(r'<span class="avia-menu-text">(.*?)</span>', nav)]
    assert labels == ["Home", "Products", "New", "PDB & BEC", "Flight Controllers", "GNSS", "Airspeed", "CAN Peripherals", "mLRS RX & TX Series", "ELRS RX Series",
                      "Others", "ArduPilot Compatible", "Discontinued", "Blog", "Supports", "Firmwares", "FAQs", "anti-fake", "Resellers", "Contact"]
    footer = home[home.index("<footer"):home.index("</footer>")]
    assert "<span class='copyright'>© Copyright - Matek Systems</span>" in footer
    body = home[home.index("<body"):]
    assert not re.search(r"terms|privacy|legal|condition|licen|polic", page_text(body) or "", re.I)
    assert not re.search(r"href=[\"'][^\"']*(?:terms|privacy|legal|condition|polic)", body, re.I)
    # the route: the saved head runs to byte 23,766 verbatim; its first 20,000 bytes are what the 2026-10-10 detector read
    whole = fixture_bytes(FX, "home_excerpt.html")
    assert whole.index(b"<body") == 23766
    prefix = whole[:20000].decode("utf-8", "replace")
    assert visible_words(prefix) == 9 and detect_block(200, None, prefix) == EMPTY_SHELL
    assert visible_words(home) == 39 and detect_block(200, None, home) is None
    # the HTTP fetcher reads the page as content: a capture, no EmptyShell, no block
    sess = FakeSession()
    sess.add(SITE, 200, whole, HTML)
    rt = make_runtime(tmp_path, sess, NOW)
    res = rt.fetcher.fetch(SITE)
    assert res.status == 200 and res.capture is not None and not rt.fetcher.pacer.state("www.mateksys.com").blocked


# ---------------------------------------------------------------- discovery and naming

def test_discovery_files_the_products_matek_offers_from_the_saved_listing(tmp_path):
    sess = FakeSession()
    sess.add(PRODUCTS, 200, fixture_text(FX, "products_excerpt.html"), HTML)
    rt = make_runtime(tmp_path, sess, NOW)  # no robots.txt, as the live host
    rep = jobs.discover("matek", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(NAMED) == 25
    assert sess.urls() == [PRODUCTS]  # one page: every category tab is complete on it
    fr = Frontier(rt.settings.frontier_dir, "matek")
    assert set(fr.records) == {SITE + f"?portfolio={s}" for s in NAMED}
    assert all(r.kind == "product" and r.parent_url == PRODUCTS for r in fr.records.values())
    assert fr.records[BEC].meta == {"title": "BEC12S-PRO, 9-55V to 5V/8V/12V-5A", "tags": ["hv", "regulator"], "category": "regulator", "mpn": "BEC12S-PRO"}
    assert fr.records[SITE + "?portfolio=bec20s-pro"].meta["tags"] == ["hv", "new", "regulator"]  # a product in three tabs: its categories once
    assert {s: (fr.records[SITE + f"?portfolio={s}"].meta["category"], fr.records[SITE + f"?portfolio={s}"].meta["mpn"]) for s in NAMED} == NAMED
    for slug in DISCONTINUED:  # Matek lists them as discontinued: not offered, not filed
        assert SITE + f"?portfolio={slug}" not in fr.records


def test_the_listings_entries_and_their_matek_categories():
    listing = fixture_text(FX, "products_excerpt.html")
    entries = dict(MATEK.index_entries(listing, PRODUCTS))
    assert {u.split("=")[-1]: (m["category"], m["mpn"]) for u, m in entries.items()} == NAMED
    # Matek's category slugs and their labels, as the saved sort buttons print them
    buttons = dict(re.findall(r'data-filter="(\w+)_sort" class="\w+_sort_button" ><span class="inner_sort_button"><span>(.*?)</span>', listing))
    assert {k: page_text(v) for k, v in buttons.items()} == {
        "dronecan": "DroneCAN Peripherals", "elrs": "ELRS RX Series", "fc": "Flight Controllers", "gnss": "GNSS", "mlrs": "mLRS RX & TX Series", "new": "New items",
        "others": "Others", "regulator": "PDB & BEC", "sensors": "Sensors", "discontinued": "Discontinued"}
    titles = {u.split("=")[-1]: m["title"] for u, m in entries.items()}
    assert titles["svpdb-12s"] == "Servo PDB, w/ 12A BEC 9-55V to 5/6/8V" and titles["can-l4-3100"] == "AP_Periph CAN Magnetometer RM3100"
    # the excerpt's EOL tab: three entries, none filed
    eol = listing[listing.index('data-tab-section-id="eol"'):]
    assert sorted(re.findall(r"\?portfolio=([a-z0-9-]+)' title='", eol)) == sorted(DISCONTINUED)
    assert "(EOL) Flight Controller H743-SLIM-V4" in eol and "'>Flight Controller F411-WTE</a>" in eol
    # the second page ends the All and EOL tabs; its only EOL entry here is Matek's optical-flow sensor, discontinued
    page2 = fixture_text(FX, "products_page2_excerpt.html")
    assert "(EOL) Optical Flow 3901-L0X" in page2 and "discontinued_sort" in page2 and "Page 2 of 2" in page2
    assert MATEK.index_entries(page2, PAGE2) == []
    assert is_discontinued("(EOL) Optical Flow 3901-L0X") and MATEK.category_of(title="(EOL) Optical Flow 3901-L0X") is None
    assert MATEK.category_of(title="Optical Flow 3901-L0X") == "sensor" and MATEK.mpn_of("(EOL) Optical Flow 3901-L0X", None, SITE + "?portfolio=3901-l0x") == "3901-L0X"


def test_category_follows_the_title_and_agrees_with_mateks_category():
    assert MATEK.category_of(title="Flight Controller H7A3-SLIM – MATEKSYS") == "flight_controller"  # a page title, as `name_from_page` hands it over
    assert MATEK.category_of(title="GNSS & Compass M9N-5883", tags=["ardupilot", "gnss"]) == "gps"
    # synthetic: a title whose category Matek's own category cannot hold names no part; secondary categories (hv, new, ardupilot) do not decide
    assert MATEK.category_of(title="GNSS & Compass M9N-5883", tags=["regulator"]) is None
    assert MATEK.category_of(title="BEC12S-PRO, 9-55V to 5V/8V/12V-5A", tags=["hv"]) == "regulator"
    assert MATEK.category_of(title="Flight Controller F411-WTE", tags=["discontinued"]) is None and MATEK.category_of(title="(EOL)Flight Controller H743-MINI") is None
    assert MATEK.category_of(title="Flight Controller F411-WTE") == "flight_controller"
    assert MATEK.category_of(url=BEC) is None  # a URL alone names nothing: the slug is no title
    for url in (BEC, FC, SITE + "?portfolio=3901-l0x", "https://mateksys.com/?portfolio=pdb-hex"):
        assert MATEK.is_product_url(url), url
    for url in (PRODUCTS, PAGE2, SITE + "?page_id=2845", SITE, SITE + "downloads/manual/PDB-HEX_Manual.pdf", "https://antifake.mateksys.com/",
                "https://other.example/?portfolio=bec12s-pro", SITE + "?p=5712"):
        assert not MATEK.is_product_url(url), url


def test_mpn_is_the_titles_model_code_else_the_slug():
    assert title_code("BEC20S-PRO, 7-85V to 5V/8V/12V-5A") == "BEC20S-PRO" and title_code("mLRS MAVLink 900M CAN Receiver, mR900-30C") == "MR900-30C"
    assert title_code("Ultra-Precise I2C Power Monitor, I2C-INA-BM") == "I2C-INA-BM" and title_code("Matek H743-SLIM V3") == "H743-SLIM"
    for no_code in ("Micro BEC 6-60V to 5V/9V/12V-ADJ", "Servo PDB, w/ 12A BEC 9-55V to 5/6/8V", "AP_Periph CAN Magnetometer RM3100", "AP_Periph CAN Node L431",
                    "PDB-HEX, 12S compatible", "CANPDB w/ 3A BEC & JST-GH Splitter", "Hall effect Current sensor 150A"):
        assert title_code(no_code) is None, no_code  # ranges, output lists, chip names and codes without a digit are not model codes
    assert MATEK.mpn_of(None, None, SITE + "?portfolio=h743-slim") == "H743-SLIM" and MATEK.mpn_of("Matek H743-SLIM V3") == "H743-SLIM"
    assert MATEK.mpn_of("AP_Periph CAN Node L431", None, "can-l431") == "CAN-L431" and MATEK.mpn_of("PDB-HEX, 12S compatible", None, PDB_HEX) == "PDB-HEX"
    assert MATEK.mpn_of("Hall effect Current sensor 150A") is None and MATEK.mpn_of(None) is None  # nothing names it: held, never invented
    # a product URL names its product in the query: the slug is the handle discovery and `name_from_page` hand to `mpn_of` (SCR-047)
    assert MATEK.handle_from_url(PDB_HEX) == MATEK.handle_from_url(PDB_HEX + "#specs") == "pdb-hex" and MATEK.handle_from_url(FC) == "h7a3-slim-2"
    assert MATEK.handle_from_url(PRODUCTS) is None and MATEK.handle_from_url(SITE) is None and MATEK.handle_from_url(SITE + "downloads/manual/PDB-HEX_Manual.pdf") is None
    # the saved pages name themselves through their page titles; the PDB page's title carries no code, so its slug names it
    assert {k: v for k, v in MATEK.name_from_page(fixture_text(FX, PAGES[BEC]), BEC).items() if k != "title"} == {
        "category": "regulator", "mpn": "BEC12S-PRO", "named_by": {"category": "page title", "mpn": "page title"}, "held": None}
    assert {k: v for k, v in MATEK.name_from_page(fixture_text(FX, PAGES[PDB_HEX]), PDB_HEX).items() if k != "title"} == {
        "category": "pdb", "mpn": "PDB-HEX", "named_by": {"category": "page title", "mpn": "URL"}, "held": None}


# ---------------------------------------------------------------- parse_specs on the saved product pages

def test_the_bec12s_pro_page_reads_as_a_sourced_regulator():
    rec = parse(BEC, "regulator", "BEC12S-PRO", "BEC12S-PRO, 9-55V to 5V/8V/12V-5A")
    assert rec.fields == {"mass_g": 5.0, "dims": {"l_mm": 35.0, "w_mm": 24.0, "h_mm": 5.5}, "input_v_min": 9.0, "input_v_max": 55.0, "output_v": 5.2, "cont_current_a": 5.0}
    assert is_held(rec) is None and rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {} and rec.name == "BEC12S-PRO, 9-55V to 5V/8V/12V-5A"
    assert rec.notes == ["mass_g 5 from 'Size & Weight: 35 x 24 x 5.5mm, 5g'",
                         "dims 35 x 24 x 5.5 mm from 'Size & Weight: 35 x 24 x 5.5mm, 5g'",
                         "input_v_min 9, input_v_max 55 from 'Wide 9V to 55V Operating Input Range with TVS protection'",
                         "output_v 5.2 from '3x Output voltage options, 5.2V, 8V or 12V. Default 5.2V.' (the default of the printed options)",
                         "cont_current_a 5 from 'Supports continuous output current of up to 5A, peak current of 9A.'"]
    assert rec.unmapped == {"Standby current": "5~10mA", "Dropout voltage": "2V (Input>=14V is required for stable 12V output)", "Pins distance": "3.81mm",
                            "Packing": "1pc/package"}
    # the engine's key/value parser alone reads none of them: 'Size & Weight' is no key it parses, the others are phrases
    alone = ingest_capture(capture(BEC), (product_main(fixture_text(FX, PAGES[BEC])) or "").encode(), "regulator", "Matek", "BEC12S-PRO", "Matek Systems",
                           PublisherClass.MANUFACTURER)
    assert alone.fields == {}
    reg = sourced(rec)
    assert isinstance(reg, Regulator) and reg.id == rec.component_id() and reg.id.startswith("RF-REG-") and (reg.input_v_min, reg.input_v_max, reg.output_v) == (9.0, 55.0, 5.2)
    assert model_required("regulator") == ["input_v_min", "input_v_max", "output_v", "cont_current_a"]
    assert required_fields("regulator") == ["input_v_min", "input_v_max", "output_v", "cont_current_a", "mass_g"]  # the sourced gate's list adds the mass


def test_the_pdb_hex_page_reads_as_a_sourced_pdb():
    rec = parse(PDB_HEX, "pdb", "PDB-HEX", "PDB-HEX, 12S compatible")
    assert rec.fields == {"cells_max": 12, "dims": {"l_mm": 49.0, "w_mm": 40.0, "h_mm": 6.0}, "mass_g": 12.0, "cont_current_a": 140.0,
                          "bec": [{"voltage_v": 5.0, "current_a": 5.0}]}
    assert is_held(rec) is None
    # the engine's typing gates first: a field the part's model does not carry stays raw or is left out, with a note (html_tables.typed_fields)
    assert rec.notes == ["kept raw: 'Mounting' reads as mount_mm, which a pdb does not carry",
                         "left out: cells_min, which a pdb does not carry",
                         "dims 49 x 40 x 6 mm from 'Dimensions: 49 x 40 x 6 mm'",
                         "mass_g 12 from 'Weight: 12g'",
                         "cells_max 12 from 'Input voltage range: 6~60V (2~12S LiPo)'",
                         "cont_current_a 140 from 'PDB/current sense resistor: 140A cont, 264A burst.'",
                         "bec 5 V 5 A from 'Vx= 5V by default, Continuous 5 Amps' (the default setting; a jumper setting replaces it)"]
    # the ESC pads' own rating is not the board's; the mounting has no PDB field and stays a printed line; 'Input voltage range: 6~60V (2~12S LiPo)'
    # prints a cell count and gives cells_max (a PDB has no cells_min field)
    assert rec.unmapped["ESC power pads"] == "60A cont. 100A burst" and rec.unmapped["Mounting"] == "30.5 x 30.5mm, 20 x 20mm, Φ3mm"
    assert not {"PDB/current sense resistor", "Input voltage range", "Weight", "Dimensions"} & set(rec.unmapped) and "cells_min" not in rec.fields
    pdb = sourced(rec)
    assert isinstance(pdb, PDB) and pdb.cells_max == 12 and pdb.cont_current_a == 140.0 and [(b.voltage_v, b.current_a) for b in pdb.bec] == [(5.0, 5.0)]


def test_the_m9n_5883_page_reads_as_a_sourced_gnss_module():
    html = fixture_text(FX, PAGES[GNSS])
    rec = parse(GNSS, "gps", "M9N-5883", "GNSS & Compass M9N-5883")
    assert rec.fields == {"dims": {"l_mm": 32.0, "w_mm": 32.0, "h_mm": 10.0}, "mass_g": 14.5, "constellations": ["GPS", "GLONASS", "Galileo", "BeiDou"],
                          "has_compass": True, "interface": "UART"}
    assert is_held(rec) is None
    assert rec.notes == ["dims 32 x 32 x 10 mm from '32mm*32mm*10mm'",
                         "mass_g 14.5 from '14.5g'",
                         "constellations GPS, GLONASS, Galileo, BeiDou from 'GNSS NEO-M9N (GPS, GLONASS, Galileo and BeiDou )'",
                         "has_compass from 'Magnetic Compass QMC5883L/QMC5883P'",
                         "interface UART from 'UART(TX, RX) interface for GNSS NEO-M9N'"]
    # the generic parser reads no cell count from the 4~5.5 V supply (a voltage names none, CAT-028); 'UART baudrate' is a line
    # speed, which the normaliser no longer takes for a UART count ('uart' is a prefix synonym of uarts, 'baud' excludes it)
    alone = ingest_capture(capture(GNSS), (product_main(html) or "").encode(), "gps", "Matek", "M9N-5883", "Matek Systems", PublisherClass.MANUFACTURER)
    assert "cells_min" not in alone.fields and "cells_max" not in alone.fields and "uarts" not in alone.fields
    assert canonical_key("UART baudrate", "gps") is None and canonical_key("UART baudrate") is None and canonical_key("UARTs", "flight_controller") == "uarts"
    assert canonical_key("UART ports") == "uarts" and normalise_record({"UARTs": "6"}, "flight_controller")[0] == {"uarts": 6}
    assert rec.unmapped["UART baudrate"] == "38400 default" and rec.unmapped["Input voltage range"] == "4~5.5V (5V pad/pin)"
    assert "Patch antenna 25*25*4mm" in spec_lines(product_main(html) or "")  # the antenna's size is not the module's
    gps = sourced(rec)
    assert isinstance(gps, GPS) and gps.has_compass is True and gps.interface == "UART"


def test_the_h7a3_slim_page_reads_as_a_sourced_flight_controller():
    html = fixture_text(FX, PAGES[FC])
    rec = parse(FC, "flight_controller", "H7A3-SLIM", "Flight Controller H7A3-SLIM")
    assert rec.fields == {
        "mcu": "STM32H7A3RIT6", "imus": ["ICM42688P"], "cells_min": 2, "cells_max": 8, "mount_mm": "30.5x30.5", "dims": {"l_mm": 36.0, "w_mm": 36.0, "h_mm": 5.0},
        "mass_g": 7.0, "has_baro": True, "has_osd": True, "has_blackbox": True, "uarts": 6, "motor_outputs": 11, "can_ports": 1,
        "bec": [{"voltage_v": 5.0, "current_a": 2.0}, {"voltage_v": 9.0, "current_a": 2.0}], "firmware_support": ["ardupilot"]}
    assert is_held(rec) is None
    assert rec.notes == ["mcu STM32H7A3RIT6 from 'MCU: STM32H7A3RIT6, 280MHz Cortex-M7, 1.4MB RAM, 2MB Flash' (the part number before the first comma)",
                         "imus ICM42688P from 'IMU: ICM42688P'",
                         "mount_mm 30.5x30.5 from 'Mounting: 30.5 x 30.5mm, Φ4mm with Grommets Φ3mm'",
                         "dims 36 x 36 x 5 mm from 'Dimensions: 36 x 36 x 5 mm'",
                         "mass_g 7 from 'Weight: 7g'",
                         "cells_min 2, cells_max 8 from 'Vbat Input: 6~36V (2~8S LiPo)'",
                         "has_baro from 'Baro: SPL06-001'",
                         "has_osd from 'OSD: AT7456E'",
                         "has_blackbox from 'Blackbox: 128MB Flash (1G-bit NAND)'",
                         "uarts 6 from '6x Uarts (1,2,3,4, 5, 6) with built-in inversion.'",
                         "motor_outputs 11 from '11x PWM outputs'",
                         "can_ports 1 from '1x CAN'",
                         "bec 5 V 2 A, 9 V 2 A from 'BEC: 5V 2A cont. (Max.3A)', 'BEC: 9V 2A cont. (Max.3A)'",
                         "firmware_support ardupilot from 'ArduPilot: MATEKH7A3 (4.6 or newer)'"]
    assert rec.unmapped == {"ArduPlane": "https://firmware.ardupilot.org/Plane/beta/MatekH7A3/", "ArduCopter": "https://firmware.ardupilot.org/Copter/beta/MatekH7A3/"}
    # counts come from the specification lines only; the '8x PWM outputs on 2x JST-SH1.0_8pin connector' line is the ESC connectors, not the
    # board's count. The engine's prose reader, over the whole page, reads each count within one statement (CAT-048): the ArduPilot mapping
    # table's last parameter cell '8' and the next row's label 'UART' stand in different cells, so they form no '8 UART', and the page's own
    # '6x UARTs' gives the count the specification lines give
    assert '<td width="78">9<br />\n0<br />\n8</td>\n</tr>\n<tr>\n<td rowspan="7">UART</td>' in html
    facts = board_page_facts(product_main(html) or "")
    assert (facts["uarts"], facts["uarts_from"]) == (6, "6x UARTs") and "8x PWM outputs on 2x JST-SH1.0_8pin connector for 2x 4in1 ESC" in spec_lines(product_main(html) or "")
    fc = sourced(rec)
    assert isinstance(fc, FlightController) and fc.firmware_support == ["ardupilot"] and fc.motor_outputs == 11 and fc.uarts == 6 and fc.can_ports == 1


def held_for(category: str, *fields: str) -> str:
    """The hold reason of a record of the category from whose page the adapter reads none of the fields."""
    return f"the adapter reads no {', '.join(fields)} from the page's specification, which a {category} record requires"


def test_what_a_page_does_not_print_stays_absent():
    """Synthetic: saved pages with one line edited or removed. A field whose line is gone is absent and the record is held when its
    category requires it; volts are never turned into cells; a page without `<main>` and a manual PDF are held unread."""
    bec = fixture_text(FX, PAGES[BEC])
    line = "<li>Supports continuous output current of up to 5A,\xa0 peak current of 9A.</li>"  # the page spaces with non-breaking spaces
    assert line in bec
    rec = parse(BEC, "regulator", "BEC12S-PRO", html=bec.replace(line, ""))
    assert "cont_current_a" not in rec.fields and is_held(rec) == held_for("regulator", "cont_current_a")
    rec = parse(BEC, "regulator", "BEC12S-PRO", html=bec.replace("\xa0 Default 5.2V.", ""))
    assert "output_v" not in rec.fields and is_held(rec) == held_for("regulator", "output_v")
    pdb = fixture_text(FX, PAGES[PDB_HEX])
    rec = parse(PDB_HEX, "pdb", "PDB-HEX", html=pdb.replace("<li>PDB/current sense resistor: 140A cont, 264A burst.</li>", ""))
    assert "cont_current_a" not in rec.fields and is_held(rec) == held_for("pdb", "cont_current_a")
    rec = parse(PDB_HEX, "pdb", "PDB-HEX", html=pdb.replace("<li>Input voltage range: 6~60V (2~12S LiPo)</li>", "<li>Input voltage range: 6~60V</li>"))
    assert "cells_max" not in rec.fields and "no cell range: 'Input voltage range: 6~60V' prints no cell count" in rec.notes  # never 60 V / 3.7 = 16 cells
    assert rec.unmapped["Input voltage range"] == "6~60V" and is_held(rec) == held_for("pdb", "cells_max")
    rec = parse(PDB_HEX, "pdb", "PDB-HEX", html=pdb.replace("<li>PDB/current sense resistor: 140A cont, 264A burst.</li>", "").replace("<li>Weight: 12g</li>", ""))
    assert is_held(rec) == held_for("pdb", "cont_current_a", "mass_g")  # every missing field in one reason, in the order `required_fields` gives
    fc = fixture_text(FX, PAGES[FC])
    rec = parse(FC, "flight_controller", "H7A3-SLIM", html=fc.replace("<li>Vbat Input: 6~36V (2~8S LiPo)</li>", "<li>Vbat Input: 6~36V</li>"))
    assert "cells_min" not in rec.fields and "cells_max" not in rec.fields and "no cell range: 'Vbat Input: 6~36V' prints no cell count" in rec.notes
    assert rec.unmapped["Vbat Input"] == "6~36V" and is_held(rec) is None  # a flight controller record needs no cell range
    rec = parse(BEC, "regulator", "BEC12S-PRO", html="<html><body><ul><li>Weight: 5g</li></ul></body></html>")
    assert rec.fields == {} and is_held(rec) == NO_MAIN
    rec = MATEK.parse_specs(capture(SITE + "downloads/manual/PDB-HEX_Manual.pdf", "application/pdf", "/tmp/m.pdf"), b"%PDF-1.7", "pdb", "PDB-HEX", None)
    assert rec.fields == {} and is_held(rec) == PDF_NOT_READ and rec.source.url.endswith("PDB-HEX_Manual.pdf")


def test_a_page_without_its_weight_line_is_held():
    """Synthetic: each saved product page with its one weight line removed. The sourced gate requires a mass of every category read
    here (`REQUIRED_FIELDS`), though each schema model gives the mass a default: the record is held with the reason instead of being
    written as a candidate that promote's gate would refuse. Removing the line takes nothing else away, except the size the BEC's
    'Size & Weight' line also prints. The fields a record is held for are the gate's and the model's, each once."""
    for url, (category, mpn, line) in WEIGHT_LINES.items():
        page = fixture_text(FX, PAGES[url])
        assert page.count(line) == 1, url
        whole = parse(url, category, mpn)
        assert "mass_g" in whole.fields and is_held(whole) is None, url
        rec = parse(url, category, mpn, html=page.replace(line, ""))
        assert "mass_g" not in rec.fields and is_held(rec) == held_for(category, "mass_g"), url
        assert set(rec.fields) == set(whole.fields) - {"mass_g"} - ({"dims"} if url == BEC else set()), url
        comp = parse_component(rec.to_component_dict())  # the schema model takes the record, and the gate refuses it
        assert comp.mass_g is None and not comp.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}), url
    for category in ("regulator", "pdb", "gps", "flight_controller", "receiver", "sensor"):  # every category the adapter names
        need = required_fields(category)
        assert set(need) == set(REQUIRED_FIELDS[Category(category)]) | set(model_required(category)) and len(need) == len(set(need)), category
        assert "mass_g" in need and "mass_g" not in model_required(category), category
    assert required_fields("pdb") == ["cont_current_a", "cells_max", "mass_g"] and required_fields("gps") == required_fields("flight_controller") == ["mass_g"]


def test_receiver_and_sensor_pages_are_held_unread():
    """No saved Matek receiver or sensor page exists: the package's nine requests went to the register row's three reads, the two
    Products pages and the four product pages above. So the adapter reads neither kind of page and claims nothing about what one
    prints: a page parsed as a receiver or a sensor is held with the reason and carries no field, whatever it prints. Shown on
    every saved product page, each a full specification list with a weight line. Discovery names those parts on the saved
    listing, so the crawl fetches their pages and saves them verbatim for a reader to be tested on."""
    assert NOT_READ == {
        "receiver": "a Matek receiver page: not read, since no saved Matek receiver page is tested (a receiver record needs its protocol and band)",
        "sensor": "a Matek sensor page: not read, since no saved Matek sensor page is tested (a sensor record needs its kind)"}
    for url in PAGES:
        for category, mpn in (("receiver", "R24-P6V"), ("sensor", "ASPD-4525")):
            rec = parse(url, category, mpn)
            assert rec.fields == {} and rec.unmapped == {} and is_held(rec) == NOT_READ[category], (url, category)
            assert rec.source.url == url and rec.source.publisher == "Matek Systems" and rec.capture is not None and rec.name == f"Matek {mpn}"
    entries = MATEK.index_entries(fixture_text(FX, "products_excerpt.html"), PRODUCTS)
    assert sorted((m["category"], m["mpn"]) for _, m in entries if m["category"] in NOT_READ) == [
        ("receiver", "R24-D"), ("receiver", "R24-P6V"), ("sensor", "ASPD-4525"), ("sensor", "ASPD-AUAV"), ("sensor", "CAN-L4-3100")]


def test_vbat_input_is_mateks_key_read_by_the_adapter_only_where_it_prints_a_cell_count():
    """'Vbat Input' is Matek's key for the pack a flight controller takes. The engine's normaliser does not map it, so on any
    publisher's page a 'Vbat Input' line stays unmapped; the engine reads no cell count from a voltage ('6~36V' names none), so the
    Matek adapter maps the key and reads the printed cell count alone."""
    assert canonical_key("Vbat Input", "flight_controller") is None and canonical_key("Vbat Input") is None
    for value in ("6~36V", "6~36V (2~8S LiPo)"):
        assert normalise_record({"Vbat Input": value}, "flight_controller") == ({}, {"Vbat Input": value}), value
    assert cells_range("6~36V") is None and cells_range("6~36V (2~8S LiPo)") == (2, 8)  # a voltage names no count; the printed count reads
    rec = parse(FC, "flight_controller", "H7A3-SLIM")
    assert (rec.fields["cells_min"], rec.fields["cells_max"]) == (2, 8) and "cells_min 2, cells_max 8 from 'Vbat Input: 6~36V (2~8S LiPo)'" in rec.notes
    assert "Vbat Input" not in rec.unmapped
    # the engine's parser alone reads no cell range from the saved page: the line is unmapped there
    alone = ingest_capture(capture(FC), (product_main(fixture_text(FX, PAGES[FC])) or "").encode(), "flight_controller", "Matek", "H7A3-SLIM", "Matek Systems",
                           PublisherClass.MANUFACTURER)
    assert "cells_min" not in alone.fields and alone.unmapped["Vbat Input"] == "6~36V (2~8S LiPo)"


def test_a_link_line_stays_whole():
    """The engine's key/value parser cuts a list item such as 'ArduPlane https://firmware...' at the URL's colon; the adapter keeps
    the line as label -> URL, and its own key reader never ends a key at a URL's colon."""
    main = product_main(fixture_text(FX, PAGES[FC])) or ""
    line = "ArduPlane https://firmware.ardupilot.org/Plane/beta/MatekH7A3/"
    assert line in spec_lines(main) and spec_pairs(main)["ArduPlane https"] == "//firmware.ardupilot.org/Plane/beta/MatekH7A3/" and keyed(line) is None
    rec = parse(FC, "flight_controller", "H7A3-SLIM")
    assert rec.unmapped == {"ArduPlane": "https://firmware.ardupilot.org/Plane/beta/MatekH7A3/", "ArduCopter": "https://firmware.ardupilot.org/Copter/beta/MatekH7A3/"}
    assert not any(k.lower().endswith(("http", "https")) or v.startswith("//") for k, v in rec.unmapped.items())
    troubleshoot = "Troubleshoot GPS related issues: https://www.mateksys.com/?p=5712#tab-id-6"  # a keyed line whose value is a URL
    assert troubleshoot in spec_lines(product_main(fixture_text(FX, PAGES[GNSS])) or "")
    assert keyed(troubleshoot) == ("Troubleshoot GPS related issues", "https://www.mateksys.com/?p=5712#tab-id-6")
    assert keyed("Size & Weight: 35 x 24 x 5.5mm, 5g") == ("Size & Weight", "35 x 24 x 5.5mm, 5g") and keyed("11x PWM outputs") is None
    # synthetic pairs, as the engine's parser would give them: a list item that is only a URL is kept under the URL; other pairs stay as given
    assert rejoin_links({"https": "//www.mateksys.com/?p=5712", "Weight": "7g", "Firmware": "https://firmware.ardupilot.org/"}) == {
        "https://www.mateksys.com/?p=5712": "https://www.mateksys.com/?p=5712", "Weight": "7g", "Firmware": "https://firmware.ardupilot.org/"}


def test_a_regulator_candidate_gets_a_component_id():
    """The engine's id table had no regulator entry: a regulator candidate could not be written (KeyError). Ids are RF-REG-<sha1(brand|mpn)[:8]>."""
    rec = CandidateRecord(category="regulator", brand="Matek", mpn="BEC12S-PRO", name="BEC12S-PRO")
    assert rec.component_id() == "RF-REG-" + hashlib.sha1(b"matek|bec12s-pro").hexdigest()[:8].upper()


# ---------------------------------------------------------------- the whole route on the fake session

def test_refresh_writes_the_four_parts_from_the_saved_pages(tmp_path):
    sess = FakeSession()
    sess.add(PRODUCTS, 200, fixture_text(FX, "products_excerpt.html"), HTML)
    for url, name in PAGES.items():
        sess.add(url, 200, fixture_text(FX, name), HTML)
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("matek", rt=rt)
    rep = jobs.refresh_specs("matek", rt=rt)
    assert rep["errors"] == [] and rep["blocked"] == 0 and rep["held"] == [] and rep["fetched"] == 4 and rep["gone"] == len(NAMED) - 4  # the other pages answer 404 here
    assert rep["candidates"] == 4 and rep["linked"] == 1  # the PDB page's manual, filed under the part's name and left for the next run
    fr = Frontier(rt.settings.frontier_dir, "matek")
    manual = SITE + "downloads/manual/PDB-HEX_Manual.pdf"
    assert fr.records[manual].kind == "pdf" and fr.records[manual].meta["mpn"] == "PDB-HEX" and fr.records[manual].meta["category"] == "pdb"
    assert sess.urls()[0] == PRODUCTS and all(u.startswith(SITE) for u in sess.urls()) and manual not in sess.urls()
    sources, comps = read_candidates(rep["candidates_file"])
    by_mpn = {c["mpn"]: c for c in comps}
    assert {m: c["category"] for m, c in by_mpn.items()} == {"H7A3-SLIM": "flight_controller", "BEC12S-PRO": "regulator", "PDB-HEX": "pdb", "M9N-5883": "gps"}
    assert by_mpn["BEC12S-PRO"]["id"].startswith("RF-REG-") and by_mpn["BEC12S-PRO"]["name"] == "BEC12S-PRO, 9-55V to 5V/8V/12V-5A"
    assert by_mpn["H7A3-SLIM"]["firmware_support"] == ["ardupilot"] and by_mpn["PDB-HEX"]["cont_current_a"] == 140.0 and by_mpn["M9N-5883"]["mass_g"] == 14.5
    assert {(s.publisher, s.terms, s.licence, s.access, s.robots, s.cost) for s in sources} == {
        ("Matek Systems", Terms.SILENT, Licence.UNKNOWN, AccessRoute.HTTP, RobotsState.NONE, CostClass.FREE)}
    assert sorted(s.url for s in sources) == sorted(PAGES) and all(s.publisher_class == PublisherClass.MANUFACTURER for s in sources)
