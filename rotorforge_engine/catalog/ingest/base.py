"""Ingestion contract: every extractor returns candidate records with provenance and the
raw material it read, so a number can always be traced back to the saved page.

Scrapers run on KRC machines (DECISIONS.md §6). The sandbox that built this code
cannot reach manufacturer or store sites, so every extractor is tested on sample
files under tests/fixtures/ingest/.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from ...schema.provenance import Derivation, Licence, PublisherClass, Source


def identity_text(s: object) -> str:
    """A brand or MPN as a part's identity reads it: Unicode compatibility forms folded (NFKC: T-Motor's 'U8Ⅱ' with the Roman
    numeral is 'U8II', a full-width 'Ｆ' is 'F'), letter case folded, white space trimmed and each run of it one space. Two
    spellings that differ only so name one part (CAT-055)."""
    return " ".join(unicodedata.normalize("NFKC", str(s or "")).casefold().split())


def part_hash(brand: object, mpn: object) -> str:
    """The eight hex digits of a component id: sha1 of 'brand|mpn' as the identity reads them (`identity_text`), upper case. For
    a brand and MPN in ASCII with single spaces this is sha1 of the lower-cased text."""
    return hashlib.sha1(f"{identity_text(brand)}|{identity_text(mpn)}".encode()).hexdigest()[:8].upper()


_KV_MARK = re.compile(r"(?<=\d)\s*kv\b|\bkv\s*(?=\d)")
_NOT_DECIMAL_POINT = re.compile(r"(?<!\d)\.|\.(?!\d)")


def loose_identity(brand: object, mpn: object) -> tuple[str, str]:
    """What two spellings of one part share once spacing, punctuation and the KV mark are set aside: brand and MPN as the identity
    reads them (`identity_text`) with every character that is no letter or digit dropped, a dot kept only between two digits (a
    decimal point: '5.1x4.5' is no '51x45'), and 'KV' dropped beside a figure. 'KDE2306XF-2050' and 'KDE 2306XF 2050KV' share
    one; 'KDE2306XF-2050' and 'KDE2306XF-2550' (two windings) do not. Promote holds two parts that share one (CAT-055)."""
    b = re.sub(r"[\W_]+", "", identity_text(brand))
    m = _NOT_DECIMAL_POINT.sub("", _KV_MARK.sub("", identity_text(mpn)))
    return b, re.sub(r"[^\w.]+|_", "", m)


@dataclass
class RawCapture:
    """What was fetched, saved verbatim next to the parsed output."""

    url: str
    fetched_at: date
    content_type: str
    sha256: str
    path: str  # where the raw bytes were saved


NESTED_IDENTITY = frozenset({"id", "category", "brand", "mpn", "name", "provenance", "notes", "datasheet_url"})  # a nested record's fields that carry no provenance


@dataclass
class CandidateRecord:
    """One component as read from one source. Not yet a catalogue record."""

    category: str
    brand: str
    mpn: str
    name: str
    fields: dict = field(default_factory=dict)  # typed schema fields
    derivation: Derivation = Derivation.STATED
    field_derivation: dict[str, Derivation] = field(default_factory=dict)  # overrides per field
    field_derived_from: dict[str, list[str]] = field(default_factory=dict)  # a computed field: the stated figures or fields it comes from
    # a field's provenance note: how a computed value was obtained, or the text a stated one was copied from (a title, a size line)
    field_note: dict[str, str] = field(default_factory=dict)
    thrust_tables: list[dict] = field(default_factory=list)
    unmapped: dict[str, str] = field(default_factory=dict)
    source: Source | None = None
    capture: RawCapture | None = None
    notes: list[str] = field(default_factory=list)
    variant: str | None = None  # the variant this record describes, as its page prints it ('Aluminum Case'; `fetch.ingest_variants`); None for a whole part

    def component_id(self) -> str:
        h = part_hash(self.brand, self.mpn)
        cat = {"motor": "MOT", "propeller": "PRP", "battery": "BAT", "esc": "ESC", "flight_controller": "FC", "stack": "STK",
               "frame": "FRM", "receiver": "RX", "vtx": "VTX", "camera": "CAM", "antenna": "ANT", "fibre_kit": "FIB",
               "compute": "CMP", "sensor": "SEN", "gps": "GPS", "release": "REL", "pdb": "PDB", "radio": "RAD",
               "goggles": "GOG", "ground_computer": "GC", "charger": "CHG", "misc": "MSC", "powertrain": "PWT", "tool": "TOL",
               "regulator": "REG"}[self.category]
        return f"RF-{cat}-{h}"

    def to_component_dict(self) -> dict:
        """Catalogue record with per-field provenance pointing at this record's source; a computed field also carries what it was
        derived from and the note that says how. A field that holds a record of its own (a dict with a `category`: a stack's receiver
        or VTX, ENG-140) gets that record's provenance field by field, keyed '<field>.<subfield>' ('receiver.protocol') in
        `field_derivation`, `field_derived_from` and `field_note`, its derivation falling back to the field's, then the record's. Its
        notes are the parser's notes (a citation the publisher asks for, a fallback or substitution it named) followed by the
        unmapped fields."""
        if self.source is None:
            raise ValueError("candidate has no source")
        src = self.source

        def entry(key: str, derivation: Derivation) -> dict:
            out: dict = {"source_id": src.id, "derivation": self.field_derivation.get(key, derivation).value, "retrieved_at": src.retrieved_at.isoformat()}
            if self.field_derived_from.get(key):
                out["derived_from"] = list(self.field_derived_from[key])
            if self.field_note.get(key):
                out["note"] = self.field_note[key]
            return out

        d: dict = {"id": self.component_id(), "category": self.category, "brand": self.brand, "mpn": self.mpn, "name": self.name}
        d.update(self.fields)
        prov: dict[str, dict] = {k: entry(k, self.derivation) for k in self.fields}
        for k, v in self.fields.items():
            if isinstance(v, dict) and "category" in v:
                parent = self.field_derivation.get(k, self.derivation)
                d[k] = {**v, "provenance": {f: entry(f"{k}.{f}", parent) for f in v if f not in NESTED_IDENTITY}}
        if self.thrust_tables:
            d["thrust_tables"] = [dict(t, provenance={"source_id": self.source.id, "derivation": self.field_derivation.get("thrust_tables", self.derivation).value,
                                                      "retrieved_at": self.source.retrieved_at.isoformat()}) for t in self.thrust_tables]
            prov["thrust_tables"] = {"source_id": self.source.id, "derivation": self.field_derivation.get("thrust_tables", self.derivation).value,
                                     "retrieved_at": self.source.retrieved_at.isoformat()}
        d["provenance"] = prov
        d["datasheet_url"] = self.source.url
        notes = list(self.notes)
        if self.unmapped:
            notes.append("unmapped fields: " + json.dumps(self.unmapped)[:500])
        if notes:
            d["notes"] = "; ".join(notes)
        return d


def make_source(url: str, publisher: str, publisher_class: PublisherClass, licence: Licence = Licence.UNKNOWN,
                title: str | None = None, retrieved_at: date | None = None) -> Source:
    sid = "src-" + hashlib.sha1(url.encode()).hexdigest()[:10]
    return Source(id=sid, url=url, publisher=publisher, publisher_class=publisher_class, licence=licence,
                  retrieved_at=retrieved_at or date.today(), title=title)


def utc_iso(moment: datetime) -> str:
    """`moment` in UTC as ISO 8601 to the second ('2026-11-08T10:15:00+00:00'); a naive time is taken as UTC."""
    aware = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    return aware.isoformat(timespec="seconds")


def parse_written_at(value: object) -> datetime | None:
    """A candidates file's `written_at` as an aware UTC time (a naive one is taken as UTC); None when the file states none.
    Raises ValueError for text that is not an ISO 8601 time."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError(f"written_at is not text: {value!r}")
    moment = datetime.fromisoformat(value)
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def write_candidates(records: list[CandidateRecord], out_path: str | Path, written_at: datetime | None = None) -> None:
    """Write `{"written_at": ..., "sources": [...], "components": [...]}`. `written_at` is when the file was written (UTC, ISO
    8601 to the second; now unless given), so promote can tell a later parse of a document from an earlier one (CAT-041). The
    sources travel with the records, so `promote` and the API upload register them before the sourced gate runs (a record whose
    source is unknown is unsourced by definition). Readers also accept the older bare list and files without `written_at`."""
    out: list[dict] = []
    sources: dict[str, dict] = {}
    for r in records:
        d = r.to_component_dict()
        if r.capture:
            d["capture"] = {"url": r.capture.url, "sha256": r.capture.sha256, "path": r.capture.path, "fetched_at": r.capture.fetched_at.isoformat()}
        if r.source is not None:
            sources[r.source.id] = r.source.model_dump(mode="json")
        out.append(d)
    stamp = utc_iso(written_at if written_at is not None else datetime.now(UTC))
    Path(out_path).write_text(json.dumps({"written_at": stamp, "sources": list(sources.values()), "components": out}, indent=1))


@dataclass
class CandidatesFile:
    """One candidates file as read: its name, the `written_at` it states (as written, and parsed: None when absent or not an
    ISO 8601 time), its sources and its component dicts."""

    name: str
    written_at_text: str | None
    written_at: datetime | None
    sources: list[Source]
    components: list[dict]


def read_candidates_file(path: str | Path) -> CandidatesFile:
    """A candidates file in either format (`write_candidates`, or the older bare list, which states no `written_at`)."""
    data = json.loads(Path(path).read_text())
    if isinstance(data, list):
        items = data
        srcs = [d["source"] for d in items if isinstance(d.get("source"), dict)]
        stated = None
    else:
        items = data.get("components", [])
        srcs = list(data.get("sources", [])) + ([data["source"]] if data.get("source") else [])
        stated = data.get("written_at")
    try:
        written = parse_written_at(stated)
    except ValueError:
        written = None
    return CandidatesFile(name=Path(path).name, written_at_text=None if stated is None else str(stated), written_at=written,
                          sources=[Source.model_validate(s) for s in srcs], components=items)


def read_candidates(path: str | Path) -> tuple[list[Source], list[dict]]:
    """(sources, component dicts) from a candidates file in either format."""
    f = read_candidates_file(path)
    return f.sources, f.components
