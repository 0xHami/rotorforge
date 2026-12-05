"""PHY-011: the fallback figure of merit takes the propeller's pitch ratio as well as its diameter, and its size decides how much.

The policy's `figure_of_merit_pitch_factor` multiplies `figure_of_merit_by_diameter` for a propeller without cp0 that states its
pitch; a propeller that states none keeps the diameter table's value and its notes say so. The factor is a table by diameter and
pitch ratio, read as every policy table is (each row linear in pitch ratio and held at its ends, the rows linear in diameter and
held beyond them), fitted on the UIUC Propeller Database (2026-11-07 archive, catalog_data/reports/validation_uiuc_2026-11-07.json)
by least squares on the log of measured over fallback figure of merit, the fitted function being that interpolation itself, every
node kept at zero or above. Its rows (3 and 7 in) are the set of the diameter table's nodes that predicts each brand's files best
from the other brands' files, among the sets whose every fit the files determine with each factor above zero, as the policy
requires; a node stands only where files of two brands reach it.

Real inputs: the saved whole-archive report (its records carry every published point); fixtures/fm_pitch (README there): two 10 in
families (APC Sport 10x4, 10x8, 10x10; Aero-naut Carbon Electric 10x4, 10x8, 10x12) and a 4 in one (GWS Direct Drive 4x2.5 and
4x4), copied whole from the captured zip with verbatim-line excerpts of the volume pages that confirm their sizes;
fixtures/ingest/uiuc gives a propeller whose page states no pitch (the Crazyflie cfnq_45t1); the manufacturer tables of PHY-002
(KDE Direct and T-Motor, 24.5 to 30.5 in) are the anchor the factor leaves alone; the four miniquadtestbench full results pages of
SCR-038 (tests_scrape/fixtures/miniquadtestbench.com, README there: 31 tables of 4 to 6 in propellers on the bench) are read through
the factor and show where it was not fitted. The acceptance set shows that no build reads the factor (every synthetic propeller
carries ct0 and cp0) and that the Monte Carlo seed no longer moves with an unread policy value."""
from __future__ import annotations

import hashlib
import json
import math
import os
import zipfile
from pathlib import Path
from statistics import median

import numpy as np
import pytest
from scipy.optimize import least_squares

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.assembly import build_rotor_unit
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page
from rotorforge_engine.catalog.ingest.kde_pdf import parse_kde_performance
from rotorforge_engine.catalog.ingest.mqtb_html import validation_cases
from rotorforge_engine.catalog.ingest.uiuc_dat import static_records
from rotorforge_engine.physics import MotorModel, PropModel, RotorUnit, fallback_fm
from rotorforge_engine.physics.prop_validation import (
    DIAMETER_CLASSES,
    MIN_BRANDS,
    NO_PITCH,
    PITCH_RATIO_BANDS,
    PITCH_RATIO_NODES,
    StaticMeasurement,
    fit_pitch_factor,
    static_residual_report,
)
from rotorforge_engine.physics.propeller import pitch_factor
from rotorforge_engine.physics.validation import diameter_class, fallback_residuals, fm_for, residual_report

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "fm_pitch"
UIUC = Path(__file__).parent / "fixtures" / "ingest" / "uiuc"
INGEST = Path(__file__).parent / "fixtures" / "ingest"
REPORT = REPO / "catalog_data" / "reports" / "validation_uiuc_2026-11-07.json"
TABLE = [[3.0, 0.4, 1.02], [3.0, 0.6, 1.28], [3.0, 0.8, 1.26], [3.0, 1.0, 1.02], [7.0, 0.4, 1.0], [7.0, 0.6, 1.03], [7.0, 0.8, 0.84], [7.0, 1.0, 0.54], [7.0, 1.2, 0.43]]
SQRT_2_PI = math.sqrt(2.0 / math.pi)
ARCHIVE_SHA256 = "089b66db10391b9a3ad53aac1b95fa63d24bb7130f0dc1e6a4e7d971c5645995"  # the capture of 2026-11-07 the README names
EXCERPT_LINES = {1: [52, 137, 215, 292, 296, 312, 316, 322, 326], 2: [52, 356, 358, 396, 400, 402, 406], 3: [52, 113, 115, 142, 146, 166, 170, 172, 176]}  # as the README states
SIGMA_80 = 1.2816  # a normal distribution puts 80 % of its values within +-1.2816 standard deviations: the p10 and p90


def _saved() -> dict:
    return json.loads(REPORT.read_text())


def _flat(policy: Policy) -> Policy:
    """The same policy with no pitch factor: the fallback by diameter alone, the policy before PHY-011."""
    return policy.model_copy(update={"figure_of_merit_pitch_factor": []})


# --------------------------------------------------------------------------- an independent fit from the saved records
# Written here apart from prop_validation: the hat weights, the two-brand rule and the least squares (scipy's solver, not the
# engine's Gauss-Newton) are this file's own, so the saved table is checked by a second implementation of the stated method.

def _files(rep: dict) -> dict[str, np.ndarray]:
    """The records that state a pitch: diameter, pitch ratio, measured FM (median CT and CP of the published points) over the
    report's diameter table interpolated (held at its ends), brand."""
    xs, ys = zip(*rep["policy"]["figure_of_merit_by_diameter"], strict=True)
    rows = [r for r in rep["records"] if r["pitch_in"] is not None]
    fm = [SQRT_2_PI * float(np.median([p[1] for p in r["rows"]])) ** 1.5 / float(np.median([p[2] for p in r["rows"]])) for r in rows]
    return {"d": np.array([r["diameter_in"] for r in rows]), "x": np.array([r["pitch_in"] / r["diameter_in"] for r in rows]),
            "ratio": np.array([f / float(np.interp(r["diameter_in"], xs, ys)) for f, r in zip(fm, rows, strict=True)]),
            "brand": np.array([r["brand"] for r in rows], dtype=object)}


def _take(f: dict[str, np.ndarray], keep: np.ndarray) -> dict[str, np.ndarray]:
    return {k: v[keep] for k, v in f.items()}


def _hat(v: np.ndarray, knots: list[float], j: int) -> np.ndarray:
    """The weight of knot j in linear interpolation over the knots, held at the end values."""
    if len(knots) == 1:
        return np.ones_like(v)
    k = np.asarray(knots)
    w = np.zeros_like(v)
    if j > 0:
        w = np.where((v > k[j - 1]) & (v <= k[j]), (v - k[j - 1]) / (k[j] - k[j - 1]), w)
    else:
        w = np.where(v <= k[0], 1.0, w)
    if j < len(k) - 1:
        w = np.where((v > k[j]) & (v < k[j + 1]), (k[j + 1] - v) / (k[j + 1] - k[j]), w)
        w = np.where(v == k[j], 1.0, w)
    else:
        w = np.where(v >= k[-1], 1.0, w)
    return w


def _columns(f: dict[str, np.ndarray], grid: list[tuple[float, list[float]]]) -> list[tuple[tuple[float, float], np.ndarray]]:
    ds = [d for d, _ in grid]
    return [((d, x), _hat(f["d"], ds, i) * _hat(f["x"], xs, j)) for i, (d, xs) in enumerate(grid) for j, x in enumerate(xs)]


def _two_brand_grid(f: dict[str, np.ndarray], rows: list[float]) -> list[tuple[float, list[float]]]:
    """Every row with a node at 0.4, 0.6, ... 1.2; the node with the least weight among those fewer than two brands reach is
    dropped, again until none is left; the largest row's 0.4 node (fixed at 1) stays."""
    grid = [(d, [0.4, 0.6, 0.8, 1.0, 1.2]) for d in sorted(rows)]
    while True:
        weak = [(float(w.sum()), n) for n, w in _columns(f, grid) if n != (max(rows), 0.4) and len(set(f["brand"][w > 0])) < 2]
        if not weak:
            return grid
        drop = min(weak)[1]
        grid = [(d, xs) for d, xs in ((d, [x for x in xs if (d, x) != drop]) for d, xs in grid) if xs]


def _lsq(f: dict[str, np.ndarray], rows: list[float]) -> tuple[list[tuple[float, list[float]]], dict[tuple[float, float], float]]:
    """The node values minimising sum(log(ratio / factor)^2) with scipy, the largest row's 0.4 node at 1 and every other node at
    zero or above."""
    grid = _two_brand_grid(f, rows)
    cols = _columns(f, grid)
    anchor = (max(rows), 0.4)
    free = [n for n, _ in cols if n != anchor]
    a = np.column_stack([w for n, w in cols if n != anchor])
    off = sum((w for n, w in cols if n == anchor), np.zeros_like(f["ratio"]))
    start = (a.T @ f["ratio"]) / a.sum(axis=0)
    sol = least_squares(lambda p: np.log(f["ratio"]) - np.log(a @ p + off), start, bounds=(0.0, np.inf), xtol=1e-15, ftol=1e-15, gtol=1e-15)
    return grid, {anchor: 1.0, **dict(zip(free, sol.x.tolist(), strict=True))}


def _factor(f: dict[str, np.ndarray], grid: list[tuple[float, list[float]]], values: dict[tuple[float, float], float]) -> np.ndarray:
    return sum((values[n] * w for n, w in _columns(f, grid)), np.zeros_like(f["d"]))


def _lobo(f: dict[str, np.ndarray], rows: list[float]) -> np.ndarray:
    """Each brand's files predicted by the fit on the other brands' files."""
    pred = np.empty_like(f["ratio"])
    for b in sorted(set(f["brand"])):
        out = f["brand"] == b
        grid, values = _lsq(_take(f, ~out), rows)
        pred[out] = _factor(_take(f, out), grid, values)
    return pred


# --------------------------------------------------------------------------- the lookup and the policy value

def test_fallback_fm_is_the_diameter_table_times_the_factor_by_diameter_and_pitch_ratio():
    """The diameter table at the diameter times the factor at the diameter and pitch / diameter: within a row linear in pitch
    ratio and held at its ends, between the 3 and 7 in rows linear in diameter, held below 3 in and above 7 in. No pitch (None
    or NaN) keeps the diameter table's value and the note says so; a diameter not above zero is refused; an empty table is a
    factor of 1; the policy refuses an entry that is not three numbers above zero, or a diameter and pitch ratio given twice."""
    pol = Policy()
    assert pol.figure_of_merit_pitch_factor == TABLE
    big = fallback_fm(pol, 10.0, 8.0)  # above 7 in: the 7 in row
    assert (big.value, big.by_diameter, big.pitch_ratio, big.pitch_factor) == (pytest.approx(0.60 * 0.84), pytest.approx(0.60), pytest.approx(0.8), pytest.approx(0.84))
    assert big.note == "0.60 at 10 in x 0.84 at pitch ratio 0.80; policy figure_of_merit_by_diameter and figure_of_merit_pitch_factor"
    assert fallback_fm(pol, 28.0, 9.2).pitch_factor == 1.0 and fallback_fm(pol, 10.0, 15.0).pitch_factor == pytest.approx(0.43)  # held below 0.4 and above 1.2
    assert fallback_fm(pol, 2.0, 2.0).pitch_factor == pytest.approx(1.02) and fallback_fm(pol, 3.0, 1.8).pitch_factor == pytest.approx(1.28)  # held below 3 in
    k3, k7 = 1.26 + (0.9 - 0.8) / 0.2 * (1.02 - 1.26), 0.84 + (0.9 - 0.8) / 0.2 * (0.54 - 0.84)  # both rows at pitch ratio 0.9
    assert fallback_fm(pol, 5.0, 4.5).pitch_factor == pytest.approx(k3 + (5.0 - 3.0) / (7.0 - 3.0) * (k7 - k3))  # 5 in: half way between the rows
    assert fallback_fm(pol, 3.0, 3.6).pitch_factor == pytest.approx(1.02) and pitch_factor(pol.figure_of_merit_pitch_factor, 3.0, 1.2) == pytest.approx(1.02)  # the 3 in row ends at 1.0
    for missing in (None, math.nan):
        fm = fallback_fm(pol, 10.0, missing)
        assert (fm.value, fm.pitch_ratio, fm.pitch_factor) == (pytest.approx(0.60), None, None) and fm.value == fm.by_diameter == fm_for(pol, 10.0)
        assert fm.note == "at 10 in by diameter alone: the propeller states no pitch; policy figure_of_merit_by_diameter"
    with pytest.raises(ValueError, match="diameter above zero"):
        fallback_fm(pol, 0.0, 4.0)
    assert fallback_fm(_flat(pol), 5.0, 4.5).pitch_factor == 1.0 and pitch_factor([], 5.0, 0.9) == 1.0
    for bad in ([[3.0, 0.4]], [[3.0, 0.4, 0.0]], [[3.0, -0.4, 1.0]], [[3.0, 0.4, 1.0], [3.0, 0.4, 1.1]]):
        with pytest.raises(ValueError, match="figure_of_merit_pitch_factor"):
            Policy(figure_of_merit_pitch_factor=bad)


def test_policy_value_cites_uiuc_and_the_date_and_the_saved_policy_moved():
    """The value's meaning names the database, the archive date, the report, the method (rows by leave-one-brand-out, nodes
    where two brands reach) and the PHY-002 anchor; the saved policy took it as version 7, its changelog naming PHY-011, on top of
    PHY-014's version 6, with the history kept and no other value changed; PHY-012's version 8 (esc_resistance_by_class), version 9
    (the sea-level density the atmosphere model computes, the fallback efficiency's meaning, PHY-016), version 10 (the class table's
    machine-readable source, the ESC headroom's and the stand margin's meanings), version 11 (score_tie_z, the near tie's band,
    ENG-145), version 12 (monte_carlo_seed, one seed for every request, ENG-145), version 13 (angle_max_tilt_fraction, OUT-025),
    version 14 (pdb_cont_margin, ENG-150), version 15 (reserve_pct_default, mission_minutes_default, ENG-158), version 16
    (fibre_density_g_cm3, unset until sourced, PHY-018), version 17 (search_series_max, ENG-163) and version 18 (tether_power_fraction,
    tether_reserve_min, ENG-166) followed."""
    meaning = Policy.model_fields["figure_of_merit_pitch_factor"].description or ""
    for said in ("UIUC Propeller Database", "2026-11-07", "validation_uiuc_2026-11-07.json", "248 static files", "Rows at 3 and 7 in", "leave-one-brand-out",
                 "at least two brands", "least squares on the log", "PHY-002", "states no pitch"):
        assert said in meaning, said
    assert "figure_of_merit_pitch_factor" in (Policy.model_fields["figure_of_merit_by_diameter"].description or "")
    saved = Policy.load(REPO / "catalog_data" / "policy" / "default.json")
    assert saved.version == 18 and saved.figure_of_merit_pitch_factor == TABLE and not saved.diff(Policy())
    entry = saved.changelog[-12]
    assert entry["version"] == 7 and entry["change"].startswith("PHY-011: figure_of_merit_pitch_factor") and "leave-one-brand-out" in entry["change"]
    assert saved.changelog[-13]["version"] == 6 and saved.changelog[-13]["change"].startswith("PHY-014")  # PHY-011 renumbered on top of PHY-014
    assert saved.changelog[-11]["version"] == 8 and saved.changelog[-11]["change"].startswith("PHY-012")  # PHY-012 on top of PHY-011
    assert saved.changelog[-10]["version"] == 9 and saved.changelog[-10]["change"].startswith("PHY-012 review fixes, PHY-016")
    assert saved.changelog[-9]["version"] == 10 and saved.changelog[-9]["change"].startswith("PHY-012 review round 2: value_sources")
    assert saved.changelog[-8]["version"] == 11 and saved.changelog[-8]["change"].startswith("ENG-145, PHY-012 review round 3: score_tie_z")
    assert saved.changelog[-7]["version"] == 12 and saved.changelog[-7]["change"].startswith("ENG-145, PHY-012 review round 4: monte_carlo_seed")
    assert saved.changelog[-6]["version"] == 13 and saved.changelog[-6]["change"].startswith("OUT-025: angle_max_tilt_fraction")
    assert saved.changelog[-5]["version"] == 14 and saved.changelog[-5]["change"].startswith("ENG-150: pdb_cont_margin")
    assert saved.changelog[-4]["version"] == 15 and saved.changelog[-4]["change"].startswith("ENG-158: reserve_pct_default")
    assert saved.changelog[-3]["version"] == 16 and saved.changelog[-3]["change"].startswith("PHY-018: fibre_density_g_cm3")
    assert saved.changelog[-2]["version"] == 17 and saved.changelog[-2]["change"].startswith("ENG-163: search_series_max")
    assert saved.changelog[-1]["version"] == 18 and saved.changelog[-1]["change"].startswith("ENG-166: tether_power_fraction")
    assert [e["version"] for e in saved.changelog] == list(range(2, 19))  # the history is kept, nothing restarted
    assert sorted(_flat(saved).diff(Policy())) == ["figure_of_merit_pitch_factor"]  # the only value PHY-011 changed


# --------------------------------------------------------------------------- the fit, recomputed

def test_the_policy_table_is_the_fit_on_the_saved_records_computed_again():
    """From the saved report's 248 records that state a pitch, apart from the code that wrote it: the two-brand rule leaves every
    node of the 3 and 7 in rows but the 3 in row's at 1.2 (no file reaches it), and scipy's least squares on log(ratio / factor),
    the factor being the interpolated table itself, gives the saved node values; to two decimals they are the policy's table.
    Each saved node states the weight its files give it and its brand count, as computed here."""
    rep = _saved()
    f = _files(rep)
    assert len(f["ratio"]) == 248 and len(set(f["brand"])) == 17
    grid, values = _lsq(f, [3.0, 7.0])
    assert grid == [(3.0, [0.4, 0.6, 0.8, 1.0]), (7.0, [0.4, 0.6, 0.8, 1.0, 1.2])] and PITCH_RATIO_NODES == (0.4, 0.6, 0.8, 1.0, 1.2) and MIN_BRANDS == 2
    fit = rep["pitch_factor_fit"]
    assert fit["rows"] == [3.0, 7.0] and fit["candidates"] == [3.0, 5.0, 7.0, 10.0, 15.0, 21.0] and (fit["files"], fit["brands"]) == (248, 17)
    cols = dict(_columns(f, grid))
    for node in fit["nodes"]:
        n = (node["diameter_in"], node["pitch_ratio"])
        assert node["factor"] == round(values[n], 4), n
        assert (node["files"], node["brands"], node["anchor"]) == (round(float(cols[n].sum()), 1), len(set(f["brand"][cols[n] > 0])), n == (7.0, 0.4)), n
    assert [[d, x, round(values[(d, x)], 2)] for d, xs in grid for x in xs] == fit["table"] == TABLE == rep["policy"]["figure_of_merit_pitch_factor"]
    # the factor the fit reads at each file is the engine's lookup of the same table
    unrounded = [[d, x, values[(d, x)]] for d, xs in grid for x in xs]
    assert np.allclose(_factor(f, grid, values), [pitch_factor(unrounded, d, x) for d, x in zip(f["d"], f["x"], strict=True)], rtol=0, atol=1e-12)


def test_the_rows_are_the_set_that_predicts_each_brand_from_the_others_best():
    """Every set of the diameter table's nodes within the files' diameters (63 sets of 3, 5, 7, 10, 15 and 21 in) is scored by
    the mean of log(ratio / predicted)^2 with each brand's files predicted by the fit on the other brands'; the 59 admissible
    sets come first, by score, and the four that are not (21 in with one smaller row: see the next test) after them, with no
    score. The 3 and 7 in rows score best (0.02744); one row, the factor by pitch ratio alone, scores 0.03814 at any diameter,
    39 % worse, the out-of-sample form of the review's finding that a pooled factor misfits the small propellers. Both scores
    are computed again here, and the saved out-of-sample errors of the chosen rows are what the leave-one-brand-out predictions
    give."""
    rep = _saved()
    fit = rep["pitch_factor_fit"]
    sel = fit["selection"]
    assert len(sel) == 63 and sel[0] == {"rows": [3.0, 7.0], "out_of_sample_msle": 0.02744, "reason": None}
    scores = [s["out_of_sample_msle"] for s in sel[:59]]
    assert all(s["reason"] is None for s in sel[:59]) and scores == sorted(scores) and all(s["out_of_sample_msle"] is None and s["reason"] for s in sel[59:])
    pooled = [s for s in sel if len(s["rows"]) == 1]
    assert len(pooled) == 6 and {s["out_of_sample_msle"] for s in pooled} == {0.03814}
    f = _files(rep)
    two, one = _lobo(f, [3.0, 7.0]), _lobo(f, [7.0])
    assert (round(float(np.mean(np.log(f["ratio"] / two) ** 2)), 5), round(float(np.mean(np.log(f["ratio"] / one) ** 2)), 5)) == (0.02744, 0.03814)
    err = f["ratio"] / two - 1.0

    def q(v: np.ndarray) -> dict:
        return {"n": len(v), "median": round(float(np.median(v)), 3), "median_abs": round(float(np.median(np.abs(v))), 3),
                "p10": round(float(np.percentile(v, 10)), 3), "p90": round(float(np.percentile(v, 90)), 3)}

    oos = fit["out_of_sample"]
    assert oos["overall"] == q(err) == OUT_OF_SAMPLE["overall"]
    for name, lo, hi in DIAMETER_CLASSES:
        assert oos["classes"][name] == q(err[(f["d"] >= lo) & (f["d"] < hi)]) == OUT_OF_SAMPLE["classes"][name], name
    for name, lo, hi in PITCH_RATIO_BANDS:
        assert oos["pitch_classes"][name] == q(err[(f["x"] >= lo) & (f["x"] < hi)]) == OUT_OF_SAMPLE["pitch_classes"][name], name


AT_ZERO = "and the policy takes a factor above zero only"


def test_a_set_whose_fit_takes_a_factor_to_zero_or_leaves_a_node_undetermined_is_not_admissible():
    """The policy takes a factor above zero only, so every node is fitted at zero or above, and a set of rows is admissible only
    when each of its fits (on every file, then each brand left out) has the files determine every node and every node, to the
    table's two decimals, above zero. Rows at 7 and 21 in on the saved records: the fit takes the 21 in node at pitch ratio 1.0
    to zero, as scipy's bounded least squares does here, node for node, so 16 of the 18 fits are not admissible and there is no
    table, only the reason and the nodes. The saved selection holds the four sets that pair 21 in with one smaller row as not
    admissible at that node, with the reason and no score, and a finite score for every other set. On the archive less
    Aero-naut's files, where a fit without the bound would take a held-out factor below zero and two scores to NaN, four sets
    put a node at zero and six leave a node undetermined (with APC's files out as well, the files that reach the nodes at pitch
    ratio 1.0 from 7 in up sit at 9 and 11 in only, fewer diameters than nodes); 3 and 7 in are taken again, every factor is
    above zero and the policy accepts the table. Every score is finite or absent, and the fit writes as standard JSON."""
    rep = _saved()
    ms = [StaticMeasurement.from_record(r) for r in rep["records"]]
    pair = fit_pitch_factor(ms, Policy(), rows=[7.0, 21.0])
    assert (pair["rows"], pair["table"], pair["out_of_sample"], pair["selection"]) == ([7.0, 21.0], [], None, [])
    assert pair["reason"] == f"rows 7, 21 in: 16 of its 18 fits not admissible; the first, on every file: its factor at 21 in and pitch ratio 1 is 0.00, {AT_ZERO}"
    nodes = {(n["diameter_in"], n["pitch_ratio"]): n["factor"] for n in pair["nodes"]}
    _, values = _lsq(_files(rep), [7.0, 21.0])
    assert nodes == {n: round(v, 4) for n, v in values.items()} and nodes[(21.0, 1.0)] == 0.0 and min(v for n, v in nodes.items() if n != (21.0, 1.0)) > 0.4
    assert Policy(figure_of_merit_pitch_factor=pair["table"]).figure_of_merit_pitch_factor == []  # no table: the diameter table alone
    at21 = f"its factor at 21 in and pitch ratio 1 is 0.00, {AT_ZERO}"
    sel = rep["pitch_factor_fit"]["selection"]
    assert {tuple(s["rows"]): s["reason"] for s in sel if s["reason"]} == {
        (3.0, 21.0): f"5 of its 18 fits not admissible; the first, without APC's files: {at21}", (5.0, 21.0): f"8 of its 18 fits not admissible; the first, without APC's files: {at21}",
        (7.0, 21.0): f"16 of its 18 fits not admissible; the first, on every file: {at21}", (10.0, 21.0): f"2 of its 18 fits not admissible; the first, without APC's files: {at21}"}
    assert all(math.isfinite(s["out_of_sample_msle"]) if s["reason"] is None else s["out_of_sample_msle"] is None for s in sel)
    less = fit_pitch_factor([m for m in ms if m.brand != "Aeronaut"], Policy())
    json.dumps(less, allow_nan=False)  # no NaN or infinity anywhere
    sel = less["selection"]
    out = {tuple(s["rows"]): s["reason"] for s in sel if s["reason"]}
    assert len(sel) == 63 and len(out) == 10 and all(math.isfinite(s["out_of_sample_msle"]) for s in sel if s["reason"] is None)
    assert {r for r, why in out.items() if why.endswith(AT_ZERO)} == {(3.0, 21.0), (5.0, 21.0), (5.0, 7.0, 10.0), (3.0, 5.0, 7.0, 10.0)}
    assert out[(5.0, 7.0, 10.0)] == f"1 of its 17 fits not admissible; the first, without APC's files: its factor at 7 in and pitch ratio 1 is 0.00, {AT_ZERO}"
    assert {r for r, why in out.items() if "the files determine" in why} == {(5.0, 7.0, 10.0, 15.0), (5.0, 7.0, 10.0, 21.0), (3.0, 5.0, 7.0, 10.0, 15.0),
                                                                            (3.0, 5.0, 7.0, 10.0, 21.0), (5.0, 7.0, 10.0, 15.0, 21.0), (3.0, 5.0, 7.0, 10.0, 15.0, 21.0)}
    assert out[(5.0, 7.0, 10.0, 15.0)] == "1 of its 17 fits not admissible; the first, without APC's files: the files determine 14 of its 15 free nodes"
    assert less["rows"] == [3.0, 7.0] and less["reason"] is None and sel[0] == {"rows": [3.0, 7.0], "out_of_sample_msle": 0.03643, "reason": None}
    assert less["table"] == [[3.0, 0.4, 1.03], [3.0, 0.6, 1.29], [3.0, 0.8, 1.26], [3.0, 1.0, 1.03], [7.0, 0.4, 1.0], [7.0, 0.6, 1.0], [7.0, 0.8, 0.84], [7.0, 1.0, 0.51]]
    assert all(e[2] > 0 for e in less["table"]) and Policy(figure_of_merit_pitch_factor=less["table"]).figure_of_merit_pitch_factor == less["table"]


def test_files_that_determine_no_admissible_set_leave_no_table_and_say_why():
    """Two saved records of two brands at one size, the APC Sport and the Master Airscrew 9x8 (pitch ratio 0.89, between the
    nodes at 0.8 and 1.0). The one candidate row is the diameter table's node nearest 9 in, 10 in; both files give the 0.8 and
    1.0 nodes the same two weights, so the fit on both cannot tell the nodes apart, and with one brand left out the other's
    files reach no node from two brands, leaving the anchor alone. No set is admissible: no rows, no table, and the reasons."""
    ms = [StaticMeasurement.from_record(r) for r in _saved()["records"] if r["file"].rsplit("/", 1)[1] in ("apcsp_9x8_static_2530rd.txt", "ma_9x8_static_2624rd.txt")]
    assert sorted((m.brand, m.diameter_in, m.pitch_in) for m in ms) == [("APC", 9.0, 8.0), ("Master Airscrew", 9.0, 8.0)]
    fit = fit_pitch_factor(ms, Policy())
    why = "1 of its 3 fits not admissible; the first, on every file: the files determine 1 of its 2 free nodes"
    assert (fit["candidates"], fit["rows"], fit["table"], fit["nodes"], fit["out_of_sample"]) == ([10.0], [], [], [], None)
    assert fit["selection"] == [{"rows": [10.0], "out_of_sample_msle": None, "reason": why}]
    assert fit["reason"] == "no set of rows has every fit admissible (1 tried): each set's reason is in selection"
    given = fit_pitch_factor(ms, Policy(), rows=[10.0])
    assert (given["rows"], given["table"], given["reason"]) == ([10.0], [], f"rows 10 in: {why}")
    assert [(n["pitch_ratio"], n["brands"]) for n in given["nodes"]] == [(0.4, 0), (0.8, 2), (1.0, 2)]  # the anchor, and the two nodes the files cannot tell apart


def test_leaving_one_brand_out_moves_each_node_as_pinned():
    """The range of the factor at each node over the 17 leave-one-brand-out fits, pinned. The 7 in row moves by at most 0.03 at
    pitch ratio 0.6 and 1.0 and by 0.09 at 0.8, where leaving out APC's 84 files raises it to 0.93; its 1.2 node keeps 0.43
    unless APC or Aero-naut is left out, when one brand reaches it, the node falls away and the row holds its 1.0 value (0.53
    and 0.51). The 3 in row rests on fewer files (4 to 8 files' weight from 5 to 8 brands): its 1.0 node runs from 0.755
    without GWS's 26 files to 1.085 without APC's, as small propellers at that pitch run from the DA4002 and APC Free Flight
    files (0.63 and 0.73 of the diameter table) to GWS Direct Drive (0.96 and 1.15)."""
    nodes = {(n["diameter_in"], n["pitch_ratio"]): (n["factor"], n["files"], n["brands"], n["brand_out"]) for n in _saved()["pitch_factor_fit"]["nodes"]}
    assert nodes == NODES
    for n, (value, _, _, (lo, hi)) in nodes.items():
        assert lo <= round(value, 3) <= hi, n


# --------------------------------------------------------------------------- what it does to the residuals

def test_whole_archive_residuals_by_pitch_class_and_by_diameter_class():
    """The saved report of the whole archive (262 static files), the fallback's hover-power error before (the diameter table
    alone, the fallback of policy versions 1 to 6, PHY-010's numbers) and after (with the factor), by pitch-ratio class, by diameter class and overall.
    The optimistic errors at high pitch close (0.75 to 1.0: -12.8 % to +3.0 %; 1.0 and over: -50.9 % to -4.5 %), and so do the
    6 to 8 in class's (-38.4 % to -18.5 %); every class's median lies within the fallback uncertainty and, in every class the
    factor reaches, its p10 and p90 within the band a normal error of that 1-sigma puts 80 % of files in; every diameter class's
    median absolute error falls, and every pitch class's but under 0.5 (9.2 % to 9.9 %); the files that state no pitch keep their
    numbers; the coefficient path does not move."""
    rep = _saved()
    unc = Policy().fallback_uncertainty
    assert {k: (c["fallback_diameter_only"], c["fallback"]) for k, c in rep["pitch_classes"].items()} == PITCH_BEFORE_AFTER
    assert {k: (c["fallback_diameter_only"], c["fallback"]) for k, c in rep["classes"].items()} == DIAMETER_BEFORE_AFTER
    assert (rep["overall"]["fallback_diameter_only"], rep["overall"]["fallback"]) == OVERALL_BEFORE_AFTER
    assert (rep["overall"]["fallback_points_diameter_only"], rep["overall"]["fallback_points"]) == OVERALL_POINTS_BEFORE_AFTER
    assert rep["overall"]["coefficient_points"] == {"n": 4145, "median": 0.002, "median_abs": 0.042, "p10": -0.146, "p90": 0.082}
    for name, (before, after) in {**PITCH_BEFORE_AFTER, **DIAMETER_BEFORE_AFTER}.items():
        assert abs(after["median"]) <= unc, name
        if name != NO_PITCH:
            assert -SIGMA_80 * unc <= after["p10"] and after["p90"] <= SIGMA_80 * unc, name
            assert after["median_abs"] <= before["median_abs"] or name == "under 0.5", name
    assert (PITCH_BEFORE_AFTER["under 0.5"][0]["median_abs"], PITCH_BEFORE_AFTER["under 0.5"][1]["median_abs"]) == (0.092, 0.099)
    for name in ("0.75 to 1.0", "1.0 and over"):
        before, after = PITCH_BEFORE_AFTER[name]
        assert abs(after["median"]) < abs(before["median"]) and after["p10"] > before["p10"], name
    assert PITCH_BEFORE_AFTER[NO_PITCH][0] == PITCH_BEFORE_AFTER[NO_PITCH][1]
    above = [r for r in rep["records"] if r["pitch_ratio"] is not None and r["pitch_ratio"] > 1.1]  # beyond the reporting bands' last edge
    assert (len(above), round(median(r["fallback_error_diameter_only"] for r in above), 3), round(median(r["fallback_error"] for r in above), 3)) == (6, -0.574, -0.012)


def test_the_table_fits_the_cited_small_propellers_better_than_a_factor_by_pitch_ratio_alone():
    """The files the review cited, from the saved report: the 5 in GWS Direct Drive 5x4.3 (three specimens), 4x4 and 4.5x4 and the
    Micro Invent 4.3x3.5 three-blade, at pitch ratio 0.81 to 1.0. A factor by pitch ratio alone, fitted here on the same files by
    the same method (one row), is 0.63 to 0.87 at them and puts their hover power 27 % to 56 % high; the table's 3 in row holds
    the figure of merit to pitch ratio 0.8, the factor at these files is 0.90 to 1.11, and every one of them sits closer to its
    measurement than with the one row. Against the fallback by diameter alone, the policy before PHY-011, only the 4.3x3.5 comes
    closer (+22.0 % to +10.3 %). The others move a little further, all to the pessimistic side, more power than measured: 4x4
    from -3.9 % to +6.8 %, 4.5x4 from +13.9 % to +15.5 %, and 5x4.3 from +23.8 % and +26.0 % to +27.8 % and +30.1 %, beyond the
    fallback uncertainty of 20 %, while its second specimen goes from +2.1 % to +5.4 %: the three specimens of one propeller
    measure FM 0.49 to 0.60, so one fallback figure of merit sits +5 % to +30 % from them."""
    rep = _saved()
    recs = {r["file"].rsplit("/", 1)[1]: r for r in rep["records"]}
    cited = {n: (recs[n]["fm_measured"], recs[n]["fm_policy"], recs[n]["fallback_error"], recs[n]["fallback_error_diameter_only"]) for n in CITED}
    assert cited == CITED
    assert [n for n, (_, _, now, before) in CITED.items() if abs(now) < abs(before)] == ["mit_4.3x3.5_static_0575rd.txt"]  # the one the table brings closer than the diameter table
    assert all(now > 0 for _, _, now, _ in CITED.values())  # with the factor every cited file is predicted pessimistic
    spec = {n: c for n, c in CITED.items() if n.startswith("gwsdd_5x4.3_")}
    unc = Policy().fallback_uncertainty
    assert sorted(n for n, (_, _, now, _) in spec.items() if now > unc) == ["gwsdd_5x4.3_spec3_static_0428rd.txt", "gwsdd_5x4.3_static_0493rd.txt"]
    assert (min(c[0] for c in spec.values()), max(c[0] for c in spec.values())) == (0.49, 0.6049) and len({c[1] for c in spec.values()}) == 1
    grid, values = _lsq(_files(rep), [7.0])  # one row: a factor by pitch ratio alone
    one_row = {}
    for n, r in ((n, recs[n]) for n in CITED):
        k_one = float(_factor({"d": np.array([r["diameter_in"]]), "x": np.array([r["pitch_ratio"]])}, grid, values)[0])
        one_row[n] = (round(k_one, 3), round(r["fm_measured"] / (r["fm_by_diameter"] * k_one) - 1.0, 3))
        assert abs(r["fallback_error"]) < abs(one_row[n][1]) and 0.90 <= r["pitch_factor"] <= 1.11, n
    assert one_row == {"gwsdd_5x4.3_static_0493rd.txt": (0.806, 0.535), "gwsdd_5x4.3_spec3_static_0428rd.txt": (0.806, 0.563),
                       "gwsdd_5x4.3_spec2_static_0420rd.txt": (0.806, 0.266), "gwsdd_4x4_static_0437rd.txt": (0.628, 0.531),
                       "gwsdd_4.5x4_static_0332rd.txt": (0.77, 0.48), "mit_4.3x3.5_static_0575rd.txt": (0.865, 0.41)}


def test_the_6_to_8_in_residual_is_the_apc_family_at_every_diameter():
    """The 6 to 8 in class is six files, five of them APC (Sport and Carbon Fiber) and one Master Airscrew, and it is the one class
    whose median stays near the fallback uncertainty (-18.5 %; -23.7 % with APC's files predicted from the other brands'). The
    saved records show why: APC Sport files at pitch ratio 0.75 and over sit below the fit at every diameter (-15.7 % at 6 to
    8 in, -10.3 % at 8 to 10 in, -17.8 % at 10 in and over), while the other brands' files at those pitch ratios sit above it
    (+13.9 % and +5.3 %). A family that loses more figure of merit at high pitch than the others, which a table by diameter and
    pitch ratio cannot tell apart. The six files sit on the 7 in row, which holds up to 21 in; a 10 in row, which would leave the
    7 in row to the propellers under 10 in, predicts the left-out brands worse (0.02945 against 0.02744)."""
    recs = _saved()["records"]
    six = [r for r in recs if r["class"] == "6 to 8 in"]
    assert sorted((r["brand"], r["series"]) for r in six) == [("APC", "Carbon Fiber")] * 3 + [("APC", "Sport")] * 2 + [("Master Airscrew", "G/F")]
    assert round(median(r["fallback_error"] for r in six), 3) == -0.185

    def med(keep) -> tuple[int, float]:
        xs = [r["fallback_error"] for r in recs if r["pitch_ratio"] is not None and r["pitch_ratio"] >= 0.75 and keep(r)]
        return len(xs), round(median(xs), 3)

    sport = {c: med(lambda r, c=c: r["class"] == c and (r["brand"], r["series"]) == ("APC", "Sport")) for c in ("6 to 8 in", "8 to 10 in", "10 in and over")}
    others = {c: med(lambda r, c=c: r["class"] == c and r["brand"] != "APC") for c in ("8 to 10 in", "10 in and over")}
    assert sport == {"6 to 8 in": (2, -0.157), "8 to 10 in": (9, -0.103), "10 in and over": (5, -0.178)}
    assert others == {"8 to 10 in": (16, 0.139), "10 in and over": (18, 0.053)}
    assert all(m < -0.1 for _, m in sport.values()) and all(m > 0 for _, m in others.values())
    scores = {tuple(s["rows"]): s["out_of_sample_msle"] for s in _saved()["pitch_factor_fit"]["selection"]}
    assert (scores[(3.0, 7.0)], scores[(3.0, 7.0, 10.0)]) == (0.02744, 0.02945)


# --------------------------------------------------------------------------- on saved files of two sizes

@pytest.fixture(scope="module")
def families() -> dict[str, dict]:
    records, excluded = static_records(FIX)
    assert excluded == []
    rep = static_residual_report([StaticMeasurement.from_record(r) for r in records], Policy())
    return {f["file"].rsplit("/", 1)[1].split("_static_")[0]: f for f in rep["files"]}


def test_measured_fm_falls_with_pitch_and_the_size_decides_how_much(families):
    """Eight real propellers: at 10 in (APC Sport, Aero-naut Carbon Electric) the measured figure of merit falls as the pitch rises
    to 0.51 and 0.44 of the diameter table at pitch ratio 1.0 and 1.2, while at 4 in (GWS Direct Drive) it is 1.29 and still 0.96
    at pitch ratio 1.0: what a factor by pitch ratio alone cannot follow. The table does: 0.54 at 10 in and 0.90 at 4 in at pitch
    ratio 1.0. The high-pitch 10 in files' optimistic errors close (APC 10x8 -31.6 % to -18.6 %, 10x10 -48.9 % to -5.4 %, Aero-naut
    10x12 -55.6 % to +3.3 %); both 10x4 keep theirs (the factor is 1 there). The same numbers are the whole-archive report's."""
    f = families
    ten, four = ("apcsp_10x4", "apcsp_10x8", "apcsp_10x10", "ancf_10x4", "ancf_10x8", "ancf_10x12"), ("gwsdd_4x2.5", "gwsdd_4x4")
    assert [f[n]["pitch_ratio"] for n in (*ten, *four)] == [0.4, 0.8, 1.0, 0.4, 0.8, 1.2, 0.625, 1.0]
    assert [round(f[n]["fm_measured"] / f[n]["fm_by_diameter"], 3) for n in (*ten, *four)] == [1.001, 0.684, 0.511, 1.201, 0.935, 0.444, 1.288, 0.961]
    assert [f[n]["pitch_factor"] for n in (*ten, *four)] == [1.0, 0.84, 0.54, 1.0, 0.84, 0.43, 1.2097, 0.9]
    assert [f[n]["fallback_error_diameter_only"] for n in (*ten, *four)] == [0.0007, -0.3163, -0.489, 0.2008, -0.0646, -0.5558, 0.2875, -0.0387]
    assert [f[n]["fallback_error"] for n in (*ten, *four)] == [0.0007, -0.186, -0.0537, 0.2008, 0.1135, 0.0331, 0.0643, 0.0681]
    for n in ("apcsp_10x8", "apcsp_10x10", "ancf_10x12"):
        assert f[n]["fallback_error"] > f[n]["fallback_error_diameter_only"] and abs(f[n]["fallback_error"]) < abs(f[n]["fallback_error_diameter_only"]), n
    saved = {r["file"]: r for r in _saved()["records"]}
    for row in f.values():
        s = saved[row["file"]]
        assert all(s[k] == row[k] for k in ("fm_measured", "fm_by_diameter", "pitch_ratio", "pitch_factor", "fm_policy", "fallback_error", "fallback_error_diameter_only",
                                            "fallback_points_median", "fallback_points_median_diameter_only")), row["file"]


def test_fit_pitch_factor_on_few_files_and_brands():
    """The fit on the eight saved files (three brands): every set of the 5, 7 and 10 in nodes cross-validated, one row taken (a
    second does not predict the left-out brand better), its nodes where two brands reach; the policy's current factor plays no
    part. Files of one brand leave nothing to cross-validate: no table, and the reason says so; files that state no pitch take
    no part."""
    ms = [StaticMeasurement.from_record(r) for r in static_records(FIX)[0]]
    fit = fit_pitch_factor(ms, Policy())
    assert (fit["files"], fit["brands"], fit["candidates"], fit["rows"]) == (8, 3, [5.0, 7.0, 10.0], [5.0]) and fit["reason"] is None
    assert fit["table"] == [[5.0, 0.4, 1.0], [5.0, 0.8, 0.87], [5.0, 1.0, 0.6]] and len(fit["selection"]) == 7
    assert [(n["pitch_ratio"], n["brands"]) for n in fit["nodes"]] == [(0.4, 3), (0.8, 3), (1.0, 3)]  # 0.6 and 1.2: one brand each, dropped
    assert fit_pitch_factor(ms, _flat(Policy())) == fit
    apc = [m for m in ms if m.brand == "APC"]
    alone = fit_pitch_factor(apc, Policy())
    assert alone["table"] == [] and alone["reason"] == "files of 1 brand(s) state a pitch; leaving one brand out needs at least 2"
    nopitch = fit_pitch_factor([StaticMeasurement.from_record(r) for r in static_records(UIUC)[0] if r["pitch_in"] is None], Policy())
    assert (nopitch["files"], nopitch["table"]) == (0, [])


def _capture() -> Path | None:
    """The captured archive under RAW_DIR (default catalog_data/raw, git-ignored), when this machine holds it."""
    z = Path(os.environ.get("RAW_DIR") or REPO / "catalog_data" / "raw") / "m-selig.ae.illinois.edu" / f"{ARCHIVE_SHA256}.zip"
    return z if z.is_file() else None


def test_fixture_readme_names_every_file_and_the_excerpt_lines():
    """The README under fixtures/fm_pitch names the capture (sha256), every data file and page excerpt the folder holds, and the
    page lines each excerpt keeps, which are as many as the excerpt's lines."""
    readme = (FIX / "README.md").read_text()
    assert f"sha256 `{ARCHIVE_SHA256}`" in readme
    for f in sorted(FIX.glob("volume-*/**/*.*")):
        assert f"`{f.relative_to(FIX).as_posix()}`" in readme, f
    for vol, lines in EXCERPT_LINES.items():
        assert ", ".join(str(n) for n in lines[:-1]) + f" and {lines[-1]}" in readme, vol
        assert len((FIX / f"volume-{vol}" / f"propDB-volume-{vol}.html").read_bytes().splitlines()) == len(lines), vol


@pytest.mark.skipif(_capture() is None, reason="the capture of UIUC-propDB.zip is not under RAW_DIR on this machine (catalog_data/raw is git-ignored; KRC machines hold it)")
def test_fixtures_are_the_capture():
    """Where the capture is at hand: the zip is the one the README names, every saved data file is its member byte for byte, and
    every page excerpt is exactly the page's lines the README lists, in page order."""
    z = _capture()
    assert z is not None and hashlib.sha256(z.read_bytes()).hexdigest() == ARCHIVE_SHA256
    with zipfile.ZipFile(z) as zf:
        for f in sorted(FIX.glob("volume-*/data/*.txt")):
            assert zf.read(f"UIUC-propDB/{f.relative_to(FIX).as_posix()}") == f.read_bytes(), f.name
        for vol, lines in EXCERPT_LINES.items():
            page = zf.read(f"UIUC-propDB/volume-{vol}/propDB-volume-{vol}.html").splitlines(keepends=True)
            assert (FIX / f"volume-{vol}" / f"propDB-volume-{vol}.html").read_bytes().splitlines(keepends=True) == [page[n - 1] for n in lines], vol


# --------------------------------------------------------------------------- the engine

def test_the_engine_passes_the_pitch_and_says_so(cat):
    """assembly: a propeller without coefficients that no thrust table matches (the 5.1 x 4.6 propeller as two blades, the
    motor's tables being three-bladed) gets fallback_fm at its diameter and pitch, the rotor's notes name how, the hover power
    scales with the inverse of the figure of merit, and a policy with another pitch factor is not served from the rotor cache."""
    pol = Policy()
    motor = cat.components["RF-MOT-S2306"]
    base = cat.components["RF-PRP-S5146"]
    high = base.model_copy(update={"ct0": None, "cp0": None, "blades": 2})
    low = base.model_copy(update={"ct0": None, "cp0": None, "blades": 2, "pitch_in": 2.5})
    ru_hi, _, notes = build_rotor_unit(cat, motor, high, 22.2, pol, 1.225)
    ru_lo, _, _ = build_rotor_unit(cat, motor, low, 22.2, pol, 1.225)
    assert ru_hi.table is None and ru_hi.prop.ct0 is None and ru_hi.prop.cp0 is None and notes == []
    assert ru_hi.prop.fm_fallback == pytest.approx(fallback_fm(pol, 5.1, 4.6).value) and ru_lo.prop.fm_fallback == pytest.approx(fallback_fm(pol, 5.1, 2.5).value)
    assert ru_hi.prop.fm_fallback < fm_for(pol, 5.1) < ru_lo.prop.fm_fallback  # pitch ratio 0.90 below the diameter table, 0.49 above it at 5.1 in
    st = ru_hi.state_for_thrust(3.0, 1.225, 22.2)
    assert st.mode == "fallback" and any(n == f"no cp0: momentum theory with figure of merit {ru_hi.prop.fm_fallback:.2f} (0.48 at 5.1 in x 0.90 at pitch ratio 0.90; "
                                                 "policy figure_of_merit_by_diameter and figure_of_merit_pitch_factor)" for n in st.notes), st.notes
    assert ru_hi.prop.shaft_power(3.0, 1.225) / ru_lo.prop.shaft_power(3.0, 1.225) == pytest.approx(ru_lo.prop.fm_fallback / ru_hi.prop.fm_fallback)
    flat, _, _ = build_rotor_unit(cat, motor, high, 22.2, _flat(pol), 1.225)
    assert flat.prop.fm_fallback == pytest.approx(fm_for(pol, 5.1)) and flat is not ru_hi


def test_a_propeller_without_a_pitch_keeps_the_diameter_value_and_says_so():
    """The Crazyflie cfnq_45t1: the volume page states its diameter (1.85 in) and no pitch. Its fallback is the diameter table
    alone in the residual report, and a rotor with its measured ct0 but no cp0 names that in its notes."""
    rec = next(r for r in static_records(UIUC)[0] if r["file"].endswith("cfnq_45t1_static_1320rd.txt"))
    assert rec["pitch_in"] is None and rec["diameter_in"] == 1.85
    m = StaticMeasurement.from_record(rec)
    row = static_residual_report([m], Policy())["files"][0]
    assert (row["pitch_class"], row["pitch_factor"], row["pitch_ratio"]) == (NO_PITCH, None, None) and row["fm_policy"] == row["fm_by_diameter"] == 0.42
    assert row["fallback_error"] == row["fallback_error_diameter_only"]
    pol = Policy()
    fm = fallback_fm(pol, rec["diameter_in"], rec["pitch_in"])
    pm = PropModel(rec["diameter_in"], math.nan, ct0=rec["ct0"], fm_fallback=fm.value, fm_fallback_from=fm.note)  # the pitch is not read: ct0 gives the rpm
    mm = MotorModel(kv=1000.0, electrical_efficiency_fallback=pol.electrical_efficiency_fallback)  # KV is irrelevant on the fallback-efficiency path
    st = RotorUnit(mm, pm).state_for_thrust(0.1, 1.225, 3.7)
    assert "no cp0: momentum theory with figure of merit 0.42 (at 1.85 in by diameter alone: the propeller states no pitch; policy figure_of_merit_by_diameter)" in st.notes
    assert st.rpm is not None and math.isfinite(st.rpm)
    # the fallback efficiency is motor and ESC together (its policy meaning): no ESC term on top of it (PHY-012, MotorModel)
    assert st.pack_w == pytest.approx(pm.ideal_power(0.1, 1.225) / 0.42 / pol.electrical_efficiency_fallback)


def _manufacturer_tables() -> list[tuple[str, dict]]:
    kde, _ = parse_kde_performance((INGEST / "kde_6213xf_108_performance.txt").read_text())
    _, _, tm = parse_component_page((INGEST / "tmotor_u8ii_pro_tables.html").read_text(), "motor", "T-Motor", "U8II Pro KV100")
    return [(f"KDE6213XF-108 {t['prop_name']} {t['voltage_v']:g} V", t) for t in kde] + [
        (f"T-Motor U8II Pro {t['prop_diameter_in']:g}x{t['prop_pitch_in']:g} {t['voltage_v']:g} V", t) for t in tm]


def test_phy002_anchor_is_unchanged():
    """The 18 manufacturer tables of PHY-002 (24.5 to 30.5 in; the U8II Pro page read as one table per throttle sweep) all state a pitch, at pitch ratios 0.318 to 0.331: above the 7 in
    row, below its 0.4 node, where the factor is exactly 1, so the fallback against them is the same with and without the
    factor, inside the PHY-002 bound. The residuals compare the model's pack power with the tables' watts at the ESC input (PHY-004):
    +6.3 % at the median. The fallback efficiency is motor and ESC together, so since PHY-012 removed the unsourced 0.97 ESC efficiency
    the fallback adds no ESC term of its own; with it the median read +9.6 %, (1 + r) / 0.97 - 1 of +6.3 %."""
    tables = _manufacturer_tables()
    assert len(tables) == 18
    prs = [t["prop_pitch_in"] / t["prop_diameter_in"] for _, t in tables]
    assert min(prs) > 0.318 and max(prs) < 0.331 and all(fallback_fm(Policy(), t["prop_diameter_in"], t["prop_pitch_in"]).pitch_factor == 1.0 for _, t in tables)
    now, before = residual_report(tables, Policy()), residual_report(tables, _flat(Policy()))
    assert now["overall"] == before["overall"] == {"n": 102, "median": 0.063, "median_abs": 0.064, "p10": -0.003, "p90": 0.132}
    assert now["tables"] == before["tables"] and now["pitch_factor"] == TABLE
    assert abs(now["overall"]["median"]) < 0.15 and now["overall"]["median_abs"] < 0.25  # tests/test_physics_validation.py's bound


# --------------------------------------------------------------------------- the miniquadtestbench join (SCR-038)
MQTB = REPO / "tests_scrape" / "fixtures" / "miniquadtestbench.com"
MQTB_PAGES = (287, 95, 32, 102)  # the four saved full results pages, in tests_scrape/test_mqtb.py's order


def _bench_cases() -> list[tuple[str, dict, float | None]]:
    return [c for uid in MQTB_PAGES for c in validation_cases((MQTB / f"motorinfo_uid{uid}_excerpt.html").read_text())]


def _tip_speed(rpm: float, diameter_in: float) -> float:
    """Blade tip speed in m/s at this RPM and diameter in inches."""
    return math.pi * diameter_in * 0.0254 * rpm / 60.0


def test_the_bench_tables_take_each_propellers_pitch_and_lean_further_to_the_pessimistic_side():
    """The 31 miniquadtestbench tables (motor and propeller on the bench, electrical power at 40 % throttle and above, 4 to 6 in) state
    each propeller's pitch in its name, so `residual_report` reads their fallback through `fallback_fm` with the pitch factor: each
    table names the figure of merit it used and the factor in it, and at every point the fallback's power is the power by the
    diameter table alone over the factor (pack power is shaft power over two constant efficiencies, shaft power the ideal power
    over the figure of merit). Their pitch ratios run 0.667 to 1.125 (median 0.9) and the factor 0.779 to 1.069 (median 0.915): it
    lowers most tables' figure of merit, and the fallback, pessimistic on the bench by the diameter table alone already, asks for
    more power. By the diameter table alone the report gives SCR-038's tables at the pack (the model's pack power against the bench's
    watts at the ESC input, PHY-004); with the factor the fallback's median moves at 4 to 6 in from +26.1 % to +32.6 %, at 6 to 8 in
    from +21.9 % to +23.5 %, for the bench alone from +25.0 % to +30.4 % and over all 49 tables from +10.3 % to +11.6 %, and every
    bench table's median stays above zero (+1.9 % to +82.0 %); 10 in and over (PHY-002, factor 1) and the coefficient path, which does
    not read the fallback, are as they were. The fallback efficiency is motor and ESC together, so since PHY-012 removed the unsourced
    0.97 ESC efficiency the fallback adds no ESC term of its own; with it each figure read (1 + r) / 0.97 - 1 of these (+30.0 % to
    +36.7 %, +25.7 % to +27.3 %, +28.9 % to +34.4 %, +13.7 % to +15.0 %, +5.0 % to +87.7 %)."""
    pol = Policy()
    flat = _flat(pol)
    cases = _bench_cases()
    assert len(cases) == 31 and all(t["prop_pitch_in"] for _, t, _ in cases)
    prs = [t["prop_pitch_in"] / t["prop_diameter_in"] for _, t, _ in cases]
    ks = [fallback_fm(pol, t["prop_diameter_in"], t["prop_pitch_in"]).pitch_factor or math.nan for _, t, _ in cases]
    assert (round(min(prs), 3), round(max(prs), 3), round(median(prs), 3)) == (0.667, 1.125, 0.9)
    assert (round(min(ks), 3), round(max(ks), 3), round(median(ks), 3)) == (0.779, 1.069, 0.915)
    tables = _manufacturer_tables() + cases
    now, before = residual_report(tables, pol), residual_report(tables, flat)
    for label, t, rho in cases:
        fm = fallback_fm(pol, t["prop_diameter_in"], t["prop_pitch_in"])
        assert fm.pitch_factor is not None
        assert (now["tables"][label]["fm_fallback"], now["tables"][label]["pitch_factor"]) == (round(fm.value, 4), round(fm.pitch_factor, 4)), label
        assert (before["tables"][label]["fm_fallback"], before["tables"][label]["pitch_factor"]) == (round(fm.by_diameter, 4), 1.0), label
        with_factor, alone = fallback_residuals(t, pol, rho), fallback_residuals(t, flat, rho)
        assert len(with_factor) == len(alone) == now["tables"][label]["n"] > 0
        for a, b in zip(with_factor, alone, strict=True):
            assert a.published_w == b.published_w and a.predicted_w * fm.pitch_factor == pytest.approx(b.predicted_w, rel=1e-12), label
    # by the diameter table alone: SCR-038's tables, compared at the pack (PHY-004), the fallback with no ESC term of its own (PHY-012)
    assert {c: before["classes"][c]["fallback"] for c in ("4 to 6 in", "6 to 8 in", "10 in and over")} == {
        "4 to 6 in": {"n": 72, "median": 0.261, "median_abs": 0.261, "p10": 0.052, "p90": 0.429},
        "6 to 8 in": {"n": 21, "median": 0.219, "median_abs": 0.224, "p10": -0.074, "p90": 0.307},
        "10 in and over": {"n": 102, "median": 0.063, "median_abs": 0.064, "p10": -0.003, "p90": 0.132}}
    assert before["overall"] == {"n": 195, "median": 0.103, "median_abs": 0.104, "p10": 0.002, "p90": 0.365}
    assert residual_report(cases, flat)["overall"] == {"n": 93, "median": 0.25, "median_abs": 0.25, "p10": 0.042, "p90": 0.411}
    # with the factor (tests_scrape/test_mqtb.py pins the same numbers)
    assert {c: now["classes"][c]["fallback"]["median"] for c in ("4 to 6 in", "6 to 8 in", "10 in and over")} == {"4 to 6 in": 0.326, "6 to 8 in": 0.235, "10 in and over": 0.063}
    assert now["classes"]["10 in and over"] == before["classes"]["10 in and over"]
    assert (now["overall"]["median"], residual_report(cases, pol)["overall"]["median"]) == (0.116, 0.304)
    assert now["coefficient"] == before["coefficient"] and all(now["classes"][c]["coefficient"] == before["classes"][c]["coefficient"] for c in now["classes"])
    bench = [now["tables"][label]["median"] for label, _, _ in cases]
    assert (min(bench), max(bench)) == (0.019, 0.82)
    # a table that states no pitch takes the diameter table alone and says so (no factor), whatever the policy's factor
    label, t, rho = cases[0]
    unpitched = {k: v for k, v in t.items() if k != "prop_pitch_in"}
    row = residual_report([(label, unpitched, rho)], pol)["tables"][label]
    assert (row["fm_fallback"], row["pitch_factor"]) == (round(fm_for(pol, t["prop_diameter_in"]), 4), None)
    assert [r.predicted_w for r in fallback_residuals(unpitched, pol, rho)] == [r.predicted_w for r in fallback_residuals(t, flat, rho)]


def test_the_factor_was_fitted_slower_than_the_bench_runs_and_the_policy_says_so():
    """The UIUC files the factor was fitted on run slower than the bench: blade tip speeds of 8 to 148 m/s over the 248 files that
    state a pitch, 8 to 84 m/s over the 29 of 4 to 6 in and 24 to 71 m/s over the 6 of 6 to 8 in, where the bench's points at 40 %
    throttle and above run at 80 to 243 m/s (72 points, 4 to 6 in) and 91 to 215 m/s (21 points, 6 in). There the bench shows no fall
    of the figure of merit from pitch ratio 0.8 to 1.0 at 5 in, where the factor falls from 1.05 to 0.78: on each of the three motors
    that ran the Lumenier Buttercutter 5x5x3 (pitch ratio 1.0) beside two HQ 5 x 4 propellers (0.8), the 5x5x3's fallback residual by
    the diameter table alone, one figure of merit for all three, is the highest (at the pack, PHY-004: T-Motor F80 +42.0 % against
    +41.4 % and +39.3 %; Emax RS2205S +30.5 % against +23.5 % and +25.0 %; Turnigy D2826-6 +38.4 % against +36.3 % and +36.9 %; with
    the unsourced 0.97 ESC efficiency PHY-012 removed, each read (1 + r) / 0.97 - 1 of these, so the order is the same). The policy
    value's meaning states the speeds and that the fallback with the factor errs on the pessimistic side there."""
    rep = json.loads(REPORT.read_text())
    stated = [r for r in rep["records"] if r["pitch_in"] is not None]
    assert len(stated) == 248

    def uiuc(rs: list[dict]) -> tuple[int, int, int]:
        tips = [_tip_speed(row[0], r["diameter_in"]) for r in rs for row in r["rows"]]
        return len(rs), round(min(tips)), round(max(tips))

    assert uiuc(stated) == (248, 8, 148)
    assert uiuc([r for r in stated if diameter_class(r["diameter_in"]) == "4 to 6 in"]) == (29, 8, 84)
    assert uiuc([r for r in stated if diameter_class(r["diameter_in"]) == "6 to 8 in"]) == (6, 24, 71)
    cases = _bench_cases()

    def bench(cls: str) -> tuple[int, int, int]:
        tips = [_tip_speed(p["rpm"], t["prop_diameter_in"]) for _, t, _ in cases if diameter_class(t["prop_diameter_in"]) == cls
                for p in t["points"] if (p.get("throttle_pct") or 0.0) >= 40.0 and p.get("rpm")]
        return len(tips), round(min(tips)), round(max(tips))

    assert bench("4 to 6 in") == (72, 80, 243) and bench("6 to 8 in") == (21, 91, 215)
    assert (round(pitch_factor(TABLE, 5.0, 0.8), 2), round(pitch_factor(TABLE, 5.0, 1.0), 2)) == (1.05, 0.78)
    alone = residual_report(cases, _flat(Policy()))["tables"]
    motors = {"T-Motor F80 2408 2200kv 4S": ("16.09 V", ("HQ 5x4x4 | 16.07 V", "HQ 5x4x6 | 16.09 V")),
              "Emax RS2205S 2600kv": ("16.11 V", ("HQ 5x4GF | 16.12 V", "HQ 5x4x3GF | 16.09 V")),
              "Turnigy D2826-6 2200kv 3S": ("12.18 V", ("HQ 5x4x4 | 12.18 V", "HQ 5x4x6 | 12.15 V"))}
    got = {m: (alone[f"{m} | Lumenier Buttercutter 5x5x3 | {v}"]["median"], tuple(alone[f"{m} | {o}"]["median"] for o in others)) for m, (v, others) in motors.items()}
    assert got == {"T-Motor F80 2408 2200kv 4S": (0.42, (0.414, 0.393)), "Emax RS2205S 2600kv": (0.305, (0.235, 0.25)),
                   "Turnigy D2826-6 2200kv 3S": (0.384, (0.363, 0.369))}
    assert all(high > max(lows) for high, lows in got.values())
    meaning = Policy.model_fields["figure_of_merit_pitch_factor"].description or ""
    for said in ("tip speeds of 8 to 148 m/s", "4 to 6 in at 8 to 84 m/s", "run at 80 to 243 m/s", "no fall from pitch ratio 0.8 to 1.0 at 5 in",
                 "errs on the pessimistic side"):
        assert said in meaning, said


# three acceptance scenarios (tests/test_golden.py): the 3 in trainer with its near tie of two packs, a fibre build whose
# confidence moved with every reseed, and a refusal
SCENARIOS = {"3_inch_trainer": {"control_system": "radio_fpv", "prop_size_in": 3, "wind": "calm"},
             "fibre_ai_ground_3kg_10km": {"control_system": "fibre_ai_ground", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"},
             "refused_3_inch_1kg": {"control_system": "radio_fpv", "prop_size_in": 3, "payload_kg": 1, "wind": "calm"}}


def test_a_policy_value_no_build_reads_leaves_the_acceptance_results_alone(cat):
    """No acceptance build reads the factor (every synthetic propeller carries ct0 and cp0), and the Monte Carlo seed is the
    policy's monte_carlo_seed, one for every request (DECISIONS.md section 5), so the policy without the factor, the policy with an
    unread workshop value changed and the policy as saved give the same results to the last number (every field but the run
    metadata), with the same seed and different run ids and policy hashes. Before, the seed hashed the policy and any edit reseeded
    every run: the near tie of the 3 in trainer's two packs (850 and 1,500 mAh, the same motor and propeller) flipped with no
    physics change."""
    pol = Policy()
    variants = [pol, _flat(pol), pol.model_copy(update={"workshop_iron_w_small": pol.workshop_iron_w_small + 5.0})]
    assert len({p.hash() for p in variants}) == 3
    for name, ask in SCENARIOS.items():
        results = [Engine(cat, p).build(RequirementSet(**ask)) for p in variants]
        dumps = [r.model_dump(mode="json", exclude={"run"}) for r in results]
        assert all(d == dumps[0] for d in dumps), name
        assert all(r.run is not None for r in results)
        assert len({r.run.seed for r in results}) == 1 and len({r.run.run_id for r in results}) == 3 and len({r.run.policy_hash for r in results}) == 3, name
    req, windy = RequirementSet(**SCENARIOS["3_inch_trainer"]), RequirementSet(**{**SCENARIOS["3_inch_trainer"], "wind": "moderate"})
    assert Engine(cat, pol).run_meta(windy, pol).seed == Engine(cat, pol).run_meta(req, pol).seed == pol.monte_carlo_seed  # one seed for every request


# The saved whole-archive report, (diameter table alone, with the factor) per class: computed once by the sweep and kept as the
# expected result. The first of each pair is the policy versions 1 to 6 fallback, the numbers PHY-010 reported.
PITCH_BEFORE_AFTER = {
    "under 0.5": ({"n": 45, "median": 0.001, "median_abs": 0.092, "p10": -0.132, "p90": 0.144}, {"n": 45, "median": -0.009, "median_abs": 0.099, "p10": -0.136, "p90": 0.137}),
    "0.5 to 0.75": ({"n": 119, "median": 0.035, "median_abs": 0.116, "p10": -0.17, "p90": 0.193}, {"n": 119, "median": 0.043, "median_abs": 0.098, "p10": -0.165, "p90": 0.152}),
    "0.75 to 1.0": ({"n": 69, "median": -0.128, "median_abs": 0.175, "p10": -0.394, "p90": 0.102}, {"n": 69, "median": 0.03, "median_abs": 0.159, "p10": -0.205, "p90": 0.232}),
    "1.0 and over": ({"n": 15, "median": -0.509, "median_abs": 0.509, "p10": -0.594, "p90": -0.155}, {"n": 15, "median": -0.045, "median_abs": 0.091, "p10": -0.101, "p90": 0.186}),
    "no pitch stated": ({"n": 14, "median": -0.028, "median_abs": 0.107, "p10": -0.278, "p90": 0.222}, {"n": 14, "median": -0.028, "median_abs": 0.107, "p10": -0.278, "p90": 0.222}),
}
DIAMETER_BEFORE_AFTER = {
    "under 4 in": ({"n": 16, "median": 0.139, "median_abs": 0.139, "p10": -0.067, "p90": 0.337}, {"n": 16, "median": 0.061, "median_abs": 0.102, "p10": -0.093, "p90": 0.249}),
    "4 to 6 in": ({"n": 33, "median": 0.021, "median_abs": 0.134, "p10": -0.206, "p90": 0.256}, {"n": 33, "median": -0.017, "median_abs": 0.107, "p10": -0.219, "p90": 0.15}),
    "6 to 8 in": ({"n": 6, "median": -0.384, "median_abs": 0.384, "p10": -0.517, "p90": -0.241}, {"n": 6, "median": -0.185, "median_abs": 0.206, "p10": -0.24, "p90": 0.175}),
    "8 to 10 in": ({"n": 80, "median": -0.061, "median_abs": 0.103, "p10": -0.39, "p90": 0.092}, {"n": 80, "median": -0.009, "median_abs": 0.098, "p10": -0.176, "p90": 0.142}),
    "10 in and over": ({"n": 127, "median": 0.01, "median_abs": 0.125, "p10": -0.303, "p90": 0.167}, {"n": 127, "median": 0.059, "median_abs": 0.121, "p10": -0.151, "p90": 0.17}),
}
OVERALL_BEFORE_AFTER = ({"n": 262, "median": -0.016, "median_abs": 0.127, "p10": -0.335, "p90": 0.174}, {"n": 262, "median": 0.023, "median_abs": 0.114, "p10": -0.179, "p90": 0.167})
OVERALL_POINTS_BEFORE_AFTER = ({"n": 4145, "median": -0.034, "median_abs": 0.134, "p10": -0.376, "p90": 0.179},
                               {"n": 4145, "median": 0.003, "median_abs": 0.12, "p10": -0.241, "p90": 0.191})
# The chosen rows' out-of-sample errors (each brand's files predicted from the other brands'), and each node: (fitted value,
# weight its files give it, its brand count, [lowest, highest] factor there over the leave-one-brand-out fits).
OUT_OF_SAMPLE = {
    "overall": {"n": 248, "median": 0.027, "median_abs": 0.126, "p10": -0.223, "p90": 0.192},
    "classes": {"under 4 in": {"n": 10, "median": 0.03, "median_abs": 0.11, "p10": -0.145, "p90": 0.394},
                "4 to 6 in": {"n": 29, "median": 0.025, "median_abs": 0.138, "p10": -0.233, "p90": 0.297},
                "6 to 8 in": {"n": 6, "median": -0.237, "median_abs": 0.249, "p10": -0.298, "p90": 0.03},
                "8 to 10 in": {"n": 76, "median": -0.014, "median_abs": 0.098, "p10": -0.238, "p90": 0.158},
                "10 in and over": {"n": 127, "median": 0.062, "median_abs": 0.124, "p10": -0.174, "p90": 0.192}},
    "pitch_classes": {"under 0.5": {"n": 45, "median": -0.016, "median_abs": 0.102, "p10": -0.144, "p90": 0.142},
                      "0.5 to 0.75": {"n": 119, "median": 0.049, "median_abs": 0.116, "p10": -0.177, "p90": 0.17},
                      "0.75 to 1.0": {"n": 69, "median": 0.008, "median_abs": 0.185, "p10": -0.248, "p90": 0.251},
                      "1.0 and over": {"n": 15, "median": -0.076, "median_abs": 0.134, "p10": -0.235, "p90": 0.325}}}
NODES = {(3.0, 0.4): (1.025, 7.3, 7, [0.972, 1.072]), (3.0, 0.6): (1.2803, 5.9, 8, [1.172, 1.334]), (3.0, 0.8): (1.2573, 8.3, 8, [1.194, 1.328]),
         (3.0, 1.0): (1.0224, 4.0, 5, [0.755, 1.085]), (7.0, 0.4): (1.0, 48.5, 11, [1.0, 1.0]), (7.0, 0.6): (1.0326, 84.1, 14, [1.003, 1.063]),
         (7.0, 0.8): (0.8408, 65.7, 14, [0.813, 0.93]), (7.0, 1.0): (0.5424, 18.6, 9, [0.513, 0.549]), (7.0, 1.2): (0.4315, 5.6, 2, [0.43, 0.531])}
# The review's cited files: (measured FM, the fallback FM with the factor, its error, the error by diameter alone: the fallback of
# policy versions 1 to 6, before PHY-011).
CITED = {"gwsdd_5x4.3_static_0493rd.txt": (0.5942, 0.4651, 0.2776, 0.238), "gwsdd_5x4.3_spec3_static_0428rd.txt": (0.6049, 0.4651, 0.3005, 0.2602),
         "gwsdd_5x4.3_spec2_static_0420rd.txt": (0.49, 0.4651, 0.0536, 0.0209), "gwsdd_4x4_static_0437rd.txt": (0.4326, 0.405, 0.0681, -0.0387),
         "gwsdd_4.5x4_static_0332rd.txt": (0.5296, 0.4584, 0.1553, 0.1389), "mit_4.3x3.5_static_0575rd.txt": (0.5597, 0.5074, 0.1032, 0.2195)}
