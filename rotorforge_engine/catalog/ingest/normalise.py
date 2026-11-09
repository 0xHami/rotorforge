"""Turn published strings into typed fields: unit parsing, key synonyms, size codes.

Every parser (HTML, PDF, image transcription, calculator read-out) produces raw
key/value strings; this module maps them onto the schema's field names and units.
Anything it cannot map is kept under `raw` so nothing is silently dropped.
"""
from __future__ import annotations

import re

# canonical field <- list of lower-case synonyms seen on manufacturer pages
SYNONYMS: dict[str, list[str]] = {
    "kv": ["kv", "kv value", "motor kv", "kv (rpm/v)", "rpm/v", "kv rating"],
    "mass_g": ["weight", "weight (g)", "motor weight", "weight(g)", "net weight", "mass", "weight incl. cables", "weight(incl. cable)", "weight (excluding cable)"],
    "max_current_a": ["max current", "max. current", "maximum current", "max continuous current", "maximum continuous current", "max current (a)", "continuous current", "max.continuous current", "peak current", "max current(180s)", "max current (60s)"],
    "max_power_w": ["max power", "max. power", "maximum power", "max power (w)", "max continuous power", "maximum continuous power", "peak power"],
    "rm_ohm": ["internal resistance", "resistance", "rm", "winding resistance", "phase resistance", "internal resistance (mω)", "internal resistance(mω)"],
    "io_a": ["no load current", "no-load current", "io", "idle current", "no load current (a)", "no load current@10v"],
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
    "mcu": ["mcu", "processor", "chip", "main controller"],
    "imus": ["imu", "gyro", "gyroscope", "imu sensor"],
}

_REVERSE = {syn: field for field, syns in SYNONYMS.items() for syn in syns}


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
    k = re.sub(r"\s+", " ", key.strip().lower().rstrip(":")).strip()
    k = re.sub(r"[*†‡]+$", "", k).strip()  # footnote marks: "Maximum Continuous Current*"
    if category:
        for amb, by_cat in AMBIGUOUS.items():
            if (k == amb or k.startswith(amb)) and category in by_cat:  # "Peak Current(180s)" on a motor page
                return by_cat[category]
    if k in _REVERSE:
        return _REVERSE[k]
    for syn, field in sorted(_REVERSE.items(), key=lambda kv: -len(kv[0])):  # longest synonym first
        if k.startswith(syn):
            if any(bad in k for bad in _NOT_THIS.get(field, ())):
                return None
            return field
    return None


_INCH = re.compile(r'(\d{1,2}(?:\.\d+)?)\s*(?:"|”|in\b|inch|-inch|″)', re.IGNORECASE)


def prop_inches(s: str) -> list[float]:
    """Propeller diameters written with an inch mark: '27.5" x 8.9' -> [27.5]; 'Up to 30.5"-TP (24.5"-DP Maximum on 14S)' -> [30.5, 24.5].
    The pitch after the x and the cell count are not sizes."""
    return [float(x) for x in _INCH.findall(s)]


_NUM = r"(-?\d+(?:[.,]\d+)?)"


def number(s: str) -> float | None:
    m = re.search(_NUM, s.replace(" ", "").replace(" ", ""))
    if not m:
        return None
    return float(m.group(1).replace(",", "."))


def numbers(s: str) -> list[float]:
    return [float(x.replace(",", ".")) for x in re.findall(_NUM, s)]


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


def normalise_record(raw: dict[str, str], category: str | None = None) -> tuple[dict, dict[str, str]]:
    """Map raw key/value strings to typed schema fields. Returns (fields, unmapped)."""
    fields: dict = {}
    unmapped: dict[str, str] = {}
    for k, v in raw.items():
        f = canonical_key(k, category)
        if f is None:
            unmapped[k] = v
            continue
        if f in ("kv", "mass_g", "max_current_a", "max_power_w", "io_a", "shaft_mm", "capacity_mah", "c_rating_cont",
                 "c_rating_burst", "wheelbase_mm", "max_prop_in", "cont_current_a", "burst_current_a", "uarts", "motor_outputs"):
            n = number(v)
            if n is not None:
                fields[f] = n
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
        elif f == "imus":
            fields["imus"] = [x.strip() for x in re.split(r"[,/+&]", v) if x.strip()]
        else:
            unmapped[k] = v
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
