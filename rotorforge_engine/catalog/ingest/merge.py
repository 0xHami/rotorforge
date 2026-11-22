"""Merge candidate records of the same part read from several documents (CAT-018).

A motor's spec page and its performance PDF, or a datasheet and a bench database, each give a
record for the same brand + MPN. The merged record takes every field from the record whose
provenance is best (publisher class first — measured, then professional database, then the
manufacturer — minus a penalty for image transcription, calculator read-outs and computed
values), keeps per-field provenance pointing at the winning document, concatenates thrust
tables and the documents' notes (a repeated note once, so a publisher's citation survives),
and flags numeric disagreement beyond the tolerance as a source conflict so the part
stays out of "best reliable" until the data resolves it.
"""
from __future__ import annotations

from collections.abc import Mapping

from ...schema.provenance import Derivation, PublisherClass, is_reliable
from ..validate import Finding, cross_source_conflicts
from .base import identity_text

PUBLISHER_RANK = {PublisherClass.MEASURED_INHOUSE: 4, PublisherClass.PRO_DATABASE: 3, PublisherClass.MANUFACTURER: 2,
                  PublisherClass.FIRMWARE_PROJECT: 2, PublisherClass.UNSOURCED: 0}
DERIVATION_PENALTY = {Derivation.STATED: 0, Derivation.PARSED_HTML: 0, Derivation.PARSED_MARKDOWN: 0, Derivation.PARSED_PDF: 0, Derivation.PARSED_DAT: 0, Derivation.MEASURED: 0,
                      Derivation.EXTRACTED_IMAGE: 1, Derivation.READ_CALCULATOR: 1, Derivation.COMPUTED: 1, Derivation.MIGRATED_UNSOURCED: 5}
_META = {"id", "category", "brand", "mpn", "name", "provenance", "datasheet_url", "notes", "capture", "sources", "source", "candidates_file",
         "thrust_tables", "source_conflict"}


def _score(prov: Mapping | None, publisher_of: Mapping[str, PublisherClass]) -> int:
    if not prov:
        return -1
    pc = publisher_of.get(prov.get("source_id"))
    rank = PUBLISHER_RANK.get(pc, 0) if pc is not None else 0
    try:
        pen = DERIVATION_PENALTY[Derivation(prov.get("derivation", "stated"))]
    except ValueError:
        pen = 1
    return rank * 10 - pen


def part_key(record: Mapping) -> tuple[str, str]:
    """What the documents of one part share: brand and MPN as the identity reads them (`base.identity_text`: compatibility forms
    and letter case folded, white space one space; T-Motor's 'U8Ⅱ PRO KV100' and 'U8II Pro KV100' are one part). `merge_candidates`
    groups by it."""
    return identity_text(record.get("brand")), identity_text(record.get("mpn"))


def read_date(record: Mapping) -> str:
    """When the record was read: the latest `retrieved_at` its field provenance states (ISO text, so dates compare as strings);
    '' when it states none."""
    return max((str(p.get("retrieved_at") or "") for p in (record.get("provenance") or {}).values() if isinstance(p, Mapping)), default="")


def _cites_only_unreliable(record: Mapping, publisher_of: Mapping[str, PublisherClass]) -> bool:
    """Whether the record cites known sources and none of them is reliable (a contractor's record: every source it cites is of an
    unreliable publisher class). A record whose sources the register does not know, or that cites none, is not one: it joins the merge,
    and the gate judges its fields."""
    classes = [publisher_of.get(str(p.get("source_id"))) for p in (record.get("provenance") or {}).values() if isinstance(p, Mapping)]
    known = [pc for pc in classes if pc is not None]
    return bool(known) and not any(is_reliable(pc) for pc in known)


def merge_candidates(records: list[dict], publisher_of: Mapping[str, PublisherClass], tolerance: float = 0.08) -> tuple[list[dict], list[Finding]]:
    """(merged records, conflict findings). Records of different parts pass through unchanged. An unsourced record joins no part's
    merge or conflict check (CAT-049): where a part has another record, one that cites only unreliable sources (a contractor's) is
    left out; a part with nothing else keeps it, and the gate holds it."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in records:
        groups.setdefault(part_key(r), []).append(r)
    for pk, recs in groups.items():
        groups[pk] = [r for r in recs if not _cites_only_unreliable(r, publisher_of)] or recs
    conflicts = cross_source_conflicts([r for recs in groups.values() for r in recs], tolerance)
    conflicted_ids = {c.component_id for c in conflicts}
    out: list[dict] = []
    for recs in groups.values():
        if len(recs) == 1:
            out.append(recs[0])
            continue
        recs = sorted(recs, key=lambda r: -max((_score(p, publisher_of) for p in (r.get("provenance") or {}).values()), default=-1))
        merged = {k: v for k, v in recs[0].items() if k in ("id", "category", "brand", "mpn", "name")}
        prov: dict = {}
        for r in recs:
            r_prov = r.get("provenance") or {}
            for k, v in r.items():
                if k in _META or v is None or v == [] or v == {}:
                    continue
                if k not in merged or _score(r_prov.get(k), publisher_of) > _score(prov.get(k), publisher_of):
                    merged[k] = v
                    if k in r_prov:
                        prov[k] = r_prov[k]
        tables: list[dict] = []
        seen = set()
        for r in recs:
            for t in r.get("thrust_tables") or []:
                key = (t.get("voltage_v"), t.get("prop_diameter_in"), t.get("prop_pitch_in"), t.get("prop_blades"), len(t.get("points", [])))
                if key not in seen:
                    seen.add(key)
                    tables.append(t)
        if tables:
            merged["thrust_tables"] = tables
            best_table_prov = next((r["provenance"]["thrust_tables"] for r in recs if (r.get("provenance") or {}).get("thrust_tables")), None)
            if best_table_prov:
                prov["thrust_tables"] = best_table_prov
        merged["provenance"] = prov
        merged["datasheet_url"] = recs[0].get("datasheet_url")
        urls = [r.get("datasheet_url") for r in recs if r.get("datasheet_url")]
        notes = [f"merged from {len(recs)} documents: " + "; ".join(dict.fromkeys(urls))]
        notes += dict.fromkeys(n for r in recs for n in str(r.get("notes") or "").split("; ") if n)  # each document's notes survive, a repeated one once (a publisher's citation)
        merged["notes"] = "; ".join(notes)
        merged["source_conflict"] = any(r.get("id") in conflicted_ids for r in recs)  # a finding names its part by one of its reads' ids
        out.append(merged)
    return out, conflicts
