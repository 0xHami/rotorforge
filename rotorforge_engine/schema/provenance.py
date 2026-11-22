"""Provenance: where every number comes from and how it was derived.

Every spec field in the catalogue carries one `FieldProvenance`. A component is
"sourced" only when every non-null spec field has provenance from a reliable
publisher class. Unsourced values never take part in a build (DECISIONS.md §6).
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class PublisherClass(str, Enum):
    """Who published the number. This, not the file format, decides reliability."""

    MANUFACTURER = "manufacturer"  # the manufacturer's own documentation, any format
    PRO_DATABASE = "professional_database"  # eCalc, miniquadtestbench, APC, UIUC ...
    FIRMWARE_PROJECT = "firmware_project"  # Betaflight targets, ArduPilot / PX4 hardware docs
    MEASURED_INHOUSE = "measured_inhouse"  # KRC thrust stand (future)
    UNSOURCED = "unsourced"  # candidate only (e.g. migrated from the contractor's files)


class Derivation(str, Enum):
    """How the value was obtained from the source."""

    STATED = "stated"  # copied from text or an HTML/PDF table as published
    PARSED_HTML = "parsed_html"
    PARSED_MARKDOWN = "parsed_markdown"  # a page's Markdown rendering, e.g. GitBook's <path>.md (CAT-031)
    PARSED_PDF = "parsed_pdf"
    PARSED_DAT = "parsed_dat"  # e.g. APC PER3 files
    EXTRACTED_IMAGE = "extracted_image"  # OCR / vision from a published image
    READ_CALCULATOR = "read_calculator"  # read from a calculator UI (eCalc)
    COMPUTED = "computed"  # derived by the engine from other sourced fields
    MEASURED = "measured"
    MIGRATED_UNSOURCED = "migrated_unsourced"  # from the contractor's files; must be re-sourced


class Licence(str, Enum):
    COMMERCIAL_OK = "commercial_ok"
    PRIVATE_USE = "private_use"  # e.g. eCalc under private use; cannot ship in a public product
    UNKNOWN = "unknown"


RELIABLE_CLASSES = {
    PublisherClass.MANUFACTURER,
    PublisherClass.PRO_DATABASE,
    PublisherClass.FIRMWARE_PROJECT,
    PublisherClass.MEASURED_INHOUSE,
}


class AccessRoute(str, Enum):
    """How the source is actually reached (docs/ACQUISITION.md)."""

    API = "api"
    STRUCTURED = "structured"  # sitemap, Shopify products.json, JSON-LD
    HTTP = "http"
    BROWSER = "browser"  # undetected-chromedriver session
    MANUAL_CAPTURE = "manual_capture"  # a person saved the page; URL recorded


class CostClass(str, Enum):
    """Anything but FREE is flagged in the access and cost register (owner's instruction: pay for reliability, flag it)."""

    FREE = "free"
    ACCOUNT_REQUIRED = "account_required"
    MEMBERSHIP = "membership"
    PAID_API = "paid_api"
    PAID_DATA = "paid_data"
    PAID_PROXY = "paid_proxy"


class Terms(str, Enum):
    PERMITS = "permits"
    SILENT = "silent"
    API_ONLY = "api_only"
    PROHIBITS_AUTOMATION = "prohibits_automation"
    UNKNOWN = "unknown"  # no bulk fetch until read


class RobotsState(str, Enum):
    ALLOWED = "allowed"
    DISALLOWED = "disallowed"
    NONE = "none"  # no robots.txt


class Source(BaseModel):
    """One published document / page / dataset."""

    id: str = Field(..., description="Stable id, e.g. 'src-tmotor-mn6007ii-kv160-page'")
    url: str
    publisher: str = Field(..., description="e.g. 'T-Motor', 'eCalc', 'APC Propellers'")
    publisher_class: PublisherClass
    licence: Licence = Licence.UNKNOWN
    retrieved_at: date
    title: str | None = None
    note: str | None = None
    # --- access and cost register (DAT-025; decided in docs/SOURCES.md, enforced by rotorforge_scrape.access) ---
    access: AccessRoute | None = Field(None, description="Route used to reach this source.")
    cost: CostClass = Field(CostClass.FREE, description="Cost class; anything but 'free' is flagged.")
    cost_note: str | None = Field(None, description="The publisher's own price basis, never an invented figure.")
    terms: Terms = Field(Terms.UNKNOWN, description="What the publisher's terms say about automated access.")
    robots: RobotsState | None = Field(None, description="robots.txt verdict for our user agent at the last check.")
    robots_override: dict | None = Field(None, description="The owner's recorded exception: {by, date, reason}; absent = obey robots.")

    @property
    def is_paid(self) -> bool:
        return self.cost != CostClass.FREE

    @property
    def is_synthetic(self) -> bool:
        """The synthetic test fixture's source (tests/fixtures/synthetic_catalogue.py), by its id or its publisher's marker: test data,
        classed manufacturer so the engine's tests can build on it, and never a source of a part the service takes or serves (CAT-052)."""
        return self.id == SYNTHETIC_SOURCE_ID or self.publisher.strip().upper().startswith(SYNTHETIC_PUBLISHER_PREFIX)


# the one source every synthetic fixture record cites (tests/fixtures/synthetic_catalogue.py), named so it can never pass for a maker's
SYNTHETIC_SOURCE_ID = "src-synthetic-fixture"
SYNTHETIC_PUBLISHER_PREFIX = "SYNTHETIC"


def cited_source_ids(record: Any) -> set[str]:
    """Every source id a component record cites, read off its JSON form (a dict as candidates files and uploads carry it, or a component's
    `model_dump`): each `source_id` in its field provenance, in its thrust tables' and in the records nested in it (a stack's flight
    controller and ESC, a powertrain's motor, ESC and propeller)."""
    found: set[str] = set()
    todo: list[Any] = [record]
    while todo:
        item = todo.pop()
        if isinstance(item, dict):
            sid = item.get("source_id")
            if isinstance(sid, str):
                found.add(sid)
            todo.extend(item.values())
        elif isinstance(item, list | tuple):
            todo.extend(item)
    return found


def synthetic_citations(record: Any, sources: Mapping[str, Source]) -> list[str]:
    """The synthetic test fixture's sources a record cites (`cited_source_ids`): the fixture's id, or a source in `sources` whose marker
    says so (`Source.is_synthetic`), in order; [] when it cites none."""
    return sorted(sid for sid in cited_source_ids(record) if sid == SYNTHETIC_SOURCE_ID or (sid in sources and sources[sid].is_synthetic))


class FieldProvenance(BaseModel):
    """Provenance of one field value."""

    source_id: str
    derivation: Derivation
    retrieved_at: date | None = None
    note: str | None = None
    # When a value is computed from other fields, list them so the chain is auditable.
    derived_from: list[str] = Field(default_factory=list)


# Relative 1-sigma uncertainty applied to *performance* numbers (thrust, current,
# power, capacity) by publisher class and derivation. Dimensional and rating fields are
# treated as exact. These feed the Monte Carlo confidence (DECISIONS.md §3).
_BASE_UNCERTAINTY: dict[PublisherClass, float] = {
    PublisherClass.MEASURED_INHOUSE: 0.03,
    PublisherClass.PRO_DATABASE: 0.05,
    PublisherClass.MANUFACTURER: 0.08,
    PublisherClass.FIRMWARE_PROJECT: 0.0,
    PublisherClass.UNSOURCED: 1.0,  # never used in a build; sentinel
}

_DERIVATION_PENALTY: dict[Derivation, float] = {
    Derivation.STATED: 0.0,
    Derivation.PARSED_HTML: 0.0,
    Derivation.PARSED_MARKDOWN: 0.0,
    Derivation.PARSED_PDF: 0.0,
    Derivation.PARSED_DAT: 0.0,
    Derivation.MEASURED: 0.0,
    Derivation.EXTRACTED_IMAGE: 0.02,
    Derivation.READ_CALCULATOR: 0.03,
    Derivation.COMPUTED: 0.02,
    Derivation.MIGRATED_UNSOURCED: 1.0,
}


def relative_uncertainty(publisher_class: PublisherClass, derivation: Derivation) -> float:
    """1-sigma relative uncertainty for a performance figure with this provenance."""
    base = _BASE_UNCERTAINTY[publisher_class]
    if base >= 1.0:
        return 1.0
    return min(0.5, base + _DERIVATION_PENALTY[derivation])


def is_reliable(publisher_class: PublisherClass) -> bool:
    return publisher_class in RELIABLE_CLASSES
