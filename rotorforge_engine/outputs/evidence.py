"""Evidence bundle per build (OUT-023): every number a build reports, traced to where it came from.

`evidence_bundle(result, catalogue, policy, requirement, ...)` turns an engine result (a Build or a Refusal) into one JSON-ready
dict; `to_markdown(bundle)` renders the same content for people; `python -m rotorforge_engine.outputs.evidence` runs the engine
on a requirement profile and writes both. Contents:

- the requirement, field by field: stated in the profile (the profile file is the source), derived by the schema, or the
  schema's default for a blank field;
- the build's parts by role and bucket (aircraft, ground kit, fleet), every spec field with value, unit, source URL, publisher
  and publisher class, licence, derivation and read date from the catalogue's provenance and sources; a field without reliable
  provenance is flagged; the fields an UNVERIFIED proof found absent are listed on their part with the proofs;
- the mass table, each line with the field or the policy values behind it (the wiring and hardware line with the masses and the
  motor current its terms read);
- every figure of `Build.performance` with its computation (the rotor path, table, model or fallback, with the rotor notes; the
  propeller coefficients from the record or calibrated from a named table of the motor; the fallback figure of merit from the
  diameter table and the pitch factor; the ESC's series resistance from its record or eCalc's class table; the one full-throttle
  point at the loaded pack that every full-throttle figure reads, with the figure that gives it, the loaded voltage and currents and
  the rpm with its source), the part fields it read (a field the record does not state is marked absent, never
  unsourced, with what the computation uses in its place), the policy values it read (key, value, meaning, profile or override)
  and the derived margins with their origin;
- requirement checks, compatibility proofs with the fields each compares (a radio link with its reach, the limit that sets it
  and every figure of its budget; a closed link's stated range less the fade margin), confidence (each figure of the Monte Carlo
  with its own computation), costs; a receiver or VTX the build takes from its stack (ENG-140) is read under the stack
  ('stack.receiver.sensitivity_dbm'), where the parts section lists its fields;
- the margin regime the result stored (profile, values, overrides and the derived margins with their origin), compared with
  what the engine gives again;
- cross-checks: the residual summary of the build's propeller size class from the saved validation reports (a report with
  numeric class bounds, one whose class labels are read from the producer's bins or their own words and checked against the
  report's own rows, and a propulsion residual report of physics/validation.py), the saved eCalc results whose motor, propeller
  and pack match the build's parts (and how they matched), a saved simulator report whose layout and frame model are this
  build's;
- the run's hashes and the command that reproduces the bundle.

A refusal's bundle carries the constraint, what was asked, what is possible, what to relax and the profile under which the
request passes, and the nearest build evaluated again with the same evidence (its failing checks carry their numbers).

The rule the bundle keeps: every number names its source, its policy key or the computation that produced it. A JSON object
explains the numbers inside it when it carries a `source` naming a document (`url`, `path` or `source_id`), a `policy_key`
that is a Policy field, or a non-empty `computation`; a section whose figures have different computations gives each figure
its own. `unexplained_numbers` walks the bundle; a number it finds is listed under `unexplained`, never dropped. A requirement
passed in memory, with no profile file, names no document: its fields say they were stated by the caller.

The figures come from the engine itself: the stored selection is evaluated again (`search.evaluate`, as `Engine.reevaluate`
does) and each entry is compared with the result (`recomputed_equal` on each figure, check, proof, mass line and confidence
figure; the entries only the re-evaluation gives are listed beside them); a refusal's nearest build is compared with the
refusal's own summary of it, and the run's hashes with `Engine.run_meta` on the same inputs. Every comparison that fails is
listed under `not_reproduced` with both values, a record (a check, a proof, a mass line, the run) key by key. A number that
counts a figure no record states as zero (a part's mass, an avionics part's power, the motor's maximum current in the wiring
and hardware mass, the motor's max_current_a in the Monte Carlo's thermal check) is listed under `absent_as_zero`, and the
bundle never calls such a build fully sourced. The engine constants a computation names (the ESC's series resistance on the
rotor unit, solver bounds, uncertainties, the fallback rpm droop, the table density, the default seed) are read from the engine
objects, never copied; a formula the bundle can evaluate (the full-throttle thrust, loaded voltage and rpm, the ESC's resistance,
a part's, the fibre kit's, a frame specification's and the wiring and hardware mass line, a calibrated coefficient, the fallback
figure of merit, a radio link's budget) carries its own value beside the engine's.

Saved inputs (eCalc results, validation reports, a simulator report) that do not parse or do not have the expected shape are
listed with the reason; they never stop the run. Pure: no web, database or LLM dependency; files are read only by the loaders
and the CLI.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import math
import re
import shlex
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import margins as margins_mod
from ..assembly import EQUIPMENT_ITEM, TETHER_ITEM, esc_resistance, fibre_payout
from ..calculator_check import SIZE_CLASSES as CALCULATOR_SIZE_CLASSES
from ..calculator_check import chemistry_of
from ..catalog.ingest.calc_match import BRAND_ALIASES, brand_key, kv_agrees, marks_agree, motor_key, record_key, series_agrees
from ..catalog.store import Catalogue
from ..compat.links import CONTROL, CONTROL_VIDEO, LINK_INTERFACES, RF_BACKUP, VIDEO, LinkCheck, mission_links
from ..engine import Engine, _summary
from ..optimise import AvionicsPlan, Candidate, evaluate
from ..physics import FullThrottle, air_density, hover_state
from ..physics import atmosphere as atmosphere_mod
from ..physics import performance as performance_mod
from ..physics.atmosphere import G, speed_of_sound_ms
from ..physics.battery import V_NOM_PER_CELL
from ..physics.link import SPEED_OF_LIGHT_MS, dbm_from_mw
from ..physics.motor import MotorModel, esc_class_resistance
from ..physics.performance import cruise_power_w, pack_supply, rating_supply
from ..physics.propeller import calibrate_from_table, fallback_fm, pitch_factor, typical_ct0
from ..physics.rotor import TABLE_RHO, FigurePoint, published_maximum
from ..physics.validation import DIAMETER_CLASSES
from ..policy import Policy
from ..roles import role_of_words
from ..schema import Build, ConfidenceBreakdown, FibreKit, MassItem, Part, Proof, ProofState, Refusal, RequirementSet
from ..schema.components import Battery, ComponentBase, Motor, Powertrain, Propeller, Stack, ThrustTable
from ..schema.provenance import _BASE_UNCERTAINTY, _DERIVATION_PENALTY, FieldProvenance, PublisherClass, is_reliable, relative_uncertainty

BUNDLE_FORMAT = "rotorforge.evidence/1"
ECALC_FORMAT = "rotorforge.ecalc_result/1"


# --------------------------------------------------------------------------------------------------------------- engine constants
# Read from the engine each time a bundle is made, so the text names what the engine runs now; never copied into a string.
def discharge_steps() -> int:
    """The state-of-charge steps the mission discharge integrates (the `steps` default of physics/performance.py _discharge)."""
    return int(inspect.signature(performance_mod._discharge).parameters["steps"].default)


def fallback_rpm_droop() -> float:
    """The full-throttle rpm per RPM/V and per volt of a motor without a DC model (MotorModel.max_rpm_at_voltage at 1 RPM/V, 1 V
    and no torque): the loaded-droop factor of the fallback."""
    return float(MotorModel(kv=1.0).max_rpm_at_voltage(1.0, lambda _rpm: 0.0))


def climb_solver_cap_ms() -> float:
    """The climb-rate bisection's upper bound (physics/performance.py CLIMB_SOLVER_CAP_MS)."""
    return float(performance_mod.CLIMB_SOLVER_CAP_MS)


def altitude_solver_cap_m() -> float:
    """The ceiling bisection's upper bound (physics/atmosphere.py ALTITUDE_SOLVER_CAP_M)."""
    return float(atmosphere_mod.ALTITUDE_SOLVER_CAP_M)


# --------------------------------------------------------------------------------------------------------------- loaders
@dataclass(frozen=True)
class LoadedFile:
    """A JSON file as read: the path as given, the sha256 of its bytes and the parsed content. `error` says why a file read
    leniently did not parse (its `data` is then None)."""

    path: str
    sha256: str
    data: Any
    error: str | None = None


def load_json_file(path: str | Path, *, strict: bool = True) -> LoadedFile:
    """Read one JSON file. Assumes UTF-8 JSON; the sha256 is over the bytes on disk. `strict=False` returns a file whose bytes
    are not UTF-8 JSON with `data` None and the parse error in `error` instead of raising (a saved cross-check input)."""
    raw = Path(path).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if strict:
        return LoadedFile(str(path), sha, json.loads(raw))
    try:
        return LoadedFile(str(path), sha, json.loads(raw))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        return LoadedFile(str(path), sha, None, f"not valid UTF-8 JSON: {e}")


def load_json_dir(path: str | Path, pattern: str = "*.json") -> list[LoadedFile]:
    """Every top-level file matching `pattern` in a directory, sorted by name (subdirectories are not read). A file that does
    not parse is kept, with `data` None and the reason in `error`, so the cross-check lists it."""
    return [load_json_file(p, strict=False) for p in sorted(Path(path).glob(pattern)) if p.is_file()]


def _map(v: Any) -> Mapping[str, Any]:
    """A saved input's object, or an empty one when the value is not a JSON object (a malformed file never raises)."""
    return v if isinstance(v, Mapping) else {}


def _list(v: Any) -> list[Any]:
    """A saved input's array, or an empty one when the value is not a JSON array."""
    return v if isinstance(v, list) else []


def _text(v: Any) -> str | None:
    """A saved input's string, or None when the value is not a string."""
    return v if isinstance(v, str) else None


# --------------------------------------------------------------------------------------------------------------- units
_UNIT_EXACT: dict[str, str] = {
    "kv": "RPM/V", "rm_ohm": "ohm", "cells": "cells", "cells_min": "cells", "cells_max": "cells", "blades": "blades", "prop_blades": "blades",
    "arms": "arms", "channels": "channels", "uarts": "UARTs", "motor_outputs": "outputs", "can_ports": "ports", "csi_ports": "ports",
    "usb_ports": "ports", "tops": "TOPS", "ct0": "dimensionless", "cp0": "dimensionless", "j_curve": "dimensionless", "ct_curve": "dimensionless",
    "cp_curve": "dimensionless", "c_rating_cont": "C", "c_rating_burst": "C", "cycle_life": "cycles", "units_per_pack": "units per pack",
    "fibre_g_per_m": "g/m", "ir_mohm_per_cell": "mOhm per cell", "v_nom_per_cell": "V per cell", "v_max_per_cell": "V per cell",
    "v_min_per_cell": "V per cell", "mass_g_each": "g each", "rpm": "rpm", "throttle_pct": "%", "efficiency_g_w": "g/W", "input_v_min": "V",
    "input_v_max": "V", "power_w_typ": "W", "power_w_max": "W", "awg_min": "AWG", "awg_max": "AWG", "mount_patterns": "mm",
    "motor_mount_patterns": "mm", "mount_mm": "mm", "stack_mounts": "mm", "temperature_c": "°C", "altitude_m": "m",
    "rotors": "rotors", "hover_throttle_fraction": "fraction of derated maximum thrust", "hover_duty": "fraction of the ESC input voltage",
    "twr_derated": "ratio", "twr_published": "ratio",
    "cruise_authority": "ratio", "tip_mach": "Mach", "efficiency_g_per_w": "g/W", "landing_cell_v": "V per cell", "design_life_flights": "flights",
    "packs_over_life": "packs", "pack_cycle_life": "cycles", "mission_minutes": "min", "cg_offset_mm_full": "mm", "cg_offset_mm_empty": "mm",
    "quantity": "units", "sorties_per_day": "sorties", "technicians": "technicians", "hover_share": "fraction", "payload_kg": "kg", "pack_v_nom": "V",
    "power_mw_max": "mW",
}
_UNIT_SUFFIX: tuple[tuple[str, str], ...] = (
    ("_dbm", "dBm"), ("_dbi", "dBi"),
    ("_mah", "mAh"), ("_mhz", "MHz"), ("_kmh", "km/h"), ("_wh", "Wh"), ("_usd", "USD"), ("_pct", "%"), ("_ohm", "ohm"), ("_mm", "mm"),
    ("_kg", "kg"), ("_km", "km"), ("_ms", "m/s"), ("_mw", "mW"), ("_min", "min"), ("_gb", "GB"), ("_in", "in"), ("_g", "g"), ("_m", "m"),
    ("_a", "A"), ("_v", "V"), ("_w", "W"), ("_c", "°C"), ("_s", "s"),
)


def unit_for(name: str) -> str | None:
    """The unit a field or figure name carries (the schema's suffix convention, with the exceptions listed); None when it has none."""
    if name in _UNIT_EXACT:
        return _UNIT_EXACT[name]
    for suffix, unit in _UNIT_SUFFIX:
        if name.endswith(suffix):
            return unit
    return None


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _units_of(value: Any) -> dict[str, str | None] | None:
    """Units by key for a structured value (dimensions, BEC outputs): the keys of its dicts with numeric values."""
    rows = value if isinstance(value, list) else [value]
    keys: dict[str, str | None] = {}
    for row in rows:
        if isinstance(row, dict):
            for k, v in row.items():
                if _is_number(v):
                    keys[k] = unit_for(k)
    return keys or None


# --------------------------------------------------------------------------------------------------------------- the walker
def _explains(obj: Mapping[str, Any]) -> bool:
    src = obj.get("source")
    if isinstance(src, Mapping) and any(isinstance(src.get(k), str) and src.get(k) for k in ("url", "path", "source_id")):
        return True
    key = obj.get("policy_key")
    if isinstance(key, str) and key in Policy.model_fields:
        return True
    comp = obj.get("computation")
    if isinstance(comp, str) and comp.strip():
        return True
    return isinstance(comp, Mapping) and any(isinstance(comp.get(k), str) and comp.get(k) for k in ("formula", "path"))


def unexplained_numbers(obj: Any, path: str = "$", explained: bool = False) -> list[dict]:
    """Every number in `obj` that no enclosing object explains (a `source` naming a document, a `policy_key` that is a Policy
    field, or a `computation`), with its JSON path. An object marked `unsourced` is unexplained unless it explains itself: a
    computation further up explains its result, not an input that has no source. Booleans are not numbers. The `unexplained` key
    itself is skipped."""
    out: list[dict] = []
    if isinstance(obj, Mapping):
        here = _explains(obj) or (explained and not obj.get("unsourced"))
        for k, v in obj.items():
            if path == "$" and k == "unexplained":
                continue
            out += unexplained_numbers(v, f"{path}.{k}", here)
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out += unexplained_numbers(v, f"{path}[{i}]", explained)
    elif _is_number(obj) and not explained:
        out.append({"path": path, "value": obj})
    return out


# A comparison sets its flag on the entry it checks, and the entry carries what it was compared with under the flag's partner key:
# one value (a figure, a summary figure, a confidence input, an rpm), or a record compared key by key (a check, a proof, a mass line,
# the run, a per-check figure of the confidence).
_REPRODUCTION_FLAGS: tuple[tuple[str, str, str], ...] = (
    ("recomputed_equal", "recomputed_value", "The value the result carries against the value the engine gives again on the same selection, catalogue and policy"),
    ("formula_equal", "formula_value", "The engine's value against the formula the entry states, evaluated on the record's figures"),
)
# The key that names an entry (a performance figure, a part or summary field, a mass line, a check, a confidence input, a proof) and
# the keys that hold its own value; an entry with no name key is named by the last key of its path (run, full_throttle_rpm, score).
_NAME_KEYS = ("figure", "field", "item", "check", "input", "interface", "coefficient", "key", "policy_key")
_VALUE_KEYS = ("value", "mass_g", "rpm")
_NOT_COMPARED = frozenset({"computation", "note"})


def _entry_name(obj: Mapping[str, Any], path: str) -> str:
    named = next((obj[k] for k in _NAME_KEYS if isinstance(obj.get(k), str)), None)
    return named if named is not None else [s for s in re.split(r"[.\[\]]", path) if s][-1]


def _own(v: Any) -> Any:
    """A compared key's value as the entry holds it: the number an object carries as `value` (a check's margin), else the value."""
    return v.get("value") if isinstance(v, Mapping) and "value" in v else v


def not_reproduced(obj: Any, path: str = "$") -> list[dict]:
    """Every value the bundle compares that does not come out equal: the result's value against the selection evaluated again
    (`recomputed_equal` false) or the engine's value against the formula the entry states (`formula_equal` false). Each row gives
    the entry's JSON path, what it names, the entry's own value and the value it was compared with. A record compared key by key
    gives one row per key that differs, named `<entry>.<key>`: the entry's side is null when the result does not carry the entry,
    the other side null when the re-evaluation does not give it. A per-check figure of the confidence compares its `value` dict."""
    out: list[dict] = []
    if isinstance(obj, Mapping):
        for flag, other, how in _REPRODUCTION_FLAGS:
            if obj.get(flag) is not False:
                continue
            name, again = _entry_name(obj, path), obj.get(other)
            if isinstance(again, Mapping):
                mine = obj["value"] if isinstance(obj.get("value"), Mapping) else obj
                keys = [k for k in again if k not in _NOT_COMPARED]
                rows = [{"path": path, "name": f"{name}.{k}", "value": _own(mine.get(k)), "compared_with": again[k], "computation": f"{how} (key {k} of the entry at path)"}
                        for k in keys if not _equal(_own(mine.get(k)), again[k])]
                # a flag no single key accounts for keeps its row, both records whole: a comparison is never dropped
                out += rows or [{"path": path, "name": name, "value": {k: _own(mine.get(k)) for k in keys}, "compared_with": {k: again[k] for k in keys},
                                 "computation": f"{how} (the records at path)"}]
            else:
                out.append({"path": path, "name": name, "value": next((obj[k] for k in _VALUE_KEYS if k in obj), None), "compared_with": again,
                            "computation": f"{how} (see the entry at path)"})
        for k, v in obj.items():
            if path == "$" and k in ("unexplained", "not_reproduced"):
                continue
            out += not_reproduced(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out += not_reproduced(v, f"{path}[{i}]")
    return out


def _json_safe(obj: Any) -> Any:
    """JSON has no infinity or NaN: such a float is written as the string 'inf', '-inf' or 'nan' (a string is not a number)."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return "nan" if math.isnan(obj) else ("inf" if obj > 0 else "-inf")
    if isinstance(obj, Mapping):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


# --------------------------------------------------------------------------------------------------------------- provenance
def source_ref(cat: Catalogue, prov: FieldProvenance | None) -> tuple[dict | None, str | None]:
    """(reference, problem) for one field's provenance: the reference names the source document, its publisher and class,
    licence, derivation and read date; `problem` is None when the provenance comes from a reliable publisher class
    (`Catalogue.is_sourced`'s rule), else why it does not count as a source."""
    if prov is None:
        return None, "no provenance"
    s = cat.sources.get(prov.source_id)
    read = prov.retrieved_at or (s.retrieved_at if s is not None else None)
    ref: dict[str, Any] = {"source_id": prov.source_id, "derivation": prov.derivation.value, "read_date": read.isoformat() if read else None}
    if s is None:
        return ref, f"source {prov.source_id} is not in the catalogue's sources"
    ref.update({"url": s.url, "publisher": s.publisher, "publisher_class": s.publisher_class.value, "licence": s.licence.value})
    if s.title:
        ref["title"] = s.title
    if s.is_paid:
        ref["cost"] = s.cost.value
    if prov.note:
        ref["note"] = prov.note
    if prov.derived_from:
        ref["derived_from"] = list(prov.derived_from)
    if not is_reliable(s.publisher_class):
        return ref, f"publisher class {s.publisher_class.value} is not a reliable source"
    return ref, None


_PATTERN = re.compile(r"^\d+(\.\d+)?\s*[x×]\s*\d+(\.\d+)?$")


def _list_unit(leaf: str, value: list) -> str | None:
    """A list of numbers takes its field's unit; a list of strings only when every one is a spacing such as 16x16 (millimetres)."""
    if value and all(_is_number(x) for x in value):
        return unit_for(leaf)
    if value and all(isinstance(x, str) and _PATTERN.match(x.strip()) for x in value):
        return unit_for(leaf)
    return None


def _field_entry(cat: Catalogue, name: str, value: Any, prov: FieldProvenance | None, provenance_from: str) -> dict:
    ref, problem = source_ref(cat, prov)
    leaf = name.rsplit(".", 1)[-1]
    entry: dict[str, Any] = {"field": name, "value": value}
    if isinstance(value, (dict, list)) and _units_of(value):
        entry["units"] = _units_of(value)
    elif isinstance(value, list):
        entry["unit"] = _list_unit(leaf, value)
    elif isinstance(value, str) and leaf == "mount_mm":
        entry["unit"] = unit_for(leaf) if _PATTERN.match(value.strip()) else None
    else:
        entry["unit"] = unit_for(leaf) if _is_number(value) else None
    if problem is None:
        entry["source"] = ref
    else:
        entry["provenance"] = ref
        entry["unsourced"] = problem
    if provenance_from != name:
        entry["provenance_from"] = provenance_from
    return entry


def _table_entry(cat: Catalogue, name: str, table: ThrustTable) -> dict:
    """A thrust table as one field entry: its conditions and points under the table's own provenance."""
    d = table.model_dump(mode="json", exclude={"provenance"})
    d["points"] = [{k: v for k, v in p.items() if v is not None} for p in d["points"]]
    entry = _field_entry(cat, name, d, table.provenance, name)
    entry["units"] = {"voltage_v": "V", "prop_diameter_in": "in", "prop_pitch_in": "in", "prop_blades": "blades", "throttle_pct": "%",
                      "thrust_g": "g", "current_a": "A", "power_w": "W", "rpm": "rpm", "efficiency_g_w": "g/W"}
    entry.pop("unit", None)
    return entry


def part_fields(cat: Catalogue, comp: ComponentBase, prefix: str = "") -> list[dict]:
    """Every spec field of a component (`ComponentBase.spec_fields`) as an entry with its value, unit and source, flattening the
    parts a stack or a powertrain carries (`fc.mcu`, `motor.kv`). A nested field takes the nested record's own provenance, what
    `is_sourced` reads (CAT-049); one it does not carry is unsourced, never covered by an entry on the parent."""
    out: list[dict] = []
    dumped = comp.model_dump(mode="json")
    for name in comp.spec_fields():
        full = prefix + name
        attr = getattr(comp, name)
        if isinstance(attr, ComponentBase):
            out += part_fields(cat, attr, full + ".")
            continue
        if name == "thrust_tables":
            out += [_table_entry(cat, f"{full}[{i}]", t) for i, t in enumerate(attr)]
            continue
        out.append(_field_entry(cat, full, dumped[name], comp.provenance.get(name), full))
    return out


# --------------------------------------------------------------------------------------------------------------- proofs
# The fields each compatibility interface compares, as (role, field) pairs: a mirror of compat/rules.py. A role that the build
# carries inside a powertrain or a stack resolves to the nested part (motor, esc, flight_controller, propeller).
PROOF_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "Motor to frame arm": (("motor", "mount_patterns"), ("frame", "motor_mount_patterns")),
    "Propeller to motor": (("propeller", "mount"), ("motor", "prop_mount"), ("propeller", "bore_mm"), ("motor", "shaft_mm")),
    "Propeller size to motor": (("propeller", "diameter_in"), ("motor", "prop_min_in"), ("motor", "prop_max_in"), ("motor", "thrust_tables")),
    "Propeller size to motor, smallest": (("propeller", "diameter_in"), ("motor", "prop_min_in")),
    "Propeller to frame": (("propeller", "diameter_in"), ("frame", "max_prop_in")),
    "Propeller tip clearance": (("propeller", "diameter_in"), ("frame", "wheelbase_mm"), ("frame", "arms")),
    "Flight controller to frame": (("flight_controller", "mount_mm"), ("frame", "stack_mounts")),
    "Battery to motor": (("battery", "cells"), ("motor", "cells_min"), ("motor", "cells_max")),
    "Battery to esc": (("battery", "cells"), ("esc", "cells_min"), ("esc", "cells_max")),
    "Pack voltage to ESC": (("battery", "cells"), ("battery", "chemistry"), ("battery", "v_min_per_cell"), ("battery", "v_max_per_cell"),
                            ("esc", "input_v_min"), ("esc", "input_v_max")),
    "Battery to flight controller": (("battery", "cells"), ("flight_controller", "cells_min"), ("flight_controller", "cells_max"), ("flight_controller", "bec")),
    "Motor current to ESC": (("motor", "thrust_tables"), ("propeller", "ct0"), ("propeller", "cp0"), ("motor", "rm_ohm"), ("motor", "io_a"),
                             ("motor", "max_current_a"), ("esc", "cont_current_a")),
    "Full-throttle thrust": (("motor", "thrust_tables"), ("propeller", "ct0"), ("propeller", "cp0"), ("motor", "rm_ohm"), ("motor", "io_a"),
                             ("motor", "max_current_a")),
    "Flight controller motor outputs": (("flight_controller", "motor_outputs"),),
    "ESC channels": (("esc", "channels"),),
    "Pack discharge rating": (("battery", "c_rating_cont"), ("battery", "c_rating_burst"), ("battery", "capacity_mah")),
    "Full-throttle current": (("battery", "c_rating_burst"), ("battery", "c_rating_cont"), ("motor", "thrust_tables"), ("propeller", "ct0"), ("propeller", "cp0"),
                              ("motor", "max_current_a")),
    "Battery connector": (("battery", "connector"),),
    "PDB to battery": (("battery", "cells"), ("pdb", "cells_max")),  # ENG-150
    "Optical-flow navigation speed": (("rangefinder", "range_m"),),  # ENG-139
    "Rangefinder to flight controller": (("rangefinder", "interface"), ("flight_controller", "uarts"), ("flight_controller", "can_ports")),  # ENG-144
    "Optical-flow sensor to flight controller": (("optical_flow", "interface"), ("flight_controller", "uarts"), ("flight_controller", "can_ports")),
    "Current to PDB": (("pdb", "cont_current_a"),),
    "Hover current to motor rating": (("motor", "max_current_a"),),
    "Onboard computer to flight controller": (("flight_controller", "offboard_capable"), ("flight_controller", "firmware_support")),
    "Hexacopter firmware": (("flight_controller", "firmware_support"),),
    "Camera to video transmitter": (("camera", "system"), ("vtx", "system")),
    "Antenna to video transmitter": (("antenna", "connector"), ("vtx", "antenna_connector")),
    "Video transmitter to battery": (("vtx", "cells_max"), ("battery", "cells")),
    "Goggles to video system": (("vtx", "system"), ("goggles", "video_systems"), ("goggles", "protocol")),
    "Camera to frame cage": (("camera", "body_width_mm"), ("frame", "camera_width_mm")),
    "Camera to fibre kit": (("camera", "system"), ("camera", "interface"), ("fibre_kit", "video_in")),
    "Fibre kit to flight controller": (("fibre_kit", "control_out"),),
    "Fibre length to mission": (("fibre_kit", "length_m"),),
    "Monitor to fibre ground unit": (("fibre_kit", "ground_video_out"), ("monitor", "video_systems"), ("monitor", "protocol")),
    "Cargo release rating": (("release", "rated_load_kg"),),
    "Cameras to onboard computer": (("compute", "csi_ports"), ("cam_down", "interface"), ("cam_fwd", "interface")),
    "Receiver to radio handset": (("receiver", "protocol"), ("receiver", "band_mhz"), ("radio", "protocol"), ("radio", "bands_mhz"),
                                  ("receiver", "closed_link"), ("radio", "closed_link")),
    "Serial ports": (("flight_controller", "uarts"), ("gps", "interface"), ("flight_controller", "can_ports"), ("flight_controller", "firmware_support")),
    "GPS to flight controller": (("gps", "interface"), ("flight_controller", "uarts"), ("flight_controller", "can_ports"), ("flight_controller", "firmware_support")),
    "Camera to air unit": (("camera", "system"), ("camera", "interface"), ("receiver", "video_in")),
    "Handset screen": (("radio", "screen_in"),),
    # the receiver and VTX a stack carries (ENG-140): `board_<role>` is the part on the board whether or not a separate part fills the role
    "Receiver on the stack": (("stack", "receiver"),),
    "Video transmitter on the stack": (("stack", "vtx"),),
    "Power for the parts on the stack": (("board_receiver", "power_w"), ("board_vtx", "power_w"), ("esc", "bec"), ("flight_controller", "bec")),
    "Battery to frame bay": (("battery", "dims"), ("frame", "battery_bay")),
    "Frame takeoff mass rating": (("frame", "max_takeoff_mass_g"),),
    "Cargo to payload bay": (("frame", "payload_bay"),),
    "Cargo height to landing gear": (("frame", "landing_gear_height_mm"),),
    "Propeller tip speed": (("propeller", "diameter_in"),),
    "Centre of gravity": (),
    "Charger to battery": (("charger", "cells_max"), ("charger", "connectors"), ("battery", "cells"), ("battery", "connector")),
    "GPS / compass placement": (),
    # the radio links of compat/links.py (PHY-014): the budget's figures and the makers' stated ranges; a link the re-evaluation gives
    # names the fields it read and the ones it found absent from the link itself (link_fields), with an antenna's gain in place of
    # the transmitter's own when one is fitted
    "Control link range": (("radio", "power_mw_max"), ("radio", "antenna_gain_dbi"), ("radio", "max_range_km"), ("receiver", "sensitivity_dbm"),
                           ("receiver", "antenna_gain_dbi"), ("receiver", "max_range_km"), ("receiver", "band_mhz")),
    "RF backup link range": (("radio", "power_mw_max"), ("radio", "antenna_gain_dbi"), ("radio", "max_range_km"), ("receiver", "sensitivity_dbm"),
                             ("receiver", "antenna_gain_dbi"), ("receiver", "max_range_km"), ("receiver", "band_mhz")),
    "Video link range": (("vtx", "power_mw_max"), ("vtx", "antenna_gain_dbi"), ("antenna", "gain_dbi"), ("vtx", "band_mhz"), ("vtx", "max_range_km"),
                         ("goggles", "sensitivity_dbm"), ("goggles", "antenna_gain_dbi"), ("goggles", "max_range_km")),
    "Control and video link range": (("radio", "power_mw_max"), ("radio", "antenna_gain_dbi"), ("radio", "max_range_km"), ("receiver", "sensitivity_dbm"),
                                     ("receiver", "antenna_gain_dbi"), ("receiver", "max_range_km"), ("receiver", "band_mhz")),
}
_RAIL = re.compile(r"^[0-9.]+ V rail budget( \(.+\))?$")  # each output's own budget names its board (ENG-152)


def proof_fields(interface: str) -> tuple[tuple[str, str], ...] | None:
    """The (role, field) pairs an interface compares; None for an interface this table does not know."""
    if interface in PROOF_FIELDS:
        return PROOF_FIELDS[interface]
    if interface == "Fibre payout":  # PHY-018: a kit that states no mass per metre, and no sourced density for its diameter
        return (("fibre_kit", "fibre_g_per_m"), ("fibre_kit", "fibre_diameter_mm"), ("fibre_kit", "spool_mass_g"))
    if interface == "Fibre airborne unit mass":  # ENG-146: a kit that states no airborne unit
        return (("fibre_kit", "airborne_unit_mass_g"),)
    if interface == "Fibre airborne unit power":
        return (("fibre_kit", "airborne_power_w"),)
    if interface.startswith("Power draw of the "):  # ENG-146: a load that states no draw, by its role's words (roles.role_words)
        role = role_of_words(interface.removeprefix("Power draw of the "))
        return ((role, "power_w_typ" if role == "compute" else "power_w"),)
    if interface == "Supply for the mission equipment":  # the request's own equipment: no part of the catalogue, so no field to read
        return ()
    if interface == "Tether drag in wind":  # the request's own tether: no part of the catalogue
        return ()
    if interface == "Tether supply to the pack":  # the pack's window against an output no record states
        return (("battery", "cells"), ("battery", "chemistry"), ("battery", "v_min_per_cell"), ("battery", "v_max_per_cell"))
    if interface.startswith("Supply for the "):  # ENG-151: a load's supply across the pack's window, by its role's words
        role = role_of_words(interface.removeprefix("Supply for the "))
        return ((role, "input_v_min"), (role, "input_v_max"), (role, "cells_max"))
    if interface.startswith("Power for "):
        role = interface.removeprefix("Power for ")
        return ((role, "input_v_min"), (role, "input_v_max"), (role, "cells_max"))
    if interface.startswith("Regulator to "):
        role = interface.removeprefix("Regulator to ")
        return ((role, "input_v_min"), (role, "input_v_max"), (f"regulator_{role}", "output_v"), (f"regulator_{role}", "cont_current_a"))
    if _RAIL.match(interface):
        return (("esc", "bec"), ("flight_controller", "bec"), ("pdb", "bec"))
    return None


def resolve_role(parts: Mapping[str, ComponentBase], role: str, on_board: Iterable[str] = ()) -> tuple[str, str, ComponentBase] | None:
    """(owning part role, field prefix, component) for a role: the part itself, or the record nested in a powertrain or stack. A
    receiver or VTX role the build takes from its stack (`on_board`, ENG-140) is the stack's own part ('stack', 'receiver.'), and
    `board_receiver` / `board_vtx` name it when the build takes it."""
    if role in parts:
        return role, "", parts[role]
    pt, st = parts.get("powertrain"), parts.get("stack")
    own = role.removeprefix("board_")
    if own in on_board and isinstance(st, Stack) and isinstance(carried := getattr(st, own, None), ComponentBase):
        return "stack", f"{own}.", carried
    if role == "motor" and isinstance(pt, Powertrain):
        return "powertrain", "motor.", pt.motor
    if role == "esc" and isinstance(st, Stack):
        return "stack", "esc.", st.esc
    if role == "esc" and isinstance(pt, Powertrain):
        return "powertrain", "esc.", pt.esc
    if role == "flight_controller" and isinstance(st, Stack):
        return "stack", "fc.", st.fc
    if role == "propeller" and isinstance(pt, Powertrain) and pt.prop is not None:
        return "powertrain", "prop.", pt.prop
    return None


def _absent(comp: ComponentBase, name: str) -> bool:
    v = getattr(comp, name, None)
    return v is None or v == [] or v == {}


def pair_entries(stored: Sequence[str], again: Sequence[str]) -> tuple[list[int | None], list[int]]:
    """Each entry of the result paired with the entry of the same name in the re-evaluation (the k-th of a repeated name with the
    k-th): for each stored entry the index of its partner in `again` (None when the re-evaluation has none), and the indices of
    `again` that no stored entry took (entries only the re-evaluation gives)."""
    pool: dict[str, list[int]] = {}
    for j, name in enumerate(again):
        pool.setdefault(name, []).append(j)
    pairs = [pool[name].pop(0) if pool.get(name) else None for name in stored]
    taken = {j for j in pairs if j is not None}
    return pairs, [j for j in range(len(again)) if j not in taken]


_PROOF_KEYS = ("requirement", "chosen", "state", "result", "margin")


def proof_record(p: Proof) -> dict[str, Any]:
    """The values of a proof the re-evaluation must reproduce (its interface pairs it)."""
    return {"requirement": p.requirement, "chosen": p.chosen, "state": p.state.value, "result": p.result, "margin": p.margin}


FieldPair = tuple[str, str]
# What a radio link of the re-evaluated selection gives a proof of its interface: the (role, field) pairs it read, the pairs it
# found absent, and the link's figures (link_block).
LinkEvidence = tuple[list[FieldPair], list[FieldPair], dict]


def proofs_section(proofs: Sequence[Proof], parts: Mapping[str, ComponentBase], policy_of: Any = None,
                   recomputed: Sequence[Proof] | None = None,
                   links: Mapping[str, LinkEvidence] | None = None, on_board: Iterable[str] = ()) -> tuple[list[dict], dict[str, list[dict]]]:
    """Each proof with the fields it compares (and, given `policy_of(interface)`, the policy values it compares against), and for
    an UNVERIFIED proof the fields found absent. A radio-link proof whose link the re-evaluation gives (`links` by interface) names
    the fields that link read and the ones it found absent (an antenna's gain in place of the transmitter's own when one is
    fitted), and carries the link's figures (`link`: reach and limit). Given the proofs of the selection evaluated again,
    `recomputed_equal` says whether the proof of the same interface comes out the same (requirement, chosen, state, result and
    margin). A receiver or VTX the build takes from its stack (`on_board`) is read there (`resolve_role`). Returns (proof entries,
    absent fields by owning part role: [{field, proofs}])."""
    board = tuple(on_board)
    entries: list[dict] = []
    absent: dict[str, dict[str, list[str]]] = {}
    pairs = pair_entries([p.interface for p in proofs], [p.interface for p in recomputed])[0] if recomputed is not None else None
    for i, p in enumerate(proofs):
        link = links.get(p.interface) if links is not None else None
        refs: Sequence[FieldPair] | None = link[0] if link is not None else proof_fields(p.interface)
        e: dict[str, Any] = {"interface": p.interface, "requirement": p.requirement, "chosen": p.chosen, "state": p.state.value, "result": p.result,
                             "margin": p.margin}
        if policy_of is not None:
            e["policy"] = policy_of(p.interface)
        if link is not None:
            e["link"] = link[2]
        if recomputed is not None and pairs is not None:
            j = pairs[i]
            other = proof_record(recomputed[j]) if j is not None else dict.fromkeys(_PROOF_KEYS)
            e["recomputed_equal"] = j is not None and other == proof_record(p)
            if not e["recomputed_equal"]:
                e["recomputed_value"] = {**other, "computation": "The proof of the same interface for the selection evaluated again" if j is not None
                                         else "The selection evaluated again gives no proof of this interface"}
        is_link = p.interface in LINK_INTERFACES
        if refs is None:
            e["fields"] = None
            e["fields_note"] = "this interface is not in the evidence table of compared fields (outputs/evidence.py PROOF_FIELDS)"
        else:
            names, missing = [], []
            found_absent = set(link[1]) if link is not None else None
            for role, fname in refs:
                for r in ((role,) if is_link else (role, f"dev_{role}")):
                    hit = resolve_role(parts, r, board)
                    if hit is None:
                        continue
                    owner, prefix, comp = hit
                    names.append(f"{owner}.{prefix}{fname}")
                    gone = (role, fname) in found_absent if found_absent is not None else (not is_link and _absent(comp, fname))
                    if p.state == ProofState.UNVERIFIED and gone:
                        missing.append(f"{owner}.{prefix}{fname}")
                        absent.setdefault(owner, {}).setdefault(prefix + fname, []).append(p.interface)
            e["fields"] = names
            if p.state == ProofState.UNVERIFIED:
                e["absent"] = missing
                if not missing:
                    e["absent_note"] = (("the selection evaluated again gives no link of this interface, so the fields it found absent are not known" if link is None
                                         else "no field of the link is absent in the selection evaluated again") if is_link
                                        else "no compared field is absent: the catalogue holds no figure for this combination")
        entries.append(e)
    by_part = {role: [{"field": f, "proofs": sorted(set(ps))} for f, ps in sorted(fields.items())] for role, fields in absent.items()}
    return entries, by_part


# The transmitting and receiving role of each radio link, as the build's parts name them (compat/links.py _ROLES), and the role whose
# band_mhz the link runs on (the receiver's for the control and backup links, the transmitter's for the video link).
_LINK_ROLES: dict[str, tuple[str, str]] = {CONTROL: ("radio", "receiver"), RF_BACKUP: ("radio", "receiver"), VIDEO: ("vtx", "goggles"),
                                            CONTROL_VIDEO: ("radio", "receiver")}


def _link_parts(ctx: _Ctx, lc: LinkCheck) -> tuple[str, str, str, bool]:
    """(transmitting role, receiving role, the role whose band the link runs on, an antenna fitted to the transmitter) for one link."""
    tx, rx = _LINK_ROLES[lc.link]
    antenna = lc.link == VIDEO and ctx.cand.sel.avionics.get("antenna") is not None
    return tx, rx, (tx if lc.link == VIDEO else rx), antenna


def link_fields(ctx: _Ctx, lc: LinkCheck) -> tuple[list[FieldPair], list[FieldPair]]:
    """The (role, field) pairs one link of the selection read (compat/links.py check_link: power, both gains, sensitivity, band and
    the stated maximum ranges; an antenna's gain_dbi in place of the transmitter's own gain when one is fitted) and the pairs the
    link found absent, read from the link's own figures (a figure it holds as None; a band that is not positive)."""
    tx, rx, band, antenna = _link_parts(ctx, lc)
    gain: FieldPair = ("antenna", "gain_dbi") if antenna else (tx, "antenna_gain_dbi")
    read = [(tx, "power_mw_max"), gain, (tx, "max_range_km"), (rx, "sensitivity_dbm"), (rx, "antenna_gain_dbi"), (rx, "max_range_km"), (band, "band_mhz")]
    absent = [pair for pair, figure in (((tx, "power_mw_max"), lc.tx_mw), (gain, lc.tx_gain_dbi), ((rx, "antenna_gain_dbi"), lc.rx_gain_dbi),
                                        ((rx, "sensitivity_dbm"), lc.sensitivity_dbm)) if figure is None]
    if lc.freq_mhz is None or not lc.freq_mhz > 0:
        absent.append((band, "band_mhz"))
    return read, absent


def _fspl_constant_db() -> float:
    """20 log10(4 pi / c), dB, with the speed of light physics/link.py holds (SPEED_OF_LIGHT_MS)."""
    return 20.0 * math.log10(4.0 * math.pi / SPEED_OF_LIGHT_MS)


def link_block(ctx: _Ctx, lc: LinkCheck) -> dict:
    """One radio link of the selection evaluated again, every figure with its source, policy key or computation: the distance it
    must reach (the requirement's range), the band, transmit power and both antenna gains, the receiver's sensitivity (the part
    fields), the fade margin (policy), the free-space budget (the reach where the received power falls to the sensitivity plus the
    fade margin, and the received power at the needed distance, each also evaluated here from the record's figures as
    `formula_value`), the makers' stated maximum ranges, the reach that results and which limit sets it (compat/links.py)."""
    tx, rx, band, antenna = _link_parts(ctx, lc)
    used_by = f"proof {lc.link}"
    stated_refs = _refs(ctx, [(tx, "max_range_km"), (rx, "max_range_km")])
    d: dict[str, Any] = {
        "need_m": {"value": lc.need_m, "computation": "Requirement range_km x 1000: the mission's farthest point, on a round trip and one way alike (compat/links.py farthest_point_m)"},
        "band": field_ref(ctx, band, "band_mhz"),
        "transmit_power": field_ref(ctx, tx, "power_mw_max"),
        "transmit_gain": field_ref(ctx, "antenna", "gain_dbi") if antenna else field_ref(ctx, tx, "antenna_gain_dbi"),
        "receive_gain": field_ref(ctx, rx, "antenna_gain_dbi"),
        "sensitivity": field_ref(ctx, rx, "sensitivity_dbm"),
        "sensitivity_mode": lc.sensitivity_mode,
        "fade_margin": policy_entry(ctx, "link_fade_margin_db", used_by),
        "stated_maximum_range": {"value": lc.stated_max_m, "stated_by": lc.stated_by, "fields": stated_refs,
                                 "computation": "The lowest maximum range a maker states for either end x 1000, none when neither states one (compat/links.py check_link)"},
    }
    if lc.tx_mw is not None:
        d["transmit_dbm"] = {"value": dbm_from_mw(lc.tx_mw), "computation": "10 log10(power_mw_max / 1 mW) (physics/link.py dbm_from_mw)"}
    b = lc.budget
    if b is None:
        d["budget"] = None
        d["budget_note"] = "No budget: a figure the free-space budget needs is absent (see the proof's absent fields)"
    else:
        k = _fspl_constant_db()
        f_hz = b.freq_hz
        reach = 10.0 ** ((b.tx_dbm + b.tx_gain_dbi + b.rx_gain_dbi - b.sensitivity_dbm - b.fade_margin_db - 20.0 * math.log10(f_hz) - k) / 20.0)
        received = b.tx_dbm + b.tx_gain_dbi + b.rx_gain_dbi - (20.0 * math.log10(b.need_m) + 20.0 * math.log10(f_hz) + k)
        d["budget"] = {
            "budget_reach_m": {"value": b.budget_reach_m, "formula_value": reach, "formula_equal": math.isclose(reach, b.budget_reach_m, rel_tol=1e-9),
                               "computation": (f"The free-space loss equation solved for the distance (physics/link.py budget_reach_m): 10^((P_tx + G_tx + G_rx - "
                                               f"sensitivity - fade margin - 20 log10(f) - ({k:.2f})) / 20) m, f in Hz, {k:.2f} dB being 20 log10(4 pi / c)")},
            "received_dbm_at_need": {"value": b.received_dbm_at_need, "formula_value": received,
                                     "formula_equal": math.isclose(received, b.received_dbm_at_need, rel_tol=1e-9, abs_tol=1e-9),
                                     "computation": ("P_tx + G_tx + G_rx - FSPL at the needed distance, FSPL = 20 log10(d) + 20 log10(f) + 20 log10(4 pi / c) "
                                                     "(physics/link.py received_dbm, fspl_db)")},
            "required_dbm": {"value": b.required_dbm, "computation": "The receiver's sensitivity_dbm + policy link_fade_margin_db"},
            "margin_at_need_db": {"value": b.margin_at_need_db, "computation": "received_dbm_at_need - required_dbm: above (+) or below (-) the sensitivity plus the fade margin"},
        }
    if lc.closed_link is not None:  # ENG-142: both ends name the same closed link
        d["closed_link"] = lc.closed_link
        if b is None and lc.stated_max_m is not None:
            faded = lc.stated_max_m * 10.0 ** (-lc.fade_margin_db / 20.0)
            d["stated_less_fade_m"] = {"value": lc.reach_m, "formula_value": faded, "formula_equal": lc.reach_m is not None and math.isclose(faded, lc.reach_m, rel_tol=1e-9),
                                       "computation": ("The lowest stated maximum range x 10^(-fade margin / 20): the stated range read as the distance at which "
                                                       "the received power falls to the sensitivity, shortened by the policy fade margin in free space "
                                                       "(physics/link.py faded_stated_range_m)")}
    d["reach_m"] = {"value": lc.reach_m, "governed_by": lc.governed_by,
                    "computation": ("The lower of the budget reach and the stated maximum range (physics/link.py link_budget); with a budget figure absent, for a "
                                    "closed link the stated range less the fade margin, for an open pair the stated range alone when it falls short of the need, "
                                    "else none (compat/links.py LinkCheck.reach_m)")}
    if lc.reach_m is not None:
        d["limit"] = lc.limit_text()
    d["ratio"] = {"value": lc.ratio, "computation": "Reach over need: 1 or more reaches the farthest point; 0 when the reach is not known (compat/links.py LinkCheck.ratio)"}
    d["state"] = lc.state.value
    return d


# --------------------------------------------------------------------------------------------------------------- context
@dataclass
class _Ctx:
    """What every section reads: the catalogue, the policy as loaded (`base`), the effective policy of the request (profile and
    overrides, `eff`), that policy with the floors derived from lifetime and mission (`used`, what the checks read), the
    requirement, the candidate evaluated again from the stored selection, its derived margins, the air density and the
    catalogue parts by role. `policy_seen` collects every policy value an entry named, for the bundle's table."""

    cat: Catalogue
    base: Policy
    eff: Policy
    used: Policy
    req: RequirementSet
    cand: Candidate
    dm: margins_mod.DerivedMargins
    rho: float
    parts: dict[str, ComponentBase]
    policy_seen: dict[tuple[str, str], dict]
    on_board: tuple[str, ...] = ()  # roles the stack's own receiver or VTX fills (ENG-140, `Selection.integrated_parts`)


def reevaluate_selection(cat: Catalogue, policy: Policy, req: RequirementSet, selection: Mapping[str, Any],
                         seed: int | None = None) -> tuple[Candidate, Build, Policy]:
    """The candidate a stored selection gives under the request's effective policy, evaluated as `Engine.reevaluate` does (no
    search), the Build the engine assembles from it, and the effective policy. `seed` is the run's Monte Carlo seed; without one
    (a result that carries no run) evaluate keeps its own default. Assumes the selection's component ids are in the catalogue (a
    selection from this catalogue always is)."""
    eng = Engine(cat, policy)
    eff = eng.effective_policy(req)
    sel = eng._selection_from(dict(selection), {})
    plan = AvionicsPlan(aircraft=dict(sel.avionics), ground_kit=dict(sel.ground_kit))
    cand = evaluate(cat, eff, req, sel, plan) if seed is None else evaluate(cat, eff, req, sel, plan, seed=seed)
    return cand, eng._to_build(req, cand, [], eff, eng.run_meta(req, eff)), eff


def _context(cat: Catalogue, base: Policy, req: RequirementSet, cand: Candidate, eff: Policy, parts: Sequence[Part]) -> _Ctx:
    dm = margins_mod.derive(req, eff, cruise_speed_kmh=cand.cruise_speed_ms * 3.6)
    used = margins_mod.apply(eff, dm, req.wind.value)
    by_role = {p.role: cat.components[p.component_id] for p in parts if p.component_id in cat.components}
    return _Ctx(cat, base, eff, used, req, cand, dm, air_density(req.altitude_m, req.temperature_c), by_role, {}, tuple(cand.sel.integrated_parts()))


# --------------------------------------------------------------------------------------------------------------- policy values
def policy_origin(base: Policy, req: RequirementSet, key: str) -> str:
    """Where a policy value of this build comes from: the user's override, the chosen margin profile, or the policy table."""
    if key in req.margin_overrides:
        return "override (requirement margin_overrides)"
    prof = req.margin_profile.value
    if prof != "conservative" and key in base.margin_profiles.get(prof, {}):
        return f"profile {prof}"
    if key in base.margin_profiles.get("conservative", {}):
        return "profile conservative (the policy table's value)"
    return "policy table"


def _derived_replaces(req: RequirementSet) -> dict[str, str]:
    """Policy keys `margins.apply` replaces with a derived floor, and the derived margin that replaces each."""
    return {f"min_twr_{req.wind.value}": "hover_floor", "hover_current_fraction_max": "thermal_fraction_max", "esc_headroom": "esc_headroom"}


PolicyKey = str | tuple[str, Any]


def policy_entry(ctx: _Ctx, spec: PolicyKey, used_by: str) -> dict:
    """One policy value as the build used it: key, value (the element a dict-valued key was read at), meaning (the Policy field
    description), origin (override, profile or table), for a value read from a third party its source (`value_source`:
    Policy.value_sources, its licence and cost) and, for a key a derived floor replaced, the table's value and the derivation.
    Records the use in `ctx.policy_seen`."""
    key, element = (spec, None) if isinstance(spec, str) else spec
    value: Any = getattr(ctx.used, key)
    e: dict[str, Any] = {"policy_key": key}
    if key == "figure_of_merit_by_diameter" and element is not None:  # the element is the build's propeller diameter
        e["at_diameter_in"] = element
        e["interpolated"] = {"value": fallback_fm(ctx.used, float(element), None).by_diameter,
                             "computation": ("The table interpolated linearly at the propeller diameter and held at its end values outside it (physics/propeller.py "
                                             "fallback_fm, the value before the pitch factor)")}
    elif key == "figure_of_merit_pitch_factor" and element is not None:  # the element is (diameter, pitch ratio) of the build's propeller
        d_in, ratio = element
        e["at_diameter_in"], e["at_pitch_ratio"] = d_in, ratio
        e["interpolated"] = {"value": pitch_factor(ctx.used.figure_of_merit_pitch_factor, float(d_in), float(ratio)),
                             "computation": ("Each diameter's row interpolated linearly in pitch ratio and held at its ends, then the rows' values interpolated "
                                             "linearly in diameter and held beyond the first and the last (physics/propeller.py pitch_factor)")}
    elif key == "esc_resistance_by_class" and element is not None:  # the element is the ESC's continuous rating
        hit = esc_class_resistance(value, float(element))
        e["at_cont_current_a"] = element
        e["class_row"] = {"class_a": None if hit is None else hit[1], "ohms": None if hit is None else hit[0],  # a row of the policy value itself
                          "note": ("The class with the largest current at or below the ESC's continuous rating, the smallest below every class "
                                   "(physics/motor.py esc_class_resistance)")}
    elif element is not None:
        e["element"] = element
        value = value.get(element) if isinstance(value, Mapping) else value
    e["value"] = value
    e["meaning"] = Policy.model_fields[key].description
    e["origin"] = policy_origin(ctx.base, ctx.req, key)
    vs = ctx.used.value_sources.get(key)
    if vs is not None:  # a value read from a third party: its source, licence, cost and read date, as the policy records them
        e["value_source"] = {"source_id": vs.source.id, "publisher": vs.source.publisher, "url": vs.source.url, "publisher_class": vs.source.publisher_class.value,
                             "licence": vs.source.licence.value, "cost": vs.source.cost.value, "derivation": vs.derivation.value,
                             "read_date": vs.read_on.isoformat(), "note": vs.note}
    derived = _derived_replaces(ctx.req).get(key)
    if derived is not None:
        table = getattr(ctx.eff, key)
        e["derived_from_mission"] = derived
        e["table_value"] = table
        if table != value:
            e["origin"] = f"derived for this mission ({derived}, see derived_margins); {e['origin']} gives {_g(table)}"
    seen = ctx.policy_seen.setdefault((key, json.dumps(element)), {k: v for k, v in e.items()})
    seen.setdefault("used_by", [])
    if used_by not in seen["used_by"]:
        seen["used_by"].append(used_by)
    return e


def _policies(ctx: _Ctx, specs: Iterable[PolicyKey], used_by: str) -> list[dict]:
    out, done = [], set()
    for s in specs:
        k = s if isinstance(s, str) else (s[0], json.dumps(s[1]))
        if k in done:
            continue
        done.add(k)
        out.append(policy_entry(ctx, s, used_by))
    return out


# --------------------------------------------------------------------------------------------------------------- requirement
_REQ_DERIVED = {
    "mission_class": "Derived by RequirementSet from control_system: radio_fpv is training, fibre_human and fibre_ai_ground are cargo, gps_autopilot and autonomous_onboard are autonomous",
    "one_way": "Derived by RequirementSet: true on the fibre control systems, false otherwise",
    "pack_reused": "Derived by RequirementSet: false for a single-flight aircraft (design_life_flights 1), true otherwise",
}


STATED_BY_CALLER = "Stated by the caller: the requirement was passed in memory, with no requirement profile file behind it"


def requirement_section(req: RequirementSet, stated: Iterable[str], profile_ref: Mapping[str, Any] | None) -> list[dict]:
    """Every RequirementSet field with its value and where it came from: stated in the profile (the profile file is the source),
    stated by the caller when no profile file was given (no document is named), derived by the schema, or the schema default for
    a field the request leaves blank."""
    told = set(stated)
    dumped = req.model_dump(mode="json")
    out: list[dict] = []
    for name in RequirementSet.model_fields:
        value = dumped[name]
        e: dict[str, Any] = {"field": name, "value": value, "unit": unit_for(name) if _is_number(value) else None}
        if name in told and profile_ref is not None:
            e["source"] = dict(profile_ref)
        elif name in told:
            e["computation"] = STATED_BY_CALLER
        elif name in _REQ_DERIVED:
            e["computation"] = _REQ_DERIVED[name]
        else:
            e["computation"] = "RequirementSet default: the profile leaves the field blank"
        out.append(e)
    return out


# --------------------------------------------------------------------------------------------------------------- derived margins
def derived_section(ctx: _Ctx) -> list[dict]:
    """The margins derived from the design lifetime and the mission (margins.derive), each with its value, the engine's origin
    text where it gives one, the computation and the policy values it read."""
    dm, req, wind = ctx.dm, ctx.req, ctx.req.wind.value
    rows: list[dict] = []

    def row(key: str, value: Any, computation: str, specs: Sequence[PolicyKey] = (), origin: str | None = None) -> None:
        e: dict[str, Any] = {"key": key, "value": value, "computation": computation}
        if origin:
            e["origin"] = origin
        e["policy"] = _policies(ctx, specs, f"derived margin {key}")
        rows.append(e)

    row("single_flight", dm.single_flight, "Requirement design_life_flights equals 1")
    row("pack_reused", dm.pack_reused, "Requirement pack_reused, else true unless the aircraft flies once")
    if req.reserve_was_set():
        row("reserve_pct", dm.reserve_pct, "Requirement reserve_pct as stated")
    elif dm.pack_reused:
        row("reserve_pct", dm.reserve_pct, "Policy reserve_pct_default: the request names no reserve and the pack is reused", ["reserve_pct_default"])
    else:
        row("reserve_pct", dm.reserve_pct, "Policy single_flight_reserve_pct: the pack is not reused (in place of the policy's reserve_pct_default)",
            ["single_flight_reserve_pct", "reserve_pct_default"])
    transit = "transit" in dm.hover_floor_origin
    asked = dm.hover_floor_origin.startswith("the request's thrust-to-weight")  # the request's own figure governs (margins.derive)
    row("hover_floor", dm.hover_floor,
        "Requirement thrust_to_weight (published static thrust over take-off weight) times policy thrust_derate, above the profile's floor" if asked else
        "The profile's thrust-to-weight floor for the wind, or the transit floor for a mission with little hovering and no precision landing",
        [f"min_twr_{wind}", "hover_share_threshold"] + (["min_twr_transit"] if transit else []) + (["thrust_derate"] if asked else []), dm.hover_floor_origin)
    row("cruise_authority_floor", dm.cruise_authority_floor, "Policy min_cruise_authority", ["min_cruise_authority"])
    thermal: list[PolicyKey] = ["thermal_fraction_by_minutes", "motor_rating_reference_c"]
    if not dm.single_flight:
        thermal += ["motor_thermal_time_constant_s", "motor_temp_rise_allowed_c", "motor_temp_rise_rated_c", "hover_current_fraction_max"]
    if dm.ambient_derate < 1.0:
        thermal.append("motor_thermal_derate_per_10c")
    row("thermal_fraction_max", dm.thermal_fraction_max, "Allowed hover current over the motor's continuous rating: the per-flight curve at the mission minutes, for a reusable airframe also the cumulative heat model and the profile cap (the least binds), times the ambient derate",
        thermal, dm.thermal_origin)
    row("esc_headroom", dm.esc_headroom, "The profile's ESC headroom, or the smaller single-flight headroom for an aircraft that flies once",
        ["esc_headroom"] + (["esc_headroom_single_flight"] if dm.single_flight else []))
    if req.hover_share is not None:
        row("hover_share", dm.hover_share, "Requirement hover_share as stated")
    else:
        row("hover_share", dm.hover_share, "Policy hover_share_default for the mission class", [("hover_share_default", req.mission_class.value if req.mission_class else None)])
    if req.gust_ms is not None:
        row("gust_ms", dm.gust_ms, "Requirement gust_ms as stated")
    else:
        row("gust_ms", dm.gust_ms, "Wind speed for the wind class times the gust factor", [f"wind_ms_{wind}", "gust_factor"])
    if req.endurance_min:
        row("mission_minutes", dm.mission_minutes, "Requirement endurance_min")
    elif req.range_km:
        row("mission_minutes", dm.mission_minutes, "Range over the cruise speed the build flies (twice for a round trip), over one minus the hover share (margins.estimate_mission_minutes)")
    else:
        row("mission_minutes", dm.mission_minutes, f"{dm.mission_minutes:g} min: the policy's mission_minutes_default, which margins.estimate_mission_minutes "
            "takes when the request states neither endurance nor range", ["mission_minutes_default"])
    row("ambient_derate", dm.ambient_derate, "1 - motor_thermal_derate_per_10c x max(0, temperature - motor_rating_reference_c) / 10",
        ["motor_thermal_derate_per_10c", "motor_rating_reference_c"])
    return rows


def _derived_refs(ctx: _Ctx, keys: Iterable[str]) -> list[dict]:
    d = ctx.dm.as_dict()
    origins = {"hover_floor": ctx.dm.hover_floor_origin, "thermal_fraction_max": ctx.dm.thermal_origin}
    out = []
    for k in keys:
        e: dict[str, Any] = {"key": k, "value": d.get(k), "computation": "margins.derive for this request (see derived_margins)"}
        if k in origins:
            e["origin"] = origins[k]
        out.append(e)
    return out


# --------------------------------------------------------------------------------------------------------------- field references
ABSENT_NOTE = "not in the record: the record states no value for this field"
# What the engine leaves out where no record states a figure (ENG-146): a part's mass never (the sourced gate requires it, and
# assembly.assemble refuses a selection without it), a load's draw beyond the policy's small-avionics overhead, and a fibre kit's
# airborne unit; the build carries an UNVERIFIED proof for each of the last two. An entry that reads such a field lists it under its
# own `absent_as_zero`, and the bundle gathers those entries (absent_as_zero): the engine's number leaves out a figure no record states.
# A motor without a current rating gives the Monte Carlo no thermal check to sample (optimise/search.py evaluate), and the wiring and
# hardware mass takes the current the leads are sized for (assembly.lead_current), so neither counts a zero.
ZERO_MASS = "counts 0 g: assembly.assemble adds no mass for a figure the record does not state; the build's UNVERIFIED proof names it"
ZERO_POWER = ("counts 0 W: assembly.assemble adds no power of its own to the continuous loads for a figure the record does not state, the policy's "
              "avionics_overhead_w standing for small avionics; the build's UNVERIFIED proof names it")
ZERO_IN_PLACE = frozenset({ZERO_MASS, ZERO_POWER})
MOTOR_CURRENT_UNKNOWN = ("none: no figure measured on this propeller states a current, no coefficient model gives one and the record states no max_current_a, "
                         "so the full-throttle current for the ratings is not known (physics/performance.py rating_current): the Motor current to ESC proof is "
                         "UNVERIFIED, and the leads and the wiring and hardware mass are sized on the ESC's continuous rating per channel")
FIBRE_G_PER_M_IN_PLACE = ("the policy's fibre_density_g_cm3 x pi fibre_diameter_mm^2 / 4 when the kit prints a diameter and the policy holds a sourced density, "
                          "else 0 g/m: nothing pays out and the whole spool stays aboard, and the build's UNVERIFIED Fibre payout proof names it "
                          "(assembly.fibre_payout)")


def field_ref(ctx: _Ctx, role: str, fname: str, in_place: str | None = None) -> dict | None:
    """One part field a figure reads, with its value and source; None when the build has no such part. A field the record does
    not state (null, or an empty list or object) is marked `absent` with no value and no `unsourced` flag: a missing figure is
    absent, not a value without a source (the parts section leaves it out the same way). `in_place` names what the computation
    uses in place of an absent field (a policy value, a calibration, a constant of the engine, or zero), and is kept only when
    the field is absent."""
    hit = resolve_role(ctx.parts, role, ctx.on_board)
    if hit is None:
        return None
    owner, prefix, comp = hit
    e: dict[str, Any] = {"field": f"{owner}.{prefix}{fname}", "component_id": ctx.parts[owner].id}
    if _absent(comp, fname):
        e.update({"absent": True, "note": ABSENT_NOTE})
        if in_place:
            e["in_place"] = in_place
        return e
    prov = comp.provenance.get(fname)  # a nested record's field by its own provenance, never its parent's entry (CAT-049)
    ref, problem = source_ref(ctx.cat, prov)
    e["value"] = comp.model_dump(mode="json").get(fname)
    if problem is None:
        e["source"] = ref
    else:
        e["provenance"] = ref
        e["unsourced"] = problem
    return e


FieldSpec = tuple[str, str] | tuple[str, str, str | None]


def _refs(ctx: _Ctx, specs: Iterable[FieldSpec]) -> list[dict]:
    """The field references of (role, field) or (role, field, what the computation uses in place of an absent field)."""
    out = []
    for spec in specs:
        role, fname, *rest = spec
        ref = field_ref(ctx, role, fname, rest[0] if rest else None)
        if ref is not None:
            out.append(ref)
    return out


def load_fields(ctx: _Ctx) -> list[FieldSpec]:
    """The part fields the continuous loads read (assembly.assemble): each avionics part's power_w, an onboard computer's
    power_w_typ, a fibre kit's airborne_power_w; a part whose schema has no power figure (an antenna, a release, a PDB, a
    regulator) adds none and is not listed; a receiver or VTX the build takes from its stack adds its own power_w (ENG-140). An absent
    figure counts as zero."""
    specs: list[FieldSpec] = [(role, "power_w", ZERO_POWER) for role in ctx.on_board]
    for role, comp in ctx.cand.sel.avionics.items():
        if isinstance(comp, FibreKit):
            specs.append((role, "airborne_power_w", ZERO_POWER))
            continue
        fields = type(comp).model_fields
        name = "power_w" if "power_w" in fields else ("power_w_typ" if "power_w_typ" in fields else None)
        if name is not None:
            specs.append((role, name, ZERO_POWER))
    return specs


def _table_ref(ctx: _Ctx, table: ThrustTable) -> dict:
    """A thrust table of the build's motor by its place in the record, with its conditions and source."""
    motor = ctx.cand.sel.motor_spec
    hit = resolve_role(ctx.parts, "motor")
    owner, prefix = (hit[0], hit[1]) if hit else ("motor", "")
    idx = next((i for i, t in enumerate(motor.thrust_tables) if t is table), None)
    ref, problem = source_ref(ctx.cat, table.provenance)
    e: dict[str, Any] = {"field": f"{owner}.{prefix}thrust_tables[{idx}]", "voltage_v": table.voltage_v, "prop_diameter_in": table.prop_diameter_in,
                         "prop_pitch_in": table.prop_pitch_in, "prop_blades": table.prop_blades, "prop_name": table.prop_name}
    if problem is None:
        e["source"] = ref
    else:
        e["provenance"] = ref
        e["unsourced"] = problem
    return e


# --------------------------------------------------------------------------------------------------------------- rotor paths
_CALIBRATION = {
    "ct0": ("physics/propeller.py calibrate_from_table: the median, over the table's points that state rpm and thrust, of thrust / (rho n^2 D^4), n the rpm "
            "over 60 and D the table's propeller diameter, rho the density the table was taken at (calibrated_from.air_density_kg_m3)"),
    "cp0": ("physics/propeller.py calibrate_from_table: the median, over the table's points that state rpm and an electrical power (power_w, else voltage x "
            "current), of shaft power / (rho n^3 D^5), rho the density the table was taken at; shaft power (i - Io) x rpm / KV when the motor states "
            "Rm, Io and KV, i the winding current of the energy balance electrical power = (rpm / KV + i Rm) i (the supply's current is the "
            "windings' only at full throttle), else the electrical power x policy electrical_efficiency_fallback"),
}


def _coefficient_origins(ctx: _Ctx) -> dict[str, str]:
    """Where the rotor unit's ct0 and cp0 come from: 'record' (the propeller record's value), 'calibrated' (the record states none
    and assembly calibrated one from the motor's table) or 'none' (neither: the rotor uses typical_ct0 for the rpm estimate and the
    policy figure of merit for power)."""
    pm, prop = ctx.cand.asm.aircraft.rotor.prop, ctx.cand.sel.prop
    out = {}
    for name in ("ct0", "cp0"):
        held, stated = getattr(pm, name), getattr(prop, name)
        out[name] = "none" if held is None else ("record" if stated is not None else "calibrated")
    return out


def propeller_coefficients(ctx: _Ctx) -> tuple[dict, list[PolicyKey]]:
    """The static coefficients the build's rotor unit holds (ct0, cp0), each with where it came from, and the policy values they
    read. From the propeller record: the field and its source. Calibrated: assembly._build_rotor_unit found no table of the motor
    that matches the propeller at the pack voltage and the record states no such coefficient, so it calibrated one from the
    motor's first table at the propeller's diameter and blade count (physics/propeller.py calibrate_from_table); the table that
    gives the rotor unit's value again is named with its source (`calibrated_from`, picked by the engine's own figure, so no
    tolerance of assembly.py is restated), and the calibration evaluated again on it is `formula_value`. None: what the rotor uses
    in its place (typical_ct0 for the rpm estimate; the figure of merit for power, figure_of_merit_block)."""
    ru = ctx.cand.asm.aircraft.rotor
    pm, motor = ru.prop, ctx.cand.sel.motor_spec
    origins = _coefficient_origins(ctx)
    calibrated = [n for n, o in origins.items() if o == "calibrated"]
    keys: list[PolicyKey] = []
    out: dict[str, Any] = {}
    fit: tuple[float | None, float | None, dict] | None = None
    if calibrated:
        fits = [(t, calibrate_from_table(t, TABLE_RHO, motor.rm_ohm, motor.io_a, motor.kv, ctx.used.electrical_efficiency_fallback)) for t in motor.thrust_tables]
        tables = [(t, f) for t, f in fits if all(getattr(pm, n) == (f[0] if n == "ct0" else f[1]) for n in calibrated)]
        src: dict[str, Any] = {"how": ("assembly._build_rotor_unit: no thrust table of the motor matches the propeller at the pack voltage and the propeller record "
                                       f"states no {' or '.join(calibrated)}, so the motor's first table at the propeller's diameter and blade count calibrates "
                                       f"{'it' if len(calibrated) == 1 else 'them'} (physics/propeller.py calibrate_from_table)"),
                               "air_density_kg_m3": {"value": TABLE_RHO, "computation": ("The density the engine takes a published table at (physics/rotor.py TABLE_RHO); the "
                                                                                          "build's own density enters through the coefficient model, once")}}
        if tables:
            fit = tables[0][1]
            if len(tables) == 1:
                src["table"] = _table_ref(ctx, tables[0][0])
            else:
                src["tables"] = [_table_ref(ctx, t) for t, _f in tables]
                src["tables_note"] = "each of these tables gives the calibrated coefficients; assembly took the first of the motor's tables at the propeller's diameter and blade count"
            if "cp0" in calibrated and fit[2].get("used_fallback_efficiency"):
                keys.append("electrical_efficiency_fallback")
                src["efficiency"] = "The motor or the table's points state no Rm, Io, KV or current: shaft power is the electrical power x policy electrical_efficiency_fallback"
        else:
            src["table"] = None
            src["note"] = "No thrust table of the motor gives the rotor unit's calibrated coefficients again"
        out["calibrated_from"] = src
    rows: list[dict] = []
    for name in ("ct0", "cp0"):
        held = getattr(pm, name)
        if origins[name] == "record":
            ref = field_ref(ctx, "propeller", name) or {}
            rows.append({**ref, "coefficient": name, "from": "the propeller record"})
        elif origins[name] == "calibrated":
            again = None if fit is None else (fit[0] if name == "ct0" else fit[1])
            rows.append({"coefficient": name, "value": held, "from": "calibrated from the motor's thrust table (calibrated_from)", "computation": _CALIBRATION[name],
                         "formula_value": again, "formula_equal": again is not None and held is not None and math.isclose(again, held, rel_tol=1e-12, abs_tol=0.0)})
        elif name == "ct0":
            rows.append({"coefficient": name, "from": "none: neither the propeller record nor a calibration gives it",
                         "in_place": {"value": typical_ct0(pm.blades, pm.pitch_in / pm.diameter_in),
                                      "computation": ("physics/propeller.py typical_ct0 by blade count and pitch ratio, a constant of the engine: only the rpm estimate "
                                                      "reads it (physics/rotor.py RotorUnit._model); power comes from momentum theory")}})
        else:
            rows.append({"coefficient": name, "from": "none: neither the propeller record nor a calibration gives it",
                         "in_place": "momentum theory with the policy figure of merit (figure_of_merit)"})
    out["coefficients"] = rows
    return out, keys


def _coefficients_text(origins: Mapping[str, str]) -> str:
    """The propeller coefficients' origin in words."""
    words = {"record": "from the propeller record", "calibrated": "calibrated from the motor's thrust table (calibrated_from)"}
    if origins["ct0"] == origins["cp0"] and origins["ct0"] in words:
        return f"ct0 and cp0 {words[origins['ct0']]}"
    if origins["ct0"] == origins["cp0"] == "none":
        return "no ct0 and no cp0: momentum theory with the policy figure of merit for power, typical_ct0 for the rpm estimate"
    parts = [f"ct0 {words[origins['ct0']]}" if origins["ct0"] in words else "no ct0: typical_ct0 for the rpm estimate",
             f"cp0 {words[origins['cp0']]}" if origins["cp0"] in words else "no cp0: momentum theory with the policy figure of merit"]
    return "; ".join(parts)


def figure_of_merit_block(ctx: _Ctx) -> tuple[dict, list[PolicyKey]]:
    """The figure of merit the rotor unit holds for a propeller without cp0 (PropModel.fm_fallback, physics/propeller.py
    fallback_fm with the note the rotor carries): the policy diameter table at the diameter times the policy pitch factor at the
    diameter and pitch ratio (the diameter table alone for a propeller that states no pitch), each piece named, with their
    product as `formula_value`; and the policy values it read."""
    pm = ctx.cand.asm.aircraft.rotor.prop
    fm = fallback_fm(ctx.used, pm.diameter_in, pm.pitch_in)
    keys: list[PolicyKey] = [("figure_of_merit_by_diameter", pm.diameter_in)]
    product = fm.by_diameter * (fm.pitch_factor if fm.pitch_factor is not None else 1.0)
    d: dict[str, Any] = {"value": pm.fm_fallback, "note": pm.fm_fallback_from,
                         "computation": ("physics/propeller.py fallback_fm: policy figure_of_merit_by_diameter at the propeller diameter times policy "
                                         "figure_of_merit_pitch_factor at the diameter and pitch ratio; a propeller that states no pitch keeps the diameter table's value"),
                         "by_diameter": {"value": fm.by_diameter, "computation": "Policy figure_of_merit_by_diameter interpolated at the propeller diameter, held at its end values"}}
    if fm.pitch_factor is not None and fm.pitch_ratio is not None:
        keys.append(("figure_of_merit_pitch_factor", (pm.diameter_in, fm.pitch_ratio)))
        d["pitch_ratio"] = {"value": fm.pitch_ratio, "computation": "The propeller's pitch_in / diameter_in"}
        d["pitch_factor"] = {"value": fm.pitch_factor, "computation": "Policy figure_of_merit_pitch_factor at the diameter and pitch ratio (physics/propeller.py pitch_factor)"}
    else:
        d["pitch_factor"] = "none: the propeller states no pitch, so the diameter table alone gives the figure of merit"
    d["formula_value"] = product
    d["formula_equal"] = math.isclose(product, pm.fm_fallback, rel_tol=1e-12, abs_tol=0.0)
    return d, keys


def esc_block(ctx: _Ctx) -> tuple[dict, list[PolicyKey]]:
    """The ESC channel's series resistance the rotor unit holds (MotorModel.esc_r_ohm, PHY-012), where it came from and the policy
    values it read, as assembly.esc_resistance picks it: the ESC record's own resistance_ohm (the field with its source) when the
    record that carries it (the ESC, stack or powertrain) is sourced; else eCalc's resistance for the ESC's current class, policy
    esc_resistance_by_class at the ESC's cont_current_a (the class with the largest current at or below the rating, the smallest
    below every class: physics/motor.py esc_class_resistance); 0 without an ESC or a current rating. `formula_value` is
    assembly.esc_resistance evaluated again on the selection. Where it enters: on the DC model the ESC's loss is I^2 R at the motor
    current and at full throttle the motor sees the ESC input voltage less I R; a measured table's power and a measured
    full-throttle figure are at the ESC input, the bench's ESC included, and take no ESC term; the fallback efficiency stands for
    motor and ESC together."""
    ru, sel = ctx.cand.asm.aircraft.rotor, ctx.cand.sel
    again, note = esc_resistance(ctx.cat, sel, ctx.used)
    esc, record = sel.esc_spec, sel.powertrain or sel.stack or sel.esc
    d: dict[str, Any] = {"value": ru.motor.esc_r_ohm, "unit": "ohm", "note": ru.esc_note or note,
                         "computation": ("assembly.esc_resistance: the ESC record's resistance_ohm where the record carrying it is sourced, else policy "
                                         "esc_resistance_by_class at the ESC's cont_current_a (physics/motor.py esc_class_resistance), else 0 ohm"),
                         "formula_value": again, "formula_equal": again == ru.motor.esc_r_ohm}
    keys: list[PolicyKey] = []
    if esc is None:
        d["from"] = "none: no ESC in the selection, so no ESC loss"
    elif esc.resistance_ohm is not None and record is not None and ctx.cat.is_sourced(record):
        d["from"] = "the ESC record's resistance_ohm"
        d["fields"] = _refs(ctx, [("esc", "resistance_ohm")])
    elif esc_class_resistance(ctx.used.esc_resistance_by_class, esc.cont_current_a) is not None:
        d["from"] = "policy esc_resistance_by_class at the ESC's cont_current_a"
        keys.append(("esc_resistance_by_class", esc.cont_current_a))
        d["fields"] = _refs(ctx, [("esc", "cont_current_a"), ("esc", "resistance_ohm", "policy esc_resistance_by_class at the ESC's cont_current_a")])
    elif not ctx.used.esc_resistance_by_class:
        d["from"] = "none: the ESC states no sourced resistance and the policy holds no ESC class table (its public view leaves eCalc's classes out), so no ESC loss"
        keys.append("esc_resistance_by_class")
        d["fields"] = _refs(ctx, [("esc", "resistance_ohm", "none: no ESC class table in the policy, 0 ohm")])
    else:
        d["from"] = "none: the ESC states no sourced resistance and no current rating, so no ESC class and no ESC loss"
        d["fields"] = _refs(ctx, [("esc", "cont_current_a", "none: no ESC class, 0 ohm")])
    return d, keys


def _model_inputs(ctx: _Ctx) -> tuple[dict, list[PolicyKey]]:
    """What the coefficient and fallback paths read: the propeller coefficients with their origin, the figure of merit when the
    propeller has no cp0, the motor model (the DC model behind the ESC's series resistance, esc_block; without Rm and Io the
    policy fallback efficiency, motor and ESC together), the part fields with what stands in for an absent one, and the policy
    values."""
    ru = ctx.cand.asm.aircraft.rotor
    pm, mm = ru.prop, ru.motor
    origins = _coefficient_origins(ctx)
    coeffs, keys = propeller_coefficients(ctx)
    d: dict[str, Any] = {"propeller": _coefficients_text(origins), **coeffs}
    if pm.cp0 is None:
        fm, fm_keys = figure_of_merit_block(ctx)
        d["figure_of_merit"] = fm
        keys += fm_keys
    if mm.has_dc_model:
        esc, esc_keys = esc_block(ctx)
        d["esc"] = esc
        keys += esc_keys
        d["motor"] = (f"DC model from KV, Rm and Io behind the ESC's series resistance of {mm.esc_r_ohm:g} ohm (esc): the ESC's loss I^2 R at the "
                      "motor current, and at full throttle the motor sees the ESC input voltage less I R (physics/motor.py MotorModel)")
    else:
        keys.append("electrical_efficiency_fallback")
        d["motor"] = ("fallback electrical efficiency (Rm or Io not in the record): policy electrical_efficiency_fallback, one value for motor and ESC "
                      "together, so the pack power is the shaft power over it alone and no ESC loss is added (physics/motor.py MotorModel.operating_point)")
    instead: dict[tuple[str, str], str] = {
        ("ct0", "calibrated"): "calibrated from the motor's thrust table (coefficients, calibrated_from)",
        ("cp0", "calibrated"): "calibrated from the motor's thrust table (coefficients, calibrated_from)",
        ("ct0", "none"): "physics/propeller.py typical_ct0 for the rpm estimate (coefficients)",
        ("cp0", "none"): "momentum theory with the policy figure of merit (figure_of_merit)",
    }
    specs: list[FieldSpec] = [("propeller", name, instead.get((name, origins[name]))) for name in ("ct0", "cp0")]
    efficiency = "policy electrical_efficiency_fallback in place of the DC motor model (motor)"
    specs += [("motor", "kv"), ("motor", "rm_ohm", efficiency), ("motor", "io_a", efficiency)]
    d["fields"] = _refs(ctx, specs)
    return d, keys


def rotor_path(ctx: _Ctx, thrust_per_rotor_n: float) -> tuple[dict, list[PolicyKey]]:
    """The rotor path (table, model or fallback) the engine takes for this thrust per rotor, with the rotor notes and what the
    path read: the matched table and its source, or the propeller coefficients (from the record, or calibrated from a table of
    the motor that is named with its source), the figure of merit without a cp0 and the motor model; and the policy values the
    path reads (the figure of merit by diameter and the pitch factor without a cp0, the fallback efficiency without Rm and Io)."""
    ac = ctx.cand.asm.aircraft
    ru = ac.rotor
    st = ru.state_for_thrust(thrust_per_rotor_n, ctx.rho, ac.pack.v_nom)
    d: dict[str, Any] = {"path": st.mode, "thrust_per_rotor_g": thrust_per_rotor_n / G * 1000.0, "rotor_notes": list(st.notes)}
    keys: list[PolicyKey] = []
    if st.mode == "table" and ru.table is not None:
        d["table"] = _table_ref(ctx, ru.table)
        d["how"] = (f"Pack power interpolated in the matched table at the thrust, times sqrt({TABLE_RHO:g} / rho) for the density, counted once "
                    "(physics/rotor.py RotorUnit._interp_table; the table's power is at the ESC input)")
    else:
        inputs, keys = _model_inputs(ctx)
        d.update(inputs)
    return d, keys


_FT_FROM = {"table": "the matched table's top point", "published": "the published maximum, the largest point measured on this propeller",
            "model": "the coefficient model", "none": "no full-throttle figure"}


def _figure_standing(ctx: _Ctx, fp: FigurePoint) -> tuple[bool, bool, str]:
    """Where a measured figure stands at the full-throttle point, written out apart from the engine: (bounded, one point, words). Its
    sag is computed when it states a current or is taken under a current bound (bounded); used as measured, at its own voltage (or
    with none stated) and the bench's density, it is one operating point; anywhere else it is a lower bound."""
    k = ctx.rho / ctx.cand.asm.aircraft.rotor.rho0
    bounded = fp.i_ref is not None or fp.i_bound is not None
    off = (fp.v_ref is not None and fp.v != fp.v_ref) or k != 1.0
    if not bounded:
        return False, False, "an estimate at the unloaded pack, no bound: it states no current and nothing bounds one"
    if fp.part_throttle:
        return True, False, "a lower bound of the full-throttle thrust, current and rpm: measured below full throttle, never one operating point"
    if not off:
        return True, True, "one operating point: used as measured, at its own voltage and the bench's density"
    return True, False, "a lower bound of the full-throttle thrust, current and rpm: off its own voltage or the bench's density, so part throttle there"


def _figure_rpms(ctx: _Ctx, fp: FigurePoint) -> tuple[float, float, str] | None:
    """A measured figure's rpm, written out apart from the engine: at its own voltage in the bench's air (n_ref) and taken to the
    loaded voltage V with its thrust (n_pt = n_ref V / V_ref below V_ref, n_ref at or above it), with the words: its own when it
    states one; else where the propeller's thrust coefficient lifts its thrust at V in the bench's air, 60 sqrt(T / (ct0 rho0 D^4));
    else where the thrust coefficient of the matched table's highest-rpm point does, n_hi sqrt(T / T_hi). None without either."""
    ru = ctx.cand.asm.aircraft.rotor
    r = 1.0 if fp.v_ref is None or fp.v >= fp.v_ref else fp.v / fp.v_ref
    if fp.rpm:
        return fp.rpm, fp.rpm * r, "its own rpm, x V / V_ref below its voltage"
    t_n = fp.thrust_g / 1000.0 * G * r * r
    if ru.prop.ct0:
        n_pt = 60.0 * math.sqrt(t_n / (ru.prop.ct0 * ru.rho0 * ru.prop.diameter_m**4))
        return n_pt / r, n_pt, "where the propeller's thrust coefficient lifts its thrust in the bench's air, 60 sqrt(T / (ct0 rho0 D^4))"
    pts = [q for q in ru.table.points if q.rpm and q.thrust_g > 0] if ru.table is not None else []
    if not pts:
        return None
    hi = max(pts, key=lambda q: q.rpm or 0.0)
    n_pt = (hi.rpm or 0.0) * math.sqrt(t_n / (hi.thrust_g / 1000.0 * G))
    return n_pt / r, n_pt, "where the thrust coefficient of the matched table's highest-rpm point lifts its thrust, n_hi sqrt(T / T_hi), an estimate"


def _figure_floor(ctx: _Ctx, fp: FigurePoint) -> float | None:
    """The rpm a measured figure proves full throttle turns at least here, written out apart from the engine: a bound's n_pt x
    sqrt(min(1, rho0 / rho)) (in denser air full throttle draws more current than the figure, so rho n^2 rises above rho0 n^2); a
    figure used as measured, its own n_pt; None for a figure no current bounds or without an rpm."""
    bounded, one_point, _words = _figure_standing(ctx, fp)
    rpms = _figure_rpms(ctx, fp)
    if not bounded or rpms is None:
        return None
    k = ctx.rho / ctx.cand.asm.aircraft.rotor.rho0
    return rpms[1] if one_point else rpms[1] * math.sqrt(min(1.0, 1.0 / k))


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def _figure_entry(ctx: _Ctx, fp: FigurePoint, supply: Any, model: Any) -> dict:
    """One figure measured on this propeller at the full-throttle point (physics/rotor.py RotorUnit._figure_point), restated apart
    from the engine: as measured; where it stands (`_figure_standing`); its thrust at the loaded voltage V, the figure's x min(1, rho
    / rho0) x min(1, V / V_ref)^2 (down, never up); V against the pack under its current (its own current scaled the same way, else
    the current bound it was taken under, the larger of the coefficient model's own and the motor's max_current_a, else no rotor
    current); and the rpm floor it proves (`_figure_floor`). The table it was read from is named with its source."""
    ru = ctx.cand.asm.aircraft.rotor
    k = ctx.rho / ru.rho0
    kd = min(1.0, k)
    sc = 1.0 if fp.v_ref is None or fp.v >= fp.v_ref else (fp.v / fp.v_ref) ** 2
    standing = _figure_standing(ctx, fp)[2]
    t_g = fp.thrust_g * kd * sc
    e: dict[str, Any] = {
        "what": fp.what, "from": fp.source, "standing": standing,
        "measured": {"thrust_g": fp.thrust_g, "current_a": fp.i_ref, "rpm": fp.rpm, "voltage_v": fp.v_ref,
                     "computation": "The figure as the rotor unit holds it (assembly._build_rotor_unit: the matched table's top point, or the published maximum)"},
        "thrust_g": {"value": fp.thrust_n / G * 1000.0, "formula_value": t_g, "formula_equal": _close(t_g, fp.thrust_n / G * 1000.0),
                     "computation": "The figure's thrust x min(1, rho / rho0) x min(1, V / V_ref)^2 at the loaded voltage V it was taken to: down, never up"},
    }
    table = ru.table if fp.source == "table" else _published_table(ctx)
    if table is not None:
        e["table"] = _table_ref(ctx, table)
    if fp.i_ref is not None:
        i = fp.i_ref * kd * sc
        e["current_a"] = {"value": fp.current_a, "formula_value": i, "formula_equal": _close(i, fp.current_a),
                          "computation": "The figure's current x min(1, rho / rho0) x min(1, V / V_ref)^2 at V"}
        v_again, how = supply(i), "The pack's terminal voltage with every rotor drawing the figure's current at V (physics/performance.py pack_supply): V solves V = supply(I(V))"
    elif fp.i_bound is not None:
        cands = ([model.current_a] if model is not None and model.current_a else []) + ([ru.motor.max_current_a] if ru.motor.max_current_a else [])
        bound = max(cands) if cands else None
        e["current_bound_a"] = {"value": fp.i_bound, "formula_value": bound, "formula_equal": _close(bound, fp.i_bound),
                                "computation": ("No current published with the figure: the most current per motor full throttle draws, the larger of the coefficient "
                                                "model's own on this supply and the motor's max_current_a (physics/rotor.py RotorUnit._current_bound)")}
        e["fields"] = _refs(ctx, [("motor", "max_current_a", "none: the coefficient model's current alone bounds it")])
        v_again, how = supply(fp.i_bound), ("The pack's terminal voltage under that current (physics/performance.py pack_supply): a lower bound of the loaded voltage, "
                                            "so the figure scaled to it stays a lower bound of the thrust")
    else:
        v_again, how = supply(0.0), ("No current with the figure and nothing to bound it: the pack at no rotor current, the unloaded voltage; the figure there is an "
                                     "estimate, not a bound, and the point is unverified (the Full-throttle thrust proof)")
    e["loaded_voltage"] = {"value": fp.v, "formula_value": v_again, "formula_equal": _close(v_again, fp.v), "computation": how}
    floor = _figure_floor(ctx, fp)
    held = fp.floor if fp.floor is not None else (fp.n_pt if fp.one_point and fp.bounded else None)
    if floor is not None or held is not None:
        e["rpm_floor"] = {"value": held, "formula_value": floor, "formula_equal": _close(floor, held),
                          "computation": ("The rpm full throttle turns at least here: a bound's n_pt x sqrt(min(1, rho0 / rho)), a figure used as measured its own n_pt; "
                                          "n_pt the figure's rpm taken to V with its thrust (" + ((_figure_rpms(ctx, fp) or (0.0, 0.0, "none"))[2]) + ")")}
    return e


def _published_table(ctx: _Ctx) -> ThrustTable | None:
    """The table the published maximum measured on this propeller comes from (the engine's own published_maximum, so no tolerance of
    assembly.py is restated); None without one."""
    ru = ctx.cand.asm.aircraft.rotor
    pub = published_maximum(ctx.cand.sel.motor_spec.thrust_tables, ru.prop)
    return pub[1] if pub is not None else None


def _model_entry(ctx: _Ctx, m: Any, supply: Any, r_esc: float, rho: float | None = None) -> dict:
    """The coefficient model's own full-throttle point on a supply at density rho (the build's unless given; physics/rotor.py
    RotorUnit._model_full_throttle), restated: its rpm (the bisection of MotorModel.max_rpm_at_voltage), the motor current for the
    propeller's torque there, cp0 rho n^2 D^5 / (2 pi) / Kt + Io, the pack's voltage under that current, the motor's terminal voltage
    at full duty, n / KV + I Rm, against that voltage less I R_esc, and the propeller's thrust at that rpm, ct0 rho n^2 D^4."""
    ru = ctx.cand.asm.aircraft.rotor
    mm, pm = ru.motor, ru.prop
    rho = ctx.rho if rho is None else rho
    n = m.rpm or 0.0
    i = mm.current_for_torque(pm.torque_at_rps(n / 60.0, rho) or 0.0)
    v = supply(i)
    t_g = (pm.thrust_at_rps(n / 60.0, rho) or 0.0) / G * 1000.0
    emf = n / mm.kv + i * (mm.rm_ohm or 0.0)
    return {
        "rpm": n, "computation": ("The rpm where n / KV + I Rm equals the pack's terminal voltage at all rotors' current less I R_esc, I from the propeller's torque "
                                  "at that rpm (physics/motor.py MotorModel.max_rpm_at_voltage, a bisection)"),
        "current_a": {"value": m.current_a, "formula_value": i, "formula_equal": _close(i, m.current_a),
                      "computation": "The motor current for the propeller's torque at that rpm, Q / Kt + Io with Q = cp0 rho n^2 D^5 / (2 pi) and Kt = 60 / (2 pi KV)"},
        "loaded_voltage": {"value": m.v_in, "formula_value": v, "formula_equal": _close(v, m.v_in),
                           "computation": "The pack's terminal voltage with every rotor drawing that current (physics/performance.py pack_supply)"},
        "motor_voltage": {"value": m.v_motor, "formula_value": emf, "formula_equal": _close(emf, (m.v_motor if m.v_motor is not None else v - i * r_esc)),
                          "computation": (f"At full duty the motor's terminal voltage, n / KV + I Rm, is the pack's voltage less I R_esc ({r_esc:g} ohm here): the "
                                          "bisection's own condition, evaluated at its rpm")},
        "thrust_g": {"value": m.thrust_n / G * 1000.0, "formula_value": t_g, "formula_equal": _close(t_g, m.thrust_n / G * 1000.0),
                     "computation": "The propeller's thrust at that rpm, ct0 rho n^2 D^4 (physics/propeller.py PropModel.thrust_at_rps)"},
    }


def full_throttle_keys(ctx: _Ctx, pack: Sequence[PolicyKey]) -> list[PolicyKey]:
    """The policy values the full-throttle point reads: the voltage behind the pack (twr_at_voltage), the pack's resistance (`pack`,
    the keys the discharge reads), the ESC's series resistance (esc_block) and, where a coefficient model exists (its point is a
    candidate, or gives the rpm), the coefficient model's."""
    keys: list[PolicyKey] = ["twr_at_voltage", *pack]
    keys += esc_block(ctx)[1]
    ft = ctx.cand.full_throttle
    if ft.model is not None or "model" in (ft.source, ft.rpm_source):
        keys += _model_inputs(ctx)[1]
    return keys


def _ft_selection(ctx: _Ctx) -> tuple[float, str]:
    """The full-throttle thrust per rotor (g) the candidates give, written out apart from the engine, with the rule's words: the
    largest lower bound among the figures measured on this propeller (a weaker one proves less); the lower of it and the coefficient
    model's own point; with neither, a figure no current bounds (its estimate at the unloaded pack); with nothing, none."""
    ft, ru = ctx.cand.full_throttle, ctx.cand.asm.aircraft.rotor
    kd = min(1.0, ctx.rho / ru.rho0)
    rows = []
    for fp in ft.figures:
        sc = 1.0 if fp.v_ref is None or fp.v >= fp.v_ref else (fp.v / fp.v_ref) ** 2
        rows.append((_figure_standing(ctx, fp)[0], fp.thrust_g * kd * sc))
    bounds = [t for ok, t in rows if ok]
    model_g = ft.model.thrust_n / G * 1000.0 if ft.model is not None else None
    best = max(bounds) if bounds else None
    if model_g is not None and (best is None or model_g < best):
        return model_g, "the coefficient model's own point, below every measured lower bound" if best is not None else "the coefficient model's own point, no figure measured on this propeller bounds it"
    if best is not None:
        return best, "the largest measured lower bound, at or below the coefficient model's own point" if model_g is not None else "the largest measured lower bound (no coefficient model)"
    if rows:
        return max(t for _ok, t in rows), "a figure no current bounds, at the unloaded pack: an estimate, unverified"
    return 0.0, "nothing: no figure measured on this propeller and no coefficient model"


def full_throttle_point(ctx: _Ctx) -> dict:
    """The candidate's one full-throttle point (physics/performance.py full_throttle, PHY-012), which thrust-to-weight, maximum
    payload, climb, cruise authority, motor-out, the hover throttle fraction and the tip Mach read: thrust per rotor and what gives it
    (`bound_by`: the matched table's top point, the published maximum measured on this propeller, or the coefficient model), the
    voltage behind the pack (policy twr_at_voltage), the loaded pack voltage and the currents solved through the pack's resistance
    (the one the discharge uses), the ESC's series resistance (esc_block), the rpm with its source and the engine's notes. Every
    candidate is restated apart from the engine: each figure measured on this propeller (`figures`, `_figure_entry`: its thrust at
    the loaded voltage, the voltage against the pack under its current, the rpm floor it proves) and the coefficient model's own point
    (`model`, `_model_entry`); `thrust` checks the rule that picks among them (`_ft_selection`: the largest measured lower bound, and
    the lower of it and the model's), and `figure` and `table` name the figure that gives the thrust, `loaded_voltage` checks V
    against the pack's terminal voltage under the rotors' current (physics/performance.py pack_supply). `verified` is false where the
    thrust comes from a figure no current bounds."""
    ac = ctx.cand.asm.aircraft
    ru, ft = ac.rotor, ctx.cand.full_throttle
    supply = pack_supply(ac, ft.v_policy)
    per_rotor_g = ft.thrust_per_rotor_n / G * 1000.0
    d: dict[str, Any] = {"per_rotor_g": per_rotor_g, "bound_by": ft.source, "rpm": ft.rpm, "rpm_source": ft.rpm_source, "policy_voltage_v": ft.v_policy,
                         "loaded_voltage_v": ft.v_loaded, "pack_current_a": ft.pack_current_a, "rotor_current_a": ft.rotor_current_a,
                         "pack_resistance_ohm": ft.r_pack_ohm, "esc": esc_block(ctx)[0], "verified": ft.verified, "notes": list(ft.notes)}
    d["how"] = ("Every figure measured on this propeller (the matched table's top point and the published maximum, once where they are the same measurement) is "
                f"taken from where it was measured (its voltage V_ref, the bench's density rho0 = {ru.rho0:.7g} kg/m3, physics/rotor.py TABLE_RHO) to the loaded "
                "voltage V and the build's density rho, never up: thrust and current x (V / V_ref)^2 below V_ref and held at V_ref above it, x rho / rho0 into "
                "thinner air at the figure's rpm and held at the bench's density in denser air; V solves V = the pack's terminal voltage under all rotors' current "
                "at that current (physics/performance.py pack_supply), a figure that states no current under the most current full throttle draws. Used as "
                "measured, at V_ref and rho0, a figure is one operating point; anywhere else its thrust, current and rpm are lower bounds and V an upper bound. A "
                "figure takes no ESC loss of its own: it was measured at the ESC input, the bench's ESC included. The coefficient model's own point solves the DC "
                "motor against the same pack, the motor seeing its voltage less I R_esc. The thrust is the largest measured lower bound, and the lower of it and the "
                "model's (physics/rotor.py RotorUnit.full_throttle)")
    d["figures"] = [_figure_entry(ctx, fp, supply, ft.model) for fp in ft.figures]
    if ft.model is not None:
        d["model"] = _model_entry(ctx, ft.model, supply, ru.motor.esc_r_ohm)
        inputs, _keys = _model_inputs(ctx)
        d.update({k: val for k, val in inputs.items() if k not in ("figure_of_merit", "esc")})  # the model needs ct0 and cp0: no figure of merit enters it
    want, rule = _ft_selection(ctx)
    d["thrust"] = {"value": per_rotor_g, "formula_value": want, "formula_equal": _close(want, per_rotor_g), "rule": rule,
                   "computation": ("The largest lower bound among the figures measured on this propeller (figures; a weaker one proves less), and the lower of it and the "
                                   "coefficient model's own point (model); with neither, a figure no current bounds, at the unloaded pack (physics/rotor.py "
                                   "RotorUnit.full_throttle)")}
    fig = next((fp for fp in ft.figures if fp.source == ft.source), None)
    if fig is not None:
        d["figure"] = {"thrust_g": fig.thrust_g, "current_a": fig.i_ref, "rpm": fig.rpm, "voltage_v": fig.v_ref,
                       "computation": "The measured figure that gives the thrust, as the rotor unit holds it (assembly._build_rotor_unit: the table's top point, or the published maximum)"}
        entry = d["figures"][ft.figures.index(fig)]
        if "table" in entry:
            d["table"] = entry["table"]
    elif ft.source == "none":
        d["how"] = "No matched table, no published maximum measured on this propeller and no coefficients with a motor model: no full-throttle thrust"
    if ft.rotor_current_a is not None:
        v_again = supply(ft.rotor_current_a)
        d["loaded_voltage"] = {"value": ft.v_loaded, "formula_value": v_again, "formula_equal": _close(v_again, ft.v_loaded),
                               "computation": ("The pack's terminal voltage with every rotor at the rotor current and the continuous load drawing through the "
                                               "pack's resistance (physics/performance.py pack_supply)")}
    return d


def _upper_estimate(ctx: _Ctx, fp: FigurePoint, least: float, ft: FullThrottle | None = None) -> float | None:
    """The upper estimate of the full-throttle rpm from a measured figure, written out apart from the engine, never below `least`
    (the largest floor): with V the most the loaded voltage can be (the figure's loaded voltage where it states a current, else the
    pack at no rotor current), k = rho / rho0, the figure's current at V i = I_ref min(1, k) min(1, V
    / V_ref)^2 and its rpm (`_figure_rpms`), the ceiling KV (V - i R), R the figure's own resistance at the ESC input (V_ref - n_ref /
    KV) / I_ref (else the record's Rm with at least Io, else 0); below V_ref max(least, ceiling), else max(least, min(n_ref V / V_ref
    sqrt(max(1, 1 / k)), ceiling)). `ft` is the full-throttle point it reads, the candidate's own by default."""
    ac, ft = ctx.cand.asm.aircraft, ft or ctx.cand.full_throttle
    mm = ac.rotor.motor
    rpms = _figure_rpms(ctx, fp)
    if rpms is None:
        return None
    n_ref, _n_pt, _how = rpms
    # the most the loaded voltage can be: the pack under the figure's own current, else the pack at no rotor current
    v = fp.v if fp.i_ref is not None else pack_supply(ac, ft.v_policy)(0.0)
    v_ref, i_ref, k = fp.v_ref, fp.i_ref, ctx.rho / ac.rotor.rho0
    below = v_ref is not None and v < v_ref
    i = None if i_ref is None else i_ref * min(1.0, k) * (((v / v_ref) ** 2) if below and v_ref else 1.0)
    r_own = (v_ref - n_ref / mm.kv) / i_ref if v_ref and i_ref and not fp.part_throttle else None  # at full duty only
    if r_own is not None and r_own >= 0.0 and i is not None:
        ceiling = mm.kv * max(0.0, v - i * r_own)
    elif mm.rm_ohm is not None and mm.rm_ohm > 0:
        ceiling = mm.kv * max(0.0, v - max(mm.io_a or 0.0, i or 0.0) * mm.rm_ohm)
    else:
        ceiling = mm.kv * v
    if below or fp.part_throttle:
        return max(least, ceiling)
    raw = n_ref * (1.0 if v_ref is None else v / v_ref) * math.sqrt(max(1.0, 1.0 / k))
    return max(least, min(raw, ceiling))


def _upper_of(ctx: _Ctx, least: float, ft: FullThrottle | None = None) -> tuple[float | None, FigurePoint | None]:
    """The estimate from above the figures give, written out apart from the engine: the smallest `_upper_estimate` of the figures that
    are lower bounds (else the figure that gives the thrust), with the figure that gives it; None without an rpm to carry. `ft` is
    the full-throttle point it reads, the candidate's own by default."""
    ft = ft or ctx.cand.full_throttle
    figs = [fp for fp in ft.figures if _figure_standing(ctx, fp)[0]] or [fp for fp in ft.figures if fp.source == ft.source]
    rows = [(u, fp) for fp in figs if (u := _upper_estimate(ctx, fp, least, ft)) is not None]
    if not rows:
        return None, None
    return min(rows, key=lambda r: r[0])


def full_throttle_rpm(ctx: _Ctx, ft: FullThrottle | None = None) -> dict:
    """The full-throttle rpm the tip Mach reads: the point's `ft` (the candidate's tip point at full charge, PHY-029; the candidate's
    own full-throttle point, full_throttle_point, by default), with its source (physics/rotor.py
    RotorFullThrottle.rpm_source), the figure it is from (`rpm_figure`) and how that source computes it. `floor` restates the largest
    rpm the figures measured on this propeller prove here (each figure's `_figure_floor`), which holds whichever candidate gives the
    thrust. Where the source has a closed form, `formula_value` is that formula evaluated on the record's figures and `formula_equal`
    says whether it gives the engine's rpm: the figure's own rpm used as measured; where the propeller's thrust coefficient, or that of
    the matched table's highest-rpm point, lifts the figure's thrust in the bench's air; the upper estimate from the figure and the
    motor's KV (`_upper_estimate`, never below the floor); the motor's no-load estimate at the loaded voltage, never below the floor.
    The model's rpm is the bisection of MotorModel.max_rpm_at_voltage against the pack, restated in `model` (its own condition at its
    rpm), and it stands only where it turns at least the floor."""
    ac = ctx.cand.asm.aircraft
    ru, ft = ac.rotor, ft or ctx.cand.full_throttle
    mm, src, rpm, v = ru.motor, ft.rpm_source, ft.rpm or 0.0, ft.v_loaded
    floors = [f for f in (_figure_floor(ctx, fp) for fp in ft.figures) if f is not None]
    floor = max(floors) if floors else None
    d: dict[str, Any] = {"rpm": rpm, "from": src, "loaded_voltage_v": v, "thrust_from": ft.source, "rpm_figure": ft.rpm_figure or None}
    if floor is not None or ft.floor is not None:
        d["floor"] = {"value": ft.floor, "formula_value": floor, "formula_equal": _close(floor, ft.floor),
                      "computation": ("The largest rpm the figures measured on this propeller prove full throttle turns here: each bound's n_pt x sqrt(min(1, rho0 / "
                                      "rho)), a figure used as measured its own n_pt (physics/rotor.py RotorUnit.full_throttle)")}
    least = floor or 0.0
    n_hi, hi_fig = _upper_of(ctx, least, ft) if floor is not None or ft.figures else (None, None)
    if src == "model":
        d["how"] = ("The coefficient model's own full-throttle point on the loaded pack: the rpm where E + I Rm equals the pack's terminal voltage at all "
                    "rotors' current less I R_esc, I from the propeller's torque at that rpm (physics/motor.py MotorModel.max_rpm_at_voltage)"
                    + ("" if floor is None else "; held between the rpm the figures measured on this propeller prove here (floor) and their estimate from "
                       "above, min(upper, max(model, floor)), and inside both, so its own (physics/rotor.py RotorUnit._between)"))
        if ft.model is not None:
            d["model"] = _model_entry(ctx, ft.model, pack_supply(ac, ft.v_policy), mm.esc_r_ohm)
            d["at_least_floor"] = floor is None or rpm >= floor * (1.0 - 1e-12)
            if n_hi is not None and floor is not None:
                d["within_upper"] = {"value": n_hi, "within": rpm <= n_hi * (1.0 + 1e-12),
                                     "computation": "The smallest estimate from above of the figures that are lower bounds (_upper_estimate), which the model's rpm stays under"}
        inputs, _keys = _model_inputs(ctx)  # the torque curve's coefficients, a calibrated one with the table it came from, the motor and the ESC
        d.update({k: val for k, val in inputs.items() if k != "figure_of_merit"})
        return d
    fig = next((fp for fp in ft.figures if fp.source == (ft.rpm_figure or ft.source)), None)
    formula: float | None = None
    if src in ("table", "published") and fig is not None:
        d["how"] = "The measured figure's own rpm, used as measured (at its own voltage and the bench's density): one operating point of the figure's rotor"
        formula = fig.rpm
    elif src in ("propeller", "table_estimate") and fig is not None:
        rpms = _figure_rpms(ctx, fig)
        d["how"] = ("The figure states no rpm and is used as measured (at its own voltage and the bench's density): "
                    + ("where the propeller's thrust coefficient lifts its thrust in the bench's air, 60 sqrt(T / (ct0 rho0 D^4))" if src == "propeller" else
                       "where the thrust coefficient of the matched table's highest-rpm point lifts its thrust (thrust ~ rpm^2 at a fixed propeller), "
                       "n_hi sqrt(T / T_hi), an estimate"))
        formula = None if rpms is None else rpms[1]
    elif src == "floor":
        d["how"] = ("The floor, the least full throttle turns here: the rpm is min(upper, max(model, floor)), and the floor binds where the coefficient model's "
                    "own point turns slower than the rpm the figures measured on this propeller prove (it contradicts the measurement), where their estimate "
                    "from above meets it (the motor record cannot turn more), or where nothing gives the rotor's rpm and the motor's no-load estimate lies "
                    "below it (physics/rotor.py RotorUnit._between, _figure_rpm)")
        formula = floor
        if ft.model is not None:
            d["model"] = _model_entry(ctx, ft.model, pack_supply(ac, ft.v_policy), mm.esc_r_ohm)
            d["model_below_floor"] = (ft.model.rpm or 0.0) < least
    elif src == "upper_estimate" and fig is not None:
        above = ft.model is not None and (ft.model.rpm or 0.0) > (n_hi or 0.0)
        d["how"] = ("An estimate from above, the smallest of the figures that are lower bounds here ("
                    + ("the coefficient model's own point turns faster than it allows" if above else "no coefficient model gives the rpm") + "). Below a figure's "
                    "voltage the most the rotor turns at the most the loaded voltage V can be while drawing at least the figure's current i, KV (V - i R) with the "
                    "figure's own resistance at the ESC input R = (V_ref - n_ref / KV) / I_ref (the motor record's Rm for a part-throttle point); at or above it "
                    "the figure's rpm x V / V_ref, x sqrt(rho0 / rho) in thinner air, within that most; never below the floor (physics/rotor.py "
                    "RotorUnit._upper_of, _upper_rpm, _rpm_ceiling)")
        formula = n_hi
        fig = hi_fig or fig
        if above and ft.model is not None:
            d["model"] = _model_entry(ctx, ft.model, pack_supply(ac, ft.v_policy), mm.esc_r_ohm)
            d["model_above_upper"] = True
    elif mm.has_dc_model:
        fv = (fig.v if fig.i_ref is not None else pack_supply(ac, ft.v_policy)(0.0)) if fig is not None else v
        d["how"] = ("The motor's no-load estimate at the loaded voltage, KV x (V - Io x Rm), the rpm where the voltage equals the back-EMF plus the no-load "
                    "current through Rm (MotorModel.max_rpm_at_voltage at zero torque), never below the floor: nothing gives the rotor's rpm (no rpm with the "
                    "figure, no thrust coefficient, no rpm in a matched table)")
        formula = max(max(0.0, mm.kv * (fv - (mm.io_a or 0.0) * (mm.rm_ohm or 0.0))), floor or 0.0)
    else:
        fv = (fig.v if fig.i_ref is not None else pack_supply(ac, ft.v_policy)(0.0)) if fig is not None else v
        droop = fallback_rpm_droop()
        d["how"] = (f"{droop:g} x KV x the loaded voltage: the loaded-droop fallback of a motor without Rm and Io (MotorModel.max_rpm_at_voltage), never "
                    "below the floor; nothing gives the rotor's rpm (no rpm with the figure, no thrust coefficient, no rpm in a matched table)")
        formula = max(droop * mm.kv * fv, floor or 0.0)
    specs: list[FieldSpec] = [("motor", "kv")]
    if mm.has_dc_model:
        specs += [("motor", "rm_ohm"), ("motor", "io_a")]
    d["fields"] = _refs(ctx, specs)
    if fig is not None:
        d["figure"] = {"thrust_g": fig.thrust_g, "current_a": fig.i_ref, "rpm": fig.rpm, "voltage_v": fig.v_ref,
                       "computation": "The measured figure the rpm is from, as the rotor unit holds it"}
    d["formula_value"] = formula
    d["formula_equal"] = formula is not None and math.isclose(formula, rpm, rel_tol=1e-9, abs_tol=1e-9)
    return d


def rating_current_block(ctx: _Ctx) -> tuple[dict, list[FieldSpec], list[PolicyKey]]:
    """The full-throttle current per motor the ratings read (physics/performance.py rating_current, PHY-012): the Motor current to ESC
    proof, the Full-throttle current proof, the wiring runs and the per-amp hardware mass. Restated apart from the engine on the pack at
    full charge (its open-circuit voltage at a full charge behind its resistance, every rotor drawing the current, no continuous
    load): each figure measured on this propeller with its current taken up, never down, I_ref x max(1, (V / V_ref)^2) x max(1, rho /
    rho0), V against the pack under it; the coefficient model's own full-throttle current on that pack without the ESC's drop
    (`_model_entry`); the largest of them (`formula_value`); where no figure measured at full throttle states a current, the larger of
    the model's and the motor's max_current_a; else none. Returns (entry, the part fields it read, the policy values)."""
    asm = ctx.cand.asm
    ru, pack, n = asm.aircraft.rotor, asm.aircraft.pack, ctx.cand.sel.rotors
    rc = asm.rating
    v_full, r = pack.ocv(1.0), pack.r_pack_ohm
    supply = rating_supply(v_full, r, n)
    k = ctx.rho / ru.rho0
    keys: list[PolicyKey] = [("ocv_per_cell", ctx.cand.sel.battery.chemistry), "ir_reference_c"]
    if ctx.cand.sel.battery.ir_mohm_per_cell is None:
        keys.append(("default_ir_mohm_per_cell", ctx.cand.sel.battery.chemistry))
    if ctx.req.temperature_c < ctx.used.ir_reference_c:
        keys.append("ir_temp_coeff_per_c")
    specs: list[FieldSpec] = [("battery", "cells"), ("battery", "capacity_mah"),
                              ("battery", "ir_mohm_per_cell", f"policy default_ir_mohm_per_cell for {ctx.cand.sel.battery.chemistry}, scaled by 1000 mAh over the capacity")]
    rows: list[dict] = []
    amps: list[float] = []
    figure_amps: list[float] = []
    rated_amps: list[float] = []
    for c in (rc.candidates if rc is not None else []):
        if c.source == "model":
            row: dict[str, Any] = {"from": "model", "what": c.what, "words": c.words, "current_a": {"value": c.current_a}, "voltage_v": c.v,
                                   "computation": ("The coefficient model's own full-throttle current on the pack at full charge without the ESC's drop: the rpm where n / "
                                                   "KV + I Rm equals the pack's voltage under all rotors' current, I from the propeller's torque there")}
            check = ru._model_full_throttle(ctx.rho, supply, r_esc=0.0)
            if check is not None:
                again = _model_entry(ctx, check, supply, 0.0)
                row["model"] = again
                row["current_a"].update({"formula_value": again["current_a"]["formula_value"], "formula_equal": _close(again["current_a"]["formula_value"], c.current_a),
                                         "computation": "The motor current for the propeller's torque at the model's rpm (model)"})
                amps.append(again["current_a"]["formula_value"])
            specs += [("propeller", "ct0", "calibrated from the motor's thrust table"), ("propeller", "cp0", "calibrated from the motor's thrust table"),
                      ("motor", "kv"), ("motor", "rm_ohm"), ("motor", "io_a")]
            keys += [key for key in _model_inputs(ctx)[1] if key not in esc_block(ctx)[1]]
        elif c.source == "motor_rating":
            rated = ru.motor.max_current_a
            row = {"from": "motor_rating", "what": c.what, "words": c.words,
                   "current_a": {"value": c.current_a, "formula_value": rated, "formula_equal": _close(rated, c.current_a),
                                 "computation": ("The motor record's max_current_a: no figure measured at full throttle on this propeller states a current (a "
                                                 "part-throttle point's is a lower bound), so the motor's rating stands beside the model, the larger read")}}
            specs.append(("motor", "max_current_a"))
            rated_amps.append(rated or 0.0)
        else:
            vr, i_ref = c.v_ref, c.i_ref or 0.0
            up = i_ref * (1.0 if not vr else (c.v / vr) ** 2 if c.v > vr else c.v / vr) * max(1.0, k)
            v_again = supply(c.current_a)
            row = {"from": c.source, "what": c.what, "words": c.words, "measured": {"current_a": c.i_ref, "voltage_v": vr,
                                                                                   "computation": "The figure's own current and voltage, as the rotor unit holds it"},
                   "current_a": {"value": c.current_a, "formula_value": up, "formula_equal": _close(up, c.current_a),
                                 "computation": ("The most current the figure allows at the pack's voltage V: I_ref x (V / V_ref)^2 above its voltage, I_ref x V / V_ref "
                                                 "below it (full throttle turns at least V / V_ref of its rpm, so I = (V - E) / R is at most V / V_ref of its current), "
                                                 "x max(1, rho / rho0)")},
                   "voltage": {"value": c.v, "formula_value": v_again, "formula_equal": _close(v_again, c.v),
                               "computation": "The pack at full charge under all rotors drawing that current (physics/performance.py rating_supply): V solves V = supply(I(V))"}}
            table = ru.table if c.source == "table" else _published_table(ctx)
            if table is not None:
                row["table"] = _table_ref(ctx, table)
            amps.append(up)
            figure_amps.append(up)
        rows.append(row)
    # where a full-throttle figure states a current, the largest of the figures and the model; else the larger of the model's and the
    # motor's rating; else none; never below a point measured below full throttle, taken down to the pack (a lower limit)
    pool = amps if figure_amps else amps + rated_amps
    lows: list[dict] = []
    least: list[float] = []
    for c in (rc.minimums if rc is not None else []):
        vr, i_ref = c.v_ref, c.i_ref or 0.0
        down = i_ref * (min(1.0, (c.v / vr) ** 2) if vr else 1.0) * min(1.0, k)
        v_again = supply(c.current_a)
        lows.append({"from": c.source, "what": c.what, "words": c.words, "measured": {"current_a": c.i_ref, "voltage_v": vr,
                                                                                      "computation": "The point as the rotor unit holds it, measured below full throttle"},
                     "current_a": {"value": c.current_a, "formula_value": down, "formula_equal": _close(down, c.current_a),
                                   "computation": ("The point's current taken down, never up, a lower limit: I_ref x min(1, (V / V_ref)^2) x min(1, rho / rho0); "
                                                   "full throttle draws at least what part throttle drew at the same voltage")},
                     "voltage": {"value": c.v, "formula_value": v_again, "formula_equal": _close(v_again, c.v),
                                 "computation": "The pack at full charge under all rotors drawing that current (physics/performance.py rating_supply)"}})
        least.append(down)
    want = max(max(pool, default=0.0), max(least, default=0.0)) if (pool or least) else None
    value = rc.current_a if rc is not None else None
    e: dict[str, Any] = {
        "value": value, "from": rc.source if rc is not None else "none", "pack_full_charge_v": v_full, "pack_resistance_ohm": r, "rotors": n,
        "candidates": rows, "minimums": lows, "formula_value": want, "formula_equal": _close(want, value),
        "computation": ("The largest candidate: the figures measured at full throttle on this propeller taken up to the pack at full charge and the coefficient "
                        "model's own current there without the ESC's drop; with no such figure, the larger of the model's and the motor's max_current_a; never "
                        "below a point measured below full throttle taken down to the pack (minimums), which hold it, unverified, where the candidates fall "
                        "under them or none exists; else none (physics/performance.py rating_current)"),
        "note": rc.note if rc is not None else "",
    }
    if not pool:
        specs.append(("motor", "max_current_a", MOTOR_CURRENT_UNKNOWN))
    return e, specs, keys


def lead_current_restated(ctx: _Ctx, rating: Mapping[str, Any]) -> tuple[float | None, str, list[FieldSpec]]:
    """The current per rotor the leads and the wiring and hardware mass are sized for (assembly.lead_current), restated apart from the
    engine from `rating_current_block`'s rating (`rating`): the rating current; where a part-throttle lower limit holds the rating, the
    larger of it and the ESC record's cont_current_a; where nothing gives one, the ESC record's cont_current_a. Returns (current, its
    source in words, the fields it reads)."""
    esc = ctx.cand.sel.esc_spec
    if rating.get("value") is not None and rating.get("from") == "part_throttle" and esc is not None and rating.get("formula_value") is not None:
        return (max(rating["formula_value"], esc.cont_current_a),
                ("part_throttle: the larger of the lower limit a point measured below full throttle sets and the ESC record's cont_current_a, "
                 "nothing giving an upper estimate of the motor's full-throttle current"), [("esc", "cont_current_a")])
    if rating.get("value") is not None:
        return rating.get("formula_value"), "rating: the full-throttle current for the ratings (rating_current)", []
    if esc is not None:
        return esc.cont_current_a, "esc_rating: the ESC record's cont_current_a, nothing giving the motor's full-throttle current", [("esc", "cont_current_a")]
    return None, "none: no full-throttle current and no ESC rating", []


def pack_current_block(ctx: _Ctx, rating: Mapping[str, Any]) -> tuple[dict, list[FieldSpec], list[PolicyKey]]:
    """The pack's current at full throttle the pack leads are sized for (Performance.pack_full_throttle_current_a; assembly.lead_current,
    physics/performance.py pack_full_throttle_current), restated apart from the engine: the current per rotor i, the rating current as
    `rating_current_block` restates it (`rating`), where it gives none the ESC record's cont_current_a; the continuous loads P_c, the
    policy avionics_overhead_w, each avionics part's power (power_w, an onboard computer's power_w_typ, a fibre kit's
    airborne_power_w; a receiver or VTX the build takes from its stack, ENG-140, with its own power_w) and the request's equipment_w; the pack at full charge, V_full behind R; V = (a + sqrt(a^2 - 4 R P_c)) / 2 with a = V_full - R N i (a / 2 where
    the root vanishes, 0 where a is not positive), and I = N i + P_c / V (`formula_value`). Returns (entry, fields, policy values)."""
    sel, asm = ctx.cand.sel, ctx.cand.asm
    pack, n, pc = asm.aircraft.pack, sel.rotors, asm.pack_current
    v_full, r = pack.ocv(1.0), pack.r_pack_ohm
    keys: list[PolicyKey] = ["avionics_overhead_w"]
    i_rotor, frm, specs = lead_current_restated(ctx, rating)
    p_c = ctx.used.avionics_overhead_w
    for comp in [*sel.avionics.values(), *sel.integrated_parts().values()]:
        p_c += (comp.airborne_power_w or 0.0) if isinstance(comp, FibreKit) else (getattr(comp, "power_w", None) or getattr(comp, "power_w_typ", None) or 0.0)
    p_c += ctx.req.equipment_w  # the request's mission equipment draws from the pack (DECISIONS.md section 2)
    want = v = None
    if i_rotor is not None:
        a = v_full - r * n * i_rotor
        if r <= 0.0:
            v = v_full
        elif a <= 0.0:
            v = 0.0
        else:
            disc = a * a - 4.0 * r * p_c
            v = 0.5 * a if disc < 0.0 else 0.5 * (a + math.sqrt(disc))
        want = n * i_rotor + (p_c / v if v > 0.0 else 0.0)
    value = pc.current_a if pc is not None else None
    e: dict[str, Any] = {
        "value": value, "from": frm, "current_per_rotor_a": i_rotor, "rotors": n, "continuous_load_w": {"value": pc.continuous_w if pc is not None else None,
                                                                                                    "formula_value": p_c, "formula_equal": _close(p_c, pc.continuous_w if pc is not None else None),
                                                                                                    "computation": ("Policy avionics_overhead_w plus each avionics part's power figure, the "
                                                                                                                    "parts on the stack included (assembly.assemble)")},
        "pack_full_charge_v": v_full, "pack_resistance_ohm": r, "terminal_v": v, "formula_value": want, "formula_equal": _close(want, value),
        "computation": ("I = N i + P_c / V, V the pack at full charge under that draw: the upper root of V = V_full - R (N i + P_c / V) (physics/performance.py "
                        "terminal_voltage), i the rating current, else the ESC's continuous rating per channel"),
        "note": pc.note if pc is not None else "",
    }
    return e, specs, keys


def stand_block(ctx: _Ctx) -> tuple[dict, list[FieldSpec], list[PolicyKey]]:
    """The most thrust per motor a thrust stand carries on the build's propeller (Performance.stand_thrust_g, physics/performance.py
    stand_thrust, WSH-010), restated apart from the engine: on a stiff bench supply at the pack's full charge in the bench's air, each
    figure measured on this propeller taken up, never down, x max(1, (V_full / V_ref)^2), and the coefficient model's own full
    throttle there without an ESC drop (`_model_entry` on that supply and density); the largest of them. Returns (entry, fields, policy
    values)."""
    ru, pack = ctx.cand.asm.aircraft.rotor, ctx.cand.asm.aircraft.pack
    v_full = pack.ocv(1.0)
    st = performance_mod.stand_thrust(ru, pack)
    rows: list[dict] = []
    vals: list[float] = []
    specs: list[FieldSpec] = []
    keys: list[PolicyKey] = [("ocv_per_cell", ctx.cand.sel.battery.chemistry)]
    for source, what, thrust_g, v_ref in st.candidates:
        if source == "model":
            m = ru._model_full_throttle(ru.rho0, lambda _i: v_full, r_esc=0.0)
            row: dict[str, Any] = {"from": "model", "what": what, "thrust_g": thrust_g,
                                   "computation": "The coefficient model's own full throttle on a stiff supply at the pack's full charge in the bench's air, without an ESC drop"}
            if m is not None:
                row["model"] = _model_entry(ctx, m, lambda _i: v_full, 0.0, ru.rho0)
                vals.append(row["model"]["thrust_g"]["formula_value"])
            keys += [key for key in _model_inputs(ctx)[1] if key not in esc_block(ctx)[1]]
            specs += [("motor", "kv"), ("motor", "rm_ohm"), ("motor", "io_a")]
        else:
            fp = next((f for f in ctx.cand.full_throttle.figures if f.source == source), None)
            measured = fp.thrust_g if fp is not None else None
            up = (measured or 0.0) * (max(1.0, (v_full / v_ref) ** 2) if v_ref else 1.0)
            row = {"from": source, "what": what, "thrust_g": {"value": thrust_g, "formula_value": up, "formula_equal": _close(up, thrust_g),
                                                             "computation": "The figure's thrust x max(1, (V_full / V_ref)^2): taken up, never down, to the pack's full charge"},
                   "measured": {"thrust_g": measured, "voltage_v": v_ref, "computation": "The figure as the rotor unit holds it"}}
            vals.append(up)
        rows.append(row)
    lows: list[dict] = []
    least: list[float] = []
    for source, what, thrust_g, v_ref in st.minimums:  # a point measured below full throttle: a lower limit, taken down, never up
        fp = next((f for f in ctx.cand.full_throttle.figures if f.source == source), None)
        measured = fp.thrust_g if fp is not None else None
        down = (measured or 0.0) * (min(1.0, (v_full / v_ref) ** 2) if v_ref else 1.0)
        lows.append({"from": source, "what": what, "thrust_g": {"value": thrust_g, "formula_value": down, "formula_equal": _close(down, thrust_g),
                                                                "computation": "The point's thrust x min(1, (V_full / V_ref)^2): taken down, never up, a lower limit"},
                     "measured": {"thrust_g": measured, "voltage_v": v_ref, "computation": "The point as the rotor unit holds it, measured below full throttle"}})
        least.append(down)
    held = bool(vals) and max(least, default=0.0) > max(vals)  # a lower limit above every candidate: unverified, no stand figure
    want = None if (not vals or held) else max(vals)
    e = {"value": st.thrust_g, "from": st.source, "pack_full_charge_v": v_full, "candidates": rows, "minimums": lows, "formula_value": want,
         "formula_equal": _close(want, st.thrust_g),
         "computation": ("The largest candidate: each figure measured at full throttle on this propeller taken up to the pack's full charge, and the coefficient "
                         "model's own full throttle there in the bench's air; none, unverified, where a point measured below full throttle, taken down to it "
                         "(minimums), lies above every candidate, or without a candidate (physics/performance.py stand_thrust)"), "note": st.note}
    return e, specs, keys


def hover_duty_block(ctx: _Ctx) -> dict:
    """The throttle the ESC applies at hover (Performance.hover_duty), the throttle_headroom check's value, restated apart from the
    engine on the hover rotor path (physics/rotor.py RotorUnit._model, physics/motor.py MotorModel.operating_point): the hover rpm from
    the propeller's thrust coefficient (typical_ct0 without one), the shaft power at the hover thrust, the motor current Q / Kt + Io
    with Q the shaft power over omega, the motor's terminal voltage n / KV + I Rm, and the duty (V_m + I R_esc) / V, V the pack's terminal
    voltage at the hover current (the nominal voltage less the pack's resistance times the loaded hover current, PHY-017), R_esc the ESC's
    series resistance (esc_block); on the fallback efficiency (no Rm and Io) the back-EMF over 0.9 over V. None on a table path, which
    computes no duty."""
    ac = ctx.cand.asm.aircraft
    mm, pm = ac.rotor.motor, ac.rotor.prop
    hs = hover_state(ac, ctx.rho)
    d: dict[str, Any] = {"value": hs.duty, "path": hs.mode, "esc": esc_block(ctx)[0]}
    if hs.duty is None:
        d["computation"] = "None: the hover point is read from the matched thrust table, which gives power and current, not a duty"
        return d
    t = hs.thrust_per_rotor_n
    n_s = pm.rps_for_thrust(t, ctx.rho)
    if n_s is None:
        n_s = math.sqrt(t / (typical_ct0(pm.blades, pm.pitch_in / pm.diameter_in) * ctx.rho * pm.diameter_m**4))
    rpm = n_s * 60.0
    shaft = pm.shaft_power(t, ctx.rho)
    omega = rpm * 2.0 * math.pi / 60.0
    v_pack = ac.pack.v_nom - ac.pack.r_pack_ohm * hs.pack_current_a  # the pack's terminal voltage at the hover current (PHY-017)
    if mm.has_dc_model:
        i = (shaft / omega if omega > 0 else 0.0) / mm.kt + (mm.io_a or 0.0)
        v_m = rpm / mm.kv + i * (mm.rm_ohm or 0.0)
        duty = (v_m + i * mm.esc_r_ohm) / v_pack
        d.update({"rpm": rpm, "current_a": i, "motor_voltage_v": v_m, "pack_voltage_v": v_pack,
                  "computation": ("(V_m + I R_esc) / V, V the pack's terminal voltage at the hover current: V_m = n / KV + I Rm, I = Q / Kt + Io with Q the shaft "
                                  "power at the hover thrust over omega, n the hover rpm (the propeller's thrust coefficient, else typical_ct0); the ESC switches V_m "
                                  "plus its own drop from its input (physics/motor.py MotorModel.operating_point)")})
    else:
        duty = (rpm / mm.kv / 0.9) / v_pack
        d.update({"rpm": rpm, "pack_voltage_v": v_pack,
                  "computation": ("The back-EMF n / KV over 0.9 (the fallback's 10 % resistive drop, no Rm and Io) over the pack's terminal voltage at the hover "
                                  "current (physics/motor.py MotorModel.operating_point)")})
    d["formula_value"] = duty
    d["formula_equal"] = _close(duty, hs.duty)
    return d


def _equal(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return bool(a == b)


# --------------------------------------------------------------------------------------------------------------- performance
def performance_section(ctx: _Ctx, build: Build, recomputed: Mapping[str, Any] | None) -> list[dict]:
    """Every field of `Build.performance` with its value, unit, computation (formula, rotor path and notes where the rotor
    enters), the figures and part fields it reads, the policy values it used and the derived margins; `recomputed_equal` says
    whether evaluating the stored selection again gives the same value."""
    perf = build.performance
    req, used, cand = ctx.req, ctx.used, ctx.cand
    ac, sel = cand.asm.aircraft, cand.sel
    wind, rho = req.wind.value, ctx.rho
    pdump = perf.model_dump(mode="json")
    out: list[dict] = []

    mass: list[PolicyKey] = ["hardware_mass_fixed_g", "hardware_mass_fraction", "hardware_mass_per_amp_g"]
    if sel.frame is None:
        mass += ["frame_spec_mass_ref_g", "wheelbase_ref_m", "frame_spec_mass_exponent", "tip_clearance_fraction", "tip_clearance_min_mm"]
        mass += ["frame_spec_hexa_factor"] if sel.rotors == 6 else []
    loads: list[PolicyKey] = ["avionics_overhead_w"]
    drag: list[PolicyKey] = ["cd_a_ref_m2", "wheelbase_ref_m", "cd_a_exponent"]
    if req.payload_kg > 0:
        drag += ["cd_cargo"] + ([] if req.cargo_dims else ["cargo_density_kg_m3"])
    head = "headwind_fraction_one_way" if req.one_way else "headwind_fraction_round_trip"
    winds: list[PolicyKey] = [f"wind_ms_{wind}", head]
    chem = sel.battery.chemistry
    pack: list[PolicyKey] = [("ocv_per_cell", chem), "ir_reference_c"]
    if sel.battery.ir_mohm_per_cell is None:
        pack.append(("default_ir_mohm_per_cell", chem))
    if req.temperature_c < used.ir_reference_c:
        pack.append("ir_temp_coeff_per_c")
    twr: list[PolicyKey] = ["thrust_derate", "twr_at_voltage"]

    hs = hover_state(ac, rho)
    hover_path, hover_keys = rotor_path(ctx, hs.thrust_per_rotor_n)
    v_air = cand.cruise_speed_ms + used.wind_ms(wind) * getattr(used, head)
    w_n = ac.takeoff_mass_g / 1000.0 * G
    drag_n = 0.5 * rho * v_air**2 * ac.cd_a_m2
    cruise_path, cruise_keys = rotor_path(ctx, math.hypot(w_n, drag_n) / sel.rotors)
    cruise_path["airspeed_ms"] = v_air
    cruise_path["drag_area_m2"] = ac.cd_a_m2
    ft_point = full_throttle_point(ctx)  # the candidate's one full-throttle point at the loaded pack (PHY-012), which every full-throttle figure reads
    ft_keys = full_throttle_keys(ctx, pack)
    origin = cand.cruise_speed_origin
    if origin == "user":
        speed: list[PolicyKey] = []
        speed_text = "Requirement cruise_speed_kmh"
    elif origin == "range-optimal":
        speed = ["optimise_cruise_speed", "cruise_speed_search_kmh", *winds, *mass, *drag, *loads, *cruise_keys]
        speed_text = "The ground speed with the least energy per metre at take-off mass, scanned over policy cruise_speed_search_kmh with the policy share of the wind as headwind (physics optimal_cruise_speed_ms)"
    else:
        speed = ["optimise_cruise_speed", ("cruise_speed_kmh_default", req.mission_class.value if req.mission_class else None)]
        speed_text = "Policy cruise_speed_kmh_default for the mission class (the range-optimal search is off)"
    fibre: list[FieldSpec] = [("fibre_kit", "length_m"), ("fibre_kit", "fibre_g_per_m", FIBRE_G_PER_M_IN_PLACE)]
    cg_keys = _cg_keys(ctx)
    load_specs = load_fields(ctx)

    def add(name: str, formula: str, specs: Sequence[PolicyKey] = (), derived: Sequence[str] = (), inputs: Sequence[str] = (),
            fields: Sequence[FieldSpec] = (), source_field: FieldSpec | None = None, **details: Any) -> None:
        value = pdump.get(name)
        e: dict[str, Any] = {"figure": name, "value": value, "unit": unit_for(name) if (_is_number(value) or isinstance(value, list)) else None}
        comp: dict[str, Any] = {"formula": formula}
        comp.update(details)
        e["computation"] = comp
        if source_field is not None:
            ref = next(iter(_refs(ctx, [source_field])), None)
            if ref is not None and "source" in ref:
                e["source"] = ref["source"]
        if inputs:
            e["inputs"] = list(inputs)
        refs = _refs(ctx, ([source_field] if source_field else []) + list(fields))
        if refs:
            e["fields"] = refs
        zero = [r["field"] for r in refs if r.get("in_place") in ZERO_IN_PLACE]
        if zero:
            e["absent_as_zero"] = zero
        e["policy"] = _policies(ctx, specs, f"performance {name}")
        if derived:
            e["derived"] = _derived_refs(ctx, derived)
        if recomputed is not None:
            e["recomputed_equal"] = _equal(value, recomputed.get(name))
            if not e["recomputed_equal"]:
                e["recomputed_value"] = recomputed.get(name)
        out.append(e)

    add("auw_g", "empty_g + cargo_g + the fibre on the spool (length_m x fibre_g_per_m), which pays out in flight", mass, inputs=["empty_g", "cargo_g"],
        fields=fibre if "fibre_kit" in sel.avionics else ())
    add("empty_g", "Sum of the mass table: the aircraft without cargo and without the fibre itself", mass, inputs=["mass_table"])
    add("cargo_g", "Requirement payload_kg x 1000", inputs=["requirement.payload_kg"])
    add("rotors", f"Layout {build.layout}: {sel.rotors} rotors", inputs=["layout"])
    add("prop_in", "The propeller's diameter_in", source_field=("propeller", "diameter_in"))
    if sel.packs_series > 1:  # batteries in series add their cells (DECISIONS.md section 9)
        add("cells", f"The battery's cells x {sel.packs_series} batteries in series", inputs=["packs_series"], fields=[("battery", "cells")])
    else:
        add("cells", "The battery's cells", source_field=("battery", "cells"))
    add("packs_series", "Identical batteries in series: the fewest that make the pack's cells where the catalogue holds no single battery of that count")
    nominal = V_NOM_PER_CELL.get(chem)
    add("pack_v_nom", "cells x v_nom_per_cell: the battery's stated value, else the chemistry's nominal cell voltage in physics/battery.py "
        + ", ".join(f"{k} {v:g} V" for k, v in V_NOM_PER_CELL.items()),
        fields=[("battery", "cells"), ("battery", "v_nom_per_cell", f"the {chem} nominal cell voltage, {_g(nominal)} V (physics/battery.py V_NOM_PER_CELL)")])
    add("hover_thrust_per_rotor_g", "auw_g / rotors", mass, inputs=["auw_g", "rotors"])
    add("hover_throttle_fraction", "Hover thrust per rotor / (the full-throttle thrust per rotor at the loaded pack x thrust_derate)", ["thrust_derate", *ft_keys, *mass],
        inputs=["hover_thrust_per_rotor_g"], full_throttle=ft_point)
    r_pack = ac.pack.r_pack_ohm
    i_hover = ac.pack.current_at_nominal(pdump.get("hover_power_w") or 0.0)
    add("hover_current_a", "The pack current at its nominal voltage behind its resistance, the loaded root the discharge solves (physics/battery.py "
        "PackModel.current_at_nominal, PHY-017): (V - sqrt(V^2 - 4 R hover_power_w)) / (2 R), V = pack_v_nom, R = cells x ir_mohm_per_cell / 1000 "
        "(the battery's stated resistance, else the policy default scaled by capacity; raised below the reference temperature); hover_power_w / V for a pack "
        "with no resistance", [*mass, *hover_keys, *loads, *pack], inputs=["hover_power_w", "pack_v_nom"], fields=[("battery", "cells"), ("battery", "ir_mohm_per_cell",
        f"policy default_ir_mohm_per_cell for {chem}, scaled by 1000 mAh over the capacity")], rotor=hover_path, pack_resistance_ohm=r_pack,
        formula_value=i_hover, formula_equal=_close(i_hover, pdump.get("hover_current_a")))
    add("hover_power_w", "rotors x pack power per rotor at the hover thrust on the rotor path, plus the continuous loads (the policy avionics overhead and the "
        "itemised power_w of the avionics, the onboard computer's power_w_typ and a fibre kit's airborne_power_w)", [*mass, *hover_keys, *loads],
        inputs=["auw_g", "rotors"], fields=load_specs, rotor=hover_path)
    rating, rating_specs, rating_keys = rating_current_block(ctx)
    add("motor_max_current_a", "The full-throttle current per motor the ratings read, an upper estimate at full charge (physics/performance.py rating_current, "
        "PHY-012): the pack's open-circuit voltage at a full charge behind its resistance, every rotor drawing it; where a figure measured at full throttle on "
        "this propeller states a current, the largest of those figures taken up, never down, and the coefficient model's own current there without the ESC's "
        "drop; where none does, the larger of the model's current and the motor's max_current_a", rating_keys, inputs=["prop_in", "rotors"], fields=rating_specs,
        rating=rating)
    add("motor_max_current_source", "Where motor_max_current_a comes from (physics/performance.py rating_current): a figure measured at full throttle on "
        "this propeller ('table' or 'published') or the coefficient model ('model'), each an upper estimate; the motor's rated current ('motor_rating'), "
        "where no full-throttle figure states one; a lower limit a point measured below full throttle sets ('part_throttle'), unverified, where the "
        "candidates fall under it; none without a rating", rating_keys, inputs=["motor_max_current_a"], fields=rating_specs, rating_from=rating.get("from"))
    pack_cur, pack_cur_specs, pack_cur_keys = pack_current_block(ctx, rating)
    add("pack_full_throttle_current_a", "The pack's current at full throttle at full charge, an upper estimate the pack leads are sized for (assembly.lead_current, "
        "physics/performance.py pack_full_throttle_current): every rotor at motor_max_current_a (where a part-throttle lower limit holds it, the larger of it "
        "and the ESC's continuous rating per channel; where nothing gives it, that rating) and the continuous loads at the pack's terminal voltage under that "
        "draw", [*rating_keys, *pack_cur_keys], inputs=["motor_max_current_a", "rotors"],
        fields=[*rating_specs, *pack_cur_specs, *load_specs], pack_current=pack_cur)
    duty = hover_duty_block(ctx)
    add("hover_duty", "The throttle the ESC applies at hover, (V_m + I R_esc) / V on the hover rotor path, V the pack's terminal voltage at the hover current "
        "(pack_v_nom - R hover_current_a, PHY-017), the throttle_headroom check's value (physics/motor.py MotorModel.operating_point, physics/performance.py "
        "hover_state); none on a table path", [*mass, *hover_keys, *pack], inputs=["hover_thrust_per_rotor_g", "pack_v_nom", "hover_current_a"],
        rotor=hover_path, duty=duty)
    stand, stand_specs, stand_keys = stand_block(ctx)
    add("stand_thrust_g", "The most thrust per motor a thrust stand carries on this propeller, an upper estimate (physics/performance.py stand_thrust, WSH-010): on "
        "a stiff bench supply at the pack's full charge in the bench's air, the largest of each figure measured on this propeller taken up to that voltage and "
        "the coefficient model's own full throttle there", stand_keys, inputs=["prop_in", "cells"], fields=stand_specs, stand=stand)
    ir_text = ("the battery's ir_mohm_per_cell" if sel.battery.ir_mohm_per_cell is not None else
               f"policy default_ir_mohm_per_cell for {chem} scaled by 1000 mAh over the capacity, the battery stating no ir_mohm_per_cell (physics/battery.py default_ir_mohm)")
    add("hover_min", f"Step discharge from full to the reserve at hover power ({discharge_steps()} steps of state of charge, physics/performance.py _discharge; "
        f"fibre paid out); the current at each step from the pack's open-circuit voltage curve and internal resistance, {ir_text} (physics/battery.py)",
        [*pack, *mass, *hover_keys, *loads], ["reserve_pct"], inputs=["hover_power_w"],
        fields=[("battery", "capacity_mah"), ("battery", "ir_mohm_per_cell", (f"policy default_ir_mohm_per_cell for {chem}, scaled by 1000 mAh over the capacity "
                                                                                "(physics/battery.py default_ir_mohm)"))],
        rotor=hover_path)
    add("cruise_speed_kmh", speed_text, speed, inputs=["cruise_speed_origin"])
    add("cruise_speed_origin", "search.choose_cruise_speed: user when the request states a speed, range-optimal when policy optimise_cruise_speed is on, else the class default",
        ["optimise_cruise_speed"])
    add("cruise_power_w", "Pack power in level flight at the cruise airspeed (cruise speed plus the wind times the headwind share): drag 0.5 rho v^2 CdA, thrust "
        "sqrt(W^2 + D^2), Glauert induced velocity by fixed point; the static pack power at that thrust x (v_i + v sin a) / v_h, plus the continuous loads",
        [*mass, *drag, *winds, *cruise_keys, *loads], inputs=["auw_g", "cruise_speed_kmh"], fields=load_specs, rotor=cruise_path)
    add("cruise_min", "Step discharge from full to the reserve at cruise power", [*pack, *mass, *drag, *winds, *cruise_keys, *loads], ["reserve_pct"],
        inputs=["cruise_power_w"], rotor=cruise_path)
    add("range_km", "Distance flown at the cruise ground speed during the cruise discharge x " + ("1 (one way)" if req.one_way else "0.5 (round trip)")
        + ("; the cargo is released at the far end and the turnaround solved by fixed point" if (req.return_empty and not req.one_way and req.payload_kg > 0) else ""),
        [*pack, *mass, *drag, *winds, *cruise_keys, *loads], ["reserve_pct"], inputs=["cruise_speed_kmh", "cruise_power_w"], rotor=cruise_path)
    add("twr_derated", "rotors x the full-throttle thrust per rotor at the loaded pack (its voltage behind the pack from policy twr_at_voltage) x thrust_derate / "
        "weight (physics/performance.py full_throttle)", [*twr, *ft_keys, *mass], inputs=["auw_g"], full_throttle=ft_point)
    add("twr_published", "rotors x the full-throttle thrust per rotor at the loaded pack (its voltage behind the pack from policy twr_at_voltage) / weight",
        [*ft_keys, *mass], inputs=["auw_g"], full_throttle=ft_point)
    t_avail = ft_point["per_rotor_g"] / 1000.0 * G * used.thrust_derate
    climb_path, climb_keys = rotor_path(ctx, t_avail) if t_avail > hs.thrust_per_rotor_n else ({"path": "none: derated thrust does not exceed the weight"}, [])
    climb_cap = f"the solver's {climb_solver_cap_ms():g} m/s bound (physics/performance.py CLIMB_SOLVER_CAP_MS)"
    add("climb_rate_ms", "Climb rate where the climb power at mission mass, p_hover (v_c / 2 + sqrt((v_c / 2)^2 + v_h^2)) / v_h, reaches the pack power at derated "
        f"full-throttle thrust; bisection up to {climb_cap} (physics max_climb_rate_ms)", [*twr, *ft_keys, *mass, *hover_keys, *climb_keys], inputs=["auw_g"],
        rotor_at_hover=hover_path, rotor_at_derated_maximum=climb_path, full_throttle=ft_point)
    add("climb_rate_display", f"The climb rate as shown: '> cap' at or above the lower of policy climb_display_cap_ms and {climb_cap}", ["climb_display_cap_ms"],
        inputs=["climb_rate_ms"])
    add("climb_rate_clamped", "True when the climb rate is shown as '> cap'", ["climb_display_cap_ms"], inputs=["climb_rate_ms"])
    add("landing_cell_v", "Cell voltage under load at the reserve state of charge at the end of the hover discharge (open-circuit voltage minus current x resistance)",
        [*pack, *mass, *hover_keys, *loads], ["reserve_pct"], inputs=["hover_power_w"])
    add("max_payload_g", "rotors x the full-throttle thrust per rotor at the loaded pack x thrust_derate / the thrust-to-weight floor / g - empty_g - the fibre, "
        "at least 0", [*twr, *ft_keys, f"min_twr_{wind}", *mass], ["hover_floor"], inputs=["empty_g"], full_throttle=ft_point)
    add("ceiling_m", "Altitude where derated thrust-to-weight falls to ceiling_twr: thrust scales with density from the full-throttle thrust at sea level (the "
        "full-throttle point at policy air_density_sea_level, the loaded pack at policy twr_at_voltage); ISA pressure, and the requirement temperature at its "
        "altitude falling at the ISA lapse of 0.0065 K/m above it (physics service_ceiling_m, PHY-029); the lowest max_altitude_m the motor and the battery "
        "state where it lies below", ["ceiling_twr", "air_density_sea_level", *twr, *ft_keys, *mass], inputs=["auw_g", "requirement.temperature_c",
        "requirement.altitude_m"], fields=[("motor", "max_altitude_m"), ("battery", "max_altitude_m")])
    add("ceiling_display", f"The ceiling as shown: '> cap' at or above the lower of policy ceiling_display_cap_m and the solver's {altitude_solver_cap_m():g} m bound "
        "(physics/atmosphere.py ALTITUDE_SOLVER_CAP_M)", ["ceiling_display_cap_m"], inputs=["ceiling_m"])
    add("ceiling_clamped", "True when the ceiling is shown as '> cap'", ["ceiling_display_cap_m"], inputs=["ceiling_m"])
    add("cruise_authority", "rotors x the full-throttle thrust per rotor at the loaded pack x thrust_derate / sqrt(W^2 + D^2), with the drag at cruise speed plus "
        "the gust", ["thrust_derate", *ft_keys, *drag, *mass], ["gust_ms"], inputs=["auw_g", "cruise_speed_kmh"], full_throttle=ft_point)
    add("mission_minutes", "The derived mission minutes (margins.estimate_mission_minutes)", [], ["mission_minutes"])
    add("design_life_flights", "Requirement design_life_flights", inputs=["requirement.design_life_flights"])
    if sel.frame is not None:
        add("wheelbase_mm", "The frame's wheelbase_mm", source_field=("frame", "wheelbase_mm"))
    else:
        add("wheelbase_mm", "Frame specification at the minimum wheelbase: (D + max(tip_clearance_fraction x D, tip_clearance_min_mm)) / sin(pi / rotors)",
            ["tip_clearance_fraction", "tip_clearance_min_mm"], inputs=["prop_in", "rotors"])
    add("tip_clearance_mm", "wheelbase x sin(pi / rotors) - the propeller diameter in mm", inputs=["wheelbase_mm", "prop_in", "rotors"])
    add("overall_diameter_mm", "wheelbase + the propeller diameter in mm", inputs=["wheelbase_mm", "prop_in"])
    if sel.frame is not None and sel.frame.folding and sel.frame.folded_dims:
        add("footprint_folded_mm", "The frame's folded_dims (it folds)", source_field=("frame", "folded_dims"))
    else:
        add("footprint_folded_mm", "None: the frame does not fold or states no folded dimensions")
    tip_ft = ctx.cand.tip_full_throttle or ctx.cand.full_throttle
    rpm_keys = [k for k in ft_keys if k != "twr_at_voltage"] if tip_ft.rpm_source != "fallback" else [*pack]
    a_sound = speed_of_sound_ms(req.temperature_c)
    tip_value = (math.pi * sel.prop.diameter_in * 0.0254 * (tip_ft.rpm or 0.0) / 60.0 + ctx.cand.tip_airspeed_ms) / a_sound
    add("tip_mach", "(pi x D x n / 60 + V) / a: n the full-throttle rpm at full charge (the pack's open-circuit voltage at a full charge behind its "
        "resistance, where the tips run fastest), V the cruise airspeed the advancing tip meets in edgewise flight (cruise speed plus the policy share of "
        "the wind as headwind), a the speed of sound at the requirement temperature (PHY-029)", [*rpm_keys, f"wind_ms_{wind}", head],
        inputs=["prop_in", "cruise_speed_kmh", "requirement.temperature_c"], full_throttle_rpm=full_throttle_rpm(ctx, tip_ft),
        airspeed_ms=ctx.cand.tip_airspeed_ms, speed_of_sound_ms=a_sound, formula_value=tip_value, formula_equal=_close(tip_value, pdump.get("tip_mach")))
    add("cg_offset_mm_full", "Longitudinal CG from the policy placement fractions of half the wheelbase (pack, cargo, spool, forward avionics) at take-off", [*cg_keys, *mass],
        inputs=["mass_table", "wheelbase_mm"])
    add("cg_offset_mm_empty", "The same with the fibre paid out and the cargo released", [*cg_keys, *mass], inputs=["mass_table", "wheelbase_mm"])
    add("tethered", "Whether the request states a tether (tether_m): the aircraft then flies on ground power and hover_min is the pack's own", inputs=["requirement.tether_m"])
    add("packs_over_life", "ceil(design_life_flights / cycle_life); none when either is unknown", inputs=["requirement.design_life_flights"],
        fields=[("battery", "cycle_life", "none: packs_over_life is none without a cycle life")])
    add("pack_cycle_life", "The battery's cycle_life", source_field=("battery", "cycle_life", "none: the figure is none without a cycle life"))
    add("pack_wh", f"capacity_mah / 1000 x {sel.packs_parallel} pack(s) in parallel x pack_v_nom", inputs=["pack_v_nom"], fields=[("battery", "capacity_mah")])
    add("efficiency_g_per_w", "auw_g / hover_power_w", [*mass, *hover_keys, *loads], inputs=["auw_g", "hover_power_w"])
    add("notes", "The engine's notes on this result")
    missing = [k for k in pdump if k not in {e["figure"] for e in out}]
    for k in missing:  # a Performance field this table does not describe: listed without a computation so its number is flagged
        out.append({"figure": k, "value": pdump[k], "unit": unit_for(k), "note": "not described by the evidence table (outputs/evidence.py performance_section)"})
    return out


# --------------------------------------------------------------------------------------------------------------- mass, checks, parts
def _cg_keys(ctx: _Ctx) -> list[PolicyKey]:
    """The placement fractions the CG reads for this build (assembly.cg_for): the pack always, the cargo, spool and forward avionics when present."""
    sel = ctx.cand.sel
    fwd = [r for r in sel.avionics if r in ("compute", "camera", "cam_down", "cam_fwd", "vtx", "dev_vtx", "dev_camera", "rangefinder", "optical_flow")]
    keys: list[PolicyKey] = ["pack_position_fraction"]
    if ctx.req.payload_kg > 0:
        keys.append("cargo_position_fraction")
    if "fibre_kit" in sel.avionics:
        keys.append("spool_position_fraction")
    if fwd:
        keys.append("compute_position_fraction")
    return keys


def proof_policy(ctx: _Ctx, interface: str) -> list[dict]:
    """The policy values a compatibility proof compares against (compat/rules.py), as entries."""
    wind = ctx.req.wind.value
    fam = (ctx.cand.sel.battery.connector or "").split("/")[0].strip().split(" ")[0].upper()
    table: dict[str, list[PolicyKey]] = {
        "Propeller tip clearance": ["tip_clearance_fraction", "tip_clearance_min_mm"],
        "Motor current to ESC": ["esc_headroom"],
        "Pack discharge rating": ["battery_c_margin", "pack_burst_factor_default", f"min_twr_{wind}"],
        "Full-throttle current": ["pack_burst_factor_default"],
        "Battery connector": [("connector_limits_a", fam) if fam in ctx.used.connector_limits_a else "connector_limits_a", "connector_cont_margin", "connector_peak_factor", f"min_twr_{wind}"],
        "Hover current to motor rating": ["hover_current_fraction_max"],
        "Current to PDB": ["pdb_cont_margin", "connector_peak_factor"],
        "Propeller tip speed": ["max_tip_mach"],
        "Centre of gravity": ["cg_envelope_fraction", *_cg_keys(ctx)],
        "GPS / compass placement": ["compass_standoff_mm"],
        **{interface: ["link_fade_margin_db"] for interface in LINK_INTERFACES},
    }
    specs = table.get(interface)
    if specs is None and (interface.startswith("Regulator to ") or _RAIL.match(interface)):
        specs = ["bec_headroom"]
    return _policies(ctx, specs or [], f"proof {interface}")


def _frame_spec_keys(ctx: _Ctx) -> list[PolicyKey]:
    keys: list[PolicyKey] = ["frame_spec_mass_ref_g", "wheelbase_ref_m", "frame_spec_mass_exponent", "tip_clearance_fraction", "tip_clearance_min_mm"]
    return keys + (["frame_spec_hexa_factor"] if ctx.cand.sel.rotors == 6 else [])


def _quantity(role: str, bucket: str, ctx: _Ctx, comp: ComponentBase | None) -> str:
    sel = ctx.cand.sel
    if role in ("motor", "powertrain"):
        return f"One per rotor: {sel.rotors}"
    if role == "propeller":
        per = getattr(comp, "units_per_pack", None)
        return f"Rotors over the propeller's units_per_pack: {sel.rotors} / {per}" if per else f"Rotors: {sel.rotors} propellers, the page states no pack size"
    if role == "esc":
        return f"ceil(rotors / channels): ceil({sel.rotors} / {getattr(comp, 'channels', 1)})"
    if role == "battery":
        return (f"Batteries in series x strings in parallel: {sel.packs_series} x {sel.packs_parallel}" if sel.packs_series > 1
                else f"Packs in parallel: {sel.packs_parallel}")
    return {"ground_kit": "One per pilot or ground station", "fleet": "One for the fleet"}.get(bucket, "One per aircraft")


def mass_record(m: MassItem) -> dict[str, Any]:
    """The values of a mass-table line the re-evaluation must reproduce (its item pairs it)."""
    return {"mass_g": m.mass_g, "provenance": m.provenance}


def frame_spec_mass_g(ctx: _Ctx) -> float:
    """The policy mass of a frame specification, evaluated here: frame_spec_mass_ref_g x (wheelbase / wheelbase_ref_m) ^
    frame_spec_mass_exponent, times frame_spec_hexa_factor for a hexa, at the wheelbase the assembled geometry gives (the
    specification's minimum wheelbase)."""
    u, n = ctx.used, ctx.cand.sel.rotors
    mass = u.frame_spec_mass_ref_g * (ctx.cand.asm.geometry.wheelbase_mm / 1000.0 / u.wheelbase_ref_m) ** u.frame_spec_mass_exponent
    return mass * u.frame_spec_hexa_factor if n == 6 else mass


def hardware_entry(ctx: _Ctx) -> dict[str, Any]:
    """What the wiring and hardware line reads (assembly.assemble through electrical.hardware_mass_g): its policy values (with a
    frame specification's, whose mass the fraction multiplies), the part fields of each term (the frame's, the motors' and the
    ESCs' masses the fraction multiplies, and the current per motor: the current the leads are sized for, assembly.lead_current,
    restated by lead_current_restated from the rating rating_current_block gives), each term's figure (`terms`) and the formula
    evaluated on the record's figures (`formula_value`). No term counts a zero (ENG-146): every mass is required, and where nothing
    gives the motor's full-throttle current the ESC's continuous rating stands for it."""
    sel, u = ctx.cand.sel, ctx.used
    n, motor = sel.rotors, sel.motor_spec
    specs: list[FieldSpec] = []
    keys: list[PolicyKey] = ["hardware_mass_fixed_g", "hardware_mass_fraction", "hardware_mass_per_amp_g"]
    if sel.frame is not None:
        specs.append(("frame", "mass_g", ZERO_MASS))
        frame_g, frame_text = sel.frame.mass_g or 0.0, "the frame's mass_g"
    else:
        frame_g, frame_text = frame_spec_mass_g(ctx), "the frame specification's policy mass (its line of the mass table)"
        keys += _frame_spec_keys(ctx)
    escs_g = 0.0
    if sel.powertrain is not None:
        specs.append(("powertrain", "mass_g", ZERO_MASS))
        motors_g, parts_text = n * (sel.powertrain.mass_g or 0.0), f"{n} x the powertrain's mass_g, its ESC included"
    else:
        specs.append(("motor", "mass_g", ZERO_MASS))
        motors_g, parts_text = n * (motor.mass_g or 0.0), f"{n} x the motor's mass_g"
        if sel.stack is not None:
            specs.append(("stack", "mass_g", ZERO_MASS))
            escs_g, parts_text = sel.stack.mass_g or 0.0, parts_text + " + the stack's mass_g"
        elif sel.esc is not None:
            specs.append(("esc", "mass_g", ZERO_MASS))
            escs_g, parts_text = sel.esc_units * (sel.esc.mass_g or 0.0), parts_text + f" + {sel.esc_units} x the ESC's mass_g"
    rating, _rating_specs, _rating_keys = rating_current_block(ctx)
    per_motor, frm, lead_specs = lead_current_restated(ctx, rating)
    specs += lead_specs
    if rating["candidates"] and rating.get("from") != "part_throttle":
        current_text = ("the full-throttle current per motor the ratings read (Performance.motor_max_current_a, physics/performance.py rating_current; "
                        "rating_current): " + ("the motor's rated max_current_a, the larger of it and the coefficient model's, no figure measured at full "
                                               "throttle on this propeller stating a current" if rating["from"] == "motor_rating" else
                                               "the figures measured at full throttle on this propeller and the coefficient model at full charge"))
    else:
        current_text = frm
    amps = n * (per_motor or 0.0)
    e: dict[str, Any] = {
        "computation": ("hardware_mass_fixed_g + hardware_mass_fraction x (frame + motors + ESCs) + hardware_mass_per_amp_g x rotors x the current per motor "
                        f"the leads are sized for (electrical.hardware_mass_g as assembly.assemble calls it, assembly.lead_current); frame: {frame_text}; motors "
                        f"and ESCs: {parts_text}; the current per motor: {current_text}"),
        "policy": _policies(ctx, keys, "mass table: wiring and hardware"),
        "fields": _refs(ctx, specs),
    }
    if rating["candidates"]:
        e["rating_current"] = rating
    e["terms"] = {"frame_g": frame_g, "motors_g": motors_g, "escs_g": escs_g, "max_pack_current_a": amps}
    e["formula_value"] = u.hardware_mass_fixed_g + u.hardware_mass_fraction * (frame_g + motors_g + escs_g) + u.hardware_mass_per_amp_g * amps
    return e


def mass_section(ctx: _Ctx, build: Build, recomputed: Sequence[MassItem] | None = None) -> list[dict]:
    """Each mass-table line with the part field it multiplies (and its source) or the policy values of an estimate. A part's line
    states its formula (quantity x the part's mass field) and `formula_equal` says whether it gives the line's mass, as do the
    fibre kit's line, a frame specification's and the wiring and hardware line (hardware_entry); a part whose record states no
    mass counts none and a motor current no record or table states counts 0 A (assembly.assemble), and the line lists that field
    under `absent_as_zero`. Given the mass table of the selection evaluated again, `recomputed_equal` says whether the line of the
    same item comes out the same (mass and basis)."""
    sel = ctx.cand.sel
    named = sorted((p for p in build.parts if p.component_id in ctx.cat.components), key=lambda p: -len(p.name))
    qty = {"motor": sel.rotors, "powertrain": sel.rotors, "propeller": sel.rotors, "esc": sel.esc_units, "battery": sel.packs_total}
    pairs = pair_entries([m.item for m in build.mass_table], [m.item for m in recomputed])[0] if recomputed is not None else None
    out: list[dict] = []
    for i, m in enumerate(build.mass_table):
        e: dict[str, Any] = {"item": m.item, "mass_g": m.mass_g, "provenance": m.provenance}
        if m.item == "wiring, connectors, hardware":
            e.update(hardware_entry(ctx))
            e["formula_equal"] = math.isclose(m.mass_g, e["formula_value"], rel_tol=1e-9, abs_tol=1e-9)
        elif m.item.startswith("Frame spec:"):
            e["computation"] = ("frame_spec_mass_ref_g x (wheelbase / wheelbase_ref_m)^frame_spec_mass_exponent" + (" x frame_spec_hexa_factor" if sel.rotors == 6 else "")
                                + " at the frame specification's minimum wheelbase")
            e["policy"] = _policies(ctx, _frame_spec_keys(ctx), "mass table: frame specification")
            e["formula_value"] = frame_spec_mass_g(ctx)
            e["formula_equal"] = math.isclose(m.mass_g, e["formula_value"], rel_tol=1e-9, abs_tol=1e-9)
        elif m.item == TETHER_ITEM:
            e["computation"] = ("Requirement tether_m x tether_g_per_m: the whole cable lifted at full height, the user's figures for a tether system "
                                "the catalogue does not hold (assembly.assemble)")
            e["inputs"] = ["requirement.tether_m", "requirement.tether_g_per_m"]
            e["formula_value"] = (ctx.req.tether_m or 0.0) * (ctx.req.tether_g_per_m or 0.0)
            e["formula_equal"] = math.isclose(m.mass_g, e["formula_value"], rel_tol=1e-9, abs_tol=1e-9)
        elif m.item == EQUIPMENT_ITEM:
            e["computation"] = ("Requirement equipment_kg x 1000: mission equipment the catalogue does not hold, the user's figure, carried and never "
                                "released (assembly.assemble)")
            e["inputs"] = ["requirement.equipment_kg"]
            e["formula_value"] = ctx.req.equipment_kg * 1000.0
            e["formula_equal"] = math.isclose(m.mass_g, e["formula_value"], rel_tol=1e-9, abs_tol=1e-9)
        elif m.item.startswith("fibre spool canister"):
            e["computation"] = ("spool_mass_g - length_m x fibre_g_per_m + airborne_unit_mass_g: the spool without the fibre itself, which is carried as "
                                "cargo-like mass that pays out, plus the airborne unit; with no payout rate, the whole spool (assembly.fibre_payout)")
            kit = next((c for c in sel.avionics.values() if isinstance(c, FibreKit) and m.item.endswith(f"({c.name})")), None)
            e["fields"] = _refs(ctx, [("fibre_kit", "spool_mass_g"), ("fibre_kit", "length_m"), ("fibre_kit", "fibre_g_per_m", FIBRE_G_PER_M_IN_PLACE),
                                      ("fibre_kit", "fibre_diameter_mm"), ("fibre_kit", "airborne_unit_mass_g", ZERO_MASS)])
            if kit is not None:
                payout = fibre_payout(kit, ctx.used)
                e["payout"] = {"g_per_m": payout.g_per_m, "source": payout.source, "fibre_g": payout.fibre_g}
                if payout.source == "diameter":
                    e["policy"] = _policies(ctx, ["fibre_density_g_cm3"], "mass table: fibre payout from the printed diameter")
                e["formula_value"] = payout.canister_g
                e["formula_equal"] = math.isclose(m.mass_g, e["formula_value"], rel_tol=1e-9, abs_tol=1e-9)
        else:
            p = next((p for p in named if m.item.endswith(p.name)), None)
            if p is None:
                e["note"] = "no part of the build carries this line's name"
            else:
                comp = ctx.cat.components[p.component_id]
                fname = "mass_g_each" if (p.role == "propeller" and getattr(comp, "mass_g_each", None)) else "mass_g"
                q = qty.get(p.role, 1)
                ref = field_ref(ctx, p.role, fname, ZERO_MASS)
                e.update({"role": p.role, "component_id": comp.id, "computation": f"{q} x the {p.role}'s {fname}"})
                if ref is not None:
                    e["fields"] = [ref]
                    if "source" in ref:
                        e["source"] = ref["source"]
                    if ref.get("absent"):
                        e["computation"] += f"; the record states no {fname}, so assembly.assemble counts no mass for this line"
                    if _is_number(ref.get("value")):
                        e["formula_value"] = q * float(ref["value"])
                        e["formula_equal"] = math.isclose(m.mass_g, e["formula_value"], rel_tol=1e-9, abs_tol=1e-9)
        zero = [r["field"] for r in e.get("fields", []) if r.get("in_place") in ZERO_IN_PLACE]
        if zero:
            e["absent_as_zero"] = zero
        if recomputed is not None and pairs is not None:
            j = pairs[i]
            other = mass_record(recomputed[j]) if j is not None else dict.fromkeys(("mass_g", "provenance"))
            e["recomputed_equal"] = j is not None and other == mass_record(m)
            if not e["recomputed_equal"]:
                e["recomputed_value"] = {**other, "computation": "The line of the same item for the selection evaluated again" if j is not None
                                         else "The selection evaluated again gives no line of this item"}
        out.append(e)
    return out


# How each requirement check of search.evaluate turns its value and limit into Check.ratio, whose margin (ratio - 1) the Build
# stores: a lower bound (the value must reach the limit) as value / limit, an upper bound (the value must stay under the limit)
# as limit / value, and the pack-power check as 1 when the pack delivers the hover power and 0 when it cannot.
CHECK_BOUNDS: dict[str, str] = {
    "thrust_to_weight": "lower", "cruise_authority": "lower", "motor_out": "lower", "endurance": "lower", "range": "lower", "climb": "lower",
    "motor_thermal": "upper", "throttle_headroom": "upper", "sub_250g": "upper", "max_dimension": "upper", "frame_rating": "upper", "pack_fraction": "upper",
    "budget": "upper", "pack_power": "pass_fail", "altitude_rating": "upper", "tether_power": "upper", "tether_reserve": "lower",
}
_ROUNDING = "rounded as Engine._to_build stores Check.margin (ENG-035)"
MARGIN_FORMULAS: dict[str, str] = {
    "lower": f"value / limit - 1: how far the value sits above (+) or below (-) its lower limit, as a fraction of the limit; {_ROUNDING}",
    "upper": f"limit / value - 1: how far the value sits under (+) or over (-) its upper limit, as a fraction of the value; {_ROUNDING}",
    "pass_fail": "1 - 1 = 0 when the pack delivers the hover power, 0 - 1 = -1 when it cannot: a pass or fail check with no distance to a limit",
}


def _check_specs(ctx: _Ctx, name: str) -> tuple[list[PolicyKey], list[str], str]:
    """(policy values, derived margins, where the limit comes from) for one requirement check of search.evaluate: the values the
    limit is made of and the basis of the comparison (derated thrust); the checked value's own computation is its figure's."""
    wind = ctx.req.wind.value
    sel = ctx.cand.sel
    table: dict[str, tuple[list[PolicyKey], list[str], str]] = {
        "thrust_to_weight": (["thrust_derate", f"min_twr_{wind}"], ["hover_floor"],
                             "the derived hover floor (the profile's floor for the wind, the transit floor, or the request's thrust_to_weight after the derate)"),
        "cruise_authority": (["thrust_derate", "min_cruise_authority"], ["cruise_authority_floor", "gust_ms"], "policy min_cruise_authority at cruise speed plus the gust"),
        "motor_out": (["thrust_derate", "motor_out_twr"], [], "policy motor_out_twr with one motor out and its opposite idled for yaw balance"),
        "endurance": ([], ["reserve_pct"], "requirement endurance_min, flown to the derived reserve"),
        "range": ([], ["reserve_pct"], "requirement range_km, flown to the derived reserve"),
        "climb": (["min_climb_rate_ms"], [], "policy min_climb_rate_ms"),
        "motor_thermal": (["hover_current_fraction_max"], ["thermal_fraction_max"], "the derived thermal fraction of the motor's max_current_a"),
        "throttle_headroom": (["max_duty_hover"], [], "policy max_duty_hover"),
        "sub_250g": ([], [], "the requirement's sub_250g toggle: under 250 g"),
        "max_dimension": ([], [], "requirement max_dimension_mm"),
        "frame_rating": ((["frame_mtow_ref_g", "wheelbase_ref_m", "frame_mtow_exponent"] if sel.frame is not None and not sel.frame.max_takeoff_mass_g else []), [],
                         "the frame's max_takeoff_mass_g, else the policy estimate from the wheelbase"),
        "pack_fraction": (["max_pack_mass_fraction"], [], "policy max_pack_mass_fraction"),
        "pack_power": ([], [], "the pack must be able to deliver hover power (a real root of the loaded-current equation)"),
        "budget": ([], [], "requirement budget_usd over the scopes in budget_scope"),
        "altitude_rating": ([], [], "the lowest max_altitude_m the motor and the battery state, against requirement altitude_m"),
        "tether_power": (["tether_power_fraction"], [], "requirement tether_power_w times policy tether_power_fraction: the hover power a tethered aircraft may draw"),
        "tether_reserve": (["tether_reserve_min"], ["reserve_pct"], "policy tether_reserve_min: the pack alone, flown to the derived reserve, when the ground power fails"),
    }
    return table.get(name, ([], [], "not described by the evidence table"))


CHECK_KEYS = ("ok", "asked", "got", "margin")
# The Performance figure whose number a check's `got` states, where it is one: the figure in the bundle's performance section carries
# its computation (the hover duty, with the ESC's series resistance it reads, for throttle_headroom).
CHECK_FIGURES: dict[str, str] = {"thrust_to_weight": "twr_derated", "cruise_authority": "cruise_authority", "endurance": "hover_min", "range": "range_km",
                                 "climb": "climb_rate_ms", "throttle_headroom": "hover_duty", "tether_power": "hover_power_w", "tether_reserve": "hover_min"}


def checks_section(ctx: _Ctx, checks: Sequence[Mapping[str, Any]], recomputed: Sequence[Mapping[str, Any]] | None = None) -> list[dict]:
    """Each requirement check with its limit's origin, the policy values and derived margins it compares against, and its margin
    with the formula search.evaluate uses for that check (CHECK_BOUNDS). A check the table does not know keeps its margin with
    no computation, so the walker lists the number as unexplained. Given the checks of the selection evaluated again,
    `recomputed_equal` says whether the check of the same name comes out the same (verdict, asked, got and margin)."""
    again = list(recomputed) if recomputed is not None else None
    pairs = pair_entries([str(c["check"]) for c in checks], [str(c["check"]) for c in again])[0] if again is not None else None
    out: list[dict] = []
    for i, k in enumerate(checks):
        name = str(k["check"])
        specs, derived, limit = _check_specs(ctx, name)
        bound = CHECK_BOUNDS.get(name)
        margin: dict[str, Any] = {"value": k["margin"]}
        if bound is None:
            margin["note"] = "this check is not in the evidence table of margin formulas (outputs/evidence.py CHECK_BOUNDS)"
        else:
            margin.update({"bound": bound, "computation": MARGIN_FORMULAS[bound]})
        e: dict[str, Any] = {"check": k["check"], "ok": k["ok"], "asked": k["asked"], "got": k["got"], "margin": margin,
                             "limit_from": limit, "policy": _policies(ctx, specs, f"check {name}")}
        if name in CHECK_FIGURES:
            e["value_from"] = f"build.performance {CHECK_FIGURES[name]}: the figure the check's value states, with its computation"
        if derived:
            e["derived"] = _derived_refs(ctx, derived)
        if again is not None and pairs is not None:
            j = pairs[i]
            other = {key: again[j].get(key) for key in CHECK_KEYS} if j is not None else dict.fromkeys(CHECK_KEYS)
            e["recomputed_equal"] = j is not None and other == {key: k.get(key) for key in CHECK_KEYS}
            if not e["recomputed_equal"]:
                e["recomputed_value"] = {**other, "computation": "The check of the same name for the selection evaluated again" if j is not None
                                         else "The selection evaluated again gives no check of this name"}
        out.append(e)
    return out


def frame_spec_section(ctx: _Ctx, selection: Mapping[str, Any]) -> dict | None:
    """The frame a build specifies when no catalogue frame fits: every number with its computation and policy values."""
    fs = selection.get("frame_spec")
    if not fs:
        return None
    return {
        "arms": {"value": fs.get("arms"), "computation": "One arm per rotor"},
        "wheelbase_mm": {"value": fs.get("wheelbase_mm"), "computation": "Minimum wheelbase: (D + max(tip_clearance_fraction x D, tip_clearance_min_mm)) / sin(pi / rotors)",
                         "policy": _policies(ctx, ["tip_clearance_fraction", "tip_clearance_min_mm"], "frame specification")},
        "max_prop_in": {"value": fs.get("max_prop_in"), "computation": "The propeller's diameter_in"},
        "mass_g": {"value": fs.get("mass_g"), "computation": "frame_spec_mass_ref_g x (wheelbase / wheelbase_ref_m)^frame_spec_mass_exponent"
                   + (" x frame_spec_hexa_factor" if ctx.cand.sel.rotors == 6 else ""), "policy": _policies(ctx, _frame_spec_keys(ctx), "frame specification")},
        "motor_mount_patterns": fs.get("motor_mount_patterns"),
        "note": "No off-the-shelf frame in the catalogue fits this geometry: the build specifies one (reliability from policy frame_spec_reliability)",
    }


def parts_section(ctx: _Ctx, build: Build, absent: Mapping[str, list[dict]]) -> list[dict]:
    """The parts by role and bucket: quantity, price with its listing, reliability, and every spec field with its source; the
    fields without reliable provenance and the fields UNVERIFIED proofs found absent."""
    out: list[dict] = []
    rel_keys = ["reliability_weights", "min_us_seller_bonus", "failure_report_penalty", "failure_report_penalty_max"]
    for p in build.parts:
        comp = ctx.cat.components.get(p.component_id)
        e: dict[str, Any] = {"role": p.role, "bucket": p.bucket, "component_id": p.component_id, "name": p.name}
        if comp is not None:
            e["brand"], e["mpn"] = comp.brand, comp.mpn
        e["quantity"] = {"value": p.quantity, "computation": _quantity(p.role, p.bucket, ctx, comp)}
        if p.unit_price_usd is not None:
            e["price"] = {"unit_price_usd": p.unit_price_usd, "computation": "The cheapest live US-shipping listing's price over its units per listing (Catalogue.best_listing)",
                          "source": {"kind": "listing", "url": p.url, "store": p.store, "read_date": p.price_retrieved_at, "stale": p.price_stale}}
            e["line"] = {"line_usd": p.line_usd, "computation": "Unit price x quantity"}
        else:
            e["price"] = "unpriced: no live US-shipping listing in the catalogue"
        if p.reliability is not None:
            if comp is None:
                e["reliability"] = {"value": p.reliability, "policy_key": "frame_spec_reliability"}
                policy_entry(ctx, "frame_spec_reliability", f"part {p.role} reliability")
            else:
                e["reliability"] = {"value": p.reliability, "computation": "optimise.reliability.reliability_index: data completeness, independent tests, store rating, review "
                                    "volume, sourcing depth, support and price stability weighted by policy reliability_weights, halved on a source conflict, less the "
                                    "failure-report penalty", "policy_keys": rel_keys}
                for k in rel_keys:
                    policy_entry(ctx, k, "part reliability")
        if p.why:
            e["why"] = p.why
        if comp is None:
            e["specification"] = frame_spec_section(ctx, build.selection or {})
        else:
            fields = part_fields(ctx.cat, comp)
            e["fields"] = fields
            e["unsourced_fields"] = [f["field"] for f in fields if "unsourced" in f]
            e["absent_fields"] = absent.get(p.role, [])
        out.append(e)
    return out


def _pct(x: float) -> str:
    """A relative figure as a percentage the way a person writes it (0.08 -> '8 %')."""
    return f"{round(x * 100.0, 6):g} %"


def provenance_uncertainty_table() -> str:
    """The relative one-sigma schema/provenance.py gives a performance figure by publisher class and derivation, written from its
    tables (`relative_uncertainty` adds the derivation's penalty to the class's base)."""
    base = ", ".join(f"{c.value} {_pct(u)}" for c, u in _BASE_UNCERTAINTY.items() if c != PublisherClass.UNSOURCED)
    penalty = ", ".join(f"{d.value} {_pct(u)}" for d, u in _DERIVATION_PENALTY.items() if 0.0 < u < 1.0)
    return (f"schema/provenance.py relative_uncertainty: the publisher class's base ({base}) plus the derivation's penalty ({penalty}); the other derivations "
            "of a reliable source add none")


def _provenance_uncertainty(ctx: _Ctx, comp: ComponentBase | None, field_name: str, value: float) -> dict:
    """Where the engine's relative uncertainty of one performance field comes from (assembly._prov_unc): the field's provenance
    through schema/provenance.py relative_uncertainty, whose result (`formula_value`) is compared with `value` (the one-sigma the
    Monte Carlo sampled, the row's own value) and whose base and penalty are read from that module's tables; or policy
    fallback_uncertainty when the field has no provenance."""
    prov = comp.provenance.get(field_name) if comp is not None else None
    src = ctx.cat.sources.get(prov.source_id) if prov is not None else None
    if prov is None or src is None:
        return {"from": f"no provenance on {field_name}: policy fallback_uncertainty", "policy": _policies(ctx, ["fallback_uncertainty"], "confidence input uncertainty")}
    cls, der = src.publisher_class, prov.derivation
    base, penalty, given = _BASE_UNCERTAINTY[cls], _DERIVATION_PENALTY[der], relative_uncertainty(cls, der)
    how = (f"{cls.value} base {_pct(base)} plus {der.value} penalty {_pct(penalty)}" if math.isclose(given, base + penalty, rel_tol=1e-12, abs_tol=1e-12)
           else f"{_pct(given)} for {cls.value} and {der.value} (base {_pct(base)}, penalty {_pct(penalty)}; the function bounds their sum)")
    return {"from": f"the {field_name} provenance through schema/provenance.py relative_uncertainty: {how}", "formula_value": given,
            "formula_equal": math.isclose(given, value, rel_tol=1e-12, abs_tol=1e-12)}


def confidence_inputs(ctx: _Ctx, sampled: Mapping[str, float]) -> list[dict]:
    """Each relative one-sigma the Monte Carlo sampled (`sampled`: ConfidenceBreakdown.inputs_uncertainty) with where the engine
    took it: the field's provenance, a policy value, the rotor paths, or a constant of assembly.py read from the assembled
    aircraft. `recomputed_equal` compares each with the value the evaluated selection gives (Assembled.uncertainties, and the
    mission's power uncertainty rebuilt here from the engine's hover and cruise figures), so no constant is restated; a row that
    states a formula (relative_uncertainty of the field's provenance) compares it with the sampled value as well."""
    cand, sel = ctx.cand, ctx.cand.sel
    unc, ac = cand.asm.uncertainties, cand.asm.aircraft
    hs = hover_state(ac, ctx.rho)
    head = ctx.used.headwind_fraction_one_way if ctx.req.one_way else ctx.used.headwind_fraction_round_trip
    v_air = cand.cruise_speed_ms + ctx.used.wind_ms(ctx.req.wind.value) * head
    t_cruise = math.hypot(ac.takeoff_mass_g / 1000.0 * G, 0.5 * ctx.rho * v_air**2 * ac.cd_a_m2) / ac.rotors
    u_rotor_cruise = ac.rotor.state_for_thrust(t_cruise, ctx.rho, ac.pack.v_nom).uncertainty
    u_cruise = cruise_power_w(ac, ctx.rho, v_air, ac.takeoff_mass_g)[1]
    fallback = ["fallback_uncertainty"]
    explain: dict[str, dict[str, Any]] = {
        "power": {"from": ("the larger of the hover rotor path's uncertainty (the matched table's provenance, the rotor model's or policy fallback_uncertainty, "
                           "as the rotor unit holds them) and the cruise power's, which physics cruise_power_w combines in quadrature from the cruise rotor path's "
                           "and the drag-area estimate's (the latter derived here from those two engine figures)"),
                  "hover_path": hs.mode, "hover_path_uncertainty": hs.uncertainty, "cruise_power_uncertainty": u_cruise, "cruise_rotor_path_uncertainty": u_rotor_cruise,
                  "drag_area_estimate_uncertainty": math.sqrt(max(0.0, u_cruise**2 - u_rotor_cruise**2))},
        "capacity": _provenance_uncertainty(ctx, sel.battery, "capacity_mah", sampled.get("capacity", math.nan)),
        "hardware_mass": {"from": "the policy-estimated masses of the mass table (wiring and hardware, a frame specification): policy fallback_uncertainty",
                          "policy": _policies(ctx, fallback, "confidence input uncertainty")},
        "cd_a": {"from": "the drag-area estimate: a constant of assembly.assemble, read from the assembled aircraft"},
        "avionics_w": {"from": "the continuous avionics power: a constant of assembly.assemble, read from the assembled aircraft"},
    }
    if ac.rotor.table is not None or ac.rotor.published_max_thrust_g:
        explain["thrust"] = _provenance_uncertainty(ctx, sel.motor_spec, "thrust_tables", sampled.get("thrust", math.nan))
    else:
        explain["thrust"] = {"from": "no thrust table measured on this propeller: policy fallback_uncertainty", "policy": _policies(ctx, fallback, "confidence input uncertainty")}
    engine = {**unc, "power": max(hs.uncertainty, u_cruise)}
    rows: list[dict] = []
    for key, value in sampled.items():
        e: dict[str, Any] = {"input": key, "value": value, "computation": "The relative one-sigma the Monte Carlo sampled for this input (confidence/montecarlo.py)"}
        e.update(explain.get(key, {"from": "the Monte Carlo's own default: the evaluated selection gives no figure for this input (confidence/montecarlo.py)"}))
        if key in engine:
            e["recomputed_equal"] = math.isclose(value, engine[key], rel_tol=1e-12, abs_tol=1e-12)
            if not e["recomputed_equal"]:
                e["recomputed_value"] = engine[key]
        rows.append(e)
    return rows


_MC = "confidence/montecarlo.py evaluate"


def confidence_figures(seed: int | None, policy_seed: int | None = None) -> dict[str, dict[str, str]]:
    """Each field of ConfidenceBreakdown with what produced it: its own computation, or the policy key it is (the sample count).
    The Monte Carlo samples thrust and power (correlated), capacity, the policy-estimated masses, drag area and avionics power
    around the nominal figures and re-derives each requirement check per sample, from the run's seed: the policy's monte_carlo_seed
    (`policy_seed`) for a result stored since policy version 12, else the seed its own request gave it then."""
    run = ("the result carries no run, so its seed is not known" if seed is None else
           f"seed {seed}, the policy's monte_carlo_seed the run metadata records (every request and candidate draws the same samples)" if seed == policy_seed
           else (f"seed {seed}, the one the run metadata records: drawn from the request when the result was stored, before policy version 12 gave every "
                 f"request the policy's monte_carlo_seed ({policy_seed} here), so the samples are re-drawn from {seed}"))
    return {
        "score": {"computation": f"The share of the samples that pass every requirement check the Monte Carlo models, each against its limit ({_MC}; {run})"},
        "samples": {"policy_key": "monte_carlo_samples"},
        "pass_fraction_by_check": {"computation": f"Per check: the share of the samples whose sampled value meets that check's limit ({_MC})"},
        "sigma_margin_by_check": {"computation": ("Per check: (mean of the sampled value - the limit) / the standard deviation of the sampled value, positive on the "
                                                  f"passing side (confidence/montecarlo.py _sigma_margin, ENG-112); rounded, and a value with no spread written as a "
                                                  f"large number of the margin's sign, as {_MC} writes them")},
        "dominant_inputs": {"computation": (f"When some samples fail and some pass: the inputs whose sampled deviations best separate the failing samples from the "
                                            f"passing ones, by the difference of their means over the input's standard deviation ({_MC}); none otherwise")},
        "inputs_uncertainty": {"computation": ("The relative one-sigma the Monte Carlo sampled for each input; inputs_uncertainty_from gives where each comes from "
                                               "and compares it with the engine's own value for this selection")},
        "flagged": {"computation": "The score below policy confidence_flag_below"},
        "refused": {"computation": "The score below policy confidence_refuse_below"},
        "thrust_power_correlation": {"computation": f"Policy thrust_power_correlation held within -1 and 1, the bounds of a correlation ({_MC})"},
    }


def confidence_section(ctx: _Ctx, build: Build, recomputed: ConfidenceBreakdown | None = None) -> dict:
    """The build's ConfidenceBreakdown, each field with its own computation (or policy key), where each input uncertainty comes
    from (the engine's own values for this selection), and the policy values the Monte Carlo read. Given the confidence of the
    selection evaluated again with the run's seed, each field carries `recomputed_equal`; without a run the seed is not known and
    nothing is compared. A motor that states no current rating has no thermal check in the samples (ENG-146)."""
    seed = build.run.seed if build.run is not None else None
    stored = build.confidence.model_dump(mode="json")
    again = recomputed.model_dump(mode="json") if recomputed is not None and seed is not None else None
    d: dict[str, Any] = {}
    for key, how in confidence_figures(seed, ctx.eff.monte_carlo_seed).items():
        e: dict[str, Any] = {"value": stored.get(key), **how}
        if again is not None and key != "inputs_uncertainty":  # the inputs are compared one by one in inputs_uncertainty_from
            e["recomputed_equal"] = _equal(stored.get(key), again.get(key))
            if not e["recomputed_equal"]:
                theirs = again.get(key)
                mine = stored.get(key)
                # a per-check dict is compared check by check: every check either side names, null where one side has none
                e["recomputed_value"] = ({k: theirs.get(k) for k in [*mine, *(k for k in theirs if k not in mine)]}
                                         if isinstance(mine, Mapping) and isinstance(theirs, Mapping) else theirs)
        d[key] = e
    for key in stored:  # a field this table does not describe: kept without a computation, so its number is listed as unexplained
        if key not in d:
            d[key] = {"value": stored[key], "note": "not described by the evidence table (outputs/evidence.py confidence_figures)"}
    if recomputed is not None and seed is None:
        d["recomputed_note"] = "The result carries no run, so the seed its Monte Carlo used is not known: its confidence is not compared with the re-evaluation"
    d["inputs_uncertainty_from"] = confidence_inputs(ctx, build.confidence.inputs_uncertainty)
    d["provenance_uncertainty"] = provenance_uncertainty_table()
    d["policy"] = _policies(ctx, ["monte_carlo_samples", "monte_carlo_seed", "thrust_power_correlation", "confidence_flag_below", "confidence_refuse_below",
                                  "fallback_uncertainty"], "confidence")
    return d


def costs_section(build: Build) -> dict:
    """The three bucket totals with how they are summed and the parts no listing prices (those add nothing)."""
    return {"aircraft_usd": build.cost_aircraft_usd, "ground_kit_usd": build.cost_ground_kit_usd, "fleet_usd": build.cost_fleet_usd,
            "computation": "Sum of unit price x quantity over the bucket's priced parts (the listing behind each price is on the part); an unpriced part adds nothing and is listed",
            "unpriced": [p.component_id for p in build.parts if p.unit_price_usd is None]}


def only_in_recomputed(build: Build, recomputed: Build) -> list[dict]:
    """The checks, proofs and mass-table lines the selection evaluated again gives that the result does not carry, each as an entry
    whose own values are absent and whose `recomputed_value` is the re-evaluation's (so not_reproduced lists it key by key)."""
    out: list[dict] = []
    left = pair_entries([str(c["check"]) for c in build.requirement_checks], [str(c["check"]) for c in recomputed.requirement_checks])[1]
    out += [{"section": "requirement_checks", "check": str(recomputed.requirement_checks[j]["check"]), "recomputed_equal": False,
             "recomputed_value": {**{k: recomputed.requirement_checks[j].get(k) for k in CHECK_KEYS}, "computation": "A check of the selection evaluated again"}}
            for j in left]
    left = pair_entries([p.interface for p in build.proofs], [p.interface for p in recomputed.proofs])[1]
    out += [{"section": "proofs", "interface": recomputed.proofs[j].interface, "recomputed_equal": False,
             "recomputed_value": {**proof_record(recomputed.proofs[j]), "computation": "A proof of the selection evaluated again"}} for j in left]
    left = pair_entries([m.item for m in build.mass_table], [m.item for m in recomputed.mass_table])[1]
    out += [{"section": "mass_table", "item": recomputed.mass_table[j].item, "recomputed_equal": False,
             "recomputed_value": {**mass_record(recomputed.mass_table[j]), "computation": "A mass-table line of the selection evaluated again"}} for j in left]
    return out


def _all_equal(entries: Iterable[Any]) -> bool:
    return all(e.get("recomputed_equal", True) for e in entries if isinstance(e, Mapping))


def build_section(ctx: _Ctx, build: Build, recomputed: Build | None) -> dict:
    """The evidence for one build (or a refusal's nearest build): parts, mass, performance, checks, proofs, confidence, costs.
    Given the Build of the selection evaluated again, every figure, mass line, check, proof and confidence figure carries
    `recomputed_equal`, the entries only the re-evaluation gives are listed, and each section's flag says whether all of it agrees."""
    sel = ctx.cand.sel
    links = {lc.link: (*link_fields(ctx, lc), link_block(ctx, lc)) for lc in mission_links(sel.avionics_in_use(), sel.ground_kit, ctx.req, ctx.used)}
    proofs, absent = proofs_section(build.proofs, ctx.parts, lambda interface: proof_policy(ctx, interface), recomputed.proofs if recomputed is not None else None,
                                    links, ctx.on_board)
    perf_re = recomputed.performance.model_dump(mode="json") if recomputed is not None else None
    prop = sel.prop
    fm = fallback_fm(ctx.used, prop.diameter_in, prop.pitch_in)
    fm_keys: list[PolicyKey] = [("figure_of_merit_by_diameter", prop.diameter_in)]
    if fm.pitch_ratio is not None:
        fm_keys.append(("figure_of_merit_pitch_factor", (prop.diameter_in, fm.pitch_ratio)))
    d: dict[str, Any] = {"layout": build.layout, "firmware": build.firmware, "parts": parts_section(ctx, build, absent),
                         "mass_table": mass_section(ctx, build, recomputed.mass_table if recomputed is not None else None),
                         "performance": performance_section(ctx, build, perf_re),
                         "requirement_checks": checks_section(ctx, build.requirement_checks, recomputed.requirement_checks if recomputed is not None else None),
                         "proofs": proofs, "confidence": confidence_section(ctx, build, recomputed.confidence if recomputed is not None else None),
                         "costs": costs_section(build), "warnings": list(build.warnings),
                         "assembly_notes": list(ctx.cand.asm.notes),
                         "rotor_unit": {"computation": ("assembly.build_rotor_unit: the motor's DC model from KV, Rm and Io (or the fallback efficiency), the propeller's "
                                                        "coefficients (from the record, else calibrated from a table of the motor at its diameter, else the policy figure "
                                                        "of merit at its diameter and pitch ratio, physics/propeller.py fallback_fm) and the matched thrust table; each "
                                                        "figure names the path it took and the policy values that path used"),
                                        "fallback_figure_of_merit": {"value": fm.value, "note": fm.note,
                                                                     "computation": "physics/propeller.py fallback_fm at the propeller's diameter and pitch: what the rotor holds for a propeller without cp0"},
                                        "policy": _policies(ctx, [*fm_keys, "electrical_efficiency_fallback", "fallback_uncertainty"],
                                                            "rotor unit (carried for the fallback path; a figure names them when its path used them)")}}
    if recomputed is not None:
        extra = only_in_recomputed(build, recomputed)

        def sec(name: str) -> bool:
            return not any(x["section"] == name for x in extra)

        conf = d["confidence"]
        d["recomputed"] = {"performance_equal": _all_equal(d["performance"]), "requirement_checks_equal": _all_equal(d["requirement_checks"]) and sec("requirement_checks"),
                           "proofs_equal": _all_equal(d["proofs"]) and sec("proofs"), "mass_table_equal": _all_equal(d["mass_table"]) and sec("mass_table"),
                           "confidence_equal": _all_equal(conf.values()) and _all_equal(conf["inputs_uncertainty_from"]), "only_in_recomputed": extra,
                           "how": ("The stored selection evaluated again without a search (as Engine.reevaluate does): each entry carries its own recomputed_equal, "
                                   "the entries only the re-evaluation gives are listed in only_in_recomputed, and each section's flag is true when all of it agrees")}
    return d


# --------------------------------------------------------------------------------------------------------------- cross-check: validation
def _file_ref(f: LoadedFile) -> dict:
    return {"path": f.path, "sha256": f.sha256}


Band = tuple[str, float, float]


def parse_bands(rows: Any) -> tuple[list[Band] | None, str | None]:
    """A report's classes or bands as [name, lower, upper] rows: the name a string, each bound a number or null (null for no bound
    on that side: minus or plus infinity). Returns (bands, None), or (None, why) for anything else, so a malformed report is
    listed rather than raising."""
    if not isinstance(rows, list) or not rows:
        return None, "not a non-empty array of [name, lower, upper] rows"
    bands: list[Band] = []
    for i, r in enumerate(rows):
        if not (isinstance(r, list) and len(r) == 3 and isinstance(r[0], str) and all(b is None or _is_number(b) for b in r[1:])):
            return None, f"row {i} is {json.dumps(r)}, not [name, lower, upper] with a string name and number or null bounds"
        lo = -math.inf if r[1] is None else float(r[1])
        hi = math.inf if r[2] is None else float(r[2])
        bands.append((r[0], lo, hi))
    return bands, None


def _band(bands: Sequence[Band], x: float) -> str | None:
    """The first band whose bounds hold x (lower bound included, upper excluded); None when none does."""
    return next((name for name, lo, hi in bands if lo <= x < hi), None)


def _bound(x: float) -> float | None:
    """A bound as the report writes it: null for no bound."""
    return None if math.isinf(x) else x


def _class_report(d: Any) -> bool:
    """The report presents residuals by diameter class: an object with `classes` and `method.classes` (whether the rows are
    well formed is judged apart, so a malformed report is named with its fault)."""
    return isinstance(d, Mapping) and isinstance(d.get("classes"), Mapping) and isinstance(d.get("method"), Mapping) and "classes" in d["method"]


def _policy_value(policy: Policy, field: str) -> Any:
    v = getattr(policy, field)
    return [list(p) for p in v] if isinstance(v, list) else v


def policy_compared(stated: Mapping[str, Any], policy: Policy, names: Mapping[str, str]) -> dict[str, bool]:
    """Each policy table a report states that the build's figures read, against the build's (report key -> Policy field). A report
    that states no pitch-factor table ran on the diameter table alone (it predates the factor), so its absent table counts as none:
    equal only to an empty one."""
    out: dict[str, bool] = {}
    for report_key, field in names.items():
        theirs = stated.get(report_key, [] if field == "figure_of_merit_pitch_factor" else None)
        out[field] = theirs == _policy_value(policy, field)
    return out


_FM_TABLES = {"figure_of_merit_by_diameter": "figure_of_merit_by_diameter", "figure_of_merit_pitch_factor": "figure_of_merit_pitch_factor"}


_UIUC_SUMMARY = ("files", "propellers", "points", "diameter_in", "fm_measured", "fm_policy", "fallback", "fallback_diameter_only", "fallback_points",
                 "fallback_points_diameter_only", "coefficient_points")


def _class_entry(rep: LoadedFile, d: Mapping[str, Any], e: dict[str, Any], prop_in: float | None, pitch_in: float | None, hover_path: str | None,
                 policy: Policy) -> None:
    """Fill one residual report's entry for the build (validation_cross_check)."""
    classes, fault = parse_bands(d["method"]["classes"])
    if classes is None:
        e.update({"kind": "not recognised", "applies": False, "reason": f"the report's method.classes is malformed: {fault}"})
        return
    src: dict[str, Any] = {"path": rep.path, "sha256": rep.sha256}
    src.update({k: v for k, v in _map(d.get("source")).items() if k in ("url", "publisher", "publisher_class", "licence", "retrieved")})
    e.update({"kind": "propeller model residuals by diameter class", "item": d.get("item"), "run_at": d.get("run_at"), "source": src,
              "sign": "residual = (predicted - measured) / measured hover power; positive when the model asks for more power than the propeller needed"})
    if prop_in is None:
        e.update({"applies": False, "reason": "the build carries no propeller record"})
        return
    name = _band(classes, prop_in)
    cls = d["classes"].get(name) if name is not None else None
    if not isinstance(cls, Mapping):
        e.update({"applies": False, "reason": f"no class of the report holds a {prop_in:g} in propeller" if name is None
                  else f"the report's class {name} holds a {prop_in:g} in propeller but states no summary object for it"})
        return
    lo, hi = next((lo, hi) for n, lo, hi in classes if n == name)
    e.update({"applies": True, "class": name, "bounds_in": [_bound(lo), _bound(hi)], "summary": {k: cls.get(k) for k in _UIUC_SUMMARY if k in cls}})
    oos = _map(_map(_map(d.get("pitch_factor_fit")).get("out_of_sample")).get("classes")).get(name or "")
    if isinstance(oos, Mapping):
        e["pitch_factor_out_of_sample"] = {**oos, "computation": "The report's pitch_factor_fit.out_of_sample for the class: each file predicted by the fit on the other brands' files"}
    measured = _list(cls.get("diameter_in"))
    span = measured[:2] if len(measured) >= 2 and all(_is_number(x) for x in measured[:2]) else None
    e["build"] = {"prop_in": prop_in, "inside_measured_diameters": (span[0] <= prop_in <= span[1]) if span else None,
                  "computation": "The build's propeller diameter against the class's measured diameters (null when the class states none)", "hover_path": hover_path}
    alone = "; fallback_diameter_only and fallback_points_diameter_only give the same by the diameter table alone" if "fallback_diameter_only" in cls else ""
    e["statistic_for_build"] = {
        "table": "none: the build's hover power comes from a published thrust table, which neither path of this report describes",
        "model": "coefficient_points: the coefficient path's implied hover-power error, the path the build takes",
        "fallback": ("fallback_points (per point) and fallback (per file): momentum theory with the policy figure of merit (method.fallback_error states the "
                     "tables it read), the path the build takes" + alone),
    }.get(hover_path or "", "none: the build's hover path is not known")
    if pitch_in is not None and prop_in:
        ratio = pitch_in / prop_in
        pr: dict[str, Any] = {"value": ratio, "computation": "The build's propeller pitch_in / diameter_in"}
        rows = d["method"].get("pitch_ratio_bands")
        bands, bad = parse_bands(rows) if rows else ([], None)
        if bands is None:
            pr.update({"band": None, "report_band": None, "note": f"the report's method.pitch_ratio_bands is malformed: {bad}"})
        else:
            band = _band(bands, ratio)
            pr.update({"band": band, "report_band": next((b for b in _list(d.get("measured_fm_by_pitch_ratio")) if isinstance(b, Mapping) and b.get("band") == band), None)
                       if band is not None else None})
            summary = _map(d.get("pitch_classes")).get(band) if band is not None else None
            if isinstance(summary, Mapping):
                pr["summary"] = {k: summary.get(k) for k in _UIUC_SUMMARY if k in summary}
        e["pitch_ratio"] = pr
    compared = policy_compared(_map(d.get("policy")), policy, _FM_TABLES)
    e["policy_compared"] = compared
    e["policy_figure_of_merit_matches"] = all(compared.values())


# A size-class label that states its propeller diameters in words, as the calculator check (PHY-004) writes its labels: 'a-b in'
# holds a to b inches, both included; 'a in and up' holds a inches and more. A row's propeller is written '<type> DxPxB'.
_LABEL_SPAN = re.compile(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?) in$")
_LABEL_OPEN = re.compile(r"^(\d+(?:\.\d+)?) in and up$")
_ROW_PROP = re.compile(r"\s(\d+(?:\.\d+)?)x\d+(?:\.\d+)?x\d+$")
# The module that writes the labelled report, whose own bins (SIZE_CLASSES) decide.
CALCULATOR_CHECK_MODULE = "rotorforge_engine.calculator_check"


def label_span(label: str) -> tuple[float, float] | None:
    """The propeller diameters a size-class label states in its own words, as (lowest, highest) inches, both included: '3-4 in'
    holds 3 to 4, '21 in and up' holds 21 and more (highest infinity). None for a label in other words: it states no span."""
    m = _LABEL_SPAN.match(label)
    if m is not None:
        return float(m.group(1)), float(m.group(2))
    m = _LABEL_OPEN.match(label)
    return (float(m.group(1)), math.inf) if m is not None else None


def row_diameter(row: Mapping[str, Any]) -> float | None:
    """A report row's propeller diameter in inches: D of the 'DxPxB' that ends its `prop` ('GemFan 3x1.8x3' gives 3); None when
    the row writes its propeller another way."""
    m = _ROW_PROP.search(_text(row.get("prop")) or "")
    return float(m.group(1)) if m is not None else None


def producer_size_classes() -> list[Band] | None:
    """The calculator check's own reporting bins (calculator_check.SIZE_CLASSES: label, lower bound included, upper bound
    excluded); None when its table is not [label, lower, upper] rows."""
    rows = [list(r) for r in CALCULATOR_SIZE_CLASSES] if all(isinstance(r, (list, tuple)) for r in CALCULATOR_SIZE_CLASSES) else None
    return parse_bands(rows)[0]


def _size_class_report(d: Any) -> bool:
    """The report presents residuals by propeller size class under labels: `size_classes` and `engine.by_size_class` (the
    calculator check of PHY-004)."""
    return isinstance(d, Mapping) and "size_classes" in d and isinstance(_map(d.get("engine")).get("by_size_class"), Mapping)


# A class's diameters as (lowest, highest, highest included): a label read in its own words includes both ends; a producer's bin
# includes its lower bound only.
Span = tuple[float, float, bool]


def _holds(span: Span, x: float) -> bool:
    lo, hi, upper = span
    return lo <= x and (x <= hi if upper else x < hi)


def _size_class_spans(labels: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Span | None], str, str]:
    """The diameters each label of a labelled report covers, how they were read ('producer' or 'labels') and why. The calculator
    check's own bins decide when its classes are the report's labels in order and every row of the report lies in its own
    class's bin; otherwise (a report another version of the check wrote) each label is read in its own words (label_span)."""
    producer = producer_size_classes()
    if producer is None:
        why = f"the calculator check's SIZE_CLASSES ({CALCULATOR_CHECK_MODULE}) are not [label, lower, upper] rows, so each label is read in its own words"
    elif [n for n, _lo, _hi in producer] != list(labels):
        why = f"the calculator check's SIZE_CLASSES {[n for n, _lo, _hi in producer]} are not the report's labels, so each label is read in its own words"
    else:
        bins: dict[str, Span | None] = {n: (lo, hi, False) for n, lo, hi in producer}
        off = [r.get("setup") for r in rows if (x := row_diameter(r)) is not None and (b := bins.get(_text(r.get("size_class")) or "")) is not None and not _holds(b, x)]
        if not off:
            return bins, "producer", f"the calculator check's own bins ({CALCULATOR_CHECK_MODULE} SIZE_CLASSES), whose classes are the report's labels"
        why = f"rows {off} lie outside their class's bin in the calculator check's SIZE_CLASSES, so each label is read in its own words"
    spans: dict[str, Span | None] = {}
    for label in labels:
        s = label_span(label)
        spans[label] = (s[0], s[1], True) if s is not None else None
    return spans, "labels", why


def _size_class_entry(rep: LoadedFile, d: Mapping[str, Any], e: dict[str, Any], prop_in: float | None, hover_path: str | None, policy: Policy) -> None:
    """Fill one labelled size-class report's entry for the build (validation_cross_check). The report states no numeric bounds:
    the calculator check's own bins decide when they agree with the report's labels and rows; otherwise each label is read in its
    own words (label_span). The reading must hold for every row of the report (each
    row's propeller diameter inside its class), and the build's class is the one that holds its diameter."""
    labels = d.get("size_classes")
    if not (isinstance(labels, list) and labels and all(isinstance(x, str) for x in labels)):
        e.update({"kind": "not recognised", "applies": False, "reason": "the report's size_classes is not a non-empty array of labels"})
        return
    calc = _map(d.get("calculator"))
    src: dict[str, Any] = {"path": rep.path, "sha256": rep.sha256}
    src.update({k: calc[k] for k in ("name", "url", "publisher", "licence", "derivation", "read_on") if k in calc})
    e.update({"kind": "engine residuals by propeller size class", "item": d.get("title"), "run_at": d.get("date"), "source": src, "sign": d.get("sign")})
    rows = [r for r in _list(d.get("rows")) if isinstance(r, Mapping)]
    spans, reading, why = _size_class_spans(labels, rows)
    e["classes_read_from"] = {"reading": reading, "why": why}
    read = [(r, row_diameter(r), spans.get(_text(r.get("size_class")) or "")) for r in rows]
    checked = [(r, x, span) for r, x, span in read if x is not None and span is not None]
    off = [f"{r.get('setup')} ({x:g} in in {r.get('size_class')})" for r, x, span in checked if not _holds(span, x)]
    e["label_check"] = {"rows": len(rows), "checked": len(checked), "inside": len(checked) - len(off),
                        "computation": ("Each row's propeller diameter (the D of DxPxB in rows[].prop) against the diameters its class covers (rows[].size_class); "
                                        "a row whose propeller or class is written another way is not checked")}
    if off or not checked:
        e.update({"applies": False, "reason": ("the class labels read in their own words disagree with the report's own rows: " + "; ".join(off)) if off
                  else "no row of the report gives a propeller diameter and a class label to check the labels' reading against"})
        return
    if prop_in is None:
        e.update({"applies": False, "reason": "the build carries no propeller record"})
        return
    holding = [(label, span) for label, span in spans.items() if span is not None and _holds(span, prop_in)]
    if len(holding) != 1:
        unread = [label for label, span in spans.items() if span is None]
        e.update({"applies": False, "reason": (f"no class label states a span that holds a {prop_in:g} in propeller" if not holding
                                               else f"the labels {[label for label, _s in holding]} each state a span that holds a {prop_in:g} in propeller")
                  + (f"; labels in other words: {unread}" if unread else "")})
        return
    name, (lo, hi, _upper) = holding[0]
    eng = _map(_map(d.get("engine")).get("by_size_class")).get(name)
    if not isinstance(eng, Mapping):
        e.update({"applies": False, "reason": f"the label {name} holds a {prop_in:g} in propeller but engine.by_size_class states no summary object for it"})
        return
    mine = [(r, x) for r, x, _span in read if r.get("size_class") == name]
    measured = sorted({x for _r, x in mine if x is not None})
    paths = {p: sum(1 for r, _x in mine if _map(r.get("engine")).get("path") == p) for p in ("table", "model", "fallback")}
    if reading == "producer":
        bounds_from = (f"the calculator check's own bin for '{name}' ({CALCULATOR_CHECK_MODULE} SIZE_CLASSES): "
                       + (f"{lo:g} to {hi:g} in, the lower bound included and the upper excluded" if math.isfinite(hi) else f"{lo:g} in and more"))
    else:
        bounds_from = (f"the label '{name}' in its own words: " + (f"{lo:g} to {hi:g} in, both included" if math.isfinite(hi) else f"{lo:g} in and more")
                       + "; the report states no numeric bounds")
    e.update({"applies": True, "class": name, "bounds_in": [lo, _bound(hi)], "bounds_from": bounds_from,
              "summary": {"engine": dict(eng), "fallback": _map(_map(d.get("fallback")).get("by_size_class")).get(name)},
              "paths": {**paths, "computation": "The rows of the class counted by the engine's own path on each (rows[].engine.path)"}})
    e["build"] = {"prop_in": prop_in, "measured_diameters_in": measured, "inside_measured_diameters": (measured[0] <= prop_in <= measured[-1]) if measured else None,
                  "computation": "The build's propeller diameter against the diameters of the class's rows (rows[].prop; null when no row gives one)", "hover_path": hover_path}
    if hover_path == "fallback":
        e["statistic_for_build"] = "summary.fallback: the fallback path run on every setup of the class, the path the build takes"
    elif hover_path in ("table", "model"):
        n = paths[hover_path]
        e["statistic_for_build"] = (f"summary.engine: the engine's own path on each setup of the class, {n} of its {len(mine)} setups on the build's {hover_path} path (paths)"
                                    if n else f"none: no setup of the class took the build's {hover_path} path; summary.engine describes the paths its setups took (paths)")
    else:
        e["statistic_for_build"] = "none: the build's hover path is not known"
    compared = policy_compared(_map(d.get("policy")), policy, _FM_TABLES)
    e["policy_compared"] = compared
    e["policy_figure_of_merit_matches"] = all(compared.values())


def _residual_report(d: Any) -> bool:
    """physics/validation.py residual_report's shape (the PHY-002 manufacturer tables and the SCR-038 bench join): per-table rows
    under `tables`, per-class summaries under `classes`, and the policy tables it ran on (`fm_table`, `eta_fallback`)."""
    return (isinstance(d, Mapping) and isinstance(d.get("tables"), Mapping) and isinstance(d.get("classes"), Mapping) and "fm_table" in d and "eta_fallback" in d
            and "method" not in d)


_RESIDUAL_POLICY = {"fm_table": "figure_of_merit_by_diameter", "pitch_factor": "figure_of_merit_pitch_factor", "eta_fallback": "electrical_efficiency_fallback"}
_RESIDUAL_TABLE = ("diameter_in", "rho", "points", "n", "median", "median_abs", "p10", "p90", "fm_fallback", "pitch_factor", "coefficient")


def _residual_entry(rep: LoadedFile, d: Mapping[str, Any], e: dict[str, Any], prop_in: float | None, hover_path: str | None, coefficients: str | None,
                    policy: Policy) -> None:
    """Fill one propulsion residual report's entry for the build (validation_cross_check): the class of physics/validation.py
    DIAMETER_CLASSES (the producer's own bins) that holds the build's diameter, once the report's classes are those and each of
    its tables lies in its own class; the class's summaries, its tables, the build's diameter against the tables' diameters and
    the statistic that describes the build's hover path."""
    names = [n for n, _lo, _hi in DIAMETER_CLASSES]
    e.update({"kind": "propulsion model residuals against published and measured thrust tables by diameter class (physics/validation.py residual_report)",
              "source": {"path": rep.path, "sha256": rep.sha256},
              "sign": ("residual = (predicted - published) / published pack power at 40 % throttle and above; positive when the model asks for more power than "
                       "the table's motor drew")})
    if set(d["classes"]) != set(names):
        e.update({"applies": False, "reason": (f"the report's classes {list(d['classes'])} are not physics/validation.py DIAMETER_CLASSES {names}: the bounds of "
                                               "its classes are not known")})
        return
    rows = [(label, r) for label, r in d["tables"].items() if isinstance(r, Mapping)]
    checked = [(label, r) for label, r in rows if _is_number(r.get("diameter_in")) and isinstance(r.get("class"), str)]
    off = [f"{label} ({float(r['diameter_in']):g} in in {r['class']})" for label, r in checked if _band(DIAMETER_CLASSES, float(r["diameter_in"])) != r["class"]]
    e["class_check"] = {"tables": len(rows), "checked": len(checked), "inside": len(checked) - len(off),
                        "computation": "Each table's diameter_in against the class physics/validation.py DIAMETER_CLASSES gives it (tables.*.class)"}
    e["overall"] = {"fallback": d.get("overall"), "coefficient": d.get("coefficient")}
    if off or not checked:
        e.update({"applies": False, "reason": ("the report's tables lie outside their own class: " + "; ".join(off)) if off
                  else "no table of the report gives a diameter and a class to check the classes against"})
        return
    if prop_in is None:
        e.update({"applies": False, "reason": "the build carries no propeller record"})
        return
    name = _band(DIAMETER_CLASSES, prop_in)
    cls = d["classes"].get(name) if name is not None else None
    if name is None or not isinstance(cls, Mapping):
        e.update({"applies": False, "reason": f"no class of the report holds a {prop_in:g} in propeller" if name is None
                  else f"the report's class {name} holds a {prop_in:g} in propeller but states no summary object for it"})
        return
    lo, hi = next((lo, hi) for n, lo, hi in DIAMETER_CLASSES if n == name)
    mine = [(label, r) for label, r in checked if r["class"] == name]
    e.update({"class": name, "bounds_in": [lo, _bound(hi)],
              "bounds_from": "physics/validation.py DIAMETER_CLASSES, the bins the report was made with: the lower bound included, the upper excluded"})
    if not mine:
        e.update({"applies": False, "reason": f"the class {name} that holds a {prop_in:g} in propeller holds no table of the report"})
        return
    measured = sorted({float(r["diameter_in"]) for _label, r in mine})
    e.update({"applies": True, "summary": {k: cls.get(k) for k in ("tables", "points", "fallback", "coefficient")},
              "tables": [{"label": label, **{k: r.get(k) for k in _RESIDUAL_TABLE if k in r}} for label, r in mine]})
    e["build"] = {"prop_in": prop_in, "measured_diameters_in": measured, "inside_measured_diameters": measured[0] <= prop_in <= measured[-1],
                  "computation": "The build's propeller diameter against the diameters of the class's tables (tables.*.diameter_in)", "hover_path": hover_path}
    if hover_path == "fallback":
        stat = "summary.fallback: momentum theory with the policy figure of merit and the fallback efficiency, the path the build takes"
    elif hover_path == "model" and coefficients == "calibrated":
        stat = "summary.coefficient: ct0 and cp0 calibrated from each table's own points, as the build's rotor unit calibrated its coefficients from its motor's table"
    elif hover_path == "model":
        stat = ("summary.coefficient: the coefficient model with ct0 and cp0 calibrated from each table's own points; the build's coefficients come from the "
                "propeller record, so the report describes its model, not its coefficients")
    elif hover_path == "table":
        stat = "none: the build's hover power comes from a published thrust table, which this report takes as the measurement"
    else:
        stat = "none: the build's hover path is not known"
    e["statistic_for_build"] = stat
    compared = policy_compared(d, policy, _RESIDUAL_POLICY)
    e["policy_compared"] = compared
    e["policy_figure_of_merit_matches"] = compared["figure_of_merit_by_diameter"] and compared["figure_of_merit_pitch_factor"]


def validation_cross_check(reports: Sequence[LoadedFile], prop_in: float | None, pitch_in: float | None, hover_path: str | None, policy: Policy,
                           catalogue_hash: str, part_ids: Iterable[str], coefficients: str | None = None) -> list[dict]:
    """What each saved validation report says about this build. A residual report with diameter classes and their bounds
    (`method.classes` as [name, lower, upper], null for no bound on that side: the UIUC propeller sweep of PHY-010 and PHY-011)
    gives the build's class summary, whether the build's diameter lies inside the measured diameters, the statistic that
    describes the build's hover path, the build's pitch-ratio band with its summary, and whether the report ran on the build's
    figure-of-merit tables (the diameter table and the pitch factor). A residual report with labelled size classes (`size_classes`
    and `engine.by_size_class`: the eCalc calculator check of PHY-004) gives the same for the class that holds the build's
    diameter, read from the calculator check's own bins when they are the report's classes and from each label's own words otherwise,
    once every row of the report lies inside its own class; its summary is the engine's own path and the fallback on every setup
    of the class. A propulsion residual report (physics/validation.py residual_report: the PHY-002 manufacturer tables and the
    SCR-038 bench join) gives the class of DIAMETER_CLASSES that holds the build's diameter, its tables and summaries (`coefficients`,
    'record' or 'calibrated', says where the build's model coefficients come from). A nightly catalogue validation report applies
    when it validated this catalogue (equal hash), with its findings on the build's parts. A file that does not parse, a malformed
    class table and any other report are listed as not applying, with the reason; none raises."""
    ids = set(part_ids)
    out: list[dict] = []
    for rep in reports:
        d = rep.data
        e: dict[str, Any] = {"report": _file_ref(rep)}
        if rep.error is not None:
            e.update({"kind": "not recognised", "applies": False, "reason": rep.error})
        elif _class_report(d):
            _class_entry(rep, d, e, prop_in, pitch_in, hover_path, policy)
        elif _size_class_report(d):
            _size_class_entry(rep, d, e, prop_in, hover_path, policy)
        elif _residual_report(d):
            _residual_entry(rep, d, e, prop_in, hover_path, coefficients, policy)
        elif isinstance(d, Mapping) and "catalogue_hash" in d and "findings" in d:
            e.update({"kind": "catalogue validation", "run_at": d.get("run_at"), "catalogue": d.get("catalogue"), "catalogue_hash": d.get("catalogue_hash")})
            if d.get("catalogue_hash") == catalogue_hash:
                e.update({"applies": True, "source": _file_ref(rep),
                          "findings": [f for f in _list(d.get("findings")) if isinstance(f, Mapping) and f.get("component_id") in ids],
                          "conflicts": [c for c in _list(d.get("conflicts")) if isinstance(c, Mapping) and c.get("component_id") in ids]})
            else:
                e.update({"applies": False, "reason": f"the report validated catalogue {d.get('catalogue')} (hash {d.get('catalogue_hash')}); this build's catalogue hash is {catalogue_hash}"})
        else:
            e.update({"kind": "not recognised", "applies": False,
                      "reason": ("the report states no diameter classes with bounds (method.classes), no labelled size classes (size_classes and "
                                 "engine.by_size_class), is not a propulsion residual report (tables, classes, fm_table and eta_fallback) and is not a "
                                 "catalogue validation report")})
        out.append(e)
    return out


# --------------------------------------------------------------------------------------------------------------- cross-check: eCalc
_ECALC_RESULTS = ("outTotAUW", "outTotHoverI", "outTotHoverPin", "outHoverThrottle", "outBHoverFlightTime", "outTotThrustWeight", "outTotPayload", "outTotI",
                  "outTotPin", "outHoverRpm", "outMaxRpm")


def _num(v: Any) -> float | None:
    return float(v) if _is_number(v) else None


def _not_whole(what: str, v: float | None) -> str | None:
    """Why a saved count is no count: a number that is not a whole number (a blade or cell count of 3.7); None for a whole number
    or a missing one (the comparison that follows names a missing count)."""
    return f"eCalc's {what} {_g(v)} is not a whole number" if v is not None and not float(v).is_integer() else None


def _g(v: Any) -> str:
    """A number as a person writes it (3, not 3.0); anything else as text ('None' for a missing figure)."""
    return f"{v:g}" if _is_number(v) else str(v)


def _spellings(brand: str) -> set[str]:
    """A brand as written plus every spelling BRAND_ALIASES gives the same brand (calc_match's table)."""
    key = brand_key(brand)
    out = {re.sub(r"\s+", " ", brand.lower().strip())}
    for spelling, canonical in BRAND_ALIASES.items():
        if brand_key(canonical) == key:
            out |= {spelling, canonical}
    return out


def ecalc_motor_match(motor: Motor | None, d: Mapping[str, Any]) -> tuple[bool, str]:
    """The build's motor against an eCalc setup's motor by calc_match's keys: brand through BRAND_ALIASES, size code, KV within
    1 RPM/V, no contradicting stator mark or series word. Equal strings and equal numbers only."""
    if motor is None:
        return False, "the build carries no motor record"
    s = _map(d.get("setup"))
    brand = _text(s.get("motor_brand")) or _text(s.get("motor_manufacturer"))
    mpn = _text(s.get("motor_mpn"))
    label = f"eCalc's {brand} {mpn}"
    cal = motor_key(brand, mpn, _num(s.get("motor_kv")))
    ours = record_key({"brand": motor.brand, "mpn": motor.mpn, "name": motor.name, "kv": motor.kv})
    if ours.brand != cal.brand:
        return False, f"brand differs: {motor.brand} against {label}"
    if ours.size is None or cal.size is None:
        return False, f"no size code: {ours.describe()} against {cal.describe()}"
    if ours.size != cal.size:
        return False, f"size code differs: {ours.code()} against {cal.code()}"
    if not kv_agrees(ours, cal):
        return False, f"KV differs: {ours.describe()} against {cal.describe()}"
    if not marks_agree(ours, cal):
        return False, f"stator mark differs: {ours.code()} against {cal.code()}"
    if not series_agrees(ours, cal):
        return False, f"series differs: {sorted(ours.words)} against {sorted(cal.words)}"
    return True, (f"{motor.brand} {motor.mpn} and {label} reduce to one key: brand {ours.brand}, size code {ours.code()} and {cal.code()}, "
                  f"KV {ours.describe()} and {cal.describe()}; no stator mark or series word contradicts (catalog/ingest/calc_match.py)")


# A word as calc_match tokenises a name: a run of letters and digits, a decimal part kept on it (4.5 stays one word).
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def name_words(text: str) -> list[str]:
    """The whole words of a name, lower case, in order (calc_match's token rule): 'T-Motor NS 15x5 CF' gives t, motor, ns, 15x5, cf."""
    return _WORD.findall(text.lower())


def ecalc_propeller_match(prop: Propeller | None, d: Mapping[str, Any]) -> tuple[bool, str]:
    """The build's propeller against an eCalc setup's: eCalc's propeller type starts with the propeller's brand (a spelling
    BRAND_ALIASES allows), each further word of the type is a whole word of the propeller's name or MPN (equal strings: a word is
    never found inside a longer one, so 'p' is not in 'propeller' and 'cf' is not in 'cf305'), and diameter, pitch and blade count
    are equal (a blade count that is not a whole number is no count and never joins). eCalc's type names a family only by its words, so a name that carries every one of them joins whatever other words
    it carries; a family the name spells another way (a glued code, 'carbon fibre' for CF) does not join."""
    if prop is None:
        return False, "the build carries no propeller record"
    s = _map(d.get("setup"))
    ip = _map(_map(d.get("inputs")).get("propeller"))
    label = _text(s.get("prop_type")) or _text(ip.get("type")) or ""
    low = re.sub(r"\s+", " ", label.lower().strip())
    lead = next((sp for sp in sorted(_spellings(prop.brand), key=len, reverse=True) if low == sp or low.startswith(sp + " ")), None)
    if lead is None:
        return False, f"brand differs: eCalc's type '{label}' does not start with {prop.brand}"
    dia, pitch = _num(ip.get("diameter_in", s.get("prop_diameter_in"))), _num(ip.get("pitch_in", s.get("prop_pitch_in")))
    blades = _num(ip.get("blades", s.get("prop_blades")))
    if dia is None or abs(dia - prop.diameter_in) > 1e-9:
        return False, f"diameter differs: {prop.diameter_in:g} in against eCalc's {_g(dia)} in"
    if pitch is None or abs(pitch - prop.pitch_in) > 1e-9:
        return False, f"pitch differs: {prop.pitch_in:g} in against eCalc's {_g(pitch)} in"
    bad = _not_whole("blade count", blades)
    if bad is not None:
        return False, bad
    if blades is None or blades != prop.blades:
        return False, f"blade count differs: {prop.blades} against eCalc's {_g(blades)}"
    brand_words = {w for sp in _spellings(prop.brand) for w in name_words(sp)}
    series = [w for w in name_words(low[len(lead):]) if w not in brand_words]
    ours = set(name_words(prop.name)) | set(name_words(prop.mpn))
    missing = [w for w in series if w not in ours]
    if missing:
        return False, f"series words {missing} of eCalc's type '{label}' are not whole words of the propeller's name or MPN {sorted(ours)}"
    return True, (f"eCalc's type '{label}' starts with the brand {prop.brand}" + (f" and its words {series} are whole words of the propeller's name or MPN" if series else "")
                  + f"; {dia:g} x {pitch:g} in, {int(blades)} blades equal")


def ecalc_pack_match(bat: Battery | None, packs_parallel: int, d: Mapping[str, Any], packs_series: int = 1) -> tuple[bool, str]:
    """The build's pack against an eCalc setup's: eCalc's cell is a class, so the match is the chemistry its label names (read by
    the calculator check's own rule, calculator_check.chemistry_of: a LiPo or HV-LiPo type, a branded 18650 or 21700 code, a LiFe
    type), the series cell count and the total capacity, all equal (a series or parallel count that is not a whole number is no
    count and never joins). eCalc's parallel count is cells in parallel, which one pack may
    hold inside it (a 6S2P Li-ion pack) and the battery record does not state, so its total (cells in parallel x capacity per
    cell) is compared with the build's (packs in parallel x capacity per pack)."""
    if bat is None:
        return False, "the build carries no battery record"
    s = _map(d.get("setup"))
    b = _map(_map(d.get("inputs")).get("battery"))
    label = _text(b.get("cell")) or _text(s.get("battery_cell")) or ""
    chem = chemistry_of(label)
    if chem is None:
        return False, f"eCalc's cell '{label}' names no chemistry the engine models (calculator_check.chemistry_of)"
    cells_s, cells_p = _num(b.get("cells_s", s.get("cells_s"))), _num(b.get("cells_p", s.get("cells_p")))
    bad = _not_whole("series cell count", cells_s) or _not_whole("parallel cell count", cells_p)
    if bad is not None:
        return False, bad
    cap = _num(b.get("cell_capacity_mah"))
    if cap is None and _num(b.get("capacity_mah")) is not None and cells_p:
        cap = float(b["capacity_mah"]) / cells_p
    if chem != bat.chemistry:
        return False, f"chemistry differs: {bat.chemistry} against eCalc's {chem} ('{label}')"
    if cells_s is None or cells_s != bat.cells * packs_series:
        return False, f"series cells differ: {bat.cells * packs_series}S against eCalc's {_g(cells_s)}S"
    ours = packs_parallel * bat.capacity_mah
    if cells_p is None or cap is None:
        return False, f"eCalc's setup states no {'cells in parallel' if cells_p is None else 'capacity'} to total the pack with"
    theirs = cells_p * cap
    if abs(theirs - ours) > 1e-9:
        return False, (f"total capacity differs: the build's {packs_parallel} x {bat.capacity_mah:g} mAh = {ours:g} mAh against eCalc's {_g(cells_p)}P x "
                       f"{cap:g} mAh = {theirs:g} mAh")
    return True, (f"eCalc's cell '{label}' names {chem}; its {int(cells_s)}S{int(cells_p)}P at {cap:g} mAh per cell in parallel totals {theirs:g} mAh, equal to the "
                  f"build's {packs_parallel} x {bat.name} ({bat.cells}S, {bat.capacity_mah:g} mAh each). eCalc's cell is a class, not this product: its C ratings "
                  "and resistance are its own")


def ecalc_cross_check(results: Sequence[LoadedFile], parts: Mapping[str, ComponentBase], packs_parallel: int, build: Build | None,
                      packs_series: int = 1) -> dict:
    """Every saved eCalc result against the build's motor, propeller and pack. A result joins when all three match (each with
    how it matched); it then brings eCalc's figures beside the build's. One that does not join says which element failed."""
    m = resolve_role(parts, "motor")
    p = resolve_role(parts, "propeller")
    motor = m[2] if m and isinstance(m[2], Motor) else None
    prop = p[2] if p and isinstance(p[2], Propeller) else None
    bat = parts.get("battery")
    battery = bat if isinstance(bat, Battery) else None
    entries: list[dict] = []
    for f in results:
        d = f.data
        e: dict[str, Any] = {"file": _file_ref(f), "key": d.get("key") if isinstance(d, Mapping) else None}
        if not isinstance(d, Mapping) or d.get("format") != ECALC_FORMAT:
            e.update({"joined": False, "reasons": {"format": f"not an eCalc result in the {ECALC_FORMAT} format" + (f" ({f.error})" if f.error else "")}})
            entries.append(e)
            continue
        checks = {"motor": ecalc_motor_match(motor, d), "propeller": ecalc_propeller_match(prop, d), "pack": ecalc_pack_match(battery, packs_parallel, d, packs_series)}
        joined = all(ok for ok, _ in checks.values())
        e["joined"] = joined
        e["how" if joined else "reasons"] = {k: why for k, (_ok, why) in checks.items()}
        if joined and build is not None:
            e.update(_ecalc_figures(f, d, build))
        entries.append(e)
    return {"results": entries, "joined": [e["key"] for e in entries if e.get("joined")]}


def _ecalc_figures(f: LoadedFile, d: Mapping[str, Any], build: Build) -> dict:
    src: dict[str, Any] = {"path": f.path, "sha256": f.sha256}
    meta = _map(d.get("source"))
    src.update({k: meta[k] for k in ("url", "publisher", "publisher_class", "licence", "derivation") if k in meta})
    src["read_at"] = d.get("read_at")
    s = _map(d.get("setup"))
    res = _map(d.get("results"))
    rows = [{"key": k, "label": _map(res.get(k)).get("label"), "value": _map(res.get(k)).get("number"), "unit": _map(res.get(k)).get("unit")}
            for k in _ECALC_RESULTS if _is_number(_map(res.get(k)).get("number"))]
    perf = build.performance
    mine = [{"figure": k, "value": getattr(perf, k), "unit": unit_for(k), "computation": f"Build.performance.{k} (see the performance section)"}
            for k in ("auw_g", "hover_current_a", "hover_power_w", "hover_min", "twr_published", "hover_throttle_fraction")]
    w = s.get("weight_g")
    return {"calculator": {"source": src, "conditions": {"weight_g": w, "weight_mode": s.get("weight_mode"), "elevation_m": s.get("elevation_m"),
                                                          "temperature_c": s.get("temperature_c"), "pressure_hpa": s.get("pressure_hpa"), "max_discharge": s.get("max_discharge")},
                           "results": rows},
            "build": mine,
            "note": (f"eCalc computed at its own weight of {w} g ({s.get('weight_mode')}); this build's all-up mass is {perf.auw_g:.0f} g. "
                     "The figures stand side by side; they are not residuals unless the masses are equal")}


# --------------------------------------------------------------------------------------------------------------- cross-check: simulator
SITL_FRAME: dict[str, str] = {
    "mass": "auw_g / 1000, rounded to 4 decimals",
    "diagonal_size": "wheelbase_mm / 1000, rounded to 4 decimals",
    "num_motors": "rotors",
    "disc_area": "rotors x pi x (prop_in x 0.0254 / 2)^2, rounded to 5 decimals",
    "refVoltage": "pack_v_nom, rounded to 3 decimals",
    "refCurrent": "hover_power_w / pack_v_nom, rounded to 3 decimals",
    "refAlt": "requirement altitude_m",
    "hoverThrOut": "1 / twr_published, rounded to 4 decimals (hover_throttle_fraction when twr_published is 0)",
}


def sitl_frame_values(build: Build) -> dict[str, float | int]:
    """The frame-model values the SITL harness derives from a build (rotorforge_sitl.harness.runner.frame_json_from_build, the
    build-derived keys), so a saved report can be matched to the build it flew. Assumes a Build from Engine.build."""
    p = build.performance
    req = build.requirement or {}
    r_m = p.prop_in * 0.0254 / 2.0
    hover = round(1.0 / p.twr_published, 4) if p.twr_published and p.twr_published > 0 else round(float(p.hover_throttle_fraction), 4)
    return {"mass": round(p.auw_g / 1000.0, 4), "diagonal_size": round(p.wheelbase_mm / 1000.0, 4), "num_motors": int(p.rotors),
            "disc_area": round(p.rotors * math.pi * r_m * r_m, 5), "refVoltage": round(float(p.pack_v_nom), 3),
            "refCurrent": round(p.hover_power_w / p.pack_v_nom, 3), "refAlt": float(req.get("altitude_m", 0.0) or 0.0), "hoverThrOut": hover}


_SITL_RESULTS = ("ok", "failures", "firmware_version", "image", "speedup", "takeoff_reached", "hover_throttle_seed", "hover_throttle_learned",
                 "hover_throttle_observed_mean", "hover_band_pct", "hover_within_band", "hover_current_a", "cruise_speed_target_ms", "cruise_speed_expected_ms",
                 "cruise_speed_max_ms", "cruise_speed_mean_ms", "battery_capacity_mah", "battery_low_mah", "battery_low_volt", "failsafe_mode", "failsafe_remaining_pct",
                 "failsafe_trigger", "landed", "disarmed", "overlay", "overlay_reasons", "notes")


def simulator_cross_check(build: Build | None, report: LoadedFile | None) -> dict:
    """A saved simulator report (the SitlReport of rotorforge_sitl/harness/runner.py as JSON) against the build. It joins when its
    layout is the build's and its frame model equals the one the harness derives from this build, key by key; it then brings the
    simulated hover throttle, current, cruise speed and failsafe beside the build's figures. One that does not join names the
    keys that differ."""
    if report is None:
        return {"given": False}
    d = _map(report.data)
    src = {"path": report.path, "sha256": report.sha256, "image": d.get("image"), "firmware_version": d.get("firmware_version")}
    e: dict[str, Any] = {"given": True, "report": _file_ref(report)}
    if build is None:
        e.update({"joined": False, "reason": "no build to compare: the engine refused the request"})
        return e
    if report.error is not None or not isinstance(d.get("frame_json"), Mapping):
        e.update({"joined": False, "reason": "the file is not a simulator report: " + (report.error or "it carries no frame_json object")})
        return e
    fj = d["frame_json"]
    expected = sitl_frame_values(build)
    rows = [{"key": k, "equal": fj.get(k) == v, "build": {"value": v, "computation": SITL_FRAME[k]}, "report": {"value": fj.get(k), "source": src}}
            for k, v in expected.items()]
    layout_ok = d.get("build_layout") == build.layout
    e["layout"] = {"report": d.get("build_layout"), "build": build.layout, "equal": layout_ok}
    e["frame_model"] = rows
    e["joined"] = layout_ok and all(r["equal"] for r in rows)
    if not e["joined"]:
        bad = [k for k, v in expected.items() if fj.get(k) != v] + ([] if layout_ok else ["layout"])
        e["reason"] = "the report's layout and frame model are not this build's: " + ", ".join(bad) + (" differs" if len(bad) == 1 else " differ")
        return e
    e["how"] = ("The report's layout and frame model (mass, wheelbase, motors, disc area, pack voltage, hover current, hover throttle, altitude) equal the "
                "values the harness derives from this build (rotorforge_sitl.harness.runner.frame_json_from_build)")
    e["results"] = {"source": src, **{k: d.get(k) for k in _SITL_RESULTS if k in d}}
    perf = build.performance
    comps = []
    if _is_number(d.get("hover_current_a")):
        comps.append(("hover current, A", float(d["hover_current_a"]), perf.hover_current_a, "Build.performance.hover_current_a"))
    if _is_number(d.get("cruise_speed_max_ms")):
        comps.append(("cruise ground speed, m/s (the highest the simulator reached against the build's cruise speed)", float(d["cruise_speed_max_ms"]), perf.cruise_speed_kmh / 3.6,
                      "Build.performance.cruise_speed_kmh / 3.6"))
    e["comparisons"] = [{"what": what, "simulator": {"value": sim, "source": src}, "build": {"value": mine, "computation": how},
                         "difference": {"value": (sim - mine) / mine if mine else None, "computation": "(simulator - build) / build"}} for what, sim, mine, how in comps]
    return e


# --------------------------------------------------------------------------------------------------------------- the bundle
STORED_DERIVED = ("Engine.build stores margins.derive's values for this request at the cruise speed of the candidate it returns (MarginsUsed.derived, "
                  "DerivedMargins.as_dict: thermal_fraction_max and ambient_derate to 3 decimals, mission_minutes to 1); derived_margins gives each "
                  "one's computation and policy values")
STORED_DERIVED_REFUSAL = ("On a refusal Engine.build stores margins.derive's values at the cruise speed of the nearest build it names (Engine._nearest, "
                          "ENG-147), Engine.reevaluate those of the candidate it evaluated (MarginsUsed.derived); compared here with the nearest build's own "
                          "(derived_margins)")


def margins_section(base: Policy, req: RequirementSet, result: Build | Refusal, dm: margins_mod.DerivedMargins | None) -> dict | None:
    """The margin regime the result ran under (`MarginsUsed`): the profile, each value with its default, origin and meaning, the
    user's overrides, and the margins derived from the design lifetime and the mission (`derived`, with the origin texts the
    engine stored). The stored regime is compared with what the engine gives again: Policy.margins_used on the request's profile
    and overrides for the profile, values, defaults and overrides, and margins.derive of the subject (`dm`: the build, or a
    refusal's nearest build) for the derived margins, as DerivedMargins.as_dict rounds them; every entry carries
    `recomputed_equal`, and entries only the engine gives again are listed."""
    m = result.margins
    if m is None:
        return None
    refused = ""
    again: dict[str, Any] | None
    try:
        again = base.margins_used(req.margin_profile.value, req.margin_overrides)
    except ValueError as e:  # overrides the policy refuses: the engine refused on inputs
        again, refused = None, str(e)
    rows = []
    for k, v in m.values.items():
        row: dict[str, Any] = {"policy_key": k, "value": v, "default": m.defaults.get(k), "origin": policy_origin(base, req, k),
                               "meaning": Policy.model_fields[k].description if k in Policy.model_fields else None}
        if again is not None:
            theirs = {"value": again["values"].get(k), "default": again["defaults"].get(k)}
            row["recomputed_equal"] = k in again["values"] and theirs == {"value": v, "default": m.defaults.get(k)}
            if not row["recomputed_equal"]:
                row["recomputed_value"] = {**theirs, "computation": "Policy.margins_used for the request's profile and overrides"}
        rows.append(row)
    overrides = []
    for k, v in m.overrides.items():
        row = {"policy_key": k, "value": v, "origin": "override (requirement margin_overrides)"}
        if again is not None:
            row["recomputed_equal"] = k in again["overrides"] and _equal(again["overrides"][k], v)
            if not row["recomputed_equal"]:
                row["recomputed_value"] = again["overrides"].get(k)
        overrides.append(row)
    stored_text = STORED_DERIVED if isinstance(result, Build) else STORED_DERIVED_REFUSAL
    mine_dm = dm.as_dict() if dm is not None else None
    derived = []
    for k, v in m.derived.items():
        row = {"key": k, "value": v, "computation": stored_text}
        if mine_dm is not None:
            row["recomputed_equal"] = k in mine_dm and _equal(mine_dm[k], v)
            if not row["recomputed_equal"]:
                row["recomputed_value"] = mine_dm.get(k)
        derived.append(row)
    d: dict[str, Any] = {"profile": m.profile, "values": rows, "differs_from_defaults": sorted(m.differs()), "overrides": overrides, "derived": derived}
    if again is None:
        d["recomputed_note"] = f"Policy.margins_used cannot run on the request's overrides: {refused}"
        return d
    only = [{"policy_key": k, "recomputed_equal": False, "recomputed_value": {"value": again["values"][k], "default": again["defaults"].get(k),
                                                                            "computation": "Policy.margins_used for the request's profile and overrides"}}
            for k in again["values"] if k not in m.values]
    only += [{"policy_key": k, "section": "overrides", "recomputed_equal": False, "recomputed_value": again["overrides"][k]} for k in again["overrides"] if k not in m.overrides]
    if mine_dm is not None:
        only += [{"key": k, "section": "derived", "recomputed_equal": False, "recomputed_value": mine_dm[k]} for k in mine_dm if k not in m.derived]
    d["profile_check"] = {"field": "profile", "value": m.profile, "recomputed_equal": again["profile"] == m.profile}
    if again["profile"] != m.profile:
        d["profile_check"]["recomputed_value"] = again["profile"]
    d["only_in_recomputed"] = only
    return d


def refusal_section(r: Refusal) -> dict:
    """The refusal's own numbers and words: constraint, what was asked, what is possible, the reason, what to relax, the profile
    under which the request passes, the missing fields, and the nearest build's summary as the engine evaluated it."""
    d: dict[str, Any] = {"constraint": r.constraint, "asked": r.asked, "possible": r.possible, "reason": r.reason, "what_to_relax": list(r.what_to_relax),
                         "missing_fields": list(r.missing_fields), "passes_under_profile": r.passes_under_profile, "nearest": None}
    if r.nearest_feasible is not None:
        n = r.nearest_feasible.model_dump(mode="json", exclude={"selection"})
        d["nearest"] = {**n, "computation": ("The nearest candidate as the engine stated it (Engine._refuse and engine._summary: the fewest failed checks, then the "
                                             "smallest shortfall): prop_in, cells and rotors from its parts; auw_g, hover_min (written as zero when the pack cannot "
                                             "deliver hover power), range_km and twr_derated from its evaluation; cost_aircraft_usd the sum of its priced aircraft "
                                             "parts; confidence the Monte Carlo score; reliability the mean of its parts' reliability indices with a factor for its "
                                             "thrust margin (optimise/search.py evaluate); score_terms its ranking terms (ENG-122). nearest_build gives each figure's "
                                             "computation when the summary carries the selection")}
    return d


# The BuildSummary figures a refusal states for its nearest build that the nearest build evaluated again must reproduce (the ranking
# terms and why_not_chosen belong to the search, not to the candidate, and are left out).
SUMMARY_FIGURES = ("layout", "prop_in", "cells", "rotors", "motor", "battery", "auw_g", "hover_min", "range_km", "twr_derated", "cost_aircraft_usd", "confidence",
                   "reliability")


def nearest_summary_check(r: Refusal, cand: Candidate) -> dict:
    """The refusal's summary of its nearest build against the same summary of that build evaluated again (engine._summary on the
    re-evaluated candidate), figure by figure: `recomputed_equal` false names a figure the refusal states that the selection no
    longer gives."""
    stated = r.nearest_feasible.model_dump(mode="json") if r.nearest_feasible is not None else {}
    again = _summary(cand).model_dump(mode="json")
    rows = []
    for k in SUMMARY_FIGURES:
        row: dict[str, Any] = {"field": k, "value": stated.get(k), "recomputed_equal": _equal(stated.get(k), again.get(k))}
        if not row["recomputed_equal"]:
            row["recomputed_value"] = again.get(k)
        rows.append(row)
    return {"equal": all(x["recomputed_equal"] for x in rows), "figures": rows,
            "computation": "Refusal.nearest_feasible (BuildSummary) against engine._summary of the nearest selection evaluated again without a search"}


def run_section(result: Build | Refusal, catalogue: Catalogue, policy: Policy, req: RequirementSet) -> dict | None:
    """The result's RunMeta (run id, engine version, policy and catalogue hashes, seed) with how each is computed, and whether
    Engine.run_meta on this request, catalogue and policy gives the same; None without a run."""
    if result.run is None:
        return None
    d: dict[str, Any] = result.run.model_dump(mode="json")
    d["computation"] = ("Engine.run_meta: run_id and seed are cut from the sha256 of the request JSON, the effective policy hash, the catalogue hash and the "
                        "engine version; policy_hash is Policy.hash of the effective policy (profile and overrides); catalogue_hash is Catalogue.hash over the "
                        "components and listings")
    eng = Engine(catalogue, policy)
    try:
        again = eng.run_meta(req, eng.effective_policy(req)).model_dump(mode="json")
    except ValueError as e:  # overrides the policy refuses: the engine refused on inputs and recorded no run
        d["recomputed_note"] = f"Engine.run_meta cannot run: {e}"
        return d
    d["recomputed_equal"] = again == result.run.model_dump(mode="json")
    if not d["recomputed_equal"]:
        d["recomputed_value"] = again
    return d


def _source_ids(comp: ComponentBase) -> set[str]:
    ids = {p.source_id for p in comp.provenance.values()} | {t.provenance.source_id for t in getattr(comp, "thrust_tables", [])}
    for name in comp.spec_fields():
        nested = getattr(comp, name)
        if isinstance(nested, ComponentBase):
            ids |= _source_ids(nested)
    return ids


def evidence_bundle(result: Build | Refusal, catalogue: Catalogue, policy: Policy, requirement: RequirementSet, *, stated: Iterable[str] | None = None,
                    profile: LoadedFile | None = None, catalogue_path: str | None = None, policy_file: LoadedFile | None = None,
                    ecalc: Sequence[LoadedFile] = (), ecalc_dir: str | None = None, reports: Sequence[LoadedFile] = (), reports_dir: str | None = None,
                    sitl: LoadedFile | None = None, command: str | None = None) -> dict:
    """The evidence bundle for one engine result (module docstring). Assumes `result` is what `Engine(catalogue, policy).build(requirement)`
    returned; the build's stored selection (or a refusal's nearest) is evaluated again on the same catalogue and policy. `stated` names
    the requirement fields the user gave (default: the profile's `requirement` keys); `profile`, `policy_file`, the eCalc results, the
    reports and the simulator report are loaded files; `command` is the command line that reproduces the bundle. Numbers no section
    explains are listed under `unexplained`; values the re-evaluation or a stated formula does not reproduce under `not_reproduced`."""
    req = requirement
    if stated is None:
        given = profile.data.get("requirement") if profile is not None and isinstance(profile.data, Mapping) else None
        stated = list(given) if isinstance(given, Mapping) else sorted(req.model_fields_set - set(_REQ_DERIVED))
    profile_ref: dict[str, Any] | None = {"kind": "requirement profile", "path": profile.path, "sha256": profile.sha256} if profile is not None else None
    bundle: dict[str, Any] = {"format": BUNDLE_FORMAT, "kind": "build" if isinstance(result, Build) else "refusal", "summary": ""}
    ctx: _Ctx | None = None
    subject: Build | None = None
    seed = result.run.seed if result.run is not None else None  # without a run, evaluate keeps its own default seed
    if isinstance(result, Build):
        cand, rebuilt, eff = reevaluate_selection(catalogue, policy, req, result.selection or {}, seed)
        ctx = _context(catalogue, policy, req, cand, eff, result.parts)
        build_part: dict | None = build_section(ctx, result, rebuilt)
        refusal_part: dict | None = None
        subject = result
    else:
        build_part = None
        refusal_part = refusal_section(result)
        near = result.nearest_feasible
        if near is not None and near.selection:
            cand, rebuilt, eff = reevaluate_selection(catalogue, policy, req, near.selection, seed)
            ctx = _context(catalogue, policy, req, cand, eff, rebuilt.parts)
            nb = build_section(ctx, rebuilt, None)
            nb.update({"feasible": cand.feasible, "failing": cand.failing(), "recomputed": nearest_summary_check(result, cand),
                       "how": "The nearest candidate's selection evaluated again without a search, with the same evidence as a build; its figures are compared "
                              "with the refusal's own summary of it (recomputed)"})
            refusal_part["nearest_build"] = nb
            subject = rebuilt
    parts = ctx.parts if ctx is not None else {}
    publishers = sorted({catalogue.sources[s].publisher for c in parts.values() for s in _source_ids(c) if s in catalogue.sources})
    pol_ref: dict[str, Any] = {"hash": policy.hash()}
    if policy_file is not None:
        pol_ref.update({"path": policy_file.path, "sha256": policy_file.sha256, "version": {"value": policy.version, "source": {"path": policy_file.path}}})
    else:
        pol_ref["version"] = {"value": policy.version, "computation": "Policy.version of the table passed in"}
    bundle["inputs"] = {
        "profile": ({**profile_ref, "name": profile.data.get("name") if isinstance(profile.data, Mapping) else None} if profile is not None and profile_ref is not None
                    else {"kind": "requirement stated by the caller in memory", "path": None, "sha256": None, "name": None}),
        "catalogue": {"path": catalogue_path, "hash": catalogue.hash(), "publishers": publishers},
        "policy": pol_ref,
        "ecalc": {"dir": ecalc_dir, "files": [_file_ref(f) for f in ecalc]},
        "reports": {"dir": reports_dir, "files": [_file_ref(f) for f in reports]},
        "simulator_report": _file_ref(sitl) if sitl is not None else None,
    }
    bundle["requirement"] = requirement_section(req, stated, profile_ref)
    bundle["build"] = build_part
    bundle["refusal"] = refusal_part
    bundle["margins"] = margins_section(policy, req, result, ctx.dm if ctx is not None else None)
    bundle["derived_margins"] = derived_section(ctx) if ctx is not None else []
    hover_mode = hover_state(ctx.cand.asm.aircraft, ctx.rho).mode if ctx is not None else None
    origins = _coefficient_origins(ctx) if ctx is not None else {}
    coefficients = "calibrated" if "calibrated" in origins.values() else ("record" if origins and all(o == "record" for o in origins.values()) else None)
    prop = resolve_role(parts, "propeller")
    prop_rec = prop[2] if prop is not None and isinstance(prop[2], Propeller) else None
    bundle["cross_checks"] = {
        "applies_to": "the build" if isinstance(result, Build) else ("the refusal's nearest build" if subject is not None else "nothing: the refusal carries no nearest build"),
        "validation": validation_cross_check(reports, prop_rec.diameter_in if prop_rec else None, prop_rec.pitch_in if prop_rec else None, hover_mode,
                                             ctx.used if ctx is not None else policy, catalogue.hash(), [c.id for c in parts.values()], coefficients),
        "ecalc": ecalc_cross_check(ecalc, parts, ctx.cand.sel.packs_parallel if ctx is not None else 1, subject,
                                   ctx.cand.sel.packs_series if ctx is not None else 1),
        "simulator": simulator_cross_check(subject, sitl),
    }
    bundle["policy_values"] = sorted(ctx.policy_seen.values(), key=lambda e: (e["policy_key"], json.dumps(e.get("element", e.get("at_diameter_in"))))) if ctx is not None else []
    bundle["run"] = run_section(result, catalogue, policy, req)
    bundle["reproduce"] = {"command": command, "note": "The bundle carries no clock time: the same command on the same files gives the same bytes; the input hashes above "
                                                      "name the files it read"}
    bundle = _json_safe(bundle)
    bundle["not_reproduced"] = not_reproduced(bundle)
    bundle["absent_as_zero"] = absent_as_zero(bundle)
    bundle["unexplained"] = unexplained_numbers(bundle)
    bundle["summary"] = summary_line(result, len(bundle["unexplained"]), len(bundle["not_reproduced"]), bundle["absent_as_zero"])
    return bundle


def absent_as_zero(obj: Any, path: str = "$") -> list[dict]:
    """Every entry whose engine number counts a figure no record states as zero (a mass line, the motor current of the wiring and
    hardware line, the continuous loads of a power figure, the Monte Carlo's thermal check: the entry's `absent_as_zero`), with the
    entry's JSON path, what it names and the absent fields, so a number that leaves out an absent figure is never graded as fully
    sourced."""
    out: list[dict] = []
    if isinstance(obj, Mapping):
        fields = obj.get("absent_as_zero")
        if isinstance(fields, list) and fields:
            out.append({"path": path, "name": _entry_name(obj, path), "fields": list(fields)})
        for k, v in obj.items():
            if path == "$" and k in ("unexplained", "not_reproduced", "absent_as_zero"):
                continue
            out += absent_as_zero(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out += absent_as_zero(v, f"{path}[{i}]")
    return out


def summary_line(result: Build | Refusal, unexplained: int, unreproduced: int = 0, zero: Sequence[Mapping[str, Any]] = ()) -> str:
    """One line for a person: the build's class and headline figures, or the refusal's constraint and numbers, the count of
    unexplained numbers, the figures no record states that the engine counts as zero (the bundle then never says every number is
    sourced) and the count of values the re-evaluation or a stated formula does not reproduce."""
    if zero:
        fields = sorted({f for z in zero for f in z.get("fields", [])})
        tail = (f"; {len(fields)} figure(s) no record states count as zero ({', '.join(fields)}), so the figures that read them are not fully sourced"
                + (f"; {unexplained} unexplained number(s)" if unexplained else ""))
    else:
        tail = f"; {unexplained} unexplained number(s)" if unexplained else "; every number names its source, policy key or computation"
    if unreproduced:
        tail += f"; {unreproduced} value(s) not reproduced"
    if isinstance(result, Build):
        p = result.performance
        return (f"Build: {result.layout}, {p.prop_in:g} in, {p.cells}S, {p.auw_g:.0f} g all-up, hover {p.hover_min:.1f} min, range {p.range_km:.1f} km, "
                f"thrust-to-weight {p.twr_derated:.2f} derated" + tail)
    return f"Refused on {result.constraint}: asked {result.asked}; possible {result.possible}" + tail


# --------------------------------------------------------------------------------------------------------------- Markdown
def _md(v: Any) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:.6g}"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return v.replace("|", "\\|").replace("\n", " ")
    return json.dumps(v, ensure_ascii=False).replace("|", "\\|")


def _md_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(_md(c) for c in r) + " |" for r in rows]
    return out + [""]


def _md_value(e: Mapping[str, Any]) -> Any:
    v = e.get("value")
    if isinstance(v, Mapping) and "points" in v:
        return f"{v.get('voltage_v')} V, {v.get('prop_diameter_in')} x {v.get('prop_pitch_in')} in, {v.get('prop_blades')} blades, {len(v['points'])} points (all in the JSON)"
    return v


def _md_source(e: Mapping[str, Any]) -> str:
    s = e.get("source")
    if isinstance(s, Mapping):
        return " ".join(str(x) for x in (s.get("publisher") or s.get("kind"), s.get("url") or s.get("path") or s.get("source_id")) if x)
    if e.get("unsourced"):
        return f"UNSOURCED: {e['unsourced']}"
    return "n/a"


def _md_policy(entries: Iterable[Mapping[str, Any]]) -> str:
    return ", ".join(e["policy_key"] + (f"[{e['element']}]" if "element" in e else "") for e in entries) or "none"


def _md_build(b: Mapping[str, Any], lines: list[str], level: str) -> None:
    lines += [f"{level} Parts", ""]
    for p in b["parts"]:
        lines += [f"{level}# {p['role']} ({p['bucket']}): {p['name']}", "",
                  f"Component {p['component_id']}; quantity {_md(p['quantity']['value'])} ({p['quantity']['computation']}); "
                  + (f"unit price {_md(p['price']['unit_price_usd'])} USD from {p['price']['source'].get('store')} {p['price']['source'].get('url')}, read {p['price']['source'].get('read_date')}"
                     if isinstance(p.get("price"), Mapping) else str(p.get("price"))) + ".", ""]
        if p.get("specification"):
            spec = p["specification"]
            lines += _md_table(["Specified", "Value", "Computation"], [(k, v.get("value"), v.get("computation")) for k, v in spec.items() if isinstance(v, Mapping)])
            continue
        lines += _md_table(["Field", "Value", "Unit", "Source", "Class", "Licence", "Derivation", "Read"],
                           [(f["field"], _md_value(f), f.get("unit") or (f.get("units") and ", ".join(f"{k} {u}" for k, u in f["units"].items() if u)),
                             _md_source(f), (f.get("source") or f.get("provenance") or {}).get("publisher_class"), (f.get("source") or f.get("provenance") or {}).get("licence"),
                             (f.get("source") or f.get("provenance") or {}).get("derivation"), (f.get("source") or f.get("provenance") or {}).get("read_date")) for f in p["fields"]])
        if p.get("unsourced_fields"):
            lines += [f"Fields without a reliable source: {', '.join(p['unsourced_fields'])}.", ""]
        if p.get("absent_fields"):
            lines += ["Absent fields an UNVERIFIED proof needed: " + "; ".join(f"{a['field']} ({', '.join(a['proofs'])})" for a in p["absent_fields"]) + ".", ""]
    lines += [f"{level} Mass", ""]
    lines += _md_table(["Item", "Mass, g", "Basis", "From"], [(m["item"], m["mass_g"], m["provenance"], m.get("computation") or m.get("note")) for m in b["mass_table"]])
    lines += [f"{level} Performance", ""]
    lines += _md_table(["Figure", "Value", "Unit", "Rotor path", "Computation", "Policy values", "Recomputed equal"],
                       [(f["figure"], f.get("value"), f.get("unit"), ((f.get("computation") or {}).get("rotor") or {}).get("path"),
                         (f.get("computation") or {}).get("formula") or f.get("note"), _md_policy(f.get("policy") or []), f.get("recomputed_equal")) for f in b["performance"]])
    lines += [f"{level} Requirement checks", ""]
    lines += _md_table(["Check", "Passes", "Asked", "Got", "Margin", "Margin is", "Limit from", "Policy values"],
                       [(c["check"], c["ok"], c["asked"], c["got"], c["margin"]["value"], (c["margin"].get("computation") or "n/a").split(":")[0], c["limit_from"],
                         _md_policy(c["policy"])) for c in b["requirement_checks"]])
    lines += [f"{level} Compatibility proofs", ""]
    lines += _md_table(["Interface", "State", "Requirement", "Chosen", "Result", "Fields compared", "Absent"],
                       [(p["interface"], p["state"], p["requirement"], p["chosen"], p["result"], ", ".join(p.get("fields") or []) or "n/a",
                         ", ".join(p.get("absent") or []) or ("n/a" if p["state"] != "unverified" else "none")) for p in b["proofs"]])
    links = [p for p in b["proofs"] if isinstance(p.get("link"), Mapping)]
    if links:
        lines += [f"{level} Radio links", ""]
        lines += _md_table(["Link", "State", "Need, m", "Reach, m", "Set by", "Budget reach, m", "Margin at need, dB", "Fade margin, dB"],
                           [(p["interface"], p["link"]["state"], p["link"]["need_m"]["value"], p["link"]["reach_m"]["value"], p["link"].get("limit"),
                             _map(_map(p["link"].get("budget")).get("budget_reach_m")).get("value"), _map(_map(p["link"].get("budget")).get("margin_at_need_db")).get("value"),
                             p["link"]["fade_margin"]["value"]) for p in links])
    c = b["confidence"]
    lines += [f"{level} Confidence", "", (f"Score {_md(c['score']['value'])} over {_md(c['samples']['value'])} samples; flagged {_md(c['flagged']['value'])}, refused "
                                          f"{_md(c['refused']['value'])}. {c['score']['computation']}."), ""]
    lines += _md_table(["Check", "Pass fraction", "Sigma margin"], [(k, v, (c["sigma_margin_by_check"]["value"] or {}).get(k))
                                                                     for k, v in (c["pass_fraction_by_check"]["value"] or {}).items()])
    lines += [f"Pass fraction. {c['pass_fraction_by_check']['computation']}.", "", f"Sigma margin. {c['sigma_margin_by_check']['computation']}.", ""]
    k = b["costs"]
    lines += [f"{level} Costs", "", f"Aircraft {_md(k['aircraft_usd'])} USD, ground kit {_md(k['ground_kit_usd'])} USD, fleet {_md(k['fleet_usd'])} USD. {k['computation']}."
              + (f" Unpriced: {', '.join(k['unpriced'])}." if k["unpriced"] else ""), ""]


def to_markdown(bundle: Mapping[str, Any]) -> str:
    """The bundle for people: the same content as the JSON (the JSON keeps every thrust-table point and source detail)."""
    name = (bundle.get("inputs") or {}).get("profile", {}).get("name") or "requirement"
    lines = [f"# Evidence: {name}", "", bundle.get("summary", ""), ""]
    lines += ["## Requirement", ""]
    lines += _md_table(["Field", "Value", "Unit", "From"], [(r["field"], r["value"], r.get("unit"), _md_source(r) if "source" in r else r.get("computation"))
                                                          for r in bundle["requirement"] if r["value"] is not None])
    if bundle.get("build"):
        b = bundle["build"]
        lines += ["## Build", "", f"Layout {b['layout']}, firmware {_md(b['firmware'])}.", ""]
        _md_build(b, lines, "##")
    if bundle.get("refusal"):
        r = bundle["refusal"]
        lines += ["## Refusal", "", f"Constraint: {r['constraint']}.", "", f"Asked: {r['asked']}.", "", f"Possible: {r['possible']}.", "", f"Reason: {r['reason']}.", ""]
        if r.get("what_to_relax"):
            lines += ["What to relax: " + "; ".join(r["what_to_relax"]) + ".", ""]
        if r.get("missing_fields"):
            lines += ["Missing fields: " + ", ".join(r["missing_fields"]) + ".", ""]
        lines += [f"Passes under profile: {_md(r.get('passes_under_profile'))}.", ""]
        if r.get("nearest_build"):
            nb = r["nearest_build"]
            lines += ["### Nearest build", "", f"Feasible {_md(nb['feasible'])}; failing: {', '.join(nb['failing']) or 'none'}.", ""]
            again = nb.get("recomputed") or {}
            lines += [("The refusal's summary of this build equals the selection evaluated again." if again.get("equal") else
                       "The refusal's summary of this build differs from the selection evaluated again: "
                       + "; ".join(f"{x['field']} {_md(x['value'])} against {_md(x.get('recomputed_value'))}" for x in again.get("figures", []) if not x["recomputed_equal"]) + "."), ""]
            _md_build(nb, lines, "###")
    lines += ["## Policy values used", ""]
    lines += _md_table(["Key", "Value", "Origin", "Meaning", "Used by"],
                       [(p["policy_key"] + (f"[{p['element']}]" if "element" in p else ""), p.get("value"), p.get("origin"), p.get("meaning"), ", ".join(p.get("used_by", [])))
                        for p in bundle.get("policy_values") or []])
    if bundle.get("margins"):
        m = bundle["margins"]
        lines += [f"## Margin profile: {m['profile']}", ""]
        lines += _md_table(["Key", "Value", "Default", "Origin", "Recomputed equal"], [(v["policy_key"], v["value"], v["default"], v["origin"], v.get("recomputed_equal"))
                                                                                    for v in m["values"]])
        if m.get("overrides"):
            lines += ["Overrides: " + "; ".join(f"{o['policy_key']} {_md(o['value'])}" for o in m["overrides"]) + ".", ""]
        if m.get("derived"):
            lines += ["Derived margins as the result stores them:", ""]
            lines += _md_table(["Key", "Stored", "Recomputed equal", "Recomputed"], [(r["key"], r["value"], r.get("recomputed_equal"), r.get("recomputed_value"))
                                                                                     for r in m["derived"]])
    lines += ["## Derived margins", ""]
    lines += _md_table(["Key", "Value", "Computation", "Origin"], [(d["key"], d["value"], d["computation"], d.get("origin")) for d in bundle.get("derived_margins") or []])
    x = bundle["cross_checks"]
    lines += ["## Cross-checks", "", f"Applies to {x['applies_to']}.", "", "### Validation reports", ""]
    for v in x["validation"]:
        head = f"{v['report']['path']}: {v.get('kind')}"
        if v.get("applies") and v.get("class") and "engine" in v["summary"]:
            eng, fb = v["summary"]["engine"], _map(v["summary"].get("fallback"))
            lines += [(f"{head}, class {v['class']} ({v['bounds_from']}; {_md(eng.get('setups'))} setups; the build's propeller inside the measured diameters "
                       f"{_md(v['build']['measured_diameters_in'])} in: {_md(v['build']['inside_measured_diameters'])}). {v.get('sign')}. For this build: "
                       f"{v['statistic_for_build']}."), ""]
            quantities = [q for q, s in eng.items() if isinstance(s, Mapping)]
            lines += _md_table(["Residual", "Engine n", "Engine median", "Engine p10", "Engine p90", "Fallback n", "Fallback median", "Fallback p10", "Fallback p90"],
                               [(q, eng[q].get("n"), eng[q].get("median"), eng[q].get("p10"), eng[q].get("p90"), _map(fb.get(q)).get("n"), _map(fb.get(q)).get("median"),
                                 _map(fb.get(q)).get("p10"), _map(fb.get(q)).get("p90")) for q in quantities])
        elif v.get("applies") and v.get("class") and "tables" in v["summary"]:
            s = v["summary"]
            lines += [(f"{head}, class {v['class']} ({v['bounds_from']}; {s.get('tables')} tables, {s.get('points')} points, measured "
                       f"{_md(v['build']['measured_diameters_in'])} in; the build's propeller inside the measured diameters: {_md(v['build']['inside_measured_diameters'])}). "
                       f"{v['sign']}. Fallback {_md(s.get('fallback'))}; coefficient path {_md(s.get('coefficient'))}. For this build: {v['statistic_for_build']}."), ""]
        elif v.get("applies") and v.get("class"):
            s = v["summary"]
            lines += [(f"{head}, class {v['class']} ({s.get('files')} files, {s.get('points')} points, measured {_md(s.get('diameter_in'))} in; the build's propeller inside the measured "
                       f"diameters: {_md(v['build']['inside_measured_diameters'])}). Fallback per point {_md(s.get('fallback_points'))}; coefficient path per point "
                       f"{_md(s.get('coefficient_points'))}. For this build: {v['statistic_for_build']}."), ""]
        else:
            lines += [f"{head}: does not apply ({v.get('reason')})." if not v.get("applies") else f"{head}: applies; findings {_md(v.get('findings'))}.", ""]
    lines += ["### eCalc", ""]
    for r in x["ecalc"]["results"]:
        if r.get("joined"):
            lines += [f"{r['file']['path']} joins: " + "; ".join(f"{k}: {why}" for k, why in r["how"].items()) + ".", ""]
            if r.get("calculator"):
                lines += _md_table(["eCalc result", "Value", "Unit"], [(row["label"] or row["key"], row["value"], row["unit"]) for row in r["calculator"]["results"]])
                lines += _md_table(["Build figure", "Value", "Unit"], [(row["figure"], row["value"], row["unit"]) for row in r["build"]])
                lines += [r["note"] + ".", ""]
        else:
            lines += [f"{r['file']['path']} does not join: " + "; ".join(f"{k}: {why}" for k, why in (r.get("reasons") or {}).items()) + ".", ""]
    if not x["ecalc"]["results"]:
        lines += ["No saved eCalc result was given.", ""]
    sim = x["simulator"]
    lines += ["### Simulator", ""]
    if not sim.get("given"):
        lines += ["No saved simulator report was given.", ""]
    elif sim.get("joined"):
        res = sim["results"]
        lines += [f"{sim['report']['path']} joins: {sim['how']}.", "",
                  (f"Run ok {_md(res.get('ok'))}; hover throttle seed {_md(res.get('hover_throttle_seed'))}, learned {_md(res.get('hover_throttle_learned'))} "
                   f"(within the {_md(res.get('hover_band_pct'))} % band: {_md(res.get('hover_within_band'))}); failsafe {_md(res.get('failsafe_mode'))} "
                   f"({_md(res.get('failsafe_trigger'))}); landed {_md(res.get('landed'))}."), ""]
        lines += _md_table(["Comparison", "Simulator", "Build", "Difference"], [(c["what"], c["simulator"]["value"], c["build"]["value"], c["difference"]["value"]) for c in sim["comparisons"]])
    else:
        lines += [f"{sim['report']['path']} does not join: {sim.get('reason')}.", ""]
    run = bundle.get("run") or {}
    lines += ["## Run and reproduction", "", (f"Run {_md(run.get('run_id'))}, engine {_md(run.get('engine_version'))}, policy hash {_md(run.get('policy_hash'))}, "
                                              f"catalogue hash {_md(run.get('catalogue_hash'))}, seed {_md(run.get('seed'))}."), ""]
    if (bundle.get("reproduce") or {}).get("command"):
        lines += ["```", bundle["reproduce"]["command"], "```", ""]
    lines += ["## Re-evaluation", ""]
    lines += (_md_table(["Path", "Names", "Value", "Compared with"], [(u["path"], u["name"], u["value"], u["compared_with"]) for u in bundle.get("not_reproduced") or []])
              if bundle.get("not_reproduced") else
              [("Every value the bundle checks equals the engine's re-evaluation on the same selection, catalogue and policy, and every stated formula gives the "
                "engine's value."), ""])
    lines += ["## Absent figures counted as zero", ""]
    lines += (_md_table(["Path", "Names", "Fields"], [(z["path"], z["name"], ", ".join(z["fields"])) for z in bundle.get("absent_as_zero") or []])
              if bundle.get("absent_as_zero") else ["None: no number the bundle carries counts a figure no record states as zero.", ""])
    lines += ["## Unexplained numbers", ""]
    lines += (_md_table(["Path", "Value"], [(u["path"], u["value"]) for u in bundle["unexplained"]]) if bundle["unexplained"]
              else ["None: every number names its source, its policy key or the computation that produced it.", ""])
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------------------------------------------- CLI
def command_line(profile: str | Path, catalogue: str | Path, policy: str | Path, out: str | Path, *, ecalc: str | Path | None = None,
                 reports: str | Path | None = None, sitl: str | Path | None = None, name: str | None = None) -> str:
    """The command that reproduces a bundle, with the paths as given."""
    args = ["python", "-m", "rotorforge_engine.outputs.evidence", "--profile", str(profile), "--catalogue", str(catalogue), "--policy", str(policy)]
    for flag, value in (("--ecalc", ecalc), ("--reports", reports), ("--sitl", sitl)):
        if value is not None:
            args += [flag, str(value)]
    args += ["--out", str(out)]
    if name:
        args += ["--name", name]
    return shlex.join(args)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the engine on a requirement profile and write `<out>/<name>.json` and `<out>/<name>.md`. Exit 0 when every number in the
    bundle names its source, policy key or computation, every checked value is reproduced and no number counts a figure no record
    states as zero; 1 when the bundle lists unexplained numbers, values not reproduced or figures counted as zero (it is written
    either way). Saved cross-check inputs that do not parse are listed in the bundle, never fatal; the profile and the policy must
    parse."""
    ap = argparse.ArgumentParser(prog="python -m rotorforge_engine.outputs.evidence",
                                 description="Evidence bundle per build (OUT-023): every number a build reports traced to its source, policy key or computation.")
    ap.add_argument("--profile", required=True, type=Path, help="requirement profile (catalog_data/profiles/*.json format: {name, requirement})")
    ap.add_argument("--catalogue", required=True, type=Path, help="catalogue directory (Catalogue.load_dir format)")
    ap.add_argument("--policy", required=True, type=Path, help="policy file (catalog_data/policy/default.json format)")
    ap.add_argument("--ecalc", type=Path, help="directory of saved eCalc results (rotorforge.ecalc_result/1 JSON files)")
    ap.add_argument("--reports", type=Path, help="directory of saved validation reports (validation_*.json)")
    ap.add_argument("--sitl", type=Path, help="saved simulator report (the SitlReport of rotorforge_sitl/harness/runner.py as JSON)")
    ap.add_argument("--out", required=True, type=Path, help="output directory")
    ap.add_argument("--name", help="file stem of the outputs (default: the profile's file stem)")
    args = ap.parse_args(list(argv) if argv is not None else None)

    profile = load_json_file(args.profile)
    req = RequirementSet.model_validate((profile.data or {}).get("requirement") or {})
    cat = Catalogue.load_dir(args.catalogue)
    policy_file = load_json_file(args.policy)
    policy = Policy.load(args.policy)
    result = Engine(cat, policy).build(req)
    ecalc = load_json_dir(args.ecalc) if args.ecalc else []
    reports = load_json_dir(args.reports, "validation_*.json") if args.reports else []
    sitl = load_json_file(args.sitl, strict=False) if args.sitl else None
    cmd = command_line(args.profile, args.catalogue, args.policy, args.out, ecalc=args.ecalc, reports=args.reports, sitl=args.sitl, name=args.name)
    bundle = evidence_bundle(result, cat, policy, req, profile=profile, catalogue_path=str(args.catalogue), policy_file=policy_file,
                             ecalc=ecalc, ecalc_dir=str(args.ecalc) if args.ecalc else None, reports=reports, reports_dir=str(args.reports) if args.reports else None,
                             sitl=sitl, command=cmd)
    name = args.name or args.profile.stem
    args.out.mkdir(parents=True, exist_ok=True)
    json_path, md_path = args.out / f"{name}.json", args.out / f"{name}.md"
    json_path.write_text(json.dumps(bundle, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(to_markdown(bundle), encoding="utf-8")
    print(bundle["summary"])
    print(f"wrote {json_path} and {md_path}")
    return 0 if not bundle["unexplained"] and not bundle["not_reproduced"] and not bundle["absent_as_zero"] else 1


if __name__ == "__main__":
    sys.exit(main())
