"""Mission performance of a configured aircraft: hover, cruise, range, climb, ceiling, full throttle.

Forward flight uses Glauert's induced-velocity relation so cruise power is computed,
not assumed. The pack is discharged step by step so sag, spool payout and continuous
avionics draw all show up in the endurance figure. Full throttle is solved at the
loaded pack (PHY-012): one function, `full_throttle`, serves every caller.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

from ..policy import Policy
from .atmosphere import G, air_density, altitude_for_density
from .battery import PackModel
from .rotor import FigurePoint, RatingCandidate, RotorFullThrottle, RotorUnit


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
class FullThrottle:
    """The aircraft at full throttle (PHY-012): every rotor at full duty from the loaded pack. `v_policy` is the voltage behind the
    pack's resistance (`twr_voltage`), `v_loaded` the pack's terminal voltage, `pack_current_a` all rotors and the continuous load
    (None when the figure gives no current), `rotor_current_a` one rotor's, `v_motor` the voltage at a motor's terminals (model path),
    `source` where the thrust came from and `rpm_source` where the rpm came from (`RotorFullThrottle`). From the coefficient model, or
    from a figure measured on this propeller used as measured (at its own voltage and the bench's air density), thrust, rpm, loaded
    voltage and current are one operating point. Anywhere else a measured figure (taken down to the loaded voltage and into thinner
    air, never up) gives lower bounds of the thrust, the current and the rpm, and `v_loaded`, the pack under that current, is an upper
    bound; the rpm is the model's own on the same supply where it turns at least the figure's, else an upper estimate. The notes say
    which."""

    thrust_per_rotor_n: float
    rpm: float | None
    v_policy: float
    v_loaded: float
    pack_current_a: float | None
    rotor_current_a: float | None
    v_motor: float | None
    source: str  # table | published | model | none
    r_pack_ohm: float
    esc_r_ohm: float
    notes: list[str] = field(default_factory=list)
    rpm_source: str = ""  # model | table | published | propeller | table_estimate | upper_estimate | fallback
    verified: bool = True  # False: the thrust comes from a figure no current bounds, so the sag and the thrust-to-weight are not proved
    # every figure measured on this propeller at this point, the largest rpm they prove and the figure the rpm is from
    # (`RotorFullThrottle`)
    figures: list[FigurePoint] = field(default_factory=list)
    floor: float | None = None
    rpm_figure: str = ""
    model: RotorFullThrottle | None = None  # the coefficient model's own point on the same supply, None without one


@dataclass
class RatingCurrent:
    """The full-throttle current per motor the ratings read (`rating_current`): the value (None when nothing gives one), where it
    came from ('model', 'table', 'published', 'motor_rating', 'part_throttle' where a lower limit holds it, or 'none'), the pack at full
    charge it was solved on (its open-circuit
    voltage v_full, its resistance, the rotors drawing through it), every candidate (`RotorUnit.rating_candidates`), the note and the
    lower limits the points measured below full throttle set (`RotorUnit.rating_minimums`), which the value is never below."""

    current_a: float | None
    source: str
    v_full: float
    r_pack_ohm: float
    rotors: int
    candidates: list[RatingCandidate]
    note: str
    minimums: list[RatingCandidate] = field(default_factory=list)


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
    """Level hover at `mass_g` (the take-off mass by default): the rotor state at the hover thrust, the pack power (every rotor
    and the continuous loads), and the pack current at the nominal voltage behind the pack's resistance, the loaded root the
    discharge solves (`PackModel.current_at_nominal`, PHY-017), so the sag at hover is in the current the checks read. The ESC's
    duty is the rotor's at the nominal voltage scaled to the loaded one, V / (V - R I): it switches the same motor voltage from a
    lower supply. A pack that cannot give the power gives an infinite current and duty."""
    m = ac.takeoff_mass_g if mass_g is None else mass_g
    t_per = m / 1000.0 * G / ac.rotors
    st = ac.rotor.state_for_thrust(t_per, rho, ac.pack.v_nom)
    pack_w = st.pack_w * ac.rotors + ac.continuous_w
    current = ac.pack.current_at_nominal(pack_w)
    duty = st.duty
    if duty is not None:
        loaded = ac.pack.v_nom - current * ac.pack.r_pack_ohm if math.isfinite(current) else 0.0
        duty = duty * ac.pack.v_nom / loaded if loaded > 0 else float("inf")
    return HoverState(m, t_per, pack_w, current, st.rpm, duty, st.mode, st.uncertainty, st.notes)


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
        p, _u, _ = cruise_power_w(ac, rho, v_air, mass_g)
        return p, cruise_speed_ms  # ground speed = cruise speed; headwind only costs power

    cruise_min, dist_m, e_wh, _landing_v_c, _ = _discharge(ac, policy, cruise_fn, reserve)
    if return_empty and not one_way and ac.cargo_g > 0:
        # out loaded, back empty: the turnaround distance R satisfies R = D(R) / 2 where D(R) is the
        # total distance when the cargo is carried for the first R metres. Damped fixed point, then one
        # final integration at the converged R.
        r_turn = dist_m / 2.0
        for _ in range(5):
            _, d_try, _, _, _ = _discharge(ac, policy, cruise_fn, reserve, steps=50, cargo_until_m=r_turn)
            r_turn = 0.5 * (r_turn + d_try / 2.0)
        cruise_min, dist_m, e_wh, _landing_v_c, _ = _discharge(ac, policy, cruise_fn, reserve, cargo_until_m=r_turn)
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
    return math.ceil(design_life_flights / cycle_life)


def pack_supply(ac: Aircraft, v_policy: float) -> Callable[[float], float]:
    """The voltage at every ESC input while each of the aircraft's rotors draws i: the pack's terminal voltage, v_policy behind
    the pack's resistance (`PackModel.r_pack_ohm`, the one the discharge uses, cold-pack factor included) with all rotors and the
    continuous load (constant power) drawing through it. V solves V = v_policy - R (N i + P_c / V), the upper root; when the pack
    cannot carry that load the result is the voltage at its maximum power (half of v_policy - R N i), where the root vanishes, and 0
    once the rotors alone draw the pack's short-circuit current. The solvers only ask for it inside their brackets. A zero resistance
    gives v_policy whatever the current."""
    r = ac.pack.r_pack_ohm
    n = ac.rotors
    p_c = ac.continuous_w

    def supply(i_rotor: float) -> float:  # `terminal_voltage` written in place: the solvers call it hundreds of thousands of times a search
        if r <= 0.0:
            return v_policy
        a = v_policy - r * n * i_rotor
        if a <= 0.0:
            return 0.0
        disc = a * a - 4.0 * r * p_c
        if disc < 0.0:
            return 0.5 * a
        return 0.5 * (a + math.sqrt(disc))

    return supply


def terminal_voltage(v_open: float, r_pack_ohm: float, rotors: int, i_rotor: float, p_c: float) -> float:
    """The pack's terminal voltage: v_open behind r_pack_ohm while `rotors` rotors draw i_rotor each and a constant-power load draws
    p_c, the upper root of V = v_open - R (N i + P_c / V); where the root vanishes (the pack cannot carry that load) the voltage at
    its maximum power, half of v_open - R N i; 0 once the rotors alone draw the pack's short-circuit current; v_open with no
    resistance."""
    if r_pack_ohm <= 0.0:
        return v_open
    a = v_open - r_pack_ohm * rotors * i_rotor
    if a <= 0.0:
        return 0.0
    disc = a * a - 4.0 * r_pack_ohm * p_c
    if disc < 0.0:
        return 0.5 * a
    return 0.5 * (a + math.sqrt(disc))


@dataclass
class PackCurrent:
    """The pack's current at full throttle the pack leads are sized for (`pack_full_throttle_current`): the current, the pack's
    terminal voltage under it, the current per rotor it rests on and where that came from ('rating': the rating current;
    'part_throttle': the larger of a part-throttle lower limit, which holds the rating, and the ESC's continuous rating per channel;
    'esc_rating': the ESC's continuous rating per channel, nothing giving the motor's), the words that say so, the continuous load, the
    pack at full charge (its open-circuit voltage and resistance) and the note (`note`, written where it is read)."""

    current_a: float
    v: float
    i_rotor: float
    source: str
    words: str
    continuous_w: float
    v_full: float
    r_pack_ohm: float
    rotors: int

    @property
    def note(self) -> str:
        i_loads = self.current_a - self.rotors * self.i_rotor
        return (f"pack current at full throttle at full charge, an upper estimate the pack leads are sized for: {self.current_a:.2f} A, {self.rotors} rotors at "
                f"{self.i_rotor:.2f} A ({self.words}) and the continuous loads' {self.continuous_w:.1f} W at the pack's {self.v:.2f} V ({i_loads:.2f} A), "
                f"{self.v_full:.2f} V behind its {self.r_pack_ohm * 1000.0:.2f} mOhm")


def pack_full_throttle_current(i_rotor: float, source: str, words: str, rotors: int, pack: PackModel, p_c: float) -> PackCurrent:
    """The pack's current with every rotor drawing i_rotor and the continuous loads drawing p_c (constant power) from the pack at a
    full charge (its open-circuit voltage `PackModel.ocv(1.0)` behind its resistance): I = N i + P_c / V, V the pack's terminal
    voltage under that draw (`terminal_voltage`). With i_rotor the rating current, an upper estimate at full charge (`rating_current`),
    it is an upper estimate of the pack's full-throttle current over the flight while the motors' full-throttle power, N i V, exceeds
    the continuous load: lower in the discharge the motors' current falls at least in proportion to the voltage, faster than the
    loads' P_c / V rises. `words` say where i_rotor came from."""
    v_full, r = pack.ocv(1.0), pack.r_pack_ohm
    v = terminal_voltage(v_full, r, rotors, i_rotor, p_c)
    i_loads = p_c / v if v > 0.0 else 0.0  # a pack at its short circuit feeds no load
    amps = rotors * i_rotor + i_loads
    return PackCurrent(amps, v, i_rotor, source, words, p_c, v_full, r, rotors)


# One full-throttle point per rotor unit, density, policy voltage and pack (its resistance, the rotors and the continuous load drawing
# through it): the search asks for the same point many times (the screen, the candidate, the climb and the ceiling). Keyed on the rotor
# unit's identity, each entry holding it so the id cannot be recycled while the entry lives; the point is not changed once returned.
_FT_CACHE: dict[tuple, tuple[FullThrottle, RotorUnit]] = {}
_FT_CACHE_MAX = 20000


def full_throttle(ac: Aircraft, rho: float, v_policy: float) -> FullThrottle:
    """The full-throttle point of the aircraft at density rho from a pack whose voltage behind its resistance is v_policy
    (`twr_voltage`): thrust per rotor, rpm, loaded pack voltage, pack current, source and notes (PHY-012).

    Solved self-consistently against `pack_supply`: the pack's terminal voltage is v_policy less all rotors' full-throttle current
    (and the continuous load) through the pack's resistance; on the model path each motor sees that voltage less its own current
    through the ESC's resistance (`MotorModel.esc_r_ohm`). A table or published figure, measured on this propeller, is taken down to
    the loaded voltage and the air, never up (`RotorUnit.full_throttle`): above the loaded voltage thrust and current scale by
    (V/V_ref)^2 and the rpm by V/V_ref, below it the figure is held at its own voltage; into air thinner than the bench's thrust and
    current scale by rho/rho0 at the figure's rpm, in denser air the figure is held at the bench's density. The model's point is one
    operating point; so is a measured figure used as measured, at its own voltage and the bench's density. Anywhere else the figure
    gives lower bounds of the thrust, the current and the rpm and the pack under that current (an upper bound of the loaded voltage);
    the largest of those bounds is what the measurement proves, and the thrust is the lower of it and the model's own. The largest rpm
    the figures prove holds whichever gives the thrust: the rpm is the coefficient model's own full-throttle rpm on the same supply
    where it turns at least that, else an upper estimate. A figure that states no current is taken under the most current full
    throttle draws (the model's own on the same supply, or the motor's rated current); with nothing to bound it the point is not
    verified (`verified`), which the build's proofs say. The notes and `rpm_source` say which. Thrust-to-weight, maximum payload, climb, ceiling, cruise authority, tip Mach, the
    search screen and ranking, the build's hover throttle fraction and the eCalc cross-check all read this one figure. A zero pack and
    ESC resistance gives the stiff-supply thrust, the constant case of the same solver."""
    key = (id(ac.rotor), rho, v_policy, ac.pack.r_pack_ohm, ac.rotors, ac.continuous_w)
    hit = _FT_CACHE.get(key)
    if hit is not None and hit[1] is ac.rotor:
        return hit[0]
    supply = pack_supply(ac, v_policy)
    rf = ac.rotor.full_throttle(rho, supply)
    r = ac.pack.r_pack_ohm
    i_pack = None if rf.current_a is None else rf.current_a * ac.rotors + (ac.continuous_w / rf.v_in if rf.v_in > 0 else 0.0)
    notes: list[str] = []
    if r <= 0.0:
        notes.append(f"full throttle at {v_policy:.2f} V: the pack has no resistance in the model, no sag")
    elif i_pack is None and rf.verified:
        notes.append(f"full throttle at {rf.v_in:.2f} V: the full-throttle figure gives no current, so the pack is taken under the most current full "
                     "throttle draws, a lower bound of the loaded voltage")
    elif i_pack is None:
        notes.append(f"full throttle at {rf.v_in:.2f} V: the full-throttle figure gives no current and nothing bounds it, so the pack's sag is not "
                     "computed and the thrust is not proved")
    else:
        notes.append(f"full throttle at the loaded pack: {rf.v_in:.3f} V, {v_policy:.2f} V less {i_pack:.2f} A ({ac.rotors} rotors"
                     + (" and the continuous load" if ac.continuous_w > 0 else "") + f") through the pack's {r * 1000.0:.2f} mOhm")
    notes += rf.notes
    out = FullThrottle(rf.thrust_n, rf.rpm, v_policy, rf.v_in, i_pack, rf.current_a, rf.v_motor, rf.source, r, ac.rotor.motor.esc_r_ohm, notes,
                       rf.rpm_source, rf.verified, rf.figures, rf.floor, rf.rpm_figure, rf.model)
    if len(_FT_CACHE) >= _FT_CACHE_MAX:
        _FT_CACHE.clear()
    _FT_CACHE[key] = (out, ac.rotor)
    return out


def rating_supply(v_full: float, r_pack_ohm: float, rotors: int) -> Callable[[float], float]:
    """The pack the ratings are solved on: v_full (the open-circuit voltage at full charge) behind r_pack_ohm with every rotor
    drawing i and no continuous load (which only lowers the voltage, so the current)."""

    def supply(i_rotor: float) -> float:
        return max(0.0, v_full - r_pack_ohm * rotors * i_rotor)

    return supply


def rating_current(rotor: RotorUnit, pack: PackModel, rotors: int, rho: float) -> RatingCurrent:
    """The full-throttle current per motor the ratings read (the ESC's headroom, the pack's full-throttle draw, the wire gauge and the
    per-amp hardware mass; PHY-012), an upper estimate at full charge, with its note: the pack's open-circuit voltage at a full charge
    (`PackModel.ocv(1.0)`) behind its resistance (the one the discharge uses) with every rotor drawing that current and no continuous
    load (`rating_supply`). Where a figure measured at full throttle on this propeller states a current, the largest of those figures
    taken up, never down, and the coefficient model without the ESC's own drop (`RotorUnit.rating_candidates`). Where none does (a
    part-throttle point's current is a lower limit, no upper estimate), the larger of the model's current and the motor's rated
    max_current_a, the rule a figure without a current is bounded by (`RotorUnit._current_bound`), source 'model' or 'motor_rating'
    (a maker's rating, not a measured full-throttle current: the proofs name it so); None when neither exists, and the ratings are
    unverified. Never below a lower limit a point measured below full throttle sets (`RotorUnit.rating_minimums`): where the largest
    candidate falls under one, or no candidate exists, the rating is that limit, source 'part_throttle', unverified (no upper
    estimate): the ESC proof is then unverified, or fails below the limit with the headroom, and the leads carry the larger of it and
    the ESC's rating. The same inputs give the same figure wherever it is read (assembly, the search's ESC options)."""
    v_full = pack.ocv(1.0)
    r = pack.r_pack_ohm
    supply = rating_supply(v_full, r, rotors)
    cands = rotor.rating_candidates(rho, supply)
    lows = rotor.rating_minimums(rho, supply)
    at = f"at full charge ({v_full:.2f} V behind the pack's {r * 1000.0:.2f} mOhm)"
    measured = any(c.source != "model" for c in cands)
    if not measured and rotor.motor.max_current_a:  # no full-throttle figure: the motor's rating stands beside the model, the larger
        i_rated = rotor.motor.max_current_a
        cands = cands + [RatingCandidate("motor_rating", "the motor's rated current", i_rated, supply(i_rated), None, None,
                                         f"the motor's rated {i_rated:g} A (no figure measured at full throttle on this propeller states a current)")]
    low = max(lows, key=lambda c: c.current_a) if lows else None
    limit = f"; at least {low.current_a:.2f} A, {low.words}" if low is not None else ""
    if cands:
        best = max(cands, key=lambda c: c.current_a)
        others = [f"{c.current_a:.2f} A, {c.words}" for c in cands if c is not best]
        if low is not None and low.current_a > best.current_a:  # the candidates fall under what a point measured below full throttle proves
            note = (f"full-throttle current for the ratings {at} unverified: held at {low.current_a:.2f} A, {low.words}, which the candidates fall "
                    f"under (the largest {best.current_a:.2f} A, {best.words}" + (f"; {'; '.join(others)}" if others else "") + "): the full-throttle "
                    "current is at least that, and nothing gives an upper estimate of it")
            return RatingCurrent(low.current_a, "part_throttle", v_full, r, rotors, cands, note, lows)
        note = (f"full-throttle current for the ratings {at}, an upper estimate on this propeller: {best.current_a:.2f} A, {best.words}"
                + (f"; the largest of it and {'; '.join(others)}" if others else "") + limit)
        return RatingCurrent(best.current_a, best.source, v_full, r, rotors, cands, note, lows)
    if low is not None:  # no candidate, but a point measured below full throttle proves the motor draws at least this much
        return RatingCurrent(low.current_a, "part_throttle", v_full, r, rotors, cands,
                             f"full-throttle current for the ratings {at} unverified: held at {low.current_a:.2f} A, {low.words} (no figure measured at full "
                             "throttle on this propeller states a current, no coefficient model gives one and the motor states no rating): the full-throttle "
                             "current is at least that, and nothing gives an upper estimate of it", lows)
    return RatingCurrent(None, "none", v_full, r, rotors, cands,
                         "full-throttle current for the ratings unknown: no figure measured at full throttle on this propeller states a current, no coefficient "
                         "model gives one and the motor states no rating" + limit, lows)


@dataclass
class StandThrust:
    """The most thrust per motor a thrust stand carries on the build's propeller (`stand_thrust`, WSH-010): the value (None when
    nothing gives one), where it came from ('table', 'published', 'model', 'part_throttle' where a lower limit holds it, or 'none'), the
    full-charge voltage it is at, every
    candidate (`RotorUnit.stand_candidates`), the note and the lower limits the points measured below full throttle set
    (`RotorUnit.stand_minimums`), which the value is never below."""

    thrust_g: float | None
    source: str
    v_full: float
    candidates: list[tuple[str, str, float, float | None]]
    note: str
    minimums: list[tuple[str, str, float, float | None]] = field(default_factory=list)


def stand_thrust(rotor: RotorUnit, pack: PackModel) -> StandThrust:
    """The most thrust per motor a thrust stand carries on the build's propeller, an upper estimate (WSH-010): on a stiff bench supply
    at the pack's full charge (`PackModel.ocv(1.0)`) in the bench's air, the largest of every figure measured on this propeller taken
    up to that voltage, never down, and the coefficient model's own full throttle there (`RotorUnit.stand_candidates`); None when no
    upper estimate exists, and None, unverified (source 'part_throttle'), where a lower limit a point measured below full throttle
    sets (`RotorUnit.stand_minimums`) lies above every candidate: the candidates are contradicted and a lower limit sizes no stand. The flight's full-throttle point (`full_throttle`, at the loaded pack and the build's air) is a
    lower bound of what the motor lifts, not what a stand must carry."""
    v_full = pack.ocv(1.0)
    cands = rotor.stand_candidates(v_full)
    lows = rotor.stand_minimums(v_full)
    low = max(lows, key=lambda c: c[2]) if lows else None
    limit = f"; at least {low[2]:.0f} g, {low[1]}" if low is not None else ""
    if not cands:
        return StandThrust(None, "none", v_full, cands, "thrust on the stand unknown: no figure measured at full throttle on this propeller and no coefficient "
                                                        "model" + limit, lows)
    best = max(cands, key=lambda c: c[2])
    others = [f"{c[2]:.0f} g, {c[1]}" for c in cands if c is not best]
    if low is not None and low[2] > best[2]:  # the candidates fall under what a point measured below full throttle proves: no upper estimate
        note = (f"thrust on the stand unverified: at least {low[2]:.0f} g, {low[1]}, which the candidates fall under ({best[2]:.0f} g, {best[1]}"
                + (f"; {'; '.join(others)}" if others else "") + "): a lower limit sizes no stand")
        return StandThrust(None, "part_throttle", v_full, cands, note, lows)
    note = (f"thrust on the stand at full charge ({v_full:.2f} V, the bench's air), an upper estimate on this propeller: {best[2]:.0f} g, {best[1]}"
            + (f"; the largest of it and {'; '.join(others)}" if others else "") + limit)
    return StandThrust(best[2], best[0], v_full, cands, note, lows)


def max_climb_rate_ms(ac: Aircraft, policy: Policy, rho: float, ft: FullThrottle | None = None) -> float:
    """Climb rate where the rotor power at mission mass reaches the power available at derated max thrust (`full_throttle` at the
    policy voltage; pass `ft` when the caller already has it at this density).

    The bisection is bounded at CLIMB_SOLVER_CAP_MS; callers display values near the cap as '> cap' (ENG-029)."""
    ft = ft or full_throttle(ac, rho, twr_voltage(ac, policy))
    t_avail = ft.thrust_per_rotor_n * policy.thrust_derate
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


def service_ceiling_m(ac: Aircraft, policy: Policy, temperature_c: float, altitude_m: float = 0.0) -> float:
    """Altitude where derated thrust-to-weight falls to policy.ceiling_twr (thrust ~ density), from the sea-level full-throttle
    point at the policy voltage (`full_throttle`), in an atmosphere whose temperature is `temperature_c` at the mission's
    `altitude_m` and falls at the ISA lapse above it (PHY-029). A part rated below it bounds it (`optimise.search.evaluate`)."""
    w = ac.takeoff_mass_g / 1000.0 * G
    t0 = full_throttle(ac, policy.air_density_sea_level, twr_voltage(ac, policy)).thrust_per_rotor_n
    twr0 = t0 * policy.thrust_derate * ac.rotors / w if w > 0 else 0.0
    if twr0 <= policy.ceiling_twr:
        return 0.0
    rho_c = policy.air_density_sea_level * policy.ceiling_twr / twr0
    return altitude_for_density(rho_c, temperature_c, lapse_from_m=altitude_m)


def twr_voltage(ac: Aircraft, policy: Policy) -> float:
    """Pack voltage behind the pack's resistance at which full throttle is evaluated (policy: nominal or full charge); the loaded
    voltage follows from it (`full_throttle`)."""
    if policy.twr_at_voltage == "full":
        return ac.pack.ocv(1.0)
    return ac.pack.v_nom


def max_payload_g(ac: Aircraft, policy: Policy, rho: float, min_twr: float, ft: FullThrottle | None = None) -> float:
    """Cargo the aircraft lifts at the thrust-to-weight floor: N T_max derate / TWR_min less the empty mass and the fibre, with T_max
    from `full_throttle` at the policy voltage (`ft` when the caller already has it at this density)."""
    ft = ft or full_throttle(ac, rho, twr_voltage(ac, policy))
    auw_max_g = ft.thrust_per_rotor_n * policy.thrust_derate * ac.rotors / min_twr / G * 1000.0
    return auw_max_g - ac.empty_mass_g - ac.fibre_mass_g


def thrust_to_weight(ac: Aircraft, policy: Policy, rho: float, ft: FullThrottle | None = None) -> tuple[float, float, str]:
    """(derated TWR, TWR on the full-throttle thrust before the derate, thrust source), from `full_throttle` at the policy voltage
    (`ft` when the caller already has it at this density)."""
    ft = ft or full_throttle(ac, rho, twr_voltage(ac, policy))
    t_max_n, src = ft.thrust_per_rotor_n, ft.source
    w = ac.takeoff_mass_g / 1000.0 * G
    if w <= 0:
        return 0.0, 0.0, src
    return t_max_n * policy.thrust_derate * ac.rotors / w, t_max_n * ac.rotors / w, src


def drag_area_m2(policy: Policy, wheelbase_mm: float, cargo_g: float, cargo_dims_mm: tuple[float, float, float] | None,
                 equipment_g: float = 0.0) -> float:
    """Airframe CdA scaled from a reference quad, plus the cargo's own frontal area and that of the mission equipment the request
    states (`equipment_g`): each a body under the airframe, the cargo by its dimensions when given, else, like the equipment, a cube
    at the policy's cargo density."""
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
    if equipment_g > 0:
        side = (equipment_g / 1000.0 / policy.cargo_density_kg_m3) ** (1.0 / 3.0)
        cda += policy.cd_cargo * side * side
    return cda
