"""11_WORKSHOP: the tool model (WSH-002), one test per rule (WSH-010), consumables from the wiring rows (WSH-011), charger channels
from the sortie schedule (WSH-012), and the workshop cost inside the budget check (WSH-014)."""
from __future__ import annotations

import pytest

from rotorforge_engine import RequirementSet
from rotorforge_engine.outputs.wiring import wiring
from rotorforge_engine.outputs.workshop import (
    charger_channels,
    charger_class_for,
    inputs_from_builds,
    rule_charging,
    rule_consumables,
    rule_crimping,
    rule_per_bench,
    rule_per_technician,
    rule_printer,
    rule_propulsion_test,
    rule_storage,
    wire_lengths_m,
    workshop,
    workshop_cost_estimate,
)
from rotorforge_engine.schema import Build, Category, Refusal, ToolCategory, parse_component
from rotorforge_engine.schema.components import TOOL_REQUIRED_FIELDS, Tool

FIBRE = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
TRAINER = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")


@pytest.fixture(scope="module")
def fibre(engine):
    b = engine.build(FIBRE)
    assert isinstance(b, Build)
    return b


@pytest.fixture(scope="module")
def trainer(engine):
    b = engine.build(TRAINER)
    assert isinstance(b, Build)
    return b


# ----------------------------------------------------------------------------- WSH-002
def test_tool_model_parses_and_gates_by_subtype(cat):
    t = parse_component({"id": "RF-TOL-X1", "category": "tool", "brand": "Maker", "mpn": "S1", "name": "Station", "subtype": "soldering", "per": "technician", "power_w": 80,
                         "provenance": {"power_w": {"source_id": "src-synthetic-fixture", "derivation": "stated", "retrieved_at": "2026-10-10"}}})
    assert isinstance(t, Tool) and t.subtype == ToolCategory.SOLDERING and t.spec_fields() == {"power_w": 80.0}  # per/priority/subtype are policy, not specs
    assert t.is_sourced(cat.publisher_of)
    bare = parse_component({"id": "RF-TOL-X2", "category": "tool", "brand": "Maker", "mpn": "S2", "name": "Station without wattage", "subtype": "soldering"})
    assert not bare.is_sourced(cat.publisher_of) and TOOL_REQUIRED_FIELDS[ToolCategory.SOLDERING] == ["power_w"]
    tweezers = parse_component({"id": "RF-TOL-X3", "category": "tool", "brand": "Maker", "mpn": "T", "name": "Tweezers", "subtype": "hand_tools"})
    assert tweezers.is_sourced(cat.publisher_of)  # nothing to prove: no spec a rule relies on
    tools = cat.of(Category.TOOL)
    assert len(tools) >= 30 and all(cat.is_sourced(t) for t in tools) and cat.unit_price("RF-TOL-SIRON100") == 120 * 0.75


# ----------------------------------------------------------------------------- WSH-010: one test per rule
def test_rule_per_technician(fibre, trainer, cat, policy):
    heavy = inputs_from_builds([(fibre, FIBRE)], policy, cat, technicians=2)
    light = inputs_from_builds([(trainer, TRAINER)], policy, cat, technicians=1)
    assert heavy.pack_lead_awg <= policy.workshop_heavy_lead_awg < light.pack_lead_awg
    h = {l.name: l for l in rule_per_technician(heavy, policy, cat)}
    l = {l.name: l for l in rule_per_technician(light, policy, cat)}
    assert h["Synthetic 100 W soldering station"].quantity == 2 and "≥ 100 W" in h["Synthetic 100 W soldering station"].spec
    assert l["Synthetic 60 W soldering station"].quantity == 1 and l["Synthetic 60 W soldering station"].unit_price_usd == 45 * 0.75
    assert "Synthetic smoke stopper 6-14S" in h and "Synthetic smoke stopper 2-6S" in l
    assert all(line.per == "technician" and line.rule == "per_technician" for line in h.values())
    assert any("hex" in line.spec for line in h.values())


def test_rule_per_bench(fibre, trainer, cat, policy):
    inp3 = inputs_from_builds([(fibre, FIBRE)], policy, cat, technicians=3)
    lines = {l.name: l for l in rule_per_bench(inp3, policy, cat)}
    assert lines["Synthetic bench supply 60 V 15 A"].quantity == 2  # 3 technicians -> 2 benches; 12S needs more than 30 V
    assert "≥ 52 V" in lines["Synthetic bench supply 60 V 15 A"].spec
    assert lines["Synthetic inspection microscope"].priority == "nice"
    small = {l.name: l for l in rule_per_bench(inputs_from_builds([(trainer, TRAINER)], policy, cat), policy, cat)}
    assert "Synthetic bench supply 30 V 10 A" in small


def test_rule_propulsion_test(fibre, trainer, cat, policy):
    big = {l.name: l for l in rule_propulsion_test(inputs_from_builds([(fibre, FIBRE)], policy, cat), policy, cat)}
    small = {l.name: l for l in rule_propulsion_test(inputs_from_builds([(trainer, TRAINER)], policy, cat), policy, cat)}
    assert "Synthetic 40 kg thrust stand" in big and "Synthetic 5 kg thrust stand" in small  # a 10 kg stand is not enough for 21-inch motors
    assert "Synthetic 50 kg / 10 g scale" in big and "Synthetic 5 kg / 1 g scale" in small
    assert f"{policy.workshop_stand_margin:g} x" in big["Synthetic 40 kg thrust stand"].spec


def test_rule_charging_and_channels(fibre, trainer, cat, policy):
    assert charger_class_for(4) == 6 and charger_class_for(12) == 12 and charger_class_for(13) == 14 and charger_class_for(20) == 16
    assert charger_channels(10, 60, 8) == (2, "10 pack charges per day / 8 per channel per 8 h day, so 2 channel(s)")
    assert charger_channels(1, 60, 8)[0] == 1 and charger_channels(40, 120, 8)[0] == 10
    inp = inputs_from_builds([(fibre, FIBRE)], policy, cat, quantity=10)
    lines = rule_charging(inp, policy, cat, [(fibre, FIBRE)])
    charger = lines[0]
    assert charger.subtype == "charger" and charger.component_id and "12S class" in charger.spec and charger.quantity >= 2
    names = {l.name for l in lines}
    assert "Synthetic battery checker 2-14S" in names and "Synthetic fireproof charging box (large packs)" in names and "Synthetic lithium-battery fire extinguisher" in names
    small = {l.name for l in rule_charging(inputs_from_builds([(trainer, TRAINER)], policy, cat), policy, cat, [(trainer, TRAINER)])}
    assert "Synthetic fireproof charging bag" in small


def test_rule_crimping(fibre, trainer, cat, policy):
    heavy = rule_crimping(inputs_from_builds([(fibre, FIBRE)], policy, cat), policy, cat)
    assert heavy and heavy[0].name == "Synthetic heavy crimp tool (AS150/XT150, 4-10 AWG)" and heavy[1].quantity == 4
    assert rule_crimping(inputs_from_builds([(trainer, TRAINER)], policy, cat), policy, cat) == []


# ----------------------------------------------------------------------------- WSH-011
def test_consumables_scale_with_quantity_from_the_wiring_rows(fibre, cat, policy):
    rows = wiring(fibre, FIBRE, policy, cat)
    one = wire_lengths_m(None, rows, fibre.performance.wheelbase_mm, fibre.performance.rotors)
    assert any("AWG" in g for g in one) and all(v > 0 for v in one.values())
    inp1 = inputs_from_builds([(fibre, FIBRE)], policy, cat, quantity=1)
    inp10 = inputs_from_builds([(fibre, FIBRE)], policy, cat, quantity=10)
    c1 = {l.name: l for l in rule_consumables(inp1, policy, cat, [(fibre, FIBRE)], 1)}
    c10 = {l.name: l for l in rule_consumables(inp10, policy, cat, [(fibre, FIBRE)], 10)}
    wire1 = next(l for n, l in c1.items() if "silicone wire 4-12" in n.lower())
    wire10 = next(l for n, l in c10.items() if "silicone wire 4-12" in n.lower())
    assert abs(wire10.quantity - 10 * wire1.quantity) < 0.6 and wire10.unit == "m" and wire10.line_usd and wire10.line_usd > wire1.line_usd
    assert c10["Synthetic solder 500 g"].quantity == 10 * c1["Synthetic solder 500 g"].quantity and c10["Synthetic solder 500 g"].unit == "g"
    assert c10["Synthetic zip ties, pack of 100"].quantity == 2 and c1["Synthetic zip ties, pack of 100"].quantity == 1
    assert any("AS150" in n for n in c10)


# ----------------------------------------------------------------------------- storage and printer
def test_rule_storage_and_printer(fibre, cat, policy):
    inp = inputs_from_builds([(fibre, FIBRE)], policy, cat, quantity=10, technicians=2, in_house_parts=True)
    st = {l.name: l for l in rule_storage(inp, policy, cat)}
    assert st["Synthetic parts bin"].quantity >= 4 and st["Synthetic shelving unit 1.5 m²"].quantity >= 1
    pr = rule_printer(inp, policy, cat)
    assert pr[0].name == "Synthetic enclosed printer (PA-CF capable)" and pr[0].unit_price_usd == 900 * 0.75
    service = rule_printer(inputs_from_builds([(fibre, FIBRE)], policy, cat, quantity=10), policy, cat)
    assert service[0].subtype == "service" and service[0].quantity == 10


def test_workshop_list_is_priced_and_laid_out(fibre, trainer, cat, policy):
    ws = workshop([(fibre, FIBRE), (trainer, TRAINER)], policy, cat, quantity=5, technicians=2, throughput_per_week=3, in_house_parts=True)
    assert ws.totals["usd"] > 2000 and ws.totals["usd_must"] <= ws.totals["usd"] and ws.totals["lines"] == len(ws.lines)
    assert ws.layout["benches"] == 1 and "charging_area" in ws.layout and ws.inputs["cells_max"] == 12 and ws.inputs["aircraft_total"] == 10
    assert all(l.rule for l in ws.lines) and len([l for l in ws.lines if l.line_usd is None and l.subtype != "service"]) == len(ws.totals["unpriced"])
    assert ws.notes and "technician" in ws.notes[0] and "per week" in ws.notes[0]
    d = ws.as_dict()
    assert set(d) == {"lines", "layout", "totals", "inputs", "notes"} and d["lines"][0]["rule"] == "per_technician"


# ----------------------------------------------------------------------------- WSH-014
def test_budget_scope_workshop_adds_the_shop_and_the_refusal_says_so(engine, cat, policy):
    cost, unpriced = workshop_cost_estimate(12, 50.0, 9000.0, 18000.0, 6, 1250.0, 1, 1, policy, cat)
    assert cost > 1500 and isinstance(unpriced, list)
    ok = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", budget_usd=800))
    assert isinstance(ok, Build) and ok.cost_aircraft_usd < 800
    r = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", budget_usd=800, budget_scope={"aircraft": True, "workshop": True}))
    assert isinstance(r, Refusal) and r.constraint == "budget"
    assert "workshop" in (r.reason + " " + r.possible).lower()
    with_shop = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", budget_usd=5000, budget_scope={"aircraft": True, "workshop": True}))
    assert isinstance(with_shop, Build)
    budget_check = next(c for c in with_shop.requirement_checks if c["check"] == "budget")
    assert "incl. workshop" in budget_check["got"]
