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
    PackCurrent,
    PackModel,
    PropModel,
    RatingCurrent,
    RotorUnit,
    default_ir_mohm,
    drag_area_m2,
    esc_class_resistance,
    match_table,
    pack_full_throttle_current,
    rating_current,
)
from .physics.propeller import calibrate_from_table, fallback_fm
from .physics.rotor import TABLE_RHO, point_current_a, published_maximum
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
    ThrustTable,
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


def firmware_for(req: RequirementSet, fc: FlightController | None, rotors: int) -> str:
    """The firmware a build flies (DECISIONS 2), picked from the firmware its flight controller lists (`firmware_support`): for an
    onboard autonomous mission, a GPS autopilot, a hexa or motor-out tolerance ArduPilot, else PX4, else the first listed (the firmware with
    motor-out handling and offboard control); otherwise Betaflight, else the first listed. A controller that lists no firmware
    gets the mission's own, ArduPilot or Betaflight: the outputs are made for it, and a proof that turns on whether the controller
    runs it (a CAN GPS, ENG-141) reads `lists_firmware` and is UNVERIFIED. The one rule the proofs, the GPS pick, the wiring and
    `Build.firmware` read."""
    fw = [f.lower() for f in (fc.firmware_support if fc else [])]
    if req.flies_autopilot() or rotors == 6 or req.motor_out_tolerance:
        return "ardupilot" if ("ardupilot" in fw or not fw) else ("px4" if "px4" in fw else fw[0])
    return "betaflight" if ("betaflight" in fw or not fw) else fw[0]


def lists_firmware(fc: FlightController | None) -> bool:
    """The flight controller lists the firmware it runs, so the firmware `firmware_for` picks is one it states; False when it lists
    none and the build takes the mission's own."""
    return bool(fc is not None and fc.firmware_support)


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
    packs_series: int = 1  # identical batteries in series: the string has their cells added and one battery's capacity (DECISIONS.md section 9)
    integrated: tuple[str, ...] = ()  # roles the stack's own receiver or VTX fills instead of a separate part (ENG-140)

    @property
    def cells(self) -> int:
        """The pack's cells in series: the battery's own times the batteries in series."""
        return self.battery.cells * self.packs_series

    @property
    def packs_total(self) -> int:
        """The batteries the aircraft carries: those in series times the strings in parallel."""
        return self.packs_series * self.packs_parallel

    @property
    def string_battery(self) -> Battery:
        """The battery as the voltage proofs read it: the record itself, or for batteries in series the same record with the string's
        cells (its id, capacity, chemistry and provenance unchanged). Mass, charging and connectors read `battery`."""
        if self.packs_series == 1:
            return self.battery
        return self.battery.model_copy(update={"cells": self.cells})

    def pack_words(self) -> str:
        """The pack's arrangement in words where it is more than one battery: '2 in series', '2 in parallel', '2 in series, 2 strings
        in parallel'; empty for one battery."""
        if self.packs_series > 1 and self.packs_parallel > 1:
            return f"{self.packs_series} in series, {self.packs_parallel} strings in parallel"
        if self.packs_series > 1:
            return f"{self.packs_series} in series"
        return f"{self.packs_parallel} in parallel" if self.packs_parallel > 1 else ""

    def integrated_parts(self) -> dict[str, ComponentBase]:
        """The stack's own receiver and VTX in the roles the plan gave them (`integrated`), where no separate part fills the
        role. They are no parts of their own: their mass and price are the stack's."""
        own = self.stack.integrated() if self.stack is not None else {}
        return {role: own[role] for role in self.integrated if role in own and role not in self.avionics}

    def missing_integrated(self) -> list[str]:
        """Roles the selection takes from the stack that the stack does not carry (a reevaluation that swapped the stack)."""
        own = self.stack.integrated() if self.stack is not None else {}
        return [role for role in self.integrated if role not in own and role not in self.avionics]

    def avionics_in_use(self) -> dict[str, ComponentBase]:
        """The avionics the interface and link proofs read: the separate parts plus the stack's own receiver and VTX in the roles
        they fill (ENG-140). Rails and mass read `avionics`: a part on the board weighs in the stack and draws from the board's own
        supply, whose capacity for it the 'Power for the parts on the stack' proof marks UNVERIFIED."""
        return {**self.integrated_parts(), **self.avionics}

    def firmware(self, req: RequirementSet) -> str:
        """The firmware the build flies on its flight controller (`firmware_for`), the mission's own when the controller lists none."""
        return firmware_for(req, self.fc_spec, self.rotors)

    def firmware_listed(self) -> bool:
        """The build's flight controller lists the firmware it runs (`lists_firmware`)."""
        return lists_firmware(self.fc_spec)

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
    def esc_channels_total(self) -> int | None:
        """The motor channels the selection's ESCs give: one per rotor on a powertrain, the stack's ESC's count, a standalone ESC's
        count times its units, 0 without an ESC; None when the ESC states no channel count, so the channel proof is UNVERIFIED and
        never passes on an assumed one (CLAUDE.md section 2, rule 5)."""
        if self.powertrain:
            return self.rotors
        if self.stack:
            return self.stack.esc.channels
        if self.esc is None:
            return 0
        return None if self.esc.channels is None else self.esc.channels * self.esc_units

    @property
    def esc_units(self) -> int:
        """Standalone ESC boards the rotors take: the rotors over the board's stated channels, rounded up; 0 on a powertrain or a
        stack. Assumes the ESC states its channel count (the search plans no ESC without one); raises ValueError otherwise, since the
        board count is then unknown and no count is assumed."""
        if self.powertrain or self.stack or self.esc is None:
            return 0
        if self.esc.channels is None:
            raise ValueError(f"ESC {self.esc.id} states no channel count: the boards {self.rotors} rotors take are unknown")
        return int(np.ceil(self.rotors / max(self.esc.channels, 1)))


@dataclass
class Assembled:
    sel: Selection
    aircraft: Aircraft
    geometry: Geometry
    mass_table: list[MassItem]
    rotor_source: str
    motor_max_current_a: float  # the rating current's value (`rating`), 0 when nothing gives one
    notes: list[str]
    uncertainties: dict[str, float]  # input name -> relative 1-sigma
    cg: CGResult | None = None  # longitudinal CG from the policy placement rules (ENG-041)
    # the full-throttle current per motor the ratings read, with its candidates (performance.rating_current, PHY-012): the ESC check,
    # the full-throttle current proof, the wiring runs and the per-amp hardware mass
    rating: RatingCurrent | None = None
    # the pack's current at full throttle the pack leads are sized for (`lead_current`, performance.pack_full_throttle_current)
    pack_current: PackCurrent | None = None
    # the current per rotor the wiring and hardware mass is sized on: the current the leads are sized for (`lead_current`: the rating
    # current, else the ESC's continuous rating per channel), never 0 A (ENG-146), with its source ('rating', 'part_throttle', 'esc_rating')
    hardware_current_a: float = 0.0
    hardware_current_source: str = "rating"
    # figures the build would count that no record states, each (role, part name, field): a load's draw, a fibre kit's airborne unit;
    # none counts as a number of its own, and the proofs make each UNVERIFIED (compat.rules.proofs, ENG-146)
    unstated: list[tuple[str, str, str]] = field(default_factory=list)


EQUIPMENT_ITEM = "mission equipment (stated in the request)"  # the mass table's line for `RequirementSet.equipment_kg`
TETHER_ITEM = "tether lifted at full height (stated in the request)"  # the mass table's line for `tether_m` x `tether_g_per_m`


class MissingFigure(ValueError):
    """A part mass the build counts that the part's record does not state (ENG-146): the selection is not assembled, never with the
    mass taken as zero. The sourced gate requires every such mass (REQUIRED_FIELDS, REQUIRED_ANY_FIELDS), so only a record past the
    gate (a test catalogue that admits unsourced records) raises it; the search skips the option with the reason."""

    def __init__(self, part: str, field_name: str, words: str = "mass"):
        super().__init__(f"{part} states no {words}")
        self.part, self.field_name = part, field_name


def _stated_mass(value: float | None, part: str, field_name: str = "mass_g") -> float:
    """A part's stated mass in grams; `MissingFigure` when the record states none."""
    if value is None:
        raise MissingFigure(part, field_name)
    return float(value)


@dataclass(frozen=True)
class FibrePayout:
    """The rate a fibre kit's fibre pays out at and where it comes from (PHY-018): `stated` (the kit's fibre_g_per_m), `diameter`
    (its printed fibre_diameter_mm through the policy's sourced fibre_density_g_cm3) or `none` (0 g/m: nothing pays out, the whole
    spool stays aboard, the payout is UNVERIFIED). `fibre_g` is the fibre on the spool at take-off, `canister_g` what stays aboard."""

    g_per_m: float
    source: str
    fibre_g: float
    canister_g: float
    note: str | None = None


def fibre_payout(kit: FibreKit, policy: Policy) -> FibrePayout:
    """The fibre's payout rate: the kit's stated mass per metre; else its printed diameter through the policy's fibre density
    (density x pi d^2 / 4, g/cm3 and mm giving g/m), when the policy holds a sourced one; else none, and the whole spool is mass
    that stays aboard. Never the spool mass over the length, which pays the canister out as fibre. The canister is the spool
    without its fibre plus the airborne unit; a rate whose fibre outweighs the spool contradicts the kit's own figures and is
    refused (`MissingFigure`), never clamped."""
    airborne = kit.airborne_unit_mass_g or 0.0
    note = None
    if kit.fibre_g_per_m is not None:
        rate, source = float(kit.fibre_g_per_m), "stated"
    elif kit.fibre_diameter_mm is not None and policy.fibre_density_g_cm3 is not None:
        rate, source = policy.fibre_density_g_cm3 * np.pi * kit.fibre_diameter_mm ** 2 / 4.0, "diameter"
        note = (f"fibre kit {kit.name}: the fibre pays out at {rate:.4g} g/m, from its printed {kit.fibre_diameter_mm:g} mm diameter and the policy's "
                f"fibre_density_g_cm3 {policy.fibre_density_g_cm3:g} (density x pi d^2 / 4): the kit states no mass per metre")
    else:
        return FibrePayout(0.0, "none", 0.0, kit.spool_mass_g + airborne)
    fibre = kit.length_m * rate
    if fibre > kit.spool_mass_g:
        raise MissingFigure(f"fibre kit {kit.name}", "fibre_g_per_m",
                            f"fibre mass per metre that fits its spool: {kit.length_m:g} m at {rate:.4g} g/m is {fibre:.0f} g, more than the {kit.spool_mass_g:g} g spool")
    return FibrePayout(rate, source, fibre, kit.spool_mass_g - fibre + airborne, note)


def prop_mass_g(prop: Propeller) -> float:
    """One propeller's mass: `mass_g_each`, else `mass_g` (the mass table reads either); `MissingFigure` when it states neither."""
    return float(prop.mass_g_each) if prop.mass_g_each is not None else _stated_mass(prop.mass_g, f"propeller {prop.name}", "mass_g_each or mass_g")


# Rotor units are expensive to build (table matching, coefficient calibration) and identical for the same
# motor, propeller, voltage, density and fallback policy; the search asks for the same ones thousands of
# times (ENG-103). Keyed on object identity; every entry also holds references to its motor and propeller so
# their ids cannot be recycled by a later object while the entry lives, which keeps the key sound.
_ROTOR_CACHE: dict[tuple, tuple[RotorUnit, dict[str, float], list[str], object, object]] = {}
_ROTOR_CACHE_MAX = 50000
# The rating current of a motor and propeller on a pack: the search reads it for its ESC options and assembles each selection twice
# (its screen and its evaluation), and the figure does not depend on the ESC (the ratings take no ESC drop), so it is keyed on what
# the rotor unit is built from less the ESC, the pack's full-charge voltage and resistance and the rotor count; every entry holds its
# motor and propeller so their ids cannot be recycled while it lives (as above).
_RATING_CACHE: dict[tuple, tuple[RatingCurrent, object, object]] = {}


def _table_unc(cat: Catalogue, table: ThrustTable, policy: Policy) -> float:
    """A thrust table's 1-sigma graded on its own provenance, never on another document's (CAT-049)."""
    src = cat.sources.get(table.provenance.source_id)
    return policy.fallback_uncertainty if src is None else relative_uncertainty(src.publisher_class, table.provenance.derivation)


def _prov_unc(cat: Catalogue, comp: ComponentBase, field_name: str, policy: Policy) -> float:
    p = comp.provenance.get(field_name)
    if p is None:
        return policy.fallback_uncertainty
    src = cat.sources.get(p.source_id)
    if src is None:
        return policy.fallback_uncertainty
    return relative_uncertainty(src.publisher_class, p.derivation)


def esc_resistance(cat: Catalogue, sel: Selection, policy: Policy) -> tuple[float, str]:
    """Series resistance of one ESC channel of the selection and where it came from (PHY-012): the ESC record's own resistance when
    the record (or the stack or powertrain carrying it) is sourced, else eCalc's resistance for the ESC's current class
    (`Policy.esc_resistance_by_class`, by its continuous rating); 0 with a note when the ESC states no current either, or when the
    policy holds no class table (its public view leaves eCalc's private-use classes out, `Policy.public_view`)."""
    esc = sel.esc_spec
    record = sel.powertrain or sel.stack or sel.esc
    if esc is None:
        return 0.0, "no ESC in the selection: no ESC loss"
    if esc.resistance_ohm is not None and record is not None and cat.is_sourced(record):
        return esc.resistance_ohm, f"ESC resistance {esc.resistance_ohm:g} ohm from the record of {record.name}"
    if not policy.esc_resistance_by_class:
        return 0.0, (f"{esc.name} states no sourced resistance and the policy holds no ESC class table (policy esc_resistance_by_class is empty): "
                     "no ESC series resistance in the coefficient model")
    hit = esc_class_resistance(policy.esc_resistance_by_class, esc.cont_current_a)
    if hit is None:
        return 0.0, f"{esc.name} states no current rating: no ESC class, no ESC loss"
    ohms, cls = hit
    return ohms, f"ESC resistance {ohms:g} ohm: eCalc's class 'max {cls:g}A' for a {esc.cont_current_a:g} A ESC (policy esc_resistance_by_class)"


def build_rotor_unit(cat: Catalogue, motor: Motor, prop: Propeller, v_pack: float, policy: Policy, rho: float, esc_r_ohm: float = 0.0,
                     esc_note: str = "") -> tuple[RotorUnit, dict[str, float], list[str]]:
    """Rotor unit for this motor + prop (+ the ESC channel's series resistance, `esc_resistance`) at this voltage and density; cached
    per identical inputs (ENG-103), each value exactly: table matching uses v_pack, the pack's nominal voltage, so two voltages equal
    to a rounding are two rotor units (either side of a table's match limit they match different tables)."""
    key = (id(motor), id(prop), v_pack, rho, policy.electrical_efficiency_fallback,
           policy.fallback_uncertainty, tuple(tuple(p) for p in policy.figure_of_merit_by_diameter),
           tuple(tuple(p) for p in policy.figure_of_merit_pitch_factor), esc_r_ohm, esc_note)
    hit = _ROTOR_CACHE.get(key)
    if hit is not None and hit[3] is motor and hit[4] is prop:
        ru, unc, notes, _, _ = hit
        return ru, dict(unc), list(notes)
    if len(_ROTOR_CACHE) >= _ROTOR_CACHE_MAX:
        _ROTOR_CACHE.clear()
    ru, unc, notes = _build_rotor_unit(cat, motor, prop, v_pack, policy, rho, esc_r_ohm, esc_note)
    _ROTOR_CACHE[key] = (ru, dict(unc), list(notes), motor, prop)
    return ru, unc, notes


def _build_rotor_unit(cat: Catalogue, motor: Motor, prop: Propeller, v_pack: float, policy: Policy, rho: float, esc_r_ohm: float = 0.0,
                      esc_note: str = "") -> tuple[RotorUnit, dict[str, float], list[str]]:
    notes: list[str] = []
    unc: dict[str, float] = {}
    mm = MotorModel(kv=motor.kv, rm_ohm=motor.rm_ohm, io_a=motor.io_a, max_current_a=motor.max_current_a,
                    max_power_w=motor.max_power_w, electrical_efficiency_fallback=policy.electrical_efficiency_fallback, esc_r_ohm=esc_r_ohm)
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
            lacking = [name for name in ("ct0", "cp0") if getattr(pm, name) is None]
            if ct0 and (pm.ct0 is None):
                pm.ct0 = ct0
            if cp0 and (pm.cp0 is None):
                pm.cp0 = cp0
            if any(getattr(pm, name) is not None for name in lacking):
                pm.source = "calibrated"
                notes.append(f"prop coefficients calibrated from the motor's {same_d[0].voltage_v} V table")
            else:  # nothing to fit from: the rotor keeps what it had (momentum theory without cp0), and the note says why
                notes.append(f"no coefficients calibrated from the motor's {same_d[0].voltage_v} V table at this propeller's diameter: its points give no "
                             + " and no ".join(lacking) + " (ct0 needs rpm and thrust, cp0 rpm and power or current)")
    # published maximum thrust: the largest table point measured on this propeller (its diameter, blades and stated pitch), with the
    # voltage it was measured at, its current and rpm; else none (another propeller's figure bounds nothing for this one)
    pub = published_maximum(motor.thrust_tables, pm)
    pub_g = pub[0].thrust_g if pub else None
    # each table graded on its own provenance (CAT-049): the matched table's, else the table the published maximum was measured in
    if table is not None:
        unc["thrust"] = _table_unc(cat, table, policy)
        table_unc = unc["thrust"]
    else:
        table_unc = policy.fallback_uncertainty
        unc["thrust"] = _table_unc(cat, pub[1], policy) if pub else policy.fallback_uncertainty
    ru = RotorUnit(mm, pm, published_max_thrust_g=pub_g, published_max_thrust_v=(pub[0].voltage_v or pub[1].voltage_v) if pub else None, table=table,
                   table_uncertainty=table_unc, model_uncertainty=0.10, fallback_uncertainty=policy.fallback_uncertainty,
                   published_max_current_a=point_current_a(pub[0], pub[1].voltage_v) if pub else None, esc_note=esc_note,
                   published_max_rpm=pub[0].rpm if pub else None, published_max_throttle_pct=pub[0].throttle_pct if pub else None)
    return ru, unc, notes


def rating_for(motor: Motor, prop: Propeller, ru: RotorUnit, pack: PackModel, rotors: int, policy: Policy, rho: float) -> RatingCurrent:
    """`performance.rating_current` of the rotor unit `ru` (built by `build_rotor_unit` for this motor and propeller at the pack's
    nominal voltage, any ESC) on this pack: one figure for the search's ESC options and the build's ratings, cached on what the rotor
    unit is built from less the ESC, which the ratings do not read, each value exactly (rho and the nominal voltage unrounded, as the
    rating reads them)."""
    key = (id(motor), id(prop), pack.v_nom, rho, policy.electrical_efficiency_fallback, policy.fallback_uncertainty,
           tuple(tuple(p) for p in policy.figure_of_merit_by_diameter), tuple(tuple(p) for p in policy.figure_of_merit_pitch_factor),
           pack.ocv(1.0), pack.r_pack_ohm, rotors)
    hit = _RATING_CACHE.get(key)
    if hit is not None and hit[1] is motor and hit[2] is prop:
        return hit[0]
    if len(_RATING_CACHE) >= _ROTOR_CACHE_MAX:
        _RATING_CACHE.clear()
    rc = rating_current(ru, pack, rotors, rho)
    _RATING_CACHE[key] = (rc, motor, prop)
    return rc


def lead_current(esc: ESC | None, rating: RatingCurrent | None) -> tuple[float | None, str, str]:
    """The current per rotor the full-throttle leads are sized for (the pack leads and the motor leads): the rating current
    (`performance.rating_current`, an upper estimate at full charge); where a part-throttle lower limit holds the rating (no upper
    estimate) the larger of it and the ESC's continuous rating per channel ('part_throttle'); where nothing gives one, the ESC's
    continuous rating per channel, the most the ESC is rated to deliver to one motor; None without either. Returns (current, source
    'rating', 'part_throttle', 'esc_rating' or 'none', the note's words)."""
    if rating is not None and rating.current_a is not None and rating.source == "part_throttle" and esc is not None:
        i = max(rating.current_a, esc.cont_current_a)  # a lower limit, no upper estimate: at least it, the most the ESC is rated to deliver
        return i, "part_throttle", (f"the larger of the {rating.current_a:.2f} A lower limit a point measured below full throttle sets and the "
                                    f"{esc.name}'s {esc.cont_current_a:g} A continuous rating per channel: nothing gives an upper estimate of the motor's "
                                    "full-throttle current")
    if rating is not None and rating.current_a is not None:
        return rating.current_a, "rating", f"the full-throttle current for the ratings, {rating.current_a:.2f} A"
    if esc is not None:
        return esc.cont_current_a, "esc_rating", (f"the {esc.name}'s {esc.cont_current_a:g} A continuous rating per channel, the most it is rated to "
                                                  "deliver to one motor: nothing gives the motor's full-throttle current on this propeller")
    return None, "none", "no full-throttle current on this propeller and no ESC rating"


def build_pack(bat: Battery, packs_parallel: int, policy: Policy, temperature_c: float, packs_series: int = 1) -> tuple[PackModel, list[str], bool]:
    """The pack model of `packs_series` of a battery in series, `packs_parallel` such strings in parallel (its internal resistance
    from the record, else the policy default scaled by capacity, times the cold-pack factor below the policy reference temperature,
    PHY-005), the notes and whether the resistance is the policy default. Batteries in series add their cells, so the string has
    their voltage and resistance added and one battery's capacity and current rating; strings in parallel add their capacity and
    divide the resistance. One construction for the build and for the search's ESC options, so both read the same pack."""
    notes: list[str] = []
    ir = bat.ir_mohm_per_cell if bat.ir_mohm_per_cell is not None else default_ir_mohm(bat.chemistry, bat.capacity_mah, policy.default_ir_mohm_per_cell[bat.chemistry])
    cold = max(0.0, policy.ir_reference_c - temperature_c)
    if cold > 0:  # PHY-005: a cold pack sags more
        factor = 1.0 + policy.ir_temp_coeff_per_c * cold
        ir *= factor
        notes.append(f"pack internal resistance x{factor:.2f} for {temperature_c:g} C ambient (policy ir_temp_coeff_per_c {policy.ir_temp_coeff_per_c:g} per C below {policy.ir_reference_c:g} C)")
    pack = PackModel(bat.chemistry, bat.cells * packs_series, bat.capacity_mah * packs_parallel, policy.ocv_per_cell[bat.chemistry],
                     ir_mohm_per_cell=ir / packs_parallel, c_rating_cont=bat.c_rating_cont,
                     v_nom_per_cell=bat.v_nom_per_cell, v_min_per_cell=bat.v_min_per_cell)
    return pack, notes, bat.ir_mohm_per_cell is None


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
        frame_mass = _stated_mass(sel.frame.mass_g, f"frame {sel.frame.name}")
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
    pack, pack_notes, ir_default = build_pack(bat, sel.packs_parallel, policy, req.temperature_c, sel.packs_series)
    if ir_default:
        unc["pack_ir"] = policy.fallback_uncertainty
    notes += pack_notes
    unc["capacity"] = _prov_unc(cat, bat, "capacity_mah", policy)

    # ---- rotor (the ESC channel's series resistance travels with it, PHY-012)
    esc_r, esc_note = esc_resistance(cat, sel, policy)
    ru, r_unc, r_notes = build_rotor_unit(cat, motor, prop, pack.v_nom, policy, rho, esc_r, esc_note)
    unc.update(r_unc)
    notes += r_notes
    # the full-throttle current the ratings read: the ESC's headroom, the pack's full-throttle draw, the wire gauge, the hardware mass
    # (its derivation is a note of the build's performance, Engine._to_build; an unknown one is a warning, below)
    rating = rating_for(motor, prop, ru, pack, n, policy, rho)
    mmc = rating.current_a

    # ---- masses: no part's mass counts as zero (ENG-146); the sourced gate requires each, and a record past it stops the selection
    mt: list[MassItem] = [frame_item]
    if sel.powertrain:
        motors_g = _stated_mass(sel.powertrain.mass_g, f"powertrain {sel.powertrain.name}") * n
        mt.append(MassItem(item=f"{n} x powertrain {sel.powertrain.name}", mass_g=motors_g, provenance="spec"))
        escs_g = 0.0
    else:
        motors_g = _stated_mass(motor.mass_g, f"motor {motor.name}") * n
        mt.append(MassItem(item=f"{n} x motor {motor.name}", mass_g=motors_g, provenance="spec"))
        if sel.stack:
            escs_g = _stated_mass(sel.stack.mass_g, f"stack {sel.stack.name}")
            mt.append(MassItem(item=f"stack {sel.stack.name}", mass_g=escs_g, provenance="spec"))
        else:
            escs_g = _stated_mass(sel.esc.mass_g, f"ESC {sel.esc.name}") * sel.esc_units if sel.esc else 0.0
            mt.append(MassItem(item=f"{sel.esc_units} x ESC {sel.esc.name if sel.esc else ''}", mass_g=escs_g, provenance="spec"))
            if sel.fc:
                mt.append(MassItem(item=f"flight controller {sel.fc.name}", mass_g=_stated_mass(sel.fc.mass_g, f"flight controller {sel.fc.name}"), provenance="spec"))
        mt.append(MassItem(item=f"{n} x propeller {prop.name}", mass_g=prop_mass_g(prop) * n, provenance="spec"))
    if sel.powertrain and sel.powertrain.prop is None:  # integrated unit sold without a propeller: the catalogue prop is added (ENG-063)
        mt.append(MassItem(item=f"{n} x propeller {prop.name}", mass_g=prop_mass_g(prop) * n, provenance="spec"))
    if sel.powertrain and sel.fc:
        mt.append(MassItem(item=f"flight controller {sel.fc.name}", mass_g=_stated_mass(sel.fc.mass_g, f"flight controller {sel.fc.name}"), provenance="spec"))
    bat_g = _stated_mass(bat.mass_g, f"battery {bat.name}") * sel.packs_total
    mt.append(MassItem(item=f"{sel.packs_total} x battery {bat.name}", mass_g=bat_g, provenance="spec"))

    # continuous loads: each part's stated draw; one that states none adds nothing of its own beyond the policy's overhead for small
    # avionics, and is named so the proofs make its supply UNVERIFIED (ENG-146)
    avionics_w = policy.avionics_overhead_w
    compute_w = 0.0
    fibre_mass = 0.0
    fibre_g_per_m = 0.0
    unstated: list[tuple[str, str, str]] = []
    for role, comp in sel.avionics.items():
        if isinstance(comp, FibreKit):
            payout = fibre_payout(comp, policy)  # a stated rate, a sourced diameter rate, or none: never the spool over its length (PHY-018)
            fibre_g_per_m, fibre_mass = payout.g_per_m, payout.fibre_g
            mt.append(MassItem(item=f"fibre spool canister + airborne unit ({comp.name})", mass_g=payout.canister_g, provenance="spec"))
            if payout.source == "none":
                unstated.append((role, comp.name, "fibre_g_per_m"))
            if payout.note:
                notes.append(payout.note)
            if comp.airborne_unit_mass_g is None:
                unstated.append((role, comp.name, "airborne_unit_mass_g"))
            if comp.airborne_power_w is None:
                unstated.append((role, comp.name, "airborne_power_w"))
            avionics_w += comp.airborne_power_w or 0.0
            continue
        mt.append(MassItem(item=f"{role} {comp.name}", mass_g=_stated_mass(comp.mass_g, f"{role} {comp.name}"), provenance="spec"))
        fields = type(comp).model_fields
        name = "power_w" if "power_w" in fields else ("power_w_typ" if "power_w_typ" in fields else None)
        if name is None:  # a part with no power figure in its schema (an antenna, a release, a PDB, a regulator) draws through another part
            continue
        pw = getattr(comp, name, None)
        if pw is None:
            unstated.append((role, comp.name, name))
            continue
        if comp.category == Category.COMPUTE:
            compute_w += pw
        else:
            avionics_w += pw
    for role, comp in sel.integrated_parts().items():  # ENG-140: a receiver or VTX on the board weighs in the stack and draws from the pack
        pw = getattr(comp, "power_w", None)
        if pw is None:
            unstated.append((role, comp.name, "power_w"))
        avionics_w += pw or 0.0
    # mission equipment the catalogue does not hold (DECISIONS.md section 2): the user's figures, aircraft mass that is never released,
    # its draw in the pack power; no record states its input range, so its supply is UNVERIFIED (compat proofs)
    if req.equipment_kg > 0:
        mt.append(MassItem(item=EQUIPMENT_ITEM, mass_g=req.equipment_kg * 1000.0, provenance="request"))
    if req.equipment_w > 0:
        avionics_w += req.equipment_w
        unstated.append(("equipment", EQUIPMENT_ITEM, "input_v"))
    # a tether (DECISIONS.md section 2): the aircraft lifts the whole cable at full height, the user's figures; its drag in wind and
    # its airborne unit's output to the pack are stated by no record (compat proofs, UNVERIFIED)
    tether_g = (req.tether_m or 0.0) * (req.tether_g_per_m or 0.0) if req.tethered() else 0.0
    if tether_g > 0:
        mt.append(MassItem(item=TETHER_ITEM, mass_g=tether_g, provenance="request"))
        unstated.append(("tether", TETHER_ITEM, "drag"))
    # the wiring and hardware mass is sized on the current the leads are sized for, never 0 A (ENG-146)
    i_lead, lead_src, lead_words = lead_current(sel.esc_spec, rating)
    if i_lead is None:
        raise MissingFigure(f"motor {motor.name}", "motor_max_current_a", "full-throttle current, and no ESC rating bounds one")
    hw = hardware_mass_g(frame_mass, motors_g, escs_g, i_lead * n, policy)
    mt.append(MassItem(item="wiring, connectors, hardware", mass_g=hw, provenance="policy"))
    unc["hardware_mass"] = policy.fallback_uncertainty
    empty = sum(x.mass_g for x in mt)

    cargo_dims = (req.cargo_dims.l_mm, req.cargo_dims.w_mm, req.cargo_dims.h_mm) if req.cargo_dims else None
    cda = drag_area_m2(policy, geo.wheelbase_mm, req.payload_kg * 1000.0, cargo_dims, req.equipment_kg * 1000.0)
    unc["cd_a"] = 0.30
    unc["avionics_w"] = 0.10

    ac = Aircraft(rotors=n, rotor=ru, pack=pack, empty_mass_g=empty, cargo_g=req.payload_kg * 1000.0,
                  fibre_mass_g=fibre_mass, fibre_g_per_m=fibre_g_per_m, avionics_w=avionics_w, compute_w=compute_w,
                  cd_a_m2=cda, wheelbase_mm=geo.wheelbase_mm, prop_in=prop.diameter_in)
    if mmc is None:
        notes.append("motor maximum current unknown: ESC headroom cannot be verified")
    if lead_src == "esc_rating":
        notes.append(f"wiring and hardware mass sized on {lead_words}: nothing gives the motor's full-throttle current")
    pack_current = pack_full_throttle_current(i_lead, lead_src, lead_words, n, pack, ac.continuous_w)
    cg = cg_for(sel, geo, policy, bat_mass_g=bat_g, cargo_g=req.payload_kg * 1000.0, equipment_g=req.equipment_kg * 1000.0,
                fibre_mass_g=fibre_mass, hw_mass_g=hw, centred_mass_g=frame_mass + motors_g + escs_g + (prop_mass_g(prop) * n if not sel.powertrain else 0.0)
                + (_stated_mass(sel.fc.mass_g, f"flight controller {sel.fc.name}") if (sel.fc and not sel.stack) else 0.0)
                + tether_g)  # the cable hangs from the centre
    return Assembled(sel, ac, geo, mt, (ru.table and "table") or ("model" if (ru.prop.ct0 and ru.prop.cp0 and ru.motor.has_dc_model) else "fallback"),
                     mmc or 0.0, notes, unc, cg, rating, pack_current, hardware_current_a=i_lead, hardware_current_source=lead_src, unstated=unstated)


_FORWARD_ROLES = ("compute", "camera", "cam_down", "cam_fwd", "vtx", "dev_vtx", "dev_camera", "rangefinder", "optical_flow")


def cg_for(sel: Selection, geo: Geometry, policy: Policy, bat_mass_g: float, cargo_g: float, fibre_mass_g: float,
           hw_mass_g: float, centred_mass_g: float, equipment_g: float = 0.0) -> CGResult:
    """Longitudinal CG from the policy placement rules (ENG-041).

    Assumes the motor circle, frame, ESCs, propellers, flight controller and hardware are symmetric about the
    centre; the pack, cargo, spool and forward avionics sit at the policy fractions of half the wheelbase. The
    fibre pays out (at the rate `fibre_payout` gives; none without one) and the cargo is released by the end of the mission;
    the canister and airborne unit stay.
    """
    half = geo.wheelbase_mm / 2.0
    items = [CGItem("airframe", centred_mass_g + hw_mass_g, 0.0),
             CGItem("pack", bat_mass_g, policy.pack_position_fraction * half)]
    if cargo_g > 0:
        items.append(CGItem("cargo", cargo_g, policy.cargo_position_fraction * half, True, False))
    if equipment_g > 0:  # the request's mission equipment hangs where the cargo does and stays aboard
        items.append(CGItem("mission equipment", equipment_g, policy.cargo_position_fraction * half))
    for role, comp in sel.avionics.items():
        m = comp.mass_g or 0.0
        if isinstance(comp, FibreKit):
            canister = fibre_payout(comp, policy).canister_g
            if fibre_mass_g > 0:
                items.append(CGItem("fibre", fibre_mass_g, policy.spool_position_fraction * half, True, False))
            items.append(CGItem("spool canister + airborne unit", canister, policy.spool_position_fraction * half))
            continue
        x = policy.compute_position_fraction * half if role in _FORWARD_ROLES else 0.0
        items.append(CGItem(role, m, x))
    return estimate_cg(geo.wheelbase_mm, items, policy.cg_envelope_fraction)
