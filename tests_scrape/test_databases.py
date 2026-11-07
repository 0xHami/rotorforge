"""Database adapters (SCR-016) on saved pages: ArduPilot's autopilot index and a board page, PX4's flight-controller index and a
board page, the Betaflight unified-targets directory listing (GitHub API) and one target file, the UIUC propDB index.
Discovery files one record per board with category and MPN, `parse_many` splits an index capture into one candidate per
board, `parse_specs` yields the flight-controller fields the engine schema has, the gated placeholders keep no seeds, and
nothing here opens the network (the conftest blocks sockets)."""
from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.access import AccessDenied
from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.schema.components import parse_component
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, host_class_of
from rotorforge_scrape.adapters.databases import ARDUPILOT, BETAFLIGHT, MQTB, PX4, UIUC
from rotorforge_scrape.adapters.databases.betaflight import LISTING
from rotorforge_scrape.adapters.databases.mqtb import READER_GAP, fetch_motor_tests
from rotorforge_scrape.adapters.databases.uiuc import PARSER_GAP, VOLUME_PAGES
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import RobotsCache

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 10, 10, 23, 0, tzinfo=UTC)
AP_INDEX = "https://ardupilot.org/copter/docs/common-autopilots.html"
AP_BOARD = "https://ardupilot.org/copter/docs/common-holybro-pixhawk6C.html"
PX_INDEX = "https://docs.px4.io/main/en/flight_controller/"
PX_BOARD = "https://docs.px4.io/main/en/flight_controller/pixhawk6c.html"
BF_CONFIG = "https://raw.githubusercontent.com/betaflight/unified-targets/master/configs/default/HBRO-KAKUTEH7.config"
BF_HEADER = "https://raw.githubusercontent.com/betaflight/config/master/configs/SPEEDYBEEF405V4/config.h"
ENGINE_FW = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ingest" / "firmware"  # the engine's firmware fixtures; the synthetic config.h lives there (tests/fixtures/ only)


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
    assert UIUC.kind == "database" and UIUC.publisher_class is PublisherClass.PRO_DATABASE and UIUC.status == "placeholder" and UIUC.seeds == ()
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
    for a in (ARDUPILOT, PX4, BETAFLIGHT):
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
    assert BETAFLIGHT.is_product_url(BF_CONFIG) and BETAFLIGHT.is_product_url(BF_HEADER) and BETAFLIGHT.mpn_of(BF_HEADER) == "SPEEDYBEEF405V4"  # CAT-029: both repository layouts
    assert not BETAFLIGHT.is_product_url("https://raw.githubusercontent.com/betaflight/config/master/README.md") and BETAFLIGHT.mpn_of("configs/SPEEDYBEEF405V4/") is None
    assert adapter_for_url(BF_CONFIG).name == "betaflight_targets" and adapter_for_url(LISTING).name == "betaflight_targets" and adapter_for_url(PX_BOARD).name == "px4_hw"
    assert UIUC.category_of() == "propeller" and UIUC.mpn_of("https://m-selig.ae.illinois.edu/props/volume-1/data/apcsf_8x38_geom.txt") == "APCSF_8X38_GEOM" and UIUC.mpn_of("propDB.html") is None
    assert UIUC.is_product_url("https://m-selig.ae.illinois.edu/props/volume-2/data/some_file.txt") and not UIUC.is_product_url("https://m-selig.ae.illinois.edu/props/propDB.html")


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
    assert set(page["provenance"]) == {"motor_outputs", "uarts", "mcu", "firmware_support", "offboard_capable"} and page["provenance"]["motor_outputs"]["derivation"] == "parsed_html"
    # CAT-028: the SERIAL0..7 list is counted by its UART targets (SERIAL0 and SERIAL7 are USB, not UARTs); the page names the family 'STM32H7 cpus', so that is the MCU
    assert page["uarts"] == 6 and page["mcu"] == "STM32H7" and page["provenance"]["uarts"]["derivation"] == "parsed_html"
    assert '"motor_outputs_from": "16 PWM outputs"' in page["notes"] and '"uarts_from": "SERIAL mapping: 6 of 8' in page["notes"] and "UART7" in page["notes"]
    assert '"mcu_from"' in page["notes"] and "family" in page["notes"]
    retired = [c for c in comps if '"discontinued": "true"' in c.get("notes", "")]
    assert len(retired) == 12 and all(c["firmware_support"] == ["ardupilot"] and c["offboard_capable"] is True for c in retired)  # still supported, no longer sold
    comp = parse_component({k: v for k, v in page.items() if k != "capture"})
    assert comp.mcu == "STM32H7" and comp.uarts == 6 and comp.motor_outputs == 16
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
    assert f["motor_outputs"] == 16 and f["uarts"] == 3  # CAT-028: '16- PWM servo outputs (8 from IO, 8 from FMU)' and '3 general purpose serial ports'
    assert cands.unmapped["motor_outputs_from"] == "16- PWM servo outputs" and cands.unmapped["uarts_from"] == "3 general purpose serial ports" and "mcu_from" not in cands.unmapped
    assert list(cands.unmapped)[:2] == ["motor_outputs_from", "uarts_from"]  # the derivations lead the unmapped block so they survive the record's 500-character notes cut
    assert "cells_min" not in f and "cells_max" not in f and "io_a" not in f  # the key/value parser's prose mis-reads are left out and named
    assert any("cells_max" in n and "left out" in n for n in cands.notes) and "FMU Processor" in cands.unmapped and cands.source.title == "Holybro Pixhawk 6C"
    assert any("uarts from '3 general purpose serial ports'" in n for n in cands.notes)
    assert cands.brand == "PX4" and cands.mpn == "PIXHAWK6C" and cands.component_id().startswith("RF-FC-")
    comp = parse_component({k: v for k, v in cands.to_component_dict().items() if k != "capture"})
    assert comp.mass_g == 59.3 and comp.dims.l_mm == 84.8 and set(comp.provenance) == set(f) and comp.uarts == 3 and comp.motor_outputs == 16
    assert '"uarts_from": "3 general purpose serial ports"' in comp.notes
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
    assert rec2.unmapped["target_format"] == "unified" and any("unified target" in n for n in rec2.notes)


def test_betaflight_adapter_reads_a_config_h_header_when_that_is_the_entry(tmp_path):
    """CAT-029: the betaflight/config layout (4.5+ boards) through the same adapter. The URL names the board, the content picks the parser,
    the pins come out in the CLI resource form the generated CLI uses (OUT-022), and the same board through either layout lands on one
    component id. The header is the synthetic transcription under tests/fixtures/ (the live file answered 404 on 2026-11-07), so this
    proves the parser on the published layout, not the repository's current state."""
    body = (ENGINE_FW / "SPEEDYBEEF405V4_config.h").read_bytes()
    assert BETAFLIGHT.is_product_url(BF_HEADER) and adapter_for_url(BF_HEADER).name == "betaflight_targets" and BETAFLIGHT.mpn_of(BF_HEADER) == "SPEEDYBEEF405V4"
    assert BETAFLIGHT.target_of(BF_HEADER) == (None, "SPEEDYBEEF405V4") and BETAFLIGHT.target_of("configs/SPEEDYBEEF405V4/config.h") == (None, "SPEEDYBEEF405V4")
    assert BETAFLIGHT.target_of("HBRO-KAKUTEH7.config") == ("HBRO", "KAKUTEH7") and BETAFLIGHT.target_of("config.h") is None
    rec = BETAFLIGHT.parse_specs(capture(BF_HEADER, "text/plain"), body, "flight_controller", "SPEEDYBEEF405V4")
    assert rec.brand == "SPBE" and rec.mpn == "SPEEDYBEEF405V4" and rec.name == "SPBE-SPEEDYBEEF405V4" and rec.source.title == "SPEEDYBEEF405V4/config.h"
    f = rec.fields
    assert f["mcu"] == "STM32F405" and f["motor_outputs"] == 8 and f["motor_pins"] == ["B06", "B07", "B00", "B01", "C08", "C09", "B10", "A15"] and f["uarts"] == 6
    assert f["imus"] == ["ICM42688P"] and f["has_baro"] is True and f["has_osd"] is True and f["has_blackbox"] is True and f["firmware_support"] == ["betaflight"]
    assert rec.unmapped["target_format"] == "config.h" and rec.unmapped["target"] == "SPBE-SPEEDYBEEF405V4" and rec.unmapped["board_name"] == "SPEEDYBEEF405V4"
    assert any("config.h" in n and "PB6" in n and "B06" in n for n in rec.notes) and rec.source.publisher == "Betaflight"
    comp = parse_component({k: v for k, v in rec.to_component_dict().items() if k != "capture"})
    assert comp.motor_pins[0] == "B06" and comp.uarts == 6 and comp.id.startswith("RF-FC-") and set(comp.provenance) == set(f)
    uni = BETAFLIGHT.parse_specs(capture("https://raw.githubusercontent.com/betaflight/unified-targets/master/configs/default/SPBE-SPEEDYBEEF405V4.config", "text/plain"),
                                 (ENGINE_FW / "SPBE-SPEEDYBEEF405V4.config").read_bytes(), "flight_controller", "SPEEDYBEEF405V4")
    assert uni.component_id() == rec.component_id() and uni.fields["motor_pins"] == f["motor_pins"] and uni.fields["uarts"] == f["uarts"] and uni.fields["mcu"] == f["mcu"]
    # a header with no board name takes the board from the URL; a header the parser does not recognise yields no fields and says so
    anon = BETAFLIGHT.parse_specs(capture(BF_HEADER, "text/plain"), b"#pragma once\n#define FC_TARGET_MCU STM32F405\n#define MOTOR1_PIN PB6\n", "flight_controller", "X")
    assert anon.brand == "Betaflight" and anon.mpn == "SPEEDYBEEF405V4" and anon.fields == {"firmware_support": ["betaflight"], "mcu": "STM32F405", "motor_outputs": 1, "motor_pins": ["B06"]}
    odd = BETAFLIGHT.parse_specs(capture(BF_HEADER, "text/plain"), b"<html>moved</html>", "flight_controller", "X")
    assert odd.fields == {"firmware_support": ["betaflight"]} and any("not recognised" in n for n in odd.notes) and odd.unmapped["target_format"] == "unknown"
    # a directory listing of the config repository: the file entry is config.h and the board is in its path; directories and other files are left out
    listing = json.dumps([{"name": "config.h", "type": "file", "download_url": BF_HEADER}, {"name": "SPEEDYBEEF405V4", "type": "dir", "download_url": None},
                          {"name": "README.md", "type": "file", "download_url": "https://raw.githubusercontent.com/betaflight/config/master/README.md"}])
    entries = BETAFLIGHT.index_entries(listing, "https://api.github.com/repos/betaflight/config/contents/configs/SPEEDYBEEF405V4")
    assert entries == [(BF_HEADER, {"category": "flight_controller", "mpn": "SPEEDYBEEF405V4", "manufacturer_id": None, "title": "SPEEDYBEEF405V4/config.h"})]
    assert BETAFLIGHT.seeds == (LISTING,) and "404" in BETAFLIGHT.note  # the config repository is not seeded: its known layout answered 404 on 2026-11-07, so it must be listed first
    # end to end: a frontier record of that shape goes through refresh_specs to a candidate with the header's fields
    sess = session()
    sess.add(BF_HEADER, 200, body, "text/plain; charset=utf-8")
    rt = make_runtime(tmp_path, sess, NOW)
    fr = Frontier(rt.settings.frontier_dir, "betaflight_targets")
    fr.add(BF_HEADER, "product", meta={"category": "flight_controller", "mpn": "SPEEDYBEEF405V4", "manufacturer_id": None, "title": "SPEEDYBEEF405V4/config.h"})
    fr.save()
    rep = jobs.refresh_specs("betaflight_targets", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 1 and rep["errors"] == [] and sess.urls() == [BF_HEADER]
    sources, comps = read_candidates(rep["candidates_file"])
    c = comps[0]
    assert c["brand"] == "SPBE" and c["mpn"] == "SPEEDYBEEF405V4" and c["motor_pins"] == f["motor_pins"] and c["uarts"] == 6 and c["mcu"] == "STM32F405" and c["datasheet_url"] == BF_HEADER
    assert c["provenance"]["motor_pins"]["derivation"] == "stated" and '"target_format": "config.h"' in c["notes"] and sources[0].title == "SPEEDYBEEF405V4/config.h"


def test_uiuc_has_its_register_row_and_waits_for_an_engine_parser(tmp_path):
    reg = Register()
    rule = reg.rule_for_host("m-selig.ae.illinois.edu")  # terms read 2026-10-10: no terms of use, a citation request → silent; the row permits a fetch
    assert rule is not None and rule.terms.value == "silent" and rule.robots.value == "none" and "cite UIUC" in rule.note
    assert reg.check("https://m-selig.ae.illinois.edu/props/propDB.html").publisher.startswith("UIUC")
    # the adapter stays a placeholder for another reason: the engine has no parser for the UIUC file layout (docs/SOURCES.md)
    assert UIUC.status == "placeholder" and UIUC.seeds == () and UIUC.extra["seeds_when_registered"] == VOLUME_PAGES and UIUC.extra["bulk_download"].endswith("UIUC-propDB.zip")
    assert UIUC.licence is Licence.UNKNOWN and UIUC.route is AccessRoute.HTTP and "silent" in UIUC.note
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("uiuc", rt=rt)
    assert rep["added"] == 0 and rep["skipped"].startswith("adapter is placeholder") and sess.calls == []
    with pytest.raises(NotImplementedError, match="no engine parser"):
        UIUC.parse_specs(capture("https://m-selig.ae.illinois.edu/props/volume-1/data/x.txt", "text/plain"), b"RPM CT CP", "propeller", "X")
    assert "APC PER3" in PARSER_GAP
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
