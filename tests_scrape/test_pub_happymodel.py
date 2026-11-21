"""Happymodel (package pub-happymodel): the adapter is built on pages saved from www.happymodel.cn on 2026-11-07 (tests_scrape/fixtures/
happymodel.cn/). Discovery files every one of the New Arrival grid's 247 posts, named from their titles and checked against the excerpt
the grid prints beside each (the fixture keeps all 247 excerpts); the naming of all 247 is asserted (58 carry a category and an MPN, the
twelve posts the excerpt changes with its words), and so is what each board title says the board carries and which named parts the
titles alone hold at parse. parse_specs reads each saved product page through the engine's parser on the post body only, and what each
page prints against REQUIRED_FIELDS is asserted field by field, with every hold and its reason; the register row agrees with the saved
robots.txt and page list, and its licence reaches the records through apply_rule. No test opens the network (the conftest blocks
sockets); the pages built here say so in their own text."""
from __future__ import annotations

import functools
import html
import json
import re
from collections import Counter
from datetime import UTC, date, datetime

import pydantic
import pytest

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Category, Receiver, parse_component
from rotorforge_engine.schema.provenance import Derivation, PublisherClass
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters
from rotorforge_scrape.adapters.manufacturers import happymodel as hm
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.http import apply_rule
from rotorforge_scrape.robots import Robots, RobotsCache

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

A = hm.HAPPYMODEL
FX = "happymodel.cn"
NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
LISTING = "https://www.happymodel.cn/index.php/news-2/"
POST = "https://www.happymodel.cn/index.php/"
EP1_DUAL = POST + "2022/09/01/happymodel-ep1-dual-receiver-true-diversity-2-4ghz-expresslrs-rx/"
OVX306 = POST + "2022/02/25/happymodel-ovx306-openvtx-5-8g-48ch-400mw-vtx-replacement-of-whoop_vtx/"
EX1103 = POST + "2022/09/05/bassline-spare-part-ex1103-kv11000-brushless-motor/"
PANCAKE = POST + "2022/06/11/pancake-2-6s-aio-f4-flight-controller-built-in-spi-elrs-2-4g-and-400mw-openvtx-compatible-with-20x20-and-35-5x35-5-stack/"
PANCAKE_TITLE = "Pancake 2-6S AIO F4 flight controller built-in SPI ELRS 2.4G and 400mw Openvtx compatible with 20x20 and 35.5x35.5 stack"
PAGES = {  # url: (fixture, category, MPN, title as the grid prints it)
    EP1_DUAL: ("product_ep1-dual_excerpt.html", "receiver", "EP1 DUAL", "Happymodel EP1 Dual receiver true diversity 2.4Ghz ExpressLRS RX"),
    OVX306: ("product_ovx306_excerpt.html", "vtx", "OVX306", "Happymodel OVX306 openvtx 5.8G 48ch 400mw VTX replacement of whoop_vtx"),
    EX1103: ("product_ex1103-kv11000_excerpt.html", "motor", "EX1103 11000KV", "Happymodel EX1103 KV11000 brushless motor for Mobula8/Bassline"),
    PANCAKE: ("product_pancake_excerpt.html", "flight_controller", "PANCAKE", PANCAKE_TITLE),
}
# posts whose grid excerpt holds the wording a rule reads
CRUX35_FRAME = POST + "2021/07/20/crux35-crux35-hd-3-5inch-fpv-racer-drone-frame-kit/"
MOBULA7_FRAME_V2 = POST + "2018/12/10/mobula7-frame-v2-75mm-brushless-frame/"
NANO5 = POST + "2025/12/11/happymodel-nano5-1200tvl-analog-camera-for-mobula6-2024-0-8mm-1-0mm-option/"
EX0802_NEW = POST + "2020/05/29/happymodel-ex0802-new-series-brushless-motor-for-mobula6-mobula6-hd/"
BEECORE_BL = POST + "2018/08/30/beecore_bl-f3-1s-brushless-flight-control-integrated-four-in-one-power-adjustment-built-in-osd-tinywhoop-flight-control/"
BEECOREX_FR = POST + "2020/12/10/beecorex-fr-brushed-f4esc-vtxrxosd-flight-controller-for-brushed-tiny-whoop/"
CRAZYBEEX = POST + "2020/05/28/crazybeex-v1-0-all-in-one-flight-controller-1-2s-compatible-for-brushless-whoops/"
CRAZYBEEX_FR_FS_PNP = POST + "2020/07/25/crazybeex-fr-fs-pnp-v1-0-all-in-one-flight-controller-1-2s-compatible-for-brushless-whoops/"
CRAZYBEEX_DXS = POST + "2020/08/24/crazybeex-dxs-f4-1-2s-aio-5in1-flight-controller-built-in-vtx-dsm2dsmx-receiver-esc-osd/"
CRAZYBEE_F4_PRO_V3 = POST + "2019/07/26/crazybee-f4-pro-v3-0-2-4s-compatible-flight-controller/"
CRAZYBEE_F4_LITE = POST + "2019/11/22/crazybee-f4-lite-1s-flight-controller-for-tiny-whoop-fc-esc-rx-vtx-4in1/"
CRAZYBEE_F3_PRO = POST + "2018/10/16/crazybee-f3-pro-flight-controller-5a-1-2s-compatible-flysky-frsky-dsmx-receiver/"
SUPERX_ELRS_V1 = POST + "2024/02/24/superx-elrs-v1-0-aio-5in1-aio-flight-controller/"
SUPERX_ELRS_V2 = POST + "2024/05/14/superx-elrs-v2-0-aio-5in1-aio-flight-controller/"
X12 = POST + "2022/04/05/x12-aio-5-in-1-flight-controller-built-in-12a-esc-and-openvtx/"
CROSSF4_ELRS = POST + "2023/03/11/crossf4-elrs-1-2s-flight-controller-for-tinywhoop-with-bmi270-imu-and-serial-uart-elrs-v3-0-receiver/"
NANO7 = POST + "2024/09/14/mobula6-2024-spare-part-camera-nano7-1-3-cmos-800tvl-fpv-camera/"
CRUX3_NLR_PROPELLER = POST + "2021/07/20/crux3-nlr-spare-part-75mm-2-bi-blades-propeller/"
HEAT_SINK = POST + "2018/08/31/cnc-aluminum-alloy-four-in-one-heat-transfer-fin-blheli_s-traversing-machine-tower-electric-radiator/"

# real titles of the saved grid: (title as printed, category, MPN) as the title alone names them; None = held for a human, never guessed.
# The excerpt changes six of these rows (EXCERPT_SAYS: Nano7, X12, CrazybeeX FR/FS/PNP v1.0, CrazybeeX v1.0, Crazybee F4 Pro V3.0, Crazybee F3 Pro).
GRID = [
    ("Mobula8 O4 Wide 2S 85mm Digital HD Micro FPV whoop", None, None),  # a complete aircraft
    ("X14 ELRS 5-IN-1 AIO flight controller built-in 2.4G UART ELRS V3.0 and OPENVTX", "stack", "X14 ELRS"),  # 5-in-1 counts the ESC
    ("Mobula7 O4 canopy for DJI O4 air unit camera", None, None),  # an accessory, behind a numeric slug
    ("Happymodel RS1102 KV10000 KV13500 brushless motor for Micro FPV drone", "motor", "RS1102"),  # two KVs: the bare code
    ("ES900 DUAL RX ELRS diversity receiver 915MHz 868MHz receiver", "receiver", "ES900 DUAL RX"),
    ("Happymodel CrazyF411 ELRS AIO 4in1 Flight controller built-in UART 2.4G ELRS and 20A ESC for Toothpick", "stack", "CRAZYF411 ELRS"),
    ("2.4G ELRS EP1 EP2 EP1DUAL TCXO Receiver", "receiver", None),  # three receivers on one page
    ("Happymodel EX1103 KV11000 brushless motor for Mobula8/Bassline", "motor", "EX1103 11000KV"),
    ("Happymodel EP1 Dual receiver true diversity 2.4Ghz ExpressLRS RX", "receiver", "EP1 DUAL"),
    (PANCAKE_TITLE, "flight_controller", "PANCAKE"),
    ("Happymodel DiamondF4 ELRS/FRSKY AIO 5-IN-1 Flight controller built-in OPENVTX ESC OSD Receiver", "stack", None),  # two versions
    ("X12 AIO 5-IN-1 Flight controller built-in 12A ESC and OPENVTX Support 1-2S", "stack", "X12"),  # its excerpt offers receiver options
    ("Happymodel OVX306 openvtx 5.8G 48ch 400mw VTX replacement of whoop_vtx", "vtx", "OVX306"),
    ("Happymodel ELRS X1 AIO 2-4S Flight controller built-in SPI 2.4G ELRS and 12A ESC for Toothpick", "stack", "X1"),
    ("Happymodel OVX300 OVX303 5.8G 40ch 300mw VTX OpenVTX", "vtx", None),  # two VTXs on one page
    ("ExpressLRS ES900RX 915mhz/868mhz receiver", "receiver", "ES900RX"),  # one receiver for both bands
    ("Happymodel EX1404 KV2750 KV3500 KV4800 Brushless motor", "motor", "EX1404"),
    ("Gemfan D51 2020 2inch 4-blades propeller for CINE8", None, None),  # another brand's propeller
    ("Happymodel CINE8 85mm Cinewhoop Frame Kit", "frame", "CINE8"),
    ("Happymodel 5.8g 40ch 25mw~400mw vtx for Cine8 and brushless whoop[Discontinued]", "vtx", None),  # no model name
    ("Type C USB adapter for FPV Cinewhoop Extend USB connector", None, None),
    ("Moblite6 Moblite7 spare part 2.4G receiver antenna for DiamondF4 flight controller", "antenna", None),  # an antenna, not a receiver or an FC
    ("Moblite6 7 spare parts –Happymodel EX0802 KV19000 brushless motor", "motor", "EX0802 19000KV"),
    ("CrazybeeX FR/FS/PNP v1.0 All-IN-ONE flight controller 1-2s compatible for brushless whoops", "flight_controller", None),  # three versions
    ("Crazybee F4 Pro V3.0 2-4S compatible flight controller", "flight_controller", "CRAZYBEE F4 PRO V3.0"),  # the excerpt: an ESC, three boards
    ("HCF7P AIO 5.8G 25mw VTX 700TVL Camera for Sailfly-X", None, None),  # a camera and a VTX on one board
    ("Happymodel XT30 Plug Pigtail Power Wire with 100μF Capacitor", None, None),  # filed under fc, an accessory
    ("BS430 ESC 30A 3-6S 4 and 1 BLHeli-S firmware Dshot modulation", "esc", "BS430"),
    ("Fli14+ Mini Flysky Receiver w/ RSSI OSD Double Antenna 500m Distance for FS-i6 FS-i6S", None, None),  # the slug names iRangeX
    ("Happymodel Mantis85 85mm FPV Racing Drone w/ Supers_F4 6A BLHELI_S 5.8G 25MW 48CH 600TVL BNF", None, None),
    ("Happymodel SE0802 1-2S 16000KV 19000KV 22000KV 25000KV Brushless Motor for Mobula6/7 RC Drone", "motor", "SE0802"),
    ("Teeny1S 6A Dshot four integrated brushless electrically controlled Blheli_s 1S traversing machine match", "esc", "TEENY1S"),  # the post's category slug
    ("Crux35 Crux35 HD 3.5inch FPV Racer drone Frame Kit", "frame", None),  # two models: the Crux35 and the Crux35 HD
    ("Crux3 NLR Frame Kit", "frame", "CRUX3 NLR"),  # one model with its variant word
    ("Mobula7 Frame V2 75mm Brushless frame", "frame", "MOBULA7 FRAME V2"),  # the version after the part word
    ("Happymodel Mobula7 V3 Frame 75mm 2s whoop Frame upgrade spare part", "frame", "MOBULA7 V3"),
    ("Happymodel Nano5 1200tvl analog camera for Mobula6 2024 0.8mm/1.0mm option", "camera", None),  # two SKUs
    ("Beecore_BL F3 1S brushless flight control integrated four in one power adjustment, built-in OSD Tinywhoop flight control", "stack", "BEECORE_BL F3"),
    ("Beecore VTX brushed flight controller for Tiny whoop Built-in Betaflight OSD and 25mw VTX with Smartaudio", None, None),  # brushed boards
    ("Beecore Lite Silverware Brushed Flight Controller w/ Bayang Protocol for Tiny Whoop Blade Inductrix", None, None),
    ("BeecoreX FR Brushed F4+ESC +VTX+RX+OSD Flight Controller For Brushed Tiny Whoop", None, None),
    ("Whoop_VTX 5.8g 40ch 25mw~200mw switchable VTX for Brushed/Brushles whoop", "vtx", "WHOOP_VTX"),  # a VTX for brushed whoops is a VTX
    ("Happymodel EX0802 New series brushless motor for Mobula6 Mobula6 HD", "motor", "EX0802"),  # no KV in the title: held at parse
    ("CrazybeeX v1.0 All-IN-ONE flight controller 1-2s compatible for brushless whoops", "flight_controller", "CRAZYBEEX V1.0"),  # the excerpt: 5in1, a twin
    ("Crazybee F3 Pro Flight Controller 5A 1-2S Compatible Flysky/Frsky/DSMX Receiver", "flight_controller", None),  # one board per receiver
    ("Mobula6 2024 spare part Camera Nano7 1/3 CMOS 800TVL FPV Camera", "camera", None),  # the excerpt names its maker, RunCam
]

# the twelve posts whose excerpt changes the naming: url: (category, MPN, the excerpt's words behind each change)
EXCERPT_SAYS = {
    NANO7: (None, None, ["another maker: 'Manufacturer: RunCam'"]),
    X12: ("stack", None, ["several versions: 'receiver option'"]),
    CRUX3_NLR_PROPELLER: (None, None, ["another maker: 'Brand Name: Gemfan'"]),
    POST + "2020/09/28/crazybeex-fr-fs-pnp-v2-2-all-in-one-flight-controller-1-2s-compatible-for-brushless-whoops-and-toothpick/": ("stack", None, ["a built-in ESC: '5in1 AIO'"]),
    CRAZYBEEX_FR_FS_PNP: ("stack", None, ["a built-in ESC: '5in1 AIO'"]),
    CRAZYBEEX: ("stack", None, ["a built-in ESC: '5in1 AIO'",
                                "the same excerpt as the post 'CrazybeeX FR/FS/PNP v1.0 All-IN-ONE flight controller 1-2s compatible for brushless whoops', which names several versions"]),
    CRAZYBEE_F4_LITE: ("stack", None, ["several versions: '(Frsky SPI RX version)', 'Frsky version', '(Flysky SPI RX version)', 'Flysky version'"]),
    CRAZYBEE_F4_PRO_V3: ("stack", None, ["a built-in ESC: 'Built-in 10A(each) Blheli_S 4in1 ESC'", "several versions: '(Frsky version)', '(Flysky version)', '(No RX version)'"]),
    POST + "2019/05/18/crazybee-f4-pro-v2-1-flight-controller-2-3s-lipo-compatible/": ("flight_controller", None, ["several versions: '(Frsky version)', '(Flysky version)'"]),
    POST + "2019/03/19/crazybee-f4-pro-v2-0-1-3s-compatible-flight-controller-for-brushless-whoop-internal-frsky-flysky-dsm2-dsmx-protocol-rx/": (
        "stack", None, ["a built-in ESC: 'Built-in 5A(each) Blheli_S 4in1 ESC'"]),
    POST + "2019/01/08/crazybee-f4-pro-1-2s-flight-controller-for-brushless-whoop-internal-frsky-flysky-dsm2-dsmx-protocol-rx/": (
        "stack", None, ["a built-in ESC: 'Built-in 5A(each) Blheli_S 4in1 ESC'"]),
    CRAZYBEE_F3_PRO: ("stack", None, ["a built-in ESC: 'internal 4in1 ESC'"]),
}

# every part the saved grid names (category, MPN), sorted; the other 189 posts carry no MPN or no category
NAMED = [
    ("esc", "BS30D"), ("esc", "BS415"), ("esc", "BS430"), ("esc", "TEENY1S"),
    ("flight_controller", "CROSSF4 ELRS"), ("flight_controller", "PANCAKE"),
    ("frame", "BWHOOP65"), ("frame", "BWHOOP75"), ("frame", "CINE8"), ("frame", "CRUX3 NLR"), ("frame", "MOBULA7 FRAME V2"), ("frame", "MOBULA7 V3"),
    ("frame", "MOBULA8"),
    ("motor", "EX0802"), ("motor", "EX0802 19000KV"), ("motor", "EX1002 20000KV"), ("motor", "EX1102"), ("motor", "EX1103"), ("motor", "EX1103 11000KV"),
    ("motor", "EX1103S 7000KV"), ("motor", "EX1105 5200KV"), ("motor", "EX1202.5"), ("motor", "EX1203"), ("motor", "EX1204"), ("motor", "EX1404"),
    ("motor", "RS0802"), ("motor", "RS1102"), ("motor", "SE0603"), ("motor", "SE0702"), ("motor", "SE0802"),
    ("receiver", "EP1 DUAL"), ("receiver", "EPW6 TCXO"), ("receiver", "ES900 DUAL RX"), ("receiver", "ES900RX"), ("receiver", "SP09X"), ("receiver", "SPEKI+"),
    ("stack", "BEECORE_BL F3"), ("stack", "CRAZYBEEF4 PRO V3.1"), ("stack", "CRAZYBEEG473 V1.0"), ("stack", "CRAZYBEEX DXS F4"), ("stack", "CRAZYF4 ELRS"),
    ("stack", "CRAZYF405HD ELRS"), ("stack", "CRAZYF411"), ("stack", "CRAZYF411 ELRS"), ("stack", "CRUXF405HD ELRS"), ("stack", "SUPER F405HD ELRS"),
    ("stack", "SUPERX ELRS V1.0"), ("stack", "SUPERX ELRS V2.0"), ("stack", "SUPERX HD ELRS"), ("stack", "TEENYF3 PRO"), ("stack", "TEENYF4 PRO"),
    ("stack", "X1"), ("stack", "X12 ELRS PRO V1.1"), ("stack", "X14 ELRS"), ("stack", "X2"),
    ("vtx", "DIAMOND VTX"), ("vtx", "OVX306"), ("vtx", "WHOOP_VTX"),
]
# the named parts no title holds at parse: they become records when their posts print the required fields
NOT_HELD_BY_TITLE = ["BS30D", "BS415", "BS430", "BWHOOP65", "BWHOOP75", "CINE8", "CRUX3 NLR", "DIAMOND VTX", "EP1 DUAL", "EPW6 TCXO", "ES900 DUAL RX", "ES900RX",
                     "EX0802 19000KV", "EX1002 20000KV", "EX1103 11000KV", "EX1103S 7000KV", "EX1105 5200KV", "MOBULA7 FRAME V2", "MOBULA7 V3", "MOBULA8", "OVX306",
                     "SP09X", "SPEKI+", "TEENY1S", "WHOOP_VTX"]

# every post the grid files as a flight controller or a stack: (title, the words that state a receiver, the words that state a VTX), read as a title;
# a list of the board's parts ('FC/ESC/RX/VTX') states each part it names, and a board counted 5-in-1 states both by its count where no carry word or
# list names the part
BOARDS = [
    ("X14 ELRS 5-IN-1 AIO flight controller built-in 2.4G UART ELRS V3.0 and OPENVTX", "built-in 2.4G UART ELRS", "built-in 2.4G UART ELRS V3.0 and OPENVTX"),
    ("CrazybeeG473 V1.0 AIO 5-IN-1 flight controller built-in UART ELRS and 5.8G openvtx", "built-in UART ELRS", "built-in UART ELRS and 5.8G openvtx"),
    ("SuperX ELRS V2.0 AIO 5IN1 AIO flight controller", "AIO 5IN1", "AIO 5IN1"),
    ("SuperX ELRS V1.0 AIO 5IN1 AIO flight controller", "AIO 5IN1", "AIO 5IN1"),
    ("Super F405HD ELRS AIO 3in1 Flight controller built-in UART 2.4G ELRS and 20A ESC for HD Whoops 25.5x25.5mm mount hole", "built-in UART 2.4G ELRS", None),
    ("CruxF405HD ELRS AIO 3in1 Flight controller built-in UART 2.4G ELRS and 20A ESC for Toothpick 20mmx20mm mount hole", "built-in UART 2.4G ELRS", None),
    ("X12 ELRS Pro v1.1 5-IN-1 AIO flight controller built-in 2.4G ELRS V3.0 and OPENVTX", "built-in 2.4G ELRS", "built-in 2.4G ELRS V3.0 and OPENVTX"),
    ("SuperX HD ELRS 1-2S AIO flight controlelr built-in 12A esc and UART elrs receiver for Digital whoop", "built-in 12A esc and UART elrs", None),
    ("CrazyF405HD ELRS 1-2S AIO FC built-in UART ELRS receiver and 12A BLHELI_S ESC", "built-in UART ELRS", None),
    ("CrossF4 ELRS 1-2S flight controller for Tinywhoop with BMI270 IMU and serial UART ELRS V3.0 receiver", "with BMI270 IMU and serial UART ELRS", None),
    ("Happymodel CrazyF411 ELRS AIO 4in1 Flight controller built-in UART 2.4G ELRS and 20A ESC for Toothpick", "built-in UART 2.4G ELRS", None),
    ("Superbee F4 Lite AIO flight controller ELRS / FRSKY version for 1S tiny whoop drone", None, None),
    (PANCAKE_TITLE, "built-in SPI ELRS", "built-in SPI ELRS 2.4G and 400mw Openvtx"),
    ("Happymodel DiamondF4 ELRS/FRSKY AIO 5-IN-1 Flight controller built-in OPENVTX ESC OSD Receiver", "built-in OPENVTX ESC OSD Receiver", "built-in OPENVTX"),
    ("X12 AIO 5-IN-1 Flight controller built-in 12A ESC and OPENVTX Support 1-2S", "AIO 5-IN-1", "built-in 12A ESC and OPENVTX"),
    ("ELRS X2 AIO 2-4S Flight controller built-in SPI 2.4G ELRS and 12A ESC 25.5mmx25.5mm for Mobula7 HDZERO", "built-in SPI 2.4G ELRS", None),
    ("Happymodel ELRS X1 AIO 2-4S Flight controller built-in SPI 2.4G ELRS and 12A ESC for Toothpick", "built-in SPI 2.4G ELRS", None),
    ("Happymodel ELRSF4 2G4 V3.1 V3.3 AIO 5in1 Flight controller built-in SPI 2.4GHz ELRS RX", "built-in SPI 2.4GHz ELRS", "AIO 5in1"),
    ("Happymodel CrazyF4 ELRS AIO 5in1 Flight controller built-in 900MHz ELRS RX", "built-in 900MHz ELRS", "AIO 5in1"),
    ("Cine8 spare part —CrazybeeF4 PRO V3.1 flight controller built-in 12A Blheli_s ESC and Diversity 2.4g SPI Frsky rx", "built-in 12A Blheli_s ESC and Diversity 2.4g SPI Frsky",
     None),
    ("CrazyF411 AIO F4 FC built-in 20/25A ESC OSD/Frsky diversity receiver for Toothpick", "built-in 20/25A ESC OSD/Frsky", None),
    ("CrazybeeX FR/FS/PNP v2.2 All-IN-ONE flight controller 1-2s compatible for brushless whoops and toothpick", None, None),
    ("CrazybeeX DXS F4 1-2s AIO 5in1 flight controller built-in vtx/dsm2dsmx receiver/esc/osd", "built-in vtx/dsm2dsmx receiver", "built-in vtx"),
    ("CrazybeeX FR/FS/PNP v1.0 All-IN-ONE flight controller 1-2s compatible for brushless whoops", None, None),
    ("CrazybeeX v1.0 All-IN-ONE flight controller 1-2s compatible for brushless whoops", None, None),
    ("Crazybee F4 Lite 1s flight controller for tiny whoop FC/ESC/RX/VTX 4in1", "FC/ESC/RX/VTX", "FC/ESC/RX/VTX"),  # its list of the board's parts
    ("Crazybee F4 Pro V3.0 2-4S compatible flight controller", None, None),
    ("Crazybee F4 PRO V2.1 flight controller 2-3s Lipo compatible", None, None),
    ("Crazybee F4 Pro V2.0 1-2S compatible flight controller for Mobula7 Internal Frsky/Flysky/DSM2/DSMX protocol RX", "Internal Frsky", None),
    ("Crazybee F4 Pro V1.0 1-2S compatible flight controller for Brushless whoop Internal Frsky/Flysky/DSM2/DSMX protocol RX", "Internal Frsky", None),
    ("Crazybee F3 Pro Flight Controller 5A 1-2S Compatible Flysky/Frsky/DSMX Receiver", None, None),
    ("Crazybee F3 flight controller built-in OSD and 4IN1 ESC Frsky/Flysky/DSMX version", "built-in OSD and 4IN1 ESC Frsky", None),
    ("16x16mm TeenyF3 Pro Flytower F3 OSD Flight Controller w/ Buck-Boost Converter & 5A BL_S DShot600 ESC", None, None),
    ("16x16mm TeenyF4 Pro 1-2S Flytower F4 OSD FC w/ Buck-Boost Converter & 5A BL_S DShot600 4In1 ESC", None, None),
    ("Beecore_BL F3 1S brushless flight control integrated four in one power adjustment, built-in OSD Tinywhoop flight control", None, None),
]


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html; charset=UTF-8", sha256="0" * 64, path="/tmp/x.html")


def parse(url: str, category: str | None = None):
    fixture, cat, mpn, title = PAGES[url]
    return A.parse_specs(capture(url), fixture_bytes(FX, fixture), category or cat, mpn, title)


@functools.cache
def _grid() -> tuple[tuple[str, dict], ...]:
    return tuple(A.index_entries(fixture_text(FX, "news-2_excerpt.html"), LISTING))


def grid_entries() -> dict[str, dict]:
    """The saved grid's entries in page order (parsed once; each call gets its own copy)."""
    return {u: dict(e) for u, e in _grid()}


def by_title(title: str) -> list[tuple[str, dict]]:
    found = [(u, e) for u, e in grid_entries().items() if e["title"] == title]
    assert found, title
    return found


def grid_excerpt(url: str) -> str:
    """The excerpt paragraph the saved grid prints for a post, as text (read here without the adapter)."""
    page = fixture_text(FX, "news-2_excerpt.html")
    block = page.split(f'<a href="{url}"', 1)[1].split("<article", 1)[0]
    m = re.search(r'<div class="entry-excerpt">(.*?)</div>', block, re.S)
    assert m, f"no excerpt kept for {url}"
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))).strip()


def sentence_of(url: str, words: str) -> str:
    """The sentence of a post's saved excerpt that holds `words`."""
    found = [s for s in re.split(r"(?<=[.!?])\s+", grid_excerpt(url)) if words in s]
    assert found, words
    return found[0]


def pancake_lines() -> list[str]:
    return hm.post_lines(hm.post_body(fixture_text(FX, "product_pancake_excerpt.html"))[0])


def robots_cache() -> RobotsCache:
    rc = RobotsCache(None)
    rc.load_text("www.happymodel.cn", fixture_text(FX, "robots.txt"))
    return rc


# ---------------------------------------------------------------- registry and register row

def test_adapter_is_registered_built_and_permitted_by_its_register_row():
    assert REGISTRY["happymodel"] is A and A in adapters(kind="manufacturer", status="built")
    assert A.hosts == ("happymodel.cn",) and A.seeds == (LISTING,) and A.brand == "Happymodel" and A.route.value == "http" and A.platform == "custom"
    assert adapter_for_url(EP1_DUAL, kind="manufacturer") is A and A.describe()["kind"] == "manufacturer"
    reg = Register()
    rule = reg.check(LISTING)  # the registry consistency rule: a built adapter with seeds is one the register permits
    assert reg.rule_for_host("www.happymodel.cn") is rule and rule.publisher.startswith("Happymodel")
    assert (rule.terms.value, rule.robots.value, rule.cost.value, rule.access.value, rule.licence.value, rule.read_on) == ("silent", "allowed", "free", "http", "unknown", "2026-11-07")
    assert reg.cost_flag(LISTING) is None
    assert "All rights reserved" in rule.note and "WTVCPBlocker" in rule.note and "news-2" in rule.note


def test_the_register_row_decides_the_licence():
    """The adapter declares licence unknown, as the T-Motor, APC and KDE adapters do, and apply_rule gives each record the row's licence:
    unknown, since the site publishes no grant (SCR-048: a row reads commercial_ok only when its note quotes one), with that basis
    stated on the row beside the copyright line, the only rights statement."""
    rec = parse(EP1_DUAL)
    assert A.licence.value == "unknown" and rec.source.licence.value == "unknown"
    rule = Register().check(EP1_DUAL)
    apply_rule(rec, rule)
    assert (rec.source.licence.value, rec.source.terms.value, rec.source.cost.value, rec.source.robots.value) == ("unknown", "silent", "free", "allowed")
    assert "No licence is published" in rule.note and "which no record copies" in rule.note


def test_saved_robots_and_page_list_agree_with_the_register_row():
    """robots.txt is an Apache .htaccess fragment: no RFC 9309 group, so every path is allowed for us; it names 30 SEO crawlers, not
    our token. The site's published pages hold no terms, privacy or legal page; every page carries only the copyright line."""
    raw = fixture_bytes(FX, "robots.txt")
    assert len(raw) == 1659 and b"\n" not in raw and raw.count(b"\r") == 114  # CR line ends, kept byte for byte
    text = raw.decode()
    assert "# BEGIN WTVCPBlocker" in text and Robots.parse(text).groups == [] and "user-agent:" not in text.lower()
    bots = re.findall(r'SetEnvIfNoCase User-Agent "([^"]+)" block_bot', text)
    assert len(bots) == 30 and "AhrefsBot" in bots and not any("rotorforge" in b.lower() for b in bots)
    rc = robots_cache()
    for u in (LISTING, EP1_DUAL, PANCAKE, "https://www.happymodel.cn/index.php/wp-json/wp/v2/pages", "https://www.happymodel.cn/wp-admin/"):
        assert rc.allowed(u), u
    assert rc.sitemaps("www.happymodel.cn") == [] and rc.crawl_delay("www.happymodel.cn") is None
    pages = json.loads(fixture_text(FX, "wp-json_pages_excerpt.json"))
    titles = [p["title"]["rendered"] for p in pages]
    assert titles == ["Feedbacks", "Download", "Contact", "New Arrival", "Team Pilots", "About Us", "Support", "Home"]
    assert not any(re.search(r"term|condition|privacy|legal|policy|disclaim|copyright|statement", t + p["slug"], re.I) for t, p in zip(titles, pages))
    for fixture, *_ in PAGES.values():
        assert "© Quzhou Yunduan Intelligent Technology Co., Ltd.(Happymodel) 2009-2024. All rights reserved." in fixture_text(FX, fixture)
    assert "© Quzhou Yunduan Intelligent Technology Co., Ltd.(Happymodel) 2009-2024. All rights reserved." in fixture_text(FX, "news-2_excerpt.html")


# ---------------------------------------------------------------- discovery

def test_discovery_files_every_grid_post_named_from_its_title_and_excerpt(tmp_path):
    sess = FakeSession()
    sess.add(LISTING, 200, fixture_bytes(FX, "news-2_excerpt.html"), "text/html; charset=UTF-8")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.happymodel.cn": fixture_text(FX, "robots.txt")})
    rep = jobs.discover("happymodel", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 247 and sess.urls() == [LISTING]  # one request: the grid holds every post it lists
    fr = Frontier(rt.settings.frontier_dir, "happymodel")
    assert len(fr.records) == 247 and all(r.kind == "product" and r.parent_url == LISTING for r in fr.records.values())
    assert all(A.is_product_url(u) for u in fr.records)
    ep1 = fr.records[EP1_DUAL].meta
    assert ep1 == {"title": "Happymodel EP1 Dual receiver true diversity 2.4Ghz ExpressLRS RX", "category": "receiver", "mpn": "EP1 DUAL",
                   "categories": ["elrs", "2-4g-system"], "date": "2022-09-01T16:01:35+00:00"}
    assert fr.records[CRAZYBEE_F4_PRO_V3].meta["excerpt_says"] == EXCERPT_SAYS[CRAZYBEE_F4_PRO_V3][2]  # the frontier keeps the excerpt's words
    named = {u: (r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()}
    for url, (_, category, mpn, _title) in PAGES.items():
        assert named[url] == (category, mpn), url
    assert named[POST + "2025/01/08/7419/"] == (None, None)  # a canopy behind a numeric slug: held for a human
    assert sorted((c, m) for c, m in named.values() if c and m) == NAMED
    assert sum(1 for c, m in named.values() if c and not m) == 45 and sum(1 for c, _ in named.values() if c is None) == 144


def test_the_full_grid_names_58_parts_and_holds_the_rest():
    """All 247 posts of the saved page: 58 carry a category and an MPN, each MPN once; 45 have a category and no MPN (several models or
    versions, or no model name); 144 name no catalogue part (aircraft, accessories, other makers' products, brushed boards, two parts on
    one board)."""
    entries = list(grid_entries().values())
    named = sorted((e["category"], e["mpn"]) for e in entries if e["category"] and e["mpn"])
    assert len(entries) == 247 and named == NAMED and len({m for _, m in named}) == 58  # no two posts share an MPN, so none share an id
    assert Counter(c for c, _ in named) == {"stack": 19, "motor": 17, "frame": 7, "receiver": 6, "esc": 4, "vtx": 3, "flight_controller": 2}
    assert Counter(e["category"] for e in entries if e["category"] and not e["mpn"]) == {
        "stack": 12, "frame": 11, "antenna": 9, "battery": 4, "flight_controller": 2, "vtx": 2, "propeller": 2, "camera": 1, "receiver": 1, "charger": 1}
    assert sum(1 for e in entries if e["category"] is None) == 144
    # a motor named by its bare stator code (the title lists several KVs or none) is held at parse: 5 of the 17 name one KV
    assert [m for c, m in named if c == "motor" and m.endswith("KV")] == ["EX0802 19000KV", "EX1002 20000KV", "EX1103 11000KV", "EX1103S 7000KV", "EX1105 5200KV"]


def test_the_excerpt_changes_twelve_posts_and_each_change_quotes_it():
    """Exactly twelve posts are named differently from their titles because of what the grid's excerpt prints; each entry carries the
    excerpt's words behind each change, and every quoted phrase is in the saved excerpt (the twin's quote is the other post's title)."""
    entries = grid_entries()
    changed = {u: (e["category"], e["mpn"], e["excerpt_says"]) for u, e in entries.items() if "excerpt_says" in e}
    assert changed == EXCERPT_SAYS
    for url, (_c, _m, says) in EXCERPT_SAYS.items():
        for reason in says:
            for quoted in re.findall(r"'([^']+)'", reason):
                if reason.startswith("the same excerpt as the post"):
                    (twin, e), = by_title(quoted)
                    assert grid_excerpt(twin) == grid_excerpt(url) and twin != url
                else:
                    assert quoted in grid_excerpt(url), (url, quoted)


def test_index_entries_read_title_category_and_date_from_each_article():
    entries = grid_entries()
    assert list(entries)[0] == POST + "2026/08/06/mobula8-o4-wide-2s-85mm-digital-hd-micro-fpv-whoop/"  # page order, newest first
    assert list(entries)[-1] == POST + "2018/05/31/bs30d-2s-6s-blheli_s-esc-with-rgb-led/"
    assert entries[EX1103]["categories"] == ["bassline-spare-parts", "motor"] and entries[OVX306]["categories"] == ["openvtx"]
    assert entries[PANCAKE]["title"].endswith("compatible with 20x20 and 35.5x35.5 stack")  # entities decoded: '20&#215;20' is 20x20
    for title, category, mpn in GRID:
        for url, e in by_title(title):
            assert (e["category"], e["mpn"]) == EXCERPT_SAYS.get(url, (category, mpn, None))[:2], url
    overridden = sorted(e["title"] for t, _, _ in GRID for url, e in by_title(t) if url in EXCERPT_SAYS)
    assert overridden == ["Crazybee F3 Pro Flight Controller 5A 1-2S Compatible Flysky/Frsky/DSMX Receiver", "Crazybee F4 Pro V3.0 2-4S compatible flight controller",
                          "CrazybeeX FR/FS/PNP v1.0 All-IN-ONE flight controller 1-2s compatible for brushless whoops",
                          "CrazybeeX v1.0 All-IN-ONE flight controller 1-2s compatible for brushless whoops",
                          "Mobula6 2024 spare part Camera Nano7 1/3 CMOS 800TVL FPV Camera", "X12 AIO 5-IN-1 Flight controller built-in 12A ESC and OPENVTX Support 1-2S"]


def test_only_the_grids_articles_are_filed():
    """The footer's News widget links the three newest posts in <article> tags without data-name: they add no entry, and those posts
    keep the grid's own title, categories and date. A mini post that links a post outside the grid is not filed (page built here)."""
    page = fixture_text(FX, "news-2_excerpt.html")
    tags = re.findall(r"<article\b[^>]*>", page)
    assert len(tags) == 250 and sum('data-name="' in t for t in tags) == 247 and tags.count('<article class="post-format-standard">') == 3
    assert page.count('<div class="entry-excerpt">') == 247  # every grid article's excerpt is kept
    whoop = grid_entries()[POST + "2026/08/05/mobula7-o4-2s-80mm-digital-hd-micro-fpv-whoop-2/"]
    assert whoop["categories"] == ["whoop-drones"] and whoop["date"].startswith("2026-08-05") and whoop["category"] is None
    built = ('<html><body><p>Page built in the test: one grid article and one footer mini post.</p>'
             '<article class="post" data-name="X12 AIO 5-IN-1 Flight controller built-in 12A ESC and OPENVTX Support 1-2S"><h3 class="entry-title">'
             '<a href="https://www.happymodel.cn/index.php/2022/04/05/x12-aio-5-in-1-flight-controller-built-in-12a-esc-and-openvtx/">X12</a></h3></article>'
             '<article class="post-format-standard"><a href="https://www.happymodel.cn/index.php/2022/09/01/happymodel-ep1-dual-receiver-true-diversity-2-4ghz-expresslrs-rx/">'
             'EP1 Dual</a></article></body></html>')
    assert [u for u, _ in A.index_entries(built, LISTING)] == [X12]


def test_index_entries_fall_back_to_the_post_links_when_the_grid_is_gone():
    """A page without grid articles (the theme changed) still files its post links, named from the URL; attachment and category links are not posts."""
    page = ('<html><body><a href="/index.php/2022/09/01/happymodel-ep1-dual-receiver-true-diversity-2-4ghz-expresslrs-rx/">EP1 Dual</a>'
            '<a href="/index.php/2022/09/01/happymodel-ep1-dual-receiver-true-diversity-2-4ghz-expresslrs-rx/1-120/">picture</a>'
            '<a href="/index.php/category/product/motor/">Motor</a><a href="/index.php/2025/01/08/7419/">canopy</a></body></html>')
    entries = dict(A.index_entries(page, LISTING))
    assert entries == {EP1_DUAL: {"category": "receiver", "mpn": "EP1 DUAL"}, POST + "2025/01/08/7419/": {"category": None, "mpn": None}}


# ---------------------------------------------------------------- category and MPN

@pytest.mark.parametrize(("title", "category", "mpn"), GRID)
def test_category_and_mpn_from_the_publishers_titles(title, category, mpn):
    url, entry = by_title(title)[0]
    assert A.category_of(url, None, title, entry["categories"]) == category
    assert hm.happymodel_mpn(title, category) == mpn


def test_a_model_named_twice_is_two_models_and_names_no_mpn():
    """'Crux35 Crux35 HD ... Frame Kit' names the Crux35 and the Crux35 HD, filed under both aircraft: the frame has no one name."""
    e = grid_entries()[CRUX35_FRAME]
    assert (e["category"], e["mpn"], e["categories"]) == ("frame", None, ["crux35-and-crux35-hd-spare-parts"])
    assert hm.product_name("Crux35 Crux35 HD 3.5inch FPV Racer drone Frame Kit", "frame") is None
    assert hm.product_name("Crux3 NLR Frame Kit", "frame") == "CRUX3 NLR"  # one model token with its variant word is one name


def test_a_version_after_the_part_word_stays_in_the_mpn():
    """'Mobula7 Frame V2' keeps its V2, as the post's own model line does; the V3 frame keeps its V3; no frame is named 'MOBULA7' alone."""
    e = grid_entries()[MOBULA7_FRAME_V2]
    assert (e["category"], e["mpn"]) == ("frame", "MOBULA7 FRAME V2")
    assert "Model: M7FRAME V2" in grid_excerpt(MOBULA7_FRAME_V2)
    (_, v3), = by_title("Happymodel Mobula7 V3 Frame 75mm 2s whoop Frame upgrade spare part")
    assert v3["mpn"] == "MOBULA7 V3" and ("frame", "MOBULA7") not in NAMED
    assert hm.product_name("Happymodel Mobula7 V3 Frame 75mm 2s whoop Frame upgrade spare part", "frame") == "MOBULA7 V3"  # a figure after the part word is no version


def test_four_in_one_in_words_makes_a_flight_controller_a_stack():
    """'integrated four in one power adjustment' is Happymodel's wording for the Beecore_BL F3's 4-in-1 ESC: a stack, like '4in1'."""
    e = grid_entries()[BEECORE_BL]
    assert (e["category"], e["mpn"]) == ("stack", "BEECORE_BL F3")
    assert hm.title_category("BS415 BLHELI_S 15A 20x20mm four in one tune 2-4s", ("esc",)) == "esc"  # on an ESC the count changes nothing


def test_brushed_boards_name_no_part():
    """A brushed board drives brushed motors itself, without an ESC; the engine builds brushless motors with ESCs, so none is filed."""
    for title in ("Beecore VTX brushed flight controller for Tiny whoop Built-in Betaflight OSD and 25mw VTX with Smartaudio",
                  "Beecore Lite Silverware Brushed Flight Controller w/ Bayang Protocol for Tiny Whoop Blade Inductrix",
                  "BeecoreX FR Brushed F4+ESC +VTX+RX+OSD Flight Controller For Brushed Tiny Whoop"):
        (_, e), = by_title(title)
        assert (e["category"], e["mpn"]) == (None, None), title
    assert "You only need to buy an FPV camera and brushed motors" in grid_excerpt(BEECOREX_FR)
    assert grid_entries()[BEECORE_BL]["category"] == "stack"  # '1S brushless flight control' is no brushed board


def test_an_option_list_names_no_one_part():
    """'0.8mm/1.0mm option': the Nano5 post prints two SKUs, one per connector, so the camera has no one MPN."""
    e = grid_entries()[NANO5]
    assert (e["category"], e["mpn"]) == ("camera", None)
    text = grid_excerpt(NANO5)
    assert "0.8mm connector version 3D10132" in text and "1.0mm connector version 3D10133" in text


def test_a_motor_titled_without_a_kv_is_held():
    """The EX0802 post's title names no KV and its text lists four, each with its own cell range: one record would mix them."""
    e = grid_entries()[EX0802_NEW]
    assert (e["category"], e["mpn"]) == ("motor", "EX0802")
    text = grid_excerpt(EX0802_NEW)
    assert "KV: 14000KV 19000KV 22000KV 25000KV optional" in text
    assert "No. of Cells(Lipo): 19000KV/22000KV/25000KV compatible with only 1S lipo 14000KV compatible with 1-2S lipo" in text
    # the hold reads the title; the saved EX1103 page stands in for the EX0802 post, which was not fetched
    rec = A.parse_specs(capture(EX0802_NEW), fixture_bytes(FX, "product_ex1103-kv11000_excerpt.html"), "motor", "EX0802", e["title"])
    assert is_held(rec).startswith("the title names no KV")


def test_an_excerpt_that_states_an_esc_makes_a_flight_controller_a_stack():
    """Seven flight controller titles say nothing of an ESC while their saved excerpts state one (EXCERPT_SAYS), so the grid files them as
    stacks; the three wordings are checked here: an ESC described after a carry word, the board counted 5-in-1 beside 'AIO', 'internal'."""
    for url, words in ((CRAZYBEE_F4_PRO_V3, "Built-in 10A(each) Blheli_S 4in1 ESC"), (CRAZYBEEX, "5in1 AIO"), (CRAZYBEE_F3_PRO, "internal 4in1 ESC")):
        e = grid_entries()[url]
        assert hm.title_category(e["title"], tuple(e["categories"]), url) == "flight_controller" and e["category"] == "stack", url
        assert words in grid_excerpt(url) and hm.excerpt_esc(grid_excerpt(url)) == words, url
    assert "the first 5in1 AIO flight controller" in grid_excerpt(CRAZYBEEX)
    # the excerpt of the one flight controller left named with a saved page states no ESC: 'Compatible with 20x20 or 35.5x35.5…' is cut
    assert hm.excerpt_esc(grid_excerpt(PANCAKE)) is None and "Compatible with 20x20 or 35.5x35.5" in grid_excerpt(PANCAKE).replace("×", "x")


def test_an_excerpt_runs_lines_together_so_only_words_that_name_the_esc_count():
    """The TeenyF3 Pro's excerpt runs 'Built-in Buck-Boost Converter' into the next line's 'Receiver: PPM, Spektrum ...'; a carry word's
    reach would read a receiver there. The excerpt rule takes only words that name the part directly, and reads no receiver at all."""
    (url, e), = by_title("16x16mm TeenyF3 Pro Flytower F3 OSD Flight Controller w/ Buck-Boost Converter & 5A BL_S DShot600 ESC")
    text = grid_excerpt(url)
    assert "Built-in Buck-Boost Converter Receiver: PPM, Spektrum 1024/2048, SBUS" in text
    assert hm.built_in(text, "receiver") == "Built-in Buck-Boost Converter Receiver"  # what the post-line rule would read on the run-together text
    assert hm.excerpt_esc(text) is None  # the ESC is in the title ('5A BL_S DShot600 ESC'), which makes the board a stack
    assert e["category"] == "stack"


def test_version_labels_count_receivers_not_spellings():
    """The Crazybee F4 Lite's excerpt prints four version phrases for two boards ('(Frsky SPI RX version)' and 'Frsky version' are one);
    the Crazybee F4 Pro V3.0's three for three; a text that names one version names one part."""
    lite = grid_excerpt(CRAZYBEE_F4_LITE)
    assert hm.versions_named(lite) == ["(Frsky SPI RX version)", "Frsky version", "(Flysky SPI RX version)", "Flysky version"]
    assert hm.versions_named(grid_excerpt(CRAZYBEE_F4_PRO_V3)) == ["(Frsky version)", "(Flysky version)", "(No RX version)"]
    frsky_only = lite.split("(Flysky SPI RX version)")[0]  # the saved text up to where the Flysky board begins
    assert "(Frsky SPI RX version)" in frsky_only and "Frsky version" in frsky_only and hm.versions_named(frsky_only) == []
    assert hm.versions_named(grid_excerpt(X12)) == ["receiver option"]  # 'also provide other receiver option like SPI Frsky receiver'
    assert "also provide other receiver option like SPI Frsky receiver" in grid_excerpt(X12)
    assert hm.versions_named(grid_excerpt(EP1_DUAL)) == []


def test_two_posts_with_one_excerpt_are_one_product():
    """The CrazybeeX v1.0 post prints the CrazybeeX FR/FS/PNP v1.0 post's excerpt word for word: one product, whose other title names
    three versions, so neither names one part. The SuperX ELRS V1.0 and V2.0 posts also share an excerpt, but neither title names
    versions, and each keeps its own name."""
    assert grid_excerpt(CRAZYBEEX) == grid_excerpt(CRAZYBEEX_FR_FS_PNP)
    entries = grid_entries()
    assert (entries[CRAZYBEEX]["category"], entries[CRAZYBEEX]["mpn"]) == ("stack", None)
    assert hm.happymodel_mpn(entries[CRAZYBEEX]["title"], "stack") == "CRAZYBEEX V1.0"  # what the title alone would name
    assert grid_excerpt(SUPERX_ELRS_V1) == grid_excerpt(SUPERX_ELRS_V2)
    assert (entries[SUPERX_ELRS_V1]["mpn"], entries[SUPERX_ELRS_V2]["mpn"]) == ("SUPERX ELRS V1.0", "SUPERX ELRS V2.0")
    assert "excerpt_says" not in entries[SUPERX_ELRS_V1] and "excerpt_says" not in entries[SUPERX_ELRS_V2]


def test_an_excerpt_that_names_another_maker_names_no_happymodel_part():
    """'Manufacturer: RunCam' (the Nano7 camera) and 'Brand Name: Gemfan' (the Crux3 NLR propeller): another maker's product sold on the
    site, as the title rule holds 'Gemfan D51 ... propeller'; a co-branded maker line names Happymodel and changes nothing."""
    for url, line in ((NANO7, "Manufacturer: RunCam"), (CRUX3_NLR_PROPELLER, "Brand Name: Gemfan")):
        assert line in grid_excerpt(url) and hm.other_maker(grid_excerpt(url)) == line
        assert grid_entries()[url]["category"] is None
    (url, e), = by_title("Mobula7 HDZERO 2-3S 75mm HD FPV Brushless whoop")
    assert "Brand Name: HDZERO and HappyModel Co-branded" in grid_excerpt(url) and hm.other_maker(grid_excerpt(url)) is None
    assert hm.other_maker(grid_excerpt(MOBULA7_FRAME_V2)) is None and hm.other_maker(grid_excerpt(EX0802_NEW)) is None  # 'Brand name: Happymodel'


def test_product_urls_and_naming_from_the_url_alone():
    assert A.is_product_url(EP1_DUAL) and A.is_product_url(POST + "2025/01/08/7419/") and A.is_product_url(EP1_DUAL.rstrip("/"))
    for u in (LISTING, EP1_DUAL + "1-120/", POST + "category/product/motor/", POST + "2022/09/01/", "https://www.happymodel.cn/",
              "https://other.example/index.php/2022/09/01/happymodel-ep1-dual-receiver/"):
        assert not A.is_product_url(u), u
    # the sitemap and link branches of discovery name a page from its URL: the slug carries the title without its dots
    assert (A.category_of(EP1_DUAL), A.mpn_of(None, None, EP1_DUAL.rstrip("/").rsplit("/", 1)[-1])) == ("receiver", "EP1 DUAL")
    assert (A.category_of(EX1103), A.mpn_of(None, None, "bassline-spare-part-ex1103-kv11000-brushless-motor")) == ("motor", "EX1103 11000KV")
    assert (A.category_of(OVX306), A.mpn_of(None, None, OVX306)) == ("vtx", "OVX306")
    assert A.category_of(POST + "2025/01/08/7419/") is None and A.mpn_of(None, None, "7419") is None
    assert A.category_of(POST + "2018/08/31/irangex-fli14-mini-flysky-receiver-w-rssi-osd-double-antenna-500m-distance-for-fs-i6-fs-i6s/") is None
    # a brand after 'for' is what the part fits, not who makes it
    assert A.category_of(POST + "2022/02/26/elrs-x2-aio-2-4s-flight-controller-built-in-spi-2-4g-elrs-and-12a-esc-25-5mmx25-5mm-for-mobula7-hdzero/",
                         title="ELRS X2 AIO 2-4S Flight controller built-in SPI 2.4G ELRS and 12A ESC 25.5mmx25.5mm for Mobula7 HDZERO") == "stack"


# ---------------------------------------------------------------- what a board carries

def test_a_part_the_board_fits_or_recommends_is_not_on_it_and_a_closing_compatible_hides_nothing():
    """Every text is read up to where it starts naming a part the board fits or is recommended with, as the title rule cuts at
    'compatible with'. On the saved pages a 'compatible' that closes or describes a statement hides nothing, so the statement around it
    is read, and a part the board fits is not read."""
    lines = pancake_lines()
    assert "Built-in ExpressLRS 2.4G ELRS V2.0 firmware compatible" in lines
    assert hm.built_in("Built-in ExpressLRS 2.4G ELRS V2.0 firmware compatible", "receiver") == "Built-in ExpressLRS"
    f4_pro_v2 = "Crazybee F4 Pro V2.0 1-2S compatible flight controller for Mobula7 Internal Frsky/Flysky/DSM2/DSMX protocol RX"
    assert by_title(f4_pro_v2) and hm.built_in(f4_pro_v2, "receiver", title=True) == "Internal Frsky"
    dxs = sentence_of(CRAZYBEEX_DXS, "compatible SPI Receiver")
    assert dxs == "The CrazybeeX DXS V1.0 is the newest member which is the first flight controller built-in DSM2/DSMX compatible SPI Receiver."
    assert hm.built_in(dxs, "receiver") == "built-in DSM2"
    # fitted, compatible or recommended parts on saved pages: none is read
    assert "Compatible with 20x20 or 35.5x35.5 4-IN-1 ESC" in lines and hm.built_in("Compatible with 20x20 or 35.5x35.5 4-IN-1 ESC", "esc") is None
    assert "Compatible with ExpressLRS V2.0 TX Module" in lines and hm.built_in("Compatible with ExpressLRS V2.0 TX Module", "receiver") is None
    heat_sink = sentence_of(HEAT_SINK, "Compatible for Racerstar Rev35A")  # the heat sink fits these ESCs
    assert "Compatible for Racerstar Rev35A , BS30A, Tekkos 30A 4in1 ESC" in heat_sink
    assert hm.built_in(heat_sink, "esc") is None and hm._esc_named(heat_sink) == "30A 4in1 ESC"  # without the cut the fitted ESC would read
    beecore = sentence_of(BEECORE_BL, "Compatible Receivers signal")
    assert "BEC: Built-in 5V / 0.5A step-up circuit Compatible Receivers signal: PPM, SBUS, IBUS" in beecore
    assert hm.built_in(beecore, "receiver") is None  # the receivers the board accepts, not one it carries
    # a closing 'compatible' after an ESC, and a recommended ESC (statements written here)
    assert hm.built_in("Built-in 12A BLHeli_S ESC, 2-4S compatible", "esc") == "Built-in 12A BLHeli_S ESC"
    assert hm.built_in("Built-in 4in1 ESC (Bluejay compatible)", "esc") == "Built-in 4in1 ESC"
    assert hm.built_in("Recommended ESC: 30A 4in1", "esc") is None and hm._esc_named("Recommended ESC: 30A 4in1") == "ESC: 30A"
    assert hm.title_category("Pancake 2-6S AIO F4 flight controller compatible with 20x20 4in1 ESC") == "flight_controller"


def test_what_each_board_title_says_it_carries():
    """Every post the saved grid files as a flight controller or a stack, and the receiver and VTX its title states (a carry word before the
    part's word, no 'for' between; in a title 'with' and 'w/' carry too; a list of the board's parts; else the board counted 5-in-1): the
    title rule the parse-time hold reads beside the post's lines."""
    boards = [e["title"] for e in grid_entries().values() if e["category"] in ("flight_controller", "stack")]
    assert boards == [t for t, _, _ in BOARDS]
    for title, receiver, vtx in BOARDS:
        assert (hm.built_in(title, "receiver", title=True), hm.built_in(title, "vtx", title=True)) == (receiver, vtx), title
    # the Crazybee F4 Lite's list names its ESC as well as its receiver and VTX
    assert hm.built_in("Crazybee F4 Lite 1s flight controller for tiny whoop FC/ESC/RX/VTX 4in1", "esc", title=True) == "FC/ESC/RX/VTX"
    # a 'for' ends a carry word's reach; a title's 'with' carries, a post line's does not
    assert hm.built_in("F4 flight controller built-in 5V BEC for VTX", "vtx", title=True) is None
    assert hm.built_in("CrossF4 ELRS 1-2S flight controller for Tinywhoop with BMI270 IMU and serial UART ELRS V3.0 receiver", "receiver") is None


def test_a_board_counted_five_in_one_carries_a_receiver_and_a_vtx():
    """Happymodel's own enumerations of a 5-in-1 board name its receiver and its VTX among the five (the DiamondF4 and CrazybeeX DXS titles;
    the X12 and CrazyF4 ELRS excerpts list the same five), so a board counted 5-in-1 beside 'AIO', 'flight controller' or 'FC' carries both,
    and where no carry word reaches the part the count is the words that state it: the SuperX ELRS V1.0 and V2.0 titles (their shared excerpt
    counts the board 5-in-1 and speaks of its 'vtx device'), the X12's receiver, the VTX of the ELRSF4 2G4 and the CrazyF4 ELRS. A 3-in-1 or
    4-in-1 count states the ESC only: which other parts it counts varies on the saved grid."""
    for title, count, listed in (("Happymodel DiamondF4 ELRS/FRSKY AIO 5-IN-1 Flight controller built-in OPENVTX ESC OSD Receiver", "AIO 5-IN-1", "OPENVTX ESC OSD Receiver"),
                                 ("CrazybeeX DXS F4 1-2s AIO 5in1 flight controller built-in vtx/dsm2dsmx receiver/esc/osd", "AIO 5in1", "vtx/dsm2dsmx receiver/esc/osd")):
        assert by_title(title) and hm._BOARD_FIVE_IN_ONE.search(title).group(0) == count and title.endswith(" built-in " + listed), title
        assert hm.built_in(title, "receiver", title=True) and hm.built_in(title, "vtx", title=True), title  # the board and the four it lists: ESC, OSD, receiver, VTX
    (x12, _), = by_title("X12 AIO 5-IN-1 Flight controller built-in 12A ESC and OPENVTX Support 1-2S")
    assert grid_excerpt(x12).startswith("The world first 5-IN-1 AIO flight controller, OPENVTX(up to 400mw), 12A Brushless Blheli_S ESC and Betaflight OSD coming out "
                                        "recently. It comes with onboard SPI ELRS receiver")
    (crazyf4, _), = by_title("Happymodel CrazyF4 ELRS AIO 5in1 Flight controller built-in 900MHz ELRS RX")
    assert grid_excerpt(crazyf4).startswith("The World first AIO 5in1 whoop flight controller built-in Expresslrs receiver is coming out now. This F4 flight controller "
                                            "built-in 5A esc , VTX, OSD , high performance 900MHz expresslrs receiver")
    (elrsf4, _), = by_title("Happymodel ELRSF4 2G4 V3.1 V3.3 AIO 5in1 Flight controller built-in SPI 2.4GHz ELRS RX")
    assert "Onboard VTX changed to OPENVTX support 0mw~400mw" in grid_excerpt(elrsf4)
    for url in (SUPERX_ELRS_V1, SUPERX_ELRS_V2):
        text = grid_excerpt(url)
        assert "SuperX ELRS AIO 5-IN-1 Flight controller" in text and "the vtx device ready status" in text
        title = grid_entries()[url]["title"]
        assert hm.built_in(title, "receiver", title=True) == hm.built_in(title, "vtx", title=True) == "AIO 5IN1"
        assert hm.built_in(text, "receiver") == hm.built_in(text, "vtx") == "AIO 5-IN-1"  # the post's own words count it the same way
    # a statement that names the part is quoted before the count: the X12's and the CrazyF4 ELRS's excerpts count the board 5-in-1 first
    assert hm.built_in(grid_excerpt(x12), "receiver") == "onboard SPI ELRS" and hm.built_in(grid_excerpt(crazyf4), "vtx") == "built-in 5A esc , VTX"
    (x12_pro, pro), = by_title("X12 ELRS Pro v1.1 5-IN-1 AIO flight controller built-in 2.4G ELRS V3.0 and OPENVTX")
    item = "Item Name: X12 ELRS Pro AIO 5-IN-1 Flight controller built-in 12A ESC and OPENVTX"  # the post's item line, as its saved excerpt prints it
    assert item + " Betaflight firmware target:" in grid_excerpt(x12_pro)
    assert hm.built_in_line([item], "receiver", pro["title"]) == ("title", "built-in 2.4G ELRS", "built-in 2.4G ELRS")  # the title names it, the line counts it
    assert hm.built_in_line([item], "receiver") == ("post", item, "AIO 5-IN-1") and hm.by_count("AIO 5-IN-1", "receiver")  # without the title, the count
    assert hm.built_in_line([item], "vtx", pro["title"]) == ("post", item, "built-in 12A ESC and OPENVTX")  # the line names the VTX itself
    assert hm.built_in_line([item], "esc") == ("post", item, "built-in 12A ESC") and not hm.by_count("AIO 5-IN-1", "esc")
    # every saved board title that counts the board 5-in-1 states a receiver and a VTX, by a carry word or by the count
    five = [(t, r, v) for t, r, v in BOARDS if hm._BOARD_FIVE_IN_ONE.search(t)]
    assert len(five) == 10 and all(r and v for _, r, v in five)
    # a 3-in-1 or 4-in-1 count states the ESC only, which each saved board counted that way names apart from the count; which other parts it counts
    # varies, so a receiver or a VTX on such a board is read where a statement or a list names it: the Crazybee F4 Lite's list names its four
    # ('FC/ESC/RX/VTX 4in1', its '4in1' beside no board word), the CrazyF411 ELRS, counted 'AIO 4in1', names a receiver and an ESC and no VTX in its
    # title, and the CrazybeeX DXS excerpt counts as '4in1' the series the other CrazybeeX excerpts and its own title count '5in1'
    lite = "Crazybee F4 Lite 1s flight controller for tiny whoop FC/ESC/RX/VTX 4in1"
    assert (lite, "FC/ESC/RX/VTX", "FC/ESC/RX/VTX") in BOARDS and hm._BOARD_IN_ONE.search(lite) is None
    assert hm.built_in(lite, "esc", title=True) == "FC/ESC/RX/VTX"
    assert "CrazybeeX series flight controller is the first 4in1 AIO flight controller" in grid_excerpt(CRAZYBEEX_DXS)
    assert "CrazybeeX series flight controller is the first 5in1 AIO flight controller" in grid_excerpt(CRAZYBEEX)
    dxs = grid_entries()[CRAZYBEEX_DXS]["title"]
    assert hm.built_in(dxs, "esc", title=True) == "built-in vtx/dsm2dsmx receiver/esc"  # the board its excerpt counts '4in1' names its ESC
    fewer = [(t, r, v) for t, r, v in BOARDS if hm._BOARD_IN_ONE.search(t) and not hm._BOARD_FIVE_IN_ONE.search(t)]
    assert [t.split(" Flight")[0] for t, _, _ in fewer] == ["Super F405HD ELRS AIO 3in1", "CruxF405HD ELRS AIO 3in1", "Happymodel CrazyF411 ELRS AIO 4in1"]
    assert all(v is None and r.startswith("built-in") for _, r, v in fewer)  # no VTX, and the receiver each names after its carry word
    assert all(hm.built_in(t, "esc", title=True).endswith(" and 20A ESC") for t, _, _ in fewer)  # the ESC named apart from the count
    # at parse the post's lines are read the same way: a page built around the SuperX's saved excerpt (its opening words, as the grid prints them).
    # A count names the parts, not their figures (ENG-140): the sentence that counts the board also names ELRS and prints '100MHZ' (the MCU's clock),
    # and no receiver entry is filed from it
    page = f'<html><body><div class="entry-content"><p>{html.escape(grid_excerpt(SUPERX_ELRS_V1))}</p></div></body></html>'
    rec = A.parse_specs(capture(SUPERX_ELRS_V1), page.encode(), "stack", "SUPERX ELRS V1.0", "SuperX ELRS V1.0 AIO 5IN1 AIO flight controller")
    assert not {"receiver", "vtx"} & set(rec.fields)
    assert is_held(rec) == (hm.STACK_HELD + "; the post states a built-in receiver and a built-in VTX by counting the board 5-in-1 ('AIO 5-IN-1' in 'Flight controller "
                            "SuperX ELRS AIO 5-IN-1 Flight controller MCU:STM32F411CEU6 (100MHZ, 512K…'; Happymodel's own 5-in-1 enumerations name the receiver "
                            "and the VTX among the five), and prints no protocol and no band for the receiver; no video system and no band for the VTX: the "
                            "stack's receiver and VTX entries cannot be filed, so a build would add a separate receiver and a separate VTX and count the mass twice")


def test_a_list_of_the_boards_parts_states_each_part_it_names():
    """Part words joined by '/' or '+' with the FC or the ESC among them are the board listing what it is made of, so the list states each part
    it names, in a title or a post line, wherever it stands in the statement: the Crazybee F4 Lite's 'FC/ESC/RX/VTX 4in1' (after 'for tiny
    whoop'), the BeecoreX FR's 'F4+ESC +VTX+RX+OSD', the Crazybee F3 excerpt's 'with Receiver/4in1 ESC/OSD/Current Meter'. A list that names
    neither the FC nor the ESC lists versions or fittings and states nothing."""
    lite = grid_entries()[CRAZYBEE_F4_LITE]
    assert lite["title"] == "Crazybee F4 Lite 1s flight controller for tiny whoop FC/ESC/RX/VTX 4in1" and lite["category"] == "stack"
    for part in ("esc", "receiver", "vtx"):
        assert hm.built_in(lite["title"], part, title=True) == "FC/ESC/RX/VTX", part
    # held, as a flight controller, for the ESC, the receiver and the VTX its list names; as a stack, for the receiver and the VTX beside the stack's
    # own reason, which therefore stay when a reader splits a stack into its FC and its ESC: the list names the parts and prints none of the fields
    # the stack's receiver and VTX entries require (ENG-140)
    stated = "the title states a built-in receiver and a built-in VTX ('FC/ESC/RX/VTX')"
    assert hm.hold_reasons("flight_controller", lite["title"]) == [
        "the title states a built-in ESC ('FC/ESC/RX/VTX'): a flight controller with an ESC is a stack (FC and ESC sold as one unit)",
        stated + (": the flight controller schema has no field for the parts a board carries (a stack's has), so a build would add a separate receiver and "
                  "a separate VTX and count the mass twice")]
    assert hm.hold_reasons("stack", lite["title"]) == [hm.STACK_HELD, stated + (
        ", and prints no protocol (ELRS or ExpressLRS, and no other link) and no band with its unit (GHz or MHz) for the receiver; no video system (analog, "
        "dji, walksnail or hdzero) and no band with its unit (GHz or MHz) for the VTX: the stack's receiver and VTX entries cannot be filed, so a build "
        "would add a separate receiver and a separate VTX and count the mass twice")]
    # a brushed board names no part, so no record is filed, but its title's list reads the same way
    (_, beecorex), = by_title("BeecoreX FR Brushed F4+ESC +VTX+RX+OSD Flight Controller For Brushed Tiny Whoop")
    assert beecorex["category"] is None
    assert [hm.built_in(beecorex["title"], part, title=True) for part in ("esc", "receiver", "vtx")] == ["F4+ESC +VTX+RX+OSD"] * 3
    # in a post line: the Crazybee F3's excerpt, its opening words as the grid prints them ('with' carries in a title only)
    (f3, e), = by_title("Crazybee F3 flight controller built-in OSD and 4IN1 ESC Frsky/Flysky/DSMX version")
    sentence = sentence_of(f3, "Receiver/4in1 ESC/OSD/Current Meter")
    assert "brushless flight controller with Receiver/4in1 ESC/OSD/Current Meter all in one design" in sentence
    assert hm.built_in(sentence, "receiver") == hm.built_in(sentence, "esc") == "Receiver/4in1 ESC/OSD" and hm.built_in(sentence, "vtx") is None
    assert hm.built_in_line([sentence], "receiver") == ("post", sentence, "Receiver/4in1 ESC/OSD")
    assert hm.excerpt_esc(grid_excerpt(f3)) == "Receiver/4in1 ESC/OSD" and (e["category"], e["mpn"]) == ("stack", None)  # its title already files a stack
    # lists that name neither the FC nor the ESC: three receivers on one post, the parts a canopy fits, the boards a capacitor lead is used for
    (_, nano), = by_title("Happymodel 2.4g ExpressLRS ELRS nano series receiver module PP RX/ EP1 RX/ EP2 RX")
    (canopy, _), = by_title("Snapper6 7 camera cover adjustable angle Canopy Tiny whoop applicable")
    (xt30, _), = by_title("Happymodel XT30 Plug Pigtail Power Wire with 100μF Capacitor")
    assert grid_excerpt(canopy).startswith("Camera/VTX Canopy for Tiny whoop") and "Used for : Crazybee F3 / F4 PRO series flight controller" in grid_excerpt(xt30)
    for text in (nano["title"], grid_excerpt(canopy), sentence_of(xt30, "Crazybee F3 / F4")):
        assert all(hm.listed(text, part) is None for part in ("esc", "receiver", "vtx")), text
    assert [m.group(0) for m in hm._PART_LIST.finditer(nano["title"])] == ["RX/ EP1 RX/ EP2 RX"]  # part words, but neither the FC nor the ESC


def test_the_titles_alone_hold_33_of_the_58_named_parts():
    """Of the 58 named parts, the titles alone hold 33 at parse: the 19 stacks (the schema nests a stack's FC and ESC), the 2 flight
    controllers (each title states a receiver on the board) and the 12 motors titled with several KVs or none. The other 25 can become
    records when their posts print the required fields. A board is also held for the receiver and VTX its title states, by a carry word, by
    a list of its parts or by counting the board 5-in-1, so a stack keeps that reason once a reader splits its record into the FC and the ESC."""
    named = [e for e in grid_entries().values() if e["category"] and e["mpn"]]
    held = {e["mpn"]: hm.hold_reasons(e["category"], e["title"]) for e in named if hm.hold_reasons(e["category"], e["title"])}
    assert len(named) == 58 and len(held) == 33
    assert Counter(e["category"] for e in named if e["mpn"] in held) == {"stack": 19, "motor": 12, "flight_controller": 2}
    assert sorted(e["mpn"] for e in named if e["mpn"] not in held) == NOT_HELD_BY_TITLE
    fc_tail = ": the flight controller schema has no field for the parts a board carries (a stack's has), so a build would add a separate receiver"
    assert held["CROSSF4 ELRS"] == [f"the title states a built-in receiver ('with BMI270 IMU and serial UART ELRS'){fc_tail} and count the mass twice"]
    assert held["PANCAKE"] == [("the title states a built-in receiver ('built-in SPI ELRS') and the title states a built-in VTX ('built-in SPI ELRS 2.4G and 400mw "
                                f"Openvtx'){fc_tail} and a separate VTX and count the mass twice")]
    for mpn in ("SUPERX ELRS V1.0", "SUPERX ELRS V2.0"):
        assert held[mpn] == [hm.STACK_HELD, ("the title states a built-in receiver and a built-in VTX by counting the board 5-in-1 ('AIO 5IN1'; Happymodel's own 5-in-1 "
                                             "enumerations name the receiver and the VTX among the five), and prints no protocol and no band for the receiver; no "
                                             "video system and no band for the VTX: the stack's receiver and VTX entries cannot be filed, so a build would add a "
                                             "separate receiver and a separate VTX and count the mass twice")], mpn
    # ENG-140: the CrazyF4 ELRS title names its receiver's link and band ('built-in 900MHz ELRS'), the stack's receiver entry, filed at parse; its VTX
    # is stated by the count alone and stays a reason
    assert hm.carried_fields("receiver", "built-in 900MHz ELRS") == ({"protocol": "ELRS", "band_mhz": 900.0}, [])
    assert held["CRAZYF4 ELRS"] == [hm.STACK_HELD, ("the title states a built-in VTX by counting the board 5-in-1 ('AIO 5in1'; Happymodel's own 5-in-1 enumerations "
                                                    "name the receiver and the VTX among the five), and prints no video system and no band for the VTX: the stack's "
                                                    "VTX entry cannot be filed, so a build would add a separate VTX and count the mass twice")]
    assert all(r[0] == hm.STACK_HELD for m, r in held.items() if ("stack", m) in NAMED)
    for e in named:  # every named board whose title counts it 5-in-1 is held for both parts, but for a receiver its title gives in full
        if hm._BOARD_FIVE_IN_ONE.search(e["title"]):
            assert any("built-in receiver" in r and "built-in VTX" in r for r in held[e["mpn"]]) or e["mpn"] == "CRAZYF4 ELRS", e["mpn"]
    assert sorted(e["mpn"] for e in named if hm._BOARD_FIVE_IN_ONE.search(e["title"])) == [
        "CRAZYBEEG473 V1.0", "CRAZYBEEX DXS F4", "CRAZYF4 ELRS", "SUPERX ELRS V1.0", "SUPERX ELRS V2.0", "X12 ELRS PRO V1.1", "X14 ELRS"]


def test_motor_kv_figures_and_mpn_spelling():
    assert hm.title_kvs("Happymodel EX1404 KV2750 KV3500 KV4800 Brushless motor") == [2750, 3500, 4800]
    assert hm.title_kvs("Happymodel SE0603 KV16000 19000 brushless motor 1S POWER") == [16000, 19000]
    assert hm.title_kvs("Happymodel EX1102 2-3S Brushless motor for Sailfly-X and Mobula7 HD 8500/9000/10000/13500KV") == [8500, 9000, 10000, 13500]
    assert hm.title_kvs("Happymodel EX0802 New series brushless motor for Mobula6 Mobula6 HD") == []
    assert hm.happymodel_mpn("Happymodel EX0802 New series brushless motor for Mobula6 Mobula6 HD") == "EX0802"  # no KV in the title: the code
    assert hm.happymodel_mpn("Happymodel EX1202.5 KV6400 KV8000 KV11000 brushless motors") == "EX1202.5"
    assert hm.happymodel_mpn("Happymodel EX1103S KV7000 motors upgrade for Larva X") == "EX1103S 7000KV"


# ---------------------------------------------------------------- parse_specs on the saved product pages

def test_post_body_is_the_publishers_text_only():
    """Readers' comments, the related posts, the sidebar and the footer's contact lines never reach the parser."""
    page = fixture_text(FX, "product_ep1-dual_excerpt.html")
    assert "When will this EP1 Dual be released in 868MHz version?" in page and "info@happymodel.cn" in page and "Related posts" in page
    body, scoped = hm.post_body(page)
    assert scoped and "Weight: 1gram exclude antenna" in body
    for outside in ("When will this EP1 Dual be released", "info@happymodel.cn", "Related posts", "Phone:", "All rights reserved"):
        assert outside not in body, outside
    pairs = spec_pairs(body)
    assert pairs["Weight"] == "1gram exclude antenna" and pairs["RF Frequency"] == "2.4GHz (2400~2480MHz)" and pairs["Receiver protocol"] == "CRSF"
    assert not any(k in pairs for k in ("Phone", "Address", "Support"))
    assert hm.post_body("<html><body><p>Weight: 2g</p></body></html>") == ("<html><body><p>Weight: 2g</p></body></html>", False)


def test_post_lines_keep_inline_markup_in_its_line():
    """The Pancake post links 'ExpressLRS' inside its first sentence; the line reader keeps the sentence whole, so a statement with a link
    inside ('Built-in <a>ExpressLRS</a> receiver') is read as one statement."""
    page = fixture_text(FX, "product_pancake_excerpt.html")
    assert re.search(r"Many thanks to the\s*<a [^>]*>ExpressLRS</a>", page)
    lines = pancake_lines()
    assert lines[0] == "Many thanks to the ExpressLRS team for their help in this flight control design."
    assert hm.post_lines('<div class="entry-content"><p>Built-in <a href="https://example.invalid/">ExpressLRS</a> receiver (line built in the test)</p></div>') == [
        "Built-in ExpressLRS receiver (line built in the test)"]


def test_lines_split_at_br_in_paragraphs_and_table_cells():
    body, _ = hm.post_body('<div class="entry-content"><p><strong>Specs</strong><br />A Key: 1<br />B Key: 2</p>'
                           '<table><tr><td>Flight controller</td><td>MCU: STM32F411<br />Weight: 5g</td></tr></table>'
                           '<div class="gallery"><dl><dt>x</dt></dl><br /></div></div>')
    pairs = spec_pairs(body)
    assert pairs["A Key"] == "1" and pairs["B Key"] == "2" and pairs["MCU"] == "STM32F411" and pairs["Weight"] == "5g"
    assert '<div class="gallery"><dl><dt>x</dt></dl><br/></div>' in body  # lines that hold block elements are left as they are


def test_receiver_page_gives_mass_and_prints_protocol_and_band_under_names_no_field_reads():
    rec = parse(EP1_DUAL)
    assert rec.category == "receiver" and rec.brand == "Happymodel" and rec.mpn == "EP1 DUAL" and rec.derivation.value == "parsed_html"
    assert rec.fields == {"mass_g": 1.0}  # 'Weight: 1gram exclude antenna'
    assert rec.unmapped["RF Frequency"] == "2.4GHz (2400~2480MHz)" and rec.unmapped["Receiver protocol"] == "CRSF" and rec.unmapped["Item"].endswith("ExpressLRS RX")
    assert "protocol" not in rec.fields and "band_mhz" not in rec.fields, "the engine now reads a receiver's protocol or band: update the Happymodel note and this test"
    # 'Input voltage: 3.5v~8.4v' names no cell count (no part reads one from volts, CAT-028): it stays unmapped as printed
    assert "cells_min" not in rec.fields and rec.unmapped["Input voltage"].startswith("3.5v~8.4v")
    assert is_held(rec) is None
    d = rec.to_component_dict()
    assert d["id"].startswith("RF-RX-") and d["datasheet_url"] == EP1_DUAL and d["provenance"]["mass_g"] == {"source_id": rec.source.id, "derivation": "parsed_html", "retrieved_at": "2026-11-07"}
    assert rec.source.publisher == "Happymodel" and rec.source.url == EP1_DUAL and rec.source.publisher_class.value == "manufacturer"


def test_vtx_page_gives_mass_and_never_prints_its_video_system():
    rec = parse(OVX306)
    assert rec.fields == {"mass_g": 1.5}  # 'Weight: 1.5gram without antenna'
    assert rec.unmapped["Model"] == "OVX306" and rec.unmapped["Frequency"] == "5.8G 48CH" and rec.unmapped["Transmitting Power"] == "0/RCE/25mw/100mw/400mw"
    body, _ = hm.post_body(fixture_text(FX, "product_ovx306_excerpt.html"))
    assert not re.search(r"analog|analogue|digital", body, re.I) and "OpenVTX" in body  # the system is not printed: nothing is read for it
    assert "system" not in rec.fields and is_held(rec) is None


def test_motor_page_gives_mass_cells_and_shaft_and_its_kv_from_the_model_line():
    """The KV is printed only in the model line ('Mode: EX1103 KV11000') and measured (11005) in the bench table: the model line's KV,
    the one KV the title names, is read with the line in its note (`model_line_fields`); the measured figure is not the rated KV."""
    rec = parse(EX1103)
    assert rec.fields == {"mass_g": 3.8, "cells_min": 1, "cells_max": 2, "shaft_mm": 1.5, "kv": 11000.0}  # 'Weight(g):3.8g', 'No.of Cells(Lipo):1-2S', 'Shaft Diameter:Φ1.5mm'
    assert rec.unmapped["Mode"] == "EX1103 KV11000"  # the line also names the model: it stays raw beside the field
    assert rec.field_note["kv"] == ("kv 11000 as printed in the model line 'Mode: EX1103 KV11000', the one KV the title "
                                    "'Happymodel EX1103 KV11000 brushless motor for Mobula8/Bassline' names")
    assert not any("from the product name" in n for n in rec.notes)  # the line states it, so the name's KV is not filed
    assert "motor's KV and cells from its model line" in A.note
    page = fixture_text(FX, "product_ex1103-kv11000_excerpt.html")
    assert "Happymodel EX1103 KV11000 Brushless motor Bench data" in page and "<td rowspan=\"9\" width=\"68\">11005</td>" in page
    assert is_held(rec) is None and rec.mpn == "EX1103 11000KV"


def test_no_of_cells_is_a_motors_cell_range():
    """Both spellings are printed on saved Happymodel posts: 'No.of Cells(Lipo)' on the EX1103 KV11000 page, 'No. of Cells(Lipo)' in the
    EX0802 post's grid excerpt."""
    assert "No.of Cells(Lipo):1-2S" in fixture_text(FX, "product_ex1103-kv11000_excerpt.html") and "No. of Cells(Lipo):" in grid_excerpt(EX0802_NEW)
    assert canonical_key("No.of Cells(Lipo)", "motor") == "cells" and canonical_key("No. of Cells(Lipo)", "motor") == "cells"
    assert canonical_key("No.of Cells(Lipo)", "receiver") is None  # on another part the key names no motor field


def test_flight_controller_page_is_held_for_the_receiver_and_vtx_it_carries():
    """The Pancake post prints 'Built-in SPI ELRS 2.4GHz receiver' and 'Built-in OPENVTX max power up to 400mw': the flight controller schema
    has no field for a part a board carries (a stack's has, ENG-140), so the record is held rather than built beside a second receiver and
    VTX. Its mount line prints two patterns, the record's mount_mm holds one, and a note names the other; 'Compatible with ... 4-IN-1 ESC'
    names an ESC it mounts on, not one on the board."""
    rec = parse(PANCAKE)
    assert rec.fields == {"mass_g": 5.2, "mcu": "STM32F411CEU6 (100MHZ, 512K FLASH)", "mount_mm": "20x20"}
    assert spec_pairs(hm.post_body(fixture_text(FX, "product_pancake_excerpt.html"))[0])["Mount hole type"] == "20×20 or 35.5×35.5"
    assert "mount_mm holds one pattern: the post prints 'Mount hole type: 20×20 or 35.5×35.5', so the record keeps 20x20 and does not carry 35.5x35.5" in rec.notes
    assert is_held(rec) == ("the post states a built-in receiver ('Built-in SPI ELRS 2.4GHz receiver') and the post states a built-in VTX ('Built-in OPENVTX max "
                            "power up to 400mw'): the flight controller schema has no field for the parts a board carries (a stack's has), so a build would add "
                            "a separate receiver and a separate VTX and count the mass twice")
    assert "ESC" not in is_held(rec)
    assert rec.unmapped["Sensor"] == "MPU6000 (SPI connection)" and rec.unmapped["Power supply"] == "2-6S battery input"


def test_a_stack_record_is_held_because_the_schema_nests_its_fc_and_esc():
    """A stack's schema record nests a full flight controller and a full ESC record; a post prints one specification. The saved Pancake page
    read as a stack (the category a 4-in-1 title would give it) shows the flat record the parser makes: the schema refuses it for the
    missing fc and esc, so the adapter holds every stack with that reason, beside the VTX the board carries and the post does not describe.
    The receiver it carries is described ('Built-in SPI ELRS 2.4GHz receiver'): it is filed as the stack's own receiver entry (ENG-140)."""
    rec = parse(PANCAKE, "stack")
    assert rec.category == "stack" and {k: v for k, v in rec.fields.items() if k != "receiver"} == {
        "mass_g": 5.2, "mcu": "STM32F411CEU6 (100MHZ, 512K FLASH)", "mount_mm": "20x20"}
    with pytest.raises(pydantic.ValidationError) as err:
        parse_component(rec.to_component_dict())
    assert sorted((e["loc"], e["type"]) for e in err.value.errors()) == [(("esc",), "missing"), (("fc",), "missing")]  # the receiver entry validates
    held = is_held(rec)
    assert held == (hm.STACK_HELD + "; the post states a built-in VTX ('Built-in OPENVTX max power up to 400mw'), and prints no video system (analog, dji, "
                    "walksnail or hdzero) and no band with its unit (GHz or MHz) for the VTX: the stack's VTX entry cannot be filed, so a build would add a "
                    "separate VTX and count the mass twice")
    assert hm.hold_reasons("stack", "X14 ELRS 5-IN-1 AIO flight controller built-in 2.4G UART ELRS V3.0 and OPENVTX")[0] == hm.STACK_HELD  # without a page too


def test_a_stack_files_the_receiver_its_post_describes_with_provenance_field_by_field():
    """ENG-140: the receiver a stack's post states on the board ('Built-in SPI ELRS 2.4GHz receiver' on the saved Pancake page, read as a stack)
    is the stack's own receiver entry, a record of the receiver schema named after the board, its protocol (ELRS, the spelling the handset
    adapters file) and band from the statement; to_component_dict gives each of its fields its provenance ('receiver.protocol'), so the stack's
    sourced gate reads them like a separate receiver's. A statement that names the part without its figures gives no entry. Happymodel prints
    no part number for the receiver on the board, so the entry carries the board's own MPN (PANCAKE, as the post's title names the board), its
    id is that MPN's under the receiver category (the stack's hash with RF-RX-) and its note says so: no part number is made up."""
    rec = parse(PANCAKE, "stack")
    entry = rec.fields["receiver"]
    assert {k: entry[k] for k in ("category", "brand", "mpn", "name", "protocol", "band_mhz")} == {
        "category": "receiver", "brand": "Happymodel", "mpn": "PANCAKE", "name": "Happymodel PANCAKE built-in receiver", "protocol": "ELRS", "band_mhz": 2400.0}
    assert entry["notes"] == ("on the board of Happymodel PANCAKE: the maker prints no part number of its own for the receiver, so the entry carries the "
                              "board's MPN and its id is derived from it (the board's brand and MPN under the receiver's category)")
    assert {k: v for k, v in rec.field_derivation.items() if k.startswith("receiver.")} == {"receiver.protocol": Derivation.PARSED_HTML,
                                                                                         "receiver.band_mhz": Derivation.PARSED_HTML}
    assert "receiver: the stack's own receiver entry (protocol 'ELRS', band_mhz 2400) from the post's 'Built-in SPI ELRS 2.4GHz receiver'" in rec.notes
    d = rec.to_component_dict()
    nested = d["receiver"]
    assert nested["mpn"] == rec.mpn == "PANCAKE" and nested["id"] == "RF-RX-" + d["id"].removeprefix("RF-STK-")  # the board's id under the receiver's category
    assert nested["id"] == CandidateRecord(category="receiver", brand="Happymodel", mpn="PANCAKE", name="").component_id()
    assert nested["provenance"] == {f: {"source_id": rec.source.id, "derivation": "parsed_html", "retrieved_at": rec.source.retrieved_at.isoformat()}
                                    for f in ("protocol", "band_mhz")}  # the note is the record's own identity, no spec field
    own = Receiver.model_validate(nested)
    assert own.unsourced_fields({rec.source.id: PublisherClass.MANUFACTURER}) == [] and own.unsourced_fields({}) == ["protocol", "band_mhz"]
    # the readings themselves: one link and one band with its unit, a video system the VTX schema takes; never a figure from a count
    assert hm.carried_fields("receiver", "Built-in SPI ELRS 2.4GHz receiver") == ({"protocol": "ELRS", "band_mhz": 2400.0}, [])
    assert hm.carried_fields("receiver", "built-in 2.4G UART ELRS") == ({}, ["band with its unit (GHz or MHz)"])  # '2.4G' prints no unit
    assert hm.carried_fields("receiver", "Diversity 2.4GHz SPI Frsky") == ({}, ["protocol (ELRS or ExpressLRS, and no other link)"])
    assert hm.carried_fields("receiver", "built-in ELRS 2.4GHz receiver and 5.8GHz VTX") == ({}, ["single band (it prints 2400 MHz and 5800 MHz)"])
    assert hm.carried_fields("receiver", "SuperX ELRS AIO 5-IN-1 Flight controller MCU (100MHZ)", counted=True) == ({}, ["protocol", "band"])
    assert hm.carried_fields("vtx", "Built-in OPENVTX max power up to 400mw") == ({}, ["video system (analog, dji, walksnail or hdzero)", "band with its unit (GHz or MHz)"])
    assert hm.carried_fields("vtx", "built-in HDZero 5.8GHz VTX") == ({"system": "hdzero", "band_mhz": 5800.0}, [])


def test_required_fields_read_and_not_printed_per_category():
    """The evidence table: what each saved page gives against REQUIRED_FIELDS, and why the rest is absent."""
    expected = {EP1_DUAL: ({"mass_g"}, {"protocol", "band_mhz"}), OVX306: ({"mass_g"}, {"system"}),
                EX1103: ({"mass_g", "cells_min", "cells_max", "kv"}, set()), PANCAKE: ({"mass_g"}, set())}
    for url, (read, absent) in expected.items():
        rec = parse(url)
        required = set(REQUIRED_FIELDS[Category(rec.category)])
        assert required & set(rec.fields) == read and required - set(rec.fields) == absent, url


# ---------------------------------------------------------------- holds and the refresh run

FC_WITH_ESC = ('<html><head><title>Crazybee F4 Pro V3.0 2-4S compatible flight controller &#8211; Happymodel</title></head><body>'
               '<article><div class="entry-content"><p>Specifications:<br />Brand Name: Happymodel<br />MCU: STM32F411<br />'
               'Built-in 10A BLHeli_S 4in1 ESC<br />Weight: 4.5g</p><p>Synthetic page built in the test: a flight controller whose post states its own ESC, '
               'which the grid title does not, so the record is held instead of entering a build beside a second ESC.</p></div></article></body></html>')


def test_a_flight_controller_with_a_built_in_esc_and_a_multi_kv_motor_are_held():
    rec = A.parse_specs(capture(CRAZYBEE_F4_PRO_V3), FC_WITH_ESC.encode(), "flight_controller", "CRAZYBEE F4 PRO V3.0")
    assert rec.name == "Crazybee F4 Pro V3.0 2-4S compatible flight controller"  # without a title the page's own <title> names it
    assert is_held(rec) == "the post states a built-in ESC ('Built-in 10A BLHeli_S 4in1 ESC'): a flight controller with an ESC is a stack (FC and ESC sold as one unit)"
    page = fixture_bytes(FX, "product_ex1103-kv11000_excerpt.html")
    multi = A.parse_specs(capture(EX1103), page, "motor", "EX1404", "Happymodel EX1404 KV2750 KV3500 KV4800 Brushless motor")
    assert is_held(multi).startswith("the title lists 3 KV variants (2750KV, 3500KV, 4800KV)")
    assert hm.built_in_line(pancake_lines(), "esc", PANCAKE_TITLE) is None  # the saved FC page and its title state no ESC


def test_a_post_body_that_names_several_versions_is_held():
    """What an excerpt does not show is read from the post body at parse. The page here is built around the saved excerpt of the Crazybee
    F4 Pro V3.0 post (its opening words, as the grid prints them): filed as the title names it, one flight controller, the record is held
    for the ESC it states and for the three boards it names."""
    page = f'<html><body><div class="entry-content"><p>{html.escape(grid_excerpt(CRAZYBEE_F4_PRO_V3))}</p></div></body></html>'
    rec = A.parse_specs(capture(CRAZYBEE_F4_PRO_V3), page.encode(), "flight_controller", "CRAZYBEE F4 PRO V3.0", "Crazybee F4 Pro V3.0 2-4S compatible flight controller")
    held = is_held(rec)
    assert held.startswith("the post states a built-in ESC ('(Frsky version) CRAZYBEE F4FR PRO V3.0")
    assert held.endswith("; the post names several versions ('(Frsky version)', '(Flysky version)', '(No RX version)'): one record would stand for all of them")


def test_refresh_writes_sourced_candidates_and_lists_the_held_ones(tmp_path):
    sess = FakeSession()
    for url, (fixture, *_rest) in PAGES.items():
        sess.add(url, 200, fixture_bytes(FX, fixture), "text/html; charset=UTF-8")
    sess.add(CRAZYBEE_F4_PRO_V3, 200, FC_WITH_ESC, "text/html; charset=UTF-8")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.happymodel.cn": fixture_text(FX, "robots.txt")})
    fr = Frontier(rt.settings.frontier_dir, "happymodel")
    for url, (_f, category, mpn, title) in PAGES.items():
        fr.add(url, "product", parent_url=LISTING, meta={"title": title, "category": category, "mpn": mpn})
    fr.add(CRAZYBEE_F4_PRO_V3, "product", parent_url=LISTING, meta={"title": "Crazybee F4 Pro V3.0 2-4S compatible flight controller", "category": "flight_controller",
                                                                      "mpn": "CRAZYBEE F4 PRO V3.0"})
    fr.save()
    out = jobs.refresh_specs("happymodel", rt=rt)
    assert out["fetched"] == 5 and out["errors"] == [] and out["candidates"] == 3
    held = {h["url"]: h["why"] for h in out["held"]}
    assert sorted(held) == sorted([PANCAKE, CRAZYBEE_F4_PRO_V3]) and "built-in ESC" in held[CRAZYBEE_F4_PRO_V3]
    assert "built-in receiver" in held[PANCAKE] and "built-in VTX" in held[PANCAKE]
    sources, comps = read_candidates(out["candidates_file"])
    assert {c["mpn"] for c in comps} == {"EP1 DUAL", "OVX306", "EX1103 11000KV"}
    src = {s.id: s for s in sources}
    for c in comps:
        s = src[c["provenance"]["mass_g"]["source_id"]]
        assert s.url == c["datasheet_url"] and s.publisher == "Happymodel" and s.licence.value == "unknown" and s.terms.value == "silent" and s.cost.value == "free"
        assert c["capture"]["path"].startswith(str(tmp_path)) and len(c["capture"]["sha256"]) == 64  # the page saved verbatim before it was parsed
    assert all(u.startswith("https://www.happymodel.cn/index.php/") for u in sess.urls())


def test_fixture_files_are_documented():
    readme = (FIXTURES / "README.md").read_text()
    for name in ("robots.txt", "news-2_excerpt.html", "wp-json_pages_excerpt.json", "product_ep1-dual_excerpt.html", "product_ovx306_excerpt.html",
                 "product_ex1103-kv11000_excerpt.html", "product_pancake_excerpt.html"):
        assert (FIXTURES / FX / name).exists() and f"happymodel.cn/{name}" in readme, name
