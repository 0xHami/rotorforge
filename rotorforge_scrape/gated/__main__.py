"""`python -m rotorforge_scrape.gated status` prints which gates are open on this machine and what waits on each;
`python -m rotorforge_scrape.gated steps <key>` prints the owner's to-do list for one source;
`python -m rotorforge_scrape.gated validate-images --images DIR --pdf-candidates DIR` runs the CAT-012 harness (needs the key).
This is the command line, so it prints."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import REGISTRY, GatedSourceError, blocked_items, get, status


def cmd_status(a) -> int:
    rows = status()
    width = max(len(r["key"]) for r in rows)
    for r in rows:
        state = "open" if r["configured"] else "closed"
        miss = "" if r["configured"] else f"  missing: {', '.join(r['missing_env'])}"
        print(f"{r['key']:{width}s}  {state:6s}  {r['gate']:13s}  {r['cost_class']:16s}  waits: {', '.join(r['blocked_items'])}{miss}")
    blocked = blocked_items()
    print(f"\n{sum(1 for r in rows if r['configured'])} of {len(rows)} gates open; {len(blocked)} checklist items blocked: {', '.join(sorted(blocked)) or 'none'}")
    return 0


def cmd_steps(a) -> int:
    try:
        print(get(a.key).todo())
    except KeyError as e:
        print(e)
        return 2
    return 0


def cmd_validate_images(a) -> int:
    from .anthropic_api import validation_run

    pairs = []
    for img in sorted(Path(a.images).glob("*")):
        if img.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        cand = Path(a.pdf_candidates) / (img.stem + ".json")
        if not cand.exists():
            print(f"skip {img.name}: no parsed candidate {cand.name}")
            continue
        data = json.loads(cand.read_text())
        comps = data["components"] if isinstance(data, dict) else data
        tables = [t for c in comps for t in c.get("thrust_tables", [])]
        pairs.append((img, tables))
    try:
        rep = validation_run(pairs)
    except GatedSourceError as e:
        print(e)
        return 2
    print(json.dumps({k: v for k, v in rep.items() if k != "images"}, indent=1))
    for r in rep["images"]:
        print(f"{r['image']}: {r['agree']}/{r['cells']} cells agree ({(r['fraction'] or 0):.1%}); unmatched tables {r['unmatched_tables'] or 'none'}; "
              f"unmatched points {r['unmatched_points']}; transcribed {r['transcribed_tables']}; parsed props {r['parsed_tables']}")
        for d in r["disagreements"]:
            print(f"  {d['table']} throttle {d['throttle_pct']} {d['field']}: transcribed {d['transcribed']} parsed {d['parsed']} ({d['rel']:.1%})")
    return 0 if rep["passes"] else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m rotorforge_scrape.gated")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p = sub.add_parser("steps")
    p.add_argument("key", choices=[g.key for g in REGISTRY])
    p = sub.add_parser("validate-images")
    p.add_argument("--images", required=True)
    p.add_argument("--pdf-candidates", required=True)
    a = ap.parse_args(argv)
    return {"status": cmd_status, "steps": cmd_steps, "validate-images": cmd_validate_images}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
