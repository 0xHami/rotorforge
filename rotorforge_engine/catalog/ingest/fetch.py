"""Turn a saved capture into a candidate record.

The engine never opens the network (SCR-006): fetching, pacing, robots and the access register live in
`rotorforge_scrape.http` (`HttpFetcher`, `fetch_and_ingest`), which hands captures to `ingest_capture` here.
`python -m rotorforge_engine.catalog.ingest.cli file` ingests a capture already on disk.

Image route (CAT-012): a page whose tables are pictures hands the saved images to `ingest_capture` with a transcriber
callable (`image_table.transcribe_image` behind the Anthropic key); the tables and spec fields read from them carry
derivation `extracted_image`. Without a transcriber the record is held with the reason in its notes.

Markdown route (CAT-031): a Markdown capture goes to `markdown_specs.parse_markdown_page` (derivation `parsed_markdown`); a field
it works out from stated figures carries derivation `computed` with `derived_from` and a note in its provenance. A page that states
fields per variant gives one record per variant through `ingest_variants`; a document that page links (a datasheet) speaks of the
whole part and is read once per variant through `for_variants`, so its figures land on the variants' component ids.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from ...schema.provenance import Derivation, Licence, PublisherClass
from .apc_dat import parse_per3, prop_from_filename
from .base import CandidateRecord, RawCapture, make_source
from .html_tables import parse_component_page
from .image_table import specs_to_raw, to_schema_tables
from .markdown_specs import MarkdownPage, is_markdown, parse_markdown_page
from .normalise import normalise_record
from .pdf_tables import parse_pdf

Transcriber = Callable[[str | Path], dict]
HELD_PREFIX = "held: "


def ingest_capture(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str,
                   publisher_class: PublisherClass, licence: Licence = Licence.UNKNOWN, name: str | None = None,
                   table_images: Sequence[str | Path] = (), transcriber: Transcriber | None = None) -> CandidateRecord:
    """One capture -> one candidate through the parser its content type names (PDF, Markdown, APC .dat, else HTML).

    `table_images` are the saved pictures of the page's tables and spec blocks (the adapter found them, the fetcher saved
    them); they are read only when the HTML carried no thrust table, through `transcriber(path) -> dict` in the shape
    `image_table.PROMPT` asks for. Without a transcriber the record is held: a note starting with `held:` says why.

    A Markdown page that states fields per variant gives here the record of the part without them: their statements stay in
    unmapped and a note names the variants. `ingest_variants` gives one record per variant."""
    return _ingest(cap, content, category, brand, mpn, publisher, publisher_class, licence, name, table_images, transcriber)[0]


def _variant_note(page: MarkdownPage) -> str:
    """The part record's note on a page that states fields per variant."""
    stated = sorted({f for var in page.variants.values() for f in var.fields})
    return f"the page states {', '.join(stated)} per variant ({', '.join(page.variants)}): one record per variant; not read for the part, the statements kept in unmapped"


def ingest_variants(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str,
                    publisher_class: PublisherClass, licence: Licence = Licence.UNKNOWN, name: str | None = None) -> list[CandidateRecord]:
    """One candidate per variant when the capture is a Markdown page that states fields per variant (`markdown_specs.normalise_statements`:
    'Weight (Aluminum Case): 59.3g' and 'Weight (Plastic Case): 34.6g'), else the one record `ingest_capture` gives (a page with one
    weight gives one record). Each variant's record carries the page's shared fields and its own; its MPN and name are the part's followed
    by the variant as printed, in brackets ('PIXHAWK-6C (Aluminum Case)', 'Pixhawk 6C (Aluminum Case)'), so each has its own component
    id, and `variant` names the variant; source and capture are the page's. Its notes are the page's, then one that starts with the
    variant key ('variant: Aluminum Case') and names the statements read for it. A statement read for any variant leaves the variant
    records' unmapped (each figure sits on the record it describes); every other statement stays."""
    base, page = _ingest(cap, content, category, brand, mpn, publisher, publisher_class, licence, name)
    if page is None or not page.variants:
        return [base]
    part_note = _variant_note(page)
    stated = sorted({f for var in page.variants.values() for f in var.fields})
    read = {k for var in page.variants.values() for said in var.read_from.values() for k, _ in said}
    out: list[CandidateRecord] = []
    for label, var in page.variants.items():
        said = list(dict.fromkeys(s for f in sorted(var.read_from) for s in var.read_from[f]))
        note = (f"variant: {label} (the page states {', '.join(stated)} per variant: {', '.join(page.variants)}); read for it: "
                + ("; ".join(f"'{k}: {v}'" for k, v in said) or "nothing, its statements disagree") + "; every other field is the page's statement for all variants")
        out.append(CandidateRecord(
            category=category, brand=brand, mpn=f"{mpn} ({label})", name=f"{base.name} ({label})", fields={**base.fields, **var.fields},
            derivation=base.derivation, field_derivation=dict(base.field_derivation), field_derived_from={f: list(d) for f, d in base.field_derived_from.items()},
            field_note=dict(base.field_note), thrust_tables=[dict(t) for t in base.thrust_tables], unmapped={k: v for k, v in base.unmapped.items() if k not in read},
            source=base.source, capture=cap, notes=[n for n in base.notes if n != part_note] + [note], variant=label))
    return out


def variant_names(recs: Sequence[CandidateRecord]) -> list[dict[str, str]]:
    """The variants a page's records describe, in page order, in the form the spec refresh files them with the documents the page links
    (`for_variants`): [{'variant': 'Aluminum Case', 'mpn': 'PIXHAWK-6C (Aluminum Case)', 'name': 'Pixhawk 6C (Aluminum Case)'}, ...].
    Empty when the page gave records of whole parts."""
    return [{"variant": r.variant, "mpn": r.mpn, "name": r.name} for r in recs if r.variant]


def for_variants(rec: CandidateRecord, variants: Sequence[Mapping[str, str]], page_url: str | None = None) -> list[CandidateRecord]:
    """A document's record once per variant of the part, for a document linked from a page that states fields per variant (a datasheet
    linked from the Pixhawk 6C page, which states the mass per case); `variants` are that page's (`variant_names`). Each copy takes the
    variant's MPN and name, so the document's figures land on that variant's component id beside the page's record of it, and keeps every
    field, unmapped statement and thrust table the document gives, with its source, capture and derivations: the document states them for
    the whole part, so for every variant alike, and where a variant's own figure differs, merging the records flags the source conflict.
    Its notes are the document's, then one that starts with the variant key. A record that already describes one variant, or no
    variants, gives the record alone."""
    if rec.variant is not None or not variants:
        return [rec]
    labels = ", ".join(v["variant"] for v in variants)
    page = f"the page that links this document, {page_url}," if page_url else "the page that links this document"
    whole = "every field is this document's statement for the whole part, the same for all variants"
    return [replace(rec, mpn=v["mpn"], name=v["name"], variant=v["variant"], fields=dict(rec.fields), field_derivation=dict(rec.field_derivation),
                    field_derived_from={f: list(d) for f, d in rec.field_derived_from.items()}, field_note=dict(rec.field_note),
                    thrust_tables=[dict(t) for t in rec.thrust_tables], unmapped=dict(rec.unmapped),
                    notes=[*rec.notes, f"variant: {v['variant']} ({page} states fields per variant: {labels}); {whole}"])
            for v in variants]


def _ingest(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str, publisher_class: PublisherClass,
            licence: Licence = Licence.UNKNOWN, name: str | None = None, table_images: Sequence[str | Path] = (),
            transcriber: Transcriber | None = None) -> tuple[CandidateRecord, MarkdownPage | None]:
    """`ingest_capture`'s record, with what the Markdown parser read when the capture is Markdown (None otherwise)."""
    src = make_source(cap.url, publisher, publisher_class, licence, retrieved_at=cap.fetched_at)
    rec = CandidateRecord(category=category, brand=brand, mpn=mpn, name=name or f"{brand} {mpn}", source=src, capture=cap)
    ct = cap.content_type.split(";")[0]
    page: MarkdownPage | None = None
    if ct == "application/pdf" or cap.path.endswith(".pdf"):
        fields, unmapped, tables, pdf_notes = parse_pdf(cap.path, category)
        rec.notes += pdf_notes
        rec.derivation = Derivation.PARSED_PDF
    elif is_markdown(cap.content_type, cap.url, cap.path):
        page = parse_markdown_page(content.decode("utf-8", "replace"), category, brand, mpn, name)
        fields, unmapped, tables = page.fields, page.unmapped, page.tables
        rec.notes += page.notes
        if page.variants:
            rec.notes.append(_variant_note(page))
        rec.derivation = Derivation.PARSED_MARKDOWN
        for f, (derived_from, how) in page.computed.items():  # worked out from stated figures: derivation computed, with what and how
            rec.field_derivation[f] = Derivation.COMPUTED
            rec.field_derived_from[f] = derived_from
            rec.field_note[f] = how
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
    return rec, page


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
