"""Package firmware on saved inputs (CAT-029, CAT-028 firmware prose). The betaflight_targets adapter on the real betaflight/config header
(tests/fixtures/ingest/firmware/SPEEDYBEEF405V4_config.h) and on the repository's records saved through the recorded route on 2026-11-07
(the repository record, the `configs` directory as an excerpt, the SpeedyBee folder `configs/SPBE` and the board folder
`configs/SPBE/SPEEDYBEEF405V4`, whole); the ArduPilot and PX4 board-page candidates with the phrase behind each count. Nothing here opens
the network (the conftest blocks sockets)."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.firmware_targets import parse_betaflight_config
from rotorforge_engine.schema.components import parse_component
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters import adapter_for_url
from rotorforge_scrape.adapters.databases import ARDUPILOT, BETAFLIGHT, PX4
from rotorforge_scrape.adapters.databases.betaflight import CONFIG_TREE, LISTING
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
CONFIGS = "https://api.github.com/repos/betaflight/config/contents/configs"
BF_HEADER = "https://raw.githubusercontent.com/betaflight/config/master/configs/SPBE/SPEEDYBEEF405V4/config.h"
BF_UNIFIED = "https://raw.githubusercontent.com/betaflight/unified-targets/master/configs/default/SPBE-SPEEDYBEEF405V4.config"
AP_BOARD = "https://ardupilot.org/copter/docs/common-holybro-pixhawk6C.html"
PX_BOARD = "https://docs.px4.io/main/en/flight_controller/pixhawk6c.html"
ENGINE_FW = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ingest" / "firmware"  # the real header and the unified target live with the engine's parser fixtures
PINS = ["B06", "B07", "B00", "B01", "C08", "C09", "B10", "A15"]


def capture(url: str, content_type: str = "text/html", fetched: date = date(2026, 11, 7)) -> RawCapture:
    return RawCapture(url=url, fetched_at=fetched, content_type=content_type, sha256="0" * 64, path="/tmp/x")


def header() -> bytes:
    return (ENGINE_FW / "SPEEDYBEEF405V4_config.h").read_bytes()


def test_betaflight_adapter_names_boards_by_the_config_repository_layout():
    """CAT-029: betaflight/config keeps one folder per manufacturer id under `configs` and one folder per board inside it, each with its
    `config.h`. The path names the manufacturer and the board; a one-level path such as configs/SPEEDYBEEF405V4/config.h is not the layout and not a target."""
    assert BETAFLIGHT.target_of(BF_HEADER) == ("SPBE", "SPEEDYBEEF405V4") and BETAFLIGHT.target_of("configs/SPBE/SPEEDYBEEF405V4/config.h") == ("SPBE", "SPEEDYBEEF405V4")
    assert BETAFLIGHT.mpn_of(BF_HEADER) == "SPEEDYBEEF405V4" and BETAFLIGHT.is_product_url(BF_HEADER) and adapter_for_url(BF_HEADER).name == "betaflight_targets"
    assert BETAFLIGHT.target_of("configs/SPEEDYBEEF405V4/config.h") is None and BETAFLIGHT.target_of("config.h") is None and BETAFLIGHT.target_of("configs/SPBE") is None
    assert not BETAFLIGHT.is_product_url("https://raw.githubusercontent.com/betaflight/config/master/configs/SPEEDYBEEF405V4/config.h")
    assert not BETAFLIGHT.is_product_url("https://raw.githubusercontent.com/betaflight/config/master/Manufacturers.md") and BETAFLIGHT.target_of("HBRO-KAKUTEH7.config") == ("HBRO", "KAKUTEH7")
    # the saved `configs` listing: manufacturer folders named by the ids the headers carry, none of them a board
    top = json.loads(fixture_bytes("api.github.com", "betaflight-config_configs_excerpt.json"))
    assert len(top) == 14 and all(e["type"] == "dir" and e["path"] == f"configs/{e['name']}" and e["download_url"] is None for e in top)
    assert {"HBRO", "MTKS", "SPBE"} <= {e["name"] for e in top} and all(BETAFLIGHT.target_of(e["path"]) is None for e in top)
    # the saved SpeedyBee folder: sixteen board folders; each board's header path names SPBE and the board, and its raw URL is this adapter's
    spbe = json.loads(fixture_bytes("api.github.com", "betaflight-config_configs_SPBE.json"))
    assert len(spbe) == 16 and all(e["type"] == "dir" for e in spbe) and {"SPEEDYBEEF405V4", "SPEEDYBEEF7V3", "SPEEDYBEE_F745_AIO"} <= {e["name"] for e in spbe}
    for e in spbe:
        ref = e["url"].split("?ref=", 1)[1]
        raw = f"https://raw.githubusercontent.com/betaflight/config/{ref}/{e['path']}/config.h"
        assert BETAFLIGHT.target_of(raw) == ("SPBE", e["name"]) and BETAFLIGHT.is_product_url(raw) and adapter_for_url(raw).name == "betaflight_targets"
    assert f"https://raw.githubusercontent.com/betaflight/config/master/{next(e['path'] for e in spbe if e['name'] == 'SPEEDYBEEF405V4')}/config.h" == BF_HEADER
    # a directory is not a target file: neither listing files anything (the headers sit two folders down; the seed that names them is the trees listing)
    assert BETAFLIGHT.index_entries(json.dumps(top), CONFIGS) == [] and BETAFLIGHT.index_entries(json.dumps(spbe), CONFIGS + "/SPBE") == []
    # the saved board folder holds one file entry, the header, which is filed at its download URL by the path
    board_body = fixture_bytes("api.github.com", "betaflight-config_configs_SPBE_SPEEDYBEEF405V4.json").decode()
    board = json.loads(board_body)
    assert [(e["name"], e["type"], e["download_url"]) for e in board] == [("config.h", "file", BF_HEADER)]
    filed = [(BF_HEADER, {"category": "flight_controller", "mpn": "SPEEDYBEEF405V4", "manufacturer_id": "SPBE", "title": "SPBE/SPEEDYBEEF405V4/config.h"})]
    assert BETAFLIGHT.index_entries(board_body, CONFIGS + "/SPBE/SPEEDYBEEF405V4") == filed
    # another file in a board folder is no target file (this README entry is synthetic: the saved folder has none)
    readme = {**board[0], "name": "README.md", "path": "configs/SPBE/SPEEDYBEEF405V4/README.md", "download_url": BF_HEADER.replace("config.h", "README.md")}
    assert BETAFLIGHT.index_entries(json.dumps(board + [readme]), CONFIGS + "/SPBE/SPEEDYBEEF405V4") == filed
    # not seeded yet: the unified-targets listing stays the one seed, and the note names the one-request listing of every header
    assert BETAFLIGHT.seeds == (LISTING,) and CONFIG_TREE == "https://api.github.com/repos/betaflight/config/git/trees/master?recursive=1" and CONFIG_TREE in BETAFLIGHT.note
    assert "configs/<MFR>/<BOARD>/config.h" in BETAFLIGHT.note and "404" not in BETAFLIGHT.note


def test_the_saved_header_is_the_published_file():
    """CAT-029 provenance. The board folder's listing, saved through the recorded route, gives the published config.h's git blob id and size; the
    engine's fixture hashes to that blob id, so it is the published file byte for byte, and its sha256 is the one the capture of the raw file
    recorded. The saved repository record gives the default branch that the header's raw URL and the trees listing name, and the licence."""
    data = header()
    entry = json.loads(fixture_bytes("api.github.com", "betaflight-config_configs_SPBE_SPEEDYBEEF405V4.json"))[0]
    assert entry["path"] == "configs/SPBE/SPEEDYBEEF405V4/config.h" and entry["size"] == len(data) == 3396
    assert entry["sha"] == hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == "40446e721c438a25f26e39b20c6f57d7eaeb3fcc"
    assert hashlib.sha256(data).hexdigest() == "7a95491001afa775b933dd9b628525bd28f7ed93e982a2a42f08319b86d5335c"
    repo = json.loads(fixture_bytes("api.github.com", "betaflight-config_repo.json"))
    assert repo["full_name"] == "betaflight/config" and repo["default_branch"] == "master" and repo["license"]["spdx_id"] == "GPL-3.0"
    assert f"/betaflight/config/{repo['default_branch']}/configs/" in BF_HEADER and CONFIG_TREE.endswith(f"/git/trees/{repo['default_branch']}?recursive=1")


def test_a_bus_assignment_is_no_fitted_device():
    """has_baro in both layouts: a bus assignment names a bus for a sensor that may not be fitted. Through the adapter, the real header without
    its two USE_BARO lines keeps BARO_I2C_INSTANCE and states no baro; the note names has_baro as unverified. The real unified target
    HBRO-KAKUTEH7.config declares its baro (#define USE_BARO) and sets mag_bustype and mag_i2c_device without declaring a magnetometer;
    without its USE_BARO lines, its baro bus settings alone state no baro."""
    no_baro = header().replace(b"#define USE_BARO_DPS310\n", b"").replace(b"#define USE_BARO\n", b"")
    assert b"USE_BARO" not in no_baro and b"#define BARO_I2C_INSTANCE I2CDEV_1" in no_baro
    nb = BETAFLIGHT.parse_specs(capture(BF_HEADER, "text/plain"), no_baro, "flight_controller", "SPEEDYBEEF405V4")
    assert "has_baro" not in nb.fields and nb.fields["has_osd"] is True and nb.fields["has_blackbox"] is True and nb.fields["uarts"] == 6
    assert any(n.startswith("left out as unverified") and n.endswith(": has_baro") for n in nb.notes)
    kakute = fixture_text("raw.githubusercontent.com", "HBRO-KAKUTEH7.config")
    assert "#define USE_BARO\n" in kakute and "set mag_bustype = I2C" in kakute and "set mag_i2c_device = 1" in kakute and "USE_MAG" not in kakute
    assert parse_betaflight_config(kakute)["has_baro"] is True
    bus_only = kakute.replace("#define USE_BARO_BMP280\n", "").replace("#define USE_BARO\n", "")
    assert "set baro_bustype = I2C" in bus_only and "BARO_CS" not in bus_only and parse_betaflight_config(bus_only)["has_baro"] is False


def test_betaflight_adapter_reads_the_real_config_h():
    """CAT-029: the real header through the adapter. The brand is the manufacturer id, the pins come out in the CLI resource form the generated
    CLI uses (OUT-022), and the same board through either repository layout lands on one component id."""
    rec = BETAFLIGHT.parse_specs(capture(BF_HEADER, "text/plain"), header(), "flight_controller", "SPEEDYBEEF405V4")
    assert rec.brand == "SPBE" and rec.mpn == "SPEEDYBEEF405V4" and rec.name == "SPBE-SPEEDYBEEF405V4" and rec.source.publisher == "Betaflight"
    assert rec.source.title == "SPBE/SPEEDYBEEF405V4/config.h" and rec.source.url == BF_HEADER
    f = rec.fields
    assert f == {"firmware_support": ["betaflight"], "mcu": "STM32F405", "motor_outputs": 8, "motor_pins": PINS, "uarts": 6, "imus": ["ICM42688P"], "has_baro": True,
                 "has_osd": True, "has_blackbox": True}
    assert rec.unmapped["target_format"] == "config.h" and rec.unmapped["target"] == "SPBE-SPEEDYBEEF405V4" and rec.unmapped["board_name"] == "SPEEDYBEEF405V4"
    assert rec.unmapped["manufacturer_id"] == "SPBE" and rec.unmapped["gyro_count"] == "1"
    assert any("config.h" in n and "MOTORn_PIN" in n and "PB6 → B06" in n for n in rec.notes) and not any("left out" in n for n in rec.notes)
    comp = parse_component({k: v for k, v in rec.to_component_dict().items() if k != "capture"})
    assert comp.motor_pins == PINS and comp.uarts == 6 and comp.mcu == "STM32F405" and comp.id.startswith("RF-FC-") and set(comp.provenance) == set(f)
    assert all(p.derivation.value == "stated" for p in comp.provenance.values())
    uni = BETAFLIGHT.parse_specs(capture(BF_UNIFIED, "text/plain", date(2026, 10, 10)), (ENGINE_FW / "SPBE-SPEEDYBEEF405V4.config").read_bytes(), "flight_controller", "SPEEDYBEEF405V4")
    assert uni.component_id() == rec.component_id() and uni.unmapped["target_format"] == "unified" and any("unified target" in n for n in uni.notes)
    assert {k: uni.fields[k] for k in ("motor_pins", "uarts", "mcu", "motor_outputs")} == {"motor_pins": PINS, "uarts": 6, "mcu": "STM32F405", "motor_outputs": 8}
    # a header without board name or manufacturer id takes both from its path; what it does not configure is named, not stated as absent
    anon = BETAFLIGHT.parse_specs(capture(BF_HEADER, "text/plain"), b"#pragma once\n#define FC_TARGET_MCU STM32F405\n#define MOTOR1_PIN PB6\n", "flight_controller", "X")
    assert anon.brand == "SPBE" and anon.mpn == "SPEEDYBEEF405V4" and anon.fields == {"firmware_support": ["betaflight"], "mcu": "STM32F405", "motor_outputs": 1, "motor_pins": ["B06"]}
    assert any("left out as unverified" in n and "has_baro, has_blackbox, has_osd" in n for n in anon.notes)
    odd = BETAFLIGHT.parse_specs(capture(BF_HEADER, "text/plain"), b"<html>moved</html>", "flight_controller", "X")
    assert odd.fields == {"firmware_support": ["betaflight"]} and any("not recognised" in n for n in odd.notes) and odd.unmapped["target_format"] == "unknown"


def test_betaflight_config_h_record_goes_through_refresh_specs(tmp_path):
    """CAT-029 end to end: a frontier record at the header's raw URL is fetched once and becomes a candidate with the header's fields."""
    sess = FakeSession()
    sess.add(BF_HEADER, 200, header(), "text/plain; charset=utf-8")
    rt = make_runtime(tmp_path, sess, NOW)
    fr = Frontier(rt.settings.frontier_dir, "betaflight_targets")
    fr.add(BF_HEADER, "product", meta={"category": "flight_controller", "mpn": "SPEEDYBEEF405V4", "manufacturer_id": "SPBE", "title": "SPBE/SPEEDYBEEF405V4/config.h"})
    fr.save()
    rep = jobs.refresh_specs("betaflight_targets", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 1 and rep["errors"] == [] and rep["held"] == [] and sess.urls() == [BF_HEADER]
    sources, comps = read_candidates(rep["candidates_file"])
    c = comps[0]
    assert c["brand"] == "SPBE" and c["mpn"] == "SPEEDYBEEF405V4" and c["motor_pins"] == PINS and c["uarts"] == 6 and c["mcu"] == "STM32F405" and c["datasheet_url"] == BF_HEADER
    assert c["imus"] == ["ICM42688P"] and c["has_blackbox"] is True and c["firmware_support"] == ["betaflight"]
    assert c["provenance"]["motor_pins"]["derivation"] == "stated" and '"target_format": "config.h"' in c["notes"] and sources[0].title == "SPBE/SPEEDYBEEF405V4/config.h"
    assert sources[0].publisher == "Betaflight" and sources[0].terms.value == "permits"


def test_board_page_candidates_carry_the_phrase_behind_each_count():
    """CAT-028, the firmware prose part, through the ArduPilot and PX4 adapters: the counts become fields with derivation parsed_html, and the
    phrase each was read from leads the unmapped block, so it survives the record's notes cut and lands in the component's notes."""
    ap = ARDUPILOT.parse_specs(capture(AP_BOARD), fixture_bytes("ardupilot.org", "common-holybro-pixhawk6C_excerpt.html"), "flight_controller", "HOLYBRO-PIXHAWK6C",
                               "Holybro Pixhawk6C/ 6C Mini")
    assert ap.fields == {"motor_outputs": 16, "uarts": 6, "mcu": "STM32H7", "firmware_support": ["ardupilot"], "offboard_capable": True}
    assert list(ap.unmapped)[:3] == ["motor_outputs_from", "uarts_from", "mcu_from"] and ap.unmapped["motor_outputs_from"] == "16 PWM outputs"
    assert ap.unmapped["uarts_from"] == "SERIAL mapping: 6 of 8 SERIALn entries map to a UART (UART7, UART5, USART1, UART8, USART2, USART3)"
    assert ap.unmapped["mcu_from"] == "the page names the family STM32H7, not a part number"
    assert any("uarts from 'SERIAL mapping: 6 of 8" in n and "mcu from 'the page names the family STM32H7" in n for n in ap.notes)
    comp = parse_component({k: v for k, v in ap.to_component_dict().items() if k != "capture"})
    assert comp.uarts == 6 and comp.mcu == "STM32H7" and comp.motor_outputs == 16 and comp.provenance["uarts"].derivation.value == "parsed_html"
    assert '"uarts_from": "SERIAL mapping: 6 of 8' in comp.notes and '"mcu_from"' in comp.notes
    px = PX4.parse_specs(capture(PX_BOARD), fixture_bytes("docs.px4.io", "pixhawk6c_excerpt.html"), "flight_controller", "PIXHAWK6C", "Holybro Pixhawk 6C (FMUv6C)")
    assert px.fields["motor_outputs"] == 16 and px.fields["uarts"] == 3 and px.fields["mcu"] == "STM32H743"  # '16- PWM servo outputs (8 from IO, 8 from FMU)'
    assert px.unmapped["motor_outputs_from"] == "16- PWM servo outputs" and px.unmapped["uarts_from"] == "3 general purpose serial ports" and "mcu_from" not in px.unmapped
    assert list(px.unmapped)[:2] == ["motor_outputs_from", "uarts_from"] and any("uarts from '3 general purpose serial ports'" in n for n in px.notes)
    comp = parse_component({k: v for k, v in px.to_component_dict().items() if k != "capture"})
    assert comp.uarts == 3 and comp.motor_outputs == 16 and set(comp.provenance) == set(px.fields) and '"uarts_from": "3 general purpose serial ports"' in comp.notes
