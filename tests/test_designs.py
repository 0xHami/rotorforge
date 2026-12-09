"""ENG-169, ENG-171, OUT-029: the design library. A design record is made only of a build that stands at the confidence its request
asks, names what computed it and who verified it, and keeps every verification in order; a description written about its aircraft
is carried to a recomputation only while the record states the same aircraft; the library reads back what it wrote and refuses a
file that is not a record; a card is drawn from a record alone. Everything here runs on the synthetic fixture catalogue: the
service's own library (`catalog_data/designs`) is proven on the sourced catalogue by tests/test_foundational_types.py."""
from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from design_library import DESCRIPTIONS, ON, VERIFIER, write_library
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine import designs as lib
from rotorforge_engine.outputs.card import card_svg, design_card_svg, refusal_card_svg, rotor_positions, wrap
from rotorforge_engine.schema import Build, ProofState, Refusal
from rotorforge_engine.schema.designs import DesignRecord, Verification

PROFILES = Path(__file__).parent / "fixtures" / "profiles"
TRAINER = {"control_system": "radio_fpv", "prop_size_in": 3, "wind": "calm", "margin_overrides": {"confidence_refuse_below": 0.9}}
SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture(scope="module")
def cat():
    return synthetic_catalogue()


@pytest.fixture(scope="module")
def pol():
    return Policy()


@pytest.fixture(scope="module")
def build(cat, pol) -> Build:
    result = Engine(cat, pol).build(RequirementSet(**TRAINER))
    assert isinstance(result, Build)
    return result


@pytest.fixture(scope="module")
def record(build, cat, pol) -> DesignRecord:
    return lib.design_record("trainer", "Trainer asking 90 %", "reference", TRAINER, build, cat, pol, lib.verification_of(build, pol, VERIFIER, "model", ON))


# ----------------------------------------------------------------------------- the request's name
def test_a_request_typed_at_its_defaults_is_the_request_left_at_them():
    plain = {"control_system": "radio_fpv", "prop_size_in": 5}
    assert lib.requirement_hash(plain) == lib.requirement_hash({**plain, "wind": "moderate", "layout": "auto", "payload_kg": 0, "margin_overrides": {}})
    assert lib.requirement_hash(plain) == lib.requirement_hash(RequirementSet(**plain))
    assert lib.requirement_hash(plain) != lib.requirement_hash({**plain, "wind": "calm"})
    assert lib.requirement_hash(plain) != lib.requirement_hash({**plain, "margin_overrides": {"confidence_refuse_below": 0.9}})  # the confidence asked is part of the request
    assert re.fullmatch(r"[0-9a-f]{16}", lib.requirement_hash(plain))


def test_the_confidence_asked_is_the_requests_own_override():
    assert lib.confidence_asked(TRAINER) == 0.9 and lib.confidence_asked(RequirementSet(**TRAINER)) == 0.9
    assert lib.confidence_asked({"control_system": "radio_fpv"}) is None


# ----------------------------------------------------------------------------- a record
def test_a_record_copies_the_engines_figures_and_names_what_computed_it_and_who_verified_it(record, build, cat, pol):
    p = build.performance
    assert record.requirement == TRAINER and record.requirement_hash == lib.requirement_hash(TRAINER) and record.confidence_asked == 0.9
    a = record.aircraft
    assert (a["layout"], a["rotors"], a["prop_in"], a["cells"]) == (build.layout, p.rotors, p.prop_in, p.cells)
    assert a["auw_g"] == pytest.approx(p.auw_g, abs=1e-3) and a["hover_min"] == pytest.approx(p.hover_min, abs=1e-3)
    assert record.performance["range_km"] == pytest.approx(p.range_km, abs=1e-3)
    assert record.confidence["score"] == pytest.approx(build.confidence.score, abs=1e-4) and record.confidence["samples"] == build.confidence.samples
    assert [x["component_id"] for x in record.parts] == [x.component_id for x in build.parts]
    assert sum(m["mass_g"] for m in record.mass_table) + a["cargo_g"] == pytest.approx(a["auw_g"], abs=lib.MASS_TOLERANCE_G)
    assert record.selection == build.selection
    c = record.computed
    assert (c["engine_version"], c["policy_version"], c["policy_hash"], c["catalogue_hash"], c["seed"], c["run_id"]) == (
        build.run.engine_version, pol.version, pol.hash(), cat.hash(), pol.monte_carlo_seed, build.run.run_id)
    v = record.verified()
    assert (v.by, v.kind.value, v.on, v.confidence) == (VERIFIER, "model", ON, round(build.confidence.score, 4))
    assert "Monte Carlo pass fraction" in v.method and cat.hash() in v.method and pol.hash() in v.method
    # every interface that is not proven is kept with both sides and its note: what a builder checks by hand
    unproven = [x for x in build.proofs if x.state != ProofState.OK]
    assert [x["interface"] for x in record.proofs["to_check"]] == [x.interface for x in unproven] and unproven
    assert all({"requirement", "chosen", "result", "note", "state"} <= set(x) for x in record.proofs["to_check"])
    assert record.outputs and set(record.outputs.values()) == {"ok"} and record.workshop["lines"] > 0


def test_the_geometry_is_the_placements_and_draws_the_rotors_where_the_placement_puts_them(record, build, cat, pol):
    from rotorforge_engine.outputs import placement

    pl = placement(build, RequirementSet(**TRAINER), cat, pol)
    g = record.geometry
    assert (g["rotors"], g["wheelbase_mm"], g["arm_length_mm"]) == (pl.rotors, pytest.approx(pl.wheelbase_mm, abs=1e-3), pytest.approx(pl.arm_length_mm, abs=1e-3))
    assert {i["id"] for i in g["items"]} == {i.id for i in pl.items if not i.id.startswith(lib.DRAWN_APART)}
    motors = sorted((round(i.pos[0], 2), round(i.pos[1], 2)) for i in pl.items if i.id.startswith("motor_"))
    assert sorted((round(x, 2), round(y, 2)) for x, y in rotor_positions(pl.rotors, pl.arm_length_mm)) == motors


def test_a_build_under_the_confidence_its_request_asks_is_never_made_a_record(build, cat, pol):
    asks_more = {**TRAINER, "margin_overrides": {"confidence_refuse_below": 0.999}}
    with pytest.raises(ValueError, match=r"confidence 0\.98\d* is under the 0\.999 the request asks"):
        lib.design_record("x", "X", "reference", asks_more, build, cat, pol, lib.verification_of(build, pol, VERIFIER, "model", ON))
    asks_none = {k: v for k, v in TRAINER.items() if k != "margin_overrides"}
    with pytest.raises(ValueError, match="the request asks no confidence"):
        lib.design_record("x", "X", "reference", asks_none, build, cat, pol, lib.verification_of(build, pol, VERIFIER, "model", ON))


def test_each_shortfall_is_named_with_its_numbers(build):
    ok = {"guide": "ok"}
    assert lib.shortfalls(build, 0.9, ok, 30) == []
    failed = build.model_copy(update={"proofs": [build.proofs[0].model_copy(update={"state": ProofState.FAIL}), *build.proofs[1:]]})
    assert lib.shortfalls(failed, 0.9, ok, 30) == [f"failed proofs: {build.proofs[0].interface}"]
    unmet = build.model_copy(update={"requirement_checks": [{**build.requirement_checks[0], "ok": False}, *build.requirement_checks[1:]]})
    assert lib.shortfalls(unmet, 0.9, ok, 30) == [f"requirement checks not met: {build.requirement_checks[0]['check']}"]
    unverified = build.model_copy(update={"requirement_checks": [{**build.requirement_checks[0], "ok": False, "unverified": True}]})
    assert lib.shortfalls(unverified, 0.9, ok, 30) == []  # a check the catalogue cannot answer is not a failed one
    assert lib.shortfalls(build, 0.9, {"guide": "TypeError: boom", "wiring": "ok"}, 30) == ["service outputs not made: guide (TypeError: boom)"]
    assert lib.shortfalls(build, 0.9, {}, 30) == ["service outputs not made: none was asked"]
    assert lib.shortfalls(build, 0.9, ok, 0) == ["no workshop list"]
    lighter = build.model_copy(update={"mass_table": build.mass_table[1:]})
    [line] = lib.shortfalls(lighter, 0.9, ok, 30)
    assert re.fullmatch(r"the mass table and the cargo add up to \d+\.\d g against a take-off mass of \d+\.\d g", line)


def test_a_later_verifier_adds_an_entry_and_none_is_rewritten(record):
    first = record.verifications[0]
    flown = Verification(by="A contractor", kind="contractor", on=date(2027, 1, 9), confidence=0.82, method="Built and flown: hover timed to the reserve on three packs.",
                         measured={"hover_min": 7.4, "auw_g": 261.0}, note="Hover came out short of the computed figure.")
    later = record.model_copy(update={"verifications": [*record.verifications, flown]})
    assert later.verified() is flown and later.verifications[0] == first and later.verified().confidence == 0.82
    again = DesignRecord.model_validate_json(later.model_dump_json())
    assert [v.by for v in again.verifications] == [VERIFIER, "A contractor"] and again.verified().measured == {"hover_min": 7.4, "auw_g": 261.0}
    with pytest.raises(ValueError):
        DesignRecord.model_validate(record.model_dump() | {"verifications": []})  # a record without a verification is no record


# ----------------------------------------------------------------------------- the library on disk
def test_the_library_reads_back_what_it_wrote(tmp_path, cat, pol):
    written = write_library(tmp_path, cat, pol, PROFILES)
    assert sorted(p.name for p in (tmp_path / "reference").iterdir()) == ["v1-trainer-asking-90.json"] and (tmp_path / "profiles.json").exists()
    library = lib.DesignLibrary.load(tmp_path)
    assert library.designs == written.designs and library.profiles == written.profiles
    built, refused = library.profiles
    assert (built.name, built.outcome, built.design, built.confidence_asked) == ("Trainer asking 90 %", "build", "v1-trainer-asking-90", 0.9)
    assert built.confidence == library.designs["v1-trainer-asking-90"].confidence["score"] and built.aircraft == lib.aircraft_line(library.designs["v1-trainer-asking-90"].aircraft)
    assert library.designs["v1-trainer-asking-90"].description == DESCRIPTIONS["v1-trainer-asking-90"]  # a description reads back as written
    assert (refused.name, refused.outcome, refused.constraint, refused.design, refused.confidence) == ("Fibre asking 90 %", "refusal", "confidence", None, None)
    assert refused.asked and refused.possible and refused.reason  # a refusal keeps its numbers
    assert (built.catalogue_hash, built.policy_hash, built.verified_by, built.verified_on) == (cat.hash(), pol.hash(), VERIFIER, ON)
    # the requests the library has an answer to: the build's and the refusal's
    assert library.known_requests() == {built.requirement_hash: built.name, refused.requirement_hash: refused.name}
    assert [d.id for d in library.of_origin("reference")] == ["v1-trainer-asking-90"] and library.of_origin("generated") == []
    library.remove("v1-trainer-asking-90")
    assert not (tmp_path / "reference" / "v1-trainer-asking-90.json").exists() and lib.DesignLibrary.load(tmp_path).designs == {}


def test_a_file_that_is_not_the_record_it_is_named_for_is_refused(tmp_path, record):
    library = lib.DesignLibrary(tmp_path)
    path = library.save(record)
    path.rename(path.with_name("another-name.json"))
    with pytest.raises(ValueError, match="the record names reference/trainer"):
        lib.DesignLibrary.load(tmp_path)
    (tmp_path / "reference" / "another-name.json").write_text(json.dumps({"id": "another-name"}))
    with pytest.raises(ValueError):
        lib.DesignLibrary.load(tmp_path)  # not a record at all
    assert lib.DesignLibrary.load(tmp_path / "nowhere").designs == {}  # no directory: an empty library


def repriced(record: DesignRecord, **update) -> DesignRecord:
    """`record` computed again where only what a description never quotes moved: every part's price, store and link, the costs, the
    workshop's totals, what computed it and who verified it."""
    return record.model_copy(update={
        "parts": [{**p, "unit_price_usd": 1.0, "store": "another_store", "url": "https://another.invalid"} for p in record.parts],
        "cost": {**record.cost, "aircraft_usd": 1.0, "unpriced_parts": 0}, "workshop": {**record.workshop, "usd": 1.0},
        "computed": {**record.computed, "catalogue_hash": "0" * 16, "run_id": "0" * 12},
        "verifications": [record.verifications[0].model_copy(update={"by": "Another verifier"})], **update})


def test_a_description_is_carried_while_the_record_states_the_same_aircraft_and_dropped_when_it_changes(record):
    """ENG-171: a description is written about one aircraft. A recomputation that moved only prices, listings, the workshop's totals,
    what computed it or who verified it carries it; one that changed anything the record states about the aircraft drops it."""
    earlier = record.model_copy(update={"description": "What the trainer is for.\n\nHow it is flown."})
    again = repriced(record)
    assert lib.stated_aircraft(again) == lib.stated_aircraft(earlier)  # the description itself is no part of the aircraft
    carried, dropped = lib.with_description(again, earlier)
    assert carried.description == earlier.description and not dropped and carried.computed == again.computed
    for moved in (
        record.model_copy(update={"aircraft": {**record.aircraft, "auw_g": record.aircraft["auw_g"] + 1.0}}),
        record.model_copy(update={"confidence": {**record.confidence, "score": record.confidence["score"] - 0.01}}),
        record.model_copy(update={"parts": [{**record.parts[0], "component_id": "RF-MOT-00000000"}, *record.parts[1:]]}),
        record.model_copy(update={"checks": record.checks[1:]}),
    ):
        kept, dropped = lib.with_description(moved, earlier)
        assert kept.description is None and dropped
    assert lib.with_description(record, None) == (record, False)  # nothing earlier: nothing to carry, nothing dropped
    assert lib.with_description(record, record) == (record, False)  # an earlier record without a description drops none


def test_verify_keeps_a_description_while_the_aircraft_is_the_same_and_names_the_one_it_drops(tmp_path, monkeypatch, capsys, build, record, cat, pol):
    """ENG-171: `scripts/designs.py verify` writes every record anew from its build. A record whose aircraft is the one the library holds
    keeps its description; one whose aircraft changed loses it and the run names it. The builds are the fixture's, handed to the
    run as its workers hand them."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import designs as dz

    root, out = tmp_path / "repo", tmp_path / "designs"
    (root / "catalog_data" / "profiles").mkdir(parents=True)
    names = {"v1-same": "Same aircraft", "v2-moved": "Moved aircraft"}
    held = lib.DesignLibrary(out)
    for stem, name in names.items():
        (root / "catalog_data" / "profiles" / f"{stem}.json").write_text(json.dumps({"name": name, "requirement": TRAINER}))
        held.save(record.model_copy(update={"id": stem, "name": name, "description": f"What the {name.lower()} is for."}))
    rebuilt = [repriced(record, id="v1-same", name=names["v1-same"]),
               record.model_copy(update={"id": "v2-moved", "name": names["v2-moved"], "aircraft": {**record.aircraft, "auw_g": record.aircraft["auw_g"] + 1.0}})]
    results = [{"id": r.id, "file": f"{r.id}.json", "name": r.name, "kind": "build", "record": r.model_dump(mode="json"),
                "verification": lib.profile_verification(f"{r.id}.json", r.name, "reference", TRAINER, build, r, cat, pol, VERIFIER, "model", ON).model_dump(mode="json")}
               for r in rebuilt]
    monkeypatch.setattr(dz, "build_all", lambda tasks, workers, min_free_gb, on_result=None: results)
    assert dz.main(["verify", "--root", str(root), "--out", str(out), "--verified-by", VERIFIER, "--kind", "model", "--on", ON.isoformat()]) == 0
    library = lib.DesignLibrary.load(out)
    assert library.designs["v1-same"].description == "What the same aircraft is for."  # prices, listings and the run moved; the aircraft did not
    assert library.designs["v1-same"].computed["run_id"] == "0" * 12 and library.designs["v2-moved"].description is None
    said = capsys.readouterr().out
    assert "v2-moved: the aircraft changed, so its description was dropped" in said and "v1-same: the aircraft changed" not in said


def test_a_refusal_is_verified_without_a_record_and_a_build_only_through_one(cat, pol):
    fibre = json.loads((PROFILES / "v2-fibre-asking-90.json").read_text())["requirement"]
    refusal = Engine(cat, pol).build(RequirementSet(**fibre))
    assert isinstance(refusal, Refusal)
    row = lib.profile_verification("v2.json", "Fibre", "reference", fibre, refusal, None, cat, pol, VERIFIER, "model", ON)
    assert row.outcome == "refusal" and row.constraint == refusal.constraint and row.possible == refusal.possible
    build = Engine(cat, pol).build(RequirementSet(**TRAINER))
    with pytest.raises(ValueError, match="a build is verified through its design record"):
        lib.profile_verification("v1.json", "Trainer", "reference", TRAINER, build, None, cat, pol, VERIFIER, "model", ON)


def test_a_slug_is_a_file_name_cut_at_a_word():
    assert lib.slug("Type 07: Heavy cinema hexacopter") == "type-07-heavy-cinema-hexacopter"
    assert lib.slug("High-altitude relay, 2.5 kg & 40 °C!") == "high-altitude-relay-2-5-kg-40-c"
    assert lib.slug("one two three four five six seven", limit=14) == "one-two-three"


# ----------------------------------------------------------------------------- the cards
def _svg(text: str) -> ET.Element:
    root = ET.fromstring(text)  # well-formed XML
    assert root.tag == f"{SVG}svg" and root.get("viewBox", "").startswith("0 0 400 ")
    return root


def _texts(root: ET.Element) -> str:
    return " | ".join("".join(t.itertext()) for t in root.iter(f"{SVG}text"))


def test_a_card_is_drawn_from_the_record_alone_and_states_its_figures_and_its_verifier(record):
    data = record.model_dump(mode="json")
    root = _svg(card_svg(data))
    words = _texts(root)
    a = data["aircraft"]
    for said in ("Reference aircraft", "Trainer asking 90 %", f"{a['rotors']} x {a['prop_in']:g} in", f"{a['cells']}S, {a['pack_wh']:.0f} Wh", f"{a['hover_min']:.0f} min",
                 f"{a['range_km']:.1f} km", f"{a['twr_derated']:.2f}", f"{data['confidence']['score'] * 100:.1f} %", "90 % asked", f"Verified by {VERIFIER} on {ON.isoformat()}",
                 f"Wheelbase {data['geometry']['wheelbase_mm']:,.0f} mm"):
        assert said in words, said
    # one disc and one motor for every rotor, drawn inside the card
    discs = [c for c in root.iter(f"{SVG}circle") if c.get("fill") == "var(--disc)"]
    assert len(discs) == a["rotors"]
    for c in discs:
        assert float(c.get("cx")) - float(c.get("r")) >= 20 and float(c.get("cx")) + float(c.get("r")) <= 380
    assert root.get("role") == "img" and "confidence" in root.get("aria-label", "")


def test_a_card_fetches_nothing_and_runs_nothing(record):
    for theme in ("auto", "light", "dark"):
        text = design_card_svg(record.model_dump(mode="json"), theme)
        root = _svg(text)
        assert not list(root.iter(f"{SVG}script")) and not list(root.iter(f"{SVG}image")) and not list(root.iter(f"{SVG}foreignObject"))
        assert re.findall(r"https?://[^\s\"']+", text) == ["http://www.w3.org/2000/svg"] and "@import" not in text and "url(http" not in text
        assert ("prefers-color-scheme: dark" in text) == (theme == "auto")
    assert "#0b0d12" in design_card_svg(record.model_dump(mode="json"), "dark") and "#0b0d12" not in design_card_svg(record.model_dump(mode="json"), "light")


def test_a_generated_designs_card_names_the_model_that_proposed_its_request(record):
    data = record.model_dump(mode="json") | {"origin": "generated", "purpose": "Carries a small camera around a warehouse aisle and comes back to its pad.",
                                             "lineage": {"proposed_by": "a-model", "parents": ["A", "B"], "scale": 2.0, "twist": "calm"}}
    words = _texts(_svg(card_svg(data)))
    assert "Generated design" in words and "Request proposed by a-model" in words and "Carries a small camera around a warehouse aisle" in words
    assert "Request proposed by" not in _texts(_svg(card_svg(record.model_dump(mode="json"))))


def test_a_types_number_moves_to_the_kicker(record):
    data = record.model_dump(mode="json") | {"origin": "type", "name": "Type 07: Heavy cinema hexacopter"}
    words = _texts(_svg(card_svg(data)))
    assert "Foundational type 07" in words and "Heavy cinema hexacopter" in words and "Type 07:" not in words


def test_a_refused_profiles_card_states_the_constraint_what_was_asked_and_what_is_possible(tmp_path, cat, pol):
    refused = write_library(tmp_path, cat, pol, PROFILES).profiles[1].model_dump(mode="json")
    root = _svg(card_svg(refused))
    words = _texts(root)
    assert "Refused on confidence" in words and "Not built" in words and "Asked" in words and "Possible" in words and f"Verified by {VERIFIER}" in words
    assert "Confidence of at least 90 %" in words  # the engine's words, starting with a capital
    assert "Missing" not in words  # only a catalogue refusal says what the catalogue lacks
    lacking = refused | {"constraint": "catalogue", "reason": "no thrust figure in the catalogue for this propeller (262 combinations, e.g. a motor); and more"}
    words = _texts(_svg(refusal_card_svg(lacking)))
    assert "Refused on the catalogue" in words and "Missing" in words and "No thrust figure in the catalogue for this propeller" in words and "262" not in words
    assert _texts(_svg(refusal_card_svg(refused | {"constraint": "some_new_check"}))).count("Refused on some new check") == 1  # a constraint without words of its own still reads


def test_text_is_broken_at_spaces():
    assert wrap("one two three four", 9) == ["one two", "three", "four"] and wrap("one two three four", 9, 2) == ["one two", "three"]
    assert wrap("", 10) == [] and wrap("unbreakable", 4) == ["unbreakable"]


def test_a_build_with_nothing_to_print_has_its_printed_parts_made(build, cat, pol, monkeypatch):
    """A build on a catalogue frame with nothing to mount needs no printed part: the empty list is that answer, and the build is no
    less a design for it (a generated hexa without a camera was once kept out for it). Any other output that comes out empty is not
    made."""
    import rotorforge_engine.outputs as outputs

    req = RequirementSet(**TRAINER)
    monkeypatch.setattr(outputs, "planned_parts", lambda *a, **k: [])
    made = lib.service_outputs(build, req, cat, pol)
    assert made["printed parts"] == "ok" and set(made.values()) == {"ok"}
    monkeypatch.setattr(outputs, "explain_build", lambda *a, **k: "")
    assert lib.service_outputs(build, req, cat, pol)["explanation"] == "empty"

    def boom(*a, **k):
        raise TypeError("no total")

    monkeypatch.setattr(outputs, "guide_markdown", boom)
    assert lib.service_outputs(build, req, cat, pol)["guide"] == "TypeError: no total"  # a crash is a finding, never raised
