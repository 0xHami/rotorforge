"""The engine's propeller model against wind-tunnel static coefficients (PHY-010).

A static measurement is one propeller's published points (RPM, CT, CP), CT and CP being the standard coefficients with n in
rev/s (T = CT rho n^2 D^4, P = CP rho n^3 D^5), and the diameter the coefficients are based on. At every point the measured
thrust and shaft power follow from the coefficients, and the engine's `PropModel` predicts the shaft power for that thrust two
ways:

- fallback: no coefficients, momentum theory with the policy's figure of merit at the diameter (`validation.fm_for`, the same
  interpolation `assembly` uses, held at the table's end values outside it);
- coefficient path: the propeller's ct0 and cp0 (the median over its points, what a catalogue record carries), taken as
  constant over RPM.

The implied hover-power error is (predicted - measured) / measured: positive when the model asks for more power than the
propeller needed. Neither error depends on air density, because thrust and power both scale with rho. The fallback's equals
FM_point / FM_policy - 1 and the coefficient path's (CT / ct0)^1.5 cp0 / CP - 1, with FM = sqrt(2 / pi) CT^1.5 / CP from momentum
theory. A propeller's measured figure of merit is `PropModel.figure_of_merit` with its ct0 and cp0, and its fallback error is the
fallback's power over the coefficient path's at any thrust (the same at every thrust). A point whose RPM, CT or CP is not above
zero has no power to compare and is skipped and counted. Pitch and blade count enter neither number. The report groups files
by diameter class and gives counts, the measured FM, and the error statistics (median, median absolute, p10 and p90 by linear
interpolation, as `validation.summarise`), rounded to three decimals; per-file values to four.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

import numpy as np

from ..policy import Policy
from .propeller import IN_TO_M, PropModel
from .validation import fm_for

# Reporting bins for the residuals (PHY-010), lower bound inclusive, upper bound exclusive: diameter in inches, and pitch over
# diameter for the files that state a pitch (the policy's table is by diameter only). Not margins or limits.
DIAMETER_CLASSES: tuple[tuple[str, float, float], ...] = (
    ("under 4 in", 0.0, 4.0), ("4 to 6 in", 4.0, 6.0), ("6 to 8 in", 6.0, 8.0), ("8 to 10 in", 8.0, 10.0), ("10 in and over", 10.0, math.inf))
PITCH_RATIO_BANDS: tuple[tuple[str, float, float], ...] = (
    ("under 0.5", 0.0, 0.5), ("0.5 to 0.75", 0.5, 0.75), ("0.75 to 1.0", 0.75, 1.0), ("1.0 and over", 1.0, math.inf))


def _r(x: float, digits: int) -> float:
    """Rounded for the report, with a rounded negative zero written as 0.0."""
    return round(x, digits) + 0.0


@dataclass
class StaticMeasurement:
    """One static file: its label, the diameter its coefficients are based on, its ct0 and cp0, and its points (RPM, CT, CP)."""

    label: str
    diameter_in: float
    ct0: float
    cp0: float
    rows: list[tuple[float, float, float]]
    pitch_in: float | None = None
    blades: int | None = None
    key: str | None = None  # the propeller it measures: two runs or specimens of one propeller share it

    @classmethod
    def from_record(cls, rec: dict) -> StaticMeasurement:
        """From a record of `uiuc_dat.static_records` (or any dict with file, diameter_in, ct0, cp0, rows and optionally
        pitch_in, blades, key)."""
        return cls(rec["file"], rec["diameter_in"], rec["ct0"], rec["cp0"], [(float(a), float(b), float(c)) for a, b, c in rec["rows"]], rec.get("pitch_in"),
                   rec.get("blades"), rec.get("key"))


@dataclass
class StaticPoint:
    """One published point with the measured thrust and shaft power and the two predictions for that thrust."""

    rpm: float
    ct: float
    cp: float
    thrust_n: float
    measured_w: float
    fallback_w: float
    coefficient_w: float

    @property
    def fallback_error(self) -> float:
        """The fallback's implied hover-power error at this point, (fallback_w - measured_w) / measured_w: positive when momentum
        theory with the policy's figure of merit asks for more power than the propeller needed. Assumes measured_w is above zero
        (`static_points` keeps only points with positive RPM, CT and CP)."""
        return (self.fallback_w - self.measured_w) / self.measured_w

    @property
    def coefficient_error(self) -> float:
        """The coefficient path's implied hover-power error at this point, (coefficient_w - measured_w) / measured_w: positive
        when PropModel with the file's ct0 and cp0 asks for more power than the propeller needed. Assumes measured_w is above
        zero (`static_points` keeps only points with positive RPM, CT and CP)."""
        return (self.coefficient_w - self.measured_w) / self.measured_w


@dataclass
class _FileResult:
    m: StaticMeasurement
    cls: str
    points: list[StaticPoint]
    fm_measured: float
    fm_policy: float
    fallback_error: float
    skipped: int = 0

    def as_dict(self) -> dict:
        """The file's row of the report: per-file values rounded to four decimals; the point medians and extremes are None when
        no point had positive RPM, CT and CP."""
        fb = [p.fallback_error for p in self.points]
        co = [p.coefficient_error for p in self.points]
        return {"file": self.m.label, "key": self.m.key or self.m.label, "diameter_in": _r(self.m.diameter_in, 4), "class": self.cls, "points": len(self.points),
                "points_skipped": self.skipped, "fm_measured": _r(self.fm_measured, 4), "fm_policy": _r(self.fm_policy, 4),
                "fallback_error": _r(self.fallback_error, 4), "fallback_points_median": _r(median(fb), 4) if fb else None,
                "coefficient_points_median": _r(median(co), 4) if co else None, "coefficient_points_min": _r(min(co), 4) if co else None,
                "coefficient_points_max": _r(max(co), 4) if co else None}


def diameter_class(d_in: float, classes: Sequence[tuple[str, float, float]] = DIAMETER_CLASSES) -> str:
    """The name of the class whose [lower, upper) range holds the diameter in inches."""
    for name, lo, hi in classes:
        if lo <= d_in < hi:
            return name
    raise ValueError(f"no diameter class holds {d_in} in")


def _models(m: StaticMeasurement, policy: Policy) -> tuple[PropModel, PropModel]:
    """The fallback (no coefficients, FM from the policy at the diameter) and the coefficient-path PropModel. Pitch is passed as
    published or NaN when the source states none: neither shaft_power nor figure_of_merit reads it, and no value is made up."""
    pitch = m.pitch_in if m.pitch_in is not None else math.nan
    fallback = PropModel(m.diameter_in, pitch, fm_fallback=fm_for(policy, m.diameter_in), source="fallback")
    coefficient = PropModel(m.diameter_in, pitch, ct0=m.ct0, cp0=m.cp0)
    return fallback, coefficient


def static_points(m: StaticMeasurement, policy: Policy, rho: float) -> list[StaticPoint]:
    """Every published point with positive RPM, CT and CP: the measured thrust and shaft power at density rho and both
    PropModel predictions of the shaft power for that thrust."""
    fallback, coefficient = _models(m, policy)
    d = m.diameter_in * IN_TO_M
    out: list[StaticPoint] = []
    for rpm, ct, cp in m.rows:
        if rpm <= 0 or ct <= 0 or cp <= 0:
            continue
        n = rpm / 60.0
        t = ct * rho * n**2 * d**4
        out.append(StaticPoint(rpm, ct, cp, t, cp * rho * n**3 * d**5, fallback.shaft_power(t, rho), coefficient.shaft_power(t, rho)))
    return out


def _file(m: StaticMeasurement, policy: Policy, rho: float, classes: Sequence[tuple[str, float, float]]) -> _FileResult:
    if not (m.ct0 > 0 and m.cp0 > 0 and m.diameter_in > 0):
        raise ValueError(f"{m.label}: ct0 {m.ct0}, cp0 {m.cp0} and diameter {m.diameter_in} in must be above zero to model the propeller")
    fallback, coefficient = _models(m, policy)
    pts = static_points(m, policy, rho)
    t_ref = median(p.thrust_n for p in pts) if pts else 1.0  # either ratio is the same at any thrust; the median measured one is used
    fm_measured = coefficient.figure_of_merit(t_ref, rho)
    return _FileResult(m, diameter_class(m.diameter_in, classes), pts, fm_measured, fallback.fm_fallback,
                       fallback.shaft_power(t_ref, rho) / coefficient.shaft_power(t_ref, rho) - 1.0, len(m.rows) - len(pts))


def _stats(xs: Sequence[float]) -> dict:
    if not xs:
        return {"n": 0, "median": None, "median_abs": None, "p10": None, "p90": None}
    return {"n": len(xs), "median": _r(median(xs), 3), "median_abs": _r(median(abs(x) for x in xs), 3), "p10": _r(float(np.percentile(xs, 10)), 3),
            "p90": _r(float(np.percentile(xs, 90)), 3)}


def _summary(results: Sequence[_FileResult]) -> dict:
    pts = [p for r in results for p in r.points]
    fms = [r.fm_measured for r in results]
    ds = [r.m.diameter_in for r in results]
    pol = [r.fm_policy for r in results]
    return {"files": len(results), "propellers": len({r.m.key or r.m.label for r in results}), "points": len(pts),
            "diameter_in": [_r(min(ds), 2), _r(max(ds), 2)] if ds else None,
            "fm_measured": {"median": _r(median(fms), 3), "p10": _r(float(np.percentile(fms, 10)), 3), "p90": _r(float(np.percentile(fms, 90)), 3)} if fms else None,
            "fm_policy": [_r(min(pol), 3), _r(max(pol), 3)] if pol else None,
            "fallback": _stats([r.fallback_error for r in results]),
            "fallback_points": _stats([p.fallback_error for p in pts]),
            "coefficient_points": _stats([p.coefficient_error for p in pts])}


def _pitch_ratio(r: _FileResult) -> float | None:
    return r.m.pitch_in / r.m.diameter_in if r.m.pitch_in is not None else None


def static_residual_report(measurements: Sequence[StaticMeasurement], policy: Policy, rho: float | None = None,
                           classes: Sequence[tuple[str, float, float]] = DIAMETER_CLASSES,
                           pitch_bands: Sequence[tuple[str, float, float]] = PITCH_RATIO_BANDS) -> dict:
    """The fallback and the coefficient path against every measurement, by diameter class and overall. Per class: files,
    distinct propellers and points; the measured FM (median, p10, p90 over files) and the policy FM range at the files'
    diameters; `fallback` over files (each file's FM_measured / FM_policy - 1), `fallback_points` and `coefficient_points` over
    every published point. `measured_fm_by_class` lists each class's median diameter, median measured FM, file count, the policy
    FM at that diameter and the median pitch ratio of its files that state a pitch: a table to read beside the policy's, not a
    change to it. `measured_fm_by_pitch_ratio` gives, over the files that state a pitch, the file count, median measured FM and
    median fallback error per pitch-ratio band, the dependence the policy's diameter-only table leaves out. rho defaults to the
    policy's sea-level density; the errors do not depend on it. Assumes every measurement has ct0, cp0 and diameter above zero
    (ValueError naming the file otherwise)."""
    rho = policy.air_density_sea_level if rho is None else rho
    results = [_file(m, policy, rho, classes) for m in measurements]
    by = {name: [r for r in results if r.cls == name] for name, _, _ in classes}
    table = []
    for name, rs in by.items():
        if rs:
            d_med = median(r.m.diameter_in for r in rs)
            prs = [x for r in rs if (x := _pitch_ratio(r)) is not None]
            table.append({"class": name, "diameter_in": _r(d_med, 2), "fm_measured": _r(median(r.fm_measured for r in rs), 3), "files": len(rs),
                          "fm_policy": _r(fm_for(policy, d_med), 3), "pitch_ratio": _r(median(prs), 2) if prs else None})
    bands = []
    for name, lo, hi in pitch_bands:
        rs = [r for r in results if (x := _pitch_ratio(r)) is not None and lo <= x < hi]
        bands.append({"band": name, "files": len(rs), "fm_measured": _r(median(r.fm_measured for r in rs), 3) if rs else None,
                      "fallback_median": _r(median(r.fallback_error for r in rs), 3) if rs else None})
    return {"rho": rho, "fm_table": [list(p) for p in policy.figure_of_merit_by_diameter], "classes": {name: _summary(rs) for name, rs in by.items()},
            "overall": _summary(results), "measured_fm_by_class": table, "measured_fm_by_pitch_ratio": bands, "files": [r.as_dict() for r in results]}
