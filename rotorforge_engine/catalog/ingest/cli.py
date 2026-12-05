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
from collections import Counter
from datetime import date
from pathlib import Path

from ...policy import Policy
from ...schema.provenance import Licence, PublisherClass, Source
from ..access import AccessDenied, AccessRule, check_access, load_register, with_register_licence
from ..jobs import nightly_validation
from ..listings_io import apply_listings, load_listing_lines
from ..store import Catalogue
from ..validate import validate_all
from .base import RawCapture, read_candidates_file, write_candidates
from .fetch import ingest_variants
from .measured import import_thrust_stand
from .promote import Origin, file_dating, plan_promotion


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
    # one candidate per variant when the page states fields per variant (a Markdown page) or lists several KV variants (an HTML page): `ingest_variants`; else one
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


def _load_candidates(cand_dir: Path, out: Catalogue) -> tuple[list[dict], list[Origin], list[str]]:
    """(records of every `*.json` in the directory in name order, the file each record came from, report lines for files whose
    `written_at` is no ISO 8601 time); their sources join `out`. A file is dated by its `written_at`, else by the timestamp in a
    jobs file name (`promote.file_dating`); its position is its place in name order."""
    recs: list[dict] = []
    origins: list[Origin] = []
    notes: list[str] = []
    for position, f in enumerate(sorted(cand_dir.glob("*.json"))):
        cf = read_candidates_file(f)
        for s in cf.sources:
            out.add_source(s)
        if cf.written_at_text is not None and cf.written_at is None:
            notes.append(f"written_at of {f.name} is no ISO 8601 time ({cf.written_at_text!r}); the file is dated by its name or undated")
        origin = Origin(label=f.name, written_at=file_dating(f.name, cf.written_at), position=position)
        recs.extend(cf.components)
        origins.extend([origin] * len(cf.components))
    return recs, origins, notes


def _record_label(record: dict) -> str:
    """'<id> (<brand> <MPN>)' for a report line; brand and MPN alone for a record without an id."""
    name = f"{record.get('brand')} {record.get('mpn')}"
    return f"{record['id']} ({name})" if record.get("id") else name


def _licences_from_register(cat: Catalogue, register: dict[str, AccessRule]) -> list[tuple[str, str, str]]:
    """Give every source the catalogue holds, those it stored before and those the candidates brought, the licence of its register
    row (`licence_from_register`, SCR-048); the changes as (source id, licence before, licence now)."""
    changed: list[tuple[str, str, str]] = []
    for sid, src in list(cat.sources.items()):
        now = with_register_licence(src, register)
        if now is not src:
            changed.append((sid, src.licence.value, now.licence.value))
            cat.add_source(now)
    return changed


def cmd_promote(a) -> int:
    """The promote plan (`promote.plan_promotion`) over every candidates file, read in name order: each document's newest parse
    stands (CAT-041: the newer capture, a read of a saved capture before one filed without it, then the newer file by its
    `written_at` or the timestamp in its jobs name, an undated file losing to a dated one), and the report names every
    superseded record with the file that replaced it. A part left without a document is retired from the output, and a part
    whose standing reads are held while a superseded read of it left stale values is withdrawn from it, each when the component
    an earlier run wrote holds one of those values (a value a superseded read states, from its source by its derivation, and no
    read that stands states, whatever day each was read: `promote.stale_values`); a component that holds none stays, so the same
    file read twice, a document fetched again unchanged or a re-parse that gives the same record withdraws nothing. Candidates
    of the same part merge (CAT-018), calculator records join the manufacturer motors they match (CAT-035), and the records
    whose every field is reliably sourced move into the sourced catalogue. The run finishes on records it cannot read (CAT-038):
    a record the schema refuses is held with the parse error, and records without brand or MPN are skipped with one line per
    file. A calculator record that matches no manufacturer record is not promoted alone; the report names it with the reason,
    and each match with the fields it added, held back and found in conflict. Any other held part an earlier run wrote stays in
    the output as it was. Every source the sourced catalogue holds, those it stored before and those the candidates bring, carries
    the licence of its access-register row (`--register`), not the one a candidates file was written with: a licence filed under
    an older row does not outlive the row (SCR-048); the report counts the sources whose licence changed."""
    cand_dir = Path(a.candidates)
    out = Catalogue.load_dir(a.out, allow_unsourced=False) if Path(a.out).exists() else Catalogue()
    recs, origins, notes = _load_candidates(cand_dir, out)
    relicensed = _licences_from_register(out, load_register(a.register))
    if relicensed:
        moves = Counter((before, now) for _, before, now in relicensed)
        print(f"licences from the access register: {len(relicensed)} changed ("
              + ", ".join(f"{before} -> {now} {n}" for (before, now), n in sorted(moves.items())) + ")")
    for line in notes:
        print(line)
    plan = plan_promotion(recs, out.publisher_of, origins=origins, sources=out.sources)  # a record citing the synthetic fixture is held (CAT-052)
    skipped: dict[tuple[str, str], int] = {}
    for s in plan.skipped:
        skipped[(origins[s.index].label, s.reason)] = skipped.get((origins[s.index].label, s.reason), 0) + 1
    for (name, reason), count in skipped.items():
        print(f"skipped {count} record{'s' if count != 1 else ''} of {name}: {reason}")
    for r in plan.superseded:
        print(f"superseded {_record_label(recs[r.index])} of {origins[r.index].label}: {r.reason}")
    retired = 0
    for orphan in plan.orphaned:
        files = sorted({origins[s.by].label for s in plan.superseded if s.index in orphan.inputs})
        line = f"no document left for {orphan.label}: every read of it was superseded by reads that name other parts ({', '.join(files)})"
        earlier = out.components.get(orphan.component_id) if orphan.component_id is not None else None
        if earlier is not None and orphan.stale.fields_in(earlier):
            line += "; retired from the output"
            out.remove_component(earlier.id)
            retired += 1
        elif earlier is not None:
            line += "; the component in the output holds none of their values and stays"
        print(line)
    for j in plan.calculator.joined:
        print(f"calculator {j.calculator} -> {j.manufacturer_id}: joined {', '.join(j.fields) or 'no field'}"
              + (f"; held back {', '.join(j.held_back)}" if j.held_back else "")
              + (f"; conflict {'; '.join(f.detail for f in j.conflicts)}" if j.conflicts else ""))
    for left in plan.not_promoted:
        print(f"calculator record not promoted: {left.unmatched.label}: {left.unmatched.reason}: {left.unmatched.detail}")
    for o in plan.outcomes:
        if o.promoted and o.component is not None:
            out.add_component(o.component)
        else:
            print(f"held {o.label}: {'; '.join(o.reasons)}")
    withdrawn = 0
    for w in plan.withdrawn:
        earlier = out.components.get(str(w.outcome.record.get("id")))
        if earlier is None:
            continue
        read_in = ", ".join(sorted({origins[i].label for i in w.superseded}))
        fields = w.stale.fields_in(earlier)
        if fields:
            print(f"withdrawn {earlier.id} from the output: its standing reads are held ({'; '.join(w.outcome.reasons)}), and the "
                  f"component an earlier run wrote holds {', '.join(fields)} as a superseded read stated {'them' if len(fields) > 1 else 'it'} "
                  f"({read_in}), which no read that stands states")
            out.remove_component(earlier.id)
            withdrawn += 1
        else:
            print(f"kept {earlier.id} in the output as an earlier run wrote it: its standing reads are held ({'; '.join(w.outcome.reasons)}), "
                  f"and it holds none of the values only a superseded read stated ({read_in})")
    out.rebuild_summaries()
    out.save_dir(a.out)
    added = sum(1 for j in plan.calculator.joined if j.fields)
    print(f"promoted {len(plan.promoted)}, held {len(plan.held)}, merged from {plan.merged_from} records, calculator records matched "
          f"{len(plan.calculator.joined)} (fields added to {added}), not promoted {len(plan.not_promoted)}, conflicts flagged "
          f"{len({c.component_id for c in plan.conflicts})}, skipped {len(plan.skipped)} without brand or MPN, superseded "
          f"{len(plan.superseded)} older reads, retired {retired}, withdrawn {withdrawn} -> {a.out}")
    return 0


def _policy_in_force(path: str | None) -> Policy | None:
    """The policy file a command audits beside the catalogue; None when no such file exists."""
    return Policy.load(path) if path and Path(path).is_file() else None


def cmd_audit(a) -> int:
    cat = Catalogue.load_dir(a.catalogue)
    flags = cat.licence_audit()
    for cid, fl in flags.items():
        print(f"{cid}: {', '.join(fl)}")
    print(f"{len(flags)} of {len(cat.components)} components would be excluded from a public Rotorforge; {len(cat.public_view().components)} remain")
    pol = _policy_in_force(a.policy)
    if pol is not None:
        pflags = pol.licence_audit()
        for key, fl in pflags.items():
            print(f"policy {key}: {', '.join(fl)}")
        print(f"{len(pflags)} policy value(s) read from a third party would be left out of a public Rotorforge (Policy.public_view)")
    return 0


def cmd_nightly(a) -> int:
    rep = nightly_validation(a.catalogue, a.reports, policy=_policy_in_force(a.policy))
    print(json.dumps({k: v for k, v in rep.items() if k not in ("findings", "conflicts")}, indent=1))
    return 0


def cmd_listings(a) -> int:
    cat = Catalogue.load_dir(a.catalogue)
    counts = apply_listings(cat, load_listing_lines(a.lines), whole=a.whole)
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
    p.add_argument("--register", default=None, help="access register JSON whose rows give each source its licence (default catalog_data/access_register.json)")
    p = sub.add_parser("audit")
    p.add_argument("--catalogue", required=True)
    p.add_argument("--policy", default="catalog_data/policy/default.json", help="the policy in force, audited beside the catalogue")
    p = sub.add_parser("nightly")
    p.add_argument("--catalogue", required=True)
    p.add_argument("--reports", default="catalog_data/reports")
    p.add_argument("--policy", default="catalog_data/policy/default.json", help="the policy in force, audited beside the catalogue")
    p = sub.add_parser("listings")
    p.add_argument("--catalogue", required=True)
    p.add_argument("--lines", required=True)
    p.add_argument("--whole", action="store_true", help="the lines are every current listing: one the catalogue holds that they do not carry is dropped with its history")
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
