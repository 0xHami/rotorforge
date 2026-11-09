"""CAT-039: the whole UIUC Propeller Database enters the candidates from the one saved zip capture, without crawling a file.

    python scripts/uiuc_candidates.py                                  # the newest capture under RAW_DIR -> catalog_data/candidates/uiuc_archive_<date>.json
    python scripts/uiuc_candidates.py --raw DIR --out FILE --register FILE

Reads the archive the acquisition layer captured (`https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip`, saved verbatim
as `RAW_DIR/m-selig.ae.illinois.edu/<sha256>.zip`, the newest 200 row of that host's `index.jsonl`) and stops when the file's
sha256 is not the one the row names. `uiuc_dat.archive_candidates` then files one propeller candidate per static file of volumes
1 to 4: the size from the volume page inside the zip (size_from in the notes), the blade count where stated (blades_from), ct0
and cp0 the median over the file's points, the citation UIUC asks for on every record, the archive member as the source with the
publisher, licence, terms, cost, robots and route of the register row (`catalog_data/access_register.json`). Writes the file in
the `write_candidates` format and prints a summary: the files held with the reason, and what `promote` would do with these
records alone (`uiuc_dat.promotion_readiness`). Nothing here opens the network. This is a command line, so it prints.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rotorforge_engine.catalog.access import check_access, load_register
from rotorforge_engine.catalog.ingest.base import write_candidates
from rotorforge_engine.catalog.ingest.uiuc_dat import ARCHIVE_URL, archive_candidates, promotion_readiness

HOST = "m-selig.ae.illinois.edu"


def newest_capture(raw_dir: Path) -> dict:
    """The newest 200 capture of the archive URL in the host's capture index."""
    idx = raw_dir / HOST / "index.jsonl"
    rows = [json.loads(line) for line in idx.read_text().splitlines() if line.strip()] if idx.is_file() else []
    hits = [r for r in rows if r.get("url") == ARCHIVE_URL and r.get("status") == 200]
    if not hits:
        raise SystemExit(f"no capture of {ARCHIVE_URL} in {idx}: fetch it through the acquisition layer first")
    return max(hits, key=lambda r: r["fetched_at"])


def capture_file(raw_dir: Path, row: dict) -> Path:
    """The zip the index row names: where the row says, else in this raw directory under its file name (a raw directory copied
    from another machine). Stops when the file's sha256 is not the row's."""
    path = Path(row["path"])
    if not path.is_file():
        path = raw_dir / HOST / path.name
    if not path.is_file():
        raise SystemExit(f"the capture {row['path']} of {ARCHIVE_URL} is not on this machine")
    with path.open("rb") as fh:
        sha = hashlib.file_digest(fh, "sha256").hexdigest()
    if sha != row.get("sha256"):
        raise SystemExit(f"{path} is not the capture its index row names (sha256 {sha[:16]}, the row says {str(row.get('sha256'))[:16]})")
    return path


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--raw", type=Path, default=Path(os.environ.get("RAW_DIR") or ROOT / "catalog_data" / "raw"), help="the raw capture directory (default RAW_DIR)")
    ap.add_argument("--register", type=Path, default=None, help="the access register (default catalog_data/access_register.json)")
    ap.add_argument("--out", type=Path, default=None, help="the candidates file (default catalog_data/candidates/uiuc_archive_<capture date>.json)")
    a = ap.parse_args(argv)
    row = newest_capture(a.raw)
    path = capture_file(a.raw, row)
    rule = check_access(ARCHIVE_URL, load_register(a.register))
    retrieved = date.fromisoformat(row["fetched_at"][:10])
    records, held = archive_candidates(path, rule, retrieved, row["sha256"])
    out = a.out or ROOT / "catalog_data" / "candidates" / f"uiuc_archive_{retrieved.isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    write_candidates(records, out)
    summary = {"capture": {"url": ARCHIVE_URL, "sha256": row["sha256"], "fetched_at": row["fetched_at"], "path": str(path)}, "candidates": len(records),
               "candidates_file": str(out), "held": len(held), "held_by_reason": dict(Counter(h["why"] for h in held)), "held_files": held,
               "promotion": promotion_readiness(records)}
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
