"""Ingestion contract: every extractor returns candidate records with provenance and the
raw material it read, so a number can always be traced back to the saved page.

Scrapers run on KRC machines (DECISIONS.md §6). The sandbox that built this code
cannot reach manufacturer or store sites, so every extractor is tested on sample
files under tests/fixtures/ingest/.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from ...schema.provenance import Derivation, Licence, PublisherClass, Source


@dataclass
class RawCapture:
    """What was fetched, saved verbatim next to the parsed output."""

    url: str
    fetched_at: date
    content_type: str
    sha256: str
    path: str  # where the raw bytes were saved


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
    field_note: dict[str, str] = field(default_factory=dict)  # a field's provenance note: how a computed value was obtained
    thrust_tables: list[dict] = field(default_factory=list)
    unmapped: dict[str, str] = field(default_factory=dict)
    source: Source | None = None
    capture: RawCapture | None = None
    notes: list[str] = field(default_factory=list)
    variant: str | None = None  # the variant this record describes, as its page prints it ('Aluminum Case'; `fetch.ingest_variants`); None for a whole part

    def component_id(self) -> str:
        h = hashlib.sha1(f"{self.brand}|{self.mpn}".lower().encode()).hexdigest()[:8].upper()
        cat = {"motor": "MOT", "propeller": "PRP", "battery": "BAT", "esc": "ESC", "flight_controller": "FC", "stack": "STK",
               "frame": "FRM", "receiver": "RX", "vtx": "VTX", "camera": "CAM", "antenna": "ANT", "fibre_kit": "FIB",
               "compute": "CMP", "sensor": "SEN", "gps": "GPS", "release": "REL", "pdb": "PDB", "radio": "RAD",
               "goggles": "GOG", "ground_computer": "GC", "charger": "CHG", "misc": "MSC", "powertrain": "PWT", "tool": "TOL",
               "regulator": "REG"}[self.category]
        return f"RF-{cat}-{h}"

    def to_component_dict(self) -> dict:
        """Catalogue record with per-field provenance pointing at this record's source; a computed field also carries what it was
        derived from and the note that says how. Its notes are the parser's notes (a citation the publisher asks for, a fallback or
        substitution it named) followed by the unmapped fields."""
        if self.source is None:
            raise ValueError("candidate has no source")
        d: dict = {"id": self.component_id(), "category": self.category, "brand": self.brand, "mpn": self.mpn, "name": self.name}
        d.update(self.fields)
        prov: dict[str, dict] = {}
        for k in self.fields:
            entry: dict = {"source_id": self.source.id, "derivation": self.field_derivation.get(k, self.derivation).value,
                           "retrieved_at": self.source.retrieved_at.isoformat()}
            if self.field_derived_from.get(k):
                entry["derived_from"] = list(self.field_derived_from[k])
            if self.field_note.get(k):
                entry["note"] = self.field_note[k]
            prov[k] = entry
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


def save_capture(raw_dir: str | Path, url: str, content: bytes, content_type: str) -> RawCapture:
    """Save the fetched bytes verbatim; the parsed JSON will reference this file."""
    p = Path(raw_dir)
    p.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256(content).hexdigest()
    ext = {"text/html": "html", "application/pdf": "pdf", "text/plain": "txt", "image/png": "png", "image/jpeg": "jpg"}.get(content_type.split(";")[0], "bin")
    path = p / f"{sha[:16]}.{ext}"
    path.write_bytes(content)
    return RawCapture(url=url, fetched_at=date.today(), content_type=content_type, sha256=sha, path=str(path))


def write_candidates(records: list[CandidateRecord], out_path: str | Path) -> None:
    """Write `{"sources": [...], "components": [...]}`: the sources travel with the records, so `promote` and the API upload
    register them before the sourced gate runs (a record whose source is unknown is unsourced by definition). Readers also
    accept the older bare list."""
    out: list[dict] = []
    sources: dict[str, dict] = {}
    for r in records:
        d = r.to_component_dict()
        if r.capture:
            d["capture"] = {"url": r.capture.url, "sha256": r.capture.sha256, "path": r.capture.path, "fetched_at": r.capture.fetched_at.isoformat()}
        if r.source is not None:
            sources[r.source.id] = r.source.model_dump(mode="json")
        out.append(d)
    Path(out_path).write_text(json.dumps({"sources": list(sources.values()), "components": out}, indent=1))


def read_candidates(path: str | Path) -> tuple[list[Source], list[dict]]:
    """(sources, component dicts) from a candidates file in either format."""
    data = json.loads(Path(path).read_text())
    if isinstance(data, list):
        items = data
        srcs = [d["source"] for d in items if isinstance(d.get("source"), dict)]
    else:
        items = data.get("components", [])
        srcs = list(data.get("sources", [])) + ([data["source"]] if data.get("source") else [])
    return [Source.model_validate(s) for s in srcs], items
