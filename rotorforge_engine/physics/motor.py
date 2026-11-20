"""Brushless motor: the DC-equivalent model (KV, Rm, Io), fed through an ESC with a series resistance.

    Kt   = 60 / (2 pi KV)            [N m / A], KV in rpm/V
    E    = RPM / KV                  back-EMF
    V_m  = E + I * Rm                motor terminal voltage (ESC output)
    tau  = Kt * (I - Io)
    P_sh = tau * omega = (I - Io) * E
    P_esc = I^2 * R_esc              ESC conduction loss: the motor current flows through the switches all the time
    duty = (V_m + I * R_esc) / V_in  throttle the ESC must apply from its input voltage
    full throttle: V_in - I * R_esc = E + I * Rm

Accurate to roughly +/-10 % in the efficient operating band; iron and switching losses
are not modelled separately, which is why Rm/Io values fitted from real tables (eCalc,
benches) are preferred over nameplate values. The ESC is a series resistance, the way
eCalc's xcopterCalc models a controller (PHY-012); without a DC model the fallback
efficiency stands for motor and ESC together and no separate ESC loss is added.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass
class MotorModel:
    kv: float
    rm_ohm: float | None = None
    io_a: float | None = None
    max_current_a: float | None = None
    max_power_w: float | None = None
    electrical_efficiency_fallback: float = 0.85
    esc_r_ohm: float = 0.0  # series resistance of the ESC channel feeding this motor (0: no ESC in the model)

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

        With the DC model the ESC's loss is I^2 R_esc at the motor current and the duty covers the ESC's drop; on the fallback
        efficiency (no Rm/Io) that efficiency is motor and ESC together, so no ESC loss is added. Returns dict(current_a, v_motor,
        duty, p_elec_w, p_esc_w, p_pack_w, pack_current_a, efficiency, mode).
        """
        omega = rpm * 2.0 * math.pi / 60.0
        if self.has_dc_model:
            torque = shaft_power_w / omega if omega > 0 else 0.0
            i = self.current_for_torque(torque)
            v_m = self.back_emf(rpm) + i * self.rm_ohm
            p_elec = v_m * i
            p_esc = i * i * self.esc_r_ohm
            v_out = v_m + i * self.esc_r_ohm  # what the ESC switches from its input to drive v_m through its own resistance
            mode = "dc_model"
        else:
            p_elec = shaft_power_w / self.electrical_efficiency_fallback
            v_m = self.back_emf(rpm) / 0.9  # assume ~10 % resistive drop; fallback only
            i = p_elec / v_m if v_m > 0 else 0.0
            p_esc = 0.0  # inside the fallback efficiency
            v_out = v_m
            mode = "fallback_efficiency"
        p_pack = p_elec + p_esc
        duty = v_out / v_pack if v_pack > 0 else float("inf")
        return {
            "current_a": i,
            "v_motor": v_m,
            "duty": duty,
            "p_elec_w": p_elec,
            "p_esc_w": p_esc,
            "p_pack_w": p_pack,
            "pack_current_a": p_pack / v_pack if v_pack > 0 else float("inf"),
            "efficiency": shaft_power_w / p_elec if p_elec > 0 else 0.0,
            "mode": mode,
        }

    def max_rpm_at_voltage(self, v_pack: float, torque_at_rpm: Callable[[float], float], supply: Callable[[float], float] | None = None) -> float:
        """Full-throttle RPM where the voltage at the motor terminals equals E + I(rpm) * Rm, with I from the prop torque curve.

        torque_at_rpm(rpm) -> N m. `supply(I)`, when given, is the voltage the ESC can put on the motor terminals at full duty
        while the motor draws I (the pack's loaded voltage less the ESC's drop); without it the terminals see v_pack whatever
        the current (a stiff supply). v_pack also bounds the search (no-load speed KV * v_pack). Bisection on a monotonic function.
        """
        if not self.has_dc_model:
            return 0.9 * self.kv * v_pack  # fallback: 10 % loaded droop
        lo, hi = 0.0, self.kv * v_pack
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            i = self.current_for_torque(torque_at_rpm(mid))
            v_needed = self.back_emf(mid) + i * self.rm_ohm
            v_avail = v_pack if supply is None else supply(i)
            if v_needed < v_avail:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)


def esc_class_resistance(classes: Sequence[Sequence[float]], cont_current_a: float | None) -> tuple[float, float] | None:
    """The series resistance of an ESC by its current class: (ohms, class current A) from `classes`, the policy's [[class current A,
    ohms], ...] (`Policy.esc_resistance_by_class`). The ESC takes the class with the largest current not above its continuous rating;
    a rating below every class takes the smallest class. None when the rating is unknown or the table is empty."""
    if cont_current_a is None or cont_current_a <= 0 or not classes:
        return None
    rows = sorted((float(c), float(r)) for c, r in classes)
    below = [row for row in rows if row[0] <= cont_current_a + 1e-9]
    cls, ohms = below[-1] if below else rows[0]
    return ohms, cls
