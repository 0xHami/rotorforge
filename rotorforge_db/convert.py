"""Converters between the engine's Pydantic models and table rows, plus the component index values.

Pure functions, no session. They assume that the `listings`, `listing_history`, `sources` and
`failure_reports` tables name their columns exactly as the Pydantic models name their fields
(`Listing`, `Source`, `FailureReport`), and that enum fields are stored as their string values.
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from rotorforge_engine.schema import (
    ESC,
    PDB,
    Battery,
    ComponentBase,
    FailureReport,
    FlightController,
    Frame,
    Listing,
    Motor,
    Powertrain,
    Propeller,
    Regulator,
    Source,
    Stack,
    parse_component,
)

from .models import (
    ComponentRow,
    FailureReportRow,
    ListingHistoryRow,
    ListingRow,
    SourceRow,
)

LISTING_FIELDS: tuple[str, ...] = tuple(Listing.model_fields)
SOURCE_FIELDS: tuple[str, ...] = tuple(Source.model_fields)
FAILURE_REPORT_FIELDS: tuple[str, ...] = tuple(FailureReport.model_fields)
INDEX_COLUMNS: tuple[str, ...] = ("kv", "cells_min", "cells_max", "diameter_in", "wheelbase_mm", "arms", "capacity_mah", "cont_current_a")


# ----------------------------------------------------------------------------- time
def to_naive_utc(ts: datetime | date | None) -> datetime | None:
    """Normalise a timestamp to the stored form: naive UTC. A `date` becomes midnight UTC; an aware datetime is converted; None stays None."""
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts.astimezone(UTC).replace(tzinfo=None) if ts.tzinfo is not None else ts
    return datetime(ts.year, ts.month, ts.day)


def json_ready(obj: Any) -> dict[str, Any]:
    """A JSON-serialisable dict from a Pydantic model (`model_dump(mode="json")`) or a mapping (copied as is)."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    return dict(obj)


# ----------------------------------------------------------------------------- listings
def listing_values(listing: Listing) -> dict[str, Any]:
    """Column values for a `listings` / `listing_history` row: the JSON dump with the two date fields as `date` objects."""
    d = listing.model_dump(mode="json")
    d["retrieved_at"] = listing.retrieved_at
    d["fx_date"] = listing.fx_date
    return d


def listing_from_row(row: ListingRow | ListingHistoryRow) -> Listing:
    """Rebuild the engine's `Listing` from a row; `captured_at` and `id` are storage details and are not part of the model."""
    return Listing.model_validate({f: getattr(row, f) for f in LISTING_FIELDS})


# ----------------------------------------------------------------------------- sources
def source_values(source: Source) -> dict[str, Any]:
    """Column values for a `sources` row (enums as strings, `retrieved_at` as a date)."""
    d = source.model_dump(mode="json")
    d["retrieved_at"] = source.retrieved_at
    return d


def source_from_row(row: SourceRow) -> Source:
    """Rebuild the engine's `Source` from a row."""
    return Source.model_validate({f: getattr(row, f) for f in SOURCE_FIELDS})


# ----------------------------------------------------------------------------- failure reports
def failure_report_values(report: FailureReport) -> dict[str, Any]:
    """Column values for a `failure_reports` row."""
    d = report.model_dump(mode="json")
    d["reported_at"] = report.reported_at
    return d


def failure_report_from_row(row: FailureReportRow) -> FailureReport:
    """Rebuild the engine's `FailureReport` from a row."""
    return FailureReport.model_validate({f: getattr(row, f) for f in FAILURE_REPORT_FIELDS})


# ----------------------------------------------------------------------------- components
def component_values(component: ComponentBase, status: str) -> dict[str, Any]:
    """Column values for a `components` row. `spec` is the full `model_dump(mode="json")`; `provenance` repeats its provenance map."""
    spec = component.model_dump(mode="json")
    return {
        "id": component.id,
        "category": component.category.value,
        "brand": component.brand,
        "mpn": component.mpn,
        "name": component.name,
        "mass_g": component.mass_g,
        "spec": spec,
        "provenance": spec.get("provenance", {}),
        "datasheet_url": component.datasheet_url,
        "warranty_months": component.warranty_months,
        "independent_tests": component.independent_tests,
        "source_conflict": component.source_conflict,
        "status": status,
    }


def component_from_row(row: ComponentRow) -> ComponentBase:
    """Rebuild the typed component from the stored spec; the spec JSON, not the scalar columns, is the record of truth."""
    return parse_component(row.spec)


def _intersect_cells(*ranges: tuple[int | None, int | None]) -> tuple[int | None, int | None]:
    """Cell range every part of a composite unit accepts: the largest minimum and the smallest maximum of the stated ranges."""
    mins = [lo for lo, _ in ranges if lo is not None]
    maxes = [hi for _, hi in ranges if hi is not None]
    return (max(mins) if mins else None, min(maxes) if maxes else None)


def index_values(component: ComponentBase) -> dict[str, float | int | None]:
    """The `component_index` columns for one component (DAT-013), every column present and None where it does not apply.

    kv and cells from a Motor; diameter_in from a Propeller; wheelbase_mm and arms from a Frame;
    capacity_mah and cells (min = max = cells) from a Battery; cont_current_a and cells from an ESC.
    Composite units are indexed by their parts: a Powertrain by its motor's kv, its own (or the
    motor/ESC intersection) cell range, its ESC's current and its prop's diameter; a Stack by its
    ESC's current and the FC/ESC cell intersection. A PDB and a Regulator contribute cont_current_a,
    a flight controller its cell range. Everything else indexes as all-None.
    """
    out: dict[str, float | int | None] = dict.fromkeys(INDEX_COLUMNS)
    if isinstance(component, Motor):
        out.update(kv=component.kv, cells_min=component.cells_min, cells_max=component.cells_max)
    elif isinstance(component, Propeller):
        out["diameter_in"] = component.diameter_in
    elif isinstance(component, Frame):
        out.update(wheelbase_mm=component.wheelbase_mm, arms=component.arms)
    elif isinstance(component, Battery):
        out.update(capacity_mah=component.capacity_mah, cells_min=component.cells, cells_max=component.cells)
    elif isinstance(component, ESC):
        out.update(cont_current_a=component.cont_current_a, cells_min=component.cells_min, cells_max=component.cells_max)
    elif isinstance(component, Powertrain):
        if component.cells_min is not None or component.cells_max is not None:
            lo, hi = component.cells_min, component.cells_max
        else:
            lo, hi = _intersect_cells((component.motor.cells_min, component.motor.cells_max), (component.esc.cells_min, component.esc.cells_max))
        out.update(kv=component.motor.kv, cells_min=lo, cells_max=hi, cont_current_a=component.esc.cont_current_a,
                   diameter_in=component.prop.diameter_in if component.prop is not None else None)
    elif isinstance(component, Stack):
        lo, hi = _intersect_cells((component.esc.cells_min, component.esc.cells_max), (component.fc.cells_min, component.fc.cells_max))
        out.update(cont_current_a=component.esc.cont_current_a, cells_min=lo, cells_max=hi)
    elif isinstance(component, PDB):
        out.update(cont_current_a=component.cont_current_a, cells_max=component.cells_max)
    elif isinstance(component, Regulator):
        out["cont_current_a"] = component.cont_current_a
    elif isinstance(component, FlightController):
        out.update(cells_min=component.cells_min, cells_max=component.cells_max)
    return out


def thrust_table_values(component: ComponentBase) -> list[dict[str, Any]]:
    """`thrust_tables` rows for a Motor (or a Powertrain's motor); [] for every other category.

    `source_id` is the table's provenance source id as published; the repository nulls it when
    that source is not in the `sources` table, so the foreign key holds.
    """
    motor = component if isinstance(component, Motor) else (component.motor if isinstance(component, Powertrain) else None)
    if motor is None:
        return []
    rows: list[dict[str, Any]] = []
    for t in motor.thrust_tables:
        rows.append({
            "voltage_v": t.voltage_v,
            "prop_diameter_in": t.prop_diameter_in,
            "prop_pitch_in": t.prop_pitch_in,
            "prop_blades": t.prop_blades,
            "prop_name": t.prop_name,
            "points": [p.model_dump(mode="json") for p in t.points],
            "source_id": t.provenance.source_id,
            "derivation": t.provenance.derivation.value,
            "retrieved_at": t.provenance.retrieved_at,
        })
    return rows
