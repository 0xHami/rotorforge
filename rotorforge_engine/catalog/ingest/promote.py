"""Promote: candidate records to sourced components, one plan for the file command line (`cli.py promote`) and the database
(`rotorforge_db.repo.candidates.CandidateRepo.promote`), so both promote alike (CAT-018, CAT-035, CAT-038, CAT-041, DAT-028).

The steps, in order:

1. A record without a brand or an MPN names no part (the contractor's listing seeds and workshop list): it is set aside with the
   reason, never merged and never guessed.
2. Each document's newest parse stands (`supersede`, CAT-041). Records that share a document (`document_key`: the capture's URL,
   else the `datasheet_url`; a record without a capture whose URL no record's capture names is one entry of that page, keyed by
   the URL and its part, as eCalc files every entry under its one calculator URL) are reads of that document; only the newest
   stand: the newer capture first (a page fetched again beats the older capture, and a read of a saved capture beats one that
   cites the page without a capture), then the newer candidates file (`Origin`: the file's `written_at`, else the timestamp in a
   jobs file name, a file stating neither losing to any dated file), then the later input (file name order, upload order). Every
   record of the standing read stays, whatever part each names; the others are superseded with the file that replaced them, and
   take no part in the merge, the conflict check or the gate, so an older parse's tables never sit beside the re-parse's and its
   misread values never outrank the correction. What a superseded read leaves behind is its stale values (`stale_values`): the
   values it states, each with its source and derivation, that no read of the part that stands states. The read date is no part
   of a value (`statements`): a document fetched again with the same values (KDE fetches its PDFs again) restates every value
   of the older read, and leaves nothing stale. A component whose every read was superseded by reads that file other components
   has no document left (`Orphan`); a part whose standing reads are held while a read of it, or of a calculator entry joined to
   it, was superseded with stale values is `Withdrawn`. Either way a component written for it earlier may hold those values,
   which no read stands behind any more: each caller takes out the component it serves when that component carries one of
   them (`StaleValues.fields_in`), and keeps one that carries none (a read uploaded twice, a document fetched again unchanged,
   or a component built from documents the caller's plan never read). A caller that serves components a plan did not build
   (the API's live catalogue loads the sourced directory) replaces one with the component the plan writes for its part only on
   the plan's evidence (`Evidence.replaces`). Different documents of one part (a store page and a PDF datasheet) all stand and
   merge.
3. Calculator records (every field `read_calculator`) are set apart; the other records merge per brand and MPN
   (`merge.merge_candidates`) in a fixed order (`merge_order`: newest read first, then by document), so between two documents of
   equal standing the merge picks the same one whichever arrived first. The merge and the join below read each record's
   component fields alone (`strip_ingest_keys`): the capture, the sources and the candidates file a database row was uploaded
   from are not fields, so the file promote and the database promote merge the same fields.
4. The calculator records join the manufacturer motors they match (`calc_match.apply_calculator_records`); one that matches none
   is not promoted alone and keeps its reason.
5. Each merged record goes through the sourced gate: a record the schema refuses is held with the parse error; a parsed record is
   promoted only when every required field is present, every present field is reliably sourced, the validator reports no error
   and it cites no synthetic test fixture source (CAT-052), otherwise it is held with the reasons.
6. One record per part (CAT-055, DECISIONS.md section 6). A part whose reads file it under two categories is held with both
   categories and ids (`category_reasons`); one whose reads are pages of one site naming different products (one code on two
   products' pages) is held naming each page (`product_reasons`). Two parts that would both be promoted and share a loose identity (`base.loose_identity`:
   the brand and MPN with spacing, punctuation and the KV mark set aside, 'KDE2306XF-2050' and 'KDE 2306XF 2050KV') are one part
   spelled two ways: each is held naming the other (`twin_reasons`), so no part is served twice.

Every input record is accounted for exactly once: in the outcome of the part it merged into (`Outcome.inputs`, the part's own
documents and the calculator records joined to it), among the records set aside (`Skipped`), among the reads superseded
(`Superseded`), or among the calculator records not promoted (`NotPromoted`). A caller can therefore tell each document's fate,
which is what the database records per candidate row.

A part's outcome depends only on the records of its own part, the records that share a document with them, the parts of the same
loose identity (step 6) and, for a motor, the motors of the same brand (the only records a calculator join and its reasons compare). `plan_scope` names those records for a set
of newly arrived ones, so the database plans what arrived and what it touches, not the whole queue, and gets the outcome a plan
over the whole queue would give those parts. Which records share a document depends on which URLs some record's capture names
(`captured_urls`): both functions read that from the records they are given.
Nothing here reads or writes files.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from typing import Any
from urllib.parse import urlsplit

from pydantic import TypeAdapter, ValidationError

from ...schema.components import (
    CATEGORY_MODEL,
    TOOL_REQUIRED_FIELDS,
    Category,
    ComponentBase,
    ThrustTable,
    Tool,
    parse_component,
    required_any_for,
)
from ...schema.provenance import FieldProvenance, PublisherClass, Source, synthetic_citations
from ..validate import Finding, validate_all
from .base import identity_text, loose_identity, utc_iso
from .calc_match import CalcReport, Unmatched, apply_calculator_records, brand_key, is_calculator_record
from .merge import merge_candidates, part_key, read_date

# Keys the candidates file format carries next to a component's fields (`base.write_candidates`, the older bare list, and the
# file a database row was uploaded from): not fields.
INGEST_ONLY_KEYS = ("capture", "sources", "source", "candidates_file")
NO_IDENTITY = "no brand or MPN"
# The name the acquisition jobs give a candidates file: <source>_<YYYYMMDDTHHMMSS>[_reparse].json, the run's time in UTC.
JOBS_FILE_NAME = re.compile(r"_(\d{8}T\d{6})(?:_reparse)?\.json$")
_UNDATED = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Origin:
    """The candidates file a record came from, as `supersede` ranks it: `label` names it in the report (the file name, or a
    database upload), `written_at` is when it was written (`file_dating`; None for a file that states neither) and `position` is
    its place in the input (file name order for the file promote, upload order for the database), which decides between two
    files of the same date. The records of one file share one Origin, and two files never share a position."""

    label: str
    written_at: datetime | None = None
    position: int = 0


def file_dating(name: str | None, written_at: datetime | None) -> datetime | None:
    """When a candidates file was written: its own `written_at`, else the timestamp in a jobs file name
    (`<source>_<YYYYMMDDTHHMMSS>[_reparse].json`, UTC), else None: the file is undated."""
    if written_at is not None:
        return written_at if written_at.tzinfo is not None else written_at.replace(tzinfo=UTC)
    m = JOBS_FILE_NAME.search(name or "")
    if m is None:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
    except ValueError:  # digits in the shape of a stamp that are no time
        return None


@dataclass
class Outcome:
    """One part as the plan leaves it: promoted when `component` is set and `reasons` is empty, held otherwise."""

    record: dict[str, Any]  # the merged record, ingest-only keys removed
    inputs: list[int]  # indices of the input records it was made from: the part's documents and the calculator records joined to it
    component: ComponentBase | None = None  # None when the schema refused the record
    reasons: list[str] = field(default_factory=list)  # why it is held; empty when promoted
    warnings: list[str] = field(default_factory=list)  # validator findings that do not hold it

    @property
    def promoted(self) -> bool:
        return self.component is not None and not self.reasons

    @property
    def label(self) -> str:
        """The component id, or brand and MPN when the record carries no id."""
        return str(self.record.get("id") or f"{self.record.get('brand')} {self.record.get('mpn')}")


@dataclass
class Skipped:
    """An input record that names no part (`identity_gap`)."""

    index: int
    reason: str


@dataclass
class Superseded:
    """An input record a newer read of the same document replaced (`supersede`)."""

    index: int
    by: int  # the index of a record of the read that stands (the first one, when that read gave several)
    reason: str  # the document, the file whose read stands, and what made it the newer one


# One value a record states (`statements`): the field, then the value with its source and derivation (or the whole thrust table).
Statement = tuple[Any, ...]


@dataclass(frozen=True)
class StaleValues:
    """Values that superseded reads of a part state and that no standing read of the part states (`stale_values`): what a
    component written from those reads may hold that no read stands behind any more."""

    statements: frozenset[Statement] = frozenset()

    def __bool__(self) -> bool:
        return bool(self.statements)

    def fields_in(self, component: ComponentBase | Mapping[str, Any]) -> list[str]:
        """The fields of `component` (a component, or its dict) that carry one of these values from the same source by the same
        derivation, on whatever date it was read (`statements`), in name order; empty when it carries none, so nothing it serves
        rests on a read that no longer stands."""
        return sorted({str(s[0]) for s in statements(component) & self.statements})


@dataclass(frozen=True)
class Evidence:
    """The reads of one part a plan read (`evidence`): `standing`, the reads the part stands on, and `superseded`, the reads of it
    (or of a calculator entry joined to it) that newer reads replaced. What they state decides whether the component the plan
    writes for the part replaces one a caller serves for that id from elsewhere (`replaces`)."""

    standing: tuple[Mapping[str, Any], ...] = ()
    superseded: tuple[Mapping[str, Any], ...] = ()

    @property
    def stale(self) -> StaleValues:
        """The values the superseded reads state that no standing read states (`stale_values`)."""
        return stale_values(self.superseded, self.standing)

    def replaces(self, served: ComponentBase | Mapping[str, Any]) -> bool:
        """Whether the component written from the standing reads replaces `served` (a component, or its dict): when `served`
        carries a stale value, which no read that stands states (`StaleValues.fields_in`), or when every value it states is
        stated by one of these reads, standing or superseded, so it was built from the documents the plan read, whose newest
        reads the written component holds. False when `served` carries no stale value and states a value none of these reads
        states: it was built from a document the plan never read (a performance sheet the database never received), and the
        written component would serve the part without that document's values."""
        stated, old, new = statements(served), _stated_by(self.superseded), _stated_by(self.standing)
        return bool(stated & (old - new)) or stated <= old | new


@dataclass
class Orphan:
    """A component whose every input record was superseded by reads that file other components: no document of it is left."""

    component_id: str | None
    label: str
    inputs: list[int]  # its superseded records
    stale: StaleValues = field(default_factory=StaleValues)  # every value they state: no read of the part stands


@dataclass
class Withdrawn:
    """A held part with stale values (`withdrawal`): a read of it, or of a calculator entry joined to it, was superseded, and
    states values no read the part stands on states."""

    outcome: Outcome
    superseded: list[int]  # the superseded records that state the stale values
    stale: StaleValues


@dataclass
class NotPromoted:
    """Calculator input records (the reads of one eCalc entry that stand) that matched no manufacturer motor."""

    inputs: list[int]
    unmatched: Unmatched

    @property
    def reason(self) -> str:
        return f"calculator record not promoted: {self.unmatched.reason}: {self.unmatched.detail}"


@dataclass
class PromotionPlan:
    outcomes: list[Outcome]
    skipped: list[Skipped]
    not_promoted: list[NotPromoted]
    calculator: CalcReport  # what joined where, with the fields added, held back and in conflict
    conflicts: list[Finding]  # cross-source disagreement of the merge and of the calculator joins
    merged_from: int  # input records that reached the merge (every one that names a part and is not superseded)
    superseded: list[Superseded] = field(default_factory=list)
    orphaned: list[Orphan] = field(default_factory=list)  # components left without a document by the supersession
    # held parts whose superseded reads left stale values (`withdrawal`): a component written for one earlier may hold them
    withdrawn: list[Withdrawn] = field(default_factory=list)

    @property
    def promoted(self) -> list[Outcome]:
        return [o for o in self.outcomes if o.promoted]

    @property
    def held(self) -> list[Outcome]:
        return [o for o in self.outcomes if not o.promoted]


def _text(v: object) -> bool:
    return isinstance(v, str) and bool(v.strip())


def identity_gap(record: object) -> str | None:
    """Why a record names no part: 'not a record' for anything but a mapping, 'no brand or MPN', 'no brand' or 'no MPN' when that
    text is absent or blank. None when it carries both."""
    if not isinstance(record, Mapping):
        return "not a record"
    brand, mpn = _text(record.get("brand")), _text(record.get("mpn"))
    if brand and mpn:
        return None
    return NO_IDENTITY if not brand and not mpn else ("no brand" if not brand else "no MPN")


def strip_ingest_keys(record: Mapping[str, Any]) -> dict[str, Any]:
    """The component dict without the keys the candidates file format adds (`INGEST_ONLY_KEYS`)."""
    return {k: v for k, v in record.items() if k not in INGEST_ONLY_KEYS}


# Keys that state no value of the part: identity and bookkeeping; the thrust tables are stated one table at a time.
_NOT_STATED = frozenset({"id", "category", "brand", "mpn", "name", "provenance", "datasheet_url", "notes", "source_conflict", "sku_aliases",
                         "thrust_tables", *INGEST_ONLY_KEYS})
_TABLE: TypeAdapter[ThrustTable] = TypeAdapter(ThrustTable)
_PROVENANCE: TypeAdapter[FieldProvenance] = TypeAdapter(FieldProvenance)


@cache
def _field_adapter(model: type[ComponentBase], name: str) -> TypeAdapter[Any] | None:
    info = model.model_fields.get(name)
    return None if info is None or info.annotation is None else TypeAdapter(info.annotation)


def _frozen(value: Any) -> Any:
    """JSON data as a hashable value: a mapping as its sorted items, a list as a tuple."""
    if isinstance(value, Mapping):
        return tuple(sorted((str(k), _frozen(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_frozen(v) for v in value)
    return value


def _as_read(adapter: TypeAdapter[Any], value: Any) -> Any:
    """`value` as the model reads and dumps it (defaults filled, numbers in the field's type), frozen; raises ValueError for a
    value the model refuses."""
    return _frozen(adapter.dump_python(adapter.validate_python(value), mode="json"))


# The provenance keys that say when a value was read and what a step noted of it, not where it comes from: no part of a statement.
_NOT_A_SOURCE = frozenset({"retrieved_at", "note"})


def _source_of(provenance: Any) -> Any:
    """A frozen provenance without its read date and its note: the source, the derivation and the fields it was derived from."""
    return tuple(item for item in provenance if item[0] not in _NOT_A_SOURCE)


def statements(record: ComponentBase | Mapping[str, Any]) -> frozenset[Statement]:
    """The values a candidate record or a component states, each with where it comes from: (field, value, provenance) for every
    field that has a value and a provenance entry, and ('thrust_tables', table) for every thrust table (each carries its own
    provenance). Values and provenance are read through the category's model, so a candidates record and the component built
    from it state the same values. A provenance counts by its source, its derivation and the fields it was derived from: its
    read date (`retrieved_at`) and its note are left out, since a document fetched again with the same values states what it
    stated before and the calculator join adds a note naming the entry. A value or a provenance entry the model refuses states
    nothing (no component can carry it), nor does a record of no known category. Identity and bookkeeping keys (`_NOT_STATED`)
    state nothing."""
    data: Mapping[str, Any] = record.model_dump(mode="json") if isinstance(record, ComponentBase) else record
    try:
        model = CATEGORY_MODEL[Category(data.get("category"))]
    except (ValueError, KeyError):
        return frozenset()
    prov = data.get("provenance")
    prov = prov if isinstance(prov, Mapping) else {}
    out: set[Statement] = set()
    for name, value in data.items():
        if name in _NOT_STATED or value is None or value == [] or value == {} or not isinstance(prov.get(name), Mapping):
            continue
        adapter = _field_adapter(model, name)
        if adapter is None:
            continue
        try:
            out.add((name, _as_read(adapter, value), _source_of(_as_read(_PROVENANCE, prov[name]))))
        except ValueError:  # pydantic's ValidationError is a ValueError
            continue
    tables = data.get("thrust_tables")
    for table in tables if isinstance(tables, list) else []:
        try:
            read = _as_read(_TABLE, table)
        except ValueError:
            continue
        out.add(("thrust_tables", tuple((k, _source_of(v) if k == "provenance" else v) for k, v in read)))
    return frozenset(out)


def _stated_by(records: Iterable[Mapping[str, Any]]) -> frozenset[Statement]:
    """Every value any of `records` states (`statements`)."""
    out: set[Statement] = set()
    for r in records:
        out |= statements(r)
    return frozenset(out)


def stale_values(superseded: Iterable[Mapping[str, Any]], standing: Iterable[Mapping[str, Any]]) -> StaleValues:
    """The values the `superseded` records state that none of the `standing` records states (`statements`: from the same source
    by the same derivation, the read date aside). Empty when every superseded record is stated again by a standing one: the
    same file uploaded twice, a document fetched again with the same values, or a re-parse that gives the same record."""
    stated = _stated_by(superseded)
    if not stated:
        return StaleValues()
    return StaleValues(stated - _stated_by(standing))


def _capture(record: Mapping[str, Any]) -> Mapping[str, Any]:
    cap = record.get("capture")
    return cap if isinstance(cap, Mapping) else {}


def document_url(record: Mapping[str, Any]) -> str | None:
    """The URL of the document a record was read from: its capture's, else its `datasheet_url`; None when it names neither."""
    url = _capture(record).get("url") or record.get("datasheet_url")
    return str(url) if url else None


def captured_urls(records: Iterable[Mapping[str, Any]]) -> frozenset[str]:
    """The URLs the records' captures name: the documents a read was saved from."""
    return frozenset(str(url) for r in records if (url := _capture(r).get("url")))


def document_key(record: Mapping[str, Any], captured: Collection[str] = ()) -> tuple[str, ...] | None:
    """What every read of one document shares (CAT-041: the capture's URL, else the `datasheet_url`). A record with a capture was
    read from a fetched page or PDF: the key is the capture's URL, so a newer parse of the document replaces every record an older
    parse of it gave, whatever part each names. A record without a capture whose URL a capture names (`captured`, the capture
    URLs of the records read together: `captured_urls`) is a read of that document filed without its capture (the database's
    earlier upload route dropped every capture; a hand-made file names none): it shares the document's key. Any other record
    without a capture cites a page no read was saved from (eCalc states every motor and battery entry under its one calculator
    URL), so its key is that URL and its part: a newer read of the entry replaces it, a read of other entries leaves it. None for
    a record that names no URL: nothing ties it to a document, and it is never superseded."""
    url = document_url(record)
    if url is None:
        return None
    if _capture(record).get("url") or url in captured:
        return ("capture", url)
    return ("page", url, *part_key(record))


def fetched_on(record: Mapping[str, Any]) -> str:
    """When the record's capture was fetched (its `fetched_at`, ISO text, so dates compare as text); '' without a capture."""
    return str(_capture(record).get("fetched_at") or "")


def _rank(record: Mapping[str, Any], origin: Origin) -> tuple[str, datetime, int]:
    """How new a read is: the capture's date (a read without a capture before any read of a saved capture: the capture is the page
    as fetched, which a re-parse reads again), then its file's date (an undated file before any dated one), then its input
    position."""
    written = origin.written_at
    if written is not None and written.tzinfo is None:
        written = written.replace(tzinfo=UTC)
    return fetched_on(record), written or _UNDATED, origin.position


def _why(record: Mapping[str, Any], old: Origin, by_record: Mapping[str, Any], by: Origin) -> str:
    """The reason a superseded record names: the document, the file whose read stands, and what made that read the newer one."""
    url = document_url(record)
    then, now = fetched_on(record), fetched_on(by_record)
    if then != now and not then:
        return (f"{url} read from its capture of {now} in {by.label}; this read cites the page without a capture, and a read of the "
                "saved page stands before it")
    if then != now:
        return f"{url} fetched again on {now} and read in {by.label}; this read is of the capture of {then}"
    if old.written_at is None and by.written_at is not None:
        return (f"{url} read again in {by.label}, written {utc_iso(by.written_at)}; {old.label} states no date (no written_at, no "
                "timestamp in its name), and an undated file loses to a dated one")
    if old.written_at is not None and by.written_at is not None and old.written_at != by.written_at:
        return f"{url} read again in {by.label}, written {utc_iso(by.written_at)}, after {old.label}, written {utc_iso(old.written_at)}"
    when = "neither file states a date" if by.written_at is None else f"both written {utc_iso(by.written_at)}"
    return f"{url} read again in {by.label}, the later of the two in the input ({when})"


def supersede(records: Sequence[Mapping[str, Any]], indices: Iterable[int], origins: Sequence[Origin]) -> tuple[list[int], list[Superseded]]:
    """(the indices that stand, in input order; the records superseded). Among the records that share a document (`document_key`,
    with the capture URLs of these records) those of the newest read stand (`_rank`: the newer capture, then the dated and later
    file, then the later input); every record of that read stays, and every other record of the document is superseded with the
    reason. `origins[i]` is the file of record `i`."""
    order = list(indices)
    captured = captured_urls(records[i] for i in order)
    groups: dict[tuple[str, ...], list[int]] = {}
    for i in order:
        key = document_key(records[i], captured)
        if key is not None:
            groups.setdefault(key, []).append(i)
    gone: dict[int, Superseded] = {}
    for members in groups.values():
        ranks = {i: _rank(records[i], origins[i]) for i in members}
        newest = max(ranks.values())
        winner = next(i for i in members if ranks[i] == newest)
        for i in members:
            if ranks[i] != newest:
                gone[i] = Superseded(index=i, by=winner, reason=_why(records[i], origins[i], records[winner], origins[winner]))
    return [i for i in order if i not in gone], [gone[i] for i in order if i in gone]


def _identity(record: Mapping[str, Any]) -> tuple[str, ...]:
    """The component a record files: its id, or its part when it carries none."""
    return ("id", str(record["id"])) if record.get("id") else ("part", *part_key(record))


def _orphans(records: Sequence[Mapping[str, Any]], standing: Sequence[int], superseded: Sequence[Superseded]) -> list[Orphan]:
    """The components only superseded records file (`_identity`): every read of them was replaced by reads that file other
    components, so no document of them is left, and every value those records state is stale."""
    kept = {_identity(records[i]) for i in standing}
    lost: dict[tuple[str, ...], list[int]] = {}
    for s in superseded:
        ident = _identity(records[s.index])
        if ident not in kept:
            lost.setdefault(ident, []).append(s.index)
    out: list[Orphan] = []
    for ident, inputs in lost.items():
        first = records[inputs[0]]
        out.append(Orphan(component_id=ident[1] if ident[0] == "id" else None,
                          label=ident[1] if ident[0] == "id" else f"{first.get('brand')} {first.get('mpn')}", inputs=inputs,
                          stale=stale_values((records[i] for i in inputs), ())))
    return out


def read_ids(outcome: Outcome, records: Sequence[Mapping[str, Any]]) -> set[str]:
    """The component ids whose reads an outcome stands on: the part's own id and the ids of the calculator entries joined to it
    (`Outcome.inputs`). A superseded read naming one of them was an earlier read of the part or of an entry joined to it."""
    ids = {str(records[i]["id"]) for i in outcome.inputs if records[i].get("id")}
    if outcome.record.get("id"):
        ids.add(str(outcome.record["id"]))
    return ids


def evidence(outcome: Outcome, records: Sequence[Mapping[str, Any]], superseded: Iterable[Mapping[str, Any]]) -> Evidence:
    """The reads of the part an outcome stands for (`Evidence`): the reads it stands on (`outcome.inputs`, indices into
    `records`) and the records among `superseded` that name the part or a calculator entry joined to it (`read_ids`)."""
    ids = read_ids(outcome, records)
    return Evidence(standing=tuple(records[i] for i in outcome.inputs),
                    superseded=tuple(r for r in superseded if r.get("id") and str(r["id"]) in ids))


def withdrawal(outcome: Outcome, records: Sequence[Mapping[str, Any]], superseded: Iterable[Mapping[str, Any]]) -> StaleValues:
    """What superseded reads leave stale for a held part: the values the records among `superseded` that name the part or a
    calculator entry joined to it (`read_ids`) state, which no read the part stands on (`outcome.inputs`, indices into
    `records`) states (`stale_values`). Empty when those reads are stated again by reads that stand (the same file uploaded
    twice, a document fetched again with the same values, a re-parse that gives the same record): a component written from
    them then holds nothing no read stands behind."""
    return evidence(outcome, records, superseded).stale


def _withdrawn(outcomes: Sequence[Outcome], records: Sequence[Mapping[str, Any]], superseded: Sequence[Superseded]) -> list[Withdrawn]:
    """The held outcomes whose superseded reads left stale values (`withdrawal`, CAT-041): the part is held now, and a component
    written for it earlier may hold values of a read that no longer stands, which no read that stands states."""
    by_id: dict[str, list[int]] = {}
    for s in superseded:
        if records[s.index].get("id"):
            by_id.setdefault(str(records[s.index]["id"]), []).append(s.index)
    out: list[Withdrawn] = []
    for o in outcomes:
        named = sorted(i for cid in read_ids(o, records) for i in by_id.get(cid, ()))
        if o.promoted or not named:
            continue
        stale = withdrawal(o, records, (records[i] for i in named))
        if stale:
            out.append(Withdrawn(outcome=o, stale=stale, superseded=[i for i in named if statements(records[i]) & stale.statements]))
    return out


def merge_order(records: Sequence[Mapping[str, Any]], indices: Iterable[int]) -> list[int]:
    """`indices` in the order the merge reads them: the newest read first, then by the document (`document_key`). The merge gives
    a field to the best provenance and, between equals, to the record it reads first, so this order makes the merged record a
    function of the documents and not of the order they arrived in."""
    by_document = sorted(indices, key=lambda i: document_key(records[i]) or ())
    return sorted(by_document, key=lambda i: read_date(records[i]), reverse=True)


def describe_parse_error(exc: Exception) -> str:
    """'parse error: <Model>: <field>: <message>; ...' for a schema refusal, 'parse error: <exception>: <text>' otherwise."""
    if isinstance(exc, ValidationError):
        detail = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'record'}: {e['msg']}" for e in exc.errors())
        return f"parse error: {exc.title}: {detail}"
    return f"parse error: {type(exc).__name__}: {exc}"


def required_fields(component: ComponentBase) -> list[str]:
    """The fields the sourced gate requires of this component: by category (`ComponentBase.required_fields`, so a receiver or
    handset of a closed link names its link in place of an open protocol, ENG-142), by subtype for a tool."""
    if isinstance(component, Tool):
        return list(TOOL_REQUIRED_FIELDS.get(component.subtype, []))
    return component.required_fields()


def synthetic_reason(record: Mapping[str, Any], sources: Mapping[str, Source] | None = None) -> str | None:
    """Why a record is never promoted when it cites the synthetic test fixture's source (`provenance.synthetic_citations`: the fixture's
    id, or a source in `sources` whose marker says so); None when it cites none. The fixture is classed manufacturer so the engine's tests
    build on it, and only the gate keeps it out of a catalogue the service serves (CAT-052)."""
    fixture = synthetic_citations(record, sources or {})
    if not fixture:
        return None
    return f"cites the synthetic test fixture's source {', '.join(fixture)}: test data is never promoted"


def gate(record: Mapping[str, Any], publisher_of: Mapping[str, PublisherClass],
         sources: Mapping[str, Source] | None = None) -> tuple[ComponentBase | None, list[str], list[str]]:
    """The sourced gate on one record: (component, reasons it is held, warnings). The component is None when the schema refuses
    the record and the reason is the parse error. A parsed record passes when `is_sourced` holds, the validator reports no error and it
    cites no synthetic test source (`synthetic_reason`, with `sources` the register the records cite); otherwise each missing required
    field, unsourced field, validation error and the synthetic source is a reason."""
    try:
        comp = parse_component(strip_ingest_keys(record))
    except (ValidationError, KeyError, ValueError, TypeError) as exc:
        return None, [describe_parse_error(exc)], []
    pub = dict(publisher_of)
    report = validate_all([comp])
    errors = report.errors(comp.id)
    present = comp.spec_fields()
    fixture = synthetic_reason(comp.model_dump(mode="json"), sources)
    reasons = ([fixture] if fixture else []) + (
        [f"missing required field '{m}'" for m in required_fields(comp) if m not in present]
        + [f"missing required field {' or '.join(repr(f) for f in group)}" for group in required_any_for(comp.category)
           if not any(f in present for f in group)]
        + [f"unsourced field '{u}'" for u in comp.unsourced_fields(pub)]
        + [f"validation error: {f.detail}" for f in errors])
    if not reasons and not comp.is_sourced(pub):  # a category rule the lists above do not spell out
        reasons = ["not sourced: the record does not pass the provenance gate"]
    warnings = [f"{f.check}: {f.detail}" for f in report.findings if f.severity != "error"]
    return comp, reasons, warnings


@dataclass(frozen=True)
class Makers:
    """The makers and firmware projects the access register names: its rows of publisher class `manufacturer` and
    `firmware_project`, each by its publisher name before any bracket ('Team BlackSheep (TBS)' is 'Team BlackSheep')."""

    manufacturers: frozenset[str] = frozenset()
    firmware_projects: frozenset[str] = frozenset()


def makers_from_register(register: Mapping[str, Any]) -> Makers:
    """`Makers` from a loaded access register (`access.load_register`); assumes each row has `publisher` and `publisher_class`."""
    def names(cls: str) -> frozenset[str]:
        return frozenset(r.publisher.split(" (")[0].strip() for r in register.values() if r.publisher_class == cls and r.publisher)
    return Makers(manufacturers=names("manufacturer"), firmware_projects=names("firmware_project"))


@cache
def repository_makers() -> Makers:
    """`Makers` of the repository's access register (catalog_data/access_register.json); empty when the file is absent."""
    from ..access import load_register
    return makers_from_register(load_register(None))


_FOR_ANOTHER = re.compile(r"\b(?:for|fits?|compatible\s+with|replacement\s+for|upgrade\s+for)\s+(?:the\s+|an?\s+)?$", re.I)


def maker_reasons(component: ComponentBase, makers: Makers) -> list[str]:
    """Why a part's brand is not its maker, as hold reasons (CLAUDE.md section 2 rule 3, DECISIONS.md section 6: one record per
    part). A brand that is a firmware project names the documentation, not the board's maker, and gives the board one id per
    project. A name that names another maker of the register as a whole word ('2 Pairs Gemfan 6040' on EMAX's store) is that
    maker's part on another maker's page, which is no source for it; a maker named after 'for', 'fits' or 'compatible with'
    ('antenna for DJI goggles') names what the part fits, not who made it. Assumes `makers` comes from the access register."""
    brand = (component.brand or "").strip()
    low = brand.lower()
    if any(low == f.lower() for f in makers.firmware_projects):
        return [f"brand '{brand}' is a firmware project, not the part's maker: the board's maker is not read from its page"]
    name = component.name or ""
    for maker in sorted(makers.manufacturers, key=str.lower):
        m = maker.lower()
        if not low or not m or m == low or m in low or low in m:
            continue
        for hit in re.finditer(rf"(?<![A-Za-z0-9]){re.escape(maker)}(?![A-Za-z0-9])", name, re.I):
            if _FOR_ANOTHER.search(name[:hit.start()]):
                continue
            return [f"its name names another maker, '{maker}': a page selling another maker's part is no source for it"]
    return []


_SEVERAL_BOARDS = re.compile(r"\b(?:combo|stack)\b|\bfc\s*[&/+]\s*esc\b|\besc\s*[&/+]\s*fc\b", re.I)


def bundle_reasons(component: ComponentBase) -> list[str]:
    """Why one board's record cannot rest on its page, as hold reasons: an ESC or flight controller whose name names a combo or a
    stack ('BLITZ H7 Pro Combo Set (E80 Pro 4-IN-1 ESC)', 'Borg Mini F7 Stack (60R 4-IN-1 ESC)') was read from a page of several
    boards, whose weights and sizes the reader does not tell apart (iFlight's combo page prints the flight controller's 'Weight: 20g'
    before the ESC's 'Weight: 65g(±10)'). Assumes the record's category is the one board it was filed as."""
    if component.category.value in ("esc", "flight_controller") and _SEVERAL_BOARDS.search(component.name or ""):
        return ["its page sells a combo or stack of several boards, whose weights and sizes are not read apart"]
    return []


def category_reasons(records: Sequence[Mapping[str, Any]], inputs: Iterable[int]) -> list[str]:
    """Why a part's reads do not agree on what it is, as a hold reason (CAT-055): the records `inputs` (indices into `records`, the
    part's documents) file it under more than one category. The merge takes the category of its best read; one part is one
    record, so the part is held with each category and the ids its reads give it until its page's category is read."""
    rows = [records[i] for i in inputs]
    cats = sorted({str(r.get("category")) for r in rows if r.get("category")})
    if len(cats) < 2:
        return []
    ids = sorted({str(r["id"]) for r in rows if r.get("id")})
    return [f"its reads file it under {len(cats)} categories ({', '.join(cats)}" + (f"; ids {', '.join(ids)}" if ids else "")
            + "): one part is one record, so it is held until its page's category is read"]


def product_reasons(records: Sequence[Mapping[str, Any]], inputs: Iterable[int]) -> list[str]:
    """Why one record would stand for several products, as a hold reason (CAT-055): two or more of the part's documents `inputs`
    (indices into `records`) are pages of one site (HTML captures of one host at different URLs) whose records name different
    products (their names differ as the identity reads them, `base.identity_text`): the site's code, or the reader's, is the same
    for each (T-Motor's store prints the JSON-LD sku 'AWD01010267' on its MN1325 and its MN1330 pages; HQProp's 3x4x3 and
    3x4x3V1S). A page and the same product's datasheet, two sites' pages of it, or one product at two URLs under one name are
    one part's documents and merge. The part is held, naming each page with the name it gives, until each product has its own
    code."""
    pages: dict[str, dict[str, str]] = {}
    for i in inputs:
        r = records[i]
        cap = r.get("capture") if isinstance(r.get("capture"), Mapping) else None
        url, path = (str(cap.get("url") or ""), str(cap.get("path") or "")) if cap else ("", "")
        if url and path.lower().endswith((".html", ".htm")):
            pages.setdefault(urlsplit(url).hostname or "", {}).setdefault(url, str(r.get("name") or ""))
    out: list[str] = []
    for host, by_url in sorted(pages.items()):
        if len(by_url) > 1 and len({identity_text(n) for n in by_url.values()}) > 1:
            listed = "; ".join(f"'{n}' ({u})" for u, n in sorted(by_url.items()))
            out.append(f"{len(by_url)} pages of {host} give its code to different products: {listed}; one record is one product, so it is "
                       "held until each has its own code")
    return out


def twin_reasons(outcomes: Sequence[Outcome]) -> dict[int, list[str]]:
    """The hold reasons, by index into `outcomes`, of the parts that would be promoted and share a loose identity with another one
    (CAT-055, `base.loose_identity`): one part under two spellings ('KDE2306XF-2050' and 'KDE 2306XF 2050KV'), which would be
    served twice under two ids. Each is held naming the others; parts already held, and two windings ('KDE2306XF-2050' and
    'KDE2306XF-2550'), are left as they are."""
    groups: dict[tuple[str, str], list[int]] = {}
    for i, o in enumerate(outcomes):
        if o.promoted:
            groups.setdefault(loose_identity(o.record.get("brand"), o.record.get("mpn")), []).append(i)
    out: dict[int, list[str]] = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        for i in members:
            others = "; ".join(f"{outcomes[j].label} ({outcomes[j].record.get('brand')} {outcomes[j].record.get('mpn')})" for j in members if j != i)
            out[i] = [f"the same part as {others}, spelled another way: one part is one record, so neither spelling is served until one stands"]
    return out


def plan_promotion(records: Sequence[Any], publisher_of: Mapping[str, PublisherClass], tolerance: float = 0.08,
                   origins: Sequence[Origin] | None = None, makers: Makers | None = None, sources: Mapping[str, Source] | None = None) -> PromotionPlan:
    """The promote plan over `records` (component dicts as candidates files and candidate rows hold them, with their `capture`,
    in arrival order: file name order for the file promote, row order for the database).

    `origins[i]` is the candidates file record `i` came from (`Origin`); without it every record counts as one undated file, so
    only a newer capture supersedes. Assumes `publisher_of` names the publisher class of every source the records cite (a record
    citing an unknown source is unsourced by definition) and `sources`, when given, the sources themselves: a merged record that
    cites the synthetic test fixture's source is held with that reason (`synthetic_reason`; the fixture's id is known without them).
    The records are not changed. `tolerance` is the cross-source disagreement that sets `source_conflict` (8 %,
    `validate.cross_source_conflicts`). `makers` are the access register's makers and firmware projects (`maker_reasons`); by default
    those of the repository's register."""
    pub = dict(publisher_of)
    known = makers if makers is not None else repository_makers()
    if origins is None:
        origins = [Origin("the input")] * len(records)
    elif len(origins) != len(records):
        raise ValueError(f"{len(origins)} origins for {len(records)} records")
    skipped: list[Skipped] = []
    named: list[int] = []
    for i, r in enumerate(records):
        gap = identity_gap(r)
        if gap is not None:
            skipped.append(Skipped(i, gap))
        else:
            named.append(i)
    standing, superseded = supersede(records, named, origins)
    orphaned = _orphans(records, standing, superseded)
    order = merge_order(records, standing)
    calc_idx = [i for i in order if is_calculator_record(records[i])]
    rest_idx = [i for i in order if not is_calculator_record(records[i])]
    # the merge and the join read component fields alone: a key the file format or the database adds is never a field to merge
    fields = {i: strip_ingest_keys(records[i]) for i in order}
    merged, conflicts = merge_candidates([fields[i] for i in rest_idx], pub, tolerance)
    joined, report = apply_calculator_records(merged, [fields[i] for i in calc_idx], pub, tolerance)

    documents: dict[tuple[str, str], list[int]] = {}
    for i in rest_idx:
        documents.setdefault(part_key(records[i]), []).append(i)
    calculator_inputs: dict[tuple[str, str], list[int]] = {}
    for i in calc_idx:
        calculator_inputs.setdefault(part_key(records[i]), []).append(i)
    joined_to: dict[tuple[str, str], list[int]] = {}
    for j in report.joined:
        joined_to.setdefault(j.manufacturer_key, []).extend(calculator_inputs.pop(j.calculator_key, []))
    not_promoted = [NotPromoted(sorted(calculator_inputs.pop(part_key(u.record), [])), u) for u in report.unmatched]

    outcomes: list[Outcome] = []
    for rec in joined:
        key = part_key(rec)
        comp, reasons, warnings = gate(rec, pub, sources)
        if comp is not None:
            reasons = reasons + maker_reasons(comp, known) + bundle_reasons(comp)
        reasons = reasons + category_reasons(records, documents.get(key, [])) + product_reasons(records, documents.get(key, []))
        outcomes.append(Outcome(record=strip_ingest_keys(rec), inputs=sorted(documents.get(key, []) + joined_to.get(key, [])),
                                component=comp, reasons=reasons, warnings=warnings))
    for i, why in twin_reasons(outcomes).items():
        outcomes[i].reasons.extend(why)
    return PromotionPlan(outcomes=outcomes, skipped=skipped, not_promoted=not_promoted, calculator=report,
                         conflicts=conflicts + report.conflicts, merged_from=len(rest_idx) + len(calc_idx), superseded=superseded,
                         orphaned=orphaned, withdrawn=_withdrawn(outcomes, records, superseded))


def _touches(record: Mapping[str, Any], captured: Collection[str]) -> set[tuple[str, ...]]:
    """What a record's plan shares with other records: its part, its loose identity (a part spelled two ways is held with its
    twin, `twin_reasons`), its document (`document_key` with the capture URLs `captured`:
    the reads of one document supersede one another, whatever parts they name, and a read filed without its capture joins the
    document its URL names) and, for a motor, its brand (`calc_match.brand_key`). A calculator record joins only a manufacturer
    motor of its brand, and the matcher judges a join, an ambiguity and the reason it gives for no join ('KV differs', 'size
    differs', 'no candidate') among the motors of that brand alone. Nothing for a record that names no part."""
    if identity_gap(record) is not None:
        return set()
    keys: set[tuple[str, ...]] = {("part", *part_key(record)), ("twin", *loose_identity(record.get("brand"), record.get("mpn")))}
    doc = document_key(record, captured)
    if doc is not None:
        keys.add(("document", *doc))
    if record.get("category") == "motor":
        keys.add(("motor", brand_key(record.get("brand"))))
    return keys


def plan_scope(records: Sequence[Mapping[str, Any]], arrivals: Iterable[int]) -> list[int]:
    """The records a plan must read so that the parts the arrivals touch come out exactly as in a plan over every record, reasons
    included: the arrivals, every record of a part one of them names or spells another way, every record of a document one of them was read from (with
    the capture URLs of every record, so a read filed without its capture meets the reads of its saved page), for a motor every
    motor of the same brand, and so on until nothing new joins. Assumes each record holds at least its brand, MPN, category,
    `datasheet_url` and capture URL (what the database reads of a row before it loads the records). A record that names no part
    touches nothing but itself. Returns indices into `records`, ascending."""
    captured = captured_urls(r for r in records if identity_gap(r) is None)  # what `supersede` reads: the records that name a part
    touches = [_touches(r, captured) for r in records]
    holders: dict[tuple[str, ...], list[int]] = {}
    for i, keys in enumerate(touches):
        for k in keys:
            holders.setdefault(k, []).append(i)
    scope = set(arrivals)
    todo = list({k for i in scope for k in touches[i]})
    seen = set(todo)
    while todo:
        for i in holders.get(todo.pop(), []):
            if i not in scope:
                scope.add(i)
                fresh = touches[i] - seen
                seen |= fresh
                todo.extend(fresh)
    return sorted(scope)
