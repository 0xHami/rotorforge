"""PHY-010, PHY-011: the UIUC small-propeller sweep. The engine's propeller model against every static file of the UIUC Propeller
Database, and the fit of the fallback figure of merit's factor by diameter and pitch ratio.

    python scripts/uiuc_sweep.py                                   # the newest capture of the archive under RAW_DIR
    python scripts/uiuc_sweep.py --root DIR --out FILE --date YYYY-MM-DD

Reads the archive the acquisition layer captured (`https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip`, saved verbatim
under `RAW_DIR/m-selig.ae.illinois.edu/<sha256>.zip`, the newest 200 row of that host's `index.jsonl`) as extracted under
`RAW_DIR/m-selig.ae.illinois.edu/propDB/UIUC-propDB`. Before reading, the captured zip is hashed: its sha256 and size must be
the ones the capture row records, and the report states the values taken during the run. Then every static data file and
volume page in the extracted folder is compared byte for byte with its member in the zip. A difference at either step stops
the run. Then the engine's `uiuc_dat.static_records` (size from the name and the volume page, blade count where stated, ct0 /
cp0 as the median over the points), `prop_validation.static_residual_report` with the saved policy
(`catalog_data/policy/default.json`: the fallback with its pitch factor, the fallback by diameter alone and the coefficient path
against every published point, by diameter class and by pitch-ratio class), `prop_validation.fit_pitch_factor` (the policy's
`figure_of_merit_pitch_factor` fitted on the same files, with its leave-one-brand-out check) and `uiuc_dat.catalogue_readiness`
(the records against the propeller's required fields and the sourced gate).
Writes `catalog_data/reports/validation_uiuc_<date>.json`. Every record keeps its published points (rows: RPM, CT, CP, the
numbers its file prints), so every number of the report can be computed again from the report alone
(`tests/test_uiuc_sweep.py` does). Nothing here opens the network. This is a command line, so it prints.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rotorforge_engine import Policy
from rotorforge_engine.catalog.ingest.uiuc_dat import ARCHIVE_URL, catalogue_readiness, citation, static_records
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

HOST = "m-selig.ae.illinois.edu"
MEMBER_ROOT = "UIUC-propDB"
POLICY = ROOT / "catalog_data" / "policy" / "default.json"  # the policy in force: its version names the tables the residuals were computed with
RECORD_KEYS = ("file", "page", "volume", "brand", "series", "size_line", "prop", "key", "run", "diameter_in", "pitch_in", "size_from", "blades", "blades_from",
               "ct0", "cp0", "ct_spread", "cp_spread", "rpm_range", "rows")
RESULT_KEYS = ("class", "pitch_ratio", "pitch_class", "points", "points_skipped", "fm_measured", "fm_policy", "fm_by_diameter", "pitch_factor", "fallback_error",
               "fallback_error_diameter_only", "fallback_points_median", "fallback_points_median_diameter_only", "coefficient_points_median",
               "coefficient_points_min", "coefficient_points_max")


def newest_capture(raw_dir: Path) -> dict:
    """The newest 200 capture of the archive URL in the host's capture index."""
    idx = raw_dir / HOST / "index.jsonl"
    rows = [json.loads(line) for line in idx.read_text().splitlines() if line.strip()] if idx.is_file() else []
    hits = [r for r in rows if r.get("url") == ARCHIVE_URL and r.get("status") == 200]
    if not hits:
        raise SystemExit(f"no capture of {ARCHIVE_URL} in {idx}: fetch it through the acquisition layer first")
    return max(hits, key=lambda r: r["fetched_at"])


def capture_file(raw_dir: Path, cap: dict) -> Path:
    """The file a capture row names, in this RAW_DIR's host folder (the capture store saves `<host>/<sha256>.<ext>`), so a row
    written under another RAW_DIR or on another machine still finds its file here."""
    return raw_dir / HOST / Path(cap["path"]).name


def hash_capture(path: Path, cap: dict) -> tuple[str, int]:
    """The sha256 and size of the captured file, taken now from its bytes. The capture store recorded both in the row when it
    saved the response. If the file's sha256, or its size where the row records one, differs from the row, the file changed
    after the fetch and the run stops; so does a row whose file is not there. Returns the values taken, which the report states."""
    if not path.is_file():
        raise SystemExit(f"{path} is not in this RAW_DIR, though its capture row names it: fetch the archive again through the acquisition layer")
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
            size += len(chunk)
    sha = h.hexdigest()
    if sha != cap.get("sha256") or cap.get("size") not in (None, size):
        raise SystemExit(f"{path} is {size} bytes with sha256 {sha}, but its capture row records {cap.get('size')} bytes and sha256 {cap.get('sha256')}: "
                         "the file changed after the fetch; fetch the archive again through the acquisition layer")
    return sha, size


def verify_against_zip(zip_path: Path, root: Path) -> int:
    """Every static data file and volume page under root equals its member of the captured zip; returns how many were compared."""
    checked = 0
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
        for f in sorted([*root.glob("volume-*/data/*_static_*.txt"), *root.glob("volume-*/propDB-volume-*.html")]):
            member = f"{MEMBER_ROOT}/{f.relative_to(root).as_posix()}"
            if member not in names or z.read(member) != f.read_bytes():
                raise SystemExit(f"{f} is not the archive's {member}: re-extract the captured zip")
            checked += 1
    return checked


def _round7(x: float | None) -> float | None:
    return None if x is None else round(x, 7)


def build_report(root: Path, cap: dict, sha256: str, size: int, run_date: dt.date, verified: int, policy_path: Path = POLICY) -> dict:
    """The report of the extracted archive under root. It holds the capture the archive came from: cap is a row of the host's
    capture index; sha256 and size are what `hash_capture` took from the file during the run; verified is the number of members
    `verify_against_zip` compared. It also holds the method, the policy values used (the saved policy at policy_path), the
    summary blocks of `static_residual_report`, `fit_pitch_factor` and `catalogue_readiness`, every record with its published
    points and per-file results, and every exclusion with its reason. Assumes the zip was hashed and root verified against it
    first; reads files only."""
    retrieved = dt.date.fromisoformat(cap["fetched_at"][:10])
    pol = Policy.load(policy_path)
    records, excluded = static_records(root)
    measurements = [StaticMeasurement.from_record(r) for r in records]
    rep = static_residual_report(measurements, pol)
    by_file = {f["file"]: f for f in rep["files"]}
    rows = []
    for r in records:
        row = {k: r[k] for k in RECORD_KEYS}
        row.update(ct0=_round7(r["ct0"]), cp0=_round7(r["cp0"]), ct_spread=round(r["ct_spread"], 4), cp_spread=round(r["cp_spread"], 4))
        f = by_file[r["file"]]
        row.update({k: f[k] for k in RESULT_KEYS})
        rows.append(row)
    headers = cap.get("headers", {})
    return {
        "item": "PHY-010, PHY-011",
        "run_at": run_date.isoformat(),
        "source": {"url": ARCHIVE_URL, "sha256": sha256, "bytes": size, "last_modified": headers.get("last-modified"), "retrieved": retrieved.isoformat(),
                   "fetched_at": cap["fetched_at"], "capture": f"catalog_data/raw/{HOST}/{Path(cap['path']).name}", "extracted": f"catalog_data/raw/{HOST}/propDB/{MEMBER_ROOT}",
                   "verified_members": verified, "publisher": "UIUC Applied Aerodynamics Group", "publisher_class": "professional_database",
                   "citation": citation(retrieved), "terms": "silent: the index page carries a copyright line and a citation request, no terms of use (register row read 2026-10-10); "
                   "the archive's README.txt and its copy of the index page name no licence", "licence": "unknown"},
        "method": {
            "records": "every *_static_*.txt file of volumes 1 to 4 (uiuc_dat.static_records): diameter and pitch where the volume page's size line above the file's link "
                       "confirms the name (size_from), blade count where a name, a page line or a volume introduction states it (blades_from), ct0 and cp0 the median "
                       "over the file's published points (rows: RPM, CT, CP, the numbers the file prints), all read from the archive member named in file and page",
            "fallback_error": "PropModel without coefficients (momentum theory with the engine's fallback figure of merit fm_policy: the policy's diameter table at the "
                              "diameter times its pitch factor at the diameter and the file's pitch ratio, the diameter table alone when the file states no pitch) over "
                              "PropModel with the file's ct0 and cp0, minus one: FM_measured / FM_policy - 1, the same at any thrust",
            "fallback_error_diameter_only": "the same with the diameter table alone (fm_by_diameter), the fallback before PHY-011: FM_measured / FM_by_diameter - 1",
            "fallback_points": "at every published point: the fallback's shaft power for the point's measured thrust over the point's measured shaft power, minus one "
                               "(fallback_points_diameter_only: with the diameter table alone)",
            "coefficient_points": "at every published point: PropModel with the file's ct0 and cp0, shaft power for the measured thrust over the measured shaft power, "
                                  "minus one (the constant-coefficient assumption across the file's RPM range)",
            "fm_measured": "PropModel.figure_of_merit with the file's ct0 and cp0, = sqrt(2 / pi) ct0^1.5 / cp0",
            "classes": [[name, lo, None if hi == float("inf") else hi] for name, lo, hi in DIAMETER_CLASSES],
            "pitch_ratio_bands": [[name, lo, None if hi == float("inf") else hi] for name, lo, hi in PITCH_RATIO_BANDS],
            "pitch_classes": f"the pitch-ratio bands over the files that state a pitch, and '{NO_PITCH}' for the rest (their fallback is the diameter table alone)",
            "pitch_factor_fit": "prop_validation.fit_pitch_factor on the files that state a pitch, each file's ratio its fm_measured over fm_by_diameter. The factor "
                                "table is read as the engine reads it (propeller.pitch_factor): rows at diameters, each linear in pitch ratio between its nodes and "
                                "held at its ends, linear in diameter between rows and held beyond them. Candidate rows: the policy diameter table's nodes within the "
                                f"files' diameters; candidate nodes per row: pitch ratio {', '.join(f'{x:g}' for x in PITCH_RATIO_NODES)}, a node only where files of "
                                f"at least {MIN_BRANDS} brands give it weight (prop_validation.MIN_BRANDS: the fewest that let a leave-one-brand-out check reach it); "
                                "the largest row's lowest node is 1, not fitted (the PHY-002 anchor). Node values: least squares on log(ratio / factor) over the "
                                "files, by Gauss-Newton on the interpolated table itself, every node kept at zero or above. A fit is admissible when the files "
                                "determine every node (its design has full rank) and every node, to two decimals, is above zero (the policy's rule for the "
                                "table). Rows: every set of the candidates is fitted on every file and cross-validated, each brand's files predicted by the fit "
                                "on the other brands' files; of the sets whose every fit is admissible, the one with the smallest mean of "
                                "log(ratio / predicted)^2 is taken (selection: the admissible sets best first with their score, then the others with no score "
                                "and the reason). nodes: each node's fitted value, the weight its files give it (files), its brand count and the range of "
                                "the factor there over the leave-one-brand-out fits (brand_out). table: the values to two decimals, the policy's "
                                "figure_of_merit_pitch_factor. out_of_sample: FM_measured / FM_predicted - 1 of every file predicted with its brand left out",
            "rho": rep["rho"], "density": "none of the errors depends on it",
            "statistics": "median, median absolute, p10 and p90 (linear interpolation), rounded to three decimals; per-file values to four; nothing tuned"},
        "policy": {"version": pol.version, "hash": pol.hash(), "figure_of_merit_by_diameter": pol.figure_of_merit_by_diameter,
                   "figure_of_merit_pitch_factor": pol.figure_of_merit_pitch_factor, "fallback_uncertainty": pol.fallback_uncertainty},
        "files": {"static": len(records) + len(excluded), "used": len(records), "excluded": len(excluded)},
        "classes": rep["classes"],
        "pitch_classes": rep["pitch_classes"],
        "overall": rep["overall"],
        "measured_fm_by_class": rep["measured_fm_by_class"],
        "measured_fm_by_pitch_ratio": rep["measured_fm_by_pitch_ratio"],
        "pitch_factor_fit": fit_pitch_factor(measurements, pol),
        "catalogue": catalogue_readiness(records, retrieved),
        "records": rows,
        "excluded": excluded,
    }


def dumps(report: dict) -> str:
    """The report as JSON: the summary indented, then each record and each exclusion on a line of its own (readable diffs)."""
    lists = ("records", "excluded")
    text = json.dumps({k: v for k, v in report.items() if k not in lists}, indent=1)
    parts = [text[: text.rstrip().rfind("}")].rstrip()]
    for key in lists:
        rows = ",\n".join("  " + json.dumps(r) for r in report[key])
        parts.append(f',\n "{key}": [\n{rows}\n ]')
    return "".join(parts) + "\n}\n"


def main(argv: list[str]) -> int:
    """Hash the newest capture under RAW_DIR against its capture row, verify the extracted archive against it, build the
    report, check that it reads back as written, save it and print the per-class summary. Exits with the reason, writing
    nothing, when there is no capture, the captured file is not the one its row records, or an extracted file differs."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    raw = Path(os.environ.get("RAW_DIR") or ROOT / "catalog_data" / "raw")
    ap.add_argument("--root", type=Path, default=raw / HOST / "propDB" / MEMBER_ROOT, help="the extracted archive's UIUC-propDB folder")
    ap.add_argument("--date", type=dt.date.fromisoformat, default=None, help="the report date (default: the capture's date)")
    ap.add_argument("--out", type=Path, default=None, help="the report file (default: catalog_data/reports/validation_uiuc_<date>.json)")
    a = ap.parse_args(argv)
    cap = newest_capture(raw)
    zip_path = capture_file(raw, cap)
    sha256, size = hash_capture(zip_path, cap)
    verified = verify_against_zip(zip_path, a.root)
    run_date = a.date or dt.date.fromisoformat(cap["fetched_at"][:10])
    report = build_report(a.root, cap, sha256, size, run_date, verified)
    out = a.out or ROOT / "catalog_data" / "reports" / f"validation_uiuc_{run_date.isoformat()}.json"
    text = dumps(report)
    if json.loads(text) != report:
        raise SystemExit("the report does not read back as written")
    out.write_text(text)
    print(f"{out}: {report['files']['used']} of {report['files']['static']} static files, {verified} members verified against {sha256[:16]}")
    for group in ("classes", "pitch_classes"):
        for name, c in report[group].items():
            fm = c["fm_measured"] or {}
            print(f"  {name:>15}: {c['files']:3d} files, fm median {fm.get('median')}, fallback median {c['fallback']['median']} (by diameter alone "
                  f"{c['fallback_diameter_only']['median']}), coefficient p10..p90 {c['coefficient_points']['p10']}..{c['coefficient_points']['p90']}")
    fit = report["pitch_factor_fit"]
    print(f"  pitch factor fit: rows {fit['rows']}, table {fit['table']} (policy {report['policy']['figure_of_merit_pitch_factor']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
