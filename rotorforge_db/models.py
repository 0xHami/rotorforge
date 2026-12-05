"""SQLAlchemy 2 ORM tables for Rotorforge (docs/DATA.md; DAT-011).

Portable column types only (String, Integer, Float, Boolean, Date, DateTime, JSON) so one
metadata runs on SQLite (aiosqlite) and Postgres (asyncpg): no ARRAY, no JSONB, no
Postgres-only indexes. Spec payloads stay JSON so the engine's Pydantic models remain the
schema of record; the scalar columns next to them are duplicates for queries.

Conventions this module assumes:
- Datetimes are naive UTC (`utcnow()`); both dialects then return the same value. Dates are
  `datetime.date`.
- Enum-valued fields (publisher class, licence, category, ...) are stored as their string
  values, never as Python enum members.
- No `relationship()` is declared: the repository layer (`rotorforge_db.repo`) issues explicit
  queries, so nothing lazy-loads under the async session.
- This package imports the engine; `rotorforge_engine` never imports this package.
"""
from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

COMPONENT_STATUSES: tuple[str, ...] = ("candidate", "sourced", "held", "retired")
CANDIDATE_STATES: tuple[str, ...] = ("new", "held", "promoted", "superseded")  # superseded: a later read of the same document replaced it
FRONTIER_KINDS: tuple[str, ...] = ("sitemap", "category", "product", "pdf", "image", "json")
FRONTIER_STATUSES: tuple[str, ...] = ("discovered", "due", "fetched", "blocked", "gone")

# Deterministic constraint names: Alembic batch mode on SQLite needs named constraints.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def utcnow() -> datetime:
    """Current time as a naive UTC datetime: the one timestamp representation stored in every table."""
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    """Declarative base for every Rotorforge table."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {dict: JSON, list: JSON}


# ----------------------------------------------------------------------------- sources
class SourceRow(Base):
    """One published document / page / dataset (`rotorforge_engine.schema.Source`), with the access and cost register (DAT-025)."""

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    url: Mapped[str] = mapped_column(String, nullable=False)
    publisher: Mapped[str] = mapped_column(String, nullable=False)
    publisher_class: Mapped[str] = mapped_column(String, nullable=False, index=True)
    licence: Mapped[str] = mapped_column(String, nullable=False, index=True)
    retrieved_at: Mapped[date] = mapped_column(Date, nullable=False)
    title: Mapped[str | None] = mapped_column(String)
    note: Mapped[str | None] = mapped_column(String)
    access: Mapped[str | None] = mapped_column(String)
    cost: Mapped[str] = mapped_column(String, nullable=False, default="free")
    cost_note: Mapped[str | None] = mapped_column(String)
    terms: Mapped[str] = mapped_column(String, nullable=False, default="unknown")
    robots: Mapped[str | None] = mapped_column(String)
    robots_override: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


# ----------------------------------------------------------------------------- components
class ComponentRow(Base):
    """One authoritative spec record. `spec` is the full Pydantic dump (`model_dump(mode="json")`); `provenance` repeats its provenance map for queries."""

    __tablename__ = "components"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    category: Mapped[str] = mapped_column(String, nullable=False, index=True)
    brand: Mapped[str] = mapped_column(String, nullable=False, index=True)
    mpn: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    mass_g: Mapped[float | None] = mapped_column(Float)
    spec: Mapped[dict] = mapped_column(JSON, nullable=False)
    provenance: Mapped[dict] = mapped_column(JSON, nullable=False)
    datasheet_url: Mapped[str | None] = mapped_column(String)
    warranty_months: Mapped[int | None] = mapped_column(Integer)
    independent_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_conflict: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    status: Mapped[str] = mapped_column(String, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class ComponentIndexRow(Base):
    """Numeric columns for fast candidate filtering, one row per component, maintained by the repository on every component write (DAT-013)."""

    __tablename__ = "component_index"

    component_id: Mapped[str] = mapped_column(String, ForeignKey("components.id", ondelete="CASCADE"), primary_key=True)
    kv: Mapped[float | None] = mapped_column(Float)
    cells_min: Mapped[int | None] = mapped_column(Integer)
    cells_max: Mapped[int | None] = mapped_column(Integer)
    diameter_in: Mapped[float | None] = mapped_column(Float)
    wheelbase_mm: Mapped[float | None] = mapped_column(Float)
    arms: Mapped[int | None] = mapped_column(Integer)
    capacity_mah: Mapped[float | None] = mapped_column(Float)
    cont_current_a: Mapped[float | None] = mapped_column(Float)


class ThrustTableRow(Base):
    """A motor's published or measured thrust table, one row per (voltage, prop); the same tables also live inside the component's `spec`."""

    __tablename__ = "thrust_tables"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    component_id: Mapped[str] = mapped_column(String, ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True)
    voltage_v: Mapped[float] = mapped_column(Float, nullable=False)
    prop_diameter_in: Mapped[float] = mapped_column(Float, nullable=False)
    prop_pitch_in: Mapped[float | None] = mapped_column(Float)
    prop_blades: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    prop_name: Mapped[str | None] = mapped_column(String)
    points: Mapped[list] = mapped_column(JSON, nullable=False)
    source_id: Mapped[str | None] = mapped_column(String, ForeignKey("sources.id"))
    derivation: Mapped[str | None] = mapped_column(String)
    retrieved_at: Mapped[date | None] = mapped_column(Date)


# ----------------------------------------------------------------------------- listings
class _ListingColumns:
    """The `rotorforge_engine.schema.Listing` fields shared by `listings` and `listing_history` (acquisition fields of DAT-023 included)."""

    store: Mapped[str] = mapped_column(String, nullable=False, index=True)
    url: Mapped[str] = mapped_column(String, nullable=False)
    price_usd: Mapped[float] = mapped_column(Float, nullable=False)
    currency_original: Mapped[str] = mapped_column(String, nullable=False, default="USD")
    price_original: Mapped[float | None] = mapped_column(Float)
    stock: Mapped[int | None] = mapped_column(Integer)
    in_stock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ships_to_us: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    ships_from: Mapped[str | None] = mapped_column(String)
    shipping_estimate_usd: Mapped[float | None] = mapped_column(Float)
    lead_days_min: Mapped[int | None] = mapped_column(Integer)
    lead_days_max: Mapped[int | None] = mapped_column(Integer)
    rating: Mapped[float | None] = mapped_column(Float)
    review_count: Mapped[int | None] = mapped_column(Integer)
    units_per_listing: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    retrieved_at: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    variant: Mapped[str | None] = mapped_column(String)
    sku: Mapped[str | None] = mapped_column(String)
    barcode: Mapped[str | None] = mapped_column(String)
    fx_rate: Mapped[float | None] = mapped_column(Float)
    fx_date: Mapped[date | None] = mapped_column(Date)
    fx_source: Mapped[str | None] = mapped_column(String)
    match_method: Mapped[str | None] = mapped_column(String)
    match_score: Mapped[float | None] = mapped_column(Float)
    stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ListingRow(_ListingColumns, Base):
    """Store listings, append-only; the current price is the newest row per (component_id, store, url) (DAT-014)."""

    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    component_id: Mapped[str] = mapped_column(String, ForeignKey("components.id"), nullable=False, index=True)


class ListingHistoryRow(_ListingColumns, Base):
    """Every listing capture ever made, for price stability (ENG-092, DAT-020)."""

    __tablename__ = "listing_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    component_id: Mapped[str] = mapped_column(String, ForeignKey("components.id"), nullable=False, index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, index=True)


class ListingUnmatchedRow(Base):
    """Listings the matcher could not attach (docs/ACQUISITION.md): adapter-fixing data, never catalogue data."""

    __tablename__ = "listings_unmatched"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store: Mapped[str] = mapped_column(String, nullable=False)
    url: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str | None] = mapped_column(String)
    candidates: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    reason: Mapped[str | None] = mapped_column(String)
    captured_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


# ----------------------------------------------------------------------------- acquisition
class RawCaptureRow(Base):
    """One fetched page or file, saved verbatim under catalog_data/raw/ and keyed by its sha256 (docs/ACQUISITION.md, DAT-019)."""

    __tablename__ = "raw_captures"

    sha256: Mapped[str] = mapped_column(String, primary_key=True)
    url: Mapped[str] = mapped_column(String, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    content_type: Mapped[str | None] = mapped_column(String)
    path: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[int | None] = mapped_column(Integer)
    headers: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    screenshot_path: Mapped[str | None] = mapped_column(String)


class CrawlFrontierRow(Base):
    """The acquisition queue (docs/ACQUISITION.md, DAT-024): one row per URL with its refresh state."""

    __tablename__ = "crawl_frontier"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String, nullable=False, index=True)
    url: Mapped[str] = mapped_column(String, nullable=False, index=True, unique=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="discovered", index=True)
    last_fetched: Mapped[datetime | None] = mapped_column(DateTime)
    next_due: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    etag: Mapped[str | None] = mapped_column(String)
    last_modified: Mapped[str | None] = mapped_column(String)
    content_sha: Mapped[str | None] = mapped_column(String)
    failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CandidateRow(Base):
    """The ingestion queue (DAT-018): a component record as read from one source, before the sourced gate."""

    __tablename__ = "candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    component_id: Mapped[str | None] = mapped_column(String, index=True)
    record: Mapped[dict] = mapped_column(JSON, nullable=False)
    capture_sha: Mapped[str | None] = mapped_column(String)
    validation: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    state: Mapped[str] = mapped_column(String, nullable=False, default="new", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


# ----------------------------------------------------------------------------- policy, profiles, builds
class PolicyRow(Base):
    """The policy table history (DAT-017): one row per saved version; profiles, whitelist and limits are inside `values`."""

    __tablename__ = "policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    values: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String)


class MarginPresetRow(Base):
    """A user's saved margin profile plus overrides, reusable across builds (DAT-022, WEB-017)."""

    __tablename__ = "margin_presets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner: Mapped[str | None] = mapped_column(String, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    profile: Mapped[str] = mapped_column(String, nullable=False)
    overrides: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class ProfileRow(Base):
    """Mode 1 profiles: a named RequirementSet (the six reference aircraft and the 21 foundational types are seeded from catalog_data/profiles/) (DAT-016)."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    requirement: Mapped[dict] = mapped_column(JSON, nullable=False)
    owner: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class BuildRow(Base):
    """Every engine run (DAT-015): the requirement, the Build or Refusal, and the policy and catalogue it was computed with."""

    __tablename__ = "builds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String, nullable=False, index=True, unique=True)
    requirement: Mapped[dict] = mapped_column(JSON, nullable=False)
    result: Mapped[dict] = mapped_column(JSON, nullable=False)
    policy_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("policies.id"))
    catalogue_hash: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    owner: Mapped[str | None] = mapped_column(String)


class FailureReportRow(Base):
    """Owner-maintained field failure records (ENG-091): a count with its source, never a rate."""

    __tablename__ = "failure_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    component_id: Mapped[str] = mapped_column(String, ForeignKey("components.id"), nullable=False, index=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False)
    note: Mapped[str | None] = mapped_column(String)
    reported_at: Mapped[date | None] = mapped_column(Date)


class WorkshopItemRow(Base):
    """Workshop parts picker items (11_WORKSHOP): a component-like record for tools with its station, priority and rules."""

    __tablename__ = "workshop_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    record: Mapped[dict] = mapped_column(JSON, nullable=False)
    station: Mapped[str | None] = mapped_column(String)
    priority: Mapped[str | None] = mapped_column(String)
    rules: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class UserRow(Base):
    """Users: later; the engine is private use now."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String, nullable=False, index=True, unique=True)
    role: Mapped[str] = mapped_column(String, nullable=False, default="user")


ALL_TABLES: tuple[str, ...] = tuple(Base.metadata.tables)
