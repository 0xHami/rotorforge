"""Propeller aerodynamics: static coefficients, momentum-theory fallback, table calibration.

Static (hover) relations with n in rev/s and D in metres:
    T = ct0 * rho * n^2 * D^4          [N]
    P = cp0 * rho * n^3 * D^5          [W, shaft power]
When a propeller has no coefficients, momentum theory gives the ideal induced power
and a figure of merit from the policy table turns it into shaft power. Every fallback
is reported so the confidence model can widen the uncertainty.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..schema.components import ThrustTable

IN_TO_M = 0.0254


@dataclass
class PropModel:
    diameter_in: float
    pitch_in: float
    blades: int = 2
    ct0: float | None = None
    cp0: float | None = None
    fm_fallback: float = 0.6  # figure of merit used when cp0 is unknown
    source: str = "catalogue"  # "catalogue" | "calibrated" | "fallback"
    notes: list[str] = field(default_factory=list)

    @property
    def diameter_m(self) -> float:
        return self.diameter_in * IN_TO_M

    @property
    def disk_area_m2(self) -> float:
        return math.pi * (self.diameter_m / 2.0) ** 2

    # --- ideal / momentum theory ---------------------------------------------------
    def induced_velocity_hover(self, thrust_n: float, rho: float) -> float:
        return math.sqrt(max(thrust_n, 0.0) / (2.0 * rho * self.disk_area_m2))

    def ideal_power(self, thrust_n: float, rho: float) -> float:
        return thrust_n * self.induced_velocity_hover(thrust_n, rho)

    # --- static coefficient model -------------------------------------------------
    def rps_for_thrust(self, thrust_n: float, rho: float) -> float | None:
        if self.ct0 is None or self.ct0 <= 0:
            return None
        return math.sqrt(thrust_n / (self.ct0 * rho * self.diameter_m**4))

    def shaft_power(self, thrust_n: float, rho: float) -> float:
        """Shaft power to produce thrust_n in static conditions."""
        if self.ct0 and self.cp0:
            n = self.rps_for_thrust(thrust_n, rho)
            return self.cp0 * rho * n**3 * self.diameter_m**5
        return self.ideal_power(thrust_n, rho) / self.fm_fallback

    def figure_of_merit(self, thrust_n: float, rho: float) -> float:
        if self.ct0 and self.cp0:
            return self.ideal_power(thrust_n, rho) / self.shaft_power(thrust_n, rho)
        return self.fm_fallback

    def thrust_at_rps(self, n: float, rho: float) -> float | None:
        if self.ct0 is None:
            return None
        return self.ct0 * rho * n**2 * self.diameter_m**4

    def power_at_rps(self, n: float, rho: float) -> float | None:
        if self.cp0 is None:
            return None
        return self.cp0 * rho * n**3 * self.diameter_m**5

    def torque_at_rps(self, n: float, rho: float) -> float | None:
        p = self.power_at_rps(n, rho)
        if p is None or n <= 0:
            return None
        return p / (2.0 * math.pi * n)


def calibrate_from_table(
    table: ThrustTable,
    rho: float,
    motor_rm_ohm: float | None = None,
    motor_io_a: float | None = None,
    motor_kv: float | None = None,
    electrical_efficiency_fallback: float = 0.85,
) -> tuple[float | None, float | None, dict]:
    """Fit static ct0 / cp0 from a published thrust table.

    ct0 needs thrust and RPM. cp0 needs shaft power: if the motor's Rm/Io/KV are known
    the DC motor model converts electrical power to shaft power; otherwise a fallback
    electrical efficiency is applied and flagged. Returns (ct0, cp0, diagnostics).
    """
    d_m = table.prop_diameter_in * IN_TO_M
    cts: list[float] = []
    cps: list[float] = []
    used_fallback_eff = False
    for p in table.points:
        if p.rpm is None or p.rpm <= 0 or p.thrust_g <= 0:
            continue
        n = p.rpm / 60.0
        t_n = p.thrust_g / 1000.0 * 9.80665
        cts.append(t_n / (rho * n**2 * d_m**4))
        p_elec = p.power_w
        if p_elec is None and p.current_a is not None:
            v = p.voltage_v or table.voltage_v
            p_elec = v * p.current_a
        if p_elec is None or p_elec <= 0:
            continue
        if motor_rm_ohm is not None and motor_io_a is not None and motor_kv and p.current_a:
            e = p.rpm / motor_kv  # back-EMF
            p_shaft = max(0.0, (p.current_a - motor_io_a) * e)
            if p_shaft <= 0:
                continue
        else:
            p_shaft = p_elec * electrical_efficiency_fallback
            used_fallback_eff = True
        cps.append(p_shaft / (rho * n**3 * d_m**5))
    ct0 = _median(cts) if cts else None
    cp0 = _median(cps) if cps else None
    diag = {
        "points_used_ct": len(cts),
        "points_used_cp": len(cps),
        "ct_spread": (max(cts) - min(cts)) / ct0 if cts and ct0 else None,
        "cp_spread": (max(cps) - min(cps)) / cp0 if cps and cp0 else None,
        "used_fallback_efficiency": used_fallback_eff,
    }
    return ct0, cp0, diag


def typical_ct0(blades: int, pitch_ratio: float) -> float:
    """Fallback static thrust coefficient for multirotor propellers (20 % uncertainty).

    Multirotor props with pitch/diameter around 0.4-0.6 sit near ct0 0.09-0.11 for two
    blades and 0.12-0.15 for three. This is only used to estimate RPM when no table and
    no coefficient exist; power still comes from momentum theory with a figure of merit.
    """
    base = {2: 0.10, 3: 0.13, 4: 0.15}.get(blades, 0.13)
    return base * (1.0 + 0.5 * (pitch_ratio - 0.5))


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else 0.5 * (s[m - 1] + s[m])
