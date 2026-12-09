"""API-018, API-019: the design library over HTTP. A seeded profile carries what the engine answers to it and who checked it, with
its design's description, for as long as its request is the one that was checked; the designs are listed with their descriptions,
each with its record and its card; a change on disk shows without a restart; `current` says whether a figure was computed on the
catalogue and the policy the service serves. The library here is built on the fixture catalogue in a temporary directory
(tests/fixtures/design_library.py)."""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
from design_library import DESCRIPTIONS, ON, VERIFIER, write_library

from rotorforge_api import create_app
from rotorforge_engine import Policy
from rotorforge_engine.designs import DesignLibrary
from rotorforge_engine.schema.designs import DesignOrigin

from .conftest import fixture_catalogue, make_settings

PROFILES = ROOT / "tests" / "fixtures" / "profiles"
BUILT, REFUSED, PLAIN = "Trainer asking 90 %", "Fibre asking 90 %", "5-inch trainer, cheapest"


@pytest.fixture(scope="module")
def library_dir(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("designs")
    write_library(root, fixture_catalogue(), Policy(), PROFILES)
    return root


@pytest.fixture(scope="module")
def client(tmp_path_factory, library_dir):
    settings = make_settings(tmp_path_factory.mktemp("api-designs"), profiles_dir=str(PROFILES), designs_dir=str(library_dir))
    with TestClient(create_app(settings, catalogue=fixture_catalogue(), policy=Policy())) as c:
        yield c


def test_a_seeded_profile_carries_the_engines_answer_and_who_checked_it(client):
    rows = {p["name"]: p for p in client.get("/api/profiles").json()}
    assert len(rows) == 8  # the six plain reference requests and the two that ask 90 %
    built = rows[BUILT]["verification"]
    assert (built["outcome"], built["design"], built["origin"], built["confidence_asked"]) == ("build", "v1-trainer-asking-90", "reference", 0.9)
    assert built["confidence"] >= 0.9 and built["aircraft"].startswith("quad, 3 in, ") and built["aircraft"].endswith(" kg")
    assert (built["verified_by"], built["verified_kind"], built["verified_on"], built["current"]) == (VERIFIER, "model", ON.isoformat(), True)
    assert built["description"] == DESCRIPTIONS["v1-trainer-asking-90"]  # the description of the design the answer names
    refused = rows[REFUSED]["verification"]
    assert (refused["outcome"], refused["constraint"], refused["design"], refused["confidence"], refused["description"]) == ("refusal", "confidence", None, None, None)
    assert refused["asked"] == "confidence of at least 90 %" and "% is the highest confidence" in refused["possible"] and refused["reason"]
    assert rows[PLAIN]["verification"] is None  # a profile the library has no answer to carries none: never a guess
    assert "catalogue_hash" not in built and "requirement_hash" not in built  # the page reads `current`, not the hashes
    assert client.get(f"/api/profiles/{BUILT}").json()["verification"] == built


def test_a_profile_whose_request_changed_since_the_check_is_not_verified(client):
    asked = client.get(f"/api/profiles/{BUILT}").json()["requirement"]
    try:
        # a shared profile saved again with another request: the answer on record is to the old one
        assert client.post("/api/profiles", json={"name": BUILT, "requirement": {**asked, "wind": "strong"}}).status_code == 201
        assert client.get(f"/api/profiles/{BUILT}").json()["verification"] is None
    finally:
        assert client.post("/api/profiles", json={"name": BUILT, "requirement": asked}).status_code == 201
    assert client.get(f"/api/profiles/{BUILT}").json()["verification"]["outcome"] == "build"
    # a user's own profile of the same name and request is theirs, not the verified one
    mine = client.post("/api/profiles", json={"name": BUILT, "requirement": asked}, headers={"X-User": "hamy"})
    assert mine.status_code == 201 and mine.json()["verification"] is None
    assert client.delete(f"/api/profiles/{BUILT}", headers={"X-User": "hamy"}).status_code == 200


def test_the_designs_are_listed_with_their_figures_their_confidence_and_their_verifier(client):
    body = client.get("/api/designs").json()
    assert body["counts"] == {"reference": 1, "type": 0, "generated": 0} and [d["id"] for d in body["designs"]] == ["v1-trainer-asking-90"]
    d = body["designs"][0]
    assert (d["name"], d["origin"], d["confidence_asked"], d["verifications"], d["current"]) == (BUILT, "reference", 0.9, 1, True)
    assert d["verified"] == {"by": VERIFIER, "kind": "model", "on": ON.isoformat()} and d["confidence"] >= 0.9
    assert d["line"] == f"quad, 3 in, {d['aircraft']['cells']}S, {d['aircraft']['auw_g'] / 1000:.2f} kg" and d["aircraft"]["rotors"] == 4
    assert d["description"] == DESCRIPTIONS["v1-trainer-asking-90"]
    assert client.get("/api/designs", params={"origin": "generated"}).json()["designs"] == []
    assert client.get("/api/designs", params={"origin": "reference"}).json()["designs"] == body["designs"]
    assert client.get("/api/designs", params={"origin": "everything"}).status_code == 422


def test_a_design_gives_its_record_and_its_card(client):
    r = client.get("/api/designs/v1-trainer-asking-90")
    assert r.status_code == 200
    record = r.json()
    assert record["requirement"]["margin_overrides"] == {"confidence_refuse_below": 0.9} and record["current"] is True
    assert record["verifications"][0]["by"] == VERIFIER and record["parts"] and record["computed"]["run_id"]
    assert record["description"] == DESCRIPTIONS["v1-trainer-asking-90"]
    # the engine gives the same aircraft again for the record's request: the record is what a build returns
    again = client.post("/api/build", json=record["requirement"]).json()
    assert again["ok"] and again["run"]["run_id"] == record["computed"]["run_id"] and again["confidence"]["score"] == pytest.approx(record["confidence"]["score"], abs=1e-4)
    for theme in ("auto", "light", "dark"):
        card = client.get("/api/designs/v1-trainer-asking-90/card.svg", params={"theme": theme})
        assert card.status_code == 200 and card.headers["content-type"].startswith("image/svg+xml")
        words = " ".join("".join(t.itertext()) for t in ET.fromstring(card.text).iter("{http://www.w3.org/2000/svg}text"))
        assert BUILT in words and f"Verified by {VERIFIER}" in words
    assert client.get("/api/designs/v1-trainer-asking-90/card.svg", params={"theme": "neon"}).status_code == 422
    assert client.get("/api/designs/no-such-design").status_code == 404 and client.get("/api/designs/no-such-design/card.svg").status_code == 404


def test_the_build_page_takes_a_design_to_load(client):
    page = client.get("/build", params={"mode": "profiles", "design": "v1-trainer-asking-90"})
    assert page.status_code == 200 and ("v1-trainer-asking-90" in page.text or "front end is not built" in page.text)
    assert client.get("/designs").status_code == 200


def test_a_change_of_the_library_on_disk_shows_without_a_restart_and_another_catalogue_is_not_current(tmp_path, library_dir):
    import shutil

    root = tmp_path / "designs"
    shutil.copytree(library_dir, root)
    settings = make_settings(tmp_path, profiles_dir=str(PROFILES), designs_dir=str(root))
    cat = fixture_catalogue()
    with TestClient(create_app(settings, catalogue=cat, policy=Policy())) as c:
        assert [d["id"] for d in c.get("/api/designs").json()["designs"]] == ["v1-trainer-asking-90"]
        library = DesignLibrary.load(root)
        record = library.designs["v1-trainer-asking-90"]
        # a second record written beside the first, computed on another catalogue: listed at once, and not current
        other = record.model_copy(update={"id": "g-00000000-another", "origin": DesignOrigin.GENERATED, "name": "Another", "purpose": "Another aircraft.",
                                          "lineage": {"proposed_by": "a-model", "parents": [BUILT, REFUSED]}, "computed": {**record.computed, "catalogue_hash": "0" * 16}})
        library.save(other)
        listed = {d["id"]: d for d in c.get("/api/designs").json()["designs"]}
        assert set(listed) == {"v1-trainer-asking-90", "g-00000000-another"}
        assert (listed["g-00000000-another"]["current"], listed["g-00000000-another"]["proposed_by"], listed["g-00000000-another"]["parents"]) == (False, "a-model", [BUILT, REFUSED])
        assert listed["v1-trainer-asking-90"]["current"] is True
        library.remove("g-00000000-another")
        assert [d["id"] for d in c.get("/api/designs").json()["designs"]] == ["v1-trainer-asking-90"]
        # a verification of another policy: still the engine's answer of that day, marked as not current
        rows = [p.model_copy(update={"policy_hash": "f" * 16}) for p in library.profiles]
        library.save_profiles(rows)
        assert {p["name"]: p["verification"]["current"] for p in c.get("/api/profiles").json() if p["verification"]} == {BUILT: False, REFUSED: False}


def test_a_service_without_a_library_serves_none(tmp_path):
    settings = make_settings(tmp_path, profiles_dir=str(PROFILES), designs_dir=str(tmp_path / "no-library"))
    with TestClient(create_app(settings, catalogue=fixture_catalogue(), policy=Policy())) as c:
        assert c.get("/api/designs").json() == {"designs": [], "counts": {"reference": 0, "type": 0, "generated": 0}}
        assert all(p["verification"] is None for p in c.get("/api/profiles").json())
