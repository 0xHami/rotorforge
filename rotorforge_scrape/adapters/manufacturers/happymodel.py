"""Happymodel (package pub-happymodel): www.happymodel.cn, the site of Quzhou Yunduan Intelligent Technology Co., Ltd., is WordPress
5.0.22 (theme The7) and publishes every product as a blog post, /index.php/<yyyy>/<mm>/<dd>/<slug>/, in the categories under
/index.php/category/product/ (motor, fc, esc, openvtx, elrs, 2-4g-system, gears and the spare-part categories of each aircraft).
There is no shop platform, no sitemap and no Sitemap line in robots.txt. Discovery is the New Arrival page (/index.php/news-2/),
which renders the product posts server-side, one <article> each with the post's title (`data-name`), date and category slugs in
its class and the first 55 words of its text as an excerpt (247 posts, 2018-05 to 2026-08, on 2026-11-07; the theme's jQuery
filter shows four at a time). `index_entries` files each post with its title, category and MPN, named from the title and then
checked against the excerpt (below). On the saved page 58 posts carry a category and an MPN, 45 a category and no MPN, and 144
name no catalogue part. Of the 58, the titles alone hold 33 at parse (19 stacks, 2 flight controllers that carry a receiver, 12
motors titled with several KVs or none); the other 25 (4 ESCs, 7 frames, 6 receivers, 3 VTXs, 5 motors) can become records when
their posts print the required fields. Only the grid's articles are filed: the sidebar's and the footer's mini posts (an <article>
without `data-name`) and the menus are not.

Category, from the title's head phrase (the words before 'for', 'with', 'w/', 'built-in', 'compatible with', 'replacement' ...): an
accessory word (canopy, mount, holder, damping, cable, module, servo ...), another brand making the product (Gemfan, Tattu,
Caddx, RunCam, HQProp, FXT ...) or a camera with a VTX or a receiver with a VTX names no part; otherwise the first part word by
priority (antenna, camera, charger, frame, propeller, flight controller, ESC, motor, VTX, receiver, battery); a title naming no
part is a complete aircraft (whoop, drone, BNF) or, failing that, takes the post's category slug when it names one (motor, fc,
esc, openvtx). A brushed board ('Beecore VTX brushed flight controller', 'BeecoreX FR Brushed F4+ESC ...') names no part: it
drives brushed motors itself, without an ESC, and the engine builds brushless motors with ESCs. A flight controller is a stack
(FC and ESC sold as one unit) when its title states an ESC or counts the board 3-in-1 to 5-in-1 in figures or words: Happymodel's
own lists of the parts it counts name the ESC ('FC/ESC/RX/VTX 4in1' on the Crazybee F4 Lite; 'DiamondF4 ... AIO 5-IN-1 Flight
controller built-in OPENVTX ESC OSD Receiver' among the five), each saved board counted 3-in-1 or 4-in-1 names its ESC, and
'integrated four in one power adjustment' is its wording for the Beecore_BL F3's 4-in-1 ESC. A record without a category is held
for a human, never guessed (docs/ACQUISITION.md).

MPN, from the same title: a motor is its stator code with the one KV the title names ('EX1103 KV11000' -> 'EX1103 11000KV', the
spelling the engine gives the per-KV records of a multi-KV page) or the bare code when the title lists several KVs or none; any
other part is the product name the title opens with ('EP1 Dual receiver ...' -> 'EP1 DUAL', 'Pancake 2-6S AIO F4 ...' ->
'PANCAKE', 'ES900 DUAL RX ...' -> 'ES900 DUAL RX'), with a version printed right after the part word ('Mobula7 Frame V2' ->
'MOBULA7 FRAME V2'; the post prints 'Model: M7FRAME V2'). A title that names several models ('OVX300 OVX303', 'EP1 EP2 EP1DUAL',
'Crux35 Crux35 HD Frame Kit'), several versions ('ELRS/FRSKY', 'FR/FS/PNP', 'PP RX/ EP1 RX/ EP2 RX', '0.8mm/1.0mm option': two
SKUs on the Nano5 post) or no model name names no one part: no MPN, held.

The excerpt. A title does not always say what the post sells, and the grid prints the post's opening words beside it, so the
naming reads them too. A flight controller whose excerpt states a built-in ESC is a stack ('Built-in 10A(each) Blheli_S 4in1
ESC' on the Crazybee F4 Pro V3.0, 'with internal 4in1 ESC', 'the first 5in1 AIO flight controller'). An excerpt that names
several versions of the part names no one part: two or more version labels that name different receivers ('(Frsky version)
CRAZYBEE F4FR PRO V3.0 ... (Flysky version) ... (No RX version)'; 'Frsky SPI RX version' and 'Frsky version' are one version), or
a receiver offered as an option ('also provide other receiver option like SPI Frsky receiver' on the X12). An excerpt whose maker
line names another brand names no Happymodel part ('Manufacturer: RunCam', 'Brand Name: Gemfan'). Two posts that print the same
excerpt word for word describe one product: when the title or excerpt of one names several versions, the other's name stands for
them too and names no one part (the CrazybeeX v1.0 post is the twin of the CrazybeeX FR/FS/PNP v1.0 post). On the saved page the
excerpt changes twelve posts. An excerpt stops after 55 words, so what it does not show is read from the post body at parse.

A part the board carries itself ('esc', 'receiver', 'vtx'). Every text is read in statements: a sentence, up to where it starts
naming a part the board fits or is recommended with ('compatible with', 'compatible for', 'compatible receivers', 'recommend...'),
as the title rule cuts at 'compatible with'. 'Compatible with 20×20 or 35.5×35.5 4-IN-1 ESC' and 'Compatible Receivers signal: PPM,
SBUS' state no part, while a 'compatible' that closes a statement or describes the part ('Built-in ExpressLRS 2.4G ELRS V2.0
firmware compatible', '1-2S compatible flight controller', 'built-in DSM2/DSMX compatible SPI Receiver') hides nothing. In a post line or a title
(`built_in`) the board carries a part when a carry word (built-in, onboard, integrated, internal; in a title also 'with' and 'w/',
where Happymodel's titles start listing what the product carries) comes before the part's word and no 'for' stands between them
('Built-in SPI ELRS 2.4GHz receiver', 'built-in 2.4G UART ELRS V3.0 and OPENVTX', 'with BMI270 IMU and serial UART ELRS V3.0
receiver'; 'built-in 5V BEC for VTX' carries no VTX). A list of the board's parts, part words joined by '/' or '+' with the FC or the
ESC among them, states each part it names wherever it stands in the statement, because it joins them directly ('FC/ESC/RX/VTX 4in1'
on the Crazybee F4 Lite, 'F4+ESC +VTX+RX+OSD' on the BeecoreX FR, 'with Receiver/4in1 ESC/OSD/Current Meter' in the Crazybee F3's
excerpt; a part after a separator may carry one word before it, and 'F4' is the FC by its MCU); a list that names neither the FC nor
the ESC lists versions or fittings, not the board's parts ('PP RX/ EP1 RX/ EP2 RX', 'Camera/VTX Canopy'). An ESC is also stated by
the words that name one directly: its description right before the word 'ESC' when it includes its current or firmware ('10A(each)
Blheli_S 4in1 ESC', '20/25A per channel ESC'), 'ESC' followed by its current, or the board counted 3-in-1 to 5-in-1 beside 'AIO',
'flight controller' or 'FC' ('5in1 AIO flight controller'). A board counted 5-in-1 there carries a receiver and a VTX as well:
Happymodel's own enumerations of the five name both ('AIO 5-IN-1 Flight controller built-in OPENVTX ESC OSD Receiver' on the
DiamondF4, 'AIO 5in1 flight controller built-in vtx/dsm2dsmx receiver/esc/osd' on the CrazybeeX DXS; the X12 and CrazyF4 ELRS
excerpts list the same five), so the count states them where no statement names them, and the hold quotes it ('SuperX ELRS V1.0
AIO 5IN1 AIO flight controller', whose excerpt speaks of its 'vtx device'). A statement that names the part, in the post or the
title, is quoted before a count. A 3-in-1 or 4-in-1 count states the ESC only, which each saved board counted that way names; which
other parts it counts varies, so a receiver or a VTX on such a board is read where a statement or a list names it: the Crazybee F4
Lite's list names its four ('FC/ESC/RX/VTX 4in1'), the CrazyF411 ELRS, counted 'AIO 4in1', names a receiver and an ESC and no VTX
in its title, and the CrazybeeX DXS excerpt counts as '4in1' the series its title and the other CrazybeeX excerpts count '5in1'. A
grid excerpt runs the post's lines together, so a carry word's reach would run into the next line ('Built-in Buck-Boost Converter
Receiver: PPM, SBUS' on the TeenyF3 Pro); there (`excerpt_esc`, the ESC only) a carry word counts only directly before the ESC's
description ('internal 4in1 ESC'), beside a list and the words that name an ESC directly.

Parsing. `parse_specs` hands the engine's HTML parser the post body only (div.entry-content), so readers' comments, the related
posts, the sidebar and the footer's 'Phone:', 'Address:' and 'Support:' lines never reach a record. The posts print their
specification as 'Key: value' lines separated by <br> inside one paragraph or table cell; each such line is handed over as its
own paragraph, the layout the parser's line reader takes (the values are read by the engine, nothing here reads one). Held, with
every reason that applies in one note (`hold_reasons`):
- every stack: the schema's Stack nests a full flight controller record and a full ESC record (`fc`, `esc`), no reader splits a
  post's specification into the two, and the schema refuses the flat record the parser makes ('fc: Field required', 'esc: Field
  required'), which would also stop `promote`;
- a flight controller whose post or title states a built-in ESC: an FC with an ESC is a stack;
- a flight controller whose post or title states a built-in receiver or VTX, by a carry word, by a list of the board's parts or by
  counting the board 5-in-1: the flight controller schema has no field for the parts a board carries, so a build would add a
  separate receiver and VTX and count their mass twice (Pancake: 'Built-in SPI ELRS 2.4GHz receiver', 'Built-in OPENVTX max power
  up to 400mw'; Crazybee F4 Lite read as a flight controller: 'FC/ESC/RX/VTX');
- a stack whose statement of a built-in receiver or VTX does not give the fields of the stack's own receiver or VTX entry (ENG-140,
  `carried_fields`): a receiver's protocol (ELRS when the statement names ELRS or ExpressLRS and no other link, the spelling the
  handset adapters file) and its one band printed with its unit, a VTX's video system (analog, dji, walksnail or hdzero) and band.
  A band without its unit ('2.4G') or two bands in one statement give none, and a count names the parts, not their figures (SuperX
  ELRS V1.0: 'AIO 5IN1', whose post sentence also prints the MCU's '100MHZ'). A statement that gives them files the part as the
  stack's own entry (`file_carried`), a receiver or VTX record named after the board and carrying the board's MPN (Happymodel
  prints no part number for a part on a board; the entry's note says so), each field parsed_html under
  '<part>.<field>' so its provenance is the record's (the saved Pancake page read as a stack: 'Built-in SPI ELRS 2.4GHz receiver',
  ELRS 2400 MHz; the CrazyF4 ELRS title: 'built-in 900MHz ELRS'). No saved post prints a board VTX's video system, so no VTX entry
  is filed from them;
- a post whose body names several versions of the part (the excerpt's rule on the whole body);
- a motor whose title names several KVs or none, because one record would pair one variant's KV with another's cells (the EX0802
  post, titled without a KV, prints 'KV: 14000KV 19000KV 22000KV 25000KV optional' and 'No. of Cells(Lipo): 19000KV/22000KV/25000KV
  compatible with only 1S lipo 14000KV compatible with 1-2S lipo'); one record per KV needs a reader that splits a post by KV,
  which the engine does not have.
A field the engine's reader cuts to one of several printed values is named in a note: `mount_mm` holds one pattern, and the
Pancake post prints 'Mount hole type: 20×20 or 35.5×35.5', so the record keeps 20x20 and says 35.5x35.5 is not carried.
What the parser reads on the saved pages: the EP1 Dual receiver gives mass_g (protocol and band printed as 'Receiver protocol:
CRSF', 'RF Frequency: 2.4GHz (2400~2480MHz)', which the normaliser has no field reader for); the OVX306 VTX gives mass_g (the page
never prints its video system); the EX1103 KV11000 motor gives mass_g, shaft_mm, cells and its KV, printed in the model line
'Mode: EX1103 KV11000' (the title's one KV; the bench table's measured 11005 is not read), and the EX1105 KV5200 motor its KV and
cells from 'Item Name: 1105 KV5200 3-4S Brushless Motor' (`model_line_fields`); the Pancake flight controller gives mass_g, mcu and
mount_mm and is held for its built-in receiver and VTX.

Terms: none published (the only legal text is the footer's copyright line), robots.txt is an Apache .htaccess fragment with no
RFC 9309 group, so nothing applies to our user agent (register row read 2026-11-07). The row's licence, unknown because no grant
is published (SCR-048), reaches each record through `apply_rule`; the adapter declares unknown so the row decides."""
from __future__ import annotations

import html as html_lib
import re
from urllib.parse import urljoin

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import NAME_KV_NOTE, spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key, cells_range, mount_pattern
from rotorforge_engine.schema.components import CATEGORY_MODEL, Category, ComponentBase
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_path

SITE = "https://www.happymodel.cn"
LISTING = SITE + "/index.php/news-2/"
POST_PATH = re.compile(r"/index\.php/\d{4}/\d{2}/\d{2}/([^/?#\s]+)/?$")

# ---------------------------------------------------------------- titles

SPARE_PREFIX = re.compile(r"^.*?\bspares?\s*parts?\b\s*[-–—:]*\s*", re.I)  # 'Bassline spare part- ', 'Moblite6 7 spare parts –Happymodel ...'
BRAND_WORD = re.compile(r"^(?:happymodel|happymodule)\b\s*", re.I)  # the publisher's own name (one title spells it 'Happymodule')
# the head phrase ends where the title starts describing what the product fits, carries or replaces
HEAD_END = re.compile(r"\s(?:(?:for|with|built[- ]?in|compatible\s+(?:with|for)|replacement|upgrade)\b|w/)|\s[-–—]\s|[(\[]", re.I)  # '2-4S compatible flight controller' stays whole
# products other makers make, sold on the site; 'fli14': the Fli14+ receivers, which the publisher's own slug of one of the two posts gives to iRangeX
OTHER_BRANDS = re.compile(r"\b(?:gemfan|tattu|caddx\w*|hqprop|runcam|fxt|foxeer|insta360|gopro|dji|walksnail|hdzero|irangex|fli14|iflight|t-?motor|emax|betafpv|flywoo|"
                          r"geprc|diatone|tbs)\b", re.I)
NOT_A_PART = re.compile(r"\b(?:canop(?:y|ies)|mounts?|mounting|holders?|brackets?|damping|screws?|standoffs?|columns?|plates?|tray|mat|strips?|bumpers?|foam|guards?|"
                        r"covers?|protectors?|adapters?|cables?|wires?|pigtails?|filters?|led|led_strip|boards?|box|files|backpack|indicator|servos?|radiator|fin|"
                        r"capacitor|extender|converter|modules?|hovercraft|whoover|stickers?|bags?|cases?)\b", re.I)
AIRCRAFT = re.compile(r"\b(?:drones?|whoops?|cinewhoop|toothpick|bnf|rtf|racer|diy\s+kit)\b", re.I)
PART_WORDS: tuple[tuple[str, re.Pattern[str]], ...] = (  # first match wins: 'receiver antenna' is an antenna, '... whoop Frame 716 brushed motor' a frame
    ("antenna", re.compile(r"\bantennas?\b", re.I)),
    ("camera", re.compile(r"\bcameras?\b", re.I)),
    ("charger", re.compile(r"\bchargers?\b", re.I)),
    ("frame", re.compile(r"\bframes?\b|\bfrmae\b", re.I)),  # 'frmae' as one title spells it
    ("propeller", re.compile(r"\bpropellers?\b|\bprops?\b|\bbi-?blades?\b|\b\d-?blades?\b", re.I)),
    ("flight_controller", re.compile(r"\bflight\s*contr\w*|\bfc\b|\bflytower\b", re.I)),  # 'flight controlelr' in one title
    ("esc", re.compile(r"\besc\b|\bspeed\s*controller\b", re.I)),
    ("motor", re.compile(r"\bmotors?\b", re.I)),
    ("vtx", re.compile(r"\bvtx\b|\bopenvtx\b|\bwhoop_vtx\w*|\bvideo\s*transmitter\b|5\.8\s*g(?:hz)?\b.*\btransmitter\b", re.I)),
    ("receiver", re.compile(r"\breceivers?\b|\brx\b", re.I)),
    ("battery", re.compile(r"\bbatter(?:y|ies)\b|\blipo\b|\blihv\b|\bli-?ion\b", re.I)),
)
SLUG_CATEGORY = {"motor": "motor", "fc": "flight_controller", "esc": "esc", "openvtx": "vtx"}  # the post's category slug, when the title names no part
# a board Happymodel counts as 3-in-1 to 5-in-1 carries the ESC: its own lists of the parts it counts name the ESC ('FC/ESC/RX/VTX 4in1' on the Crazybee
# F4 Lite, 'AIO 5-IN-1 Flight controller built-in OPENVTX ESC OSD Receiver' on the DiamondF4), each saved board counted 3-in-1 or 4-in-1 names its ESC,
# and 'integrated four in one power adjustment' is its wording for a 4-in-1 ESC on the Beecore_BL F3
IN_ONE = r"\b(?:[3-5]|three|four|five)\s*-?\s*in\s*-?\s*(?:1|one)\b"
FIVE_IN_ONE = r"\b(?:5|five)\s*-?\s*in\s*-?\s*(?:1|one)\b"  # a 5-in-1 board carries a receiver and a VTX too (built_in)
WITH_ESC = re.compile(rf"\besc\b|{IN_ONE}", re.I)  # 'built-in 12A ESC' and the counts above
BRUSHED = re.compile(r"\bbrushed\b", re.I)  # 'Beecore VTX brushed flight controller': the board drives brushed motors itself

# a part the board carries itself (module docstring). A statement is read up to where it starts naming a part the board fits or is recommended with:
# 'Compatible with 20x20 or 35.5x35.5 4-IN-1 ESC', 'Compatible Receivers signal: PPM, SBUS', 'Recommended ESC'
NOT_ON_BOARD = re.compile(r"\bcompatible\s+(?:with|for)\b|\bcompatible\s+(?:receivers?|rx|esc|vtx)\b|\brecommend\w*", re.I)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")  # a text's sentences are its statements ('2.4G', 'V3.0' and '28.5' end none)
_FOR = re.compile(r"\bfor\b", re.I)  # what follows 'for' is what the board fits: 'built-in 5V BEC for VTX' carries no VTX
_CARRY = r"built[- ]?in|onboard|on-board|integrated|internal"
CARRY_LINE = re.compile(rf"\b(?:{_CARRY})\b", re.I)
CARRY_TITLE = re.compile(rf"\b(?:{_CARRY}|with)\b|\bw/", re.I)  # a title lists what the product carries after 'with', 'w/' or 'built-in' (HEAD_END)
PART_WORD = {
    "esc": re.compile(r"\besc\b", re.I),
    "receiver": re.compile(r"\b(?:receivers?|rx|elrs|expresslrs|frsky|flysky|dsm2|dsmx|crsf)\b", re.I),
    "vtx": re.compile(r"\b(?:vtx|openvtx|video\s*transmitter)\b", re.I),
}
# an ESC named with its current or firmware: the words that describe an ESC, directly before 'ESC', one of them its current or firmware
# ('10A(each) Blheli_S 4in1 ESC', '20/25A per channel ESC', '5A BL_S DShot600 4In1 ESC'), or 'ESC' followed by its current ('ESC: 12A')
_AMPS = r"\b\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?\s*a\b(?:\s*\(each\))?"
_ESC_FIRMWARE = r"\b(?:blheli\w*|bl_s|bluejay|am32)\b"
_ESC_WORDS = rf"(?:(?:{_AMPS}|{_ESC_FIRMWARE}|\bdshot\w*|\bbrushless\b|\bper\s+channel\b|{IN_ONE})\W+)"
_ESC_RUN = re.compile(rf"{_ESC_WORDS}+esc\b", re.I)
_ESC_NAMED = re.compile(rf"{_AMPS}|{_ESC_FIRMWARE}", re.I)
_CARRIED_ESC = re.compile(rf"\b(?:{_CARRY})\W+{_ESC_WORDS}*esc\b", re.I)  # a carry word directly before the ESC's description: 'internal 4in1 ESC'
_ESC_AMPS_AFTER = re.compile(rf"\besc\b\s*[:：]?\s*{_AMPS}", re.I)
_BOARD = r"(?:aio|flight\s*contr\w*|fc)"
_BOARD_IN_ONE = re.compile(rf"{IN_ONE}\W+{_BOARD}\b|\b{_BOARD}\W+{IN_ONE}", re.I)  # the board counted 3-in-1 to 5-in-1: '5in1 AIO', 'AIO 3in1 Flight controller'
# the board counted 5-in-1 states its receiver and VTX as well: Happymodel's own enumerations of the five name both ('AIO 5-IN-1 Flight controller built-in
# OPENVTX ESC OSD Receiver', 'AIO 5in1 flight controller built-in vtx/dsm2dsmx receiver/esc/osd'); a 3-in-1 or 4-in-1 count states the ESC only
_BOARD_FIVE_IN_ONE = re.compile(rf"{FIVE_IN_ONE}\W+{_BOARD}\b|\b{_BOARD}\W+{FIVE_IN_ONE}", re.I)
# a list of the board's parts: part words joined by '/' or '+', one of them the FC or the ESC, so the list is the board naming what it is made of
# ('FC/ESC/RX/VTX 4in1' on the Crazybee F4 Lite, 'F4+ESC +VTX+RX+OSD' on the BeecoreX FR, 'with Receiver/4in1 ESC/OSD/Current Meter' in the Crazybee F3's
# excerpt). A part after a separator may carry one word before it ('4in1 ESC', 'dsm2dsmx receiver'), and 'F4' is the FC by its MCU. It states each part it
# names. A list that names neither the FC nor the ESC is no list of the board's parts: 'PP RX/ EP1 RX/ EP2 RX' (three receivers), 'Camera/VTX Canopy'
_LIST_WORD = r"(?:fc|f\d|esc|rx|receivers?|vtx|openvtx|osd)"
_PART_LIST = re.compile(rf"\b{_LIST_WORD}(?:\s*[/+]\s*(?:[\w.]+\s+)?{_LIST_WORD})+\b", re.I)
_LIST_ANCHOR = frozenset({"fc", "esc"})
LISTED = {"esc": frozenset({"esc"}), "receiver": frozenset({"rx", "receiver", "receivers"}), "vtx": frozenset({"vtx", "openvtx"})}  # the list words naming each part
# a post that sells several versions of the part names them: version labels naming different receivers ('(Frsky version) CRAZYBEE F4FR PRO V3.0 ...
# (Flysky version)'), or the receiver offered as an option ('also provide other receiver option like SPI Frsky receiver')
_VERSION_LABEL = re.compile(r"\(([^()]+?)\s+version\)|\b(frsky|flysky|dsmx|dsm2|elrs|expresslrs|tbs|crossfire|pnp|no[- ]rx)\s+version\b", re.I)
_VERSION_RECEIVER = re.compile(r"\b(?:frsky|flysky|dsmx|dsm2|elrs|expresslrs|tbs|crossfire|pnp|no[- ]rx)\b", re.I)
_RECEIVER_OPTION = re.compile(r"\breceiver\s+options?\b", re.I)
# the maker line of an excerpt ('Brand Name: Happymodel', 'Manufacturer: RunCam', 'Brand Name: HDZERO and HappyModel Co-branded'): the label, the
# maker's first word, and the words up to the next colon
_MAKER = re.compile(r"\b(brand(?:\s+name)?|manufacturer)\s*[:：]\s*([^\s:：]+)([^:：]*)", re.I)

# ---------------------------------------------------------------- MPN

MOTOR_CODE = re.compile(r"\b((?:EX|SE|RS)\d{4}(?:\.\d)?S?)\b", re.I)  # Happymodel's stator codes: EX1103, SE0702, RS1102, EX1202.5, EX1103S
# one figure of a KV run, read whole: marked 'KV' before or after it, or bare where no unit is glued to it and no range starts at it
# ('8500' of '8500/9000KV', '19000' of 'KV16000 19000 brushless'; never the '2' of '2-4S')
_KV_RUN_ITEM = r"(?:kv\s*\d+(?![\d.])|(?<![\d.])\d+(?![\d.])(?:\s*kv\b|(?![a-z]|\s*[-–~]\s*\d)))"
KV_RUN = re.compile(rf"{_KV_RUN_ITEM}(?:\s*(?:/|,|\bor\b|\band\b)?\s*{_KV_RUN_ITEM})*", re.I)  # 'KV2750 KV3500', '16000KV 19000KV', '8500/9000KV'
NAME_SKIP = re.compile(r"^(?:\d+(?:\.\d+)?(?:g|ghz|mhz)|expresslrs|upgraded|newer|\d+x\d+mm)$", re.I)  # what a title may open with before the name
CODE = re.compile(r"^[A-Za-z][A-Za-z_]*\d[\w.+]*$")  # a model token: letters then a figure (EP1, OVX306, X12, CrossF4, F405HD)
VERSION = re.compile(r"^v\d+(?:\.\d+)*$", re.I)
NAME_STOP = re.compile(
    r"^(?:aio|all-in-one|\d-?in-?1|flight|fc|flytower|receivers?|motors?|brushless|brushed|esc|blheli\w*|dshot\w*|osd|vtx|openvtx|transmitter|cameras?|antennas?|"
    r"frames?|frmae|propellers?|props?|batter(?:y|ies)|lipo|lihv|chargers?|servos?|modules?|true|diversity|series|version|compatible|new|high|micro|mini|ultra|"
    r"digital|analog|smart|tiny|fpv|racer|racing|drones?|whoops?|carbon|fiber|tpu|3d|printed|print|spare|parts?|and|&|\+|for|with|w/|built-in|"
    r"\d+(?:\.\d+)?(?:g|ghz|mhz)(?:/\S+)?|\d+ch|\d+(?:mw|w)\S*|\d+(?:-\d+)?s|\d+s-\d+s|\d+(?:\.\d+)?a|\d+(?:\.\d+)?mm\S*|\d+(?:\.\d+)?(?:inch|in)|"
    r"\d+(?:\.\d+)?v\S*|\d+mah|\d+c|kv\d+|\d+kv|\d+tvl)$",
    re.I)
PART_NOUN = re.compile(r"^(?:frames?|frmae|receivers?|motors?|cameras?|antennas?|propellers?|props?|batter(?:y|ies)|chargers?|esc|vtx)$", re.I)
VARIANT_SLASH = re.compile(r"(?<![\w.])[a-z][\w+]*(?:\s*/\s*[a-z][\w+]*)+", re.I)  # 'ELRS/FRSKY', 'FR/FS/PNP', 'RX/ EP1': variants; '915mhz/868mhz' is one band pair
VERSIONS_LISTED = re.compile(r"(?<![\w.])[a-z][\w+]*(?:\s*/\s*[a-z][\w+]*)+\s+version\b", re.I)  # 'Frsky/Flysky/DSMX version'
OPTIONS_LISTED = re.compile(r"(?<![\w.])[\w.+]+(?:\s*/\s*[\w.+]+)+\s+option(?:s|al)?\b", re.I)  # '0.8mm/1.0mm option': the Nano5 post prints two SKUs
PROTOCOLS = frozenset({"elrs", "frsky", "flysky", "dsm", "dsm2", "dsmx", "dsm2dsmx", "afhds", "srxl", "sbus", "crsf", "tbs", "fr", "fs", "pnp"})
NAMED_BY_TITLE = frozenset({"flight_controller", "stack", "receiver", "vtx", "esc"})  # parts Happymodel names by a product name ('Pancake', 'Diamond VTX')


def clean(text: str) -> str:
    """A title as text: entities decoded, no-break spaces and runs of white space made one space, '×' written 'x'."""
    return re.sub(r"\s+", " ", html_lib.unescape(text).replace("×", "x")).strip()


def slug_text(url_or_slug: str | None) -> str | None:
    """'…/2022/09/01/happymodel-ep1-dual-receiver-true-diversity-2-4ghz-expresslrs-rx/' -> 'happymodel ep1 dual receiver …' (a bare slug
    is read the same way); None for a numeric slug ('…/2025/01/08/7419/' names nothing) and for a file name. The path alone
    (`url_path`): never the query, the fragment or the host, so '//happymodel.cn/?ref=motor#prop' names nothing (SCR-052)."""
    if not url_or_slug:
        return None
    path = url_path(url_or_slug)
    m = POST_PATH.search(path)
    slug = m.group(1) if m else path.rstrip("/").rsplit("/", 1)[-1]
    if not slug or slug.isdigit() or "." in slug:
        return None
    return slug.replace("-", " ")


def _name_part(title: str) -> str:
    """The title without a spare-part prefix ('Bassline spare part- ') and without the publisher's own name in front."""
    t = clean(title)
    rest = SPARE_PREFIX.sub("", t, count=1)
    if rest.strip():
        t = rest
    return BRAND_WORD.sub("", t).strip()


def head_phrase(title: str) -> str:
    """The words that name the product: the title up to where it says what the product fits, carries or replaces."""
    t = _name_part(title)
    m = HEAD_END.search(t)
    return (t[: m.start()] if m else t).strip()


def title_category(title: str, slugs: tuple[str, ...] = (), url: str | None = None) -> str | None:
    """The catalogue category a Happymodel title names (module docstring), or None for an accessory, an aircraft, another brand's
    product, a combined camera and VTX, or a title that names nothing."""
    head = head_phrase(title)
    slug = slug_text(url)
    if not head or OTHER_BRANDS.search(head) or (slug and OTHER_BRANDS.search(head_phrase(slug))):
        return None  # another brand's product; a brand after 'for' or 'with' is what the part fits ('for Mobula7 HDZERO')
    if NOT_A_PART.search(head):
        return None
    found = [c for c, rx in PART_WORDS if rx.search(head)]
    if "vtx" in found and ("camera" in found or ("receiver" in found and "flight_controller" not in found)):
        return None  # a camera with a VTX, or a receiver with a VTX: two parts on one board, no one category
    cat: str | None
    if found:
        cat = found[0]
    elif AIRCRAFT.search(head):
        return None
    else:
        cat = next((SLUG_CATEGORY[s] for s in slugs if s in SLUG_CATEGORY), None)
    if cat == "flight_controller" and BRUSHED.search(head):
        return None  # a brushed board drives brushed motors itself, without an ESC; the engine builds brushless motors with ESCs
    if cat == "flight_controller" and WITH_ESC.search(re.split(r"\scompatible\s+(?:with|for)\b", clean(title), maxsplit=1, flags=re.I)[0]):
        return "stack"  # an ESC the board is compatible with is not on the board
    return cat


def title_kvs(title: str | None) -> list[int]:
    """The KV figures a motor title names, outside its stator code ('EX1404 KV2750 KV3500 KV4800' -> [2750, 3500, 4800])."""
    if not title:
        return []
    t = clean(title)
    t = MOTOR_CODE.sub(" ", t)
    out: set[int] = set()
    for run in KV_RUN.finditer(t):
        if "kv" in run.group(0).lower():
            out |= {int(x) for x in re.findall(r"\d+", run.group(0))}
    return sorted(out)


def motor_mpn(title: str) -> str | None:
    m = MOTOR_CODE.search(clean(title))
    if not m:
        return None
    code = m.group(1).upper()
    kvs = title_kvs(title)
    return f"{code} {kvs[0]}KV" if len(kvs) == 1 else code


def _versions_listed(title: str, category: str | None) -> bool:
    """True when the title says the page covers several versions of the part: 'Frsky/Flysky/DSMX version', options ('0.8mm/1.0mm
    option'), a flight controller offered with 'ELRS/FRSKY' or 'Frsky/Flysky/DSM2/DSMX' receivers (one board per receiver protocol),
    or variants in the head phrase ('FR/FS/PNP', 'RHCP/LHCP'). A receiver's list of the protocols it speaks ('DSM2/DSMX/SRXL') is one
    part, and a slash after the head phrase ('OSD/Frsky receiver' on the board, 'Mobula6/7' it fits) is no version."""
    text = clean(title)
    if VERSIONS_LISTED.search(text) or OPTIONS_LISTED.search(text):
        return True
    head = head_phrase(title)
    for run in VARIANT_SLASH.finditer(text):
        names = [w.lower() for w in re.split(r"\s*/\s*", run.group(0))]
        if sum(n in PROTOCOLS for n in names) >= 2:
            if category in ("flight_controller", "stack"):
                return True
            continue
        if run.group(0) in head:
            return True
    return False


def product_name(title: str, category: str | None = None) -> str | None:
    """The product name a title opens with, upper-cased; None when the title names several models or versions, or no name. A model
    token named twice ('Crux35 Crux35 HD': the Crux35 and the Crux35 HD) is two models. A version the title prints right after the
    part word belongs to the name ('Mobula7 Frame V2' -> 'MOBULA7 FRAME V2', the post's 'Model: M7FRAME V2'). Outside the parts
    Happymodel names by a product name (NAMED_BY_TITLE) the name must carry a model token ('Nano5', 'Crux3 NLR'): 'Fluorescent' or
    'Linear Dipole' describe a frame or an antenna, they do not name one."""
    if _versions_listed(title, category):
        return None
    head = head_phrase(title)
    tokens = head.split()
    i = 0
    while i < len(tokens) and NAME_SKIP.match(tokens[i]):
        i += 1
    if i + 1 < len(tokens) and tokens[i].lower() == "elrs" and CODE.match(tokens[i + 1]):
        i += 1  # 'ELRS X2 AIO ...' names the X2; 'CrossF4 ELRS' keeps its ELRS (the ELRS version of the board)
    name: list[str] = []
    stop = ""
    rest = tokens[i:]
    for j, tok in enumerate(rest):
        low = tok.lower()
        if low == "rx" and name:
            name.append(tok)  # 'ES900 DUAL RX' is the receiver's name
            break
        if low == "vtx" and name and not any(CODE.match(n) for n in name):
            name.append(tok)  # 'Diamond VTX'
            break
        if NAME_STOP.match(tok):
            stop = low
            if name and PART_NOUN.match(tok) and j + 1 < len(rest) and VERSION.match(rest[j + 1]):
                name += [tok, rest[j + 1]]  # 'Mobula7 Frame V2': the version follows the part word
            break
        name.append(tok)
    codes = [n.upper() for n in name if CODE.match(n) and not VERSION.match(n)]  # a list: 'Crux35 Crux35 HD' counts two
    versions = [n for n in name if VERSION.match(n)]
    if not name or len(codes) > 1 or len(versions) > 1 or not name[0][0].isalpha():
        return None
    if stop in ("part", "parts", "spare"):
        return None  # 'Mobula7 Part 40mm ... Propeller': the words name the aircraft the part is for, not the part
    if not codes and category not in NAMED_BY_TITLE:
        return None
    return " ".join(name).upper()


def happymodel_mpn(title: str | None, category: str | None = None) -> str | None:
    """The MPN a Happymodel title names (module docstring), or None; `category` is the record's when known (the post's category slug may
    have named it), else the title's. A title that names no catalogue part (an accessory, an aircraft, another brand's product) names
    no part number either."""
    if not title:
        return None
    category = category or title_category(title)
    if category is None:
        return None
    if category == "motor" or MOTOR_CODE.search(clean(title)):
        return motor_mpn(title)
    return product_name(title, category)


def _statements(text: str) -> list[str]:
    """The sentences of `text`, each read up to where it starts naming a part the board fits or is recommended with (NOT_ON_BOARD)."""
    return [NOT_ON_BOARD.split(s, maxsplit=1)[0] for s in _SENTENCE_END.split(clean(text))]


def _esc_named(statement: str) -> str | None:
    """The words that name an ESC directly: its description with its current or firmware ('12A Blheli_S ESC'), 'ESC' followed by its
    current, or the board counted 3-in-1 to 5-in-1 beside 'AIO', 'flight controller' or 'FC'."""
    run = next((m for m in _ESC_RUN.finditer(statement) if _ESC_NAMED.search(m.group(0))), None)
    m = run or _ESC_AMPS_AFTER.search(statement) or _BOARD_IN_ONE.search(statement)
    return m.group(0).strip() if m else None


def listed(statement: str, part: str) -> str | None:
    """The list of the board's parts in `statement` that names `part` ('esc', 'receiver' or 'vtx'), as printed, or None: part words joined by
    '/' or '+', one of them the FC or the ESC (_PART_LIST: 'FC/ESC/RX/VTX', 'F4+ESC +VTX+RX+OSD', 'Receiver/4in1 ESC/OSD'). Assumes `statement` is
    one statement as _statements gives it; a list joins its parts directly, so it states them wherever it stands in the statement."""
    for m in _PART_LIST.finditer(statement):
        words = {w.lower() for w in re.findall(r"[\w.]+", m.group(0)) if re.fullmatch(_LIST_WORD, w, re.I)}
        if words & _LIST_ANCHOR and words & LISTED[part]:
            return m.group(0)
    return None


def built_in(text: str | None, part: str, title: bool = False) -> str | None:
    """The words of `text` that state the board carries `part` ('esc', 'receiver' or 'vtx') itself, or None (module docstring). Assumes
    `text` is a post line or a title, whose sentences are statements: each is read up to where it starts naming a part the board fits or
    is recommended with, and a carry word reaches the part's word unless a 'for' stands between them (the words from the carry word to the
    part's word are returned); a list of the board's parts that names the part states it (listed: 'FC/ESC/RX/VTX'); an ESC is also stated
    by the words that name one directly (_esc_named). Only when no statement names a receiver or a VTX does the board counted 5-in-1 beside
    'AIO', 'flight controller' or 'FC' state it ('AIO 5IN1': Happymodel's own enumerations make the five the board, its ESC, OSD, receiver
    and VTX). `title` says the text is a title, whose 'with' and 'w/' carry too."""
    if not text:
        return None
    carry = CARRY_TITLE if title else CARRY_LINE
    statements = _statements(text)
    for s in statements:
        for c in carry.finditer(s):
            reach = _FOR.split(s[c.end():], maxsplit=1)[0]
            w = PART_WORD[part].search(reach)
            if w:
                return s[c.start(): c.end() + w.end()].strip()
        named = listed(s, part) or (_esc_named(s) if part == "esc" else None)
        if named:
            return named
    count = next((m for s in statements if (m := _BOARD_FIVE_IN_ONE.search(s))), None) if part in ("receiver", "vtx") else None
    return count.group(0).strip() if count else None


def by_count(words: str, part: str) -> bool:
    """True when `words`, as built_in gives them, state a receiver or a VTX only by the board's 5-in-1 count."""
    return part in ("receiver", "vtx") and _BOARD_FIVE_IN_ONE.fullmatch(words) is not None


def excerpt_esc(excerpt: str | None) -> str | None:
    """The words of a grid excerpt that state the board carries an ESC, or None (module docstring). An excerpt runs the post's lines
    together, so where one line ends cannot be seen and a carry word's reach would run into the next line ('Built-in Buck-Boost Converter
    Receiver: PPM, SBUS'); only words that name the ESC directly count: a carry word directly before the ESC's description ('internal 4in1
    ESC', 'Built-in 10A(each) Blheli_S 4in1 ESC'), a list of the board's parts that names the ESC (listed: 'Receiver/4in1 ESC/OSD') or
    _esc_named, in a sentence read up to where it names a part the board fits or is recommended with."""
    if not excerpt:
        return None
    for s in _statements(excerpt):
        m = _CARRIED_ESC.search(s)
        found = m.group(0).strip() if m else listed(s, "esc") or _esc_named(s)
        if found:
            return found
    return None


def post_lines(body: str) -> list[str]:
    """The lines of a post body as text, inline markup joined into its line ('Many thanks to the <a>ExpressLRS</a> team' is one line);
    assumes the body as post_body gives it (one paragraph per line)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(body, "lxml")
    for tag in soup.find_all(sorted(_INLINE)):
        tag.unwrap()
    soup.smooth()
    return [t for t in (clean(s) for s in soup.get_text("\n").splitlines()) if t]


def built_in_line(lines: list[str], part: str, title: str | None = None) -> tuple[str, str, str] | None:
    """Where a post states the board carries `part` (built_in): ('post', the first sentence of a post line that states it, as printed, the
    words in it that state it), else ('title', the title's words that state it, read as a title, the same words); None when neither does.
    A statement that names the part, in the post or the title, is taken before one that only counts the board 5-in-1 (by_count)."""
    first_count: tuple[str, str, str] | None = None
    sentences = [("post", s) for line in lines for s in _SENTENCE_END.split(line)] + ([("title", title)] if title else [])
    for where, sentence in sentences:
        words = built_in(sentence, part, title=where == "title")
        if not words:
            continue
        found = (where, sentence if where == "post" else words, words)
        if not by_count(words, part):
            return found
        first_count = first_count or found
    return first_count


def versions_named(text: str | None) -> list[str]:
    """The version phrases a post's text prints when it sells several versions of the part, as printed and each once: version labels that
    name two or more different receivers ('(Frsky version)', '(Flysky version)', '(No RX version)'; 'Frsky SPI RX version' and 'Frsky
    version' name one), or the receiver offered as an option ('receiver option'); [] when the text names one part."""
    if not text:
        return []
    t = clean(text)
    phrases: list[str] = []
    versions: set[str] = set()
    for m in _VERSION_LABEL.finditer(t):
        label = (m.group(1) or m.group(2)).lower()
        receivers = sorted({r.replace("-", " ") for r in _VERSION_RECEIVER.findall(label)})
        versions.add(" ".join(receivers) if receivers else label)
        if m.group(0) not in phrases:
            phrases.append(m.group(0))
    if len(versions) >= 2:
        return phrases
    option = _RECEIVER_OPTION.search(t)
    return [option.group(0)] if option else []


def other_maker(text: str | None) -> str | None:
    """The maker line of a post's text when it names a maker other than Happymodel ('Manufacturer: RunCam', 'Brand Name: Gemfan'), as
    'label: maker'; None when the text names none or names Happymodel ('Brand Name: HDZERO and HappyModel Co-branded')."""
    for m in _MAKER.finditer(clean(text or "")):
        if not re.search(r"happymod", m.group(2) + m.group(3), re.I):
            return f"{m.group(1)}: {m.group(2)}"
    return None


def post_naming(title: str, slugs: tuple[str, ...] = (), url: str | None = None, excerpt: str | None = None) -> tuple[str | None, str | None, list[str]]:
    """(category, MPN, what the excerpt decided) for a grid post: the title's naming (title_category, happymodel_mpn), then the excerpt's
    evidence (module docstring): a maker line naming another brand leaves no part, a flight controller whose excerpt states a built-in ESC
    is a stack, an excerpt that names several versions leaves no MPN. The list quotes the excerpt's words for each change, empty when the
    excerpt changes nothing."""
    category = title_category(title, slugs, url)
    why: list[str] = []
    maker = other_maker(excerpt) if category else None
    if maker:
        return None, None, [f"another maker: '{maker}'"]
    if category == "flight_controller":
        esc = excerpt_esc(excerpt)
        if esc:
            category = "stack"
            why.append(f"a built-in ESC: '{esc}'")
    mpn = happymodel_mpn(title, category) if category else None
    versions = versions_named(excerpt) if mpn else []
    if versions:
        mpn = None
        why.append("several versions: " + ", ".join(f"'{v}'" for v in versions))
    return category, mpn, why


def names_versions(title: str, category: str | None, excerpt: str | None) -> bool:
    """True when a post's title or excerpt says it sells several versions of the part (_versions_listed, versions_named)."""
    return bool(category) and (_versions_listed(title, category) or bool(versions_named(excerpt)))


STACK_HELD = ("a stack record nests a full flight controller record and a full ESC record (the schema's Stack.fc and Stack.esc), and no reader splits "
              "a post's specification into the two, so the schema refuses the flat record the parser makes (fc and esc missing)")
FIVE_IN_ONE_WHY = "Happymodel's own 5-in-1 enumerations name the receiver and the VTX among the five"


def _carried_phrase(where: str, quote: str, count: str | None, parts: list[str]) -> str:
    """'the title states a built-in receiver ('<quote>')' for the parts one quote states; when the board's 5-in-1 count states them
    (`count`), the count quoted (with the post sentence that holds it) and why a count states them."""
    stated = f"the {where} states a built-in " + " and a built-in ".join(parts)
    if count is None:
        return f"{stated} ('{quote}')"
    shown = f"'{count}'" if count == quote else f"'{count}' in '{quote}'"
    return f"{stated} by counting the board 5-in-1 ({shown}; {FIVE_IN_ONE_WHY})"


# a part the board carries, read from the statement that states it, for the stack's own receiver or VTX entry (ENG-140)
_ELRS_WORD = re.compile(r"\b(?:elrs|expresslrs)\b", re.I)
_OTHER_LINK = re.compile(r"\b(?:frsky|flysky|dsm2|dsmx|dsm|dsm2dsmx|crossfire|tbs|ghost|afhds\w*|d8|d16|redpine|spektrum)\b", re.I)  # RF links other than ELRS
_FREQUENCY = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(ghz|mhz)\b", re.I)  # a band printed with its unit: '2.4GHz', '900MHz'
_VIDEO_SYSTEM = re.compile(r"\b(analog|analogue|dji|walksnail|hdzero)\b", re.I)  # the VTX schema's systems, as printed
CARRIED_NAME = {"receiver": "receiver", "vtx": "VTX"}


def carried_fields(part: str, statement: str, counted: bool = False) -> tuple[dict, list[str]]:
    """(fields, []) for the stack's own receiver or VTX entry (ENG-140) from the statement that states the part on the board, or ({}, what the
    statement does not print of the fields that entry requires). A receiver: protocol ELRS when the statement names ELRS or ExpressLRS and no
    other link (the spelling the handset adapters file, so the pairing reads it) and band_mhz, the one band the statement prints with its unit
    ('2.4GHz' 2400). A VTX: the one video system the VTX schema takes that it names (analog, dji, walksnail, hdzero) and the one band. A band
    without its unit ('2.4G') or several bands in one statement give none, since a statement that names two parts cannot say whose band it
    is; a statement that only counts the board 5-in-1 (`counted`) names the parts, not their figures."""
    if counted:
        return {}, (["protocol", "band"] if part == "receiver" else ["video system", "band"])
    bands = sorted({float(m.group(1)) * (1000.0 if m.group(2).lower() == "ghz" else 1.0) for m in _FREQUENCY.finditer(statement)})
    missing = [] if len(bands) == 1 else ["band with its unit (GHz or MHz)" if not bands else f"single band (it prints {' and '.join(f'{b:g} MHz' for b in bands)})"]
    if part == "receiver":
        proto = "ELRS" if _ELRS_WORD.search(statement) and not _OTHER_LINK.search(statement) else None
        missing = ([] if proto else ["protocol (ELRS or ExpressLRS, and no other link)"]) + missing
        return ({"protocol": proto, "band_mhz": bands[0]}, []) if not missing else ({}, missing)
    systems = sorted({m.group(1).lower().replace("analogue", "analog") for m in _VIDEO_SYSTEM.finditer(statement)})
    missing = ([] if len(systems) == 1 else ["video system (analog, dji, walksnail or hdzero)" if not systems else f"single video system (it names {' and '.join(systems)})"]) + missing
    return ({"system": systems[0], "band_mhz": bands[0]}, []) if not missing else ({}, missing)


def hold_reasons(category: str, title: str | None, body: str | None = None) -> list[str]:
    """Why a record of this category, title and post body cannot stand as filed (module docstring), each reason quoting the words behind
    it; [] when it can. Without a body only the title's reasons are given. A stack's receiver or VTX whose statement gives its entry's
    fields (`carried_fields`) is filed in the record (`HappymodelAdapter.parse_specs`) and is no reason; one whose statement does not is
    held with what it does not print."""
    lines = post_lines(body) if body else []
    why: list[str] = []
    if category == "stack":
        why.append(STACK_HELD)
    if category == "flight_controller":
        esc = built_in_line(lines, "esc", title)
        if esc:
            why.append(f"the {esc[0]} states a built-in ESC ('{esc[1]}'): a flight controller with an ESC is a stack (FC and ESC sold as one unit)")
    if category in ("flight_controller", "stack"):
        carried: dict[tuple[str, str, str | None], list[str]] = {}  # (where, quote, the 5-in-1 count when it is what states them) -> the parts
        unprinted: list[str] = []  # a stack's part whose statement does not give its entry: what it does not print
        for part, name in CARRIED_NAME.items():
            found = built_in_line(lines, part, title)
            if not found:
                continue
            where, quote, words = found
            count = words if by_count(words, part) else None
            if category == "stack":
                fields, missing = carried_fields(part, quote, count is not None)
                if fields:
                    continue
                unprinted.append(f"{' and no '.join(missing)} for the {name}")
            carried.setdefault((where, quote, count), []).append(name)
        if carried:
            names = [n for parts in carried.values() for n in parts]
            stated = " and ".join(_carried_phrase(where, quote, count, parts) for (where, quote, count), parts in carried.items())
            twice = "so a build would add a separate " + " and a separate ".join(names) + " and count the mass twice"
            if category == "stack":
                why.append(f"{stated}, and prints no {'; no '.join(unprinted)}: the stack's {' and '.join(names)} "
                           f"{'entries' if len(names) > 1 else 'entry'} cannot be filed, {twice}")
            else:
                why.append(f"{stated}: the flight controller schema has no field for the parts a board carries (a stack's has), {twice}")
    versions = versions_named(" ".join(lines))
    if versions:
        why.append("the post names several versions (" + ", ".join(f"'{v}'" for v in versions) + "): one record would stand for all of them")
    if category == "motor":
        kvs = title_kvs(title)
        if len(kvs) > 1:
            why.append(f"the title lists {len(kvs)} KV variants ({', '.join(f'{k}KV' for k in kvs)}): read as one record, one variant's KV would "
                       "stand beside another's cells; one record per KV needs a reader that splits a post by KV, which the engine does not have")
        elif not kvs:
            why.append("the title names no KV, so the record cannot say which KV variant the page's figures describe; one record per KV needs a "
                       "reader that splits a post by KV, which the engine does not have")
    return why


# ---------------------------------------------------------------- pages

_ARTICLE = re.compile(r"<article\b([^>]*)>", re.I)
_ENTRY_LINK = re.compile(r'class="entry-title"[^>]*>\s*<a\s[^>]*?href="([^"]+)"', re.I | re.S)
_HREF = re.compile(r'href="([^"]+)"', re.I)
_CATEGORY_CLASS = re.compile(r"\bcategory-([a-z0-9-]+)\b")
_EXCERPT = re.compile(r'<div class="entry-excerpt">(.*?)</div>', re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_INLINE = frozenset({"a", "abbr", "b", "bdi", "bdo", "cite", "code", "em", "font", "i", "img", "kbd", "mark", "q", "s", "small", "span", "strong", "sub", "sup", "time",
                     "u", "var", "wbr"})


def _attr(attrs: str, name: str) -> str | None:
    m = re.search(rf'\b{re.escape(name)}\s*=\s*"([^"]*)"', attrs, re.I)
    return m.group(1) if m else None


def page_title(page: str) -> str | None:
    """The <title> without the site name: 'Happymodel OVX306 … &#8211; Happymodel' -> 'Happymodel OVX306 …'."""
    m = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    if not m:
        return None
    return re.split(r"\s+[–|-]\s+Happymodel\s*$", clean(m.group(1)))[0] or None


def _split_lines(el, soup) -> None:
    """Hand each <br>-separated line of a block element over as its own paragraph (a paragraph of lines becomes a division of
    one-line paragraphs). Elements whose lines hold block children are left as they are."""
    segments: list[list] = [[]]
    for node in list(el.contents):
        name = getattr(node, "name", None)
        if name == "br":
            segments.append([])
        elif name is not None and name not in _INLINE:
            return
        else:
            segments[-1].append(node)
    if len(segments) < 2:
        return
    paragraphs = []
    for seg in segments:
        p = soup.new_tag("p")
        for node in seg:
            p.append(node.extract())
        if p.get_text(strip=True):
            paragraphs.append(p)
    el.clear()
    for p in paragraphs:
        el.append(p)
    if el.name == "p":
        el.name = "div"


def post_body(page: str) -> tuple[str, bool]:
    """(the post body's HTML with one line per paragraph, True) from a Happymodel product page; (the whole page, False) when the page
    has no div.entry-content."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(page, "lxml")
    el = soup.find("div", class_="entry-content")
    if el is None:
        return page, False
    for block in el.find_all(["p", "td", "th", "li", "div"]):
        _split_lines(block, soup)
    return str(el), True


def part_fields(category: str) -> set[str] | None:
    """The fields a part of this category carries: its schema model's and those of the parts it nests (a stack's FC and ESC); None for
    a category the schema does not know."""
    try:
        model = CATEGORY_MODEL[Category(category)]
    except (KeyError, ValueError):
        return None
    out = set(model.model_fields)
    for f in model.model_fields.values():
        if isinstance(f.annotation, type) and issubclass(f.annotation, ComponentBase):
            out |= set(f.annotation.model_fields)
    return out


def excerpt_text(block: str) -> str | None:
    """The excerpt a grid article prints (its div.entry-excerpt) as text, or None when it prints none."""
    m = _EXCERPT.search(block)
    if not m:
        return None
    return clean(_TAG.sub(" ", m.group(1))) or None


def cut_values(body: str, category: str, rec: CandidateRecord) -> list[str]:
    """Notes for the fields the engine's reader cut to one of several printed values: `mount_mm` holds one pattern, so a mount line that
    prints more ('Mount hole type: 20×20 or 35.5×35.5') keeps one and the note names the rest, which the record does not carry."""
    if "mount_mm" not in rec.fields:
        return []
    printed = [(k, v, mount_pattern(v)) for k, v in spec_pairs(body).items() if canonical_key(k, category) == "mount_mm"]
    out = []
    for k, v, pats in printed:
        rest = [p for p in pats if p != rec.fields["mount_mm"]]
        if rest:
            out.append(f"mount_mm holds one pattern: the post prints '{k}: {v}', so the record keeps {rec.fields['mount_mm']} and does not carry "
                       f"{', '.join(rest)}")
    return out


def carried_note(brand: str, mpn: str, name: str) -> str:
    """The note on a stack's own receiver or VTX entry: the part carries no part number of its own, so its MPN and its id are the board's."""
    return (f"on the board of {brand} {mpn}: the maker prints no part number of its own for the {name}, so the entry carries the board's MPN "
            f"and its id is derived from it (the board's brand and MPN under the {name}'s category)")


def file_carried(rec: CandidateRecord, lines: list[str], title: str | None) -> list[str]:
    """File the receiver and the VTX a stack's post or title states on the board (built_in_line) as the stack's own entries (ENG-140), when
    the statement gives each entry's fields (carried_fields): a record of the receiver or VTX schema named after the board ('<brand> <MPN>
    built-in receiver'), each field parsed_html under '<part>.<field>' so CandidateRecord.to_component_dict gives it its provenance. Happymodel
    prints no part number for a part on a board, so the entry carries the board's own MPN, its id is the one that MPN gives under the part's
    category (RF-RX- or RF-VTX- with the board's hash) and its note says so (carried_note). Returns the notes, each quoting the statement; a
    part whose statement does not give its entry is left to hold_reasons."""
    notes: list[str] = []
    for part, name in CARRIED_NAME.items():
        found = built_in_line(lines, part, title)
        if not found:
            continue
        where, quote, words = found
        fields, _missing = carried_fields(part, quote, by_count(words, part))
        if not fields:
            continue
        own = CandidateRecord(category=part, brand=rec.brand, mpn=rec.mpn, name=f"{rec.brand} {rec.mpn} built-in {name}")
        rec.fields[part] = {"id": own.component_id(), "category": part, "brand": own.brand, "mpn": own.mpn, "name": own.name,
                            "notes": carried_note(rec.brand, rec.mpn, name), **fields}
        for f in fields:
            rec.field_derivation[f"{part}.{f}"] = Derivation.PARSED_HTML
        read = ", ".join(f"{f} {v!r}" if isinstance(v, str) else f"{f} {v:g}" for f, v in fields.items())
        notes.append(f"{part}: the stack's own {name} entry ({read}) from the {where}'s '{quote}'")
    return notes


# the lines a motor post names the motor in, where its KV and cell count can stand alone: 'Mode: EX1103 KV11000' (the EX1103 KV11000 post),
# 'Item Name: 1105 KV5200 3-4S Brushless Motor' (the EX1105 KV5200 post); a KV there is a figure marked KV, never the stator code beside it
MODEL_LINE_KEYS = frozenset({"mode", "model", "item name"})
_MARKED_KV = re.compile(r"\bkv\s*(\d+)(?![\d.])|(?<![\d.])(\d+)\s*kv\b", re.I)


def model_line_fields(rec: CandidateRecord, title: str | None) -> list[str]:
    """The KV and the cell range a motor post prints only in its model line (`MODEL_LINE_KEYS`), filed as printed with the line named in
    each field's note; the notes. The KV when every model line that names a KV names one, the same, and it is the one KV the title names
    ('Mode: EX1103 KV11000' beside the title 'Happymodel EX1103 KV11000 brushless motor ...'), in place of the KV the engine took from
    the name when no row stated one; the cells when the model lines print one cell range and no line of the post gave the record its
    cells ('Item Name: 1105 KV5200 3-4S Brushless Motor'). A line that names several KVs or another KV than the title, and a title with
    several KVs or none, give no KV, and a model line naming another KV than the title withdraws the KV the engine took from the name,
    with a note. A typed value stands."""
    lines = [(k, v) for k, v in rec.unmapped.items() if re.sub(r"\s+", " ", k.strip().lower().rstrip(":")) in MODEL_LINE_KEYS]
    notes: list[str] = []
    named = title_kvs(title)
    # the engine takes the name's KV when no row states one (`html_tables.NAME_KV_NOTE`); the model line states it on the page
    by_name = NAME_KV_NOTE.format(kv=named[0], who=title) if len(named) == 1 else None
    from_name = by_name is not None and by_name in rec.notes and rec.fields.get("kv") == float(named[0])
    if ("kv" not in rec.fields or from_name) and len(named) == 1:
        said = [(k, v, {int(a or b) for a, b in _MARKED_KV.findall(v)}) for k, v in lines]
        said = [(k, v, kvs) for k, v, kvs in said if kvs]
        if said and all(kvs == {named[0]} for _, _, kvs in said):
            if from_name and by_name is not None:
                rec.notes.remove(by_name)
            quoted = " and ".join(f"'{k}: {v}'" for k, v, _ in said)
            rec.fields["kv"] = float(named[0])
            rec.field_note["kv"] = f"kv {named[0]} as printed in the model line {quoted}, the one KV the title '{title}' names"
            notes.append(rec.field_note["kv"])
        elif said and from_name and by_name is not None:  # the page's model line names another KV than the name the engine took it from
            del rec.fields["kv"]
            rec.notes.remove(by_name)
            quoted = " and ".join(f"'{k}: {v}'" for k, v, _ in said)
            stated = ", ".join(f"{kv}" for kv in sorted({kv for _, _, kvs in said for kv in kvs}))
            notes.append(f"kv left out: the name '{title}' names KV {named[0]} and the model line {quoted} names KV {stated}; which motor the "
                         "record is, the page does not tell")
    if "cells_min" not in rec.fields and "cells_max" not in rec.fields:
        ranges = {(k, v): r for k, v in lines if (r := cells_range(v)) is not None}
        if len(set(ranges.values())) == 1:
            (lo, hi), quoted = next(iter(ranges.values())), " and ".join(f"'{k}: {v}'" for k, v in ranges)
            rec.fields["cells_min"], rec.fields["cells_max"] = lo, hi
            note = f"cells {lo} to {hi} as printed in the model line {quoted}; the post prints no cells line"
            rec.field_note["cells_min"] = rec.field_note["cells_max"] = note
            notes.append(note)
    return notes


class HappymodelAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        text = title or slug_text(url)
        if not text:
            return None
        slugs = tuple(tags) + ((product_type,) if product_type else ())
        return title_category(text, slugs, url)

    def mpn_of(self, title, sku=None, handle=None):
        return happymodel_mpn(title or slug_text(handle)) or (sku or None)

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """The product posts of the New Arrival grid: (post URL, {title, category, mpn, categories, date}) per <article> that carries a
        title (`data-name`), named by post_naming from the title and the article's excerpt; an entry whose excerpt changed the naming
        also carries `excerpt_says`, the excerpt's words behind each change. Two posts that print the same excerpt describe one product:
        when one of them names several versions, the other keeps no MPN either. The sidebar's and footer's mini posts carry no title. A
        page without such articles files every post link it holds, named from the URL. Relative links resolve against `base`, the URL that served the page (the seed when None: the page was not redirected); the seed names the page."""
        found: dict[str, dict] = {}
        twins: dict[str, list[tuple[str, bool]]] = {}  # excerpt -> [(url, the post names several versions)]
        tags = list(_ARTICLE.finditer(body))
        for i, m in enumerate(tags):
            name = _attr(m.group(1), "data-name")
            if name is None:
                continue
            block = body[m.end(): tags[i + 1].start() if i + 1 < len(tags) else len(body)]
            link = _ENTRY_LINK.search(block)
            hrefs = [link.group(1)] if link else _HREF.findall(block)
            url = next((u for u in (urljoin(base or seed, html_lib.unescape(h)) for h in hrefs) if self.is_product_url(u)), None)
            if url is None or url in found:
                continue
            title = clean(name)
            cats = [c for c in _CATEGORY_CLASS.findall(_attr(m.group(1), "class") or "") if not c.isdigit()]
            excerpt = excerpt_text(block)
            category, mpn, why = post_naming(title, tuple(cats), url, excerpt)
            found[url] = {"title": title, "category": category, "mpn": mpn, "categories": cats, "date": _attr(m.group(1), "data-date")}
            if why:
                found[url]["excerpt_says"] = why
            if excerpt:
                twins.setdefault(excerpt, []).append((url, names_versions(title, category, excerpt)))
        for posts in twins.values():
            several = [u for u, v in posts if v]
            for u, _v in posts:
                if several and found[u]["mpn"] and u not in several:
                    found[u]["mpn"] = None
                    found[u].setdefault("excerpt_says", []).append(f"the same excerpt as the post '{found[several[0]]['title']}', which names several versions")
        if not found:
            from ...discovery import links

            for u in links(body, base or seed):
                if self.is_product_url(u) and u not in found:
                    found[u] = {"category": self.category_of(u), "mpn": self.mpn_of(None, None, u)}
        return list(found.items())

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One product page -> one candidate: the engine's HTML parser on the post body (module docstring). Held, with every reason in one
        note (hold_reasons), when the record cannot stand as filed: a stack (the schema nests its FC and ESC), a flight controller with a
        built-in ESC, a board with a built-in receiver or VTX, a post that names several versions, a motor title with several KVs or none.
        A value the engine's reader cut is named in a note; a motor's KV and cells printed only in its model line are read there
        (`model_line_fields`)."""
        page = content.decode("utf-8", "replace")
        body, scoped = post_body(page)
        title = name or page_title(page)
        rec = ingest_capture(cap, body.encode("utf-8"), category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, title)
        rec.notes.append("Happymodel post body (div.entry-content), each <br>-separated line read as its own line; comments, sidebar and footer left out"
                         if scoped else "whole page read: no div.entry-content found")
        allowed = part_fields(category)
        stray = sorted(k for k in rec.fields if allowed is not None and k not in allowed)
        if stray:  # a field the shared synonyms read that the part does not carry ('Input voltage: 3.5v~8.4v' names no cells and stays raw)
            for k in stray:
                del rec.fields[k]
            rec.notes.append(f"left out: {', '.join(stray)}, which a {category} does not carry")
        if category == "motor":
            rec.notes += model_line_fields(rec, title)
        rec.notes += cut_values(body, category, rec)
        if category == "stack":
            rec.notes += file_carried(rec, post_lines(body), title)
        held = hold_reasons(category, title, body)
        if held:
            rec.notes.append(HELD_PREFIX + "; ".join(held))
        return rec


HAPPYMODEL = HappymodelAdapter(
    name="happymodel", hosts=("happymodel.cn",), publisher="Happymodel", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(LISTING,), product_url_patterns=(r"happymodel\.cn/index\.php/\d{4}/\d{2}/\d{2}/[^/?#\s]+/?$",),
    brand="Happymodel", status="built", extra={"platform_detail": "wordpress"},
    note="terms: none published (footer copyright line only; the WordPress page list holds no terms, privacy or legal page), robots.txt an .htaccess fragment with "
         "no RFC 9309 group (register 2026-11-07); discovery from the New Arrival grid, named from each post's title and excerpt (247 posts, 58 with a category and "
         "an MPN, 25 of them not held by their titles); held at parse: every stack (the schema nests its FC and ESC), a flight controller whose post or title "
         "states a built-in ESC, a flight controller whose post or title states a built-in receiver or VTX (a carry word, a list of the board's parts "
         "such as 'FC/ESC/RX/VTX', or the board counted 5-in-1), a stack's built-in receiver or VTX whose statement does not give the stack's own entry "
         "(ENG-140: ELRS and one band with its unit, a video system and one band; a receiver whose statement gives them is filed in the stack's record), "
         "a post that names several versions, a motor titled with several KVs or none; fields found on the saved pages: "
         "mass_g on the receiver, VTX, motor and flight controller, cells_min/cells_max and "
         "shaft_mm on the motor, mcu and mount_mm on the flight controller (one of its two printed patterns, the other named in a note), a motor's KV "
         "and cells from its model line ('Mode: EX1103 KV11000', the title's one KV); not read: receiver protocol and band (no normaliser field), VTX "
         "system (not printed)")
register(HAPPYMODEL)

ADAPTERS = (HAPPYMODEL,)
