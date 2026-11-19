"""Turn published strings into typed fields: unit parsing, key synonyms, size codes.

Every parser (HTML, PDF, image transcription, calculator read-out) produces raw
key/value strings; this module maps them onto the schema's field names and units.
Anything it cannot map is kept under `raw` so nothing is silently dropped.
"""
from __future__ import annotations

import re

from ...schema.components import CATEGORY_MODEL, Category

# canonical field <- list of lower-case synonyms seen on manufacturer pages
SYNONYMS: dict[str, list[str]] = {
    "kv": ["kv", "kv value", "motor kv", "kv (rpm/v)", "rpm/v", "kv rating"],
    "mass_g": ["weight", "weight (g)", "motor weight", "weight(g)", "net weight", "mass", "weight incl. cables", "weight(incl. cable)", "weight (excluding cable)"],
    "max_current_a": ["max current", "max. current", "maximum current", "max continuous current", "maximum continuous current", "max current (a)", "continuous current", "max.continuous current", "peak current", "max current(180s)", "max current (60s)"],
    "max_power_w": ["max power", "max. power", "maximum power", "max power (w)", "max continuous power", "maximum continuous power", "peak power"],
    "rm_ohm": ["internal resistance", "resistance", "rm", "winding resistance", "phase resistance", "internal resistance (mω)", "internal resistance(mω)"],
    "io_a": ["no load current", "no-load current", "io", "idle current", "no load current (a)", "no load current@10v"],
    "io_at_v": ["no-load volts"],  # iFlight's iPower motor pages: the no-load test voltage as a key of its own beside the current
    "cells": ["lipo cells", "cells", "battery cells", "voltage range", "recommended lipo", "rated voltage", "lipo", "input voltage", "operating voltage", "voltage"],
    "shaft_mm": ["shaft diameter", "shaft", "shaft dia", "motor shaft", "shaft size"],
    "stator": ["stator size", "stator", "stator dimensions", "stator diameter x height"],
    "prop_max_only": ["propeller blade size", "max propeller size", "maximum propeller", "propeller size (max)"],
    "mount_patterns": ["mounting holes", "mount pattern", "mounting pattern", "bolt pattern", "motor mounting holes", "mounting hole", "mount holes"],
    "prop_range": ["recommended prop", "recommended propeller", "prop size", "propeller", "suitable prop", "prop", "compatible propellers"],
    "capacity_mah": ["capacity", "capacity (mah)", "nominal capacity", "battery capacity"],
    "c_rating_cont": ["discharge rate", "c rating", "continuous discharge", "discharge rate (c)", "max continuous discharge", "continuous discharge rate"],
    "c_rating_burst": ["burst discharge", "burst rate", "max burst discharge", "peak discharge", "burst (c)"],
    "connector": ["connector", "plug", "discharge plug", "discharge connector", "connector type", "main connector"],
    "dims": ["size", "dimensions", "dimension", "size (mm)", "dimensions (mm)", "size(mm)"],
    "wheelbase_mm": ["wheelbase", "wheel base", "motor to motor", "wheelbase (mm)", "wheelbase(mm)"],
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
}


# keys that look like a synonym's prefix but mean something else (learned on real pages: KDE Direct, 2026-10-10)
_NOT_THIS = {
    "shaft_mm": ("length",),  # "Shaft Length" is not the shaft diameter
    "stator": ("pole", "poles"),  # "Stator Poles" is a winding count, not a size
    "mass_g": ("rotor inertia",),
    "uarts": ("baud",),  # "UART baudrate: 38400 default" (Matek's GNSS pages) is a line speed, not a UART count
}


def canonical_key(key: str, category: str | None = None) -> str | None:
    """The field a published key names, or None for a key that names none: the category's meaning of an ambiguous key, a synonym,
    else the longest synonym the key starts with (never for `_EXACT_ONLY` fields or a `_NOT_THIS` key). A `_SCOPED` synonym names its
    field only for a part whose model holds it ('Barometer' is has_baro on a flight controller and no key on a GPS module)."""
    k = re.sub(r"\s+", " ", key.strip().lower().rstrip(":")).strip()
    k = re.sub(r"[*†‡]+$", "", k).strip()  # footnote marks: "Maximum Continuous Current*"
    if category:
        for amb, by_cat in AMBIGUOUS.items():
            if (k == amb or k.startswith(amb)) and category in by_cat:  # "Peak Current(180s)" on a motor page
                return by_cat[category]
    if k in _REVERSE:
        return _REVERSE[k] if _holds(k, _REVERSE[k], category) else None
    for syn, field in sorted(_REVERSE.items(), key=lambda kv: -len(kv[0])):  # longest synonym first
        if k.startswith(syn) and field not in _EXACT_ONLY:
            if any(bad in k for bad in _NOT_THIS.get(field, ())) or not _holds(syn, field, category):
                return None
            return field
    return None


_INCH = re.compile(r'(\d{1,2}(?:\.\d+)?)\s*(?:"|”|in\b|inch|-inch|″)', re.IGNORECASE)


def prop_inches(s: str) -> list[float]:
    """Propeller diameters written with an inch mark: '27.5" x 8.9' -> [27.5]; 'Up to 30.5"-TP (24.5"-DP Maximum on 14S)' -> [30.5, 24.5].
    The pitch after the x and the cell count are not sizes."""
    return [float(x) for x in _INCH.findall(s)]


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
    """The first figure in `s`, spaces removed first ('1 350' reads 1350) once each comma followed by a space is set apart as a
    list separator ('540, 555 and other' reads 540); None when there is none."""
    m = re.search(_NUM, _LIST_COMMA.sub(";", s).replace("\u2009", "").replace(" ", ""))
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


def _pair_io_voltage(fields: dict, unmapped: dict[str, str], pair_volts: float | None, volt_keys: dict[str, str]) -> None:
    """Set `io_at_v` beside the record's no-load current (CAT-037): the voltage the current's own key or value states and the
    figures with a volt unit in the page's no-load voltage keys ('No-load volts: 20V') must name one figure between them. Two
    different figures, a voltage key without a current, or one whose value carries no volt unit give no `io_at_v`, and the
    voltage keys stay among the unmapped strings."""
    stated = {pair_volts} if pair_volts is not None else set()
    for v in volt_keys.values():
        stated |= {_figure(m.group(1)) for m in _VOLTS.finditer(v)}
    if "io_a" in fields and len(stated) == 1:
        fields["io_at_v"] = stated.pop()
    else:
        unmapped.update(volt_keys)


def cells_range(s: str) -> tuple[int, int] | None:
    """'3-6S', '4S-6S', '6S', '12S only', '22.2V (6S)' -> (min, max)."""
    u = s.upper()
    m = re.search(r"(\d{1,2})\s*S?\s*(?:-|~|TO|–)\s*(\d{1,2})\s*S", u)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return min(a, b), max(a, b)
    m2 = re.findall(r"(\d{1,2})\s*S\b", u)
    if m2:
        vals = [int(x) for x in m2]
        return min(vals), max(vals)
    v = numbers(s)
    if "V" in s.upper() and v:
        est = [round(x / 3.7) for x in v if x > 3]
        if est:
            return min(est), max(est)
    return None


def stator_from_code(s: str) -> tuple[float, float] | None:
    """'2306', '2306.5', '22x06', '28x07', '5008' -> (diameter_mm, length_mm)."""
    m = re.search(r"(\d{2})\s*[x×]\s*(\d{1,2}(?:\.\d)?)", s)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"\b(\d{2})(\d{2})(?:\.(\d))?\b", s)
    if m:
        return float(m.group(1)), float(m.group(2) + ("." + m.group(3) if m.group(3) else ""))
    return None


def mount_pattern(s: str) -> list[str]:
    """'16x16mm', '16*16 M3', '9x9 / 12x12' -> ['16x16', ...]."""
    out = []
    for a, b in re.findall(r"(\d{1,2}(?:\.\d)?)\s*[x×*]\s*(\d{1,2}(?:\.\d)?)", s):
        out.append(f"{a}x{b}")
    return out


def prop_size(s: str) -> tuple[float, float, int] | None:
    """'5.1x4.6x3', '5146', '21x6.3', 'P21*6.3', '7040' -> (diameter_in, pitch_in, blades)."""
    m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*[x×*]\s*(\d{1,2}(?:\.\d+)?)(?:\s*[x×*]\s*(\d))?", s)
    if m:
        return float(m.group(1)), float(m.group(2)), int(m.group(3) or 2)
    m = re.search(r"\b(\d)(\d)(\d{2})\b", s)  # 5146 -> 5.1 x 4.6, 7040 -> 7.0 x 4.0
    if m:
        return float(m.group(1) + "." + m.group(2)), float(m.group(3)[0] + "." + m.group(3)[1]), 3 if s.lower().endswith("3") else 2
    return None


def dims_mm(s: str) -> tuple[float, float, float] | None:
    n = numbers(s)
    if len(n) >= 3:
        return n[0], n[1], n[2]
    return None


def to_milliohm_if_needed(value: float, text: str) -> float:
    """Resistance strings: return ohms. 'mΩ' or values > 5 are treated as milliohms."""
    t = text.lower()
    if "mω" in t or "mohm" in t or "milli" in t or value > 5:
        return value / 1000.0
    return value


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
    """Map raw key/value strings to typed schema fields. Returns (fields, unmapped). A motor's no-load current takes its test
    voltage from the same page only (`_pair_io_voltage`): its own key or value, or the page's no-load voltage key. A statement a
    field holds only in part stays in unmapped as well: a barometer's part name or any value `baro_fact` does not read (has_baro
    holds the fact only), and an IMU statement with a remark in brackets. A caller that files the fields keeps the unmapped
    statements beside them, so the record still carries what the field does not hold."""
    fields: dict = {}
    unmapped: dict[str, str] = {}
    motor = category in (None, "motor")
    io_pair_volts: float | None = None  # the voltage the key or value that gave io_a states
    io_volt_keys: dict[str, str] = {}  # the page's no-load voltage keys ("No-load volts: 20V")
    for k, v in raw.items():
        f = canonical_key(k, category)
        if f is None or (f == "io_at_v" and not motor):  # a no-load voltage is a motor figure
            unmapped[k] = v
            continue
        if f == "io_at_v":
            io_volt_keys[k] = v
            continue
        if f in ("kv", "mass_g", "max_current_a", "max_power_w", "io_a", "shaft_mm", "capacity_mah", "c_rating_cont",
                 "c_rating_burst", "wheelbase_mm", "max_prop_in", "cont_current_a", "burst_current_a", "uarts", "motor_outputs"):
            n = number(v)
            if n is not None:
                fields[f] = n
                if f == "io_a":  # the test voltage travels with the current of the same pair
                    io_pair_volts = io_test_voltage(k, v)
        elif f == "rm_ohm":
            n = number(v)
            if n is not None:
                fields[f] = to_milliohm_if_needed(n, v)
        elif f == "cells":
            r = cells_range(v)
            if r:
                fields["cells_min"], fields["cells_max"] = r
        elif f == "stator":
            r = stator_from_code(v)
            if r:
                fields["stator_dia_mm"], fields["stator_len_mm"] = r
        elif f in ("mount_patterns", "motor_mount_patterns"):
            pats = mount_pattern(v)
            if pats:
                fields[f] = pats
            m = re.search(r"\bM(\d(?:\.\d)?)\b", v.upper())
            if m:
                fields["mount_screw"] = "M" + m.group(1)
        elif f == "mount_mm":
            pats = mount_pattern(v)
            if pats:
                fields["mount_mm"] = pats[0]
        elif f in ("prop_range", "prop_max_only"):
            inches = prop_inches(v)
            if inches and re.search(r"\d\s*(?:-|–|~|to)\s*\d", v):  # "5 - 5.1 inch": the whole range, not only the number before the mark
                ns = [x for x in numbers(v) if 1 <= x <= 60]
            elif inches:
                ns = inches
            else:
                sizes = re.findall(r"(\d{1,2}(?:\.\d+)?)\s*[x×*]\s*\d", v)  # '21x6.3', '5.1x4.6x3': the diameter before the x
                ns = [float(x) for x in sizes] or [x for x in numbers(v) if 1 <= x <= 60]
            if ns:
                # several keys may speak about propellers; the record keeps the widest range they describe
                fields["prop_min_in"] = min(fields["prop_min_in"], min(ns)) if "prop_min_in" in fields else min(ns)
                fields["prop_max_in"] = max(fields.get("prop_max_in", 0.0), max(ns))
        elif f == "connector":
            fields["connector"] = v.strip().upper().replace("XT-", "XT")
        elif f == "dims":
            d = dims_mm(v)
            if d:
                fields["dims"] = {"l_mm": d[0], "w_mm": d[1], "h_mm": d[2]}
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
    if motor:
        _pair_io_voltage(fields, unmapped, io_pair_volts, io_volt_keys)
    return fields, unmapped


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
