"""The engine against an independent calculator (PHY-004).

eCalc's xcopterCalc is calibrated independently of Rotorforge. Given identical inputs, the engine and the calculator should agree
on what a multirotor draws at hover and lifts at full throttle; how far they differ, by size class, is what this module measures.
Nothing is fitted and no value is adjusted: the engine runs on the calculator's inputs through the build's own rotor unit
(`assembly.build_rotor_unit`), not a copy of it.

Inputs per setup are a saved calculator result (`tests/fixtures/ecalc/*.json`, written by `rotorforge_scrape.gated.ecalc`): the
setup that was asked (propeller size, cells, weight, elevation, temperature) and what the calculator read back from its own
database into its input fields after the motor, propeller, cell and controller were chosen.

- Motor: the calculator's KV, no-load current Io, winding resistance Rm, mass and limit (maximum current or power, by the unit it
  shows). The engine's DC model takes Io as one figure; the voltage the calculator quotes it at is recorded, not used (that is the
  engine's model, and part of what is tested).
- Propeller: diameter, pitch and blades as asked. The build picks its path: a published thrust table of this motor for this
  propeller size within 6 % of the pack voltage (`match_table`), else coefficients calibrated from the motor's table at the same
  diameter, else published static coefficients of this propeller (ct0 and cp0), else the fallback (momentum theory with the policy's
  fallback figure of merit, `propeller.fallback_fm`: the value by diameter times the factor by diameter and pitch ratio, PHY-011).
  The path, its basis and its source are recorded per setup.
- Pack: the calculator's cell (capacity, resistance, nominal voltage; the chemistry its label names), cells in series and in
  parallel; the policy's open-circuit curve for that chemistry; the cold-pack resistance factor below the policy reference
  temperature, as in a build. The engine's landing reserve is the share the calculator's maximum discharge leaves in the pack.
- Controller: the calculator's controller resistance (`inERi`) as the ESC's series resistance, the way a build takes a sourced
  record's value; without it the policy's class table by the controller's current (PHY-012).
- Aircraft: the all-up weight the calculator prints, its rotor count, the accessory current as continuous load; air density from
  the field elevation and air temperature (ISA pressure at the elevation; the calculator's QNH is recorded).

Compared quantities; residual = (engine - calculator) / calculator, so positive means the engine predicts more:

| quantity | engine | calculator field |
|---|---|---|
| hover current | pack current at nominal voltage, all rotors and the continuous load | `outTotHoverI` (Current @ Hover) |
| hover power | pack power, ESC loss included | `outTotHoverPin` (P(in) @ Hover) |
| hover throttle | duty (V_motor + I R_esc) / V_pack, model and fallback paths (a table gives none) | `outHoverThrottle` (Throttle (linear)) |
| hover flight time | step discharge from full to the reserve | `outBHoverFlightTime` (Hover Flight Time) |
| maximum thrust | `performance.full_throttle` x rotors at the policy's voltage, at the loaded pack | `outTotThrustWeight` x `outTotAUW` |
| hover rpm (diagnostic) | rpm of the rotor state | `outHoverRpm` (Revolutions) |
| full-throttle current (diagnostic) | the full-throttle point's pack current, all rotors and the continuous load | `outTotI` (Current @ max) |
| full-throttle voltage (diagnostic) | the full-throttle point's loaded pack voltage | `outBVoltage` (battery Voltage) |
| full-throttle rpm (diagnostic) | the full-throttle point's rpm | `outMaxRpm` (Revolutions at maximum) |

The calculator prints no thrust figure; its maximum thrust is its thrust-to-weight ratio times its all-up weight, both as printed
(the ratio to two significant figures), and the derivation is stated with the value. A quantity one side does not give is listed
under `absent` with the reason, never counted as agreement.

Where the disagreement comes from (`diagnosis`, per setup): the shaft power at hover (the engine's rotor state against the
calculator's `outTotHoverPout`, P(out) @ Hover), the drive efficiency shaft / pack power on both sides, and the static thrust and
power coefficients each side implies at hover and at full throttle, T / (rho n^2 D^4) and P / (rho n^3 D^5), from its own rpm. The
calculator prints no air density; both sides use the engine's ISA density at the setup's elevation and temperature. The hover
power residual factors exactly as (1 + shaft residual) / (1 + drive efficiency residual) when the continuous load is zero.

Where the motor's own measured table carries the hover (`against_table`), the table is the referee: the calculator's figures and the
engine's fallback on the same inputs are each measured against it, including the table's rpm at the hover thrust.

Acceptance (`acceptance`): statements the saved data can falsify, each with a tolerance someone else published, never one read off
the data. The calculator's own stated accuracy (its page) bounds agreement where the engine runs on measured propeller
coefficients; the engine's own stated fallback uncertainty (policy `fallback_uncertainty`) bounds the fallback against a measured
table. Everything else is reported as found.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from statistics import median

import numpy as np

from .assembly import build_rotor_unit
from .catalog.ingest.base import part_hash
from .catalog.store import Catalogue
from .physics.atmosphere import G, air_density
from .physics.battery import V_NOM_PER_CELL, PackModel
from .physics.motor import esc_class_resistance
from .physics.performance import Aircraft, full_throttle, hover_state, simulate, twr_voltage
from .physics.rotor import RotorUnit
from .policy import Policy
from .schema.components import Motor, Propeller, ThrustTable
from .schema.provenance import FieldProvenance, Source

RESULT_FORMAT = "rotorforge.ecalc_result/1"
IN_TO_M = 0.0254

# The calculator's result fields this module reads (eCalc element ids, verified on the logged-in page on 2026-11-07).
CALCULATOR_FIELDS: dict[str, str] = {
    "hover_current_a": "outTotHoverI",
    "hover_power_w": "outTotHoverPin",
    "hover_throttle_pct": "outHoverThrottle",
    "hover_flight_time_min": "outBHoverFlightTime",
    "thrust_weight": "outTotThrustWeight",
    "all_up_weight_g": "outTotAUW",
    "hover_rpm": "outHoverRpm",
    "hover_shaft_w": "outTotHoverPout",
    "max_rpm": "outMaxRpm",
    "max_current_a": "outTotI",
    "max_voltage_v": "outBVoltage",
}

# Quantities with a residual; the first five are the comparison, the rest explain it (rpm at hover; the full-throttle point's pack
# current and loaded voltage behind the maximum thrust, PHY-012). The full-throttle rpm is in the diagnosis (`DIAGNOSED`), where it
# is compared only when the engine solves a loaded one.
QUANTITIES: tuple[str, ...] = ("hover_current", "hover_power", "hover_throttle", "flight_time", "max_thrust", "hover_rpm", "max_current", "max_voltage")
COMPARED: tuple[str, ...] = QUANTITIES[:5]
_ENGINE_KEY = {"hover_current": "hover_current_a", "hover_power": "hover_power_w", "hover_throttle": "hover_throttle_pct",
               "flight_time": "hover_flight_time_min", "max_thrust": "max_thrust_g", "hover_rpm": "hover_rpm", "max_current": "max_current_a",
               "max_voltage": "max_voltage_v"}

# Reporting bins by propeller diameter in inches: (label, lower bound inclusive, upper bound exclusive). Bins, not limits: the
# last is open.
SIZE_CLASSES: tuple[tuple[str, float, float], ...] = (
    ("3-4 in", 0.0, 4.5), ("5-6 in", 4.5, 6.5), ("7-9 in", 6.5, 9.5), ("10-14 in", 9.5, 14.5), ("15-20 in", 14.5, 20.5), ("21 in and up", 20.5, math.inf),
)

# The calculator's cell label names the chemistry: generic `LiPo ...` / `HV-LiPo ...` types, branded Li-ion cells by their code.
_LIION = re.compile(r"(?:INR|NCR|ICR|US)\d{5}|\b(?:18650|20700|21700)\b")


def size_class(diameter_in: float) -> str:
    """The reporting bin of a propeller diameter (SIZE_CLASSES)."""
    for label, lo, hi in SIZE_CLASSES:
        if lo <= diameter_in < hi:
            return label
    return SIZE_CLASSES[-1][0]


def chemistry_of(cell_label: str) -> str | None:
    """The engine chemistry the calculator's cell label names: `HV-LiPo ...` lihv, `LiPo ...` lipo, a branded 18650 / 21700 code
    liion, `LiFe` / `A123` life. None when the label names none (NiMH, custom): the pack cannot be modelled and the setup says so."""
    low = cell_label.strip().lower()
    if low.startswith("hv-lipo") or low.startswith("lihv"):
        return "lihv"
    if low.startswith("lipo"):
        return "lipo"
    if low.startswith("life") or low.startswith("a123"):
        return "life"
    if _LIION.search(cell_label):
        return "liion"
    return None


def thrust_coefficient(thrust_n: float, rpm: float, diameter_in: float, rho: float) -> float:
    """The static thrust coefficient T / (rho n^2 D^4), n in rev/s, D in metres (the engine's `PropModel.ct0` convention)."""
    n = rpm / 60.0
    return thrust_n / (rho * n**2 * (diameter_in * IN_TO_M) ** 4)


def power_coefficient(shaft_w: float, rpm: float, diameter_in: float, rho: float) -> float:
    """The static power coefficient P / (rho n^3 D^5), n in rev/s, D in metres (the engine's `PropModel.cp0` convention)."""
    n = rpm / 60.0
    return shaft_w / (rho * n**3 * (diameter_in * IN_TO_M) ** 5)


def _num(v: object) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else None
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:[.,]\d+)?", v)
        if m:
            return float(m.group(0).replace(",", "."))
    return None


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


@dataclass(frozen=True)
class CalculatorCase:
    """One setup as the engine sees it: the calculator's inputs in engine units (grams, inches, volts, ohms, metres, deg C)."""

    key: str
    rotors: int
    auw_g: float
    kv: float
    io_a: float | None
    io_at_v: float | None
    rm_ohm: float | None
    motor_mass_g: float | None
    motor_brand: str
    motor_mpn: str
    prop_type: str
    prop_diameter_in: float
    prop_pitch_in: float
    prop_blades: int
    cell_label: str
    chemistry: str | None
    cells_s: int
    cells_p: int
    cell_capacity_mah: float
    cell_ir_ohm: float | None
    cell_v_nom: float | None
    max_discharge: float
    elevation_m: float
    temperature_c: float
    pressure_hpa: float | None
    accessory_current_a: float
    max_current_a: float | None = None
    max_power_w: float | None = None
    esc_type: str | None = None
    esc_cont_current_a: float | None = None
    esc_ri_ohm: float | None = None

    @property
    def size_class(self) -> str:
        return size_class(self.prop_diameter_in)


def case_from_result(setup: Mapping, result: Mapping) -> CalculatorCase:
    """A saved calculator result -> the engine's inputs. Assumes the `RESULT_FORMAT` layout: `inputs` holds the values the
    calculator showed in its input fields when it calculated (motor, propeller, battery, esc, accessories, general), `results` the
    printed outputs by element id. The all-up weight is the calculator's printed one; a field the calculator left blank stays None.
    Raises ValueError when the motor KV, the propeller size, the cell count or capacity, or the all-up weight is missing."""
    inp = result.get("inputs") or {}
    mot, prop, bat, gen, acc, esc = (inp.get(k) or {} for k in ("motor", "propeller", "battery", "general", "accessories", "esc"))
    res = result.get("results") or {}

    def first(*vals: object) -> float | None:
        """The first value that reads as a number: the calculator's read-back before the setup as asked."""
        return next((x for x in (_num(v) for v in vals) if x is not None), None)

    need = {"motor KV": first(mot.get("kv")), "propeller diameter": first(prop.get("diameter_in"), setup.get("prop_diameter_in")),
            "propeller pitch": first(prop.get("pitch_in"), setup.get("prop_pitch_in")), "cells in series": first(bat.get("cells_s"), setup.get("cells_s")),
            "cell capacity": first(bat.get("cell_capacity_mah")), "all-up weight": first((res.get(CALCULATOR_FIELDS["all_up_weight_g"]) or {}).get("number")),
            "maximum discharge": first(bat.get("max_discharge"), setup.get("max_discharge")), "field elevation": first(gen.get("elevation_m"), setup.get("elevation_m")),
            "air temperature": first(gen.get("temperature_c"), setup.get("temperature_c"))}
    missing = [n for n, v in need.items() if v is None]
    if missing:
        raise ValueError(f"{setup.get('key')}: the calculator result lacks {', '.join(missing)}")
    got = {n: float(v) for n, v in need.items() if v is not None}
    label = str(bat.get("cell") or setup.get("battery_cell") or "")
    return CalculatorCase(
        key=str(setup.get("key")), rotors=int(first(gen.get("rotors"), setup.get("rotors")) or 4), auw_g=got["all-up weight"],
        kv=got["motor KV"], io_a=_num(mot.get("io_a")), io_at_v=_num(mot.get("io_at_v")), rm_ohm=_num(mot.get("rm_ohm")), motor_mass_g=_num(mot.get("mass_g")),
        motor_brand=str(setup.get("motor_brand") or setup.get("motor_manufacturer") or ""), motor_mpn=str(setup.get("motor_mpn") or setup.get("motor_type") or ""),
        prop_type=str(prop.get("type") or setup.get("prop_type") or ""), prop_diameter_in=got["propeller diameter"], prop_pitch_in=got["propeller pitch"],
        prop_blades=int(first(prop.get("blades"), setup.get("prop_blades")) or 2), cell_label=label, chemistry=chemistry_of(label),
        cells_s=int(got["cells in series"]), cells_p=int(first(bat.get("cells_p"), setup.get("cells_p")) or 1), cell_capacity_mah=got["cell capacity"],
        cell_ir_ohm=_num(bat.get("ir_ohm")), cell_v_nom=_num(bat.get("v_cell")), max_discharge=got["maximum discharge"],
        elevation_m=got["field elevation"], temperature_c=got["air temperature"],
        pressure_hpa=_num(gen.get("pressure_hpa")), accessory_current_a=_num(acc.get("current_a")) or 0.0,
        max_current_a=_num(mot.get("max_current_a")), max_power_w=_num(mot.get("max_power_w")),
        esc_type=str(esc.get("type") or setup.get("esc_type") or "") or None, esc_cont_current_a=_num(esc.get("cont_current_a")), esc_ri_ohm=_num(esc.get("ri_ohm")),
    )


@dataclass(frozen=True)
class PublishedMotor:
    """A motor's own published thrust tables (the manufacturer's sheet or page), for the engine's table path. `source` names the
    document, how it was read and when; `source_record` and `table_provenance` are the same facts as the catalogue holds them, so
    the build states the uncertainty it states for that publisher and derivation. Matches a setup whose motor has the same brand
    and either the same MPN (letters and digits compared, case ignored) or one of `aliases`, the calculator's names for this motor
    that a `calc_match` key join found (eCalc's "U8II Pro-100" is T-Motor's "U8II Pro KV100"); and, when both state one, a KV
    within 1 rpm/V (the rounding of an integer figure, calc_match's rule)."""

    brand: str
    mpn: str
    kv: float | None
    tables: tuple[ThrustTable, ...]
    source: str
    aliases: tuple[str, ...] = ()
    source_record: Source | None = None
    table_provenance: FieldProvenance | None = None

    def matches(self, case: CalculatorCase) -> bool:
        if _norm(self.brand) != _norm(case.motor_brand):
            return False
        if _norm(self.mpn) != _norm(case.motor_mpn) and _norm(case.motor_mpn) not in {_norm(a) for a in self.aliases}:
            return False
        return self.kv is None or abs(self.kv - case.kv) <= 1.0


@dataclass(frozen=True)
class PublishedPropeller:
    """Published static coefficients of one propeller (a wind-tunnel database or the maker's data). `calculator_type` is the
    calculator's propeller type the record is the same product line as, stated by whoever builds the record (with the reason in
    `source`). Matches a setup with that type, the same diameter and pitch within 0.05 in (the printed size), and the same blade
    count when the publisher states one; `blades` None means the publisher states none and the match says so."""

    calculator_type: str
    brand: str
    series: str | None
    diameter_in: float
    pitch_in: float
    blades: int | None
    ct0: float
    cp0: float
    source: str

    def matches(self, case: CalculatorCase) -> bool:
        if _norm(self.calculator_type) != _norm(case.prop_type):
            return False
        if abs(self.diameter_in - case.prop_diameter_in) > 0.05 or abs(self.pitch_in - case.prop_pitch_in) > 0.05:
            return False
        return self.blades is None or self.blades == case.prop_blades


def _pack(case: CalculatorCase, policy: Policy, notes: list[str]) -> PackModel | None:
    if case.chemistry is None:
        notes.append(f"cell '{case.cell_label}' names no chemistry the engine models: no pack, no hover current or flight time")
        return None
    if case.cell_ir_ohm is None:
        notes.append("the calculator shows no cell resistance: the engine's pack sag is not modelled for this setup")
    if case.cell_v_nom is None:
        notes.append(f"the calculator shows no cell voltage: the engine's nominal {V_NOM_PER_CELL[case.chemistry]:g} V per {case.chemistry} cell, as in a build")
    ir_mohm = (case.cell_ir_ohm or 0.0) * 1000.0
    cold = max(0.0, policy.ir_reference_c - case.temperature_c)
    if cold > 0 and ir_mohm > 0:
        factor = 1.0 + policy.ir_temp_coeff_per_c * cold
        ir_mohm *= factor
        notes.append(f"pack internal resistance x{factor:.2f} for {case.temperature_c:g} C ambient (policy ir_temp_coeff_per_c), as in a build")
    return PackModel(case.chemistry, case.cells_s, case.cell_capacity_mah * case.cells_p, policy.ocv_per_cell[case.chemistry],
                     ir_mohm_per_cell=ir_mohm / case.cells_p, v_nom_per_cell=case.cell_v_nom)


def esc_of(case: CalculatorCase, policy: Policy) -> tuple[float, str]:
    """The ESC's series resistance for this setup and where it came from (PHY-012): the calculator's own controller resistance
    (`inERi`, the identical input, as a build takes a sourced record's value); else the policy's class table by the controller's
    continuous current (`esc_class_resistance`, as a build does for a record without one); else 0 with a note."""
    if case.esc_ri_ohm is not None:
        return case.esc_ri_ohm, f"ESC resistance {case.esc_ri_ohm:g} ohm: the calculator's controller '{case.esc_type or 'custom'}' (inERi)"
    hit = esc_class_resistance(policy.esc_resistance_by_class, case.esc_cont_current_a)
    if hit is not None:
        return hit[0], f"ESC resistance {hit[0]:g} ohm: eCalc's class 'max {hit[1]:g}A' for the {case.esc_cont_current_a:g} A controller (policy esc_resistance_by_class)"
    return 0.0, "the calculator result names no controller resistance or current: no ESC loss"


def _component_id(code: str, brand: str, mpn: str) -> str:
    """The catalogue's id form, RF-<CAT>-<hash8> from sha1(brand|mpn) as the identity reads them (`base.part_hash`,
    CandidateRecord.component_id)."""
    return f"RF-{code}-" + part_hash(brand, mpn)


def build_parts(case: CalculatorCase, motor: PublishedMotor | None = None, prop: PublishedPropeller | None = None) -> tuple[Catalogue, Motor, Propeller]:
    """The calculator's motor and propeller as catalogue records, for the build's own `assembly.build_rotor_unit`: the motor with the
    calculator's KV, Rm, Io (and the voltage it quotes Io at), limit and mass, and the published tables when they matched; the
    propeller with its size and blades, and the published coefficients when they matched. The catalogue holds the table's source
    so the build states the uncertainty it states for that publisher. The records serve this comparison only; their fields come
    from the calculator's read-back (licence private_use), so they never enter the catalogue."""
    cat = Catalogue()
    provenance: dict[str, FieldProvenance] = {}
    if motor is not None and motor.source_record is not None and motor.table_provenance is not None:
        cat.add_source(motor.source_record)
        provenance["thrust_tables"] = motor.table_provenance
    m = Motor(id=_component_id("MOT", case.motor_brand, case.motor_mpn), brand=case.motor_brand or "unknown", mpn=case.motor_mpn or "unknown",
              name=f"{case.motor_brand} {case.motor_mpn} (the calculator's constants)", kv=case.kv, rm_ohm=case.rm_ohm, io_a=case.io_a, io_at_v=case.io_at_v,
              max_current_a=case.max_current_a, max_power_w=case.max_power_w, mass_g=case.motor_mass_g,
              thrust_tables=list(motor.tables) if motor is not None else [], provenance=provenance)
    size = f"{case.prop_diameter_in:g}x{case.prop_pitch_in:g}x{case.prop_blades}"
    p = Propeller(id=_component_id("PRP", case.prop_type, size), brand=case.prop_type or "unknown", mpn=size,
                  name=f"{case.prop_type} {size}", diameter_in=case.prop_diameter_in, pitch_in=case.prop_pitch_in, blades=case.prop_blades,
                  ct0=prop.ct0 if prop is not None else None, cp0=prop.cp0 if prop is not None else None)
    return cat, m, p


def _path(ru: RotorUnit, prop: PublishedPropeller | None, motor: PublishedMotor | None) -> dict:
    if ru.table is not None:
        t = ru.table
        return {"path": "table", "basis": "published_table", "source": motor.source if motor else None,
                "detail": f"published thrust table {t.prop_name or ''} {t.prop_diameter_in:g}x{t.prop_pitch_in or 0:g} at {t.voltage_v:g} V".replace("  ", " ")}
    if ru.prop.ct0 and ru.prop.cp0 and ru.motor.has_dc_model:
        if ru.prop.source == "calibrated":
            return {"path": "model", "basis": "calibrated_from_table", "source": motor.source if motor else None,
                    "detail": f"coefficients calibrated from the motor's table: ct0 {ru.prop.ct0:.4f}, cp0 {ru.prop.cp0:.4f}"}
        return {"path": "model", "basis": "published_coefficients", "source": prop.source if prop else None,
                "detail": f"published coefficients ct0 {ru.prop.ct0:.4f}, cp0 {ru.prop.cp0:.4f}"}
    how = ru.prop.fm_fallback_from or f"at {ru.prop.diameter_in:g} in"
    return {"path": "fallback", "basis": "policy", "source": "policy",
            "detail": f"momentum theory with figure of merit {ru.prop.fm_fallback:.3f} ({how}); rpm from a typical ct0"}


def table_rpm_at(table: ThrustTable, thrust_n: float, rho: float, rho0: float) -> float | None:
    """The table's measured rpm at this thrust and density: the rpm the table shows at the thrust that rpm gives at the table's
    density, T rho0 / rho (constant coefficients: the same rpm moves air in proportion to the density), linear between points.
    None when the table prints no rpm or the thrust lies outside its points."""
    pts = sorted((p.thrust_g / 1000.0 * G, p.rpm) for p in table.points if p.rpm)
    t_eq = thrust_n * rho0 / rho
    for (t0, r0), (t1, r1) in zip(pts, pts[1:]):
        if t0 <= t_eq <= t1:
            return r0 + (t_eq - t0) / (t1 - t0) * (r1 - r0) if t1 > t0 else r0
    return None


def engine_prediction(case: CalculatorCase, policy: Policy, motor: PublishedMotor | None = None, prop: PublishedPropeller | None = None) -> dict:
    """The engine's hover current, hover power, hover throttle, hover flight time, maximum thrust and hover rpm for one setup, with
    the path it took, from the build's rotor unit (`assembly.build_rotor_unit` on `build_parts`). `motor` (the motor's published
    tables) and `prop` (published coefficients) are optional: without them the engine takes the fallback. Also the hover shaft power,
    drive efficiency, implied coefficients, full-throttle rpm and the stated one-sigma uncertainty of the hover power, for the
    diagnosis. Assumes level hover at the printed all-up weight, no cargo leg and no wind. A value the path does not give (duty and
    rpm on the table path, maximum thrust without a table, a published maximum or coefficients) is None with a note."""
    notes: list[str] = []
    rho = air_density(case.elevation_m, case.temperature_c)
    pack = _pack(case, policy, notes)
    v_pack = pack.v_nom if pack is not None else case.cells_s * (case.cell_v_nom or 0.0)
    cat, m, p = build_parts(case, motor, prop)
    esc_r, esc_note = esc_of(case, policy)
    ru, _unc, rnotes = build_rotor_unit(cat, m, p, v_pack, policy, rho, esc_r, esc_note)
    notes += [n for n in rnotes if n not in notes]
    notes.append(esc_note)
    path = _path(ru, prop, motor)
    t_per = case.auw_g / 1000.0 * G / case.rotors
    out: dict = {"path": path["path"], "path_basis": path["basis"], "path_detail": path["detail"], "path_source": path["source"], "rho_kg_m3": round(rho, 5),
                 "v_pack_v": round(v_pack, 3), "esc_r_ohm": ru.motor.esc_r_ohm, "hover_current_a": None, "hover_power_w": None, "hover_throttle_pct": None,
                 "hover_flight_time_min": None, "max_thrust_g": None, "max_thrust_source": None, "max_current_a": None, "max_voltage_v": None, "hover_rpm": None,
                 "hover_shaft_w": None, "drive_efficiency": None, "hover_ct": None, "hover_cp": None, "max_rpm": None, "max_rpm_source": None,
                 "hover_uncertainty": None, "notes": notes}
    if case.io_a is not None and case.io_at_v is not None:
        notes.append(f"the calculator quotes Io {case.io_a:g} A at {case.io_at_v:g} V; the engine's DC model takes Io as one figure")
    if ru.table is not None:
        out["table_rpm_at_hover"] = table_rpm_at(ru.table, t_per, rho, ru.rho0)
    if pack is None:
        st = ru.state_for_thrust(t_per, rho, v_pack) if v_pack > 0 else None
        if st is not None:
            out["hover_rpm"] = round(st.rpm, 1) if st.rpm else None
        return out
    ac = Aircraft(rotors=case.rotors, rotor=ru, pack=pack, empty_mass_g=case.auw_g, avionics_w=case.accessory_current_a * pack.v_nom)
    hs = hover_state(ac, rho)
    out["hover_power_w"] = round(hs.pack_w, 3)
    out["hover_current_a"] = round(hs.pack_current_a, 4)
    out["hover_throttle_pct"] = round(hs.duty * 100.0, 3) if hs.duty is not None else None
    out["hover_rpm"] = round(hs.rpm, 1) if hs.rpm else None
    out["hover_uncertainty"] = hs.uncertainty
    notes += [n for n in hs.notes if n not in notes]
    st = ru.state_for_thrust(t_per, rho, pack.v_nom)  # the rotor state hover_state took: its shaft power for the diagnosis
    if st.shaft_w and st.rpm:
        out["hover_shaft_w"] = round(st.shaft_w * case.rotors, 3)
        drive_w = hs.pack_w - ac.continuous_w
        out["drive_efficiency"] = round(st.shaft_w * case.rotors / drive_w, 5) if drive_w > 0 else None
        out["hover_ct"] = round(thrust_coefficient(t_per, st.rpm, case.prop_diameter_in, rho), 5)
        out["hover_cp"] = round(power_coefficient(st.shaft_w, st.rpm, case.prop_diameter_in, rho), 5)
    reserve_pct = (1.0 - case.max_discharge) * 100.0
    mission = simulate(ac, policy, case.elevation_m, case.temperature_c, cruise_speed_ms=0.0, wind_ms=0.0, one_way=True, reserve_pct=reserve_pct)
    out["hover_flight_time_min"] = round(mission.hover_min, 4) if math.isfinite(mission.hover_min) else None
    out["reserve_pct"] = round(reserve_pct, 3)
    ft = full_throttle(ac, rho, twr_voltage(ac, policy))  # the build's one full-throttle point (PHY-012)
    if ft.source != "none" and ft.thrust_per_rotor_n > 0:
        out["max_thrust_g"] = round(ft.thrust_per_rotor_n * case.rotors / G * 1000.0, 2)
        out["max_thrust_source"] = ft.source
        out["max_current_a"] = round(ft.pack_current_a, 3) if ft.pack_current_a is not None else None
        out["max_voltage_v"] = round(ft.v_loaded, 3)
        notes += [n for n in ft.notes if n not in notes]
    else:
        notes.append("no maximum thrust: the engine has no table, no published maximum and no coefficients for this rotor (in a build such a part fails its thrust check)")
    # the full-throttle point's rpm at the loaded pack, labelled by where it came from (RotorFullThrottle): the model's loaded solution,
    # the measured figure's own rpm (a table's top point, a published maximum) or where the propeller's thrust coefficient gives its
    # thrust, both at the bench's density only, or an estimate (a matched table's measured coefficient, the upper estimate of a figure
    # that is a bound here, the motor's no-load speed)
    out["max_rpm"], out["max_rpm_source"] = round(ft.rpm or 0.0, 1), ft.rpm_source
    return out


def calculator_values(result: Mapping) -> dict:
    """The calculator's printed figures for the compared quantities, and its maximum thrust as thrust-to-weight x all-up weight (the
    product of two printed numbers, the derivation stated); also its hover shaft power and full-throttle rpm for the diagnosis. A
    field the page left as '-' or empty is None."""
    res = result.get("results") or {}

    def num(field_name: str) -> float | None:
        return _num((res.get(CALCULATOR_FIELDS[field_name]) or {}).get("number"))

    tw, auw = num("thrust_weight"), num("all_up_weight_g")
    max_g = round(tw * auw, 2) if tw is not None and auw is not None else None
    printed = str((res.get(CALCULATOR_FIELDS["thrust_weight"]) or {}).get("value") or "")
    decimals = len(printed.split(".", 1)[1]) if "." in printed else 0
    return {"hover_current_a": num("hover_current_a"), "hover_power_w": num("hover_power_w"), "hover_throttle_pct": num("hover_throttle_pct"),
            "hover_flight_time_min": num("hover_flight_time_min"), "hover_rpm": num("hover_rpm"), "max_current_a": num("max_current_a"),
            "max_voltage_v": num("max_voltage_v"), "max_thrust_g": max_g,
            "max_thrust_derivation": f"{CALCULATOR_FIELDS['thrust_weight']} x {CALCULATOR_FIELDS['all_up_weight_g']} as printed" if max_g is not None else None,
            # the ratio's printing step: half of its last digit over the ratio, the relative uncertainty the product carries from rounding alone
            "max_thrust_print_rel": round(0.5 * 10.0 ** -decimals / tw, 5) if max_g is not None and tw else None,
            "hover_shaft_w": num("hover_shaft_w"), "max_rpm": num("max_rpm")}


def _rel(e: float | None, c: float | None) -> float | None:
    return round((e - c) / c, 5) if e is not None and c else None


def _residuals(eng: Mapping, calc: Mapping) -> tuple[dict[str, float], dict[str, str]]:
    res: dict[str, float] = {}
    absent: dict[str, str] = {}
    for q in QUANTITIES:
        k = _ENGINE_KEY[q]
        e, c = eng.get(k), calc.get(k)
        if e is None and c is None:
            absent[q] = "neither side gives it"
        elif e is None:
            absent[q] = f"the engine gives none on the {eng.get('path')} path"
        elif c is None or c == 0:
            absent[q] = "the calculator printed none"
        else:
            res[q] = round((e - c) / c, 5)
    return res, absent


def diagnosis(case: CalculatorCase, eng: Mapping, calc: Mapping) -> dict:
    """Where one setup's disagreement comes from. Calculator side, from its printed figures: shaft power at hover (P(out) @ Hover),
    drive efficiency P(out) / P(in) at hover, the thrust coefficient its hover rpm implies at the printed all-up weight, the power
    coefficient its hover rpm and shaft power imply, and the thrust coefficient its full-throttle rpm implies at its maximum thrust
    (thrust-to-weight x weight, so it carries the ratio's printing step, `max_thrust_print_rel`). Engine side, the same from its
    rotor state. Residuals (engine - calculator) / calculator of shaft power, drive efficiency, hover thrust coefficient and
    full-throttle rpm (only where the engine solves a loaded full-throttle rpm, rpm source 'model', the coefficient model's own point:
    elsewhere its figure is a measured figure's rpm, the propeller's rpm at a measured thrust or an estimate, not the engine's own
    solution). Both sides use the engine's ISA density at the setup's elevation and temperature (the calculator prints none).
    A figure one side does not give stays None."""
    rho = air_density(case.elevation_m, case.temperature_c)  # the engine's own density for the setup, unrounded
    d = case.prop_diameter_in
    t_per = case.auw_g / 1000.0 * G / case.rotors
    c_rpm, c_shaft, c_pin, c_max_rpm, c_max_g = calc.get("hover_rpm"), calc.get("hover_shaft_w"), calc.get("hover_power_w"), calc.get("max_rpm"), calc.get("max_thrust_g")
    c = {"hover_shaft_w": c_shaft, "drive_efficiency": round(c_shaft / c_pin, 5) if c_shaft and c_pin else None,
         "hover_ct": round(thrust_coefficient(t_per, c_rpm, d, rho), 5) if c_rpm else None,
         "hover_cp": round(power_coefficient(c_shaft / case.rotors, c_rpm, d, rho), 5) if c_rpm and c_shaft else None,
         "max_rpm": c_max_rpm, "max_ct": round(thrust_coefficient(c_max_g / 1000.0 * G / case.rotors, c_max_rpm, d, rho), 5) if c_max_rpm and c_max_g else None,
         "max_ct_print_rel": calc.get("max_thrust_print_rel") if c_max_rpm and c_max_g else None}
    e = {k: eng.get(k) for k in ("hover_shaft_w", "drive_efficiency", "hover_ct", "hover_cp", "max_rpm", "max_rpm_source")}
    return {"rho_kg_m3": round(rho, 5), "calculator": c, "engine": e,
            "residuals": {k: v for k, v in (("shaft_power", _rel(e["hover_shaft_w"], c["hover_shaft_w"])), ("drive_efficiency", _rel(e["drive_efficiency"], c["drive_efficiency"])),
                                            ("hover_ct", _rel(e["hover_ct"], c["hover_ct"])),
                                            # a loaded full-throttle rpm only where the engine solves one (the DC model on the propeller's torque curve)
                                            ("max_rpm", _rel(e["max_rpm"], c["max_rpm"]) if e.get("max_rpm_source") == "model" else None)) if v is not None}}


def _against_table(table: Mapping, fallback: Mapping, calc: Mapping) -> dict:
    """On the table path the hover comes from the manufacturer's measured table: how far the calculator and the engine's fallback each
    are from it, (model - table) / table, for hover power, hover current and, where the table prints rpm, hover rpm (the table's
    rpm at the hover thrust, `table_rpm_at`)."""
    out: dict = {"source": table.get("path_source"), "table": table.get("path_detail")}
    for q, k, t in (("hover_power", "hover_power_w", table.get("hover_power_w")), ("hover_current", "hover_current_a", table.get("hover_current_a")),
                    ("hover_rpm", "hover_rpm", table.get("table_rpm_at_hover"))):
        if not t:
            continue
        out[q] = {"table": round(t, 3), "calculator": _rel(calc.get(k), t), "fallback": _rel(fallback.get(k), t)}
    return out


def _stats(xs: Sequence[float], accuracy: float | None = None) -> dict:
    if not xs:
        return {"n": 0}
    out = {"n": len(xs), "median": round(median(xs), 4), "median_abs": round(median(abs(x) for x in xs), 4), "mean": round(float(np.mean(xs)), 4),
           "min": round(min(xs), 4), "max": round(max(xs), 4), "p10": round(float(np.percentile(xs, 10)), 4), "p90": round(float(np.percentile(xs, 90)), 4),
           "max_abs": round(max(abs(x) for x in xs), 4)}
    if accuracy is not None:
        out["within_accuracy"] = sum(abs(x) <= accuracy + 1e-12 for x in xs)
    return out


def summarise_residuals(rows: Sequence[Mapping], which: str = "engine", accuracy: float | None = None) -> dict:
    """Statistics of each quantity's residuals by size class, by path and overall, for the engine's own path (`which='engine'`) or
    for the fallback path on every setup (`which='fallback'`). With `accuracy` (the calculator's own stated accuracy, a fraction),
    each block also counts the residuals within it (`within_accuracy`)."""
    out: dict = {"overall": {}, "by_size_class": {}, "by_path": {}}
    for q in QUANTITIES:
        vals = [r[which]["residuals"][q] for r in rows if q in r[which]["residuals"]]
        out["overall"][q] = _stats(vals, accuracy)
    for label, _lo, _hi in SIZE_CLASSES:
        sub = [r for r in rows if r["size_class"] == label]
        if sub:
            out["by_size_class"][label] = {"setups": len(sub), **{q: _stats([r[which]["residuals"][q] for r in sub if q in r[which]["residuals"]], accuracy) for q in QUANTITIES}}
    for path in ("table", "model", "fallback"):
        sub = [r for r in rows if r[which]["path"] == path]
        if sub:
            out["by_path"][path] = {"setups": len(sub), **{q: _stats([r[which]["residuals"][q] for r in sub if q in r[which]["residuals"]], accuracy) for q in QUANTITIES}}
    return out


DIAGNOSED: tuple[str, ...] = ("shaft_power", "drive_efficiency", "hover_ct", "max_rpm")


def summarise_diagnosis(rows: Sequence[Mapping], which: str = "engine") -> dict:
    """Statistics of the diagnosis residuals (shaft power, drive efficiency, hover thrust coefficient, full-throttle rpm) by size class
    and overall, for the engine's own path or the fallback on every setup; and the calculator's implied hover thrust coefficient by
    size class (its values, not residuals)."""
    def block(sub: Sequence[Mapping]) -> dict:
        return {"setups": len(sub), **{q: _stats([r[which]["diagnosis"]["residuals"][q] for r in sub if q in r[which]["diagnosis"]["residuals"]]) for q in DIAGNOSED},
                "calculator_hover_ct": _stats([r[which]["diagnosis"]["calculator"]["hover_ct"] for r in sub if r[which]["diagnosis"]["calculator"]["hover_ct"] is not None])}
    out: dict = {"overall": block(rows), "by_size_class": {}}
    for label, _lo, _hi in SIZE_CLASSES:
        sub = [r for r in rows if r["size_class"] == label]
        if sub:
            out["by_size_class"][label] = block(sub)
    return out


def worst_cases(rows: Sequence[Mapping], which: str = "engine", n: int = 5) -> dict[str, list[dict]]:
    """The `n` largest residual magnitudes of each compared quantity, with both values."""
    out: dict[str, list[dict]] = {}
    key = {q: _ENGINE_KEY[q] for q in QUANTITIES}
    for q in QUANTITIES:
        have = [r for r in rows if q in r[which]["residuals"]]
        have.sort(key=lambda r: -abs(r[which]["residuals"][q]))
        out[q] = [{"setup": r["setup"], "size_class": r["size_class"], "path": r[which]["path"], "residual": r[which]["residuals"][q],
                   "engine": r[which]["prediction"][key[q]], "calculator": r["calculator"][key[q]]} for r in have[:n]]
    return out


def acceptance(rows: Sequence[Mapping], accuracy: float | None, fallback_uncertainty: float, accuracy_source: str | None = None) -> dict:
    """PHY-004's acceptance: statements the saved data can falsify, each bounded by a tolerance someone else published.

    - `measured_propeller`: where the engine runs on a propeller's published coefficients (model path, basis
      published_coefficients), its drive efficiency at hover (the shaft power over the power drawn at the pack: the motor, the ESC
      as a series resistance and the pack) lies within the calculator's stated accuracy of the calculator's. The two sides read the
      propeller from different measurements (the engine its published coefficients, the calculator its own propeller data), so the
      hover current and power, which carry the propeller's shaft power, test the propeller data as much as the engine: what the
      calculator's figures test on this path is the drive. Tolerance: the calculator's own accuracy statement (`accuracy`, from its
      page).
    - `measured_table`: where the motor's own measured table carries the hover (table path), the engine's fallback on the same
      inputs lies within the engine's stated fallback uncertainty (policy `fallback_uncertainty`, one sigma, "attached to any
      fallback figure") of the table's hover power, hover current and hover rpm.

    And two findings the same rows give, reported, not criteria on the engine: `measured_propeller_hover`, whether on the measured
    propeller's rows the engine's hover current, hover power and hover shaft power lie within the calculator's stated accuracy of the
    calculator's (the two sides' propeller data); and `calculator_against_table`, whether the calculator's own figures lie within its
    stated accuracy of the measured table. `holds` is None when no setup took the path (or no accuracy was stated), so an empty check
    never reads as a pass."""
    prop_rows = [r for r in rows if r["engine"]["path"] == "model" and r["engine"]["prediction"].get("path_basis") == "published_coefficients"]
    table_rows = [r for r in rows if "against_table" in r]

    def judged(residual: float | None, tol: float) -> dict:
        return {"residual": residual, "within": residual is not None and abs(residual) <= tol + 1e-12}

    def diagnosed(r: Mapping, q: str) -> float | None:
        return ((r["engine"].get("diagnosis") or {}).get("residuals") or {}).get(q)

    out: dict = {}
    if accuracy is not None:
        checks = [{"setup": r["setup"], "drive_efficiency": judged(diagnosed(r, "drive_efficiency"), accuracy)} for r in prop_rows]
        out["measured_propeller"] = {"statement": ("on published propeller coefficients the engine's drive efficiency at hover (shaft power over the power drawn at the "
                                                   "pack) lies within the calculator's stated accuracy of the calculator's"),
                                     "tolerance": accuracy, "tolerance_source": accuracy_source, "rows": checks,
                                     "holds": all(c["drive_efficiency"]["within"] for c in checks) if checks else None}
        hover = [{"setup": r["setup"], **{q: judged(r["engine"]["residuals"].get(q), accuracy) for q in ("hover_current", "hover_power")},
                  "hover_shaft_power": judged(diagnosed(r, "shaft_power"), accuracy)} for r in prop_rows]
        out["measured_propeller_hover"] = {"finding": ("whether on published propeller coefficients the engine's hover current, hover power and hover shaft power lie "
                                                       "within the calculator's stated accuracy of the calculator's: the two sides read the propeller from different "
                                                       "measurements, so this compares their propeller data, not the engine"),
                                           "tolerance": accuracy, "rows": hover}
    checks = [{"setup": r["setup"], **{q: judged(r["against_table"][q]["fallback"], fallback_uncertainty) for q in ("hover_power", "hover_current", "hover_rpm")
                                       if q in r["against_table"]}} for r in table_rows]
    out["measured_table"] = {"statement": "against the motor's measured table the engine's fallback lies within its stated fallback uncertainty for hover power, current and rpm",
                             "tolerance": fallback_uncertainty, "tolerance_source": "policy fallback_uncertainty (one sigma, attached to any fallback figure)", "rows": checks,
                             "holds": all(v["within"] for c in checks for k, v in c.items() if k != "setup") if checks else None}
    if accuracy is not None:
        found = [{"setup": r["setup"], **{q: judged(r["against_table"][q]["calculator"], accuracy) for q in ("hover_power", "hover_current", "hover_rpm") if q in r["against_table"]}}
                 for r in table_rows]
        out["calculator_against_table"] = {"finding": "whether the calculator's own figures lie within its stated accuracy of the motor's measured table", "tolerance": accuracy,
                                           "rows": found}
    return out


def calculator_residuals(setups: Iterable[Mapping], results: Iterable[Mapping], policy: Policy, motors: Iterable[PublishedMotor] = (),
                         propellers: Iterable[PublishedPropeller] = (), accuracy: float | None = None, accuracy_source: str | None = None) -> dict:
    """PHY-004: every setup through the engine with the calculator's inputs, residuals of hover current, hover power, hover throttle,
    hover flight time and maximum thrust (hover rpm as a diagnostic), statistics by size class and overall, the worst cases, where
    each disagreement comes from (`diagnosis`) and the acceptance statements (`acceptance`).

    `setups` and `results` are matched by `key`; a setup without a result, a result without a setup or a result the engine cannot
    read is listed under `unmatched` with the reason. Each row holds the engine's own path (`engine`: table, model or fallback, as
    in a build) and, when that is not already the fallback, the fallback on the same inputs (`fallback`), so the fallback is
    measured on every setup. `motors` and `propellers` are the published tables and coefficients the engine may use; which one a
    setup took is recorded with its source. `accuracy` is the calculator's own stated accuracy (a fraction, from its page) and
    `accuracy_source` where it was read: the statistics then count the residuals within it and the acceptance uses it."""
    motors, propellers = list(motors), list(propellers)
    by_key = {str(r.get("key") or (r.get("setup") or {}).get("key")): r for r in results}
    rows: list[dict] = []
    unmatched: list[dict] = []
    seen: set[str] = set()
    for s in setups:
        key = str(s.get("key"))
        seen.add(key)
        r = by_key.get(key)
        if r is None:
            unmatched.append({"setup": key, "reason": "no calculator result"})
            continue
        try:
            case = case_from_result(s, r)
        except ValueError as e:
            unmatched.append({"setup": key, "reason": str(e)})
            continue
        m = [pm for pm in motors if pm.matches(case)]
        p = [pp for pp in propellers if pp.matches(case)]
        motor = m[0] if len(m) == 1 else None
        prop = p[0] if len(p) == 1 else None
        calc = calculator_values(r)
        eng = engine_prediction(case, policy, motor, prop)
        e_res, e_abs = _residuals(eng, calc)
        row: dict = {"setup": key, "size_class": case.size_class, "prop": f"{case.prop_type} {case.prop_diameter_in:g}x{case.prop_pitch_in:g}x{case.prop_blades}",
                     "motor": f"{case.motor_brand} {case.motor_mpn}", "pack": f"{case.cells_s}S{case.cells_p}P {case.cell_label}", "auw_g": case.auw_g,
                     "elevation_m": case.elevation_m, "temperature_c": case.temperature_c, "calculator": calc,
                     "engine": {"path": eng["path"], "prediction": eng, "residuals": e_res, "absent": e_abs, "diagnosis": diagnosis(case, eng, calc)}}
        if len(m) > 1 or len(p) > 1:
            eng["notes"].append(f"ambiguous published data ({len(m)} motors, {len(p)} propellers match): none used")
        if prop is not None and prop.blades is None:
            eng["notes"].append(f"the coefficient source states no blade count: matched on {prop.brand} {prop.series or ''} {prop.diameter_in:g}x{prop.pitch_in:g}".replace("  ", " "))
        if eng["path"] == "fallback":
            row["fallback"] = row["engine"]
        else:
            fb = engine_prediction(case, policy)
            f_res, f_abs = _residuals(fb, calc)
            row["fallback"] = {"path": "fallback", "prediction": fb, "residuals": f_res, "absent": f_abs, "diagnosis": diagnosis(case, fb, calc)}
        if eng["path"] == "table":
            row["against_table"] = _against_table(eng, row["fallback"]["prediction"], calc)
        rows.append(row)
    for key in by_key:
        if key not in seen:
            unmatched.append({"setup": key, "reason": "a calculator result without its setup"})
    return {"setups": len(rows), "rows": rows, "unmatched": unmatched, "engine": summarise_residuals(rows, "engine", accuracy),
            "fallback": summarise_residuals(rows, "fallback", accuracy),
            "diagnosis": {"engine": summarise_diagnosis(rows, "engine"), "fallback": summarise_diagnosis(rows, "fallback")},
            "against_table": [{"setup": r["setup"], **r["against_table"]} for r in rows if "against_table" in r],
            "acceptance": acceptance(rows, accuracy, policy.fallback_uncertainty, accuracy_source),
            "worst": worst_cases(rows, "engine"), "worst_fallback": worst_cases(rows, "fallback"), "size_classes": [c[0] for c in SIZE_CLASSES],
            "policy": {"figure_of_merit_by_diameter": policy.figure_of_merit_by_diameter, "figure_of_merit_pitch_factor": policy.figure_of_merit_pitch_factor,
                       "electrical_efficiency_fallback": policy.electrical_efficiency_fallback, "twr_at_voltage": policy.twr_at_voltage,
                       "fallback_uncertainty": policy.fallback_uncertainty, "esc_resistance_by_class": policy.esc_resistance_by_class},
            "sign": "residual = (engine - calculator) / calculator"}
