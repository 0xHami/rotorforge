"""LLM-002 … LLM-011 without a single API call: scripted replies drive the real tool loop, the rule-based stand-in drives it
end to end, numbers the model invents are stripped, margins stay the user's, explanations fall back to the template."""
from __future__ import annotations

import json
from pathlib import Path

from rotorforge_engine import RequirementSet
from rotorforge_llm import (
    IntakeSession,
    LLMSettings,
    Reply,
    RuleBasedClient,
    ScriptedClient,
    TextOut,
    ToolUse,
    Usage,
    explain_with_llm,
    make_client,
    mentions_margins,
    strip_unknown_numbers,
    tool_definitions,
)
from rotorforge_llm.client import FAKE_PREFIX, AnthropicClient, _last_tool_results, parse_user_fields
from rotorforge_llm.tools import TOOL_NAMES, ToolExecutor, compact_schema
from rotorforge_llm.validate import collect_numbers, is_allowed, numbers_in

ROOT = Path(__file__).resolve().parents[1]
FIBRE = {"control_system": "fibre_human", "payload_kg": 3, "fibre_length_km": 10, "wind": "moderate"}


def _tool(name: str, **args) -> Reply:
    return Reply([ToolUse(f"t-{name}-{len(args)}", name, args)], "tool_use")


def _text(s: str) -> Reply:
    return Reply([TextOut(s)])


def _relay_build(system, messages, tools) -> Reply:
    """A scripted 'model' that relays the build or refusal from the last tool result, as the prompt demands."""
    name, data = _last_tool_results(messages)[-1]
    assert name == "build"
    if data.get("ok"):
        p = data["performance"]
        return _text(f"Built: a {data['layout']} on {p['prop_in']:g} inch propellers, {p['cells']}S, hovering {p['hover_min']:.0f} min with {p['range_km']:.1f} km of range. "
                     f"Thrust-to-weight {p['twr_derated']:.2f}. Shall I explain the confidence?")
    return _text(f"The engine refused on {data['constraint']}: asked {data['asked']}; {data['possible']}. What to relax: {', '.join(data['what_to_relax'])}.")


# ----------------------------------------------------------------------------- LLM-003
def test_tool_definitions_come_from_the_requirement_schema():
    defs = tool_definitions()
    assert [d["name"] for d in defs] == list(TOOL_NAMES)
    set_fields = next(d for d in defs if d["name"] == "set_fields")
    assert set(set_fields["input_schema"]["properties"]) == set(RequirementSet.model_fields)
    assert all("description" in d and "input_schema" in d for d in defs)
    compact = {f["name"]: f for f in compact_schema()}
    assert compact["control_system"]["enum"] == ["radio_fpv", "gps_autopilot", "fibre_human", "fibre_ai_ground", "autonomous_onboard"]
    assert "cargo" in compact["payload_kg"]["description"].lower() and compact["reserve_pct"]["exclusiveMaximum"] == 100 and "maximum" not in compact["reserve_pct"]
    assert (compact["hover_share"]["minimum"], compact["hover_share"]["exclusiveMaximum"]) == (0, 1)  # an optional field's bounds sit in its anyOf


# ----------------------------------------------------------------------------- LLM-002
def test_settings_and_client_selection():
    assert LLMSettings.from_env({}).provider == "off" and make_client(LLMSettings.from_env({})) is None
    s = LLMSettings.from_env({"LLM_ENABLED": "true", "ANTHROPIC_API_KEY": "k-test", "ROTORFORGE_LLM_MODEL": "claude-sonnet-5-5", "ROTORFORGE_LLM_TIMEOUT_S": "30",
                              "ROTORFORGE_LLM_MAX_RETRIES": "3", "ROTORFORGE_LLM_PRICE_IN_PER_MTOK": "3", "ROTORFORGE_LLM_PRICE_OUT_PER_MTOK": "15"})
    assert s.provider == "anthropic" and s.timeout_s == 30 and s.max_retries == 3 and s.price_in_per_mtok == 3
    client = make_client(s)
    assert isinstance(client, AnthropicClient) and client.model == "claude-sonnet-5-5"  # constructed, never called (sockets are blocked)
    assert LLMSettings.from_env({"LLM_ENABLED": "true"}).provider == "off"  # no key, no model
    assert isinstance(make_client(LLMSettings.from_env({"LLM_PROVIDER": "fake"})), RuleBasedClient)
    u = Usage(1_000_000, 100_000, 3)
    assert u.cost_usd(None, None) is None and u.cost_usd(3.0, 15.0) == 4.5
    assert u.as_dict(LLMSettings())["cost_usd"] is None and "unpriced" in u.as_dict(LLMSettings())["cost_note"]


# ----------------------------------------------------------------------------- LLM-004
def test_scripted_conversation_fills_the_fibre_fields_and_builds(engine, profiles):
    client = ScriptedClient([
        _tool("get_fields"),
        _tool("set_fields", **FIBRE),
        _text("I have the control system, the payload, the spool and the wind. What range or endurance does the mission need?"),
        _tool("set_fields", range_km=10),
        _tool("build"),
        _relay_build,
    ])
    sess = IntakeSession(client, engine, profiles=lambda: profiles)
    t1 = sess.handle("I want a fibre-controlled cargo drone for 3 kg with a 10 km spool, moderate wind")
    assert t1.fields["control_system"] == "fibre_human" and t1.fields["payload_kg"] == 3
    assert t1.missing_fields == ["range_km or endurance_min"] and t1.tool_calls == ["get_fields", "set_fields"]
    assert t1.feasibility and t1.feasibility["max_payload_g"] > 3000  # the envelope rides along with every set_fields
    assert t1.result is None and "range or endurance" in t1.reply
    t2 = sess.handle("10 km, go ahead and build")
    assert t2.tool_calls == ["set_fields", "build"] and t2.result["ok"] is True and t2.result["layout"] == "hexa"
    assert "Built: a hexa" in t2.reply and not t2.stripped_numbers, t2.warnings
    assert t2.usage["calls"] == 6 and t2.usage["input_tokens"] > 0 and t2.usage["cost_usd"] is None
    assert len(sess.transcript()) == 4  # two user lines, two assistant lines; tool traffic is not in the transcript


# ----------------------------------------------------------------------------- LLM-005
def test_refusal_is_relayed_with_asked_and_possible(engine):
    client = ScriptedClient([_tool("set_fields", control_system="radio_fpv", prop_size_in=3, payload_kg=5, wind="calm"), _tool("build"), _relay_build])
    sess = IntakeSession(client, engine)
    t = sess.handle("a 3 inch quad that carries 5 kg, calm air; build it")
    assert t.result and t.result["ok"] is False and t.result["constraint"] == "payload"
    assert t.result["asked"] in t.reply and t.result["possible"] in t.reply  # the engine's own words reach the user
    assert not t.stripped_numbers


# ----------------------------------------------------------------------------- LLM-006
def test_numbers_not_in_any_tool_result_are_stripped(engine):
    text, stripped = strip_unknown_numbers("It hovers 26 minutes, carries 3,000 g and flies 999 km; one or two questions remain.", {25.83, 3.0})
    assert stripped == ["999"] and "[number removed] km" in text and "3,000 g" in text and "26 minutes" in text
    assert is_allowed("12", 12.0, {12.0}) and not is_allowed("12", 12.0, {11.0}) and is_allowed("7", 7.0, set())
    assert collect_numbers({"a": "12S pack", "b": [1.5, {"c": 42}]}) == {12.0, 1.5, 42.0}
    assert [v for _, v in numbers_in("1,234.5 and 7")] == [1234.5, 7.0]
    client = ScriptedClient([_tool("set_fields", control_system="radio_fpv", prop_size_in=5, wind="calm"), _text("Set. It will hover about 42 minutes and cost $77.")])
    t = IntakeSession(client, engine).handle("a 5 inch trainer in calm air")
    assert t.stripped_numbers == ["42", "77"] and t.reply.count("[number removed]") == 2 and any("removed" in w for w in t.warnings)


# ----------------------------------------------------------------------------- LLM-011
def test_margins_are_only_set_when_the_user_asked(engine):
    assert mentions_margins("use minimal margins") and mentions_margins("can we go standard profile?") and not mentions_margins("payload 2 kg please")
    client = ScriptedClient([
        _tool("set_fields", control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="strong", margin_profile="minimal"),
        _text("Done."),
        _tool("set_fields", margin_profile="minimal"),
        _text("Switched to the minimal profile as you asked."),
    ])
    sess = IntakeSession(client, engine)
    t1 = sess.handle("fibre cargo, 3 kg, 10 km, 10 km spool, strong wind")  # the model tries to lower margins on its own
    assert t1.fields["payload_kg"] == 3 and "margin_profile" not in t1.fields
    assert any("has not asked to change margins" in w for w in t1.warnings)
    t2 = sess.handle("ok, use minimal margins")
    assert t2.fields["margin_profile"] == "minimal" and not t2.warnings


def test_rule_based_stand_in_reports_passes_under_profile_without_switching(engine):
    sess = IntakeSession(RuleBasedClient(), engine)
    t = sess.handle("control fibre_human, payload 3 kg, range 10 km, fibre 10 km, wind strong, build")
    assert t.result is not None
    if t.result["ok"] is False and t.result.get("passes_under_profile"):
        assert t.result["passes_under_profile"] in t.reply and "shall i switch" in t.reply.lower()
    assert "margin_profile" not in t.fields


# ----------------------------------------------------------------------------- LLM-010 groundwork: the stand-in drives the whole loop
def test_rule_based_client_fills_fields_builds_and_explains(engine, profiles):
    assert parse_user_fields("payload 3 kg, range 10 km, fibre 10 km, wind moderate, control fibre_human")[0] == {
        "control_system": "fibre_human", "wind": "moderate", "payload_kg": 3.0, "range_km": 10.0, "fibre_length_km": 10.0}
    assert parse_user_fields("load profile fibre, human pilot, 3 kg, 10 km")[1] == "fibre, human pilot, 3 kg, 10 km"
    assert parse_user_fields("build it")[2] and not parse_user_fields("show me the build guide")[2]
    sess = IntakeSession(RuleBasedClient(), engine, profiles=lambda: profiles)
    t1 = sess.handle("control fibre_human, payload 3 kg, fibre 10 km, wind moderate")
    assert t1.reply.startswith(FAKE_PREFIX) and "Still needed: range_km or endurance_min" in t1.reply and t1.fields["payload_kg"] == 3.0
    assert "max payload" in t1.reply and not t1.stripped_numbers
    t2 = sess.handle("range 10 km")
    assert "Nothing is missing" in t2.reply and t2.missing_fields == []
    t3 = sess.handle("build")
    assert t3.result["ok"] is True and "Built: a hexa" in t3.reply and t3.result["run"]["run_id"] and not t3.stripped_numbers
    t4 = sess.handle("explain the confidence")
    assert "Confidence" in t4.reply and t4.tool_calls == ["explain_build"]
    t5 = sess.handle("which profiles do you have?")
    assert "fibre, human pilot" in t5.reply
    t6 = sess.handle("load profile 3-inch trainer")
    assert t6.fields.get("prop_size_in") == 3 and t6.fields["control_system"] == "radio_fpv"
    t7 = sess.handle("payload 5 kg, build")
    assert t7.result["ok"] is False and t7.result["constraint"] == "payload" and t7.result["asked"] in t7.reply and t7.result["possible"] in t7.reply


# ----------------------------------------------------------------------------- LLM-007
def test_explanation_falls_back_to_the_template_unless_the_text_is_clean(engine):
    b = engine.build(RequirementSet(**FIBRE, range_km=10))
    text, source, warnings = explain_with_llm(b, None)
    assert source == "template" and text.startswith("A hexa") and warnings == ["LLM off: deterministic template"]
    bad = ScriptedClient([_text("A fine hexa. It hovers 26 minutes. It flies 12.8 km. It costs $99,999. Trust it.")])
    text2, source2, w2 = explain_with_llm(b, bad)
    assert source2 == "template" and text2 == text and any("99,999" in w for w in w2)

    def honest(system, messages, tools) -> Reply:
        d = json.loads(messages[-1]["content"])
        return _text(f"This is a {d['layout']} on {d['prop_in']:g} inch propellers with a {d['cells']}S pack. It weighs {d['auw_kg']} kg all-up. "
                     f"It hovers {d['hover_min']} minutes and reaches {d['range_km']} km. Thrust-to-weight is {d['twr_derated']}. Confidence is {d['confidence_pct']} percent.")
    text3, source3, w3 = explain_with_llm(b, ScriptedClient([honest]))
    assert source3 == "scripted" and "hovers" in text3 and not w3
    short = ScriptedClient([_text("Fine. Build it.")])
    assert explain_with_llm(b, short)[1] == "template"
    assert explain_with_llm(b, RuleBasedClient())[1] == "rule-based-fake"  # the stand-in echoes the template's first sentences


# ----------------------------------------------------------------------------- LLM-009
def test_usage_is_accounted_per_session_and_priced_only_when_configured(engine):
    settings = LLMSettings(price_in_per_mtok=3.0, price_out_per_mtok=15.0)
    sess = IntakeSession(ScriptedClient([_tool("get_fields"), _text("Tell me the control system.")]), engine, settings=settings)
    t = sess.handle("hello")
    assert t.usage["calls"] == 2 and t.usage["input_tokens"] > 0 and t.usage["output_tokens"] > 0 and t.usage["cost_usd"] is not None and t.usage["cost_note"] is None


# ----------------------------------------------------------------------------- LLM-008
def test_prompts_are_files_with_a_review_checklist():
    prompts = ROOT / "rotorforge_llm" / "prompts"
    intake = (prompts / "intake.md").read_text()
    assert "never compute" in intake and "tool result" in intake and "margin" in intake.lower() and "verbatim" in intake
    explain = (prompts / "explain.md").read_text()
    assert "four to eight" in explain.lower() and "only numbers" in explain.lower()
    review = (prompts / "REVIEW.md").read_text()
    for line in ("No caps", "No invented numbers", "No part picking", "Refusals verbatim", "Margins are the user's"):
        assert line in review


def test_executor_rejects_unknown_tools_and_bad_values(engine):
    ex = ToolExecutor(engine)
    assert "unknown tool" in ex.execute("delete_catalogue", {})["error"]
    bad = ex.execute("set_fields", {"payload_kg": -1, "control_system": "radio_fpv"})
    assert "payload_kg" in bad["rejected_fields"] and ex.fields == {}
    assert "missing" in ex.execute("build", {})["error"]
    assert ex.execute("set_fields", {"nonsense": 1})["rejected_fields"] == ["nonsense"]
    assert "no build" in ex.execute("explain_build", {})["error"]
    assert "no profile" in ex.execute("load_profile", {"name": "nope"})["error"]


def test_an_unpriced_build_reaches_the_model_and_the_stand_in_as_unpriced():
    """ENG-159: a build with no priced aircraft part gives the model 'unpriced', never 0, and the stand-in relays it so."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests" / "fixtures"))
    from synthetic_catalogue import synthetic_catalogue

    from rotorforge_engine import Engine, Policy
    from rotorforge_llm.client import _cost_text
    from rotorforge_llm.explain import explanation_input

    cat = synthetic_catalogue()
    cat.listings = {}
    cat.rebuild_summaries()
    b = Engine(cat, Policy()).build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    data = explanation_input(b)
    assert data["cost_aircraft_usd"] == "unpriced" and data["parts_without_a_price"] == len(b.unpriced_parts) > 0
    assert _cost_text(json.loads(b.model_dump_json())) == "unpriced"
    assert _cost_text({"cost_aircraft_usd": 120.0, "unpriced_parts": ["Frame spec"]}) == "$120 for the priced parts, 1 without a price"
