"""Package firmware (CAT-029, CAT-028 firmware prose): the Betaflight config.h parser on a real header, the device rule of both target layouts
on real targets, and the board-page counts PX4 and ArduPilot write in prose. Inputs are the files under tests/fixtures/ingest/firmware/ and
saved ArduPilot and PX4 board pages and Betaflight headers under tests_scrape/fixtures/ (README there). SPEEDYBEEF405V4_config.h is the real header, saved verbatim on 2026-11-07 from
raw.githubusercontent.com/betaflight/config/master/configs/SPBE/SPEEDYBEEF405V4/config.h (GPL-3.0); SPBE-SPEEDYBEEF405V4.config is the unified
target of the same board saved 2026-10-10 (an excerpt). AIRB-AIRBOTF4, AIRB-AIRBOTF4SD, AFNG-ALIENFLIGHTF4, CLNE-FREEAXISF4 and BEFH-BETAFPVF405
(.config) are real unified targets saved whole on 2026-11-07 by the live acquisition pass. Every real file has its row in
tests_scrape/fixtures/README.md. The short headers and configs written inside the tests are synthetic and only pin edge cases."""
from __future__ import annotations

import re
from pathlib import Path

from rotorforge_engine.catalog.ingest.firmware_targets import (
    betaflight_target_format,
    board_page_facts,
    cli_pin,
    parse_betaflight_config,
    parse_betaflight_config_h,
    parse_betaflight_target,
)

FW = Path(__file__).parent / "fixtures" / "ingest" / "firmware"
SCRAPE_FX = Path(__file__).parent.parent / "tests_scrape" / "fixtures"
SPEEDYBEE_PINS = ["B06", "B07", "B00", "B01", "C08", "C09", "B10", "A15"]


def test_betaflight_config_h_header_yields_outputs_pins_uarts_gyro_and_mcu():
    """CAT-029: the real betaflight/config header of the SpeedyBee F405 V4 (Betaflight 4.5+, configs/SPBE/SPEEDYBEEF405V4/config.h) states, field
    for field, what the board's saved unified target verifies: eight motor pins in the CLI resource form, six UARTs, the MCU, one gyro, OSD and
    blackbox. The header also declares its IMU driver, the ICM42688P, which names no fitted IMU (CAT-048: a driver is a sensor the build
    supports). Neither file wires the barometer: the header declares its drivers (USE_BARO, USE_BARO_DPS310) and puts it on I2C, the unified
    target sets its I2C bus; I2C has no chip select, so both leave the baro unverified."""
    text = (FW / "SPEEDYBEEF405V4_config.h").read_text()
    unified = (FW / "SPBE-SPEEDYBEEF405V4.config").read_text()
    assert text.startswith("/*\n * This file is part of Betaflight.") and "#pragma once" in text  # the published file (blob id checked in tests_scrape/test_firmware.py)
    assert betaflight_target_format(text) == "config.h" and betaflight_target_format(unified) == "unified" and betaflight_target_format("not a target") is None
    h = parse_betaflight_config_h(text)
    driver = ("the header declares 1 IMU driver (ICM42688P) and wires 1 gyro (GYRO_1): a driver names a sensor the build supports, not one the board "
              "carries, so the header names no fitted IMU")
    assert h == {"firmware_support": ["betaflight"], "board_name": "SPEEDYBEEF405V4", "manufacturer_id": "SPBE", "mcu": "STM32F405", "motor_outputs": 8,
                 "motor_pins": SPEEDYBEE_PINS, "uarts": 6, "imus_unread": driver, "has_baro": False, "has_osd": True, "has_blackbox": True, "gyro_count": 1}
    u = parse_betaflight_config(unified)
    assert "#define BARO_I2C_INSTANCE I2CDEV_1" in text and "set baro_bustype = I2C" in unified and "BARO_CS" not in text + unified
    verified = {k: v for k, v in u.items() if v not in (0, [], False)}
    assert {k: h[k] for k in verified} == verified and set(h) - set(u) == {"imus_unread"} and u["has_baro"] is False
    # what the real file holds that the parser must not count: a servo output with a trailing comment, the twelve continuation lines of the
    # timer map (PB15, PB14, PA8 and PA3 among them), and three port assignments naming UARTs without a pin (UART5 has an RX pin only)
    assert "#define SERVO1_PIN PB15   //S9" in text and "B15" not in h["motor_pins"]
    assert text.count("TIMER_PIN_MAP(") == 12 and "#define TIMER_PIN_MAPPING \\\n" in text
    assert "#define SERIALRX_UART SERIAL_PORT_USART2" in text and "#define ESC_SENSOR_UART SERIAL_PORT_UART5" in text and "#define UART5_RX_PIN PD2" in text
    # the SD card's chip select is SDCARD_SPI_CS_PIN in the header, the pin the unified target calls SDCARD_CS; either alone is a configured blackbox
    assert "#define SDCARD_SPI_CS_PIN PC14" in text and "resource SDCARD_CS 1 C14" in unified
    assert parse_betaflight_config_h("#define SDCARD_SPI_CS_PIN PC14\n")["has_blackbox"] is True
    assert cli_pin("PB6") == "B06" and cli_pin("PA10") == "A10" and cli_pin(" PC0 ") == "C00" and cli_pin("NONE") == "NONE"
    d = parse_betaflight_target(text)
    assert d["target_format"] == "config.h" and {k: v for k, v in d.items() if k != "target_format"} == h
    d2 = parse_betaflight_target(unified)
    assert d2["target_format"] == "unified" and d2["motor_pins"] == SPEEDYBEE_PINS and d2["board_name"] == "SPEEDYBEEF405V4"
    # a header that defines none of it states nothing: no counts, no pins, no sensors; a dual-gyro board counts its GYRO_n pins, and its two
    # IMU drivers name no fitted IMU (CAT-048)
    bare = parse_betaflight_config_h("/* licence */\n#pragma once\n#define FC_TARGET_MCU STM32H743\n#define BOARD_NAME X\n// #define MOTOR1_PIN PA0\n")
    assert bare["mcu"] == "STM32H743" and bare["board_name"] == "X" and "manufacturer_id" not in bare
    assert "motor_outputs" not in bare and "motor_pins" not in bare and "uarts" not in bare and "imus" not in bare and bare["gyro_count"] == 0
    assert bare["has_baro"] is False and bare["has_osd"] is False and bare["has_blackbox"] is False and "imus_unread" not in bare
    dual = parse_betaflight_config_h("#define USE_ACCGYRO_BMI270\n#define USE_GYRO_SPI_ICM42605\n#define GYRO_1_CS_PIN PA4\n#define GYRO_2_CS_PIN PC13\n#define USE_FLASH_W25Q128FV\n"
                                     "#define FLASH_CS_PIN PB12\n#define LPUART1_TX_PIN PA2\n#define UART1_TX_PIN PA9\n#define UART1_RX_PIN PA10\n#define MOTOR1_PIN PE9\n#define MOTOR2_PIN PE11\n")
    assert dual["gyro_count"] == 2 and "imus" not in dual and dual["has_blackbox"] is True and dual["has_osd"] is False
    assert dual["imus_unread"] == ("the header declares 2 IMU drivers (BMI270, ICM42605) and wires 2 gyros (GYRO_1, GYRO_2): a driver names a sensor the build "
                                   "supports, not one the board carries, so the header names no fitted IMU")
    assert dual["uarts"] == 2 and dual["motor_outputs"] == 2 and dual["motor_pins"] == ["E09", "E11"] and "mcu" not in dual


def test_config_h_counts_a_pin_define_only_when_it_names_a_pin():
    """A UART, a motor output and a gyro count only when their pin define names a port pin, itself or through the one define it names. NONE
    frees the pin, so a UART whose TX and RX are both NONE is no port, while a UART with one real pin is (the real SpeedyBee header gives UART5
    an RX pin only). The saved AIKONF4V2 header (2026-11-09, tests_scrape/fixtures/raw.githubusercontent.com/) wires its gyro, flash and OSD
    chip selects through SPIn_NSS_PIN defines: its OSD chip select is PA15, so the OSD is wired (CAT-048)."""
    assert "#define UART5_RX_PIN PD2" in (FW / "SPEEDYBEEF405V4_config.h").read_text() and "UART5_TX_PIN" not in (FW / "SPEEDYBEEF405V4_config.h").read_text()
    freed = parse_betaflight_config_h("#define UART3_TX_PIN NONE\n#define UART3_RX_PIN NONE\n#define UART5_TX_PIN NONE\n#define UART5_RX_PIN PD2\n#define MOTOR1_PIN NONE\n"
                                      "#define MOTOR2_PIN PB7\n#define USE_GYRO_SPI_ICM42688P\n#define GYRO_1_CS_PIN PA4\n#define GYRO_2_CS_PIN NONE\n")
    assert freed["uarts"] == 1 and freed["motor_outputs"] == 1 and freed["motor_pins"] == ["B07"] and freed["gyro_count"] == 1
    none = parse_betaflight_config_h("#define UART3_TX_PIN NONE\n#define MOTOR1_PIN NONE\n")
    assert "uarts" not in none and "motor_outputs" not in none and "motor_pins" not in none
    aikon = (SCRAPE_FX / "raw.githubusercontent.com" / "AIKONF4V2_config.h").read_text(encoding="utf-8")
    assert "#define SPI3_NSS_PIN                        PA15\n" in aikon and "#define MAX7456_SPI_CS_PIN                  SPI3_NSS_PIN\n" in aikon
    parsed = parse_betaflight_config_h(aikon)
    assert parsed["has_osd"] is True and parsed["imus_unread"].startswith("the header declares 2 IMU drivers (BMI270, ICM42688P) and wires 1 gyro (GYRO_1)")
    # synthetic: one name between a define and its pin is read; an undefined name, NONE behind a name, or a second name in a row are not
    named = parse_betaflight_config_h("#define SPI1_NSS_PIN PA4\n#define GYRO_1_CS_PIN SPI1_NSS_PIN\n#define MOTOR1_PIN M1_PIN\n#define OFF NONE\n#define BARO_CS_PIN OFF\n"
                                      "#define A_PIN PB3\n#define B_PIN A_PIN\n#define FLASH_CS_PIN B_PIN\n#define MOTOR2_PIN A_PIN\n")
    assert named["gyro_count"] == 1 and named["motor_pins"] == ["B03"] and named["has_baro"] is False and named["has_blackbox"] is False


def test_unified_target_driver_declaration_is_no_fitted_device():
    """A device counts only when the target wires it: a baro on a BARO_CS resource unless `baro_hardware = NONE` turns it off, an OSD chip on an
    OSD_CS resource, a blackbox on a FLASH_CS, SDCARD_CS or SDCARD_DETECT resource or the blackbox_device setting. Real targets, saved whole, show
    that a `#define USE_*` line declares a driver the build compiles in, not a fitted device: AIRB-AIRBOTF4, AIRB-AIRBOTF4SD and AFNG-ALIENFLIGHTF4
    declare USE_MAX7456 and wire no OSD_CS; AIRBOTF4 lists five baro drivers (USE_BARO_BMP280 twice) for its one BARO_CS; CLNE-FREEAXISF4 declares
    USE_BARO and USE_BARO_BMP280, sets the baro's I2C bus and turns the baro off; BEFH-BETAFPVF405 wires BARO_CS and turns the baro off."""
    real = {n: (FW / f"{n}.config").read_text() for n in ("AIRB-AIRBOTF4", "AIRB-AIRBOTF4SD", "AFNG-ALIENFLIGHTF4", "CLNE-FREEAXISF4", "BEFH-BETAFPVF405")}
    for name in ("AIRB-AIRBOTF4", "AIRB-AIRBOTF4SD", "AFNG-ALIENFLIGHTF4"):
        t = real[name]
        assert t.startswith("# Betaflight / STM32F405") and "#define USE_MAX7456\n" in t and "OSD_CS" not in t and "max7456" not in t
        p = parse_betaflight_config(t)
        assert p["board_name"] == name.split("-", 1)[1] and p["has_osd"] is False and p["has_blackbox"] is True  # each wires a flash chip or an SD card
    airbot = real["AIRB-AIRBOTF4"]
    assert [line for line in airbot.splitlines() if line.startswith("#define USE_BARO_")] == [
        "#define USE_BARO_SPI_BMP280", "#define USE_BARO_BMP280", "#define USE_BARO_BMP280", "#define USE_BARO_BMP085", "#define USE_BARO_MS5611"]
    assert "resource BARO_CS 1 C13" in airbot and "set baro_spi_device = 1" in airbot and parse_betaflight_config(airbot)["has_baro"] is True
    assert parse_betaflight_config(airbot.replace("resource BARO_CS 1 C13\n", ""))["has_baro"] is False  # five declared drivers and a bus setting, no chip select
    alien = parse_betaflight_config(real["AFNG-ALIENFLIGHTF4"])
    assert "set baro_bustype = I2C" in real["AFNG-ALIENFLIGHTF4"] and "USE_BARO" not in real["AFNG-ALIENFLIGHTF4"] and alien["has_baro"] is False
    free = real["CLNE-FREEAXISF4"]
    assert "#define USE_BARO\n#define USE_BARO_BMP280\n" in free and "set baro_bustype = I2C" in free and "set baro_hardware = NONE" in free and "BARO_CS" not in free
    f = parse_betaflight_config(free)
    assert f["has_baro"] is False and f["has_osd"] is True and f["has_blackbox"] is True
    beta = real["BEFH-BETAFPVF405"]
    assert "resource BARO_CS 1 B03" in beta and "set baro_hardware = NONE" in beta and parse_betaflight_config(beta)["has_baro"] is False
    assert parse_betaflight_config(beta.replace("set baro_hardware = NONE\n", ""))["has_baro"] is True  # the wired chip select counts once the default stops turning it off
    # the saved SpeedyBee excerpt sets the baro's I2C bus and wires OSD_CS and SDCARD_CS; bus settings and comment text alone state nothing
    spbe = parse_betaflight_config((FW / "SPBE-SPEEDYBEEF405V4.config").read_text())
    assert spbe["has_baro"] is False and spbe["has_osd"] is True and spbe["has_blackbox"] is True
    bus_only = parse_betaflight_config("board_name X\nset baro_bustype = I2C\nset baro_i2c_device = 1\nset max7456_spi_bus = 2\nset flash_spi_bus = 2\nset sdcard_spi_bus = 3\n")
    assert bus_only["has_baro"] is False and bus_only["has_osd"] is False and bus_only["has_blackbox"] is False
    declared = parse_betaflight_config("# name: BARO OSD\n#define USE_BARO\n#define USE_MAX7456\n#define USE_FLASH\n#define USE_SDCARD\n")
    assert declared["has_baro"] is False and declared["has_osd"] is False and declared["has_blackbox"] is False
    wired = parse_betaflight_config("resource OSD_CS 1 B12\nresource SDCARD_DETECT 1 A03\nset baro_hardware = NONE\n")
    assert wired["has_osd"] is True and wired["has_blackbox"] is True and wired["has_baro"] is False


def test_config_h_counts_a_device_only_when_the_header_wires_it():
    """The header layout follows the unified rule: a barometer, OSD chip, flash chip or SD card counts when the header wires its chip-select or
    card-detect pin, or names it as the default blackbox device. A driver declaration (USE_BARO*, USE_MAX7456, USE_FLASH*, USE_SDCARD*) or a bus
    assignment alone is no device. The real header declares USE_BARO and USE_BARO_DPS310 and assigns BARO_I2C_INSTANCE, and states no baro; it
    assigns MAG_I2C_INSTANCE and declares no magnetometer. Without its OSD chip select it keeps USE_MAX7456 and MAX7456_SPI_INSTANCE and states
    no OSD; without its SD card chip select and blackbox default it keeps USE_SDCARD, USE_SDCARD_SPI and SDCARD_SPI_INSTANCE and states no blackbox."""
    text = (FW / "SPEEDYBEEF405V4_config.h").read_text()
    assert "#define USE_BARO\n" in text and "#define USE_BARO_DPS310\n" in text and "#define BARO_I2C_INSTANCE I2CDEV_1" in text and "BARO_CS_PIN" not in text
    assert "#define MAG_I2C_INSTANCE I2CDEV_1" in text and "USE_MAG" not in text
    h = parse_betaflight_config_h(text)
    assert h["has_baro"] is False and h["has_osd"] is True and h["has_blackbox"] is True
    no_osd = text.replace("#define MAX7456_SPI_CS_PIN PB12\n", "")
    assert "#define USE_MAX7456\n" in no_osd and "#define MAX7456_SPI_INSTANCE SPI2" in no_osd and parse_betaflight_config_h(no_osd)["has_osd"] is False
    no_card = text.replace("#define SDCARD_SPI_CS_PIN PC14\n", "").replace("#define DEFAULT_BLACKBOX_DEVICE BLACKBOX_DEVICE_SDCARD\n", "")
    assert all(d in no_card for d in ("#define USE_SDCARD\n", "#define USE_SDCARD_SPI\n", "#define SDCARD_SPI_INSTANCE SPI3", "#define SDCARD_DETECT_INVERTED"))
    assert parse_betaflight_config_h(no_card)["has_blackbox"] is False
    assert parse_betaflight_config_h(text + "#define BARO_CS_PIN PB3\n")["has_baro"] is True
    declared = parse_betaflight_config_h("#define USE_BARO\n#define USE_BARO_BMP280\n#define USE_MAX7456\n#define USE_FLASH\n#define USE_FLASH_W25Q128FV\n#define USE_SDCARD\n")
    assert declared["has_baro"] is False and declared["has_osd"] is False and declared["has_blackbox"] is False
    buses = parse_betaflight_config_h("#define BARO_I2C_INSTANCE I2CDEV_1\n#define BARO_SPI_INSTANCE SPI3\n#define MAX7456_SPI_INSTANCE SPI2\n#define FLASH_SPI_INSTANCE SPI3\n"
                                      "#define SDCARD_SPI_INSTANCE SPI3\n#define SDCARD_SPI_CS_PIN NONE\n#define BARO_CS_PIN NONE\n")
    assert buses["has_baro"] is False and buses["has_osd"] is False and buses["has_blackbox"] is False
    wired = parse_betaflight_config_h("#define BARO_CS_PIN PB3\n#define MAX7456_SPI_CS_PIN PB12\n#define FLASH_CS_PIN PA15\n")
    assert wired["has_baro"] is True and wired["has_osd"] is True and wired["has_blackbox"] is True
    assert parse_betaflight_config_h("#define SDCARD_DETECT_PIN PC15\n")["has_blackbox"] is True
    assert parse_betaflight_config_h("#define DEFAULT_BLACKBOX_DEVICE BLACKBOX_DEVICE_FLASH\n")["has_blackbox"] is True


def test_board_page_prose_reads_servo_outputs_general_purpose_serial_ports_and_the_mcu_family():
    """CAT-028, the firmware prose part. PX4 writes '16- PWM servo outputs' and '3 general purpose serial ports'; ArduPilot lists
    SERIAL0..7 with their UART targets and names only the family ('STM32H7 cpus'). Every count carries the phrase it came from."""
    px = board_page_facts((FW / "px4_pixhawk6c_excerpt.txt").read_text())
    assert px["motor_outputs"] == 16 and px["uarts"] == 3 and px["mcu"] == "STM32H743" and "ICM-42688-P" in px["imus"] and "BMI055" in px["imus"]
    assert px["motor_outputs_from"] == "16- PWM servo outputs" and px["uarts_from"] == "3 general purpose serial ports" and "mcu_from" not in px
    ap = board_page_facts((FW / "ardupilot_pixhawk6c_excerpt.txt").read_text())
    assert ap["uarts"] == 6 and ap["mcu"] == "STM32H7"  # SERIAL1..6 map to UART7, UART5, USART1, UART8, USART2, USART3; SERIAL0 is USB
    assert ap["uarts_from"].startswith("SERIAL mapping: 6 of 7") and "UART7" in ap["uarts_from"] and "USART3" in ap["uarts_from"] and "USB" not in ap["uarts_from"]
    assert "family" in ap["mcu_from"] and "STM32H7" in ap["mcu_from"]
    assert "motor_outputs" not in ap  # this excerpt ends inside the UART mapping, before the page's "PWM Output" section (the full article is under tests_scrape/fixtures/)
    # phrasings on other boards' pages, and what is not a count
    other = board_page_facts("<li>14 PWM servo outputs (8 from IO, 6 from FMU)</li><li>5 general purpose serial ports</li><li>2 GPS ports</li><li>1 I2C port</li>")
    assert other["motor_outputs"] == 14 and other["uarts"] == 5
    assert board_page_facts("<p>6x UARTs, 8x motor outputs, an AT32F435 MCU</p>") == {"uarts": 6, "uarts_from": "6x UARTs", "motor_outputs": 8, "motor_outputs_from": "8x motor outputs",
                                                                                         "mcu": "AT32F435"}
    usb_only = board_page_facts("<p>SERIAL0 -&gt; USB</p><p>SERIAL7 -&gt; USB (SLCAN)</p><p>an STM32 based board with 2 CAN buses</p>")
    assert "uarts" not in usb_only and "mcu" not in usb_only and "motor_outputs" not in usb_only
    assert "uarts" not in board_page_facts("<p>a full UART, such as SERIAL5 (UART3), would be needed; SERIAL1 - SERIAL4 on the Mini</p>")


def test_a_count_is_read_within_one_statement():
    """CAT-028's phrases are read within one statement, so a number and a word in different elements form no count (CAT-048). ArduPilot's
    JAE JFB-110 page (tests_scrape/fixtures/ardupilot.org/, saved 2026-11-07) ends its GPIO table on the cell 'GPIO 64' and heads the next
    section 'UART / Serial', which is no '64 UART'; its count is the '5 UARTs plus USB, RCIN, SBUS_OUT' of its specification. ArduPilot's
    Intel Aero page lists 'I2C x 2' and 'UART' as two interfaces (quoted verbatim): it states no UART count. A number that ends a paragraph
    before a 'PWM Output' heading (ArduPilot's SpeedyBee F405 AIO page: 'OSD_TYPE2 = 5') counts no output; the numbers here are synthetic,
    so the heading's would differ from the page's own count."""
    jfb = (SCRAPE_FX / "ardupilot.org" / "common-jae-jfb110_excerpt.html").read_text(encoding="utf-8")
    assert '<td><p>GPIO 64</p></td>\n</tr>\n</tbody>\n</table>\n</section>\n<section id="uart-serial">\n<h2>UART / Serial' in jfb
    assert "<li><p>5 UARTs plus USB, RCIN, SBUS_OUT</p></li>" in jfb
    facts = board_page_facts(jfb)
    assert (facts["uarts"], facts["uarts_from"]) == (5, "5 UARTs") and (facts["motor_outputs"], facts["motor_outputs_from"]) == (16, "16 PWM outputs")
    aero = "<ul>\n<li><p>I2C x 2</p></li>\n<li><p>UART</p></li>\n<li><p>SPI</p></li>\n<li><p>CAN</p></li>\n<li><p>5 analog inputs</p></li>\n</ul>"  # ArduPilot Intel Aero
    assert "uarts" not in board_page_facts(aero)
    osd = ("<p>Both OSDs can be used simultaneously by setting OSD_TYPE2 = 9</p>\n</section>\n<section id=\"pwm-output\">\n<h2>PWM Output</h2>\n"
           "<p>The board supports up to 5 PWM outputs.</p>")
    assert {k: v for k, v in board_page_facts(osd).items() if k.startswith("motor")} == {"motor_outputs": 5, "motor_outputs_from": "5 PWM outputs"}
    # synthetic: text before a block is its own statement, before a nested list and before a paragraph, and so before every block element
    assert board_page_facts("<li><p>Interfaces</p>8<ul><li>PWM outputs</li></ul></li>") == {} and board_page_facts("<li><p>Interfaces</p>8<p>PWM outputs</p></li>") == {}
    for tag in ("p", "li", "ul", "ol", "dl", "dd", "div", "section", "blockquote", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "figcaption"):
        assert board_page_facts(f"<div>8<{tag}>PWM outputs</{tag}></div>") == {}, tag
    for tag in ("br", "hr"):
        assert board_page_facts(f"<div>8<{tag}>PWM outputs</div>") == {}, tag
    assert board_page_facts("<dl><dt>8</dt><dt>PWM outputs</dt></dl>") == {} and board_page_facts("<li><a href='#'>8<div>PWM outputs</div></a></li>") == {}


def test_a_count_is_one_whole_number_of_the_board():
    """A count is one whole number (CAT-048, on CAT-028's phrases). Saved pages of 2026-11-07 (tests_scrape/fixtures/): ArduPilot's Matek
    F765-WSE page writes '6.5x UARTS', PX4's ThePeach K1 and R1 pages '8+5 PWM output (8 from IO, 5 from FMU)' and '8+6 PWM output (8 from IO,
    6 from FMU)'. A decimal or a sum, its whole chain summed, is no one count, never 5 or 6 read from its last part; a page's largest whole
    count stands only when it equals every sum the page writes (ArduPilot's ThePeach K1 page: '8+5' and 'supports up to 13 PWM outputs'). A
    decimal equals none, and a whole count beside a different sum is a second total (ArduPilot's ThePeach R1 page: '8+5 PWM output (8 from
    IO, 6 from FMU)' and 'supports up to 14 PWM outputs'): the field stays unread with the phrases; the pages' other counts stand. The
    Accton Godwit's ArduPilot and PX4 pages list '1 UART 4', a port named UART 4: the number before it counts no UARTs, and nothing else on
    the pages counts them."""
    def page(host: str, name: str) -> str:
        return (SCRAPE_FX / host / name).read_text(encoding="utf-8")

    matek = page("ardupilot.org", "common-matekf765-wse_excerpt.html")
    assert "<li><p>6.5x UARTS</p></li>" in matek
    facts = board_page_facts(matek)
    assert "uarts" not in facts and facts["uarts_unread"] == "'6.5x UARTS' writes the count as a decimal, not one whole count"
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (12, "12x PWM outputs")
    for name, phrase in (("thepeach_k1_excerpt.html", "8+5 PWM output"), ("thepeach_r1_excerpt.html", "8+6 PWM output")):
        text = page("docs.px4.io", name)
        assert f"<li>{phrase} (8 from IO, {phrase[2]} from FMU)</li>" in text, name
        facts = board_page_facts(text)
        assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == f"'{phrase}' writes the count as a sum, not one whole count", name
        assert (facts["uarts"], facts["uarts_from"]) == (4, "4x UART"), name
    # ArduPilot's ThePeach pages write the sum and a whole count: the K1's 13 equals its sum, the R1's 14 is another total
    k1 = page("ardupilot.org", "common-thepeach-k1_excerpt.html")
    assert "<li><p>8+5 PWM output (8 from IO, 5 from FMU)</p></li>" in k1 and "The ThePeach FCC-K1 supports up to 13 PWM outputs." in k1
    facts = board_page_facts(k1)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (13, "13 PWM outputs") and "motor_outputs_unread" not in facts
    r1 = page("ardupilot.org", "common-thepeach-r1_excerpt.html")
    assert "<li><p>8+5 PWM output (8 from IO, 6 from FMU)</p></li>" in r1 and "The ThePeach FCC-R1 supports up to 14 PWM outputs." in r1
    facts = board_page_facts(r1)
    assert "motor_outputs" not in facts
    assert facts["motor_outputs_unread"] == "'8+5 PWM output' writes the count as a sum, not one whole count; '14 PWM outputs' states another count"
    # synthetic: a smaller count beside a sum, a whole count beside a decimal, a sum chain, sums that differ, a UART sum and a PWM decimal
    part = board_page_facts("<li>8+5 PWM output (8 from IO, 5 from FMU)</li><li>5 PWM outputs on the FMU</li>")
    assert "motor_outputs" not in part and part["motor_outputs_unread"] == "'8+5 PWM output' writes the count as a sum, not one whole count; '5 PWM outputs' states another count"
    assert board_page_facts("<li>6.5x UARTS</li><li>7 UARTs</li>")["uarts_unread"] == "'6.5x UARTS' writes the count as a decimal, not one whole count; '7 UARTs' states another count"
    assert "uarts" not in board_page_facts("<li>6.5x UARTS</li><li>6 UARTs</li>")  # a decimal equals no whole count, not even its whole part
    chain = "'8+5+1 PWM outputs' writes the count as a sum, not one whole count"
    assert board_page_facts("<li>8+5+1 PWM outputs</li>") == {"motor_outputs_unread": chain}
    assert board_page_facts("<li>8+5+1 PWM outputs</li><li>6 PWM outputs</li>")["motor_outputs_unread"] == chain + "; '6 PWM outputs' states another count"
    assert board_page_facts("<li>8+5+1 PWM outputs</li><li>14 PWM outputs</li>")["motor_outputs"] == 14  # the chain sums to 14
    assert board_page_facts("<li>8+5 PWM outputs</li><li>10+3 PWM outputs</li><li>13 PWM outputs</li>")["motor_outputs"] == 13  # every sum is 13
    assert "motor_outputs" not in board_page_facts("<li>8+5 PWM outputs</li><li>8+6 PWM outputs</li><li>14 PWM outputs</li>")  # one sum is 13
    two_sums = board_page_facts("<li>8+5 PWM outputs</li><li>8+6 PWM outputs</li>")
    assert two_sums == {"motor_outputs_unread": "'8+5 PWM outputs' writes the count as a sum, not one whole count"}  # the first sum is quoted
    assert board_page_facts("<li>4+2 UARTs</li>") == {"uarts_unread": "'4+2 UARTs' writes the count as a sum, not one whole count"}
    assert board_page_facts("<li>6.5 PWM outputs</li>") == {"motor_outputs_unread": "'6.5 PWM outputs' writes the count as a decimal, not one whole count"}
    assert board_page_facts("<li>6 .5x UARTS</li>") == {"uarts_unread": "'6 .5x UARTS' writes the count as a decimal, not one whole count"}  # a space before the point
    for host, name, item in (("ardupilot.org", "common-acctongodwit-ga1_excerpt.html", "<li><p>1 UART 4</p></li>"),
                             ("docs.px4.io", "accton-godwit_ga1_excerpt.html", "<li>1 UART 4</li>")):
        text = page(host, name)
        assert item in text, name
        facts = board_page_facts(text)
        assert "uarts" not in facts and "uarts_unread" not in facts and (facts["motor_outputs"], facts["motor_outputs_from"]) == (16, "16 PWM Servo Outputs"), name
    # synthetic: a sum written with spaces; a point that belongs to another figure; a number after the UART word and a comma, the next item
    assert board_page_facts("<li>8 + 6 PWM outputs</li>")["motor_outputs_unread"] == "'8 + 6 PWM outputs' writes the count as a sum, not one whole count"
    assert board_page_facts("<li>3.3V input, 4 PWM outputs</li>")["motor_outputs"] == 4
    assert board_page_facts("<li>6 UARTs, 2 I2C ports</li>")["uarts"] == 6 and "uarts" not in board_page_facts("<li>1 UART 4, 2 I2C ports</li>")


def test_a_count_given_per_version_is_no_count_of_the_board():
    """Two numbers joined by 'or' before the count word are one count per version, a bracketed remark allowed before the noun: ArduPilot's
    Omnibus F4 Pro page (2026-11-07, tests_scrape/fixtures/ardupilot.org/) writes '6 or 8 PWM (Pro only) outputs', and further down 'The Pro
    version has 6 PWM outputs ... and two additional (PWM7 & PWM8)' and 'The AIO version only provides 6 PWM outputs'. The page covers two
    boards, so no output count is filed, whatever whole counts it gives; the same for UARTs (synthetic one-line pages). A count in the label
    form ('PWM outputs: 8', 'Serial ports: 8', PX4's ARK V6X-RT page) is read as one."""
    omnibus = (SCRAPE_FX / "ardupilot.org" / "common-omnibusf4pro_excerpt.html").read_text(encoding="utf-8")
    assert "<li><p>6 or 8 PWM (Pro only) outputs</p></li>" in omnibus and "The AIO version only provides 6 PWM outputs via thru-hole pads." in omnibus
    facts = board_page_facts(omnibus)
    assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == "'6 or 8 PWM (Pro only) outputs' gives two counts, not one count of the board"
    assert board_page_facts("<li>6 or 8 PWM outputs</li>") == {"motor_outputs_unread": "'6 or 8 PWM outputs' gives two counts, not one count of the board"}
    assert board_page_facts("<li>2 or 3 UARTs</li><li>3 UARTs</li>") == {"uarts_unread": "'2 or 3 UARTs' gives two counts, not one count of the board"}
    assert board_page_facts("<li>6 or 7 (Pro only) UARTs</li>")["uarts_unread"] == "'6 or 7 (Pro only) UARTs' gives two counts, not one count of the board"
    # the qualifiers and the 'x' a count may carry, read in the 'or' form too
    assert board_page_facts("<li>2 or 3 general purpose serial ports</li><li>3 general purpose serial ports</li>") == {
        "uarts_unread": "'2 or 3 general purpose serial ports' gives two counts, not one count of the board"}
    assert board_page_facts("<li>5 or 6x UARTs</li>") == {"uarts_unread": "'5 or 6x UARTs' gives two counts, not one count of the board"}
    assert board_page_facts("<li>6 or 8x PWM outputs</li>") == {"motor_outputs_unread": "'6 or 8x PWM outputs' gives two counts, not one count of the board"}
    assert board_page_facts("<li>PWM outputs: 8</li><li>UARTs: 6</li>") == {"motor_outputs": 8, "motor_outputs_from": "PWM outputs: 8", "uarts": 6, "uarts_from": "UARTs: 6"}
    # of equal mentions the first is quoted, every count phrase before the label form
    assert board_page_facts("<li>PWM outputs: 8</li><li>8 PWM outputs</li>")["motor_outputs_from"] == "8 PWM outputs"
    ark = (SCRAPE_FX / "docs.px4.io" / "ark_v6xrt_excerpt.html").read_text(encoding="utf-8")
    facts = board_page_facts(ark)
    assert (facts["uarts"], facts["uarts_from"]) == (8, "Serial ports: 8")


def test_a_count_beside_another_versions_or_products_count_is_no_count_of_the_board():
    """A count with another version's or product's count in a bracket right after it, or after a slash and a label that names a product, is
    one count per version (CAT-048, on CAT-028's phrases). Saved pages of 2026-11-07 (tests_scrape/fixtures/ardupilot.org/): the Matek F405
    page, headed 'Mateksys F405-STD and variants', writes '6x PWM outputs (7 on -STD)'; the MicoAir405v2 page '10x PWM outputs/ Mini: 9 PWM
    outputs' and 'supports up to 10 PWM outputs(Mini supports 9)'. One-line pages quote ArduPilot's BLITZ F745 page ('8 motor outputs[4 on
    Mini]') and Orqa F405 page ('(Mini supports 9)'); the Revo Mini's pin ranges ('(1 - 6 on PWM output pins, 7 & 8 on FlexiPort)') name no
    version. The other one-line pages are synthetic."""
    matek = (SCRAPE_FX / "ardupilot.org" / "common-matekf405_excerpt.html").read_text(encoding="utf-8")
    assert "<title>Mateksys F405-STD and variants" in matek and "<li><p>6x PWM outputs (7 on -STD)</p></li>" in matek
    facts = board_page_facts(matek)
    assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == "'6x PWM outputs (7 on -STD)' gives two counts, not one count of the board"
    assert (facts["uarts"], facts["uarts_from"]) == (5, "5x UARTS")
    mico = (SCRAPE_FX / "ardupilot.org" / "common-MicoAir405v2_excerpt.html").read_text(encoding="utf-8")
    assert "<li><p>10x PWM outputs/ Mini: 9 PWM outputs</p></li>" in mico and "supports up to 10 PWM outputs(Mini supports 9)." in mico
    facts = board_page_facts(mico)
    assert "motor_outputs" not in facts
    assert facts["motor_outputs_unread"] == "'10x PWM outputs/ Mini: 9 PWM outputs' gives a count per product ('Mini'), not one count of the board"
    two = "' gives two counts, not one count of the board"
    for line, quoted in (("9x PWM outputs (8 motor outputs[4 on Mini], and 1 LED output)", "8 motor outputs[4 on Mini]"),  # BLITZ F745
                         ("The Orqa FC 3030 F405 supports up to 8 PWM outputs(Mini supports 9).", "8 PWM outputs(Mini supports 9)"),  # Orqa F405
                         ("10 PWM outputs (Mini support 9 )", "10 PWM outputs (Mini support 9 )"), ("10 PWM outputs (Mini:9)", "10 PWM outputs (Mini:9)"),
                         ("14 PWM outputs (16 on CubeOrange+)", "14 PWM outputs (16 on CubeOrange+)"), ("6 UARTs [7 on F405-STD]", "6 UARTs [7 on F405-STD]"),
                         ("6x PWM outputs ( 7 on -STD )", "6x PWM outputs ( 7 on -STD )"), ("10 PWM outputs (X7-Pro supports 12)", "10 PWM outputs (X7-Pro supports 12)")):
        facts = board_page_facts(f"<li>{line}</li>")
        field = "uarts" if "UART" in line else "motor_outputs"
        assert field not in facts and facts[f"{field}_unread"] == f"'{quoted}{two}", line
    assert board_page_facts("<li>8 PWM outputs (1 - 6 on PWM output pins, 7 &amp; 8 on FlexiPort)</li>")["motor_outputs"] == 8  # Revo Mini
    for line in ("8 PWM outputs (4 on top)", "8 PWM outputs (timers: 4)"):  # a version or a product is a name, in capitals
        assert board_page_facts(f"<li>{line}</li>")["motor_outputs"] == 8, line
    # the label form ('PWM outputs: 8', PX4's pages) is read with what stands beside it as the count phrases are
    assert board_page_facts("<li>PWM outputs: 10 (Mini: 9)</li>") == {"motor_outputs_unread": "'PWM outputs: 10 (Mini: 9)' gives two counts, not one count of the board"}
    assert board_page_facts("<li>Serial ports: 6/ Mini: Serial ports: 5</li>") == {
        "uarts_unread": "'Serial ports: 6/ Mini: Serial ports: 5' gives a count per product ('Mini'), not one count of the board"}
    first = board_page_facts("<li>6 or 8 PWM outputs</li><li>6x PWM outputs (7 on -STD)</li>")  # the 'or' form is quoted first
    assert first == {"motor_outputs_unread": "'6 or 8 PWM outputs' gives two counts, not one count of the board"}
    # the label after the slash stands over the count: the innermost one is quoted; a label in lower case names no product, one after the count none of it
    nano = board_page_facts("<li>Pro/ Mini: BMI270/ Nano: 9 PWM outputs</li>")
    assert nano["motor_outputs_unread"] == "'Pro/ Mini: BMI270/ Nano: 9 PWM outputs' gives a count per product ('Nano'), not one count of the board"
    assert board_page_facts("<li>Outputs/ total: 8 PWM outputs</li>")["motor_outputs"] == 8
    assert board_page_facts("<li>8 PWM outputs/ Mini: BMI270 IMU</li>")["motor_outputs"] == 8
    first = board_page_facts("<li>10x PWM outputs/ Mini: 9 PWM outputs</li><li>12x PWM outputs/ Nano: 8 PWM outputs</li>")  # the first is quoted
    assert first == {"motor_outputs_unread": "'10x PWM outputs/ Mini: 9 PWM outputs' gives a count per product ('Mini'), not one count of the board"}


def test_a_count_under_one_configuration_is_no_count_of_the_board():
    """A count under one configuration is one count per configuration, as a count per version is: a bracket after it in its statement that
    gives a count when, if or with something enabled, or a statement that opens with 'If' or 'When'. Saved pages of 2026-11-07
    (tests_scrape/fixtures/): PX4's NXP MR-NAVQ95 page writes 'PWM outputs: 8 FMU outputs (7 when GPIO_IO23 is configured as the buzzer
    or left unused)', ArduPilot's Pixhawk page 'If you set BRD_PWM_COUNT to 0 then you would have 6 virtual digital pins and still have 8
    PWM outputs on the rest of the connector.'; neither files motor_outputs. The one-line pages quote PX4's CUAV Nora page or are synthetic."""
    per = "' gives a count per configuration, not one count of the board"
    navq = (SCRAPE_FX / "docs.px4.io" / "nxp_mr_navq95_excerpt.html").read_text(encoding="utf-8")
    assert "<li><strong>PWM outputs:</strong> 8 FMU outputs (7 when <code>GPIO_IO23</code> is configured as the buzzer or left unused)" in navq
    facts = board_page_facts(navq)
    assert "motor_outputs" not in facts
    assert facts["motor_outputs_unread"] == "'PWM outputs: 8 FMU outputs (7 when GPIO_IO23 is configured as the buzzer or left unused)" + per
    pixhawk = (SCRAPE_FX / "ardupilot.org" / "common-pixhawk-overview_excerpt.html").read_text(encoding="utf-8")
    assert ('If you set\n<code class="docutils literal notranslate"><span class="pre">BRD_PWM_COUNT</span></code> to 0 then you would have 6 virtual digital pins '
            "and\nstill have 8 PWM outputs on the rest of the connector.</p>") in pixhawk
    facts = board_page_facts(pixhawk)
    assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == (
        "'If you set BRD_PWM_COUNT to 0 then you would have 6 virtual digital pins and still have 8 PWM outputs on the rest of the connector." + per)
    for markup, quoted in (("<li>14 PWM outputs</li><li>When it runs PX4 firmware, only 8 PWM outputs work.</li>",  # PX4 CUAV Nora
                            "When it runs PX4 firmware, only 8 PWM outputs work."),
                           ("<li>8 PWM outputs (6 if the LED pad is used)</li>", "8 PWM outputs (6 if the LED pad is used)"),
                           ("<li>8 PWM outputs (6 with the camera control output enabled)</li>", "8 PWM outputs (6 with the camera control output enabled)"),
                           ("<li>8 PWM outputs, DShot capable [7 when the buzzer is fitted]</li>", "8 PWM outputs, DShot capable [7 when the buzzer is fitted]"),
                           ("<li>8 PWM outputs （7 when the buzzer is fitted）</li>", "8 PWM outputs （7 when the buzzer is fitted）"),
                           ("<li>if the LED pad is used, 7 PWM outputs remain</li>", "if the LED pad is used, 7 PWM outputs remain"),
                           ("<li>8 PWM outputs (7 with the LED output disabled)</li>", "8 PWM outputs (7 with the LED output disabled)"),
                           ("<li>8 PWM outputs (7 When the buzzer is fitted)</li>", "8 PWM outputs (7 When the buzzer is fitted)"),
                           ("<li>12 PWM outputs, 8 FMU PWM outputs (7 when the buzzer is fitted)</li>",  # the bracket stands past the first count
                            "8 FMU PWM outputs (7 when the buzzer is fitted)"),
                           ("<li>With the buzzer fitted (7 when it is) the board has 8 PWM outputs</li>", "(7 when it is) the board has 8 PWM outputs")):
        facts = board_page_facts(markup)
        assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == f"'{quoted}{per}", markup
    assert board_page_facts("<li>6 UARTs (5 when the RC input takes UART6)</li>") == {"uarts_unread": "'6 UARTs (5 when the RC input takes UART6)" + per}
    for markup in ("<li>8 PWM outputs (6 with DShot)</li>",  # no configuration said
                   "<li>8 PWM outputs (7 on the side, 1 when wired)</li>",  # the bracket opens with no count of when
                   "<li>8 PWM outputs</li><li>A buzzer may be wired; (7 when the buzzer is fitted)</li>",  # the configuration's count is another statement's
                   "<li>8 PWM outputs, all DShot capable when enabled</li>",  # no count of when
                   "<li>8 PWM outputs (when DShot is enabled)</li>",  # a configuration with no count of its own
                   "<li>iFlight's board has 8 PWM outputs</li>"):  # a word that starts like 'if' opens no configuration
        assert board_page_facts(markup)["motor_outputs"] == 8, markup


def test_a_bracket_that_splits_a_count_into_parts_is_a_sum_the_count_must_equal():
    """A bracket right after a count that splits it into parts, each a number and what it counts, is a sum the count must equal; one that adds
    to the count makes the phrase a sum (CAT-048, on CAT-028's phrases). Saved pages of 2026-11-07 (tests_scrape/fixtures/ardupilot.org/):
    the PixPilot-V6PRO page writes '16x PWM servo outputs (8 from IO, 6 from FMU)', whose parts sum to 14, so no output count; the Cube Orange
    page '14x PWM servo outputs (8 from IO, 6 from FMU)', whose 14 stands; the Sparky2 page '6x PWM outputs (+4 more on LED port)', a sum. The
    one-line pages quote ArduPilot's and PX4's pages (the Foxeer F405 V2, Revo Mini, SP Racing H7 Extreme and JHEMCU F405 Pro pages: a pin
    range, an ordinal, a list of port numbers and one part are no split) or are synthetic. Which parts count motors is
    `test_motor_outputs_are_the_outputs_the_page_names_for_motors`'s."""
    v6pro = (SCRAPE_FX / "ardupilot.org" / "common-makeflyeasy-PixPilot-V6PRO_excerpt.html").read_text(encoding="utf-8")
    assert "<li><p>16x PWM servo outputs (8 from IO, 6 from FMU)</p></li>" in v6pro
    facts = board_page_facts(v6pro)
    assert "motor_outputs" not in facts
    assert facts["motor_outputs_unread"] == "'(8 from IO, 6 from FMU)' writes the count as a sum, not one whole count; '16x PWM servo outputs' states another count"
    assert (facts["uarts"], facts["uarts_from"]) == (5, "5x general purpose serial ports")
    orange = board_page_facts((SCRAPE_FX / "ardupilot.org" / "common-thecubeorange-overview_excerpt.html").read_text(encoding="utf-8"))
    assert (orange["motor_outputs"], orange["motor_outputs_from"]) == (14, "14x PWM servo outputs")
    sparky = (SCRAPE_FX / "ardupilot.org" / "common-taulabs-sparky2_excerpt.html").read_text(encoding="utf-8")
    assert "<li><p>6x PWM outputs (+4 more on LED port)</p></li>" in sparky
    facts = board_page_facts(sparky)
    assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == "'6x PWM outputs (+4 more on LED port)' writes the count as a sum, not one whole count"
    assert board_page_facts("<li>6x PWM outputs (+4 more on LED port)</li><li>10 PWM outputs</li>")["motor_outputs"] == 10  # the sum is 10
    spaced = board_page_facts("<li>6x PWM outputs ( + 4 more on the LED port )</li>")
    assert spaced == {"motor_outputs_unread": "'6x PWM outputs ( + 4 more on the LED port )' writes the count as a sum, not one whole count"}
    # the label form is read the same: PX4's Pixhawk 4 page writes 'PWM outputs: 16 (8 IO MAIN , 8 FMU AUX )', whose parts sum to its 16
    assert board_page_facts("<li>PWM outputs: 16 (8 IO MAIN , 8 FMU AUX )</li>")["motor_outputs"] == 16
    assert board_page_facts("<li>PWM outputs: 16 (8 from IO, 6 from FMU)</li>") == {
        "motor_outputs_unread": "'(8 from IO, 6 from FMU)' writes the count as a sum, not one whole count; 'PWM outputs: 16' states another count"}
    assert board_page_facts("<li>PWM outputs: 6 (+4 more on LED port)</li>") == {
        "motor_outputs_unread": "'PWM outputs: 6 (+4 more on LED port)' writes the count as a sum, not one whole count"}
    # every separator and part the reader names; a count equal to its parts stands, one that is not is another total
    for line in ("13 PWM outputs (4 by motor pads, 4 in the middle, and 4 on stacking connector)", "14x PWM outputs (12 motor outputs and 1 LED output)",
                 "10 PWM outputs (8 motor + 1 LED)", "7 Serial Ports (5x TX &amp; RX, 1x TX-only bi-directional for telemetry)", "16 PWM outputs (6 IOMCU, 8 FMU)",
                 "16 PWM outputs ( 8 from IO, 6 from FMU )", "7 Serial Ports (5X TX &amp; RX, 1X TX-only)"):
        facts = board_page_facts(f"<li>{line}</li>")
        field = "uarts" if "Serial" in line else "motor_outputs"
        assert field not in facts and facts[f"{field}_unread"].endswith("' writes the count as a sum, not one whole count; '" + line.split(" (")[0] + "' states another count"), line
    for line, count in (("12 motor outputs (4 by motor pads, 4 in the middle, and 4 on stacking connector)", 12), ("16 PWM outputs (8 main + 8 aux)", 16),
                        ("6 Serial Ports (5x TX &amp; RX, 1x TX-only bi-directional for telemetry)", 6),
                        ("8 PWM outputs (1 - 6 on PWM output pins, 7 &amp; 8 on Flex-IO / RCInput port)", 8),
                        ("8 PWM outputs (1 - 4 on the side pads, 5 - 8 on the top pads)", 8), ("10x PWM outputs (4 on the left, the rest on the right)", 10),
                        ("8 PWM outputs (490 Hz, 50 Hz)", 8),  # a part counts in one or two digits, as a count does
                        ("10x PWM outputs (9th pwm output is for NeoPixel LED string via the LED pad, 10th is labeled SER)", 9),  # no split: a remark, less its LED
                        ("5x UARTs (1,2,3,4,6)", 5), ("7x serial ports (3x with hardware flow control)", 7)):
        facts = board_page_facts(f"<li>{line}</li>")
        field = "uarts" if re.search("UART|serial", line, re.IGNORECASE) else "motor_outputs"
        assert facts[field] == count and f"{field}_unread" not in facts, line


def test_motor_outputs_are_the_outputs_the_page_names_for_motors():
    """DECISIONS 6: motor_outputs counts the outputs the page names for motors, never an LED or servo output beside them; a total the page
    does not split is read as stated; two different totals with no split between them file none, with both statements kept. Saved pages
    of 2026-11-07 (tests_scrape/fixtures/ardupilot.org/): the SP Racing H7 RF page writes '9x PWM Outputs (8 Motor Output, 1 LED)', so 8,
    and '6x UARTs (USB,2,3,4,5,8)', a USB port counted with the UARTs, where its SERIAL mapping names five; the SDMODELH7V2 page '9x PWM
    outputs (9th pwm output is for NeoPixel LED string via the LED pad)', whose remark names the 9th for the LED (computed 8, as its 'The
    SDMODELH7V2 supports up to 8 PWM outputs.' says; `test_a_remark_or_an_esc_names_the_outputs_that_drive_motors`); the Cube Orange page's
    IO and FMU parts keep their sum; the ZeroOne X6 page's '8 IO PWM outputs' and '8 FMU PWM outputs' are each processor's share of its
    '16 PWM outputs'. The one-line pages quote the saved ArduPilot and PX4 pages they name, or are synthetic."""
    def page(name: str) -> str:
        return (SCRAPE_FX / "ardupilot.org" / name).read_text(encoding="utf-8")

    rf = page("common-spracingh7-rf_excerpt.html")
    assert "<li><p>9x PWM Outputs (8 Motor Output, 1 LED)</p></li>" in rf and "<li><p>6x UARTs (USB,2,3,4,5,8)</p></li>" in rf
    facts = board_page_facts(rf)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (8, "the motor outputs of '9x PWM Outputs (8 Motor Output, 1 LED)'")
    assert (facts["uarts"], facts["uarts_from"]) == (5, "SERIAL mapping: 5 of 6 SERIALn entries map to a UART (UART2, UART3, UART4, UART5, UART8)")
    sd = page("common-SDMODELH7V2_excerpt.html")  # the remark names the 9th output for the LED: 9 less 1, as the page's 'up to 8' says
    assert "<li><p>9x PWM outputs (9th pwm output is for NeoPixel LED string via the LED pad)</p></li>" in sd and "<p>The SDMODELH7V2 supports up to 8 PWM outputs." in sd
    facts = board_page_facts(sd)
    assert facts["motor_outputs"] == 8 and facts["computed"]["motor_outputs"][0] == ["9x PWM outputs", "(9th pwm output is for NeoPixel LED string via the LED pad)"]
    assert board_page_facts(page("common-thecubeorange-overview_excerpt.html"))["motor_outputs"] == 14
    x6 = board_page_facts(page("common-zeroonex6_excerpt.html"))
    assert (x6["motor_outputs"], x6["motor_outputs_from"]) == (16, "16 motor/servo outputs")  # the total's first mention, '16 PWM outputs' after it
    # the motor parts of a split, a count that names motors; a total equal to a part stands with the split
    for markup, count, phrase in (
            ("<li>13 PWM outputs (12 motor outputs, 1 led)</li><p>The SkySakura H743 has 13 PWM outputs.</p>", 12, "the motor outputs of '13 PWM outputs (12 motor outputs, 1 led)'"),
            ("<li>12x PWM Outputs (10 Motor Output, 1 LED, 1 Smart Audio)</li>", 10,
             "the motor outputs of '12x PWM Outputs (10 Motor Output, 1 LED, 1 Smart Audio)'"),  # Resolute H7's line alone (its page has a second total)
            ("<li>9 PWM outputs (8 motors, 1 LED)</li>", 8, "the motor outputs of '9 PWM outputs (8 motors, 1 LED)'"),  # 'motors' names motors as 'motor' does
            (("<li>5 PWM outputs (4 motor outputs used internally for integrated 4-in-1 ESC and 1 integrated LED)</li>"
              "<p>The Carzyf405HD AIO has 4 PWM outputs internally connected to its 4-in-1 ESC.</p>"), 4,
             "the motor outputs of '5 PWM outputs (4 motor outputs used internally for integrated 4-in-1 ESC and 1 integrated LED)'"),  # CRAZYF405
            ("<li>9x PWM outputs (8 servo/motor + WS2812 LED)</li>", 8, "the motor outputs of '9x PWM outputs (8 servo/motor + WS2812 LED)'"),  # Kakute H7 Mini
            ("<li>13x PWM outputs (12 motor outputs and 1 LED output)</li><p>The BLITZ H743 Pro has 13 PWM outputs.</p>", 12,
             "the motor outputs of '13x PWM outputs (12 motor outputs and 1 LED output)'"),
            ("<li>10x PWM outputs (4 motor, 4 servo, the LED pad)</li>", 4, "the motor outputs of '10x PWM outputs (4 motor, 4 servo, the LED pad)'"),
            ("<li>12 motor outputs (4 by motor pads, 4 in the middle, and 4 on stacking connector).</li>", 12, "12 motor outputs"),  # PX4 SP Racing H7 Extreme
            ("<li>9x motor outputs</li><p>The Morakot supports up to 9 PWM outputs.</p>", 9, "9x motor outputs"),
            (("<p>The CORVON743V2 is a flight controller designed and produced by CORVON, built around the STM32H743 with 10 motor outputs and 2 servo "
              "outputs.</p><li>10 DShot motor outputs (bidirectional DShot on outputs 1-8) plus 2 PWM servo outputs</li>"), 10, "10 motor outputs"),
            ("<li>14 PWM outputs</li><p>First first 8 PWM outputs of CUAV-7-Nano flight controller support switching between 3.3V voltage and 5V voltage output.</p>",
             14, "14 PWM outputs"),
            ("<li>14 PWM outputs</li><li>The last 6 PWM outputs are on the FMU.</li>", 14, "14 PWM outputs"),
            ("<p>The Pixhawk6X supports up to 16 PWM outputs.</p><li>The 8 FMU PWM outputs are in 4 groups:</li>", 16, "16 PWM outputs"),  # Pixhawk 6X
            ("<li>16 PWM outputs</li><li>The 8 IO PWM outputs are in 4 groups:</li>", 16, "16 PWM outputs"),
            ("<li>6 FMU PWM outputs (D-Shot capable)</li>", 6, "6 FMU PWM outputs"),  # a processor's count, the page's only one (the Pixhack V5 page's line alone;
            # the page also counts '8 IOMCU PWM servo outputs', so it files none: test_a_count_the_pages_statements_leave_in_doubt_files_none)
            ("<li>12 FMU PWM outputs</li><li>PWM outputs: 12</li>", 12, "12 FMU PWM outputs"),  # the first mention of the total is quoted
            # synthetic: each part, share and remark the rule names, written another way
            ("<li>9x PWM outputs (8x motor, 1x LED)</li>", 8, "the motor outputs of '9x PWM outputs (8x motor, 1x LED)'"),
            ("<li>9 PWM outputs (4 motor outputs left, 4 motor outputs right, 1 LED)</li>", 8,
             "the motor outputs of '9 PWM outputs (4 motor outputs left, 4 motor outputs right, 1 LED)'"),  # counts inside a split are its parts
            ("<li>PWM outputs: 16 (8 IO MAIN , 8 FMU AUX )</li><li>8 PWM outputs on the I/O port</li>", 16, "PWM outputs: 16"),  # a part, no second total
            ("<li>8 motor outputs</li><li>The 6 FMU PWM outputs are in 2 groups:</li>", 8, "8 motor outputs"),  # a processor's count beside the motors
            ("<li>14 PWM outputs</li><li>First 8 PWM outputs support 5V</li>", 14, "14 PWM outputs"),
            ("<li>The first board of its kind with 8 PWM outputs</li>", 8, "8 PWM outputs"),
            ("<li>Dual CAN plus USB, 8 PWM outputs</li>", 8, "8 PWM outputs"),
            ("<li>The first 8x PWM outputs support DShot.</li><li>8 PWM outputs</li>", 8, "8 PWM outputs"),  # a share's phrase is never quoted
            ("<li>9x PWM outputs (the buzzer pad)</li>", 9, "9x PWM outputs"),  # a buzzer in a remark names no LED or servo output
            ("<li>9 PWM outputs (4 motor outputs left, 4 motor outputs right, 1 LED)</li><p>It drives 8 PWM outputs as motors.</p>", 8,
             "the motor outputs of '9 PWM outputs (4 motor outputs left, 4 motor outputs right, 1 LED)'"),  # a total equal to the motor parts' sum
            ("<li>10 Motor outputs</li><li>12 PWM outputs</li>", 10, "10 Motor outputs"),  # motors named in any case
            ("<li>8 PWM outputs (USB, 1, 2)</li>", 8, "8 PWM outputs"),  # the USB rule is the UARTs'
            ("<li>8 PWM outputs (4 motor outputs on top)</li>", 4, "4 motor outputs")):  # a remark that is no split names its motors
        facts = board_page_facts(markup)
        assert (facts.get("motor_outputs"), facts.get("motor_outputs_from")) == (count, phrase), markup
    # two different totals with no split between them, two counts of motors, motors above a total, an LED or a servo and no motor: none
    two = " give two totals with no split between them, not one count of the board"
    for markup, why in (
            ("<li>9x PWM Outputs (8 Motor Output, 1 LED)</li><p>The T-Motor H7 Mini supports up to 5 PWM outputs.</p>",
             "'9x PWM Outputs (8 Motor Output, 1 LED)' and 'The T-Motor H7 Mini supports up to 5 PWM outputs.'" + two),
            ("<li>14 PWM outputs （12 supports Dshot）</li><p>PX4 firmware drives only 8 PWM outputs.</p>",  # synthetic, after PX4's CUAV Nora page
             "'14 PWM outputs （12 supports Dshot）' and 'PX4 firmware drives only 8 PWM outputs.'" + two),
            ("<li>8 PWM outputs</li><p>The BROTHERHOBBYF405v3 supports up to 9 PWM outputs.</p>", "'8 PWM outputs' and 'The BROTHERHOBBYF405v3 supports up to 9 PWM outputs.'" + two),
            ("<li>9x PWM Outputs (8 Motor Output, 1 LED)</li><li>10 motor outputs</li>",
             "'9x PWM Outputs (8 Motor Output, 1 LED)' and '10 motor outputs' give two counts of motor outputs, not one count of the board"),
            ("<li>9 PWM outputs (8 motor, 1 LED)</li><li>The board also has 10 motor outputs</li>",  # a split's parts are in its own statement only
             "'9 PWM outputs (8 motor, 1 LED)' and 'The board also has 10 motor outputs' give two counts of motor outputs, not one count of the board"),
            ("<li>8 motor outputs</li><li>6 PWM outputs</li>", "'8 motor outputs' names more motor outputs than '6 PWM outputs' counts outputs, not one count of the board"),
            ("<li>9 PWM outputs (8 servo outputs, 1 LED)</li>", "'9 PWM outputs (8 servo outputs, 1 LED)' names every output for an LED or a servo, none for motors"),
            ("<li>9x PWM outputs (the LED, the buzzer)</li>",  # a remark that names the LED but not how many outputs
             "'9x PWM outputs' and '(the LED, the buzzer)' name outputs for an LED or a servo without saying how many, not one count of the board's motor outputs"),
            ("<li>9 PWM outputs (8 from IO, the LED)</li>",
             "'9 PWM outputs (8 from IO, the LED)' name outputs for an LED or a servo without saying how many, not one count of the board's motor outputs"),
            ("<li>9 PWM outputs (8 Motor Output, 1 buzzer)</li><li>10 PWM outputs (8 from IO, 2 neopixel)</li><li>10 PWM outputs</li>",
             "'9 PWM outputs (8 Motor Output, 1 buzzer)' and '10 PWM outputs (8 from IO, 2 neopixel)' give two totals with no split between them, not one count of the board")):
        facts = board_page_facts(markup)
        assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == why, markup
    for device in ("LED", "led", "LEDs", "neopixel", "WS2812", "Smart Audio", "buzzer", "servo", "servos"):  # each device's part is left out of the count
        facts = board_page_facts(f"<li>9 PWM outputs (8 from IO, 1 {device})</li>")
        assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (8, f"computed from '9 PWM outputs (8 from IO, 1 {device})'"), device
        assert facts["computed"] == {"motor_outputs": (["9 PWM outputs", f"(8 from IO, 1 {device})"], (
            f"computed: the 9 outputs of '9 PWM outputs' less the 1 its split '(8 from IO, 1 {device})' names for an LED or a servo; those outputs were left out"))}, device
    sum_first = board_page_facts("<li>8+5 PWM outputs</li><li>13 PWM outputs</li><li>14 PWM outputs</li>")  # a sum beside two totals
    assert sum_first == {"motor_outputs_unread": "'8+5 PWM outputs' writes the count as a sum, not one whole count; '14 PWM outputs' states another count"}
    # a UART count whose ports include a USB port counts no UARTs of the board; a USB port named another way is no such list
    assert board_page_facts("<li>6x UARTs (USB,2,3,4,5,8)</li>") == {"uarts_unread": "'6x UARTs (USB,2,3,4,5,8)' counts a USB port with the UARTs, not the board's UARTs"}
    assert board_page_facts("<li>6x UARTs (USB,2,3,4,5,8)</li><li>7 UARTs</li>")["uarts"] == 7
    assert board_page_facts("<li>6x UARTs (USB,2,3,4,5,8)</li><li>7 UARTs (USB, 1, 2, 3, 4, 5, 6)</li>")["uarts_unread"].startswith("'6x UARTs (USB,2,3,4,5,8)'")
    assert board_page_facts("<li>7 Serial Ports (5x TX &amp; RX, 1x TX-only)</li>") == {  # a UART count's parts, a sum it must equal, quoted as written
        "uarts_unread": "'(5x TX & RX, 1x TX-only)' writes the count as a sum, not one whole count; '7 Serial Ports' states another count"}
    assert board_page_facts("<li>6 UARTs (1, 2, USB)</li>")["uarts_unread"].startswith("'6 UARTs (1, 2, USB)' counts a USB port")
    assert board_page_facts("<li>6x UARTs (one beside the USB port)</li>")["uarts"] == 6
    assert board_page_facts("<li>6 UARTs (5 for peripherals, the LED controller)</li>")["uarts"] == 6  # parts without a number for each are no sum


def test_a_remark_or_an_esc_names_the_outputs_that_drive_motors():
    """DECISIONS 6, as the owner ruled for remarks and ESCs. A total with a remark that assigns outputs to an LED or servos files the total
    less those outputs, computed, from both statements, with a note that they were left out, also where the remark says the LED output
    can serve as PWM; a remark that names the device and assigns it no output files none; a remark that makes the LED pad an output
    subtracts nothing. A remark's output range counts only where the remark labels it. Outputs the page connects to the board's own ESC
    drive motors. Saved pages of 2026-11-07 (tests_scrape/fixtures/): ArduPilot's Matek F405-SE ('10x PWM outputs, (LED output used as
    PWM10)': the LED pad is PWM output 10, so 10 as stated), BLITZ F7 AIO ('4 PWM outputs internally connected to its 4-in-1 ESC': 4),
    Foxeer F745 AIO ('first 4 are internally connected to 4in1 40A BLHeli32 ESC': 4) and SpeedyBee F405 Mini ('4x PWM outputs DShot
    capable (Serial LED output is 5th output)': the 5th stands beside the 4, so 4); PX4's CORVON 743v2 ('12x PWM outputs (M1–M10
    DShot-capable, M11 / M12 standard PWM for servos)': 10). The one-line pages quote the ArduPilot pages they name, or are synthetic."""
    def article(host: str, name: str) -> str:
        return (SCRAPE_FX / host / name).read_text(encoding="utf-8")

    left = "; the remark's outputs were left out"
    se = article("ardupilot.org", "common-matekf405-se_excerpt.html")
    assert "<li><p>10x PWM outputs, (LED output used as PWM10)</p></li>" in se
    assert "S9 is a solder pad on the board, and S10 is connected to the pin marked LED in ArduPilot’s definition." in se
    facts = board_page_facts(se)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (10, "10x PWM outputs") and "computed" not in facts
    corvon = article("docs.px4.io", "corvon_743v2_excerpt.html")
    assert "12x PWM outputs (M1–M10 DShot-capable, M11 / M12 standard PWM for servos)" in corvon
    facts = board_page_facts(corvon)
    assert facts["motor_outputs"] == 10
    assert facts["computed"]["motor_outputs"] == (["12x PWM outputs", "(M1–M10 DShot-capable, M11 / M12 standard PWM for servos)"], (
        "computed: the 12 outputs of '12x PWM outputs' less the 2 its remark '(M1–M10 DShot-capable, M11 / M12 standard PWM for servos)' names for an LED "
        "or a servo" + left))
    blitz = article("ardupilot.org", "common-iflight-blitzf7AIO_excerpt.html")
    assert "The BLITZ Whoop F7 AIO has 4 PWM outputs internally connected to its 4-in-1 ESC." in blitz
    facts = board_page_facts(blitz)
    assert facts["motor_outputs"] == 4 and "computed" not in facts  # as stated, the page's first statement of the outputs on its ESC
    assert facts["motor_outputs_from"] == "4 Bi-Directionla DShot capable connected in onboard ESC"
    foxeer = article("ardupilot.org", "common-foxeerf745aio_excerpt.html")
    assert "<li><p>5x PWM outputs, first 4 are internally connected to 4in1 40A BLHeli32 ESC. 5th used for LED PWM output</p></li>" in foxeer
    facts = board_page_facts(foxeer)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (4, "first 4 are internally connected to 4in1 40A BLHeli32 ESC") and "computed" not in facts
    mini = article("ardupilot.org", "common-speedybeef405-mini_excerpt.html")
    assert "<li><p>4x PWM outputs DShot capable (Serial LED output is 5th output)</p></li>" in mini and "The SpeedyBeeF405 Mini supports up to 5 PWM outputs." in mini
    facts = board_page_facts(mini)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (4, "4x PWM outputs") and "computed" not in facts
    # how a remark names its outputs: an output's name, a labeled range, an ordinal, a number before the device, each in a bracket or after a comma
    for markup, count, remark in (
            ("<li>12x PWM outputs (PWM12 defaults to serial LED)</li>", 11, "(PWM12 defaults to serial LED)"),  # the ATOMRC F405 NAVI Deluxe page's
            # line alone: its page ties output 11 to the LED's default, so it files none (test_a_count_the_pages_statements_leave_in_doubt_files_none)
            ("<li>9 PWM Outputs (includes 1 neopixel out that can be used for PWM)</li>", 8, "(includes 1 neopixel out that can be used for PWM)"),  # Brahma F4
            ("<li>7x PWM outputs (one is used for serial LED)</li>", 6, "(one is used for serial LED)"),  # Mamba F405 Mini
            ("<li>13x PWM outputs(one for serial LED by default) via two 8-pin ESC connectors and/or solder pads</li>", 12,
             "(one for serial LED by default)"),  # the Orbit H743 page's line alone (its page names servo outputs too, so it files none)
            ("<li>10x PWM outputs (9th pwm output is for NeoPixel LED string via the LED pad, 10th is labeled SER)</li>", 9,
             "(9th pwm output is for NeoPixel LED string via the LED pad, 10th is labeled SER)"),  # the Foxeer F405 V2 page's line alone (it files none)
            ("<li>9 PWM outputs (PWM 9 is defaulted to serial LED support)</li>", 8, "(PWM 9 is defaulted to serial LED support)"),  # Brahma F4
            ("<li>5x PWM outputs, the fifth for LED</li>", 4, "the fifth for LED"),
            ("<li>12 PWM outputs (M9-M12 for servos)</li>", 8, "(M9-M12 for servos)"),
            ("<li>12 PWM outputs (2 for servos)</li>", 10, "(2 for servos)"),
            ("<li>12 PWM outputs (PWM11 and PWM12 drive WS2812 LEDs)</li>", 10, "(PWM11 and PWM12 drive WS2812 LEDs)"),
            ("<li>14 PWM outputs (the second for the LED)</li>", 13, "(the second for the LED)"),
            ("<li>14 PWM outputs （PWM14 for LED）</li>", 13, "（PWM14 for LED）"),
            ("<li>12 PWM outputs (PWM12 drives a WS2812 strip)</li>", 11, "(PWM12 drives a WS2812 strip)"),
            ("<li>5x PWM outputs (Fifth output for the LED)</li>", 4, "(Fifth output for the LED)"),
            ("<li>12 PWM outputs (PWM12 for the led)</li>", 11, "(PWM12 for the led)"),
            ("<li>12 PWM outputs (M9–M12 for servos)</li>", 8, "(M9–M12 for servos)"),
            ("<li>2 PWM outputs (PWM2 for the LED)</li>", 1, "(PWM2 for the LED)"),
            ("<li>16 PWM outputs (8 from IO, 8 from FMU), PWM16 for the LED</li>", 15, "PWM16 for the LED"),  # a remark after the split
            ("<li>10 PWM outputs (LED pad used as PWM10, PWM9 for a servo)</li>", 9, "(LED pad used as PWM10, PWM9 for a servo)"),  # each clause read alone
            ("<li>9 PWM outputs (PWM9 provides NeoPixel LED)</li>", 8, "(PWM9 provides NeoPixel LED)"),
            ("<li>9 PWM outputs (LED pad is PWM9)</li>", 8, "(LED pad is PWM9)"), ("<li>9 PWM outputs (LED pin is PWM9)</li>", 8, "(LED pin is PWM9)"),
            ("<li>9 PWM outputs (PWM9 defaulted as serial LED)</li>", 8, "(PWM9 defaulted as serial LED)"),
            ("<li>10 PWM outputs (PWM10 is configured as serial LED by default)</li>", 9, "(PWM10 is configured as serial LED by default)"),
            ("<li>10 PWM outputs (PWM10 is pre-configured as NeoPixel LED output)</li>", 9, "(PWM10 is pre-configured as NeoPixel LED output)"),
            ("<li>10 PWM outputs (PWM10 is configured to support NeoPixel LEDs)</li>", 9, "(PWM10 is configured to support NeoPixel LEDs)"),
            ("<li>9 PWM outputs (PWM9 used as LED output)</li>", 8, "(PWM9 used as LED output)"), ("<li>9 PWM outputs (PWM9 usable as LED)</li>", 8, "(PWM9 usable as LED)"),
            ("<li>9 PWM outputs (PWM9 default setup for serial LED)</li>", 8, "(PWM9 default setup for serial LED)"),
            ("<li>9 PWM outputs (PWM9 is set up for the LED strip)</li>", 8, "(PWM9 is set up for the LED strip)"),
            ("<li>12 PWM outputs (outputs 11-12 for servos)</li>", 10, "(outputs 11-12 for servos)"),
            ("<li>7 PWM outputs (one set as serial LED)</li>", 6, "(one set as serial LED)"),
            ("<li>8 FMU PWM outputs (PWM8 drives the LED)</li>", 7, "(PWM8 drives the LED)")):  # a processor's count, the page's only one
        facts = board_page_facts(markup)
        phrase = markup[4:].split(" (")[0].split("(")[0].split(",")[0].split(" （")[0]
        assert (facts.get("motor_outputs"), facts["computed"]["motor_outputs"][0]) == (count, [phrase, remark]), markup
    for markup, count in (("<li>5x PWM outputs, first 4 are internally connected to 4in1 45A BLHeli-S ESC, the fifth for LED</li>", 4),  # Beast F7 AIO
                          ("<li>8 PWM outputs (4 connected to the onboard ESC)</li>", 4), ("<li>8 PWM outputs (4 connected to its integrated ESC)</li>", 4),
                          ("<li>8 PWM outputs (4 connected to the built-in ESC)</li>", 4), ("<li>8 PWM outputs (4 connected to the on-board ESC)</li>", 4),
                          ("<li>8 PWM outputs (4 motors connected to the onboard ESC)</li>", 4), ("<li>8 PWM outputs (4 internally connected into the 4in1 ESC)</li>", 4),
                          ("<li>8 PWM outputs (4 Bi-Directional DShot capable outputs connected to the onboard ESC)</li>", 4),  # four words for outputs
                          ("<li>8 PWM outputs (4 bidirectional DShot outputs connected to the onboard ESC)</li>", 4),
                          ("<li>9 PWM outputs (LED pad used as M9)</li>", 9), ("<li>10 PWM outputs (LED output is used as PWM10)</li>", 10),  # the LED pad an output
                          ("<li>M1-8 PWM outputs</li>", 8),  # an output's name, no range of counts
                          ("<li>8 PWM outputs (4 connected to an external 4-in-1 ESC)</li>", 8),  # an ESC not the board's own: the 8 stand
                          ("<li>8 PWM outputs (4 Internally connected to the 4in1 ESC)</li>", 4),
                          ("<li>4x PWM outputs (the fifth is for the LED)</li>", 4),  # the fifth stands beside the four
                          ("<p>The Lumenier LUX F765 NDAA supports 12 PWM outputs and a serial LED PWM output.</p>", 12),  # an LED beside the 12
                          ("<li>PWM outputs: 8 FMU outputs (the buzzer on GPIO_IO23)</li>", 8),  # a buzzer in a remark names no LED or servo output
                          ("<li>9x PWM outputs (PWM9 for Neopixel LED)</li><li>9x PWM outputs, 8 motor outputs</li>", 8)):  # motors named: no remark read
        facts = board_page_facts(markup)
        assert facts.get("motor_outputs") == count and "computed" not in facts, markup
    beside = board_page_facts("<li>4x PWM outputs (Serial LED output is 5th output)</li><li>5 PWM outputs</li><li>6 PWM outputs</li>")
    assert beside["motor_outputs_unread"].endswith("give two totals with no split between them, not one count of the board")  # 5 stands beside the 4, 6 does not
    # a remark is its own count's; computed counts that differ, and a total beside a split with motors, file none
    for markup, why in (
            ("<li>12 PWM outputs, 10 PWM outputs (PWM10 for LED)</li>",
             ("'12 PWM outputs, 10 PWM outputs (PWM10 for LED)' and '12 PWM outputs, 10 PWM outputs (PWM10 for LED)' give two totals with no split between "
              "them, not one count of the board")),
            ("<li>12 PWM outputs (PWM12 for LED)</li><li>12 PWM outputs (PWM11 and PWM12 for LEDs)</li>",
             "'12 PWM outputs (PWM12 for LED)' and '12 PWM outputs (PWM11 and PWM12 for LEDs)' give two counts of motor outputs, not one count of the board"),
            ("<li>10 PWM outputs (8 motor, 1 LED, 1 from IO)</li><li>9 PWM outputs</li>",
             "'10 PWM outputs (8 motor, 1 LED, 1 from IO)' and '9 PWM outputs' give two totals with no split between them, not one count of the board")):
        facts = board_page_facts(markup)
        assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == why, markup
    # a remark that names the device and assigns it no output, a range, and an ESC statement that counts no output: no remark, no count
    for markup, why in (
            ("<li>8 PWM outputs (LED pad near M4)</li>",
             "'8 PWM outputs' and '(LED pad near M4)' name outputs for an LED or a servo without saying how many, not one count of the board's motor outputs"),
            ("<li>8 PWM outputs (supports 2 WS2812 LEDs)</li>",
             "'8 PWM outputs' and '(supports 2 WS2812 LEDs)' name outputs for an LED or a servo without saying how many, not one count of the board's motor outputs"),
            ("<li>8 to 14 PWM outputs</li>", "'8 to 14 PWM outputs' gives a range of counts, not one count of the board"),
            ("<li>8 - 11 PWM servo outputs</li>", "'8 - 11 PWM servo outputs' gives a range of counts, not one count of the board"),  # PX4's CUAV v5 Nano
            ("<li>8–13 PWM servo outputs</li>", "'8–13 PWM servo outputs' gives a range of counts, not one count of the board"),
            ("<li>9 PWM outputs (LED pad used as PWM output)</li>",  # the LED pad an output, but not which: the LED may take one of the 9
             "'9 PWM outputs' and '(LED pad used as PWM output)' name outputs for an LED or a servo without saying how many, not one count of the board's motor outputs"),
            ("<li>8 PWM outputs (one is used for motors or servos)</li>",  # a use shared with motors gives no output to a servo
             ("'8 PWM outputs' and '(one is used for motors or servos)' name outputs for an LED or a servo without saying how many, not one count of the "
              "board's motor outputs"))):
        facts = board_page_facts(markup)
        assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == why, markup
    for markup in ("<li>8 PWM outputs</li><li>1 telemetry line connected to the onboard ESC</li>",  # only words for outputs before 'connected'
                   "<li>8 PWM outputs</li><li>2 UARTs internally connected to the 4in1 ESC</li>"):
        facts = board_page_facts(markup)
        assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (8, "8 PWM outputs"), markup


def test_a_count_the_pages_statements_leave_in_doubt_files_none():
    """DECISIONS 6 and the owner's ruling for CAT-048: motor_outputs is no required field, so a count the page's statements leave in doubt
    files none, with the statements, where a wrong count would mislead a build. Saved pages of 2026-11-07 (tests_scrape/fixtures/): ArduPilot's
    Orbit H743 page names outputs 9 to 12 servo outputs beside '13x PWM outputs(one for serial LED by default)'; the Foxeer F405 V2 page makes
    PWM5 an LED output beside the 9th its total's remark names; the DAKEFPV F405, TAKER H743 BT, Resolute H7 and DAKEFPV H743 Pro pages write
    a second total ('up to 7 PWM or DShot outputs', 'up to 9 PWM/DShot outputs', 'up to 11 outputs', 'up to 14 outputs'); the Pixhack V5 page
    counts each processor's outputs, '8 IOMCU PWM servo outputs' and '6 FMU PWM outputs (D-Shot capable)', and no total; the TBS Lucid H7 Wing
    page's 'Channels: 13x PWM (including LED)' counts the LED among the 13 its 'supports up to 13 PWM or DShot outputs' counts too and says
    not how many outputs it takes; PX4's Durandal page writes a range, '8-13 PWM servo outputs (8 from IO, 5 from FMU)'. The SpeedyBee F405
    Wing and ATOMRC F405 NAVI Deluxe pages tie output 11 to the LED's default on output 12 ('if PWM11 is used for motors or servos, you
    must re-assign PMW12', 'If output 11 is to be used, then SERVO12_FUNCTION must be changed'), so the 12 less the LED is no count of
    outputs usable beside it. The MicoAir743-AIO page gives one of its outputs to the LED by default ('one defaulted as serial LED'), and
    the NarinFC-X3 and Mamba H743 v4 pages put the LED strip on their last outputs ('plus M9-13 on a separate pads for LED strip and other
    PWM outputs', 'plus M9 on a separate pad for LED strip or another PWM output'), each beside a total that counts it. The one-line pages
    quote the saved ArduPilot page named beside them, or are synthetic."""
    def article(host: str, name: str) -> str:
        return (SCRAPE_FX / host / name).read_text(encoding="utf-8")

    doubt = "names outputs for an LED or a servo that '{}' counts, not one count of the board's motor outputs"
    two = "give two totals with no split between them, not one count of the board"
    for host, name, markup, why in (
            ("ardupilot.org", "common-orbith743_excerpt.html",
             ["<li><p>13x PWM outputs(one for serial LED by default) via two 8-pin ESC connectors and/or solder pads</p></li>",
              "<li><p>Servo outputs (Outputs 9-12, marked S1–S4) on PA15, PB3, PD12, and PD13 (TIM2 and TIM4 timers) are PWM only."],
             ("'Servo outputs (Outputs 9-12, marked S1–S4) on PA15, PB3, PD12, and PD13 (TIM2 and TIM4 timers) are PWM only.' "
              + doubt.format("13x PWM outputs(one for serial LED by default) via two 8-pin ESC connectors and/or solder pads"))),
            ("ardupilot.org", "common-foxeerf405v2_excerpt.html",
             ["<li><p>10x PWM outputs (9th pwm output is for NeoPixel LED string via the LED pad, 10th is labeled SER)</p></li>",
              "<p>by default PWM9 is configured as an LED output, making PWM5 only usable as a serial LED also."],
             ("'by default PWM9 is configured as an LED output, making PWM5 only usable as a serial LED also.' "
              + doubt.format("10x PWM outputs (9th pwm output is for NeoPixel LED string via the LED pad, 10th is labeled SER)"))),
            ("ardupilot.org", "common-dakefpvf405_excerpt.html",
             ["<li><p>13x PWM Outputs (12 Motor Output, 1 LED)</p></li>", "<p>The DAKEFPV F405 supports up to 7 PWM or DShot outputs."],
             f"'13x PWM Outputs (12 Motor Output, 1 LED)' and 'The DAKEFPV F405 supports up to 7 PWM or DShot outputs.' {two}"),
            ("ardupilot.org", "common-geprc-taker-h743-bt_excerpt.html",
             ["<li><p>8 PWM outputs</p></li>", "<p>The TAKER H743 BT supports up to 9 PWM/DShot outputs."],
             f"'8 PWM outputs' and 'The TAKER H743 BT supports up to 9 PWM/DShot outputs.' {two}"),
            ("ardupilot.org", "common-resoluteh7_excerpt.html",
             ["<li><p>12x PWM Outputs (10 Motor Output, 1 LED, 1 Smart Audio)</p></li>", "<p>The Resolute H7 supports up to 11 outputs."],
             f"'12x PWM Outputs (10 Motor Output, 1 LED, 1 Smart Audio)' and 'The Resolute H7 supports up to 11 outputs.' {two}"),
            ("ardupilot.org", "common-dakefpvh743pro_excerpt.html",
             ["<li><p>13x PWM Outputs (12 Motor Output, 1 LED)</p></li>", "<p>The DAKEFPV H743/Pro supports up to 14 outputs."],
             f"'13x PWM Outputs (12 Motor Output, 1 LED)' and 'The DAKEFPV H743/Pro supports up to 14 outputs.' {two}"),
            ("ardupilot.org", "common-pixhackV5-overview_excerpt.html",
             ["<li><p>8 IOMCU PWM servo outputs</p></li>", "<li><p>6 FMU PWM outputs (D-Shot capable)</p></li>"],
             "'8 IOMCU PWM servo outputs' and '6 FMU PWM outputs (D-Shot capable)' count one processor's outputs each, not one count of the board"),
            ("ardupilot.org", "common-tbs-lucid-h7-wing_excerpt.html",
             ["<li><p>Channels: 13x PWM (including LED)</p></li>", "<p>The TBS Lucid H7 Wing supports up to 13 PWM or DShot outputs."],
             "'13x PWM' and '(including LED)' name outputs for an LED or a servo without saying how many, not one count of the board's motor outputs"),
            ("ardupilot.org", "common-speedybeef405wing_excerpt.html",
             ["<li><p>12x PWM outputs DShot capable (Serail LED output is PWM12)</p></li>",
              "<li><p>PWM 11,12 in group5  Note: PWM12 is setup for serial LED use by default, if PWM11 is used for motors or servos, you must re-assign PMW12"],
             ("'PWM 11,12 in group5 Note: PWM12 is setup for serial LED use by default, if PWM11 is used for motors or servos, you must re-assign PMW12 to a "
              "normal PWM output o' " + doubt.format("12x PWM outputs DShot capable (Serail LED output is PWM12)"))),
            ("ardupilot.org", "common-atomrcf405-navi-deluxe_excerpt.html",
             ["<li><p>12x PWM outputs (PWM12 defaults to serial LED)</p></li>", "<p>output 12 is marked as “LED” and defaulted for serial led protocol. If output 11 is to be used"],
             ("'If output 11 is to be used, then SERVO12_FUNCTION must be changed to “0” or some other normal servo/motor function.' "
              + doubt.format("12x PWM outputs (PWM12 defaults to serial LED)"))),
            ("ardupilot.org", "common-MicoAir743-AIO_excerpt.html",
             ["<li><p>Integrated 4-in-1 AM32 35A ESC, 5 additional PWM outputs, one defaulted as serial LED</p></li>", "<p>The MicoAir743-AIO supports up to 9 PWM outputs.</p>"],
             ("'Integrated 4-in-1 AM32 35A ESC, 5 additional PWM outputs, one defaulted as serial LED' " + doubt.format("The MicoAir743-AIO supports up to 9 PWM outputs."))),
            ("ardupilot.org", "common-NarinFC-X3_excerpt.html",
             ["<p>The NarinFC-X3 supports up to 13 PWM outputs.", "plus M9-13 on a separate pads for LED strip and other PWM outputs.</p>"],
             ("'The pads for motor output M1 to M4 are provided on both the motor connectors and on separate pads, plus M9-13 on a separate pads for LED strip and "
              "other PWM out' " + doubt.format("The NarinFC-X3 supports up to 13 PWM outputs."))),
            ("ardupilot.org", "common-mambaH743v4_excerpt.html",
             ["<li><p>9x PWM outputs</p></li>", "plus M9 on a separate pad for LED strip or another PWM output.</p>"],
             ("'The pads for motor output M1 to M8 are provided on both the motor connectors and on separate pads, plus M9 on a separate pad for LED strip or "
              "another PWM output' " + doubt.format("9x PWM outputs"))),
            ("docs.px4.io", "durandal_excerpt.html", ["<li>8-13 PWM servo outputs (8 from IO, 5 from FMU)</li>"],
             "'8-13 PWM servo outputs' gives a range of counts, not one count of the board")):
        page = article(host, name)
        assert all(m in page for m in markup), name
        facts = board_page_facts(page)
        assert "motor_outputs" not in facts and "computed" not in facts and facts["motor_outputs_unread"] == why, name
    # a statement that assigns outputs within the count beyond its remark's, or more of them than it says; one that assigns none
    for markup, why in (
            ("<li>10 PWM outputs</li><li>The first 8 PWM outputs (PWM8 drives the LED) are DShot capable</li>",  # a share's remark
             "'The first 8 PWM outputs (PWM8 drives the LED) are DShot capable' " + doubt.format("10 PWM outputs")),
            ("<li>8 PWM outputs</li><li>PWM8 drives the LED</li>", "'PWM8 drives the LED' " + doubt.format("8 PWM outputs")),
            ("<li>8 PWM outputs</li><li>One output is used for servos</li>", "'One output is used for servos' " + doubt.format("8 PWM outputs")),
            ("<li>12 PWM outputs (PWM12 for LED)</li><li>Two outputs are used for servos.</li>",
             "'Two outputs are used for servos.' " + doubt.format("12 PWM outputs (PWM12 for LED)")),
            ("<li>12 PWM outputs (PWM12 for LED)</li><li>PWM11 drives a servo</li>", "'PWM11 drives a servo' " + doubt.format("12 PWM outputs (PWM12 for LED)")),
            ("<li>7x PWM outputs (one is used for serial LED)</li><li>2 are used for servos</li>",
             "'2 are used for servos' " + doubt.format("7x PWM outputs (one is used for serial LED)")),
            ("<li>7x PWM outputs (one is used for serial LED)</li><li>PWM6 and PWM7 drive WS2812 LEDs</li>",
             "'PWM6 and PWM7 drive WS2812 LEDs' " + doubt.format("7x PWM outputs (one is used for serial LED)")),
            ("<li>7x PWM outputs (one is used for serial LED)</li><li>PWM7 for LED</li><li>PWM6 for a servo</li>",
             "'PWM7 for LED' " + doubt.format("7x PWM outputs (one is used for serial LED)")),  # two outputs named, one said
            ("<li>7 PWM outputs</li><li>PWM 7(LED) in group4 (set as Serial LED output function by default)</li>",  # the DAKEFPV F405 page's line
             "'PWM 7(LED) in group4 (set as Serial LED output function by default)' " + doubt.format("7 PWM outputs")),
            ("<li>9 PWM outputs</li><li>The ESC connectors have M1-8 outputs, plus M9(marked LED) for LED strip or another PWM output.</li>",  # Droneer F405
             "'The ESC connectors have M1-8 outputs, plus M9(marked LED) for LED strip or another PWM output.' " + doubt.format("9 PWM outputs")),
            ("<li>9 PWM outputs</li><li>LED pad(PWM output 9)</li>", "'LED pad(PWM output 9)' " + doubt.format("9 PWM outputs")),
            ("<li>12 PWM outputs</li><li>Outputs 9-12 are for servos</li>", "'Outputs 9-12 are for servos' " + doubt.format("12 PWM outputs")),
            ("<li>12 PWM outputs</li><li>Servo output (Output 11-12, marked S3–S4) on the side pads</li>",
             "'Servo output (Output 11-12, marked S3–S4) on the side pads' " + doubt.format("12 PWM outputs")),
            ("<li>12 PWM outputs</li><li>Servo outputs (Outputs 9–12)</li>", "'Servo outputs (Outputs 9–12)' " + doubt.format("12 PWM outputs")),
            ("<li>12 PWM outputs (PWM12 for LED)</li><li>Two PWM outputs are used for servos.</li>",
             "'Two PWM outputs are used for servos.' " + doubt.format("12 PWM outputs (PWM12 for LED)")),
            ("<li>9 PWM outputs with PWM9 for the LED</li>",  # its own statement, no remark in a bracket or after a comma
             "'9 PWM outputs with PWM9 for the LED' names outputs for an LED or a servo among the ones it counts, not one count of the board's motor outputs")):
        facts = board_page_facts(markup)
        assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == why, markup
    for markup, count in (("<li>12x PWM outputs (PWM12 defaults to serial LED)</li><li>Serial LED output is PWM12</li>", 11),  # the remark's output again
                          ("<li>7x PWM outputs (one is used for serial LED)</li><li>PWM7 for LED</li>", 6),  # the one output the remark says
                          ("<li>13x PWM outputs(one for serial LED by default)</li><li>Output 13 (marked LED) is in a separate group</li>", 12),  # a mark
                          ("<li>8 PWM outputs</li><li>PWM9 for LED</li>", 8),  # an output past the count
                          ("<li>8 PWM outputs</li><li>All motor/servo outputs are DShot and PWM capable.</li>", 8),  # no output assigned
                          ("<li>12 PWM outputs (PWM12 for LED)</li><li>One output is used for the LED</li>", 11)):  # as many as the remark names
        assert board_page_facts(markup)["motor_outputs"] == count, markup


def test_the_phrasings_a_page_counts_its_outputs_in():
    """The count phrases board_page_facts reads for motor_outputs beside 'N PWM outputs' (DECISIONS 6). Saved pages of 2026-11-07
    (tests_scrape/fixtures/): ArduPilot's AET-H743-Basic page writes '13s PWM / Dshot outputs (13th is setup for serial LED)', so 13 less
    the LED output, computed 12; PX4's AEDROX H7 page '8 PWM motor outputs', 8 named for motors; PX4's Pixhawk-2 page '14 PWM / Servo
    outputs (8 with failsafe and manual override, 6 auxiliary, high-power compatible)', 14 as stated; ArduPilot's Matek F405-SE page '10x
    PWM outputs, (LED output used as PWM10)', whose LED pad is PWM output 10, so 10 as stated; ArduPilot's CHUCK page 'it has 7
    servo/motor outputs available', 7, a total (outputs for servos or motors name no motors alone); the BotWing F405 page '5 configured
    PWM outputs (4 for motors, 1 for RGB LED)', 5 less the LED, computed 4; the PocketBeagle 2 page '6 Outputs', 6; PX4's PilotPi page
    '16x PWM outputting channels', 16. The one-line pages are synthetic, each a phrase of a saved page alone."""
    def article(host: str, name: str) -> str:
        return (SCRAPE_FX / host / name).read_text(encoding="utf-8")

    aet = article("ardupilot.org", "common-AET-H743-Basic_excerpt.html")
    assert "<li><p>13s PWM / Dshot outputs (13th is setup for serial LED)</p></li>" in aet
    facts = board_page_facts(aet)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (12, "computed from '13s PWM / Dshot outputs' and '(13th is setup for serial LED)'")
    assert facts["computed"] == {"motor_outputs": (["13s PWM / Dshot outputs", "(13th is setup for serial LED)"], (
        "computed: the 13 outputs of '13s PWM / Dshot outputs' less the 1 its remark '(13th is setup for serial LED)' names for an LED or a servo; "
        "the remark's outputs were left out"))}
    aedrox = article("docs.px4.io", "aedrox_aedroxh7_excerpt.html")
    assert "<li>8 PWM motor outputs (Bidirectional DShot capable)</li>" in aedrox and "<li>1 addressable LED strip pad, 2 general GPIO</li>" in aedrox
    facts = board_page_facts(aedrox)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (8, "8 PWM motor outputs") and "computed" not in facts
    pixhawk2 = article("docs.px4.io", "pixhawk-2_excerpt.html")
    assert "<li>14 PWM / Servo outputs (8 with failsafe and manual override, 6 auxiliary, high-power compatible)</li>" in pixhawk2
    facts = board_page_facts(pixhawk2)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (14, "14 PWM / Servo outputs") and "computed" not in facts
    for markup, count, phrase in (
            ("<li>7 PWM or DShot outputs</li>", 7, "7 PWM or DShot outputs"),
            ("<li>9 PWM/DShot outputs</li>", 9, "9 PWM/DShot outputs"),
            ("<li>9 PWM/BDShot outputs</li>", 9, "9 PWM/BDShot outputs"),
            ("<li>8 IOMCU PWM servo outputs</li>", 8, "8 IOMCU PWM servo outputs"),  # a processor's count, the page's only one
            ("<li>16 PWM outputs</li><li>The 8 IOMCU PWM outputs are in 4 groups</li>", 16, "16 PWM outputs"),  # a processor's count beside the board's
            ("<li>14 PWM / Servo outputs</li>", 14, "14 PWM / Servo outputs"),
            ("<li>8 PWM motor outputs</li>", 8, "8 PWM motor outputs"),
            ("<li>13s PWM / Dshot outputs</li>", 13, "13s PWM / Dshot outputs"),
            ("<li>The board supports up to 11 outputs.</li>", 11, "up to 11 outputs"), ("<li>Up to 11 outputs</li>", 11, "Up to 11 outputs"),
            ("<li>Channels: 13x PWM (PWM13 for LED)</li>", 12, "computed from '13x PWM' and '(PWM13 for LED)'"),
            ("<li>10 PWM outputs (LED pad used as PWM10)</li>", 10, "10 PWM outputs")):  # the LED pad is an output, not one taken from the count
        facts = board_page_facts(markup)
        assert (facts.get("motor_outputs"), facts.get("motor_outputs_from")) == (count, phrase), markup
    assert "motor_outputs" not in board_page_facts("<li>Channels: 13x PWM</li>")  # '13x PWM' is read before a remark only
    facts = board_page_facts("<li>6 UARTs</li><li>The board supports up to 11 outputs.</li>")  # outputs, never UARTs
    assert (facts["uarts"], facts["motor_outputs"]) == (6, 11)
    se = article("ardupilot.org", "common-matekf405-se_excerpt.html")
    facts = board_page_facts(se)
    assert (facts["motor_outputs"], facts["motor_outputs_from"]) == (10, "10x PWM outputs") and "computed" not in facts
    for host, name, markup, count, phrase in (
            ("ardupilot.org", "common-CHUCK-overview_excerpt.html", "it has 7 servo/motor outputs available.", 7, "7 servo/motor outputs"),
            ("ardupilot.org", "common-botwingf405_excerpt.html", "<li><p>5 configured PWM outputs (4 for motors, 1 for RGB LED)</p></li>", 4,
             "computed from '5 configured PWM outputs (4 for motors, 1 for RGB LED)'"),
            ("ardupilot.org", "common-pocketbeagle2_excerpt.html", "<li><p>6 Outputs</p></li>", 6, "6 Outputs"),
            ("docs.px4.io", "raspberry_pi_pilotpi_excerpt.html", "<li>16x PWM outputting channels</li>", 16, "16x PWM outputting channels")):
        page = article(host, name)
        assert markup in page, name
        facts = board_page_facts(page)
        assert (facts.get("motor_outputs"), facts.get("motor_outputs_from")) == (count, phrase), name
    assert "all 6 outputs will output DSHOT" in article("ardupilot.org", "common-pocketbeagle2_excerpt.html")  # the same 6, in prose
    for markup, count, phrase in (
            ("<li>It has 7 servo/motor outputs available.</li>", 7, "7 servo/motor outputs"),
            ("<li>12 motor/servo outputs</li><li>10 motor outputs</li>", 10, "10 motor outputs"),  # a total of servo or motor outputs, then the motors
            ("<li>5 configured PWM outputs (4 for motors, 1 for RGB LED)</li>", 4, "computed from '5 configured PWM outputs (4 for motors, 1 for RGB LED)'"),
            ("<li>6 Outputs</li>", 6, "6 Outputs"), ("<li>16x PWM outputting channels</li>", 16, "16x PWM outputting channels")):
        facts = board_page_facts(markup)
        assert (facts.get("motor_outputs"), facts.get("motor_outputs_from")) == (count, phrase), markup
    assert "motor_outputs" not in board_page_facts("<li>The 6 outputs share one timer</li>")  # a bare count is the whole statement only


def test_each_way_a_statement_gives_or_counts_outputs_is_read_as_written():
    """The forms the remark and statement readers (`_assignment`, `_remark_outputs`, `_motor_outputs`) and the count phrases rest on, each a
    one-line page (synthetic) where reading the form another way gives another count: a two-digit number of outputs given servos; a list
    of output names written with commas; an ordinal with its noun before four words and 'for'; 'default to'; 'configured … for' across
    words, never across a full stop; a name in brackets; three words between 'for' and the LED; 'the' before an ordinal; a word between
    the number and the LED's outputs; the LED, or its pad, used as a PWM output with or without a space; 'DShot600'; a full-width bracket;
    the outputs a remark names past its count left out of what it gives; a split's number for the LED; commas inside a list of outputs;
    a statement that gives more outputs than the remark, quoted; two processors' equal counts; '2x PWM' before a remark that names no output
    or device; 'output channels' after 'up to', which is no bare total."""
    doubt = "names outputs for an LED or a servo that '{}' counts, not one count of the board's motor outputs"
    for markup, count, phrase in (
            ("<li>12 PWM outputs (PWM 11 and PWM12 for LED)</li><li>PWM 11, 12 for the LED</li>", 10,
             "computed from '12 PWM outputs' and '(PWM 11 and PWM12 for LED)'"),  # the same two outputs, listed with a comma
            ("<li>9 PWM outputs (9th pwm output is by default used for the LED)</li>", 8, "computed from '9 PWM outputs' and '(9th pwm output is by default used for the LED)'"),
            ("<li>12 PWM outputs (PWM12 default to serial LED)</li>", 11, "computed from '12 PWM outputs' and '(PWM12 default to serial LED)'"),
            ("<li>10 PWM outputs (PWM10 is configured by default in ArduPilot for serial LED)</li>", 9,
             "computed from '10 PWM outputs' and '(PWM10 is configured by default in ArduPilot for serial LED)'"),
            ("<li>9 PWM outputs (PWM9 for the addressable RGB LED)</li>", 8, "computed from '9 PWM outputs' and '(PWM9 for the addressable RGB LED)'"),
            ("<li>5x PWM outputs (Serial LED output is the 5th output)</li>", 4, "computed from '5x PWM outputs' and '(Serial LED output is the 5th output)'"),
            ("<li>9 PWM outputs (includes 1 serial LED output)</li>", 8, "computed from '9 PWM outputs' and '(includes 1 serial LED output)'"),
            ("<li>10 PWM outputs (LED used as PWM10)</li>", 10, "10 PWM outputs"), ("<li>10 PWM outputs (LED pad used as PWM 10)</li>", 10, "10 PWM outputs"),
            ("<li>8 PWM/DShot600 outputs</li>", 8, "8 PWM/DShot600 outputs"),
            ("<li>Channels: 13x PWM（PWM13 for LED）</li>", 12, "computed from '13x PWM' and '（PWM13 for LED）'"),
            ("<li>9 PWM outputs (8 DShot, 1 LED)</li><li>One output is used for the LED</li>", 8, "computed from '9 PWM outputs (8 DShot, 1 LED)'"),  # the split's one
            ("<li>12 PWM outputs (PWM 11, 12 for servos)</li>", 10, "computed from '12 PWM outputs' and '(PWM 11, 12 for servos)'"),  # one clause
            ("<li>9 PWM outputs</li><li>PWM9 is used for motors or servos</li>", 9, "9 PWM outputs"),  # a use shared with motors gives no output
            ("<li>Channels: 13x PWM (all outputs DShot capable)</li>", 13, "13x PWM"), ("<li>Channels: 13x PWM (PWM1-8 support DShot)</li>", 13, "13x PWM"),
            ("<li>8 IO PWM outputs</li><li>8 IOMCU PWM outputs</li>", 8, "8 IO PWM outputs"),  # one processor, named two ways
            ("<li>12 servo / motor outputs</li>", 12, "12 servo / motor outputs"), ("<li>6x Outputs</li>", 6, "6x Outputs")):
        facts = board_page_facts(markup)
        assert (facts.get("motor_outputs"), facts.get("motor_outputs_from")) == (count, phrase), markup
    for markup, why in (
            ("<li>12 PWM outputs</li><li>10 outputs are used for servos</li>", "'10 outputs are used for servos' " + doubt.format("12 PWM outputs")),
            ("<li>9 PWM outputs</li><li>Output (PWM9) for the LED strip</li>", "'Output (PWM9) for the LED strip' " + doubt.format("9 PWM outputs")),
            ("<li>4 PWM outputs (PWM4 for LED, PWM5 for LED)</li><li>Two outputs are used for the LED</li>",  # PWM5 stands past the 4: the remark gives one
             "'Two outputs are used for the LED' " + doubt.format("4 PWM outputs (PWM4 for LED, PWM5 for LED)")),
            ("<li>7x PWM outputs (one is used for serial LED)</li><li>PWM7 for LED</li><li>PWM5 and PWM6 drive WS2812 LEDs</li>",  # the one naming more
             "'PWM5 and PWM6 drive WS2812 LEDs' " + doubt.format("7x PWM outputs (one is used for serial LED)")),
            ("<li>10 PWM outputs (PWM10 configured in firmware 4.5.0 as serial LED)</li>",
             ("'10 PWM outputs' and '(PWM10 configured in firmware 4.5.0 as serial LED)' name outputs for an LED or a servo without saying how many, not one "
              "count of the board's motor outputs")),
            ("<li>8 IO PWM outputs</li><li>8 FMU PWM outputs</li>",
             "'8 IO PWM outputs' and '8 FMU PWM outputs' count one processor's outputs each, not one count of the board"),
            ("<li>8 PWM outputs (LED pad near M4, 5th output for the LED)</li>",  # a comma before an ordinal splits the remark: its first clause names no output
             ("'8 PWM outputs' and '(LED pad near M4, 5th output for the LED)' name outputs for an LED or a servo without saying how many, not one count of "
              "the board's motor outputs")),
            # an output tied to the LED's default: with the outputs the statement names, spelled 'reassign', with no device word, beside the LED pad
            # used as an output, across a decimal point
            ("<li>12 PWM outputs (PWM11 and PWM12 for LED)</li><li>If PWM11 is used you must re-assign PWM12, and PWM10 drives a servo</li>",
             "'If PWM11 is used you must re-assign PWM12, and PWM10 drives a servo' " + doubt.format("12 PWM outputs (PWM11 and PWM12 for LED)")),
            ("<li>12x PWM outputs (PWM12 defaults to serial LED)</li><li>If PWM11 is used for a camera, reassign PWM12 first</li>",
             "'If PWM11 is used for a camera, reassign PWM12 first' " + doubt.format("12x PWM outputs (PWM12 defaults to serial LED)")),
            ("<li>12x PWM outputs (PWM12 defaults to serial LED)</li><li>If output 11 is to be used, then SERVO12_FUNCTION must be changed to 0.</li>",
             "'If output 11 is to be used, then SERVO12_FUNCTION must be changed to 0.' " + doubt.format("12x PWM outputs (PWM12 defaults to serial LED)")),
            ("<li>12 PWM outputs</li><li>LED pad used as PWM12, if PWM11 is used for motors you must re-assign PWM12</li>",
             "'LED pad used as PWM12, if PWM11 is used for motors you must re-assign PWM12' " + doubt.format("12 PWM outputs")),
            ("<li>12x PWM outputs (PWM12 defaults to serial LED)</li><li>If output 11 is to be used with ArduPilot 4.5, then SERVO12_FUNCTION must be changed</li>",
             "'If output 11 is to be used with ArduPilot 4.5, then SERVO12_FUNCTION must be changed' " + doubt.format("12x PWM outputs (PWM12 defaults to serial LED)"))):
        facts = board_page_facts(markup)
        assert "motor_outputs" not in facts and facts["motor_outputs_unread"] == why, markup
    for markup in ("<li>Channels: 2x PWM (camera control)</li>", "<li>The board supports up to 9 output channels</li>",
                   "<li>The board has 6 Outputs</li>"):  # a bare count is the whole statement
        assert board_page_facts(markup) == {}, markup
