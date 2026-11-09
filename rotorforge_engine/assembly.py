"""Turn a selection of catalogue parts into a physical aircraft the physics can evaluate.

Mass build-up, continuous power, drag area, rotor unit (with any matching thrust
table), pack model, geometry. Every estimated mass is labelled "policy" in the mass
table so the confidence model can widen it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .catalog.store import Catalogue
from .electrical import hardware_mass_g
from .geometry import CGItem, CGResult, Geometry, estimate_cg, geometry_for
from .physics import (
    Aircraft,
    MotorModel,
    PackModel,
    PropModel,
    RotorUnit,
    default_ir_mohm,
    drag_area_m2,
    match_table,
)
from .physics.propeller import calibrate_from_table, fallback_fm
from .physics.rotor import TABLE_RHO
from .policy import Policy
from .schema import (
    ESC,
    Battery,
    Category,
    ComponentBase,
    FibreKit,
    FlightController,
    Frame,
    MassItem,
    Motor,
    Powertrain,
    Propeller,
    RequirementSet,
    Stack,
)
from .schema.provenance import relative_uncertainty


@dataclass
class FrameSpec:
    """A frame the catalogue does not have: what to buy or make, with an estimated mass."""

    arms: int
    wheelbase_mm: float
    max_prop_in: float
    motor_mount_patterns: list[str]
    mass_g: float
    note: str

    @property
    def id(self) -> str:
        return "SPEC-FRAME"

    @property
    def name(self) -> str:
        return f"Frame spec: {self.arms} arms, {self.wheelbase_mm:.0f} mm wheelbase, {self.max_prop_in:g} in props"


@dataclass
class Selection:
    layout: str  # quad | hexa
    rotors: int
    motor: Motor | None
    prop: Propeller
    battery: Battery
    esc: ESC | None  # standalone ESC (per arm) or None when a stack carries the ESC
    fc: FlightController | None
    stack: Stack | None = None
    powertrain: Powertrain | None = None
    frame: Frame | None = None
    frame_spec: FrameSpec | None = None
    avionics: dict[str, ComponentBase] = field(default_factory=dict)  # role -> component (aircraft bucket)
    ground_kit: dict[str, ComponentBase] = field(default_factory=dict)
    fleet: dict[str, ComponentBase] = field(default_factory=dict)
    packs_parallel: int = 1

    @property
    def motor_spec(self) -> Motor:
        return self.powertrain.motor if self.powertrain else self.motor  # type: ignore[return-value]

    @property
    def esc_spec(self) -> ESC:
        if self.powertrain:
            return self.powertrain.esc
        if self.stack:
            return self.stack.esc
        return self.esc  # type: ignore[return-value]

    @property
    def fc_spec(self) -> FlightController:
        return self.stack.fc if self.stack else self.fc  # type: ignore[return-value]

    @property
    def esc_channels_total(self) -> int:
        if self.powertrain:
            return self.rotors
        if self.stack:
            return self.stack.esc.channels
        return self.esc.channels * self.esc_units if self.esc else 0

    @property
    def esc_units(self) -> int:
        if self.powertrain or self.stack or self.esc is None:
            return 0
        return int(np.ceil(self.rotors / max(self.esc.channels, 1)))


@dataclass
class Assembled:
    sel: Selection
    aircraft: Aircraft
    geometry: Geometry
    mass_table: list[MassItem]
    rotor_source: str
    motor_max_current_a: float
    notes: list[str]
    uncertainties: dict[str, float]  # input name -> relative 1-sigma
    cg: CGResult | None = None  # longitudinal CG from the policy placement rules (ENG-041)


# Rotor units are expensive to build (table matching, coefficient calibration) and identical for the same
# motor, propeller, voltage, density and fallback policy; the search asks for the same ones thousands of
# times (ENG-103). Keyed on object identity; every entry also holds references to its motor and propeller so
# their ids cannot be recycled by a later object while the entry lives, which keeps the key sound.
_ROTOR_CACHE: dict[tuple, tuple[RotorUnit, dict[str, float], list[str], object, object]] = {}
_ROTOR_CACHE_MAX = 50000


def _prov_unc(cat: Catalogue, comp: ComponentBase, field_name: str, policy: Policy) -> float:
    p = comp.provenance.get(field_name)
    if p is None:
        return policy.fallback_uncertainty
    src = cat.sources.get(p.source_id)
    if src is None:
        return policy.fallback_uncertainty
    return relative_uncertainty(src.publisher_class, p.derivation)


def build_rotor_unit(cat: Catalogue, motor: Motor, prop: Propeller, v_pack: float, policy: Policy, rho: float) -> tuple[RotorUnit, dict[str, float], list[str]]:
    """Rotor unit for this motor + prop at this voltage and density; cached per identical inputs (ENG-103)."""
    key = (id(motor), id(prop), round(v_pack, 3), round(rho, 5), policy.electrical_efficiency_fallback,
           policy.fallback_uncertainty, tuple(tuple(p) for p in policy.figure_of_merit_by_diameter),
           tuple(tuple(p) for p in policy.figure_of_merit_pitch_factor))
    hit = _ROTOR_CACHE.get(key)
    if hit is not None and hit[3] is motor and hit[4] is prop:
        ru, unc, notes, _, _ = hit
        return ru, dict(unc), list(notes)
    if len(_ROTOR_CACHE) >= _ROTOR_CACHE_MAX:
        _ROTOR_CACHE.clear()
    ru, unc, notes = _build_rotor_unit(cat, motor, prop, v_pack, policy, rho)
    _ROTOR_CACHE[key] = (ru, dict(unc), list(notes), motor, prop)
    return ru, unc, notes


def _build_rotor_unit(cat: Catalogue, motor: Motor, prop: Propeller, v_pack: float, policy: Policy, rho: float) -> tuple[RotorUnit, dict[str, float], list[str]]:
    notes: list[str] = []
    unc: dict[str, float] = {}
    mm = MotorModel(kv=motor.kv, rm_ohm=motor.rm_ohm, io_a=motor.io_a, max_current_a=motor.max_current_a,
                    max_power_w=motor.max_power_w, electrical_efficiency_fallback=policy.electrical_efficiency_fallback)
    fm = fallback_fm(policy, prop.diameter_in, prop.pitch_in)  # used only while the prop has no cp0 (PHY-011)
    pm = PropModel(prop.diameter_in, prop.pitch_in, prop.blades, ct0=prop.ct0, cp0=prop.cp0,
                   fm_fallback=fm.value, fm_fallback_from=fm.note)
    table = match_table(motor.thrust_tables, pm, v_pack)
    if table is None and motor.thrust_tables:
        # calibrate coefficients from any table on this motor with the same prop diameter, at the density the table was taken at
        # (the build's density then enters through the coefficient model, once)
        same_d = [t for t in motor.thrust_tables if abs(t.prop_diameter_in - prop.diameter_in) < 0.15 and t.prop_blades == prop.blades]
        if same_d and (pm.ct0 is None or pm.cp0 is None):
            ct0, cp0, _diag = calibrate_from_table(same_d[0], TABLE_RHO, motor.rm_ohm, motor.io_a, motor.kv, policy.electrical_efficiency_fallback)
            if ct0 and (pm.ct0 is None):
                pm.ct0 = ct0
            if cp0 and (pm.cp0 is None):
                pm.cp0 = cp0
            pm.source = "calibrated"
            notes.append(f"prop coefficients calibrated from the motor's {same_d[0].voltage_v} V table")
    # published maximum thrust: the largest table maximum at a matching diameter, else none
    pub_g, pub_v = None, None
    for t in motor.thrust_tables:
        if abs(t.prop_diameter_in - prop.diameter_in) < 0.15:
            m = max(p.thrust_g for p in t.points)
            if pub_g is None or m > pub_g:
                pub_g, pub_v = m, t.voltage_v
    if table is not None:
        unc["thrust"] = _prov_unc(cat, motor, "thrust_tables", policy)
        table_unc = unc["thrust"]
    else:
        table_unc = policy.fallback_uncertainty
        unc["thrust"] = _prov_unc(cat, motor, "thrust_tables", policy) if pub_g else policy.fallback_uncertainty
    ru = RotorUnit(mm, pm, published_max_thrust_g=pub_g, published_max_thrust_v=pub_v, table=table,
                   table_uncertainty=table_unc, model_uncertainty=0.10, fallback_uncertainty=policy.fallback_uncertainty)
    return ru, unc, notes


def motor_max_current(motor: Motor, prop: Propeller, v_pack: float) -> float | None:
    """Max current the motor draws on this prop at this voltage: table max if present, else nameplate."""
    best = None
    for t in motor.thrust_tables:
        if abs(t.prop_diameter_in - prop.diameter_in) < 0.15 and abs(t.voltage_v - v_pack) / v_pack < 0.08:
            cur = [p.current_a for p in t.points if p.current_a is not None]
            if cur:
                best = max(cur) if best is None else max(best, max(cur))
    if best is not None:
        return best
    return motor.max_current_a


def assemble(cat: Catalogue, sel: Selection, req: RequirementSet, policy: Policy, rho: float) -> Assembled:
    notes: list[str] = []
    unc: dict[str, float] = {}
    motor = sel.motor_spec
    prop = sel.prop
    bat = sel.battery
    n = sel.rotors

    # ---- geometry
    if sel.frame is not None:
        geo = geometry_for(prop.diameter_in, n, sel.frame.wheelbase_mm, policy.tip_clearance_fraction, policy.tip_clearance_min_mm)
        frame_mass = sel.frame.mass_g or 0.0
        frame_item = MassItem(item=f"frame {sel.frame.name}", mass_g=frame_mass, provenance="spec")
    else:
        geo = geometry_for(prop.diameter_in, n, None, policy.tip_clearance_fraction, policy.tip_clearance_min_mm)
        wb_m = geo.wheelbase_mm / 1000.0
        frame_mass = policy.frame_spec_mass_ref_g * (wb_m / policy.wheelbase_ref_m) ** policy.frame_spec_mass_exponent
        if n == 6:
            frame_mass *= policy.frame_spec_hexa_factor
        sel.frame_spec = FrameSpec(n, geo.wheelbase_mm, prop.diameter_in, motor.mount_patterns, frame_mass,
                                   "no off-the-shelf frame in the catalogue fits this geometry; mass estimated from policy")
        frame_item = MassItem(item=sel.frame_spec.name, mass_g=frame_mass, provenance="policy")
        unc["frame_mass"] = policy.fallback_uncertainty
        notes.append(sel.frame_spec.note)

    # ---- pack
    ir = bat.ir_mohm_per_cell if bat.ir_mohm_per_cell is not None else default_ir_mohm(bat.chemistry, bat.capacity_mah, policy.default_ir_mohm_per_cell[bat.chemistry])
    if bat.ir_mohm_per_cell is None:
        unc["pack_ir"] = policy.fallback_uncertainty
    cold = max(0.0, policy.ir_reference_c - req.temperature_c)
    if cold > 0:  # PHY-005: a cold pack sags more
        factor = 1.0 + policy.ir_temp_coeff_per_c * cold
        ir *= factor
        notes.append(f"pack internal resistance x{factor:.2f} for {req.temperature_c:g} C ambient (policy ir_temp_coeff_per_c {policy.ir_temp_coeff_per_c:g} per C below {policy.ir_reference_c:g} C)")
    pack = PackModel(bat.chemistry, bat.cells, bat.capacity_mah * sel.packs_parallel, policy.ocv_per_cell[bat.chemistry],
                     ir_mohm_per_cell=ir / sel.packs_parallel, c_rating_cont=bat.c_rating_cont,
                     v_nom_per_cell=bat.v_nom_per_cell, v_min_per_cell=bat.v_min_per_cell)
    unc["capacity"] = _prov_unc(cat, bat, "capacity_mah", policy)

    # ---- rotor
    ru, r_unc, r_notes = build_rotor_unit(cat, motor, prop, pack.v_nom, policy, rho)
    unc.update(r_unc)
    notes += r_notes

    # ---- masses
    mt: list[MassItem] = [frame_item]
    if sel.powertrain:
        mt.append(MassItem(item=f"{n} x powertrain {sel.powertrain.name}", mass_g=(sel.powertrain.mass_g or 0.0) * n, provenance="spec"))
        motors_g = (sel.powertrain.mass_g or 0.0) * n
        escs_g = 0.0
    else:
        motors_g = (motor.mass_g or 0.0) * n
        mt.append(MassItem(item=f"{n} x motor {motor.name}", mass_g=motors_g, provenance="spec"))
        if sel.stack:
            escs_g = sel.stack.mass_g or 0.0
            mt.append(MassItem(item=f"stack {sel.stack.name}", mass_g=escs_g, provenance="spec"))
        else:
            escs_g = (sel.esc.mass_g or 0.0) * sel.esc_units if sel.esc else 0.0
            mt.append(MassItem(item=f"{sel.esc_units} x ESC {sel.esc.name if sel.esc else ''}", mass_g=escs_g, provenance="spec"))
            if sel.fc:
                mt.append(MassItem(item=f"flight controller {sel.fc.name}", mass_g=sel.fc.mass_g or 0.0, provenance="spec"))
        mt.append(MassItem(item=f"{n} x propeller {prop.name}", mass_g=(prop.mass_g_each or prop.mass_g or 0.0) * n, provenance="spec"))
    if sel.powertrain and sel.powertrain.prop is None:  # integrated unit sold without a propeller: the catalogue prop is added (ENG-063)
        mt.append(MassItem(item=f"{n} x propeller {prop.name}", mass_g=(prop.mass_g_each or prop.mass_g or 0.0) * n, provenance="spec"))
    if sel.powertrain and sel.fc:
        mt.append(MassItem(item=f"flight controller {sel.fc.name}", mass_g=sel.fc.mass_g or 0.0, provenance="spec"))
    mt.append(MassItem(item=f"{sel.packs_parallel} x battery {bat.name}", mass_g=(bat.mass_g or 0.0) * sel.packs_parallel, provenance="spec"))

    avionics_w = policy.avionics_overhead_w
    compute_w = 0.0
    fibre_mass = 0.0
    fibre_g_per_m = 0.0
    for role, comp in sel.avionics.items():
        m = comp.mass_g or 0.0
        if isinstance(comp, FibreKit):
            fibre_g_per_m = comp.fibre_g_per_m or (comp.spool_mass_g / comp.length_m)
            fibre_mass = comp.length_m * fibre_g_per_m
            canister = max(0.0, comp.spool_mass_g - fibre_mass) + (comp.airborne_unit_mass_g or 0.0)
            mt.append(MassItem(item=f"fibre spool canister + airborne unit ({comp.name})", mass_g=canister, provenance="spec"))
            avionics_w += comp.airborne_power_w or 0.0
            continue
        mt.append(MassItem(item=f"{role} {comp.name}", mass_g=m, provenance="spec"))
        pw = getattr(comp, "power_w", None) or getattr(comp, "power_w_typ", None) or 0.0
        if comp.category == Category.COMPUTE:
            compute_w += pw
        else:
            avionics_w += pw
    i_max_est = (motor_max_current(motor, prop, pack.v_nom) or 0.0) * n
    hw = hardware_mass_g(frame_mass, motors_g, escs_g, i_max_est, policy)
    mt.append(MassItem(item="wiring, connectors, hardware", mass_g=hw, provenance="policy"))
    unc["hardware_mass"] = policy.fallback_uncertainty
    empty = sum(x.mass_g for x in mt)

    cargo_dims = (req.cargo_dims.l_mm, req.cargo_dims.w_mm, req.cargo_dims.h_mm) if req.cargo_dims else None
    cda = drag_area_m2(policy, geo.wheelbase_mm, req.payload_kg * 1000.0, cargo_dims)
    unc["cd_a"] = 0.30
    unc["avionics_w"] = 0.10

    ac = Aircraft(rotors=n, rotor=ru, pack=pack, empty_mass_g=empty, cargo_g=req.payload_kg * 1000.0,
                  fibre_mass_g=fibre_mass, fibre_g_per_m=fibre_g_per_m, avionics_w=avionics_w, compute_w=compute_w,
                  cd_a_m2=cda, wheelbase_mm=geo.wheelbase_mm, prop_in=prop.diameter_in)
    mmc = motor_max_current(motor, prop, pack.v_nom)
    if mmc is None:
        notes.append("motor maximum current unknown: ESC headroom cannot be verified")
    cg = cg_for(sel, geo, policy, bat_mass_g=(bat.mass_g or 0.0) * sel.packs_parallel, cargo_g=req.payload_kg * 1000.0,
                fibre_mass_g=fibre_mass, hw_mass_g=hw, centred_mass_g=frame_mass + motors_g + escs_g + ((prop.mass_g_each or prop.mass_g or 0.0) * n if not sel.powertrain else 0.0)
                + ((sel.fc.mass_g or 0.0) if (sel.fc and not sel.stack) else 0.0))
    return Assembled(sel, ac, geo, mt, (ru.table and "table") or ("model" if (ru.prop.ct0 and ru.prop.cp0 and ru.motor.has_dc_model) else "fallback"),
                     mmc or 0.0, notes, unc, cg)


_FORWARD_ROLES = ("compute", "camera", "cam_down", "cam_fwd", "vtx", "dev_vtx", "dev_camera", "rangefinder", "optical_flow")


def cg_for(sel: Selection, geo: Geometry, policy: Policy, bat_mass_g: float, cargo_g: float, fibre_mass_g: float,
           hw_mass_g: float, centred_mass_g: float) -> CGResult:
    """Longitudinal CG from the policy placement rules (ENG-041).

    Assumes the motor circle, frame, ESCs, propellers, flight controller and hardware are symmetric about the
    centre; the pack, cargo, spool and forward avionics sit at the policy fractions of half the wheelbase. The
    fibre pays out and the cargo is released by the end of the mission; the canister and airborne unit stay.
    """
    half = geo.wheelbase_mm / 2.0
    items = [CGItem("airframe", centred_mass_g + hw_mass_g, 0.0),
             CGItem("pack", bat_mass_g, policy.pack_position_fraction * half)]
    if cargo_g > 0:
        items.append(CGItem("cargo", cargo_g, policy.cargo_position_fraction * half, True, False))
    for role, comp in sel.avionics.items():
        m = comp.mass_g or 0.0
        if isinstance(comp, FibreKit):
            canister = max(0.0, comp.spool_mass_g - fibre_mass_g) + (comp.airborne_unit_mass_g or 0.0)
            items.append(CGItem("fibre", fibre_mass_g, policy.spool_position_fraction * half, True, False))
            items.append(CGItem("spool canister + airborne unit", canister, policy.spool_position_fraction * half))
            continue
        x = policy.compute_position_fraction * half if role in _FORWARD_ROLES else 0.0
        items.append(CGItem(role, m, x))
    return estimate_cg(geo.wheelbase_mm, items, policy.cg_envelope_fraction)
