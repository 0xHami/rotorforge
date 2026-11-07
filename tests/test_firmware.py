"""Package firmware (CAT-029, CAT-028 firmware prose): the Betaflight config.h parser on a real header, the device rule of both target layouts
on real targets, and the board-page counts PX4 and ArduPilot write in prose. Inputs are the files under tests/fixtures/ingest/firmware/.
SPEEDYBEEF405V4_config.h is the real header, saved verbatim on 2026-11-07 from
raw.githubusercontent.com/betaflight/config/master/configs/SPBE/SPEEDYBEEF405V4/config.h (GPL-3.0); SPBE-SPEEDYBEEF405V4.config is the unified
target of the same board saved 2026-10-10 (an excerpt). AIRB-AIRBOTF4, AIRB-AIRBOTF4SD, AFNG-ALIENFLIGHTF4, CLNE-FREEAXISF4 and BEFH-BETAFPVF405
(.config) are real unified targets saved whole on 2026-11-07 by the live acquisition pass. Every real file has its row in
tests_scrape/fixtures/README.md. The short headers and configs written inside the tests are synthetic and only pin edge cases."""
from __future__ import annotations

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
SPEEDYBEE_PINS = ["B06", "B07", "B00", "B01", "C08", "C09", "B10", "A15"]


def test_betaflight_config_h_header_yields_outputs_pins_uarts_gyro_and_mcu():
    """CAT-029: the real betaflight/config header of the SpeedyBee F405 V4 (Betaflight 4.5+, configs/SPBE/SPEEDYBEEF405V4/config.h) states, field
    for field, what the board's saved unified target verifies: eight motor pins in the CLI resource form, six UARTs, the MCU, one gyro, OSD and
    blackbox. The header also names the IMU. Neither file wires the barometer: the header declares its drivers (USE_BARO, USE_BARO_DPS310) and
    puts it on I2C, the unified target sets its I2C bus; I2C has no chip select, so both leave the baro unverified."""
    text = (FW / "SPEEDYBEEF405V4_config.h").read_text()
    unified = (FW / "SPBE-SPEEDYBEEF405V4.config").read_text()
    assert text.startswith("/*\n * This file is part of Betaflight.") and "#pragma once" in text  # the published file (blob id checked in tests_scrape/test_firmware.py)
    assert betaflight_target_format(text) == "config.h" and betaflight_target_format(unified) == "unified" and betaflight_target_format("not a target") is None
    h = parse_betaflight_config_h(text)
    assert h == {"firmware_support": ["betaflight"], "board_name": "SPEEDYBEEF405V4", "manufacturer_id": "SPBE", "mcu": "STM32F405", "motor_outputs": 8,
                 "motor_pins": SPEEDYBEE_PINS, "uarts": 6, "imus": ["ICM42688P"], "has_baro": False, "has_osd": True, "has_blackbox": True, "gyro_count": 1}
    u = parse_betaflight_config(unified)
    assert "#define BARO_I2C_INSTANCE I2CDEV_1" in text and "set baro_bustype = I2C" in unified and "BARO_CS" not in text + unified
    verified = {k: v for k, v in u.items() if v not in (0, [], False)}
    assert {k: h[k] for k in verified} == verified and set(h) - set(u) == {"imus"} and u["has_baro"] is False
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
    # a header that defines none of it states nothing: no counts, no pins, no sensors; a dual-gyro board counts its GYRO_n pins
    bare = parse_betaflight_config_h("/* licence */\n#pragma once\n#define FC_TARGET_MCU STM32H743\n#define BOARD_NAME X\n// #define MOTOR1_PIN PA0\n")
    assert bare["mcu"] == "STM32H743" and bare["board_name"] == "X" and "manufacturer_id" not in bare
    assert "motor_outputs" not in bare and "motor_pins" not in bare and "uarts" not in bare and "imus" not in bare and bare["gyro_count"] == 0
    assert bare["has_baro"] is False and bare["has_osd"] is False and bare["has_blackbox"] is False
    dual = parse_betaflight_config_h("#define USE_ACCGYRO_BMI270\n#define USE_GYRO_SPI_ICM42605\n#define GYRO_1_CS_PIN PA4\n#define GYRO_2_CS_PIN PC13\n#define USE_FLASH_W25Q128FV\n"
                                     "#define FLASH_CS_PIN PB12\n#define LPUART1_TX_PIN PA2\n#define UART1_TX_PIN PA9\n#define UART1_RX_PIN PA10\n#define MOTOR1_PIN PE9\n#define MOTOR2_PIN PE11\n")
    assert dual["gyro_count"] == 2 and dual["imus"] == ["BMI270", "ICM42605"] and dual["has_blackbox"] is True and dual["has_osd"] is False
    assert dual["uarts"] == 2 and dual["motor_outputs"] == 2 and dual["motor_pins"] == ["E09", "E11"] and "mcu" not in dual


def test_config_h_counts_a_pin_define_only_when_it_names_a_pin():
    """A UART, a motor output and a gyro count only when their pin define names a port pin. NONE frees the pin, so a UART whose TX and RX are
    both NONE is no port, while a UART with one real pin is (the real SpeedyBee header gives UART5 an RX pin only)."""
    assert "#define UART5_RX_PIN PD2" in (FW / "SPEEDYBEEF405V4_config.h").read_text() and "UART5_TX_PIN" not in (FW / "SPEEDYBEEF405V4_config.h").read_text()
    freed = parse_betaflight_config_h("#define UART3_TX_PIN NONE\n#define UART3_RX_PIN NONE\n#define UART5_TX_PIN NONE\n#define UART5_RX_PIN PD2\n#define MOTOR1_PIN NONE\n"
                                      "#define MOTOR2_PIN PB7\n#define USE_GYRO_SPI_ICM42688P\n#define GYRO_1_CS_PIN PA4\n#define GYRO_2_CS_PIN NONE\n")
    assert freed["uarts"] == 1 and freed["motor_outputs"] == 1 and freed["motor_pins"] == ["B07"] and freed["gyro_count"] == 1
    none = parse_betaflight_config_h("#define UART3_TX_PIN NONE\n#define MOTOR1_PIN NONE\n")
    assert "uarts" not in none and "motor_outputs" not in none and "motor_pins" not in none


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
    assert px["motor_outputs"] == 16 and px["uarts"] == 3 and px["mcu"] == "STM32H743" and "ICM-42688" in px["imus"] and "BMI055" in px["imus"]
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
