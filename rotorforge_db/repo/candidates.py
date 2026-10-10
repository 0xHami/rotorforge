"""Candidates: the ingestion queue, replacing catalog_data/candidates/*.json (DAT-018; files remain an export)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select

from rotorforge_engine.catalog.validate import cross_source_conflicts, validate_all
from rotorforge_engine.schema import ComponentBase, PublisherClass, parse_component
from rotorforge_engine.schema.components import REQUIRED_FIELDS

from ..models import CANDIDATE_STATES, CandidateRow
from ._base import Repo
from .components import ComponentRepo
from .sources import SourceRepo


@dataclass
class PromotionResult:
    """What one `promote` pass did: component ids written as sourced, held candidates with their reasons, ids flagged for cross-source conflict."""

    promoted: list[str] = field(default_factory=list)
    held: dict[str, list[str]] = field(default_factory=dict)
    conflicts: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        """Counts for a status line: promoted, held, conflicts."""
        return {"promoted": len(self.promoted), "held": len(self.held), "conflicts": len(self.conflicts)}


def _strip(record: Mapping[str, Any]) -> dict[str, Any]:
    """The component dict without the ingestion-only keys the file format carries."""
    return {k: v for k, v in record.items() if k not in ("capture", "sources")}


class CandidateRepo(Repo):
    """Candidate component records and their promotion through the sourced gate.

    Mirrors `rotorforge_engine.catalog.ingest.cli.cmd_promote`: a candidate is written to
    `components` with status sourced only when `ComponentBase.is_sourced(publisher_of)` holds
    and the plausibility validation reports no error; otherwise it is held with the reasons.
    Assumes the sources the records cite are in `sources` (that is where `publisher_of` comes
    from when not given); a record citing an unknown source is unsourced by definition.
    """

    async def add(self, record: Mapping[str, Any], capture_sha: str | None = None, validation: Mapping[str, Any] | None = None,
                  state: str = "new") -> CandidateRow:
        """Queue one component dict (the `write_candidates` format); state new unless the caller already ran the gate and holds it."""
        return (await self.add_many([record], capture_sha, validation, state))[0]

    async def add_many(self, records: Iterable[Mapping[str, Any]], capture_sha: str | None = None,
                       validation: Mapping[str, Any] | None = None, state: str = "new") -> list[CandidateRow]:
        """Queue many records from the same capture; returns rows in input order."""
        if state not in CANDIDATE_STATES:
            raise ValueError(f"unknown candidate state '{state}'; known: {', '.join(CANDIDATE_STATES)}")
        rows = [CandidateRow(component_id=r.get("id"), record=dict(r), capture_sha=capture_sha,
                             validation=dict(validation) if validation else None, state=state) for r in records]
        self.session.add_all(rows)
        await self.session.flush()
        return rows

    async def by_state(self, state: str) -> list[CandidateRow]:
        """Candidates in one state (new / held / promoted), oldest first."""
        if state not in CANDIDATE_STATES:
            raise ValueError(f"unknown candidate state '{state}'; known: {', '.join(CANDIDATE_STATES)}")
        stmt = select(CandidateRow).where(CandidateRow.state == state).order_by(CandidateRow.id)
        return list(await self.session.scalars(stmt))

    async def new(self) -> list[CandidateRow]:
        """Candidates not yet examined."""
        return await self.by_state("new")

    async def held(self) -> list[CandidateRow]:
        """Candidates the gate refused, with `validation["held_reason"]` saying why."""
        return await self.by_state("held")

    async def promoted(self) -> list[CandidateRow]:
        """Candidates written to `components`."""
        return await self.by_state("promoted")

    async def promote(self, publisher_of: Mapping[str, PublisherClass] | None = None) -> PromotionResult:
        """Run every new candidate through the sourced gate and the plausibility validation.

        Sourced and plausible records are written to `components` (status sourced, index and
        thrust tables maintained) and marked promoted; the rest are marked held with the list of
        reasons (missing required fields, unsourced fields, validation errors, parse errors).
        Numeric disagreement > 8 % between records of the same brand + MPN in the batch sets
        `source_conflict` on the promoted component, as the file-based promote does.
        """
        pub: Mapping[str, PublisherClass] = publisher_of if publisher_of is not None else await SourceRepo(self.session).publisher_of()
        rows = await self.new()
        parsed: list[tuple[CandidateRow, ComponentBase | None, str | None]] = []
        records: list[dict[str, Any]] = []
        for row in rows:
            data = _strip(row.record)
            try:
                comp = parse_component(data)
            except (ValidationError, KeyError, ValueError, TypeError) as exc:
                parsed.append((row, None, f"parse error: {exc}"))
                continue
            parsed.append((row, comp, None))
            records.append(data)
        conflicted = {f.component_id for f in cross_source_conflicts(records)}

        result = PromotionResult(conflicts=sorted(conflicted))
        comps = ComponentRepo(self.session)
        for row, comp, parse_error in parsed:
            validation = dict(row.validation or {})
            if comp is None:
                reasons = [parse_error or "parse error"]
                warnings: list[str] = []
                ok = False
            else:
                report = validate_all([comp])
                errors = [f.detail for f in report.errors(comp.id)]
                warnings = [f"{f.check}: {f.detail}" for f in report.findings if f.severity != "error"]
                present = comp.spec_fields()
                missing = [r for r in REQUIRED_FIELDS.get(comp.category, ["mass_g"]) if r not in present]
                unsourced = comp.unsourced_fields(pub)
                reasons = ([f"missing required field '{m}'" for m in missing]
                           + [f"unsourced field '{u}'" for u in unsourced]
                           + [f"validation error: {e}" for e in errors])
                ok = comp.is_sourced(pub) and not errors
            if ok and comp is not None:
                comp.source_conflict = comp.id in conflicted
                await comps.upsert(comp, "sourced")
                row.state = "promoted"
                validation.update({"promoted": True, "held_reason": [], "warnings": warnings})
                result.promoted.append(comp.id)
            else:
                row.state = "held"
                validation.update({"promoted": False, "held_reason": reasons, "warnings": warnings})
                result.held[row.component_id or f"candidate-{row.id}"] = reasons
            row.validation = validation
        await self.session.flush()
        return result
