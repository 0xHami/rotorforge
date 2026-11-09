"""Command line for the ingestion pipeline.

  python -m rotorforge_engine.catalog.ingest.cli url --url ... --category motor --brand "KDE Direct" --mpn KDE6213XF-108 \
        --publisher "KDE Direct" --publisher-class manufacturer --out catalog_data/candidates/kde_6213xf_108_page.json
  python -m rotorforge_engine.catalog.ingest.cli file --path page.html --url https://... (same flags)
  python -m rotorforge_engine.catalog.ingest.cli validate --catalogue catalog_data/sourced
  python -m rotorforge_engine.catalog.ingest.cli promote --candidates catalog_data/candidates --out catalog_data/sourced
  python -m rotorforge_engine.catalog.ingest.cli audit --catalogue catalog_data/sourced
  python -m rotorforge_engine.catalog.ingest.cli nightly --catalogue catalog_data/sourced --reports catalog_data/reports
  python -m rotorforge_engine.catalog.ingest.cli listings --catalogue catalog_data/sourced --lines listings.jsonl
  python -m rotorforge_engine.catalog.ingest.cli measured --csv run.csv --brand ... --mpn ... --prop 27.5x8.9x2 --by "H. Kohi" --out ...

`url` consults the access register first (CAT-024): a host without a row, or whose terms are
unknown or prohibit automation without a recorded override, is refused with the row to add.
This module is the command line, so it prints; the library modules do not.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

from ...schema.components import REQUIRED_FIELDS, parse_component
from ...schema.provenance import Licence, PublisherClass, Source
from ..access import AccessDenied, check_access, load_register
from ..jobs import nightly_validation
from ..listings_io import apply_listings, load_listing_lines
from ..store import Catalogue
from ..validate import validate_all
from .base import RawCapture, read_candidates, write_candidates
from .calc_match import apply_calculator_records, split_calculator_records
from .fetch import ingest_variants
from .measured import import_thrust_stand
from .merge import merge_candidates


def _apply_rule(src: Source, rule) -> None:
    src.terms, src.cost, src.cost_note, src.robots, src.access = rule.terms, rule.cost, rule.cost_note, rule.robots, rule.access
    if src.licence.value == "unknown":
        src.licence = rule.licence


def cmd_url(a) -> int:
    """The engine no longer fetches (SCR-006): the register is still consulted so a refused host is reported here, then the
    command points to the acquisition CLI, which paces, honours robots and saves the capture before parsing."""
    try:
        check_access(a.url, load_register(a.register) if a.register else None)
    except AccessDenied as e:
        print(f"refused: {e}")
        return 2
    print("the engine does not open the network; run the acquisition layer instead:\n"
          f"  python -m rotorforge_scrape.cli fetch --url {a.url} --category {a.category} --brand {a.brand!r} --mpn {a.mpn} --publisher {a.publisher!r} --out {a.out}")
    return 2


def cmd_file(a) -> int:
    content = Path(a.path).read_bytes()
    ctype = {".pdf": "application/pdf", ".dat": "text/plain", ".md": "text/markdown"}.get(Path(a.path).suffix.lower(), "text/html")
    cap = RawCapture(url=a.url, fetched_at=date.today(), content_type=ctype, sha256=hashlib.sha256(content).hexdigest(), path=a.path)
    # one candidate per variant when the page states fields per variant (a Markdown page, `ingest_variants`), else one
    recs = ingest_variants(cap, content, a.category, a.brand, a.mpn, a.publisher, PublisherClass(a.publisher_class), Licence(a.licence), a.name)
    if a.register is not None or a.apply_register:
        try:
            rule = check_access(a.url, load_register(a.register) if a.register else None)
        except AccessDenied as e:
            print(f"refused: {e}")
            return 2
        for src in {id(r.source): r.source for r in recs if r.source is not None}.values():  # the variants share one source
            _apply_rule(src, rule)
    write_candidates(recs, a.out)
    for rec in recs:
        print(f"{rec.component_id()} {rec.mpn}: {len(rec.fields)} fields, {len(rec.thrust_tables)} thrust tables, {len(rec.unmapped)} unmapped -> {a.out}"
              + (f"; notes: {'; '.join(rec.notes)}" if rec.notes else ""))
    return 0


def cmd_validate(a) -> int:
    cat = Catalogue.load_dir(a.catalogue, allow_unsourced=True)
    rep = validate_all(list(cat.components.values()))
    for f in rep.findings:
        print(f"{f.severity:5s} {f.component_id:22s} {f.check:24s} {f.detail}")
    print(rep.summary())
    return 0


def _load_candidates(cand_dir: Path, out: Catalogue) -> list[dict]:
    recs: list[dict] = []
    for f in sorted(cand_dir.glob("*.json")):
        srcs, items = read_candidates(f)
        for s in srcs:
            out.add_source(s)
        recs.extend(items)
    return recs


def cmd_promote(a) -> int:
    """Merge candidates of the same part (CAT-018), join calculator records to the manufacturer motors they match (CAT-035), then
    move the records whose every field is reliably sourced into the sourced catalogue. A calculator record that matches no
    manufacturer record is not promoted alone; the report names it with the reason, and each match with the fields it added,
    held back and found in conflict."""
    cand_dir = Path(a.candidates)
    out = Catalogue.load_dir(a.out, allow_unsourced=False) if Path(a.out).exists() else Catalogue()
    recs = _load_candidates(cand_dir, out)
    pub = out.publisher_of
    calc, rest = split_calculator_records(recs)
    merged, conflicts = merge_candidates(rest, pub)
    merged, calc_report = apply_calculator_records(merged, calc, pub)
    conflicts = conflicts + calc_report.conflicts
    for j in calc_report.joined:
        print(f"calculator {j.calculator} -> {j.manufacturer_id}: joined {', '.join(j.fields) or 'no field'}"
              + (f"; held back {', '.join(j.held_back)}" if j.held_back else "")
              + (f"; conflict {'; '.join(f.detail for f in j.conflicts)}" if j.conflicts else ""))
    for u in calc_report.unmatched:
        print(f"calculator record not promoted: {u.label}: {u.reason}: {u.detail}")
    promoted, held = 0, 0
    for d in merged:
        d2 = {k: v for k, v in d.items() if k not in ("capture", "sources", "source")}
        comp = parse_component(d2)
        rep = validate_all([comp])
        if comp.is_sourced(pub) and not rep.errors(comp.id):
            out.add_component(comp)
            promoted += 1
        else:
            held += 1
            present = comp.spec_fields()
            why = ([f"missing required field '{m}'" for m in REQUIRED_FIELDS.get(comp.category, ["mass_g"]) if m not in present]
                   + [f"unsourced '{u}'" for u in comp.unsourced_fields(pub)] + [f"error: {f.detail}" for f in rep.errors(comp.id)])
            print(f"held {comp.id}: {'; '.join(why)}")
    out.rebuild_summaries()
    out.save_dir(a.out)
    added = sum(1 for j in calc_report.joined if j.fields)
    print(f"promoted {promoted}, held {held}, merged from {len(recs)} records, calculator records matched {len(calc_report.joined)} "
          f"(fields added to {added}), not promoted {len(calc_report.unmatched)}, conflicts flagged {len({c.component_id for c in conflicts})} -> {a.out}")
    return 0


def cmd_audit(a) -> int:
    cat = Catalogue.load_dir(a.catalogue)
    flags = cat.licence_audit()
    for cid, fl in flags.items():
        print(f"{cid}: {', '.join(fl)}")
    print(f"{len(flags)} of {len(cat.components)} components would be excluded from a public Rotorforge; {len(cat.public_view().components)} remain")
    return 0


def cmd_nightly(a) -> int:
    rep = nightly_validation(a.catalogue, a.reports)
    print(json.dumps({k: v for k, v in rep.items() if k not in ("findings", "conflicts")}, indent=1))
    return 0


def cmd_listings(a) -> int:
    cat = Catalogue.load_dir(a.catalogue)
    counts = apply_listings(cat, load_listing_lines(a.lines))
    cat.save_dir(a.catalogue)
    print(json.dumps(counts))
    return 0


def cmd_measured(a) -> int:
    rec, _src = import_thrust_stand(a.csv, a.brand, a.mpn, a.prop, a.by, date.fromisoformat(a.on) if a.on else None)
    write_candidates([rec], a.out)
    print(f"{rec.component_id()}: measured table with {len(rec.thrust_tables[0]['points'])} points -> {a.out}; {rec.notes[-1]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m rotorforge_engine.catalog.ingest.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("url", "file"):
        p = sub.add_parser(name)
        if name == "url":
            p.add_argument("--url", required=True)
        else:
            p.add_argument("--path", required=True)
            p.add_argument("--url", required=True, help="where the file was published (provenance)")
            p.add_argument("--apply-register", action="store_true", help="also check the access register and copy its terms/cost onto the source")
        p.add_argument("--category", required=True)
        p.add_argument("--brand", required=True)
        p.add_argument("--mpn", required=True)
        p.add_argument("--name")
        p.add_argument("--publisher", required=True)
        p.add_argument("--publisher-class", default="manufacturer", choices=[c.value for c in PublisherClass])
        p.add_argument("--licence", default="unknown", choices=[c.value for c in Licence])
        p.add_argument("--raw-dir", default="catalog_data/raw")
        p.add_argument("--delay", type=float, default=3.0)
        p.add_argument("--register", default=None, help="access register JSON (default catalog_data/access_register.json)")
        p.add_argument("--out", required=True)
    p = sub.add_parser("validate")
    p.add_argument("--catalogue", required=True)
    p = sub.add_parser("promote")
    p.add_argument("--candidates", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("audit")
    p.add_argument("--catalogue", required=True)
    p = sub.add_parser("nightly")
    p.add_argument("--catalogue", required=True)
    p.add_argument("--reports", default="catalog_data/reports")
    p = sub.add_parser("listings")
    p.add_argument("--catalogue", required=True)
    p.add_argument("--lines", required=True)
    p = sub.add_parser("measured")
    p.add_argument("--csv", required=True)
    p.add_argument("--brand", required=True)
    p.add_argument("--mpn", required=True)
    p.add_argument("--prop", required=True, help="propeller as DxPxB, e.g. 27.5x8.9x2")
    p.add_argument("--by", required=True, help="who ran the stand")
    p.add_argument("--on", default=None, help="ISO date of the run")
    p.add_argument("--out", required=True)
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    return {"url": cmd_url, "file": cmd_file, "validate": cmd_validate, "promote": cmd_promote, "audit": cmd_audit, "nightly": cmd_nightly,
            "listings": cmd_listings, "measured": cmd_measured}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
