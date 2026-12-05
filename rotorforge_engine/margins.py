"""Margins derived from the aircraft's design lifetime and mission profile.

A margin insures something: the thrust floor insures the ability to hold a hover in
gusts, the thermal fraction insures a motor's life over hundreds of flights, the reserve
insures the pack over hundreds of cycles, ESC headroom insures against cumulative heat.
When the design lifetime is one flight, or the mission is a transit with little
hovering, some of that insurance protects nothing, and the engine releases it — openly,
with the origin of every derived value recorded on the result.

The physics never changes here. Only the floors do.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .policy import Policy
from .schema import RequirementSet


@dataclass
class DerivedMargins:
    reserve_pct: float
    hover_floor: float  # thrust-to-weight floor applied to the hover/takeoff phases
    hover_floor_origin: str
    cruise_authority_floor: float
    thermal_fraction_max: float  # allowed hover current / motor continuous rating
    thermal_origin: str
    esc_headroom: float
    pack_reused: bool
    single_flight: bool
    hover_share: float
    gust_ms: float
    mission_minutes: float
    ambient_derate: float = 1.0  # factor applied to the thermal fraction for ambient above the rating reference (ENG-030)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "single_flight": self.single_flight, "pack_reused": self.pack_reused, "reserve_pct": self.reserve_pct,
            "hover_floor": self.hover_floor, "hover_floor_origin": self.hover_floor_origin,
            "cruise_authority_floor": self.cruise_authority_floor, "thermal_fraction_max": round(self.thermal_fraction_max, 3),
            "thermal_origin": self.thermal_origin, "esc_headroom": self.esc_headroom, "hover_share": self.hover_share,
            "gust_ms": self.gust_ms, "mission_minutes": round(self.mission_minutes, 1), "ambient_derate": round(self.ambient_derate, 3),
        }


def thrust_floor(req: RequirementSet, policy: Policy) -> float:
    """The thrust-to-weight floor on derated thrust that the request sets before any mission relief: the wind's floor, or the
    request's own thrust-to-weight (published static thrust over take-off weight) times the derate when that is higher."""
    return max(policy.min_twr(req.wind.value), (req.thrust_to_weight or 0.0) * policy.thrust_derate)


def asks_thrust(req: RequirementSet, policy: Policy) -> bool:
    """Whether the request's own thrust-to-weight, after the derate, is above the wind's floor: the floor is then the request's."""
    return (req.thrust_to_weight or 0.0) * policy.thrust_derate > policy.min_twr(req.wind.value)


def estimate_mission_minutes(req: RequirementSet, policy: Policy, hover_share: float, cruise_speed_kmh: float | None = None) -> float:
    """Time in the air implied by the request: transit from range and cruise speed over the share of the mission not spent at hover
    (a share under 1, never clamped), else the policy's mission_minutes_default.

    `cruise_speed_kmh` is the speed the build actually flies (user, range-optimal or class default)."""
    if req.endurance_min:
        return float(req.endurance_min)
    v = cruise_speed_kmh or req.cruise_speed_kmh or policy.cruise_speed_kmh_default[req.mission_class.value]
    if req.range_km:
        if hover_share >= 1.0:
            raise ValueError(f"a hover share of {hover_share:g} leaves no transit: the share is of the whole mission, under 1")
        transit = req.range_km / max(v, 1e-9) * 60.0 * (1.0 if req.one_way else 2.0)
        return transit / (1.0 - hover_share)
    return policy.mission_minutes_default


def thermal_fraction(minutes: float, policy: Policy) -> float:
    """Per-flight heat: the share of the continuous rating that stays safe for a flight of N minutes (policy curve)."""
    xs = [p[0] for p in policy.thermal_fraction_by_minutes]
    ys = [p[1] for p in policy.thermal_fraction_by_minutes]
    return float(np.interp(minutes, xs, ys))


def cumulative_heat_fraction(minutes: float, policy: Policy) -> float:
    """Allowed current fraction for a reusable airframe from a first-order thermal model (ENG-132).

    Winding temperature rise follows dT(t) = dT_rated * f^2 * (1 - exp(-t / tau)) for a current
    fraction f of the continuous rating. The fraction that reaches the allowed rise exactly at the
    end of the flight is sqrt(allowed / (rated * (1 - exp(-t/tau)))), capped at 1. Longer flights
    allow less; very short flights allow the full rating.
    """
    t = max(minutes, 0.0) * 60.0
    heat = 1.0 - math.exp(-t / max(policy.motor_thermal_time_constant_s, 1e-9))
    if heat <= 1e-9:
        return 1.0
    return min(1.0, math.sqrt(policy.motor_temp_rise_allowed_c / (policy.motor_temp_rise_rated_c * heat)))


def ambient_derate(temperature_c: float, policy: Policy) -> float:
    """Factor on the allowed current fraction for ambient above the rating reference (ENG-030): 1 at or below it."""
    above = max(0.0, temperature_c - policy.motor_rating_reference_c)
    return max(0.0, 1.0 - policy.motor_thermal_derate_per_10c * above / 10.0)


def derive(req: RequirementSet, policy: Policy, cruise_speed_kmh: float | None = None) -> DerivedMargins:
    notes: list[str] = []
    single = req.single_flight
    reused = bool(req.pack_reused) if req.pack_reused is not None else not single
    hover_share = req.hover_share if req.hover_share is not None else policy.hover_share_default[req.mission_class.value]
    minutes = estimate_mission_minutes(req, policy, hover_share, cruise_speed_kmh)

    # reserve: the user's number if set; otherwise the single-flight default when the pack is not reused
    asked = req.reserve_pct if req.reserve_pct is not None else policy.reserve_pct_default  # the policy's default when none is asked (ENG-158)
    if req.reserve_was_set() or reused:
        reserve = asked
    else:
        reserve = policy.single_flight_reserve_pct
        notes.append(f"pack not reused: landing reserve {reserve:g} % (policy single_flight_reserve_pct) instead of {asked:g} %")

    # hover floor: the profile's wind floor when the mission hovers; the transit floor when it does not
    wind_floor = policy.min_twr(req.wind.value)
    if hover_share < policy.hover_share_threshold and not req.precision_landing:
        hover_floor = min(wind_floor, policy.min_twr_transit)
        origin = f"transit mission (hover share {hover_share:.2f} < {policy.hover_share_threshold:.2f}, no precision landing): policy min_twr_transit"
        notes.append("transit mission: hover-authority floor relaxed to the take-off floor; cruise authority governs")
    else:
        hover_floor = wind_floor
        origin = f"hover/landing phases in {req.wind.value} wind: profile floor"
    # the thrust-to-weight the request is flown for is a requirement: it holds on a transit mission too, and it has no upper limit
    asked_floor = (req.thrust_to_weight or 0.0) * policy.thrust_derate
    if asked_floor > hover_floor:
        origin = (f"the request's thrust-to-weight {req.thrust_to_weight:g} on published thrust, {asked_floor:.2f} after the derate "
                  f"({policy.thrust_derate:g}): above the {hover_floor:g} of the {'transit mission' if hover_floor < wind_floor else req.wind.value + ' wind'}")
        notes.append(f"thrust-to-weight floor {asked_floor:.2f} on derated thrust: the request asks {req.thrust_to_weight:g} on published thrust")
        hover_floor = asked_floor

    # thermal: per-flight heat always; for a reusable airframe also the cumulative heat model and the profile cap
    per_flight = thermal_fraction(minutes, policy)
    amb = ambient_derate(req.temperature_c, policy)
    if single:
        thermal = per_flight
        t_origin = f"single flight of ~{minutes:.0f} min: per-flight heat only (policy thermal_fraction_by_minutes)"
        notes.append(f"single-flight airframe: motor thermal limit {thermal * amb:.2f} of rating for a {minutes:.0f} min flight; cumulative life not a factor")
    else:
        heat = cumulative_heat_fraction(minutes, policy)
        cap = policy.hover_current_fraction_max
        thermal = min(per_flight, heat, cap)
        binding = "per-flight curve" if thermal == per_flight else ("cumulative heat model" if thermal == heat else "profile cap")
        t_origin = (f"reusable: min(per-flight {per_flight:.2f}, heat model {heat:.2f} for {minutes:.0f} min "
                    f"[rise {policy.motor_temp_rise_allowed_c:g} of {policy.motor_temp_rise_rated_c:g} C, tau {policy.motor_thermal_time_constant_s:g} s], "
                    f"profile cap {cap:.2f}) -> {binding}")
    if amb < 1.0:
        thermal *= amb
        t_origin += f"; x{amb:.2f} for {req.temperature_c:g} C ambient ({policy.motor_thermal_derate_per_10c * 100:g} % per 10 C above {policy.motor_rating_reference_c:g} C)"
        notes.append(f"ambient {req.temperature_c:g} C: motor continuous rating derated to {amb * 100:.0f} %")

    esc_headroom = min(policy.esc_headroom, policy.esc_headroom_single_flight) if single else policy.esc_headroom
    gust = req.gust_ms if req.gust_ms is not None else policy.wind_ms(req.wind.value) * policy.gust_factor
    return DerivedMargins(
        reserve_pct=reserve, hover_floor=hover_floor, hover_floor_origin=origin, cruise_authority_floor=policy.min_cruise_authority,
        thermal_fraction_max=thermal, thermal_origin=t_origin, esc_headroom=esc_headroom, pack_reused=reused, single_flight=single,
        hover_share=hover_share, gust_ms=gust, mission_minutes=minutes, ambient_derate=amb, notes=notes,
    )


def apply(policy: Policy, dm: DerivedMargins, wind: str) -> Policy:
    """A policy copy carrying the derived floors so every downstream check uses them."""
    key = {"calm": "min_twr_calm", "moderate": "min_twr_moderate", "strong": "min_twr_strong"}[wind]
    return policy.model_copy(update={key: dm.hover_floor, "hover_current_fraction_max": dm.thermal_fraction_max, "esc_headroom": dm.esc_headroom})
