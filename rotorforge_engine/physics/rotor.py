"""One rotor = motor + propeller at a pack voltage and air density.

Three ways to get the electrical state for a required thrust, in order of preference:
  1. "table"    - a published/measured thrust table for this exact motor + prop + voltage,
                  interpolated at the required thrust and density-corrected;
  2. "model"    - static coefficients (ct0/cp0) + the DC motor model;
  3. "fallback" - momentum theory with a figure of merit and a fallback efficiency.
The mode and its uncertainty are reported with every number.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..schema.components import ThrustTable
from .motor import MotorModel
from .propeller import PropModel

G = 9.80665
TABLE_RHO = 1.225  # ISA sea-level air density, kg/m3: the engine takes a published thrust table (and coefficients fitted to one) at it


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
class RotorUnit:
    motor: MotorModel
    prop: PropModel
    published_max_thrust_g: float | None = None  # manufacturer peak at the design voltage
    published_max_thrust_v: float | None = None
    table: ThrustTable | None = None  # matched table, if any
    table_uncertainty: float = 0.08
    model_uncertainty: float = 0.10
    fallback_uncertainty: float = 0.20
    rho0: float = TABLE_RHO

    # ---------------------------------------------------------------- tables
    def _table_curve(self) -> list[tuple[float, float, float]] | None:
        """(thrust_n, pack_w, current_a) ascending, from the matched table."""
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

    def _interp_table(self, thrust_n: float, rho: float, v_pack: float) -> RotorState | None:
        """The table's power at the required thrust, density-corrected once. Assumes the table was taken at `rho0`. With constant
        coefficients P = CP / CT^1.5 * T^1.5 / (sqrt(rho) D), so the same thrust at density rho costs sqrt(rho0 / rho) times the
        table's power at that thrust; the table is read at the thrust itself (reading it at T rho0 / rho as well would count the
        density twice). The most the table can give at rho is its top thrust times rho / rho0 (the same top rpm), the figure
        `max_thrust_n` takes. Outside the measured thrusts the same law extrapolates with T^1.5: below the first point, and in air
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
            notes.append("motor Rm/Io unknown: fallback electrical efficiency used")
        if self.prop.cp0 is None:
            how = f" ({self.prop.fm_fallback_from})" if self.prop.fm_fallback_from else ""
            notes.append(f"no cp0: momentum theory with figure of merit {self.prop.fm_fallback:.2f}{how}")
        return RotorState(thrust_n, rpm, shaft, op["p_pack_w"], op["pack_current_a"], op["duty"], mode, unc, notes)

    def state_for_thrust(self, thrust_n: float, rho: float, v_pack: float) -> RotorState:
        st = self._interp_table(thrust_n, rho, v_pack)
        if st is not None:
            return st
        return self._model(thrust_n, rho, v_pack)

    # ---------------------------------------------------------------- limits
    def predicted_max_thrust_n(self, rho: float, v_pack: float) -> float | None:
        """Model prediction of full-throttle thrust (requires ct0/cp0 and the DC model)."""
        if not (self.prop.ct0 and self.prop.cp0 and self.motor.has_dc_model):
            return None

        def torque_at_rpm(rpm: float) -> float:
            return self.prop.torque_at_rps(rpm / 60.0, rho) or 0.0

        rpm_max = self.motor.max_rpm_at_voltage(v_pack, torque_at_rpm)
        return self.prop.thrust_at_rps(rpm_max / 60.0, rho) or 0.0

    def max_rpm(self, rho: float, v_pack: float) -> tuple[float, str]:
        """Full-throttle rpm: the DC model against the prop torque curve when both exist, else the matched
        table's highest rpm, else the loaded-droop fallback (0.9 KV V). Returns (rpm, source)."""
        if self.prop.ct0 and self.prop.cp0 and self.motor.has_dc_model:
            rpm = self.motor.max_rpm_at_voltage(v_pack, lambda r: self.prop.torque_at_rps(r / 60.0, rho) or 0.0)
            return rpm, "model"
        if self.table is not None:
            rpms = [p.rpm for p in self.table.points if p.rpm]
            if rpms:
                return max(rpms), "table"
        return self.motor.max_rpm_at_voltage(v_pack, lambda r: 0.0), "fallback"

    def tip_mach(self, rho: float, v_pack: float, speed_of_sound_ms: float) -> tuple[float, str]:
        """Propeller tip Mach at full throttle (ENG-034): pi D n / a."""
        rpm, src = self.max_rpm(rho, v_pack)
        tip_ms = math.pi * self.prop.diameter_m * rpm / 60.0
        return tip_ms / speed_of_sound_ms, src

    def max_thrust_n(self, rho: float, v_pack: float) -> tuple[float, str]:
        """Best available full-throttle thrust at this density: (newtons, source).

        Published figures are density-scaled (thrust ~ rho at the same rpm). Where both a
        published figure and a model prediction exist, the lower is used and the gap is
        reported by the plausibility checks.
        """
        candidates: list[tuple[float, str]] = []
        if self.table is not None:
            curve = self._table_curve()
            if curve:
                candidates.append((curve[-1][0] * rho / self.rho0, "table"))
        if self.published_max_thrust_g:
            scale = rho / self.rho0
            if self.published_max_thrust_v and v_pack < self.published_max_thrust_v:
                # lower voltage: thrust roughly ~ V^2 at fixed prop until current limit; conservative
                scale *= (v_pack / self.published_max_thrust_v) ** 2
            candidates.append((self.published_max_thrust_g / 1000.0 * G * scale, "published"))
        pred = self.predicted_max_thrust_n(rho, v_pack)
        if pred:
            candidates.append((pred, "model"))
        if not candidates:
            return 0.0, "none"
        return min(candidates, key=lambda c: c[0])


def match_table(tables: list[ThrustTable], prop: PropModel, v_pack: float,
                v_tol: float = 0.06, d_tol_in: float = 0.15) -> ThrustTable | None:
    best = None
    for t in tables:
        if abs(t.prop_diameter_in - prop.diameter_in) > d_tol_in or t.prop_blades != prop.blades:
            continue
        if abs(t.voltage_v - v_pack) / v_pack > v_tol:
            continue
        if t.prop_pitch_in is not None and abs(t.prop_pitch_in - prop.pitch_in) > 0.6:
            continue
        if best is None or abs(t.voltage_v - v_pack) < abs(best.voltage_v - v_pack):
            best = t
    return best
