"""CAT-048 through the adapters: a board page that names its sensors as alternatives or per product, or a count as a sum or per version, and
a Betaflight target, whose IMU driver defines name no fitted IMU, file no such field, and the candidate keeps the reason (`board_page_facts`'
and the Betaflight parsers' `_unread` keys): the firmware projects' board adapters and the Betaflight adapter in `unmapped` and the notes,
CubePilot's prose reader in the notes; a board page's motor outputs are the outputs it names for motors (DECISIONS 6). Inputs: PX4's
Durandal, ThePeach K1 and NXP MR-NAVQ95 pages, ArduPilot's Cube Black, Cube Orange, Matek F405, PixPilot-V6PRO, SP Racing H7 RF, Matek
F405-SE, SpeedyBee F405 Wing, SDMODELH7V2, AET-H743-Basic and Orbit H743 pages and Betaflight's two NERO files (fixtures/, README there);
the CubePilot count page is synthetic."""
from __future__ import annotations

from datetime import date

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_engine.schema.provenance import Derivation
from rotorforge_scrape.adapters.databases import ARDUPILOT, BETAFLIGHT, PX4
from rotorforge_scrape.adapters.manufacturers.cubepilot import CUBEPILOT

from .fakes import fixture_bytes

DURANDAL = "https://docs.px4.io/main/en/flight_controller/durandal.html"
REASON = "'or' names alternatives, not one board's sensors ('Accel/Gyro: BMI088 or ICM20602')"


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html", sha256="0" * 64, path="/tmp/x")


def test_a_firmware_board_candidate_keeps_why_its_imu_list_is_unread():
    """PX4's Durandal page names 'Accel/Gyro: BMI088 or ICM20602': the candidate files no imus, keeps the reason in `unmapped` and says it
    in the notes; the note of what board_page_facts read lists the fields it read, never the reason's key."""
    rec = PX4.parse_specs(capture(DURANDAL), fixture_bytes("docs.px4.io", "durandal_excerpt.html"), "flight_controller", "DURANDAL", "Holybro Durandal")
    assert "imus" not in rec.fields and rec.fields["firmware_support"] == ["px4"]
    assert rec.unmapped["imus_unread"] == REASON and f"imus not read: {REASON}" in rec.notes
    read = next(n for n in rec.notes if "board_page_facts read" in n)
    assert "imus" not in read.split(";")[0]


def test_a_board_page_that_lists_its_sensors_per_product_files_no_imu_list():
    """ArduPilot's Cube Orange page lists the Cube Orange's and the Cube Orange+'s sensors, each under its name: the candidate files no imus
    and keeps the labels in `unmapped` and the notes; the counts the page states are filed as before."""
    page = "https://ardupilot.org/copter/docs/common-thecubeorange-overview.html"
    rec = ARDUPILOT.parse_specs(capture(page), fixture_bytes("ardupilot.org", "common-thecubeorange-overview_excerpt.html"), "flight_controller",
                                "THECUBEORANGE-OVERVIEW", None)
    why = "the page lists its sensors per product ('CubeOrange', 'CubeOrange+', and under no product label), not one board's sensors"
    assert "imus" not in rec.fields and rec.unmapped["imus_unread"] == why and f"imus not read: {why}" in rec.notes
    assert rec.fields["motor_outputs"] == 14 and rec.fields["uarts"] == 5 and rec.fields["mcu"] == "STM32H753"


def test_a_betaflight_candidate_keeps_why_its_target_names_no_imu():
    """The NERO's betaflight/config header (2026-11-09) declares the MPU6500 driver alone and its unified target (2026-11-07) the ICM20602
    alone, each for one gyro: neither candidate files imus, each keeps its drivers and wired gyro in `unmapped` and the notes, and the
    layout's note says a driver define is no fitted IMU."""
    base = "https://raw.githubusercontent.com/betaflight/"
    header = BETAFLIGHT.parse_specs(capture(base + "config/master/configs/BKMN/NERO/config.h"), fixture_bytes("raw.githubusercontent.com", "NERO_config.h"),
                                    "flight_controller", "NERO")
    unified = BETAFLIGHT.parse_specs(capture(base + "unified-targets/master/configs/default/BKMN-NERO.config"),
                                     fixture_bytes("raw.githubusercontent.com", "BKMN-NERO.config"), "flight_controller", "NERO")
    for rec, kind, part in ((header, "header", "MPU6500"), (unified, "target", "ICM20602")):
        why = (f"the {kind} declares 1 IMU driver ({part}) and wires 1 gyro (GYRO_1): a driver names a sensor the build supports, not one the board "
               f"carries, so the {kind} names no fitted IMU")
        assert "imus" not in rec.fields and rec.unmapped["imus_unread"] == why and f"imus not read: {why}" in rec.notes, kind
        assert rec.fields["firmware_support"] == ["betaflight"] and rec.brand == "BKMN" and rec.mpn == "NERO"
    assert any("no imus: a USE_GYRO_*, USE_ACC_* or USE_ACCGYRO_* define is a driver the build supports" in n for n in header.notes)
    assert any("USE_GYRO_*, USE_ACC_*, USE_ACCGYRO_*, so no imus" in n for n in unified.notes)
    assert header.component_id() == unified.component_id()  # one board through either layout


def test_a_count_written_as_a_sum_is_kept_as_the_reason_not_a_field():
    """PX4's ThePeach K1 page writes its outputs as '8+5 PWM output (8 from IO, 5 from FMU)': the candidate files no motor_outputs and keeps
    the phrase in `unmapped` and the notes, beside its UART count. CubePilot's prose reader says the same in its notes (a synthetic page)."""
    url = "https://docs.px4.io/main/en/flight_controller/thepeach_k1.html"
    rec = PX4.parse_specs(capture(url), fixture_bytes("docs.px4.io", "thepeach_k1_excerpt.html"), "flight_controller", "THEPEACH_K1", "ThePeach FCC-K1")
    why = "'8+5 PWM output' writes the count as a sum, not one whole count"
    assert "motor_outputs" not in rec.fields and rec.unmapped["motor_outputs_unread"] == why and f"motor_outputs not read: {why}" in rec.notes
    assert rec.fields["uarts"] == 4 and rec.unmapped["uarts_from"] == "4x UART"
    cube = CUBEPILOT.parse_specs(capture("https://docs.cubepilot.org/x"), b"<main><ul><li>8+6 PWM outputs (8 from IO, 6 from FMU)</li></ul></main>",
                                 "flight_controller", "TEST-LABEL")
    assert "motor_outputs" not in cube.fields
    assert "motor_outputs not read from the page's prose: '8+6 PWM outputs' writes the count as a sum, not one whole count" in cube.notes


def test_a_count_given_per_version_or_split_into_other_parts_is_kept_as_the_reason_not_a_field():
    """ArduPilot's Matek F405 page writes '6x PWM outputs (7 on -STD)', the variants' count beside the STD's, and the PixPilot-V6PRO page
    '16x PWM servo outputs (8 from IO, 6 from FMU)', parts that sum to 14; PX4's NXP MR-NAVQ95 page counts its outputs per configuration:
    no candidate files motor_outputs, each keeps the phrase in `unmapped` and the notes, beside the UART count its page states. So does
    ArduPilot's Orbit H743 page, whose 'Servo outputs (Outputs 9-12, marked S1–S4)' leave its '13x PWM outputs(one for serial LED by
    default)' in doubt."""
    base = "https://ardupilot.org/copter/docs/"
    for page, mpn, why, uarts in (("common-matekf405", "MATEKF405", "'6x PWM outputs (7 on -STD)' gives two counts, not one count of the board", 5),
                                  ("common-makeflyeasy-PixPilot-V6PRO", "MAKEFLYEASY-PIXPILOT-V6PRO",
                                   "'(8 from IO, 6 from FMU)' writes the count as a sum, not one whole count; '16x PWM servo outputs' states another count", 5)):
        rec = ARDUPILOT.parse_specs(capture(f"{base}{page}.html"), fixture_bytes("ardupilot.org", f"{page}_excerpt.html"), "flight_controller", mpn, None)
        assert "motor_outputs" not in rec.fields and rec.unmapped["motor_outputs_unread"] == why and f"motor_outputs not read: {why}" in rec.notes, page
        assert rec.fields["uarts"] == uarts, page
    # PX4's NXP MR-NAVQ95 page counts its outputs per configuration ('(7 when GPIO_IO23 is configured as the buzzer or left unused)')
    navq = PX4.parse_specs(capture("https://docs.px4.io/main/en/flight_controller/nxp_mr_navq95.html"), fixture_bytes("docs.px4.io", "nxp_mr_navq95_excerpt.html"),
                           "flight_controller", "NXP_MR_NAVQ95", None)
    why = "'PWM outputs: 8 FMU outputs (7 when GPIO_IO23 is configured as the buzzer or left unused)' gives a count per configuration, not one count of the board"
    assert "motor_outputs" not in navq.fields and navq.unmapped["motor_outputs_unread"] == why and f"motor_outputs not read: {why}" in navq.notes
    # ArduPilot's Orbit H743 page names servo outputs within the total its remark counts an LED of: a count in doubt, none
    orbit = ARDUPILOT.parse_specs(capture(f"{base}common-orbith743.html"), fixture_bytes("ardupilot.org", "common-orbith743_excerpt.html"), "flight_controller",
                                  "ORBITH743", None)
    why = ("'Servo outputs (Outputs 9-12, marked S1–S4) on PA15, PB3, PD12, and PD13 (TIM2 and TIM4 timers) are PWM only.' names outputs for an LED or a "
           "servo that '13x PWM outputs(one for serial LED by default) via two 8-pin ESC connectors and/or solder pads' counts, not one count of the board's "
           "motor outputs")
    assert "motor_outputs" not in orbit.fields and "motor_outputs" not in orbit.field_derivation and orbit.unmapped["motor_outputs_unread"] == why
    assert f"motor_outputs not read: {why}" in orbit.notes and orbit.fields["uarts"] == 8


def test_a_candidate_files_the_outputs_its_page_names_for_motors():
    """DECISIONS 6 through the ArduPilot adapter: the SP Racing H7 RF page's '9x PWM Outputs (8 Motor Output, 1 LED)' files 8 motor outputs
    with the phrase, as stated, and its SERIAL mapping's five UARTs, not the '6x UARTs (USB,2,3,4,5,8)' that counts a USB port. The
    SDMODELH7V2 page's '9x PWM outputs (9th pwm output is for NeoPixel LED string via the LED pad)' and the AET-H743-Basic page's '13s PWM /
    Dshot outputs (13th is setup for serial LED)' file the total less the LED output, computed: the provenance carries derivation computed,
    both statements as `derived_from` and the note that the remark's outputs were left out, which the candidate's notes say too. The
    SpeedyBee F405 Wing page ties output 11 to that LED's default ('if PWM11 is used for motors or servos, you must re-assign PMW12'), so it
    files none and keeps the statement. The Matek F405-SE page's '10x PWM outputs, (LED output used as PWM10)' makes the LED pad output 10
    and files 10, as stated. CubePilot's prose reader carries the same provenance and note."""
    base = "https://ardupilot.org/copter/docs/"
    rf = ARDUPILOT.parse_specs(capture(f"{base}common-spracingh7-rf.html"), fixture_bytes("ardupilot.org", "common-spracingh7-rf_excerpt.html"), "flight_controller",
                               "SPRACINGH7-RF", None)
    assert rf.fields["motor_outputs"] == 8 and rf.unmapped["motor_outputs_from"] == "the motor outputs of '9x PWM Outputs (8 Motor Output, 1 LED)'"
    assert rf.fields["uarts"] == 5 and rf.unmapped["uarts_from"].startswith("SERIAL mapping: 5 of 6") and "motor_outputs" not in rf.field_derivation
    for page, mpn, count, derived_from in (("common-SDMODELH7V2", "SDMODELH7V2", 8, ["9x PWM outputs", "(9th pwm output is for NeoPixel LED string via the LED pad)"]),
                                           ("common-AET-H743-Basic", "AET-H743-BASIC", 12, ["13s PWM / Dshot outputs", "(13th is setup for serial LED)"])):
        rec = ARDUPILOT.parse_specs(capture(f"{base}{page}.html"), fixture_bytes("ardupilot.org", f"{page}_excerpt.html"), "flight_controller", mpn, None)
        how = (f"computed: the {count + 1} outputs of '{derived_from[0]}' less the 1 its remark '{derived_from[1]}' names for an LED or a servo; "
               "the remark's outputs were left out")
        assert rec.fields["motor_outputs"] == count and rec.field_derivation["motor_outputs"] == Derivation.COMPUTED, page
        assert rec.field_derived_from["motor_outputs"] == derived_from and rec.field_note["motor_outputs"] == how and f"motor_outputs {how}" in rec.notes, page
        prov = rec.to_component_dict()["provenance"]["motor_outputs"]
        assert (prov["derivation"], prov["derived_from"], prov["note"]) == ("computed", derived_from, how), page
    wing = ARDUPILOT.parse_specs(capture(f"{base}common-speedybeef405wing.html"), fixture_bytes("ardupilot.org", "common-speedybeef405wing_excerpt.html"),
                                 "flight_controller", "SPEEDYBEEF405WING", None)
    why = wing.unmapped["motor_outputs_unread"]
    assert "motor_outputs" not in wing.fields and "motor_outputs" not in wing.field_derivation and f"motor_outputs not read: {why}" in wing.notes
    assert why.startswith("'PWM 11,12 in group5 Note: PWM12 is setup for serial LED use by default, if PWM11 is used for motors or servos, you must re-assign")
    se = ARDUPILOT.parse_specs(capture(f"{base}common-matekf405-se.html"), fixture_bytes("ardupilot.org", "common-matekf405-se_excerpt.html"),
                               "flight_controller", "MATEKF405-SE", None)
    assert se.fields["motor_outputs"] == 10 and se.unmapped["motor_outputs_from"] == "10x PWM outputs" and "motor_outputs" not in se.field_derivation
    cube = CUBEPILOT.parse_specs(capture("https://docs.cubepilot.org/x"), b"<main><ul><li>12x PWM outputs (PWM12 defaults to serial LED)</li></ul></main>",
                                 "flight_controller", "TEST-LABEL")  # CubePilot's prose reader, a synthetic page
    how = "computed: the 12 outputs of '12x PWM outputs' less the 1 its remark '(PWM12 defaults to serial LED)' names for an LED or a servo; the remark's outputs were left out"
    assert cube.fields["motor_outputs"] == 11 and cube.field_derivation["motor_outputs"] == Derivation.COMPUTED
    assert cube.field_derived_from["motor_outputs"] == ["12x PWM outputs", "(PWM12 defaults to serial LED)"] and cube.field_note["motor_outputs"] == how
    assert f"motor_outputs {how}" in cube.notes


def test_cubepilot_prose_reader_says_why_it_files_no_imu_list():
    """The Cube Black's page (no <main>: the whole page is the prose) names 'MPU9250, ICM20948 and/or ICM20648': the record files no imus
    and its notes give the reason, as for a firmware project's page. The MPN is this test's label, not a part."""
    html = fixture_bytes("ardupilot.org", "common-thecube-overview_excerpt.html")
    rec = CUBEPILOT.parse_specs(capture("https://ardupilot.org/copter/docs/common-thecube-overview.html"), html, "flight_controller", "TEST-LABEL")
    assert "imus" not in rec.fields
    note = next(n for n in rec.notes if n.startswith("imus not read from the page's prose: "))
    assert "'or' names alternatives, not one board's sensors ('InvenSense MPU9250, ICM20948 and/or ICM20648" in note
