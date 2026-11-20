"""Firmware projects as a source of flight-controller facts (publisher class firmware_project).

* Betaflight targets in both repository layouts: the unified targets (github.com/betaflight/unified-targets,
  configs/default/<MFR>-<BOARD>.config, Betaflight 4.0 to 4.4) and the config headers of betaflight/config
  (configs/<MFR>/<BOARD>/config.h, Betaflight 4.5+). Both state the board's resources: motor outputs and pins, UARTs,
  gyro and MCU, and the barometer, OSD chip and blackbox device the file wires (CAT-016, CAT-029). Neither names the IMU:
  a USE_GYRO_*, USE_ACC_* or USE_ACCGYRO_* define is a driver the build supports, not the sensor the board carries, one
  driver as much as several (the NERO header declares the MPU6500 driver, the board's unified target the ICM20602), so the
  drivers and the wired gyros are the reason no IMU is filed (`imus_unread`, CAT-048).
  `betaflight_target_format` tells the layouts apart and `parse_betaflight_target` dispatches.
* ArduPilot's autopilot index (ardupilot.org/copter/docs/common-autopilots.html) and PX4's flight
  controller index (docs.px4.io/main/en/flight_controller/): which boards each firmware supports;
  every board on either list accepts MAVLink offboard commands (CAT-017). Per-board pages give
  UART and output counts in prose; `board_page_facts` reads the usual phrasings, each count within one statement and as one
  whole number (CAT-028), and the IMU part numbers, whole and once per sensor, or none when the page names alternatives,
  versions or several products' sensors (CAT-048).
All parsers work on saved text/HTML; nothing here touches the network.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

_RES = re.compile(r"^resource\s+([A-Z_0-9]+)\s+(\d+)\s+(\S+)", re.MULTILINE)
_SET = re.compile(r"^set\s+([a-z0-9_]+)\s*=\s*(\S+)", re.MULTILINE)

# betaflight/config headers: one `#define NAME VALUE` per fact; a trailing backslash continues a macro on the next line
_DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_][A-Za-z0-9_]*)(?:[ \t]+([^\n\\]*?))?[ \t]*\\?[ \t]*$", re.MULTILINE)
_PIN = re.compile(r"^P([A-K])(\d{1,2})$")  # the header's pin names: PB6 is port B pin 6, which the CLI calls B06
_MOTOR_PIN = re.compile(r"MOTOR(\d+)_PIN")
_UART_PIN = re.compile(r"((?:LP)?UART\d+)_(?:TX|RX)_PIN")
_SENSOR_DEFINE = re.compile(r"USE_(?:GYRO|ACC|ACCGYRO)(?:_SPI|_I2C)?_([A-Z0-9]+)")
_GYRO_PIN = re.compile(r"GYRO_(\d)_(?:CS|EXTI)_PIN")
_HEADER_MARK = re.compile(r"^[ \t]*#[ \t]*define[ \t]+(?:BOARD_NAME|FC_TARGET_MCU|MANUFACTURER_ID)\b", re.MULTILINE)
_UNIFIED_MARK = re.compile(r"^(?:board_name|manufacturer_id|resource)\s+\S|^#\s*Betaflight\s*/", re.MULTILINE)
# the resources that wire a flash chip or an SD card slot in a unified target, and the pins a header names for them; SDCARD_SPI_CS_PIN is the pin
# a unified target calls SDCARD_CS (SPEEDYBEEF405V4: PC14 and C14). FLASH_SPI_INSTANCE and SDCARD_SPI_INSTANCE are bus assignments, USE_FLASH* and
# USE_SDCARD* driver declarations; neither names a device on its own.
_BLACKBOX_RESOURCES = frozenset({"FLASH_CS", "SDCARD_CS", "SDCARD_DETECT"})
_BLACKBOX_PINS = ("FLASH_CS_PIN", "SDCARD_SPI_CS_PIN", "SDCARD_DETECT_PIN")

# board pages: the phrasings firmware projects use for counts. A count phrase is read whole, with what is written against its number: the
# numbers and pluses before it ('8+5 PWM output', PX4's ThePeach K1 page; '8+5+1 PWM outputs'), group 1, make it a sum, a number and a point
# ('6.5x UARTS', ArduPilot's Matek F765-WSE page), group 2, a decimal; either states no one count (`board_page_facts` files a whole count
# only when it equals every sum the page writes); group 3 is the count. Two numbers joined by 'or' are two counts, one per version ('6 or 8
# PWM (Pro only) outputs', ArduPilot's Omnibus F4 Pro page; `_PWM_EITHER`, `_UART_EITHER`, a bracketed remark allowed before the noun). A
# number right after the UART word names a port, so the number before it counts no UARTs ('1 UART 4', the Accton Godwit's pages).
# A count beside another version's or product's count is one count per version too: a bracket right after it that gives a number on a
# version or a product's own count (`_PER_VERSION`: '6x PWM outputs (7 on -STD)', ArduPilot's Matek F405 page; '8 motor outputs[4 on
# Mini]', the BLITZ F745 page; 'supports up to 8 PWM outputs(Mini supports 9)', the Orqa F405 page), or a label after a slash that names a
# product before it ('10x PWM outputs/ Mini: 9 PWM outputs', the MicoAir405v2 page). A bracket right after a count that splits it into
# parts, two or more, writes the count as a sum of its own (`_split`: '14x PWM servo outputs (8 from IO, 6 from FMU)', '9x PWM Outputs (8
# Motor Output, 1 LED)'), which the count must equal ('16x PWM servo outputs (8 from IO, 6 from FMU)', the PixPilot-V6PRO page, gives
# none); a part is a number (with or without an 'x') and a word for what it counts, or a device named without a number beside such parts
# ('9x PWM outputs (8 servo/motor + WS2812 LED)', ArduPilot's Kakute H7 Mini page), whose sum is then unknown. A bracket that adds to the
# count makes the phrase a sum ('6x PWM outputs (+4 more on LED port)', the Sparky2 page). A pin range or a list of numbers is no part
# ('8 PWM outputs (1 - 6 on PWM output pins, 7 & 8 on Flex-IO / RCInput port)', the Revo Mini page; '6x UARTs (1,2,3,4,6,7)'), and a
# bracket with one part names a share, not parts ('7x serial ports (3x with hardware flow control)'). The label form, one number after
# the word ('PWM outputs: 16 (8 IO MAIN , 8 FMU AUX )', PX4's Pixhawk 4 page, parts equal to the count), is read with what stands beside
# it in the same way.
# A count under one configuration is one count per configuration as well: a bracket in its statement, before the next count, that gives
# a count when, if or with something enabled (`_CONFIGURED`: 'PWM outputs: 8 FMU outputs (7 when GPIO_IO23 is configured as the buzzer or left unused)',
# PX4's NXP MR-NAVQ95 page), or a statement that opens with 'If' or 'When' (`_CONFIGURATION`: 'If you set BRD_PWM_COUNT to 0 then you
# would have 6 virtual digital pins and still have 8 PWM outputs on the rest of the connector.', ArduPilot's Pixhawk page; 'When it runs
# PX4 firmware, only 8 PWM outputs work.', PX4's CUAV Nora page).
_COUNT_PREFIX = r"(?:((?:\d+\s*\+\s*)+)|(\d+)\s*\.\s*)?"
_PER_VERSION = re.compile(r"\s*[(\[]\s*(?:\d{1,2}\s+on\s+-?[A-Z][\w+-]*|[A-Z][\w+-]*\s*(?:supports?\s+|:\s*)\d{1,2})\s*[)\]]")
_CONFIGURED = re.compile(r"[(（\[]\s*\d{1,2}\s+(?:(?:when|if)\b[^()（）\[\]]*|with\b[^()（）\[\]]*\b(?:enabled|disabled)\b[^()（）\[\]]*)[)）\]]", re.IGNORECASE)
_CONFIGURATION = re.compile(r"\s*(?:if|when)\b", re.IGNORECASE)
_BRACKET = re.compile(r"\s*\(([^()]*)\)")
_ADDED = re.compile(r"\s*\(\s*\+\s*(\d{1,2})\b[^()]*\)")
_PARTS_SPLIT = re.compile(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s*\+\s*")
_PART = re.compile(r"(\d{1,2})\s*x?\s+[A-Za-z]", re.IGNORECASE)
# motor_outputs holds what the page names for motors (DECISIONS 6): a part of a split whose words name motors first ('8 Motor Output',
# '8 servo/motor'; `_PART_MOTOR`) counts motor outputs, and a part that names an LED, a servo or another device ('1 LED', '1 Smart Audio',
# 'WS2812 LED'; `_PART_OTHER`) none; '4 by motor pads' (PX4's SP Racing H7 Extreme page) names where outputs are, not what they drive.
# A whole count is a total of the outputs unless it names motors ('12 motor outputs'), counts a share ('First first 8 PWM outputs of
# CUAV-7-Nano', `_SHARE`), counts outputs beside the ones counted ('10 DShot motor outputs ... plus 2 PWM servo outputs', ArduPilot's
# CORVON743V2 page; `_BESIDE`) or one processor's outputs beside the board's ('The 8 FMU PWM outputs are in 4 groups', `_PROCESSOR`).
# For a UART count, a bracket that lists its ports with a USB port among them counts that port with the UARTs ('6x UARTs (USB,2,3,4,5,8)',
# ArduPilot's SP Racing H7 RF page, whose SERIAL mapping names five UARTs): no count of the board's UARTs (`_USB_PORT`).
# Outputs the page says are connected to the board's own ESC drive motors (`_ESC_MOTORS`: '4 PWM outputs internally connected to its
# 4-in-1 ESC', ArduPilot's BLITZ F7 AIO page; 'first 4 are internally connected to 4in1 45A BLHeli-S ESC', the Beast F7 AIO page); only
# words for outputs stand between the number and 'connected' ('1 telemetry line connected to the onboard ESC' counts no output).
# A statement assigns outputs to an LED or a servo (`_assignment`) when it names them, by name ('PWM12', 'PWM 9', 'M11 / M12', 'PWM 7 and
# 8', a range there, 'M9-13', 'Outputs 9-12'), by ordinal ('9th pwm output', 'the fifth') or by number ('one is used for serial LED', 'two
# outputs are used for servos', 'includes 1 neopixel out'), and gives them to the device: for it, defaulted or configured as or for it, set
# up for it, usable only as it, driving or providing it (`_TO_DEVICE`: 'PWM12 defaults to serial LED', 'M9 is defaulted for serial LED
# strip or can be used as another PWM output'), or the device's output, pin or pad is them ('Serial LED output is PWM9', 'LED pad(PWM
# output 9)'), or a servo output names them ('Servo outputs (Outputs 9-12, marked S1–S4)', ArduPilot's Orbit H743 page). A mark is no
# assignment ('PWM 9 (LED) in group5', 'PWM10 is marked as "LED"'), nor is the device's pad used as an output ('LED output used as PWM10',
# ArduPilot's Matek F405-SE page, whose LED pad is PWM output 10), nor a use shared with motors ('if PWM11 is used for motors or servos').
# A total's own remark, in a bracket or after a comma, that assigns outputs within it is a total less those outputs, computed; a remark
# that names the device and no outputs ('Channels: 13x PWM (including LED)', the TBS Lucid H7 Wing page; '(LED pad near M4)') leaves the
# count in doubt, and so does a statement of the page that assigns outputs within the count beyond the remark's, an output it ties to the
# LED's default among them ('if PWM11 is used for motors or servos, you must re-assign PMW12', ArduPilot's SpeedyBee F405 Wing page;
# `_LED_TIED`). A remark is read clause by clause, split at its commas except before a bare number that goes on a list of outputs. An
# output named past the total ('4x PWM outputs ... (Serial LED output is 5th output)', the SpeedyBee F405 Mini page) stands beside the
# counted ones, not among them. motor_outputs is no required field: a count in doubt files none, with the statements.
_PART_MOTOR = re.compile(r"\d{1,2}\s*x?\s+(?:servo\s*/\s*)?motors?\b", re.IGNORECASE)
_PART_OTHER = re.compile(r"\b(?:LEDs?|neopixel|ws2812|smart\s*audio|buzzer|servos?)\b", re.IGNORECASE)
_SHARE = re.compile(r"\b(?:first|last)\s+$", re.IGNORECASE)
_BESIDE = re.compile(r"\bplus\s+$", re.IGNORECASE)
_PROCESSOR = re.compile(r"\b(?:FMU|IO(?:MCU)?)\b")
_USB_PORT = re.compile(r"(?:^|,)\s*USB\s*(?:,|$)")
_ESC_MOTORS = re.compile(r"\b(?:first\s+)?(\d{1,2})\s+(?:(?:PWM|motors?|DShot|Bi-?Direction\w*|capable|outputs?|are)\s+){0,4}?"
                         r"(?:internally\s+connected\s+(?:to|in(?:to)?)\s+|connected\s+(?:to|in(?:to)?)\s+(?:the\s+|its\s+)?(?:on-?board|integrated|built-in)\s+)"
                         r"[^,.;()]*?\bESC\b", re.IGNORECASE)
_REMARK = re.compile(r"[(（]([^()（）]*)[)）]|,\s*([^,(（]+)")
_CLAUSE_SPLIT = re.compile(r",(?!\s*\d{1,2}(?!\w))")  # a remark's comma, never one before a bare number that goes on a list ('PWM 11, 12')
_DEVICE = r"(?:LEDs?|neopixel|ws2812|servos?)"
_REMARK_DEVICE = re.compile(rf"\b{_DEVICE}\b", re.IGNORECASE)
_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth")
_NUMBERS = ("one", "two", "three", "four", "five", "six")
_NUMBER = rf"(?:\d{{1,2}}|{'|'.join(_NUMBERS)})"
_REF = (rf"\b(?:(?:(?:PWM\s+outputs?|PWM|outputs?|M)\s?\d{{1,2}}(?:\s*[–-]\s*(?:PWM|M)?\s?\d{{1,2}})?(?:\s*(?:,|/|and)\s*(?:PWM|M)?\s?\d{{1,2}}\b)*)"
        rf"|\d{{1,2}}(?:st|nd|rd|th)(?:\s+(?:pwm\s+)?output)?|(?:the\s+)?(?:{'|'.join(_ORDINALS)})(?:\s+output)?)")
_TO_DEVICE = r"(?:for|defaults?\s+to|defaulted\s+(?:to|as)|(?:pre-)?configured\b[^.;]*?\b(?:as|for|to\s+support)|set\s+as|usable\s+as|used\s+as|provides|drives?)"
_ASSIGNED = re.compile(rf"(?P<ref>{_REF})(?:\s*\([^)]*\))?[\s)]*(?:[\w-]+\s+){{0,4}}?\(?\s*{_TO_DEVICE}\s+(?:(?!motor)[\w-]+\s+){{0,3}}?{_DEVICE}\b"
                       rf"|\b{_DEVICE}\s+(?:output|pin|pad)\s*(?:\(\s*(?P<within>{_REF})\s*\)|is\s+(?:the\s+)?(?P<is>{_REF}))"
                       r"|\bservo\s+outputs?\s*\(\s*(?P<servo>outputs?\s+\d{1,2}\s*[–-]\s*\d{1,2})", re.IGNORECASE)
_ASSIGNED_COUNT = re.compile(rf"\b({_NUMBER})\s+(?:(?:PWM\s+)?outputs?\s+)?(?:(?:is|are)\s+)?(?:used\s+for|for|defaulted\s+(?:as|to|for)|set\s+as)\s+(?:(?!motor)[\w-]+\s+){{0,2}}?{_DEVICE}\b"
                             rf"|\b({_NUMBER})\s+(?:[\w-]+\s+)?(?:LEDs?|neopixel|ws2812)\s+out(?:puts?)?\b", re.IGNORECASE)  # 'N PWM servo outputs' counts outputs
_AS_OUTPUT = re.compile(rf"\b{_DEVICE}\s+(?:output|pin|pad)?\s*(?:is\s+)?used\s+as\s+(?:PWM|outputs?|M)\s?\d", re.IGNORECASE)
# an output the page lets drive something else only once the LED output beside it is given another function ('if PWM11 is used for motors
# or servos, you must re-assign PMW12 to a normal PWM output or nothing', ArduPilot's SpeedyBee F405 Wing page; 'If output 11 is to be used,
# then SERVO12_FUNCTION must be changed to “0”', the ATOMRC F405 NAVI Deluxe page): while the LED keeps its default, that output is the LED's too;
# read anywhere in the statement, which is one sentence (`_statements`)
_LED_TIED = re.compile(r"\bif\s+(?:PWM|output)\s?(\d{1,2})\s+is\s+(?:to\s+be\s+)?used\b.*?\b(?:re-?assign|must\s+be\s+changed)", re.IGNORECASE)
_POSITION = re.compile(rf"(\d{{1,2}})(?:\s*[–-]\s*(?:PWM|M)?\s?(\d{{1,2}}))?|\b({'|'.join(_ORDINALS)})\b", re.IGNORECASE)
_UART_WORDS = r"(?:UARTs?|serial ports?|serial interfaces?)"
_UART_QUALIFIERS = r"(?:(?:general[- ]purpose|hardware|hw|full|dedicated)\s+)*"
_UART_COUNT = re.compile(rf"\b{_COUNT_PREFIX}(\d{{1,2}})\s*-?\s*(?:x\s*)?{_UART_QUALIFIERS}{_UART_WORDS}\b(?!\s*\d)", re.IGNORECASE)
_UART_LABEL = re.compile(rf"{_UART_WORDS}\s*[:=]\s*(\d{{1,2}})\b", re.IGNORECASE)
_UART_EITHER = re.compile(rf"\b\d{{1,2}}\s+or\s+\d{{1,2}}\s*-?\s*(?:x\s*)?{_UART_QUALIFIERS}(?:\([^)]*\)\s*)?{_UART_WORDS}\b", re.IGNORECASE)
_SERIAL_MAP = re.compile(r"\bSERIAL(\d)\s*(?:->|=>|→)\s*((?:LP)?US?ART\d+|USB|OTG\d*)\b", re.IGNORECASE)
# the PWM count's noun: 'PWM outputs', 'PWM servo outputs', 'PWM or DShot outputs' and 'PWM/DShot outputs' (ArduPilot's DAKEFPV F405 and
# TAKER H743 BT pages), 'PWM / Servo outputs' (PX4's Pixhawk-2 page), 'PWM motor outputs' (PX4's AEDROX H7 page), 'motor outputs', each
# after one processor's name ('8 IOMCU PWM servo outputs', ArduPilot's Pixhack V5 page) or after 'configured' ('5 configured PWM outputs',
# the BotWing F405 page), and 'servo/motor outputs' (the CHUCK page), a total that names no motors alone (`_SERVO_MOTOR`); 'channels' and
# 'outputting channels' (PX4's PilotPi page) for 'outputs'; a count written '13s' as the AET-H743-Basic page writes it. A total written as
# outputs alone, 'supports up to 11 outputs' (the Resolute H7 page), is read as a total too (`_BARE_TOTAL`), and so is a statement that is
# a count of outputs and nothing else ('6 Outputs', the PocketBeagle 2 page; `_BARE_COUNT`), and 'Channels: 13x PWM (including LED)' (the
# TBS Lucid H7 Wing page) before a remark that names an output or the device (`_PWM_X`; '2x PWM (camera control)' counts no outputs). A
# count after a number and a dash or 'to' is a range ('8-13 PWM servo outputs', PX4's Durandal page): one count per configuration (`_RANGE`).
_PWM_NOUN = r"(?:(?:FMU|IO(?:MCU)?)\s+)?(?:PWM\s*(?:(?:/|or)\s*B?DShot\w*\s*)?(?:/?\s*(?:servo|motor)\s*)?|motor\s*)"
_SERVO_MOTOR = re.compile(r"servo\s*/\s*motor|motor\s*/\s*servo", re.IGNORECASE)  # outputs for a servo or a motor: no count of motors alone
_PWM_COUNT = re.compile(rf"\b{_COUNT_PREFIX}(\d{{1,2}})s?\s*-?\s*(?:x\s*)?(?:configured\s+)?(?:{_PWM_NOUN}|(?:{_SERVO_MOTOR.pattern})\s*)"
                        r"(?:outputs?|channels?|outputting\s+channels)\b", re.IGNORECASE)
_BARE_TOTAL = re.compile(r"\bup to (\d{1,2}) outputs\b", re.IGNORECASE)
_BARE_COUNT = re.compile(r"^\s*(\d{1,2})\s*x?\s*outputs\s*$", re.IGNORECASE)
_PWM_X = re.compile(rf"\b(\d{{1,2}})\s*x\s*PWM\b(?=\s*[(（][^()（）]*(?:\b{_DEVICE}\b|\boutputs?\b|\bPWM\s?\d))", re.IGNORECASE)
_RANGE = re.compile(r"\b\d{1,2}\s*(?:[-–]|to)\s*$", re.IGNORECASE)
_PWM_LABEL = re.compile(r"(?:PWM|motor)\s*(?:servo\s*)?(?:outputs?|channels?)\s*[:=]\s*(\d{1,2})\b", re.IGNORECASE)
_PWM_EITHER = re.compile(rf"\b\d{{1,2}}\s+or\s+\d{{1,2}}\s*-?\s*(?:x\s*)?{_PWM_NOUN}(?:\([^)]*\)\s*)?(?:outputs?|channels?)\b", re.IGNORECASE)
_MCU_PART = re.compile(r"\b(STM32[A-Z]\d{3}\w*|AT32F\d{3}\w*)\b")
_MCU_FAMILY = re.compile(r"\b(STM32[A-Z]\d)\b")
# an IMU part number, whole: a family's letters and digits in the shapes the saved ArduPilot, PX4 and Betaflight board pages and targets print
# for an accelerometer or gyro (ICM, IIM, MPU, BMI and ADIS with or without a hyphen or a space before the digits, 'ICM-20602', 'ICM 20649',
# 'MPU 6000'; SCH, SCHA, L3GD; ST's LSM names as LSM6DS…, LSM9DS… or LSM303…), then at most one letter suffix, with or without a hyphen before
# it: a capital ('ICM-42688-P', 'ICM-42688P', 'ICM-40609D', 'SCH16T') or a lower-case 'p' ('ICM42688p'), the one lower-case suffix the saved
# pages print. What follows the name ends it: the end of the text, a character that is no letter, digit or hyphen, a hyphen and a lower-case
# word ('ICM-42688-P-based', 'MPU6000-powered'), each of these after an English plural 's' ('dual MPU6000s' names the MPU6000). A name that
# runs on into another letter or digit, or into a hyphen and a capital or digit, is no part number and is not cut down to one: 'ICM2076xx'
# (a family the Cube Black's ArduPilot page writes with wildcards), 'ICM-42688-PC', 'MPU6000a', 'LSM9D' (ArduPilot's Erle-Brain page, in no
# LSM shape). Such a word starts like a part number (`_IMU_WORD`: a family's letters, a digit) and leaves the page's list unread
# (`_imu_doubt`). A misprint of a family's letters ('IMC42688', ArduPilot's Mamba F405 Mini page) is no IMU word at all.
# A name starts a word, or follows a count written against it (`_IMU_START`): '2xICM42688' and '2XICM42688' name the ICM42688 as '2x ICM42688'
# does, so the list is never left short by the count. After any other letter, a digit or an underscore a family's letters are inside another
# word and no IMU word: a firmware define a page quotes ('USE_GYRO_SPI_ICM42688P') names a driver the build compiles in, not a fitted sensor.
_IMU_START = r"(?:\b|(?<=\d[xX]))"
_IMU_FAMILY = r"ICM[- ]?\d{5}|IIM[- ]?\d{5}|MPU[- ]?\d{4}|BMI[- ]?\d{3}|ADIS[- ]?\d{5}|SCHA?\d{2}|L3GD\d{2}|LSM\dDS[A-Z0-9]+|LSM\d{3}[A-Z]+"
_IMU_PART = rf"{_IMU_START}(?:{_IMU_FAMILY})(?:-?(?:[A-Z]|p))?(?=s?(?:$|[^A-Za-z0-9-]|-[a-z]{{2}}|-(?![A-Za-z0-9])))"
_IMU_NAME = re.compile(_IMU_PART)
_IMU_WORD = re.compile(rf"{_IMU_START}(?:ICM|IIM|MPU|BMI|ADIS|SCHA?|L3GD|LSM)[- ]?\d[A-Za-z0-9-]*")
# a part number's digits, then a space and one letter of the kind a suffix is (a capital or 'p'): the suffix may be written apart
# ('ICM 42688 P'), and the name read would lose it. A lower-case 'x' there is a count ('ICM42688 x 2', ArduPilot's TBS Lucid H7 Wing page).
_IMU_SPACED_SUFFIX = re.compile(rf"(?:{_IMU_FAMILY}) (?:[A-Z]|p)\b")
# a board page's statements (`_statements`): the text of each block element, cut into sentences at a full stop, semicolon, exclamation or question
# mark before a space and at a bullet written as text (' * ', ' • '). A table's rows and their groups are no elements of their own here: the
# table is read by its cells (`_statements`' table reader).
_BLOCK_TAGS = frozenset({"p", "li", "ul", "ol", "dl", "dt", "dd", "table", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "div", "section", "blockquote",
                         "pre", "br", "hr", "caption", "figcaption"})
_SENTENCE_END = re.compile(r"(?<=[.;!?])\s+|\s[*•]\s")
# a label: the words before a colon or a full-width colon ('Accel/Gyro: ICM-20689', 'X6 :', 'X6 Pro：', 'V3:BMI270 IMU'). A statement opens with
# one, a list item's or paragraph's lead before its nested list is one ('Sensor Set 1:'), and so are a definition term and a column's header;
# one after a slash stands over the rest of its statement ('BMI088 IMU (accel and gyro)/ Mini: BMI270 IMU'). Words that hold an IMU word are
# a statement about the sensor, not a label ('The IIM-20670 is started last deliberately: its on-chip gyro ...', PX4's ARK V6X-RT page).
_LABEL = re.compile(r"^\s*([^:：]+?)\s*[:：]")
_SLASH_LABEL = re.compile(r"/\s*([^/:：]+?)\s*[:：]")
# a list item's lead may be its own paragraph, a label alone, before the item's nested list or table: PX4's CORVON V5 page writes
# '<li><p><strong>On-board sensors:</strong></p><ul>...'. Such a paragraph stands over the list or table right after it only: text or any
# other block between ends it (PX4's Durandal page: '<p>To build PX4 for this target:</p>', a code block and the heading 'Serial Port
# Mapping' before the port table, which the lead does not label), and the block's own labels stand over what comes after (the CORVON V5
# page's '<p>The GPS ports are:</p><ul>...' labels nothing in its next section). A lead written as text after a nested list stands over
# the blocks after it, in place of the one before ('Mini:<ul>...</ul>Pro:<ul>...</ul>').
_LEAD = re.compile(r"^\s*([^:：]+?)\s*[:：]\s*$")
_NESTED = frozenset({"ul", "ol", "dl", "table"})
# a label names a product when it is a name, every word of it (split at spaces, slashes and brackets) starting with a capital or a digit, and
# one of its words names no sensor's role and no part of one board (`_ROLE_WORD`): the words of the labels the saved ArduPilot and PX4 board
# pages print over a sensor in a name's shape ('Accel/Gyro', 'IMU (Dual)', 'Three IMUs', 'Gyro1', 'On-board Sensors', 'SPI1', 'Compass',
# 'Heater', 'MPU'; 'Gryo' as ArduPilot's Mamba F405 Mini page prints it). The product labels they print: 'CubeOrange+', 'X6 Pro', 'Mini',
# 'Sensor Set 1', 'CUAV X7 Plus'. A label with a word in lower case is no name ('SPI buses', 'On-board sensors'), and neither is prose before
# a colon (PX4's CORVON 743v2 page: 'It builds on the CORVON 743v1 platform with significantly upgraded sensor and connectivity options: dual
# high-grade IMUs (ICM-42688P + BMI088), ...'). A page whose sensors stand under two labels that name products, or under one and under none,
# lists more than one board's sensors; any other label in a name's shape is taken for a product's name, which leaves a list unread, never a
# list wrong.
_ROLE_WORD = re.compile(r"imus?|imu\d|gyro\d?|gyroscope|gryo|accel|accelerometers?|mag|compass|sensors|mpu|heater|on-board|onboard|dual|two|three|\d|spi\d",
                        re.IGNORECASE)
_LABEL_SPLIT = re.compile(r"[\s/()]+")
# a sentence with an IMU word that also names an alternative or a version names no one board's sensors: 'or' or 'either' ('ICM-20649 or BMI088',
# 'and/or'), a version or variant mark (the words version, variant, revision and rev, alone or plural, 'Version A', 'versions', 'variant',
# 'revisions', 'Rev B'; version and rev written against a digit, 'Version1', 'Rev2'; a v before a digit, 'V2', 'v.2', 'V1.5:'), or two sensors
# joined by a slash ('ICM42688/LSM6DSV/BMI270'), with up to two capitalised words before the second, a maker's name ('ICM42688P / Bosch
# BMI270'), or the second written as its digits alone ('MPU6000/6500'), which can name alternatives as well as two parts on the board; unless
# the statement names exactly two and counts the pair as two (`_counted_pair`), when the slash joins the two the board carries. The count
# word ('dual', 'two', 'both', '2x') stands next to the pair ('2x ICM42688P/BMI270', 'Dual BMI088/BMI270'), or before the IMU noun the
# pair follows, up to two words between ('dual high-performance IMUs (BMI088/BMI270)', PX4's CORVON 743v1 page; 'Two IMUs: BMI088/BMI270'),
# or after the pair with its noun ('BMI088/BMI270 dual IMUs', ArduPilot's MicoAir743 pages). A count word elsewhere in the statement counts
# something else ('Dual-band GPS, IMU ICM42688P/BMI270'), and 'two of' counts some of several, not the pair ('Two of ICM-42688-P /
# ICM-45686 in any combination'). The words of alternatives and versions in a label over such a statement (a lead, a definition term, a
# column's header: 'Pro version') keep its names from being one board's too.
_IMU_ALTERNATIVE = re.compile(r"\b(?:or|either)\b", re.IGNORECASE)
_IMU_VERSION = re.compile(r"\b(?:versions?|variants?|revisions?|revs?)\b|\b(?:version|rev)\d|\bv\.?\d", re.IGNORECASE)
_IMU_SLASHED = re.compile(rf"{_IMU_PART}\s*/\s*(?:(?:[A-Z][A-Za-z]*\s+){{0,2}}{_IMU_PART}|\d{{3,5}}[A-Z]?\b)")
_PAIR_WORD = r"(?:dual|two|both|2\s*x)"
_IMU_NOUN = r"(?:IMUs?|gyros?|gyroscopes?|accelerometers?|sensors?)"
_PAIR_FILLER = r"(?:(?!of\b)[A-Za-z-]+\s+){0,2}"
_PAIR_BEFORE = re.compile(rf"\b{_PAIR_WORD}\s*(?:{_PAIR_FILLER}{_IMU_NOUN}\s*[(:]?\s*)?$", re.IGNORECASE)
_PAIR_AFTER = re.compile(rf"\s*\)?\s*{_PAIR_WORD}\s+{_PAIR_FILLER}{_IMU_NOUN}\b", re.IGNORECASE)


def _imu_drivers(names: Iterable[str]) -> set[str]:
    """The sensor part numbers a target's driver defines name (USE_GYRO_*, USE_ACC_* and USE_ACCGYRO_*, with or without _SPI or _I2C, a
    part number with a digit: USE_GYRO_CLKIN, in saved headers such as AEDROXH7's, names an option): the sensors the build supports, never
    the one the board carries."""
    return {m.group(1) for name in names if (m := _SENSOR_DEFINE.fullmatch(name)) and any(ch.isdigit() for ch in m.group(1))}


def _no_fitted_imu(kind: str, drivers: set[str], gyros: set[str]) -> str:
    """Why a Betaflight target (`kind`: 'header' or 'target') names no fitted IMU: the drivers it declares and the gyros it wires."""
    wired = f"{len(gyros)} gyro{'' if len(gyros) == 1 else 's'}" + (f" ({', '.join(f'GYRO_{n}' for n in sorted(gyros))})" if gyros else "")
    return (f"the {kind} declares {len(drivers)} IMU driver{'' if len(drivers) == 1 else 's'} ({', '.join(sorted(drivers))}) and wires {wired}: a driver "
            f"names a sensor the build supports, not one the board carries, so the {kind} names no fitted IMU")


def parse_betaflight_config(text: str) -> dict:
    """Flight-controller fields from one unified-target config: board_name, manufacturer_id, mcu, motor_outputs, uarts, has_baro, has_osd, has_blackbox.
    A device counts only when the target wires it or names it: a baro on a BARO_CS resource, unless the target turns it off with
    `baro_hardware = NONE` (BEFH-BETAFPVF405.config wires BARO_CS and sets that); an OSD chip on an OSD_CS resource; a blackbox on a FLASH_CS,
    SDCARD_CS or SDCARD_DETECT resource or a `blackbox_device` of SPIFLASH or SDCARD. A `#define USE_*` line declares a driver the build compiles
    in, not a fitted device: AIRB-AIRBOTF4.config declares USE_MAX7456 and wires no OSD_CS, and lists five baro drivers (USE_BARO_BMP280 twice);
    CLNE-FREEAXISF4.config declares USE_BARO and USE_BARO_BMP280 and sets `baro_hardware = NONE`. A bus setting (`baro_bustype`,
    `baro_i2c_device`, `max7456_spi_bus`) is no fitted device either: HBRO-KAKUTEH7.config sets `mag_bustype` and `mag_i2c_device` and declares no
    magnetometer. A baro on I2C has no chip select, so its file proves none. Comment text counts for nothing. Such a boolean is False, which
    the adapter reports as unverified. No IMU is filed: the target's IMU driver defines are sensors the build supports (BKMN-NERO.config
    declares the ICM20602 driver, the board's betaflight/config header the MPU6500), so `imus_unread` names them and the gyros the target
    wires (GYRO_CS and GYRO_EXTI resources)."""
    out: dict = {"firmware_support": ["betaflight"]}
    m = re.search(r"^board_name\s+(\S+)", text, re.MULTILINE)
    if m:
        out["board_name"] = m.group(1)
    m = re.search(r"^manufacturer_id\s+(\S+)", text, re.MULTILINE)
    if m:
        out["manufacturer_id"] = m.group(1)
    m = re.search(r"^#\s*Betaflight\s*/\s*(STM32\w+|AT32\w+|[A-Z0-9]+)", text, re.MULTILINE)
    if m:
        out["mcu"] = m.group(1)
    resources = _RES.findall(text)
    motors = {int(n) for kind, n, _ in resources if kind == "MOTOR"}
    out["motor_outputs"] = len(motors)
    pins = sorted(((int(n), pin) for kind, n, pin in resources if kind == "MOTOR"), key=lambda x: x[0])
    if pins:
        out["motor_pins"] = [pin for _, pin in pins]  # resource order, for the Betaflight resource mapping (OUT-022)
    uarts = {int(n) for kind, n, _ in resources if kind in ("SERIAL_TX", "SERIAL_RX")}
    out["uarts"] = len(uarts)
    settings = dict(_SET.findall(text))
    gyros = [v for k, v in settings.items() if k.startswith("gyro_") and k.endswith("_sensor_align")]
    drivers = _imu_drivers(name for name, _value in _DEFINE.findall(text.replace("\r\n", "\n")))
    if drivers:
        out["imus_unread"] = _no_fitted_imu("target", drivers, {n for kind, n, _ in resources if kind in ("GYRO_CS", "GYRO_EXTI")})
    wired = {k for k, _, _ in resources}
    out["has_baro"] = "BARO_CS" in wired and settings.get("baro_hardware", "").upper() != "NONE"
    out["has_osd"] = "OSD_CS" in wired
    bb = settings.get("blackbox_device", "").upper()
    out["has_blackbox"] = bool(wired & _BLACKBOX_RESOURCES) or bb in ("SPIFLASH", "SDCARD")
    out["gyro_count"] = len(gyros) if gyros else (1 if any(k == "GYRO_EXTI" for k, _, _ in resources) else 0)
    return out


def _strip_c_comments(text: str) -> str:
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL))


def cli_pin(pin: str) -> str:
    """A config.h pin name in the CLI resource form: PB6 → B06, PA10 → A10. Anything that is not a port pin comes back unchanged."""
    m = _PIN.match(pin.strip())
    return f"{m.group(1)}{int(m.group(2)):02d}" if m else pin.strip()


def _pin(defines: dict[str, str], name: str) -> str | None:
    """The port pin a header's define `name` wires: its value when that is a port pin (PC14), or the value of the define it names when that
    one is (the OPENN657V1 header: GYRO_1_CS_PIN ICM42688P_CS_PIN, and ICM42688P_CS_PIN PE2; AIKONF4V2: MAX7456_SPI_CS_PIN SPI3_NSS_PIN, and
    SPI3_NSS_PIN PA15); an absent define, NONE or any other value wires nothing."""
    value = defines.get(name, "")
    value = value if _PIN.match(value) else defines.get(value, "")
    return value if _PIN.match(value) else None


def _wired(defines: dict[str, str], name: str) -> bool:
    """True when the header's define `name` wires a port pin (`_pin`)."""
    return _pin(defines, name) is not None


def parse_betaflight_config_h(text: str) -> dict:
    """Flight-controller fields from one betaflight/config header (configs/<MFR>/<BOARD>/config.h, Betaflight 4.5+): board_name, manufacturer_id,
    mcu (FC_TARGET_MCU), motor_outputs and motor_pins (the MOTORn_PIN defines in n order, written in the CLI resource form, PB6 → B06), uarts
    (distinct UARTn with a TX or RX pin; an LPUARTn is its own port), has_baro (a BARO_CS_PIN), has_osd (a MAX7456_SPI_CS_PIN), has_blackbox
    (a FLASH_CS_PIN, SDCARD_SPI_CS_PIN or SDCARD_DETECT_PIN, or DEFAULT_BLACKBOX_DEVICE naming flash or the SD card), gyro_count (distinct
    GYRO_n CS or EXTI pins, else 1 when an IMU driver is declared). No IMU is filed: a USE_GYRO_*, USE_ACC_* or USE_ACCGYRO_* define is a
    driver the build supports, not the sensor the board carries, one driver as much as several (the NERO header declares the MPU6500 driver
    alone, where the board's unified target, BKMN-NERO.config, declares the ICM20602; the DARWINF4SX1280HD header declares seven for its one
    gyro), so `imus_unread` names the drivers and the gyros the header wires. A pin
    define counts only when its value is a port pin (PB6) or names a define whose value is one (`_pin`: AIKONF4V2's MAX7456_SPI_CS_PIN
    SPI3_NSS_PIN, and SPI3_NSS_PIN PA15); NONE or any other name is no pin. A device counts only when the header wires it or
    names it as the blackbox device, the rule of the unified layout: a driver declaration (USE_BARO*, USE_MAX7456, USE_FLASH*, USE_SDCARD*)
    or a bus assignment (BARO_I2C_INSTANCE, MAX7456_SPI_INSTANCE, FLASH_SPI_INSTANCE, SDCARD_SPI_INSTANCE) alone is no fitted device. The
    SpeedyBee F405 V4 header declares USE_BARO and USE_BARO_DPS310 and puts the baro on I2C, which wires no chip select, so its baro stays
    unverified; it also assigns MAG_I2C_INSTANCE and declares no magnetometer. Comments are dropped; preprocessor conditionals are not
    evaluated, so every #define counts whichever #if branch holds it and the first definition of a name wins. A header saved with CRLF line
    ends reads as with LF ends (the CADDX_PROTOS_F4 header: its `#define USE_ACCGYRO_BMI270`, a define without a value, is read). A count
    the header does not define stays absent; a boolean is False when the header wires no such device, which the adapter reports as unverified."""
    defines: dict[str, str] = {}
    for name, value in _DEFINE.findall(_strip_c_comments(text.replace("\r\n", "\n"))):
        defines.setdefault(name, (value or "").strip())
    out: dict = {"firmware_support": ["betaflight"]}
    for key, define in (("board_name", "BOARD_NAME"), ("manufacturer_id", "MANUFACTURER_ID"), ("mcu", "FC_TARGET_MCU")):
        if defines.get(define):
            out[key] = defines[define]
    motors: list[tuple[int, str]] = []
    uarts: set[str] = set()
    gyros: set[str] = set()
    for name in defines:
        pin = _pin(defines, name)
        if pin is None:
            continue
        if m := _MOTOR_PIN.fullmatch(name):
            motors.append((int(m.group(1)), cli_pin(pin)))
        elif m := _UART_PIN.fullmatch(name):
            uarts.add(m.group(1))
        elif m := _GYRO_PIN.fullmatch(name):
            gyros.add(m.group(1))
    if motors:
        motors.sort(key=lambda x: x[0])
        out["motor_outputs"] = len(motors)
        out["motor_pins"] = [pin for _, pin in motors]  # resource order, for the Betaflight resource mapping (OUT-022)
    if uarts:
        out["uarts"] = len(uarts)
    drivers = _imu_drivers(defines)
    if drivers:
        out["imus_unread"] = _no_fitted_imu("header", drivers, gyros)
    out["has_baro"] = _wired(defines, "BARO_CS_PIN")
    out["has_osd"] = _wired(defines, "MAX7456_SPI_CS_PIN")
    out["has_blackbox"] = (any(_wired(defines, p) for p in _BLACKBOX_PINS)
                           or defines.get("DEFAULT_BLACKBOX_DEVICE") in ("BLACKBOX_DEVICE_FLASH", "BLACKBOX_DEVICE_SDCARD"))
    out["gyro_count"] = len(gyros) if gyros else (1 if drivers else 0)
    return out


def betaflight_target_format(text: str) -> str | None:
    """'config.h' for a betaflight/config header (a #define of BOARD_NAME, FC_TARGET_MCU or MANUFACTURER_ID), 'unified' for a unified-target
    .config (board_name, manufacturer_id or resource lines, or the '# Betaflight / <MCU>' header), None for anything else."""
    if _HEADER_MARK.search(text):
        return "config.h"
    if _UNIFIED_MARK.search(text):
        return "unified"
    return None


def parse_betaflight_target(text: str) -> dict:
    """Either Betaflight layout through its parser, with `target_format` ('config.h', 'unified' or 'unknown') in the result. Text in neither
    layout goes through the unified parser, which then states nothing beyond the firmware."""
    fmt = betaflight_target_format(text)
    out = parse_betaflight_config_h(text) if fmt == "config.h" else parse_betaflight_config(text)
    out["target_format"] = fmt or "unknown"
    return out


def _soup(html: str) -> Any:
    try:
        from bs4 import BeautifulSoup
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install beautifulsoup4 lxml") from e
    return BeautifulSoup(html, "lxml")


def _span(value: Any) -> int:
    """A cell's rowspan or colspan: the whole number written, else 1."""
    return int(value) if isinstance(value, str) and value.strip().isdigit() else 1


def _as_label(text: str) -> str | None:
    """`text` as a label (`_LABEL`), its spaces collapsed, or None when it holds an IMU word: then it is a statement about the sensor."""
    text = re.sub(r"\s+", " ", text).strip()
    return None if _IMU_WORD.search(text) else text


def _names_a_product(label: str) -> bool:
    """True when a label names a product: a name, every word of it starting with a capital or a digit, with a word that names no sensor's
    role and no part of one board (`_ROLE_WORD`)."""
    words = [w for w in _LABEL_SPLIT.split(label) if w]
    return all(w[0].isupper() or w[0].isdigit() for w in words) and not all(_ROLE_WORD.fullmatch(w) for w in words)


def _statements(html: str) -> list[tuple[str, tuple[str, ...]]]:
    """A page's statements in page order, each with the labels that stand over it, outermost first. A statement is a block element's own text
    (a list item, a paragraph, a table cell, a heading) cut into sentences; script, style and comments are no text. A label (`_LABEL`) stands
    over the rest of its element: a definition term over its definition ('X6 :' over the X6's list), a list item's or paragraph's lead over the
    blocks nested in it ('Sensor Set 1:' over its list; a later lead in place of the one before), a paragraph that is a label alone over the
    list or table right after it only, no text and no other block between (`_LEAD`), a column's header over the column's cells, rows and
    columns counted with their rowspan and colspan (a cell across several columns, the same for each, stands under none; with several header
    rows, the last one's). A statement's own opening label and a label after a slash are read per statement (`_products`)."""
    from bs4.element import NavigableString, PreformattedString

    out: list[tuple[str, tuple[str, ...]]] = []
    buf: list[str] = []

    def flush(labels: tuple[str, ...]) -> None:
        for s in _SENTENCE_END.split(re.sub(r"\s+", " ", "".join(buf))):
            if s.strip():
                out.append((s.strip(), labels))
        buf.clear()

    def walk(node: Any, labels: tuple[str, ...]) -> None:
        if isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString):  # a comment, doctype or CDATA section is no page text
                buf.append(str(node))
            return
        if node.name in ("script", "style"):
            return
        if node.name not in _BLOCK_TAGS:  # an inline element: its text runs on, a space at either edge
            buf.append(" ")
            for kid in node.children:
                walk(kid, labels)
            buf.append(" ")
            return
        flush(labels)  # the text before a block is a statement of its own
        if node.name == "dl":
            definitions(node, labels)
        elif node.name == "table":
            table(node, labels)
        else:
            block(node, labels)

    def block(node: Any, labels: tuple[str, ...]) -> None:
        inner, pending = labels, None
        for kid in node.children:
            name = getattr(kid, "name", None)
            if name in _BLOCK_TAGS:  # the text since the last block is a lead when it opens with a label; it replaces the lead before it
                m = _LABEL.match(re.sub(r"\s+", " ", "".join(buf)))
                if m and (label := _as_label(m.group(1))):
                    flush(labels)  # the lead's own statement opens its section, under no lead before it
                    inner, pending = labels + (label,), None
                else:
                    if "".join(buf).strip():
                        pending = None  # text between a paragraph lead and the next block ends the lead
                    flush(inner)  # text after a nested block goes on under the item's lead
            if name in _NESTED and pending is not None:
                walk(kid, inner + (pending,))  # a paragraph that is a label alone stands over the list or table right after it only
                pending = None
                continue
            if name in _BLOCK_TAGS:
                pending = None  # any other block after a paragraph lead ends it
            walk(kid, inner)
            if name == "p" and (m := _LEAD.match(kid.get_text(" "))) and (label := _as_label(m.group(1))):
                pending = label
        flush(inner)

    def definitions(node: Any, labels: tuple[str, ...]) -> None:
        term: str | None = None
        for kid in node.children:
            if getattr(kid, "name", None) == "dd":
                flush(labels)
                walk(kid, labels + ((term,) if term else ()))
            else:
                walk(kid, labels)
                if getattr(kid, "name", None) == "dt":
                    term = _as_label(re.sub(r"\s*[:：]?\s*$", "", kid.get_text(" ")))
        flush(labels)

    def table(node: Any, labels: tuple[str, ...]) -> None:
        rows = [tr for tr in node.find_all("tr") if tr.find_parent("table") is node]
        heads = [tr for tr in rows if tr.parent is not None and tr.parent.name == "thead"]
        if not heads and rows and all(c.name == "th" for c in rows[0].find_all(["td", "th"], recursive=False)):
            heads = rows[:1]
        head_rows = {id(tr) for tr in heads}
        taken: set[tuple[int, int]] = set()
        header: dict[int, str] = {}
        cells: list[tuple[Any, int, int]] = []
        for r, tr in enumerate(rows):
            c = 0
            for cell in tr.find_all(["td", "th"], recursive=False):
                while (r, c) in taken:
                    c += 1
                rowspan, colspan = _span(cell.get("rowspan")), _span(cell.get("colspan"))
                taken.update((r + i, c + j) for i in range(rowspan) for j in range(colspan))
                if id(tr) in head_rows:
                    header.update(dict.fromkeys(range(c, c + colspan), cell.get_text(" ")))
                cells.append((cell, c, colspan))
                c += colspan
        for caption in node.find_all("caption", recursive=False):
            walk(caption, labels)
        for cell, c, colspan in cells:
            label = _as_label(header.get(c, "")) if colspan == 1 else None
            flush(labels)
            walk(cell, labels + ((label,) if label else ()))
        flush(labels)

    walk(_soup(html), ())
    flush(())
    return out


def _products(text: str, labels: tuple[str, ...]) -> list[tuple[re.Match[str], str | None]]:
    """Each IMU name of a statement (`_IMU_NAME`) with the product it stands under: the innermost label naming a product (`_names_a_product`)
    among the labels over the statement, the statement's own opening label and the labels after a slash before the name, else None."""
    own = _LABEL.match(text)
    if own and (label := _as_label(own.group(1))):
        labels = labels + (label,)
    cuts = [(m.end(), label) for m in _SLASH_LABEL.finditer(text) if (label := _as_label(m.group(1)))]
    named = []
    for name in _IMU_NAME.finditer(text):
        over = labels + tuple(label for end, label in cuts if end <= name.start())
        named.append((name, next((label for label in reversed(over) if _names_a_product(label)), None)))
    return named


def _alternatives_or_versions(text: str) -> str | None:
    """Why the IMU names a statement or a label stands over are not one board's sensors when it names alternatives ('or', 'either') or a
    version (`_IMU_VERSION`), else None."""
    if m := _IMU_ALTERNATIVE.search(text):
        return f"'{m.group(0)}' names alternatives, not one board's sensors"
    if m := _IMU_VERSION.search(text):
        return f"'{m.group(0)}' names a version, not one board's sensors"
    return None


def _counted_pair(sentence: str, pair: re.Match[str]) -> bool:
    """True when the sentence counts the slashed pair `pair` (an `_IMU_SLASHED` match in it) as two: a count word right before the pair, or
    before the IMU noun the pair follows, or after the pair with its noun; 'two of' counts no pair."""
    return bool(_PAIR_BEFORE.search(sentence, 0, pair.start()) or _PAIR_AFTER.match(sentence, pair.end()))


def _imu_doubt(sentence: str) -> str | None:
    """Why the IMU words in a sentence do not give a list of one board's sensors, else None (also when it holds no IMU word): it names an
    alternative, a version or two sensors joined by a slash (two counted as two, `_counted_pair`, are no doubt); it writes a letter apart
    after a part number's digits, which can be the suffix the name read would lose; or it holds an IMU word in no part number's shape, which
    would leave the list short."""
    words = list(_IMU_WORD.finditer(sentence))
    if not words:
        return None
    if why := _alternatives_or_versions(sentence):
        return why
    if (m := _IMU_SLASHED.search(sentence)) and not (_counted_pair(sentence, m) and len(_IMU_NAME.findall(sentence)) == 2):
        return f"the slash in '{m.group(0)}' can join alternatives as well as two parts on the board"
    if m := _IMU_SPACED_SUFFIX.search(sentence):
        return f"the letter after the space in '{m.group(0)}' can be the part number's suffix, so the list would cut the name short"
    read = {m.start() for m in _IMU_NAME.finditer(sentence)}
    for w in words:
        if w.start() not in read:
            return f"'{w.group(0)}' is in no part number's shape, so the list would leave a sensor out"
    return None


def parse_ardupilot_index(html: str) -> list[dict]:
    """Boards on ArduPilot's autopilot index: name, relative page, section (Open Hardware / Closed Hardware / Linux Based / Discontinued)."""
    out: list[dict] = []
    section = None
    for m in re.finditer(r"<h2[^>]*>(.*?)</h2>|<a[^>]+href=\"(common-[a-z0-9-]+\.html)\"[^>]*>(.*?)</a>", html, flags=re.DOTALL | re.IGNORECASE):
        if m.group(1) is not None:
            section = re.sub(r"<[^>]+>|¶|#", "", m.group(1)).strip()
            continue
        href, label = m.group(2), re.sub(r"<[^>]+>", "", m.group(3)).strip()
        if not label or section is None or href in ("common-acknowledgments.html", "common-advanced-configuration.html"):
            continue
        if any(w in section.lower() for w in ("hardware", "linux", "discontinued")):
            out.append({"name": label, "page": href, "section": section, "firmware": "ardupilot", "offboard_capable": True,
                        "discontinued": "discontinued" in section.lower()})
    seen: set[str] = set()
    uniq = []
    for b in out:
        if b["page"] not in seen:
            seen.add(b["page"])
            uniq.append(b)
    return uniq


def parse_px4_index(html: str) -> list[dict]:
    """Boards on PX4's flight controller index: name and relative page; every one takes MAVLink offboard control."""
    out: list[dict] = []
    seen: set[str] = set()
    for m in re.finditer(r"<a[^>]+href=\"(/main/en/flight_controller/([a-z0-9_-]+)\.html)\"[^>]*>(.*?)</a>", html, flags=re.DOTALL | re.IGNORECASE):
        page, slug, label = m.group(1), m.group(2), re.sub(r"<[^>]+>", "", m.group(3)).strip()
        if slug in seen or slug in ("index", "autopilot_pixhawk_standard", "autopilot_manufacturer_supported", "autopilot_experimental") or not label:
            continue
        seen.add(slug)
        out.append({"name": label, "page": page, "firmware": "px4", "offboard_capable": True})
    return out


def _split(remark: str) -> list[tuple[int | None, str]] | None:
    """The parts a bracketed remark after a count splits it into ('8 from IO, 6 from FMU', '12 motor outputs and 1 LED output', '8
    servo/motor + WS2812 LED'): two or more, separated by a comma, 'and' or a plus, each a number (with or without an 'x') and a word for
    what it counts, or a device named without a number (None) beside numbered parts; each with its role, 'motor' (`_PART_MOTOR`), 'other'
    (`_PART_OTHER`) or 'any'. None when the remark is no split: a pin range ('1 - 6 on PWM output pins'), a list of port numbers
    ('1,2,3,4,6,7'), an ordinal ('9th pwm output') or a value of three digits ('490 Hz') is no part, and one part is a share."""
    parts: list[tuple[int | None, str]] = []
    for piece in _PARTS_SPLIT.split(remark.strip()):
        role = "motor" if _PART_MOTOR.match(piece) else "other" if _PART_OTHER.search(piece) else "any"
        number = _PART.match(piece)
        if number is None and role != "other":
            return None
        parts.append((int(number.group(1)) if number else None, role))
    return parts if len(parts) > 1 and any(n is not None for n, _role in parts) else None


def _positions(ref: str) -> list[int]:
    """The outputs an output reference names: each number, every number of a range ('M9-13' names 9 to 13), an ordinal's ('the fifth')."""
    out: list[int] = []
    for m in _POSITION.finditer(ref):
        if m.group(3):
            out.append(_ORDINALS.index(m.group(3).lower()) + 1)
        else:
            out += range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)
    return out


def _assignment(text: str) -> tuple[str, list[int], int] | None:
    """What a statement or a remark gives an LED or a servo (`_ASSIGNED`, `_ASSIGNED_COUNT`): ('assigned', the outputs it names, the number
    it says without naming them); ('output', [], 0) when it makes the device's pad an output ('LED output used as PWM10', `_AS_OUTPUT`);
    ('unknown', [], 0) when it names the device but assigns no output ('including LED', 'PWM 9 (LED) in group5'); None when it names no
    LED or servo. An output the statement ties to the LED's default (`_LED_TIED`: 'if PWM11 is used for motors or servos, you must
    re-assign PMW12') is among the outputs it names."""
    tied = [int(m.group(1)) for m in _LED_TIED.finditer(text)]
    if not tied and not _REMARK_DEVICE.search(text):
        return None
    if not tied and _AS_OUTPUT.search(text):
        return "output", [], 0
    if named := tied + [p for m in _ASSIGNED.finditer(text) for p in _positions(m.group("ref") or m.group("within") or m.group("is") or m.group("servo"))]:
        return "assigned", named, 0  # outputs named; a number in their names counts nothing more ('PWM 9 is defaulted to serial LED')
    number = sum(int(n) if n.isdigit() else _NUMBERS.index(n.lower()) + 1 for m in _ASSIGNED_COUNT.finditer(text) for n in [m.group(1) or m.group(2)])
    return ("assigned", [], number) if number else ("unknown", [], 0)


def _remark_outputs(region: str) -> tuple[list[int], int | None, list[str]] | None:
    """The outputs a total's remarks assign to an LED or a servo (`region`: its statement after it, up to the next count): each remark in
    a bracket or after a comma that names such a device (`_assignment`), as (the outputs it names; the number it says without naming them;
    the remarks as written). The number is None when a remark names the device but assigns it no output ('(including LED)', '(LED pad near
    M4)'); None when no remark names one, or when it makes the device's pad an output. A remark is read clause by clause, its commas
    splitting it except before a bare number that goes on a list of outputs ('(PWM 11, 12 for servos)' is one clause)."""
    remarks: list[str] = []
    positions: list[int] = []
    count = 0
    for m in _REMARK.finditer(region):
        for clause in _CLAUSE_SPLIT.split(m.group(1) or m.group(2)):
            got = _assignment(clause)
            if got is None or got[0] == "output":
                continue
            remarks.append(m.group(0).strip(" ,"))
            kind, named, number = got
            if kind == "unknown":
                return positions, None, list(dict.fromkeys(remarks))
            positions += named
            count += number
    return (positions, count, list(dict.fromkeys(remarks))) if remarks else None


Computed = tuple[list[str], str]  # a computed field: the statements it comes from and how


def _motor_outputs(found: list[tuple[int, str, str, str]], sums: list[tuple[int | None, str, str]],
                   splits: list[tuple[int, str, str, str, list[tuple[int | None, str]]]],
                   remarks: list[tuple[int, str, list[int], int | None, list[str], str]],
                   assigned: list[tuple[str, list[int], int]]) -> tuple[tuple[int, str] | None, str | None, Computed | None]:
    """A page's motor output count (DECISIONS 6) from its whole counts (`found`: count, phrase, statement, kind; kind 'total', 'motor',
    'share', 'beside', 'processor' or 'part', a count inside another's split or an ESC's statement), its sums (`sums`: a sum's total or
    None for a decimal, phrase, kind), its splits (`splits`: the count, its phrase, the phrase with the bracket, the bracket, the parts)
    and the remarks after its totals that name outputs for an LED or a servo (`remarks`: the total, its phrase, `_remark_outputs`, the
    statement): the count and the phrase it was read from, or None and why the page gives no one count (None twice when it counts
    nothing), and for a computed count the statements it comes from and how. The outputs the page names for motors are the count: the
    motor parts of a split ('9x PWM Outputs (8 Motor Output, 1 LED)' gives 8), a count that names motors ('12 motor outputs') or the
    outputs its ESC is connected to; two of them that differ give none. Else a total less the outputs its split or remark names for an LED or a servo,
    computed ('12x PWM outputs (PWM12 defaults to serial LED)' gives 11; none when the remark says no number or names every output).
    Else a total read as stated ('14x PWM servo outputs (8 from IO, 6 from FMU)' gives 14). Totals are the counts of the outputs, a
    processor's count only when the page counts nothing else; a total equal to a part of a split, to a computed count or to a total and
    the outputs its remark names beside it stands with them. Two different totals with no split between them give none, with both
    statements, and so do two processors' counts, equal or not, with no total of the board ('8 IOMCU PWM servo outputs' and '6 FMU PWM
    outputs (D-Shot capable)', ArduPilot's Pixhack V5 page); so do a count of motors above a total, a sum or a decimal no total equals,
    and a split whose parts sum to another count. A total, computed or read as stated, also gives none when a statement of the page (`assigned`: each statement that
    assigns outputs to an LED or a servo, `_assignment`) gives outputs within it to an LED or a servo that its own split or remark does
    not, or more of them (ArduPilot's Orbit H743 page: 'Servo outputs (Outputs 9-12, marked S1–S4)' beside '13x PWM outputs(one for serial
    LED by default)')."""

    def outside(total: int, named: set[int], number: int) -> str | None:
        """The first statement that gives an LED or a servo outputs within `total` beyond the ones its own split or remark gives them
        (`named`, by name; `number`, by number alone): an output it names that they do not, or more outputs than they give; any such
        output, for a total without either."""
        within = [(statement, {p for p in positions if p <= total}, n) for statement, positions, n in assigned]
        given: set[int] = set().union(*(w for _s, w, _n in within))
        if named:
            return next((s for s, w, n in within if w - named or n > len(named)), None)
        if number:
            more = next((s for s, w, n in within if len(w) > number or n > number), None)
            return more or (next((s for s, w, _n in within if w), None) if len(given) > number else None)
        return next((s for s, w, n in within if w or n), None)

    def doubt(statement: str, counting: str) -> str:
        """Why a count is in doubt: `statement` gives an LED or a servo outputs that `counting`, the count's statement, counts."""
        that = "among the ones it counts" if statement == counting else f"that '{counting[:160]}' counts"
        return f"'{statement[:160]}' names outputs for an LED or a servo {that}, not one count of the board's motor outputs"

    explained = {n for _count, _phrase, _full, _bracket, parts in splits for n, _role in parts if n is not None}
    motor: list[tuple[int, str, str]] = []  # (count, the phrase it was read from, the statement for a reason)
    for _count, _phrase, full, _bracket, parts in splits:
        if any(role == "motor" for _n, role in parts):
            named = sum(n or 0 for n, role in parts if role == "motor")
            motor.append((named, f"the motor outputs of '{full}'", full))
            explained.add(named)
    motor += [(count, phrase, text) for count, phrase, text, kind in found if kind == "motor"]
    # (count, from-phrase, statement, derived from, how, the total, the outputs it names, the number it says without naming them)
    computed: list[tuple[int, str, str, list[str], str, int, set[int], int]] = []
    unknown: str | None = None  # a split or a remark that names outputs for an LED or a servo but not how many
    for count, phrase, full, bracket, parts in splits:
        others = [n for n, role in parts if role == "other"]
        if others and not any(role == "motor" for _n, role in parts):
            if None in others:
                unknown = unknown or f"'{full}'"
            else:
                computed.append((count - sum(n or 0 for n in others), f"computed from '{full}'", full, [phrase, bracket],
                                 (f"computed: the {count} outputs of '{phrase}' less the {sum(n or 0 for n in others)} its split '{bracket}' names for an LED or "
                                  "a servo; those outputs were left out"), count, set(), sum(n or 0 for n in others)))
    for count, phrase, positions, number, notes, statement in remarks:
        if number is None:
            unknown = unknown or f"'{phrase}' and " + " and ".join(f"'{r}'" for r in notes)
            continue
        among = len({p for p in positions if p <= count}) + number
        if beside := len({p for p in positions if p > count}):
            explained.add(count + beside)  # the outputs a remark names past the count stand beside it: the count and they are a total
        if among:
            said = " and ".join(f"'{r}'" for r in notes)
            computed.append((count - among, f"computed from '{phrase}' and {said}", statement, [phrase, *notes],
                             (f"computed: the {count} outputs of '{phrase}' less the {among} its remark {said} names for an LED or a servo; "
                              "the remark's outputs were left out"), count, {p for p in positions if p <= count}, number))
    explained |= {c for c, *_rest in computed}
    totals = [(count, text) for count, _phrase, text, kind in found if kind == "total"]
    processors = not totals and not motor  # one processor's counts stand for the board only when the page counts nothing else
    by_processor: dict[str, str] = {}  # the first statement of each processor's count: two processors' counts are no count of the board
    if processors:
        totals = [(count, text) for count, _phrase, text, kind in found if kind == "processor"]
        for _count, phrase, text, kind in found:
            if kind == "processor" and (named_by := _PROCESSOR.search(phrase)):
                by_processor.setdefault(named_by.group(0).upper().replace("IOMCU", "IO"), text)
    distinct: list[tuple[int, str]] = []  # the first statement of each total no split explains, in page order
    for count, text in totals:
        if count not in explained and all(count != seen for seen, _text in distinct):
            distinct.append((count, text))
    total = distinct[0][0] if len(distinct) == 1 else None
    best = max(found, key=lambda x: x[0]) if found else None
    if sums and (total is None or any(total != value for value, _phrase, _kind in sums)):
        _value, phrase, kind = sums[0]  # a whole count that is not every sum the page writes is another total: no one count of the board
        return None, f"'{phrase}' writes the count as {kind}, not one whole count" + (f"; '{best[1]}' states another count" if best else ""), None
    for count, phrase, _full, bracket, parts in splits:
        if all(n is not None for n, _role in parts) and sum(n or 0 for n, _role in parts) != count:
            return None, f"'{bracket}' writes the count as a sum, not one whole count; '{phrase}' states another count", None
    counted = [(c, s) for c, _phrase, s in motor] or [(c, s) for c, _phrase, s, *_rest in computed]  # named for motors, else computed
    if other := next(((c, s) for c, s in counted if c != counted[0][0]), None):
        return None, f"'{counted[0][1][:160]}' and '{other[1][:160]}' give two counts of motor outputs, not one count of the board", None
    if len(by_processor) > 1:  # equal or not ('8 IO PWM outputs' and '8 FMU PWM outputs')
        first, second = list(by_processor.values())[:2]
        return None, f"'{first[:160]}' and '{second[:160]}' count one processor's outputs each, not one count of the board", None
    if len(distinct) > 1:
        return None, f"'{distinct[0][1][:160]}' and '{distinct[1][1][:160]}' give two totals with no split between them, not one count of the board", None
    if motor:
        if total is not None and motor[0][0] > total:
            return None, f"'{motor[0][2][:160]}' names more motor outputs than '{distinct[0][1][:160]}' counts outputs, not one count of the board", None
        return motor[0][:2], None, None
    if unknown:
        return None, f"{unknown} name outputs for an LED or a servo without saying how many, not one count of the board's motor outputs", None
    if computed:
        count, phrase, text, derived_from, how, of, given, number = computed[0]
        if count <= 0:
            return None, f"'{text[:160]}' names every output for an LED or a servo, none for motors", None
        if other_statement := outside(of, given, number):
            return None, doubt(other_statement, text), None
        return (count, phrase), None, (derived_from, how)
    if total is not None:
        if other_statement := outside(total, set(), 0):
            return None, doubt(other_statement, distinct[0][1]), None
        return next((count, phrase) for count, phrase, _text, kind in found if count == total and kind in ("total", "processor")), None, None
    return None, None, None


def imu_key(name: str) -> str:
    """The form every spelling of one IMU part number shares: upper case, hyphens and spaces dropped ('ICM-42688-P', 'ICM42688p' → 'ICM42688P';
    'ICM 20649' → 'ICM20649')."""
    return re.sub(r"[-\s]", "", name.upper())


def board_page_facts(html: str) -> dict:
    """PWM output and UART counts and the MCU from a board page's prose, when the page states them. Phrasings read: '8 PWM outputs',
    '16- PWM servo outputs', '8x motor outputs', 'PWM outputs: 8'; '7 UARTs', '6x UARTs', '3 general purpose serial ports', 'UARTs: 8';
    an ArduPilot 'SERIALn -> UARTx' mapping list, counted by its distinct U(S)ART targets (a USB or OTG entry is not a UART); 'STM32H743'
    or, when the page gives no part number, the family it names ('STM32H7'). Each phrase is read within one statement (`_statements`), so a
    number and a word in different elements never form a count: ArduPilot's JAE JFB-110 page ends a GPIO table on the cell '64' and heads the
    next section 'UART / Serial', which is no '64 UART'. A count is one whole number: a phrase that writes it as a sum, its whole chain
    summed ('8+5 PWM output (8 from IO, 5 from FMU)', PX4's ThePeach K1 page), or as a decimal ('6.5x UARTS', ArduPilot's Matek F765-WSE
    page) gives no count. A whole count is filed only when it equals every sum the page writes (ArduPilot's ThePeach K1 page: '8+5 PWM
    output' and 'supports up to 13 PWM outputs'); a decimal equals none, and a whole count beside another total is a second total (the R1
    page: '8+5 PWM output' and '14 PWM outputs'), so the field stays unread with the phrases (`motor_outputs_unread`, `uarts_unread`). A
    bracket right after a count that splits it into parts is a sum the count must equal ('16x PWM servo outputs (8 from IO, 6 from FMU)',
    ArduPilot's PixPilot-V6PRO page, gives no count; `_split`), and one that adds to it makes the phrase a sum ('6x PWM outputs (+4 more on
    LED port)', the Sparky2 page). `motor_outputs` holds the outputs the page names for motors (DECISIONS 6; `_motor_outputs`): the motor
    parts of a split ('9x PWM Outputs (8 Motor Output, 1 LED)' gives 8, never the LED beside them), a count that names motors ('12 motor
    outputs') or the outputs on the board's own ESC ('4 PWM outputs internally connected to its 4-in-1 ESC'); else a total less the
    outputs its remark names for an LED or a servo, computed, the statements and how in `computed` ('12x PWM outputs (PWM12 defaults to
    serial LED)' gives 11; a remark that does not say how many gives none); else a total read as stated, IO and FMU parts summed ('14x PWM
    servo outputs (8 from IO, 6 from FMU)' gives 14). Two different totals with no split between them give none, with both statements
    (ArduPilot's T-Motor H7 Mini page: '9x PWM Outputs (8 Motor Output, 1 LED)' and 'The T-Motor H7 Mini supports up to 5 PWM outputs.'). A
    share ('first 8 PWM outputs'), outputs counted beside others ('plus 2 PWM servo outputs') and one processor's count beside the board's
    ('8 FMU PWM outputs') are no totals. Two numbers joined by 'or' are one count per version ('6 or 8 PWM (Pro only) outputs',
    ArduPilot's Omnibus F4 Pro page), and so is a count beside another version's or product's count, in a bracket right after it ('6x PWM
    outputs (7 on -STD)', the Matek F405 page; `_PER_VERSION`) or after a slash and a label that names a product ('10x PWM outputs/ Mini: 9
    PWM outputs', the MicoAir405v2 page), a count under one configuration ('PWM outputs: 8 FMU outputs (7 when GPIO_IO23 is configured
    as the buzzer or left unused)', PX4's NXP MR-NAVQ95 page; a statement that opens with 'If' or 'When'; `_CONFIGURED`, `_CONFIGURATION`)
    and a range ('8-13 PWM servo outputs', PX4's Durandal page; `_RANGE`): the field stays unread whatever else the page counts. So does a
    count the page's statements leave in doubt: a statement that gives an LED or a servo outputs within it beyond its own remark's
    (ArduPilot's Orbit H743 page, 'Servo outputs (Outputs 9-12, marked S1–S4)'), a remark that names the LED and no outputs ('Channels:
    13x PWM (including LED)'), two processors' counts and no total (the Pixhack V5 page); motor_outputs is no required field, and a wrong
    count misleads a build where an unread one costs nothing. An output the page ties to the LED's default ('if PWM11 is used for motors
    or servos, you must re-assign PMW12', ArduPilot's SpeedyBee F405 Wing page) is one the statement gives the LED. The label form ('PWM
    outputs: 16'), a bare total ('supports up to 11 outputs', the Resolute H7 page), a statement that is a count of outputs alone ('6
    Outputs', the PocketBeagle 2 page) and '13x PWM' before a remark that names an output or the device are read with what stands beside
    them as a count phrase is; 'servo/motor outputs' (the CHUCK page) is a total, never a count of motors. A number right after the UART
    word names a port, not the count before it ('1 UART 4', the Accton Godwit's pages). The IMU part numbers the page names (`imus`), each whole with its letter suffix
    ('ICM-42688-P', 'ICM42688p'; `_IMU_NAME` gives the families, the suffix and what ends a name) and once however many spellings or counts
    the page gives it ('ICM45686' and 'ICM-45686' compare equal under `imu_key`, the page's first spelling is kept; 'dual ICM42688P' and
    '2xICM42688P' are the ICM42688P), in part-number order (`imu_key`'s order: ICM20602 before ICM-20689). The list is the page's or
    nothing: when a statement with an IMU word also names an alternative or a version ('ICM-20649 or BMI088', 'BMI-270 IMU on V2',
    'ICM42688/LSM6DSV/BMI270'), writes a letter apart after a part number's digits ('ICM 42688 P') or holds an IMU word in no part number's
    shape ('3 IMUs (LSM9D, MPU9250, MPU6000)'; `_imu_doubt`), or when the page lists its sensors per product, under two labels that name
    products or under one and under none ('CubeOrange:' and 'CubeOrange+:', 'X6' and 'X6 Pro' over their lists, one table column per product;
    `_products`), the names are not one board's sensors, or not all of them whole, so `imus` stays absent and `imus_unread` gives the reason
    and the statement, or the labels.
    Several UART mentions give the largest count (an overview says '8 UARTs', a connector '1 UART'); a UART count whose bracket lists a USB
    port among its ports counts no UARTs of the board ('6x UARTs (USB,2,3,4,5,8)', ArduPilot's SP Racing H7 RF page). Of equal mentions the
    first is quoted, every count phrase before the label form. Each count comes with the
    phrase it was read from (`motor_outputs_from`, `uarts_from`; `mcu_from` when only the family is named) so the candidate's notes carry the
    derivation. A figure the page does not state stays absent."""
    statements = _statements(html)
    texts = [text for text, _labels in statements]
    out: dict = {}
    counts: dict[str, list[tuple[int, str, str, str]]] = {}  # each whole count: count, phrase, statement, kind (`_motor_outputs`)
    split: dict[str, list[tuple[int | None, str, str]]] = {}  # a sum (its total) or a decimal (None, it equals no count): no count itself
    splits: list[tuple[int, str, str, str, list[tuple[int | None, str]]]] = []  # motor_outputs: each count a bracket splits into parts
    remarks: list[tuple[int, str, list[int], int | None, list[str], str]] = []  # motor_outputs: a total's remarks naming outputs for an LED or a servo
    escs = [(i, m) for i, t in enumerate(texts) for m in _ESC_MOTORS.finditer(t)]  # outputs the page connects to the board's ESC: motors
    either: dict[str, str] = {}  # why the page gives one count per version or per product: the field stays unread
    usb: str | None = None  # a UART count whose ports include a USB port
    for field, rx, label, alternative in (("motor_outputs", _PWM_COUNT, _PWM_LABEL, _PWM_EITHER), ("uarts", _UART_COUNT, _UART_LABEL, _UART_EITHER)):
        found = counts.setdefault(field, [])
        sums = split.setdefault(field, [])
        if two := next((hit.group(0) for text in texts for hit in alternative.finditer(text)), None):
            either[field] = f"'{two}' gives two counts, not one count of the board"
        # the count phrases, then the forms that write one number ('PWM outputs: 8'; for outputs, 'up to 11 outputs' and '13x PWM'), each read
        # with what stands beside it
        forms = (label, _BARE_TOTAL, _PWM_X, _BARE_COUNT) if field == "motor_outputs" else (label,)
        hits = [(i, t, h) for i, t in enumerate(texts) for h in rx.finditer(t)] + [(i, t, h) for form in forms for i, t in enumerate(texts) for h in form.finditer(t)]
        # a count inside the bracket that splits another count is a part of that split ('4 motor outputs left, 4 motor outputs right, 1 LED')
        brackets = [(i, b.span(1)) for i, t, h in hits if (b := _BRACKET.match(t, h.end())) and _split(b.group(1))]
        for i, text, hit in hits:
            labelled = hit.re is not rx  # a form with one number, the count, in its first group
            terms = re.findall(r"\d+", hit.group(1)) if not labelled and hit.group(1) else []
            count = int(hit.group(1) if labelled else hit.group(3))
            added = _ADDED.match(text, hit.end())  # a bracket that adds to the count: the phrase is a sum
            bracket = _BRACKET.match(text, hit.end())
            parts = _split(bracket.group(1)) if bracket else None
            total: int | None = count
            if terms or added:
                total = sum(int(n) for n in terms) + count + (int(added.group(1)) if added else 0)
                sums.append((total, hit.group(0) + (added.group(0) if added else ""), "a sum"))
            elif not labelled and hit.group(2):
                total = None
                sums.append((None, hit.group(0), "a decimal"))
            elif field == "uarts" and bracket and _USB_PORT.search(bracket.group(1)):
                usb = usb or f"'{text[hit.start():bracket.end()].strip()}' counts a USB port with the UARTs, not the board's UARTs"
            else:
                before = text[:hit.start()]
                within = any(j == i and lo <= hit.start() < hi for j, (lo, hi) in brackets) or (
                    field == "motor_outputs" and any(j == i and esc.start() <= hit.start() < esc.end() for j, esc in escs))
                kind = ("part" if within else "share" if _SHARE.search(before) else "beside" if _BESIDE.search(before)
                        else "processor" if _PROCESSOR.search(hit.group(0))
                        else "motor" if "motor" in hit.group(0).lower() and not _SERVO_MOTOR.search(hit.group(0)) else "total")
                found.append((count, hit.group(0), text, kind))
                if field == "motor_outputs" and kind in ("total", "processor"):  # what its remarks name for an LED or a servo, after any split
                    end = min((h.start() for j, _t, h in hits if j == i and h.start() > hit.start()), default=len(text))
                    if said := _remark_outputs(text[bracket.end() if bracket and parts else hit.end():end]):
                        remarks.append((count, hit.group(0), *said, text))
            if bracket and parts and total is not None:
                if field == "motor_outputs":
                    splits.append((total, hit.group(0), text[hit.start():bracket.end()].strip(), bracket.group(0).strip(), parts))
                elif all(n is not None for n, _role in parts):  # a UART count's parts: a sum the page's count must equal
                    sums.append((sum(n or 0 for n, _role in parts), bracket.group(0).strip(), "a sum"))
            over = [cut.group(1) for cut in _SLASH_LABEL.finditer(text, 0, hit.start()) if _names_a_product(cut.group(1))]
            following = min((h.start() for j, _t, h in hits if j == i and h.start() > hit.start()), default=len(text))
            if version := _PER_VERSION.match(text, hit.end()):
                either.setdefault(field, f"'{hit.group(0)}{version.group(0)}' gives two counts, not one count of the board")
            elif ranged := _RANGE.search(text, 0, hit.start()):
                either.setdefault(field, f"'{text[ranged.start():hit.end()]}' gives a range of counts, not one count of the board")
            elif over:
                either.setdefault(field, f"'{text[:hit.end()]}' gives a count per product ('{over[-1]}'), not one count of the board")
            elif configured := _CONFIGURED.search(text, 0, following):  # the statement's configuration, up to the next count
                quote = text[min(hit.start(), configured.start()):max(hit.end(), configured.end())]
                either.setdefault(field, f"'{quote}' gives a count per configuration, not one count of the board")
            elif _CONFIGURATION.match(text):
                either.setdefault(field, f"'{text[:160]}' gives a count per configuration, not one count of the board")
        if field == "motor_outputs":
            found += [(int(esc.group(1)), esc.group(0), texts[i], "motor") for i, esc in escs]
    serial = [entry for text in texts for entry in _SERIAL_MAP.findall(text)]
    targets: list[str] = []
    for _n, target in serial:
        if target.upper().startswith(("UART", "USART", "LPUART")) and target.upper() not in targets:
            targets.append(target.upper())
    if targets:
        counts["uarts"].append((len(targets), f"SERIAL mapping: {len(targets)} of {len(serial)} SERIALn entries map to a UART ({', '.join(targets)})", "", "total"))
    if "motor_outputs" in either:
        out["motor_outputs_unread"] = either["motor_outputs"]
    else:
        assigned = [(text, got[1], got[2]) for text in texts if (got := _assignment(text)) and got[0] == "assigned"]  # outputs given an LED or servo
        motors, why, how = _motor_outputs(counts["motor_outputs"], split["motor_outputs"], splits, remarks, assigned)
        if motors:
            out["motor_outputs"], out["motor_outputs_from"] = motors
            if how:
                out["computed"] = {"motor_outputs": how}  # derivation computed: the statements it comes from and how (the adapters' provenance)
        elif why:
            out["motor_outputs_unread"] = why
    found, sums = counts["uarts"], split["uarts"]
    best = max(found, key=lambda x: x[0])[:2] if found else None  # the board's UART count is the largest mention
    if "uarts" in either:
        out["uarts_unread"] = either["uarts"]
    elif sums and (best is None or any(best[0] != value for value, _phrase, _kind in sums)):
        _value, phrase, kind = sums[0]  # a whole count that is not every sum the page writes is another total: no one count of the board
        out["uarts_unread"] = f"'{phrase}' writes the count as {kind}, not one whole count" + (f"; '{best[1]}' states another count" if best else "")
    elif best:
        out["uarts"], out["uarts_from"] = best
    elif usb:
        out["uarts_unread"] = usb
    parts = [part for text in texts for part in _MCU_PART.findall(text)]
    if parts:
        out["mcu"] = parts[0]
    else:
        fam = next((m for text in texts if (m := _MCU_FAMILY.search(text))), None)
        if fam:
            out["mcu"] = fam.group(1)
            out["mcu_from"] = f"the page names the family {fam.group(1)}, not a part number"
    imus: dict[str, str] = {}
    under: dict[str | None, None] = {}  # the products the names stand under, in page order; None: under no label that names a product
    doubt: str | None = None
    label_doubt: str | None = None  # a label over a statement with an IMU name that names alternatives or a version
    for text, labels in statements:
        named = _products(text, labels)
        for m, product in named:
            imus.setdefault(imu_key(m.group(0)), m.group(0))  # one entry per sensor, in the page's first spelling
            under.setdefault(product)
        if doubt is None and (why := _imu_doubt(text)):
            doubt = f"{why} ('{text[:160]}')"
        if label_doubt is None and named:
            label_doubt = next((f"{why} ('{label[:160]}')" for label in labels if (why := _alternatives_or_versions(label))), None)
    products = [p for p in under if p is not None]
    if doubt is None and products and len(under) > 1:
        named_products = ", ".join(f"'{p}'" for p in products) + (", and under no product label" if None in under else "")
        doubt = f"the page lists its sensors per product ({named_products}), not one board's sensors"
    if doubt is None:
        doubt = label_doubt
    if doubt is not None:
        out["imus_unread"] = doubt
    elif imus:
        out["imus"] = [imus[k] for k in sorted(imus)]
    return out
