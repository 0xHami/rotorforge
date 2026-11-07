"""Listings (append-only, DAT-014), listing history and price variance (DAT-020), failure reports, unmatched listings."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from statistics import fmean, pstdev

from sqlalchemy import Select, func, select
from sqlalchemy.orm import aliased

from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema import FailureReport, Listing

from ..convert import (
    failure_report_from_row,
    failure_report_values,
    listing_from_row,
    listing_values,
    to_naive_utc,
)
from ..models import (
    ComponentRow,
    FailureReportRow,
    ListingHistoryRow,
    ListingRow,
    ListingUnmatchedRow,
    utcnow,
)
from ._base import Repo


def unit_price(price_usd: float, units_per_listing: int | None) -> float:
    """Price per unit, as the engine computes it: price over max(units, 1)."""
    return price_usd / max(units_per_listing or 1, 1)


class ListingRepo(Repo):
    """Append-only store listings with a "latest per (component_id, store, url)" view and a full capture history.

    Assumes listings reference a component that exists in `components` (foreign key). `append`
    is the acquisition path: every capture lands in `listings` and `listing_history`.
    `import_current` / `import_history` are the bulk path `to_db` uses to load a Catalogue's two
    layers as they are, without duplicating current listings into the history.
    """

    async def append(self, listing: Listing, captured_at: datetime | None = None) -> ListingRow:
        """Record one capture: a new `listings` row and a `listing_history` row (captured_at defaults to now, naive UTC)."""
        return (await self.append_many([listing], captured_at))[0]

    async def append_many(self, listings: Iterable[Listing], captured_at: datetime | None = None) -> list[ListingRow]:
        """Record many captures, each into both tables; returns the `listings` rows in input order."""
        when = to_naive_utc(captured_at) or utcnow()
        rows: list[ListingRow] = []
        for listing in listings:
            values = listing_values(listing)
            row = ListingRow(**values)
            rows.append(row)
            self.session.add(row)
            self.session.add(ListingHistoryRow(**values, captured_at=when))
        await self.session.flush()
        return rows

    async def import_current(self, listings: Iterable[Listing]) -> int:
        """Bulk-load current listings into `listings` only (a Catalogue's `listings` layer); returns the count."""
        n = 0
        for listing in listings:
            self.session.add(ListingRow(**listing_values(listing)))
            n += 1
        await self.session.flush()
        return n

    async def import_history(self, listings: Iterable[Listing]) -> int:
        """Bulk-load past captures into `listing_history` only; `captured_at` is the capture's `retrieved_at` at midnight UTC."""
        n = 0
        for listing in listings:
            values = listing_values(listing)
            self.session.add(ListingHistoryRow(**values, captured_at=to_naive_utc(listing.retrieved_at)))
            n += 1
        await self.session.flush()
        return n

    # ------------------------------------------------------------------ latest view
    def latest_stmt(self, component_id: str | None = None, sourced_only: bool = False) -> Select:
        """SELECT of the newest `listings` row per (component_id, store, url): newest `retrieved_at`, then highest id."""
        rn = func.row_number().over(
            partition_by=(ListingRow.component_id, ListingRow.store, ListingRow.url),
            order_by=(ListingRow.retrieved_at.desc(), ListingRow.id.desc()),
        ).label("rn")
        inner = select(ListingRow, rn)
        if component_id is not None:
            inner = inner.where(ListingRow.component_id == component_id)
        ranked = inner.subquery("ranked")
        latest = aliased(ListingRow, ranked)
        stmt = select(latest).where(ranked.c.rn == 1)
        if sourced_only:
            stmt = stmt.join(ComponentRow, ComponentRow.id == latest.component_id).where(ComponentRow.status == "sourced")
        # insertion order, as `Catalogue.load_dir` keeps file order: the engine's summary tie-breaks on list order
        return stmt.order_by(latest.id)

    async def latest_rows(self, component_id: str | None = None, sourced_only: bool = False) -> list[ListingRow]:
        """Rows of the latest view, optionally for one component and/or only for components with status sourced."""
        return list(await self.session.scalars(self.latest_stmt(component_id, sourced_only)))

    async def latest(self, component_id: str | None = None, sourced_only: bool = False) -> list[Listing]:
        """The latest view as engine `Listing`s (the current price layer of a Catalogue)."""
        return [listing_from_row(r) for r in await self.latest_rows(component_id, sourced_only)]

    # ------------------------------------------------------------------ history
    async def history_rows(self, component_id: str) -> list[ListingHistoryRow]:
        """Every capture of one component, oldest first."""
        stmt = select(ListingHistoryRow).where(ListingHistoryRow.component_id == component_id).order_by(ListingHistoryRow.captured_at, ListingHistoryRow.id)
        return list(await self.session.scalars(stmt))

    async def history(self, component_id: str) -> list[Listing]:
        """Every capture of one component as engine `Listing`s, oldest first."""
        return [listing_from_row(r) for r in await self.history_rows(component_id)]

    async def all_history(self, sourced_only: bool = False) -> list[Listing]:
        """Every capture of every component (optionally only components with status sourced), oldest first."""
        stmt = select(ListingHistoryRow)
        if sourced_only:
            stmt = stmt.join(ComponentRow, ComponentRow.id == ListingHistoryRow.component_id).where(ComponentRow.status == "sourced")
        stmt = stmt.order_by(ListingHistoryRow.id)
        return [listing_from_row(r) for r in await self.session.scalars(stmt)]

    async def unit_prices(self, component_id: str) -> list[float]:
        """Positive unit prices (USD per unit) over a component's capture history, oldest first."""
        stmt = (select(ListingHistoryRow.price_usd, ListingHistoryRow.units_per_listing)
                .where(ListingHistoryRow.component_id == component_id)
                .order_by(ListingHistoryRow.captured_at, ListingHistoryRow.id))
        prices = [unit_price(p, u) for p, u in await self.session.execute(stmt)]
        return [p for p in prices if p > 0]

    async def price_variance(self, component_id: str) -> float | None:
        """Coefficient of variation (population std / mean) of unit prices over the capture history (DAT-020); None with fewer than two captures."""
        prices = await self.unit_prices(component_id)
        if len(prices) < 2:
            return None
        mean = fmean(prices)
        return pstdev(prices) / mean if mean > 0 else None

    async def price_stability(self, component_id: str) -> float | None:
        """1 - coefficient of variation by the engine's own rule (`Catalogue.price_stability`, ENG-092): None with fewer than three captures."""
        return Catalogue.price_stability(await self.unit_prices(component_id))


class FailureReportRepo(Repo):
    """Owner-maintained field failure records (ENG-091). Assumes the component exists (foreign key)."""

    async def add(self, report: FailureReport) -> FailureReportRow:
        """Record one failure report."""
        return (await self.add_many([report]))[0]

    async def add_many(self, reports: Iterable[FailureReport]) -> list[FailureReportRow]:
        """Record many failure reports; returns rows in input order."""
        rows = [FailureReportRow(**failure_report_values(r)) for r in reports]
        self.session.add_all(rows)
        await self.session.flush()
        return rows

    async def for_component(self, component_id: str) -> list[FailureReport]:
        """Reports for one component, in insertion order."""
        stmt = select(FailureReportRow).where(FailureReportRow.component_id == component_id).order_by(FailureReportRow.id)
        return [failure_report_from_row(r) for r in await self.session.scalars(stmt)]

    async def all(self, sourced_only: bool = False) -> list[FailureReport]:
        """Every report (optionally only for components with status sourced), in insertion order."""
        stmt = select(FailureReportRow)
        if sourced_only:
            stmt = stmt.join(ComponentRow, ComponentRow.id == FailureReportRow.component_id).where(ComponentRow.status == "sourced")
        return [failure_report_from_row(r) for r in await self.session.scalars(stmt.order_by(FailureReportRow.id))]


class UnmatchedListingRepo(Repo):
    """Listings the matcher could not attach (docs/ACQUISITION.md). Data for fixing adapters; never read into a Catalogue."""

    async def record(self, store: str, url: str, title: str | None, candidates: list, reason: str | None,
                     captured_at: datetime | None = None) -> ListingUnmatchedRow:
        """Record one unmatched listing with the candidates considered and why none was accepted."""
        row = ListingUnmatchedRow(store=store, url=url, title=title, candidates=list(candidates), reason=reason,
                                  captured_at=to_naive_utc(captured_at) or utcnow())
        self.session.add(row)
        await self.session.flush()
        return row

    async def all(self, store: str | None = None) -> list[ListingUnmatchedRow]:
        """Every unmatched listing, optionally for one store, newest first."""
        stmt = select(ListingUnmatchedRow)
        if store is not None:
            stmt = stmt.where(ListingUnmatchedRow.store == store)
        return list(await self.session.scalars(stmt.order_by(ListingUnmatchedRow.captured_at.desc(), ListingUnmatchedRow.id.desc())))
