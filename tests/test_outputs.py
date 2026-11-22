from rotorforge_engine import RequirementSet
from rotorforge_engine.outputs import SparesPolicy, ardupilot_params, bench_steps, betaflight_cli, bom, explain_build, explain_refusal, html_page, scene_from_build, wiring
from rotorforge_engine.schema import Build, Refusal


def test_outputs_for_a_cargo_build(engine, cat, policy, tmp_path):
    req = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
    b = engine.build(req)
    assert isinstance(b, Build)
    text = explain_build(b)
    assert "Confidence" in text and "kg all-up" in text
    lines, totals = bom(b, quantity=5, sp=SparesPolicy(prop_sets_per_aircraft=1, sorties_per_day=4, charge_time_min=60))
    bat = [l for l in lines if l.role == "battery"][0]
    assert bat.total_units >= 5 and totals["packs_per_aircraft"] >= 1
    props = [l for l in lines if l.role in ("propeller",)]
    assert not props or props[0].spares_per_aircraft > 0
    params = ardupilot_params(b, req)
    assert params["FRAME_CLASS"] == 2 and params["BATT_LOW_VOLT"] == round(b.performance.cells * 3.5, 1)
    assert params["FS_THR_ENABLE"] == 3  # land, never RTL without GPS
    w = wiring(b, req, policy)
    assert any("fibre" in x.to.lower() or "fibre" in x.frm.lower() for x in w)
    scene = scene_from_build(b, req, cat)
    assert scene["rotors"] == 6 and any(o["id"] == "cargo" for o in scene["objects"]) and any(o["id"] == "spool" for o in scene["objects"])
    page = html_page(scene)
    (tmp_path / "visual.html").write_text(page)
    assert "THREE" in page and scene["title"] in page
    assert bench_steps(b, req)


def test_outputs_for_a_trainer_and_a_refusal(engine, policy):
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    b = engine.build(req)
    cli = betaflight_cli(b, req)
    assert "mixer QUADX" in cli and "save" in cli
    r = engine.build(RequirementSet(control_system="radio_fpv", payload_kg=5, prop_size_in=3))
    assert isinstance(r, Refusal)
    assert "Not built" in explain_refusal(r)


def test_explanation_states_no_cost_for_unpriced_parts(engine):
    """A sum over no prices is no $0: an aircraft without a priced part reads unpriced, a partly priced one names what it leaves out."""
    b = engine.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate"))
    assert isinstance(b, Build)
    unpriced = b.model_copy(update={"parts": [p.model_copy(update={"unit_price_usd": None, "line_usd": None}) for p in b.parts],
                                     "cost_aircraft_usd": 0.0, "cost_ground_kit_usd": 0.0})
    text = explain_build(unpriced)
    assert "its cost is unpriced" in text and "$0" not in text
    aircraft = [p for p in b.parts if p.bucket == "aircraft"]
    first = aircraft[0]
    partly = b.model_copy(update={"parts": [p.model_copy(update={"unit_price_usd": 12.0, "line_usd": 12.0}) if p is first
                                            else p.model_copy(update={"unit_price_usd": None, "line_usd": None}) for p in b.parts],
                                  "cost_aircraft_usd": 12.0, "cost_ground_kit_usd": 0.0})
    n = len(aircraft) - 1
    assert f"come to $12 ({n} unpriced parts not counted)" in explain_build(partly)
