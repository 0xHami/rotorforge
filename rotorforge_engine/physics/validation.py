"""Validation of the fallback physics against published thrust tables (PHY-002).

For every point of a published table at or above a throttle threshold, the fallback model
(momentum theory with the policy's figure of merit by diameter and the fallback electrical
efficiency — what the engine uses when a part has no table and no coefficients) predicts the
pack power for the published thrust; the residual is (predicted − published) / published.
Positive means the fallback is pessimistic (predicts more power than the motor really needs).
The medians are what docs/TODO.md records; the test asserts the median magnitude.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

import numpy as np

from ..policy import Policy
from ..schema.components import ThrustTable
from .motor import MotorModel
from .propeller import PropModel
from .rotor import RotorUnit


@dataclass
class PointResidual:
    throttle_pct: float | None
    thrust_g: float
    published_w: float
    predicted_w: float

    @property
    def residual(self) -> float:
        return (self.predicted_w - self.published_w) / self.published_w


def fm_for(policy: Policy, d_in: float) -> float:
    xs = [p[0] for p in policy.figure_of_merit_by_diameter]
    ys = [p[1] for p in policy.figure_of_merit_by_diameter]
    return float(np.interp(d_in, xs, ys))


def fallback_residuals(table: ThrustTable | dict, policy: Policy, rho: float = 1.225, min_throttle_pct: float = 40.0) -> list[PointResidual]:
    """Residuals of the fallback power model against one published table (no KV, no Rm, no coefficients used)."""
    t = table if isinstance(table, dict) else table.model_dump()
    d = t["prop_diameter_in"]
    pitch, blades = t.get("prop_pitch_in") or d * 0.5, t.get("prop_blades") or 2  # a missing pitch defaults to half the diameter
    pm = PropModel(d, pitch, blades, fm_fallback=fm_for(policy, d))
    mm = MotorModel(kv=1000.0, electrical_efficiency_fallback=policy.electrical_efficiency_fallback)  # KV is irrelevant on the fallback path
    ru = RotorUnit(mm, pm, fallback_uncertainty=policy.fallback_uncertainty)
    v = t["voltage_v"]
    out: list[PointResidual] = []
    for p in t["points"]:
        thr = p.get("throttle_pct")
        if thr is not None and thr < min_throttle_pct:
            continue
        pub = p.get("power_w") or (v * p["current_a"] if p.get("current_a") else None)
        if not pub or pub <= 0 or not p.get("thrust_g"):
            continue
        st = ru._model(p["thrust_g"] / 1000.0 * 9.80665, rho, v)
        out.append(PointResidual(thr, p["thrust_g"], float(pub), st.pack_w * mm.esc_efficiency))  # published input power is at the ESC input; the model's pack_w includes the ESC loss
    return out


def summarise(residuals: list[PointResidual]) -> dict:
    if not residuals:
        return {"n": 0, "median": None, "median_abs": None}
    rs = [r.residual for r in residuals]
    return {"n": len(rs), "median": round(median(rs), 3), "median_abs": round(median(abs(x) for x in rs), 3),
            "p10": round(float(np.percentile(rs, 10)), 3), "p90": round(float(np.percentile(rs, 90)), 3)}


def residual_report(tables: list[tuple[str, ThrustTable | dict]], policy: Policy, rho: float = 1.225) -> dict:
    """Per-table and overall summaries for a list of (label, table)."""
    per: dict[str, dict] = {}
    all_res: list[PointResidual] = []
    for label, t in tables:
        rs = fallback_residuals(t, policy, rho)
        per[label] = summarise(rs)
        all_res += rs
    return {"tables": per, "overall": summarise(all_res), "fm_table": policy.figure_of_merit_by_diameter, "eta_fallback": policy.electrical_efficiency_fallback}
