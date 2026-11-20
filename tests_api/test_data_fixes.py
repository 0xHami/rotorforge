"""DAT-028 and CAT-041 over HTTP: `POST /api/ingest/candidates` keeps a document the schema refuses alone when it names a part and
counts each upload as one candidates file (dated by its `written_at`, else by the jobs file name given as `?file=`), and
`POST /api/ingest/promote` runs the file promote's plan over what arrived and the parts and documents it touches: documents of one
part merge, a calculator record joins its manufacturer motor, each document's newest read stands, and the live catalogue changes
a component it serves only on what the database's rows state, whether the database stored it or the service loaded it from the
sourced directory the file promote wrote. A stale value is a value only a superseded read states, from its source by its
derivation, whatever day it was read. The component the pass wrote replaces a served one that holds a stale value or was built
from documents the database holds; a served one built from a document the database never received that holds no stale value is
kept as served. A served component the pass retired or withdrew leaves when it holds a stale value and stays when it holds none.

The payloads are the candidates files as the acquisition runs wrote them, verbatim excerpts under `tests/fixtures/ingest/`
(`promote/` and `calc_match/`, README in each); the corrected KDE reads are the KDE adapter's parse of the saved pages under
`tests_scrape/fixtures/kdedirect.com/` with the register row on their source, written as the reparse job writes them."""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rotorforge_api import create_app
from rotorforge_engine import Catalogue, Policy
from rotorforge_engine.catalog.access import check_access
from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, write_candidates
from rotorforge_engine.catalog.ingest.cli import main as ingest_cli
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.http import apply_rule

from .conftest import fixture_catalogue, make_settings

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "ingest"
RUN = "kde_20261107T142616.json"  # the committed KDE run's candidates file, which `calc_match/kde.json` is an excerpt of
REPARSE = "kde_20261108T101500_reparse.json"  # constructed: the file a reparse at 2026-11-08 10:15 UTC writes
KDE2306, KDE500 = "RF-MOT-85C13B52", "RF-MOT-23744DE3"  # KDE2306XF-2050, KDE500XF-1350-G3
KDE6213 = "RF-MOT-934037FA"  # KDE6213XF-108
# its page read on 2026-10-10 (an undated file), the same page read on 2026-11-07 (record 92 of the run's file), its sheet
PAGE_OLD, PAGE_NEW, SHEET = (FIX / "promote" / n for n in ("kde_6213xf_108_page.json", "kde_6213xf_108_page_20261107.json",
                                                         "kde_6213xf_108_KDE6213-108kV.json"))
NOTHING = {"planned": 0, "promoted": 0, "written": 0, "held": 0, "conflicts": 0, "superseded": 0, "retired": 0, "withdrawn": 0,
           "status_set": 0, "added_to_live_catalogue": 0, "updated_in_live_catalogue": 0, "retired_from_live_catalogue": 0,
           "withdrawn_from_live_catalogue": 0, "kept_in_live_catalogue": 0}


def _payload(*parts: str):
    return json.loads(FIX.joinpath(*parts).read_text())


def _counts(reply: dict) -> dict:
    return {k: v for k, v in reply.items() if k != "catalogue_hash"}


def _reparse(tmp_path: Path, mpns: dict[str, str] | None = None, drop: dict[str, tuple[str, ...]] | None = None) -> dict:
    """The KDE adapter's parse of the saved KDE2306XF-2050 and KDE500XF-1350-G3 pages (fetched 2026-11-07) with the register row
    on their source, as the candidates file `write_candidates` writes at 2026-11-08 10:15 UTC; `mpns` files a page under another
    MPN and `drop` takes fields out of a page's parse (both constructed)."""
    fixed = []
    for slug, mpn in (("kde2306xf-2050", "KDE2306XF-2050"), ("kde500xf-1350-g3", "KDE500XF-1350-G3")):
        path = ROOT / "tests_scrape" / "fixtures" / "kdedirect.com" / f"product_{slug}_excerpt.html"
        body = path.read_bytes()
        cap = RawCapture(url=f"https://www.kdedirect.com/products/{slug}", fetched_at=date(2026, 11, 7), content_type="text/html; charset=utf-8",
                         sha256=hashlib.sha256(body).hexdigest(), path=str(path))
        rec = KDE.parse_specs(cap, body, "motor", (mpns or {}).get(mpn, mpn), None)
        apply_rule(rec, check_access(f"https://www.kdedirect.com/products/{slug}"))
        for field in (drop or {}).get(mpn, ()):
            del rec.fields[field]
        fixed.append(rec)
    write_candidates(fixed, tmp_path / REPARSE, written_at=datetime(2026, 11, 8, 10, 15, tzinfo=UTC))
    return json.loads((tmp_path / REPARSE).read_text())


def _file_promote(tmp_path: Path, files: dict[str, Path]) -> Catalogue:
    """The file promote (`cli.py promote`) with `files` (name -> the file copied under it) added to the candidates directory,
    run into `tmp_path/sourced` as catalog_data/sourced is written (a later run reads the components an earlier run wrote there),
    and that directory loaded as the service loads it at startup."""
    candidates, sourced = tmp_path / "candidates", tmp_path / "sourced"
    candidates.mkdir(exist_ok=True)
    for name, f in files.items():
        shutil.copyfile(f, candidates / name)
    assert ingest_cli(["promote", "--candidates", str(candidates), "--out", str(sourced)]) == 0
    return Catalogue.load_dir(sourced)


def _components(cat: Catalogue) -> dict[str, dict]:
    return {cid: c.model_dump(mode="json") for cid, c in cat.components.items()}


def _file_promote_over(tmp_path: Path, files: dict[str, Path | dict]) -> Catalogue:
    """The file promote over `files` alone (name -> the file copied, or the dict written, under it), run into a copy of the
    sourced directory `_file_promote` wrote (the directory the service loaded), and that copy loaded: what the file promote
    writes over the documents the database received."""
    candidates, out = tmp_path / "over_candidates", tmp_path / "over_sourced"
    candidates.mkdir()
    shutil.copytree(tmp_path / "sourced", out)
    for name, f in files.items():
        (candidates / name).write_text(json.dumps(f) if isinstance(f, dict) else f.read_text())
    assert ingest_cli(["promote", "--candidates", str(candidates), "--out", str(out)]) == 0
    return Catalogue.load_dir(out)


def _dropped(path: Path, name: str) -> dict:
    """A candidates file's dict with the field `name` and its provenance taken out of every record (constructed: a parse that
    lost it); every other value as it was."""
    data = json.loads(path.read_text())
    return {**data, "components": [{**{k: v for k, v in r.items() if k != name}, "provenance": {k: v for k, v in r["provenance"].items() if k != name}}
                                   for r in data["components"]]}


def _renamed(path: Path, mpn: str) -> dict:
    """A candidates file's dict with every record filed under `mpn` and the id it gives (constructed: a naming fix)."""
    data = json.loads(path.read_text())
    return {**data, "components": [dict(r, mpn=mpn, id=CandidateRecord(r["category"], r["brand"], mpn, "").component_id()) for r in data["components"]]}


@pytest.fixture
def fresh(tmp_path):
    """A client on its own app and database, so the counts of one test never depend on another's uploads."""
    with TestClient(create_app(make_settings(tmp_path), catalogue=fixture_catalogue(), policy=Policy())) as c:
        yield c


def test_upload_and_promote_merge_documents_and_join_the_calculator(fresh):
    client = fresh
    page = client.post("/api/ingest/candidates", json=_payload("promote", "kde_6213xf_108_page.json")).json()
    assert (page["accepted"], page["held"], page["rejected"]) == (1, 0, 0)
    sheet = client.post("/api/ingest/candidates", json=_payload("promote", "kde_6213xf_108_KDE6213-108kV.json")).json()
    assert (sheet["accepted"], sheet["held"], sheet["rejected"]) == (0, 1, 0)  # no KV alone: kept for the merge, not dropped
    assert sheet["items"][0]["reason"] == "parse error: Motor: kv: Field required"
    seeds = client.post("/api/ingest/candidates", json=_payload("promote", "contractor_v9_seller_seeds.json")).json()
    assert (seeds["accepted"], seeds["held"], seeds["rejected"]) == (0, 0, 2) and seeds["items"][0]["reason"] == "no brand or MPN"

    first = client.post("/api/ingest/promote").json()  # the page and the sheet: one part, one new component
    assert _counts(first) == {**NOTHING, "planned": 2, "promoted": 1, "written": 1, "added_to_live_catalogue": 1}
    kde = client.get("/api/components/RF-MOT-934037FA").json()
    assert kde["sourced"] and kde["component"]["kv"] == 108 and len(kde["component"]["thrust_tables"]) == 16

    # the manufacturer motors first: XING 1303 promotes, the other three state no cell count; the KDE rows are not read again
    iflight = client.post("/api/ingest/candidates", json=_payload("calc_match", "iflight.json")).json()
    assert (iflight["accepted"], iflight["held"], iflight["rejected"]) == (1, 3, 0)
    second = client.post("/api/ingest/promote").json()
    assert _counts(second) == {**NOTHING, "planned": 4, "promoted": 1, "written": 1, "held": 3, "added_to_live_catalogue": 1}
    assert client.get("/api/components/RF-MOT-85667943").json()["component"]["rm_ohm"] is None

    # their eCalc entries later, held at upload (no cell count): the pass reads them with the motors of the brands they name
    # (four iFlight motors, the KDE6213XF-108's two documents); XING X1303 joins XING 1303, which alone is rewritten, and the
    # other 15 entries and the three iFlight motors stay held
    calc = client.post("/api/ingest/candidates", json=_payload("calc_match", "ecalc_motors.json")).json()
    assert (calc["accepted"], calc["held"], calc["rejected"]) == (0, 16, 0)
    last = client.post("/api/ingest/promote").json()
    assert _counts(last) == {**NOTHING, "planned": 22, "promoted": 2, "written": 1, "held": 18, "updated_in_live_catalogue": 1}
    xing = client.get("/api/components/RF-MOT-85667943").json()
    assert xing["component"]["rm_ohm"] == 0.386 and xing["component"]["provenance"]["rm_ohm"]["derivation"] == "read_calculator"
    assert client.get("/api/components/RF-MOT-31BAED9A").status_code == 404  # the calculator record never stands alone
    assert client.get("/health").json()["catalogue_hash"] == last["catalogue_hash"]
    held = {h["component_id"]: h for h in client.get("/api/ingest/held").json()}
    assert len(held) == 18 and held["RF-MOT-4DB63AE3"]["validation"]["held_reason"] == ["calculator record not promoted: no candidate: no EMAX motor held"]

    idle = client.post("/api/ingest/promote").json()  # nothing arrived
    assert _counts(idle) == NOTHING
    full = client.post("/api/ingest/promote?full=true").json()  # every live row: the narrow passes already decided the same
    assert _counts(full) == {**NOTHING, "planned": 22, "promoted": 2, "held": 18}


def test_a_corrected_read_replaces_the_misread_in_the_live_catalogue(fresh, tmp_path):
    """The committed KDE run's records hold "2,050" and "1,350" read as 2.05 and 1.35 and promote as they are (uploaded with the
    run's file name, which dates them); the saved pages parsed again, in a file that states when it was written, supersede them,
    and the live catalogue serves 2050 and 1350 with no conflict."""
    client = fresh
    kde = client.post(f"/api/ingest/candidates?file={RUN}", json=_payload("calc_match", "kde.json")).json()
    assert (kde["accepted"], kde["held"], kde["rejected"]) == (6, 0, 0)
    first = client.post("/api/ingest/promote").json()
    assert _counts(first) == {**NOTHING, "planned": 6, "promoted": 6, "written": 6, "added_to_live_catalogue": 6}
    assert client.get(f"/api/components/{KDE2306}").json()["component"]["kv"] == 2.05  # the misread, as the run filed it

    upload = client.post(f"/api/ingest/candidates?file={REPARSE}", json=_reparse(tmp_path)).json()
    assert (upload["accepted"], upload["held"], upload["rejected"]) == (2, 0, 0)
    second = client.post("/api/ingest/promote").json()  # the two reads with the run's six KDE motors; two rewritten, two retired
    assert _counts(second) == {**NOTHING, "planned": 8, "promoted": 6, "written": 2, "superseded": 2, "updated_in_live_catalogue": 2}
    kde2306 = client.get(f"/api/components/{KDE2306}").json()
    kde500 = client.get(f"/api/components/{KDE500}").json()
    assert kde2306["sourced"] and kde2306["component"]["kv"] == 2050 and kde2306["component"]["source_conflict"] is False
    assert kde500["sourced"] and kde500["component"]["kv"] == 1350 and kde500["component"]["max_power_w"] == 2485
    assert client.get("/health").json()["catalogue_hash"] == second["catalogue_hash"]

    # the run's file uploaded again without its name states no date: it loses to the dated re-parse although it arrives last
    late = client.post("/api/ingest/candidates", json=_payload("calc_match", "kde.json")).json()
    assert (late["accepted"], late["held"], late["rejected"]) == (6, 0, 0)
    # its six reads all lose, two to the re-parse and four to the run's own upload, dated by its name; nothing is rewritten
    third = client.post("/api/ingest/promote").json()
    assert _counts(third) == {**NOTHING, "planned": 12, "promoted": 6, "superseded": 6}
    assert client.get(f"/api/components/{KDE2306}").json()["component"]["kv"] == 2050


def test_an_upload_whose_written_at_is_no_time_is_refused(fresh, tmp_path):
    payload = {**_reparse(tmp_path), "written_at": "yesterday"}  # constructed
    reply = fresh.post("/api/ingest/candidates", json=payload)
    assert reply.status_code == 422 and "written_at is no ISO 8601 time" in reply.text
    assert fresh.get("/api/ingest/held").json() == [] and _counts(fresh.post("/api/ingest/promote").json()) == NOTHING  # nothing queued


def test_a_component_left_without_a_document_leaves_the_live_catalogue(fresh, tmp_path):
    """The run's KDE records promote; the KDE2306XF-2050 page is read again and filed under another MPN (constructed: the adapter's
    parse of the saved page named 'KDE2306XF', as a naming fix would file it). No document of RF-MOT-85C13B52 is left, so the
    pass retires it and the live catalogue drops it, and serves the part the newer read names."""
    client = fresh
    client.post(f"/api/ingest/candidates?file={RUN}", json=_payload("calc_match", "kde.json"))
    client.post("/api/ingest/promote")
    assert client.get(f"/api/components/{KDE2306}").status_code == 200
    renamed = CandidateRecord("motor", "KDE Direct", "KDE2306XF", "").component_id()
    client.post(f"/api/ingest/candidates?file={REPARSE}", json=_reparse(tmp_path, mpns={"KDE2306XF-2050": "KDE2306XF"}))
    reply = client.post("/api/ingest/promote").json()
    assert _counts(reply) == {**NOTHING, "planned": 8, "promoted": 6, "written": 2, "superseded": 2, "retired": 1, "status_set": 1,
                              "added_to_live_catalogue": 1, "updated_in_live_catalogue": 1, "retired_from_live_catalogue": 1}
    assert client.get(f"/api/components/{KDE2306}").status_code == 404
    assert client.get(f"/api/components/{renamed}").json()["sourced"] and client.get("/health").json()["catalogue_hash"] == reply["catalogue_hash"]


def test_a_part_whose_newest_read_is_held_leaves_the_live_catalogue(fresh, tmp_path):
    """The run's KDE records promote, KDE2306XF-2050 with the misread KV of 2.05. The saved pages parsed again by a parse that lost
    the KDE2306XF-2050's weight (constructed: the adapter's parse without `mass_g`) supersede the run's reads: that part is held,
    so the pass withdraws the component written from the superseded read and the live catalogue drops it, while KDE500XF-1350-G3
    takes the page's 1350."""
    client = fresh
    client.post(f"/api/ingest/candidates?file={RUN}", json=_payload("calc_match", "kde.json"))
    client.post("/api/ingest/promote")
    assert client.get(f"/api/components/{KDE2306}").json()["component"]["kv"] == 2.05
    upload = client.post(f"/api/ingest/candidates?file={REPARSE}", json=_reparse(tmp_path, drop={"KDE2306XF-2050": ("mass_g",)})).json()
    assert (upload["accepted"], upload["held"], upload["rejected"]) == (1, 1, 0)
    reply = client.post("/api/ingest/promote").json()
    assert _counts(reply) == {**NOTHING, "planned": 8, "promoted": 5, "written": 1, "held": 1, "superseded": 2, "withdrawn": 1,
                              "status_set": 1, "updated_in_live_catalogue": 1, "withdrawn_from_live_catalogue": 1}
    assert client.get(f"/api/components/{KDE2306}").status_code == 404
    assert client.get(f"/api/components/{KDE500}").json()["component"]["kv"] == 1350
    assert client.get("/health").json()["catalogue_hash"] == reply["catalogue_hash"]


def test_the_live_catalogue_holds_what_the_file_promote_writes_over_the_same_files(tmp_path):
    """Every saved candidates excerpt (`calc_match/` and `promote/`) uploaded in name order, the KDE run's excerpt without a file
    name (as the earlier upload route stored it, so its rows carry no `candidates_file`) and every other under its name, then one
    promote: the live catalogue, empty at startup, holds exactly the components the file promote writes over the same files,
    notes included (the eCalc entries joined to the KDE run's motors join no field in either)."""
    files = sorted([*(FIX / "calc_match").glob("*.json"), *(FIX / "promote").glob("*.json")], key=lambda f: f.name)
    with TestClient(create_app(make_settings(tmp_path), catalogue=Catalogue(), policy=Policy())) as client:
        for f in files:
            named = "" if f.name == "kde.json" else f"?file={f.name}"
            assert client.post(f"/api/ingest/candidates{named}", json=json.loads(f.read_text())).status_code == 201
        reply = client.post("/api/ingest/promote").json()
        live = _components(client.app.state.cat)
    # XING 1303, the KDE run's six motors, the KDE6213XF-108 (its newer page read and its sheet), T-Motor's U8II Pro KV100
    assert reply["promoted"] == reply["added_to_live_catalogue"] == len(live) == 9
    assert live == _components(_file_promote(tmp_path, {f.name: f for f in files}))


def test_a_withdrawn_part_leaves_the_live_catalogue_when_it_came_from_the_sourced_directory(tmp_path):
    """The service serves the sourced directory the file promote wrote from the committed KDE run's file (KDE2306XF-2050 with the
    misread KV of 2.05), and the database stores none of it. The run and the saved pages parsed again without the KDE2306XF-2050's
    weight (constructed, as above) are uploaded and promoted: the part is held while its run read is superseded, so the pass
    withdraws it and the live catalogue drops it, although no stored row of it changed. The live catalogue then holds exactly
    what the file promote writes over the same two files."""
    served = _file_promote(tmp_path, {RUN: FIX / "calc_match" / "kde.json"})
    assert served.get(KDE2306).kv == 2.05 and len(served.components) == 6
    reparse = _reparse(tmp_path, drop={"KDE2306XF-2050": ("mass_g",)})
    with TestClient(create_app(make_settings(tmp_path), catalogue=served, policy=Policy())) as client:
        client.post(f"/api/ingest/candidates?file={RUN}", json=_payload("calc_match", "kde.json"))
        client.post(f"/api/ingest/candidates?file={REPARSE}", json=reparse)
        reply = client.post("/api/ingest/promote").json()
        # one pass over the run's six reads and the two new ones: five parts written (the run's other four, KDE500XF-1350-G3 from
        # its new read); KDE2306XF-2050 held, withdrawn and dropped from the live catalogue, with no stored row to set held
        assert _counts(reply) == {**NOTHING, "planned": 8, "promoted": 5, "written": 5, "held": 1, "superseded": 2, "withdrawn": 1,
                                  "updated_in_live_catalogue": 5, "withdrawn_from_live_catalogue": 1}
        assert client.get(f"/api/components/{KDE2306}").status_code == 404
        assert client.get(f"/api/components/{KDE500}").json()["component"]["kv"] == 1350
        assert client.get("/health").json()["catalogue_hash"] == reply["catalogue_hash"]
        live = _components(client.app.state.cat)
    assert live == _components(_file_promote(tmp_path, {REPARSE: tmp_path / REPARSE}))


def test_a_part_left_without_a_document_leaves_the_live_catalogue_when_it_came_from_the_sourced_directory(tmp_path):
    """As above, with the KDE2306XF-2050 page read again and filed under another MPN (constructed, as above): no document of
    RF-MOT-85C13B52 is left, so the pass retires it and the live catalogue, which holds it from the sourced directory alone,
    drops it and serves the part the newer read names, as the file promote over the same two files writes."""
    served = _file_promote(tmp_path, {RUN: FIX / "calc_match" / "kde.json"})
    assert served.get(KDE2306).kv == 2.05
    renamed = CandidateRecord("motor", "KDE Direct", "KDE2306XF", "").component_id()
    reparse = _reparse(tmp_path, mpns={"KDE2306XF-2050": "KDE2306XF"})
    with TestClient(create_app(make_settings(tmp_path), catalogue=served, policy=Policy())) as client:
        client.post(f"/api/ingest/candidates?file={RUN}", json=_payload("calc_match", "kde.json"))
        client.post(f"/api/ingest/candidates?file={REPARSE}", json=reparse)
        reply = client.post("/api/ingest/promote").json()
        assert _counts(reply) == {**NOTHING, "planned": 8, "promoted": 6, "written": 6, "superseded": 2, "retired": 1,
                                  "added_to_live_catalogue": 1, "updated_in_live_catalogue": 5, "retired_from_live_catalogue": 1}
        assert client.get(f"/api/components/{KDE2306}").status_code == 404
        assert client.get(f"/api/components/{renamed}").json()["component"]["kv"] == 2050
        assert client.get("/health").json()["catalogue_hash"] == reply["catalogue_hash"]
        live = _components(client.app.state.cat)
    assert live == _components(_file_promote(tmp_path, {REPARSE: tmp_path / REPARSE}))


def _fetched_again(path: Path, on: str) -> dict:
    """A candidates file's dict with every record's capture fetched again on `on` and every read date (`retrieved_at` of each
    field and each thrust table) moved to that day (constructed: the same document fetched again unchanged, as KDE fetches its
    PDFs again); every value, source and derivation as it was."""
    data = json.loads(path.read_text())

    def redated(r: dict) -> dict:
        tables = [dict(t, provenance={**t["provenance"], "retrieved_at": on}) for t in r.get("thrust_tables") or []]
        return {**r, "capture": {**r["capture"], "fetched_at": on}, "provenance": {k: {**v, "retrieved_at": on} for k, v in r["provenance"].items()},
                **({"thrust_tables": tables} if tables else {})}

    return {**data, "components": [redated(r) for r in data["components"]]}


FETCHED_AGAIN = "kde_20261109T041129.json"  # the name of the KDE PDF run's file of 2026-11-09, for a constructed read of that day


@pytest.mark.parametrize("again", ["uploaded-twice", "fetched-again"])
def test_a_read_uploaded_twice_leaves_the_served_component_as_it_was(tmp_path, again):
    """The service serves the sourced directory the file promote wrote over the KDE6213XF-108's page and sheet, and the database
    stores none of it. The sheet is uploaded twice, with a promote after each: by its file name both times, or the second time
    fetched again unchanged on 2026-11-09 (constructed: the capture and the read dates moved, in a file named as the KDE PDF run
    of that day names its own). Alone the sheet is held (it states no KV); the second upload supersedes the first and states it
    again value for value, from the same source by the same derivation, so nothing is stale and nothing is withdrawn. The live
    catalogue keeps the part with KV 108 and its 16 thrust tables, as the file promote over the same two files keeps it in the
    directory."""
    served = _file_promote(tmp_path, {PAGE_OLD.name: PAGE_OLD, SHEET.name: SHEET})
    assert sorted(served.components) == [KDE6213]
    # the second upload's name, and the name the file promote files it under beside the first (a directory holds one file per name)
    if again == "uploaded-twice":
        name, filed, payload = SHEET.name, "kde_6213xf_108_KDE6213-108kV_again.json", json.loads(SHEET.read_text())  # constructed name
    else:
        name, filed, payload = FETCHED_AGAIN, FETCHED_AGAIN, _fetched_again(SHEET, "2026-11-09")
    replies = []
    with TestClient(create_app(make_settings(tmp_path), catalogue=served, policy=Policy())) as client:
        for upload, data in ((SHEET.name, json.loads(SHEET.read_text())), (name, payload)):
            assert client.post(f"/api/ingest/candidates?file={upload}", json=data).json()["held"] == 1
            replies.append(_counts(client.post("/api/ingest/promote").json()))
        assert replies == [{**NOTHING, "planned": 1, "held": 1}, {**NOTHING, "planned": 2, "held": 1, "superseded": 1}]
        kde = client.get(f"/api/components/{KDE6213}").json()
        assert kde["sourced"] and kde["component"]["kv"] == 108 and len(kde["component"]["thrust_tables"]) == 16
        assert kde["component"] == _components(served)[KDE6213]
        live = _components(client.app.state.cat)
    assert live == _components(_file_promote_over(tmp_path, {SHEET.name: SHEET, filed: payload}))


def test_a_served_component_built_from_a_document_the_database_never_received_is_kept(tmp_path):
    """The service serves the KDE6213XF-108 from the sourced directory the file promote wrote over its page read of 2026-10-10
    and its sheet (16 thrust tables); the database receives the two real reads of the page alone, unedited: the one of
    2026-10-10 by its name and the one of 2026-11-07 as the KDE run's file. The pass writes the part from the newer read, which
    states the older read's 14 values again, with no thrust table. The served component carries no stale value and states 16
    tables no row states, so the live catalogue keeps it as served, as the file promote over the page, the newer page and the
    sheet keeps 16 tables."""
    served = _file_promote(tmp_path, {PAGE_OLD.name: PAGE_OLD, SHEET.name: SHEET})
    assert len(served.get(KDE6213).thrust_tables) == 16
    with TestClient(create_app(make_settings(tmp_path), catalogue=served, policy=Policy())) as client:
        client.post(f"/api/ingest/candidates?file={PAGE_OLD.name}", json=json.loads(PAGE_OLD.read_text()))
        client.post(f"/api/ingest/candidates?file={RUN}", json=json.loads(PAGE_NEW.read_text()))
        reply = client.post("/api/ingest/promote").json()
        assert _counts(reply) == {**NOTHING, "planned": 2, "promoted": 1, "written": 1, "superseded": 1, "kept_in_live_catalogue": 1}
        kde = client.get(f"/api/components/{KDE6213}").json()
        assert kde["sourced"] and kde["component"]["kv"] == 108 and len(kde["component"]["thrust_tables"]) == 16
        assert kde["component"] == _components(served)[KDE6213] and client.get("/health").json()["catalogue_hash"] == reply["catalogue_hash"]
    every = _file_promote_over(tmp_path, {PAGE_OLD.name: PAGE_OLD, RUN: PAGE_NEW, SHEET.name: SHEET})
    assert len(every.get(KDE6213).thrust_tables) == 16 and every.get(KDE6213).kv == 108


def test_a_kept_component_is_replaced_by_the_pass_that_shows_it_stale(tmp_path):
    """The service serves the sourced directory the file promote wrote over the committed KDE run's file (KDE2306XF-2050 and
    KDE500XF-1350-G3 with the misread KV of 2.05 and 1.35). The saved pages parsed again arrive alone: the database holds no
    read of the run's, so nothing it holds ranks the served reads, and the live catalogue keeps both as served. The run's file
    arrives next: its two reads are superseded by the re-parse and state the misread values, which are stale, so the live
    catalogue takes the stored 2050 and 1350 although this pass rewrites neither part, and then holds what the file promote
    writes over the same two files."""
    served = _file_promote(tmp_path, {RUN: FIX / "calc_match" / "kde.json"})
    reparse = _reparse(tmp_path)
    with TestClient(create_app(make_settings(tmp_path), catalogue=served, policy=Policy())) as client:
        client.post(f"/api/ingest/candidates?file={REPARSE}", json=reparse)
        first = _counts(client.post("/api/ingest/promote").json())
        assert first == {**NOTHING, "planned": 2, "promoted": 2, "written": 2, "kept_in_live_catalogue": 2}
        assert client.get(f"/api/components/{KDE2306}").json()["component"]["kv"] == 2.05
        client.post(f"/api/ingest/candidates?file={RUN}", json=_payload("calc_match", "kde.json"))
        second = _counts(client.post("/api/ingest/promote").json())
        # the run's other four motors are written and replace their served records; the two corrected parts are not rewritten
        assert second == {**NOTHING, "planned": 8, "promoted": 6, "written": 4, "superseded": 2, "updated_in_live_catalogue": 6}
        assert client.get(f"/api/components/{KDE2306}").json()["component"]["kv"] == 2050
        assert client.get(f"/api/components/{KDE500}").json()["component"]["kv"] == 1350
        live = _components(client.app.state.cat)
    assert live == _components(_file_promote(tmp_path, {REPARSE: tmp_path / REPARSE}))


def test_a_served_component_that_holds_a_stale_value_is_replaced_though_it_holds_more(tmp_path):
    """As above, with the page read again from its capture of 2026-11-07 by a parse that lost the winding resistance
    (constructed): the part still promotes, and the older read's `rm_ohm` is stale. The served component carries it, so the
    component the pass wrote replaces it although the served one also states the sheet's tables, as the file promote over the
    same two files writes into the directory the service loaded."""
    served = _file_promote(tmp_path, {PAGE_OLD.name: PAGE_OLD, SHEET.name: SHEET})
    newer = _dropped(PAGE_NEW, "rm_ohm")
    with TestClient(create_app(make_settings(tmp_path), catalogue=served, policy=Policy())) as client:
        client.post(f"/api/ingest/candidates?file={PAGE_OLD.name}", json=json.loads(PAGE_OLD.read_text()))
        client.post(f"/api/ingest/candidates?file={RUN}", json=newer)
        reply = client.post("/api/ingest/promote").json()
        assert _counts(reply) == {**NOTHING, "planned": 2, "promoted": 1, "written": 1, "superseded": 1, "updated_in_live_catalogue": 1}
        kde = client.get(f"/api/components/{KDE6213}").json()["component"]
        assert kde["kv"] == 108 and kde["rm_ohm"] is None and kde["thrust_tables"] == []
        live = _components(client.app.state.cat)
    assert live == _components(_file_promote_over(tmp_path, {PAGE_OLD.name: PAGE_OLD, RUN: newer}))


@pytest.mark.parametrize(("edit", "page_read"), [
    pytest.param("lost", PAGE_NEW, id="withdrawn-newer-page"),
    pytest.param("lost", PAGE_OLD, id="withdrawn-older-page"),
    pytest.param("renamed", PAGE_NEW, id="retired-newer-page"),
    pytest.param("renamed", PAGE_OLD, id="retired-older-page"),
])
def test_a_served_component_that_holds_a_stale_value_leaves_the_live_catalogue(tmp_path, edit, page_read):
    """The service serves the KDE6213XF-108 from the sourced directory the file promote wrote over its sheet and one read of its
    page (of 2026-11-07 or of 2026-10-10); the database stores none of it. The database then receives the page read of 2026-10-10
    and the page read again from its capture of 2026-11-07 by a parse that lost the weight (`lost`: the part is held and
    withdrawn, and the weight alone is stale) or that files the page under another MPN (`renamed`: no document of the part is
    left, so it is retired and every value of the older read is stale; both constructed). The served component holds those values
    from the same source by the same derivation, whichever day its page was read, and leaves; the live catalogue holds what the
    file promote writes over the same two files into the directory the service loaded."""
    served = _file_promote(tmp_path, {(RUN if page_read == PAGE_NEW else page_read.name): page_read, SHEET.name: SHEET})
    newer = _dropped(PAGE_NEW, "mass_g") if edit == "lost" else _renamed(PAGE_NEW, "KDE6213XF")
    with TestClient(create_app(make_settings(tmp_path), catalogue=served, policy=Policy())) as client:
        client.post(f"/api/ingest/candidates?file={PAGE_OLD.name}", json=json.loads(PAGE_OLD.read_text()))
        client.post(f"/api/ingest/candidates?file={RUN}", json=newer)
        reply = _counts(client.post("/api/ingest/promote").json())
        if edit == "lost":
            assert reply == {**NOTHING, "planned": 2, "held": 1, "superseded": 1, "withdrawn": 1, "withdrawn_from_live_catalogue": 1}
        else:
            assert reply == {**NOTHING, "planned": 2, "promoted": 1, "written": 1, "superseded": 1, "retired": 1,
                             "added_to_live_catalogue": 1, "retired_from_live_catalogue": 1}
            assert client.get(f"/api/components/{newer['components'][0]['id']}").json()["component"]["kv"] == 108
        assert client.get(f"/api/components/{KDE6213}").status_code == 404
        live = _components(client.app.state.cat)
    assert live == _components(_file_promote_over(tmp_path, {PAGE_OLD.name: PAGE_OLD, RUN: newer}))


@pytest.mark.parametrize(("built_from", "kept"), [pytest.param("run", False, id="misread-leaves"),
                                                  pytest.param("page", True, id="corrected-stays")])
def test_a_withdrawn_part_stays_served_when_its_served_component_holds_no_stale_value(tmp_path, built_from, kept):
    """The service serves the sourced directory the file promote wrote over the committed KDE run's file (KDE2306XF-2050 with the
    misread KV of 2.05), or over the saved KDE2306XF-2050 and KDE500XF-1350-G3 pages read whole (KV 2050 and 1350); the database
    stores none of it. It receives the run's file and the saved pages parsed again by a parse that lost the KDE2306XF-2050's KV
    (constructed): that part is held and withdrawn, and the misread KV alone is stale, since the parse states the run read's
    other values again. A served component built from the run holds it and leaves; one built from the page read whole holds
    none and stays as served. KDE500XF-1350-G3 is rewritten from its new read either way (a served misread holds the stale 1.35;
    a served page read is built from a row the pass read), and the live catalogue holds what the file promote writes over the
    same two files into the directory the service loaded."""
    if built_from == "run":
        served = _file_promote(tmp_path, {RUN: FIX / "calc_match" / "kde.json"})
    else:
        _reparse(tmp_path)
        served = _file_promote(tmp_path, {REPARSE: tmp_path / REPARSE})
    assert served.get(KDE2306).kv == (2.05 if built_from == "run" else 2050)
    lost = _reparse(tmp_path, drop={"KDE2306XF-2050": ("kv",)})
    with TestClient(create_app(make_settings(tmp_path), catalogue=served, policy=Policy())) as client:
        client.post(f"/api/ingest/candidates?file={RUN}", json=_payload("calc_match", "kde.json"))
        upload = client.post(f"/api/ingest/candidates?file={REPARSE}", json=lost).json()
        assert (upload["accepted"], upload["held"]) == (1, 1) and upload["items"][0]["reason"] == "parse error: Motor: kv: Field required"
        reply = _counts(client.post("/api/ingest/promote").json())
        base = {**NOTHING, "planned": 8, "promoted": 5, "written": 5, "held": 1, "superseded": 2, "withdrawn": 1}
        if kept:  # the run's other four motors are new to the live catalogue; KDE500XF-1350-G3 is rewritten from its new read
            assert reply == {**base, "added_to_live_catalogue": 4, "updated_in_live_catalogue": 1, "kept_in_live_catalogue": 1}
            assert client.get(f"/api/components/{KDE2306}").json()["component"] == _components(served)[KDE2306]
        else:
            assert reply == {**base, "updated_in_live_catalogue": 5, "withdrawn_from_live_catalogue": 1}
            assert client.get(f"/api/components/{KDE2306}").status_code == 404
        assert client.get(f"/api/components/{KDE500}").json()["component"]["kv"] == 1350
        live = _components(client.app.state.cat)
    assert live == _components(_file_promote_over(tmp_path, {RUN: FIX / "calc_match" / "kde.json", REPARSE: lost}))
