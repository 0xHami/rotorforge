"""The Markdown spec route (CAT-031): `markdown_specs` reads a page's Markdown rendering (GitBook serves every page as <path>.md) into
the same pairs, fields and thrust tables `html_tables` gives for an HTML page, through `normalise_record`; `ingest_capture` routes a
Markdown capture to it and records derivation parsed_markdown, or computed with what it was derived from for the one value worked out
from stated figures (a motor's largest tabulated current). A field is read only from plain statements that agree; a field the page
states per variant gives one record per variant (`ingest_variants`); any other statement qualified in brackets is never read, and a
count is read only as the page states it, at any size. The pages here are synthetic (example.invalid, brand SAMPLE) and written in
GitBook's dialect; the real Holybro page is read in tests_scrape/test_gitbook.py."""
from __future__ import annotations

from datetime import date

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.fetch import for_variants, ingest_capture, ingest_variants, variant_names
from rotorforge_engine.catalog.ingest.markdown_specs import (
    Count,
    Variant,
    heading_setting,
    is_condition,
    is_markdown,
    key_qualifier,
    markdown_tables,
    normalise_statements,
    page_body,
    parse_markdown_page,
    port_counts,
    spec_pairs_md,
    statements,
    variant_of,
)
from rotorforge_engine.catalog.ingest.merge import DERIVATION_PENALTY, merge_candidates
from rotorforge_engine.catalog.ingest.normalise import baro_fact, canonical_key, imu_names, normalise_record
from rotorforge_engine.catalog.ingest.pdf_tables import spec_pairs_from_text
from rotorforge_engine.schema import Derivation, PublisherClass, parse_component
from rotorforge_engine.schema.provenance import relative_uncertainty

# a motor page as GitBook renders it (synthetic values): the preamble line and the appended "Agent Instructions" section are what GitBook
# adds around every page; the hint block, figure tag, entity and bold-colon key are its Markdown dialect
MOTOR_MD = """> For the complete documentation index, see [llms.txt](https://docs.example.invalid/llms.txt). Markdown versions of documentation pages are available by appending `.md` to page URLs; this page is available as [Markdown](https://docs.example.invalid/motors/xy-2207.md).

# XY-2207

### **Specification**

| Item | Value | Item | Value |
| --- | --- | --- | --- |
| KV | 1750KV | Weight | 32.5g |
| Internal Resistance | 65mΩ | Max Current | 38A |

* **Lipo Cells:** 4-6S
* Shaft Diameter: 5mm&#x20;
* Mounting holes: 16x16mm, M3
* Propeller: 5" to 5.1"
  * Recommended with 3-blade propellers

{% hint style="info" %}
Weight (with packaging): 999g
{% endhint %}

<figure><img src="https://files.example.invalid/x.png" alt=""><figcaption></figcaption></figure>

### Thrust test: 16.8V 5.1x4.6x3

| Throttle | Thrust (g) | Current (A) | Power (W) | RPM | Efficiency (g/W) |
| --- | --- | --- | --- | --- | --- |
| 50% | 620 | 9.8 | 164.6 | 17800 | 3.77 |
| 75% | 1010 | 19.5 | 327.6 | 22600 | 3.08 |
| 100% | 1480 | 36.2 | 608.2 | 26400 | 2.43 |

---

# Agent Instructions
This documentation is published with GitBook.

```
GET https://docs.example.invalid/motors/xy-2207.md?ask=<question>&goal=<user_goal>
```

Weight: 1g
"""

FC_MD = """# ZZ-F7 Flight Controller

* MCU: STM32F722
* IO Processor: STM32F103
* Accel/Gyro: ICM42688P
* Accel/Gyro: BMI270 (second IMU)
* Barometer: DPS310
* 6x UARTs
* 2 GPS ports
* 8 PWM outputs
* 1 CAN bus
* Mounting: 30.5x30.5mm
* Weight: 9.1g
"""

QUALIFIED = "statements qualified in brackets speak of a variant or a condition, not of the part: not read, kept in unmapped: "
GENERAL_PURPOSE = "uarts 3 from '3 general purpose serial ports'"
GPS_NOT_ADDED = " (the page's '2 GPS ports' not added: a count is read as stated, never added to another)"


def test_markdown_page_gives_the_pairs_and_tables_the_html_parser_gives():
    pairs = spec_pairs_md(MOTOR_MD)
    assert pairs["KV"] == "1750KV" and pairs["Weight"] == "32.5g" and pairs["Internal Resistance"] == "65mΩ" and pairs["Max Current"] == "38A"  # four-cell rows: two pairs each
    assert pairs["Lipo Cells"] == "4-6S" and pairs["Shaft Diameter"] == "5mm" and pairs["Mounting holes"] == "16x16mm, M3" and pairs["Propeller"] == '5" to 5.1"'
    assert pairs["Weight (with packaging)"] == "999g"  # a hint block's text is page text
    assert "Thrust test" not in pairs and "GET https" not in str(pairs) and "llms.txt" not in str(pairs)  # headings are no pairs; the preamble and the agent section are not the page
    assert "Agent Instructions" not in page_body(MOTOR_MD) and "For the complete documentation index" not in page_body(MOTOR_MD) and page_body(MOTOR_MD).rstrip().endswith("| 2.43 |")
    tables = markdown_tables(MOTOR_MD)
    assert len(tables) == 2 and tables[0][0] == ["Item", "Value", "Item", "Value"] and tables[1][0][:2] == ["Throttle", "Thrust (g)"] and len(tables[1]) == 4  # the separator row is no row
    page = parse_markdown_page(MOTOR_MD, "motor", "SAMPLE", "XY-2207")
    fields, unmapped, thrust, notes = page.fields, page.unmapped, page.tables, page.notes
    assert fields["kv"] == 1750 and fields["mass_g"] == 32.5 and abs(fields["rm_ohm"] - 0.065) < 1e-9 and fields["max_current_a"] == 38
    assert fields["cells_min"] == 4 and fields["cells_max"] == 6 and fields["shaft_mm"] == 5 and fields["mount_patterns"] == ["16x16"] and fields["mount_screw"] == "M3"
    assert fields["prop_min_in"] == 5.0 and fields["prop_max_in"] == 5.1  # the sub-item 'Recommended with 3-blade propellers' is not joined to the value
    # 'Weight (with packaging)' is qualified in brackets: not read, and visible in unmapped; the agent section's 'Weight: 1g' is not the page
    assert unmapped == {"Item": "Value", "Weight (with packaging)": "999g"} and page.computed == {}
    assert notes == [QUALIFIED + "Weight (with packaging)"]
    assert len(thrust) == 1 and thrust[0]["voltage_v"] == 16.8 and (thrust[0]["prop_diameter_in"], thrust[0]["prop_pitch_in"], thrust[0]["prop_blades"]) == (5.1, 4.6, 3)  # from the heading above
    assert [p["thrust_g"] for p in thrust[0]["points"]] == [620, 1010, 1480] and thrust[0]["points"][-1]["rpm"] == 26400 and thrust[0]["points"][0]["efficiency_g_w"] == 3.77
    # no readable maximum current: the largest tabulated current stands in, as for HTML pages, recorded as computed from the thrust tables
    p2 = parse_markdown_page(MOTOR_MD.replace("Max Current | 38A", "Max Current | n/a"), "motor", "SAMPLE", "XY-2207")
    assert p2.fields["max_current_a"] == 36.2 and p2.unmapped["Max Current"] == "n/a" and any("cannot read" in n and "Max Current" in n for n in p2.notes)
    assert p2.computed == {"max_current_a": (["thrust_tables"], "max_current_a 36.2 computed: the largest current in the page's thrust tables; the page states no maximum current")}
    # two maximum currents that disagree: neither is read, and the table stands in for nothing
    p3 = parse_markdown_page(MOTOR_MD.replace("Max Current | 38A", "Max Current | 38A |\n| Max current | 40A"), "motor", "SAMPLE", "XY-2207")
    assert "max_current_a" not in p3.fields and p3.computed == {} and any(n.startswith("not read") and "Max Current: 38A" in n and "Max current: 40A" in n for n in p3.notes)


def test_flight_controller_page_counts_ports_and_names_sensors():
    page = parse_markdown_page(FC_MD, "flight_controller", "SAMPLE", "ZZ-F7")
    assert page.fields == {"mcu": "STM32F722", "imus": ["ICM42688P", "BMI270"], "has_baro": True, "mount_mm": "30.5x30.5", "mass_g": 9.1, "uarts": 6, "motor_outputs": 8, "can_ports": 1}
    # 'IO Processor' reads as a no-load current, which no flight controller has; the remark on the second IMU and the barometer's part name stay beside what was read
    assert page.unmapped == {"IO Processor": "STM32F103", "Accel/Gyro": "BMI270 (second IMU)", "Barometer": "DPS310"} and page.tables == [] and page.computed == {}
    assert "uarts 6 from '6x UARTs'" in page.notes and "motor_outputs 8 from '8 PWM outputs'" in page.notes and "can_ports 1 from '1 CAN bus'" in page.notes
    # the counting rule: a count is read only as the page states it, and none is added to another. 'n UARTs' is the UART count; without it,
    # 'n serial ports' or 'n general purpose serial ports' is (as the board-page parser reads the phrase); the page's GPS ports are never added
    counts, notes = port_counts(["6x UARTs (1,2,3,4,6,7)", "2 GPS ports"])
    assert counts["uarts"] == Count(6, "6x UARTs", "uarts 6 from '6x UARTs'") and notes == []
    gp, gp_notes = port_counts(["16- PWM servo outputs (8 from IO, 8 from FMU) with hardware switchable 3.3V or 5V signal mode", "3 general purpose serial ports", "2 GPS ports", "1 I2C port", "2 CAN Buses"])
    assert gp["uarts"] == Count(3, "3 general purpose serial ports", GENERAL_PURPOSE + GPS_NOT_ADDED) and gp_notes == []
    assert gp["motor_outputs"] == Count(16, "16- PWM servo outputs", "motor_outputs 16 from '16- PWM servo outputs'") and gp["can_ports"] == Count(2, "2 CAN Buses", "can_ports 2 from '2 CAN Buses'")
    assert port_counts(["3 general purpose serial ports"]) == ({"uarts": Count(3, "3 general purpose serial ports", GENERAL_PURPOSE)}, [])
    assert port_counts(["3 serial ports", "2 GPS ports"])[0]["uarts"] == Count(3, "3 serial ports", "uarts 3 from '3 serial ports'" + GPS_NOT_ADDED)
    assert port_counts(["2 GPS ports", "1 I2C port", "2 Debug port"]) == ({}, [])  # GPS ports are no UART count
    assert port_counts(["Telem1 - Full flow control", "2 Power input ports (Analog)", "8x DShot outputs"])[0] == {"motor_outputs": Count(8, "8x DShot outputs", "motor_outputs 8 from '8x DShot outputs'")}
    # one kind on two lines that disagree is not counted; lines that agree are one count
    c, n = port_counts(["8 PWM outputs", "4 PWM outputs", "3 general purpose serial ports", "2 GPS ports", "1 GPS port"])
    assert c == {"uarts": Count(3, "3 general purpose serial ports", GENERAL_PURPOSE)}
    assert n == ["count lines that disagree, nothing counted from them: '8 PWM outputs'; '4 PWM outputs'", "count lines that disagree, nothing counted from them: '2 GPS ports'; '1 GPS port'"]
    assert port_counts(["8 PWM outputs", "8 PWM outputs"]) == ({"motor_outputs": Count(8, "8 PWM outputs", "motor_outputs 8 from '8 PWM outputs'")}, [])
    # a statement and a count line of the page that disagree: neither is read; that agree: one value
    stated = parse_markdown_page("* UARTs: 7\n* 6x UARTs\n* Weight: 8g\n", "flight_controller", "SAMPLE", "ZZ")
    assert "uarts" not in stated.fields and stated.unmapped == {"UARTs": "7"} and "not read, the page's statements disagree (kept in unmapped): uarts (UARTs: 7; '6x UARTs')" in stated.notes
    assert parse_markdown_page("* UARTs: 6\n* 6x UARTs\n", "flight_controller", "SAMPLE", "ZZ").fields == {"uarts": 6}
    beside = parse_markdown_page("* UARTs: 6\n* 3 general purpose serial ports\n* 2 GPS ports\n", "flight_controller", "SAMPLE", "ZZ")
    assert "uarts" not in beside.fields and beside.unmapped == {"UARTs": "6"} and beside.computed == {}  # 6 and 3 disagree: neither is read, and 3 + 2 is never worked out
    alone = parse_markdown_page("* Weight: 30g\n* 3 general purpose serial ports\n* 2 GPS ports\n", "flight_controller", "SAMPLE", "ZZ")
    assert alone.fields == {"mass_g": 30.0, "uarts": 3} and alone.computed == {} and alone.notes == [GENERAL_PURPOSE + GPS_NOT_ADDED]
    # statements of a field that disagree leave it unread, and no count line fills it
    disputed = parse_markdown_page("* UARTs: 6\n* UART: 7\n* 6x UARTs\n", "flight_controller", "SAMPLE", "ZZ")
    assert "uarts" not in disputed.fields and any(x.endswith("not used, the page's statements of uarts disagree") for x in disputed.notes)
    gps = parse_markdown_page("* 1 CAN bus\n* Weight: 12g\n", "gps", "SAMPLE", "ZZ-GPS")
    assert gps.fields == {"mass_g": 12.0} and gps.notes == []  # a GPS module has no can_ports field


def test_page_reading_rules_and_the_normaliser_keys():
    """A field is read only from plain statements that agree, never by position; a field stated per variant is read for each variant; any
    other statement qualified in brackets speaks of a variant or a condition and is never read, alone or beside a plain one; plain
    statements that disagree leave the field unread, every one kept; IMU statements and propeller statements are read together; a field
    the category does not have and an unreadable value stay in unmapped."""
    # two case variants state two masses: the part has no single mass on the page, each variant has its own, whichever comes first
    st = normalise_statements([("Weight (Aluminum Case)", "59.3g"), ("Weight (Plastic Case)", "34.6g")], "flight_controller")
    assert st.fields == {} and st.unmapped == {"Weight (Aluminum Case)": "59.3g", "Weight (Plastic Case)": "34.6g"} and st.disputed == frozenset() and st.notes == []
    assert st.variants == {"Aluminum Case": Variant({"mass_g": 59.3}, {"mass_g": [("Weight (Aluminum Case)", "59.3g")]}),
                           "Plastic Case": Variant({"mass_g": 34.6}, {"mass_g": [("Weight (Plastic Case)", "34.6g")]})}
    swapped = normalise_statements([("Weight (Plastic Case)", "34.6g"), ("Weight (Aluminum Case)", "59.3g")], "flight_controller")
    assert swapped.fields == {} and list(swapped.variants) == ["Plastic Case", "Aluminum Case"] and swapped.variants["Aluminum Case"].fields == {"mass_g": 59.3}
    # a qualified statement standing alone is no figure of the part and names no variant set: a packaged mass or one variant's mass is never
    # the part's mass
    for key, value in (("Weight (with packaging)", "999g"), ("Weight (Aluminum Case)", "59.3g"), ("Weight (Mini)", "5g"), ("Weight (Lite)", "5g"), ("Weight (bare)", "28g"),
                       ("Weight (case)", "40g"), ("Weight (M)", "300g")):
        st = normalise_statements([(key, value)], "motor")
        assert st.fields == {} and st.unmapped == {key: value} and st.notes == [QUALIFIED + key] and st.disputed == frozenset() and st.variants == {}, key
    # beside a plain statement the plain one is read, wherever the qualified one stands; the qualified one stays visible
    st = normalise_statements([("Weight (with packaging)", "999g"), ("Weight", "32.5g")], "motor")
    assert st.fields == {"mass_g": 32.5} and st.unmapped == {"Weight (with packaging)": "999g"} and st.read_from == {"mass_g": [("Weight", "32.5g")]}
    # plain statements that disagree are not read either; statements that agree are one value
    assert normalise_statements([("Weight", "30g"), ("Net weight", "32g")], "motor").fields == {}
    st = normalise_statements([("Weight", "30g"), ("Weight", "30 g")], "motor")
    assert st.fields == {"mass_g": 30.0} and st.unmapped == {} and st.notes == []
    assert normalise_statements([("Mounting holes", "16x16mm, M3"), ("Mount pattern", "16x16")], "motor").fields == {"mount_patterns": ["16x16"], "mount_screw": "M3"}
    # only a unit of the closed list, a rating time, a temperature or a size's axis order in brackets qualifies nothing; any other word names a
    # variant or a condition, and a single-letter unit counts only in its own case (a size variant 'M' or 'S' is no metre or second)
    for unit in ("Weight (g)", "Max Current (180s)", "Max Current (180 s)", "Max Current (A)", "Internal Resistance (mΩ)", "KV (rpm/V)", "Capacity (mAh)", "Discharge Rate (C)",
                 "Resistance (25°C)", "Size (L x W x H)", "Size (LxWxH mm)", "Dimensions (in mm)", "Thrust (kgf)", "Weight"):
        assert key_qualifier(unit) is None, unit
    for key, q in (("Weight (Plastic Case)", "Plastic Case"), ("Weight(incl. cable)", "incl. cable"), ("Weight (Mini)", "Mini"), ("Weight (Lite)", "Lite"), ("Weight (bare)", "bare"),
                   ("Weight (case)", "case"), ("Weight (M)", "M"), ("Weight (S)", "S"), ("Weight (G)", "G"), ("Weight (approx.)", "approx."), ("Propeller size (max)", "max"),
                   ("Input voltage (LiPo)", "LiPo")):
        assert key_qualifier(key) == q, key
    assert normalise_statements([("Weight (g)", "30"), ("Weight (with cable)", "33g")], "motor").fields == {"mass_g": 30.0}
    # IMU statements: each names sensors on the board, a sensor named twice is two; a remark in brackets keeps its statement visible
    st = normalise_statements([("No load current", "1.2A"), ("Accel/Gyro", "ICM-42688-P"), ("Accel/Gyro", "BMI088 (BMI055 discontinued due to the end of production of the sensor)")], "flight_controller")
    assert st.fields == {"imus": ["ICM-42688-P", "BMI088"]} and st.unmapped == {"No load current": "1.2A", "Accel/Gyro": "BMI088 (BMI055 discontinued due to the end of production of the sensor)"}
    assert "flight_controller does not have" in st.notes[0]
    assert normalise_statements([("Gyro", "ICM-42688-P"), ("Gyro", "ICM-42688-P")], "flight_controller").fields == {"imus": ["ICM-42688-P", "ICM-42688-P"]}
    # IMU statements per version are each version's sensors; a lone qualified one, or one beside a plain statement, is not read
    st = normalise_statements([("Gyro (v1)", "MPU6000"), ("Gyro (v2)", "BMI270")], "flight_controller")
    assert st.fields == {} and st.unmapped == {"Gyro (v1)": "MPU6000", "Gyro (v2)": "BMI270"} and {v: x.fields for v, x in st.variants.items()} == {"v1": {"imus": ["MPU6000"]}, "v2": {"imus": ["BMI270"]}}
    st = normalise_statements([("Gyro (v2)", "BMI270")], "flight_controller")
    assert st.fields == {} and st.unmapped == {"Gyro (v2)": "BMI270"} and st.variants == {}
    beside = normalise_statements([("Gyro", "BMI270"), ("Gyro (v2)", "ICM-42688-P")], "flight_controller")
    assert beside.fields == {"imus": ["BMI270"]} and beside.variants == {} and beside.unmapped == {"Gyro (v2)": "ICM-42688-P"}
    # IMU statements are read only when every one can be read: a count or a version in a remark leaves its statement unread, and the list
    # of the others would be incomplete ('IIM42652 (x2)' is quoted from PX4's CUAV X25 EVO page, saved 2026-11-07)
    st = normalise_statements([("Gyro", "ICM-42688-P"), ("Gyro", "IIM42652 (x2)")], "flight_controller")
    assert st.fields == {} and set(st.unmapped["Gyro"].split(" / ")) == {"ICM-42688-P", "IIM42652 (x2)"} and st.disputed == frozenset({"imus"})
    assert any(n.startswith("not read, another statement of the sensors cannot be read") and "Gyro: ICM-42688-P" in n for n in st.notes)
    assert normalise_statements([("No load current", "1.2A")], "motor").fields == {"io_a": 1.2}  # the same key on a motor is the no-load current
    f = normalise_statements([("Recommended prop", "5 inch"), ("Propeller", "5.1 inch")], "motor").fields
    assert f == {"prop_min_in": 5.0, "prop_max_in": 5.1}  # the widest range the propeller statements give
    st = normalise_statements([("Weight", "n/a"), ("Net weight", "30g"), ("Colour", "black")], "motor")
    assert st.fields == {"mass_g": 30.0} and st.unmapped == {"Weight": "n/a", "Colour": "black"} and st.notes == ["values the normaliser cannot read, kept in unmapped: Weight"]
    pdb = normalise_statements([("Input voltage", "2S-12S"), ("Weight", "20g")], "pdb")
    assert pdb.fields == {"cells_max": 12, "mass_g": 20.0} and pdb.unmapped == {"Input voltage": "2S-12S"}  # a PDB has a maximum cell count and no minimum: the statement stays
    # the keys and values the normaliser learned from the Holybro pages
    assert canonical_key("FMU Processor") == "mcu" and canonical_key("Accel/Gyro") == "imus" and canonical_key("Barometer") == "has_baro"
    assert canonical_key("IO Processor", "motor") is None and canonical_key("IO Processor", "flight_controller") is None  # a chip on any part, never a no-load current (CAT-028)
    remark = "ICM-42688-P / BMI088 (BMI055 discontinued due to the end of production of the sensor)"
    assert normalise_record({"Accel/Gyro": remark}, "flight_controller") == ({"imus": ["ICM-42688-P", "BMI088"]}, {"Accel/Gyro": remark})
    assert normalise_record({"Gyro": "ICM42688P, ICM42688P"}, "flight_controller") == ({"imus": ["ICM42688P", "ICM42688P"]}, {})  # two identical sensors are two


def test_imu_statements_as_the_real_board_pages_state_them():
    """`imu_names`, which every parser shares: a remark in brackets is no sensor, so the sensors are read without it and the statement stays
    in unmapped; the statement is read only when every name it gives is one sensor's part number, after its maker's name at most, so a
    count, a version, an alternative or a word that names no sensor leaves it unread and kept, never a wrong list. Every value here is
    quoted from a page saved under catalog_data/raw/ on 2026-11-07, unless its comment gives another date. On the firmware projects' board
    pages the generic reading is left out of the record anyway (firmware_boards keeps mass and dimensions only); on a maker's own page it
    is the record's IMU list."""
    assert imu_names("BMI088 (BMI055 discontinued due to the end of production of the sensor)") == ["BMI088"]  # Holybro Pixhawk 6C
    assert imu_names("BMI270 (SPI)") == ["BMI270"]  # ArduPilot CrazyF405
    assert imu_names("(3) ICM20948, ICM20649, ICM20602") == ["ICM20948", "ICM20649", "ICM20602"]  # PX4 Cube Yellow: the list's count is no sensor
    assert imu_names("Bosch BMI088 (SPI), InvenSense ICM-42688P (SPI)") == ["Bosch BMI088", "InvenSense ICM-42688P"]  # PX4 AMOVLAB FlyCore: a maker's name stays
    assert imu_names("InvenSense ICM-45686 (SPI3, inside the CubeNode module)") == ["InvenSense ICM-45686"]  # PX4 NWBlue Pro H757
    assert imu_names("ADIS16470 (±40g, Vibration Isolated, Industrial IMU)") == ["ADIS16470"]  # PX4 Pixhawk 6X Pro
    assert imu_names("MPU-9250") == ["MPU-9250"] and imu_names("SCH16T") == ["SCH16T"]  # ArduPilot and PX4 ThePeach K1, PX4 CUAV X25 Super
    # a count, a version or an alternative: the names would not be the board's sensors as stated, so nothing is read
    assert imu_names("IIM42652 (x2)") == []  # PX4 CUAV X25 EVO: two sensors, never one
    assert imu_names("ICM-42688-P*2(Version1), BMI270*2(Version2)") == []  # PX4 X-MAV AP-H743R1: two versions' sensors, never one board's
    assert imu_names("ICM-20649 or BMI088") == []  # PX4 NXP MR-VMU-RT1176 and Pixhawk 6X-RT: one sensor or the other, so neither is read
    assert imu_names("ICM42688*2") == []  # iFlight Borg H7 flight controller and stack: two sensors, never a sensor named 'ICM42688*2'
    assert imu_names("ICM42688 x 2 (SPI1 & SPI4)") == []  # ArduPilot TBS Lucid H7 Wing
    assert imu_names("2x ICM42688, ICM42652") == []  # ArduPilot YJUAV A6Ultra
    assert imu_names("two ICM42688-P(SPI), one ICM40605(SPI)") == []  # ArduPilot MakeFlyEasy PixPilot V3, V6 and V6PRO
    assert imu_names("Dual InvenSense ICM-42670-P (on SPI4)") == []  # PX4 CBUnmanned H753 SOM
    assert imu_names("Twin (orthogonal) ICM-42688") == []  # Orqa H7 WingCore (saved 2026-11-09): two sensors, never one named 'Twin ICM-42688'
    # a word that names no sensor: a function, a feature or an answer
    assert imu_names("Invensense ICM-20948 / Gyro / Mag (? KHz)") == []  # ArduPilot Pixracer Pro
    assert imu_names("TDK InvenSense ICM-42688P (primary) + Bosch BMI088 accel/gyro (secondary)") == []  # PX4 Corvon 743v2
    assert imu_names("YES/Optional") == [] and imu_names("10DOF") == []  # PX4 MindRacer ('IMU isolation', 'IMU')
    assert imu_names("Bus") == []  # PX4 ARK V6X-RT
    assert imu_names("100-level gyro support") == []  # CNHL's Scania S730 RC truck page ('Gyro'): a feature, no sensor
    assert normalise_record({"Accel/Gyro": "IIM42652 (x2)"}, "flight_controller") == ({}, {"Accel/Gyro": "IIM42652 (x2)"})
    assert normalise_record({"Gyro": "ICM42688*2"}, "flight_controller") == ({}, {"Gyro": "ICM42688*2"})  # unread, kept visible
    assert normalise_record({"Gyro": "BMI270 (SPI)"}, "flight_controller") == ({"imus": ["BMI270"]}, {"Gyro": "BMI270 (SPI)"})
    assert normalise_record({"Gyro": "MPU6000"}, "flight_controller") == ({"imus": ["MPU6000"]}, {})  # a plain name: read whole, nothing kept aside


def test_barometer_statements_give_the_fact_and_keep_the_part_name():
    """has_baro holds the fact only: the part name and any value not read stay in unmapped. The fact is read only from a bare key, one of
    the keys the saved pages use ('Barometer', 'Barometers', 'Baro'; every parser alike), and a bare answer ('yes', part numbers alone,
    'no', 'none'), so a remark, a negation or a condition anywhere in the value, brackets included, leaves the field unread whatever part
    number it names; a negative or empty answer ('None', 'No', 'N/A') is never True. The real pages that state each answer are read in
    tests_scrape/test_gitbook.py."""
    assert normalise_record({"Barometer": "MS5611"}, "flight_controller") == ({"has_baro": True}, {"Barometer": "MS5611"})
    assert normalise_record({"Baro": "SPL06-001"}, "flight_controller") == ({"has_baro": True}, {"Baro": "SPL06-001"})
    assert normalise_record({"Barometers": "2x DSP310"}, "flight_controller") == ({"has_baro": True}, {"Barometers": "2x DSP310"})  # ArduPilot's spelling
    assert normalise_record({"Barometer": "Yes"}, "flight_controller") == ({"has_baro": True}, {}) and normalise_record({"Barometer": "None"}, "flight_controller") == ({"has_baro": False}, {})
    assert normalise_record({"Baro": "NO"}, "flight_controller") == ({"has_baro": False}, {}) and normalise_record({"Barometer": "No"}, "flight_controller") == ({"has_baro": False}, {})
    assert normalise_record({"Barometer": "N/A"}, "flight_controller") == ({}, {"Barometer": "N/A"})  # iFlight's Borg G4 AIO: absent, never True
    for no in ("None", "none.", "No", "NO", "N/A", "n/a", "-"):
        assert baro_fact(no) is not True, no
    # only a bare key states a fitted barometer: a key that merely starts with one ('Baro (external)', 'Barometric altitude hold', a table's 'Baro?')
    # is no statement of the board's barometer and stays in unmapped, as before the normaliser learned the barometer
    for key in ("Baro (external)", "Barometer (Dual)", "Barometric Pressure Sensor", "Barometric altitude hold", "Barometer type", "Baro?"):
        assert canonical_key(key, "flight_controller") is None and normalise_record({key: "MS5611"}, "flight_controller") == ({}, {key: "MS5611"}), key
    assert canonical_key("BARO") == canonical_key("Barometer:") == canonical_key("Barometers") == "has_baro"
    for fitted in ("ICP-20100", "SPA06-003", "2x MS5611", "MS5611, BMP388", "MS5611 and BMP388", "Yes (MS5611)", "100x MS5611"):  # no cap on the count
        assert baro_fact(fitted) is True, fitted
    # a part number beside a negation, an option, a pad, an external part or any remark is no fitted barometer; a negative answer with a
    # remark is not read either, since the remark may name the variant it speaks of
    for unknown in ("DPS310 (not fitted)", "MS5611 (optional)", "DPS310 pads unpopulated", "Pads for DPS310", "Supports external MS5611", "Optional BMP280", "MS5611 (SPI)",
                    "Yes (optional)", "none (DPS310 pads unpopulated)", "No (MS5611 removed on the Lite)", "No DPS310 on v1", "none, DPS310 pads unpopulated", "optional",
                    "n/a", "N/A", "not fitted", "without", "-", "NO - Betaflight OSD：IFLIGHT OSD （AT7456E)"):
        assert baro_fact(unknown) is None, unknown
        assert normalise_record({"Barometer": unknown}, "flight_controller") == ({}, {"Barometer": unknown}), unknown


def test_the_flight_controller_keys_name_no_field_on_another_part():
    """'Barometer', 'Barometers', 'Baro', 'FMU Processor' and 'Accel/Gyro', learned on flight-controller pages, name has_baro, mcu and imus,
    which only a flight controller's model holds. On any other part they are no key, as before they were learned: the HTML and PDF routes
    keep every field the normaliser reads (the part's model would then drop it, and its statement with it), so the statement stays in
    unmapped and no provenance names a field the record cannot hold. On a flight controller, or with no category, they are read."""
    stated = {"Barometer": "Yes", "Baro": "MS5611", "Barometers": "None", "FMU Processor": "STM32H743", "Accel/Gyro": "ICM-42688-P"}
    html = ("<ul>" + "".join(f"<li>{k}: {v}</li>" for k, v in {**stated, "Weight": "20g"}.items()) + "</ul>").encode()
    text = "\n".join(f"{k}: {v}" for k, v in {**stated, "Weight": "20g"}.items())  # the same statements as a PDF's text
    for category in ("gps", "sensor", "compute", "esc", "vtx", "stack", "pdb"):
        cap = RawCapture(url=f"https://docs.example.invalid/{category}/zz.html", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="e" * 64, path="/tmp/zz.html")
        rec = ingest_capture(cap, html, category, "SAMPLE", "ZZ", "SAMPLE Maker", PublisherClass.MANUFACTURER)
        assert rec.fields == {"mass_g": 20.0} and rec.unmapped == stated and set(rec.to_component_dict()["provenance"]) == {"mass_g"}, category
        assert normalise_record(spec_pairs_from_text(text), category) == ({"mass_g": 20.0}, stated), category  # the PDF route's reading
        assert all(canonical_key(k, category) is None for k in stated) and canonical_key("Barometer type", category) is None, category
    # the page of the review: a bare answer on a GPS module's, a sensor's or a companion computer's page is kept as stated, and the GPS
    # record is a valid record without it
    for category in ("gps", "sensor", "compute"):
        cap = RawCapture(url=f"https://docs.example.invalid/{category}/zz.html", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="e" * 64, path="/tmp/zz.html")
        for answer in ("Yes", "No", "None"):
            rec = ingest_capture(cap, f"<ul><li>Barometer: {answer}</li><li>Weight: 20g</li></ul>".encode(), category, "SAMPLE", "ZZ", "SAMPLE Maker", PublisherClass.MANUFACTURER)
            assert rec.fields == {"mass_g": 20.0} and rec.unmapped == {"Barometer": answer} and set(rec.to_component_dict()["provenance"]) == {"mass_g"}, (category, answer)
            if category == "gps":
                comp = parse_component(rec.to_component_dict())
                assert set(comp.provenance) == {"mass_g"} and "Barometer" in comp.notes, answer  # the statement stays in the record's notes
    md = parse_markdown_page("* Barometer: Yes\n* Accel/Gyro: ICM-42688-P\n* Weight: 12g\n", "gps", "SAMPLE", "ZZ")
    assert md.fields == {"mass_g": 12.0} and md.unmapped == {"Barometer": "Yes", "Accel/Gyro": "ICM-42688-P"}  # the Markdown route alike
    # on a flight controller the keys are read; with no category, or a name that is no category, too
    fc_cap = RawCapture(url="https://docs.example.invalid/fc/zz.html", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="e" * 64, path="/tmp/zz.html")
    fc = ingest_capture(fc_cap, b"<ul><li>Barometer: Yes</li><li>FMU Processor: STM32H743</li><li>Accel/Gyro: ICM-42688-P</li><li>Weight: 20g</li></ul>", "flight_controller",
                        "SAMPLE", "ZZ", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    assert fc.fields == {"has_baro": True, "mcu": "STM32H743", "imus": ["ICM-42688-P"], "mass_g": 20.0} and fc.unmapped == {}
    assert all(canonical_key(k) == canonical_key(k, "not-a-category") == f for k, f in (("Barometer", "has_baro"), ("FMU Processor", "mcu"), ("Accel/Gyro", "imus")))


def test_gitbook_dialect_code_blocks_html_tables_and_escapes():
    page = """> For the complete documentation index, see [llms.txt](https://docs.example.invalid/llms.txt).

# QQ-1

{% tabs %}
{% tab title="Specs" %}
* Dimensions: 30 \\* 30 \\* 8 mm
* **Weight**: 6.5g
* Processor: [STM32H743](https://www.st.com/stm32h743)
  * Clock: 480MHz
* See https://docs.example.invalid/qq-1 for more
{% endtab %}
{% endtabs %}

```ini
Weight: 999g
```

<table data-header-hidden><thead><tr><th></th><th></th></tr></thead><tbody><tr><td>UARTs</td><td>6</td></tr><tr><td>Mounting</td><td>20x20mm</td></tr></tbody></table>

1. Barometer: BMP280
"""
    st = statements(page)
    assert ("Dimensions", "30 * 30 * 8 mm") in st and ("Weight", "6.5g") in st and ("Processor", "STM32H743") in st and ("Barometer", "BMP280") in st
    assert ("UARTs", "6") in st and ("Mounting", "20x20mm") in st  # the embedded HTML table, read by the HTML table parser
    assert not any(v == "999g" for _, v in st) and not any(k.startswith("See") for k, _ in st)  # a code block is not read; a bare URL is no key
    read = parse_markdown_page(page, "flight_controller", "SAMPLE", "QQ-1")
    assert read.fields == {"dims": {"l_mm": 30.0, "w_mm": 30.0, "h_mm": 8.0}, "mass_g": 6.5, "mcu": "STM32H743", "uarts": 6, "mount_mm": "20x20", "has_baro": True}
    assert read.unmapped == {"Clock": "480MHz", "Barometer": "BMP280"}  # a sub-item is its own statement, never joined to the processor's value; the barometer's part name stays


def test_markdown_capture_is_routed_and_its_derivation_recorded(tmp_path):
    assert Derivation.PARSED_MARKDOWN.value == "parsed_markdown" and DERIVATION_PENALTY[Derivation.PARSED_MARKDOWN] == DERIVATION_PENALTY[Derivation.PARSED_HTML] == 0
    assert relative_uncertainty(PublisherClass.MANUFACTURER, Derivation.PARSED_MARKDOWN) == relative_uncertainty(PublisherClass.MANUFACTURER, Derivation.PARSED_HTML)
    assert is_markdown("text/markdown; charset=utf-8") and is_markdown("text/plain", "https://raw.example.invalid/README.md") and is_markdown(None, None, "/tmp/page.md")
    assert not is_markdown("text/html", "https://github.example.invalid/blob/README.md") and not is_markdown("text/plain", "https://x.example.invalid/a.txt")
    cap = RawCapture(url="https://docs.example.invalid/motors/xy-2207.md", fetched_at=date(2026, 11, 7), content_type="text/markdown; charset=utf-8", sha256="a" * 64, path="/tmp/xy-2207.md")
    rec = ingest_capture(cap, MOTOR_MD.encode(), "motor", "SAMPLE", "XY-2207", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    assert rec.derivation == Derivation.PARSED_MARKDOWN and rec.fields["kv"] == 1750 and len(rec.thrust_tables) == 1 and rec.unmapped["Weight (with packaging)"] == "999g"
    assert rec.notes == [QUALIFIED + "Weight (with packaging)"] and rec.field_derivation == {}
    d = rec.to_component_dict()
    assert d["provenance"]["kv"] == {"source_id": rec.source.id, "derivation": "parsed_markdown", "retrieved_at": "2026-11-07"}  # no derived_from or note on a stated figure
    comp = parse_component(d)
    assert comp.is_sourced({rec.source.id: rec.source.publisher_class}) and comp.provenance["mass_g"].derivation == Derivation.PARSED_MARKDOWN
    assert comp.thrust_tables[0].provenance.derivation == Derivation.PARSED_MARKDOWN and comp.provenance["mass_g"].retrieved_at == date(2026, 11, 7)
    # the value worked out from stated figures (no readable maximum current: the largest tabulated current) carries derivation computed,
    # what it was derived from and how, and is graded as computed
    na = RawCapture(url="https://docs.example.invalid/motors/xy-2207-na.md", fetched_at=date(2026, 11, 7), content_type="text/markdown", sha256="d" * 64, path="/tmp/xy-2207-na.md")
    rec4 = ingest_capture(na, MOTOR_MD.replace("Max Current | 38A", "Max Current | n/a").encode(), "motor", "SAMPLE", "XY-2207", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    assert rec4.fields["max_current_a"] == 36.2 and rec4.field_derivation == {"max_current_a": Derivation.COMPUTED} and rec4.field_derived_from == {"max_current_a": ["thrust_tables"]}
    comp4 = parse_component(rec4.to_component_dict())
    p = comp4.provenance["max_current_a"]
    assert p.derivation == Derivation.COMPUTED and p.derived_from == ["thrust_tables"] and p.note.startswith("max_current_a 36.2 computed: the largest current in the page's thrust tables")
    assert comp4.provenance["kv"].derivation == Derivation.PARSED_MARKDOWN and comp4.provenance["kv"].derived_from == [] and comp4.provenance["kv"].note is None
    assert relative_uncertainty(PublisherClass.MANUFACTURER, Derivation.COMPUTED) > relative_uncertainty(PublisherClass.MANUFACTURER, Derivation.PARSED_MARKDOWN)
    stated = dict(rec4.to_component_dict(), provenance={"max_current_a": {"source_id": "src-other", "derivation": "parsed_html", "retrieved_at": "2026-11-07"}}, max_current_a=40.0)
    merged, _ = merge_candidates([rec4.to_component_dict(), stated], {rec4.source.id: PublisherClass.MANUFACTURER, "src-other": PublisherClass.MANUFACTURER})
    assert merged[0]["max_current_a"] == 40.0 and merged[0]["provenance"]["kv"]["derivation"] == "parsed_markdown"  # a stated figure from another document outranks the computed one
    other = {"id": rec4.component_id(), "category": "motor", "brand": "SAMPLE", "mpn": "XY-2207", "name": "SAMPLE XY-2207", "io_a": 1.1,
             "provenance": {"io_a": {"source_id": "src-other", "derivation": "parsed_html", "retrieved_at": "2026-11-07"}}}
    merged, _ = merge_candidates([other, rec4.to_component_dict()], {rec4.source.id: PublisherClass.MANUFACTURER, "src-other": PublisherClass.MANUFACTURER})
    assert merged[0]["max_current_a"] == 36.2 and merged[0]["io_a"] == 1.1 and merged[0]["provenance"]["max_current_a"]["derived_from"] == ["thrust_tables"]
    plain = RawCapture(url="https://docs.example.invalid/fc/zz-f7.md", fetched_at=date(2026, 11, 7), content_type="text/plain", sha256="b" * 64, path="/tmp/zz-f7.txt")
    rec2 = ingest_capture(plain, FC_MD.encode(), "flight_controller", "SAMPLE", "ZZ-F7", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    assert rec2.derivation == Derivation.PARSED_MARKDOWN and rec2.fields["uarts"] == 6 and "uarts 6 from '6x UARTs'" in rec2.notes  # the content type is not always set
    html = RawCapture(url="https://docs.example.invalid/fc/zz-f7.md", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="c" * 64, path="/tmp/zz-f7.html")
    rec3 = ingest_capture(html, b"<html><body><ul><li>Weight: 9.1g</li></ul></body></html>", "flight_controller", "SAMPLE", "ZZ-F7", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    assert rec3.derivation == Derivation.PARSED_HTML and rec3.fields == {"mass_g": 9.1}  # an HTML answer at a .md URL is HTML
    page = tmp_path / "zz-f7.md"
    page.write_text(FC_MD)
    out = tmp_path / "cand.json"
    assert ingest_main(["file", "--path", str(page), "--url", "https://docs.example.invalid/fc/zz-f7.md", "--category", "flight_controller", "--brand", "SAMPLE",
                        "--mpn", "ZZ-F7", "--publisher", "SAMPLE Maker", "--out", str(out)]) == 0
    _, comps = read_candidates(out)
    assert comps[0]["uarts"] == 6 and comps[0]["provenance"]["uarts"]["derivation"] == "parsed_markdown"  # the CLI's file command reads a .md file as Markdown


# a flight-controller page that states its mass and size per case variant (synthetic values), beside a condition ('with packaging')
VARIANT_MD = """> For the complete documentation index, see [llms.txt](https://docs.example.invalid/llms.txt).

# QQ-H7 Technical Specification

* Processor: STM32H743
* Accel/Gyro: ICM-42688-P
* Accel/Gyro: BMI088
* 6x UARTs
* Dimensions (Aluminium Case): 80 x 40 x 15 mm
* Dimensions (Plastic Case): 78 x 40 x 14 mm
* Weight (Aluminium Case): 40g
* Weight (Plastic Case): 25g
* Weight (with packaging): 120g
"""


def _variant_capture(url: str = "https://docs.example.invalid/fc/qq-h7.md") -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/markdown; charset=utf-8", sha256="f" * 64, path="/tmp/qq-h7.md")


def test_a_page_that_states_fields_per_variant_gives_one_record_per_variant(tmp_path):
    """`ingest_variants`: a field the page states per variant gives one record per variant, each with the page's shared fields and its own,
    its MPN and name followed by the variant in brackets, its own component id, and a note that starts with the variant key. A page with
    one weight gives one record, and so does a page that names a single variant. The record of the part (`ingest_capture`) holds none of
    the per-variant figures."""
    cap = _variant_capture()
    recs = ingest_variants(cap, VARIANT_MD.encode(), "flight_controller", "SAMPLE", "QQ-H7", "SAMPLE Maker", PublisherClass.MANUFACTURER, name="SAMPLE QQ-H7")
    assert [(r.mpn, r.name) for r in recs] == [("QQ-H7 (Aluminium Case)", "SAMPLE QQ-H7 (Aluminium Case)"), ("QQ-H7 (Plastic Case)", "SAMPLE QQ-H7 (Plastic Case)")]
    alu, plastic = recs
    shared = {"mcu": "STM32H743", "imus": ["ICM-42688-P", "BMI088"], "uarts": 6}
    assert alu.fields == {**shared, "dims": {"l_mm": 80.0, "w_mm": 40.0, "h_mm": 15.0}, "mass_g": 40.0}
    assert plastic.fields == {**shared, "dims": {"l_mm": 78.0, "w_mm": 40.0, "h_mm": 14.0}, "mass_g": 25.0}
    assert alu.component_id() != plastic.component_id() and alu.source is plastic.source and alu.capture is cap and alu.category == plastic.category == "flight_controller"
    assert alu.notes[-1] == ("variant: Aluminium Case (the page states dims, mass_g per variant: Aluminium Case, Plastic Case); read for it: "
                             "'Dimensions (Aluminium Case): 80 x 40 x 15 mm'; 'Weight (Aluminium Case): 40g'; every other field is the page's statement for all variants")
    assert plastic.notes[-1].startswith("variant: Plastic Case (") and "'Weight (Plastic Case): 25g'" in plastic.notes[-1] and "Aluminium Case): 40g" not in plastic.notes[-1]
    # the packaged mass names a condition, never a variant: not read, kept beside every record; a figure read for a variant sits on its own record
    assert alu.unmapped == plastic.unmapped == {"Weight (with packaging)": "120g"} and QUALIFIED + "Weight (with packaging)" in alu.notes
    for r in recs:  # every figure as stated: parsed_markdown, each record valid with its own mass
        comp = parse_component(r.to_component_dict())
        assert comp.mass_g == r.fields["mass_g"] and comp.provenance["mass_g"].derivation == Derivation.PARSED_MARKDOWN and comp.provenance["imus"].derivation == Derivation.PARSED_MARKDOWN
    # the record of the part: none of the per-variant figures, which stay in unmapped, and a note that names the variants
    part = ingest_capture(cap, VARIANT_MD.encode(), "flight_controller", "SAMPLE", "QQ-H7", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    assert part.fields == shared and part.unmapped["Weight (Aluminium Case)"] == "40g" and part.unmapped["Dimensions (Plastic Case)"] == "78 x 40 x 14 mm"
    assert part.notes[-1] == "the page states dims, mass_g per variant (Aluminium Case, Plastic Case): one record per variant; not read for the part, the statements kept in unmapped"
    # a page with one weight gives one record, the part's; so does a page that names one variant only (its statement not read)
    one = ingest_variants(cap, b"* Processor: STM32H743\n* Weight: 30g\n* Weight (with packaging): 90g\n", "flight_controller", "SAMPLE", "QQ-H7", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    assert [(r.mpn, r.fields) for r in one] == [("QQ-H7", {"mcu": "STM32H743", "mass_g": 30.0})]
    lone = ingest_variants(cap, b"* Weight (Aluminium Case): 40g\n", "flight_controller", "SAMPLE", "QQ-H7", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    assert [(r.mpn, r.fields, r.unmapped) for r in lone] == [("QQ-H7", {}, {"Weight (Aluminium Case)": "40g"})]
    html = RawCapture(url="https://docs.example.invalid/fc/qq-h7.html", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="9" * 64, path="/tmp/qq-h7.html")
    assert len(ingest_variants(html, b"<ul><li>Weight (Aluminium Case): 40g</li><li>Weight (Plastic Case): 25g</li></ul>", "flight_controller", "SAMPLE", "QQ-H7",
                               "SAMPLE Maker", PublisherClass.MANUFACTURER)) == 1  # the HTML parser keeps its own rules: one record
    # the engine's file command writes one candidate per variant
    page = tmp_path / "qq-h7.md"
    page.write_text(VARIANT_MD)
    out = tmp_path / "variants.json"
    assert ingest_main(["file", "--path", str(page), "--url", "https://docs.example.invalid/fc/qq-h7.md", "--category", "flight_controller", "--brand", "SAMPLE",
                        "--mpn", "QQ-H7", "--publisher", "SAMPLE Maker", "--out", str(out)]) == 0
    _, comps = read_candidates(out)
    assert [(c["mpn"], c["mass_g"]) for c in comps] == [("QQ-H7 (Aluminium Case)", 40.0), ("QQ-H7 (Plastic Case)", 25.0)] and comps[0]["id"] != comps[1]["id"]


def test_a_document_linked_from_a_variant_page_is_read_once_per_variant():
    """`variant_names` gives the variants a page's records describe, as the spec refresh files them with the page's documents, and
    `for_variants` reads such a document once per variant: each copy carries the document's fields, unmapped statements and source under
    the variant's MPN and name, so its figures land on the variant's component id, with a note that starts with the variant key. A record of
    one variant already, or no variants, gives the record alone. The datasheet here is a synthetic HTML page."""
    recs = ingest_variants(_variant_capture(), VARIANT_MD.encode(), "flight_controller", "SAMPLE", "QQ-H7", "SAMPLE Maker", PublisherClass.MANUFACTURER, name="SAMPLE QQ-H7")
    names = variant_names(recs)
    assert names == [{"variant": "Aluminium Case", "mpn": "QQ-H7 (Aluminium Case)", "name": "SAMPLE QQ-H7 (Aluminium Case)"},
                     {"variant": "Plastic Case", "mpn": "QQ-H7 (Plastic Case)", "name": "SAMPLE QQ-H7 (Plastic Case)"}] and [r.variant for r in recs] == ["Aluminium Case", "Plastic Case"]
    assert variant_names([ingest_capture(_variant_capture(), VARIANT_MD.encode(), "flight_controller", "SAMPLE", "QQ-H7", "SAMPLE Maker", PublisherClass.MANUFACTURER)]) == []
    sheet_cap = RawCapture(url="https://docs.example.invalid/files/qq-h7.html", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="8" * 64, path="/tmp/qq-h7-sheet.html")
    sheet = ingest_capture(sheet_cap, b"<ul><li>Mounting: 30.5x30.5mm</li><li>Weight: 40g</li><li>Colour: black</li></ul>", "flight_controller", "SAMPLE", "QQ-H7", "SAMPLE Maker",
                           PublisherClass.MANUFACTURER, name="SAMPLE QQ-H7")
    copies = for_variants(sheet, names, "https://docs.example.invalid/fc/qq-h7.md")
    assert [(c.mpn, c.name, c.variant) for c in copies] == [(n["mpn"], n["name"], n["variant"]) for n in names]
    assert [c.component_id() for c in copies] == [r.component_id() for r in recs]  # the page's components
    for c in copies:
        assert c.fields == {"mount_mm": "30.5x30.5", "mass_g": 40.0} and c.unmapped == {"Colour": "black"} and c.source is sheet.source and c.derivation == Derivation.PARSED_HTML
        assert c.notes[-1] == (f"variant: {c.variant} (the page that links this document, https://docs.example.invalid/fc/qq-h7.md, states fields per variant: Aluminium Case, "
                               "Plastic Case); every field is this document's statement for the whole part, the same for all variants")
        assert c.fields is not sheet.fields and c.notes is not sheet.notes  # each copy owns its containers
    assert sheet.mpn == "QQ-H7" and sheet.variant is None and sheet.notes == []  # the document's own record is unchanged
    assert for_variants(sheet, []) == [sheet] and for_variants(recs[0], names) == [recs[0]]
    assert for_variants(sheet, names)[0].notes[-1].startswith("variant: Aluminium Case (the page that links this document states fields per variant: ")


def test_a_condition_or_a_role_names_no_variant():
    """`variant_of`: a qualifier names a variant only in the words a publisher uses for one (a version or revision mark, a size or grade
    word, a name ending in case, housing, version, edition, model, type or kit), never when it names a condition or a role (`is_condition`:
    an opening word of the closed list, a measurement figure, a chemistry); any other qualifier makes no variant, so at worst a figure stays
    unread and a page is never split into records it does not describe. Fields per variant must all name the same variants; a plain
    statement and a count line speak of the part; a variant whose statements disagree has no figure of that field; a motor whose variants
    state their own maximum current takes none from the thrust tables."""
    for q in ("with packaging", "without case", "incl. cable", "w/o case", "bare", "approx.", "max", "per arm", "pair", "primary", "secondary", "internal", "external",
              "@10V", "10A", "4S", "6S LiPo", "2.4GHz", "5000 rpm", "100%", "2 pcs", "x2", "LiPo", "worst case", "optional"):
        assert is_condition(q) and variant_of(f"Weight ({q})") is None, q
    for q in ("Aluminum Case", "Plastic Case", "v2", "V1.5", "Version 2", "Rev 8", "Rev A", "Mini", "Pro", "Lite V2", "Standard Version", "CAN Edition", "Full Kit"):
        assert not is_condition(q) and variant_of(f"Weight ({q})") == q, q
    for q in ("FC", "ESC", "front", "SPI", "F405", "M", "case", "VTX"):  # a sub-part, a position, an interface, a model code or a size letter alone: no variant
        assert variant_of(f"Weight ({q})") is None, q
    assert key_qualifier("Max Current (6S)") == "6S" and key_qualifier("Max Current (180s)") is None  # a cell count is no rating time
    assert variant_of("Weight (Plastic Case)") == "Plastic Case" and variant_of("Weight (with packaging)") is None and variant_of("Weight (g)") is None and variant_of("Weight") is None
    # two conditions, two roles, two cell counts, a stack's two boards: no variant, and no figure of the part
    for stmts, category in (([("Weight (bare)", "28g"), ("Weight (with cable)", "33g")], "motor"), ([("Gyro (primary)", "ICM-42688-P"), ("Gyro (secondary)", "BMI088")], "flight_controller"),
                            ([("Max Current (4S)", "30A"), ("Max Current (6S)", "35A")], "motor"), ([("Weight (FC)", "8g"), ("Weight (ESC)", "12g")], "stack")):
        st = normalise_statements(stmts, category)
        assert st.fields == {} and st.variants == {} and st.unmapped == dict(stmts) and st.notes == [QUALIFIED + ", ".join(k for k, _ in stmts)], stmts
    # fields stated for different sets of variants: none is read per variant, every statement kept
    st = normalise_statements([("Weight (Mini)", "5g"), ("Weight (Standard)", "8g"), ("Gyro (v1)", "MPU6000"), ("Gyro (v2)", "BMI270")], "flight_controller")
    assert st.variants == {} and st.fields == {} and len(st.unmapped) == 4 and st.notes[0] == (
        "statements per variant name different variants, so no field is read per variant (kept in unmapped): mass_g for Mini, Standard; imus for v1, v2")
    # a plain statement speaks of the part: beside it the variants' statements are not read and no variant is made
    st = normalise_statements([("Weight", "40g"), ("Weight (Plastic Case)", "25g"), ("Weight (Aluminium Case)", "40g")], "flight_controller")
    assert st.fields == {"mass_g": 40.0} and st.variants == {} and st.unmapped == {"Weight (Plastic Case)": "25g", "Weight (Aluminium Case)": "40g"}
    # one variant's statements disagree: that variant has no mass, the other keeps its own
    st = normalise_statements([("Weight (Aluminium Case)", "40g"), ("Weight (Aluminium Case)", "41g"), ("Weight (Plastic Case)", "25g")], "flight_controller")
    assert {v: x.fields for v, x in st.variants.items()} == {"Aluminium Case": {}, "Plastic Case": {"mass_g": 25.0}}
    assert "not read, the page's statements disagree (kept in unmapped): mass_g for Aluminium Case (Weight (Aluminium Case): 40g; Weight (Aluminium Case): 41g)" in st.notes
    # a count line speaks of the part as a plain statement does: the field is read from it, not per variant; with no field left per variant, one record
    page = parse_markdown_page("* UARTs (v1): 5\n* UARTs (v2): 6\n* 6x UARTs\n", "flight_controller", "SAMPLE", "ZZ")
    assert page.fields == {"uarts": 6} and page.variants == {} and page.unmapped == {"UARTs (v1)": "5", "UARTs (v2)": "6"}
    assert "uarts not read per variant, the count line '6x UARTs' states it for the part (kept in unmapped): UARTs (v1): 5; UARTs (v2): 6" in page.notes
    # each variant states its own maximum current: the largest tabulated current stands in for none
    motor = parse_markdown_page(MOTOR_MD.replace("Max Current | 38A", "Max Current (v1) | 38A |\n| Max Current (v2) | 40A"), "motor", "SAMPLE", "XY-2207")
    assert "max_current_a" not in motor.fields and motor.computed == {} and {v: x.fields for v, x in motor.variants.items()} == {"v1": {"max_current_a": 38.0}, "v2": {"max_current_a": 40.0}}
    assert len(motor.tables) == 1 and motor.fields["kv"] == 1750  # the thrust table and every other field are the page's, for both variants


def test_no_figure_is_capped_or_read_from_inside_another():
    """A count, a voltage and a propeller size are read at any length (CLAUDE.md rule 2), and a figure never starts or ends inside a longer
    number: '120x40' is no '20x40', '1000V' is 1000 V, '128 PWM servo outputs' is 128, a blade count is read whole."""
    assert heading_setting("Thrust test: 100.8V 120x40") == (100.8, (120.0, 40.0, None))
    assert heading_setting("1000V 30x10") == (1000.0, (30.0, 10.0, None))
    assert heading_setting("Thrust test: 16.8V 5.1x4.6x3") == (16.8, (5.1, 4.6, 3)) and heading_setting("Thrust test: 22.2V 10x4.5x12") == (22.2, (10.0, 4.5, 12))
    assert heading_setting("Thrust test: 48V P15x5") == (48.0, (15.0, 5.0, None)) and heading_setting("Specification") == (None, None)  # a maker's letter may touch the size
    page = """### Thrust test: 100.8V 120x40

| Throttle | Thrust (g) | Current (A) |
| --- | --- | --- |
| 50% | 52000 | 60 |
| 100% | 120000 | 180 |

### 1000V 30x10

| Throttle | Thrust (g) | Current (A) |
| --- | --- | --- |
| 50% | 5000 | 6 |
| 100% | 12000 | 18 |
"""
    tables = parse_markdown_page(page, "motor", "SAMPLE", "BIG").tables
    assert [(t["voltage_v"], t["prop_diameter_in"], t["prop_pitch_in"]) for t in tables] == [(100.8, 120.0, 40.0), (1000.0, 30.0, 10.0)]
    assert [p["thrust_g"] for p in tables[0]["points"]] == [52000, 120000] and [p["current_a"] for p in tables[1]["points"]] == [6, 18]
    counts, notes = port_counts(["128 PWM servo outputs", "100 general purpose serial ports", "120 CAN buses"])
    assert (counts["motor_outputs"].n, counts["uarts"].n, counts["can_ports"].n, notes) == (128, 100, 120, [])
    assert parse_markdown_page("* 128x UARTs\n", "flight_controller", "SAMPLE", "ZZ").fields == {"uarts": 128}
    assert port_counts(["3.3V output", "5.0 A max"]) == ({}, [])  # a decimal is no count
    assert statements("1000. Weight: 5g\n") == [("Weight", "5g")]  # an ordered list item at any number
