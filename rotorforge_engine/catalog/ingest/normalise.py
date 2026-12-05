"""Turn published strings into typed fields: unit parsing, key synonyms, size codes.

Every parser (HTML, PDF, image transcription, calculator read-out) produces raw
key/value strings; this module maps them onto the schema's field names and units.
Anything it cannot map, or maps but cannot read a figure from, is kept under `unmapped`
so nothing is silently dropped.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dc_field
from decimal import Decimal
from fractions import Fraction
from functools import cache
from typing import NamedTuple

from ...schema.components import CATEGORY_MODEL, Category
from ...schema.provenance import Derivation

# canonical field <- list of lower-case synonyms seen on manufacturer pages
SYNONYMS: dict[str, list[str]] = {
    "kv": ["kv", "kv value", "motor kv", "kv (rpm/v)", "rpm/v", "kv rating"],
    "mass_g": ["weight", "weight (g)", "motor weight", "weight(g)", "net weight", "mass", "weight incl. cables", "weight(incl. cable)",
               "body weight"],  # FlySky's handset pages: 'Body weight : 946g'
    "max_current_a": ["max current", "max. current", "maximum current", "max continuous current", "maximum continuous current", "max current (a)", "continuous current", "max.continuous current", "peak current", "max current(180s)", "max current (60s)"],
    "max_power_w": ["max power", "max. power", "maximum power", "max power (w)", "max continuous power", "maximum continuous power", "peak power",
                    "max watt", "max. watt"],
    "rm_ohm": ["internal resistance", "resistance", "rm", "winding resistance", "phase resistance", "internal resistance (mω)", "internal resistance(mω)",
               "interphase resistance"],
    "io_a": ["no load current", "no-load current", "io", "idle current", "no load current (a)", "no load current@10v"],
    "io_at_v": ["no-load volts"],  # iFlight's iPower motor pages: the no-load test voltage as a key of its own beside the current
    "cells": ["lipo cells", "cells", "battery cells", "voltage range", "recommended lipo", "rated voltage", "lipo", "input voltage", "operating voltage", "voltage"],
    "shaft_mm": ["shaft diameter", "shaft", "shaft dia", "motor shaft", "shaft size"],
    "stator": ["stator size", "stator", "stator dimensions", "stator diameter x height"],
    "prop_max_only": ["propeller blade size", "max propeller size", "maximum propeller", "propeller size (max)"],
    "mount_patterns": ["mounting holes", "mount pattern", "mounting pattern", "bolt pattern", "motor mounting holes", "mounting hole", "mount holes"],
    "prop_range": ["recommended prop", "recommended propeller", "prop size", "propeller", "suitable prop", "prop", "compatible propellers"],
    "capacity_mah": ["capacity", "capacity (mah)", "nominal capacity", "battery capacity"],
    "c_rating_cont": ["discharge rate", "c rating", "continuous discharge", "discharge rate (c)", "max continuous discharge", "continuous discharge rate",
                      "discharge rating", "discharge capability"],
    "c_rating_burst": ["burst discharge", "burst rate", "max burst discharge", "peak discharge", "burst (c)"],
    "connector": ["connector", "plug", "discharge plug", "discharge connector", "connector type", "main connector", "output connector"],
    "dims": ["size", "dimensions", "dimension", "size (mm)", "dimensions (mm)", "size(mm)"],
    "wheelbase_mm": ["wheelbase", "wheel base", "motor to motor", "wheelbase (mm)", "wheelbase(mm)", "frame wheelbase"],
    "max_prop_in": ["max prop", "max propeller", "prop size", "max prop size", "propeller size", "supports prop"],
    "cont_current_a": ["continuous current", "constant current", "cont. current", "continuous current (a)", "current rating", "rated current"],
    "burst_current_a": ["burst current", "peak current", "burst", "burst current (10s)", "burst (10s)"],
    "uarts": ["uart", "uarts", "serial ports", "uart ports"],
    "motor_outputs": ["motor outputs", "motor output", "esc outputs", "pwm outputs", "outputs"],
    "mount_mm": ["mounting", "mounting holes", "mount", "hole spacing", "mounting hole spacing"],
    "mcu": ["mcu", "processor", "chip", "main controller", "fmu processor"],
    "imus": ["imu", "gyro", "gyroscope", "imu sensor", "accel/gyro"],
    "has_baro": ["barometer", "barometers", "baro"],  # the keys the saved pages use: iFlight, SpeedyBee, Holybro, PX4 ('Barometer', 'Baro'), ArduPilot ('Barometers')
}
# more keys that state a cell count (iFlight, SpeedyBee and CNHL pages); every `cells` key is read as a count the value states, never from
# a voltage (`cells_range`; a battery's, `pack_count`)
SYNONYMS["cells"] += ["input volts", "power input", "cell count", "cell configuration", "cell combination", "nominal voltage"]

_REVERSE = {syn: field for field, syns in SYNONYMS.items() for syn in syns}
# fields read only from a key that is one of their synonyms exactly, never from a longer key that starts with one: 'Baro (external)',
# 'Barometric altitude hold' and 'Barometer type' are no statement that a barometer is fitted on the board
_EXACT_ONLY = frozenset({"has_baro"})
# synonyms learned on flight-controller pages (CAT-031) that name a field only a flight controller's model holds: on any other part they
# are no key ('Barometer: Yes' on a GPS page, 'Accel/Gyro' on a sensor's), so the statement stays in unmapped as it did before they were
# learned, instead of becoming a field the part's model drops with its statement
_SCOPED = frozenset({"barometer", "barometers", "baro", "fmu processor", "accel/gyro"})


def category_fields(category: str | None) -> frozenset[str] | None:
    """The fields the category's model has (schema/components.py); None for no category or a name that is no category."""
    try:
        return frozenset(CATEGORY_MODEL[Category(category)].model_fields) if category else None
    except (ValueError, KeyError):
        return None


def _holds(syn: str, field: str, category: str | None) -> bool:
    """Whether a synonym's field may be read for a part of the category: always, except a `_SCOPED` synonym for a category whose model
    lacks the field (no category, or a name that is no category, reads it)."""
    allowed = category_fields(category) if syn in _SCOPED else None
    return allowed is None or field in allowed


AMBIGUOUS: dict[str, dict[str, str | None]] = {  # (synonym -> field) by category when a key means different things on different parts
    "mounting holes": {"motor": "mount_patterns", "flight_controller": "mount_mm", "esc": "mount_mm", "stack": "mount_mm", "frame": "motor_mount_patterns"},
    # a part's bare 'Holes: 30.5mm x 30.5mm' (Lumenier's LUX F765) is its mounting holes; on a frame it names no one set of holes
    "holes": {"motor": "mount_patterns", "flight_controller": "mount_mm", "esc": "mount_mm", "stack": "mount_mm"},
    "mounting": {"motor": "mount_patterns", "flight_controller": "mount_mm", "esc": "mount_mm", "stack": "mount_mm"},
    "prop size": {"motor": "prop_range", "frame": "max_prop_in", "propeller": "prop_size"},
    "propeller": {"motor": "prop_range", "frame": "max_prop_in"},
    "peak current": {"motor": "max_current_a", "esc": "burst_current_a"},
    "continuous current": {"motor": "max_current_a", "esc": "cont_current_a"},
    "voltage": {"motor": "cells", "esc": "cells", "battery": "cells", "flight_controller": "cells", "vtx": "cells"},
    # a frame's own keys on Tarot's pages (tarotrc.com): the wheelbase twice over, and the propeller size the frame is specified for
    "symmetric motor axis distance": {"frame": "wheelbase_mm"},
    "distance from motor to motor": {"frame": "wheelbase_mm"},
    "rotor specifications": {"frame": "max_prop_in"},
    # a charger's input voltage is its supply (mains or a DC source), never a pack's cell count: 'AC 100~240V / DC 10~34V' is no
    # 3 to 65 cells; None keeps the row unmapped, so the generic cells synonym never reads it (ISDT, 2026-11-09)
    "input voltage": {"charger": None},
    # a motor's supported cell range under the two spellings Happymodel's motor posts print, 'No.of Cells(Lipo)' and 'No. of Cells(Lipo)' (2026-11-07)
    "no.of cells": {"motor": "cells"}, "no. of cells": {"motor": "cells"},
    # an ESC's current keys as its maker prints them, the ESC's own ratings, never a motor's: T-Motor's ALPHA and THUNDER and Happymodel's
    # BS415 'Con. Current', iFlight's 'Max. Continuous Current' and 'Max. Burst Current', KDE's 'Maximum Continuous Current*' and 'Maximum
    # Peak Current' (2026-11-07); on a motor the continuous keys stay its rated maximum, and each key's window still names its field
    "con. current": {"esc": "cont_current_a"}, "con.current": {"esc": "cont_current_a"},
    "max. continuous current": {"motor": "max_current_a", "esc": "cont_current_a"},
    "max continuous current": {"motor": "max_current_a", "esc": "cont_current_a"},
    "maximum continuous current": {"motor": "max_current_a", "esc": "cont_current_a"},
    "max. burst current": {"esc": "burst_current_a"}, "max burst current": {"esc": "burst_current_a"},
    "maximum burst current": {"esc": "burst_current_a"}, "maximum peak current": {"esc": "burst_current_a"},
}


# (category -> synonym -> field) read before the shared table: what a key means on that part only (HQProp, iFlight, CNHL pages)
CATEGORY_SYNONYMS: dict[str, dict[str, str]] = {
    "propeller": {"propeller diameter": "diameter_in", "prop diameter": "diameter_in", "diameter": "diameter_in",
                  "propeller pitch": "pitch_in", "prop pitch": "pitch_in", "pitch": "pitch_in",
                  "blades": "blades", "blade count": "blades", "blade number": "blades", "number of blades": "blades",
                  "propeller size": "prop_size", "prop size": "prop_size", "size": "prop_size", "material": "material",
                  "shaft": "bore_mm", "bore": "bore_mm", "center hole": "bore_mm", "centre hole": "bore_mm", "mounting hole": "bore_mm"},
    "battery": {"chemistry": "chemistry", "battery chemistry": "chemistry", "cell chemistry": "chemistry", "battery type": "chemistry",
                "configuration": "cells"},
    "frame": {"material": "material"},
    # an ESC page's own weight key (KDE's 'ESC Weight: 54 g (84 g with Wires/Bullets)'); on a stack page it weighs one of the two boards
    "esc": {"esc weight": "mass_g"},
}
BOARD_MOUNT_CATEGORIES = ("flight_controller", "esc", "stack")  # a board files its one mounting pattern as `mount_mm`
CATEGORY_FIELDS = {"propeller": {"mass_g": "mass_g_each", "shaft_mm": "bore_mm"}}  # a shared field read on one part: a propeller's weight is one propeller's
_NOT_THIS_ON = {"bore_mm": ("length",), "pitch_in": ("angle",)}  # "Shaft Length" on a propeller page is not its bore
_QUALIFIER = re.compile(r"^(?:approx(?:imate(?:ly)?)?\.?|about|est\.)\s*")  # "Approx. Weight" states the weight


# keys that look like a synonym's prefix but mean something else (learned on real pages: KDE Direct, 2026-10-10)
_NOT_THIS = {
    # "Motor Output Wires: 3 × 18AWG × 100mm" (a CNHL ESC page, 2026-11-07) names three wires, not three outputs; "Motor Output
    # Connectors: 6.5mm Gold Female" a connector
    "motor_outputs": ("wire", "connector"),
    "shaft_mm": ("length",),  # "Shaft Length" is not the shaft diameter
    "stator": ("pole", "poles"),  # "Stator Poles" is a winding count, not a size
    "mass_g": ("rotor inertia",),
    "io_a": ("processor",),  # "IO Processor: STM32F103" is a chip, not the no-load current (PX4 board pages, 2026-10-10)
    # "UART baudrate: 38400 default" (Matek's GNSS pages) is a line speed, not a UART count; 'UART Interface: 3.3V UART' a logic level
    # (CubePilot, Lumenier) and 'UART-USB Converter for Upgrading Rover: x1' a converter
    "uarts": ("baud", "interface", "converter"),
    "max_prop_in": ("width", "shaft", "hole", "thread"),  # "Max Prop Width: 15mm" (Lumenier, TBS) is a blade's width, no propeller
    # a motor's 'Prop Shaft (mm): 5', EMAX's 'Prop shaft: M5, clockwise thread', 'Prop adapter shaft: 1.5 mm', 'Prop Adapter Shaft Thread:
    # M5' and KDE's 'Propeller Adapter (Right-hand): KDEXF-PA823-RH' name the shaft, its thread or the adapter a propeller sits on, never a
    # propeller size
    "prop_range": ("shaft", "adapter", "thread"),
    # a key that names the processor's supply or another thing of it is never the processor: SpeedyBee's 'MCU & Gyro Power: Independent
    # LDO' beside 'MCU: STM32F405', and an ArduPilot board's 'MCU PINS', a PX4 board's 'MCUboot', a TBS module's 'MCU header'
    "mcu": ("power", "ldo", "voltage", "supply", "pin", "header", "boot"),
}
# a weight stated without the part's cables, wires, leads or connectors: 'Weight Excluding Cables: 97g' beside 'Weight Including Cables:
# 128g' (T-Motor's store), 'Weight Excluding Cabl es' (the U5's spelling), 'Net Weight: 5.2g (without cable)', '72 g without silicone wire',
# '632g (not Including wire and connector)' (CNHL)
_WITHOUT_LEADS = re.compile(r"\b(?:excl(?:uding\b|\.|\b)|without\b|w/o|not\s+incl(?:uding\b|uded\b|\.|\b))\s*(?:the\s+)?(?:[\w-]+\s+){0,2}?"
                            r"(?:cabl|wire|lead|connector|plug|bullet)", re.I)
_MASS_FIELDS = ("mass_g", "mass_g_each")


@cache  # a pure function of the key and the category over constant tables; the HTML route asks it once per statement
def canonical_key(key: str, category: str | None = None) -> str | None:
    """The schema field a published key names, or None for a key that names none. Assumes the key as printed: case, spacing, a
    trailing colon, footnote marks and a leading 'Approx.' do not change its meaning. The category's own synonyms are read first
    ('Pitch' is a propeller's pitch), then the keys whose meaning depends on the part (AMBIGUOUS), then the shared table: a synonym,
    else the longest synonym the key starts with (never for `_EXACT_ONLY` fields or a `_NOT_THIS` key). A `_SCOPED` synonym names its
    field only for a part whose model holds it ('Barometer' is has_baro on a flight controller and no key on a GPS module). A weight key
    that weighs the part without its cables ('Weight Excluding Cables', 'Weight (without silicone wire)') names no field: the part's
    mass is its weight with them, and the line stays raw. A current key that prints its window names the field the window means
    (`current_field`): a combo set's 'Peak Current(180s)' is the motor's max_current_a, its 'Peak Current(10s)' the burst, and a
    motor's 'Peak Current (10s)' no field."""
    field = current_field(_canonical(key, category), key, category)
    return None if field in _MASS_FIELDS and _WITHOUT_LEADS.search(key) else field


def _canonical(key: str, category: str | None) -> str | None:
    """`canonical_key` before its window and weight-without-cables rules."""
    k = re.sub(r"\s+", " ", key.strip().lower().rstrip(":")).strip()
    k = re.sub(r"[*†‡]+$", "", k).strip()  # footnote marks: "Maximum Continuous Current*"
    k = _QUALIFIER.sub("", k)
    field = _category_key(k, category) if category else None
    if field is None:
        field = _shared_key(k, category)
    return CATEGORY_FIELDS.get(category or "", {}).get(field, field) if field else None


def _category_key(k: str, category: str) -> str | None:
    syns = CATEGORY_SYNONYMS.get(category, {})
    for syn, field in sorted(syns.items(), key=lambda kv: -len(kv[0])):  # longest synonym first
        if k == syn or k.startswith(syn):
            return None if any(bad in k for bad in _NOT_THIS_ON.get(field, ())) else field
    return None


def _shared_key(k: str, category: str | None) -> str | None:
    if category:
        for amb, by_cat in AMBIGUOUS.items():
            if (k == amb or k.startswith(amb)) and category in by_cat:  # "Peak Current(180s)" on a motor page
                part_field = by_cat[category]  # None: the key names no field on this part
                if part_field is None or (k != amb and any(bad in k for bad in _NOT_THIS.get(part_field, ()))):
                    return None
                return part_field
    if k in _REVERSE:
        return _REVERSE[k] if _holds(k, _REVERSE[k], category) else None
    for syn, field in sorted(_REVERSE.items(), key=lambda kv: -len(kv[0])):  # longest synonym first
        if k.startswith(syn) and field not in _EXACT_ONLY:
            if any(bad in k for bad in _NOT_THIS.get(field, ())) or not _holds(syn, field, category):
                return None
            if field == "uarts" and _PORT_NAME.match(k):
                return None  # 'UART5: /dev/ttyS3' (a PX4 board's port table), 'UART 6: ESC Telemetry': one port's name, no count
            return field
    return None


_PORT_NAME = re.compile(r"uart\s*\d")
_UART_NAME = re.compile(r"\bUART\s*(\d+)(?:\s*[-~～–]\s*(?:UART\s*)?(\d+))?(?![\d.])", re.I)  # 'UART1', 'UART 2', 'UART1-6', 'UART1-UART6', 'UART1~6'
_LABELLED_COUNT = re.compile(r"[A-Za-z][\w ]*:\s*(\d+)(?![\d.])")  # 'Whoop: 3 AIO: 4 Toothpick: 4'


def uart_count(s: str) -> float | None:
    """The UARTs a value counts: the figure it states first ('6 sets(UART1, UART2, ...)', 'Full UART * 4(UART1, ...)', '7 total (1, 2, 3,
    4, 6, 7, 8)'), else the UARTs it names when it names them before any figure ('UART1 (Bluetooth); UART2 (front pads for receiver);
    ...; UART6', SpeedyBee's; 'UART1 / UART2 / UART3 / UART5(reserved)'; a range, 'UART1-6', 'UART1-UART6' or 'UART1~6', six). None for
    counts stated for several variants
    ('Whoop: 3 AIO: 4 Toothpick: 4') and for a value with no figure."""
    if len({int(x) for x in _LABELLED_COUNT.findall(s)}) > 1:
        return None
    first = re.search(r"\d", s)
    name = _UART_NAME.search(s)
    if name and first and name.start(1) == first.start():
        ports: set[int] = set()
        for m in _UART_NAME.finditer(s):
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            ports |= set(range(min(a, b), max(a, b) + 1))
        return float(len(ports))
    return number(s)


# every figure in this module is read whole (CAT-047): behind (?<![\d.]) and ahead of no digit, never capped at a number of digits
# an inch mark: '"', '”', '″', two primes or apostrophes ('22’’-24’’', Tarot's), 'in', 'inch'
_INCH_MARK = r'(?:"|”|″|’’|\'\'|′′)'
_INCH = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(?:' + _INCH_MARK + r'|in\b|inch|-inch)', re.IGNORECASE)
_AFTER_X = re.compile(r'[\d"”″’\'′]\s*[xX×*]\s*$')  # a figure after a figure and an x is a 'DxP' form's pitch ('T16*8"'), no diameter


def prop_inches(s: str) -> list[float]:
    """Propeller diameters written with an inch mark: '27.5" x 8.9' -> [27.5]; 'Up to 30.5"-TP (24.5"-DP Maximum on 14S)' -> [30.5, 24.5];
    '120 inch' -> [120.0]. The pitch after the x ('T16*8"', whose mark follows the pitch, -> []) and the cell count are not sizes."""
    return [float(m.group(1)) for m in _INCH.finditer(s) if not _AFTER_X.search(s, 0, m.start())]


# a range of propeller diameters that ends in an inch mark ('5 - 5.1 inch', '13-17 inch', '5"-6"'): both ends, each figure whole
_INCH_RANGE = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(?:' + _INCH_MARK + r'|-?inch(?:es)?\b|in\b)?\s*(?:-|–|~|to)\s*(\d+(?:\.\d+)?)\s*(?:'
                         + _INCH_MARK + r'|-?inch(?:es)?\b|in\b)', re.I)
_TOLERANCE = r"(?:±|\+\s*/?\s*-)"  # a tolerance's mark, however spelled: '±', '+/-', '+-'
# after a figure: mm or cm, a tolerance before them included, make a 'DxP' form dimensions ('40*17mm', '45*44*83±1.5mm', '45*44*83+-1.5mm')
_DIMENSIONED = r"(?!\s*(?:" + _TOLERANCE + r"\s*\d+(?:\.\d+)?\s*)?(?:mm|cm)\b)"
# '21x6.3', '5.1x4.6x3', 'P12X4', '120x40': the diameter before the x; a metric thread ('M5x0.8') and dimensions ('45x45mm') are no propeller
_DIAMETER_X = re.compile(r"(?<![\d.Mm])(\d+(?:\.\d+)?)\s*[xX×*]\s*\d+(?:\.\d+)?(?![\d.])" + _DIMENSIONED)
_BARE_RANGE = re.compile(r"\s*(\d+(?:\.\d+)?)(?:\s*(?:-|–|~|to)\s*(\d+(?:\.\d+)?))?\s*")


def propeller_sizes(s: str, unit: str = "") -> list[float]:
    """The propeller diameters, in inches, a motor's or frame's propeller line states: the figures it prints with an inch mark and both
    ends of a range that ends in one ('5 - 5.1 inch' -> [5.1, 5.0, 5.1], '13-17 inch', 'Up to 30.5"-TP (24.5"-DP Maximum on 14S)' ->
    [30.5, 24.5], '120 inch' -> [120.0]), and the diameters of the 'DxP' forms it prints ('21x6.3', '5.1x4.6x3', 'P12X4/P13X4.4' ->
    [12.0, 13.0], '120x40' -> [120.0]; 'P17-18"/T16*8"', T-Motor's, -> [18.0, 17.0, 18.0, 16.0], the T16's mark following its pitch);
    else, under a key that prints a length unit ('Recommended Prop (inch): 5-6'), a value that is a figure or a range alone, in that unit.
    Nothing else names a propeller size, whatever its figure: a shaft or its thread ('Prop Shaft: 5mm', 'M5', 'M5x0.8'), a code
    ('MF2211', '7040'), a cell count ('3-6S'), a bare figure with no unit."""
    ranges = [m for m in _INCH_RANGE.finditer(s) if not _AFTER_X.search(s, 0, m.start())]
    stated = prop_inches(s) + [float(x) for m in ranges for x in m.groups()] + [float(x) for x in _DIAMETER_X.findall(s)]
    if stated:
        return stated
    bare = _BARE_RANGE.fullmatch(s) if unit in _LENGTH_UNITS else None
    if bare:
        per = {"mm": 25.4, "cm": 2.54}.get(unit, 1.0)
        return [round(float(x) / per, 2) for x in bare.groups() if x]
    return []


# a 'DxP' form whole, its diameter, pitch and blades ('5.1x4.6x3', 'T16*8"', 'G36 x11.5'), not a thread or dimensions
_DXP_FORM = re.compile(r"(?<![\d.Mm])(\d+(?:\.\d+)?)\s*[xX×*]\s*\d+(?:\.\d+)?(?![\d.])" + _DIMENSIONED + r"(?:\s*[xX×*]\s*\d+(?![\d.]))?")
# figures a propeller line prints that state no propeller: a cell count ('6S', '3-6S'), a KV, a voltage, a thread ('M5'), a length in
# mm or cm, a count of pieces or blades, a pitch after a size's x ('12.5" x 4.3')
_NO_SIZE = re.compile(r"(?<![\d.])\d+(?:\.\d+)?\s*(?:-\s*\d+\s*)?S(?![A-Za-z])|\d+(?:\.\d+)?\s*(?:kv|v|mm|cm|pcs|pieces|blades?|sets?|%)(?![A-Za-z])"
                      r"|\bM\d+(?:\.\d+)?(?:\s*[x×]\s*\d+(?:\.\d+)?)?|[\d\"”″’']\s*[xX×*]\s*\d+(?:\.\d+)?|\bset\s+of\s+\d+", re.I)
_A_FIGURE = re.compile(r"\d+(?:\.\d+)?")
_UPPER_BOUND = re.compile(r"\bup\s*to\b|\bmax(?:imum|\.)?\b|≤|<", re.I)  # 'Up to 8"', '5" Maximum on 6S'
_ON_CELLS = re.compile(r"(?:\bon|@)\s*\d+\s*S\b", re.I)  # a figure stated for one pack: 'on 6S', '@4S'
_CONDITION = re.compile(r"\bover\b|\babove\b|\bmore\s+than\b|>", re.I)  # 'over 7" requires good airflow' bounds no range


def propeller_range(s: str, unit: str = "") -> tuple[float | None, float] | None:
    """(smallest, largest) propeller diameters in inches a motor's propeller line states (`propeller_sizes`): a figure the line marks
    as a bound sets the largest only ('Up to 8" ( 5" Maximum on 6S )', KDE's, -> (None, 8.0): the 5 in is a maximum on 6S, no smallest
    propeller), one it states as a condition sets neither ('Up to 11"; over 7" requires good airflow' -> (None, 11.0)), and a bound
    stated for one pack holds for the figures the line states for the others ('Up to 6" on 4S, 5" on 6S' -> (None, 6.0)). A figure
    or a range alone under a key that prints a length unit is read in that unit ('127' under 'Recommended Prop (mm)' -> (5.0, 5.0)).
    A line that prints a figure it does not read, other than one it reads, reads nothing: T-Motor's '14-15 / 20-22"' (no mark on
    14-15) and 'P15 17"/T16*8"' (the P15 unread); a model's figure that repeats a size it reads is no other size ('4" - HQ Durable Prop
    T4' -> 4 in)."""
    sizes = propeller_sizes(s, unit)
    if not sizes:
        return None
    spans = [m.span() for rx in (_INCH, _INCH_RANGE, _DXP_FORM, _NO_SIZE) for m in rx.finditer(s)]
    if unit in _LENGTH_UNITS and _BARE_RANGE.fullmatch(s):
        spans.append((0, len(s)))  # the figures `propeller_sizes` read in the key's unit
    unread = {float(m.group()) for m in _A_FIGURE.finditer(s) if not any(a <= m.start() and m.end() <= b for a, b in spans)}
    if unread - set(sizes):
        return None
    lows: list[float] = []
    highs: list[float] = []
    bound_per_pack = False  # a clause bounds its figure for one pack ('Up to 6" on 4S'): a figure for another pack is a bound too
    for clause in re.split(r"[;,()（）]", s):  # a bound or a condition holds for the clause it is printed in
        found = propeller_sizes(clause, unit)
        if not found or _CONDITION.search(clause):
            continue
        highs += found
        on_cells = bool(_ON_CELLS.search(clause))
        if _UPPER_BOUND.search(clause):
            bound_per_pack = bound_per_pack or on_cells
        elif not (bound_per_pack and on_cells):
            lows += found
    return (min(lows) if lows else None, max(highs)) if highs else None


# a length printed in mm or cm, or a range of them ('31mm', '31-40mm', '7.6 cm'), each figure whole; a thread ('M5') is none
_METRIC = re.compile(r"(?<![\d.Mm])(\d+(?:\.\d+)?)\s*(?:(?:-|–|~|to)\s*(\d+(?:\.\d+)?)\s*)?(mm|cm)\b"
                     r"(?!\s*(?:shaft|hole|bore|thread|screw|mount\w*|width|thick\w*)\b)", re.I)  # '(1.5mm Shaft - Set of 4)' is a shaft


def largest_propeller(s: str, unit: str = "") -> float | None:
    """The largest propeller a frame's line states, in inches, each figure in the unit it is printed in: the diameters
    `propeller_sizes` reads (an inch mark, a range ending in one, a 'DxP' form), each length printed in mm or cm converted at the edge
    (Happymodel's BWHOOP65 'Propellers: 31mm 3blades or 4blades' -> 1.22; '31-40mm' -> 1.57), and a figure or a range printed alone in
    the unit its key prints, else in inches, the unit propeller sizes are published in ('Max Prop: 5' -> 5.0, '127' under 'Max prop
    (mm)' -> 5.0). None when the line states no size: a figure in another unit, a thread ('M3'), a word."""
    sizes = [x for x in propeller_sizes(s, unit) if x > 0]
    metric = [m for m in _METRIC.finditer(s) if not _AFTER_X.search(s, 0, m.start())]  # '45x45mm' is a dimension's tail
    sizes += [float(x) / (25.4 if m.group(3).lower() == "mm" else 2.54) for m in metric for x in m.groups()[:2] if x]
    bare = _BARE_RANGE.fullmatch(s) if not sizes and not unit else None  # under a length unit `propeller_sizes` read it
    sizes += [float(x) for x in bare.groups() if x] if bare else []
    return round(max(sizes), 2) if sizes else None


# A figure (CAT-036): digits grouped by thousands read whole ("1,350", "11,100", "360,000": a comma before exactly three digits,
# behind one to three digits that do not start with 0); any other comma is a decimal comma ("1,0", "0,386", "1,5 A").
_GROUPED = r"-?[1-9]\d{0,2}(?:,\d{3})+(?!\d)(?:\.\d+)?"
_GROUPED_RE = re.compile(_GROUPED)
_NUM = rf"({_GROUPED}|-?\d+(?:[.,]\d+)?)"
# a voltage as a key or a value writes it next to a figure: "Io (@10V)", "Idle Current(24V)", "0.6A/22.2V", "1.5A @ 10V"
_VOLTS = re.compile(r"(\d+(?:[.,]\d+)?)\s*v(?:olts?|dc)?\b", re.IGNORECASE)
# a comma followed by a space separates the items of a list ("540, 555 and other compatible brushed motors"): it is neither a
# thousands separator nor a decimal comma, so `number` sets it apart before it removes the spaces
_LIST_COMMA = re.compile(r",\s+")


def _figure(text: str) -> float:
    """One matched figure: thousands separators dropped, a decimal comma read as a point."""
    return float(text.replace(",", "") if _GROUPED_RE.fullmatch(text) else text.replace(",", "."))


def number(s: str) -> float | None:
    """The first figure in `s`, a figure grouped by thousands read whole ('1 350' reads 1350, `_join_thousands`), once each comma
    followed by a space is set apart as a list separator ('540, 555 and other' reads 540); None when there is none. Figures set apart
    by a space are two figures ('2300 2750' reads 2300), never one."""
    m = re.search(_NUM, _join_thousands(_LIST_COMMA.sub(";", s)))
    if not m:
        return None
    return _figure(m.group(1))


def numbers(s: str) -> list[float]:
    """Every figure in `s`, in order."""
    return [_figure(x) for x in re.findall(_NUM, s)]


def io_test_voltage(key: str, value: str) -> float | None:
    """The voltage a no-load current was measured at, as its own pair states it (CAT-037): in the key ('Io (@10V)',
    'Idle Current(24V)') or in the value next to the current ('0.6A/22.2V', '1.5A @ 10V'). None when the pair states none, or
    two different ones: a test voltage is never assumed or chosen. A page's own no-load voltage key ('No-load volts: 20V') is
    paired with the current in `normalise_record`."""
    volts = {_figure(m.group(1)) for text in (key, value) for m in _VOLTS.finditer(text)}
    return volts.pop() if len(volts) == 1 else None


def _pair_io_voltage(fields: dict, unmapped: dict[str, str], pair_volts: set[float], volt_keys: dict[str, str]) -> None:
    """Set `io_at_v` beside the record's no-load current (CAT-037): the voltages the current's own keys or values state and the
    figures with a volt unit in the page's no-load voltage keys ('No-load volts: 20V') must name one figure between them. Two
    different figures, a voltage key without a current, or one whose value carries no volt unit give no `io_at_v`, and the
    voltage keys stay among the unmapped strings."""
    stated = set(pair_volts)
    for v in volt_keys.values():
        stated |= {_figure(m.group(1)) for m in _VOLTS.finditer(v)}
    if "io_a" in fields and len(stated) == 1:
        fields["io_at_v"] = stated.pop()
    else:
        unmapped.update(volt_keys)


_S_RANGE = re.compile(r"(?<![\d.])(\d+)\s*S?\s*(?:-|~|～|to|–|—)\s*(\d+)\s*S(?![A-Za-z])", re.I)
_S_COUNT = re.compile(r"(?<![\d.])(\d+)\s*S(?:\s*\d+\s*P)?(?![A-Za-z])", re.I)  # 6S, 4S2P, 1S1P, 100S


def cells_range(s: str) -> tuple[int, int] | None:
    """(min, max) from a cell count or range the value states as such, on any part: '3-6S', '4S-6S' and '3S - 6S Lipo' -> a range, '6S',
    '12S only', '6S1P' and '22.2V (6S)' -> (6, 6) and the like, '7-34V(2-8S)' -> (2, 8), '12S / 8S' -> (8, 12), '25.2 V (6S LiPo) - 58.8 V
    (14S)' -> (6, 14). A voltage alone ('24V', '16.8V', '5.5V-26V', 'DC 10–28V', 'Max input voltage: 6V') states no count: None. No count is
    worked out from a voltage: a cell's volts differ with chemistry and charge (16.8 V is a charged 4S LiPo, 22.2 V a nominal 6S), and a
    regulated device's input voltage names no pack. A count the value only bounds or suggests names no range ('up to 6S', '3S Lipoly
    suggested'): None."""
    m = _S_RANGE.search(s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return min(a, b), max(a, b)
    if _CELL_BOUND.search(s):
        return None  # 'up to 6S' bounds the range and names no smallest count; '3S Lipoly suggested' (EMAX's TS832 VTX) is a suggestion
    counts = [int(x) for x in _S_COUNT.findall(s)]
    return (min(counts), max(counts)) if counts else None


# a cell count the value only bounds or suggests: 'up to 4S' (CNHL's ISDT charger page), '3S Lipoly suggested'
_CELL_BOUND = re.compile(r"\bup\s*to\b|\bmax(?:imum|\.)?\b|\bsuggest|≤|<", re.I)


def pack_count(s: str) -> int | None:
    """One battery pack's series cell count as the value states it: '6S', '6S1P', '4S2P / 8 cells' and '22.2V / 6S' -> the S count. A range
    ('3S-6S') is a family of packs and two different counts name no pack: None; so is a bound ('up to 4S') or a suggestion. A voltage
    alone ('22.2V') states no count: None."""
    if _S_RANGE.search(s) or _CELL_BOUND.search(s):
        return None
    counts = {int(x) for x in _S_COUNT.findall(s)}
    return counts.pop() if len(counts) == 1 else None


def stator_from_code(s: str) -> tuple[float, float] | None:
    """'22x06', '28x07', '120x10', '23.5x6.5' (diameter x length, each figure whole) and the four-digit codes '2306', '2306.5', '5008'
    (two digits each) -> (diameter_mm, length_mm)."""
    m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)(?![\d.])", s)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"\b(\d{2})(\d{2})(?:\.(\d+))?\b", s)
    if m:
        return float(m.group(1)), float(m.group(2) + ("." + m.group(3) if m.group(3) else ""))
    return None


def mount_pattern(s: str) -> list[str]:
    """'16x16mm', '16*16 M3', '9x9 / 12x12', '30.5x30.5', '120x120', '30.5mm x 30.5mm' (Lumenier, a unit after each figure) ->
    ['16x16', ...]: each figure whole."""
    out = []
    for a, b in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:mm)?\s*[x×*]\s*(\d+(?:\.\d+)?)(?![\d.])", s, re.I):
        out.append(f"{a}x{b}")
    return out


# 'DxP' or 'DxPxB' as printed, each figure whole ('120x40x3'): mm or cm after the pitch or after the third figure, a tolerance before
# them included, make it dimensions ('40*17mm', '45x12x8 mm', '75.5*50*13mm', '45*44*83±1.5mm'); the third figure, a whole number, is
# the blade count
_SIZE_X = re.compile(r"(?<![\d.φΦФф])(\d+(?:\.\d+)?)\s*[x×*]\s*(?![φΦФф])(\d+(?:\.\d+)?)(?![\d.])" + _DIMENSIONED
                     + r"(?:\s*[x×*]\s*(\d+)(?![\d.])" + _DIMENSIONED + r")?(?!\s*[x×*]\s*\d)", re.I)
_X_BEFORE = re.compile(r"\d\s*[x×*]\s*$")  # a figure after a figure and an 'x' is the tail of another form: '45*44*83±1.5mm' holds no 44 x 83
_BLADE_WORDS = {"bi": 2, "two": 2, "dual": 2, "tri": 3, "three": 3, "quad": 4, "four": 4, "penta": 5, "five": 5, "hexa": 6, "six": 6}
_BLADES_N = re.compile(r"(?<![\d.])(\d+)\s*-?\s*blades?\b", re.I)
_BLADES_W = re.compile(r"\b(" + "|".join(_BLADE_WORDS) + r")[\s-]?blades?\b", re.I)


def _dropped_dot(fig: str) -> bool:
    """A figure no size is printed with: digits behind a leading zero ('08' for 0.8, '008'), the mark of a text that dropped its decimal
    points."""
    return re.fullmatch(r"0\d+", fig) is not None


def _blade_words(s: str) -> set[int]:
    """The blade counts a text names in words ('3-Blade', 'Tri-blade', '4blades'); two different ones state no count."""
    return {int(n) for n in _BLADES_N.findall(s)} | {_BLADE_WORDS[w.lower()] for w in _BLADES_W.findall(s)}


def _size_forms(s: str) -> list[re.Match[str]]:
    """The 'DxP[xB]' forms a text prints, in order; none starts inside another form ('45*44*83±1.5mm' is one box: no 44 x 83 in it)."""
    return [m for m in _SIZE_X.finditer(s) if not _X_BEFORE.search(s, 0, m.start())]


def _points(m: re.Match[str]) -> tuple[tuple[str, str], int]:
    """A form's diameter and pitch figures without their decimal points, and how many points they print: 'T3.6X3X3' -> (('36', '3'), 1)."""
    d_fig, p_fig = m.group(1), m.group(2)
    return (d_fig.replace(".", ""), p_fig.replace(".", "")), d_fig.count(".") + p_fig.count(".")


def printed_size(s: str, elsewhere: Sequence[str] = ()) -> tuple[float, float, int | None] | None:
    """(diameter_in, pitch_in, blades or None) from the one size a text prints as a 'DxP[xB]' form, its figures as printed: '5x4.3x3',
    'P21*6.3', '7X8X3R', 'T3.6X3X3', '40x5' (a size is never rewritten here; the validator's pitch-ratio check judges it). Blades from a
    third figure or a blade word ('3-Blade', 'Tri-blade'), else None; blade counts that disagree ('5x4.3x3 2-blade') state none. Not a
    size: a form with a figure like '08' (a text that dropped its decimal points); dimensions, with mm or cm after the pitch or the third
    figure ('40*17mm', '60 × 25 × 8mm (L × W × H)'); a bearing ('φ9*φ4*4'); a box of three figures or more ('75.5*50*13mm', and
    '45*44*83±1.5mm', whose 44 x 83 starts inside the box). A compact code ('5146', '1045') reads nothing here: alone it reads more than
    one way ('1045' as 1.0 x 4.5 or 10 x 4.5). No form shows alone whether its decimal points were dropped (HQProp prints LR10X5X3 for a
    10 x 5 x 3 propeller, T-Motor P15*5 for a 15 x 5 one), so a form reads as printed unless the text or one of `elsewhere`, the record's
    other texts, prints the same figures with more points: then it dropped them and reads nothing (HQProp's slug code T36X3X3 beside its
    product name 'HQProp T3.6X3X3 ...'). A text whose readable forms print more than one size names no single part and reads nothing
    (EMAX's '★18inch 1806 1808 1810 18x6 18x8 18x10 Wooden Electric Propeller ...' sells three pitches); the same size printed twice
    reads ('12x08x3 (1.2x0.8x3)', once the dropped form is passed over). The propeller fields take only these printed sizes
    (`size_fields`, `derive_fields`); the thrust-table parsers read a table's propeller with `prop_size`."""
    r = printed_figures(s, elsewhere)
    return None if r is None else (float(r[0]), float(r[1]), r[2])


def printed_figures(s: str, elsewhere: Sequence[str] = ()) -> tuple[str, str, int | None] | None:
    """The size `printed_size` reads, with its diameter and pitch figures as the text prints them ('5x4.30x3' -> ('5', '4.30', 3)), so
    a comparison knows each figure's printed precision (`printed_span`). Where the text prints the one size twice, the figure printed
    with more decimal places is given ('5x4.3 (5.0x4.30x3)' -> ('5.0', '4.30', 3))."""
    most: dict[tuple[str, str], int] = {}  # the most decimal points any text of the record prints the same figures with
    for text in (s, *elsewhere):
        for m in _size_forms(text):
            figs, points = _points(m)
            most[figs] = max(points, most.get(figs, 0))
    sizes: dict[tuple[float, float], tuple[str, str]] = {}
    thirds: set[int] = set()
    for m in _size_forms(s):
        d_fig, p_fig = m.group(1), m.group(2)
        figs, points = _points(m)
        if _dropped_dot(d_fig) or _dropped_dot(p_fig) or points < most[figs]:
            continue  # its decimal points were dropped: the text itself shows it ('12x08x3'), or another prints them ('T3.6X3X3')
        was = sizes.get((float(d_fig), float(p_fig)), (d_fig, p_fig))
        sizes[(float(d_fig), float(p_fig))] = (max(was[0], d_fig, key=_places), max(was[1], p_fig, key=_places))
        if m.group(3):
            thirds.add(int(m.group(3)))
    if len(sizes) != 1 or len(thirds) > 1:
        return None  # no size, or two: '18x6 18x8 18x10' (or '5x4.3x3 / 5x4.3x2') names no single part, and none is picked
    (d_fig, p_fig), = sizes.values()
    counts = thirds | _blade_words(s)
    return d_fig, p_fig, counts.pop() if len(counts) == 1 else None


def _plain(figure: str) -> str:
    """A printed figure in plain digits, as `number` reads it: thousands separators dropped ('1,270' -> '1270'), a decimal comma as a
    point ('4,5' -> '4.5')."""
    return figure.replace(",", "") if _GROUPED_RE.fullmatch(figure) else figure.replace(",", ".")


def _places(figure: str) -> int:
    """How many decimal places a printed figure has: '4.30' -> 2, '10' -> 0, '4,5' -> 1, '1,270' -> 0 (`_plain`)."""
    return len(_plain(figure).partition(".")[2])


def printed_span(figure: str, units_per_inch: Fraction = Fraction(1)) -> tuple[Fraction, Fraction]:
    """The lengths in inches a printed figure stands for, [lo, hi): half its last printed digit either side, in the unit it is printed
    in, converted at the edge. '7.5' (inches) -> [7.45, 7.55); '10' -> [9.5, 10.5); '7.5' mm (`units_per_inch` 25.4) -> [7.45, 7.55) mm,
    [0.2933, 0.2972) in; '130' mm -> [5.0984, 5.1378) in. Exact fractions: no float rounding moves an end."""
    half = Fraction(1, 2 * 10 ** _places(figure))
    x = Fraction(_plain(figure))
    return (x - half) / units_per_inch, (x + half) / units_per_inch


def prop_size(s: str) -> tuple[float, float, int] | None:
    """'5.1x4.6x3', '21x6.3', 'P21*6.3', '120x40' (each figure whole) and the four-digit codes '5146', '7040' -> (diameter_in, pitch_in,
    blades)."""
    m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)(?![\d.])(?:\s*[x×*]\s*(\d+)(?![\d.]))?", s)
    if m:
        return float(m.group(1)), float(m.group(2)), int(m.group(3) or 2)
    m = re.search(r"\b(\d)(\d)(\d{2})\b", s)  # 5146 -> 5.1 x 4.6, 7040 -> 7.0 x 4.0
    if m:
        return float(m.group(1) + "." + m.group(2)), float(m.group(3)[0] + "." + m.group(3)[1]), 3 if s.lower().endswith("3") else 2
    return None


def size_fields(s: str, elsewhere: Sequence[str] = ()) -> dict | None:
    """The propeller fields a text prints (`printed_size`, beside the record's other texts `elsewhere`): diameter_in and pitch_in, and
    blades only when a blade count is written; None when it prints no size ('Ethix P2 Pickle Prop (2CW+2CCW)', a stator code such as
    'XING2 2207')."""
    r = printed_size(s, elsewhere)
    if r is None:
        return None
    out: dict = {"diameter_in": r[0], "pitch_in": r[1]}
    if r[2]:
        out["blades"] = r[2]
    return out


# three dimensions printed as one form, each figure whole, and the unit after it ('36x36x8mm', '25.5 x 25.5 x 5 mm', '4.61 × 1.50 ×
# 1.42in', '45*44*83±1.5mm' up to its tolerance)
# one side of a box after its figure: its unit and a remark in brackets, either order ('41(L)', '36.5mm(L)', '33.0mm (length)', '50mm
# (without SMA connector)'); between two sides a times sign and the next side's axis letter ('L274 * W190 * H100 mm')
_SIDE_END = r"\s*(?:mm|cm)?\s*(?:\([^()]{0,40}\)\s*)?(?:mm|cm)?"
_SIDE_NEXT = r"\s*[x×*]\s*(?:[LWHD]\s*)?"
_DIMS = re.compile(r"(?<![\d.φΦøØ])(?:(?<![A-Za-z])[LWHD]\s*)?(\d+(?:\.\d+)?)" + _SIDE_END + _SIDE_NEXT + r"(\d+(?:\.\d+)?)" + _SIDE_END
                   + _SIDE_NEXT + r"(\d+(?:\.\d+)?)(?![\d.]|\s*[x×*]\s*\d)(?:\s*\([^()]{0,40}\))?"
                   r"(?:\s*" + _TOLERANCE + r"\s*\d+(?:\.\d+)?)?\s*(mm|cm|in(?:ch(?:es)?)?\b|\"|”|″)?", re.I)


def dims_mm(s: str) -> tuple[float, float, float] | None:
    """Length, width and height in mm from the one 'AxBxC' form a value prints in mm or cm, or bare ('36*36*6mm', 'L x W x H: 30 x 30 x
    8mm'), each side with its axis named or a remark beside it ('41(L) x 38(W) x 8.1(H)mm' and '39mm (L) × 39mm (W) × 4.9mm (H)',
    SpeedyBee's; 'L274 * W190 * H100 mm'; '50mm x 50mm (without SMA connector) x 15mm'); a form in inches beside it is the same box
    converted ('117 × 38 × 36mm / 4.61 × 1.50 × 1.42in', CNHL's, is 117 x 38 x 36). None when it prints no such form or two
    ('36x36x8mm / 40x40x10mm', a module's and its baseboard's), and never across a '/', a diameter (φ) or a tolerance: iFlight's
    'φ31*31.9mm/31*16.9mm' (two motors' sizes), '12.5*12.5mm/13.3*13mm' and '52*45.5mm±1' (two figures and a tolerance, no height) read
    nothing."""
    forms = [m for m in _DIMS.finditer(s) if not (m.group(4) or "").lower().startswith(("in", '"', "”", "″"))]
    if len(forms) != 1:
        return None
    per = 10.0 if (forms[0].group(4) or "").lower() == "cm" else 1.0
    a, b, c = (round(float(x) * per, 3) for x in forms[0].groups()[:3])
    return a, b, c


_REMARK = re.compile(r"\([^)]*\)")  # a remark in brackets: 'BMI088 (BMI055 discontinued ...)'
# a remark that changes what the names say, so the statement is not read: a count ('IIM42652 (x2)', '(2x)') or a version
# ('ICM-42688-P*2(Version1), BMI270*2(Version2)' names the sensors of two versions, never of one board)
_COUNT_OR_VERSION = re.compile(r"\bx\s*\d|\d\s*x\b|×|\bv(?:er(?:sion)?)?\.?\s*\d|\brev(?:ision)?\b", re.IGNORECASE)
# one sensor's name: its part number, whole ('ICM-42688-P', 'BMI088', 'MPU-9250', 'SCH16T', 'LSM6DSO'), after its maker's name at most (a
# closed list: 'Bosch BMI088', 'TDK InvenSense ICM-42688P'). Anything else around it makes no name: a count ('3x ICM-45686', 'ICM42688*2',
# 'ICM42688 x 2', 'two ICM42688-P', 'Dual InvenSense ICM-42670-P'), an alternative ('ICM-20649 or BMI088'), a function ('Gyro', 'Mag',
# 'Bosch BMI088 accel')
_SENSOR_MAKER = r"(?:(?:TDK\s+)?InvenSense|TDK|Bosch|STMicroelectronics|ST|Murata|Analog\s+Devices|ADI)"
_SENSOR = re.compile(rf"(?:{_SENSOR_MAKER}\s+)?(?=[a-z0-9-]*\d)[a-z]{{2,}}[a-z0-9]*(?:-[a-z0-9]+)*", re.IGNORECASE)
_PART =r"[a-z]{2,}-?\d{2,}[a-z0-9]*(?:-[a-z0-9]+)*"  # a sensor's part number, whole: 'MS5611', 'BMP280', 'SPL06-001', 'ICP-20100', 'LPS22HB'
_COUNTED_PART = r"(?:\d+\s*[x×]\s*)?" + _PART  # '2x MS5611'
_PARTS = re.compile(_COUNTED_PART + r"(?:\s*(?:[,/+&]|\band\b)\s*" + _COUNTED_PART + r")*")  # 'MS5611', 'MS5611, BMP388', '2x MS5611'


def baro_fact(value: str) -> bool | None:
    """has_baro from a barometer statement, read only from a bare answer, so no remark, negation or condition is ever read as a
    fitted part: True for 'yes', for a value that is nothing but part numbers ('MS5611', 'SPL06-001', '2x MS5611', 'MS5611, BMP388')
    and for 'yes' with nothing but part numbers in brackets ('Yes (MS5611)'); False for 'no' or 'none'; None, the field unread, for
    any other value, whatever part number it names ('DPS310 (not fitted)', 'MS5611 (optional)', 'Optional BMP280', 'Pads for DPS310',
    'Supports external MS5611', 'DPS310 pads unpopulated', 'none (DPS310 pads unpopulated)', 'n/a')."""
    plain = re.sub(r"\s+", " ", value).strip().lower().rstrip(".;,").strip()
    if plain in ("no", "none"):
        return False
    if plain == "yes":
        return True
    answer = re.fullmatch(r"yes ?\((.*)\)", plain)
    if _PARTS.fullmatch(answer.group(1).strip() if answer else plain):
        return True
    return None


def imu_names(value: str) -> list[str]:
    """The sensors an IMU statement names, in order and each as often as it is named ('ICM42688P, ICM42688P' is two sensors), for every
    parser alike. A remark in brackets is no sensor ('BMI088 (BMI055 discontinued ...)' is the BMI088, 'BMI270 (SPI)' the BMI270,
    '(3) ICM20948, ICM20649, ICM20602' three sensors), and the statement then stays in unmapped beside the names (`normalise_record`).
    The statement is read only when every name it gives is one sensor's name (`_SENSOR`: a part number, after its maker's name at most),
    so the list is the page's or nothing: a count ('3x ICM-45686', 'ICM42688*2', 'two ICM42688-P', 'Twin (orthogonal) ICM-42688',
    'IIM42652 (x2)'), a version in a
    remark ('ICM-42688-P*2(Version1), BMI270*2(Version2)'), an alternative ('ICM-20649 or BMI088') or a word that is no sensor ('Gyro',
    'Mag', 'Bosch BMI088 accel') leaves the statement unread, kept in unmapped."""
    if any(_COUNT_OR_VERSION.search(m.group(0)) for m in _REMARK.finditer(value)):
        return []
    names = [re.sub(r"\s+", " ", x).strip() for x in re.split(r"[,/+&]", _REMARK.sub(" ", value))]
    names = [x for x in names if x]
    return names if names and all(_SENSOR.fullmatch(x) for x in names) else []


def normalise_record(raw: dict[str, str], category: str | None = None) -> tuple[dict, dict[str, str]]:
    """Map raw key/value strings to typed schema fields as the page prints them. Returns (fields, unmapped).

    A key the normaliser does not know, and a known key whose value yields no figure as printed, stays in `unmapped` with its text.
    Nothing is worked out here from other figures: a voltage given where a cell count is asked stays raw on every part (`cells_range`), as
    do a figure printed times a count ('4×60A', '2 × 15g') and a weight given for several propellers (`derive_fields` divides it and says
    so). A propeller's size line ('Prop Size: 5x4.3x3') stays raw here too: `derive_fields` reads it beside the manufacturer's title and
    the diameter, pitch and blade lines typed here, and leaves out a field on which they disagree. A page that lists several KV variants
    ('KV: 1855KV / 2755KV', 'KV: 900KV or 1050KV', 'KV Options: 5000KV, 8000KV, 11000KV', `split_kv_variants`) keeps, read as one record,
    its KV lines, its per-KV values and the keys that name a KV ('Battery cells - 5000KV') raw, and types only the values shared by every
    variant; a motor page is one record per variant through `kv_variants` (`KV_VARIANT_CATEGORIES`). A KV line that names several KVs
    and no list names no one KV either and stays raw. A battery's `cells` is one pack's series count ('6S', '4S2P'); a range is a
    family and reads nothing. A propeller's weight is one propeller's (`mass_g_each`); a weight given for one blade, cell or arm
    ('Weight(Single Blade): 27.5g', '10.1 g/blade', '45g (Per Cell)') is no part's mass and stays raw on every part
    (`component_weight`; T-Motor's adapter reads its one-piece propellers' line, DECISIONS.md section 6). The weight lines are read together (`_mass_decision`): the part's mass is its weight as delivered (DECISIONS.md
    section 6), with its own cables where the page states it ('Weight Including Cables: 128g', '29 g (42 g with Wires/Bullets)' is 42
    g), else the weight stated for the part; a weight without them ('Weight Excluding Cables: 97g') or with the packing stays raw, and
    lines or statements that disagree file no mass: none is picked by its place. Every other field's lines are read together too
    (`_merge_lines`): lines that agree give their value, lines that disagree give none and stay raw ('Idle Current（18V）: 1.8A' beside
    'Idle Current（15V）: 2.0A'), a motor's propeller lines the widest range they describe. A motor's no-load
    current takes its test voltage from the same page only (`_pair_io_voltage`): its own key or value, or the page's no-load voltage
    key. A statement a field holds only in part stays in unmapped as well: a barometer's part name
    or any value `baro_fact` does not read (has_baro holds the fact only), and an IMU statement with a remark in brackets. A caller that
    files the fields keeps the unmapped statements beside them, so the record still carries what the field does not hold."""
    typed = one_record_pairs(raw, category)  # on every part: a variant's values never land on another variant's record or on the part's
    held = {k: v for k, v in raw.items() if k not in typed}
    fields: dict = {}
    unmapped: dict[str, str] = {}
    motor = category in (None, "motor")
    io_pair_volts: set[float] = set()  # the voltages the keys or values that gave io_a state
    field_lines: dict[str, list[tuple[str, str, dict]]] = {}  # each field's lines, read together once every line is seen (`_merge_lines`)
    io_volt_keys: dict[str, str] = {}  # the page's no-load voltage keys ("No-load volts: 20V")
    weights: dict[str, list[tuple[str, str]]] = {}  # the weight lines, read together once every line is seen (`_mass_decision`)
    for k, v in typed.items():
        f = canonical_key(k, category)
        if f is None or (f == "io_at_v" and not motor):  # a no-load voltage is a motor figure
            unmapped[k] = v
            continue
        if f == "io_at_v":
            io_volt_keys[k] = v
            continue
        if f in _MASS_FIELDS:
            weights.setdefault(f, []).append((k, v))
            continue
        line: dict = {}
        read = _read_field(f, k, v, category, line)
        if read is not None:
            if not read:
                unmapped[k] = v
            if read or _unread_member(f, k, v):  # a propeller line that prints sizes it does not read still belongs to its group
                field_lines.setdefault(_LINE_GROUP.get(f, f), []).append((k, v, line))
        elif f == "dims":
            d = dims_mm(v)
            if d:
                field_lines.setdefault("dims", []).append((k, v, {"dims": {"l_mm": d[0], "w_mm": d[1], "h_mm": d[2]}}))
            else:
                unmapped[k] = v  # no one 'AxBxC' form ('φ29.08*32.6mm' is a diameter and a height): it stays raw
        elif f in ("mcu",):
            fields[f] = v.strip()
        elif f == "has_baro":
            b = baro_fact(v)
            if b is not None:
                fields["has_baro"] = b
            if b is None or v.strip().lower() not in ("yes", "no", "none"):  # the part name, a remark, or no fact at all
                unmapped[k] = v
        elif f == "imus":
            sensors = imu_names(v)
            if sensors:
                fields["imus"] = sensors
            if not sensors or _REMARK.search(v):
                unmapped[k] = v
        else:
            unmapped[k] = v
    for group, group_lines in field_lines.items():  # a field's lines read together: lines that disagree file none and stay raw
        merged, kept_raw = _merge_lines(group, group_lines)
        fields.update(merged)
        unmapped.update(kept_raw)
    if "io_a" in fields:  # the test voltage travels with the current of the same pair
        io_pair_volts = {x for k, v, _ in field_lines.get("io_a", []) if (x := io_test_voltage(k, v)) is not None}
    for f, lines in weights.items():
        mass, used, _ = _mass_decision(f, lines)
        if mass is not None:
            fields[f] = mass
        unmapped.update({k: v for k, v in lines if k not in used})  # a weight without the cables, beside them, or that disagrees: raw
    unmapped.update(held)
    if motor:
        _pair_io_voltage(fields, unmapped, io_pair_volts, io_volt_keys)
    if category in BOARD_MOUNT_CATEGORIES and "mount_patterns" in fields:
        pats = fields.pop("mount_patterns")
        if len(pats) == 1 and "mount_mm" not in fields:
            fields["mount_mm"] = pats[0]  # a board's one mounting pattern is its mount ('Mount pattern: 30.5x30.5mm')
        else:  # two patterns ('20*20 / 30*30') name no one mount; the lines stay raw
            unmapped.update({k: v for k, v in raw.items() if canonical_key(k, category) == "mount_patterns"})
    return fields, unmapped


# the lines one statement of a field is read from together (`_merge_lines`): a propeller range from a range key and a 'max' key
_LINE_GROUP = {"prop_max_only": "prop_range"}
# fields whose lines join: a motor's propeller range (the widest the lines describe), the mount patterns a part offers
_JOINED = ("prop_range", "mount_patterns", "motor_mount_patterns")
# a propeller's size statements: `derive_fields` compares them with its size lines and title, figure span by figure span
_SIZE_STATEMENTS = ("diameter_in", "pitch_in", "blades")


def _unread_member(f: str, key: str, value: str) -> bool:
    """Whether a line that reads nothing still speaks for its group: a motor's propeller line that prints propeller sizes it cannot
    read whole (T-Motor's MN4112 'Propeller Recommendation: P15 17"/T16*8"'), so the group's other lines state no range alone."""
    return f in ("prop_range", "prop_max_only") and bool(propeller_sizes(value, key_unit(key)))


def _merge_lines(group: str, lines: list[tuple[str, str, dict]]) -> tuple[dict, dict[str, str]]:
    """The fields one field's lines give read together, and the lines that stay raw: one line gives its own; lines that agree give
    their value; lines that disagree give none and every one stays raw (T-Motor's MN505 S page prints two KV tables, 'Idle
    Current（18V）: 1.8A' and 'Idle Current（15V）: 2.0A': no no-load current), never the last one read. A motor's propeller lines join
    into the widest range they describe: a line that states only a bound ('Up to 30.5"') leaves the range no smallest size, whatever
    size another line recommends (KDE's 'KDE Direct 27.5" x 8.9'), and a line that prints sizes it cannot read whole leaves no range
    at all, every line raw (T-Motor's MN4112: 'Propeller Recommendation: P15 17"/T16*8"' beside 'Propeller: T16*8"', which alone would
    file 16 in for a motor whose tables run 15 to 17 in). Mount patterns join into every pattern stated; a propeller's size statements
    keep the last (`derive_fields` compares them)."""
    if (len(lines) == 1 and lines[0][2]) or group in _SIZE_STATEMENTS:
        return {k: x for _, _, d in lines for k, x in d.items()}, {}
    if group == "prop_range":
        if not all(d for _, _, d in lines):
            return {}, {k: v for k, v, _ in lines}  # a line prints sizes the reader cannot read: the others state no range alone
        low = {"prop_min_in": min(d["prop_min_in"] for _, _, d in lines)} if all("prop_min_in" in d for _, _, d in lines) else {}
        return {**low, "prop_max_in": max(d["prop_max_in"] for _, _, d in lines)}, {}
    if group in _JOINED:
        pats = list(dict.fromkeys(p for _, _, d in lines for p in d.get(group, [])))
        screws = {d["mount_screw"] for _, _, d in lines if "mount_screw" in d}
        return {**({group: pats} if pats else {}), **({"mount_screw": screws.pop()} if len(screws) == 1 else {})}, {}
    if all(d == lines[0][2] for _, _, d in lines):
        return dict(lines[0][2]), {}
    return {}, {k: v for k, v, _ in lines}


# an unsigned figure as `number` reads it (CAT-036): digits grouped by thousands whole ('2,485', '1,350'), else a decimal comma or point
_FIGURE = rf"(?:{_GROUPED.removeprefix('-?')}|\d+(?:[.,]\d+)?)"
# a figure that starts no other's tail, and its unit: the word after it unless that word is no unit ('142.7 with 30cm SR wires' prints
# its weight bare)
_NO_UNIT = r"(?:with|without|incl|including|included|excl|excluding|approx|approximately|and|or|when|plus|not)\b"
_FIGURE_UNIT = re.compile(rf"(?<!\d)(?<!\d[.,])(?>({_FIGURE}))\s*(?!{_NO_UNIT})([^\W\d_]*)", re.I)
_TIMES = re.compile(r"\s*[x×*]\s*\d", re.I)  # after a figure: it counts what follows ('4×60A', '2 * 15g', '4x 60A')
# figures grouped by thousands with spaces ('1 350', '12 000', '1 000 000'): a leading group of one to three digits, then groups of
# three; figures set apart by a space are two figures ('KV16000 19000', '2300 2750'), never one
_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u2009]\d{3})+(?!\d)")


def _join_thousands(s: str) -> str:
    """`s` with the spaces inside each figure grouped by thousands taken out ('1 350g' -> '1350g'); every other space stays."""
    return _THOUSANDS.sub(lambda m: re.sub(r"[ \u00a0\u2009]", "", m.group()), s)
_GRAMS_PER = {"": 1.0, "kilogram": 1000.0, "kilograms": 1000.0, "kg": 1000.0, "gram": 1.0, "grams": 1.0, "gr": 1.0, "g": 1.0,
              "pound": 453.592, "pounds": 453.592, "lb": 453.592, "lbs": 453.592, "ounce": 28.3495, "ounces": 28.3495, "oz": 28.3495}
# each weight unit's name in a mass's note ('' is a bare figure in grams, the field's own unit)
_WEIGHT_UNIT_NAMES = {"": "g", "gram": "g", "grams": "g", "gr": "g", "g": "g", "kilogram": "kg", "kilograms": "kg", "kg": "kg", "pound": "lb",
                      "pounds": "lb", "lb": "lb", "lbs": "lb", "ounce": "oz", "ounces": "oz", "oz": "oz"}
_MAH_PER = {"": 1.0, "mah": 1.0, "ah": 1000.0}
_AMPS = {"": 1.0, "a": 1.0, "amp": 1.0, "amps": 1.0, "ampere": 1.0, "amperes": 1.0, "ma": 0.001}
_WATTS = {"": 1.0, "w": 1.0, "watt": 1.0, "watts": 1.0, "kw": 1000.0, "kilowatt": 1000.0, "kilowatts": 1000.0}
_PIECES = re.compile(r"(?<![\d.])(\d+)\s*(?:pcs|pc|pieces|props|propellers)\b", re.I)
_PAIR = re.compile(r"(?:\bper\s+|/\s*|\ba\s+)pair\b", re.I)
# one piece's weight as a line states it: '4.5g/pc', '2.4g each', '3.8g (single)', 'Weight per prop'
_PER_PIECE = re.compile(r"/\s*(?:pc|pcs|piece|prop|propeller)s?\b|\b(?:each|single)\b(?![\s-]*(?:blade|cell|arm))"
                        r"|\bper\s+(?:pc|pcs|piece|prop|propeller)s?\b", re.I)
_MASS_PER_PIECE = re.compile(rf"(?<!\d)(?<!\d[.,])({_FIGURE})\s*([^\W\d_]*)\s*(?:\(\s*)?(?:{_PER_PIECE.pattern})", re.I)
# the unit a key prints in brackets, ASCII or full-width ('Diameter (mm)', 'Weight(g)', 'Internal Resistance（mΩ）')
_KEY_UNIT = re.compile(r"[(（]\s*([^\W\d_]+)\s*[)）]")
_PER_BLADE = re.compile(r"single[\s-]*blade|(?<![a-z])(?:per|each|one)[\s-]+blade\b|/\s*blade\b", re.I)  # 'Weight(Single Blade)', '10.1 g/blade'
_PER_COMPONENT = re.compile(r"single[\s-]*(?:blade|cell)\b|(?<![a-z])(?:per|each|one)[\s-]+(?:blade|cell|arm)\b|/\s*(?:blade|cell|arm)\b", re.I)
_BLADE = re.compile(r"blade", re.I)
_LENGTH = re.compile(rf"({_FIGURE})\s*(\"|”|″|inch(?:es)?\b|in\b|mm\b|cm\b)?", re.I)


def key_unit(key: str) -> str:
    """The unit a key prints in brackets, lower-cased: 'Diameter (mm)' -> 'mm', 'Weight(g)' -> 'g', 'Internal Resistance（mΩ）' -> 'mω';
    '' when it prints none ('Weight (with wire)', 'Max current(180s)' and 'Weight(4pcs)' hold no lone unit word). A reader takes it as the
    value's unit when the value prints none and it is one of the field's units."""
    m = _KEY_UNIT.search(key)
    return m.group(1).lower() if m else ""


_TOLERANCE_BEFORE = re.compile(_TOLERANCE + r"\s*$")  # before a figure: the figure is a tolerance ('52±2g', '120 g ± 1 g')
# after a figure: its tolerance and the unit printed after the tolerance, which is the figure's ('242±5g')
_TOLERANCE_UNIT = re.compile(r"\s*" + _TOLERANCE + r"\s*\d+(?:[.,]\d+)?\s*([^\W\d_]+)")
# after a figure: a range's other end and its unit ('12A - 15A', '1g to 2.5g', '23.5–24g')
_RANGE_AFTER = re.compile(r"\s*(?:-|–|—|~|～|\bto\b)\s*\d+(?:[.,]\d+)?\s*([^\W\d_]*)", re.I)
Statement = tuple[float, Fraction, Fraction]  # a figure in the field's unit and the span its printing stands for, [lo, hi)
_ALTERNATIVE = re.compile(r"\W*\bor\b\W*", re.I)  # between two figures: one or the other


class _Match(NamedTuple):
    """One statement as `_statement_matches` reads it: its value and span in the field's unit, where it stands in the text, and the
    figure and unit it is printed in ('1.35', 'kg')."""

    value: float
    lo: Fraction
    hi: Fraction
    start: int
    end: int
    figure: str
    unit: str


def _statement_matches(t: str, units: dict[str, float], unit: str = "", why: list[str] | None = None) -> list[_Match]:
    """`_statements` with where each figure and its unit stand in `t` (start, end) and how it is printed, `t` already without digit
    gaps; `why`, when given, receives 'range' for a value refused because it prints the quantity as a range."""
    out: list[_Match] = []
    for m in _FIGURE_UNIT.finditer(t):
        printed = m.group(2).lower()
        if printed.endswith("x") and t[m.end():m.end() + 1].isdigit():
            printed = printed[:-1]  # '50Ax4': each of four channels takes 50 A
        tolerance = _TOLERANCE_UNIT.match(t, m.end(1)) if not printed else None
        if tolerance:
            printed = tolerance.group(1).lower()  # '242±5g': the unit printed after the tolerance is the figure's
        if _TOLERANCE_BEFORE.search(t, 0, m.start()):
            continue  # the tolerance itself
        after_unit = _RANGE_AFTER.match(t, m.end()) if printed else None
        if after_unit and after_unit.group(1) and after_unit.group(1).lower() not in units:
            after_unit = None  # '32g - 4pcs', '1300 mAh - 4 pcs': the figure after the dash counts pieces, no other end of the range
        far = _RANGE_AFTER.match(t, m.end(1)) or after_unit
        if not out:
            u = unit if not printed and unit in units else printed
            if u not in units or _TIMES.match(t, m.end(1)) or far:
                if far and (far.group(1).lower() in units if far.group(1) else u in units) and why is not None:
                    why.append("range")  # a range of the quantity: its other end's unit, else the first figure's, is one of its units
                return []  # another unit, a count times a figure, or a range ('12A - 15A', '1g to 2.5g'): no one value
        elif far and ((printed and printed in units) or (far.group(1) and far.group(1).lower() in units)):
            if why is not None:
                why.append("range")
            return []  # a later range of the quantity ('3g, 42-44 g', '3g, 42g-44'): no one value
        elif printed in units and printed and not _TIMES.match(t, m.end(1)):
            u = printed
        else:
            continue
        if out and _ALTERNATIVE.fullmatch(t, out[-1][4], m.start()):
            return []  # alternatives ('Shaft Diameter: 0.8mm or 1mm', two shafts) state no one value
        fig = m.group(1)
        if m.start() and t[m.start() - 1] == "." and re.fullmatch(r"\d+", fig):
            fig = "0." + fig  # a figure printed from its point: '5.3g (.19 oz)'
        factor = Fraction(str(units[u]))
        lo, hi = printed_span(fig)
        out.append(_Match(round(_figure(fig) * units[u], 6), lo * factor, hi * factor, m.start(), m.end(), fig, u))
    return out


def _statements(s: str, units: dict[str, float], unit: str = "") -> list[Statement]:
    """Every statement of one quantity a value prints, as (value, lo, hi) in the field's unit, the span half the last printed digit
    either side (`printed_span`): the first figure, in one of the field's units (a bare one in the key's `unit` when it is one of them,
    else in the field's own; words before it do not count, 'Approx. 531g'), none when it is in another unit ('25mW', '6S 2200mAh') or
    counts what follows ('4×60A', '2 × 15g'); then each later figure printed with one of the field's units ('6.0Ah (6,000mAh) / 133Wh'
    -> 6.0 Ah and 6,000 mAh; the 133 Wh is an energy, no charge), its unit printed before it or after its tolerance ('240±5g /
    242±5g', two weights). A tolerance ('52±2g', '52+-2g') and a bare later figure state nothing of their own. A value that prints the
    quantity as a range ('12A - 15A', '1g to 2.5g depending on configuration', 'Approx. 23.5–24g', '3g, 42-44 g') or offers figures as
    alternatives ('0.8mm or 1mm') states none: no figure is picked."""
    return [x[:3] for x in _statement_matches(_join_thousands(s), units, unit)]


def prints_range(s: str, units: dict[str, float], unit: str = "") -> bool:
    """Whether a value prints its quantity as a range, so it states no one value ('1g to 2.5g depending on configuration', '12A -
    15A')."""
    why: list[str] = []
    _statement_matches(_join_thousands(s), units, unit, why)
    return bool(why)


def _agree(statements: Sequence[Statement]) -> bool:
    """Whether statements of one quantity agree: their printed spans share a value (`printed_span`, exact fractions)."""
    return bool(statements) and max(lo for _, lo, _ in statements) < min(hi for _, _, hi in statements)


def one_quantity(s: str, units: dict[str, float], unit: str = "") -> float | None:
    """The one figure of a quantity a value states, in the field's unit (`units`; a bare figure in the key's `unit` when it is one of
    them, else in the field's own): '35.08A' -> 35.08, '250 mA' -> 0.25, '2,485 W (180 s)' -> 2485, '0.6A/22.2V' -> 0.6 (the volts are
    no current), '50Ax4' -> 50 (each channel's). A value that states two figures of the quantity that disagree names none: iFlight's
    Defender 16 page prints two motors' '6.87A/10.58A', '53.2W/121.6W' and '269mΩ/164.7mΩ'; nor does a range ('Peak Current: 12A -
    15A', TBS's Podracer 1505), a count times a figure ('4×60A') or a figure in another unit ('25mW')."""
    st = _statements(s, units, unit)
    return st[0][0] if st and _agree(st) else None


# the longest window a burst rating is stated over: an ESC's or a pack's 10 s figure. A current rated over a longer window is a
# sustained rating ('Peak Current(180s)', a motor's), never a burst; one rated over the window or less is a burst, never a sustained one
BURST_WINDOW_S = 10.0
_CURRENT_FIELDS = ("max_current_a", "cont_current_a", "burst_current_a")
_BURST_PARTS = (None, "esc", "stack", "powertrain")  # the parts whose records hold an ESC's burst current (a stack's and a powertrain's flat)
_MOTOR_PARTS = ("motor", "powertrain")  # the parts whose records hold a motor's rated maximum current
# a window a key prints in brackets ('Peak Current(180s)', 'Peak Current（180s）'), and one a value prints after a figure ('20 A (180
# s)', '70A x 4, 60 seconds', '220A (3s/good cooling space)'); a time in seconds is a lower-case 's', so a capital 'S' is a cell count
# ('Max Current (6S)', '7A (5S)'), as the GitBook reader reads a key's bracket
_KEY_WINDOW = re.compile(r"[(（]\s*(\d+(?:\.\d+)?)\s*(?:s(?![A-Za-z])|(?i:sec|secs|seconds?)\b)\s*[)）]")
_VALUE_WINDOW = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:(s)(?![A-Za-z])|((?i:sec|secs|seconds?))\b|((?i:min|mins|minutes?))\b)")
_CLAUSE_END = re.compile(r"/|;|\||,(?!\d)")  # where one statement of a current line ends: '80A continuous / 520A peak.'
_CONTINUOUS = re.compile(r"\bcont(?:inuous|inual|\.)?(?![a-z])|\brated\b|\bconstant\b", re.I)
_PEAK = re.compile(r"\bpeak\b|\bburst\b|\binstant(?:aneous)?\b", re.I)
_PER_CHANNEL = re.compile(r"\bper\s+(?:channel|ch|esc)\b|\beach\b|/\s*(?:channel|ch)\b|[x×*]\s*\d+\b", re.I)  # '55A (per channel)', '70A x 4'
_TOTAL = re.compile(r"\b\d\s*-?\s*in\s*-?\s*1\b|\btotal\b", re.I)  # '220A (4-in-1)'


def key_window(key: str) -> float | None:
    """The window in seconds a key's brackets rate its figure over ('Peak Current(180s)' -> 180), else None: a capital 'S' counts cells
    ('Max Current (6S)', T-Motor's 'Peak Current(10S)' read under its key's own field)."""
    m = _KEY_WINDOW.search(key)
    return float(m.group(1)) if m else None


def _value_window(text: str) -> float | None:
    m = _VALUE_WINDOW.search(text)
    return None if m is None else float(m.group(1)) * (60.0 if m.group(4) else 1.0)


def current_field(field: str | None, key: str, category: str | None) -> str | None:
    """The current field a key names once its window is read: a window of `BURST_WINDOW_S` or less names the burst current, on a part
    whose record holds one (an ESC's, a stack's, a powertrain's), else none; a longer window never names the burst: a powertrain's or a
    motor's 'Peak Current(180s)' is the motor's rated maximum current, and on any other part the key names none. Any other key, and a
    key that prints no window, names the field it names."""
    w = key_window(key) if field in _CURRENT_FIELDS else None
    if w is None:
        return field
    if w <= BURST_WINDOW_S:
        return "burst_current_a" if category in _BURST_PARTS else None
    if field != "burst_current_a":
        return field
    return "max_current_a" if category in _MOTOR_PARTS else None


def current_a(value: str, field: str, unit: str = "", window: float | None = None) -> float | None:
    """The one current a value states for `field`, in amps: each statement is a figure in amps with the words beside it up to the next
    statement ('80A continuous / 520A peak.', '200A, 600 seconds, 580A 10 seconds'), rated over the window it prints or the key's
    `window`. A burst current is a statement rated over `BURST_WINDOW_S` or less, or over no window, and never one called continuous;
    a continuous or maximum current never one rated over the burst window or less, and a continuous one never one called peak or
    burst; of several rated over windows, the longest window's ('Rated current: 70A, 60 seconds, 90A 40 seconds' is 70 A). A
    per-channel statement stands beside a total ('55A (per channel) / 220A (4-in-1)' is 55 A, `ESC.cont_current_a` being each
    channel's). The statements left must agree (`one_quantity`): two that disagree, two variants' ('140A version: 140A 80A version:
    80A') or a range ('12A - 15A') state none."""
    t = _join_thousands(value)
    st = _statement_matches(t, _AMPS, unit)
    if not st:
        return None
    seps = [m.start() for m in _CLAUSE_END.finditer(t)]
    starts = [max([0] + [p + 1 for p in seps if p < x.start]) for x in st]  # where the clause each figure stands in begins
    rows = []
    for i, x in enumerate(st):
        # the figure's clause and every clause after it up to the next figure's ('200A, 600 seconds,'), else up to that figure
        stop = len(t) if i + 1 == len(st) else starts[i + 1] if starts[i + 1] > starts[i] else st[i + 1].start
        text = t[starts[i]:stop]
        w = _value_window(text)
        rows.append(((x.value, x.lo, x.hi), window if w is None else w, text))

    def kept(w: float | None, text: str) -> bool:
        if field == "burst_current_a":
            return (w is None or w <= BURST_WINDOW_S) and not _CONTINUOUS.search(text)
        return (w is None or w > BURST_WINDOW_S) and not (field == "cont_current_a" and _PEAK.search(text))

    rows = [r for r in rows if kept(r[1], r[2])]
    if any(_PER_CHANNEL.search(r[2]) for r in rows):
        rows = [r for r in rows if not _TOTAL.search(r[2])]
    windows = [r[1] for r in rows if r[1] is not None]
    if field != "burst_current_a" and windows:
        rows = [r for r in rows if r[1] == max(windows)]
    statements = [r[0] for r in rows]
    return statements[0][0] if statements and _agree(statements) else None


# a weight stated with the part's cables, wires, leads or connectors: 'Weight (Incl. Cable)', '175 g with Wires/Bullets', '209g including
# wires and connector', 'Weight(included wire)', '86g(3.03oz when all the connect wires included)'
_WITH_LEADS = re.compile(r"\b(?:with|incl(?:uding|uded)?\.?|included)\s*(?:[\w/-]+\s+){0,3}?(?:silicone\s+)?(?:cabl|wire|lead|connector|plug|bullet)"
                         r"|\b(?:cables?|wires?|leads?|connectors?|plugs?)\s+included\b", re.I)
_PACKED = re.compile(r"\bG\.\s?W\b\.?|\bgross\s+weight\b|\bpackag(?:e|ing)\b|\bshipping\s+weight\b", re.I)  # '41g(G.W)': with the packing
_LABEL_END = re.compile(r"[:：]")


@dataclass
class MassGroup:
    """Statements of one mass a weight value prints together ('16g(0.56oz)'), and what they weigh: 'with' the part's cables, 'without'
    them, 'packed' (a gross weight), or 'plain' (the line does not say)."""

    statements: list[Statement]
    kind: str
    printed: list[str]  # each statement as the page printed it, its figure and unit ('29.0 g', '1.35 kg', '0.13 oz')
    words: str = ""  # the words around the statements that say what they weigh


# a key that weighs one propeller: on a combo's page ('Weight (Single Propeller)', T-Motor's Air Gear sets) a component's weight
_ONE_PROPELLER = re.compile(r"(?:single|per|each|one)[\s-]+prop(?:eller)?s?\b|/\s*prop(?:eller)?\b", re.I)


def _label_cut(between: str) -> int:
    """Where the label of the next figure starts in the text between two figures ('... Including Anti-Vibration Board: '), or the
    text's end when it holds none: a label ends in a colon and starts after the last mark before it."""
    ends = list(_LABEL_END.finditer(between))
    if not ends:
        return len(between)
    marks = [between.rfind(c, 0, ends[-1].start()) for c in ",;/(（"]
    return max(marks) + 1 if max(marks) >= 0 else 0


def _mass_groups(s: str, unit: str = "", key_with: bool = False) -> list[MassGroup]:
    """The masses a weight value prints (`_statements` in grams), the statements that agree and stand together one group, each with
    the words around it: its label ('Excluding Anti-Vibration Board: 177 g') and the text after it up to the next group's label. A group
    those words say weighs the part with its cables, wires, leads or connectors is 'with' ('175 g with Wires/Bullets'; every group under
    a key that says so, 'Weight (Incl. Cable)'), without them 'without' ('72 g without silicone wire', '(W/O Silicone Wire)'), with its
    packing 'packed' ('41g(G.W)')."""
    t = _join_thousands(s)
    runs: list[list] = []  # [statements, start, end, printed in grams, statements as printed]
    for x in _statement_matches(t, _GRAMS_PER, unit):
        grams_first = _WEIGHT_UNIT_NAMES.get(x.unit) == "g"  # '0.69lb / 315g' files 315, as printed
        printed = _as_printed(x)
        if runs and _agree(runs[-1][0] + [(x.value, x.lo, x.hi)]):
            if grams_first and not runs[-1][3]:
                runs[-1][0].insert(0, (x.value, x.lo, x.hi))  # the statement printed in grams leads its group
                runs[-1][4].insert(0, printed)
            else:
                runs[-1][0].append((x.value, x.lo, x.hi))
                runs[-1][4].append(printed)
            runs[-1][2] = x.end
            runs[-1][3] = runs[-1][3] or grams_first
        else:
            runs.append([[(x.value, x.lo, x.hi)], x.start, x.end, grams_first, [printed]])
    out = []
    for i, (sts, start, end, _, as_printed) in enumerate(runs):
        before = t[runs[i - 1][2]:start] if i else t[:start]
        label = before[_label_cut(before):] if _LABEL_END.search(before) else ""
        after = t[end:runs[i + 1][1]] if i + 1 < len(runs) else t[end:]
        if i + 1 < len(runs):
            after = after[:_label_cut(after)]
        words = f"{label} {after}"
        kind = ("without" if _WITHOUT_LEADS.search(words) else "packed" if _PACKED.search(words)
                else "with" if key_with or _WITH_LEADS.search(words) else "plain")
        out.append(MassGroup(sts, kind, as_printed, words))
    return out


# the end of a mass's provenance note that lists every weight the page states for the part, with and without its cables, never a packed
# gross weight, each in grams with the decimals the page printed (DECISIONS.md section 6): a calculator's mass equal to one of them at
# that precision is no conflict (`validate.cross_source_conflicts` reads them through `page_weights`)
PAGE_WEIGHTS = "weights the page states: "
_PAGE_WEIGHTS = re.compile(re.escape(PAGE_WEIGHTS) + r"((?:\d+(?:[.,]\d+)*\s*(?:g|kg|lb|oz)(?:,\s*)?)+)")
_PAGE_WEIGHT = re.compile(r"(\d+(?:[.,]\d+)*)\s*(g|kg|lb|oz)\b")


def page_weights(note: str | None) -> list[tuple[str, str]]:
    """Every weight a mass's provenance note says the page states for the part, as the note prints it: its figure with the page's
    printed precision and its unit ('...; weights the page states: 29 g, 42.0 g, 1.35 kg' -> [('29', 'g'), ('42.0', 'g'), ('1.35',
    'kg')]; `weight_span` reads each); [] for a note that lists none, or no note."""
    m = _PAGE_WEIGHTS.search(note or "")
    return _PAGE_WEIGHT.findall(m.group(1)) if m else []


def weight_span(figure: str, unit: str = "g") -> tuple[Fraction, Fraction]:
    """The grams a weight printed as `figure` in `unit` stands for, [lo, hi): half its last printed digit either side, in the unit it
    is printed in ('1.35' kg -> [1345, 1355) g, '29' g -> [28.5, 29.5) g)."""
    lo, hi = printed_span(figure)
    factor = Fraction(str(_GRAMS_PER[unit]))
    return lo * factor, hi * factor


def plain_figure(x: float) -> str:
    """A figure written out plainly with the digits it holds, never in exponent form (64.0 -> '64', 29.04 -> '29.04', 1250000.0 ->
    '1250000'): a calculator's figure as it shows it, for its printed span."""
    return format(Decimal(repr(float(x))).normalize(), "f")


def _printed_weight(g: MassGroup) -> str:
    """A group's first weight as the page printed it, its figure and unit ('29.0 g', '1.35 kg', '0.13 oz')."""
    return g.printed[0]


def _as_printed(x: _Match) -> str:
    """A weight statement as the page printed it: its figure, with the digits printed, and its unit's name ('29.0 g', '1.35 kg')."""
    return f"{x.figure} {_WEIGHT_UNIT_NAMES.get(x.unit, x.unit)}"


def _mass_choice(groups: Sequence[MassGroup]) -> tuple[float | None, str]:
    """The part's mass from the groups of every weight statement about it, and the kind of group it was read from (DECISIONS.md
    section 6: a part's mass is its weight as delivered): its weight with its own cables, leads and connectors where the page states it
    ('with': 'Weight Including Cables: 128g', KDE's '42 g with Wires/Bullets'), else the weight stated for the part ('plain'); never a
    weight without the cables or with the packing. None when the groups it is read from disagree: no figure is picked by its place on
    the page."""
    kind = "with" if any(g.kind == "with" for g in groups) else "plain"
    st = [s for g in groups if g.kind == kind for s in g.statements]
    return (round(st[0][0], 3) if _agree(st) else None), kind


def grams(s: str, unit: str = "") -> float | None:
    """The part's mass a value states, in grams: '503.9grams' -> 503.9, '2.95 kg' -> 2950, '10.5±0.5g' -> 10.5; a figure without a unit
    is in the key's unit (`unit`), else grams, the unit the boundary takes masses in; pounds, ounces and kilograms are converted ('0.69lb'
    -> 312.978). A mass stated twice is read when the statements agree ('315g / 0.69lb' -> 315, '16g(0.56oz)' -> 16). The part's
    mass is its weight as delivered: its weight with its own cables where the value states it ('29 g (42 g with Wires/Bullets)', KDE's,
    -> 42; '43g with cable, 18g without' -> 43), else the weight it states for the part; a weight without them or with the packing
    never is ('72 g without silicone wire' and '41g(G.W)' read nothing; '3g (N.W.), 41g(G.W)' -> 3); and masses that
    disagree name none ('13.81g, 19g incl. brackets', '3.7g (Regular) / 5g (Long)', '38g (1.31oz)'): no figure is picked by its place
    (`_mass_groups`, `_mass_choice`). A figure in a unit that is no mass ('6S 2200mAh') and a count times a mass ('2 x 15g', '2 × 15g')
    read nothing."""
    return _mass_choice(_mass_groups(s, unit))[0]


def capacity_mah(s: str, unit: str = "") -> float | None:
    """A pack's charge in mAh, read in its printed unit: '2200mAh' as stated, '10Ah' -> 10000, Lumenier's '6.0Ah (6,000mAh) / 133Wh' ->
    6000 (the two statements agree; an energy in Wh is never a charge); a figure without a unit is in the key's unit, else mAh. Two
    charges that disagree ('2200mAh / 2600mAh') name none, and a figure in another unit first ('48.84Wh', '6S 2200mAh') reads nothing."""
    st = _statements(s, _MAH_PER, unit)
    return st[0][0] if _agree(st) else None


_OHMS = {"mω": 0.001, "mohm": 0.001, "mohms": 0.001, "milliohm": 0.001, "milliohms": 0.001, "ω": 1.0, "ohm": 1.0, "ohms": 1.0}


def resistance_ohms(s: str, unit: str = "") -> float | None:
    """A winding resistance in ohms, in the unit the value prints: '50mΩ' and '18m Ω' -> 0.05 and 0.018, '140±10m Ω' and '140mΩ±10mΩ'
    -> 0.14 (a tolerance is no statement, and a figure printed bare before it takes the unit printed after it), '0.202 Ω' -> 0.202,
    '14.4Ω' -> 14.4 (a gimbal motor's winding: a figure printed in ohms is never taken for milliohms); a figure printed bare takes the
    key's unit ('Internal Resistance（mΩ）: 645' -> 0.645). A figure with no unit in the value or the key reads nothing, as mΩ and Ω
    differ a thousandfold, and nor does one in another unit ('116mQ'), two that disagree ('269mΩ/164.7mΩ', two motors) or a range
    ('87-90mΩ') (`one_quantity`)."""
    t = re.sub(r"(?<=\d)\s*m\s+(?=[Ωω])", "m", s)  # '18m Ω' -> '18mΩ'
    return None if (x := one_quantity(t, _OHMS, unit)) is None else round(x, 9)


def weight_pieces(key: str, value: str = "") -> int | None:
    """How many pieces a weight line gives its weight for, as its key or its value states it: 'Weight(4pcs): 15.2g' and '15.2g (4pcs)'
    -> 4, 'Weight (per pair): 7.6g' and '7.6g per pair' -> 2; None for one piece or none stated, and for a line that also states one
    piece's weight ('4.5g/pc (2 pcs)', '2.4g each (4 props)', '3.8g (single), 15.2g (4pcs)'): that weight is one propeller's, never
    divided (`piece_grams`)."""
    s = f"{key} {value}"
    if _PER_PIECE.search(s):
        return None
    if _PAIR.search(s):
        return 2
    m = _PIECES.search(s)
    return int(m.group(1)) if m and int(m.group(1)) > 1 else None


def _piece_matches(key: str, value: str) -> list[_Match] | None:
    """One piece's weight as a line states it, as `_statement_matches` reads it: the masses the value states under a key that weighs one
    piece ('Weight per prop: 3.8g'), else the mass the value's per-piece words follow ('4.5g/pc (2 pcs)'). None when the line states no
    piece's weight, or states it in a unit that is no mass."""
    t = _join_thousands(value)
    if _PER_PIECE.search(key):
        return _statement_matches(t, _GRAMS_PER, key_unit(key))
    m = _MASS_PER_PIECE.search(t)
    u = (m.group(2).lower() or key_unit(key) or "") if m else None
    if m is None or u not in _GRAMS_PER:
        return None
    lo, hi = printed_span(m.group(1))
    factor = Fraction(str(_GRAMS_PER[u]))
    return [_Match(round(_figure(m.group(1)) * _GRAMS_PER[u], 6), lo * factor, hi * factor, m.start(1), m.end(1), m.group(1), u)]


def piece_grams(key: str, value: str) -> float | None:
    """One piece's weight in grams when the line states it as such: a key that weighs one piece ('Weight per prop: 3.8g', 'Weight (each)')
    gives the value's mass (`grams`); a value gives the mass the per-piece words follow ('4.5g/pc (2 pcs)' -> 4.5, '2.4g each (4 props)' ->
    2.4, '3.8g (single), 15.2g (4pcs)' -> 3.8). None when the line states no piece's weight."""
    st = _piece_matches(key, value)
    return round(st[0].value, 3) if st and _agree([x[:3] for x in st]) else None


def _line_mass_groups(field: str, key: str, value: str) -> list[MassGroup]:
    """The groups of mass statements a weight line makes about the part (`_mass_groups`): none for a blade's, a cell's or an arm's
    weight (`component_weight`), nor, on a part that is no propeller, for one propeller's ('Weight (Single Propeller): 3.36g' on
    T-Motor's Air Gear sets); every group 'without' under a key that weighs the part without its cables ('Weight Excluding Cables',
    which `canonical_key` maps to no field); on a propeller (`mass_g_each`), one piece's weight as the line states it
    (`_piece_matches`), and none for a weight of several pieces (`derive_fields` divides it and says so)."""
    if component_weight(key, value) or (field == "mass_g" and _ONE_PROPELLER.search(key)):
        return []  # a blade's, a cell's or an arm's weight; on any other part, one propeller's ('Weight (Single Propeller): 3.36g')
    if field == "mass_g_each":
        one = _piece_matches(key, value)
        if one:
            return [MassGroup([x[:3] for x in one], "plain", [_as_printed(x) for x in one])]
        if weight_pieces(key, value):
            return []
    groups = _mass_groups(value, key_unit(key), key_with=bool(_WITH_LEADS.search(key)))
    if _WITHOUT_LEADS.search(key):
        return [MassGroup(g.statements, "without", g.printed, g.words) for g in groups]
    return groups


def _mass_decision(field: str, lines: Sequence[tuple[str, str]]) -> tuple[float | None, set[str], str]:
    """The part's mass from every weight line of a record that names `field` (`_mass_choice` over their groups, `_line_mass_groups`),
    the keys it was read from and the kind of statement it is ('plain', or 'with' its cables). Two lines are compared as two statements
    are: a weight without the cables never counts ('Weight Including Cables: 128g' beside 'Weight Excluding Cables: 97g' is 128 g), and
    lines that disagree give none (TBS's Lucid stack: 'Weight: 4.51g', its flight controller, beside 'Weight: 13.81g, 19g incl.
    brackets', its ESC)."""
    groups = [(k, g) for k, v in lines for g in _line_mass_groups(field, k, v)]
    value, kind = _mass_choice([g for _, g in groups])
    return value, ({k for k, g in groups if g.kind == kind} if value is not None else set()), kind


def component_weight(key: str, value: str) -> bool:
    """Whether a weight line weighs one component of a part rather than the part: its key names a blade ('Weight(Single Blade): 27.5g',
    T-Motor's store), or its key or value gives the figure for one blade, cell or arm ('Weight: 10.1 g/blade (design is FEA optimized
    ...)', KDE Direct; 'Weight: 45g (Per Cell)' beside a pack's 'WEIGHT: 205g', Lumenier's NAV packs; 'Weight/arm: 113G', Tarot). A
    propeller has two or more blades, a pack its cells, a frame its arms, so the line is no part's mass; nothing multiplies it by a
    count either, since a propeller's hub or adapter is no blade and T-Motor prints 'Single Blade' on one-piece propellers too. This
    reader files no mass from such a line on any part; the one maker whose label is settled by its own page reads it in its adapter
    (T-Motor's one-piece propellers, `tmotor.propeller_figures`, DECISIONS.md section 6). A weight per piece or per pack ('16.8g/pc',
    'Approx. 275g each pack') weighs the part and reads."""
    return bool(_BLADE.search(key) or _PER_COMPONENT.search(key) or _PER_COMPONENT.search(value))


_UNITS_PER_INCH = {"mm": Fraction(254, 10), "cm": Fraction(254, 100)}  # every other unit `_LENGTH` reads is an inch, as `inches_of` reads it
_LENGTH_UNITS = {"mm", "cm", "in", "inch", "inches"}  # the key units a length is read in ('Diameter (mm): 127')


def _length_unit(m: re.Match[str], unit: str) -> str:
    """The unit a length figure is printed in: its own, else the key's when that is a length unit, else '' (inches)."""
    printed = (m.group(2) or "").lower()
    return printed or (unit if unit in _LENGTH_UNITS else "")


def inches_of(s: str, unit: str = "") -> float | None:
    """A propeller length in inches: '5.1 inch', '1.8inch', '5.1"' as stated; '130mm' -> 5.12, '1,270mm' -> 50 (a comma before three
    digits groups thousands, as `number` reads it). A figure without a unit is in the key's unit (`unit`: 'Diameter (mm): 127' is 5.0
    in), else inches, the unit propeller sizes are published in."""
    m = _LENGTH.search(s)
    if not m:
        return None
    v = _figure(m.group(1))
    u = _length_unit(m, unit)
    return round(v / 25.4, 2) if u == "mm" else round(v / 2.54, 2) if u == "cm" else v


def inches_span(s: str, unit: str = "") -> tuple[Fraction, Fraction] | None:
    """The inches the length `inches_of` reads from a value stands for, as printed (`printed_span`): '11 inch' -> [10.5, 11.5), '7.5mm'
    -> [0.2933, 0.2972), '17inch(432mm)' -> [16.5, 17.5) (the first figure, the one `inches_of` reads); a bare figure in the key's unit
    ('127' under 'Diameter (mm)' -> [126.5, 127.5) mm). None where it reads none."""
    m = _LENGTH.search(s)
    if not m:
        return None
    return printed_span(m.group(1), _UNITS_PER_INCH.get(_length_unit(m, unit), Fraction(1)))


def blade_count(s: str) -> int | None:
    """'3' -> 3, '2 blades' -> 2, 'Tri-blade' -> 3; anything else ('n/a', '3.5') is no count."""
    t = s.strip()
    m = re.fullmatch(r"(\d+)(?:\s*-?\s*blades?)?", t, re.I)
    if m:
        return int(m.group(1))
    w = re.fullmatch(r"(" + "|".join(_BLADE_WORDS) + r")[\s-]?(?:blades?)?", t, re.I)
    return _BLADE_WORDS[w.group(1).lower()] if w else None


def _upper(*parts: str | None) -> str:
    return "".join(p or "" for p in parts).upper()


_CONNECTORS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (  # each figure read whole (CAT-047)
    (re.compile(r"\bXT[- ]?(\d+)(?:-?(S)|([HUEL]))?(?![a-z0-9])", re.I), lambda m: _upper("XT", *m.groups())),  # XT-90S anti-spark -> XT90S
    (re.compile(r"\bAS[- ]?(\d+)(U)?(?![a-z0-9])", re.I), lambda m: _upper("AS", *m.groups())),  # AS150U; AS150-F is an AS150's female half
    (re.compile(r"\b(EC|IC)[- ]?(\d+)(?![0-9])", re.I), lambda m: _upper(*m.groups())),
    (re.compile(r"\b(QS)[- ]?(\d+)(?![0-9])", re.I), lambda m: _upper(*m.groups())),  # 'QS8 high-current plug' -> QS8 (CNHL's Lightning packs)
    (re.compile(r"\bdeans\b|\bt[- ]?plug\b", re.I), lambda m: "DEANS"),
    # JST-PH 2.0 -> PH2.0, 'JST-GH1.25' -> GH1.25, 'JST Male' -> JST; a pitch without a series ('JST 1.25', 'JST-2.0PXH') names none
    (re.compile(r"\bJST(?:[- ]?(PH|XH|SH|GH)(?:[- ]?(\d+\.\d+)(?:\s*mm)?)?)?(?![- ]?[\d.])(?![a-z0-9])", re.I), lambda m: _upper(*m.groups()) or "JST"),
    (re.compile(r"\b(BT|PH)[- ]?(\d+\.\d+)(?![\d.])", re.I), lambda m: _upper(*m.groups())),
)
# no connector fitted: 'No', 'None', 'N/A', 'Not pre-installed ...', 'No connector' (CNHL's Hobbywing FlyFun V5 pages), 'Without plug'
_NO_CONNECTOR = re.compile(r"^\s*(?:no|none|n/?a|-+|not\b.*|no\s+(?:connector|plug)s?\b.*|without\b.*)\s*$", re.I)
_NOT_FITTED = re.compile(r"\bnot\s+(?:pre-?installed|included)\b", re.I)  # 'Battery and motor connectors are not pre-installed.'


_ALTERNATIVES = re.compile(r"[\s/,|&+]*(?:or|and)?[\s/,|&+]*", re.I)


def connector_name(s: str) -> str | None:
    """The connector family a value names first, as the policy spells it: 'XT60 Plug' -> XT60, 'XT-90S anti-spark' -> XT90S, 'JST-PH 2.0'
    -> PH2.0, '4-pin JST-GH1.25' -> GH1.25 (the pitch whole), 'Deans T-plug' -> DEANS, 'EC5 plug (commonly used in IC5 setups)' -> EC5,
    'QS8 with 8AWG wire for high-current systems' -> QS8.
    Another value is kept as printed in capitals ('Bullet 4mm' -> BULLET 4MM; 'JST-2.0PXH (20awg wire)', a pitch with no JST series named,
    -> JST-2.0PXH (20AWG WIRE)); a list of alternatives ('XT60 / XT90') names none, and so does a value that says no connector is fitted
    ('No connector', 'Not pre-installed', 'Without plug', or 'not pre-installed' or 'not included' anywhere: 'Battery and motor
    connectors are not pre-installed.')."""
    if _NO_CONNECTOR.match(s) or _NOT_FITTED.search(s):
        return None
    found = sorted(((m.start(), m.end(), name_of(m)) for rx, name_of in _CONNECTORS for m in rx.finditer(s)), key=lambda x: x[0])
    if not found:
        return s.strip().upper().replace("XT-", "XT")
    _start, end, name = found[0]
    other = next((f for f in found[1:] if f[2] != name), None)
    if other is not None and _ALTERNATIVES.fullmatch(s[end:other[0]]):
        return None
    return name


_CHEMISTRY: tuple[tuple[str, re.Pattern], ...] = (
    ("lihv", re.compile(r"\bli[- ]?hv\b|\blipo[- ]?hv\b|\bhv[- ]?lipo\b|\bhigh[- ]voltage[- ]lipo\b", re.I)),
    ("life", re.compile(r"\bLiFe\b|\bLiFePO4\b|(?i:\blifepo4\b|\blithium[- ]iron[- ]phosphate\b)")),  # 'LiFe' as written: 'long life' is not a chemistry
    ("semisolid", re.compile(r"\bsemi[- ]?solid\b", re.I)),
    ("liion", re.compile(r"\bli[- ]?ion\b|\blithium[- ]ion\b", re.I)),  # a cell format ('18650', '21700') names a size: LiFePO4 cells come in it too
    ("lipo", re.compile(r"\bli[- ]?po(?:ly(?:mer)?)?\b|\blithium[- ]polymer\b", re.I)),
)


_LONE_HV = re.compile(r"\bHV\b", re.I)


def chemistry_from_text(s: str) -> str | None:
    """The battery chemistry a text names (lipo, lihv, liion, semisolid, life). LiHV is a LiPo and semi-solid a lithium cell, so the more
    specific name wins ('LiHV Lithium Polymer' -> lihv). A LiPo named beside a lone 'HV' ('MiniStar HV 500mAh 3.8V 1S 75C Lipo') may be
    a LiHV pack and names nothing, as do two other chemistries named together, a cell format alone ('4S 18650 pack': LiFePO4 cells are
    made in it too), or none."""
    found = {chem for chem, rx in _CHEMISTRY if rx.search(s)}
    if "lihv" in found:
        found.discard("lipo")
    elif "lipo" in found and _LONE_HV.search(s):
        return None
    if "semisolid" in found:
        found -= {"lipo", "liion"}
    return found.pop() if len(found) == 1 else None


# ---------------------------------------------------------------- one page, several KV variants (CAT-033)
KV_VARIANT_CATEGORIES = ("motor",)  # the parts whose page is split by KV: `ingest_capture_variants` gives each KV its own record
PER_VARIANT = {"rm_ohm", "io_a", "max_current_a", "max_power_w", "cells", "mass_g"}  # values that change with the winding
_VARIANT_UNITS = {"rm_ohm": {"mω", "ω", "mohm", "ohm", "ohms"}, "io_a": set(_AMPS) - {""}, "max_current_a": set(_AMPS) - {""},  # the units
                  "max_power_w": set(_WATTS) - {""}, "cells": {"v", "s"}, "mass_g": set(_GRAMS_PER) - {""}}  # each reader reads
# one KV figure as a list part prints it, its unit after it or before it ('1855KV', '1855', 'KV5500', Happymodel's)
_KV_FIGURE = re.compile(r"^\s*(?:(\d+(?:\.\d+)?)\s*(?:kv|rpmv)?|kv\s*(\d+(?:\.\d+)?))\s*$", re.I)
# a run of KV figures set apart by spaces alone, the first marked with its unit and the others marked or bare ('KV23000 KV26000
# KV28000', '6000KV 7000KV 8000KV', 'KV16000 19000', the figures of Happymodel's SE0603)
_KV_MARKED = r"kv\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*kv"
_KV_ITEM = re.compile(_KV_MARKED + r"|\d+(?:\.\d+)?", re.I)
_KV_RUN = re.compile(rf"^\s*(?:{_KV_MARKED})(?:\s+(?:{_KV_MARKED}|\d+(?:\.\d+)?(?![\d.])))+\s*$", re.I)
# a figure a KV value prints and the word after it ('16000' and '', '2300KV' and 'KV', '6S' and 'S', '10%' and '%')
_KV_VALUE_FIGURE = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)*)\s*([^\W\d_]*|%)")
_KV_TAG = re.compile(r"\(([^()]*\d\s*kv[^()]*)\)", re.I)
_KV_IN_TAG = re.compile(r"(\d+(?:\.\d+)?)\s*kv", re.I)
# a KV figure with its unit, after it or before it: '5000KV', '2,050 RPM/V', 'KV5500' (Happymodel's 'KV5500 or KV6200')
_KV_NAMED = re.compile(rf"(?<![\d.,])({_FIGURE})\s*(?:kv\b|rpm\s*/\s*v\b)|\bkv\s*({_FIGURE})(?![\d.,]?\d)", re.I)
_UNIT = re.compile(r"\d\s*([^\W\d_]+)")
_SLASH = re.compile(r"/")
# the marks a page lists its KV variants with ('1855KV / 2755KV', '900KV or 1050KV', '5000KV, 8000KV, 11000KV'), any case; a comma
# between digits groups thousands or marks a decimal ('2,050 RPM/V', CAT-036) and lists nothing
_LIST_MARK = re.compile(r"\s*(?:[/;&]|,(?!\d)|\band\b|\bor\b)\s*", re.I)
_CHOOSE = re.compile(r"^\s*choose\b\s*:?\s*", re.I)  # 'Choose 900KV OR 1050KV': the offer, not a figure
# a value the page itself says changes with the KV ('Propeller: 2-3.5 inch, KV dependent'): it holds for no one variant
_KV_DEPENDENT = re.compile(r"\bkv[\s-]*dependent\b|\bdepend(?:s|ing)?\s+on\s+(?:the\s+)?kv\b", re.I)


def _kv_label(figure: str) -> str:
    """A variant's label from its KV figure as printed, without leading or trailing zeros: '1855' -> '1855KV', '92.50' -> '92.5KV'."""
    return f"{format(Decimal(figure).normalize(), 'f')}KV"


def kv_figures(text: str) -> set[str]:
    """The KV variants a text names by figure and unit ('Battery cells - 5000KV' -> {'5000KV'}, '900KV or 1050KV' -> {'900KV',
    '1050KV'}, '105RPM/V' -> {'105KV'}, '2,050 RPM/V' -> {'2050KV'}), as labels (`_kv_label`)."""
    return {_kv_label(_plain(a or b)) for a, b in _KV_NAMED.findall(text)}


def kv_statements(value: str) -> list[float]:
    """The figures a KV value prints in KV outside brackets, marked with the unit before or after them ('2300KV', 'KV5500', '2,050
    RPM/V') or bare ('16000'), each once in order: 'KV16000 19000', 'KV5500 or KV6200' and '1404 KV4600' print two, 'KV4600 (1404)'
    one; a figure in another unit ('6S', '16.8V'), a tolerance ('±5%') or a bare figure a word follows ('2750 at 16.8V' prints none)
    is none."""
    t = _join_thousands(re.sub(r"\([^()]*\)", " ", value))
    out: list[float] = []
    for m in _KV_VALUE_FIGURE.finditer(t):
        marked_before = bool(re.search(r"kv\s*$", t[:m.start()], re.I))
        if _TOLERANCE_BEFORE.search(t, 0, m.start()) or not (marked_before or m.group(2).lower() in ("", "kv", "rpm")):
            continue
        x = _figure(m.group(1))
        if x not in out:
            out.append(x)
    return out


def _kv_figure(text: str) -> str | None:
    """The one KV figure a text prints alone ('1855KV', '1855', 'KV5500'), else None."""
    m = _KV_FIGURE.match(text)
    return (m.group(1) or m.group(2)) if m else None


@dataclass
class KVSplit:
    """A page's pairs told apart by KV variant: `labels` ('1855KV', ...) when the KV key lists several, `shared` the pairs that hold for
    every variant, `own[i]` the pairs stated for labels[i] (its KV among them), `unassigned` the per-variant values that cannot be told
    apart (kept raw on every record)."""

    labels: list[str] = dc_field(default_factory=list)
    shared: dict[str, str] = dc_field(default_factory=dict)
    own: list[dict[str, str]] = dc_field(default_factory=list)
    unassigned: dict[str, str] = dc_field(default_factory=dict)


def _top_split(s: str, marks: re.Pattern[str] = _SLASH) -> list[str]:
    """Split at the marks that stand outside parentheses ('/' unless others are given): '74.23mΩ(1750KV/2750KV) / 56.3mΩ(2050KV)' ->
    two parts."""
    depth, depth_at = 0, []
    for ch in s:
        depth_at.append(depth)
        depth += (ch in "([") - (ch in ")]")
    parts, start = [], 0
    for m in marks.finditer(s):
        if m.start() >= start and depth_at[m.start()] <= 0 and m.end() > m.start():
            parts.append(s[start:m.start()])
            start = m.end()
    parts.append(s[start:])
    return [p.strip() for p in parts if p.strip()]


def _kv_list(value: str) -> tuple[list[str], re.Pattern[str]]:
    """The variant labels a KV value lists and the marks that split it into them: '1855KV / 2755KV', '900KV or 1050KV', '5000KV, 8000KV,
    11000KV', 'Choose 900KV OR 1050KV' (any case; '/', ',', ';', '&', 'and', 'or', outside parentheses), each figure with its unit
    after it or before it ('KV5500 or KV6200'), and a run of KV figures set apart by spaces alone ('KV23000 KV26000 KV28000',
    Happymodel's SE0702), whose values split at the marks alone. ([], '/') for a value that lists fewer than two plain KV figures, or
    one twice."""
    text = _CHOOSE.sub("", re.sub(r"rpm\s*/\s*v", "rpmv", value, flags=re.I))
    parts = [q for p in _top_split(text, _LIST_MARK) for q in (_KV_ITEM.findall(p) if _KV_RUN.match(p) else [p])]
    figs = [_kv_figure(p) for p in parts]
    if len(parts) < 2 or not all(figs):
        return [], _SLASH
    labels = [_kv_label(f) for f in figs if f]
    if len(set(labels)) != len(labels):
        return [], _SLASH
    used = {m.group(0).strip().lower() for m in _LIST_MARK.finditer(text)} | {"/"}
    marks = [rf"\b{u}\b" if u.isalpha() else ",(?!\\d)" if u == "," else re.escape(u) for u in sorted(used)]
    return labels, re.compile(r"\s*(?:" + "|".join(marks) + r")\s*", re.I)


def _kv_labels(value: str) -> list[str]:
    return _kv_list(value)[0]


def _unit_ok(value: str, field: str | None) -> bool:
    units = {u.lower() for u in _UNIT.findall(value)}
    return units <= _VARIANT_UNITS.get(field or "", set())


def _per_variant(value: str, labels: list[str], field: str | None, marks: re.Pattern[str] = _SLASH) -> list[str] | str | None:
    """The value of each variant in label order; the value itself when it is one value for every variant; None when the parts cannot
    be told apart (a count that matches no variant list, a variant tagged twice, a unit the field does not take). A value splits at '/'
    and at the marks the page's KV list is split with (`marks`: '900KV or 1050KV' beside '98g or 101g'); a part that holds no figure
    is no value ('31.6g, with wire' is one weight)."""
    parts = [p for p in _top_split(value, marks) if re.search(r"\d", p)] or [value]
    tagged = [(_KV_TAG.sub("", p).strip(), {_kv_label(n) for t in _KV_TAG.findall(p) for n in _KV_IN_TAG.findall(t)}) for p in parts]
    if len(parts) == 1 and not tagged[0][1]:
        return value
    if any(tags for _, tags in tagged):
        if not all(tags for _, tags in tagged):
            return None
        by_kv: dict[str, str] = {}
        for val, tags in tagged:
            for t in tags:
                if by_kv.get(t, val) != val:
                    return None
                by_kv[t] = val
        if set(by_kv) != set(labels):
            return None
        vals = [by_kv[lab] for lab in labels]
    elif len(parts) == len(labels):
        vals = parts
    else:
        return None
    return vals if all(v and _unit_ok(v, field) for v in vals) else None


def split_kv_variants(raw: dict[str, str]) -> KVSplit:
    """Tell a page's pairs apart by KV variant. The KV key lists the variants ('KV: 1855KV / 2755KV', 'KV: 900KV or 1050KV', 'KV Options:
    5000KV, 8000KV, 11000KV', `_kv_list`). A winding-dependent value (resistance, no-load and peak current, power, input volts, weight)
    lists one part per variant in the same order, split as the KV list is, or tags its parts with the KV they belong to
    ('74.23mΩ(1750KV/2750KV) / 56.3mΩ(2050KV)'); a key that names its variants belongs to them ('Battery cells - 5000KV', 'Recommended
    propeller - 8000KV / 11000KV', EMAX's directory pages), and one that names a KV the list does not give is told apart from none. One
    value is shared by every variant; any other value (lead, mounting, shaft) is shared as printed, unless its parts are tagged with a KV:
    then it is told apart as a winding value is, and a part in a unit its field is not checked for keeps it raw on every record
    ('Dimension: φ28.3*29.55mm(2300KV) / 28.3*29.5(3200KV)' is no shared size). A value the page says depends on the KV ('2-3.5 inch,
    KV dependent') is no variant's and stays raw on every record. The list comes from the first KV key that lists two KVs or more; another
    KV key that states one listed KV alone ('KV Value: 90' beside 'KV: 90/108', T-Motor's MN1118 page, whose winding table each KV has
    its own of) makes the page's single winding figures that variant's, not shared; any other KV statement stays raw. A page whose KV
    keys list one figure, or none, is one record."""
    kv_keys = [k for k in raw if canonical_key(k, "motor") == "kv"]
    kv_key: str | None = None
    labels: list[str] = []
    marks = _SLASH
    for k in kv_keys:
        labels, marks = _kv_list(raw[k])
        if len(labels) >= 2:
            kv_key = k
            break
    if kv_key is None:
        return KVSplit(shared=dict(raw))
    out = KVSplit(labels=labels, own=[{kv_key: lab} for lab in labels])
    alone = {_kv_label(f) for k in kv_keys if k != kv_key for f in [_kv_figure(raw[k])] if f}
    owner = labels.index(next(iter(alone))) if len(alone) == 1 and alone <= set(labels) else None
    for k, v in raw.items():
        if k == kv_key:
            continue
        if k in kv_keys:  # another KV statement: its variant's when it names one listed KV, else no variant's
            if owner is not None and _kv_figure(v):
                out.own[owner][k] = v
            else:
                out.unassigned[k] = v
            continue
        named = kv_figures(k)
        if named:  # the key names its variants
            if named <= set(labels):
                for i, lab in enumerate(labels):
                    if lab in named:
                        out.own[i][k] = v
            else:
                out.unassigned[k] = v
            continue
        if _KV_DEPENDENT.search(v):
            out.unassigned[k] = v
            continue
        f = canonical_key(k, "motor")
        per = _per_variant(v, labels, f, marks) if f in PER_VARIANT or _KV_TAG.search(v) else v
        if per is None:
            out.unassigned[k] = v
        elif isinstance(per, str):
            if owner is not None and f in PER_VARIANT:
                out.own[owner][k] = v  # a single winding figure beside the one KV the page states it for
            else:
                out.shared[k] = v
        else:
            for i, part in enumerate(per):
                out.own[i][k] = part
    return out


def one_record_pairs(raw: dict[str, str], category: str | None = None) -> dict[str, str]:
    """The pairs a page read as one record states for the part (`normalise_record`): every pair of a page of one KV; on a page that
    lists several KV variants (`split_kv_variants`), the shared pairs and, for a field every variant states alike in a line of its own,
    the first such line: EMAX's E3 2812 page prints 'Battery cells - 920KV: 3-6S' and 'Battery cells - 1150KV: 3-6S', the part's 3 to
    6 cells. A field the variants state differently ('Battery cells - 2800KV: 4S' beside 'Battery cells - 3300KV / 4100KV: 3-4S') is
    no statement of the part."""
    split = split_kv_variants(raw)
    if len(split.labels) < 2:
        return dict(raw)
    lines: dict[str, list[list[tuple[str, str]]]] = {}  # field -> each variant's own KV-named lines of it
    for i, own in enumerate(split.own):
        for k, v in own.items():
            f = canonical_key(k, category) if kv_figures(k) else None
            if f is not None:
                lines.setdefault(f, [[] for _ in split.labels])[i].append((k, v))
    alike = {}
    for per in lines.values():
        values = {v.strip() for variant in per for _, v in variant}
        if all(per) and len(values) == 1:
            k, v = per[0][0]
            alike[k] = v
    return {**split.shared, **alike}


def kv_variants(raw: dict[str, str]) -> list[tuple[str | None, dict[str, str]]]:
    """[(KV label, the pairs of that variant)] for a page listing several KV variants, else [(None, raw)]. The pairs of a variant are the
    shared ones plus its own; values that cannot be told apart are left out (`split_kv_variants` keeps them as `unassigned`)."""
    split = split_kv_variants(raw)
    if len(split.labels) < 2:
        return [(None, dict(raw))]
    return [(label, {**split.shared, **own}) for label, own in zip(split.labels, split.own)]


_NUMERIC = ("kv", "shaft_mm", "uarts", "motor_outputs")
_MM_PER = {"": 1.0, "mm": 1.0, "cm": 10.0}  # a length in millimetres, printed bare or in mm or cm (a frame's wheelbase)
_MOTOR_SPLIT = re.compile(r"(?<![\d.])(\d+)\s*(?:x\s*)?motors?\b", re.I)  # the outputs a split names for motors: '(8 motor, 1 LED)'
# a total that counts an output for no motor inside it: 'PWM Outputs: 13 channels, including a dedicated "LED" pad.' (TBS's LUCID H7)
_COUNTS_OTHER_OUTPUT = re.compile(r"\b(?:including|incl\.|of\s+which|among\s+them)\b[^.;]*\b(?:LED|servos?|buzzer)\b"
                                  r"|\([^()]*\b(?:LED|servos?|buzzer)\b[^()]*\)", re.I)
_LENGTH_FIGURE = re.compile(r"^\D*\d+(?:\.\d+)?\s*(?:mm|cm)\b", re.I)  # '8.0mm female gold connectors': a size, no count
_OUT_SHAFT = re.compile(r"\bOUT\s*[:：]?\s*(\d+(?:[.,]\d+)?)", re.I)  # the output shaft a value labels beside the inner one
_OR_FIGURES = re.compile(r"\d\s*[^\W\d_]*\s*\bor\b\s*[^\W\d_]*\s*\d", re.I)  # '0.8mm or 1mm': two values offered, no one value
_C_RATE = {"": 1.0, "c": 1.0}  # a C rating is printed bare or with its C; a figure in amps ('35A') is a current, no C rating
_IN_UNITS = {"max_current_a": _AMPS, "io_a": _AMPS, "cont_current_a": _AMPS, "burst_current_a": _AMPS, "max_power_w": _WATTS, "c_rating_burst": _C_RATE}
# the fields a range note names (`_derive_line_notes`)
_RANGE_UNITS = {**_IN_UNITS, "capacity_mah": _MAH_PER, "rm_ohm": _OHMS, "c_rating_cont": _C_RATE}
_C_ONLY = {"c": 1.0}  # a C figure printed with its C
_C_PART = re.compile(r"[/,;(（]")  # where one statement of a C rating ends: '80/160C', '75C (150C Burst)', '75C Continual / 150C Burst'
_C_ORDERED_KEY = re.compile(r"\bcont\w*\.?\s*/\s*(?:burst|peak|max)\b", re.I)  # a key that orders its figures: '(Continuous/Burst)'
_BARE_FIGURE = re.compile(r"\s*(\d+(?:\.\d+)?)\s*[)）]?\s*")


def c_ratings(value: str) -> tuple[list[tuple[float, str | None]], bool]:
    """(figures, ranged): each C rating a C-rating value prints, statement by statement (the value split at '/', ',', ';' and '('),
    with the kind its own statement names: 'burst' ('150C Burst', a peak), 'cont' ('75C Continual', 'continuous'), else None. A bare
    figure takes the unit its sibling prints: '80/160C' is 80C and 160C, and beside a figure in amps ('60/150A') it is a current, no C
    rating; a value that prints no unit at all is in C ('120'). `ranged` when a statement prints a C rating as a range ('25-50C',
    '80-160C', '25 to 50C')."""
    parts = _C_PART.split(_join_thousands(value))
    printed = []  # each statement's first figure's printed unit; None for a statement with no figure
    for part in parts:
        m = _FIGURE_UNIT.search(part)
        printed.append(m.group(2).lower() if m else None)
    out: list[tuple[float, str | None]] = []
    ranged = False
    for i, part in enumerate(parts):
        if printed[i] is None:
            continue
        why: list[str] = []
        st = _statement_matches(part, _C_ONLY, "", why)
        if why:
            ranged = True
            continue
        bare = _BARE_FIGURE.fullmatch(part) if not st else None
        if bare:
            sibling = next((u for u in printed[i + 1:] + printed[:i][::-1] if u), "c")
            if sibling == "c":
                out.append((_figure(bare.group(1)), None))
            continue
        kind = "burst" if _PEAK.search(part) else "cont" if _CONTINUOUS.search(part) else None
        out += [(x.value, kind) for x in st]
    return out, ranged


def _read_c_rating(key: str, value: str, fields: dict) -> bool:
    """The continuous C rating, and a burst beside it, a C-rating line states (`c_ratings`): a figure its statement calls continuous
    or the one figure no statement names ('150C'; '75C (150C Burst)' is 75 beside a burst of 150), a burst its statement calls burst
    or peak ('75C Continual / 150C Burst'), and the two figures in the order a key names them ('Discharge Rate (Continuous/Burst):
    130C / 260C'). None is filed from two figures nothing on the line tells apart ('Continuous Discharge Rate: 80/160C', EMAX's 850mAh
    4S pack), from a range ('25-50C', '80-160C'), from two continuous or burst figures that disagree, or from a current ('Discharge
    Rating: 60A - Burst 150A' on Lumenier's 6S4P pack, 'Continuous Discharge Rating (max): 35A' on an iFlight pack): the line stays
    raw with a note."""
    figs, ranged = c_ratings(value)
    if ranged:
        return False
    cont = [x for x, k in figs if k == "cont"]
    burst = [x for x, k in figs if k == "burst"]
    plain = [x for x, k in figs if k is None]
    if len(plain) == 2 and not cont and not burst and _C_ORDERED_KEY.search(key):
        cont, burst, plain = plain[:1], plain[1:], []
    if len(plain) == 1 and not cont:
        cont, plain = plain, []
    if plain or len(set(cont)) != 1 or len(set(burst)) > 1:
        return False
    fields["c_rating_cont"] = cont[0]
    if burst:
        fields.setdefault("c_rating_burst", burst[0])
    return True


def _c_rating_note(f: str | None, key: str, value: str) -> str | None:
    """Why a C-rating line files no continuous rating when it prints two figures nothing on it tells apart (`_read_c_rating`)."""
    if f != "c_rating_cont":
        return None
    figs, ranged = c_ratings(value)
    plain = [x for x, k in figs if k is None]
    if ranged or len(plain) < 2 or _C_ORDERED_KEY.search(key):
        return None
    return (f"c_rating_cont left out: the page's line '{key}: {value}' prints {' and '.join(f'{x:g}C' for x in plain)} and says of "
            "none which rating it is; none is picked")


def _read_field(f: str, key: str, v: str, category: str | None, fields: dict) -> bool | None:
    """Type one value as printed into `fields`, a figure the value prints bare in the unit its key prints (`key_unit`); False when the
    value yields nothing as printed (it stays raw), None when `f` is not a field read here (`normalise_record` reads the rest)."""
    unit = key_unit(key)
    if f == "wheelbase_mm":
        mm = one_quantity(v, _MM_PER, unit)
        if mm is None:
            return False  # one wheelbase per configuration ('236mm (DeadCat-default) / 239mm (True X-switchable)'), a range, alternatives, inches: raw
        fields[f] = mm
        return True
    if f in _NUMERIC:
        if f == "kv" and (len(kv_figures(v)) > 1 or len(_kv_list(v)[0]) > 1 or len(kv_statements(v)) > 1):
            return False  # 'KV: 900KV or 1050KV', 'KV16000 19000' name several KVs and no one KV: raw (`split_kv_variants` tells a motor page's apart)
        if f == "shaft_mm" and _OR_FIGURES.search(v):
            return False  # 'Shaft Diameter: 0.8mm or 1mm' offers two shafts and states no one: it stays raw
        out_shaft = _OUT_SHAFT.search(v) if f == "shaft_mm" else None
        if out_shaft:  # 'Shaft Diameter: IN:6 OUT:4' (T-Motor): the propeller sits on the output shaft
            fields[f] = _figure(out_shaft.group(1))
            return True
        motors = _MOTOR_SPLIT.search(v) if f == "motor_outputs" else None
        if motors:  # DECISIONS.md section 6: '9x PWM outputs (8 motor, 1 LED)' names 8 outputs for motors, never the LED's
            fields[f] = int(motors.group(1))
            return True
        if f == "motor_outputs" and (_COUNTS_OTHER_OUTPUT.search(v) or _LENGTH_FIGURE.match(v)):
            return False  # a total that counts an LED, servo or buzzer output and names none for motors, or a connector's size: raw
        n = uart_count(v) if f == "uarts" else number(v)
        if n is None:
            return False
        fields[f] = n
    elif f in _IN_UNITS:
        x = current_a(v, f, unit, key_window(key)) if f in _CURRENT_FIELDS else one_quantity(v, _IN_UNITS[f], unit)
        if x is None:
            return False  # a figure in a unit the field is not given in ('25mW'), a count times a figure ('4×60A'), or no statement the field means: raw
        fields[f] = x
    elif f == "capacity_mah":
        c = capacity_mah(v, unit)
        if c is None:
            return False
        fields[f] = c
    elif f == "c_rating_cont":
        return _read_c_rating(key, v, fields)
    elif f == "rm_ohm":
        ohms = resistance_ohms(v, unit)
        if ohms is None:
            return False  # a resistance with no unit printed in the value or the key, or in another unit ('116mQ'): it stays raw
        fields[f] = ohms
    elif f == "cells" and category == "battery":
        n = pack_count(v)
        if n is None:
            return False  # a pack voltage ('22.2V') or a family range ('3S-6S') names no pack's count: it stays raw
        fields["cells"] = n
    elif f == "cells":
        r = cells_range(v)
        if r is None:
            return False  # a voltage names no cell count ('Input Voltage: 24V' on a motor, 'Power Input: 12V' on a regulated board): it stays raw
        fields["cells_min"], fields["cells_max"] = r
    elif f == "stator":
        st = stator_from_code(v)
        if not st:
            return False
        fields["stator_dia_mm"], fields["stator_len_mm"] = st
    elif f in ("mount_patterns", "motor_mount_patterns"):
        pats = mount_pattern(v)
        m = re.search(r"\bM(\d+(?:\.\d+)?)\b", v.upper())
        if not pats and not m:
            return False
        if pats:
            fields[f] = pats
        if m:
            fields["mount_screw"] = "M" + m.group(1)
    elif f == "mount_mm":
        pats = mount_pattern(v)
        if not pats:
            return False
        fields["mount_mm"] = pats[0]
    elif f == "max_prop_in":
        largest = largest_propeller(v, unit)
        if largest is None:
            return False  # no size in a unit a propeller is printed in ('Propeller guard: included', 'M3'): it stays raw
        fields[f] = largest  # in inches: '31mm' is 1.22 in, never 31
    elif f in ("prop_range", "prop_max_only"):
        sizes = propeller_range(v, unit)
        if sizes is None:
            return False  # a shaft ('Prop Shaft: 5mm', 'M5'), a code ('MF2211'), a figure with no inch mark or one the line does not read
        if sizes[0] is not None and f == "prop_range":
            fields["prop_min_in"] = sizes[0]  # a bound ('Up to 8"') and a 'max' key ('Max propeller size') set the largest only
        fields["prop_max_in"] = sizes[1]
    elif f == "connector":
        conn = connector_name(v)
        if conn is None:
            return False
        fields["connector"] = conn
    elif f == "chemistry":
        ch = chemistry_from_text(v)
        if ch is None:
            return False
        fields["chemistry"] = ch
    elif f in ("diameter_in", "pitch_in"):
        x = inches_of(v, unit)
        if x is None:
            return False
        fields[f] = x
    elif f == "blades":
        b = blade_count(v)
        if b is None:
            return False
        fields["blades"] = b
    elif f == "prop_size":
        return False  # a propeller's size line: `derive_fields` reads it beside the title and the typed lines
    elif f == "bore_mm":
        ns = numbers(v)
        if len(set(ns)) != 1:
            return False  # '9.5/5mm' names two holes
        fields["bore_mm"] = ns[0]
    elif f == "material":
        if not v.strip():
            return False
        fields[f] = v.strip()
    else:
        return None
    return True


# ---------------------------------------------------------------- values worked out from what the page states (`derive_fields`)
_ROTATION = re.compile(r"(?<![\d.xX×*])(\d+)(\s*)(CCW|CW)(?![A-Za-z])", re.I)  # '(2CW+2CCW)', '1CW1CCW', '(2CCW)', '6 CW + 6 CCW'
_DIRECTION = re.compile(r"(?<![A-Za-z])(?:CCW|CW)(?![A-Za-z])", re.I)  # a turning direction named, counted or not
_PACK_PIECES = re.compile(r"(?<![\d.])(\d+)\s*(?:pcs|pc|pieces)\b", re.I)
_PACK_PAIRS = re.compile(r"(?<![\d.])(\d+)\s*pairs\b|\b(?:a|one|1)\s+pair\b", re.I)
_PIECES_PER_PAIR = re.compile(r"(?<![\d.])(\d+)\s*(?:pcs|pc|pieces)\s*/\s*pair\b", re.I)  # T-Motor's 'G26*8.5 Prop-4PCS/PAIR'
_OR = re.compile(r"\s*or\s*", re.I)


@dataclass
class Derived:
    """What `derive_fields` changes on a record: the fields it adds; how each was obtained (`Derivation.STATED` for a figure copied as
    printed from the manufacturer's title or the page's size line, `Derivation.COMPUTED` for one worked out from stated figures); one
    note per field saying from what text and how (a typed mass, too, when weight lines beside it stay raw); the raw keys whose values it
    used, which leave the record's unmapped pairs; the fields on which the record's statements disagree, or which they state for no
    part (a weight without the cables), with the note naming every statement (`left_out`), which the record does not carry, typed or
    not; and the raw pairs such a typed field was read from (`restored`), which go back among the unmapped pairs."""

    fields: dict = dc_field(default_factory=dict)
    derivation: dict[str, Derivation] = dc_field(default_factory=dict)
    notes: dict[str, str] = dc_field(default_factory=dict)
    used: set[str] = dc_field(default_factory=set)
    left_out: dict[str, str] = dc_field(default_factory=dict)
    restored: dict[str, str] = dc_field(default_factory=dict)

    def add(self, values: dict, derivation: Derivation, note: str, used: str | None = None) -> None:
        for k, v in values.items():
            self.fields[k] = v
            self.derivation[k] = derivation
            self.notes[k] = note
        if used is not None:
            self.used.add(used)


def _direction_counts(title: str) -> list[re.Match[str]]:
    """The counts per turning direction a title states, each figure whole ('2CW+2CCW', '1CW1CCW', '(2CCW)', '6 CW + 6 CCW', '10 CW 10
    CCW'). None when the title names a direction it does not count: '1038 CW, CCW Carbon Fiber propellers' (EMAX's titles) prints its
    size code before the directions it comes in, and counts neither; nor a lone count printed apart from its direction ('5030 CW'), a
    figure no other direction's count stands beside."""
    rots = list(_ROTATION.finditer(title))
    counted = {m.start(3) for m in rots}
    if any(d.start() not in counted for d in _DIRECTION.finditer(title)):
        return []
    if len(rots) == 1 and rots[0].group(2):
        return []
    return rots


def pack_units(title: str) -> tuple[int, bool] | None:
    """(propellers in one pack, whether the title states that total as one figure) from a manufacturer's title: '(2CW+2CCW)' -> (4, False),
    the counts per turning direction added; '(2CCW)' -> (2, True); counts joined by 'or' are alternatives, one of which the pack holds
    ('Single (Choose Direction Option) 1CW or 1CCW' -> (1, True), EMAX's Avia singles); '4PCS' -> (4, True); '2 pairs' -> (4, False).
    None: no statement, statements that disagree, counts per direction joined by a slash ('2CW/2CCW' may mean both or either), and pieces
    counted to a pair other than two (T-Motor's 'G26*8.5 Prop-4PCS/PAIR' is a pair of propellers sold as four blades: its pieces are no
    propellers). A figure before a direction counts it only as `_direction_counts` reads it ('1038 CW, CCW' counts no propeller)."""
    rots = _direction_counts(title)
    gaps = [title[a.end():b.start()] for a, b in zip(rots, rots[1:])]
    if any(g.strip() == "/" for g in gaps) or any(int(m.group(1)) != 2 for m in _PIECES_PER_PAIR.finditer(title)):
        return None
    found: list[tuple[int, bool]] = []
    if gaps and all(_OR.fullmatch(g) for g in gaps):
        found += [(int(m.group(1)), True) for m in rots]  # alternatives: each must give the same count
    elif any(_OR.fullmatch(g) for g in gaps):
        return None  # some counts added, some alternatives: no one total
    elif rots:
        found.append((sum(int(m.group(1)) for m in rots), len(rots) == 1))
    pieces = {int(m.group(1)) for m in _PACK_PIECES.finditer(title)}
    found += [(n, True) for n in pieces]
    for m in _PACK_PAIRS.finditer(title):
        found.append((2 * int(m.group(1)) if m.group(1) else 2, False))
    totals = {n for n, _ in found}
    if len(totals) != 1 or not totals.pop():
        return None
    return found[0][0], all(stated for _, stated in found)


def _fmt(values: dict) -> str:
    return ", ".join(f"{k} {v:g}" for k, v in values.items())


SIZE_FIELDS = ("diameter_in", "pitch_in", "blades")  # the propeller fields `derive_fields` reads statement by statement


@dataclass(frozen=True)
class Reading:
    """One statement of a propeller's diameter_in, pitch_in or blades on a record: the figure; the values its printing stands for, in
    inches, [lo, hi) as `printed_span` gives them (a blade count, and a typed figure whose printing is not known, is the point lo ==
    hi); the text it was read from, as the notes name it; and the raw key of the typed line that gave it, if one did."""

    value: float
    lo: Fraction
    hi: Fraction
    text: str
    key: str | None = None


def readings_agree(readings: Sequence[Reading]) -> bool:
    """Whether the statements of one field agree: some value lies in every one's span (the latest start lies before every end; a
    point is its own span), so any two overlap. '10' and '9.5' agree ([9.5, 10.5) holds [9.45, 9.55)); '5.1' and '5.2' do not, nor do
    '7.5mm' and '7.5' (inches); blade counts, points, agree only when equal."""
    start = max(r.lo for r in readings)
    return all(start < r.hi or start == r.lo == r.hi for r in readings)


def _text_readings(text: str, elsewhere: Sequence[str], where: str) -> dict[str, Reading]:
    """The diameter_in, pitch_in and, where written, blades a text prints as its one size (`printed_figures`), each with its span; {}
    for a text that prints no single size."""
    r = printed_figures(text, elsewhere)
    if r is None:
        return {}
    d_fig, p_fig, blades = r
    out = {"diameter_in": Reading(float(d_fig), *printed_span(d_fig), where), "pitch_in": Reading(float(p_fig), *printed_span(p_fig), where)}
    if blades:
        out["blades"] = Reading(blades, Fraction(blades), Fraction(blades), where)
    return out


def _line_reading(field: str, key: str, value: str) -> Reading | None:
    """The statement a typed line makes of its field: the figure `inches_of` or `blade_count` reads, with its printed span (a bare figure
    in the key's unit, 'Diameter (mm): 127')."""
    where = f"the page's line '{key}: {value}'"
    if field == "blades":
        b = blade_count(value)
        return None if b is None else Reading(b, Fraction(b), Fraction(b), where, key)
    x, span = inches_of(value, key_unit(key)), inches_span(value, key_unit(key))
    return None if x is None or span is None else Reading(x, span[0], span[1], where, key)


def _typed_readings(fields: dict, unmapped: Mapping[str, str], typed_from: Mapping[str, str] | None) -> dict[str, list[Reading]]:
    """Each typed size field's statements: one for every pair of `typed_from` that typed it (a pair of the field's key the normaliser
    did not leave raw), so two lines that type one field are both read; a typed field no such pair gives (no `typed_from`, or a field
    another parser filed) is its value, a point."""
    out: dict[str, list[Reading]] = {}
    for f in SIZE_FIELDS:
        if f not in fields:
            continue
        said = [r for k, v in (typed_from or {}).items() if k not in unmapped and canonical_key(k, "propeller") == f
                and (r := _line_reading(f, k, v)) is not None]
        x = fields[f]
        out[f] = said or [Reading(x, Fraction(x), Fraction(x), f"the record's parsed {f}")]
    return out


def _disagreement(field: str, said: Sequence[Reading]) -> str:
    """The note on a field whose statements disagree: every statement with its figure."""
    unit = "" if field == "blades" else " in"
    texts = [f"{r.text} gives {r.value:g}{unit}" for r in said]
    how = "disagree" if field == "blades" else "disagree beyond the rounding of their printed figures"
    return f"{field} left out: {', '.join(texts[:-1])} and {texts[-1]}, which {how}; none is picked"


def _derive_size(out: Derived, fields: dict, unmapped: dict[str, str], name: str | None, typed_from: Mapping[str, str] | None) -> None:
    """A propeller's diameter_in, pitch_in and blades, statement by statement. The statements of a field are the typed lines that gave
    it (`typed_from`), each size line's printed size (`printed_figures`, beside the record's other texts) and the title's (always read
    when there is one). Each is the span its printing stands for (`printed_span`: half its last printed digit, a mm figure in mm before
    it is converted), and a field is filed only when all its statements agree (`readings_agree`). A field on which two disagree is left
    out, never picked (CLAUDE.md rule 5): a typed value is withdrawn and its raw pairs go back among the unmapped pairs, no size line or
    title gives it, and the note names every statement ('Pitch: 10"' beside the title '... 10x9 ...'). An agreed field the typed lines
    state stays as typed; one they do not is filed from the first size line that states it, else from the title. Size lines that print
    two sizes name no single part: none gives a field, and each still counts against the others. A size line leaves the unmapped pairs
    when the size lines give a field and none of its own fields is left out."""
    titled = [name] if name else []
    lines: dict[str, dict[str, Reading]] = {}  # each size line that prints one size, beside the record's other texts
    for k, v in unmapped.items():
        if canonical_key(k, "propeller") == "prop_size":
            read = _text_readings(v, titled + [x for kk, x in unmapped.items() if kk != k], f"the page's line '{k}: {v}'")
            if read:
                lines[k] = read
    title = _text_readings(name, list(unmapped.values()), f"the manufacturer's title '{name}'") if name else {}
    typed = _typed_readings(fields, unmapped, typed_from)
    one_size = all(readings_agree([lr[f] for lr in lines.values() if f in lr]) for f in SIZE_FIELDS if any(f in lr for lr in lines.values()))
    given: dict[str, dict] = {}  # the text a field is filed from -> the fields filed from it
    from_lines = False
    for f in SIZE_FIELDS:
        said = typed.get(f, []) + [lr[f] for lr in lines.values() if f in lr] + ([title[f]] if f in title else [])
        if not said:
            continue
        if not readings_agree(said):
            out.left_out[f] = _disagreement(f, said)
            out.restored.update({s.key: (typed_from or {})[s.key] for s in typed.get(f, []) if s.key is not None})
            continue
        if f in fields:
            continue  # stated by the typed lines, and nothing disagrees
        line = next((lr[f] for lr in lines.values() if f in lr), None) if one_size else None
        chosen = line or title.get(f)
        if chosen is not None:
            given.setdefault(chosen.text, {})[f] = chosen.value
            from_lines = from_lines or line is not None
    for text, values in given.items():
        out.add(values, Derivation.STATED, f"{_fmt(values)} as printed in {text}")
    if from_lines:
        out.used.update(k for k, lr in lines.items() if not set(lr) & set(out.left_out))


def _derive_propeller(out: Derived, fields: dict, unmapped: dict[str, str], name: str | None, typed_from: Mapping[str, str] | None) -> None:
    _derive_size(out, fields, unmapped, name, typed_from)
    if "mass_g_each" not in fields:
        for k, v in unmapped.items():
            n, g = weight_pieces(k, v), grams(v, key_unit(k))
            if canonical_key(k, "propeller") == "mass_g_each" and n and g is not None and not component_weight(k, v):
                out.add({"mass_g_each": round(g / n, 3)}, Derivation.COMPUTED, f"mass_g_each {round(g / n, 3):g}: '{k}: {v}' divided by its {n} pieces", k)
                break
    by_blade = any(_PER_BLADE.search(k) or _PER_BLADE.search(v) for k, v in unmapped.items())  # 'Weight(Single Blade)': the page counts blades
    if "units_per_pack" not in fields and name and not by_blade:
        pack = pack_units(name)
        if pack is not None:
            units, as_one = pack
            if as_one:
                out.add({"units_per_pack": units}, Derivation.STATED, f"units_per_pack {units} as printed in the manufacturer's title '{name}'")
            else:
                out.add({"units_per_pack": units}, Derivation.COMPUTED, f"units_per_pack {units}: the propellers the manufacturer's title '{name}' counts, added")


def _quoted(lines: Sequence[tuple[str, str]]) -> str:
    return " and ".join(f"'{k}: {v}'" for k, v in lines)


def _derive_mass_notes(out: Derived, category: str, fields: dict, typed_from: Mapping[str, str] | None) -> None:
    """The notes a record's weight lines call for, read as `normalise_record` reads them (`_mass_decision`; nothing without the page's
    pairs): beside the mass read, the lines and figures that weigh the part without its cables, with its packing or apart from the
    weight with its cables, which stay raw and are named ('Weight Excluding Cables: 97g' beside 'Weight Including Cables: 128g'; the
    29 g of '29 g (42 g with Wires/Bullets)'), and, when the page states more than one, every weight it states (`PAGE_WEIGHTS`), which
    another source's mass is compared against; a mass left out because its statements disagree, each named; a mass left out because
    the page weighs the part only without its cables."""
    if not typed_from:
        return
    field = CATEGORY_FIELDS.get(category, {}).get("mass_g", "mass_g")
    pairs = one_record_pairs(dict(typed_from), category)  # the lines `normalise_record` reads as one record
    lines = [(k, v) for k, v in pairs.items() if canonical_key(k, category) == field]
    leadless = [(k, v) for k, v in pairs.items() if canonical_key(k, category) is None and _canonical(k, category) == field]
    mass, used, kind = _mass_decision(field, lines)
    groups = {k: _line_mass_groups(field, k, v) for k, v in lines + leadless}

    def only(*kinds: str) -> list[tuple[str, str]]:
        return [(k, v) for k, v in lines + leadless if k not in used and groups[k] and all(g.kind in kinds for g in groups[k])]

    def says(raw: list[tuple[str, str]], what: str) -> list[str]:
        return [f"{_quoted(raw)} {what.format(s='s' if len(raw) == 1 else '')}"] if raw else []

    if mass is not None and fields.get(field) == mass:
        def in_line(*kinds: str) -> list[str]:  # the other figures of the lines the mass was read from
            return [_printed_weight(g) for k, _ in lines if k in used for g in groups[k] if g.kind != kind and g.kind in kinds]

        def weigh(figures: list[str], what: str) -> list[str]:
            return [f"the line's {' and '.join(figures)} weigh{'s' if len(figures) == 1 else ''} it {what}"] if figures else []

        why = (says(only("without"), "weigh{s} the part without its cables, no part's mass, and stay{s} raw")
               + says(only("packed"), "weigh{s} it with its packing and stay{s} raw")
               + (says(only("plain"), "stay{s} raw beside the weight with its cables") if kind == "with" else [])
               + weigh(in_line("plain", "without"), "without them" if kind == "with" else "without its cables") + weigh(in_line("packed"), "with its packing"))
        # every weight the page states, as printed: a gross weight is no weight of the part
        weights = sorted({(g.statements[0][0], _printed_weight(g)) for k in groups for g in groups[k] if g.kind != "packed"})
        if why or len(weights) > 1:
            out.notes[field] = (f"{field} {mass:g} as printed in {_quoted([(k, v) for k, v in lines if k in used])}"
                                + (", the part's weight with its cables" if kind == "with" else "") + "".join(f"; {w}" for w in why)
                                + (f"; {PAGE_WEIGHTS}{', '.join(w for _, w in weights)}" if len(weights) > 1 else ""))
    elif mass is None and field not in fields and field not in out.fields:
        stated = [(k, v, [_printed_weight(g) for g in groups[k] if g.kind == kind]) for k, v in lines]  # each group's first figure
        stated = [x for x in stated if x[2]]
        if stated:
            out.left_out[field] = (f"{field} left out: " + ", ".join(f"the page's line '{k}: {v}' gives " + " and ".join(st)
                                                                    for k, v, st in stated)
                                   + ", which disagree beyond the rounding of their printed figures; none is picked")
        elif only("without", "packed"):
            what = ("without its cables" if not only("packed") else "with its packing" if not only("without") else "without its cables or with its packing")
            out.left_out[field] = f"{field} left out: the page weighs the part only {what} ({_quoted(only('without', 'packed'))}), which is no part's mass"
        elif ranged := [(k, v) for k, v in lines if prints_range(v, _GRAMS_PER, key_unit(k))]:
            out.left_out[field] = (f"{field} left out: {_quoted(ranged)} print{'s' if len(ranged) == 1 else ''} a range of weights, no one weight "
                                   "(a part's mass is never picked from the range)")


def _gives(d: dict) -> str:
    return ", ".join(f"{k} {x:g}" if isinstance(x, (int, float)) else f"{k} {x}" for k, x in d.items())


def _window_note(f: str | None, key: str, value: str, category: str | None) -> tuple[str, str] | None:
    """(field, note) for a current line that stays raw because of the window it rates its current over (`current_field`,
    `current_a`): a sustained rating is never a burst, a burst never a sustained rating. None for any other line."""
    named = _canonical(key, category)
    if named not in _CURRENT_FIELDS or (f is not None and _read_field(f, key, value, category, {})):
        return None
    field = f or named
    windows = [w for w in [key_window(key)] + [_value_window(c) for c in _CLAUSE_END.split(value)] if w is not None]
    off = [w for w in windows if (w > BURST_WINDOW_S) == (field == "burst_current_a")]
    if not off:
        return None
    if off[0] > BURST_WINDOW_S:
        what = f"a sustained rating, never a burst (a burst is rated over {BURST_WINDOW_S:g} s or less)"
    else:
        what = "a burst, never a sustained rating" + ("" if category in _BURST_PARTS else ", and the part's record holds no burst current")
    return field, f"{field} left out: the page's line '{key}: {value}' rates the current over {off[0]:g} s, {what}"


def _outputs_note(f: str | None, key: str, value: str) -> str | None:
    """The note for a controller's output total left raw because it counts an LED, servo or buzzer output among its outputs and names
    none for motors (DECISIONS.md section 6), else None."""
    if f != "motor_outputs" or _MOTOR_SPLIT.search(value) or not _COUNTS_OTHER_OUTPUT.search(value):
        return None
    return (f"motor_outputs left out: the page's line '{key}: {value}' counts an output for no motor (an LED, servo or buzzer output) "
            "in its total and names no count for motors")


def _derive_line_notes(out: Derived, category: str, fields: dict, typed_from: Mapping[str, str] | None) -> None:
    """A note for each field whose lines disagree, read as `normalise_record` reads them (`_merge_lines`; nothing without the page's
    pairs): the field is left out and every line is named ('io_a left out: the page's line 'Idle Current（18V）: 1.8A' gives io_a 1.8,
    the page's line 'Idle Current（15V）: 2.0A' gives io_a 2, which disagree; none is picked'); and for a current line left raw by the
    window it rates its current over (`_window_note`: 'Peak current: 70A x 4, 60 seconds' is no ESC's burst)."""
    if not typed_from:
        return
    pairs = one_record_pairs(dict(typed_from), category)
    groups: dict[str, list[tuple[str, str, dict]]] = {}
    for k, v in pairs.items():
        f = canonical_key(k, category)
        window = _window_note(f, k, v, category)
        if window and window[0] not in fields and window[0] not in out.fields:
            out.left_out.setdefault(window[0], window[1])
        outputs = _outputs_note(f, k, v)
        if outputs and "motor_outputs" not in fields:
            out.left_out.setdefault("motor_outputs", outputs)
        c_note = _c_rating_note(f, k, v)
        if c_note and "c_rating_cont" not in fields and "c_rating_cont" not in out.fields:
            out.left_out.setdefault("c_rating_cont", c_note)
        units = _RANGE_UNITS.get(f) if f else None
        if f and units is not None and f not in fields and f not in out.fields and prints_range(v, units, key_unit(k)):
            out.left_out.setdefault(f, f"{f} left out: the page's line '{k}: {v}' prints a range, no one value")
        if f is None or f in _MASS_FIELDS or f == "io_at_v":
            continue
        line: dict = {}
        if _read_field(f, k, v, category, line) or _unread_member(f, k, v):
            groups.setdefault(_LINE_GROUP.get(f, f), []).append((k, v, line))
    for group, lines in groups.items():
        if not _merge_lines(group, lines)[1] or any(k in fields for _, _, d in lines for k in d):
            continue
        unread = [(k, v) for k, v, d in lines if not d]
        if unread:
            others = [(k, v, d) for k, v, d in lines if d]
            out.left_out[group] = (f"{group} left out: {_quoted(unread)} print{'s' if len(unread) == 1 else ''} propeller sizes the reader cannot "
                                   "read whole" + (", so " + " and ".join(f"the page's line '{k}: {v}' ({_gives(d)})" for k, v, d in others)
                                                   + " states no range alone" if others else ""))
        else:
            out.left_out[group] = (f"{group} left out: " + ", ".join(f"the page's line '{k}: {v}' gives {_gives(d)}" for k, v, d in lines)
                                   + ", which disagree; none is picked")


def kv_name_conflict(kv: float | None, name: str | None) -> str | None:
    """Why a motor record is held when the name it is filed under names one KV and the page states another: T-Motor's 'U8LITE L KV110'
    page prints 'KV: 95', its 'U8 LITE KV100' page 'KV: 85'. Which motor the record describes, the record cannot tell. None when they
    agree, when the record holds no KV, or when the name names no KV or several (a page of KV variants)."""
    named = kv_figures(name or "")
    if kv is None or len(named) != 1 or named == {_kv_label(plain_figure(kv))}:
        return None
    return (f"the name '{name}' names {next(iter(named))} and the page states KV {kv:g}: the record names one motor, and which one the two "
            "figures describe is not told")


# a charge a title names, which makes it a pack's title: 'CNHL Racing Series 6200mAh 11.1V 3S 90C Lipo Battery', '1.3Ah'
_TITLE_CHARGE = re.compile(r"(?<![\d.])\d+(?:[.,]\d+)?\s*m?Ah\b", re.I)


def _derive_battery(out: Derived, fields: dict, name: str | None) -> None:
    """A battery's chemistry as named in its title (stated), only where the record is a pack: it states a capacity or a cell count,
    or the title names a charge ('6200mAh'). A title that names a chemistry beside no pack names the pack a part is made for, not the
    part's own (ISDT's 'P30 8S LiPo Smart Dual DC Charger', EMAX's 'LiPo Battery Strap', a plug 'For RC Lipo Battery'): no
    chemistry, and a note says why."""
    if "chemistry" in fields or not name:
        return
    chem = chemistry_from_text(name)
    if not chem:
        return
    if "capacity_mah" in fields or "cells" in fields or _TITLE_CHARGE.search(name):
        out.add({"chemistry": chem}, Derivation.STATED, f"chemistry {chem} as named in the manufacturer's title '{name}'")
    else:
        out.left_out["chemistry"] = (f"chemistry left out: the title '{name}' names {chem}, and neither the title nor the record states a "
                                     "pack (a capacity, a cell count or a charge in mAh): the part may be made for such a pack, not be one")


# the count an ESC's current line prints beside its per-channel figure, after it ('60A * 4' on SpeedyBee's boards, '100A x4 ch' on
# Lumenier's, '60A x 4, 300 seconds' on TBS's, '15A*4' on Happymodel's) or before it ('4x 60A', '4×60A'), the figure in amps
_COUNT_AFTER_AMPS = re.compile(r"(?<![\d.])(?<!\d,)\d+(?:[.,]\d+)?\s*A(?:mps?)?\s*[x×*]\s*(\d+)(?![\d.]|,\d)", re.I)
_COUNT_BEFORE_AMPS = re.compile(r"(?<![\d.])(?<!\d,)(\d+)\s*[x×*]\s*\d+(?:[.,]\d+)?\s*A(?:mps?)?\b", re.I)
_ESC_CURRENT_KEYS = ("cont_current_a", "burst_current_a", "max_current_a")


def esc_channel_counts(key: str, value: str) -> list[int]:
    """The channel counts an ESC current line prints beside its per-channel figure: 'Continuous Current: 60A * 4' gives [4], 'Peak
    Current: 120A x4 ch' [4], 'Rated current: 60A x 4, 300 seconds' [4] (whatever window the line rates its figure over); [] for a line
    whose key names no current of the ESC ('Motor Output Wires: 3 × 18AWG × 100mm') and for a line that prints no count ('55A (per
    channel) / 220A (4-in-1)': a product word counts nothing here)."""
    if _canonical(key, "esc") not in _ESC_CURRENT_KEYS:
        return []
    found = [int(m.group(1)) for rx in (_COUNT_AFTER_AMPS, _COUNT_BEFORE_AMPS) for m in rx.finditer(value)]
    return [n for n in found if n > 0]


# the board count an ESC's own name gives (DECISIONS.md section 6): 'N-in-1' in any spelling ('4-in-1', '4in1', '4 in 1') is N
# channels, a 'Single ESC' one; the words the maker names the product by, read only when no current line prints a count
_N_IN_ONE = re.compile(r"(?<![\d.])(\d+)\s*-?\s*in\s*-?\s*(?:1|one)\b", re.I)
_SINGLE_ESC = re.compile(r"\bsingle(?:[\s-]+channel)?[\s-]+(?:[\w.]+[\s-]+){0,3}?escs?\b", re.I)


def esc_name_count(name: str | None) -> int | None:
    """The channel count an ESC's name states in words: 'TBS Lucid 6S 4in1 ESC' gives 4, 'BLITZ E80 Single ESC' 1; None for a name
    that states none or two that disagree ('4-in-1 and 2-in-1 ESC')."""
    counts = {int(m.group(1)) for m in _N_IN_ONE.finditer(name or "")} | ({1} if _SINGLE_ESC.search(name or "") else set())
    return counts.pop() if len(counts) == 1 else None


def _derive_esc_channels(out: Derived, fields: dict, unmapped: dict[str, str], name: str | None,
                         typed_from: Mapping[str, str] | None) -> None:
    """An ESC's channel count, stated: as its current lines print it beside the per-channel figure (`esc_channel_counts`), with the
    lines it was read from in the note, one count every line that prints one agrees on; else as the maker's name states it
    (`esc_name_count`: '4-in-1' is 4, 'Single ESC' 1, DECISIONS.md section 6), the name quoted. Lines that print different counts, or a
    printed count the name contradicts, file none, named in a note. A typed count stands."""
    if "channels" in fields:
        return
    lines = dict(typed_from) if typed_from is not None else dict(unmapped)
    said = [(k, v, c) for k, v in lines.items() for c in esc_channel_counts(k, v)]
    counts = sorted({c for _, _, c in said})
    named = esc_name_count(name)
    quoted = " and ".join(dict.fromkeys(f"'{k.strip().rstrip(':')}: {v}'" for k, v, _ in said))
    if len(counts) > 1:
        out.left_out["channels"] = f"channels left out: the current lines print different counts ({', '.join(map(str, counts))}): {quoted}"
        return
    if counts and named is not None and named != counts[0]:
        out.left_out["channels"] = f"channels left out: {quoted} prints {counts[0]}, the name '{name}' states {named}"
        return
    if counts:
        out.add({"channels": counts[0]}, Derivation.STATED, f"channels {counts[0]} as printed in {quoted}, the count beside the per-channel current")
    elif named is not None:
        out.add({"channels": named}, Derivation.STATED, f"channels {named} as named in the manufacturer's title '{name}'")


# a frame's arm count as its page prints it ('4x Arms', '4 pcs arms', 'Arm x 4', 'Arms: 4') or as its name states it in words
# (DECISIONS.md section 6): a quad or quadcopter frame has 4 arms, a hexa or hexacopter 6; an X8, octo or coaxial frame is neither
_ARMS_BEFORE = re.compile(r"(?<![\d.])(\d+)\s*(?:x|×|pcs|pieces)\s*arms?\b", re.I)
_ARMS_AFTER = re.compile(r"\barms?\s*[x×*]\s*(\d+)(?![\d.])", re.I)
_ARMS_KEY = re.compile(r"^\s*(?:number\s+of\s+)?arms?(?:\s+(?:count|quantity|qty|number))?\s*:?\s*$", re.I)
_ARMS_BARE = re.compile(r"^\s*(\d+)\s*(?:pcs|pieces)?\s*$", re.I)
_QUAD_WORD = re.compile(r"\b(?:quad(?:copter|rotor)?|4[\s-]?axis)\b", re.I)
_HEXA_WORD = re.compile(r"\b(?:hexa(?:copter|rotor)?|6[\s-]?axis)\b", re.I)
_NOT_QUAD_OR_HEXA = re.compile(r"\b(?:x8|octo\w*|coax\w*)\b", re.I)


def frame_arm_counts(key: str, value: str) -> list[int]:
    """The arm counts one frame line prints: 'Package: 4x Arms, 1x top plate' gives [4], 'Arm x 4' [4], 'Arms: 4' [4]; [] for a line
    that counts no arms ('Arm thickness: 5mm')."""
    text = f"{key} {value}"
    found = [int(m.group(1)) for rx in (_ARMS_BEFORE, _ARMS_AFTER) for m in rx.finditer(text)]
    if _ARMS_KEY.match(key) and (bare := _ARMS_BARE.match(value)):
        found.append(int(bare.group(1)))
    return [n for n in found if n > 0]


def frame_name_arms(name: str | None) -> int | None:
    """The arms a frame's name states in words: 'Tarot T810 hexacopter frame' gives 6, 'GEPRC quad frame' 4; None for a name that
    names none, names both, or names an X8, octo or coaxial frame (no quad or hexa)."""
    words = name or ""
    if _NOT_QUAD_OR_HEXA.search(words):
        return None
    counts = ({4} if _QUAD_WORD.search(words) else set()) | ({6} if _HEXA_WORD.search(words) else set())
    return counts.pop() if len(counts) == 1 else None


def _derive_frame_arms(out: Derived, fields: dict, unmapped: dict[str, str], name: str | None,
                       typed_from: Mapping[str, str] | None) -> None:
    """A frame's arm count, stated: as its lines print it (`frame_arm_counts`), one count every line that prints one agrees on, with
    the lines in the note; else as the maker's name states it (`frame_name_arms`: quad 4, hexa 6, DECISIONS.md section 6), the name
    quoted. Lines that disagree, a printed count the name contradicts, or an X8, octo or coaxial name file none, named in a note. A
    typed count stands."""
    if "arms" in fields:
        return
    lines = dict(typed_from) if typed_from is not None else dict(unmapped)
    said = [(k, v, c) for k, v in lines.items() for c in frame_arm_counts(k, v)]
    counts = sorted({c for _, _, c in said})
    named = frame_name_arms(name)
    quoted = " and ".join(dict.fromkeys(f"'{k.strip().rstrip(':')}: {v}'" for k, v, _ in said))
    if _NOT_QUAD_OR_HEXA.search(name or ""):
        out.left_out["arms"] = f"arms left out: the name '{name}' names an X8, octo or coaxial frame, no quad or hexa"
        return
    if len(counts) > 1:
        out.left_out["arms"] = f"arms left out: the lines print different counts ({', '.join(map(str, counts))}): {quoted}"
        return
    if counts and named is not None and named != counts[0]:
        out.left_out["arms"] = f"arms left out: {quoted} prints {counts[0]}, the name '{name}' states {named}"
        return
    if counts:
        out.add({"arms": counts[0]}, Derivation.STATED, f"arms {counts[0]} as printed in {quoted}")
    elif named is not None:
        out.add({"arms": named}, Derivation.STATED, f"arms {named} as named in the manufacturer's title '{name}'")


def derive_fields(category: str, fields: dict, unmapped: dict[str, str], name: str | None,
                  typed_from: Mapping[str, str] | None = None) -> Derived:
    """The fields a record's typed values do not state but its raw pairs or the manufacturer's title (`name`) do, each filed with how it
    was obtained and a note (`Derived`), and the typed fields another statement on the record contradicts, left out (`Derived.left_out`,
    `Derived.restored`). Never overrides a typed value with another. Assumes `unmapped` holds the pairs `normalise_record` left raw,
    `typed_from` the pairs it read the record from (None when the parser keeps none: a typed field is then compared as its value) and
    `name` the product name the manufacturer prints, or None. Changes neither `fields` nor `unmapped`.

    A propeller: its diameter, pitch and blades statement by statement (`_derive_size`): the typed lines, each size line's printed size
    ('Prop Size: 5x4.3x3') and the title's ('HQProp T3.6X3X3 ...' is 3.6 x 3 x 3), each the span its printing stands for; a field whose
    statements agree is filed (a typed value stays, else the size line's, else the title's, stated), one on which two disagree is left
    out with a note naming both ('Pitch: 7.5mm' beside the title 'HQ 11X7.5X3 Macroquad Prop'). A code, dimensions and a form whose
    decimal points were dropped read nothing ('12x08x3', and a size line 'T36X3X3' beside that title, which prints its figures with the
    point), and neither does a title that prints two sizes ('18x6 18x8 18x10') nor a size line of one length ('Size: 9"', which names no
    dimension), nor size lines that print two sizes. One propeller's mass from a weight given for several pieces ('15.2g (4pcs)'), divided
    (computed), never from a blade's weight (`component_weight`); its pack count from the title ('(2CW+2CCW)' is 4, the counts added:
    computed; '(2CCW)', '1CW or 1CCW' and '4PCS' are stated), unless a raw line gives a figure for one blade ('Weight(Single Blade):
    27.5g' beside T-Motor's 'FA15.2*5 Prop-2PCS/PAIR'): then the title's pieces may be blades and no pack count is read. A battery: its
    chemistry as named in the title (stated), only where the record is a pack (`_derive_battery`). An ESC: its channel count as its current lines print it beside the per-channel figure
    ('Continuous Current: 60A * 4', stated; `_derive_esc_channels`), else as its name states it ('4-in-1' is 4, 'Single ESC' 1). A frame: its
    arm count as its lines print it ('4x Arms'), else as its name states it (quad 4, hexa 6; `_derive_frame_arms`). Any part: a note on its weight lines (`_derive_mass_notes`): the line its mass was read
    from and the lines that stay raw beside it ('Weight Excluding Cables: 97g' beside 'Weight Including Cables: 128g'), or why no mass
    is filed (statements that disagree, a weight without the cables only). Nothing else is worked out: a voltage gives no cell count on
    any part (`cells_range`)."""
    out = Derived()
    if category == "propeller":
        _derive_propeller(out, fields, unmapped, name, typed_from)
    elif category == "battery":
        _derive_battery(out, fields, name)
    elif category == "esc":
        _derive_esc_channels(out, fields, unmapped, name, typed_from)
    elif category == "frame":
        _derive_frame_arms(out, fields, unmapped, name, typed_from)
    _derive_mass_notes(out, category, fields, typed_from)
    _derive_line_notes(out, category, fields, typed_from)
    return out


THRUST_COLS = {
    "throttle_pct": ["throttle", "throttle (%)", "throttle%", "thr"],
    "thrust_g": ["thrust", "thrust (g)", "thrust(g)", "thrust g", "pull"],
    "current_a": ["current", "current (a)", "amps", "a", "current(a)"],
    "power_w": ["power", "power (w)", "watts", "w", "power(w)", "input power"],
    "rpm": ["rpm", "speed", "rpm (r/min)", "speed (rpm)"],
    "voltage_v": ["voltage", "voltage (v)", "v", "volt"],
    "efficiency_g_w": ["efficiency", "efficiency (g/w)", "g/w", "eff", "efficiency(g/w)"],
    "prop": ["prop", "propeller", "props"],
}


def thrust_column(header: str) -> str | None:
    h = re.sub(r"\s+", " ", header.strip().lower())
    for field, syns in THRUST_COLS.items():  # exact matches first
        if h in syns:
            return field
    best: tuple[int, str] | None = None
    for field, syns in THRUST_COLS.items():  # then the longest prefix match, short tokens excluded
        for x in syns:
            if len(x) >= 4 and h.startswith(x) and (best is None or len(x) > best[0]):
                best = (len(x), field)
    return best[1] if best else None
