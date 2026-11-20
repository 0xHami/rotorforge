"""CAT-048: a firmware project's board page gives each IMU part number whole, with its letter suffix, once however many spellings or counts
the page uses, in part-number order; a page that names its sensors as alternatives or per version, writes a suffix apart from the digits,
names one in no part number's shape, or lists its sensors per product, gives no list and the reason (`firmware_targets.board_page_facts`,
`imu_key`). A Betaflight target names no IMU: its driver defines are sensors the build supports (`parse_betaflight_config_h`,
`parse_betaflight_config`).

Inputs are saved pages (tests_scrape/fixtures/, README there): PX4's pages of the AMOVLAB FlyCore, Cube Orange+, MicoAir743-Lite, CUAV
X25-SUPER, ARK V6X-RT, ARK V6X, Agam v6X-RT, CORVON 743v2, mRo Pixhawk, Durandal and Pixhawk 6C; ArduPilot's pages of the JAE JFB-110, the
Cube Black, the Cube Yellow, the Cube Orange, the Foxeer F745 AIO, the DAKEFPV F405, the Erle-Brain, the ZeroOne X6, the MicoAir405v2 and the
CUAV X7 family, and its autopilot index; Betaflight's config.h of the NERO, DARWINF4SX1280HD, BETAFPVG473_V2, AG3XF4 and CADDX_PROTOS_F4 and
its unified targets BKMN-NERO and AIRB-AIRBOTG4AIO (2026-11-07 and 2026-11-09), and the SpeedyBee F405 V4 header (tests/fixtures/ingest/firmware/,
README in tests_scrape/fixtures/). A board page is read as its adapter reads it: PX4's `<main>` element, ArduPilot's articleBody div. A one-line page
whose comment names a saved page quotes that page's sentence or label verbatim (captures of 2026-11-07 under catalog_data/raw/); the other
one-line pages are synthetic and pin cases no saved page shows."""
from __future__ import annotations

import re
from html import unescape
from pathlib import Path

from rotorforge_engine.catalog.ingest.firmware_targets import _statements, board_page_facts, imu_key, parse_betaflight_config, parse_betaflight_config_h

FX = Path(__file__).resolve().parent.parent / "tests_scrape" / "fixtures"
BF = FX / "raw.githubusercontent.com"
ENGINE_FW = Path(__file__).resolve().parent / "fixtures" / "ingest" / "firmware"
ARTICLE = {"docs.px4.io": r"<main[^>]*>(.*?)</main>",  # rotorforge_scrape/adapters/databases/px4.py
           "ardupilot.org": r'<div[^>]+itemprop="articleBody"[^>]*>(.*?)(?:<footer|</body>)'}  # rotorforge_scrape/adapters/databases/ardupilot.py


def article(host: str, name: str) -> str:
    """The part of a saved board page the firmware adapters hand to board_page_facts."""
    m = re.search(ARTICLE[host], (FX / host / name).read_text(encoding="utf-8"), re.S)
    assert m is not None, f"{host}/{name}: no article"
    return m.group(1)


def visible(markup: str) -> str:
    """The page's words, tags dropped, for checking what a page prints."""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", markup)))


def imus(host: str, name: str) -> list[str]:
    return board_page_facts(article(host, name)).get("imus", [])


def test_px4_board_pages_give_every_imu_part_number_whole_and_once():
    """The acceptance of CAT-048 on the saved PX4 pages of 2026-11-07. The FlyCore's ICM-42688P carries its suffix, so it was not read at
    all; the Cube Orange+ names three sensors, the first with a lower-case suffix; the MicoAir743-Lite names one sensor in two spellings.
    The list is in part-number order, each sensor in the spelling the page gives it first."""
    flycore = article("docs.px4.io", "amovlab_flycore_excerpt.html")
    assert "IMU: Bosch BMI088 (SPI), InvenSense ICM-42688P (SPI)" in visible(flycore)
    assert board_page_facts(flycore)["imus"] == ["BMI088", "ICM-42688P"]
    cube = article("docs.px4.io", "cubepilot_cube_orangeplus_excerpt.html")
    assert "Accelerometer: (3) ICM42688p, ICM20948, ICM20649" in visible(cube)
    assert board_page_facts(cube)["imus"] == ["ICM20649", "ICM20948", "ICM42688p"]
    mico = visible(article("docs.px4.io", "micoair743-lite_excerpt.html"))
    assert mico.index("featuring the ICM45686 IMU sensor") < mico.index("Accel/Gyro: ICM-45686")
    assert imus("docs.px4.io", "micoair743-lite_excerpt.html") == ["ICM45686"]
    # the Pixhawk 6C's 'Accel/Gyro: ICM-42688-P' read whole, never cut to 'ICM-42688'
    assert imus("docs.px4.io", "pixhawk6c_excerpt.html") == ["BMI055", "ICM-42688-P"]


def test_every_imu_family_the_saved_board_pages_name_is_read():
    """Murata's SCH16T and SCHA63T, TDK's IIM parts, ST's LSM names (LSM6DS..., LSM303...) and L3GD20 gyro, and a space before the digits
    ('MPU 6000'), each from a page that names the sensor as fitted; the ARK V6X-RT's magnetometer IIS2MDC is no IMU and is not read."""
    x25 = article("docs.px4.io", "cuav_x25-super_excerpt.html")
    assert "Accel/Gyro: SCH16T Accel/Gyro: IIM42652 Accel/Gyro: IIM42653" in visible(x25)
    assert board_page_facts(x25)["imus"] == ["IIM42652", "IIM42653", "SCH16T"]
    ark = article("docs.px4.io", "ark_v6xrt_excerpt.html")
    assert "IMU: InvenSense ICM-45686 (SPI1), InvenSense IIM-20670 (SPI2), ST LSM6DSV80X (SPI3)" in visible(ark) and "ST IIS2MDC (I2C3)" in visible(ark)
    assert board_page_facts(ark)["imus"] == ["ICM-45686", "IIM-20670", "LSM6DSV80X"]
    jfb = article("ardupilot.org", "common-jae-jfb110_excerpt.html")
    assert "1x SCHA63T and 2x TDK InvenSense IIM-42652 IMUs" in visible(jfb)
    assert board_page_facts(jfb)["imus"] == ["IIM-42652", "SCHA63T"]
    mro = visible(article("docs.px4.io", "mro_pixhawk_excerpt.html"))
    assert "ST Micro L3GD20 3-axis 16-bit gyroscope" in mro and "ST Micro LSM303D 3-axis 14-bit accelerometer / magnetometer" in mro
    assert "Invensense ® MPU 6000 3-axis accelerometer/gyroscope" in mro
    assert imus("docs.px4.io", "mro_pixhawk_excerpt.html") == ["L3GD20", "LSM303D", "MPU 6000"]


def test_the_list_is_in_part_number_order_whatever_the_spelling():
    """`imu_key`'s order, never the spelling's: the Cube Yellow's ArduPilot page names ICM20602, ICM20948 and 'ICM 20649'; by its part number
    the ICM20649 comes second, where its spelling (a space before the digits) would sort it first. A hyphen sorts before a digit in a
    spelling and nowhere in a part number (synthetic)."""
    yellow = visible(article("ardupilot.org", "common-thecubeyellow-overview_excerpt.html"))
    assert "InvenSense ICM20602 IMU,ICM20948 IMU/MAG" in yellow and "ICM 20649 integrated accelerometer / gyro" in yellow
    names = imus("ardupilot.org", "common-thecubeyellow-overview_excerpt.html")
    assert names == ["ICM20602", "ICM 20649", "ICM20948"] and sorted(names) == ["ICM 20649", "ICM20602", "ICM20948"]
    assert board_page_facts("<li>ICM-20689, ICM20602</li>")["imus"] == ["ICM20602", "ICM-20689"]


def test_a_plural_or_a_hyphenated_word_ends_a_part_number():
    """An English plural 's' is no suffix: 'dual MPU6000s' names the MPU6000, one entry beside 'MPU6000', never a sensor 'MPU6000s'. A
    lower-case letter is a suffix only as the 'p' the saved pages print ('ICM42688p'), so 'an MPU6000a' runs on and is no part number. A
    hyphen and a lower-case word end a name ('ICM-42688-P-based'); a hyphen and a capital or digit run it on ('ICM-42688-PC'). No saved page
    writes a plural or such a compound after a part number: synthetic one-line pages."""
    assert board_page_facts("<p>dual MPU6000s</p>")["imus"] == ["MPU6000"]
    assert board_page_facts("<p>two ICM42688s for redundancy</p>")["imus"] == ["ICM42688"]
    assert board_page_facts("<p>two BMI088s and an ICM20602</p>")["imus"] == ["BMI088", "ICM20602"]
    assert board_page_facts("<p>an MPU6000</p><p>dual MPU6000s on SPI</p>")["imus"] == ["MPU6000"]
    assert board_page_facts("<p>IIM-42652s</p>")["imus"] == ["IIM-42652"] and board_page_facts("<p>two ICM-42688-Ps</p>")["imus"] == ["ICM-42688-P"]
    for page, name in (("<p>ICM-42688-based IMU</p>", "ICM-42688"), ("<p>MPU6000-powered</p>", "MPU6000"), ("<p>BMI088-equipped</p>", "BMI088"),
                       ("<p>LSM6DSO-based</p>", "LSM6DSO"), ("<p>ICM-42688-P-based</p>", "ICM-42688-P"), ("<p>ICM42688P-based</p>", "ICM42688P")):
        assert board_page_facts(page)["imus"] == [name], page
    for page, word in (("<p>an MPU6000a</p>", "MPU6000a"), ("<li>Gyro: ICM-42688-PC</li>", "ICM-42688-PC"), ("<li>Gyro: ICM42688P2</li>", "ICM42688P2")):
        facts = board_page_facts(page)
        assert "imus" not in facts and facts["imus_unread"].startswith(f"'{word}' is in no part number's shape"), page


def test_a_word_that_is_no_part_number_is_never_read_as_one():
    """ArduPilot's Erle-Brain page prints '3 IMUs (LSM9D, MPU9250, MPU6000)'. 'LSM9D' is in no LSM shape the saved pages print (LSM6DS...,
    LSM9DS..., LSM303...), so it is not read, and the other two are not filed as the board's list, which would leave a sensor out: the
    reason names the word. The Cube Black's 'ICM2076xx', a family written with wildcards, is never cut down to a part number. A misprint of
    a family's letters ('IMC42688', ArduPilot's Mamba F405 Mini page) is no IMU word. ArduPilot's index writes a board name 'Foxeer H743
    MPU600', three digits where an MPU part number has four: nothing is read."""
    erle = article("ardupilot.org", "common-erle-brain-linux-autopilot_excerpt.html")
    assert "3 IMUs (LSM9D, MPU9250, MPU6000)" in visible(erle)
    facts = board_page_facts(erle)
    assert "imus" not in facts
    assert facts["imus_unread"] == "'LSM9D' is in no part number's shape, so the list would leave a sensor out ('3 IMUs (LSM9D, MPU9250, MPU6000)')"
    assert board_page_facts("<li>LSM9DS1 9DOF IMU</li>")["imus"] == ["LSM9DS1"]  # ArduPilot's Navio2 page: the LSM9DS shape
    cube = article("ardupilot.org", "common-thecube-overview_excerpt.html")
    assert "ST Micro L3GD20+LSM303D or InvenSense ICM2076xx as backup IMU" in visible(cube) and "imus" not in board_page_facts(cube)
    assert board_page_facts("<li>Gyro: InvenSense ICM2076xx</li>")["imus_unread"].startswith("'ICM2076xx' is in no part number's shape")
    assert board_page_facts("<li>Gyro: IMC42688</li>") == {}
    index = (FX / "ardupilot.org" / "common-autopilots_excerpt.html").read_text(encoding="utf-8")
    assert ">Foxeer H743 MPU600</a>" in index and "imus" not in board_page_facts(index)


def test_two_spellings_of_one_sensor_are_one_entry_in_the_first_spelling():
    """Upper case with hyphens and spaces dropped is the form every spelling of one part number shares; the first spelling on the page is
    kept. A letter suffix is part of the number, so 'ICM-42688' and 'ICM-42688-P' stay two entries. A count names no further sensor.
    Synthetic one-line pages."""
    assert imu_key("ICM-42688-P") == imu_key("ICM-42688P") == imu_key("ICM42688p") == "ICM42688P" and imu_key("ICM-42688") == "ICM42688"
    assert imu_key("ICM 20649") == imu_key("ICM-20649") == "ICM20649"
    assert board_page_facts("<p>Accel/Gyro: ICM-45686</p><p>the ICM45686 IMU</p>")["imus"] == ["ICM-45686"]
    assert board_page_facts("<p>the ICM45686 IMU</p><p>Accel/Gyro: ICM-45686</p>")["imus"] == ["ICM45686"]
    assert board_page_facts("<p>ICM-42688 IMU</p><p>Accel/Gyro: ICM-42688-P</p>")["imus"] == ["ICM-42688", "ICM-42688-P"]
    assert board_page_facts("<li>Gyro: ICM-42688-P (SPI1), BMI088+MPU6000*2</li>")["imus"] == ["BMI088", "ICM-42688-P", "MPU6000"]


def test_a_page_that_names_alternatives_or_versions_gives_no_imu_list():
    """A sentence with an IMU word that names an alternative or a version lists no one board's sensors, so the page files no list and
    `imus_unread` gives the reason and the sentence: 'or' (PX4's Durandal: 'Accel/Gyro: BMI088 or ICM20602' beside 'Accel/Gyro: ICM-20689';
    ArduPilot's Cube Black: 'and/or'), a version mark (ArduPilot's Foxeer F745 AIO: 'BMI-270 IMU on V2, ICM-42688 on V3, MPU6000 on V4') and
    a slash, which joins alternatives as well as two parts on the board (ArduPilot's DAKEFPV F405: 'ICM42688/LSM6DSV/BMI270'). Only a sentence
    with an IMU word counts: the 'or' of PX4's warning 'PX4 does not manufacture this (or any) autopilot', on every PX4 board page, and of a
    sentence after the one naming the sensor, and the version marks of a baro's bullet, leave a list read."""
    durandal = article("docs.px4.io", "durandal_excerpt.html")
    assert "Accel/Gyro: ICM-20689 Accel/Gyro: BMI088 or ICM20602" in visible(durandal)
    facts = board_page_facts(durandal)
    assert "imus" not in facts and facts["imus_unread"] == "'or' names alternatives, not one board's sensors ('Accel/Gyro: BMI088 or ICM20602')"
    cube = board_page_facts(article("ardupilot.org", "common-thecube-overview_excerpt.html"))
    assert "imus" not in cube and cube["imus_unread"] == ("'or' names alternatives, not one board's sensors ('InvenSense MPU9250, ICM20948 and/or "
                                                         "ICM20648 as first and third IMU (accel and gyro)')")
    foxeer = article("ardupilot.org", "common-foxeerf745aio_excerpt.html")
    assert "(Accelerometer/Gyro) BMI-270 IMU on V2, ICM-42688 on V3, MPU6000 on V4" in visible(foxeer)
    facts = board_page_facts(foxeer)
    assert "imus" not in facts and facts["imus_unread"].startswith("'V2' names a version, not one board's sensors")
    dake = article("ardupilot.org", "common-dakefpvf405_excerpt.html")
    assert "IMU - ICM42688/LSM6DSV/BMI270" in visible(dake)
    facts = board_page_facts(dake)
    assert "imus" not in facts and facts["imus_unread"].startswith("the slash in 'ICM42688/LSM6DSV' can join alternatives as well as two parts on the board")
    assert "imus" not in board_page_facts("<li>Gyro: ICM-42688-P/BMI088</li>")  # synthetic: the slash between two sensors, whatever their spelling
    # the other marks, each a sentence quoted from the saved page named beside it
    for sentence, why in (("Accel/Gyro: ICM-42688-P*2(Version1), BMI270*2(Version2)", "'Version1' names a version"),  # PX4 X-MAV AP-H743R1
                          ("Two of either ICM-42688-P / ICM-45686 / ICM-56686 / LSM6DSK320X in any combination (one vibration isolated)",
                           "'either' names alternatives"),  # ArduPilot Accton Godwit GA1
                          ("ICM-42688P or BMI270 IMU, depending on board variant", "'or' names alternatives"),  # ArduPilot CoreWing F405 Wing V2
                          ("ICM20602 IMU on STD version, MPU6000 on CTR version", "'version' names a version"),  # ArduPilot Matek F405
                          ("V3:BMI270 IMU, V4:ICM42688 (Gyro and Accelerometers)", "'V3' names a version")):  # ArduPilot SpeedyBee F4 V3
        facts = board_page_facts(f"<li>{sentence}</li>")
        assert "imus" not in facts and facts["imus_unread"].startswith(why) and sentence[:60] in facts["imus_unread"], sentence
    flycore = article("docs.px4.io", "amovlab_flycore_excerpt.html")
    assert "PX4 does not manufacture this (or any) autopilot." in visible(flycore) and board_page_facts(flycore)["imus"] == ["BMI088", "ICM-42688P"]
    foxeer_h7 = ("<p>The FoxeerH7 MPU6000 supports using its internal OSD using OSD_TYPE 1 (MAX7456 driver). External OSD support such as DJI or "
                 "DisplayPort is supported using UART7 or any other free UART. See MSP OSD for more info.</p>")  # ArduPilot Foxeer H743 V1
    assert board_page_facts(foxeer_h7)["imus"] == ["MPU6000"]
    air = ("<p>Air+ Sensors * IMU1: ICM45686 (With vibration isolation) * IMU2- ICM45686 (No vibration isolation) * IMU constant temperature "
           "heating (1W heating power) * Baros: 2 x ICP20100 (V1) * V2: SPL06 and BMP581 baros * Magnetometer: IST8310 magnetometer</p>")  # ArduPilot ZeroOne X6 Air
    assert board_page_facts(air)["imus"] == ["ICM45686"]
    assert board_page_facts("<li>ICM42688 IMU, BEC 5 V 2 A</li>")["imus"] == ["ICM42688"]  # synthetic: a voltage beside a figure is no version mark


def test_every_version_word_the_reader_names_leaves_the_list_unread():
    """Each version mark `_IMU_VERSION` names, beside an IMU word, leaves the list unread with the mark and the sentence as the reason: the
    words version, variant, revision and rev, alone or plural ('Rev B'), rev written against a digit ('Rev2') and a v with a dot before a
    digit ('v.2'). The marks the saved pages print beside a sensor and no 'or' ('V2', 'V3', 'Version1', 'version') are pinned above; these
    appear on no saved page: synthetic one-line pages."""
    for sentence, mark in (("BMI270 IMU (Rev B)", "Rev"), ("MPU6000 on early revs", "revs"), ("BMI270 IMU on Rev2 boards", "Rev2"),
                           ("ICM42688P IMU from hardware revision 3", "revision"), ("MPU6000 on early revisions", "revisions"),
                           ("ICM42688P IMU on the HD variant", "variant"), ("ICM42688P IMU, BMI270 on the HD variants", "variants"),
                           ("ICM20602 IMU on later versions", "versions"), ("ICM42688P IMU on board v.2", "v.2")):
        facts = board_page_facts(f"<li>{sentence}</li>")
        assert "imus" not in facts and facts["imus_unread"] == f"'{mark}' names a version, not one board's sensors ('{sentence}')", sentence


def test_a_slash_joins_two_sensors_across_a_makers_name():
    """Up to two capitalised words between the slash and the second sensor, a maker's name, still join the two: 'ICM42688P / Bosch BMI270'
    and 'BMI088 / TDK InvenSense ICM-42688-P' leave the list unread as 'ICM42688/LSM6DSV/BMI270' does above; so does a second sensor written
    as its digits alone, with or without its suffix ('MPU6000/6500', 'ICM42605/42688P'), which no name read would give. No saved page prints
    a maker's name or bare digits there: synthetic one-line pages."""
    for sentence, joined in (("Gyro: ICM42688P / Bosch BMI270", "ICM42688P / Bosch BMI270"),
                             ("IMU: BMI088 / TDK InvenSense ICM-42688-P", "BMI088 / TDK InvenSense ICM-42688-P"),
                             ("Gyro: MPU6000/6500 (SPI1)", "MPU6000/6500"), ("IMU: ICM-20602 / 20689", "ICM-20602 / 20689"),
                             ("IMU: ICM42605/42688P", "ICM42605/42688P")):
        facts = board_page_facts(f"<li>{sentence}</li>")
        assert "imus" not in facts and facts["imus_unread"] == (f"the slash in '{joined}' can join alternatives as well as two parts on the board "
                                                                f"('{sentence}')"), sentence


def test_a_count_written_against_a_part_number_names_no_further_sensor():
    """A count names no further sensor, with or without a space after it: '2xICM42688' and '2XICM-42688-P' are read whole and once, as the
    JFB-110's '2x TDK InvenSense IIM-42652' is above, so the count never leaves the list a sensor short; a word that runs on after such a
    count ('2xICM2076xx') is no part number and leaves the list unread. After any other letter, a digit or an underscore a family's letters
    are inside another word: a firmware define a page quotes ('USE_GYRO_SPI_ICM42688P') names a driver, not a fitted sensor, and the list
    is the prose's. No saved page writes a count against a name or quotes such a define: synthetic one-line pages."""
    assert board_page_facts("<li>Gyro: 2xICM42688, BMI270</li>")["imus"] == ["BMI270", "ICM42688"]
    assert board_page_facts("<li>IMU: 2XICM-42688-P (SPI1, SPI4), 1xBMI088</li>")["imus"] == ["BMI088", "ICM-42688-P"]
    facts = board_page_facts("<li>Gyro: 2xICM2076xx, BMI270</li>")
    assert "imus" not in facts and facts["imus_unread"].startswith("'ICM2076xx' is in no part number's shape")
    assert board_page_facts("<li>Gyro: BMI270</li><li>Target: USE_GYRO_SPI_ICM42688P</li>")["imus"] == ["BMI270"]


def test_a_letter_written_apart_after_the_digits_leaves_the_list_unread():
    """A capital or a 'p' after a space can be the part number's suffix written apart ('ICM 42688 P'): the name read would lose it, so the
    list stays unread and the reason quotes the name and the letter. A lower-case 'x' there is a count: ArduPilot's TBS Lucid H7 Wing page
    prints 'Gyro: ICM42688 x 2 (SPI1 &amp; SPI4)', which gives the ICM42688; a word after the space is no suffix ('ICM42688 IMU' above).
    No saved page writes a suffix apart: the first three one-line pages are synthetic."""
    for sentence, name in (("ICM 42688 P sensor", "ICM 42688 P"), ("Gyro: ICM42688 P, BMI270", "ICM42688 P"), ("Gyro: ICM42688 p (SPI1)", "ICM42688 p")):
        facts = board_page_facts(f"<li>{sentence}</li>")
        assert "imus" not in facts and facts["imus_unread"] == (f"the letter after the space in '{name}' can be the part number's suffix, so the list would "
                                                                f"cut the name short ('{sentence}')"), sentence
    assert board_page_facts("<li>Gyro: ICM42688 x 2 (SPI1 &amp; SPI4)</li>")["imus"] == ["ICM42688"]  # ArduPilot TBS Lucid H7 Wing


def test_every_sensor_a_saved_betaflight_target_names_is_one_part_number_on_a_board_page():
    """The DARWINF4SX1280HD header (2026-11-09) is the one saved Betaflight target that names an LSM6DSO. Each of the seven sensors its
    USE_GYRO, USE_ACC and USE_ACCGYRO defines name, written on a page as a board page lists its sensors (synthetic), is read whole."""
    header = (FX / "raw.githubusercontent.com" / "DARWINF4SX1280HD_config.h").read_text(encoding="utf-8")
    assert "#define USE_ACCGYRO_LSM6DSO\n" in header and "#define GYRO_1_CS_PIN        PA4\n" in header
    names = sorted(set(re.findall(r"^#define USE_(?:GYRO|ACC|ACCGYRO)(?:_SPI|_I2C)?_([A-Z0-9]+)$", header, re.M)))
    assert names == ["BMI270", "ICM20689", "ICM42605", "ICM42688P", "LSM6DSO", "MPU6000", "MPU6500"]
    page = "<ul>" + "".join(f"<li>Accel/Gyro: {n} (SPI)</li>" for n in names) + "</ul>"
    assert board_page_facts(page)["imus"] == names


def per_product(labels: str) -> str:
    return f"the page lists its sensors per product ({labels}), not one board's sensors"


def test_a_page_that_lists_its_sensors_per_product_gives_no_imu_list():
    """A page that lists each product's sensors under a label naming the product names more than one board's sensors, so it files no list and
    `imus_unread` names the labels; sensors under two such labels, or under one and under none (a base board's, the main board's), are not
    one board's. The labels stand in every shape the saved pages print: a statement's opening label (ArduPilot's Cube Orange: 'CubeOrange:'
    and 'CubeOrange+:' after the base board's 'ICM 20649'; PX4's ARK V6X: 'ARKV6X:' and 'ARKV6X Extended Range:'), a definition term over its
    list (ArduPilot's ZeroOne X6: 'X6' and 'X6 Pro', the second with a full-width colon), a list item's lead over its nested list (PX4's
    Agam v6X-RT: 'Sensor Set 1:' and 'Sensor Set 3:'), a label after a slash (ArduPilot's MicoAir405v2: '/ Mini:') and a table's column
    headers, rows and columns counted with their spans (ArduPilot's CUAV X7 family: one column per product beside the first column's
    'Sensors' cell across five rows)."""
    pages = (("ardupilot.org", "common-thecubeorange-overview_excerpt.html",
              ("ICM 20649 integrated accelerometer / gyro, MS5611 barometer on base board CubeOrange: - InvenSense ICM20602 IMU,ICM20948 IMU/MAG",
               "CubeOrange+: - Invensense ICM42688 IMU, ICM20948 IMU/MAG"), "'CubeOrange', 'CubeOrange+', and under no product label"),
             ("docs.px4.io", "ark_v6x_excerpt.html",
              ("ARKV6X: 2× InvenSense ICM-42688-P (SPI2, SPI3), InvenSense IIM-42652 (industrial, SPI1) ARKV6X Extended Range: 3× InvenSense IIM-42653",
               "It regulates on the temperature of the IIM-42652 (IIM-42653 on the Extended Range)."), "'ARKV6X', 'ARKV6X Extended Range', and under no product label"),
             ("ardupilot.org", "common-zeroonex6_excerpt.html",
              ("X6 : IMU1-ICM45686(With vibration isolation) IMU2-BMI088(With vibration isolation) IMU3-ICM45686(No vibration isolation) X6 Pro ： IMU1-IIM42653",),
              "'X6', 'X6 Pro'"),
             ("docs.px4.io", "agam_v6xrt_excerpt.html",
              ("Sensor Set 1: 2x InvenSense ICM-42688-P IMU Bosch BMI088 IMU", "Sensor Set 3: 2x TDK InvenSense ICM-45686 IMU Bosch BMI088 IMU"),
              "'Sensor Set 1', 'Sensor Set 3'"),
             ("ardupilot.org", "common-MicoAir405v2_excerpt.html", ("BMI088 IMU (accel and gyro)/ Mini: BMI270 IMU",), "'Mini', and under no product label"),
             ("ardupilot.org", "common-cuav-x7-family-overview_excerpt.html",
              (("CUAV X7 CUAV X7 Plus CUAV X7 Pro CUAV X7 Plus Pro Processor STM32H743 Sensors BMI088 ICM42688-P ADIS16470 ADIS16470 ICM20689 ICM20689 "
                "BMI088 ICM42688-P ICM20649 ICM20689 ICM20649 ICM20689"),), "'CUAV X7', 'CUAV X7 Plus', 'CUAV X7 Pro', 'CUAV X7 Plus Pro'"))
    for host, name, printed, labels in pages:
        body = article(host, name)
        assert all(p in visible(body) for p in printed), name
        facts = board_page_facts(body)
        assert "imus" not in facts and facts["imus_unread"] == per_product(labels), name
    assert '<td rowspan="5"><p>Sensors</p></td>' in article("ardupilot.org", "common-cuav-x7-family-overview_excerpt.html")


# labels the saved board pages print over a sensor in a name's shape, each a sensor's role, a count, a bus or a part of the board, never a
# product, with the page that prints it
ROLE_LABELS = ("2 IMUs",  # ArduPilot CUAV 7-Nano: '2 IMUs: IIM42652 and BMI088'
               "Accel/Gyro",  # PX4 CORVON 743v1: 'Accel/Gyro: Bosch BMI088, BMI270'
               "Accel/Gyro 1",  # PX4 CORVON 743v2: 'Accel/Gyro 1: TDK InvenSense ICM-42688P (SPI3)'
               "Accel/Gyro/Mag",  # PX4 ThePeach K1: 'Accel/Gyro/Mag: MPU-9250'
               "Accelerometer",  # PX4 Cube Orange: 'Accelerometer: (3) ICM20948, ICM20649, ICM20602'
               "Accelerometer/Gryo",  # ArduPilot Mamba F405 Mini, the page's spelling
               "Accelerometer/Gyroscope",  # PX4 CUAV Nora: 'Accelerometer/Gyroscope: ICM-20689'
               "Gyro/Accelerometers",  # ArduPilot MakeFlyEasy PixPilot-C3: 'Gyro/Accelerometers: two ICM42688-P(SPI)'
               "Compass",  # PX4 Cube Orange: 'Compass: (1) ICM20948'
               "Dual IMUs",  # ArduPilot VUAV TinyV7: 'Dual IMUs: ICM45686 and BMI088'
               "Gyro1",  # ArduPilot SkySakura H743: 'Gyro1: ICM42688'
               "Heater",  # PX4 ARK V6X-RT: 'Heater: closed loop on the ICM-45686 die temperature'
               "IMU",  # PX4 AEDROX H7: 'IMU: ICM-42688-P'
               "IMU (Dual)",  # PX4 CORVON 743v2: 'IMU (Dual): TDK InvenSense ICM-42688P (primary) + Bosch BMI088 accel/gyro (secondary)'
               "IMU1",  # ArduPilot ZeroOne X6 Air: 'IMU1: ICM45686 (With vibration isolation)'
               "IMUs",  # ArduPilot ZeroOne X6, a definition term
               "MPU",  # ArduPilot OBAL: 'MPU: ( MPU 9250 )'
               "On-board Sensors",  # PX4 CORVON 743v2, a list item's lead
               "Onboard Sensors",  # PX4 CUAV X25-EVO, a list item's lead
               "SPI1",  # PX4 AMOVLAB FlyCore: 'SPI1 : BMI088 IMU and MS5611 barometer'
               "Sensors",  # PX4 Cube Yellow: 'Sensors: (all connected via SPI)', a list item's lead
               "Three IMUs",  # ArduPilot MUPilot: 'Three IMUs: ICM20689, MPU6000 and BMI055'
               "Two IMUs")  # ArduPilot Holybro PH4 Mini: 'Two IMUs: ICM20689 and BMI055'


def test_a_label_of_a_sensors_role_or_of_a_part_of_the_board_names_no_product():
    """A label names a product only when it is a name, every word starting with a capital or a digit, with a word that names no sensor's
    role, count, bus or part of the board. PX4's CORVON 743v2 page opens a sentence with a clause before a colon, prose and no name, and lists
    the sensors under 'On-board Sensors' as 'IMU (Dual)', 'Accel/Gyro 1' and 'Accel/Gyro 2': one board's list. The AMOVLAB FlyCore lists its
    sensors under 'SPI buses: 3', 'SPI1 :' and 'SPI2 :', and under 'Onboard sensors:'; the Cube Yellow and the mRo Pixhawk keep their lists
    too. On the ARK V6X-RT page the words before the colon of 'The IIM-20670 is started last deliberately: ...' hold an IMU word, so they are
    no label and the page keeps its list. Each label a saved page prints over a sensor, on a one-line page beside a sensor under no label,
    names no product."""
    corvon = article("docs.px4.io", "corvon_743v2_excerpt.html")
    assert ("It builds on the CORVON 743v1 platform with significantly upgraded sensor and connectivity options: dual high-grade IMUs (ICM-42688P + BMI088)"
            in visible(corvon))
    assert "IMU (Dual): TDK InvenSense ICM-42688P (primary) + Bosch BMI088 accel/gyro (secondary)" in visible(corvon)
    assert "On-board Sensors: Accel/Gyro 1: TDK InvenSense ICM-42688P (SPI3) Accel/Gyro 2: Bosch BMI088 (SPI3)" in visible(corvon)
    assert board_page_facts(corvon)["imus"] == ["BMI088", "ICM-42688P"]
    flycore = visible(article("docs.px4.io", "amovlab_flycore_excerpt.html"))
    assert "SPI buses: 3 SPI1 : BMI088 IMU and MS5611 barometer SPI2 : ICM-42688P IMU" in flycore and "Onboard sensors: BMI088, ICM-42688P, and MS5611." in flycore
    assert imus("docs.px4.io", "amovlab_flycore_excerpt.html") == ["BMI088", "ICM-42688P"]
    assert imus("ardupilot.org", "common-thecubeyellow-overview_excerpt.html") == ["ICM20602", "ICM 20649", "ICM20948"]
    assert imus("docs.px4.io", "mro_pixhawk_excerpt.html") == ["L3GD20", "LSM303D", "MPU 6000"]
    ark = article("docs.px4.io", "ark_v6xrt_excerpt.html")
    assert "The IIM-20670 is started last deliberately: its on-chip gyro low-pass" in visible(ark) and board_page_facts(ark)["imus"] == ["ICM-45686", "IIM-20670", "LSM6DSV80X"]
    for label in ROLE_LABELS:
        assert board_page_facts(f"<li>{label}: ICM42688P</li><li>BMI088 IMU</li>")["imus"] == ["BMI088", "ICM42688P"], label


def test_a_label_stands_over_its_own_element_only():
    """How far a label reaches, on synthetic one-line pages: a list item's lead over the lists nested in it, never the next item; a definition
    term over its definition; a full-width colon closes a label as a colon does, after a slash too; a word in brackets is a word of the
    label ('X7 (Pro)'); every sensor under one label is one product's list. A table's header row names its columns: the rows of its thead,
    or a first row of th cells; a table with no header row is key and value, its first row data; a cell across several columns is the same
    for each and under none; a table nested in a cell has its own columns, and a caption is a statement of the table. A doubt in a statement
    is given before the labels. Comments, scripts and styles are no page text, and two inline elements side by side are two words."""
    mini = "'Mini', and under no product label"
    assert board_page_facts("<ul><li>Mini:<ul><li>BMI270 IMU</li></ul></li><li>BMI088 IMU</li></ul>")["imus_unread"] == per_product(mini)
    assert board_page_facts("<dl><dt>Mini</dt><dd>BMI270 IMU</dd></dl><p>BMI088 IMU</p>")["imus_unread"] == per_product(mini)
    assert board_page_facts("<li>Mini：BMI270 IMU</li><li>BMI088 IMU</li>")["imus_unread"] == per_product(mini)
    assert board_page_facts("<li>BMI088 IMU / Mini：BMI270 IMU</li>")["imus_unread"] == per_product(mini)
    assert board_page_facts("<li>X7 (Pro): ADIS16470</li><li>BMI088 IMU</li>")["imus_unread"] == per_product("'X7 (Pro)', and under no product label")
    assert board_page_facts("<li>Features: ICM42688P, BMI270</li>")["imus"] == ["BMI270", "ICM42688P"]
    columns = per_product("'X7', 'X7 Pro'")
    assert board_page_facts("<table><tr><th>X7</th><th>X7 Pro</th></tr><tr><td>BMI088</td><td>ADIS16470</td></tr></table>")["imus_unread"] == columns
    assert board_page_facts("<table><thead><tr><td>X7</td><td>X7 Pro</td></tr></thead><tr><td>BMI088</td><td>ADIS16470</td></tr></table>")["imus_unread"] == columns
    key_value = "<table><tr><td>Processor</td><td>STM32H743</td></tr><tr><td>IMU</td><td>ICM42688P</td></tr></table><p>BMI088 IMU</p>"
    assert board_page_facts(key_value)["imus"] == ["BMI088", "ICM42688P"]
    shared = ('<table><thead><tr><th></th><th>X7</th><th>X7 Pro</th></tr></thead><tbody><tr><td>IMU</td><td colspan="2">ICM42688P</td></tr></tbody>'
              "</table><p>The ICM42688P is heated.</p>")
    assert board_page_facts(shared)["imus"] == ["ICM42688P"]
    nested = "<table><tr><td>Sensors</td><td><table><tr><th>X7</th><th>X7 Pro</th></tr><tr><td>BMI088</td><td>ADIS16470</td></tr></table></td></tr></table>"
    assert board_page_facts(nested)["imus_unread"] == columns
    assert board_page_facts("<table><caption>Gyro: ICM42688P</caption><tr><td>BMI088</td></tr></table>")["imus"] == ["BMI088", "ICM42688P"]
    doubt = board_page_facts("<li>CubeOrange: ICM20602 or ICM20948</li><li>CubeOrange+: ICM42688</li>")
    assert doubt["imus_unread"] == "'or' names alternatives, not one board's sensors ('CubeOrange: ICM20602 or ICM20948')"
    hidden = ("<li>Gyro: BMI088</li><!-- ICM42688P on the next revision --><script>var imu = 'ICM42688P';</script><style>.ICM42688P { color: red; }</style>")
    assert board_page_facts(hidden) == {"imus": ["BMI088"]}
    assert board_page_facts('<li><b>IMU</b><a href="#">ICM42688P</a></li>')["imus"] == ["ICM42688P"]
    assert board_page_facts('<li>IMU<a href="#">ICM42688P</a></li>')["imus"] == ["ICM42688P"]  # a space before an inline element
    assert board_page_facts('<li><a href="#">ICM42688P</a>IMU (SPI)</li>')["imus"] == ["ICM42688P"]  # and after it
    # th cells in a body row stand under their columns as td cells do; a caption is a block of the table; a header's spaces are one
    th_cells = "<table><thead><tr><th></th><th>X7</th><th>X7 Pro</th></tr></thead><tr><th>IMU</th><th>BMI088</th><th>ADIS16470</th></tr></table>"
    assert board_page_facts(th_cells)["imus_unread"] == columns
    assert board_page_facts("<table><caption>Mini:<ul><li>BMI270 IMU</li></ul></caption><tr><td>BMI088 IMU</td></tr></table>")["imus_unread"] == per_product(mini)
    spaced = "<table><thead><tr><th>X7\n   Pro</th><th>X7</th></tr></thead><tr><td>ADIS16470</td><td>BMI088</td></tr></table>"
    assert board_page_facts(spaced)["imus_unread"] == per_product("'X7 Pro', 'X7'")


def test_a_lead_written_as_its_own_paragraph_or_after_a_list_labels_what_follows():
    """Both hosts write a loose list's lead as its own paragraph: PX4's CORVON V5 page '<li><p><strong>On-board sensors:</strong></p><ul>',
    ArduPilot's CSKYF405 page '<li><p><strong>Sensors</strong></p>' (no colon, so no label). A paragraph that is a label alone stands over
    the next list or table of its block only; the block's own labels stand over what comes after, so on the saved CORVON V5 page the
    '<p>The GPS ports are:</p>' before its port list labels nothing in the next section. A lead written as text after a nested list stands
    over the blocks after it in place of the one before, and the item's text after its list stays under its lead. The saved Agam v6X-RT
    page with both its leads written as such paragraphs still lists two products; the other pages are synthetic."""
    agam = article("docs.px4.io", "agam_v6xrt_excerpt.html")
    assert agam.count("<li>Sensor Set 1: <ul>") == 1 and agam.count("<li>Sensor Set 3: <ul>") == 1
    loose = agam.replace("<li>Sensor Set 1: <ul>", "<li><p><strong>Sensor Set 1:</strong></p><ul>").replace("<li>Sensor Set 3: <ul>", "<li><p><strong>Sensor Set 3:</strong></p><ul>")
    assert board_page_facts(loose)["imus_unread"] == per_product("'Sensor Set 1', 'Sensor Set 3'")
    mini = per_product("'Mini', and under no product label")
    assert board_page_facts("<ul><li><p>Mini:</p><ul><li><p>BMI270 IMU</p></li></ul></li><li><p>BMI088 IMU</p></li></ul>")["imus_unread"] == mini
    for nested in ("<ol><li>BMI270 IMU</li></ol>", "<dl><dt>IMU</dt><dd>BMI270</dd></dl>", "<table><tr><td>BMI270 IMU</td></tr></table>"):
        assert board_page_facts(f"<ul><li><p>Mini:</p>{nested}</li><li>BMI088 IMU</li></ul>")["imus_unread"] == mini, nested
        assert board_page_facts(f"<ul><li>Mini:{nested}</li><li>BMI088 IMU</li></ul>")["imus_unread"] == mini, nested  # the lead as text
    two = per_product("'Mini', 'Pro'")
    assert board_page_facts("<ul><li>Mini:<ul><li>BMI270 IMU</li></ul>Pro:<ul><li>ADIS16470 IMU</li></ul></li></ul>")["imus_unread"] == two
    assert board_page_facts("<ul><li><p>Mini:</p><ul><li>BMI270 IMU</li></ul><p>Pro:</p><ul><li>ADIS16470 IMU</li></ul></li></ul>")["imus_unread"] == two
    # a later lead replaces the one before, never adds to it, and its own statement opens its section
    for page in ("<ul><li>Mini:<ul><li>BMI270 IMU</li></ul>Sensors:<ul><li>ADIS16470 IMU</li></ul></li></ul>",
                 "<ul><li><p>Mini:</p><ul><li>BMI270 IMU</li></ul><p>Sensors:</p><ul><li>ADIS16470 IMU</li></ul></li></ul>",
                 "<ul><li>Mini:<ul><li>BMI270 IMU</li></ul>IMU: ICM42688P<ul><li>on SPI1</li></ul></li></ul>"):
        assert board_page_facts(page)["imus_unread"] == mini, page
    assert board_page_facts("<ul><li><p>Mini：</p><ul><li>BMI270 IMU</li></ul></li><li>BMI088 IMU</li></ul>")["imus_unread"] == mini  # a full-width colon
    # a lead's own words are statements under no lead: only the one that opens with the label stands under it
    assert board_page_facts("<ul><li>Mini: BMI270 IMU. Also an ICM42688P.<ul><li>on SPI1</li></ul></li></ul>")["imus_unread"] == mini
    # a paragraph lead stands over the next list or table only, never the blocks after it (synthetic, and PX4's CORVON V5 page)
    flat = "<div><p>X7 Pro:</p><ul><li>ADIS16470</li></ul><h2>Base board</h2><ul><li>IMU: BMI088</li></ul></div>"
    assert board_page_facts(flat)["imus_unread"] == per_product("'X7 Pro', and under no product label")
    v5 = article("docs.px4.io", "corvon_v5_excerpt.html")
    assert "<p>The GPS ports are:</p><ul>" in v5 and "supports up to 8 FMU PWM outputs (<code>MAIN</code>)" in v5
    said = dict(_statements(v5))
    assert said["This flight controller supports up to 8 FMU PWM outputs ( MAIN )."] == () and said["Accel/Gyro: ICM-20689"] == ("On-board sensors",)
    # the list or table right after the lead only: text or any other block between ends it. PX4's Durandal page writes '<p>To build PX4 for
    # this target:</p>', a code block and the heading 'Serial Port Mapping' before its port table, which stands under its column header only
    durandal = article("docs.px4.io", "durandal_excerpt.html")
    assert '<p>To <a href="./../dev_setup/building_px4">build PX4</a> for this target:</p><div class="language-sh' in durandal
    assert '</code></pre></div><h2 id="serial-port-mapping"' in durandal
    assert dict(_statements(durandal))["UART4"] == ("UART",)
    wiring = "<div><p>Wiring:</p><p>See the diagram.</p><h2>Specifications</h2><ul><li>IMU: ICM42688P</li></ul><p>The BMI270 is the second IMU.</p></div>"
    assert board_page_facts(wiring)["imus"] == ["BMI270", "ICM42688P"]
    assert board_page_facts("<ul><li><p>Mini:</p>see below<ul><li>BMI270 IMU</li></ul></li><li>BMI088 IMU</li></ul>")["imus"] == ["BMI088", "BMI270"]
    assert board_page_facts("<ul><li><p>Mini:</p>\n<ul><li>BMI270 IMU</li></ul></li><li>BMI088 IMU</li></ul>")["imus_unread"] == mini  # a line break is no text
    assert board_page_facts("<ul><li><p>Mini:</p><ul><li>BMI270 IMU</li></ul><ul><li>BMI088 IMU</li></ul></li></ul>")["imus_unread"] == mini  # the first list only
    # a paragraph lead inside an item's text lead stands under it; a text lead after a paragraph lead is the next list's lead (synthetic)
    assert board_page_facts("<ul><li>Mini:<p>Gyro:</p><ul><li>BMI270 IMU</li></ul></li><li>BMI088 IMU</li></ul>")["imus_unread"] == mini
    pro = board_page_facts("<ul><li><p>Mini:</p>Pro:<ul><li>ADIS16470 IMU</li></ul></li><li>BMI088 IMU</li></ul>")
    assert pro["imus_unread"] == per_product("'Pro', and under no product label")
    # a paragraph lead needs a list or a table after it, to be a label alone, and no IMU word in it; a div is no lead
    assert board_page_facts("<ul><li><p>Mini:</p><p>BMI270 IMU</p></li><li>BMI088 IMU</li></ul>")["imus"] == ["BMI088", "BMI270"]
    assert board_page_facts("<ul><li><div>Mini:</div><ul><li>BMI270 IMU</li></ul></li><li>BMI088 IMU</li></ul>")["imus"] == ["BMI088", "BMI270"]
    assert board_page_facts("<ul><li><ul><li>BMI270 IMU</li></ul><p>Mini:</p>ICM42688P IMU</li></ul>")["imus"] == ["BMI270", "ICM42688P"]
    assert board_page_facts("<ul><li><p>Mini: the small one</p><ul><li>BMI270 IMU</li></ul></li><li>BMI088 IMU</li></ul>")["imus"] == ["BMI088", "BMI270"]
    assert board_page_facts("<ul><li><p>Mini BMI270:</p><ul><li>BMI270 IMU</li></ul></li><li>BMI088 IMU</li></ul>")["imus"] == ["BMI088", "BMI270"]
    assert board_page_facts("<ul><li>Mini:<ul><li>BMI270 IMU</li></ul>and ICM42688P</li></ul>")["imus"] == ["BMI270", "ICM42688P"]
    assert board_page_facts("<ul><li>Mini:<ul><li>BMI270 IMU</li></ul>and ICM42688P<ul><li>on SPI1</li></ul></li></ul>")["imus"] == ["BMI270", "ICM42688P"]


def test_a_slashed_pair_the_statement_counts_as_two_is_the_boards_two_sensors():
    """A slash between two sensors can join alternatives, unless the statement names exactly two and counts the pair as two, a count word
    ('dual', 'two', 'both', '2x') right before the pair, before the IMU noun the pair follows (up to two words between) or after the pair
    with its noun: then the slash joins the two the board carries. PX4's CORVON 743v1 page writes 'dual high-performance IMUs (BMI088/BMI270)'
    beside 'IMU: Bosch BMI088, BMI270 (Dual IMU redundancy)'; ArduPilot's MicoAir743 page 'BMI088/BMI270 dual IMUs' (saved pages of
    2026-11-07). Three names after one count word stay a doubt: ArduPilot's DAKEFPV H743 Pro page writes 'IMU - Dual ICM42688/LSM6DSV/BMI270'.
    A count word elsewhere in the statement counts something else, and 'two of' some of several. The other phrasings on synthetic one-line pages."""
    corvon = article("docs.px4.io", "corvon_743v1_excerpt.html")
    assert "dual high-performance IMUs (BMI088/BMI270)" in visible(corvon) and "IMU: Bosch BMI088, BMI270 (Dual IMU redundancy)" in visible(corvon)
    assert board_page_facts(corvon)["imus"] == ["BMI088", "BMI270"]
    mico = article("ardupilot.org", "common-MicoAir743_excerpt.html")
    assert "<li><p>BMI088/BMI270 dual IMUs</p></li>" in mico and board_page_facts(mico)["imus"] == ["BMI088", "BMI270"]
    for sentence in ("Two IMUs (BMI088/BMI270)", "Both BMI088/BMI270 on SPI1", "IMU: 2x ICM42688P/BMI270", "IMU: 2 x ICM42688P/BMI270", "IMU: 2xICM42688P/BMI270", "Dual BMI088/BMI270",
                     "Two IMUs: BMI088/BMI270", "dual IMU BMI088/BMI270", "dual gyros (BMI088/BMI270)", "two gyroscopes (BMI088/BMI270)",
                     "dual accelerometers (BMI088/BMI270)", "two sensors (BMI088/BMI270)", "two high-grade redundant IMUs (BMI088/BMI270)",
                     "(BMI088/BMI270) dual IMUs", "BMI088/BMI270 dual redundant gyros", "BMI088/BMI270 Dual IMUs"):
        assert board_page_facts(f"<li>{sentence}</li>")["imus"] == (["BMI270", "ICM42688P"] if "ICM" in sentence else ["BMI088", "BMI270"]), sentence
    facts = board_page_facts("<li>IMU - Dual ICM42688/LSM6DSV/BMI270</li>")  # ArduPilot DAKEFPV H743 Pro
    assert "imus" not in facts and facts["imus_unread"].startswith("the slash in 'ICM42688/LSM6DSV' can join alternatives")
    for sentence, pair in (("Two of ICM-42688-P / ICM-45686 in any combination", "ICM-42688-P / ICM-45686"), ("two of the IMUs (BMI088/BMI270)", "BMI088/BMI270"),
                           ("Dual-band GPS, IMU ICM42688P/BMI270", "ICM42688P/BMI270"), ("two very high grade IMUs (BMI088/BMI270)", "BMI088/BMI270"),
                           ("BMI088/BMI270, dual IMUs", "BMI088/BMI270"), ("dual IMUs - BMI088/BMI270", "BMI088/BMI270"),
                           ("individual BMI088/BMI270", "BMI088/BMI270"), ("BMI088/BMI270 two sensorless estimators", "BMI088/BMI270")):
        facts = board_page_facts(f"<li>{sentence}</li>")
        assert "imus" not in facts and facts["imus_unread"] == f"the slash in '{pair}' can join alternatives as well as two parts on the board ('{sentence}')", sentence
    # the pair test counts names, not IMU words: a word in no part number's shape beside a counted pair is its own doubt
    assert board_page_facts("<li>Dual BMI088/BMI270 beside an ICM2076xx</li>")["imus_unread"].startswith("'ICM2076xx' is in no part number's shape")


def test_a_label_that_names_versions_or_alternatives_keeps_its_names_unread():
    """The words of a version or of alternatives in a label over a statement with an IMU name (a list item's lead, a definition term, a
    column's header) keep the names from being one board's, as in the statement itself; the reason quotes the label. A statement's own
    doubt is given first and a page's per-product reason before a label's (PX4's Agam v6X-RT page, whose outer lead names 'variants', keeps
    its products, above); a label over no IMU name is no doubt. Synthetic one-line pages."""
    version = "'version' names a version, not one board's sensors ('Standard version')"
    for page in ("<ul><li>Standard version:<ul><li>Gyro: ICM42688P</li></ul></li><li>Pro version:<ul><li>Gyro: ADIS16470</li></ul></li></ul>",
                 "<dl><dt>Standard version</dt><dd>Gyro: ICM42688P</dd><dt>Pro version</dt><dd>Gyro: ADIS16470</dd></dl>",
                 "<table><thead><tr><th>Standard version</th><th>Pro version</th></tr></thead><tr><td>ICM42688P</td><td>ADIS16470</td></tr></table>"):
        facts = board_page_facts(page)
        assert "imus" not in facts and facts["imus_unread"] == version, page
    either = board_page_facts("<ul><li>Gyro, one or the other:<ul><li>ICM42688P</li><li>BMI270</li></ul></li></ul>")
    assert either["imus_unread"] == "'or' names alternatives, not one board's sensors ('Gyro, one or the other')"
    first = board_page_facts("<ul><li>Pro version:<ul><li>Gyro: ICM42688P or BMI270</li></ul></li></ul>")
    assert first["imus_unread"] == "'or' names alternatives, not one board's sensors ('Gyro: ICM42688P or BMI270')"
    assert board_page_facts("<ul><li>Pro version:<ul><li>OSD: AT7456E</li></ul></li><li>Gyro: ICM42688P</li></ul>")["imus"] == ["ICM42688P"]
    assert board_page_facts(article("docs.px4.io", "agam_v6xrt_excerpt.html"))["imus_unread"] == per_product("'Sensor Set 1', 'Sensor Set 3'")
    # every label over the statement counts, the outermost as much as the innermost, and the reason quotes a long label's first 160 characters
    pro = "'version' names a version, not one board's sensors ('Pro version')"
    assert board_page_facts("<ul><li>Pro version:<ul><li>Sensors:<ul><li>Gyro: ICM42688P</li></ul></li></ul></li></ul>")["imus_unread"] == pro
    assert board_page_facts("<ul><li>Sensors:<ul><li>Pro version:<ul><li>Gyro: ICM42688P</li></ul></li></ul></li></ul>")["imus_unread"] == pro
    long = "Pro version of the board, " + "with a long remark on the mounting of the sensor board " * 3
    assert len(long.strip()) > 160
    facts = board_page_facts(f"<ul><li>{long}:<ul><li>Gyro: ICM42688P</li></ul></li></ul>")
    assert facts["imus_unread"] == f"'version' names a version, not one board's sensors ('{long.strip()[:160]}')"


def test_each_spelling_and_statement_break_the_reader_names_is_read():
    """The spellings `_IMU_FAMILY` allows and the ends `_IMU_PART` reads, the breaks between statements and the case of 'or', each on a
    synthetic one-line page: a hyphen or a space in a BMI or ADIS number ('BMI-270', 'ADIS 16470'); a hyphen and a lone lower-case letter
    runs a name on ('ICM42688-a'), where a hyphen before a space ends it ('MPU6000- BMI270'); a full stop, semicolon, exclamation or question
    mark before a space, a bullet written as text and a line break or a block close a statement, so a later statement's 'or' is no doubt
    about this one's sensor; 'OR' in capitals names alternatives as 'or' does."""
    assert board_page_facts("<li>Gyro: BMI-270 (SPI)</li>")["imus"] == ["BMI-270"]
    assert board_page_facts("<li>IMU: ADIS 16470</li>")["imus"] == ["ADIS 16470"]
    facts = board_page_facts("<li>Gyro: ICM42688-a</li>")
    assert "imus" not in facts and facts["imus_unread"] == "'ICM42688-a' is in no part number's shape, so the list would leave a sensor out ('Gyro: ICM42688-a')"
    assert board_page_facts("<li>Gyro: MPU6000- BMI270</li>")["imus"] == ["BMI270", "MPU6000"]
    for page in ("<li>Gyro: ICM42688P. Baro: DPS310 or SPL06</li>", "<li>Gyro: ICM42688P; baro: DPS310 or SPL06</li>", "<li>Gyro: ICM42688P! Baro: DPS310 or SPL06</li>",
                 "<li>Gyro: ICM42688P? Baro: DPS310 or SPL06</li>", "<p>IMU: ICM42688P • Baro: DPS310 or SPL06</p>", "<p>IMU: ICM42688P * Baro: DPS310 or SPL06</p>",
                 "<p>Gyro: ICM42688P<br>Baro: DPS310 or SPL06</p>", "<li>Gyro: ICM42688P<div>Baro: DPS310 or SPL06</div></li>"):
        assert board_page_facts(page)["imus"] == ["ICM42688P"], page
    assert board_page_facts("<li>Gyro: ICM42688P OR BMI270</li>")["imus_unread"] == "'OR' names alternatives, not one board's sensors ('Gyro: ICM42688P OR BMI270')"


def test_a_table_header_and_a_nested_label_are_read_as_the_page_writes_them():
    """Synthetic one-line pages: a first row with a th and a td is a key and its value, no header row; with two header rows the last one names
    the columns, a header across two columns naming both; of labels over labels, the innermost names the product; and the reason quotes the
    first 160 characters of a long statement."""
    keyed = "<table><tr><th>Processor</th><td>STM32H743</td></tr><tr><th>IMU</th><td>ICM42688P</td></tr></table><p>BMI088 IMU</p>"
    assert board_page_facts(keyed)["imus"] == ["BMI088", "ICM42688P"]
    two_rows = ('<table><thead><tr><th>Sensor</th><th colspan="2">X7 family</th></tr><tr><th></th><th>X7</th><th>X7 Pro</th></tr></thead>'
                "<tr><td>IMU</td><td>BMI088</td><td>ADIS16470</td></tr></table>")
    assert board_page_facts(two_rows)["imus_unread"] == per_product("'X7', 'X7 Pro'")
    spanned = '<table><thead><tr><th>Sensor</th><th colspan="2">X7 Pro</th></tr></thead><tr><td>IMU</td><td>BMI088</td><td>ADIS16470</td></tr></table>'
    assert board_page_facts(spanned)["imus"] == ["ADIS16470", "BMI088"]  # both columns under the one header: one product's sensors
    nested = "<dl><dt>X7</dt><dd><dl><dt>X7 Pro</dt><dd>ADIS16470</dd></dl></dd></dl><p>BMI088 IMU</p>"
    assert board_page_facts(nested)["imus_unread"] == per_product("'X7 Pro', and under no product label")
    sentence = "Gyro: ICM42688P or BMI270, " + "with a long remark on the vibration damping of the board " * 3
    assert len(sentence.strip()) > 160
    assert board_page_facts(f"<li>{sentence}</li>")["imus_unread"] == f"'or' names alternatives, not one board's sensors ('{sentence.strip()[:160]}')"


def no_fitted_imu(kind: str, declared: str) -> str:
    return f"the {kind} declares {declared}: a driver names a sensor the build supports, not one the board carries, so the {kind} names no fitted IMU"


def test_a_betaflight_target_names_no_imu_from_its_driver_defines():
    """A target's USE_GYRO_*, USE_ACC_* and USE_ACCGYRO_* defines declare the drivers the build compiles in: the sensors it supports, never the
    one the board carries, one driver as much as several. The NERO's two files (2026-11-07 and 2026-11-09) wire one gyro on SPI1, each under
    the comment 'GYRO & ACC --> SPI1': the betaflight/config header declares the MPU6500 driver alone, the unified target the ICM20602
    alone. So neither layout files an IMU, and `imus_unread` names the drivers and the gyros the file wires: the NERO's, the SpeedyBee F405
    V4 header's ICM42688P, BETAFPVG473_V2's four drivers for one gyro, DARWINF4SX1280HD's seven, AG3XF4's MPU6000 and MPU6500 for two.
    CADDX_PROTOS_F4, saved with CRLF line ends and read as the adapter decodes it, declares the BMI270 in a define without a value."""
    def header(name: str) -> str:
        return (BF / f"{name}_config.h").read_bytes().decode("utf-8")

    nero_h, nero_u = header("NERO"), (BF / "BKMN-NERO.config").read_text(encoding="utf-8")
    assert "#define USE_ACC_SPI_MPU6500\n#define USE_GYRO\n#define USE_GYRO_SPI_MPU6500\n" in nero_h and "// GYRO & ACC --> SPI1\n" in nero_h
    assert "#define GYRO_1_CS_PIN        PC4\n" in nero_h and "GYRO_2" not in nero_h
    assert "#define USE_ACC_SPI_ICM20602\n#define USE_GYRO\n#define USE_GYRO_SPI_ICM20602\n" in nero_u and "# GYRO & ACC --> SPI1\n" in nero_u
    assert "resource GYRO_CS 1 C04\nresource GYRO_EXTI 1 B02\n" in nero_u and "board_name NERO\n" in nero_u
    h, u = parse_betaflight_config_h(nero_h), parse_betaflight_config(nero_u)
    assert "imus" not in h and h["imus_unread"] == no_fitted_imu("header", "1 IMU driver (MPU6500) and wires 1 gyro (GYRO_1)")
    assert "imus" not in u and u["imus_unread"] == no_fitted_imu("target", "1 IMU driver (ICM20602) and wires 1 gyro (GYRO_1)")
    assert parse_betaflight_config(nero_u.replace("\n", "\r\n"))["imus_unread"] == u["imus_unread"]  # the target saved with CRLF line ends
    g473 = header("BETAFPVG473_V2")
    assert all(f"#define {d}\n" in g473 for d in ("USE_ACCGYRO_BMI270", "USE_ACCGYRO_ICM42622P", "USE_ACC_SPI_ICM42688P", "USE_GYRO_SPI_ICM42688P", "USE_ACCGYRO_LSM6DSK320X"))
    assert "#define GYRO_1_CS_PIN PC14\n" in g473 and "GYRO_2" not in g473
    ag3x = header("AG3XF4")
    assert "#define GYRO_1_CS_PIN        PA4\n#define GYRO_2_CS_PIN        PC15\n" in ag3x and "#define USE_GYRO_SPI_MPU6500\n#define USE_GYRO_SPI_MPU6000\n" in ag3x
    caddx = header("CADDX_PROTOS_F4")
    assert "#define USE_ACCGYRO_BMI270\r\n" in caddx and "#define GYRO_1_CS_PIN        PA4\r\n" in caddx
    speedy = (ENGINE_FW / "SPEEDYBEEF405V4_config.h").read_text(encoding="utf-8")
    for text, declared in ((speedy, "1 IMU driver (ICM42688P) and wires 1 gyro (GYRO_1)"),
                           (g473, "4 IMU drivers (BMI270, ICM42622P, ICM42688P, LSM6DSK320X) and wires 1 gyro (GYRO_1)"),
                           (header("DARWINF4SX1280HD"), "7 IMU drivers (BMI270, ICM20689, ICM42605, ICM42688P, LSM6DSO, MPU6000, MPU6500) and wires 1 gyro (GYRO_1)"),
                           (ag3x, "2 IMU drivers (MPU6000, MPU6500) and wires 2 gyros (GYRO_1, GYRO_2)"),
                           (caddx, "1 IMU driver (BMI270) and wires 1 gyro (GYRO_1)")):
        parsed = parse_betaflight_config_h(text)
        assert "imus" not in parsed and parsed["imus_unread"] == no_fitted_imu("header", declared), declared
    twice = parse_betaflight_config_h("#define USE_GYRO_SPI_ICM42688P\n#define USE_ACC_SPI_ICM42688P\n#define GYRO_1_CS_PIN PA4\n#define GYRO_2_CS_PIN PC13\n")
    assert "imus" not in twice and twice["gyro_count"] == 2  # synthetic: one driver for two wired gyros
    assert twice["imus_unread"] == no_fitted_imu("header", "1 IMU driver (ICM42688P) and wires 2 gyros (GYRO_1, GYRO_2)")
    unwired = parse_betaflight_config_h("#define USE_GYRO_SPI_ICM42688P\n")  # synthetic: a driver and no gyro pin
    assert unwired["imus_unread"] == no_fitted_imu("header", "1 IMU driver (ICM42688P) and wires 0 gyros") and unwired["gyro_count"] == 1
    assert "imus_unread" not in parse_betaflight_config_h("#define USE_GYRO\n#define GYRO_1_CS_PIN PA4\n")  # no IMU driver named: no reason
    # a driver named without a digit is an option, no sensor (USE_GYRO_CLKIN, in saved headers such as AEDROXH7's); a gyro and an accelerometer
    # driver of other makers are drivers too (synthetic headers)
    clk = parse_betaflight_config_h("#define USE_GYRO_CLKIN\n#define USE_GYRO_SPI_ICM42688P\n#define GYRO_1_CS_PIN PA4\n")
    assert clk["imus_unread"] == no_fitted_imu("header", "1 IMU driver (ICM42688P) and wires 1 gyro (GYRO_1)")
    st = parse_betaflight_config_h("#define USE_GYRO_L3GD20\n#define USE_ACC_LSM303DLHC\n#define GYRO_1_CS_PIN PA4\n")
    assert st["imus_unread"] == no_fitted_imu("header", "2 IMU drivers (L3GD20, LSM303DLHC) and wires 1 gyro (GYRO_1)")
    # a unified target wires a gyro by its GYRO_CS or its GYRO_EXTI resource, each on its own (synthetic targets)
    two_cs = parse_betaflight_config("#define USE_GYRO_SPI_MPU6000\nresource GYRO_CS 1 A04\nresource GYRO_CS 2 B12\n")
    assert two_cs["imus_unread"] == no_fitted_imu("target", "1 IMU driver (MPU6000) and wires 2 gyros (GYRO_1, GYRO_2)")
    exti = parse_betaflight_config("#define USE_GYRO_SPI_MPU6000\nresource GYRO_EXTI 1 C04\n")
    assert exti["imus_unread"] == no_fitted_imu("target", "1 IMU driver (MPU6000) and wires 1 gyro (GYRO_1)")


def test_a_unified_target_files_no_imu_from_its_driver_declarations():
    """A unified target's `#define USE_*` lines are driver declarations as a header's are: AIRB-AIRBOTG4AIO.config (2026-11-07) declares the
    ICM42688P and 'LSM6DVS16X' for its one gyro and files no imus, the drivers and the gyro its GYRO_CS and GYRO_EXTI resources wire as the
    reason. 'LSM6DVS16X' is the target's misprint of the LSM6DSV16X the board's betaflight/config header declares: in no LSM shape
    (LSM6DS...), so on a board page it is no part number and the list beside it is not filed (synthetic page). An IMU word in a comment is
    no driver and no IMU (synthetic)."""
    text = (BF / "AIRB-AIRBOTG4AIO.config").read_text(encoding="utf-8")
    assert "#define USE_GYRO_SPI_ICM42688P\n#define USE_ACCGYRO_LSM6DVS16X\n" in text and "resource GYRO_EXTI 1 C04\nresource GYRO_CS 1 B00\n" in text
    parsed = parse_betaflight_config(text)
    assert "imus" not in parsed and parsed["imus_unread"] == no_fitted_imu("target", "2 IMU drivers (ICM42688P, LSM6DVS16X) and wires 1 gyro (GYRO_1)")
    commented = parse_betaflight_config("# gyro: MPU6000 on SPI1\nboard_name X\nresource GYRO_CS 1 A04\n")
    assert "imus" not in commented and "imus_unread" not in commented
    facts = board_page_facts("<ul><li>Accel/Gyro: ICM42688P (SPI)</li><li>Accel/Gyro: LSM6DVS16X (SPI)</li></ul>")
    assert "imus" not in facts and facts["imus_unread"].startswith("'LSM6DVS16X' is in no part number's shape")
