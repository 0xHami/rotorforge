"""Mission performance of a configured aircraft: hover, cruise, range, climb, ceiling.

Forward flight uses Glauert's induced-velocity relation so cruise power is computed,
not assumed. The pack is discharged step by step so sag, spool payout and continuous
avionics draw all show up in the endurance figure.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..policy import Policy
from .atmosphere import G, air_density, altitude_for_density
from .battery import PackModel
from .rotor import RotorUnit


@dataclass
class Aircraft:
    rotors: int
    rotor: RotorUnit
    pack: PackModel
    empty_mass_g: float  # everything except cargo and the fibre itself (spool canister included)
    cargo_g: float = 0.0
    fibre_mass_g: float = 0.0  # fibre that pays out during the mission
    fibre_g_per_m: float = 0.0
    avionics_w: float = 0.0  # continuous: FC, RX, VTX, camera, sensors
    compute_w: float = 0.0  # continuous: onboard computer
    cd_a_m2: float = 0.01
    wheelbase_mm: float = 0.0
    prop_in: float = 0.0

    @property
    def takeoff_mass_g(self) -> float:
        return self.empty_mass_g + self.cargo_g + self.fibre_mass_g

    @property
    def continuous_w(self) -> float:
        return self.avionics_w + self.compute_w


@dataclass
class HoverState:
    mass_g: float
    thrust_per_rotor_n: float
    pack_w: float
    pack_current_a: float
    rpm: float | None
    duty: float | None
    mode: str
    uncertainty: float
    notes: list[str] = field(default_factory=list)


@dataclass
class MissionResult:
    hover_min: float
    cruise_min: float
    range_km: float  # achievable at the reserve, with the mission profile (one-way or round trip)
    cruise_power_w: float
    hover_power_w: float
    hover_current_a: float
    landing_cell_v: float
    energy_used_wh: float
    mode: str
    uncertainty: float
    notes: list[str] = field(default_factory=list)


def hover_state(ac: Aircraft, rho: float, mass_g: float | None = None) -> HoverState:
    m = ac.takeoff_mass_g if mass_g is None else mass_g
    t_per = m / 1000.0 * G / ac.rotors
    st = ac.rotor.state_for_thrust(t_per, rho, ac.pack.v_nom)
    pack_w = st.pack_w * ac.rotors + ac.continuous_w
    return HoverState(m, t_per, pack_w, pack_w / ac.pack.v_nom, st.rpm, st.duty, st.mode, st.uncertainty, st.notes)


def induced_velocity_forward(thrust_n: float, rho: float, disk_area: float, v: float, alpha: float) -> float:
    """Glauert: v_i = v_h^2 / sqrt((v cos a)^2 + (v sin a + v_i)^2), fixed-point iterated."""
    v_h = math.sqrt(max(thrust_n, 0.0) / (2.0 * rho * disk_area))
    vi = v_h
    for _ in range(60):
        vi_new = v_h * v_h / math.sqrt((v * math.cos(alpha)) ** 2 + (v * math.sin(alpha) + vi) ** 2)
        if abs(vi_new - vi) < 1e-6:
            vi = vi_new
            break
        vi = 0.5 * (vi + vi_new)
    return vi


def cruise_power_w(ac: Aircraft, rho: float, v_air_ms: float, mass_g: float) -> tuple[float, float, list[str]]:
    """Total pack power in level flight at airspeed v_air_ms. Returns (watts, uncertainty, notes)."""
    w = mass_g / 1000.0 * G
    drag = 0.5 * rho * v_air_ms**2 * ac.cd_a_m2
    t_total = math.hypot(w, drag)
    alpha = math.atan2(drag, w)
    t_per = t_total / ac.rotors
    area = ac.rotor.prop.disk_area_m2
    v_h = math.sqrt(t_per / (2.0 * rho * area))
    vi = induced_velocity_forward(t_per, rho, area, v_air_ms, alpha)
    ratio = (vi + v_air_ms * math.sin(alpha)) / v_h  # forward-flight ideal power / static ideal power
    st = ac.rotor.state_for_thrust(t_per, rho, ac.pack.v_nom)
    p = st.pack_w * ratio * ac.rotors + ac.continuous_w
    unc = math.hypot(st.uncertainty, 0.15)  # drag-area estimate adds ~15 %
    return p, unc, st.notes


def _discharge(ac: Aircraft, policy: Policy, power_fn, reserve_frac: float, steps: int = 100, cargo_until_m: float | None = None):
    """Integrate the pack from full to the reserve. power_fn(mass_g, distance_m) -> (W, ground speed m/s).

    `cargo_until_m`: when set, the cargo is carried only until this distance (released at the far
    end of a round trip, ENG-031). Returns (minutes, distance_m, energy_wh, landing_cell_v, max_current_a).
    """
    pack = ac.pack
    soc = 1.0
    d_soc = (1.0 - reserve_frac) / steps
    t_s = 0.0
    dist = 0.0
    e_wh = 0.0
    fibre_left = ac.fibre_mass_g
    i_max = 0.0
    last_i = 0.0
    last_mass, last_pv = None, None  # the power depends on mass only; a constant-mass leg costs one evaluation (ENG-103)
    for _ in range(steps):
        cargo = ac.cargo_g if (cargo_until_m is None or dist < cargo_until_m) else 0.0
        mass = ac.empty_mass_g + cargo + fibre_left
        if last_mass is not None and abs(mass - last_mass) < 1e-6:
            p, v = last_pv
        else:
            p, v = power_fn(mass, dist)
            last_mass, last_pv = mass, (p, v)
        i = pack.current_for_power(soc, p)
        if not math.isfinite(i):
            return float("inf"), dist, e_wh, 0.0, float("inf")  # pack cannot deliver
        q_ah = d_soc * pack.capacity_ah
        dt_h = q_ah / i
        t_s += dt_h * 3600.0
        dist += v * dt_h * 3600.0
        e_wh += p * dt_h
        if ac.fibre_g_per_m > 0:
            fibre_left = max(0.0, fibre_left - ac.fibre_g_per_m * v * dt_h * 3600.0)
        i_max = max(i_max, i)
        last_i = i
        soc -= d_soc
    landing_v = pack.cell_voltage_under_load(reserve_frac, last_i)
    return t_s / 60.0, dist, e_wh, landing_v, i_max


def simulate(ac: Aircraft, policy: Policy, altitude_m: float, temperature_c: float,
             cruise_speed_ms: float, wind_ms: float, one_way: bool, reserve_pct: float,
             return_empty: bool = False) -> MissionResult:
    """Hover endurance, cruise endurance and mission range by step discharge.

    Assumes level flight at `cruise_speed_ms` ground speed with the policy's share of the wind as
    headwind, the reserve left in the pack at landing, and, for a round trip with `return_empty`,
    the cargo released at the far end so the return leg flies at empty mass (ENG-031). Fallback
    propulsion figures are reported in the notes.
    """
    rho = air_density(altitude_m, temperature_c)
    reserve = reserve_pct / 100.0
    hs = hover_state(ac, rho)

    def hover_fn(mass_g: float, _d: float):
        h = hover_state(ac, rho, mass_g)
        return h.pack_w, 0.0

    hover_min, _, _, landing_v_h, _ = _discharge(ac, policy, hover_fn, reserve)

    headwind = policy.headwind_fraction_one_way if one_way else policy.headwind_fraction_round_trip
    v_air = cruise_speed_ms + wind_ms * headwind
    notes: list[str] = list(hs.notes)
    unc = hs.uncertainty

    def cruise_fn(mass_g: float, _d: float):
        p, u, _ = cruise_power_w(ac, rho, v_air, mass_g)
        return p, cruise_speed_ms  # ground speed = cruise speed; headwind only costs power

    cruise_min, dist_m, e_wh, landing_v_c, _ = _discharge(ac, policy, cruise_fn, reserve)
    if return_empty and not one_way and ac.cargo_g > 0:
        # out loaded, back empty: the turnaround distance R satisfies R = D(R) / 2 where D(R) is the
        # total distance when the cargo is carried for the first R metres. Damped fixed point, then one
        # final integration at the converged R.
        r_turn = dist_m / 2.0
        for _ in range(5):
            _, d_try, _, _, _ = _discharge(ac, policy, cruise_fn, reserve, steps=50, cargo_until_m=r_turn)
            r_turn = 0.5 * (r_turn + d_try / 2.0)
        cruise_min, dist_m, e_wh, landing_v_c, _ = _discharge(ac, policy, cruise_fn, reserve, cargo_until_m=r_turn)
        notes.append(f"round trip with the cargo released at the far end: out leg loaded, return leg empty, turnaround at {dist_m / 2000.0:.1f} km")
    p_cruise, u_c, _ = cruise_power_w(ac, rho, v_air, ac.takeoff_mass_g)
    unc = max(unc, u_c)
    # Mission range: one-way uses the full distance; a round trip covers half of it out and back.
    range_km = dist_m / 1000.0 * (1.0 if one_way else 0.5)
    if hs.mode == "fallback":
        notes.append("propulsion figures from momentum theory fallback; widen margins")
    return MissionResult(
        hover_min=hover_min, cruise_min=cruise_min, range_km=range_km, cruise_power_w=p_cruise,
        hover_power_w=hs.pack_w, hover_current_a=hs.pack_current_a, landing_cell_v=landing_v_h,
        energy_used_wh=e_wh, mode=hs.mode, uncertainty=unc, notes=notes,
    )


CLIMB_SOLVER_CAP_MS = 40.0  # the bisection's upper bound; displayed as "> cap" by ENG-029


def display_clamped(value: float, solver_cap: float, display_cap: float, unit: str, decimals: int = 1) -> tuple[str, bool]:
    """How a solver result is shown (ENG-029): a value at or above the display cap reads '> cap unit' and is
    flagged clamped, because the solver's figure above that point is an artefact of its own bound, not physics."""
    if value >= min(display_cap, solver_cap) - 1e-9:
        return f"> {display_cap:g} {unit}", True
    return f"{value:.{decimals}f} {unit}", False


def optimal_cruise_speed_ms(ac: Aircraft, rho: float, wind_ms: float, headwind_fraction: float, policy: Policy) -> tuple[float, list[str]]:
    """The ground speed that minimises energy per metre (the Glauert bowl minimum, ENG-033).

    Scans policy.cruise_speed_search_kmh at take-off mass with the policy headwind share; assumes
    level flight. Returns (m/s, notes). Falls back to the slowest scanned speed if the pack cannot
    deliver any of them.
    """
    lo, hi, step = policy.cruise_speed_search_kmh
    best_v, best_e = None, float("inf")
    v_kmh = lo
    while v_kmh <= hi + 1e-9:
        v = v_kmh / 3.6
        p, _, _ = cruise_power_w(ac, rho, v + wind_ms * headwind_fraction, ac.takeoff_mass_g)
        if math.isfinite(p) and p > 0:
            e_per_m = p / v
            if e_per_m < best_e:
                best_e, best_v = e_per_m, v
        v_kmh += step
    if best_v is None:
        return lo / 3.6, ["cruise speed: no scanned speed was flyable; slowest scanned speed used"]
    return best_v, [f"cruise speed {best_v * 3.6:.0f} km/h chosen for maximum range (least energy per metre at take-off mass, {wind_ms * headwind_fraction:.0f} m/s headwind share)"]


def packs_over_life(design_life_flights: int | None, cycle_life: int | None) -> int | None:
    """Packs consumed over the airframe's life at the datasheet cycle life (ENG-133); None when either is unknown.

    Assumes one flight per pack cycle and the datasheet's own depth-of-discharge basis; the note on
    the result says so. Never invents a cycle life.
    """
    if not design_life_flights or not cycle_life or cycle_life <= 0:
        return None
    return int(math.ceil(design_life_flights / cycle_life))


def max_climb_rate_ms(ac: Aircraft, policy: Policy, rho: float) -> float:
    """Climb rate where the rotor power at mission mass reaches the power available at derated max thrust.

    The bisection is bounded at CLIMB_SOLVER_CAP_MS; callers display values near the cap as '> cap' (ENG-029)."""
    t_max_n, _ = ac.rotor.max_thrust_n(rho, twr_voltage(ac, policy))
    t_avail = t_max_n * policy.thrust_derate
    w_per = ac.takeoff_mass_g / 1000.0 * G / ac.rotors
    if t_avail <= w_per:
        return 0.0
    p_avail = ac.rotor.state_for_thrust(t_avail, rho, ac.pack.v_nom).pack_w
    p_hover = ac.rotor.state_for_thrust(w_per, rho, ac.pack.v_nom).pack_w
    v_h = math.sqrt(w_per / (2.0 * rho * ac.rotor.prop.disk_area_m2))

    def p_climb(vc: float) -> float:
        return p_hover * (vc / 2.0 + math.sqrt((vc / 2.0) ** 2 + v_h**2)) / v_h

    lo, hi = 0.0, CLIMB_SOLVER_CAP_MS
    if p_climb(hi) < p_avail:
        return hi
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if p_climb(mid) < p_avail:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def service_ceiling_m(ac: Aircraft, policy: Policy, temperature_c: float) -> float:
    """Altitude where derated thrust-to-weight falls to policy.ceiling_twr (thrust ~ density)."""
    w = ac.takeoff_mass_g / 1000.0 * G
    t0, _ = ac.rotor.max_thrust_n(policy.air_density_sea_level, twr_voltage(ac, policy))
    twr0 = t0 * policy.thrust_derate * ac.rotors / w if w > 0 else 0.0
    if twr0 <= policy.ceiling_twr:
        return 0.0
    rho_c = policy.air_density_sea_level * policy.ceiling_twr / twr0
    return altitude_for_density(rho_c, temperature_c)


def twr_voltage(ac: Aircraft, policy: Policy) -> float:
    """Pack voltage at which thrust-to-weight is evaluated (policy: nominal or full charge)."""
    if policy.twr_at_voltage == "full":
        return ac.pack.ocv(1.0)
    return ac.pack.v_nom


def max_payload_g(ac: Aircraft, policy: Policy, rho: float, min_twr: float) -> float:
    t_max_n, _ = ac.rotor.max_thrust_n(rho, twr_voltage(ac, policy))
    auw_max_g = t_max_n * policy.thrust_derate * ac.rotors / min_twr / G * 1000.0
    return auw_max_g - ac.empty_mass_g - ac.fibre_mass_g


def thrust_to_weight(ac: Aircraft, policy: Policy, rho: float) -> tuple[float, float, str]:
    """(derated TWR at the policy voltage, published-basis TWR, thrust source)."""
    t_max_n, src = ac.rotor.max_thrust_n(rho, twr_voltage(ac, policy))
    w = ac.takeoff_mass_g / 1000.0 * G
    if w <= 0:
        return 0.0, 0.0, src
    return t_max_n * policy.thrust_derate * ac.rotors / w, t_max_n * ac.rotors / w, src


def drag_area_m2(policy: Policy, wheelbase_mm: float, cargo_g: float, cargo_dims_mm: tuple[float, float, float] | None) -> float:
    """Airframe CdA scaled from a reference quad, plus the cargo's own frontal area."""
    wb = max(wheelbase_mm, 50.0) / 1000.0
    cda = policy.cd_a_ref_m2 * (wb / policy.wheelbase_ref_m) ** policy.cd_a_exponent
    if cargo_g > 0:
        if cargo_dims_mm:
            dims = sorted(cargo_dims_mm)
            face = dims[1] * dims[2] / 1e6  # the two larger dimensions face the wind in the worst case
        else:
            side = (cargo_g / 1000.0 / policy.cargo_density_kg_m3) ** (1.0 / 3.0)
            face = side * side
        cda += policy.cd_cargo * face
    return cda
