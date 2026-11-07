"""Database adapters (SCR-016) on saved pages: ArduPilot's autopilot index and a board page, PX4's flight-controller index and a
board page, the Betaflight unified-targets directory listing (GitHub API) and one target file, the UIUC propDB index, a UIUC
volume page and one static data file (CAT-030). Discovery files one record per board or data file with category and MPN,
`parse_many` splits an index capture into one candidate per board, `parse_specs` yields the fields the engine schema has, the
gated placeholders keep no seeds, and nothing here opens the network (the conftest blocks sockets)."""
from __future__ import annotations

import re
from datetime import UTC, date, datetime

import pytest

from rotorforge_engine.catalog.access import AccessDenied
from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.uiuc_dat import citation, parse_volume_index
from rotorforge_engine.schema.components import parse_component
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, host_class_of
from rotorforge_scrape.adapters.databases import ARDUPILOT, BETAFLIGHT, MQTB, PX4, UIUC
from rotorforge_scrape.adapters.databases.betaflight import LISTING
from rotorforge_scrape.adapters.databases.mqtb import READER_GAP, fetch_motor_tests
from rotorforge_scrape.adapters.databases.uiuc import FAMILIES, VOLUME_PAGES
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import RobotsCache

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 10, 10, 23, 0, tzinfo=UTC)
AP_INDEX = "https://ardupilot.org/copter/docs/common-autopilots.html"
AP_BOARD = "https://ardupilot.org/copter/docs/common-holybro-pixhawk6C.html"
PX_INDEX = "https://docs.px4.io/main/en/flight_controller/"
PX_BOARD = "https://docs.px4.io/main/en/flight_controller/pixhawk6c.html"
BF_CONFIG = "https://raw.githubusercontent.com/betaflight/unified-targets/master/configs/default/HBRO-KAKUTEH7.config"
UIUC_VOL1 = VOLUME_PAGES[0]
UIUC_DATA = "https://m-selig.ae.illinois.edu/props/volume-1/data/"
UIUC_STATIC = UIUC_DATA + "apcsf_8x3.8_static_2777rd.txt"


def capture(url: str, content_type: str = "text/html") -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 10, 10), content_type=content_type, sha256="0" * 64, path="/tmp/x")


def session() -> FakeSession:
    s = FakeSession()
    s.add(AP_INDEX, 200, fixture_text("ardupilot.org", "common-autopilots_excerpt.html"))
    s.add(AP_BOARD, 200, fixture_text("ardupilot.org", "common-holybro-pixhawk6C_excerpt.html"), ETag='"ap-v1"')
    s.add(PX_INDEX, 200, fixture_text("docs.px4.io", "flight_controller_index_excerpt.html"))
    s.add(PX_BOARD, 200, fixture_text("docs.px4.io", "pixhawk6c_excerpt.html"))
    s.add(LISTING, 200, fixture_bytes("api.github.com", "unified-targets_configs_default_excerpt.json"), "application/json; charset=utf-8")
    s.add(BF_CONFIG, 200, fixture_bytes("raw.githubusercontent.com", "HBRO-KAKUTEH7.config"), "text/plain; charset=utf-8")
    return s


def robots() -> dict[str, str]:
    return {"ardupilot.org": fixture_text("ardupilot.org", "robots.txt"), "docs.px4.io": fixture_text("docs.px4.io", "robots.txt")}


def test_mqtb_is_ungated_and_stops_at_its_reader_gap(tmp_path, monkeypatch):
    """miniquadtestbench (terms silent, robots crawl-delay 10) needs no permission: the register lets the read through and the placeholder names SCR-038."""
    with pytest.raises(NotImplementedError, match="SCR-038"):
        fetch_motor_tests(tmp_path / "m.json")
    assert "SCR-038" in READER_GAP
    monkeypatch.setattr("rotorforge_scrape.adapters.databases.mqtb.check_access", lambda url: (_ for _ in ()).throw(AccessDenied("terms unknown")))
    with pytest.raises(AccessDenied):
        fetch_motor_tests(tmp_path / "m.json")


def test_registry_lists_the_free_database_adapters_and_keeps_the_gated_placeholders():
    assert {"ardupilot_hw", "px4_hw", "betaflight_targets", "uiuc", "ecalc", "mqtb"} <= set(REGISTRY) and "tyto" not in REGISTRY  # Tyto dropped 2026-11-06
    for a in (ARDUPILOT, PX4, BETAFLIGHT):
        assert a.kind == "database" and a.status == "built" and a.publisher_class is PublisherClass.FIRMWARE_PROJECT and a.licence is Licence.COMMERCIAL_OK and len(a.seeds) == 1
    assert ARDUPILOT.route is AccessRoute.HTTP and PX4.route is AccessRoute.HTTP and BETAFLIGHT.route is AccessRoute.API and BETAFLIGHT.seeds == (LISTING,)
    assert ARDUPILOT.seeds == (AP_INDEX,) and PX4.seeds == (PX_INDEX,) and ARDUPILOT.platform == PX4.platform == "docs"
    assert UIUC.kind == "database" and UIUC.publisher_class is PublisherClass.PRO_DATABASE and UIUC.status == "built" and UIUC.seeds == VOLUME_PAGES and len(VOLUME_PAGES) == 4
    g = REGISTRY["ecalc"]
    assert g.status == "gated" and g.seeds == () and g.kind == "database" and g.extra["cost"] == "membership" and g.extra["gated_module"] == "rotorforge_scrape.gated.ecalc"
    assert g.licence is Licence.PRIVATE_USE
    # miniquadtestbench is ungated (owner's ruling 2026-11-06): a free placeholder at the robots crawl delay until its reader exists (SCR-038)
    assert MQTB.kind == "database" and MQTB.status == "placeholder" and MQTB.seeds == () and MQTB.route is AccessRoute.HTTP and MQTB.licence is Licence.UNKNOWN
    assert MQTB.extra["cost"] == "free" and MQTB.extra["crawl_delay_s"] == 10.0 and "gated_module" not in MQTB.extra
    assert all(a.describe()["status"] in ("built", "placeholder", "gated") for a in adapters(kind="database"))
    assert host_class_of("api.github.com") == host_class_of("docs.px4.io") == host_class_of("m-selig.ae.illinois.edu") == "database"
    # every built host has a register row that permits it; the GitHub API row is api_only, which the register allows
    reg = Register()
    for a in (ARDUPILOT, PX4, BETAFLIGHT, UIUC):
        for host in a.hosts:
            assert reg.check(f"https://{host}/").publisher


def test_adapters_classify_and_name_boards_from_real_titles_and_urls():
    assert ARDUPILOT.category_of(title="Pixhawk 6C 6C Mini Flight Controller — Copter documentation") == "flight_controller" and ARDUPILOT.category_of() == "flight_controller"
    assert ARDUPILOT.mpn_of("common-holybro-pixhawk6C.html") == "HOLYBRO-PIXHAWK6C" and ARDUPILOT.mpn_of(AP_BOARD) == "HOLYBRO-PIXHAWK6C" and ARDUPILOT.mpn_of("common-CUAV-7-Nano.html") == "CUAV-7-NANO"
    assert ARDUPILOT.mpn_of(AP_INDEX) is None and ARDUPILOT.mpn_of("Pixhawk 6C 6C Mini Flight Controller") is None
    assert ARDUPILOT.is_product_url(AP_BOARD) and ARDUPILOT.is_product_url("https://ardupilot.org/copter/docs/common-CUAV-7-Nano.html") and ARDUPILOT.is_index(AP_INDEX)
    assert not ARDUPILOT.is_product_url("https://ardupilot.org/copter/docs/parameters.html") and not ARDUPILOT.is_product_url("https://docs.px4.io/main/en/flight_controller/common-x.html")
    assert PX4.category_of(title="Holybro Pixhawk 6C | PX4 Guide (main)") == "flight_controller"
    assert PX4.mpn_of(PX_BOARD) == "PIXHAWK6C" and PX4.mpn_of("kakuteh7-wing.html") == "KAKUTEH7-WING" and PX4.mpn_of("/main/en/flight_controller/pixhawk_series.html") is None
    assert PX4.is_product_url(PX_BOARD) and not PX4.is_product_url("https://docs.px4.io/main/en/flight_controller/silicon_errata.html") and PX4.is_index(PX_INDEX)
    assert not PX4.is_product_url("https://docs.px4.io/main/en/flight_controller/autopilot_discontinued.html") and not PX4.is_product_url("https://docs.px4.io/main/en/getting_started/px4_basic_concepts.html")
    assert BETAFLIGHT.category_of(title="HBRO-KAKUTEH7") == "flight_controller"
    assert BETAFLIGHT.mpn_of("HBRO-KAKUTEH7.config") == "KAKUTEH7" and BETAFLIGHT.mpn_of(BF_CONFIG) == "KAKUTEH7" and BETAFLIGHT.target_of("AFNG-ALIENFLIGHTNGF7_DUAL.config") == ("AFNG", "ALIENFLIGHTNGF7_DUAL")
    assert BETAFLIGHT.mpn_of("TMTR-TMOTORVELOXF7SE.txt") is None and BETAFLIGHT.mpn_of("FLAO-FLAOF405X8") is None
    assert BETAFLIGHT.is_product_url(BF_CONFIG) and not BETAFLIGHT.is_product_url("https://raw.githubusercontent.com/betaflight/config/master/configs/KAKUTEH7/config.h")
    assert adapter_for_url(BF_CONFIG).name == "betaflight_targets" and adapter_for_url(LISTING).name == "betaflight_targets" and adapter_for_url(PX_BOARD).name == "px4_hw"
    # UIUC: the propeller stem of a data-file name is the MPN, shared by its static, sweep and geometry files; a volume or index page has none
    assert UIUC.category_of() == "propeller" and UIUC.mpn_of(UIUC_STATIC) == "APCSF_8X3.8" and UIUC.mpn_of(UIUC_DATA + "apcsf_8x3.8_2778rd_4007.txt") == "APCSF_8X3.8"
    assert UIUC.mpn_of("apcsf_9x4.7_geom.txt") == "APCSF_9X4.7" and UIUC.mpn_of(None, None, "apccf_7.4x8.25_2884cm_4019.txt") == "APCCF_7.4X8.25"
    assert UIUC.mpn_of("propDB.html") is None and UIUC.mpn_of(UIUC_VOL1) is None and UIUC.mpn_of("PER3_10x45MR.dat") is None
    assert UIUC.is_product_url("https://m-selig.ae.illinois.edu/props/volume-2/data/some_file.txt") and not UIUC.is_product_url(UIUC_VOL1) and adapter_for_url(UIUC_STATIC).name == "uiuc"


def test_ardupilot_index_discovery_and_refresh_split_the_list_into_board_candidates(tmp_path):
    sess = session()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    rep = jobs.discover("ardupilot_hw", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 172 and sess.urls() == [AP_INDEX]  # 171 boards on the index plus the index as a list page
    fr = Frontier(rt.settings.frontier_dir, "ardupilot_hw")
    board = fr.records[AP_BOARD]
    assert board.kind == "product" and board.parent_url == AP_INDEX and board.meta["category"] == "flight_controller" and board.meta["mpn"] == "HOLYBRO-PIXHAWK6C"
    assert board.meta["title"] == "Holybro Pixhawk6C/ 6C Mini" and board.meta["section"] == "Open Hardware" and board.meta["discontinued"] is False
    index = fr.records[AP_INDEX]
    assert index.kind == "product" and index.meta["list"] is True and index.meta["mpn"] is None and index.parent_url is None
    assert all(r.meta["category"] == "flight_controller" and (r.meta["mpn"] or r.meta.get("list")) for r in fr.records.values())
    assert sum(1 for r in fr.records.values() if r.meta.get("discontinued")) == 12 and not any("common-team.html" in u or "common-stores.html" in u for u in fr.records)
    rep = jobs.refresh_specs("ardupilot_hw", rt=rt)
    assert rep["fetched"] == 2 and rep["gone"] == 170 and rep["held"] == [] and rep["errors"] == [] and rep["candidates"] == 172
    sources, comps = read_candidates(rep["candidates_file"])
    assert len(sources) == 2 and all(s.publisher == "ArduPilot" and s.publisher_class is PublisherClass.FIRMWARE_PROJECT and s.terms.value == "permits" and s.licence is Licence.COMMERCIAL_OK for s in sources)
    pix = [c for c in comps if c["mpn"] == "HOLYBRO-PIXHAWK6C"]
    assert len(pix) == 2 and len({c["id"] for c in pix}) == 1 and pix[0]["id"].startswith("RF-FC-")  # the index row and the board page land on one component id (CAT-018 merges them)
    page = next(c for c in pix if c["datasheet_url"] == AP_BOARD)
    assert page["brand"] == "ArduPilot" and page["name"] == "Holybro Pixhawk6C/ 6C Mini" and page["motor_outputs"] == 16 and page["firmware_support"] == ["ardupilot"] and page["offboard_capable"] is True
    assert set(page["provenance"]) == {"motor_outputs", "firmware_support", "offboard_capable"} and page["provenance"]["motor_outputs"]["derivation"] == "parsed_html"
    assert "uarts" not in page and "mcu" not in page  # the page says 'STM32H7 cpus' and lists SERIAL0..7 without a count: unverified, not guessed
    retired = [c for c in comps if '"discontinued": "true"' in c.get("notes", "")]
    assert len(retired) == 12 and all(c["firmware_support"] == ["ardupilot"] and c["offboard_capable"] is True for c in retired)  # still supported, no longer sold
    assert parse_component({k: v for k, v in page.items() if k != "capture"}).mcu is None
    # a month later the ETag goes back and 304 means unchanged; the index is due again too
    sess.add(AP_BOARD, 304, b"", ETag='"ap-v1"')
    rt.now = datetime(2026, 11, 11, 23, 0, tzinfo=UTC)
    rep = jobs.refresh_specs("ardupilot_hw", rt=rt)
    assert rep["unchanged"] == 1 and rep["fetched"] == 1 and rep["candidates"] == 171


def test_px4_index_discovery_and_board_page_fields(tmp_path):
    sess = session()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    rep = jobs.discover("px4_hw", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 63  # 62 boards (the series overview, errata, discontinued list, PAB page and PilotPi set-up pages are not boards) plus the index
    fr = Frontier(rt.settings.frontier_dir, "px4_hw")
    rec = fr.records[PX_BOARD]
    assert rec.kind == "product" and rec.meta == {"category": "flight_controller", "mpn": "PIXHAWK6C", "title": "Holybro Pixhawk 6C (FMUv6C)"} and rec.parent_url == PX_INDEX
    assert not any(u.endswith(("pixhawk_series.html", "silicon_errata.html", "autopilot_discontinued.html", "pixhawk_autopilot_bus.html")) for u in fr.records)
    assert fr.records[PX_INDEX].meta["list"] is True
    cands = PX4.parse_specs(capture(PX_BOARD), fixture_bytes("docs.px4.io", "pixhawk6c_excerpt.html"), "flight_controller", "PIXHAWK6C", "Holybro Pixhawk 6C (FMUv6C)")
    f = cands.fields
    assert f["mcu"] == "STM32H743" and "ICM-42688" in f["imus"] and "BMI055" in f["imus"] and f["mass_g"] == 59.3 and f["dims"] == {"l_mm": 84.8, "w_mm": 44.0, "h_mm": 12.4}
    assert f["firmware_support"] == ["px4"] and f["offboard_capable"] is True
    assert "cells_min" not in f and "cells_max" not in f and "io_a" not in f  # the key/value parser's prose mis-reads are left out and named
    assert any("cells_max" in n and "left out" in n for n in cands.notes) and "FMU Processor" in cands.unmapped and cands.source.title == "Holybro Pixhawk 6C"
    assert cands.brand == "PX4" and cands.mpn == "PIXHAWK6C" and cands.component_id().startswith("RF-FC-")
    comp = parse_component({k: v for k, v in cands.to_component_dict().items() if k != "capture"})
    assert comp.mass_g == 59.3 and comp.dims.l_mm == 84.8 and set(comp.provenance) == set(f)
    many = PX4.parse_many(capture(PX_INDEX), fixture_bytes("docs.px4.io", "flight_controller_index_excerpt.html"), "flight_controller", None)
    assert len(many) == 62 and {c.mpn for c in many} >= {"PIXHAWK6C", "PIXHAWK6C_MINI", "KAKUTEH7", "CUBEPILOT_CUBE_ORANGEPLUS", "BEAGLEBONE_BLUE"} and all(c.fields == {"firmware_support": ["px4"], "offboard_capable": True} for c in many)
    assert PX4.parse_many(capture(PX_BOARD), fixture_bytes("docs.px4.io", "pixhawk6c_excerpt.html"), "flight_controller", "PIXHAWK6C")[0].fields["mcu"] == "STM32H743"
    rep = jobs.refresh_specs("px4_hw", rt=rt)
    assert rep["fetched"] == 2 and rep["gone"] == 61 and rep["candidates"] == 63 and rep["held"] == [] and rep["errors"] == []


def test_betaflight_listing_through_the_api_and_a_target_file(tmp_path):
    sess = session()
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("betaflight_targets", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 17 and sess.urls() == [LISTING]  # 19 directory entries, two of them not .config files; one API request
    fr = Frontier(rt.settings.frontier_dir, "betaflight_targets")
    rec = fr.records[BF_CONFIG]
    assert rec.kind == "product" and rec.meta == {"category": "flight_controller", "mpn": "KAKUTEH7", "manufacturer_id": "HBRO", "title": "HBRO-KAKUTEH7"} and rec.parent_url == LISTING
    assert all(u.startswith("https://raw.githubusercontent.com/betaflight/unified-targets/master/configs/default/") and u.endswith(".config") for u in fr.records)
    rep = jobs.refresh_specs("betaflight_targets", rt=rt)
    assert rep["fetched"] == 1 and rep["gone"] == 16 and rep["candidates"] == 1 and rep["held"] == [] and rep["errors"] == []
    sources, comps = read_candidates(rep["candidates_file"])
    c = comps[0]
    assert c["brand"] == "HBRO" and c["mpn"] == "KAKUTEH7" and c["name"] == "HBRO-KAKUTEH7" and c["id"].startswith("RF-FC-") and c["datasheet_url"] == BF_CONFIG
    assert c["mcu"] == "STM32H743" and c["motor_outputs"] == 8 and c["uarts"] == 6 and c["motor_pins"][:2] == ["B00", "B01"] and len(c["motor_pins"]) == 8
    assert c["has_baro"] is True and c["has_osd"] is True and c["has_blackbox"] is True and c["firmware_support"] == ["betaflight"]
    assert c["provenance"]["motor_outputs"]["derivation"] == "stated" and "manufacturer_id" in c["notes"] and "gyro_count" in c["notes"]
    assert sources[0].publisher == "Betaflight" and sources[0].terms.value == "permits" and sources[0].licence is Licence.COMMERCIAL_OK and sources[0].title == "HBRO-KAKUTEH7.config"
    assert parse_component({k: v for k, v in c.items() if k != "capture"}).motor_pins[-1] == "C09"
    # the parser on the file directly, and the hygiene of the JSON hook
    rec2 = BETAFLIGHT.parse_specs(capture(BF_CONFIG, "text/plain"), fixture_bytes("raw.githubusercontent.com", "HBRO-KAKUTEH7.config"), "flight_controller", "KAKUTEH7")
    assert rec2.fields["uarts"] == 6 and rec2.unmapped["target"] == "HBRO-KAKUTEH7" and rec2.unmapped["board_name"] == "KAKUTEH7" and any("MOTOR resources" in n for n in rec2.notes)
    assert BETAFLIGHT.index_entries('{"message": "API rate limit exceeded"}', LISTING) == [] and BETAFLIGHT.index_entries("not json", LISTING) == []
    assert "parse_many" not in type(BETAFLIGHT).__dict__  # one target per file: refresh_specs takes the one-candidate path


def test_uiuc_discovers_data_files_from_a_volume_page_and_files_a_static_file(tmp_path):
    """CAT-030: the volume page is the seed; every static and sweep file is filed under the propeller the page lists it for; a static
    file becomes a propeller candidate with ct0 / cp0, the citation UIUC asks for, and no blade count or mass (none published)."""
    reg = Register()
    rule = reg.rule_for_host("m-selig.ae.illinois.edu")  # terms read 2026-10-10: no terms of use, a citation request → silent; the row permits a fetch
    assert rule is not None and rule.terms.value == "silent" and rule.robots.value == "none" and "cite UIUC" in rule.note
    assert reg.check(UIUC_VOL1).publisher.startswith("UIUC")
    assert UIUC.status == "built" and UIUC.seeds == VOLUME_PAGES and UIUC.licence is Licence.UNKNOWN and UIUC.route is AccessRoute.HTTP and "silent" in UIUC.note
    assert UIUC.extra["bulk_download"].endswith("UIUC-propDB.zip") and UIUC.extra["citation"].startswith("cite as: J.B. Brandt") and "<date downloaded>" in UIUC.extra["citation"]
    sess = FakeSession()
    sess.add(UIUC_VOL1, 200, fixture_text("m-selig.ae.illinois.edu", "propDB-volume-1_excerpt.html"))
    sess.add(UIUC_STATIC, 200, fixture_bytes("m-selig.ae.illinois.edu", "apcsf_8x3.8_static_2777rd.txt"), "text/plain", **{"Last-Modified": "Sat, 30 May 2015 19:11:12 GMT"})
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("uiuc", rt=rt)
    # the excerpt lists 20 static, 111 sweep and 8 geometry files: the geometry files are left out (no schema field); the other three volume pages are not in the fixture set
    assert rep["added"] == 131 and sess.urls() == list(VOLUME_PAGES) and sorted(rep["errors"]) == sorted(f"{u}: not fetched" for u in VOLUME_PAGES[1:])
    fr = Frontier(rt.settings.frontier_dir, "uiuc")
    rec = fr.records[UIUC_STATIC]
    assert rec.kind == "product" and rec.parent_url == UIUC_VOL1
    assert rec.meta == {"category": "propeller", "mpn": "APCSF_8X3.8", "title": "APC Slow Flyer 8x3.8", "brand": "APC", "series": "Slow Flyer", "file": "static", "run": "2777rd", "rpm": None,
                        "volume": "1", "reference": 4}
    sweep = fr.records[UIUC_DATA + "apcsf_8x3.8_2778rd_4007.txt"]
    assert sweep.meta["file"] == "sweep" and sweep.meta["rpm"] == 4007 and sweep.meta["mpn"] == "APCSF_8X3.8" and sweep.meta["title"] == "APC Slow Flyer 8x3.8"
    assert not any(u.endswith("_geom.txt") for u in fr.records) and UIUC_VOL1 not in fr.records and all(u.startswith(UIUC_DATA) for u in fr.records)
    assert all(r.meta["category"] == "propeller" and r.meta["mpn"] and r.meta["title"] for r in fr.records.values())
    assert fr.records[UIUC_DATA + "ma_9x4_static_rd0894.txt"].meta["title"] == "Master Airscrew 9x4" and fr.records[UIUC_DATA + "zin_9x6_static_2593rd.txt"].meta["brand"] == "Zingali"
    # the brand / series table the file parser uses agrees with the page for every family code the excerpt lists: all nineteen of volume 1
    entries = parse_volume_index(fixture_text("m-selig.ae.illinois.edu", "propDB-volume-1_excerpt.html"))
    assert {e["family"] for e in entries} == set(FAMILIES) and all(FAMILIES[e["family"]] == (e["brand"], e["series"]) for e in entries)
    # refresh: the one file the fixture set holds is parsed, the rest answer 404 and are marked gone; nothing is held, nothing fails
    rep = jobs.refresh_specs("uiuc", rt=rt)
    assert rep["fetched"] == 1 and rep["gone"] == 130 and rep["held"] == [] and rep["errors"] == [] and rep["candidates"] == 1
    sources, comps = read_candidates(rep["candidates_file"])
    src = sources[0]
    assert src.publisher == "UIUC Applied Aerodynamics Group" and src.publisher_class is PublisherClass.PRO_DATABASE and src.terms.value == "silent" and src.cost.value == "free"
    assert src.title == "apcsf_8x3.8_static_2777rd.txt" and src.note == "cite as: " + citation(date(2026, 10, 10)) and "(2026-10-10), UIUC Propeller Database, Vols 1-4" in src.note
    c = comps[0]
    assert c["brand"] == "APC" and c["mpn"] == "APCSF_8X3.8" and c["name"] == "APC Slow Flyer 8x3.8" and c["id"].startswith("RF-PRP-") and c["datasheet_url"] == UIUC_STATIC
    assert c["diameter_in"] == 8.0 and c["pitch_in"] == 3.8 and abs(c["ct0"] - 0.1030) < 1e-9 and abs(c["cp0"] - 0.0439) < 1e-9 and "blades" not in c and "mass_g_each" not in c
    assert set(c["provenance"]) == {"diameter_in", "pitch_in", "ct0", "cp0"} and all(p["derivation"] == "parsed_dat" and p["source_id"] == src.id for p in c["provenance"].values())
    assert c["notes"].startswith("cite as: J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig (2026-10-10), UIUC Propeller Database, Vols 1-4")
    assert "retrieved from https://m-selig.ae.illinois.edu/props/propDB.html" in c["notes"] and "median of 16 wind-tunnel points from 3030 to 7015 RPM (run 2777rd)" in c["notes"]
    assert '"volume": "1"' in c["notes"] and c["capture"]["url"] == UIUC_STATIC
    comp = parse_component({k: v for k, v in c.items() if k != "capture"})
    pub = {src.id: src.publisher_class}
    assert comp.unsourced_fields(pub) == ["blades", "units_per_pack"] and not comp.is_sourced(pub)  # schema defaults without provenance: a UIUC record promotes only merged with a maker's record
    # the parser straight from a capture, on each layout: a sweep file at one RPM (no sweep file is saved; the header-and-columns form, built here), a geometry file, a code outside the table
    sweep_rec = UIUC.parse_specs(capture(UIUC_DATA + "apcsf_8x3.8_2778rd_4007.txt", "text/plain"), b"J   CT   CP   eta\n0.1930  0.0924  0.0441  0.4043\n0.2490  0.0871  0.0434  0.4998\n",
                                 "propeller", "APCSF_8X3.8", "APC Slow Flyer 8x3.8")
    assert sweep_rec.fields == {"diameter_in": 8.0, "pitch_in": 3.8, "j_curve": [0.193, 0.249], "ct_curve": [0.0924, 0.0871], "cp_curve": [0.0441, 0.0434]} and sweep_rec.unmapped["rpm"] == "4007"
    assert sweep_rec.component_id() == c["id"] and any("sweep at 4007 RPM (run 2778rd): 2 points, J 0.193 to 0.249" in n for n in sweep_rec.notes)  # one component id across a propeller's files
    geom_rec = UIUC.parse_specs(capture(UIUC_DATA + "apcsf_9x4.7_geom.txt", "text/plain"), b"r/R  c/R  beta\n0.15  0.109  27.5\n", "propeller", "APCSF_9X4.7")
    assert geom_rec.fields == {"diameter_in": 9.0, "pitch_in": 4.7} and geom_rec.name == "APC Slow Flyer 9x4.7" and geom_rec.brand == "APC" and any("no field" in n for n in geom_rec.notes)
    other = UIUC.parse_specs(capture("https://m-selig.ae.illinois.edu/props/volume-2/data/newco_9x6_static_0001xx.txt", "text/plain"), b"RPM CT CP\n3000 0.1 0.05\n", "propeller", "NEWCO_9X6")
    assert other.brand == "NEWCO" and other.name == "NEWCO 9x6" and other.unmapped["volume"] == "2" and any("family code 'newco'" in n for n in other.notes) and other.fields["ct0"] == 0.1
    empty = UIUC.parse_specs(capture(UIUC_STATIC, "text/plain"), b"RPM CT CP\n", "propeller", "APCSF_8X3.8")
    assert empty.fields == {"diameter_in": 8.0, "pitch_in": 3.8} and any("no coefficients filed" in n for n in empty.notes)  # a static file without rows: no coefficients, no guess
    with pytest.raises(ValueError, match="not a UIUC data file name"):
        UIUC.parse_specs(capture(UIUC_VOL1), b"<html></html>", "propeller", "X")
    assert "parse_many" not in type(UIUC).__dict__  # one file per capture: refresh_specs takes the one-candidate path


def test_uiuc_index_page_is_the_terms_evidence_and_links_the_volumes():
    # the saved index page is the terms evidence: a citation request and a copyright line, nothing on automated access or copying
    page = fixture_text("m-selig.ae.illinois.edu", "propDB_excerpt.html")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
    assert "The recommended way to cite this webpage in a publication is:" in text and "1994 - 2026 UIUC Applied Aerodynamics Group" in text
    assert not re.search(r"(?i)permission|terms of use|automated|scrap|crawl|robot", text)
    assert 'href="download/UIUC-propDB.zip"' in page and all(f'href="volume-{n}/propDB-volume-{n}.html"' in page for n in (1, 2, 3, 4))
    assert not re.search(r'href="[^"]+\.txt"', page)  # the index links volumes and the zip, not data files: the volume pages are the seeds


def test_robots_fixtures_match_the_register_claims():
    """ardupilot.org allows everything ('Disallow:' empty); docs.px4.io publishes no rules at all; both rows say robots allowed."""
    rc = RobotsCache(None)
    for host, text in robots().items():
        rc.load_text(host, text)
    assert rc.allowed(AP_INDEX) and rc.allowed(AP_BOARD) and rc.allowed(PX_INDEX) and rc.allowed(PX_BOARD) and rc.crawl_delay("ardupilot.org") is None
    assert rc.verdict(PX_INDEX).value == "allowed" and rc.sitemaps("docs.px4.io") == ["https://docs.px4.io/sitemap.xml"]
    assert "Disallow:\n" in fixture_text("ardupilot.org", "robots.txt") and "Disallow" not in fixture_text("docs.px4.io", "robots.txt")
    reg = Register()
    assert reg.rule_for_host("ardupilot.org").robots.value == "allowed" and reg.rule_for_host("docs.px4.io").robots.value == "allowed"
