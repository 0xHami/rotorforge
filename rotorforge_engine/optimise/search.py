"""Mission-driven search: enumerate propulsion, pack, frame and avionics from the catalogue,
evaluate every candidate with the physics, keep what passes, rank by objective.

No caps anywhere: the search space is whatever the catalogue holds (DECISIONS.md §1). The
only limits are pruning rules that skip branches the physics has already lost (a pack too
small for the endurance, a lifter below the thrust floor) and the caller's optional
candidate budget (ENG-107), which is reported when it bites.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from statistics import median
from typing import Any

from .. import margins as margins_mod
from ..assembly import Assembled, MissingFigure, Selection, assemble, build_pack, build_rotor_unit, rating_for
from ..catalog.store import Catalogue
from ..compat import proofs as compat_proofs
from ..compat.links import LINK_INTERFACES
from ..confidence import evaluate as confidence_eval
from ..electrical import BEYOND_PACK
from ..electrical.sizing import pack_window, range_holds
from ..geometry import frame_fits
from ..physics import (
    FullThrottle,
    MissionResult,
    air_density,
    full_throttle,
    hover_state,
    max_climb_rate_ms,
    max_payload_g,
    optimal_cruise_speed_ms,
    service_ceiling_m,
    simulate,
    speed_of_sound_ms,
    stand_thrust,
    thrust_to_weight,
    twr_voltage,
)
from ..physics.atmosphere import G
from ..physics.performance import cruise_power_w
from ..policy import Policy
from ..schema import (
    ESC,
    Battery,
    Category,
    ConfidenceBreakdown,
    ControlSystem,
    FibreKit,
    FlightController,
    Frame,
    Layout,
    Motor,
    Objective,
    Powertrain,
    Proof,
    ProofState,
    Propeller,
    RequirementSet,
    Stack,
)
from .avionics import (
    AvionicsPlan,
    add_regulators,
    board_outputs,
    gps_note,
    pick_charger,
    pick_gps,
    pick_pdb,
    plan_avionics,
)
from .reliability import reliability_index


@dataclass
class Check:
    name: str
    ok: bool
    asked: str
    got: str
    # value / limit for a lower bound, limit / value for an upper bound, 1 or 0 for the pass/fail pack_power check; 1 or more
    # passes, and the shortfall ranking reads it (evidence.MARGIN_FORMULAS states the same three forms)
    ratio: float
    # not proved either way: a figure the catalogue does not hold (a part in the budget's scope without a price, ENG-159); the check
    # holds the build back from nothing and is named in its warnings
    unverified: bool = False

    @property
    def margin(self) -> float:
        """ratio - 1 (ENG-035): for a lower bound how far the value sits above (+) or below (-) its limit as a fraction of the
        limit; for an upper bound how far it sits under (+) or over (-) its limit as a fraction of the value; 0 or -1 for pack_power."""
        return self.ratio - 1.0


@dataclass
class Candidate:
    sel: Selection
    asm: Assembled
    mission: MissionResult
    checks: list[Check]
    proofs: list[Proof]
    cost_aircraft: float
    cost_ground: float
    cost_fleet: float
    cost_unknown_parts: list[str]
    reliability: float
    part_reliability: dict[str, float]
    confidence: ConfidenceBreakdown
    twr_derated: float
    twr_published: float
    climb_ms: float
    ceiling_m: float
    max_payload_g: float
    score: float = 0.0
    warnings: list[str] = field(default_factory=list)
    derived: dict = field(default_factory=dict)
    cruise_authority: float = 0.0
    mission_minutes: float = 0.0
    cruise_speed_ms: float = 0.0
    cruise_speed_origin: str = "class default"
    speed_notes: list[str] = field(default_factory=list)
    tip_mach: float | None = None
    tip_mach_source: str = ""
    score_terms: dict[str, float] = field(default_factory=dict)
    # a near tie the ranking resolved (ENG-145): the candidates it holds, the score band and the key that ordered them (`rank`)
    tie: dict = field(default_factory=dict)
    # the one full-throttle point (PHY-012) at the request's density that every figure of this candidate reads; required, so no reader
    # can fall back to a figure computed elsewhere
    full_throttle: FullThrottle = field(kw_only=True)
    # per bucket (aircraft, ground_kit, fleet): how many priced items it holds, and the parts in it without a price (ENG-159)
    cost_items: dict[str, int] = field(default_factory=dict)
    unpriced: dict[str, list[str]] = field(default_factory=dict)
    range_notes: list[str] = field(default_factory=list)  # which governs a fibre build's range, its energy or its spool (ENG-149)
    # the full-throttle point at full charge and the cruise airspeed the tip Mach reads (PHY-029); the candidate's own point when the
    # policy already evaluates full throttle at full charge
    tip_full_throttle: FullThrottle | None = None
    tip_airspeed_ms: float = 0.0

    def cost_known(self, bucket: str) -> bool:
        """Whether the bucket's cost rests on at least one price: a bucket of parts none of which has a price has no cost (None), a
        bucket with no parts costs nothing."""
        return not self.cost_items.get(bucket) or len(self.unpriced.get(bucket, [])) < self.cost_items[bucket]

    @property
    def feasible(self) -> bool:
        return all(c.ok for c in self.checks) and not any(p.state == ProofState.FAIL for p in self.proofs) and not self.confidence.refused

    @property
    def key(self) -> tuple:
        return (self.sel.layout, self.sel.prop.diameter_in, self.sel.cells, self.sel.packs_parallel)

    def failing(self) -> list[str]:
        return [k.name for k in self.checks if not k.ok] + [f"compatibility: {p.interface}" for p in self.proofs if p.state == ProofState.FAIL] + (["confidence"] if self.confidence.refused else [])

    def lighten(self) -> None:
        """Drop what nothing reads of a candidate that is not feasible: its proofs that did not fail. A wide search evaluates tens of
        thousands of selections and keeps each one for the refusal to draw its numbers from; of a rejected one's proofs only the
        failed ones are read again (what it fails on, and the failing proof's own figures), and the rest were half its memory. A
        feasible candidate keeps every proof: it may be the build."""
        if not self.feasible:
            self.proofs = [p for p in self.proofs if p.state == ProofState.FAIL]


# ----------------------------------------------------------------------------- helpers
def _price(cat: Catalogue, cid: str) -> float | None:
    return cat.unit_price(cid)


def _cost_of(cat: Catalogue, items: list[tuple[str, float]]) -> tuple[float, list[str]]:
    total, unknown = 0.0, []
    for cid, qty in items:
        p = _price(cat, cid)
        if p is None:
            unknown.append(cid)
        else:
            total += p * qty
    return total, unknown


def _fc_ok(fc: FlightController, req: RequirementSet, rotors: int) -> bool:
    fw = [f.lower() for f in fc.firmware_support]
    if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD and not fc.offboard_capable:
        return False
    # a hexa, motor-out tolerance and the GPS autopilot fly ArduPilot or PX4: a controller that lists firmware and neither is out
    if (rotors == 6 or req.motor_out_tolerance or req.control_system == ControlSystem.GPS_AUTOPILOT) and fw and not ("ardupilot" in fw or "px4" in fw):
        return False
    return not (fc.motor_outputs is not None and fc.motor_outputs < rotors)


def _choose(cat: Catalogue, policy: Policy, items: list, objective: Objective):
    if not items:
        return None
    scored = [(c, reliability_index(c, cat, policy)[0], cat.unit_price(c.id)) for c in items]
    if objective == Objective.CHEAP:
        priced = [s for s in scored if s[2] is not None and s[1] >= policy.reliability_floor_cheap]
        if priced:
            return min(priced, key=lambda s: s[2])[0]
    return max(scored, key=lambda s: (round(s[1], 3), -(s[2] if s[2] is not None else 1e9)))[0]


def _frame_for(cat: Catalogue, policy: Policy, req: RequirementSet, rotors: int, prop: Propeller, motor: Motor,
               mount_mm: str | None, auw_est_g: float) -> Frame | None:
    fits = []
    for f in cat.of(Category.FRAME):
        ok, _ = frame_fits(f.wheelbase_mm, f.max_prop_in, f.arms, prop.diameter_in, rotors,
                           policy.tip_clearance_fraction, policy.tip_clearance_min_mm)
        if not ok:
            continue
        if motor.mount_patterns and f.motor_mount_patterns:
            norm = lambda s: s.lower().replace("×", "x").replace(" ", "")
            if not ({norm(x) for x in motor.mount_patterns} & {norm(x) for x in f.motor_mount_patterns}):
                continue
        fm = {m.lower().replace(" ", "") for m in f.stack_mounts}
        if mount_mm and f.stack_mounts and not (fm & {"none", "plate", "any"}) and mount_mm.lower().replace(" ", "") not in fm:
            continue
        if f.max_takeoff_mass_g and auw_est_g > f.max_takeoff_mass_g:
            continue
        if req.max_dimension_mm and f.wheelbase_mm + prop.diameter_in * 25.4 > req.max_dimension_mm:
            continue
        fits.append(f)
    if not fits:
        return None
    smallest = min(f.max_prop_in for f in fits)
    return _choose(cat, policy, [f for f in fits if f.max_prop_in <= smallest + 1.0], req.objective)


def choose_cruise_speed(ac, req: RequirementSet, policy: Policy, rho: float) -> tuple[float, str, list[str]]:
    """The cruise ground speed a candidate flies (ENG-033): the user's, else the range-optimal speed when the
    policy says so, else the class default. Returns (m/s, origin, notes)."""
    if req.cruise_speed_kmh:
        return req.cruise_speed_kmh / 3.6, "user", []
    if policy.optimise_cruise_speed:
        headwind = policy.headwind_fraction_one_way if req.one_way else policy.headwind_fraction_round_trip
        v, notes = optimal_cruise_speed_ms(ac, rho, policy.wind_ms(req.wind.value), headwind, policy)
        return v, "range-optimal", notes
    return policy.cruise_speed_kmh_default[req.mission_class.value] / 3.6, "class default", []


# ----------------------------------------------------------------------------- evaluate
def evaluate(cat: Catalogue, policy: Policy, req: RequirementSet, sel: Selection, plan: AvionicsPlan, steps_hint: int = 100,
             seed: int | None = None) -> Candidate:
    """Physics, checks, proofs, cost, reliability and confidence for one selection.

    Assumes the policy passed in is the request's effective policy (profile + overrides); the
    design-lifetime margins are derived here with the cruise speed the candidate actually flies.
    The confidence draws its samples from `seed`, by default the policy's monte_carlo_seed (every
    request and candidate the same samples, ENG-145).
    """
    rho = air_density(req.altitude_m, req.temperature_c)
    wind = req.wind.value
    asm = assemble(cat, sel, req, policy, rho)  # assembly reads no derived floor, so it can run before apply()
    ac = asm.aircraft
    v_cruise, v_origin, speed_notes = choose_cruise_speed(ac, req, policy, rho)
    dm = margins_mod.derive(req, policy, cruise_speed_kmh=v_cruise * 3.6)
    policy = margins_mod.apply(policy, dm, wind)  # derived floors for this request; physics untouched
    mission = simulate(ac, policy, req.altitude_m, req.temperature_c, v_cruise, policy.wind_ms(wind), bool(req.one_way), dm.reserve_pct,
                       return_empty=bool(req.return_empty))
    # a fibre aircraft flies no farther than its spool (ENG-149): the range is the lower of the energy range and the spool, named
    spool = next((k for k in sel.avionics.values() if isinstance(k, FibreKit)), None)
    energy_range_km = mission.range_km
    range_notes: list[str] = []
    if spool is not None:
        spool_km = spool.length_m / 1000.0
        if energy_range_km > spool_km:
            range_notes.append(f"range {spool_km:.1f} km: the {spool_km:g} km spool governs (the pack's energy reaches {energy_range_km:.1f} km)")
            mission = replace(mission, range_km=spool_km)
        else:
            range_notes.append(f"range {energy_range_km:.1f} km: the pack's energy governs (the spool is {spool_km:g} km)")
    v_pol = twr_voltage(ac, policy)
    ft = full_throttle(ac, rho, v_pol)  # PHY-012: the one full-throttle point at the loaded pack, read by every check below
    twr_d, twr_p, _ = thrust_to_weight(ac, policy, rho, ft)
    climb = max_climb_rate_ms(ac, policy, rho, ft)
    ceiling = service_ceiling_m(ac, policy, req.temperature_c, req.altitude_m)  # the ISA lapse above the mission's air (PHY-029)
    # a part rated to an altitude bounds the ceiling and the mission's operating altitude (PHY-029; DECISIONS.md section 2)
    rated = sorted((c.max_altitude_m, f"{what} {c.name}") for what, c in (("motor", sel.motor_spec), ("battery", sel.battery))
                   if c is not None and c.max_altitude_m is not None)
    ceiling_notes: list[str] = []
    if rated and ceiling > rated[0][0]:
        ceiling_notes.append(f"service ceiling {rated[0][0]:g} m: the {rated[0][1]} is rated to {rated[0][0]:g} m (its thrust alone reaches {ceiling:.0f} m)")
        ceiling = rated[0][0]
    maxpay = max_payload_g(ac, policy, rho, policy.min_twr(wind), ft)
    hs = hover_state(ac, rho)

    checks: list[Check] = []
    mt = policy.min_twr(wind)
    floor_of = (f"the request's {req.thrust_to_weight:g} on published thrust" if dm.hover_floor_origin.startswith("the request's thrust-to-weight")
                else "transit floor" if "transit" in dm.hover_floor_origin else wind + " wind")
    checks.append(Check("thrust_to_weight", twr_d >= mt, f"{mt:.2f} ({floor_of})", f"{twr_d:.2f} on derated thrust", twr_d / mt))
    # cruise authority: derated max thrust against the thrust needed at cruise airspeed plus gust
    v_air = v_cruise + dm.gust_ms
    w_n = ac.takeoff_mass_g / 1000.0 * G
    drag_n = 0.5 * rho * v_air**2 * ac.cd_a_m2
    t_cruise_req = math.hypot(w_n, drag_n)
    t_max_total = ft.thrust_per_rotor_n
    cruise_auth = t_max_total * policy.thrust_derate * sel.rotors / max(t_cruise_req, 1e-9)
    checks.append(Check("cruise_authority", cruise_auth >= dm.cruise_authority_floor, f"{dm.cruise_authority_floor:.2f} at {v_air*3.6:.0f} km/h airspeed (cruise + gust)",
                        f"{cruise_auth:.2f}", cruise_auth / dm.cruise_authority_floor))
    if rated and req.altitude_m > 0:  # an operating altitude above the lowest rating the motor and the battery state (PHY-029)
        lim, who = rated[0]
        checks.append(Check("altitude_rating", req.altitude_m <= lim, f"{req.altitude_m:g} m operating altitude", f"the {who} is rated to {lim:g} m",
                            lim / req.altitude_m))
    if req.motor_out_tolerance and sel.rotors >= 6:  # PHY-006: one motor failed, its opposite idled for yaw balance
        lifting = sel.rotors - 2
        twr_mo = t_max_total * policy.thrust_derate * lifting / max(w_n, 1e-9)
        checks.append(Check("motor_out", twr_mo >= policy.motor_out_twr, f"{policy.motor_out_twr:.2f} with one motor out ({lifting} of {sel.rotors} rotors lifting)",
                            f"{twr_mo:.2f}", twr_mo / policy.motor_out_twr))
    if req.tethered():
        # on ground power (DECISIONS.md section 2): the hover inside the policy's share of the tether's power, and the pack alone the
        # reserve that brings the aircraft down; they stand in for endurance and range, which the ground supply and the tether set
        budget_w = (req.tether_power_w or 0.0) * policy.tether_power_fraction
        checks.append(Check("tether_power", hs.pack_w <= budget_w, f"hover within {policy.tether_power_fraction * 100:.0f} % of the tether's {req.tether_power_w:g} W",
                            f"{hs.pack_w:.0f} W at hover" if math.isfinite(hs.pack_w) else f"hover power {BEYOND_PACK}", budget_w / max(hs.pack_w, 1e-9)))
        checks.append(Check("tether_reserve", mission.hover_min >= policy.tether_reserve_min, f"{policy.tether_reserve_min:g} min of hover on the pack alone",
                            f"{mission.hover_min:.1f} min", mission.hover_min / max(policy.tether_reserve_min, 1e-9)))
    else:
        if req.endurance_min:
            checks.append(Check("endurance", mission.hover_min >= req.endurance_min, f"{req.endurance_min:g} min", f"{mission.hover_min:.1f} min hover", mission.hover_min / req.endurance_min))
        if req.range_km:
            checks.append(Check("range", mission.range_km >= req.range_km, f"{req.range_km:g} km {'one way' if req.one_way else 'round trip'}", f"{mission.range_km:.1f} km", mission.range_km / req.range_km))
    if policy.min_climb_rate_ms > 0.0:  # a floor of 0 (an allowed override) asks no climb, so no check carries a distance to it
        checks.append(Check("climb", climb >= policy.min_climb_rate_ms, f"{policy.min_climb_rate_ms:g} m/s", f"{climb:.1f} m/s", climb / policy.min_climb_rate_ms))
    if sel.motor_spec.max_current_a:
        frac = hs.pack_current_a / sel.rotors / sel.motor_spec.max_current_a
        checks.append(Check("motor_thermal", frac <= policy.hover_current_fraction_max, f"hover under {policy.hover_current_fraction_max*100:.0f} % of motor rating ({dm.thermal_origin.split(':')[0]})",
                            f"{frac*100:.0f} %" if math.isfinite(frac) else f"hover current {BEYOND_PACK}", policy.hover_current_fraction_max / max(frac, 1e-9)))
    else:  # no current rating: the check is not proved either way, named in the warnings, and the Monte Carlo does not sample it (ENG-146)
        checks.append(Check("motor_thermal", True, f"hover under {policy.hover_current_fraction_max*100:.0f} % of motor rating ({dm.thermal_origin.split(':')[0]})",
                            f"{sel.motor_spec.name} states no current rating", 1.0, unverified=True))
    if hs.duty is not None:
        checks.append(Check("throttle_headroom", hs.duty <= policy.max_duty_hover, f"hover duty under {policy.max_duty_hover:.2f}",
                            f"{hs.duty:.2f}" if math.isfinite(hs.duty) else f"no duty holds hover: the hover current is {BEYOND_PACK}", policy.max_duty_hover / max(hs.duty, 1e-9)))
    if req.sub_250g:
        checks.append(Check("sub_250g", ac.takeoff_mass_g < 250, "under 250 g", f"{ac.takeoff_mass_g:.0f} g", 250 / max(ac.takeoff_mass_g, 1e-9)))
    if req.max_dimension_mm:
        span = asm.geometry.footprint_mm
        checks.append(Check("max_dimension", span <= req.max_dimension_mm, f"span under {req.max_dimension_mm:g} mm", f"{span:.0f} mm", req.max_dimension_mm / max(span, 1e-9)))
    # frame takeoff rating: manufacturer figure when stated, policy estimate otherwise (the proof labels which)
    if sel.frame is not None:
        rating = sel.frame.max_takeoff_mass_g or policy.frame_mtow_ref_g * (sel.frame.wheelbase_mm / 1000.0 / policy.wheelbase_ref_m) ** policy.frame_mtow_exponent
        src = "rated" if sel.frame.max_takeoff_mass_g else "estimated"
        checks.append(Check("frame_rating", ac.takeoff_mass_g <= rating, f"frame {src} for {rating:.0f} g", f"{ac.takeoff_mass_g:.0f} g all-up", rating / max(ac.takeoff_mass_g, 1e-9)))
    pack_frac = (sel.battery.mass_g or 0.0) * sel.packs_total / max(ac.takeoff_mass_g, 1e-9)
    checks.append(Check("pack_fraction", pack_frac <= policy.max_pack_mass_fraction, f"battery under {policy.max_pack_mass_fraction*100:.0f} % of all-up mass", f"{pack_frac*100:.0f} %", policy.max_pack_mass_fraction / max(pack_frac, 1e-9)))
    # pack must be able to deliver
    checks.append(Check("pack_power", math.isfinite(mission.hover_min), "pack can supply hover power", "ok" if math.isfinite(mission.hover_min) else "pack cannot supply it", 1.0 if math.isfinite(mission.hover_min) else 0.0))

    # ---- cost
    items_air: list[tuple[str, float]] = [(sel.battery.id, sel.packs_total)]
    if sel.powertrain:
        items_air.append((sel.powertrain.id, sel.rotors))
        if sel.powertrain.prop is None:
            items_air.append((sel.prop.id, sel.rotors / max(sel.prop.units_per_pack or 0, 1)))
    else:
        items_air.append((sel.prop.id, sel.rotors / max(sel.prop.units_per_pack or 0, 1)))
        items_air.append((sel.motor.id, sel.rotors))  # type: ignore[union-attr]
        if sel.stack:
            items_air.append((sel.stack.id, 1))
        else:
            items_air.append((sel.esc.id, sel.esc_units))  # type: ignore[union-attr]
    if sel.fc and not sel.stack:
        items_air.append((sel.fc.id, 1))
    if sel.frame:
        items_air.append((sel.frame.id, 1))
    for _role, c in sel.avionics.items():
        items_air.append((c.id, 1))
    unpacked = [sel.prop.id] if sel.prop.units_per_pack is None and not (sel.powertrain and sel.powertrain.prop is not None) else []
    cost_air, unknown = _cost_of(cat, [(cid, q) for cid, q in items_air if cid not in unpacked])
    unknown += unpacked  # a listing's price is per pack: with no stated pack size the propellers' line stays unpriced
    unk_air = list(unknown)
    cost_ground, unk_g = _cost_of(cat, [(c.id, 1) for c in sel.ground_kit.values()])
    cost_fleet, unk_f = _cost_of(cat, [(c.id, 1) for c in sel.fleet.values()])
    unknown += unk_g + unk_f
    ws_unpriced: list[str] = []

    cost_workshop = 0.0
    if req.budget_usd and req.budget_scope.workshop:  # WSH-014: the shop that builds this candidate, priced from the catalogue's tools
        from ..outputs.wiring import pack_lead_current
        from ..outputs.workshop import workshop_cost_estimate

        stand_g = stand_thrust(ac.rotor, ac.pack).thrust_g  # what the shop's thrust stand carries on this propeller (WSH-010); None: unverified
        lead_a = None if asm.pack_current is None else pack_lead_current(hs.pack_current_a, asm.pack_current.current_a, policy)  # the wiring's pack lead
        cost_workshop, ws_unpriced = workshop_cost_estimate(sel.cells, lead_a, stand_g, ac.takeoff_mass_g, sel.rotors,
                                                            ac.wheelbase_mm, req.quantity, req.technicians, policy, cat, pack_cells=sel.battery.cells)
        unknown += [f"workshop: {n}" for n in ws_unpriced]
        ws_unpriced = [f"workshop: {n}" for n in ws_unpriced]
    if req.budget_usd:
        in_scope = ((cost_air if req.budget_scope.aircraft else 0.0) + (cost_ground if req.budget_scope.ground_kit else 0.0)
                    + ((cost_fleet + cost_workshop) if req.budget_scope.workshop else 0.0))
        got = f"${in_scope:,.0f}" + (f" (incl. workshop ${cost_workshop:,.0f})" if req.budget_scope.workshop and cost_workshop else "")
        # ENG-159: a part in the scope without a price is no free part. The priced parts above the budget fail it; within it, the
        # check is unverified and the build names the parts it could not price (CLAUDE.md rule 5)
        scope_unpriced = ((unk_air if req.budget_scope.aircraft else []) + (unk_g if req.budget_scope.ground_kit else [])
                          + ((unk_f + ws_unpriced) if req.budget_scope.workshop else []))
        within = in_scope <= req.budget_usd
        if scope_unpriced and within:
            got += f" for the priced parts; {len(scope_unpriced)} without a price"
        checks.append(Check("budget", within, f"${req.budget_usd:,.0f}", got, req.budget_usd / max(in_scope, 1e-9),
                            unverified=bool(scope_unpriced) and within))

    # ---- reliability
    part_rel: dict[str, float] = {}
    comps = [("propeller", sel.prop), ("battery", sel.battery)]
    comps.append(("powertrain", sel.powertrain) if sel.powertrain else ("motor", sel.motor))
    if sel.stack:
        comps.append(("stack", sel.stack))
    else:
        if sel.esc:
            comps.append(("esc", sel.esc))
        if sel.fc:
            comps.append(("flight_controller", sel.fc))
    if sel.frame:
        comps.append(("frame", sel.frame))
    comps += list(sel.avionics.items())
    for role, c in comps:
        if c is None:
            continue
        part_rel[role] = reliability_index(c, cat, policy)[0]
    if sel.frame is None:
        part_rel["frame"] = policy.frame_spec_reliability
    rel = sum(part_rel.values()) / max(len(part_rel), 1)
    # margin factor: how far the build sits from its limits
    margin = min(1.0, (twr_d / mt) - 0.0) if mt else 1.0
    rel_build = rel * (0.85 + 0.15 * min(1.0, max(0.0, margin - 1.0)))

    # ---- proofs (tip Mach computed once here and shared with the result, ENG-034, PHY-012): the tips run fastest on a full pack, so at
    # the full-throttle point at full charge, and the advancing tip meets the cruise airspeed besides (PHY-029)
    v_full = ac.pack.ocv(1.0)
    ft_tip = ft if math.isclose(v_pol, v_full) else full_throttle(ac, rho, v_full)
    v_air_cruise = v_cruise + policy.wind_ms(wind) * (policy.headwind_fraction_one_way if req.one_way else policy.headwind_fraction_round_trip)
    tip = ac.rotor.tip_mach(rho, v_full, speed_of_sound_ms(req.temperature_c), (ft_tip.rpm or 0.0, ft_tip.rpm_source), airspeed_ms=v_air_cruise)
    prf = compat_proofs(asm, req, policy, rho, tip_mach=(tip[0], tip[1], v_air_cruise), ft=ft, cruise_speed_ms=v_cruise)

    # ---- confidence
    policy_mass = sum(m.mass_g for m in asm.mass_table if m.provenance == "policy")
    p_cruise, _, _ = cruise_power_w(ac, rho, v_cruise + policy.wind_ms(wind) * (policy.headwind_fraction_one_way if req.one_way else policy.headwind_fraction_round_trip), ac.takeoff_mass_g)
    drag = 0.5 * rho * (v_cruise + policy.wind_ms(wind)) ** 2 * ac.cd_a_m2
    parasite_share = min(0.9, drag * (v_cruise + policy.wind_ms(wind)) / max(p_cruise, 1e-9))
    nominal = {
        "twr_derated": twr_d, "hover_min": mission.hover_min if math.isfinite(mission.hover_min) else 0.0,
        "cruise_min": mission.cruise_min if math.isfinite(mission.cruise_min) else 0.0, "range_km": energy_range_km,
        "climb_ms": climb, "policy_mass_share": policy_mass / max(ac.takeoff_mass_g, 1e-9), "parasite_share": parasite_share,
        "avionics_power_share": ac.continuous_w / max(hs.pack_w, 1e-9), "hover_duty": hs.duty or 0.0,
        "cruise_authority": cruise_auth, "cruise_drag_share": drag_n / max(t_cruise_req, 1e-9),
    }
    if sel.motor_spec.max_current_a:  # without a rating no thermal check is sampled (ENG-146)
        nominal["hover_current_fraction"] = hs.pack_current_a / sel.rotors / sel.motor_spec.max_current_a
    if spool is not None:  # every sample flies no farther than the spool (ENG-149)
        nominal["range_cap_km"] = spool.length_m / 1000.0
    unc = dict(asm.uncertainties)
    unc["power"] = mission.uncertainty
    if req.tethered():  # the samples carry the hover power against the tether's share and the pack's own minutes against the reserve
        nominal["hover_power_w"] = hs.pack_w if math.isfinite(hs.pack_w) else 0.0
    reqs = {"min_twr": mt, "endurance_min": 0.0 if req.tethered() else req.endurance_min or 0.0, "range_km": 0.0 if req.tethered() else req.range_km or 0.0,
            "tether_power_w": (req.tether_power_w or 0.0) * policy.tether_power_fraction if req.tethered() else 0.0,
            "tether_reserve_min": policy.tether_reserve_min if req.tethered() else 0.0,
            "min_climb_ms": policy.min_climb_rate_ms, "hover_current_fraction_max": policy.hover_current_fraction_max,
            "sub_250": 1.0 if req.sub_250g else 0.0, "auw_g": ac.takeoff_mass_g, "max_duty": policy.max_duty_hover if hs.duty is not None else 0.0,
            "min_cruise_authority": dm.cruise_authority_floor}
    conf = confidence_eval(nominal, unc, reqs, policy, seed=policy.monte_carlo_seed if seed is None else seed)

    warnings = list(dm.notes) + list(asm.notes) + list(mission.notes) + list(plan.notes) + ceiling_notes
    if req.tethered():
        warnings.append(f"tethered: the flight time is the ground supply's; the hover draws {hs.pack_w:.0f} W of the tether's {req.tether_power_w:g} W, and "
                        f"the pack alone hovers {mission.hover_min:.1f} min, the reserve to come down and land when the ground power fails")
    if unknown:
        warnings.append("no US-shipping price in the catalogue for: " + ", ".join(unknown))
    if sel.frame is None:
        warnings.append("no off-the-shelf frame in the catalogue fits; a frame specification is emitted instead")
    if conf.flagged and not conf.refused:
        warnings.append(f"confidence {conf.score*100:.0f} % is below the {policy.confidence_flag_below*100:.0f} % flag line; dominant inputs: {', '.join(conf.dominant_inputs) or 'n/a'}")

    cand = Candidate(sel, asm, mission, checks, prf, cost_air, cost_ground, cost_fleet, unknown, rel_build, part_rel, conf,
                     twr_d, twr_p, climb, ceiling, maxpay, 0.0, warnings, dm.as_dict(), cruise_auth, dm.mission_minutes,
                     v_cruise, v_origin, speed_notes, tip[0], tip[1], full_throttle=ft)
    cand.cost_workshop = cost_workshop  # WSH-014: the shop priced for this candidate when the budget scope asks for it
    cand.range_notes = range_notes
    cand.tip_full_throttle, cand.tip_airspeed_ms = ft_tip, v_air_cruise
    cand.cost_items = {"aircraft": len(items_air), "ground_kit": len(sel.ground_kit), "fleet": len(sel.fleet)}
    cand.unpriced = {"aircraft": unk_air, "ground_kit": list(unk_g), "fleet": list(unk_f)}
    return cand


# ----------------------------------------------------------------------------- enumerate
def layouts_for(req: RequirementSet) -> list[tuple[str, int]]:
    """The layouts the search tries for a request, as (layout, rotors): a hexa alone for motor-out tolerance or a hexa pin, a quad
    alone for a quad pin, else the quad then the hexa."""
    if req.motor_out_tolerance or req.layout == Layout.HEXA:
        return [("hexa", 6)]
    if req.layout == Layout.QUAD:
        return [("quad", 4)]
    return [("quad", 4), ("hexa", 6)]


def _props_for_motor(cat: Catalogue, motor: Motor) -> list[Propeller]:
    """The catalogue's propellers the motor may turn: inside the range its manufacturer states, or up to a maximum stated alone, else
    at a size one of its thrust tables was measured at; none without either. The mount or bore must fit the motor."""
    out = []
    for p in cat.of(Category.PROPELLER):
        if motor.prop_max_in is not None:  # a stated range, or a maximum stated alone (KDE's 'Up to 8"'): any propeller up to it
            low = motor.prop_min_in if motor.prop_min_in is not None else 0.0
            if not (low - 1e-9 <= p.diameter_in <= motor.prop_max_in + 1e-9):
                continue
        elif motor.thrust_tables:
            if not any(abs(t.prop_diameter_in - p.diameter_in) < 0.15 for t in motor.thrust_tables):
                continue
        else:
            continue  # no evidence this motor turns this prop
        if p.mount and motor.prop_mount and p.mount != motor.prop_mount:
            continue
        if p.bore_mm and motor.shaft_mm and abs(p.bore_mm - motor.shaft_mm) > 0.2 and not p.mount:
            continue
        out.append(p)
    return out


def _cells_range(motor: Motor, req: RequirementSet) -> list[int]:
    lo, hi = motor.cells_min or 2, motor.cells_max or (motor.cells_min or 6)
    cells = list(range(lo, hi + 1))
    if req.cells:
        cells = [c for c in cells if c == req.cells]
    return cells


def _escs_for(cat: Catalogue, policy: Policy, req: RequirementSet, rotors: int, motor: Motor, prop: Propeller, v_nom: float, cells: int) -> list[tuple[ESC | None, Stack | None]]:
    """Standalone ESC (one per arm, or a multi-channel board: 4-in-1 for a quad, dual-channel units for any layout, ENG-064)
    or a stack (FC+ESC) that the cell count and the layout allow. Returns options as (esc, stack); the current each must carry is
    the battery's (`_esc_need_a`), applied per battery. A standalone ESC that states no channel count is never planned (the boards
    the rotors take are unknown); a sourced one always states it (REQUIRED_FIELDS)."""
    opts: list[tuple[ESC | None, Stack | None]] = []
    for e in cat.of(Category.ESC):
        if not isinstance(e, ESC):
            continue
        if (e.cells_min and cells < e.cells_min) or (e.cells_max and cells > e.cells_max):
            continue
        if e.channels is None:
            continue
        if e.channels == 4 and rotors != 4:
            continue  # a 4-in-1 cannot drive a hexa
        opts.append((e, None))
    if rotors == 4:
        for s in cat.of(Category.STACK):
            e = s.esc
            if (e.cells_min and cells < e.cells_min) or (e.cells_max and cells > e.cells_max):
                continue
            if not _fc_ok(s.fc, req, rotors):
                continue
            opts.append((None, s))
    return opts


def _esc_need_a(cat: Catalogue, policy: Policy, req: RequirementSet, rotors: int, motor: Motor, prop: Propeller, bat: Battery, rho: float,
                headroom: float, packs: int = 1, series: int = 1) -> float:
    """The continuous current an ESC channel must carry on this battery, `packs` of it in parallel: the full-throttle current the
    ratings read (`performance.rating_current`: at full charge on that pack, an upper estimate on this propeller, the same figure the
    build's 'Motor current to ESC' proof reads) with the ESC headroom the proof reads (`headroom`, the derived margin); 0 when
    nothing gives a current (the proof then says so). Packs in parallel divide the pack's resistance, so the current rises with
    them."""
    pack, _notes, _default = build_pack(bat, packs, policy, req.temperature_c, series)
    ru, _unc, _rnotes = build_rotor_unit(cat, motor, prop, pack.v_nom, policy, rho)
    return (rating_for(motor, prop, ru, pack, rotors, policy, rho).current_a or 0.0) * (1.0 + headroom)


def _esc_carries(esc: ESC | None, stack: Stack | None, need_a: float) -> bool:
    """The option's ESC (the stack's where it is a stack) is rated for at least need_a continuous."""
    unit = stack.esc if stack is not None else esc
    return unit is not None and unit.cont_current_a >= need_a


def _esc_takes(esc: ESC | None, stack: Stack | None, bat: Battery, policy: Policy, series: int = 1) -> bool:
    """The pack's voltage from empty to full charge crosses no bound of the supply window the option's ESC states (the proof 'Pack
    voltage to ESC' reads the same figures); an ESC that states no bound on a side is not refused on that side."""
    unit = stack.esc if stack is not None else esc
    if unit is None:
        return True
    lo, hi = pack_window(bat if series == 1 else bat.model_copy(update={"cells": bat.cells * series}), policy)
    return range_holds(lo, hi, unit.input_v_min, unit.input_v_max) is not False


def pin_tolerance_in(pin_in: float, policy: Policy) -> float:
    """Tolerance around a pinned propeller size, by class (ENG-105)."""
    return policy.prop_pin_tolerance_large_in if pin_in >= policy.prop_pin_large_threshold_in else policy.prop_pin_tolerance_small_in


def screen_thrust_n(ac, policy: Policy, rho: float) -> float:
    """The quick thrust gate's figure (ENG-103): one rotor's thrust from `full_throttle` at the policy voltage, the same figure the
    candidate's checks read once it is evaluated (PHY-012)."""
    return full_throttle(ac, rho, twr_voltage(ac, policy)).thrust_per_rotor_n


def _pack_minutes(req: RequirementSet, policy: Policy) -> float | None:
    """The hover minutes the pack itself must fly: the endurance asked, or on a tether the policy's reserve (the flight time is the
    ground supply's)."""
    return policy.tether_reserve_min if req.tethered() else req.endurance_min


def _energy_hopeless(ac, req: RequirementSet, policy: Policy, rho: float, reserve_pct: float) -> bool:
    """A pack whose energy cannot cover the endurance even at ideal (figure of merit 1) hover power is skipped (ENG-103 pruning)."""
    minutes = _pack_minutes(req, policy)
    if not minutes:
        return False
    t_total = ac.takeoff_mass_g / 1000.0 * G
    p_ideal = ac.rotors * (t_total / ac.rotors) * math.sqrt(t_total / ac.rotors / (2.0 * rho * ac.rotor.prop.disk_area_m2))
    usable_wh = ac.pack.energy_wh * (1.0 - reserve_pct / 100.0)
    return usable_wh / max(p_ideal, 1e-9) * 60.0 < minutes


def _without_board(sel: Selection) -> Selection:
    """The selection without its power distribution board, and without the regulators picked beside the board's outputs (they are
    picked again for the outputs that remain): the ESC runs meet the pack in a harness the workshop builds."""
    return replace(sel, avionics={role: part for role, part in sel.avionics.items() if role != "pdb" and not role.startswith("regulator_")},
                   ground_kit=dict(sel.ground_kit), fleet=dict(sel.fleet))


def _energy_ratio(asm: Assembled, req: RequirementSet, policy: Policy, rho: float) -> float:
    """How much of the endurance and the range asked the assembled aircraft's pack flies, the smaller of the two shares, by the
    cruise speed and the mission simulation `evaluate` runs for it (no proofs, no confidence): 1 or more when the pack covers both,
    infinite when neither is asked. The search's screen for a catalogue with more capacity classes than it evaluates. A fibre spool
    shorter than the range is no shortage of the pack and is left to the evaluation."""
    minutes = _pack_minutes(req, policy)
    km = None if req.tethered() else req.range_km  # a tethered aircraft holds over its station: the pack flies no range
    if not minutes and not km:
        return math.inf
    ac = asm.aircraft
    v_cruise, _origin, _notes = choose_cruise_speed(ac, req, policy, rho)
    dm = margins_mod.derive(req, policy, cruise_speed_kmh=v_cruise * 3.6)
    pol = margins_mod.apply(policy, dm, req.wind.value)
    mission = simulate(ac, pol, req.altitude_m, req.temperature_c, v_cruise, pol.wind_ms(req.wind.value), bool(req.one_way), dm.reserve_pct,
                       return_empty=bool(req.return_empty))
    shares = [mission.hover_min / minutes] if minutes else []
    if km:
        shares.append(mission.range_km / km)
    return min(s for s in shares) if all(math.isfinite(s) for s in shares) else 0.0


def finish_selection(cat: Catalogue, policy: Policy, req: RequirementSet, sel: Selection) -> list[str]:
    """Per-candidate picks that depend on the propulsion: fleet charger (ENG-073), the PDB for the pack's cells (ENG-150), the GPS for
    the candidate's flight controller (ENG-141) and stand-alone regulators (ENG-054)."""
    notes: list[str] = []
    ch = pick_charger(cat, policy, sel.battery, req.objective)
    if ch is not None:
        sel.fleet["charger"] = ch
    if "pdb" in sel.avionics:
        pdb = pick_pdb(cat, policy, sel.string_battery, req.objective)
        if pdb is not None:
            sel.avionics["pdb"] = pdb
    if "gps" in sel.avionics:
        firmware, listed = sel.firmware(req), sel.firmware_listed()
        gps = pick_gps(cat, policy, sel.fc_spec, req.objective, firmware, listed)
        if gps is not None and gps.id != sel.avionics["gps"].id:
            sel.avionics["gps"] = gps
            notes.append(gps_note(gps, sel.fc_spec, firmware, listed))
    pdb = sel.avionics.get("pdb")  # a PDB not rated for the pack's cells feeds no rail (ENG-150)
    outputs = board_outputs(sel.esc_spec, sel.fc_spec, pdb if pdb is not None and (getattr(pdb, "cells_max", None) or 0) >= sel.cells else None)
    regs, r_notes = add_regulators(cat, policy, sel.avionics, outputs, sel.string_battery, req.objective)
    sel.avionics.update(regs)
    notes += r_notes
    return notes


def _published_thrust_g(motor: Motor, prop: Propeller) -> float:
    """Largest published thrust at this propeller diameter (0 when the motor has no table there)."""
    best = 0.0
    for t in motor.thrust_tables:
        if abs(t.prop_diameter_in - prop.diameter_in) < 0.15:
            best = max(best, max(p.thrust_g for p in t.points))
    return best


def _rotor_proxy(cat: Catalogue, policy: Policy, req: RequirementSet, motor: Motor, prop: Propeller) -> tuple[Any, float, float, float]:
    """(rotor unit, pack voltage, air density, thrust in newtons) of this motor on this propeller at the motor's top cell count (3.7 V a
    cell, the lipo nominal the search's voltages use). The thrust is what the motor can drive: above the power its rated current draws on
    that pack, the thrust a propeller makes at that power, power growing as thrust to the 3/2 (momentum theory), so a 1200 KV motor on a
    20 in propeller ranks by the thrust it can make, not the one its windings would burn at. (None, v, rho, 0) when the model cannot run.
    A ranking proxy for the beam alone, never a figure of a build: the build's own rotor unit decides."""
    cells = motor.cells_max or motor.cells_min
    rho = air_density(req.altitude_m, req.temperature_c)
    v = (cells or 0) * 3.7
    if not cells:
        return None, v, rho, 0.0
    try:
        ru, _unc, _notes = build_rotor_unit(cat, motor, prop, v, policy, rho)
        thrust_n, _ = ru.max_thrust_n(rho, v)
        if not thrust_n or not math.isfinite(thrust_n) or thrust_n <= 0:
            return None, v, rho, 0.0
        if motor.max_current_a:
            at_max = ru.state_for_thrust(thrust_n, rho, v).pack_w
            if at_max and math.isfinite(at_max) and at_max > motor.max_current_a * v:
                thrust_n *= (motor.max_current_a * v / at_max) ** (2.0 / 3.0)
    except (ValueError, ZeroDivisionError, ArithmeticError, TypeError):
        return None, v, rho, 0.0
    return ru, v, rho, thrust_n


def _modelled_thrust_g(cat: Catalogue, policy: Policy, req: RequirementSet, motor: Motor, prop: Propeller) -> float:
    """The thrust in grams the motor can drive on this propeller at its top cell count (`_rotor_proxy`); 0 when the model cannot run."""
    return _rotor_proxy(cat, policy, req, motor, prop)[3] / 9.80665 * 1000.0


def _efficiency_g_w(ru: Any, rho: float, v: float, thrust_n: float) -> float:
    """Grams of thrust per watt from the pack at `thrust_n`, by the rotor unit; 0 when it cannot say."""
    try:
        w = ru.state_for_thrust(thrust_n, rho, v).pack_w
    except (ValueError, ZeroDivisionError, ArithmeticError, TypeError):
        return 0.0
    return thrust_n / 9.80665 * 1000.0 / w if w and math.isfinite(w) and w > 0 else 0.0


def _beam(cat: Catalogue, policy: Policy, req: RequirementSet, rotors: int,
          propulsion: list[tuple[Motor, Propeller, Powertrain | None]],
          proxies: dict[tuple[str, str], tuple[Any, float, float, float]] | None = None,
          grounded: list[tuple[Motor, Propeller]] | None = None,
          figureless: list[tuple[Motor, Propeller]] | None = None) -> list[tuple[Motor, Propeller, Powertrain | None]]:
    """Keep the policy's beam of motor + propeller combinations per propeller diameter (ENG-103), three times over, each ranking then by
    the objective. By lift: thrust per unit of propulsion mass, the thrust the motor can drive at its top cell count by the rotor model (a
    table measured on this propeller is the model's own figure; a published thrust at this diameter only where the model cannot run),
    so every pair stands on one basis. By efficiency: grams per watt at one reference thrust for the class, the median of the class's
    thrusts over the request's thrust-to-weight floor (where a build of a typical pair at that floor hovers), among the pairs that make
    that thrust with the floor's margin. Lift alone drops the efficient pairs a range request needs, and efficiency at each pair's own
    thrust would favour the pairs too weak to lift. By lightness: the lightest pairs that still carry what the request states (its
    cargo, mission equipment and tether) at the floor, the airframe counted at `AIRFRAME_SHARE` times the propulsion's own mass; the
    aircraft is sized to the mission (DECISIONS.md section 5), and neither other ranking keeps a small pair that is enough for a small
    mission. Every diameter class survives; only the weaker duplicates inside a class are dropped. `search_beam_per_class = 0` keeps everything. `proxies` holds the rotor proxies of the pairs already ranked in this
    search, by motor and propeller id, so the layouts of one request model each pair once.

    A pair whose derated thrust is under the weight of its own motor and propeller at the request's thrust-to-weight floor builds no
    aircraft, whatever is added to it (a heavy-lift motor on a 3 in propeller): it is left out and named in `grounded`. A pair with
    no thrust figure at all (no table of the motor at the propeller's size, and no coefficient model) is left out too and named in
    `figureless`: no pack gives it thrust."""
    k = policy.search_beam_per_class
    if k <= 0:
        return propulsion
    twr = max(margins_mod.thrust_floor(req, policy), 1.0)
    # a pair is grounded at the wind's floor, the least any aircraft flies at; a thrust-to-weight the request asks beyond it ranks the
    # pairs and leaves them in, so a figure none reaches is still refused with the highest one a build reaches
    ground = max(policy.min_twr(req.wind.value), 1.0)
    carried_g = (req.payload_kg + req.equipment_kg) * 1000.0 + ((req.tether_m or 0.0) * (req.tether_g_per_m or 0.0) if req.tethered() else 0.0)
    classes: dict[float, list] = {}
    for m, p, pt in propulsion:
        classes.setdefault(round(p.diameter_in, 1), []).append((m, p, pt))
    out = []
    for combos in classes.values():
        rows = []
        for c in combos:
            m, p, pt = c
            unit_mass = (pt.mass_g if pt else (m.mass_g or 0.0)) + (p.mass_g_each or p.mass_g or 0.0)
            key = (m.id, p.id)
            if proxies is not None and key in proxies:
                ru, v, rho, thrust_n = proxies[key]
            else:
                ru, v, rho, thrust_n = _rotor_proxy(cat, policy, req, m, p)
                if proxies is not None:
                    proxies[key] = (ru, v, rho, thrust_n)
            thrust_g = thrust_n / 9.80665 * 1000.0 or _published_thrust_g(m, p)
            if thrust_g <= 0.0:  # no figure measured at this size and no coefficient model: no pack gives thrust either
                if figureless is not None:
                    figureless.append((m, p))
                continue
            if thrust_g * policy.thrust_derate < unit_mass * ground:  # it cannot lift its own motor and propeller with the margin
                if grounded is not None:
                    grounded.append((m, p))
                continue
            comp = pt or m
            tie = -(cat.unit_price(comp.id) or 1e9) if req.objective == Objective.CHEAP else reliability_index(comp, cat, policy)[0]
            rows.append((c, ru, v, rho, thrust_n, round(thrust_g / max(unit_mass, 1e-9), 1), tie, unit_mass, thrust_g))
        made = [r[4] for r in rows if r[4] > 0]
        ref = median(made) / twr if made else 0.0
        effs = [round(_efficiency_g_w(r[1], r[3], r[2], ref), 2) if r[1] is not None and ref > 0 and r[4] >= ref * twr else 0.0 for r in rows]
        by_lift = [r[0] for r in sorted(rows, key=lambda r: (r[5], r[6]), reverse=True)[:k]]
        by_eff = [r[0] for r, e in sorted(zip(rows, effs, strict=True), key=lambda x: (x[1], x[0][6]), reverse=True)[:k] if e > 0]
        # the lightest pairs whose derated thrust carries the request's own load and the airframe their propulsion implies at the floor
        able = [r for r in rows if r[8] * policy.thrust_derate * rotors >= twr * (rotors * r[7] * AIRFRAME_SHARE + carried_g)]
        by_light = [r[0] for r in sorted(able, key=lambda r: (r[7], -r[6]))[:k]]
        kept = by_lift + [c for c in by_eff if not any(c is d for d in by_lift)]
        out += kept + [c for c in by_light if not any(c is d for d in kept)]
    return out


def _battery_classes(policy: Policy, req: RequirementSet, cat: Catalogue, bats: list[Battery], cells: int | None = None) -> list[tuple[Battery, int]]:
    """Smallest-first packs of `cells` in series, one per capacity class (best by the objective inside the class), each as (battery,
    batteries in series); the search evaluates the policy's count of them (`search_batteries_per_cells`, ENG-103), every class where
    the catalogue holds no more than that, else from the first that can fly the mission's energy (`enumerate_candidates`). Where the catalogue holds a battery of that cell count, the packs are
    those batteries, one each; where it holds none, each class is the fewest identical batteries in series that make the count (two
    6S for 12S before three 4S; DECISIONS.md section 9), never more than the policy's `search_series_max` in one string. `cells`
    None: every battery given is one pack."""
    if cells is not None and any(b.cells == cells for b in bats):
        bats = [b for b in bats if b.cells == cells]
    groups: dict[int, dict[int, list[Battery]]] = {}
    for b in bats:
        if cells is not None and (not b.cells or cells % b.cells):
            continue
        series = 1 if cells is None else cells // b.cells
        if policy.search_series_max > 0 and series > policy.search_series_max:
            continue  # a longer string than the search builds (policy search_series_max): five 2S batteries are no 10S pack in practice
        groups.setdefault(round(b.capacity_mah / 500.0), {}).setdefault(series, []).append(b)
    chosen: list[tuple[Battery, int]] = []
    for key in sorted(groups):
        series = min(groups[key])
        chosen.append((_choose(cat, policy, groups[key][series], req.objective), series))
    return chosen


def enumerate_candidates(cat: Catalogue, policy: Policy, req: RequirementSet, max_batteries: int | None = None,
                         max_candidates: int | None = None, seed: int | None = None) -> tuple[list[Candidate], list[str]]:
    """All evaluated candidates (feasible or not) and the reasons whole branches were skipped; every candidate's confidence draws
    the same samples, from `seed`, by default the policy's monte_carlo_seed.

    `max_candidates` is the caller's budget (ENG-107); when it stops the search the last entry of the
    skipped list says so, so a refusal never pretends the catalogue was exhausted. `max_batteries`
    overrides the policy's capacity classes per cell count when given."""
    rho = air_density(req.altitude_m, req.temperature_c)
    cands: list[Candidate] = []
    skipped: list[str] = []
    min_twr = margins_mod.thrust_floor(req, policy)  # the wind's floor, or the request's own thrust-to-weight after the derate
    # a pair well short of the wind's floor is tried on one pack and left: more pack only weighs more. Short of a thrust-to-weight
    # the request asks, every pack is tried: a larger one sags less and may make more thrust for its weight, and a figure none
    # reaches is refused with the highest one any reaches
    short_of = 0.0 if margins_mod.asks_thrust(req, policy) else min_twr * 0.8
    cargo_g = (req.payload_kg + req.equipment_kg) * 1000.0  # what the frame estimate carries beyond the propulsion: cargo and mission equipment
    dm0 = margins_mod.derive(req, policy)
    if max_batteries is not None:
        policy = policy.model_copy(update={"search_batteries_per_cells": max_batteries})

    motors: list[Motor] = list(cat.of(Category.MOTOR))
    powertrains: list[Powertrain] = list(cat.of(Category.POWERTRAIN))
    fcs = [f for f in cat.of(Category.FLIGHT_CONTROLLER)]
    batteries = list(cat.of(Category.BATTERY))

    plan_cache: dict[tuple[int, bool, str | None], AvionicsPlan] = {}
    props_cache: dict[str, list[Propeller]] = {}
    esc_cache: dict[tuple, list] = {}
    fc_cache: dict[tuple, FlightController | None] = {}
    frame_cache: dict[tuple, Frame | None] = {}
    bat_cache: dict[int, list[tuple[Battery, int]]] = {}
    boards = [s for s in cat.of(Category.STACK) if isinstance(s, Stack) and s.integrated()]  # ENG-140: boards that carry a receiver or VTX

    def plan_for(rotors: int, need_pdb: bool, stack: Stack | None = None) -> AvionicsPlan:
        """The avionics plan of a candidate; a stack that carries its own receiver or VTX has a plan of its own (ENG-140)."""
        board = stack if stack is not None and stack.integrated() else None
        k = (rotors, need_pdb, board.id if board is not None else None)
        if k not in plan_cache:
            plan_cache[k] = plan_avionics(cat, req, policy, rotors, need_pdb, board)
        return plan_cache[k]

    def props_for(m: Motor) -> list[Propeller]:
        if m.id not in props_cache:
            props_cache[m.id] = _props_for_motor(cat, m)
        return props_cache[m.id]

    def escs_for(rotors, motor, prop, v_nom, cells):
        k = (rotors, motor.id, prop.id, cells)
        if k not in esc_cache:
            esc_cache[k] = _escs_for(cat, policy, req, rotors, motor, prop, v_nom, cells)
        return esc_cache[k]

    need_cache: dict[tuple, float] = {}

    def esc_need(rotors, motor, prop, bat, packs=1, series=1):
        k = (rotors, motor.id, prop.id, bat.id, packs, series)
        if k not in need_cache:
            need_cache[k] = _esc_need_a(cat, policy, req, rotors, motor, prop, bat, rho, dm0.esc_headroom, packs, series)
        return need_cache[k]

    twins_seen: set[tuple] = set()  # the two-pack twins evaluated, each once whichever single-pack option leads to it

    def fc_for(rotors, cells):
        k = (rotors, cells)
        if k not in fc_cache:
            opts = [f for f in fcs if _fc_ok(f, req, rotors) and (f.cells_max is None or f.cells_min is None or (f.cells_min <= cells <= f.cells_max))]
            if req.flies_autopilot() or rotors == 6 or req.motor_out_tolerance:
                # the mission flies ArduPilot or PX4: a controller that lists one of them before one that lists no firmware at all
                # (whose firmware proofs are UNVERIFIED), by objective inside the tier
                opts = [f for f in opts if {"ardupilot", "px4"} & {x.lower() for x in f.firmware_support}] or opts
            fc_cache[k] = _choose(cat, policy, opts, req.objective)
        return fc_cache[k]

    def frame_for(rotors, prop, motor, mount, auw_est):
        k = (rotors, prop.id, motor.id, mount, int(auw_est / 250.0))
        if k not in frame_cache:
            frame_cache[k] = _frame_for(cat, policy, req, rotors, prop, motor, mount, auw_est)
        return frame_cache[k]

    def bats_for(cells):
        if cells not in bat_cache:
            bat_cache[cells] = _battery_classes(policy, req, cat, sorted(batteries, key=lambda b: b.capacity_mah), cells)
        return bat_cache[cells]

    def budget_hit() -> bool:
        if max_candidates is not None and len(cands) >= max_candidates:
            if not skipped or not skipped[-1].startswith("candidate budget"):
                skipped.append(f"candidate budget of {max_candidates} reached; the search stopped before exhausting the catalogue")
            return True
        return False

    def full(layout, rotors, motor, prop, pt, sel, opt_plan, fin_notes, bat, series, bat_words, esc, stack, fc, frame, options, takeoff_g) -> Candidate:
        """One selection evaluated in full and filed, with its two-pack twin when only the energy fails (ENG-032)."""
        c = evaluate(cat, policy, req, sel, opt_plan, seed=seed)
        c.warnings += fin_notes
        cands.append(c)
        first = c
        # no board in the catalogue carries this pack or these currents (DECISIONS.md section 9): the same aircraft with its ESC runs
        # spliced to the pack leads in a harness the workshop builds. The candidate with the board stays, infeasible, so a refusal can
        # name it; the harness one goes on (its regulators picked again: the board's own outputs are gone)
        board = sel.avionics.get("pdb")
        harness: str | None = None  # the note of a build whose runs are a harness; its two-pack twin is one too
        if board is not None and PDB_PROOFS & set(c.failing()):
            why = "; ".join(f"{p.interface}: {p.result}" + (f" ({p.margin})" if p.margin else "") for p in c.proofs
                            if p.state == ProofState.FAIL and f"compatibility: {p.interface}" in PDB_PROOFS)
            harness = (f"no power distribution board in the catalogue carries this build ({board.name}: {why}): the ESC runs are spliced to the "
                       "pack leads in a harness built in the workshop, each run sized in the wiring list")
            sel = _without_board(sel)
            fin_notes = [*finish_selection(cat, policy, req, sel), harness]
            c = evaluate(cat, policy, req, sel, opt_plan, seed=seed)
            c.warnings += fin_notes
            cands.append(c)
            first.lighten()  # the candidate with the board has given the harness its reason
        # parallel packs (ENG-032): when only energy fails (the confidence refusal that comes with it does not
        # count, nor a radio link short of the farthest point, which no pack changes) and the mass fraction allows, try 2P
        energy_only = set(c.failing()) - {"confidence"} - {f"compatibility: {i}" for i in LINK_INTERFACES}
        if not c.feasible and energy_only and energy_only <= {"range", "endurance"} and sel.packs_parallel == 1:
            frac2 = (bat.mass_g or 0.0) * series * 2 / (takeoff_g + (bat.mass_g or 0.0) * series)
            if frac2 <= policy.max_pack_mass_fraction:
                # two packs in parallel halve the pack's resistance, so the full-throttle current and the ESC the proof
                # asks for rise: the twin keeps this option where its ESC carries the two-pack current with the headroom,
                # else takes the first option of this battery's list, in its order, that does; with none it is skipped
                twin = (esc, stack, fc, frame, opt_plan)
                moved = False  # the twin takes another option's ESC
                need2 = esc_need(rotors, motor, prop, bat, 2, series) if not pt else 0.0
                if not pt and not _esc_carries(esc, stack, need2):
                    hit = next(((e, st, f, fr, op) for _h, _r, e, st, f, fr, op in options if _esc_carries(e, st, need2)), None)
                    if hit is None:
                        skipped.append(f"{layout} {prop.diameter_in:g} in {motor.name} on {bat_words} x2: no ESC with the "
                                       f"{dm0.esc_headroom * 100:.0f} % headroom over its {need2 / (1.0 + dm0.esc_headroom):.1f} A "
                                       "full-throttle current at full charge on two packs")
                    twin, moved = hit or twin, hit is not None
                e2, st2, fc2, fr2, op2 = twin
                seen_key = (layout, rotors, None if pt else motor.id, prop.id, bat.id, series, pt.id if pt else None, e2.id if e2 else None,
                            st2.id if st2 else None, fc2.id if fc2 else None, fr2.id if fr2 else None)
                carried = pt is not None or _esc_carries(e2, st2, need2)
                if carried and seen_key not in twins_seen:  # another single-pack option may already have led to this twin
                    twins_seen.add(seen_key)
                    if moved:
                        sel2 = Selection(layout=layout, rotors=rotors, motor=None if pt else motor, prop=prop, battery=bat, esc=e2, fc=fc2,
                                         stack=st2, powertrain=pt, frame=fr2, packs_parallel=2, packs_series=series, avionics=dict(op2.aircraft),
                                         ground_kit=dict(op2.ground_kit), integrated=tuple(op2.integrated))
                        if harness is not None:  # two packs draw no less: the board that could not carry one pack's build carries none of two
                            sel2 = _without_board(sel2)
                        notes2 = finish_selection(cat, policy, req, sel2) + ([harness] if harness is not None else [])
                    else:
                        sel2 = replace(sel, packs_parallel=2, avionics=dict(sel.avionics), ground_kit=dict(sel.ground_kit), fleet=dict(sel.fleet))
                        notes2 = fin_notes
                    c2 = evaluate(cat, policy, req, sel2, op2, seed=seed)
                    c2.warnings += notes2
                    unit2 = st2 if st2 is not None else e2
                    c2.warnings.append("two packs in parallel (2P): a single pack met the thrust margin but not the energy"
                                       + (f"; on the {unit2.name}, which carries the two-pack full-throttle current with the headroom"
                                          if moved and unit2 is not None else ""))
                    cands.append(c2)
                    c2.lighten()
        c.lighten()  # filed and done with here: a rejected candidate keeps only what a refusal reads of it
        return c

    tol = pin_tolerance_in(req.prop_size_in, policy) if req.prop_size_in else None

    proxies: dict[tuple[str, str], tuple[Any, float, float, float]] = {}  # the beam's rotor proxies, one per pair for every layout
    for layout, rotors in layouts_for(req):
        propulsion: list[tuple[Motor, Propeller, Powertrain | None]] = []
        for m in motors:
            for p in props_for(m):
                if tol is not None and abs(p.diameter_in - req.prop_size_in) > tol + 1e-9:
                    continue
                propulsion.append((m, p, None))
        for pt in powertrains:
            if pt.prop is not None:
                if tol is not None and abs(pt.prop.diameter_in - req.prop_size_in) > tol + 1e-9:
                    continue
                propulsion.append((pt.motor, pt.prop, pt))
            else:  # integrated unit sold without a propeller: pick catalogue props in its range (ENG-063)
                for p in props_for(pt.motor):
                    if tol is not None and abs(p.diameter_in - req.prop_size_in) > tol + 1e-9:
                        continue
                    propulsion.append((pt.motor, p, pt))
        if tol is not None:  # a pinned size: the motors no propeller is ever paired with are named, so a refusal says what is missing (CAT-064)
            for m in motors:
                if m.prop_max_in is None and not m.thrust_tables:
                    skipped.append(f"{layout} {req.prop_size_in:g} in {m.name}: the motor states neither a propeller range nor a test table, so no "
                                   "propeller is paired with it")
        if not propulsion:
            skipped.append(f"{layout}: no motor + propeller combination in the catalogue")
            continue
        grounded: list[tuple[Motor, Propeller]] = []
        figureless: list[tuple[Motor, Propeller]] = []
        propulsion = _beam(cat, policy, req, rotors, propulsion, proxies, grounded, figureless)
        for m, p in grounded:
            skipped.append(f"{layout} {p.diameter_in:g} in {m.name}: the pair lifts less than its own motor and propeller at the thrust margin")
        for m, p in figureless:
            skipped.append(f"{layout} {p.diameter_in:g} in {m.name}: no thrust figure in the catalogue for this propeller")

        for motor, prop, pt in propulsion:
            if budget_hit():
                return cands, skipped
            for cells in _cells_range(motor, req):
                bats = bats_for(cells)
                if not bats:
                    skipped.append(f"{layout} {prop.diameter_in:g} in {motor.name}: no {cells}S battery in the catalogue")
                    continue
                v_nom = cells * {"lipo": 3.7, "lihv": 3.8, "liion": 3.6, "semisolid": 3.7, "life": 3.2}[bats[0][0].chemistry]
                esc_opts = [(None, None)] if pt else escs_for(rotors, motor, prop, v_nom, cells)
                if not esc_opts:
                    skipped.append(f"{layout} {prop.diameter_in:g} in {motor.name} {cells}S: no ESC for {cells}S on {rotors} rotors in the catalogue")
                    continue
                plan = plan_for(rotors, rotors > 4)
                if plan.missing and not any(not plan_for(rotors, rotors > 4, s).missing for s in boards):
                    # no board's own receiver or VTX completes the plan either (ENG-140): a part no board supplies is missing or unpaired
                    skipped.append(f"{req.control_system.value}: {plan.why_missing()}")
                    return cands, skipped
                # More capacity classes than the search evaluates (policy search_batteries_per_cells): a pack the mission's own cruise
                # and energy simulation finds short of the endurance or range asked (`_energy_ratio` under 1) is passed over without an
                # evaluation, so the classes evaluated start at the first that can fly the mission, not at the smallest in the catalogue
                n_classes = policy.search_batteries_per_cells
                probing = 0 < n_classes < len(bats)
                counted = 0
                closest = (False, 0.0)  # the pack passed over that came closest: one that keeps the thrust margin first, then the larger share of the mission
                passed_over: tuple | None = None  # that pack's selection, with what `full` needs
                for bat, series in bats:
                    if budget_hit():
                        break
                    bat_words = bat.name if series == 1 else f"{series} x {bat.name} in series"
                    if pt:
                        bat_opts = esc_opts
                    else:  # the ESCs that carry this battery's full-throttle current with the policy headroom (the proof's figure)
                        need_a = esc_need(rotors, motor, prop, bat, 1, series)
                        in_window = [(e, st) for e, st in esc_opts if _esc_takes(e, st, bat, policy, series)]
                        if not in_window:
                            skipped.append(f"{layout} {prop.diameter_in:g} in {motor.name} on {bat_words}: no ESC whose stated supply window holds the pack's "
                                           "voltage from empty to full charge")
                            continue
                        bat_opts = [(e, st) for e, st in in_window if _esc_carries(e, st, need_a)]
                        if not bat_opts:
                            skipped.append(f"{layout} {prop.diameter_in:g} in {motor.name} on {bat_words}: no ESC with the {dm0.esc_headroom * 100:.0f} % headroom "
                                           f"over its {need_a / (1.0 + dm0.esc_headroom):.1f} A full-throttle current at full charge")
                            continue
                    options = []
                    unplanned: list[str] = []
                    for esc, stack in bat_opts:
                        fc = None
                        if stack is None:
                            fc = fc_for(rotors, cells)
                            if fc is None:
                                break
                        opt_plan = plan_for(rotors, rotors > 4, stack)
                        if opt_plan.missing:  # ENG-140: only a board that carries the missing part completes this plan
                            unplanned.append(opt_plan.why_missing())
                            continue
                        mount = stack.fc.mount_mm if stack else (fc.mount_mm if fc else None)
                        auw_est = (motor.mass_g or 0) * rotors * AIRFRAME_SHARE + (bat.mass_g or 0) * series + cargo_g + 200
                        frame = frame_for(rotors, prop, motor, mount, auw_est)
                        unit = stack or esc
                        rel = reliability_index(unit, cat, policy)[0] if unit else 0.0
                        price = cat.unit_price(unit.id) if unit else None
                        options.append((frame is not None, rel if req.objective != Objective.CHEAP else -(price or 1e9), esc, stack, fc, frame, opt_plan))
                    if not options:
                        cs_name = req.control_system.value if req.control_system is not None else "the control system"
                        if unplanned:
                            skipped.append(f"{cs_name}: {'; '.join(dict.fromkeys(unplanned))}")
                        else:
                            skipped.append(f"{layout} {rotors} rotors: no flight controller suits {cs_name}")
                        break
                    options.sort(key=lambda o: (o[0], o[1]), reverse=True)
                    broke = evaluated = False  # the options loop ended on a break; a selection of this battery was evaluated in full
                    twr_quick = math.inf
                    for has_frame, _, esc, stack, fc, frame, opt_plan in options[:2]:
                        sel = Selection(layout=layout, rotors=rotors, motor=None if pt else motor, prop=prop, battery=bat,
                                        esc=esc, fc=fc, stack=stack, powertrain=pt, frame=frame, packs_series=series,
                                        avionics=dict(opt_plan.aircraft), ground_kit=dict(opt_plan.ground_kit), integrated=tuple(opt_plan.integrated))
                        fin_notes = finish_selection(cat, policy, req, sel)
                        try:
                            asm_quick = assemble(cat, sel, req, policy, rho)
                        except MissingFigure as e:  # a record past the sourced gate lacks a mass the build counts: never taken as zero (ENG-146)
                            skipped.append(f"{layout} {prop.diameter_in:g} in {motor.name}: {e}")
                            continue
                        t_max_n = screen_thrust_n(asm_quick.aircraft, policy, rho)
                        w_n = asm_quick.aircraft.takeoff_mass_g / 1000.0 * G
                        if t_max_n <= 0:  # no figure measured on this propeller and no coefficient model: no pack gives thrust either
                            skipped.append(f"{layout} {prop.diameter_in:g} in {motor.name}: no thrust figure in the catalogue for this propeller")
                            twr_quick = 0.0
                            broke = True
                            break
                        twr_quick = t_max_n * policy.thrust_derate * rotors / w_n
                        if probing:
                            share = _energy_ratio(asm_quick, req, policy, rho)
                            if share < 1.0:  # short of the mission: passed over, the closest one kept
                                if (twr_quick >= min_twr, share) >= closest:
                                    closest = (twr_quick >= min_twr, share)
                                    passed_over = (layout, rotors, motor, prop, pt, sel, opt_plan, fin_notes, bat, series, bat_words, esc, stack, fc, frame, options,
                                                   asm_quick.aircraft.takeoff_mass_g)
                                broke = True
                                break
                        elif _energy_hopeless(asm_quick.aircraft, req, policy, rho, dm0.reserve_pct) and twr_quick >= short_of:
                            skipped.append(f"{layout} {prop.diameter_in:g} in {motor.name} {bat_words}: pack too small for {req.endurance_min:g} min even at ideal hover power")
                            broke = True
                            break
                        full(layout, rotors, motor, prop, pt, sel, opt_plan, fin_notes, bat, series, bat_words, esc, stack, fc, frame, options, asm_quick.aircraft.takeoff_mass_g)
                        evaluated = True
                        if twr_quick < short_of:
                            broke = True
                            break  # heavier packs only make it worse
                        if has_frame:
                            broke = True
                            break  # one framed option per battery is enough; a spec-frame fallback only when no frame fits
                    if broke and twr_quick < short_of:
                        break
                    if probing and evaluated:
                        counted += 1
                        if counted >= n_classes:
                            break
                if probing and counted == 0 and passed_over is not None and not budget_hit():
                    # no class flies the mission's energy on this pair: the pack passed over that came closest is evaluated, so the pair
                    # leaves a candidate with its numbers, and its two-pack twin is tried
                    full(*passed_over)
    return cands, skipped


# The search's estimate of an airframe from its propulsion, before a frame is chosen: frame, ESCs and wiring add this share to the
# motors' own mass. It picks the frame class a candidate is offered and the pairs the beam keeps as light enough; no figure of a
# build reads it.
AIRFRAME_SHARE = 1.6
PDB_PROOFS = frozenset({"compatibility: PDB to battery", "compatibility: Current to PDB"})  # a board failing either gives way to a harness


# The score's weights for the best-reliable objective, and the confidence term's weight under each objective (the tie band reads it).
# `mass` sizes the aircraft to the mission (DECISIONS.md section 5): full for a candidate of the lightest feasible aircraft's size, up to
# ONE_SIZE times its take-off mass, and past that ONE_SIZE times the lightest mass over the candidate's own
SCORE_WEIGHTS = {"reliability": 0.45, "confidence": 0.20, "cost": 0.15, "performance_margin": 0.10, "mass": 0.30}
ONE_SIZE = 1.5  # aircraft up to this many times the lightest feasible take-off mass are one size: mass decides nothing between them
CHEAP_CONFIDENCE_WEIGHT = 0.01
# The checks a near tie is ranked by (ENG-145, DECISIONS.md section 5): those that measure what the aircraft can do, in the words the
# result names them with. Never the pack's share of the mass (pack_fraction, whose margin dead mass beside the pack raises), a check
# that passes or fails with no distance to a limit (pack_power), a constraint the aircraft meets (frame rating, size, mass class,
# budget) or a compatibility proof's rating margin (the ESC's current headroom is a proof, never a check).
CAPABILITY_CHECKS = {"thrust_to_weight": "thrust-to-weight", "climb": "climb", "cruise_authority": "cruise authority", "endurance": "endurance",
                     "range": "range", "motor_thermal": "motor thermal", "throttle_headroom": "throttle headroom at hover"}


def rank(cands: list[Candidate], policy: Policy, objective: Objective, mission_class: str = "training",
         endurance_req: float | None = None, range_req: float | None = None) -> list[Candidate]:
    """Feasible candidates by score; every candidate's score terms are recorded for the why-not explanation (ENG-122). Candidates
    whose scores lie within the sampling error of the leader's (`near_tie`) are a near tie the Monte Carlo cannot order: they lead the
    ranking in the order of the stated rule (`tie_key`: the capability margins both carry, then mass, then cost), each carrying the tie
    (ENG-145)."""
    feas = [c for c in cands if c.feasible]
    if not feas:
        return []
    priced = [c for c in feas if not c.unpriced.get("aircraft")]
    cmax = max((c.cost_aircraft for c in priced), default=0.0) or 1.0
    lightest_g = min(c.asm.aircraft.takeoff_mass_g for c in feas)  # the lightest aircraft that flies the mission with every margin
    for c in feas:
        # the candidate's own full-throttle point (PHY-012, at the request's density), so the ranking's hover fraction is the build's
        tmax_n = c.full_throttle.thrust_per_rotor_n
        hover_frac = (c.asm.aircraft.takeoff_mass_g / 1000.0 * G / c.sel.rotors) / max(tmax_n * policy.thrust_derate, 1e-9)
        in_band = policy.hover_throttle_target_min <= hover_frac <= policy.hover_throttle_target_max
        band_weight = 0.15 if mission_class != "training" else 0.05
        band_term = 1.0 if in_band else max(0.0, 1.0 - abs(hover_frac - 0.5) * 2.0)
        # performance margin over what was asked, capped so the engine does not chase giant packs
        margins = []
        if endurance_req:
            margins.append(min(1.5, c.mission.hover_min / endurance_req) / 1.5)
        if range_req:
            margins.append(min(1.5, c.mission.range_km / range_req) / 1.5)
        perf_term = sum(margins) / len(margins) if margins else 0.5
        unpriced_n = len(c.unpriced.get("aircraft", []))
        if objective == Objective.CHEAP:
            # a candidate with an aircraft part without a price ranks after every fully priced one: its cost is not known to be low
            penalty = (1e6 if c.reliability < policy.reliability_floor_cheap else 0.0) + (1e6 if unpriced_n else 0.0)
            c.score = -(c.cost_aircraft + penalty) + CHEAP_CONFIDENCE_WEIGHT * c.confidence.score
            c.score_terms = {"cost_usd": round(c.cost_aircraft, 2), "below_reliability_floor": c.reliability < policy.reliability_floor_cheap,
                             "unpriced_parts": unpriced_n, "confidence": round(c.confidence.score, 3), "reliability": round(c.reliability, 3)}
        else:
            w = SCORE_WEIGHTS
            terms = {"reliability": w["reliability"] * c.reliability, "confidence": w["confidence"] * c.confidence.score,
                     # a cost resting on missing prices earns no cost credit (ENG-159)
                     "cost": w["cost"] * (1.0 - c.cost_aircraft / cmax) if not unpriced_n else 0.0, "performance_margin": w["performance_margin"] * perf_term,
                     "hover_band": band_weight * band_term,
                     # sized to the mission: a candidate past one size of the lightest feasible aircraft gives up this term in proportion
                     "mass": w["mass"] * min(1.0, ONE_SIZE * lightest_g / max(c.asm.aircraft.takeoff_mass_g, 1e-9))}
            c.score = sum(terms.values())
            c.score_terms = {k: round(v, 4) for k, v in terms.items()}
            c.score_terms.update({"reliability_raw": round(c.reliability, 3), "confidence_raw": round(c.confidence.score, 3),
                                  "cost_usd": round(c.cost_aircraft, 2), "hover_fraction": round(hover_frac, 3),
                                  "takeoff_mass_g": round(c.asm.aircraft.takeoff_mass_g, 1), "lightest_feasible_g": round(lightest_g, 1)})
    feas.sort(key=lambda c: c.score, reverse=True)
    return near_tie(feas, policy, CHEAP_CONFIDENCE_WEIGHT if objective == Objective.CHEAP else SCORE_WEIGHTS["confidence"])


def score_band(a: Candidate, b: Candidate, policy: Policy, weight: float) -> float:
    """The sampling error of two candidates' score difference: their confidence terms are pass fractions p of n =
    policy.monte_carlo_samples samples each, so the difference's standard error is weight x sqrt(v_a / n + v_b / n), each variance
    v = p (1 - p) at least (n - 1) / n^2, that of one sample in n (a pass fraction of 0 or 1 is itself a sample and keeps a band);
    policy.score_tie_z of them (a two-sided 95 % interval at 1.96) is the band within which the sample cannot order them."""
    n = max(policy.monte_carlo_samples, 1)
    least = (n - 1) / (n * n)
    var = sum(max(c.confidence.score * (1.0 - c.confidence.score), least) / n for c in (a, b))
    return policy.score_tie_z * weight * math.sqrt(var)


def tie_checks(group: list[Candidate]) -> list[str]:
    """The capability checks (CAPABILITY_CHECKS) every candidate of a near tie carries: the tie compares those alone, so a check one
    build carries and another does not decides nothing."""
    names = set(CAPABILITY_CHECKS)
    for c in group:
        names &= {k.name for k in c.checks}
    return sorted(names)


def tie_margins(c: Candidate, checks: list[str]) -> list[tuple[float, str]]:
    """The candidate's margins on `checks`, smallest first, each with its check's name."""
    return sorted((k.margin, k.name) for k in c.checks if k.name in checks)


def tie_key(c: Candidate, checks: list[str]) -> tuple:
    """The deterministic order of a near tie (ENG-145, DECISIONS.md section 5): the margins of the capability checks the tied builds
    all carry (`tie_checks`), from the smallest up, the larger leading (the build farther from its binding limit), then the lighter
    take-off mass, then the lower aircraft cost."""
    return (tuple(-m for m, _name in tie_margins(c, checks)), c.asm.aircraft.takeoff_mass_g, c.cost_aircraft)


def near_tie(ranked: list[Candidate], policy: Policy, weight: float) -> list[Candidate]:
    """The ranking with its near tie resolved: every candidate whose score lies within the sampling error of the leader's
    (`score_band`, the leader being the top score) is in the tie; they lead in `tie_key` order and each carries the tie (its members
    with their scores and bands to the leader, the leader and its score, the checks compared, the key that decided between the first
    two and the second, whose figures the build's note names beside its own), the rest follow by score. A ranking with no other
    candidate inside the band is returned as it is."""
    if len(ranked) < 2:
        return ranked
    lead = ranked[0]
    group = [c for c in ranked if lead.score - c.score <= score_band(lead, c, policy, weight)]
    if len(group) < 2:
        return ranked
    checks = tie_checks(group)
    group.sort(key=lambda c: tie_key(c, checks))
    first, second = group[0], group[1]
    ka, kb = tie_key(first, checks), tie_key(second, checks)
    if ka[0] != kb[0]:
        i = next(j for j, (x, y) in enumerate(zip(ka[0], kb[0])) if x != y)
        decided = CAPABILITY_CHECKS[tie_margins(first, checks)[i][1]]
    else:
        decided = "mass" if ka[1] != kb[1] else ("cost" if ka[2] != kb[2] else "the order found")
    tie = {"members": [c.sel for c in group], "scores": [c.score for c in group], "bands": [score_band(lead, c, policy, weight) for c in group],
           "lead": lead.sel, "lead_score": lead.score, "checks": checks, "decided_by": decided, "runner_up": second, "z": policy.score_tie_z,
           "samples": policy.monte_carlo_samples}
    for c in group:
        c.tie = tie
    rest = [c for c in ranked if all(c is not g for g in group)]
    return group + rest
