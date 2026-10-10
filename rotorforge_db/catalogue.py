"""Catalogue <-> database round trip (DAT-012).

`from_db` builds the in-memory `Catalogue` from the tables exactly as `Catalogue.load_dir` does
from JSON: sourced components, sources, the latest listing per (component, store, url), the
listing history and the failure reports, then `rebuild_summaries()`. The engine never touches
the database; it only ever sees the returned `Catalogue`.
"""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema import Source

from .repo import ComponentRepo, FailureReportRepo, ListingRepo, SourceRepo

# tests/fixtures/synthetic_catalogue.py: the one source every synthetic record cites, named so it can never pass for a manufacturer.
SYNTHETIC_SOURCE_ID = "src-synthetic-fixture"
SYNTHETIC_PUBLISHER_PREFIX = "SYNTHETIC"


def catalogue_kind(sources: Iterable[Source]) -> str:
    """What the UI banner must say about a data set (`Catalogue.kind`, API-017 / WEB-019): 'synthetic_fixture' when the synthetic test source is among the stored sources, else 'sourced'.

    No table carries a whole-catalogue label, so the label is read off the provenance register:
    one synthetic source in the set is enough to make the whole set synthetic for the banner.
    """
    for s in sources:
        if s.id == SYNTHETIC_SOURCE_ID or s.publisher.upper().startswith(SYNTHETIC_PUBLISHER_PREFIX):
            return "synthetic_fixture"
    return "sourced"


async def to_db(cat: Catalogue, session: AsyncSession) -> None:
    """Write a Catalogue's sources, components, current listings, listing history and failure reports.

    A component is stored with status `sourced` when the per-record gate
    `ComponentBase.is_sourced(cat.publisher_of)` holds, else `candidate`. This agrees with
    `cat.is_sourced(c)` whenever `cat.allow_unsourced` is False (every real catalogue); for a
    test catalogue that bypasses the gate the stored status still tells the truth, so a later
    `from_db()` cannot hand unsourced parts to a build. Listings go to `listings` and history
    entries to `listing_history` as the two layers they are (`ListingRepo.append` is the
    acquisition path that writes both). Assumes every listing, history entry and failure report
    names a component of `cat` (foreign keys); orphans raise ValueError before anything is
    written. Flushes but does not commit: the caller owns the transaction.
    """
    orphans = sorted(
        {cid for cid in cat.listings if cid not in cat.components}
        | {cid for cid in cat.listing_history if cid not in cat.components}
        | {cid for cid in cat.failure_reports if cid not in cat.components}
    )
    if orphans:
        raise ValueError(f"listings or reports name components the catalogue does not have: {', '.join(orphans)}")

    await SourceRepo(session).upsert_many(cat.sources.values())
    publisher_of = cat.publisher_of
    await ComponentRepo(session).upsert_many(
        (c, "sourced" if c.is_sourced(publisher_of) else "candidate") for c in cat.components.values()
    )
    listings = ListingRepo(session)
    await listings.import_current(l for ls in cat.listings.values() for l in ls)
    await listings.import_history(l for ls in cat.listing_history.values() for l in ls)
    await FailureReportRepo(session).add_many(r for rs in cat.failure_reports.values() for r in rs)
    await session.flush()


async def from_db(session: AsyncSession, allow_unsourced: bool = False, kind: str | None = None) -> Catalogue:
    """Build the in-memory Catalogue from the tables.

    Loads components with status `sourced` (every status when `allow_unsourced`, tests only, and
    the returned catalogue's `allow_unsourced` flag is set the same way), all sources, the newest
    listing per (component_id, store, url), the listing history and the failure reports of the
    loaded components, then rebuilds the listing summaries. Components come back in id order.
    `kind` (the UI banner label) is taken from the argument when given, else inferred from the
    stored sources by `catalogue_kind`.
    """
    cat = Catalogue()
    cat.allow_unsourced = allow_unsourced
    sources = await SourceRepo(session).all()
    for s in sources:
        cat.add_source(s)
    cat.kind = kind if kind is not None else catalogue_kind(sources)
    statuses = None if allow_unsourced else ("sourced",)
    for c in await ComponentRepo(session).list(statuses):
        cat.add_component(c)
    sourced_only = not allow_unsourced
    listings = ListingRepo(session)
    for l in await listings.latest(sourced_only=sourced_only):
        cat.add_listing(l)
    for l in await listings.all_history(sourced_only=sourced_only):
        cat.add_listing_history(l)
    for r in await FailureReportRepo(session).all(sourced_only=sourced_only):
        cat.add_failure_report(r)
    cat.rebuild_summaries()
    return cat
