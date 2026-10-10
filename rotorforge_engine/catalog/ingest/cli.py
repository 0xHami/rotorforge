"""Command line for the ingestion pipeline.

  python -m rotorforge_engine.catalog.ingest.cli url --url ... --category motor --brand T-Motor --mpn "MN6007 II KV160" \
        --publisher T-Motor --publisher-class manufacturer --out catalog_data/candidates/tmotor_mn6007ii.json
  python -m rotorforge_engine.catalog.ingest.cli file --path page.html --url https://... (same flags)
  python -m rotorforge_engine.catalog.ingest.cli validate --catalogue catalog_data/sourced
  python -m rotorforge_engine.catalog.ingest.cli promote --candidates catalog_data/candidates --out catalog_data/sourced
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from ...schema.components import parse_component
from ...schema.provenance import Licence, PublisherClass, is_reliable
from ..store import Catalogue
from ..validate import cross_source_conflicts, validate_all
from .base import RawCapture, write_candidates
from .fetch import ingest_capture, ingest_url


def cmd_url(a) -> None:
    rec = ingest_url(a.url, a.category, a.brand, a.mpn, a.publisher, PublisherClass(a.publisher_class), a.raw_dir, Licence(a.licence), a.name, a.delay)
    write_candidates([rec], a.out)
    print(f"{rec.component_id()}: {len(rec.fields)} fields, {len(rec.thrust_tables)} thrust tables, {len(rec.unmapped)} unmapped -> {a.out}")


def cmd_file(a) -> None:
    content = Path(a.path).read_bytes()
    ctype = "application/pdf" if a.path.lower().endswith(".pdf") else ("text/plain" if a.path.lower().endswith(".dat") else "text/html")
    import hashlib

    cap = RawCapture(url=a.url, fetched_at=date.today(), content_type=ctype, sha256=hashlib.sha256(content).hexdigest(), path=a.path)
    rec = ingest_capture(cap, content, a.category, a.brand, a.mpn, a.publisher, PublisherClass(a.publisher_class), Licence(a.licence), a.name)
    write_candidates([rec], a.out)
    print(f"{rec.component_id()}: {len(rec.fields)} fields, {len(rec.thrust_tables)} thrust tables, {len(rec.unmapped)} unmapped -> {a.out}")


def cmd_validate(a) -> None:
    cat = Catalogue.load_dir(a.catalogue, allow_unsourced=True)
    rep = validate_all(list(cat.components.values()))
    for f in rep.findings:
        print(f"{f.severity:5s} {f.component_id:22s} {f.check:24s} {f.detail}")
    print(rep.summary())


def cmd_promote(a) -> None:
    """Move candidate records whose every field is reliably sourced into the sourced catalogue."""
    cand_dir = Path(a.candidates)
    out = Catalogue.load_dir(a.out, allow_unsourced=False) if Path(a.out).exists() else Catalogue()
    recs: list[dict] = []
    for f in sorted(cand_dir.glob("*.json")):
        data = json.loads(f.read_text())
        items = data["components"] if isinstance(data, dict) and "components" in data else data
        if isinstance(data, dict) and "source" in data:
            from ...schema.provenance import Source

            out.add_source(Source.model_validate(data["source"]))
        for d in items:
            recs.append(d)
            if "sources" in d:
                for s in d["sources"]:
                    from ...schema.provenance import Source

                    out.add_source(Source.model_validate(s))
    pub = out.publisher_of
    promoted, held = 0, 0
    conflicts = cross_source_conflicts(recs)
    conflicted = {c.component_id for c in conflicts}
    for d in recs:
        d2 = {k: v for k, v in d.items() if k not in ("capture", "sources")}
        comp = parse_component(d2)
        rep = validate_all([comp])
        if comp.is_sourced(pub) and not rep.errors(comp.id):
            comp.source_conflict = comp.id in conflicted
            out.add_component(comp)
            promoted += 1
        else:
            held += 1
            why = comp.unsourced_fields(pub) or [f.detail for f in rep.errors(comp.id)]
            print(f"held {comp.id}: {why}")
    out.rebuild_summaries()
    out.save_dir(a.out)
    print(f"promoted {promoted}, held {held}, conflicts flagged {len(conflicted)} -> {a.out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("url", "file"):
        p = sub.add_parser(name)
        if name == "url":
            p.add_argument("--url", required=True)
        else:
            p.add_argument("--path", required=True)
            p.add_argument("--url", required=True, help="where the file was published (provenance)")
        p.add_argument("--category", required=True)
        p.add_argument("--brand", required=True)
        p.add_argument("--mpn", required=True)
        p.add_argument("--name")
        p.add_argument("--publisher", required=True)
        p.add_argument("--publisher-class", default="manufacturer", choices=[c.value for c in PublisherClass])
        p.add_argument("--licence", default="unknown", choices=[c.value for c in Licence])
        p.add_argument("--raw-dir", default="catalog_data/raw")
        p.add_argument("--delay", type=float, default=1.0)
        p.add_argument("--out", required=True)
    p = sub.add_parser("validate")
    p.add_argument("--catalogue", required=True)
    p = sub.add_parser("promote")
    p.add_argument("--candidates", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args()
    {"url": cmd_url, "file": cmd_file, "validate": cmd_validate, "promote": cmd_promote}[a.cmd](a)


if __name__ == "__main__":
    main()
