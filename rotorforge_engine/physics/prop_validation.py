"""The engine's propeller model against wind-tunnel static coefficients (PHY-010) and the pitch-aware fallback (PHY-011).

A static measurement is one propeller's published points (RPM, CT, CP), CT and CP being the standard coefficients with n in
rev/s (T = CT rho n^2 D^4, P = CP rho n^3 D^5), and the diameter the coefficients are based on. At every point the measured
thrust and shaft power follow from the coefficients, and the engine's `PropModel` predicts the shaft power for that thrust
three ways:

- fallback: no coefficients, momentum theory with the policy's fallback figure of merit (`propeller.fallback_fm`, the lookup
  `assembly` uses: the diameter table times the factor by diameter and pitch ratio when the file states a pitch, the diameter
  table alone when it does not), each table interpolated and held at its end values;
- fallback by diameter alone: the same with the diameter table only, the fallback before PHY-011, kept for comparison;
- coefficient path: the propeller's ct0 and cp0 (the median over its points, what a catalogue record carries), taken as
  constant over RPM.

The implied hover-power error is (predicted - measured) / measured: positive when the model asks for more power than the
propeller needed. Neither error depends on air density, because thrust and power both scale with rho. A fallback's equals
FM_point / FM_fallback - 1 and the coefficient path's (CT / ct0)^1.5 cp0 / CP - 1, with FM = sqrt(2 / pi) CT^1.5 / CP from
momentum theory. A propeller's measured figure of merit is `PropModel.figure_of_merit` with its ct0 and cp0, and its fallback
error is the fallback's power over the coefficient path's at any thrust (the same at every thrust). A point whose RPM, CT or CP
is not above zero has no power to compare and is skipped and counted. Blade count enters no number. The report groups files by
diameter class and by pitch-ratio class and gives counts, the measured FM, and the error statistics (median, median absolute,
p10 and p90 by linear interpolation, as `validation.summarise`), rounded to three decimals; per-file values to four.

`fit_pitch_factor` is where the policy's `figure_of_merit_pitch_factor` comes from. The factor is a table read the way the
engine reads it (`propeller.pitch_factor`): rows at diameters, each row linear in pitch ratio between its nodes and held at its
ends, linear in diameter between the rows and held beyond them. Its node values minimise the sum over the files of
log(FM_measured / FM_fallback)^2, the squared log of each file's hover-power error ratio, FM_fallback being that very
interpolation: the function fitted is the function the engine uses. Every node is kept at zero or above while it is fitted,
and a fit is admissible only when the files determine every node and every node, to the table's two decimals, is above zero,
the policy's rule for the table. The rows are nodes of the policy's diameter table, and which of them is chosen by
leave-one-brand-out cross-validation: each brand's files are predicted by the fit on the other brands' files, and of the sets of
rows whose every fit is admissible, the one that predicts them best is the table.
"""
from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

import numpy as np

from ..policy import Policy
from .propeller import IN_TO_M, PropModel, fallback_fm
from .validation import DIAMETER_CLASSES, diameter_class

# Reporting bins for the residuals (PHY-010), lower bound inclusive, upper bound exclusive: the diameter classes are
# `validation.DIAMETER_CLASSES` (shared with the thrust-table report), and pitch over diameter for the files that state a pitch.
# Not margins or limits, and the pitch-factor fit does not use them.
PITCH_RATIO_BANDS: tuple[tuple[str, float, float], ...] = (
    ("under 0.5", 0.0, 0.5), ("0.5 to 0.75", 0.5, 0.75), ("0.75 to 1.0", 0.75, 1.0), ("1.0 and over", 1.0, math.inf))
NO_PITCH = "no pitch stated"  # the pitch class of a file whose source states no pitch: its fallback is the diameter table alone

# The pitch-factor fit (PHY-011), method constants the engine never reads. Every row of the factor table may have a node at
# each of these pitch ratios, every 0.2 across the pitch ratios the UIUC static files state (0.27 to 1.29). A node is fitted
# only where files of at least MIN_BRANDS brands give it weight: two is the fewest with which leaving one brand out still
# leaves a file to check the node, so no node rests on one manufacturer's propellers alone. The lowest node of the largest row
# is 1 and is not fitted: from that row's diameter up, the factor is 1 at pitch ratio 0.4 and below, where the manufacturer
# tables of PHY-002 (24.5 to 30.5 in, pitch ratio 0.32 to 0.33) anchor the diameter table.
PITCH_RATIO_NODES: tuple[float, ...] = (0.4, 0.6, 0.8, 1.0, 1.2)
MIN_BRANDS = 2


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
    brand: str | None = None  # the manufacturer its source names; the pitch-factor fit leaves one brand out at a time

    @classmethod
    def from_record(cls, rec: dict) -> StaticMeasurement:
        """From a record of `uiuc_dat.static_records` (or any dict with file, diameter_in, ct0, cp0, rows and optionally
        pitch_in, blades, key, brand)."""
        return cls(rec["file"], rec["diameter_in"], rec["ct0"], rec["cp0"], [(float(a), float(b), float(c)) for a, b, c in rec["rows"]], rec.get("pitch_in"),
                   rec.get("blades"), rec.get("key"), rec.get("brand"))


@dataclass
class StaticPoint:
    """One published point with the measured thrust and shaft power and the three predictions for that thrust."""

    rpm: float
    ct: float
    cp: float
    thrust_n: float
    measured_w: float
    fallback_w: float
    coefficient_w: float
    fallback_diameter_w: float  # the fallback with the diameter table alone

    @property
    def fallback_error(self) -> float:
        """The fallback's implied hover-power error at this point, (fallback_w - measured_w) / measured_w: positive when momentum
        theory with the policy's figure of merit asks for more power than the propeller needed. Assumes measured_w is above zero
        (`static_points` keeps only points with positive RPM, CT and CP)."""
        return (self.fallback_w - self.measured_w) / self.measured_w

    @property
    def fallback_error_diameter_only(self) -> float:
        """The same with the diameter table alone, the fallback before PHY-011. Assumes measured_w is above zero."""
        return (self.fallback_diameter_w - self.measured_w) / self.measured_w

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
    pitch_cls: str
    points: list[StaticPoint]
    fm_measured: float
    fm_policy: float  # the fallback figure of merit the engine uses for this propeller
    fm_by_diameter: float  # the diameter table alone
    pitch_factor: float | None
    fallback_error: float
    fallback_error_diameter_only: float
    skipped: int = 0

    def as_dict(self) -> dict:
        """The file's row of the report: per-file values rounded to four decimals; the point medians and extremes are None when
        no point had positive RPM, CT and CP; the pitch ratio and factor are None when the file states no pitch."""
        fb = [p.fallback_error for p in self.points]
        fd = [p.fallback_error_diameter_only for p in self.points]
        co = [p.coefficient_error for p in self.points]
        pr = _pitch_ratio(self)
        return {"file": self.m.label, "key": self.m.key or self.m.label, "diameter_in": _r(self.m.diameter_in, 4), "class": self.cls,
                "pitch_ratio": _r(pr, 4) if pr is not None else None, "pitch_class": self.pitch_cls, "points": len(self.points),
                "points_skipped": self.skipped, "fm_measured": _r(self.fm_measured, 4), "fm_policy": _r(self.fm_policy, 4),
                "fm_by_diameter": _r(self.fm_by_diameter, 4), "pitch_factor": _r(self.pitch_factor, 4) if self.pitch_factor is not None else None,
                "fallback_error": _r(self.fallback_error, 4), "fallback_error_diameter_only": _r(self.fallback_error_diameter_only, 4),
                "fallback_points_median": _r(median(fb), 4) if fb else None, "fallback_points_median_diameter_only": _r(median(fd), 4) if fd else None,
                "coefficient_points_median": _r(median(co), 4) if co else None, "coefficient_points_min": _r(min(co), 4) if co else None,
                "coefficient_points_max": _r(max(co), 4) if co else None}


def pitch_class(pitch_ratio: float | None, bands: Sequence[tuple[str, float, float]] = PITCH_RATIO_BANDS) -> str:
    """The name of the band whose [lower, upper) range holds the pitch ratio; `NO_PITCH` when the source states no pitch."""
    if pitch_ratio is None:
        return NO_PITCH
    for name, lo, hi in bands:
        if lo <= pitch_ratio < hi:
            return name
    raise ValueError(f"no pitch-ratio band holds {pitch_ratio}")


def _models(m: StaticMeasurement, policy: Policy) -> tuple[PropModel, PropModel, PropModel]:
    """The fallback (no coefficients, `fallback_fm` with the file's pitch), the fallback by diameter alone and the
    coefficient-path PropModel. Pitch is passed to PropModel as published or NaN when the source states none: neither
    shaft_power nor figure_of_merit reads it, and no value is made up."""
    pitch = m.pitch_in if m.pitch_in is not None else math.nan
    fm, fm_d = fallback_fm(policy, m.diameter_in, m.pitch_in), fallback_fm(policy, m.diameter_in, None)
    fallback = PropModel(m.diameter_in, pitch, fm_fallback=fm.value, source="fallback", fm_fallback_from=fm.note)
    by_diameter = PropModel(m.diameter_in, pitch, fm_fallback=fm_d.value, source="fallback", fm_fallback_from=fm_d.note)
    coefficient = PropModel(m.diameter_in, pitch, ct0=m.ct0, cp0=m.cp0)
    return fallback, by_diameter, coefficient


def static_points(m: StaticMeasurement, policy: Policy, rho: float) -> list[StaticPoint]:
    """Every published point with positive RPM, CT and CP: the measured thrust and shaft power at density rho and the three
    PropModel predictions of the shaft power for that thrust."""
    fallback, by_diameter, coefficient = _models(m, policy)
    d = m.diameter_in * IN_TO_M
    out: list[StaticPoint] = []
    for rpm, ct, cp in m.rows:
        if rpm <= 0 or ct <= 0 or cp <= 0:
            continue
        n = rpm / 60.0
        t = ct * rho * n**2 * d**4
        out.append(StaticPoint(rpm, ct, cp, t, cp * rho * n**3 * d**5, fallback.shaft_power(t, rho), coefficient.shaft_power(t, rho), by_diameter.shaft_power(t, rho)))
    return out


def _file(m: StaticMeasurement, policy: Policy, rho: float, classes: Sequence[tuple[str, float, float]], bands: Sequence[tuple[str, float, float]]) -> _FileResult:
    if not (m.ct0 > 0 and m.cp0 > 0 and m.diameter_in > 0):
        raise ValueError(f"{m.label}: ct0 {m.ct0}, cp0 {m.cp0} and diameter {m.diameter_in} in must be above zero to model the propeller")
    fallback, by_diameter, coefficient = _models(m, policy)
    pts = static_points(m, policy, rho)
    t_ref = median(p.thrust_n for p in pts) if pts else 1.0  # every ratio is the same at any thrust; the median measured one is used
    fm_measured = coefficient.figure_of_merit(t_ref, rho)
    fm = fallback_fm(policy, m.diameter_in, m.pitch_in)
    return _FileResult(m, diameter_class(m.diameter_in, classes), pitch_class(fm.pitch_ratio, bands), pts, fm_measured, fallback.fm_fallback, by_diameter.fm_fallback,
                       fm.pitch_factor, fallback.shaft_power(t_ref, rho) / coefficient.shaft_power(t_ref, rho) - 1.0,
                       by_diameter.shaft_power(t_ref, rho) / coefficient.shaft_power(t_ref, rho) - 1.0, len(m.rows) - len(pts))


def _stats(xs: Sequence[float]) -> dict:
    if not len(xs):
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
            "fallback_diameter_only": _stats([r.fallback_error_diameter_only for r in results]),
            "fallback_points": _stats([p.fallback_error for p in pts]),
            "fallback_points_diameter_only": _stats([p.fallback_error_diameter_only for p in pts]),
            "coefficient_points": _stats([p.coefficient_error for p in pts])}


def _pitch_ratio(r: _FileResult) -> float | None:
    return r.m.pitch_in / r.m.diameter_in if r.m.pitch_in is not None else None


# --------------------------------------------------------------------------- the pitch-factor fit (PHY-011)
Grid = list[tuple[float, list[float]]]  # rows of the factor table: (diameter in, its pitch-ratio nodes ascending), diameters ascending


@dataclass
class _Files:
    """The files the factor is fitted on, as arrays: diameter in, pitch ratio, measured FM over the diameter table's, brand."""

    d: np.ndarray
    x: np.ndarray
    ratio: np.ndarray
    brand: np.ndarray

    def where(self, mask: np.ndarray) -> _Files:
        return _Files(self.d[mask], self.x[mask], self.ratio[mask], self.brand[mask])


def _weights(v: np.ndarray, knots: Sequence[float]) -> np.ndarray:
    """Linear-interpolation weights held at the end values (np.interp's), one column per knot: a value read through
    np.interp(v, knots, values) is weights @ values."""
    eye = np.eye(len(knots))
    return np.column_stack([np.interp(v, knots, eye[j]) for j in range(len(knots))])


def _design(f: _Files, grid: Grid) -> np.ndarray:
    """One column per node of the grid, rows then pitch ratios: the factor at each file is design @ node values, exactly
    `propeller.pitch_factor` on the table the grid and the values make."""
    wd = _weights(f.d, [d for d, _ in grid])
    return np.hstack([wd[:, [i]] * _weights(f.x, xs) for i, (_, xs) in enumerate(grid)])


def _nodes(grid: Grid) -> list[tuple[float, float]]:
    return [(d, x) for d, xs in grid for x in xs]


def _anchor(rows: Sequence[float]) -> tuple[float, float]:
    """The node fixed at 1: the largest row's lowest pitch ratio."""
    return (max(rows), PITCH_RATIO_NODES[0])


def _grid(f: _Files, rows: Sequence[float]) -> Grid:
    """The rows with a node at every PITCH_RATIO_NODES pitch ratio, less the nodes fewer than MIN_BRANDS brands give weight to,
    the weakest first (least weight, then the smallest diameter and pitch ratio); a row left without nodes goes. The anchor
    stays whatever its files: it is not fitted."""
    grid: Grid = [(float(d), list(PITCH_RATIO_NODES)) for d in sorted(rows)]
    anchor = _anchor(rows)
    while True:
        a = _design(f, grid)
        weak = [(float(a[:, j].sum()), n) for j, n in enumerate(_nodes(grid))
                if n != anchor and len(set(f.brand[a[:, j] > 0].tolist())) < MIN_BRANDS]
        if not weak:
            return grid
        drop = min(weak)[1]
        grid = [(d, [x for x in xs if (d, x) != drop]) for d, xs in grid]
        grid = [(d, xs) for d, xs in grid if xs]


def _solve(f: _Files, grid: Grid, anchor: tuple[float, float]) -> np.ndarray:
    """The node values that minimise sum(log(ratio / k)^2) over the files, k = design @ values with the anchor at 1 and every
    other node at zero or above: the policy takes a factor above zero only, so the search never leaves that side, and a node
    the files would take to zero or below ends at zero, where `_fault` refuses the fit. Projected Gauss-Newton from each node's
    weight-averaged ratio: each step moves the nodes above zero and those at zero that it lifts (a node at zero whose step
    points below zero stays there, and the step is found again without it), the moved point is projected back onto zero and
    above and the step halved until the sum does not grow, and the search stops when a step lowers the sum by less than one
    part in 1e14 (or after 200 steps). Every free node has weight (`_grid`); tests/test_fm_pitch.py finds the same values with
    scipy's bounded least squares."""
    a = _design(f, grid)
    names = _nodes(grid)
    free = np.array([n != anchor for n in names])
    fixed = np.array([1.0 if n == anchor else 0.0 for n in names])
    af, off, y = a[:, free], a[:, ~free] @ fixed[~free], np.log(f.ratio)

    def loss(q: np.ndarray) -> float:
        k = af @ q + off
        return math.inf if bool(np.any(k <= 0)) else float(np.sum((y - np.log(k)) ** 2))

    p = (af.T @ f.ratio) / af.sum(axis=0)
    cur = loss(p)
    for _ in range(200):
        k = af @ p + off
        r = y - np.log(k)
        move = (p > 0) | (af.T @ (r / k) > 0)  # af.T @ (r / k) is minus half the gradient: above zero where raising the node lowers the sum
        while True:
            step = np.zeros_like(p)
            step[move] = np.linalg.lstsq(af[:, move] / k[:, None], r, rcond=None)[0]
            held = move & (p == 0) & (step < 0)
            if not held.any():
                break
            move &= ~held
        t, new = 1.0, loss(np.maximum(p + step, 0.0))
        while new > cur and t > 1e-9:
            t /= 2.0
            new = loss(np.maximum(p + t * step, 0.0))
        if new > cur:
            break
        p, done = np.maximum(p + t * step, 0.0), cur - new <= 1e-14 * max(cur, 1e-300)
        cur = new
        if done:
            break
    out = fixed.copy()
    out[free] = p
    return out


def _predict(f: _Files, grid: Grid, values: np.ndarray) -> np.ndarray:
    return _design(f, grid) @ values


def _fault(f: _Files, grid: Grid, values: np.ndarray, anchor: tuple[float, float]) -> str | None:
    """Why a fit is not admissible, None when it is. The files must determine every free node: the design's columns of the free
    nodes have full rank (numpy's matrix_rank), else the sum is flat along some change of the values and they, with every
    prediction made from them, would come from the solver and not from the files. And every node, to the two decimals the
    table is written to, must be above zero: the policy refuses a factor that is not (`Policy._pitch_factor_entries`). Every
    factor read from an admissible fit is a weighted mean of its nodes (weights at zero or above, summing to one), so above
    zero as well."""
    names = _nodes(grid)
    free = [j for j, n in enumerate(names) if n != anchor]
    rank = int(np.linalg.matrix_rank(_design(f, grid)[:, free]))
    if rank < len(free):
        return f"the files determine {rank} of its {len(free)} free nodes"
    for (d, x), v in zip(names, values, strict=True):
        if not round(float(v), 2) > 0:
            return f"its factor at {d:g} in and pitch ratio {x:g} is {_r(float(v), 2):.2f}, and the policy takes a factor above zero only"
    return None


@dataclass
class _Fit:
    """One set of rows fitted on every file and on each brand's complement (`_assess`)."""

    rows: list[float]
    grid: Grid
    values: np.ndarray
    folds: list[tuple[Grid, np.ndarray]]  # per brand, in order: the grid and node values fitted without its files
    pred: np.ndarray  # every file's factor predicted by the fit without its brand
    reason: str | None  # why the set is not admissible; None when every fit is
    score: float  # the out-of-sample mean of log(ratio / pred)^2; inf when the set is not admissible


def _assess(f: _Files, rows: Sequence[float]) -> _Fit:
    """The set of rows fitted on every file (`_grid`, `_solve`) and cross-validated by leaving one brand out: for each brand
    (in order), the fit on the other brands' files and those files' factor predicted by it. The set is admissible when every
    one of these fits is (`_fault`); its score is then the mean of log(ratio / predicted)^2 over the files. Otherwise the score
    is inf, no log is taken, and the reason counts the fits that are not admissible and names the first (the fit on every file
    comes first)."""
    rs = sorted(float(d) for d in rows)
    anchor = _anchor(rs)
    grid = _grid(f, rs)
    values = _solve(f, grid, anchor)
    faults = [("on every file", fault)] if (fault := _fault(f, grid, values, anchor)) else []
    pred = np.empty(len(f.ratio))
    folds = []
    for b in sorted(set(f.brand.tolist())):
        out = f.brand == b
        train = f.where(~out)
        g = _grid(train, rs)
        v = _solve(train, g, anchor)
        if fault := _fault(train, g, v, anchor):
            faults.append((f"without {b}'s files", fault))
        pred[out] = _predict(f.where(out), g, v)
        folds.append((g, v))
    if faults:
        which, what = faults[0]
        return _Fit(rs, grid, values, folds, pred, f"{len(faults)} of its {len(folds) + 1} fits not admissible; the first, {which}: {what}", math.inf)
    return _Fit(rs, grid, values, folds, pred, None, float(np.mean(np.log(f.ratio / pred) ** 2)))


def _files(measurements: Sequence[StaticMeasurement], policy: Policy) -> tuple[_Files, list[_FileResult]]:
    """The files that state a pitch, with each one's measured FM over the diameter table's (the current pitch factor plays no
    part), and their report rows; a file without a brand counts as a brand of its own."""
    rho = policy.air_density_sea_level
    results = [_file(m, policy, rho, DIAMETER_CLASSES, PITCH_RATIO_BANDS) for m in measurements if m.pitch_in is not None]
    return _Files(np.array([r.m.diameter_in for r in results], dtype=float), np.array([_pitch_ratio(r) for r in results], dtype=float),
                  np.array([r.fm_measured / r.fm_by_diameter for r in results], dtype=float),
                  np.array([r.m.brand or r.m.label for r in results], dtype=object)), results


def _class_stats(errors: np.ndarray, results: Sequence[_FileResult]) -> dict:
    """Error statistics (`_stats`) overall, by diameter class and by pitch-ratio class, for errors in the order of results."""
    def of(keep: list[bool]) -> dict:
        return _stats([float(e) for e, k in zip(errors, keep, strict=True) if k])
    return {"overall": of([True] * len(results)),
            "classes": {name: of([r.cls == name for r in results]) for name, _, _ in DIAMETER_CLASSES},
            "pitch_classes": {name: of([r.pitch_cls == name for r in results]) for name, _, _ in PITCH_RATIO_BANDS}}


def fit_pitch_factor(measurements: Sequence[StaticMeasurement], policy: Policy, rows: Sequence[float] | None = None) -> dict:
    """The factor table on the policy's diameter table, fitted on static measurements (PHY-011); files that state no pitch
    take no part, and the policy's current factor plays none, so a refit after the policy takes the table gives the same table.

    Rows: the nodes of `figure_of_merit_by_diameter` within the files' diameters are the candidates. With rows None, every
    non-empty set of them is fitted and cross-validated (`_assess`) and, of the sets whose every fit is admissible (`_fault`),
    the one with the smallest out-of-sample mean of log(ratio / predicted)^2 is taken (on a tie, fewer rows, then smaller
    diameters); given rows are taken as they are. Each row's nodes: `_grid`; their values: `_solve` on every file; the table:
    those values to two decimals, the precision of the diameter table, the anchor at 1. Returned: the rows and candidates, the
    count of files and brands, every candidate set (`selection`: the admissible ones by score, best first, then the others by
    size and diameter, each with its score to five decimals or, when not admissible, no score and the reason), every node of
    the rows with the weight its files give it, its brand count and the range of the factor there over the leave-one-brand-out
    fits, the table, and the out-of-sample errors (FM_measured / FM_predicted - 1 of every file, predicted with its brand left
    out) overall, by diameter class and by pitch-ratio class. Given rows that are not admissible keep their nodes (the fit on
    every file, where a node may sit at zero) but have no table and no out-of-sample errors, and the reason says why; so does a
    selection in which no set is admissible, with no rows. Fewer than MIN_BRANDS brands leave nothing to cross-validate: the
    table is empty and the reason says so. Assumes ct0, cp0 and diameter above zero (ValueError otherwise)."""
    f, results = _files(measurements, policy)
    brands = sorted(set(f.brand.tolist()))
    base = {"files": len(results), "brands": len(brands), "rows": [], "candidates": [], "selection": [], "nodes": [], "table": [], "out_of_sample": None,
            "reason": None}
    if len(brands) < MIN_BRANDS:
        return dict(base, reason=f"files of {len(brands)} brand(s) state a pitch; leaving one brand out needs at least {MIN_BRANDS}")
    table_d = [float(p[0]) for p in policy.figure_of_merit_by_diameter]
    candidates = [d for d in table_d if float(f.d.min()) <= d <= float(f.d.max())] or [min(table_d, key=lambda d: (abs(d - float(np.median(f.d))), d))]
    selection = []
    if rows is None:
        fits = sorted((_assess(f, subset) for n in range(1, len(candidates) + 1) for subset in itertools.combinations(candidates, n)),
                      key=lambda s: (s.score, len(s.rows), s.rows))
        selection = [{"rows": s.rows, "out_of_sample_msle": None if s.reason else _r(s.score, 5), "reason": s.reason} for s in fits]
        if fits[0].reason:
            return dict(base, candidates=candidates, selection=selection,
                        reason=f"no set of rows has every fit admissible ({len(fits)} tried): each set's reason is in selection")
        fit = fits[0]
    else:
        fit = _assess(f, rows)
    anchor = _anchor(fit.rows)
    a = _design(f, fit.grid)
    nodes = []
    for j, (d, x) in enumerate(_nodes(fit.grid)):
        at = _Files(np.array([d]), np.array([x]), np.array([1.0]), np.array([""], dtype=object))
        out = [float(_predict(at, g, v)[0]) for g, v in fit.folds]
        nodes.append({"diameter_in": d, "pitch_ratio": x, "factor": _r(float(fit.values[j]), 4), "anchor": (d, x) == anchor, "files": _r(float(a[:, j].sum()), 1),
                      "brands": len(set(f.brand[a[:, j] > 0].tolist())), "brand_out": [_r(min(out), 3), _r(max(out), 3)]})
    found = dict(base, rows=fit.rows, candidates=candidates, selection=selection, nodes=nodes)
    if fit.reason:
        return dict(found, reason=f"rows {', '.join(f'{d:g}' for d in fit.rows)} in: {fit.reason}")
    return dict(found, table=[[d, x, 1.0 if (d, x) == anchor else _r(float(v), 2)] for (d, x), v in zip(_nodes(fit.grid), fit.values, strict=True)],
                out_of_sample=_class_stats(f.ratio / fit.pred - 1.0, results))


def static_residual_report(measurements: Sequence[StaticMeasurement], policy: Policy, rho: float | None = None,
                           classes: Sequence[tuple[str, float, float]] = DIAMETER_CLASSES,
                           pitch_bands: Sequence[tuple[str, float, float]] = PITCH_RATIO_BANDS) -> dict:
    """The fallback (pitch-aware), the fallback by diameter alone and the coefficient path against every measurement, by
    diameter class, by pitch-ratio class (`pitch_classes`, the files that state no pitch under `NO_PITCH`) and overall. Per
    class: files, distinct propellers and points; the measured FM (median, p10, p90 over files) and the range of the fallback
    FM the engine uses for the class's files; `fallback` and `fallback_diameter_only` over files (each file's FM_measured /
    FM_fallback - 1), `fallback_points`, `fallback_points_diameter_only` and `coefficient_points` over every published point.
    `measured_fm_by_class` lists each diameter class's median diameter, median measured FM, file count, the diameter table's
    FM at that diameter and the median pitch ratio of its files that state a pitch. `measured_fm_by_pitch_ratio` gives, over
    the files that state a pitch, the file count, median measured FM and median fallback error per pitch-ratio band, with the
    pitch factor and by diameter alone. rho defaults to the policy's sea-level density; the errors do not depend on it.
    Assumes every measurement has ct0, cp0 and diameter above zero (ValueError naming the file otherwise)."""
    rho = policy.air_density_sea_level if rho is None else rho
    results = [_file(m, policy, rho, classes, pitch_bands) for m in measurements]
    by = {name: [r for r in results if r.cls == name] for name, _, _ in classes}
    by_pitch = {name: [r for r in results if r.pitch_cls == name] for name in [*(b[0] for b in pitch_bands), NO_PITCH]}
    table = []
    for name, rs in by.items():
        if rs:
            d_med = median(r.m.diameter_in for r in rs)
            prs = [x for r in rs if (x := _pitch_ratio(r)) is not None]
            table.append({"class": name, "diameter_in": _r(d_med, 2), "fm_measured": _r(median(r.fm_measured for r in rs), 3), "files": len(rs),
                          "fm_by_diameter": _r(fallback_fm(policy, d_med, None).by_diameter, 3), "pitch_ratio": _r(median(prs), 2) if prs else None})
    bands = []
    for name, _, _ in pitch_bands:
        rs = by_pitch[name]
        bands.append({"band": name, "files": len(rs), "fm_measured": _r(median(r.fm_measured for r in rs), 3) if rs else None,
                      "fallback_median": _r(median(r.fallback_error for r in rs), 3) if rs else None,
                      "fallback_median_diameter_only": _r(median(r.fallback_error_diameter_only for r in rs), 3) if rs else None})
    return {"rho": rho, "fm_table": [list(p) for p in policy.figure_of_merit_by_diameter], "pitch_factor": [list(p) for p in policy.figure_of_merit_pitch_factor],
            "classes": {name: _summary(rs) for name, rs in by.items()}, "pitch_classes": {name: _summary(rs) for name, rs in by_pitch.items()},
            "overall": _summary(results), "measured_fm_by_class": table, "measured_fm_by_pitch_ratio": bands, "files": [r.as_dict() for r in results]}
