"""DAT-028 and CAT-041: the database promote runs the file promote's plan (`catalog.ingest.promote`): documents of one part merge,
calculator records join the manufacturer motor they match and are never promoted alone, each upload counts as one candidates
file so each document's newest read stands as in the file promote (the newer capture, a read of a saved capture before a row
filed without its capture, then the dated and later upload, then the later one), records it cannot read are held with the
reason, a component left without a document is retired, a stored component whose part is held now while a read of it was
superseded is withdrawn when it holds a value only that read states (from its source by its derivation, whatever day it was
read), the pass tells a caller whether a component it wrote replaces one served from elsewhere, and a pass plans what arrived
and the parts and documents it touches, not the whole queue.

The records are verbatim excerpts of real candidates files: `tests/fixtures/ingest/calc_match/` (iFlight, KDE and eCalc motors read
on 2026-11-07; the KDE records hold the run's misread KV of "2,050" and "1,350") and `tests/fixtures/ingest/promote/` (the
KDE6213XF-108 page read on 2026-10-10 and on 2026-11-07, its performance sheet, the contractor's listing seeds). The corrected
KDE reads are the KDE adapter's parse of the saved pages under `tests_scrape/fixtures/kdedirect.com/`, written as the reparse job
writes a candidates file. Each test runs on SQLite and, with ROTORFORGE_TEST_PG_URL set, on Postgres."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.catalogue import to_db
from rotorforge_db.repo import CandidateRepo, ComponentRepo, SourceRepo
from rotorforge_engine import Catalogue
from rotorforge_engine.catalog.access import check_access
from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, read_candidates, read_candidates_file, write_candidates
from rotorforge_engine.catalog.ingest.cli import main as ingest_cli
from rotorforge_engine.schema import ComponentBase, parse_component
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.http import apply_rule

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "ingest"
ECALC_SOURCE = "src-ea6c6007f0"  # the source every record of the 2026-11-07 eCalc read cites
KDE6213 = "RF-MOT-934037FA"  # KDE Direct KDE6213XF-108
KDE2306, KDE500 = "RF-MOT-85C13B52", "RF-MOT-23744DE3"  # KDE2306XF-2050, KDE500XF-1350-G3
RUN = "kde_20261107T142616.json"  # the committed KDE run's candidates file, which `calc_match/kde.json` is an excerpt of
REPARSE = "kde_20261108T101500_reparse.json"  # constructed: the file a reparse at 2026-11-08 10:15 UTC writes
REPARSED = datetime(2026, 11, 8, 10, 15, tzinfo=UTC)
# the KDE6213XF-108's page read on 2026-10-10 (an undated file), the same page read on 2026-11-07 (record 92 of the run), its sheet
PAGE_OLD, PAGE_NEW, SHEET = (FIX / "promote" / n for n in ("kde_6213xf_108_page.json", "kde_6213xf_108_page_20261107.json",
                                                         "kde_6213xf_108_KDE6213-108kV.json"))
PAGE_FIELDS = ["cells_max", "cells_min", "io_a", "kv", "mass_g", "max_current_a", "max_power_w", "mount_screw", "prop_max_in",
               "prop_min_in", "rm_ohm", "shaft_mm", "stator_dia_mm", "stator_len_mm"]  # every value the KDE6213XF-108 page states


async def _load(session: AsyncSession, *files: Path) -> list[dict]:
    """The records of the files, with the sources they cite stored first (the upload route does the same)."""
    records: list[dict] = []
    for f in files:
        sources, items = read_candidates(f)
        await SourceRepo(session).upsert_many(sources)
        records.extend(items)
    return records


async def _kde_reparse(session: AsyncSession, tmp_path: Path, mpns: dict[str, str] | None = None, drop: dict[str, tuple[str, ...]] | None = None,
                       name: str = REPARSE, written: datetime = REPARSED) -> tuple[list[dict], str]:
    """The KDE adapter's parse of the saved KDE2306XF-2050 and KDE500XF-1350-G3 pages (the captures the committed run read,
    fetched 2026-11-07) with the register row on their source, written by `write_candidates` as the reparse job writes them (as
    `name`, at `written`), and read back: (records with their capture, the file's `written_at`); their sources are stored. `mpns`
    files a page under another MPN and `drop` takes fields out of a page's parse (both constructed)."""
    recs = []
    for slug, mpn in (("kde2306xf-2050", "KDE2306XF-2050"), ("kde500xf-1350-g3", "KDE500XF-1350-G3")):
        path = ROOT / "tests_scrape" / "fixtures" / "kdedirect.com" / f"product_{slug}_excerpt.html"
        body = path.read_bytes()
        cap = RawCapture(url=f"https://www.kdedirect.com/products/{slug}", fetched_at=date(2026, 11, 7), content_type="text/html; charset=utf-8",
                         sha256=hashlib.sha256(body).hexdigest(), path=str(path))
        rec = KDE.parse_specs(cap, body, "motor", (mpns or {}).get(mpn, mpn), None)
        apply_rule(rec, check_access(cap.url))
        for field in (drop or {}).get(mpn, ()):
            del rec.fields[field]
        recs.append(rec)
    write_candidates(recs, tmp_path / name, written_at=written)
    f = read_candidates_file(tmp_path / name)
    await SourceRepo(session).upsert_many(f.sources)
    assert f.written_at_text is not None and all(r.get("capture") for r in f.components)
    return f.components, f.written_at_text


def _by(records: list[dict], mpn: str) -> dict:
    return next(r for r in records if r.get("mpn") == mpn)


async def _verdicts(repo: CandidateRepo) -> dict[int, tuple[str, str]]:
    """Every row's state and validation, by row id."""
    return {r.id: (r.state, json.dumps(r.validation, sort_keys=True)) for r in await repo.queue()}


@pytest.mark.asyncio
async def test_a_manufacturer_and_a_calculator_candidate_promote_as_one_component(session: AsyncSession) -> None:
    makers = await _load(session, FIX / "calc_match" / "iflight.json")
    calc = await _load(session, FIX / "calc_match" / "ecalc_motors.json")
    xing, ecalc_xing, lone = _by(makers, "XING 1303"), _by(calc, "XING X1303-5000KV"), _by(calc, "BL2210-25")
    repo = CandidateRepo(session)
    await repo.add_many([xing, ecalc_xing, lone])
    await session.commit()

    result = await repo.promote()
    await session.commit()
    assert result.promoted == ["RF-MOT-85667943"] == result.written and result.planned == 3  # one component, under the manufacturer's id
    comp = await ComponentRepo(session).get("RF-MOT-85667943")
    assert comp is not None and comp.rm_ohm == 0.386 and (comp.io_a, comp.io_at_v) == (0.44, 5.0)  # eCalc's Rm and its Io pair
    assert comp.provenance["rm_ohm"].source_id == ECALC_SOURCE and comp.provenance["rm_ohm"].derivation.value == "read_calculator"
    assert comp.provenance["kv"].derivation.value == "parsed_html" and comp.kv == 5000  # the manufacturer's fields keep their source
    assert await ComponentRepo(session).row(ecalc_xing["id"]) is None  # the calculator record is never a component of its own
    # the unmatched calculator candidate is held with its reason, and each row records what happened to it
    assert result.held == {lone["id"]: ["calculator record not promoted: no candidate: no EMAX motor held"]}
    assert {r.component_id for r in await repo.promoted()} == {xing["id"], ecalc_xing["id"]}
    (held,) = await repo.held()
    assert held.component_id == lone["id"] and held.validation["held_reason"] == result.held[lone["id"]]
    assert await repo.new() == []


@pytest.mark.asyncio
async def test_documents_of_one_part_merge_whenever_they_arrive(session: AsyncSession) -> None:
    page = await _load(session, FIX / "promote" / "kde_6213xf_108_page.json")
    sheet = await _load(session, FIX / "promote" / "kde_6213xf_108_KDE6213-108kV.json")
    seeds = await _load(session, FIX / "promote" / "contractor_v9_seller_seeds.json")
    repo = CandidateRepo(session)
    comps = ComponentRepo(session)
    await repo.add_many(page + seeds)
    await session.commit()
    first = await repo.promote()
    await session.commit()
    kde = await comps.get(KDE6213)
    assert first.promoted == [KDE6213] and kde is not None and kde.thrust_tables == []
    seed_rows = [r for r in await repo.held() if r.record.get("store")]
    assert len(seed_rows) == 2 and all(r.validation["held_reason"] == ["no brand or MPN"] for r in seed_rows)

    # the performance sheet arrives later; the schema refuses it alone (no KV), so the upload route holds it: the next pass still
    # merges it with the page promoted before and rewrites the component with both documents
    await repo.add_many(sheet, state="held")
    await session.commit()
    second = await repo.promote()
    await session.commit()
    kde = await comps.get(KDE6213)
    assert second.written == [KDE6213] and kde is not None and kde.kv == 108 and len(kde.thrust_tables) == 16
    assert second.planned == 2  # the sheet and the page it merges with; the seed rows are not read again
    assert kde.provenance["kv"].source_id == page[0]["provenance"]["kv"]["source_id"]
    assert kde.provenance["thrust_tables"].derivation.value == "parsed_pdf"
    assert len(await comps.thrust_tables(KDE6213)) == 16
    assert len([r for r in await repo.promoted() if r.component_id == KDE6213]) == 2  # both documents' rows

    # a pass with nothing new plans nothing, writes nothing and leaves every row as it was
    before = await _verdicts(repo)
    third = await repo.promote()
    await session.commit()
    assert (third.planned, third.promoted, third.written, third.held) == (0, [], [], {}) and await _verdicts(repo) == before


@pytest.mark.asyncio
async def test_a_corrected_read_supersedes_the_misread_it_corrects(session: AsyncSession, tmp_path: Path) -> None:
    """The committed KDE run read "2,050" and "1,350" as 2.05 and 1.35, and those records promote. The saved pages parsed again
    arrive later in a file that states when it was written: one capture read twice, so the later file stands, the components take
    2050 and 1350, no conflict is flagged between a misread and its correction, and each retired row says why."""
    repo = CandidateRepo(session)
    comps = ComponentRepo(session)
    misread = await _load(session, FIX / "calc_match" / "kde.json")
    await repo.add_many(misread, file_name=RUN)  # uploaded with the run's file name, which dates it
    await session.commit()
    first = await repo.promote()
    await session.commit()
    stored = await comps.get(KDE2306)
    assert KDE2306 in first.written and stored is not None and stored.kv == 2.05  # the misread, as the run filed it

    corrected, written_at = await _kde_reparse(session, tmp_path)
    rows = await repo.add_many(corrected, file_name=REPARSE, written_at=written_at)
    await session.commit()
    second = await repo.promote()
    await session.commit()
    old = {r.component_id: r for r in await repo.superseded()}
    assert set(old) == {KDE2306, KDE500} and second.superseded == {old[KDE2306].id: rows[0].id, old[KDE500].id: rows[1].id}
    assert old[KDE2306].validation["superseded_by"] == rows[0].id
    assert old[KDE2306].validation["held_reason"] == [
        (f"superseded by candidate {rows[0].id}: https://www.kdedirect.com/products/kde2306xf-2050 read again in {REPARSE}, written "
         f"2026-11-08T10:15:00+00:00, after {RUN}, written 2026-11-07T14:26:16+00:00")]
    assert sorted(second.written) == sorted([KDE2306, KDE500]) and second.conflicts == [] and second.retired == []
    assert second.planned == 8  # the two reads and the run's other KDE motors (a calculator entry would be matched among them)
    kde2306, kde500 = await comps.get(KDE2306), await comps.get(KDE500)
    assert kde2306 is not None and kde2306.kv == 2050 and kde2306.source_conflict is False
    assert kde500 is not None and kde500.kv == 1350 and kde500.max_power_w == 2485 and (kde500.io_a, kde500.io_at_v) == (4.2, 10.0)
    assert kde2306.provenance["kv"].source_id == corrected[0]["provenance"]["kv"]["source_id"] == misread[1]["provenance"]["kv"]["source_id"]
    assert {r.id for r in await repo.promoted() if r.component_id in (KDE2306, KDE500)} == {rows[0].id, rows[1].id}


@pytest.mark.asyncio
async def test_an_undated_upload_loses_to_a_dated_one_whichever_arrives_first(session: AsyncSession, tmp_path: Path) -> None:
    """The corrected reads arrive first in a dated file; the run's misread records arrive after, uploaded without a file name
    or a `written_at`, as an older candidates file would be: one capture read twice, and the undated upload loses although it
    arrived last, so the stored components keep 2050 and 1350 and the late rows are retired on arrival with the reason."""
    repo = CandidateRepo(session)
    comps = ComponentRepo(session)
    corrected, written_at = await _kde_reparse(session, tmp_path)
    rows = await repo.add_many(corrected, file_name=REPARSE, written_at=written_at)
    await session.commit()
    assert sorted((await repo.promote()).written) == sorted([KDE2306, KDE500])
    await session.commit()
    late = await repo.add_many(await _load(session, FIX / "calc_match" / "kde.json"))  # undated
    await session.commit()
    second = await repo.promote()
    await session.commit()
    gone = {r.component_id: r for r in late if r.state == "superseded"}
    assert set(gone) == {KDE2306, KDE500} and second.superseded == {gone[KDE2306].id: rows[0].id, gone[KDE500].id: rows[1].id}
    why = gone[KDE2306].validation["held_reason"][0]
    assert why.startswith(f"superseded by candidate {rows[0].id}: https://www.kdedirect.com/products/kde2306xf-2050 read again in {REPARSE}, "
                          "written 2026-11-08T10:15:00+00:00; the upload of ")
    assert why.endswith(" UTC states no date (no written_at, no timestamp in its name), and an undated file loses to a dated one")
    assert KDE2306 not in second.written and KDE500 not in second.written and len(second.written) == 4  # the run's other four motors
    kde2306, kde500 = await comps.get(KDE2306), await comps.get(KDE500)
    assert kde2306 is not None and kde2306.kv == 2050 and kde500 is not None and kde500.kv == 1350


@pytest.mark.asyncio
async def test_the_newer_capture_stands_whichever_arrives_last(session: AsyncSession) -> None:
    """The KDE6213XF-108 page read from its capture of 2026-11-07 arrives first, its read of the capture of 2026-10-10 last: the
    newer capture stands, the late upload is superseded on arrival and the stored component is not rewritten."""
    repo = CandidateRepo(session)
    newer = await _load(session, FIX / "promote" / "kde_6213xf_108_page_20261107.json")
    (newer_row,) = await repo.add_many(newer, file_name=RUN)
    await session.commit()
    first = await repo.promote()
    await session.commit()
    assert first.written == [KDE6213]
    older = await _load(session, FIX / "promote" / "kde_6213xf_108_page.json")
    (older_row,) = await repo.add_many(older, file_name="kde_6213xf_108_page.json")
    await session.commit()
    second = await repo.promote()
    await session.commit()
    assert second.superseded == {older_row.id: newer_row.id} and second.written == [] and second.promoted == [KDE6213]
    assert older_row.validation["held_reason"] == [
        (f"superseded by candidate {newer_row.id}: https://www.kdedirect.com/products/kde6213xf-108 fetched again on 2026-11-07 and read "
         f"in {RUN}; this read is of the capture of 2026-10-10")]
    kde = await ComponentRepo(session).get(KDE6213)
    assert kde is not None and kde.provenance["kv"].retrieved_at.isoformat() == "2026-11-07"
    assert kde.name == "KDE6213XF-108 Brushless Motor for Heavy-Lift Electric Multi-Rotor (UAS) Series"


@pytest.mark.asyncio
async def test_a_component_left_without_a_document_is_retired(session: AsyncSession, tmp_path: Path) -> None:
    """The run's KDE records promote; the KDE2306XF-2050 page is then read again and filed under another MPN (constructed: the
    adapter's parse of the saved page named 'KDE2306XF', as a naming fix would file it). The page's newest read names another
    part, so no document of RF-MOT-85C13B52 is left: the stored component is retired and the part the read names is written."""
    repo = CandidateRepo(session)
    comps = ComponentRepo(session)
    await repo.add_many(await _load(session, FIX / "calc_match" / "kde.json"), file_name=RUN)
    await session.commit()
    await repo.promote()
    await session.commit()
    renamed, written_at = await _kde_reparse(session, tmp_path, mpns={"KDE2306XF-2050": "KDE2306XF"})
    new_id = CandidateRecord("motor", "KDE Direct", "KDE2306XF", "").component_id()
    assert renamed[0]["id"] == new_id
    await repo.add_many(renamed, file_name=REPARSE, written_at=written_at)
    await session.commit()
    result = await repo.promote()
    await session.commit()
    assert result.retired == [KDE2306] and result.status_set == {KDE2306: "retired"} and new_id in result.written and KDE500 in result.written
    old_row, new_row = await comps.row(KDE2306), await comps.row(new_id)
    assert old_row is not None and old_row.status == "retired" and new_row is not None and new_row.status == "sourced"
    assert KDE2306 not in await comps.ids(statuses=["sourced"])
    again = await repo.promote(full=True)  # a pass over every live row retires nothing more: no live row names the part
    await session.commit()
    assert again.retired == [] and again.status_set == {} and again.written == []


@pytest.mark.asyncio
async def test_a_row_filed_without_its_capture_is_superseded_by_the_saved_page_read_again(session: AsyncSession, tmp_path: Path) -> None:
    """The earlier upload route stored every record without its capture and without a file name: the run's KDE2306XF-2050
    record so stored (constructed: its record in `calc_match/kde.json` without the capture) cites its page only as its
    `datasheet_url`, and promotes with the misread KV of 2.05. The saved pages parsed again arrive in a dated file: the read of
    the saved page supersedes the row, the part takes 2050 with no conflict. The row filed without its capture uploaded again
    afterwards is superseded on arrival and nothing is rewritten."""
    repo = CandidateRepo(session)
    comps = ComponentRepo(session)
    run = await _load(session, FIX / "calc_match" / "kde.json")
    legacy = {k: v for k, v in _by(run, "KDE2306XF-2050").items() if k != "capture"}
    (legacy_row,) = await repo.add_many([legacy])
    await session.commit()
    first = await repo.promote()
    await session.commit()
    stored = await comps.get(KDE2306)
    assert first.written == [KDE2306] and stored is not None and stored.kv == 2.05

    corrected, written_at = await _kde_reparse(session, tmp_path)
    rows = await repo.add_many(corrected, file_name=REPARSE, written_at=written_at)
    await session.commit()
    second = await repo.promote()
    await session.commit()
    why = (f"superseded by candidate {rows[0].id}: https://www.kdedirect.com/products/kde2306xf-2050 read from its capture of 2026-11-07 "
           f"in {REPARSE}; this read cites the page without a capture, and a read of the saved page stands before it")
    assert second.superseded == {legacy_row.id: rows[0].id} and legacy_row.state == "superseded" and legacy_row.validation["held_reason"] == [why]
    assert sorted(second.written) == sorted([KDE2306, KDE500]) and second.conflicts == [] and second.retired == [] and second.withdrawn == {}
    kde2306 = await comps.get(KDE2306)
    assert kde2306 is not None and kde2306.kv == 2050 and kde2306.source_conflict is False and not (kde2306.notes or "").startswith("merged from")

    (late,) = await repo.add_many([legacy])
    await session.commit()
    third = await repo.promote()
    await session.commit()
    # the late row, the saved page's read it shares a document with, and the other KDE motor stored (KDE500XF-1350-G3)
    assert third.superseded == {late.id: rows[0].id} and third.written == [] and sorted(third.promoted) == sorted([KDE2306, KDE500])
    assert third.planned == 3 and late.validation["held_reason"] == [why]


@pytest.mark.asyncio
async def test_two_ecalc_uploads_supersede_nothing(session: AsyncSession) -> None:
    """eCalc's motor and battery entries of the 2026-11-07 read carry no capture and cite one calculator URL: each entry is a
    document of its own, so the two uploads supersede nothing, alone or beside the run's KDE reads, each with its capture."""
    repo = CandidateRepo(session)
    at = datetime(2026, 11, 8, 9, 0, tzinfo=UTC)  # constructed upload times: one apart from the other
    await repo.add_many(await _load(session, FIX / "calc_match" / "ecalc_motors.json"), file_name="ecalc_motors_2026-11-07.json", uploaded_at=at)
    await repo.add_many(await _load(session, FIX / "calc_match" / "ecalc_batteries.json"), file_name="ecalc_batteries_2026-11-07.json",
                        uploaded_at=at.replace(minute=1))
    await session.commit()
    alone = await repo.promote()
    await session.commit()
    assert alone.superseded == {} and alone.promoted == [] and alone.planned == 17 and len(alone.held) == 17
    await repo.add_many(await _load(session, FIX / "calc_match" / "kde.json"), file_name=RUN, uploaded_at=at.replace(minute=2))
    await session.commit()
    beside = await repo.promote(full=True)
    await session.commit()
    assert beside.superseded == {} and len(beside.promoted) == 6 and beside.planned == 23 and await repo.superseded() == []


@pytest.mark.asyncio
async def test_a_part_whose_newest_read_is_held_is_withdrawn(session: AsyncSession, tmp_path: Path) -> None:
    """The run's KDE records promote, KDE2306XF-2050 with the misread KV of 2.05. The saved pages are parsed again into a dated
    file by a parse that lost the KDE2306XF-2050's weight (constructed: the adapter's parse without `mass_g`): it supersedes the
    run's read and leaves the part held, so the stored component, which holds the superseded read's values, is set held and leaves
    the sourced catalogue. Every later pass that plans the part names it withdrawn again (it is still held, and a superseded row
    still names it) and changes no status while the row is held. A database an earlier pass left serving it (constructed: set
    sourced again by hand) is put right by a pass over every live row, which reads the superseded row of that earlier pass. A
    later parse that reads the weight again writes the part back as sourced with the page's values."""
    repo = CandidateRepo(session)
    comps = ComponentRepo(session)
    await repo.add_many(await _load(session, FIX / "calc_match" / "kde.json"), file_name=RUN)
    await session.commit()
    await repo.promote()
    await session.commit()
    stored = await comps.get(KDE2306)
    assert stored is not None and stored.kv == 2.05

    lost, written_at = await _kde_reparse(session, tmp_path, drop={"KDE2306XF-2050": ("mass_g",)})
    rows = await repo.add_many(lost, file_name=REPARSE, written_at=written_at)
    await session.commit()
    second = await repo.promote()
    await session.commit()
    assert second.withdrawn == {KDE2306: ["missing required field 'mass_g'"]} and second.held == second.withdrawn
    assert second.status_set == {KDE2306: "held"}
    assert len(second.superseded) == 2 and second.written == [KDE500] and second.retired == []
    row = await comps.row(KDE2306)
    assert row is not None and row.status == "held" and KDE2306 not in await comps.ids(statuses=["sourced"])
    assert rows[0].state == "held" and rows[0].validation["held_reason"] == ["missing required field 'mass_g'"]
    idle = await repo.promote(full=True)  # still withdrawn, already held: no status to change
    await session.commit()
    assert idle.withdrawn == second.withdrawn and idle.status_set == {} and idle.written == [] and idle.superseded == {}
    row = await comps.row(KDE2306)
    assert row is not None and row.status == "held"

    await comps.set_status(KDE2306, "sourced")
    await session.commit()
    again = await repo.promote(full=True)
    await session.commit()
    assert again.superseded == {} and again.withdrawn == {KDE2306: ["missing required field 'mass_g'"]} and again.status_set == {KDE2306: "held"}
    assert KDE2306 not in await comps.ids(statuses=["sourced"])

    whole, whole_at = await _kde_reparse(session, tmp_path, name="kde_20261109T080000_reparse.json", written=datetime(2026, 11, 9, 8, tzinfo=UTC))
    await repo.add_many(whole, file_name="kde_20261109T080000_reparse.json", written_at=whole_at)
    await session.commit()
    last = await repo.promote()
    await session.commit()
    # both pages read again; KDE500XF-1350-G3's read gives the record stored, so only the withdrawn part is written
    assert last.written == [KDE2306] and last.withdrawn == {} and last.status_set == {} and len(last.superseded) == 2
    back = await comps.get(KDE2306)
    row = await comps.row(KDE2306)
    assert back is not None and back.kv == 2050 and back.mass_g == _by(whole, "KDE2306XF-2050")["mass_g"] and row is not None and row.status == "sourced"


@pytest.mark.asyncio
@pytest.mark.parametrize(("edit", "retired", "withdrawn", "written"), [
    pytest.param({"drop": {"KDE2306XF-2050": ("mass_g",)}}, [], {KDE2306: ["missing required field 'mass_g'"]}, 5, id="withdrawn"),
    pytest.param({"mpns": {"KDE2306XF-2050": "KDE2306XF"}}, [KDE2306], {}, 6, id="retired"),
])
async def test_a_part_the_database_never_stored_is_named_retired_or_withdrawn(session: AsyncSession, tmp_path: Path, edit: dict,
                                                                              retired: list, withdrawn: dict, written: int) -> None:
    """The run's file and a later reparse arrive before any pass, so no component of the run is ever stored. A reparse that lost
    the KDE2306XF-2050's weight leaves the part held while its run read is superseded (withdrawn); one that files the page under
    another MPN leaves RF-MOT-85C13B52 without a document (retired). The pass names the part all the same, for a caller that
    serves it from elsewhere (the API's live catalogue loads the sourced directory the file promote wrote), and sets no status,
    since no row of it is stored."""
    repo = CandidateRepo(session)
    comps = ComponentRepo(session)
    await repo.add_many(await _load(session, FIX / "calc_match" / "kde.json"), file_name=RUN)
    reparse, written_at = await _kde_reparse(session, tmp_path, **edit)
    await repo.add_many(reparse, file_name=REPARSE, written_at=written_at)
    await session.commit()
    result = await repo.promote()
    await session.commit()
    assert (result.retired, result.withdrawn, len(result.written), len(result.superseded)) == (retired, withdrawn, written, 2)
    assert result.status_set == {} and await comps.row(KDE2306) is None and KDE2306 not in result.written


@pytest.mark.asyncio
async def test_promote_sets_a_stored_component_sourced_whatever_status_it_had(session: AsyncSession) -> None:
    """A part stored with another status and the same record (the catalogue import stores a component as candidate when a source
    it cites is unknown, rotorforge_db/catalogue.py; a part set aside by hand is held) is written as sourced when its read is
    promoted, not reported promoted and left as it was."""
    repo = CandidateRepo(session)
    comps = ComponentRepo(session)
    page = await _load(session, FIX / "promote" / "kde_6213xf_108_page_20261107.json")
    await comps.upsert(parse_component({k: v for k, v in page[0].items() if k not in ("capture", "sources")}), "candidate")
    await repo.add_many(page)  # the upload that brings the record with its source
    await session.commit()
    first = await repo.promote()
    await session.commit()
    row = await comps.row(KDE6213)
    assert first.promoted == first.written == [KDE6213] and row is not None and row.status == "sourced"

    await comps.set_status(KDE6213, "held")
    await session.commit()
    idle = await repo.promote()  # nothing arrived: the status set by hand stays
    await session.commit()
    row = await comps.row(KDE6213)
    assert idle.planned == 0 and row is not None and row.status == "held"
    (again,) = await repo.add_many(page)  # the same read uploaded again
    await session.commit()
    second = await repo.promote()
    await session.commit()
    row = await comps.row(KDE6213)
    assert second.written == [KDE6213] and len(second.superseded) == 1 and row is not None and row.status == "sourced"
    assert [r.id for r in await repo.promoted()] == [again.id]


@pytest.mark.asyncio
async def test_a_pass_plans_what_arrived_and_matches_a_pass_over_the_whole_queue(session: AsyncSession) -> None:
    """Each pass reads the rows that arrived and the rows of the parts they touch (for a motor, every motor of its brand); a pass
    over every live row afterwards changes nothing, so the narrow passes decided exactly what a whole-queue pass decides."""
    repo = CandidateRepo(session)
    planned = []
    for files in (("promote", "kde_6213xf_108_page.json"), ("promote", "kde_6213xf_108_KDE6213-108kV.json"), ("promote", "contractor_v9_seller_seeds.json"),
                  ("calc_match", "iflight.json"), ("calc_match", "ecalc_motors.json"), ("calc_match", "tmotor.json")):
        await repo.add_many(await _load(session, FIX.joinpath(*files)))
        await session.commit()
        planned.append((await repo.promote()).planned)
        await session.commit()
    # the page; the sheet with the page; the two seeds alone; the four iFlight motors (the KDE rows are not read); the 16 eCalc
    # entries with the iFlight motors and the KDE6213XF-108's two documents (motors of the brands eCalc names); T-Motor's page
    # with the three eCalc T-Motor entries
    assert planned == [1, 2, 2, 4, 22, 4]
    before = await _verdicts(repo)
    full = await repo.promote(full=True)
    await session.commit()
    assert full.planned == 25 and full.written == [] and await _verdicts(repo) == before


async def _import_directory(session: AsyncSession, tmp_path: Path, files: dict[str, Path]) -> Catalogue:
    """The sourced directory the file promote writes over `files` (name -> the file copied under it), stored as the catalogue
    import stores a catalogue (`to_db`: status sourced when the gate holds), as a database seeded from catalog_data/sourced holds
    it."""
    candidates = tmp_path / "candidates"
    candidates.mkdir()
    for name, f in files.items():
        (candidates / name).write_text(f.read_text())
    assert ingest_cli(["promote", "--candidates", str(candidates), "--out", str(tmp_path / "sourced")]) == 0
    cat = Catalogue.load_dir(tmp_path / "sourced")
    await to_db(cat, session)
    await session.commit()
    return cat


def _file_component(where: Path, files: dict[str, Path], cid: str) -> ComponentBase:
    """The component `cid` as the sourced directory serves it after the file promote over `files` (name -> the file copied
    under it), run in `where`."""
    candidates = where / "candidates"
    candidates.mkdir(parents=True)
    for name, f in files.items():
        (candidates / name).write_text(f.read_text())
    assert ingest_cli(["promote", "--candidates", str(candidates), "--out", str(where / "sourced")]) == 0
    return Catalogue.load_dir(where / "sourced").get(cid)


def _dropped(path: Path, name: str) -> list[dict]:
    """A candidates file's records with the field `name` and its provenance taken out (constructed: a parse that lost it)."""
    return [{**{k: v for k, v in r.items() if k != name}, "provenance": {k: v for k, v in r["provenance"].items() if k != name}}
            for r in read_candidates(path)[1]]


def _renamed(path: Path, mpn: str) -> list[dict]:
    """A candidates file's records filed under `mpn` and the id it gives (constructed: a naming fix)."""
    return [dict(r, mpn=mpn, id=CandidateRecord(r["category"], r["brand"], mpn, "").component_id()) for r in read_candidates(path)[1]]


def _fetched_again(path: Path, on: str) -> list[dict]:
    """A candidates file's records with the capture fetched again on `on` and every read date (`retrieved_at` of each field and
    each thrust table) moved to that day (constructed: the same document fetched again unchanged, as KDE fetches its PDFs
    again); every value, source and derivation as it was."""
    def redated(r: dict) -> dict:
        tables = [dict(t, provenance={**t["provenance"], "retrieved_at": on}) for t in r.get("thrust_tables") or []]
        return {**r, "capture": {**r["capture"], "fetched_at": on}, "provenance": {k: {**v, "retrieved_at": on} for k, v in r["provenance"].items()},
                **({"thrust_tables": tables} if tables else {})}

    return [redated(r) for r in read_candidates(path)[1]]


FETCHED_AGAIN = "kde_20261109T041129.json"  # the name of the KDE PDF run's file of 2026-11-09, for a constructed read of that day


@pytest.mark.asyncio
@pytest.mark.parametrize("again", ["uploaded-twice", "fetched-again"])
async def test_a_read_uploaded_twice_leaves_a_stored_component_as_it_was(session: AsyncSession, tmp_path: Path, again: str) -> None:
    """The database stores the KDE6213XF-108 as the catalogue import stores the sourced directory the file promote wrote over its
    page and sheet. The sheet then arrives twice, held at upload as the upload route holds it (alone it states no KV), with a pass
    after each upload: the same file by its name, or the second time fetched again unchanged on 2026-11-09 (constructed: the
    capture and the read dates moved, in a file named as the KDE PDF run of that day names its own). The second upload supersedes
    the first and states it again value for value, from the same source by the same derivation, so nothing is stale, nothing is
    withdrawn and the stored component stays sourced."""
    await _import_directory(session, tmp_path, {PAGE_OLD.name: PAGE_OLD, SHEET.name: SHEET})
    repo, comps = CandidateRepo(session), ComponentRepo(session)
    sheet = await _load(session, SHEET)
    uploads = [(sheet, SHEET.name), (sheet, SHEET.name) if again == "uploaded-twice" else (_fetched_again(SHEET, "2026-11-09"), FETCHED_AGAIN)]
    results = []
    for records, name in uploads:
        await repo.add_many(records, state="held", file_name=name)
        await session.commit()
        results.append(await repo.promote())
        await session.commit()
    first, second = results
    assert first.superseded == {} and len(second.superseded) == 1 and second.planned == 2
    assert first.held == second.held == {KDE6213: ["parse error: Motor: kv: Field required"]}
    assert second.withdrawn == {} and second.stale == {} and second.status_set == {} and second.retired == []
    row = await comps.row(KDE6213)
    assert row is not None and row.status == "sourced" and KDE6213 in await comps.ids(statuses=["sourced"])


@pytest.mark.asyncio
async def test_a_held_part_whose_superseded_row_was_read_again_unchanged_keeps_its_stored_component(session: AsyncSession) -> None:
    """The KDE6213XF-108's page promotes the part alone and is uploaded again: the later upload stands, states the first again,
    and the stored component is not rewritten. Its sheet then arrives in an upload that brings no sources (an older bare file):
    the sheet's tables cite a source the database does not know, so the part is held. Its one superseded row is stated again by
    the row that stands, so nothing is stale: the part is not withdrawn, and the component the first pass wrote stays sourced as
    any other held part an earlier pass wrote does."""
    repo, comps = CandidateRepo(session), ComponentRepo(session)
    page = await _load(session, PAGE_OLD)
    passes = []
    for _ in (1, 2):
        await repo.add_many(page, file_name=PAGE_OLD.name)
        await session.commit()
        passes.append(await repo.promote())
        await session.commit()
    assert passes[0].written == [KDE6213] and len(passes[1].superseded) == 1 and passes[1].written == [] and passes[1].promoted == [KDE6213]
    await repo.add_many(read_candidates(SHEET)[1], state="held")  # its source is not stored
    await session.commit()
    third = await repo.promote()
    await session.commit()
    # the pass plans the sheet and the page row that stands, and reads what the superseded page row stated
    held = third.held.get(KDE6213, [])  # each of the sheet's tables named by its place, on its own provenance (CAT-049)
    assert list(third.held) == [KDE6213] and held == [f"unsourced field 'thrust_tables[{i}]'" for i in range(len(held))] and len(held) >= 1
    assert third.planned == 2
    assert third.withdrawn == {} and third.stale == {} and third.status_set == {}
    stored, row = await comps.get(KDE6213), await comps.row(KDE6213)
    assert stored is not None and stored.thrust_tables == [] and row is not None and row.status == "sourced"


@pytest.mark.asyncio
@pytest.mark.parametrize(("edit", "page_read"), [
    pytest.param("lost", PAGE_NEW, id="withdrawn-newer-page"),
    pytest.param("lost", PAGE_OLD, id="withdrawn-older-page"),
    pytest.param("renamed", PAGE_NEW, id="retired-newer-page"),
    pytest.param("renamed", PAGE_OLD, id="retired-older-page"),
])
async def test_a_stored_component_that_holds_a_stale_value_changes_status(session: AsyncSession, tmp_path: Path, edit: str, page_read: Path) -> None:
    """The database stores the KDE6213XF-108 as imported from the sourced directory the file promote wrote over its sheet and one
    read of its page (of 2026-11-07 or of 2026-10-10). The page read of 2026-10-10 and the page read again from its capture of
    2026-11-07 then arrive, by a parse that lost the weight (`lost`: the part is held and withdrawn, and the weight alone is
    stale, since the newer read states the other 13 values again) or one that files the page under another MPN (`renamed`: no
    document of the part is left, so it is retired and every value of the older read is stale; both constructed). The stored
    component holds those values from the same source by the same derivation whichever day its page was read, and is set held
    or retired."""
    await _import_directory(session, tmp_path, {(RUN if page_read == PAGE_NEW else page_read.name): page_read, SHEET.name: SHEET})
    repo, comps = CandidateRepo(session), ComponentRepo(session)
    await repo.add_many(await _load(session, PAGE_OLD), file_name=PAGE_OLD.name)
    await repo.add_many(_dropped(PAGE_NEW, "mass_g") if edit == "lost" else _renamed(PAGE_NEW, "KDE6213XF"), file_name=RUN)
    await session.commit()
    result = await repo.promote()
    await session.commit()
    if edit == "lost":
        assert result.withdrawn == {KDE6213: ["missing required field 'mass_g'"]} and result.retired == []
        assert sorted({s[0] for s in result.stale[KDE6213].statements}) == ["mass_g"] and result.status_set == {KDE6213: "held"}
    else:
        assert result.retired == [KDE6213] and result.withdrawn == {} and result.written == [_renamed(PAGE_NEW, "KDE6213XF")[0]["id"]]
        assert sorted({s[0] for s in result.stale[KDE6213].statements}) == PAGE_FIELDS and result.status_set == {KDE6213: "retired"}
    row = await comps.row(KDE6213)
    assert row is not None and row.status == ("held" if edit == "lost" else "retired")


@pytest.mark.asyncio
@pytest.mark.parametrize(("built_from", "status"), [pytest.param("run", "held", id="misread-held"),
                                                    pytest.param("page", "sourced", id="corrected-stays")])
async def test_a_stored_component_that_holds_no_stale_value_keeps_its_status(session: AsyncSession, tmp_path: Path, built_from: str,
                                                                            status: str) -> None:
    """The database stores the KDE run's six motors as imported from the sourced directory the file promote wrote over the run's
    file (KDE2306XF-2050 with the misread KV of 2.05), or KDE2306XF-2050 alone as imported from the directory written over its
    page read whole (KV 2050). The run's file then arrives with the saved pages parsed again by a parse that lost the
    KDE2306XF-2050's KV (constructed): the part is held and withdrawn, and the misread KV, the run read's 29 g and its 5" smallest
    propeller are stale (the page read again gives the motor's weight as delivered, 'Motor Weight: 29 g (42 g with Wires/Bullets)'
    is 42 g, DECISIONS.md section 6, and 'Propeller Size: Up to 8" (5" Maximum on 6S)' states no smallest size), since the parse
    states the run read's other values again. The stored component built from the run holds them and is set held; the one built
    from the page read whole holds none and stays sourced."""
    if built_from == "run":
        await _import_directory(session, tmp_path, {RUN: FIX / "calc_match" / "kde.json"})
    else:
        whole, written_at = await _kde_reparse(session, tmp_path)
        await _import_directory(session, tmp_path, {REPARSE: tmp_path / REPARSE})
    stored = await ComponentRepo(session).get(KDE2306)
    assert stored is not None and stored.kv == (2.05 if built_from == "run" else 2050)
    repo, comps = CandidateRepo(session), ComponentRepo(session)
    await repo.add_many(await _load(session, FIX / "calc_match" / "kde.json"), file_name=RUN)
    lost, written_at = await _kde_reparse(session, tmp_path, drop={"KDE2306XF-2050": ("kv",)})
    await repo.add_many(lost, file_name=REPARSE, written_at=written_at)
    await session.commit()
    result = await repo.promote()
    await session.commit()
    assert result.withdrawn == {KDE2306: ["parse error: Motor: kv: Field required"]} and result.retired == [] and len(result.superseded) == 2
    assert sorted({s[0] for s in result.stale[KDE2306].statements}) == ["kv", "mass_g", "prop_min_in"]
    assert result.status_set == ({KDE2306: "held"} if status == "held" else {})
    row = await comps.row(KDE2306)
    assert row is not None and row.status == status


@pytest.mark.asyncio
async def test_the_pass_tells_whether_a_component_it_wrote_replaces_one_served_from_elsewhere(session: AsyncSession, tmp_path: Path) -> None:
    """`PromotionResult.replaces`: the database receives the KDE6213XF-108's page read of 2026-10-10 and its read of 2026-11-07,
    never its sheet, and writes the part from the newer read alone (`built` is the component as stored). A component served from
    the older page alone is replaced; one served from the page and the sheet states 16 thrust tables no row states, carries no
    stale value, and is not. The evidence reaches the rows earlier passes superseded, for every part a pass promotes: the KDE
    run's KDE2306XF-2050 (the misread KV of 2.05) superseded by its saved page parsed again, then a later pass that rewrites the
    part with KDE's mount schematic of 2026-11-09 (a document of the part that states no value, from the KDE PDF run): a
    component served from the run's file carries the stale 2.05 and is replaced. The same pass promotes the KDE6213XF-108 again
    without rewriting it, and its evidence still holds the page read the first pass superseded."""
    repo = CandidateRepo(session)
    await repo.add_many(await _load(session, PAGE_OLD), file_name=PAGE_OLD.name)
    await repo.add_many(await _load(session, PAGE_NEW), file_name=RUN)
    await session.commit()
    result = await repo.promote()
    await session.commit()
    assert result.written == [KDE6213] and len(result.superseded) == 1
    served = {name: _file_component(tmp_path / name, files, KDE6213) for name, files in
              (("older_page", {PAGE_OLD.name: PAGE_OLD}), ("page_and_sheet", {PAGE_OLD.name: PAGE_OLD, SHEET.name: SHEET}))}
    assert len(served["page_and_sheet"].thrust_tables) == 16
    assert result.replaces(KDE6213, served["older_page"]) and not result.replaces(KDE6213, served["page_and_sheet"])
    assert not result.replaces(KDE6213, served["page_and_sheet"].model_dump(mode="json"))  # the dict the database stores
    assert not result.replaces(KDE2306, served["older_page"])  # an id the pass did not promote
    stored = await ComponentRepo(session).get(KDE6213)
    assert stored is not None and result.built[KDE6213] == stored.model_dump(mode="json")

    await repo.add_many(await _load(session, FIX / "calc_match" / "kde.json"), file_name=RUN)
    corrected, written_at = await _kde_reparse(session, tmp_path)
    await repo.add_many(corrected, file_name=REPARSE, written_at=written_at)
    await session.commit()
    assert KDE2306 in (await repo.promote()).written
    await session.commit()
    plates = [r for r in await _load(session, FIX / "kde_pdf_run" / FETCHED_AGAIN) if r["id"] == KDE2306]
    await repo.add_many(plates, state="held", file_name=FETCHED_AGAIN)
    await session.commit()
    later = await repo.promote()
    await session.commit()
    assert later.written == [KDE2306] and later.superseded == {}  # the schematic adds a document: the notes name it
    assert [r["capture"]["fetched_at"] for r in later.evidence[KDE2306].superseded] == ["2026-11-07"]  # the run's read
    misread = _file_component(tmp_path / "run", {RUN: FIX / "calc_match" / "kde.json"}, KDE2306)
    assert misread.kv == 2.05 and later.replaces(KDE2306, misread)
    # the KDE6213XF-108, a motor of the brand, is planned and promoted again without being rewritten: its evidence holds the page
    # read the first pass superseded
    assert KDE6213 in later.promoted and KDE6213 not in later.written
    assert [r["capture"]["fetched_at"] for r in later.evidence[KDE6213].superseded] == ["2026-10-10"]
    assert later.replaces(KDE6213, served["older_page"]) and not later.replaces(KDE6213, served["page_and_sheet"])
