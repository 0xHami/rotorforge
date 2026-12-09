"""The 27 seeded profiles on the sourced catalogue, the one the service serves, and the design library that records their answers.

Each profile (catalog_data/profiles/: the six reference aircraft and the 21 foundational types of
Rotorforge_Reference_Drone_Types.pdf) asks a confidence of 0.90. A profile that builds returns its parts and its workshop list at
that confidence or more and is a record of the library; a profile the catalogue cannot build yet is refused with its constraint and
its numbers, never built on figures the catalogue does not hold. The library (catalog_data/designs/) is what the engine says today:
its profile table and its records are compared with the builds made here, and every generated design's record is read, with a
sample built again. `python scripts/designs.py check` prints the same table and the same differences.

The expectations below are a ratchet: a profile that starts to build moves from REFUSED to BUILT here, and none moves back."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import designs as dz

from rotorforge_engine import RequirementSet
from rotorforge_engine.designs import RUNS_DIR, DesignLibrary, requirement_hash

# the types that build on the sourced catalogue at the confidence their profile asks
BUILT = (4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 17, 18, 19, 20, 21)
# the types refused today, each with the constraint the refusal names. The racer asks the thrust the book defines it by, 12 times
# its weight: without it the type "built" as a mild 3S quad at 5.3, which is no racer
REFUSED = {1: "catalogue", 2: "catalogue", 3: "thrust_to_weight", 13: "confidence", 15: "payload"}
# the six reference aircraft: the 5 and 7 inch trainers and the two fibre aircraft build; no 3 in propeller carries a thrust figure
# (CAT-064) and the catalogue holds no onboard computer, cameras or optical-flow sensor (GAT-015)
REFERENCE_BUILT = (2, 3, 4, 5)
REFERENCE_REFUSED = {1: "catalogue", 6: "catalogue"}
# a right-sized aircraft: the top of the type's take-off mass range in the book, kg; a build may weigh a quarter more, no further
HEAVIEST_KG = {4: 0.8, 5: 2.5, 6: 3.5, 7: 35.0, 8: 9.0, 9: 25.0, 10: 9.0, 11: 2.5, 12: 3.0, 14: 25.0, 16: 9.0, 17: 8.0, 18: 30.0, 19: 8.0, 20: 8.0, 21: 0.8}
OUTPUTS = {"parts list", "firmware", "wiring", "guide", "placement", "visual", "printed parts", "explanation"}
WORKERS, MIN_FREE_GB = 3, 3.0  # as the tool's defaults: a build at a time while the machine is short of memory


def _stamped(tasks: list[dict]) -> list[dict]:
    return [{**t, "by": "the test", "kind": "model", "on": "2026-01-01", "root": str(ROOT)} for t in tasks]


@pytest.fixture(scope="module")
def results() -> dict[str, dict]:
    """Every seeded profile built today, by its file's stem."""
    return {r["id"]: r for r in dz.build_all(_stamped(dz.profile_tasks()), WORKERS, MIN_FREE_GB)}


@pytest.fixture(scope="module")
def library() -> DesignLibrary:
    return DesignLibrary.load(ROOT / "catalog_data" / "designs")


def _of(results: dict[str, dict], prefix: str) -> dict:
    return next(r for stem, r in results.items() if stem.startswith(prefix))


def test_the_seeded_profiles_are_the_six_reference_aircraft_and_the_twenty_one_types_each_asking_ninety_percent():
    tasks = dz.profile_tasks()
    types = [t for t in tasks if t["origin"] == "type"]
    reference = [t for t in tasks if t["origin"] == "reference"]
    assert len(tasks) == 27 and len(reference) == 6 and [t["name"][:8] for t in types] == [f"Type {n:02d}:" for n in range(1, 22)]
    assert len({t["name"] for t in tasks}) == 27 and len({requirement_hash(t["requirement"]) for t in tasks}) == 27  # 27 names, 27 different requests
    assert set(BUILT) | set(REFUSED) == set(range(1, 22)) and not set(BUILT) & set(REFUSED)
    assert set(REFERENCE_BUILT) | set(REFERENCE_REFUSED) == set(range(1, 7))
    for t in tasks:
        req = RequirementSet(**t["requirement"])  # every profile is a valid request with nothing missing
        assert req.missing_fields() == [], t["name"]
        assert t["requirement"]["margin_overrides"] == {"confidence_refuse_below": 0.9}, t["name"]
    assert dz.asked_by_the_profiles(tasks) == 0.9  # the one confidence a generated request asks too
    racer = next(t for t in types if t["name"].startswith("Type 03"))["requirement"]
    assert racer["thrust_to_weight"] == 12 and racer["prop_size_in"] == 5  # the book: 'It produces 12 to 16 times its own weight in thrust'


@pytest.mark.parametrize("n", BUILT)
def test_the_type_builds_its_parts_and_its_workshop_at_ninety_percent(results, n):
    r = _of(results, f"t{n:02d}-")
    assert r["kind"] == "build", dz.outcome_line(r)  # a build the library keeps: no failed proof, every check met, the mass adding up
    record = r["record"]
    assert r["confidence"] >= 0.9 and record["confidence_asked"] == 0.9, dz.outcome_line(r)
    roles = {p["role"] for p in record["parts"]}
    assert {"motor", "propeller", "battery"} <= roles and ({"esc", "flight_controller"} <= roles or "stack" in roles), sorted(roles)
    assert record["aircraft"]["auw_g"] / 1000.0 <= 1.25 * HEAVIEST_KG[n], f"{dz.outcome_line(r)}: heavier than the type"
    w = record["workshop"]  # the workshop list: every line carries its rule and spec; a tool the catalogue does not hold is unpriced, never left out
    assert w["lines"] >= 30 and w["must"] >= 20 and 0 <= w["priced"] <= w["lines"]
    # every output the service gives of the build is made: the parts list, firmware, wiring, guide, placement, visual, printed parts, explanation
    assert set(record["outputs"]) == OUTPUTS and set(record["outputs"].values()) == {"ok"}, {k: v for k, v in record["outputs"].items() if v != "ok"}
    assert "fail" not in record["proofs"] and record["proofs"]["to_check"]  # what the catalogue cannot prove is listed for the builder, never passed in silence


@pytest.mark.parametrize("n", sorted(REFUSED))
def test_a_type_the_catalogue_cannot_build_is_refused_with_its_numbers(results, n):
    r = _of(results, f"t{n:02d}-")
    assert r["kind"] == "refusal", f"{dz.outcome_line(r)}: it builds now, so move type {n} to BUILT"
    assert r["constraint"] == REFUSED[n] and r["asked"] and r["possible"] and r["what_to_relax"], dz.outcome_line(r)
    if n == 3:  # the racer is refused with the highest thrust-to-weight the catalogue reaches on a 5 in propeller, under the 12 it asks
        assert r["asked"].startswith("thrust-to-weight 12 on published thrust") and 5.0 < float(r["possible"].split(" ", 1)[0]) < 12.0, dz.outcome_line(r)


@pytest.mark.parametrize("n", REFERENCE_BUILT)
def test_the_reference_aircraft_builds_at_ninety_percent(results, n):
    r = _of(results, f"{n:02d}-")
    assert r["kind"] == "build" and r["confidence"] >= 0.9, dz.outcome_line(r)
    assert set(r["record"]["outputs"].values()) == {"ok"} and r["record"]["workshop"]["lines"] >= 30


@pytest.mark.parametrize("n", sorted(REFERENCE_REFUSED))
def test_a_reference_aircraft_the_catalogue_cannot_build_is_refused_with_what_it_lacks(results, n):
    r = _of(results, f"{n:02d}-")
    assert r["kind"] == "refusal", f"{dz.outcome_line(r)}: it builds now, so move reference {n} to REFERENCE_BUILT"
    assert r["constraint"] == REFERENCE_REFUSED[n] and r["reason"] and r["what_to_relax"], dz.outcome_line(r)
    assert ("no thrust figure in the catalogue for this propeller" if n == 1 else "no onboard computer") in r["reason"]


def test_the_library_is_what_the_engine_says_today(results, library):
    found = dz.differences(library, list(results.values()))
    assert found == [], "run `python scripts/designs.py verify --verified-by NAME --kind KIND` and commit the library:\n" + "\n".join(found)
    rows = library.profile_by_name()
    assert len(rows) == 27 and sum(1 for p in rows.values() if p.outcome == "build") == len(BUILT) + len(REFERENCE_BUILT)
    for p in rows.values():  # every answer names who checked it and when
        assert p.verified_by and p.verified_on and p.confidence_asked == 0.9, p.name
    assert {d.id for d in library.designs.values() if d.origin.value != "generated"} == {p.design for p in rows.values() if p.outcome == "build"}


def test_the_comparison_names_each_difference(results, library):
    """`differences` is not vacuous: a moved confidence, another aircraft, a refusal's other number and a missing record each give a line."""
    built = _of(results, "t04-")
    moved = {**built, "verification": {**built["verification"], "confidence": built["verification"]["confidence"] - 0.01, "aircraft": "quad, 9 in, 6S, 9.99 kg"},
             "record": {**built["record"], "computed": {**built["record"]["computed"], "run_id": "000000000000"}}}
    refused = _of(results, "t15-")
    other = {**refused, "verification": {**refused["verification"], "possible": "another number"}}
    found = dz.differences(library, [moved, other])
    name = built["name"]
    assert any(line.startswith(f"{name}: confidence is ") for line in found) and any(line.startswith(f"{name}: aircraft is 'quad, 9 in, 6S, 9.99 kg' today") for line in found)
    assert any(line.startswith(f"{name}: run 000000000000 today") for line in found) and any("possible is 'another number' today" in line for line in found)
    assert sum(1 for line in found if line.endswith("in the library and no longer a profile")) == 25  # the profiles the comparison was not given
    empty = DesignLibrary(ROOT / "nowhere")
    assert dz.differences(empty, [built]) == [f"{name}: the engine answers it today and the library has no row for it"]


# ----------------------------------------------------------------------------- the generated designs
def test_every_generated_design_is_a_record_of_its_run(library):
    generated = library.of_origin("generated")
    runs = {f.stem: json.loads(f.read_text()) for f in sorted((ROOT / "catalog_data" / "designs" / RUNS_DIR).glob("*.json"))}
    assert generated and runs, "the library holds generated designs and the reports of the runs that made them"
    profile_names = {p.name for p in library.profiles}
    names = [d.name for d in library.designs.values()]
    assert len(set(names)) == len(names)  # no two designs share a name
    assert len({d.requirement_hash for d in library.designs.values()}) == len(library.designs)  # nor a request
    for d in generated:
        assert d.id.startswith(f"g-{d.requirement_hash[:8]}-") and d.requirement_hash == requirement_hash(d.requirement), d.id
        assert d.confidence["score"] >= d.confidence_asked == 0.9 and d.requirement["margin_overrides"] == {"confidence_refuse_below": 0.9}, d.id
        assert set(d.outputs) == OUTPUTS and set(d.outputs.values()) == {"ok"} and d.workshop["lines"] >= 30 and "fail" not in d.proofs, d.id
        assert d.purpose and d.verified().by and d.verified().confidence == pytest.approx(d.confidence["score"], abs=1e-4), d.id
        lineage = d.lineage or {}
        assert lineage.get("proposed_by") and len(lineage.get("parents") or []) == 2 and lineage.get("run") in runs, d.id
        assert d.name not in profile_names
        row = next(p for p in runs[lineage["run"]]["proposals"] if p["slot"] == lineage["slot"])  # its run's report lists it, with the same answer
        assert (row["outcome"], row["design"], row["name"]) == ("build", d.id, d.name) and row["confidence"] == pytest.approx(d.confidence["score"], abs=1e-4)
        assert row["parents"] == lineage["parents"] and row["scale"] == lineage["scale"]
    for run_id, report in runs.items():
        kept = [p for p in report["proposals"] if p["outcome"] == "build"]
        assert report["complete"] is True and report["summary"]["kept"] == len(kept) == sum(1 for d in generated if (d.lineage or {}).get("run") == run_id), run_id
        assert report["summary"]["proposed"] == len(report["proposals"]) == report["count"], run_id  # every draw has its outcome on record
        assert [p["slot"] for p in report["proposals"]] == list(range(report["count"]))
        for p in report["proposals"]:  # a refusal keeps its numbers, anything else its reason
            assert p["outcome"] in ("build", "refusal", "invalid", "known", "missing", "short", "crash"), p
            assert (p["constraint"] and p["asked"] and p["possible"]) if p["outcome"] == "refusal" else (p["outcome"] == "build" or p["reason"]), p


def test_every_reference_and_type_design_says_what_the_drone_is_and_what_it_is_for(library):
    """DAT-032: each reference and type record carries the description a person wrote (DECISIONS.md section 5): 500 to 1000 words in
    paragraphs separated by one blank line, plain text with no em dash, arrow or bullet glyph, and no price, which moves with its
    listing while the description is carried. `verify` drops a description when its aircraft changes; this fails until the new
    build is described."""
    described = [d for d in library.designs.values() if d.origin.value in ("reference", "type")]
    assert len(described) == len(REFERENCE_BUILT) + len(BUILT)
    for d in described:
        text = d.description or ""
        words = len(text.split())
        assert 500 <= words <= 1000, f"{d.id}: {words} words"
        paragraphs = text.split("\n\n")
        assert len(paragraphs) >= 3 and all(p and p == p.strip() and "\n" not in p for p in paragraphs), d.id
        assert all(" " <= c <= "~" for c in text.replace("\n\n", " ")), d.id  # plain ASCII: no em dash, arrow or bullet glyph
        assert "$" not in text and text[0].isupper(), d.id


def test_a_sample_of_the_generated_designs_builds_again_to_its_record(library):
    """A record is what the engine returns for its request: three of them, the first, the middle and the last by id, built again on
    today's catalogue and policy give the same run and the same confidence. A record computed on another catalogue or policy is not
    today's answer and is not compared: the library says which it was computed on."""
    from rotorforge_engine import Catalogue, Policy

    cat = Catalogue.load_dir(str(ROOT / "catalog_data" / "sourced"), allow_unsourced=False)
    pol = Policy.load(str(ROOT / "catalog_data" / "policy" / "default.json"))
    todays = [d for d in library.of_origin("generated") if (d.computed["catalogue_hash"], d.computed["policy_hash"]) == (cat.hash(), pol.hash())]
    if not todays:
        pytest.skip("no generated design was computed on today's catalogue and policy: its record says which it was computed on")
    sample = [todays[i] for i in sorted({0, len(todays) // 2, len(todays) - 1})]
    tasks = [{"id": d.id, "name": d.name, "origin": "generated", "requirement": d.requirement, "purpose": d.purpose, "lineage": d.lineage} for d in sample]
    for d, r in zip(sample, dz.build_all(_stamped(tasks), WORKERS, MIN_FREE_GB), strict=True):
        assert r["kind"] == "build", dz.outcome_line(r)
        assert r["record"]["computed"]["run_id"] == d.computed["run_id"] and r["confidence"] == pytest.approx(d.confidence["score"], abs=1e-4), d.id
        assert [p["component_id"] for p in r["record"]["parts"]] == [p["component_id"] for p in d.parts], d.id
