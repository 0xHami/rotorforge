"""Candidates: the ingestion queue, replacing catalog_data/candidates/*.json (DAT-018; files remain an export)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from rotorforge_engine.catalog.ingest.base import parse_written_at
from rotorforge_engine.catalog.ingest.promote import (
    Evidence,
    Origin,
    StaleValues,
    evidence,
    file_dating,
    plan_promotion,
    plan_scope,
    read_ids,
)
from rotorforge_engine.schema import ComponentBase, PublisherClass

from ..models import CANDIDATE_STATES, CandidateRow, ComponentRow, utcnow
from ._base import Repo, chunks
from .components import ComponentRepo
from .sources import SourceRepo

# The states a promote pass reads; a superseded row is retired for good.
LIVE_STATES: tuple[str, ...] = ("new", "held", "promoted")


@dataclass
class PromotionResult:
    """What one `promote` pass did: the component ids the parts it planned yield as sourced, held candidates with their reasons
    (by component id, `candidate-<row id>` without one), ids flagged for cross-source conflict, the ids written (a new part, a
    changed record, or a stored row whose status was not sourced), the rows retired as superseded (row id -> a row of the read
    that stands), the components left without a document by this pass's supersession (`retired`) and the held parts whose
    superseded rows left stale values (`withdrawn`, id -> why the part is held), and how many candidate rows the pass planned
    (the arrivals and the rows of the parts and documents they touch).

    `retired` and `withdrawn` are the plan's verdict, whatever the database stores of those ids, and `stale` gives each of them
    the values its superseded rows state that no row that stands states (`promote.stale_values`). A caller that serves
    components from elsewhere as well (the API's live catalogue loads the sourced directory) stops serving the component it holds
    for such an id when that component carries one of those values (`StaleValues.fields_in`), and keeps one that carries none,
    which the pass's partial evidence says nothing against. For each id the pass promoted, `built` is the component as
    `components` stores it after the pass (its JSON form) and `evidence` the rows of the part the pass read, standing and
    superseded (this pass's and every earlier pass's): such a caller serving another component for that id replaces it with the
    stored one only when `replaces` says so, whether or not this pass wrote the id (a later pass may bring the superseded row
    that shows the served component stale). `status_set` names the stored components whose status the pass changed, by the
    same test on the stored record: id -> 'retired' (a stored row of a component left without a document) or 'held' (a stored
    sourced row of a withdrawn part)."""

    promoted: list[str] = field(default_factory=list)
    held: dict[str, list[str]] = field(default_factory=dict)
    conflicts: list[str] = field(default_factory=list)
    written: list[str] = field(default_factory=list)
    superseded: dict[int, int] = field(default_factory=dict)
    retired: list[str] = field(default_factory=list)
    withdrawn: dict[str, list[str]] = field(default_factory=dict)
    stale: dict[str, StaleValues] = field(default_factory=dict)
    status_set: dict[str, str] = field(default_factory=dict)
    built: dict[str, dict[str, Any]] = field(default_factory=dict)
    evidence: dict[str, Evidence] = field(default_factory=dict)
    planned: int = 0

    def summary(self) -> dict[str, int]:
        """Counts for a status line: planned, promoted, written, held, conflicts, superseded, retired, withdrawn, status_set."""
        return {"planned": self.planned, "promoted": len(self.promoted), "written": len(self.written), "held": len(self.held),
                "conflicts": len(self.conflicts), "superseded": len(self.superseded), "retired": len(self.retired),
                "withdrawn": len(self.withdrawn), "status_set": len(self.status_set)}

    def replaces(self, cid: str, served: ComponentBase | Mapping[str, Any]) -> bool:
        """Whether the component stored for `cid`, a part this pass promoted, replaces `served`, the component a caller serves for
        that id from elsewhere (`promote.Evidence.replaces`): when `served` carries a value only a superseded row states, or when
        every value it states is stated by a row of the part the pass read, so it was built from documents the database holds.
        False for an id the pass did not promote, and for a component built from a document the database never received that
        carries no stale value: the stored component would lose that document's values."""
        ev = self.evidence.get(cid)
        return ev is not None and ev.replaces(served)


@dataclass(frozen=True)
class _Head:
    """What `promote` reads of every live row before it loads any record: enough for `plan_scope`."""

    id: int
    arrived: bool  # state new, or held by the upload route before any pass planned it
    identity: dict[str, Any]  # brand, mpn, name, category, datasheet_url and capture URL of the record


def file_of(record: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """(name, written_at) of the candidates file a stored record was uploaded from, as the upload stated them."""
    f = record.get("candidates_file")
    if not isinstance(f, Mapping):
        return None, None
    name, written = f.get("name"), f.get("written_at")
    return (str(name) if name else None), (str(written) if written else None)


def origins_of(rows: Sequence[CandidateRow]) -> list[Origin]:
    """The `Origin` of each row, as the file promote builds one per file: the rows of one upload (one `created_at`) are one file,
    dated by the `written_at` it stated, else by the timestamp in the file name it gave, else undated; its position is its place
    in upload order among `rows`, and it is named by its file name, else by its upload time."""
    order = {at: k for k, at in enumerate(sorted({r.created_at for r in rows}))}
    out: list[Origin] = []
    for r in rows:
        name, written = file_of(r.record)
        try:
            stated = parse_written_at(written)
        except ValueError:  # the upload route refuses such a value; a row written another way is undated
            stated = None
        label = name or f"the upload of {r.created_at.isoformat(sep=' ', timespec='seconds')} UTC"
        out.append(Origin(label=label, written_at=file_dating(name, stated), position=order[r.created_at]))
    return out


def _mark(row: CandidateRow, state: str, reasons: list[str], warnings: list[str], **extra: Any) -> None:
    """Record the pass's verdict on one row: its state and, in `validation`, whether it promoted, why it is held, the warnings
    (and `superseded_by` on a retired row). The `promoted` key also tells later passes the row has been planned. A row whose
    verdict is unchanged is left as it is."""
    validation = dict(row.validation or {})
    validation.update({"promoted": state == "promoted", "held_reason": list(reasons), "warnings": list(warnings), **extra})
    if row.state != state:
        row.state = state
    if validation != row.validation:
        row.validation = validation


def _label(row: CandidateRow) -> str:
    return row.component_id or f"candidate-{row.id}"


class CandidateRepo(Repo):
    """Candidate component records and their promotion through the sourced gate.

    `promote` runs the file promote's plan (`rotorforge_engine.catalog.ingest.promote.plan_promotion`, which `cli.py promote`
    runs over the candidates files) over the rows that arrived and the parts and documents they touch, each upload counting as
    one candidates file: each document's newest read stands, documents of one part merge, and calculator records join the
    manufacturer motor they match. Assumes the sources the records cite are in `sources` (that is where `publisher_of` comes
    from when not given); a record citing an unknown source is unsourced by definition.
    """

    async def add(self, record: Mapping[str, Any], capture_sha: str | None = None, validation: Mapping[str, Any] | None = None,
                  state: str = "new", file_name: str | None = None, written_at: str | None = None,
                  uploaded_at: datetime | None = None) -> CandidateRow:
        """Queue one component dict (the `write_candidates` format, its `capture` kept); state new unless the caller already ran
        the gate and holds it. See `add_many` for the file and the upload time."""
        return (await self.add_many([record], capture_sha, validation, state, file_name, written_at, uploaded_at))[0]

    async def add_many(self, records: Iterable[Mapping[str, Any]], capture_sha: str | None = None,
                       validation: Mapping[str, Any] | None = None, state: str = "new", file_name: str | None = None,
                       written_at: str | None = None, uploaded_at: datetime | None = None) -> list[CandidateRow]:
        """Queue many records; returns rows in input order. The rows are one upload: they share `uploaded_at` (now unless given,
        naive UTC as every table stores it), which orders uploads for promote, and each record keeps the name and the
        `written_at` of the candidates file it came from (`candidates_file`) when the caller states them (CAT-041)."""
        if state not in CANDIDATE_STATES:
            raise ValueError(f"unknown candidate state '{state}'; known: {', '.join(CANDIDATE_STATES)}")
        at = utcnow() if uploaded_at is None else (uploaded_at.astimezone(UTC).replace(tzinfo=None) if uploaded_at.tzinfo else uploaded_at)
        stamp = {"candidates_file": {"name": file_name, "written_at": written_at}} if file_name or written_at else {}
        rows = [CandidateRow(component_id=r.get("id"), record={**r, **stamp}, capture_sha=capture_sha,
                             validation=dict(validation) if validation else None, state=state, created_at=at) for r in records]
        self.session.add_all(rows)
        await self.session.flush()
        return rows

    async def by_state(self, state: str) -> list[CandidateRow]:
        """Candidates in one state (new / held / promoted / superseded), oldest first."""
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

    async def superseded(self) -> list[CandidateRow]:
        """Candidates a newer read of the same document replaced, with `validation["superseded_by"]` naming a row of the read
        that stands and `held_reason` saying why."""
        return await self.by_state("superseded")

    async def queue(self) -> list[CandidateRow]:
        """Every candidate row whatever its state, oldest first."""
        return list(await self.session.scalars(select(CandidateRow).order_by(CandidateRow.id)))

    async def _heads(self) -> list[_Head]:
        """Every live row's id, whether it arrived since the last pass, and its record's brand, MPN, name, category,
        `datasheet_url` and capture URL, oldest first: read through the JSON column's paths, so a pass never loads the records it
        does not plan."""
        rec = CandidateRow.record
        stmt = (select(CandidateRow.id, CandidateRow.state, CandidateRow.validation["promoted"].as_string(), rec["brand"].as_string(),
                       rec["mpn"].as_string(), rec["name"].as_string(), rec["category"].as_string(), rec["datasheet_url"].as_string(),
                       rec[("capture", "url")].as_string())
                .where(CandidateRow.state.in_(LIVE_STATES)).order_by(CandidateRow.id))
        return [_Head(id=rid, arrived=state == "new" or planned is None,
                      identity={"brand": brand, "mpn": mpn, "name": name, "category": category, "datasheet_url": datasheet,
                                "capture": {"url": capture} if capture else None})
                for rid, state, planned, brand, mpn, name, category, datasheet, capture in await self.session.execute(stmt)]

    async def _rows(self, ids: Iterable[int]) -> list[CandidateRow]:
        """The rows with these ids, oldest first."""
        out: list[CandidateRow] = []
        for chunk in chunks(list(ids)):
            out.extend(await self.session.scalars(select(CandidateRow).where(CandidateRow.id.in_(chunk))))
        return sorted(out, key=lambda r: r.id)

    async def _stored(self, ids: Iterable[str]) -> dict[str, tuple[str, Any]]:
        """(status, spec JSON) of the stored components among `ids`."""
        out: dict[str, tuple[str, Any]] = {}
        for chunk in chunks(list(ids)):
            stmt = select(ComponentRow.id, ComponentRow.status, ComponentRow.spec).where(ComponentRow.id.in_(chunk))
            for cid, status, spec in await self.session.execute(stmt):
                out[cid] = (status, spec)
        return out

    async def _superseded_records(self, ids: Iterable[str]) -> list[dict[str, Any]]:
        """The records of the superseded rows that name one of `ids`: this pass's, once flushed, and every earlier pass's, oldest
        first."""
        out: list[tuple[int, dict[str, Any]]] = []
        for chunk in chunks(sorted(set(ids))):
            stmt = select(CandidateRow.id, CandidateRow.record).where(CandidateRow.state == "superseded", CandidateRow.component_id.in_(chunk))
            out.extend((rid, dict(rec)) for rid, rec in await self.session.execute(stmt))
        return [rec for _, rec in sorted(out, key=lambda pair: pair[0])]

    async def promote(self, publisher_of: Mapping[str, PublisherClass] | None = None, full: bool = False) -> PromotionResult:
        """One promote pass with the file promote's plan (DAT-028, CAT-041).

        The pass plans the rows that arrived since the last pass (state new, or held by the upload route before a pass planned
        them) with every live row of the parts and documents they touch (`plan_scope`: the part's other documents, the other
        reads of each document and, for a motor, the motors of its brand, among which a calculator record is matched), so its
        cost follows what arrived and not the length of the queue, and a pass with nothing new plans nothing. `full` plans every
        live row instead: after sources or register rows arrived without new candidates. Each upload is one candidates file to
        the plan (`origins_of`), so within the plan each document's newest read stands as in the file promote (the newer capture,
        a read of a saved capture before a row filed without one, then the newer file by its stated `written_at` or the
        timestamp in its file name, an undated upload losing to a dated one, then the later upload), documents of one part merge,
        calculator records join the manufacturer motor they match, and each merged record goes through the sourced gate.

        A part that promotes is written to `components` (status sourced, index and thrust tables maintained) unless its stored
        row already holds the same record with status sourced, and every row it was made from is marked promoted. The rows of a
        part that does not promote are marked held with the reasons (missing required fields, unsourced fields, validation
        errors, the parse error). A row without brand or MPN is held with that reason, a calculator row that matches no
        manufacturer motor with the matcher's reason, and a superseded row is retired (state superseded;
        `validation["superseded_by"]` names a row of the read that stands, `held_reason` the document, the file and why it is
        newer) and no later pass reads it. A row filed without its capture (the earlier upload route dropped every capture) is a
        read of the document its `datasheet_url` names when a row's capture names that URL, so the saved page's read supersedes
        it. What a superseded row leaves behind is its stale values (`promote.stale_values`): the values it states, each with its
        source and derivation (the read date aside), that no row of the part that stands states. A component whose every read
        this pass superseded by reads that name other parts has no document left: it is named in `PromotionResult.retired`. A
        held part whose superseded rows, of this pass or an earlier one, naming the part or a calculator entry joined to it, left
        stale values is withdrawn: it is named in `PromotionResult.withdrawn` with the part's reasons (the file promote, which
        reads every superseded record on each run, withdraws the same parts). A superseded row that a row of the part that stands
        states again (the same file uploaded twice, a document fetched again with the same values, a re-parse that gives the same
        record) leaves nothing stale and withdraws nothing. Both lists hold every such id whether or not `components` stores it,
        with its stale values in `PromotionResult.stale`, because the component a caller serves may come from elsewhere (the
        API's live catalogue loads the sourced directory, which the file promote wrote); a stored row is set retired, or from
        sourced to held, only when its record carries one of those values, and `status_set` names the stored rows whose status
        changed. Any other held part an earlier pass wrote stays as it was. For each part promoted, `PromotionResult.built` is
        the component as stored after the pass and `PromotionResult.evidence` the rows of the part the pass read, standing and
        superseded (this pass's and every earlier pass's), from which `PromotionResult.replaces` tells such a caller whether the
        stored component replaces the one it serves. Numeric
        disagreement above 8 % between the documents of one part, or between a part and its calculator entry, sets
        `source_conflict`, as the file promote does.
        """
        pub: Mapping[str, PublisherClass] = publisher_of if publisher_of is not None else await SourceRepo(self.session).publisher_of()
        heads = await self._heads()
        if full:
            scope = [h.id for h in heads]
        else:
            arrivals = [i for i, h in enumerate(heads) if h.arrived]
            scope = [heads[i].id for i in plan_scope([h.identity for h in heads], arrivals)] if arrivals else []
        if not scope:
            return PromotionResult()
        rows = await self._rows(scope)
        records = [dict(row.record) for row in rows]
        sources = {s.id: s for s in await SourceRepo(self.session).all()}  # a record citing the synthetic test fixture is held (CAT-052)
        plan = plan_promotion(records, pub, origins=origins_of(rows), sources=sources)
        result = PromotionResult(conflicts=sorted({f.component_id for f in plan.conflicts}), planned=len(rows))
        stored = await self._stored(o.component.id for o in plan.promoted if o.component is not None)
        to_write: list[ComponentBase] = []
        for o in plan.outcomes:
            if o.promoted and o.component is not None:
                result.promoted.append(o.component.id)
                result.built[o.component.id] = o.component.model_dump(mode="json")
                if stored.get(o.component.id) != ("sourced", result.built[o.component.id]):
                    to_write.append(o.component)
                    result.written.append(o.component.id)
                state = "promoted"
            else:
                result.held[o.label] = o.reasons
                state = "held"
            for i in o.inputs:
                _mark(rows[i], state, o.reasons, o.warnings)
        for s in plan.skipped:
            _mark(rows[s.index], "held", [s.reason], [])
            result.held[_label(rows[s.index])] = [s.reason]
        for n in plan.not_promoted:
            for i in n.inputs:
                _mark(rows[i], "held", [n.reason], [])
                result.held[_label(rows[i])] = [n.reason]
        for r in plan.superseded:
            old, new = rows[r.index], rows[r.by]
            _mark(old, "superseded", [f"superseded by candidate {new.id}: {r.reason}"], [], superseded_by=new.id)
            result.superseded[old.id] = new.id
        comps = ComponentRepo(self.session)
        if to_write:
            await comps.upsert_many([(c, "sourced") for c in to_write])
        for orphan in plan.orphaned:
            if orphan.component_id is not None and orphan.stale:
                result.retired.append(orphan.component_id)
                result.stale[orphan.component_id] = orphan.stale
        stored_orphans = await self._stored(result.retired)
        for cid in result.retired:
            status, spec = stored_orphans.get(cid, ("", None))
            if spec is not None and status != "retired" and result.stale[cid].fields_in(spec):
                await comps.set_status(cid, "retired")
                result.status_set[cid] = "retired"
        held_parts = {str(o.record["id"]): o for o in plan.held if o.record.get("id")}
        promoted_parts = {o.component.id: o for o in plan.promoted if o.component is not None}
        if held_parts or promoted_parts:
            await self.session.flush()  # this pass's superseded rows are among those `_superseded_records` reads
            parts = {cid: read_ids(o, records) for cid, o in (*held_parts.items(), *promoted_parts.items())}
            old: dict[str, list[dict[str, Any]]] = {}
            for rec in await self._superseded_records(set().union(*parts.values())):
                old.setdefault(str(rec.get("id")), []).append(rec)
            for cid, o in promoted_parts.items():
                result.evidence[cid] = evidence(o, records, (r for i in sorted(parts[cid]) for r in old.get(i, ())))
            for cid, o in held_parts.items():
                stale = evidence(o, records, (r for i in sorted(parts[cid]) for r in old.get(i, ()))).stale
                if stale:
                    result.withdrawn[cid] = list(o.reasons)
                    result.stale[cid] = stale
            stored_held = await self._stored(result.withdrawn)
            for cid in result.withdrawn:
                status, spec = stored_held.get(cid, ("", None))
                if spec is not None and status == "sourced" and result.stale[cid].fields_in(spec):
                    await comps.set_status(cid, "held")
                    result.status_set[cid] = "held"
        await self.session.flush()
        return result
