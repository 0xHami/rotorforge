"""LLM-013, TST-015: the design library's tool from end to end, on the fixture catalogue in a temporary repository: `verify` writes what
the engine answers to each profile, `check` finds the library in step with the engine, `generate` draws, proposes (the rule-based
stand-in here, no model), builds every proposal and writes the records and the run's report, and `--resume` goes on with an
interrupted run without building again what it has. The builds run in the tool's own worker processes."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import designs as dz
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Policy
from rotorforge_engine.designs import DesignLibrary

ASKED = {"confidence_refuse_below": 0.9}
PROFILES = {
    "a-three-inch": ("Three inch trainer", {"control_system": "radio_fpv", "prop_size_in": 3, "wind": "calm"}),
    "b-five-inch": ("Five inch trainer", {"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm"}),
    "c-seven-inch": ("Seven inch ranger", {"control_system": "radio_fpv", "prop_size_in": 7, "wind": "calm", "range_km": 10}),
    "d-fibre": ("Fibre carrier", {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"}),
}
WHO = ["--verified-by", "The test", "--kind", "owner", "--on", "2026-01-02", "--workers", "2", "--min-free-gb", "1"]
RUN = "2026-01-02-seed11"


@pytest.fixture(scope="module")
def repo(tmp_path_factory) -> Path:
    """A repository of the fixture catalogue, the code's policy and four profiles that ask 0.90, verified."""
    root = tmp_path_factory.mktemp("repo")
    synthetic_catalogue().save_dir(root / "catalog_data" / "sourced")
    (root / "catalog_data" / "policy").mkdir(parents=True)
    Policy().save(root / "catalog_data" / "policy" / "default.json")
    (root / "catalog_data" / "profiles").mkdir()
    for stem, (name, fields) in PROFILES.items():
        (root / "catalog_data" / "profiles" / f"{stem}.json").write_text(json.dumps({"name": name, "requirement": {**fields, "margin_overrides": ASKED}}))
    assert dz.main(["verify", "--root", str(root), *WHO]) == 0
    return root


@pytest.fixture(scope="module")
def generated(repo) -> dict:
    """One generation run of six draws in two rounds; its report."""
    assert dz.main(["generate", "--root", str(repo), "--count", "6", "--round", "3", "--batch", "2", "--seed", "11", "--provider", "fake", *WHO]) == 0
    return json.loads((repo / "catalog_data" / "designs" / "runs" / f"{RUN}.json").read_text())


def _library(repo: Path) -> DesignLibrary:
    return DesignLibrary.load(repo / "catalog_data" / "designs")


def test_verify_writes_each_profiles_answer_and_check_finds_the_library_in_step(repo, capsys):
    library = _library(repo)
    rows = {p.name: p for p in library.profiles}
    assert set(rows) == {name for name, _f in PROFILES.values()}
    assert [rows[n].outcome for n in ("Three inch trainer", "Five inch trainer", "Seven inch ranger", "Fibre carrier")] == ["build", "build", "build", "refusal"]
    assert rows["Fibre carrier"].constraint == "confidence" and rows["Fibre carrier"].design is None  # the fixture does not reach 0.90 on it
    assert set(library.designs) == {"a-three-inch", "b-five-inch", "c-seven-inch"} and all(d.origin.value == "reference" for d in library.designs.values())
    assert all((p.verified_by, p.verified_kind.value, p.verified_on.isoformat()) == ("The test", "owner", "2026-01-02") for p in library.profiles)
    capsys.readouterr()
    assert dz.main(["check", "--root", str(repo), "--workers", "2", "--min-free-gb", "1"]) == 0
    said = capsys.readouterr().out
    assert "3 of 4 profiles build at the confidence they ask" in said and "the library is what the engine says today" in said and "differs:" not in said
    # a profile changed since: today's answer is to another request, and check says so and exits 1
    path = repo / "catalog_data" / "profiles" / "b-five-inch.json"
    kept = path.read_text()
    try:
        path.write_text(json.dumps({"name": "Five inch trainer", "requirement": {**PROFILES["b-five-inch"][1], "wind": "moderate", "margin_overrides": ASKED}}))
        assert dz.main(["check", "--root", str(repo), "--workers", "2", "--min-free-gb", "1"]) == 1
        said = capsys.readouterr().out
        assert "differs: Five inch trainer: requirement_hash is " in said and "run `verify` to record today's answers" in said
    finally:
        path.write_text(kept)


def test_generate_builds_every_proposal_and_records_every_draws_outcome(repo, generated):
    report = generated
    assert (report["run"], report["seed"], report["count"], report["round"], report["batch"], report["complete"]) == (RUN, 11, 6, 3, 2, True)
    assert (report["provider"], report["proposed_by"], report["verified_by"], report["confidence_asked"]) == ("fake", "rule-based-fake", "The test", 0.9)
    assert [p["slot"] for p in report["proposals"]] == [0, 1, 2, 3, 4, 5] and report["usage"]["calls"] == 4  # two rounds of three draws, two draws a call
    outcomes = [p["outcome"] for p in report["proposals"]]
    assert set(outcomes) <= {"build", "refusal", "known", "invalid"} and "build" in outcomes, outcomes
    library = _library(repo)
    made = {d.id: d for d in library.of_origin("generated")}
    kept = [p for p in report["proposals"] if p["outcome"] == "build"]
    assert report["summary"]["kept"] == len(kept) == len(made) and report["summary"]["proposed"] == 6
    for p in kept:
        d = made[p["design"]]
        assert d.name == p["name"] and d.requirement == p["requirement"] and d.requirement["margin_overrides"] == ASKED
        assert d.confidence["score"] >= 0.9 and (d.verified().by, d.verified().kind.value) == ("The test", "owner")
        assert d.lineage == {"proposed_by": "rule-based-fake", "provider": "fake", "parents": p["parents"], "scale": p["scale"], "twist": p["twist"],
                             "twist_words": d.lineage["twist_words"], "seed": 11, "slot": p["slot"], "run": RUN}
        assert "not written by a language model" in (d.purpose or "")
    for p in report["proposals"]:
        if p["outcome"] == "refusal":  # a refusal keeps its numbers
            assert p["constraint"] and p["asked"] and p["possible"] and p["reason"]
        elif p["outcome"] != "build":
            assert p["reason"]
        assert len(p["parents"]) == 2 and p["scale"] > 0 and p["twist"]
    # the second round read the first round's answers: its parents may be designs of the first
    names_before = {name for name, _f in PROFILES.values()}
    assert all(set(p["parents"]) <= names_before for p in report["proposals"][:3])
    assert all(set(p["parents"]) <= names_before | {q["name"] for q in report["proposals"][:3] if q["outcome"] == "build"} for p in report["proposals"][3:])


def test_an_interrupted_run_resumes_to_the_same_report_without_building_again_what_it_has(repo, generated, capsys):
    path = repo / "catalog_data" / "designs" / "runs" / f"{RUN}.json"
    whole = json.loads(path.read_text())
    # the run as it stood after its fourth draw: the last two rows gone, with the record of any that built
    cut = {**whole, "complete": False, "proposals": [p for p in whole["proposals"] if p["slot"] < 4]}
    library = _library(repo)
    for p in whole["proposals"]:
        if p["slot"] >= 4 and p["outcome"] == "build":
            library.remove(p["design"])
    path.write_text(json.dumps(cut))
    capsys.readouterr()
    assert dz.main(["generate", "--root", str(repo), "--resume", RUN, "--provider", "fake", *WHO]) == 0
    said = capsys.readouterr().out
    again = json.loads(path.read_text())

    def plain(report: dict) -> dict:  # the time a build took is not part of its answer
        return {**report, "seconds": 0, "usage": {}, "proposals": [{k: v for k, v in p.items() if k != "seconds"} for p in report["proposals"]]}

    assert plain(again) == plain(whole) and again["complete"] is True
    assert "slot 0 " not in said and "slot 3 " not in said  # nothing of the first four draws was built or screened again
    assert {d.id for d in _library(repo).of_origin("generated")} == {p["design"] for p in whole["proposals"] if p["outcome"] == "build"}
    # a finished run resumed does nothing; a run that does not exist cannot be resumed
    assert dz.main(["generate", "--root", str(repo), "--resume", RUN, "--provider", "fake", *WHO]) == 0
    assert json.loads(path.read_text())["proposals"] == again["proposals"]
    with pytest.raises(SystemExit, match="no run 2026-01-02-seed99 to resume"):
        dz.main(["generate", "--root", str(repo), "--resume", "2026-01-02-seed99", "--provider", "fake", *WHO])


def test_a_second_run_of_the_same_seed_is_its_own_run_and_drops_what_the_library_holds(repo, generated):
    assert dz.main(["generate", "--root", str(repo), "--count", "3", "--round", "3", "--batch", "3", "--seed", "11", "--provider", "fake", *WHO]) == 0
    second = json.loads((repo / "catalog_data" / "designs" / "runs" / f"{RUN}-2.json").read_text())
    assert second["run"] == f"{RUN}-2" and second["complete"] is True and [p["slot"] for p in second["proposals"]] == [0, 1, 2]
    held = {d.requirement_hash for d in _library(repo).designs.values()}
    assert len(held) == len(_library(repo).designs)  # no request twice in the library, whatever the runs proposed
    for p in second["proposals"]:
        if p["outcome"] == "known":
            assert p["reason"].startswith(("the same request as ", "the name is taken: "))


def test_generate_needs_a_verified_library_and_a_provider_it_can_reach(tmp_path, repo, monkeypatch):
    with pytest.raises(SystemExit, match="run `verify` first"):
        dz.main(["generate", "--root", str(repo), "--out", str(tmp_path / "empty"), "--provider", "fake", *WHO])
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY is not set"):
        dz.main(["generate", "--root", str(repo), "--count", "1", *WHO])
    with pytest.raises(SystemExit, match="--provider exchange needs --exchange DIR"):
        dz.main(["generate", "--root", str(repo), "--count", "1", "--provider", "exchange", *WHO])


def test_the_model_is_shown_every_parent_of_its_draws_however_many_designs_the_library_holds():
    """A model crosses what it is shown: every generated design that is a parent of one of the round's draws is among the rows it
    reads with its request and its answer, beside the newest of the others (a run once showed the model 30 designs and drew parents
    from 68)."""
    from datetime import date
    from types import SimpleNamespace

    def design(i: int) -> SimpleNamespace:
        return SimpleNamespace(id=f"g-{i:03d}", name=f"Design {i}", requirement={"control_system": "radio_fpv", "range_km": i, "margin_overrides": ASKED},
                               aircraft={"layout": "quad", "prop_in": 5.0, "cells": 4, "auw_g": 800.0 + i, "packs_series": 1}, confidence={"score": 0.95},
                               verified=lambda i=i: SimpleNamespace(on=date(2026, 1, 1 + i % 28)))

    designs = [design(i) for i in range(1, 81)]
    refused = [{"name": f"Refused {i}", "requirement": {"control_system": "radio_fpv", "payload_kg": i}, "constraint": "payload", "asked": f"{i} kg", "possible": "1 kg",
                "reason": "too heavy", "kind": "refusal"} for i in range(1, 41)]
    parents = {"Design 3", "Design 77", "Design 41"}
    rows = dz.library_rows([], {}, designs, refused, parents)
    names = [r["name"] for r in rows]
    assert parents <= set(names) and len(names) == len(set(names)) == 3 + dz.GENERATED_ROWS + dz.REFUSAL_ROWS
    shown = next(r for r in rows if r["name"] == "Design 3")
    assert shown["requirement"] == {"control_system": "radio_fpv", "range_km": 3} and shown["answer"] == "built: quad, 5 in, 4S, 0.80 kg, confidence 0.950"  # no margin shown
    assert [r["name"] for r in rows if r["name"].startswith("Refused")] == [f"Refused {i}" for i in range(11, 41)]  # the newest refusals, with their numbers
    assert rows[-1]["answer"] == "refused on payload. Asked: 40 kg. Possible: 1 kg. Reason: too heavy"
