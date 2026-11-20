"""Validation of the propulsion model against published and measured thrust tables (PHY-002, SCR-038).

For every point of a table at or above a throttle threshold, two paths predict the pack power for the point's thrust and the
residual is (predicted − published) / published. Positive means the model is pessimistic (predicts more power than the motor
really needed).

- fallback: momentum theory with the policy's fallback figure of merit (`propeller.fallback_fm`, the lookup `assembly` uses: the
  diameter table times the factor by diameter and pitch ratio when the table states its propeller's pitch, the diameter table
  alone when it does not) and the fallback electrical efficiency, what the engine uses when a part has no table and no
  coefficients;
- coefficient path: what the engine runs on a motor whose table it holds but cannot match at the asked voltage
  (`assembly._build_rotor_unit`): ct0 and cp0 calibrated from the table's own points by `propeller.calibrate_from_table` (RPM
  and thrust give ct0; with no Rm or Io the electrical power times the policy's fallback efficiency gives cp0, and the motor
  model divides the same efficiency out again), then `RotorUnit._model` with those coefficients at every point. It measures how
  far one ct0 and one cp0, the medians over all the table's points, are from each point.

A table without RPM has no ct0 and no coefficient path. Both paths compare the model's pack power (`pack_w`) with the table's
power as printed: a maker or a bench measures supply volts times amps, at the ESC input, and the table path
(`RotorUnit._interp_table`) takes that figure as the pack power, so the model is held to the same point with its ESC loss in.
Both paths run with no Rm or Io, on the fallback efficiency, which the policy defines as motor and ESC together: the motor model
adds no ESC loss of its own on that path (the ESC's series resistance enters only with the DC model, PHY-012), so a fallback pack
power is the shaft power over that efficiency alone, as a build takes it. `residual_report` gives per-table, per-size-class (the
PHY-010 diameter classes) and overall summaries; a table may carry its own air density (a bench that states its atmosphere). The
tests pin the numbers; docs/ENGINE.md states them.
"""
from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any

import numpy as np

from ..policy import Policy
from ..schema.components import ThrustPoint, ThrustTable
from .motor import MotorModel
from .propeller import PropModel, calibrate_from_table, fallback_fm
from .rotor import TABLE_RHO, G, RotorUnit

# Reporting bins for the residuals (PHY-010, SCR-038), lower bound inclusive, upper bound exclusive: diameter in inches. Not
# margins or limits.
DIAMETER_CLASSES: tuple[tuple[str, float, float], ...] = (
    ("under 4 in", 0.0, 4.0), ("4 to 6 in", 4.0, 6.0), ("6 to 8 in", 6.0, 8.0), ("8 to 10 in", 8.0, 10.0), ("10 in and over", 10.0, math.inf))

# (label, table) or (label, table, air density in kg/m^3; None for the report's own)
Case = tuple[str, ThrustTable | dict] | tuple[str, ThrustTable | dict, float | None]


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
    """The policy's figure of merit at this diameter from the diameter table alone (`figure_of_merit_by_diameter`), without
    the pitch factor: the fallback for a propeller that states no pitch."""
    return fallback_fm(policy, d_in, None).by_diameter


def diameter_class(d_in: float, classes: Sequence[tuple[str, float, float]] = DIAMETER_CLASSES) -> str:
    """The name of the class whose [lower, upper) range holds the diameter in inches."""
    for name, lo, hi in classes:
        if lo <= d_in < hi:
            return name
    raise ValueError(f"no diameter class holds {d_in} in")


def _as_dict(table: ThrustTable | dict) -> dict:
    return table if isinstance(table, dict) else table.model_dump()


def _published(t: dict, min_throttle_pct: float) -> Iterator[tuple[float | None, float, float]]:
    """(throttle, thrust g, published W) for every point at or above the threshold (a point without a throttle counts) with a
    positive thrust and a published power, or current times the table voltage."""
    v = t["voltage_v"]
    for p in t["points"]:
        thr = p.get("throttle_pct")
        if thr is not None and thr < min_throttle_pct:
            continue
        pub = p.get("power_w") or (v * p["current_a"] if p.get("current_a") else None)
        if not pub or pub <= 0 or not p.get("thrust_g"):
            continue
        yield thr, p["thrust_g"], float(pub)


def _residuals(t: dict, ru: RotorUnit, rho: float, min_throttle_pct: float) -> list[PointResidual]:
    # a table's power is measured at the ESC input (supply V x I, the bench's ESC included) and the table path takes it as pack
    # power; the fallback efficiency is motor and ESC together (its policy meaning), so the model adds no ESC loss of its own on that
    # path (MotorModel, PHY-012) and its pack_w is at the same point: the two compare as they are
    return [PointResidual(thr, thrust_g, pub, ru._model(thrust_g / 1000.0 * G, rho, t["voltage_v"]).pack_w)
            for thr, thrust_g, pub in _published(t, min_throttle_pct)]


def fallback_residuals(table: ThrustTable | dict, policy: Policy, rho: float = TABLE_RHO, min_throttle_pct: float = 40.0) -> list[PointResidual]:
    """Residuals of the fallback power model against one published table (no KV, no Rm, no coefficients used). The figure
    of merit takes the table's stated pitch; a table that states none gets the diameter table alone (`fallback_fm`)."""
    t = _as_dict(table)
    d = t["prop_diameter_in"]
    fm = fallback_fm(policy, d, t.get("prop_pitch_in"))
    pitch, blades = t.get("prop_pitch_in") or d * 0.5, t.get("prop_blades") or 2  # rpm estimate only: a missing pitch defaults to half the diameter
    pm = PropModel(d, pitch, blades, fm_fallback=fm.value, fm_fallback_from=fm.note)
    mm = MotorModel(kv=1000.0, electrical_efficiency_fallback=policy.electrical_efficiency_fallback)  # KV is irrelevant on the fallback path
    ru = RotorUnit(mm, pm, fallback_uncertainty=policy.fallback_uncertainty)
    return _residuals(t, ru, rho, min_throttle_pct)


def coefficient_residuals(table: ThrustTable | dict, policy: Policy, rho: float = TABLE_RHO, min_throttle_pct: float = 40.0) -> list[PointResidual]:
    """Residuals of the coefficient path against one table: ct0 and cp0 from `calibrate_from_table` over every point of the table at
    density rho (no Rm, Io or KV: the policy's fallback efficiency, which the motor model divides out again, with no ESC term of its own),
    then `RotorUnit._model` at each point at or above the threshold. Empty when the table gives no ct0 or no cp0 (no RPM, no power or
    current). Pitch does not enter: with ct0 the model takes the RPM from it."""
    t = _as_dict(table)
    # the table only as `calibrate_from_table` reads it (no validation, no provenance: it is never stored)
    values: dict[str, Any] = {"voltage_v": t["voltage_v"], "prop_diameter_in": t["prop_diameter_in"], "prop_pitch_in": t.get("prop_pitch_in"),
                              "prop_blades": t.get("prop_blades") or 2, "points": [ThrustPoint.model_validate(p) for p in t["points"]]}
    ct0, cp0, _diag = calibrate_from_table(ThrustTable.model_construct(**values), rho, None, None, None, policy.electrical_efficiency_fallback)
    if not ct0 or not cp0:
        return []
    d = t["prop_diameter_in"]
    fm = fallback_fm(policy, d, t.get("prop_pitch_in"))  # as `assembly._build_rotor_unit` builds it; not read, cp0 being set
    pm = PropModel(d, t.get("prop_pitch_in") or d * 0.5, t.get("prop_blades") or 2, ct0=ct0, cp0=cp0, fm_fallback=fm.value, fm_fallback_from=fm.note,
                   source="calibrated")
    mm = MotorModel(kv=1000.0, electrical_efficiency_fallback=policy.electrical_efficiency_fallback)  # with ct0 the RPM comes from the coefficient, not KV
    ru = RotorUnit(mm, pm, fallback_uncertainty=policy.fallback_uncertainty)
    return _residuals(t, ru, rho, min_throttle_pct)


def _r3(x: float) -> float:
    """Rounded to three decimals, a rounded negative zero written as 0.0."""
    return round(x, 3) + 0.0


def summarise(residuals: list[PointResidual]) -> dict:
    if not residuals:
        return {"n": 0, "median": None, "median_abs": None}
    rs = [r.residual for r in residuals]
    return {"n": len(rs), "median": _r3(median(rs)), "median_abs": _r3(median(abs(x) for x in rs)),
            "p10": _r3(float(np.percentile(rs, 10))), "p90": _r3(float(np.percentile(rs, 90)))}


def residual_report(tables: Sequence[Case], policy: Policy, rho: float = TABLE_RHO, classes: Sequence[tuple[str, float, float]] = DIAMETER_CLASSES) -> dict:
    """Per-table, per-size-class and overall summaries of both paths for a list of (label, table) or (label, table, rho), a third
    item being the table's own air density (None: `rho`). `tables` maps each label to the fallback's summary with `coefficient`
    (the coefficient path's), `rho`, `class`, `diameter_in`, `points` (every point the table prints), `fm_fallback` (the figure
    of merit the fallback used, `fallback_fm`) and `pitch_factor` (the factor in it; None when the table states no pitch), both
    to four decimals; `overall` is the fallback over every point, `coefficient` the coefficient path's; `classes` gives, per
    diameter class, the tables, their printed points and both summaries (n counts the points at or above the threshold with a
    power)."""
    per: dict[str, dict] = {}
    fb_all: list[PointResidual] = []
    co_all: list[PointResidual] = []
    groups: dict[str, dict] = {name: {"tables": 0, "points": 0, "fallback": [], "coefficient": []} for name, _, _ in classes}
    for case in tables:
        label, table = case[0], case[1]
        own = case[2] if len(case) == 3 else None
        r = rho if own is None else own
        t = _as_dict(table)
        fb = fallback_residuals(t, policy, r)
        co = coefficient_residuals(t, policy, r)
        cls = diameter_class(t["prop_diameter_in"], classes)
        fm = fallback_fm(policy, t["prop_diameter_in"], t.get("prop_pitch_in"))
        per[label] = {**summarise(fb), "coefficient": summarise(co), "rho": r, "class": cls, "diameter_in": t["prop_diameter_in"], "points": len(t["points"]),
                      "fm_fallback": round(fm.value, 4), "pitch_factor": None if fm.pitch_factor is None else round(fm.pitch_factor, 4)}
        g = groups[cls]
        g["tables"] += 1
        g["points"] += len(t["points"])
        g["fallback"] += fb
        g["coefficient"] += co
        fb_all += fb
        co_all += co
    by_class = {name: {"tables": g["tables"], "points": g["points"], "fallback": summarise(g["fallback"]), "coefficient": summarise(g["coefficient"])}
                for name, g in groups.items()}
    return {"tables": per, "overall": summarise(fb_all), "coefficient": summarise(co_all), "classes": by_class,
            "fm_table": policy.figure_of_merit_by_diameter, "pitch_factor": policy.figure_of_merit_pitch_factor, "eta_fallback": policy.electrical_efficiency_fallback}
