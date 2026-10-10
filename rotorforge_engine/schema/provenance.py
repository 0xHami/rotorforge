"""Provenance: where every number comes from and how it was derived.

Every spec field in the catalogue carries one `FieldProvenance`. A component is
"sourced" only when every non-null spec field has provenance from a reliable
publisher class. Unsourced values never take part in a build (DECISIONS.md §5).
"""
from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class PublisherClass(str, Enum):
    """Who published the number. This, not the file format, decides reliability."""

    MANUFACTURER = "manufacturer"  # the manufacturer's own documentation, any format
    PRO_DATABASE = "professional_database"  # eCalc, Tyto, miniquadtestbench, APC, UIUC ...
    FIRMWARE_PROJECT = "firmware_project"  # Betaflight targets, ArduPilot / PX4 hardware docs
    MEASURED_INHOUSE = "measured_inhouse"  # KRC thrust stand (future)
    UNSOURCED = "unsourced"  # candidate only (e.g. migrated from the contractor's files)


class Derivation(str, Enum):
    """How the value was obtained from the source."""

    STATED = "stated"  # copied from text or an HTML/PDF table as published
    PARSED_HTML = "parsed_html"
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
# treated as exact. These feed the Monte Carlo confidence (DECISIONS.md §2).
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
