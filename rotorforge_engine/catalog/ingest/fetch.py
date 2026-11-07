"""Turn a saved capture into a candidate record.

The engine never opens the network (SCR-006): fetching, pacing, robots and the access register live in
`rotorforge_scrape.http` (`HttpFetcher`, `fetch_and_ingest`), which hands captures to `ingest_capture` here.
`python -m rotorforge_engine.catalog.ingest.cli file` ingests a capture already on disk.

Image route (CAT-012): a page whose tables are pictures hands the saved images to `ingest_capture` with a transcriber
callable (`image_table.transcribe_image` behind the Anthropic key); the tables and spec fields read from them carry
derivation `extracted_image`. Without a transcriber the record is held with the reason in its notes.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from ...schema.provenance import Derivation, Licence, PublisherClass
from .apc_dat import parse_per3, prop_from_filename
from .base import CandidateRecord, RawCapture, make_source
from .html_tables import parse_component_page
from .image_table import specs_to_raw, to_schema_tables
from .normalise import normalise_record
from .pdf_tables import parse_pdf

Transcriber = Callable[[str | Path], dict]
HELD_PREFIX = "held: "


def ingest_capture(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str,
                   publisher_class: PublisherClass, licence: Licence = Licence.UNKNOWN, name: str | None = None,
                   table_images: Sequence[str | Path] = (), transcriber: Transcriber | None = None) -> CandidateRecord:
    """One capture -> one candidate through the parser its content type names (PDF, APC .dat, else HTML).

    `table_images` are the saved pictures of the page's tables and spec blocks (the adapter found them, the fetcher saved
    them); they are read only when the HTML carried no thrust table, through `transcriber(path) -> dict` in the shape
    `image_table.PROMPT` asks for. Without a transcriber the record is held: a note starting with `held:` says why."""
    src = make_source(cap.url, publisher, publisher_class, licence, retrieved_at=cap.fetched_at)
    rec = CandidateRecord(category=category, brand=brand, mpn=mpn, name=name or f"{brand} {mpn}", source=src, capture=cap)
    ct = cap.content_type.split(";")[0]
    if ct == "application/pdf" or cap.path.endswith(".pdf"):
        fields, unmapped, tables, pdf_notes = parse_pdf(cap.path, category)
        rec.notes += pdf_notes
        rec.derivation = Derivation.PARSED_PDF
    elif cap.path.endswith(".dat"):
        d = parse_per3(content.decode("utf-8", "replace"))
        fields, unmapped, tables = {}, {}, []
        pf = prop_from_filename(cap.url)
        if pf:
            fields["diameter_in"], fields["pitch_in"] = pf[0], pf[1]
        if d["ct0"] and d["cp0"]:
            fields["ct0"], fields["cp0"] = d["ct0"], d["cp0"]
            rec.notes.append(f"APC static coefficients from {d['blocks']} RPM blocks, spread ct {d['ct_spread']:.2f} cp {d['cp_spread']:.2f}")
        rec.derivation = Derivation.PARSED_DAT
    else:
        html = content.decode("utf-8", "replace")
        fields, unmapped, tables = parse_component_page(html, category, brand, mpn, name)
        rec.derivation = Derivation.PARSED_HTML
    rec.fields = fields
    rec.unmapped = unmapped
    rec.thrust_tables = tables
    if table_images:
        _read_images(rec, table_images, transcriber)
    return rec


def _read_images(rec: CandidateRecord, images: Sequence[str | Path], transcriber: Transcriber | None) -> None:
    """Tables and spec fields from the page's pictures, derivation extracted_image; HTML tables already read win."""
    if rec.thrust_tables:
        rec.notes.append(f"{len(images)} table images not transcribed: the page carries its thrust tables as HTML")
        return
    if transcriber is None:
        rec.notes.append(f"{HELD_PREFIX}{len(images)} table images need the gated image transcription (ANTHROPIC_API_KEY, docs/SOURCES.md anthropic_api)")
        return
    tables: list[dict] = []
    read_fields: list[str] = []
    for path in images:
        tr = transcriber(path)
        tables += to_schema_tables(tr)
        spec_fields, _ = normalise_record(specs_to_raw(tr), rec.category)
        for k, v in spec_fields.items():
            if k not in rec.fields:
                rec.fields[k] = v
                rec.field_derivation[k] = Derivation.EXTRACTED_IMAGE
                read_fields.append(k)
    if tables:
        rec.thrust_tables = tables
        rec.field_derivation["thrust_tables"] = Derivation.EXTRACTED_IMAGE
    rec.notes.append(f"transcribed {len(images)} images (extracted_image): {len(tables)} thrust tables, spec fields {', '.join(read_fields) or 'none'}")


def is_held(rec: CandidateRecord) -> str | None:
    """The reason a record is held (its `held:` note), or None when it may be written as a candidate."""
    for n in rec.notes:
        if n.startswith(HELD_PREFIX):
            return n[len(HELD_PREFIX):]
    return None
