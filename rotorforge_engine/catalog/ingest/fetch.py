"""Turn a saved capture into a candidate record.

The engine never opens the network (SCR-006): fetching, pacing, robots and the access register live in
`rotorforge_scrape.http` (`HttpFetcher`, `fetch_and_ingest`), which hands captures to `ingest_capture` here.
`python -m rotorforge_engine.catalog.ingest.cli file` ingests a capture already on disk.
"""
from __future__ import annotations

from ...schema.provenance import Derivation, Licence, PublisherClass
from .apc_dat import parse_per3, prop_from_filename
from .base import CandidateRecord, RawCapture, make_source
from .html_tables import parse_component_page
from .pdf_tables import parse_pdf


def ingest_capture(cap: RawCapture, content: bytes, category: str, brand: str, mpn: str, publisher: str,
                   publisher_class: PublisherClass, licence: Licence = Licence.UNKNOWN, name: str | None = None) -> CandidateRecord:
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
    return rec
