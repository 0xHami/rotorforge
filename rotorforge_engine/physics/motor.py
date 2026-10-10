"""Brushless motor: the DC-equivalent model (KV, Rm, Io).

    Kt   = 60 / (2 pi KV)            [N m / A], KV in rpm/V
    E    = RPM / KV                  back-EMF
    V_m  = E + I * Rm                motor terminal voltage (ESC output)
    tau  = Kt * (I - Io)
    P_sh = tau * omega = (I - Io) * E
    duty = V_m / V_pack              throttle the ESC must apply

Accurate to roughly +/-10 % in the efficient operating band; iron and switching losses
are not modelled separately, which is why Rm/Io values fitted from real tables (eCalc,
benches) are preferred over nameplate values.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class MotorModel:
    kv: float
    rm_ohm: float | None = None
    io_a: float | None = None
    max_current_a: float | None = None
    max_power_w: float | None = None
    electrical_efficiency_fallback: float = 0.85
    esc_efficiency: float = 0.97

    @property
    def has_dc_model(self) -> bool:
        return self.rm_ohm is not None and self.io_a is not None and self.rm_ohm > 0

    @property
    def kt(self) -> float:
        return 60.0 / (2.0 * math.pi * self.kv)

    def back_emf(self, rpm: float) -> float:
        return rpm / self.kv

    def current_for_torque(self, torque_nm: float) -> float:
        if not self.has_dc_model:
            raise ValueError("DC model needs Rm and Io")
        return torque_nm / self.kt + (self.io_a or 0.0)

    def operating_point(self, rpm: float, shaft_power_w: float, v_pack: float) -> dict:
        """Electrical state to deliver shaft_power_w at rpm from a pack at v_pack.

        Returns dict(current_a, v_motor, duty, p_elec_w, p_pack_w, efficiency, mode).
        """
        omega = rpm * 2.0 * math.pi / 60.0
        if self.has_dc_model:
            torque = shaft_power_w / omega if omega > 0 else 0.0
            i = self.current_for_torque(torque)
            v_m = self.back_emf(rpm) + i * self.rm_ohm
            p_elec = v_m * i
            mode = "dc_model"
        else:
            p_elec = shaft_power_w / self.electrical_efficiency_fallback
            v_m = self.back_emf(rpm) / 0.9  # assume ~10 % resistive drop; fallback only
            i = p_elec / v_m if v_m > 0 else 0.0
            mode = "fallback_efficiency"
        p_pack = p_elec / self.esc_efficiency
        duty = v_m / v_pack if v_pack > 0 else float("inf")
        return {
            "current_a": i,
            "v_motor": v_m,
            "duty": duty,
            "p_elec_w": p_elec,
            "p_pack_w": p_pack,
            "pack_current_a": p_pack / v_pack if v_pack > 0 else float("inf"),
            "efficiency": shaft_power_w / p_elec if p_elec > 0 else 0.0,
            "mode": mode,
        }

    def max_rpm_at_voltage(self, v_pack: float, torque_at_rpm) -> float:
        """Full-throttle RPM where V_pack = E + I(rpm) * Rm, with I from the prop torque curve.

        torque_at_rpm(rpm) -> N m. Bisection on a monotonic function.
        """
        if not self.has_dc_model:
            return 0.9 * self.kv * v_pack  # fallback: 10 % loaded droop
        lo, hi = 0.0, self.kv * v_pack
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            i = self.current_for_torque(torque_at_rpm(mid))
            v_needed = self.back_emf(mid) + i * self.rm_ohm
            if v_needed < v_pack:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)
