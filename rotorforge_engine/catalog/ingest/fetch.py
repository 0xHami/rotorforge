"""Fetch a page or file, save the raw bytes, and extract a candidate record.

Runs on KRC machines. Polite by default (one request at a time, identifiable
user agent, a delay between calls). Use `python -m rotorforge_engine.catalog.ingest.cli`.
"""
from __future__ import annotations

import time
from pathlib import Path

from ...schema.provenance import Derivation, Licence, PublisherClass
from .apc_dat import parse_per3, prop_from_filename
from .base import CandidateRecord, RawCapture, make_source, save_capture
from .html_tables import parse_component_page
from .pdf_tables import parse_pdf

UA = "Rotorforge/0.1 (+kohihamed3@gmail.com; catalogue research)"


def fetch_bytes(url: str, delay_s: float = 3.0) -> tuple[bytes, str]:
    """One GET with the descriptive user agent after `delay_s` seconds (17 §17.4 pacing). The access register is checked by the
    caller (`check_access`), so this function never runs for a host the register refuses."""
    try:
        import requests
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install requests") from e
    time.sleep(delay_s)
    r = requests.get(url, headers={"User-Agent": UA}, timeout=60)
    r.raise_for_status()
    return r.content, r.headers.get("content-type", "application/octet-stream")


def ingest_url(url: str, category: str, brand: str, mpn: str, publisher: str, publisher_class: PublisherClass,
               raw_dir: str | Path, licence: Licence = Licence.UNKNOWN, name: str | None = None, delay_s: float = 1.0) -> CandidateRecord:
    content, ctype = fetch_bytes(url, delay_s)
    cap = save_capture(raw_dir, url, content, ctype)
    return ingest_capture(cap, content, category, brand, mpn, publisher, publisher_class, licence, name)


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
