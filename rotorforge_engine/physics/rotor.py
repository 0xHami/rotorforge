"""One rotor = motor + propeller (+ the ESC channel feeding it) at a pack voltage and air density.

Three ways to get the electrical state for a required thrust, in order of preference:
  1. "table"    - a published/measured thrust table for this exact motor + prop + voltage,
                  interpolated at the required thrust and density-corrected;
  2. "model"    - static coefficients (ct0/cp0) + the DC motor model;
  3. "fallback" - momentum theory with a figure of merit and a fallback efficiency.
The mode and its uncertainty are reported with every number.

Full throttle (PHY-012) is solved against a supply: the voltage at the ESC input as a function of the current each rotor draws,
which falls as the current rises (the pack's resistance, `performance.full_throttle`); a stiff supply is the constant case. The
lowest candidate thrust is used: the coefficient model's own operating point, or a figure measured on this propeller (the matched
table's top point, the published maximum). A measured figure is taken from where it was measured (its voltage V_ref, the bench's
air density rho0, `TABLE_RHO`) to the loaded voltage V and the build's density rho down, never up: thrust and current by
(V/V_ref)^2 below V_ref and by rho/rho0 in thinner air. Only where it is used as measured, at V_ref and at the bench's density, is
it one operating point of the figure's rotor, its own rpm included. Anywhere else full throttle lifts more: below V_ref the scaled
figure is part throttle (its I Rm drop falls with I ~ V^2, so full duty spins the motor faster than V/V_ref of the figure's rpm), at
a higher voltage the motor spins faster, in thinner air the propeller needs less torque at the figure's rpm, so full duty spins it
faster, and in denser air the motor slows under the larger torque but draws more current than the figure, held at the bench's
density, and lifts more. The figure's thrust and current are then lower bounds, the pack under that current an upper bound of the
loaded voltage, and the figure's rpm carried there a lower bound of the full-throttle rpm. That rpm is the coefficient model's own
point on the same supply where the model turns at least that bound, else an upper estimate. Every estimate has its own rpm source
and the notes name it (`RotorFullThrottle`).
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ..schema.components import ThrustPoint, ThrustTable
from .atmosphere import RHO_SEA_LEVEL
from .motor import MotorModel
from .propeller import PropModel

G = 9.80665
# the bench's air, kg/m3: a published thrust table (and coefficients fitted to one) is taken at ISA sea level (0 m, 15 C) as the
# atmosphere model computes it, so a build in ISA standard air is at the bench's density to the bit (Policy.air_density_sea_level too)
TABLE_RHO = RHO_SEA_LEVEL


@dataclass
class RotorState:
    thrust_n: float
    rpm: float | None
    shaft_w: float | None
    pack_w: float
    pack_current_a: float
    duty: float | None
    mode: str
    uncertainty: float  # relative 1-sigma on pack_w
    notes: list[str] = field(default_factory=list)


@dataclass
class RotorFullThrottle:
    """One rotor at full throttle: thrust (N), rpm and where the rpm came from, the current it draws at the ESC input (at full duty
    the motor current; None when the figure gives none), the voltage at the ESC input (the pack's terminal voltage), the voltage at
    the motor terminals (model path), the source of the thrust and notes.

    `rpm_source`: 'model', the coefficient model's own full-throttle rpm (its own point; under a measured figure that is a lower
    bound, the model's point on the same supply, where it turns at least the figure's rpm carried to the loaded voltage and the
    build's air, which full throttle exceeds); 'table' or 'published', the measured figure's own rpm, where it is one operating point
    (used as measured, at its own voltage and the bench's density); 'propeller', where the propeller's thrust coefficient lifts the
    figure's thrust in the bench's air (there too). The rest are estimates the notes name: 'table_estimate', where the thrust
    coefficient of the matched table's highest-rpm point lifts the figure's thrust (the figure states no rpm and the propeller has no
    coefficient; one operating point only); 'upper_estimate', where the figure is a bound and no coefficient model gives the rpm (none
    exists, or it turns slower than that bound, which contradicts the measurement): below the figure's voltage the most the motor turns
    at the loaded voltage while drawing at least the figure's current (an upper bound), at or above it the figure's rpm at its own
    voltage times V/V_ref, times sqrt(rho0/rho) in thinner air, within that most, never below the bound; 'fallback', the motor's
    no-load estimate at the loaded voltage (`RotorUnit._figure_rpm`). `verified` is False where an estimate no current bounds gives the
    thrust (`RotorUnit._figure_point`)."""

    thrust_n: float
    rpm: float | None
    current_a: float | None
    v_in: float
    v_motor: float | None
    source: str  # table | published | model | none
    notes: list[str] = field(default_factory=list)
    rpm_source: str = ""  # model | table | published | propeller | table_estimate | upper_estimate | fallback
    # False where the thrust comes from a figure that states no current and nothing bounds its current (no coefficient model, no
    # rated motor current): the pack's sag is not computed, so the thrust is no lower bound and the thrust-to-weight is not proved
    verified: bool = True
    # every figure measured on this propeller taken to this point (`RotorUnit._figure_point`), the largest rpm they prove here (None
    # without one) and the figure ('table' or 'published') whose rpm, or estimate from it, the point carries ('' where the rpm is the
    # coefficient model's own or no figure gives it)
    figures: list[FigurePoint] = field(default_factory=list)
    floor: float | None = None
    rpm_figure: str = ""
    model: RotorFullThrottle | None = None  # the coefficient model's own point on the same supply (`_model_full_throttle`), None without one


@dataclass
class FigurePoint:
    """A figure measured on this propeller taken to the build's point (`RotorUnit._figure_point`): the figure as measured (thrust_g,
    its current, rpm and voltage v_ref), its thrust and current at the point, the loaded voltage v, the current its sag was taken
    under where it states none (`i_bound`), where it stands (one operating point, or a bound below, above or off its own voltage and
    density), its rpm and the floor that rpm proves, and the notes so far. The rpm decision (`RotorUnit._figure_rpm`) reads it with
    the largest floor of every figure; the evidence bundle restates each one."""

    source: str
    what: str
    thrust_g: float  # as measured
    rpm: float | None  # as measured
    i_bound: float | None  # the current per motor its sag was taken under (a figure that states none); None otherwise
    part_throttle: bool  # the point states a throttle below 100 %: a lower bound of full throttle only, never a rating or stand figure
    thrust_n: float
    current_a: float | None  # at the loaded voltage; None when the figure states none
    v: float
    v_ref: float | None
    i_ref: float | None  # the figure's own current where it was measured
    k: float  # rho / rho0
    v_top: float  # the supply's voltage at no rotor current: the most the loaded voltage can be
    one_point: bool
    below: bool
    held: bool
    bounded: bool  # its thrust is a lower bound (its sag computed, or bounded from above); False: an estimate at the unloaded pack
    n_ref: float | None  # its rpm at its own voltage in the bench's air
    n_pt: float | None  # with its thrust at V
    origin: str  # where that rpm came from: the figure's source, 'propeller' or 'table_estimate'
    at: str  # the rpm note's words
    floor: float | None  # the rpm full throttle turns at least (a bound); None at one point or without an rpm
    notes: list[str]


@dataclass
class RatingCandidate:
    """One candidate of the full-throttle current per motor the ratings read (`RotorUnit.rating_candidates`): where it came from
    (source 'model', 'table' or 'published', with the figure's words), the current, the pack voltage under it, a measured figure's
    own current and voltage, and the note's words."""

    source: str
    what: str
    current_a: float
    v: float
    i_ref: float | None
    v_ref: float | None
    words: str


def _on_supply(supply: Callable[[float], float], current: Callable[[float], float]) -> float:
    """The voltage V at which `supply` (the pack's terminal voltage while every rotor draws i) gives V back under the rotor current
    current(V): V = supply(current(V)), by bisection between 0 and the voltage at no current (that voltage where it holds there)."""
    v_top = supply(0.0)
    if supply(current(v_top)) >= v_top:
        return v_top
    lo, hi = 0.0, v_top
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if mid - supply(current(mid)) < 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def is_part_throttle(throttle_pct: float | None) -> bool:
    """A point that states a throttle below 100 % was measured at part throttle: no full-throttle figure (a point that states none is
    taken as the publisher's full throttle)."""
    return throttle_pct is not None and throttle_pct < 100.0


def table_fits_prop(t: ThrustTable, prop: PropModel, d_tol_in: float = 0.15) -> bool:
    """The table was measured on this propeller: the diameter within d_tol_in, the same blade count and, where the table states a
    pitch, the pitch within 0.6 in (the propeller test of `match_table`)."""
    return (abs(t.prop_diameter_in - prop.diameter_in) <= d_tol_in and t.prop_blades == prop.blades
            and (t.prop_pitch_in is None or abs(t.prop_pitch_in - prop.pitch_in) <= 0.6))


def published_maximum(tables: Sequence[ThrustTable], prop: PropModel) -> tuple[ThrustPoint, ThrustTable] | None:
    """The point with the largest published thrust among the tables measured on this propeller (`table_fits_prop`: its diameter, its
    blade count and, where a table states one, its pitch), with its table; None when the motor has no table on it. A table of another
    propeller at the diameter (other blades or pitch) is that propeller's: its thrust, current and rpm bound nothing for this one, so
    it is never taken. The point's voltage is its own when the publisher records one, else the table's."""
    best: tuple[ThrustPoint, ThrustTable] | None = None
    for t in tables:
        if table_fits_prop(t, prop):
            p = max(t.points, key=lambda q: q.thrust_g)
            if best is None or p.thrust_g > best[0].thrust_g:
                best = (p, t)
    return best


def point_current_a(p: ThrustPoint, table_voltage_v: float) -> float | None:
    """The current of a published point: stated, else its power over its voltage (the point's own, else the table's)."""
    if p.current_a is not None:
        return p.current_a
    if p.power_w is not None:
        v = p.voltage_v or table_voltage_v
        return p.power_w / v if v > 0 else None
    return None


@dataclass
class RotorUnit:
    motor: MotorModel
    prop: PropModel
    published_max_thrust_g: float | None = None  # manufacturer peak: the largest table point measured on this propeller
    published_max_thrust_v: float | None = None  # the voltage it was measured at: the point's own when recorded, else its table's
    table: ThrustTable | None = None  # matched table, if any
    table_uncertainty: float = 0.08
    model_uncertainty: float = 0.10
    fallback_uncertainty: float = 0.20
    rho0: float = TABLE_RHO
    published_max_current_a: float | None = None  # the current at the published peak, when the publisher gives it (or its power)
    esc_note: str = ""  # where the ESC resistance (motor.esc_r_ohm) came from
    published_max_rpm: float | None = None  # the rpm at the published peak, when the publisher gives it
    published_max_throttle_pct: float | None = None  # the throttle the publisher states at that point (below 100: part throttle)
    # the table curve, read once per rotor unit (`_table_curve`; the search reads it tens of thousands of times); a copy made with
    # dataclasses.replace starts without it
    _curve: tuple[list[tuple[float, float, float]] | None] | None = field(default=None, init=False, repr=False, compare=False)

    # ---------------------------------------------------------------- tables
    def _table_curve(self) -> list[tuple[float, float, float]] | None:
        """(thrust_n, pack_w, current_a) ascending, from the matched table (computed once; the table is not changed after the rotor
        unit is built). The list is shared: callers read it."""
        if self._curve is None:
            self._curve = (self._read_table_curve(),)
        return self._curve[0]

    def _read_table_curve(self) -> list[tuple[float, float, float]] | None:
        if self.table is None:
            return None
        pts = []
        for p in self.table.points:
            w = p.power_w
            if w is None and p.current_a is not None:
                w = (p.voltage_v or self.table.voltage_v) * p.current_a
            if w is None:
                continue
            pts.append((p.thrust_g / 1000.0 * G, w, p.current_a or w / self.table.voltage_v))
        pts.sort()
        return pts if len(pts) >= 2 else None

    def _table_top(self) -> ThrustPoint | None:
        """The matched table's top point: the point `_table_curve` puts last (the largest (thrust, power, current) among the points
        with a power or a current), so the full-throttle point and the hover interpolation read the same table maximum."""
        table = self.table
        if table is None or self._table_curve() is None:
            return None

        def key(p: ThrustPoint) -> tuple[float, float, float]:
            w = p.power_w if p.power_w is not None else (p.voltage_v or table.voltage_v) * (p.current_a or 0.0)
            return (p.thrust_g / 1000.0 * G, w, p.current_a or w / table.voltage_v)

        return max((p for p in table.points if p.power_w is not None or p.current_a is not None), key=key)

    def _interp_table(self, thrust_n: float, rho: float, v_pack: float) -> RotorState | None:
        """The table's power at the required thrust, density-corrected once. Assumes the table was taken at `rho0`. With constant
        coefficients P = CP / CT^1.5 * T^1.5 / (sqrt(rho) D), so the same thrust at density rho costs sqrt(rho0 / rho) times the
        table's power at that thrust; the table is read at the thrust itself (reading it at T rho0 / rho as well would count the
        density twice). The most the table can give at rho is its top thrust times rho / rho0 (the same top rpm), and the full-throttle
        point never takes more (`_figure_point`: that in air no denser than the table's, the top thrust itself in denser air,
        (V / V_ref)^2 of either below the table's voltage). Outside the measured thrusts the same law extrapolates with T^1.5: below the first point, and in air
        denser than the table's above the top point up to that maximum (where it gives the top point's power times rho / rho0, the
        same rpm); both carry the table's uncertainty plus 0.03 and say so."""
        curve = self._table_curve()
        if curve is None:
            return None
        scale = math.sqrt(self.rho0 / rho)
        t_max = curve[-1][0] * (rho / self.rho0)
        if thrust_n > t_max:
            return None
        for (t0, w0, _i0), (t1, w1, _i1) in zip(curve, curve[1:]):
            if t0 <= thrust_n <= t1:
                f = (thrust_n - t0) / (t1 - t0) if t1 > t0 else 0.0
                w = (w0 + f * (w1 - w0)) * scale
                return RotorState(
                    thrust_n=thrust_n, rpm=None, shaft_w=None, pack_w=w,
                    pack_current_a=w / v_pack, duty=None, mode="table",
                    uncertainty=self.table_uncertainty,
                    notes=[f"thrust table at {self.table.voltage_v:g} V, {self.table.prop_diameter_in:g} in"],
                )
        if thrust_n < curve[0][0]:  # below the first point: scale by T^1.5
            t0, w0, _ = curve[0]
            w = w0 * (thrust_n / t0) ** 1.5 * scale
            return RotorState(thrust_n, None, None, w, w / v_pack, None, "table",
                              self.table_uncertainty + 0.03, ["below first table point, T^1.5 extrapolation"])
        if thrust_n > curve[-1][0]:  # denser air than the table's: above the top point, up to t_max (what the top rpm lifts here)
            t1, w1, _ = curve[-1]
            w = w1 * (thrust_n / t1) ** 1.5 * scale
            return RotorState(thrust_n, None, None, w, w / v_pack, None, "table",
                              self.table_uncertainty + 0.03, ["above the top table point in air denser than the table's, T^1.5 extrapolation to its top rpm"])
        return None

    # ---------------------------------------------------------------- model
    def _model(self, thrust_n: float, rho: float, v_pack: float) -> RotorState:
        shaft = self.prop.shaft_power(thrust_n, rho)
        n = self.prop.rps_for_thrust(thrust_n, rho)
        notes: list[str] = []
        if n is None:
            # no ct0: estimate rpm only for the duty check; power already from momentum theory
            from .propeller import typical_ct0
            ct = typical_ct0(self.prop.blades, self.prop.pitch_in / self.prop.diameter_in)
            n = math.sqrt(thrust_n / (ct * rho * self.prop.diameter_m**4))
            notes.append("rpm estimated from a typical ct0 (no coefficient in catalogue)")
        rpm = n * 60.0
        op = self.motor.operating_point(rpm, shaft, v_pack)
        full_model = (self.prop.ct0 is not None and self.prop.cp0 is not None and self.motor.has_dc_model)
        mode = "model" if full_model else "fallback"
        unc = self.model_uncertainty if full_model else self.fallback_uncertainty
        if op["mode"] == "fallback_efficiency":
            notes.append("motor Rm/Io unknown: fallback electrical efficiency used (motor and ESC together, so no separate ESC loss)")
        elif op["p_esc_w"] > 0:
            notes.append(f"ESC loss {op['p_esc_w']:.2f} W per rotor: I^2 R at {op['current_a']:.1f} A through the ESC's {self.motor.esc_r_ohm:.4f} ohm")
        if self.prop.cp0 is None:
            how = f" ({self.prop.fm_fallback_from})" if self.prop.fm_fallback_from else ""
            notes.append(f"no cp0: momentum theory with figure of merit {self.prop.fm_fallback:.2f}{how}")
        return RotorState(thrust_n, rpm, shaft, op["p_pack_w"], op["pack_current_a"], op["duty"], mode, unc, notes)

    def state_for_thrust(self, thrust_n: float, rho: float, v_pack: float) -> RotorState:
        st = self._interp_table(thrust_n, rho, v_pack)
        if st is not None:
            return st
        return self._model(thrust_n, rho, v_pack)

    # ---------------------------------------------------------------- full throttle (PHY-012)
    def _measured_figures(self) -> list[tuple[str, str, float, float | None, float | None, float | None, bool]]:
        """The figures measured on this propeller that full throttle and the rating current read, each once: the matched table's top
        point (`_table_top`) and the published maximum (the largest point of the tables measured on this propeller), one figure where
        the two are the same measurement (the same thrust at the same voltage). (source, what, thrust g, current A or None, rpm or None,
        the voltage it was measured at or None, part throttle: the point states a throttle below 100 %, `is_part_throttle`)."""
        figs: list[tuple[str, str, float, float | None, float | None, float | None, bool]] = []
        top = self._table_top()
        same_point = False
        if top is not None and self.table is not None:
            v_ref = top.voltage_v or self.table.voltage_v
            figs.append(("table", f"thrust table top point {top.thrust_g:g} g", top.thrust_g, point_current_a(top, self.table.voltage_v), top.rpm, v_ref,
                         is_part_throttle(top.throttle_pct)))
            same_point = self.published_max_thrust_g == top.thrust_g and self.published_max_thrust_v == v_ref
        if self.published_max_thrust_g and not same_point:
            figs.append(("published", f"published maximum {self.published_max_thrust_g:g} g", self.published_max_thrust_g, self.published_max_current_a,
                         self.published_max_rpm, self.published_max_thrust_v or None, is_part_throttle(self.published_max_throttle_pct)))
        return figs

    def _current_bound(self, model: RotorFullThrottle | None) -> tuple[float, str] | None:
        """For a figure that states no current: the most current per motor its sag is taken under, the larger of the coefficient
        model's own full-throttle current on the same supply and the motor's rated max_current_a (full throttle beyond the rating
        overloads the motor), with the note's words; None when neither is known."""
        cands = []
        if model is not None and model.current_a:
            cands.append((model.current_a, f"the coefficient model's own {model.current_a:.2f} A on this supply"))
        if self.motor.max_current_a:
            cands.append((self.motor.max_current_a, f"the motor's rated {self.motor.max_current_a:g} A"))
        return max(cands) if cands else None

    def _figure_point(self, source: str, what: str, thrust_g: float, current_a: float | None, rpm: float | None, v_ref: float | None,
                      rho: float, supply: Callable[[float], float], i_bound: tuple[float, str] | None = None, part: bool = False) -> FigurePoint:
        """A full-throttle figure measured on this propeller (the matched table's top point or the published maximum: thrust_g with
        current_a and rpm, measured at v_ref in the bench's air, rho0) taken to the supply's loaded voltage V and density rho. It was
        measured at the ESC input with the bench's own ESC, so it is compared there and takes no ESC loss of its own. V solves
        V = supply(current(V)) by bisection. A figure that states no current is taken under `i_bound`, the most current per motor
        full throttle draws (`_current_bound`): V = supply(i_bound) is then a lower bound of the loaded voltage, so the figure scaled to
        it stays a lower bound of the thrust, which the note says; with nothing to bound the current V is the supply's voltage at no
        rotor current, the figure is no bound (`bounded` False) and the notes say the sag is not computed.

        The figure is taken down, never up. Below v_ref thrust and current scale by (V / v_ref)^2, the rule the published path applies
        at a fixed propeller (its rpm by V / v_ref with them, thrust ~ rpm^2); at or above v_ref the figure is held at v_ref. Into air
        thinner than the bench's, thrust and current scale by rho / rho0 at the figure's rpm (the same rpm moves air, and loads the motor,
        in proportion to the density); in denser air the figure is held at the bench's density. With no stated voltage it is used as
        published at V.

        Only where the figure is used as measured, at v_ref (or with no stated voltage) and at the bench's density, is it one operating
        point of the motor on this propeller, thrust, current, voltage and rpm: the figure's own rpm, else where this propeller lifts its
        thrust in the bench's air (`_rpm_lifting`). Anywhere else full throttle lifts more than the figure: below v_ref the scaled figure
        is part throttle (the motor needs n/KV + I Rm at the scaled point, its I Rm drop falling with I ~ V^2, so less than V, and full
        duty spins it faster than V / v_ref of the figure's rpm); above v_ref the motor spins faster; in thinner air the propeller needs
        less torque at the figure's rpm, so full duty spins it faster; in denser air the motor slows under the larger torque, but its
        current, and rho n^2 with it, rises above the figure's. The figure's thrust and current are then lower bounds of the
        full-throttle thrust and current, V (the pack under that current) an upper bound of the loaded voltage, and the figure's rpm
        carried to V in this air (times V / v_ref below v_ref, times sqrt(rho0 / rho) in denser air) a lower bound of the full-throttle
        rpm, its `floor`.

        A point that states a throttle below 100 % (`part`) is part throttle where it was measured: its thrust, current and rpm, taken
        to V the same way, are lower bounds of full throttle there too, never one operating point."""
        k = rho / self.rho0
        kd = min(1.0, k)  # thrust and current follow the density down into thinner air at the figure's rpm, never up
        notes: list[str] = []
        if part:
            notes.append(f"{what}: measured below full throttle, so a lower bound of the full-throttle thrust, current and rpm only, never one operating point, "
                         "and no figure for the ratings or the stand")

        def ratio(v: float) -> float:  # the figure's scale to V: rpm ~ V at a fixed propeller, below the measuring voltage only
            return 1.0 if v_ref is None or v >= v_ref else v / v_ref

        def scale(v: float) -> float:  # thrust and current ~ V^2
            return ratio(v) ** 2

        v_top = supply(0.0)
        i: float | None = None
        bounded = True
        taken_under: float | None = None
        if current_a is None:
            if i_bound is not None:
                taken_under = i_bound[0]
                v = supply(taken_under)
                notes.append(f"{what}: no current published with it, so the pack is taken under at most {i_bound[1]} per motor: {v:.2f} V, a lower "
                             "bound of the loaded voltage")
            else:
                v, bounded = v_top, False
                notes.append(f"{what}: no current published with it, and no coefficient model and no rated motor current bound it, so the pack's "
                             f"sag at full throttle is not computed: taken at the unloaded {v:.2f} V, an estimate, not a bound")
        elif supply(current_a * kd * scale(v_top)) >= v_top:  # a stiff supply: no sag, the point at the supply's own voltage
            v = v_top
            i = current_a * kd * scale(v)
        else:
            lo, hi = 0.0, v_top  # f(V) = V - supply(current(V)) rises with V: negative at 0, positive at v_top
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                if mid - supply(current_a * kd * scale(mid)) < 0.0:
                    lo = mid
                else:
                    hi = mid
            v = 0.5 * (lo + hi)
            i = current_a * kd * scale(v)
        s, r = scale(v), ratio(v)
        thrust_n = thrust_g / 1000.0 * G * kd * s
        below = v_ref is not None and v < v_ref  # measured above the loaded pack: scaled down to it, part throttle there
        held = v_ref is not None and v > v_ref  # measured below the loaded pack: held at its own voltage
        thin, dense = k < 1.0, k > 1.0
        pack = "loaded pack" if bounded else "unloaded pack"
        if v_ref is None:
            notes.append(f"{what}: no measuring voltage stated, used as published at {v:.2f} V")
        elif below:
            notes.append(f"{what}, measured at {v_ref:g} V, scaled to the {v:.2f} V {pack} by (V/V_ref)^2 = {s:.3f} "
                         "(thrust and current ~ V^2 at a fixed propeller): that is part throttle there, since the motor's I Rm drop falls with "
                         "the current, so full duty spins it faster than V/V_ref of the figure's rpm")
        elif held:
            notes.append(f"{what}, measured at {v_ref:g} V, below the {v:.2f} V {pack}: held at {v_ref:g} V, never scaled up")
        else:
            notes.append(f"{what}, measured at {v_ref:g} V, the {pack}'s voltage: used as measured")
        if thin:
            notes.append(f"{what}: scaled by rho/rho0 = {k:.3f} at its own rpm into air thinner than the bench's ({rho:.4f} against {self.rho0:.4f} kg/m3), "
                         "where the propeller needs less torque at that rpm: that is part throttle there, and full duty spins the propeller faster")
        elif dense:
            notes.append(f"{what}: held at the bench's density, never scaled up by rho/rho0 = {k:.3f}: in air denser than the bench's ({rho:.4f} against "
                         f"{self.rho0:.4f} kg/m3) the propeller needs more torque at its rpm than full duty gives, so the motor slows, draws more current and lifts more")
        one_point = bounded and not part and not (below or held or thin or dense)  # used as measured, at full throttle, its voltage and the bench's density
        if bounded and not one_point:
            notes.append(f"{what}: its thrust is a lower bound of the full-throttle thrust here" + ("" if i is None else
                         f" and its current a lower bound of the current; {v:.2f} V, the pack under that current, is an upper bound of the loaded voltage"))
        # the figure's rpm in the bench's air, at its own voltage (n_ref) and with its thrust at V (n_pt = n_ref V / v_ref below v_ref)
        n_ref: float | None
        n_pt: float | None
        if rpm:
            n_ref, n_pt, origin = rpm, rpm * r, source
            at = f"its own {rpm:g} rpm" + (f", scaled by V/V_ref = {r:.3f} to {n_pt:.0f} rpm with its thrust (thrust ~ rpm^2 at a fixed propeller)" if r < 1.0
                                           else ", as measured")
        elif (lift := self._rpm_lifting(thrust_g / 1000.0 * G * s)) is not None:
            n_pt, origin, how = lift
            n_ref = n_pt / r
            at = "no rpm published with it; " + how
        else:
            n_ref = n_pt = None
            origin, at = "", ""
        floor: float | None = None
        if n_pt is not None and bounded and not one_point:  # a bound: the figure's rpm carried to V in this air, a part-throttle rpm full throttle exceeds
            dens_lo = math.sqrt(min(1.0, 1.0 / k))
            floor = n_pt * dens_lo
            notes.append(f"{what}: {at}; that is " + ("a part-throttle rpm at the loaded pack" if below else "its rpm in the bench's air" + (f" at {v_ref:g} V" if held else ""))
                         + f", so full throttle here turns at least {floor:.0f} rpm" + (f" (x sqrt(rho0/rho) = {dens_lo:.3f}: in denser air full throttle draws more "
                                                                                         "current than the figure, so rho n^2 rises above rho0 n^2)" if dense else ""))
        elif n_pt is not None:
            notes.append(f"{what}: {at}")
        return FigurePoint(source, what, thrust_g, rpm, taken_under, part, thrust_n, i, v, v_ref, current_a, k, v_top, one_point, below, held, bounded,
                           n_ref, n_pt, origin, at, floor, notes)

    def _figure_rpm(self, fp: FigurePoint, model: RotorFullThrottle | None, floor: float | None, bounds: Sequence[FigurePoint] = ()) -> RotorFullThrottle:
        """The full-throttle point where the measured figure `fp` gives the thrust: its thrust, current and loaded voltage, and the rpm.
        `floor` is the largest rpm floor of every figure measured on this propeller (`full_throttle`), the least full throttle turns here;
        `bounds` the figures that are lower bounds, whose estimates from above bound the rpm (`_upper_of`).

        Used as measured the figure is one operating point and the rpm is its own. Off it, with a coefficient model on the same supply,
        the rpm is the model's own held between the floor and the estimate from above (`_between`): min(upper, max(model, floor)),
        continuous in every input; the model below the floor contradicts the measurement and the floor holds (rpm_source 'floor'); above
        the estimate from above, that estimate holds ('upper_estimate'). Without a model the rpm is that estimate, never below the floor.
        Without an rpm of the figure or a thrust coefficient: the motor's no-load estimate at the most the loaded voltage can be
        (`_fallback_rpm`, 'fallback'), never below the floor. An estimate at the unloaded pack (a figure no current bounds) proves no
        floor and is no operating point; the point is marked unverified. The notes name every bound and estimate."""
        notes = list(fp.notes)
        what, v, i = fp.what, fp.v, fp.current_a
        if fp.n_ref is None or fp.n_pt is None:  # nothing gives the rpm (and with no thrust coefficient no model exists)
            v_hi = v if fp.i_ref is not None else fp.v_top  # the most the loaded voltage can be
            rpm_v, rpm_source = self._fallback_rpm(v_hi)
            floored = floor is not None and floor > rpm_v  # the motor record cannot turn what another figure proves: the floor holds
            notes.append(f"{what}: no rpm published with it; no thrust coefficient for the propeller and no rpm in a matched table; {rpm_v:.0f} rpm "
                         f"from the motor's no-load estimate at the {v_hi:.2f} V {'loaded pack' if fp.i_ref is not None else 'unloaded pack, the most the loaded voltage can be'}, "
                         "not the figure's own" + (f"; below the {floor:.0f} rpm another figure proves here, so that floor" if floored else ""))
            if floored and floor is not None:
                named = self._floor_figure([b for b in bounds if b.bounded], floor, fp).source
                return RotorFullThrottle(fp.thrust_n, floor, i, v, None, fp.source, notes, "floor", fp.bounded, rpm_figure=named)
            return RotorFullThrottle(fp.thrust_n, rpm_v, i, v, None, fp.source, notes, rpm_source, fp.bounded, rpm_figure=fp.source)
        if fp.one_point and (floor is None or fp.n_pt >= floor):
            return RotorFullThrottle(fp.thrust_n, fp.n_pt, i, v, None, fp.source, notes, fp.origin, rpm_figure=fp.source)
        least = max(fp.floor or 0.0, floor or 0.0)
        if floor is not None and fp.floor is not None and floor > fp.floor:
            notes.append(f"{what}: another figure measured on this propeller proves at least {floor:.0f} rpm here")
        rated = [b for b in bounds if b.bounded] or [fp]
        n_hi, up_fig = self._upper_of(rated, least)
        if model is not None and model.rpm:
            rpm, src, words = self._between(model, least, n_hi)
            notes.append(f"{what}: {words}")
            if src == "upper_estimate":
                self._upper_rpm(up_fig, least, notes)
            named = {"model": "", "upper_estimate": up_fig.source, "floor": self._floor_figure(rated, least, fp).source}[src]
            return RotorFullThrottle(fp.thrust_n, rpm, i, v, None, fp.source, notes, src, fp.bounded, rpm_figure=named)
        self._upper_rpm(up_fig, least, notes)
        if n_hi <= least:  # the estimate from above meets the floor (the motor record cannot turn more): the floor holds
            return RotorFullThrottle(fp.thrust_n, least, i, v, None, fp.source, notes, "floor", fp.bounded, rpm_figure=self._floor_figure(rated, least, fp).source)
        return RotorFullThrottle(fp.thrust_n, n_hi, i, v, None, fp.source, notes, "upper_estimate", fp.bounded, rpm_figure=up_fig.source)

    @staticmethod
    def _floor_figure(figs: Sequence[FigurePoint], least: float, default: FigurePoint) -> FigurePoint:
        """The figure that proves the floor `least` (its floor, or its own rpm where it is one operating point), else `default`."""
        for f in figs:
            if (f.floor if f.floor is not None else (f.n_pt if f.one_point else None)) == least:
                return f
        return default

    def _upper_of(self, figs: Sequence[FigurePoint], least: float) -> tuple[float, FigurePoint]:
        """The estimate from above of the full-throttle rpm the figures give, never below `least`: the smallest of each figure's own
        (`_upper_rpm`; below a figure's voltage that is an upper bound), with the figure that gives it (its note: `_upper_rpm` with a
        list). The same figures give it whichever candidate gives the thrust, so the rpm is continuous where the thrust passes from a
        figure to the model."""
        rows = [(self._upper_rpm(f, least), f) for f in figs if f.n_ref is not None and f.n_pt is not None]
        n_hi, fig = min(rows, key=lambda r: r[0])
        return n_hi, fig

    def _between(self, model: RotorFullThrottle, least: float, n_hi: float) -> tuple[float, str, str]:
        """The rpm the coefficient model's own full-throttle point gives where the figures prove at least `least` and bound it by
        `n_hi` from above (never below `least`): min(n_hi, max(model, least)), with its rpm source ('floor' wherever `least` binds) and
        the note's words."""
        n = model.rpm or 0.0
        pt = f"the coefficient model's own point on this supply ({model.thrust_n / G * 1000.0:.0f} g at {model.v_in:.3f} V loaded)"
        if n > n_hi and n_hi <= least:  # the estimate from above meets the floor: the floor holds
            return least, "floor", f"{pt} turns {n:.0f} rpm, above the {n_hi:.0f} rpm the estimate from above allows, which is the floor the figures prove"
        if n > n_hi:
            return n_hi, "upper_estimate", f"{pt} turns {n:.0f} rpm, above the {n_hi:.0f} rpm the estimate from above allows, so that estimate"
        if n >= least:
            return n, "model", f"full-throttle rpm {n:.0f}, {pt}, at least the {least:.0f} rpm the figures prove and within the {n_hi:.0f} rpm estimate from above"
        return least, "floor", (f"{pt} turns {n:.0f} rpm, below the {least:.0f} rpm the figures measured on this propeller prove: it contradicts the "
                                "measurement, so the floor holds, the least full throttle turns here")

    def _upper_rpm(self, fp: FigurePoint, least: float, notes: list[str] | None = None) -> float:
        """The estimate from above of the full-throttle rpm a measured figure gives, never below `least` (the largest floor), with its
        note appended to `notes` where a list is given (the search reads the number alone), at V the most the loaded voltage can be (the
        pack under the figure's own current, else at no rotor current, `v_top`):
        below the figure's voltage the most the rotor turns at V while drawing at least the figure's current (`_rpm_ceiling`, an
        upper bound with the figure's own resistance at the ESC input, which meets the figure's own rpm at its own point; the figure's
        rpm times V / v_ref is part throttle there); at or above it the figure's rpm at its own voltage times V / v_ref (above v_ref the
        rpm rises less than the voltage, the current rising with it and the motor's I Rm drop too), times sqrt(rho0 / rho) in thinner
        air (full throttle there draws no more current than the figure at the bench, so rho n^2 stays below rho0 n^2), within that
        most. Where that most lies below the floor (a motor record whose KV cannot turn the figure's rpm), the floor stands."""
        assert fp.n_ref is not None and fp.n_pt is not None
        what, v_ref, k = fp.what, fp.v_ref, fp.k
        # the most the loaded voltage can be: the pack under the figure's own current where it states one (full throttle draws at least
        # that), else the pack at no rotor current (a figure taken under a current bound sits at a lower bound of the voltage)
        v = fp.v if fp.i_ref is not None else fp.v_top
        below, held = v_ref is not None and v < v_ref, v_ref is not None and v > v_ref
        # the figure's own point (its rpm as the notes give it) gives its resistance at the ESC input, at full duty only: a part-throttle
        # point's ESC switched less than its voltage, so the motor record's resistance bounds the rpm instead
        own = (fp.n_ref, v_ref, fp.i_ref) if v_ref and fp.i_ref and not fp.part_throttle else None
        # the most full throttle turns at V while drawing at least the figure's current
        ceiling, ceiling_how = self._rpm_ceiling(v, fp.current_a, own, words=notes is not None)
        if below or fp.part_throttle:  # the figure's rpm (times V / v_ref) is part throttle here, a lower bound: the most the motor turns bounds it
            n_hi = max(least, ceiling)
            if notes is not None:
                notes.append(f"{what}: {n_hi:.0f} rpm, " + (f"an upper bound: {ceiling_how}" if ceiling >= least else
                             f"the floor: it lies above {ceiling_how}, which the motor record cannot reach"))
            return n_hi
        dens_hi = math.sqrt(max(1.0, 1.0 / k))
        v_chk = v if v_ref is None else v_ref
        rv = 1.0 if v_ref is None else v / v_ref
        raw = fp.n_ref * rv * dens_hi
        n_hi = max(least, min(raw, ceiling))
        if notes is None:
            return n_hi
        how = f"the figure's {fp.n_ref:.0f} rpm at {v_chk:g} V" + (f" x V/V_ref = {rv:.3f}" if rv != 1.0 else "") + (
            f" x sqrt(rho0/rho) = {dens_hi:.3f}" if dens_hi > 1.0 else "")
        if raw > ceiling:  # within the ceiling, unless the floor lies above it (then the floor stands)
            how += f", held to {ceiling_how}" if ceiling >= least else f", above {ceiling_how}, so the floor's {least:.0f} rpm"
        elif raw < least:
            how += f", below the {least:.0f} rpm floor, so the floor"
        why = ([f"above {v_ref:g} V the rpm rises less than the voltage, its current rising with it and the motor's I Rm drop too"] if held else []) + (
            ["in thinner air full throttle draws no more current than the figure at the bench, so rho n^2 stays below rho0 n^2"] if k < 1.0 else []) + (
            ["in denser air the motor slows under the larger torque"] if k > 1.0 else [])
        notes.append(f"{what}: {n_hi:.0f} rpm, an upper estimate: {how}" + (f" (full throttle turns slower: {'; '.join(why)})" if why else ""))
        return n_hi

    def _rpm_lifting(self, thrust_n: float) -> tuple[float, str, str] | None:
        """Where the figure that gives the thrust carries no rpm of this propeller: the rpm at which the propeller lifts thrust_n, the
        figure's thrust in the bench's air (rho0), with its rpm source and the note's words. The propeller's thrust coefficient
        (`PropModel.rps_for_thrust`, 'propeller'); else the thrust coefficient of the matched table's highest-rpm point, a point
        measured on this motor and propeller in the same air, with thrust ~ rpm^2 at a fixed propeller ('table_estimate', an estimate:
        a coefficient that changes with rpm moves it); None without either."""
        n = self.prop.rps_for_thrust(thrust_n, self.rho0)
        if n is not None:
            return n * 60.0, "propeller", f"{n * 60.0:.0f} rpm, where the propeller's thrust coefficient {self.prop.ct0:g} gives that thrust in the bench's air"
        pts = [p for p in self.table.points if p.rpm and p.thrust_g > 0] if self.table is not None else []
        if not pts:
            return None
        hi = max(pts, key=lambda p: p.rpm or 0.0)
        n_hi = hi.rpm or 0.0
        rpm = n_hi * math.sqrt(thrust_n / (hi.thrust_g / 1000.0 * G))
        return rpm, "table_estimate", (f"{rpm:.0f} rpm, where the thrust coefficient of the matched table's {hi.thrust_g:g} g point at {n_hi:g} rpm "
                                       "gives that thrust (no coefficient for the propeller; thrust ~ rpm^2 at a fixed propeller), an estimate, not the figure's own")

    def _torque_at_rpm(self, rpm: float, rho: float) -> float:
        """The propeller's torque at rpm and density rho (N m); 0 without a power coefficient."""
        return self.prop.torque_at_rps(rpm / 60.0, rho) or 0.0

    def _model_full_throttle(self, rho: float, supply: Callable[[float], float], r_esc: float | None = None) -> RotorFullThrottle | None:
        """The coefficient model with the DC motor: the rpm where E + I Rm equals the supply's voltage at the motor's current less
        I R_esc, I from the propeller's torque (`MotorModel.max_rpm_at_voltage`, bounded by the no-load speed at the supply's voltage
        at no current), and the propeller's thrust and the motor's current at that rpm; None without ct0, cp0 and Rm/Io. `r_esc`
        replaces the ESC's resistance (`rating_current` takes none, the most current)."""
        if not (self.prop.ct0 and self.prop.cp0 and self.motor.has_dc_model):
            return None
        r_esc = self.motor.esc_r_ohm if r_esc is None else r_esc
        rpm = self.motor.max_rpm_at_voltage(supply(0.0), lambda n: self._torque_at_rpm(n, rho), supply=lambda i: supply(i) - i * r_esc)
        thrust = self.prop.thrust_at_rps(rpm / 60.0, rho) or 0.0
        if not thrust:
            return None
        i = self.motor.current_for_torque(self._torque_at_rpm(rpm, rho))
        v_in = supply(i)
        esc = f"less {i * r_esc:.3f} V across the ESC's {r_esc:g} ohm" if r_esc > 0 else "with no ESC resistance in the model"
        notes = [f"coefficient model: {rpm:.0f} rpm and {i:.2f} A per motor at {v_in - i * r_esc:.3f} V on the motor, the {v_in:.3f} V pack {esc}"]
        return RotorFullThrottle(thrust, rpm, i, v_in, v_in - i * r_esc, "model", notes, "model")

    def _rpm_ceiling(self, v_in: float, i_min: float | None, own: tuple[float, float, float] | None, words: bool = True) -> tuple[float, str]:
        """The most any full-throttle rpm reaches with v_in at the ESC input while the rotor draws at least i_min, and the note's words.
        The back-EMF is the voltage less the current's drop, n = KV (V - I R), so where v_in bounds the loaded voltage from above and
        i_min the current from below (what a measured figure off its own point gives, `_figure_point`: full throttle there
        draws more than the figure's current, so the pack sags below V) n is at most KV (v_in - i_min R). R is the figure's own
        resistance at the ESC input where the figure gives a current, own = (n_ref, v_ref, i_ref) with n_ref its rpm at v_ref in the
        bench's air (stated, else as `_rpm_lifting` gives it): R = (v_ref - n_ref / KV) / i_ref, the winding and the bench's ESC
        together. The figure stands for the rotor at the ESC input (it takes no ESC loss of its own), so that is the rotor's resistance
        the figure's thrust and current bounds rest on, and the bound meets the figure's rpm at its own point, so no rpm jumps there.
        Without it the motor record's winding Rm, the least resistance any ESC leaves (at least Io flows, the motor's no-load current),
        and without Rm KV v_in, the back-EMF at most the voltage. Returns (rpm, words); the words are empty where `words` is False (the
        search reads the number alone)."""
        m = self.motor
        if own is not None and i_min is not None and own[2] > 0:
            n_ref, v_ref, i_ref = own
            r_own = (v_ref - n_ref / m.kv) / i_ref
            if r_own >= 0.0:
                n = m.kv * max(0.0, v_in - i_min * r_own)
                return n, (f"the {n:.0f} rpm the rotor turns at most at {v_in:.2f} V while drawing at least the figure's {i_min:.2f} A, KV (V - I R) with "
                           f"the figure's own {r_own:.4f} ohm at the ESC input, (V_ref - n_ref/KV) / I_ref at {v_ref:g} V") if words else ""
        if m.rm_ohm is not None and m.rm_ohm > 0:
            io = m.io_a or 0.0
            cur = max(io, i_min or 0.0)
            n = m.kv * max(0.0, v_in - cur * m.rm_ohm)
            if not words:
                return n, ""
            if cur > io:
                return n, f"the {n:.0f} rpm the motor turns at most at {v_in:.2f} V while drawing at least the figure's {cur:.2f} A, KV (V - I Rm) with {m.rm_ohm:g} ohm"
            return n, f"the motor's {n:.0f} rpm no-load speed at {v_in:.2f} V, KV (V - Io Rm)"
        n = m.kv * v_in
        return n, f"the motor's {n:.0f} rpm no-load speed KV V at {v_in:.2f} V (no Rm in the motor record)" if words else ""

    def _fallback_rpm(self, v_in: float) -> tuple[float, str]:
        """The motor's no-load estimate at v_in, where nothing gives the rotor's full-throttle rpm: `MotorModel.max_rpm_at_voltage` at
        no torque (KV (v_in - Io Rm) with the DC model, its 10 % droop fallback without). Returns (rpm, 'fallback')."""
        return self.motor.max_rpm_at_voltage(v_in, lambda r: 0.0), "fallback"

    def full_throttle(self, rho: float, supply: Callable[[float], float]) -> RotorFullThrottle:
        """Full-throttle point of this rotor at density rho, fed by `supply(i)`: the voltage at the ESC input while every rotor draws i
        (the pack's loaded voltage, `performance.pack_supply`; a constant for a stiff supply). Candidates, each solved against the
        supply with its own current: every figure measured on this propeller (`_measured_figures`: the matched table's top point and the
        published maximum, once where they are the same measurement; `_figure_point`) and the coefficient model with the DC motor, where
        the motor sees the ESC input voltage less I R_esc (`_model_full_throttle`), one operating point. A figure off its own point is a
        lower bound of the full-throttle thrust, so the largest of them is what the measurement proves (a weaker one never stands for
        it), and the thrust is the lower of that and the model's own. Each bound also proves an rpm floor, and the largest floor holds
        whichever candidate gives the thrust: the rpm is the figure's own where the figure is used as measured, the model's own where it
        turns at least the floor, else an estimate from above, never below the floor (`_figure_rpm`, `_model_point`). A figure that states
        no current is taken under the most current full throttle draws (`_current_bound`); where nothing bounds it, it is no bound, it
        gives the thrust only where nothing else does, and the point is marked unverified. No candidate gives source 'none', zero thrust
        and the motor's no-load estimate at the supply's voltage at no current."""
        model = self._model_full_throttle(rho, supply)
        i_bound = self._current_bound(model)
        fps = [self._figure_point(*fig[:6], rho, supply, i_bound, part=fig[6]) for fig in self._measured_figures()]
        bounds = [fp for fp in fps if fp.bounded]
        floors = [fp.floor for fp in bounds if fp.floor is not None] + [fp.n_pt for fp in bounds if fp.one_point and fp.n_pt]
        floor = max(floors) if floors else None
        best = max(bounds, key=lambda fp: fp.thrust_n) if bounds else None  # the largest lower bound: the measurement's
        if model is not None and (best is None or model.thrust_n < best.thrust_n):
            ft = self._model_point(model, bounds, best, floor)
        else:
            if best is None and fps:  # only figures no current bounds, and no model: an estimate at the unloaded pack, unverified
                best = max(fps, key=lambda fp: fp.thrust_n)
            if best is None:
                v0 = supply(0.0)
                rpm, src = self._fallback_rpm(v0)
                return RotorFullThrottle(0.0, rpm, None, v0, None, "none",
                                         ["no full-throttle figure: no matched table, no published maximum, no coefficients with a motor model"], src)
            ft = self._figure_rpm(best, model, floor, bounds)
            for fp in bounds:
                if fp is not best:  # the weaker bound stands for nothing: the measurement proves the larger
                    ft.notes.append(f"{fp.what}: {fp.thrust_n / G * 1000.0:.1f} g at its {fp.v:.2f} V, a weaker lower bound than {best.what}'s "
                                    f"{best.thrust_n / G * 1000.0:.1f} g, so not the full-throttle thrust")
        ft.figures, ft.floor, ft.model = fps, floor, model
        return ft

    def _model_point(self, model: RotorFullThrottle, bounds: Sequence[FigurePoint], best: FigurePoint | None, floor: float | None) -> RotorFullThrottle:
        """The coefficient model's own full-throttle point where it gives the lower thrust: its thrust, current and voltage, one
        operating point. Its rpm is its own where no figure proves an rpm; else held between `floor`, the largest rpm the figures
        measured on this propeller prove, and their estimate from above (`_upper_of`, `_between`), as where a figure gives the thrust, so
        the rpm is continuous across the crossing: below the floor the model contradicts the measurement and the floor holds."""
        notes = list(model.notes)
        if best is not None:
            notes.append(f"the coefficient model gives the full-throttle thrust, {model.thrust_n / G * 1000.0:.1f} g, below {best.what}'s "
                         f"{best.thrust_n / G * 1000.0:.1f} g here" + ("" if best.one_point else ", a lower bound: the lower, the model's, is kept"))
        rated = [fp for fp in bounds if fp.n_ref is not None and fp.n_pt is not None]
        if floor is None or model.rpm is None or not rated:
            return RotorFullThrottle(model.thrust_n, model.rpm, model.current_a, model.v_in, model.v_motor, "model", notes, "model")
        n_hi, up_fig = self._upper_of(rated, floor)
        rpm, src, words = self._between(model, floor, n_hi)
        notes.append(words)
        named = ""
        if src == "upper_estimate":
            notes += up_fig.notes
            self._upper_rpm(up_fig, floor, notes)
            named = up_fig.source
        elif src == "floor":
            fig = self._floor_figure(rated, floor, up_fig)
            notes += fig.notes
            named = fig.source
        return RotorFullThrottle(model.thrust_n, rpm, model.current_a, model.v_in, model.v_motor, "model", notes, src, rpm_figure=named)

    def rating_candidates(self, rho: float, supply: Callable[[float], float]) -> list[RatingCandidate]:
        """The candidates of the full-throttle current per motor the ratings read on `supply` (`performance.rating_current`: the pack at
        full charge), each an upper estimate: the coefficient model's own full-throttle current on it without the ESC's own drop
        (which only lowers the current), and the most current each figure measured on this propeller (`_measured_figures`) allows at
        the pack's voltage V, solved under that current. Above the figure's voltage x (V / V_ref)^2: the rpm rises less than the
        voltage there, so the torque, and the current with it, less than V^2. Below it x V / V_ref: full throttle there turns at least
        V / V_ref of the figure's rpm (the figure scaled to V is part throttle, `_figure_point`), so the back-EMF is at least V / V_ref
        of the figure's and the current through the rotor's resistance, I = (V - E) / R, at most V / V_ref of the figure's. In air
        denser than the bench's x rho / rho0 as well (the same rpm needs that much more torque; full throttle there turns slower); in
        thinner air nothing (full throttle there draws less). A figure measured on another propeller is never read. Empty when nothing
        here gives a current."""
        k = rho / self.rho0
        out: list[RatingCandidate] = []
        model = self._model_full_throttle(rho, supply, r_esc=0.0)
        if model is not None and model.current_a:
            out.append(RatingCandidate("model", "the coefficient model", model.current_a, model.v_in, None, None,
                                       f"the coefficient model's own {model.current_a:.2f} A at the {model.v_in:.2f} V pack, without the ESC's drop"))
        for source, what, _t, i_ref, _n, v_ref, part in self._measured_figures():
            if not i_ref or part:  # a part-throttle point's current is a lower limit of full throttle's (`rating_minimums`), no upper estimate
                continue
            i0: float = i_ref
            vr = v_ref

            def up(v: float, i0: float = i0, vr: float | None = vr) -> float:
                return i0 * (1.0 if not vr else (v / vr) ** 2 if v > vr else v / vr) * max(1.0, k)

            v = _on_supply(supply, up)
            amps = up(v)
            how = f"{what}'s {i_ref:g} A" + (f" x (V/V_ref)^2 = {(v / vr) ** 2:.3f} at the {v:.2f} V pack" if vr and v > vr else
                                             (f" x V/V_ref = {v / vr:.3f} at the {v:.2f} V pack (below its {vr:g} V full throttle turns at least V/V_ref of its "
                                              "rpm, so I = (V - E) / R is at most V/V_ref of its current)") if vr else ", its voltage not stated: as published")
            out.append(RatingCandidate(source, what, amps, v, i_ref, vr, how + (f" x rho/rho0 = {k:.3f} in air denser than the bench's" if k > 1.0 else "")))
        return out

    def rating_minimums(self, rho: float, supply: Callable[[float], float]) -> list[RatingCandidate]:
        """Each point measured below full throttle on this propeller (`_measured_figures`, part throttle) as a lower limit of the
        full-throttle current per motor on `supply`: full throttle draws at least what part throttle drew at the same voltage, so its
        current is taken down, never up, x min(1, (V / V_ref)^2) below its voltage (a fixed propeller's current falls with V^2 at a
        given duty) and x min(1, rho / rho0) in thinner air (the same rpm draws less); V solves V = supply(I(V)). The rating is never
        below the largest (`performance.rating_current`)."""
        k = rho / self.rho0
        out: list[RatingCandidate] = []
        for source, what, _t, i_ref, _n, v_ref, part in self._measured_figures():
            if not i_ref or not part:
                continue
            i0: float = i_ref
            vr = v_ref

            def low(v: float, i0: float = i0, vr: float | None = vr) -> float:
                return i0 * (min(1.0, (v / vr) ** 2) if vr else 1.0) * min(1.0, k)

            v = _on_supply(supply, low)
            amps = low(v)
            how = (f"{what}'s {i_ref:g} A measured below full throttle, a lower limit" + (f" x (V/V_ref)^2 = {(v / vr) ** 2:.3f} at the {v:.2f} V pack"
                   if vr and v < vr else f" at the {v:.2f} V pack") + (f" x rho/rho0 = {k:.3f} in air thinner than the bench's" if k < 1.0 else ""))
            out.append(RatingCandidate(source, what, amps, v, i_ref, vr, how))
        return out

    def stand_minimums(self, v_full: float) -> list[tuple[str, str, float, float | None]]:
        """Each point measured below full throttle on this propeller as a lower limit of the thrust a stand carries at v_full in the
        bench's air: full throttle lifts at least what part throttle lifted at the same voltage, so its thrust is taken down, never up,
        x min(1, (v_full / V_ref)^2). (source, words, thrust g, the point's voltage or None); the stand figure is never below the
        largest (`performance.stand_thrust`)."""
        out: list[tuple[str, str, float, float | None]] = []
        for source, what, thrust_g, _i, _n, v_ref, part in self._measured_figures():
            if not part:
                continue
            down = min(1.0, (v_full / v_ref) ** 2) if v_ref else 1.0
            out.append((source, f"{what} measured below full throttle, a lower limit" + (f", x (V/V_ref)^2 = {down:.3f} at {v_full:.2f} V" if down < 1.0 else
                                                                                       f" at {v_full:.2f} V"), thrust_g * down, v_ref))
        return out

    def stand_candidates(self, v_full: float) -> list[tuple[str, str, float, float | None]]:
        """The candidates of the most thrust per motor a thrust stand carries on this propeller (`performance.stand_thrust`), each an
        upper estimate on a stiff bench supply at v_full in the bench's air: every figure measured on this propeller
        (`_measured_figures`) taken up, never down, x max(1, (v_full / V_ref)^2) (the rpm rises at most with the voltage, the thrust
        with rpm^2 at a fixed propeller), and the coefficient model's own full throttle there without an ESC drop (which only lowers
        it). (source, words, thrust g, the figure's voltage or None)."""
        out: list[tuple[str, str, float, float | None]] = []
        for source, what, thrust_g, _i, _n, v_ref, part in self._measured_figures():
            if part:  # a part-throttle point lifts less than the motor does on the stand: no stand figure
                continue
            up = max(1.0, (v_full / v_ref) ** 2) if v_ref else 1.0
            out.append((source, f"{what}" + (f" at {v_ref:g} V x (V/V_ref)^2 = {up:.3f} at {v_full:.2f} V" if up > 1.0 else
                                             f", as published (measured at {v_ref:g} V, at or above {v_full:.2f} V)" if v_ref else ", as published"),
                        thrust_g * up, v_ref))
        model = self._model_full_throttle(self.rho0, lambda _i: v_full, r_esc=0.0)
        if model is not None:
            out.append(("model", f"the coefficient model's own full throttle at {v_full:.2f} V in the bench's air, without an ESC drop",
                        model.thrust_n / G * 1000.0, None))
        return out

    def max_thrust_n(self, rho: float, v_pack: float) -> tuple[float, str]:
        """Full-throttle thrust from a stiff supply at v_pack: `full_throttle` with a constant supply (no pack sag; the ESC's drop still
        applies on the model path). The engine's callers use `performance.full_throttle`, which feeds the same method the loaded pack.
        Returns (newtons, source)."""
        ft = self.full_throttle(rho, lambda _i: v_pack)
        return ft.thrust_n, ft.source

    # ---------------------------------------------------------------- limits
    def max_rpm(self, rho: float, v_pack: float) -> tuple[float, str]:
        """Full-throttle rpm from a stiff supply at v_pack: `full_throttle`'s rpm with a constant supply and its rpm source
        (`RotorFullThrottle`). Returns (rpm, source)."""
        ft = self.full_throttle(rho, lambda _i: v_pack)
        return ft.rpm or 0.0, ft.rpm_source

    def tip_mach(self, rho: float, v_pack: float, speed_of_sound_ms: float, rpm: tuple[float, str] | None = None,
                 airspeed_ms: float = 0.0) -> tuple[float, str]:
        """Propeller tip Mach at full throttle (ENG-034): (pi D n / 60 + V) / a, V the airspeed the advancing tip meets in edgewise
        flight (PHY-029: the cruise airspeed; 0 in hover). `rpm` (rpm, source) is the full-throttle point's (`performance.full_throttle`,
        PHY-012), which the engine passes at full charge; without it, `max_rpm` from a stiff supply at v_pack."""
        rpm_v, src = rpm if rpm is not None else self.max_rpm(rho, v_pack)
        tip_ms = math.pi * self.prop.diameter_m * rpm_v / 60.0 + airspeed_ms
        return tip_ms / speed_of_sound_ms, src


def match_table(tables: list[ThrustTable], prop: PropModel, v_pack: float,
                v_tol: float = 0.06, d_tol_in: float = 0.15) -> ThrustTable | None:
    best = None
    for t in tables:
        if not table_fits_prop(t, prop, d_tol_in) or abs(t.voltage_v - v_pack) / v_pack > v_tol:
            continue
        if best is None or abs(t.voltage_v - v_pack) < abs(best.voltage_v - v_pack):
            best = t
    return best
