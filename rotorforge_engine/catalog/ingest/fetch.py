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

Derived values (CAT-026, CAT-027): after parsing, on every route, `normalise.derive_fields` adds what the record's typed values do
not state but its raw pairs or the manufacturer's title do (a propeller's size printed in its size line or in the title, one
propeller's mass from a weight of several, its pack count; a battery's chemistry). Each such field is filed with derivation `stated`
(copied as printed from the size line or the title) or `computed` (worked out), and a note saying from what goes to the field's
provenance and the record's notes. A propeller's diameter, pitch or blade count on which the typed lines (the HTML route hands over
the pairs they were typed from), the size lines and the title disagree beyond the rounding of their printed figures is left out: a
typed value is withdrawn, its raw pairs go back among the unmapped pairs, and the record's notes name every statement.
KV variants (CAT-033, CAT-040): `ingest_capture_variants` (and `ingest_variants`, for an HTML capture) gives one record per KV for a
page that lists several KV variants: a page that gives each KV its own spec block, test-table label or load-test section
(`html_tables.parse_variants`) one record per KV with its own rows and thrust tables, a motor page whose lines list a value per KV
('KV: 1855KV / 2755KV', `normalise.split_kv_variants`) one record per KV with its own values and the shared ones.

APC route (CAT-052): a capture whose URL ends in '.dat' goes to `apc_dat.read_per3`, whatever name the capture store gave the saved file
(a .dat served as text/plain is saved as .txt): the diameter and pitch as the file's header prints them, checked against the URL's file
name, which drops the decimal points; a header and a name that disagree hold the record; a blade count only where a header line states one.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from ...schema.provenance import Derivation, Licence, PublisherClass
from .apc_dat import read_per3
from .base import CandidateRecord, RawCapture, make_source
from .html_tables import HELD_PREFIX, name_kv, parse_component_page, parse_variants, with_kv
from .image_table import specs_to_raw, to_schema_tables
from .markdown_specs import MarkdownPage, is_markdown, parse_markdown_page
from .normalise import normalise_record
from .pdf_tables import parse_pdf

Transcriber = Callable[[str | Path], dict]


def capture_format(cap: RawCapture) -> str:
    """The parser a capture goes to: 'pdf' (its content type, or a file saved as .pdf), 'markdown' (`markdown_specs.is_markdown`), 'dat'
    (an APC performance file: a body that is not HTML at a URL, or saved under a path, ending in '.dat'), else 'html'. The URL decides
    a .dat file: the capture store names a saved file by its content type, so a .dat served as text/plain is saved as .txt."""
    ct = cap.content_type.split(";")[0].strip().lower()
    if ct == "application/pdf" or cap.path.endswith(".pdf"):
        return "pdf"
    if is_markdown(cap.content_type, cap.url, cap.path):
        return "markdown"
    if "html" not in ct and any(urlsplit(loc).path.lower().endswith(".dat") for loc in (cap.url, cap.path) if loc):
        return "dat"
    return "html"


def ingest_capture(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str,
                   publisher_class: PublisherClass, licence: Licence = Licence.UNKNOWN, name: str | None = None,
                   table_images: Sequence[str | Path] = (), transcriber: Transcriber | None = None) -> CandidateRecord:
    """One capture -> one candidate through the parser `capture_format` names (PDF, Markdown, APC .dat by the URL's suffix, else HTML).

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
    """One candidate per variant a page lists, else the one record `ingest_capture` gives: a Markdown page that states fields per
    variant gives one record per variant (`_markdown_variants`), an HTML page that lists several KV variants one record per KV
    (`ingest_capture_variants`); a PDF or an APC .dat gives the one record."""
    if cap.content_type.split(";")[0] == "application/pdf" or cap.path.endswith((".pdf", ".dat")):
        return [ingest_capture(cap, content, category, brand, mpn, publisher, publisher_class, licence, name)]
    if is_markdown(cap.content_type, cap.url, cap.path):
        return _markdown_variants(cap, content, category, brand, mpn, publisher, publisher_class, licence, name)
    return ingest_capture_variants(cap, content, category, brand, mpn, publisher, publisher_class, licence, name)


def _markdown_variants(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str,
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
    fmt = capture_format(cap)
    page: MarkdownPage | None = None
    typed_from: dict[str, str] | None = None  # the pairs the fields are typed from, where the parser keeps them (HTML)
    if fmt == "pdf":
        fields, unmapped, tables, pdf_notes = parse_pdf(cap.path, category)
        rec.notes += pdf_notes
        rec.derivation = Derivation.PARSED_PDF
    elif fmt == "markdown":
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
    elif fmt == "dat":  # an APC PER3 file: the size as its header prints it, checked against the URL's file name (CAT-052)
        reading = read_per3(content.decode("utf-8", "replace"), cap.url)
        fields, unmapped, tables = dict(reading.fields), {}, []
        rec.field_note.update(reading.field_note)
        rec.notes += reading.notes
        if reading.held:
            rec.notes.append(HELD_PREFIX + reading.held)
        rec.derivation = Derivation.PARSED_DAT
    else:
        html = content.decode("utf-8", "replace")
        worked: dict = {}
        typed_from = {}
        fields, unmapped, tables = parse_component_page(html, category, brand, mpn, name, notes=rec.notes, field_derivation=rec.field_derivation,
                                                        computed=worked, typed_from=typed_from)
        rec.derivation = Derivation.PARSED_HTML
        for f, (derived_from, how) in worked.items():  # worked out from stated figures (a combo's cell range): with what and how
            rec.field_derived_from[f] = list(derived_from)
            rec.field_note[f] = how
    rec.fields = fields
    rec.unmapped = unmapped
    rec.thrust_tables = tables
    if table_images:
        _read_images(rec, table_images, transcriber)
    from .normalise import split_kv_variants  # kept out of the import block, which other packages edit

    labels = split_kv_variants(rec.unmapped).labels
    if len(labels) > 1:
        rec.notes.append(f"the page lists {len(labels)} KV variants ({', '.join(labels)}): their KV and per-KV values stay raw on this one record")
    _derive(rec, name, typed_from)
    return rec, page


def _kv_variants(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str, publisher_class: PublisherClass,
                 licence: Licence = Licence.UNKNOWN, name: str | None = None) -> list[CandidateRecord] | None:
    """One candidate per KV variant an HTML page lists (`html_tables.parse_variants`): each with its own rows, thrust tables and notes,
    named by the record's MPN and name with the variant's KV in place of the one they state, or ' KV<n>' after them when they state
    none (`with_kv`: an SKU, a model code), and a note naming the row, test-table label or section that named the variant; each record's
    statements are then read as every record's are (`_derive`), under its own name. A page whose name states a KV none of its variants
    has gives the one held record `ingest_capture` gives (both sides named, never a silent pick); a page of one variant gives None."""
    variants = parse_variants(content.decode("utf-8", "replace"), category)
    kvs = [v.kv for v in variants if v.kv is not None]  # on a page of several, every variant is named by its KV
    named = name_kv(name, mpn)
    if len(variants) < 2 or len(kvs) != len(variants):
        return None
    if named is not None and named not in kvs:
        return [ingest_capture(cap, content, category, brand, mpn, publisher, publisher_class, licence, name)]
    src = make_source(cap.url, publisher, publisher_class, licence, retrieved_at=cap.fetched_at)
    listed = ", ".join(f"{kv:g}" for kv in kvs)
    out: list[CandidateRecord] = []
    for kv, v in zip(kvs, variants, strict=True):
        rec = CandidateRecord(category=category, brand=brand, mpn=with_kv(mpn, kv), name=with_kv(name or f"{brand} {mpn}", kv), source=src, capture=cap,
                              fields=v.fields, unmapped=v.unmapped, thrust_tables=v.tables, derivation=Derivation.PARSED_HTML)
        rec.field_derivation.update(v.field_derivation)
        for f, (derived_from, how) in (v.computed or {}).items():
            rec.field_derived_from[f] = list(derived_from)
            rec.field_note[f] = how
        rec.notes.append(f"one of {len(variants)} KV variants the page lists (KV {listed}): this record is KV {kv:g}, named by {v.named_by}, with its own rows "
                         f"and {len(v.tables)} thrust table(s)")
        rec.notes += v.notes
        _derive(rec, rec.name, v.pairs)
        out.append(rec)
    return out


def _derive(rec: CandidateRecord, name: str | None, typed_from: dict[str, str] | None = None) -> None:
    """Apply `derive_fields` to the record (`typed_from`: the pairs its fields were typed from, when the parser keeps them): a field on
    which the record's statements disagree leaves the record, with its derivation, inputs and note, and the raw pairs it was typed from
    go back among the unmapped pairs; the fields worked out join with their derivation and the note on each field's provenance; every
    note goes once into the record's notes; the raw pairs a worked-out field used leave `unmapped`; a record whose statements name two
    motors (a KV its own name names beside another the page states, `kv_name_conflict`) is held with the reason. A KV variant's own
    name ('iFlight XING2 2207 1855KV FPV Motor 2755KV') is the name checked, never the page's title it was cut from."""
    from .normalise import derive_fields, kv_name_conflict

    d = derive_fields(rec.category, rec.fields, rec.unmapped, name, typed_from)
    for f in d.left_out:
        rec.fields.pop(f, None)
        rec.field_derivation.pop(f, None)
        rec.field_derived_from.pop(f, None)
        rec.field_note.pop(f, None)
    rec.unmapped.update(d.restored)
    rec.fields.update(d.fields)
    rec.field_derivation.update(d.derivation)
    rec.field_note.update(d.notes)
    rec.notes += [n for n in dict.fromkeys([*d.left_out.values(), *d.notes.values()]) if n not in rec.notes]
    clash = kv_name_conflict(rec.fields.get("kv"), rec.name) if rec.category == "motor" else None
    if clash and HELD_PREFIX + clash not in rec.notes:
        rec.notes.append(HELD_PREFIX + clash)
    for k in d.used:
        rec.unmapped.pop(k, None)


def _is_html(cap: RawCapture) -> bool:
    """Whether `ingest_capture` reads the capture as HTML: no PDF, no APC .dat and no Markdown."""
    return not (cap.content_type.split(";")[0] == "application/pdf" or cap.path.endswith((".pdf", ".dat")) or is_markdown(cap.content_type, cap.url, cap.path))


def ingest_capture_variants(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str,
                            publisher_class: PublisherClass, licence: Licence = Licence.UNKNOWN, name: str | None = None) -> list[CandidateRecord]:
    """One record per KV variant for an HTML page that lists several, else the one record `ingest_capture` gives. A page that gives each
    KV its own spec block, test-table label or load-test section (`html_tables.parse_variants`) gives one record per KV with its own rows
    and thrust tables (`_kv_variants`). Else a page of a part in `KV_VARIANT_CATEGORIES` (a motor) whose lines list a value per KV ('KV:
    1855KV / 2755KV' with per-KV values, `split_kv_variants`) gives one record per KV: each carries the page's shared values and its own,
    typed as every HTML record's are (`html_tables.typed_fields`: its own 'Input Volts: 6S' is its cells, its own '24V' names no count and
    stays raw), its MPN and name suffixed with the KV as printed ('XING2 2207 1855KV'), and the same source and capture. Values that
    cannot be told apart stay raw on every record; thrust tables, which name no KV, are left off with a note. Any other capture is the
    one record `ingest_capture` gives."""
    from .html_tables import spec_pairs, typed_fields
    from .normalise import KV_VARIANT_CATEGORIES, split_kv_variants

    if _is_html(cap):
        by_kv = _kv_variants(cap, content, category, brand, mpn, publisher, publisher_class, licence, name)
        if by_kv is not None:
            return by_kv
    base = ingest_capture(cap, content, category, brand, mpn, publisher, publisher_class, licence, name)
    if category not in KV_VARIANT_CATEGORIES or base.derivation is not Derivation.PARSED_HTML:
        return [base]
    split = split_kv_variants(spec_pairs(content.decode("utf-8", "replace")))
    if len(split.labels) < 2:
        return [base]
    out: list[CandidateRecord] = []
    for label, own in zip(split.labels, split.own):
        pairs = {**split.shared, **own}
        said: list[str] = []
        typed: dict[str, str] = {}
        fields, unmapped = typed_fields(pairs, category, said, typed_from=typed)
        unmapped.update(split.unassigned)
        rec = CandidateRecord(category=category, brand=brand, mpn=mpn if label.lower() in mpn.lower() else f"{mpn} {label}",
                              name=f"{base.name} {label}", fields=fields, derivation=Derivation.PARSED_HTML, unmapped=unmapped, source=base.source, capture=cap)
        rec.notes.append(f"one of {len(split.labels)} KV variants on the page ({', '.join(split.labels)}): the values stated for {label} and the values the page states for all"
                         + (f", with {', '.join(sorted(split.unassigned))} not told apart per KV and kept raw" if split.unassigned else ""))
        rec.notes += said
        if base.thrust_tables:
            rec.notes.append(f"{len(base.thrust_tables)} thrust tables on the page name no KV: not filed on a variant")
        _derive(rec, name, typed)
        out.append(rec)
    return out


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
