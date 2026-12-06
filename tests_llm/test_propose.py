"""LLM-013: design proposals. The model writes requests and nothing else; the draw is the seed's; a proposal is kept only when it
sets mission fields alone, is a request the schema accepts with nothing missing, states no number its request does not, and is no
request the library already answers. No test here calls a model: the replies are scripted, or the rule-based stand-in's."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from rotorforge_engine import RequirementSet
from rotorforge_engine.designs import CONFIDENCE_KEY, requirement_hash
from rotorforge_llm import propose as pr
from rotorforge_llm.client import FAKE_MODEL, AnthropicClient, LLMSettings, Reply, ScriptedClient, TextOut, ToolUse, Usage

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = [
    {"name": "Camera quad", "requirement": {"control_system": "gps_autopilot", "equipment_kg": 0.8, "equipment_w": 15, "endurance_min": 30, "range_km": 5, "wind": "moderate"},
     "answer": "built: quad, 17 in, 6S, 3.75 kg, confidence 0.954"},
    {"name": "Fibre scout", "requirement": {"control_system": "fibre_human", "fibre_length_km": 10, "range_km": 10, "wind": "strong"},
     "answer": "built: quad, 8.625 in, 8S, 3.14 kg, confidence 0.947"},
    {"name": "Heavy lifter", "requirement": {"control_system": "gps_autopilot", "layout": "hexa", "payload_kg": 20, "endurance_min": 10, "range_km": 2, "wind": "moderate"},
     "answer": "refused on payload. Asked: 20 kg cargo. Possible: 13.74 kg."},
]
NAMES = [row["name"] for row in LIBRARY]
KNOWN = {requirement_hash({**row["requirement"], "margin_overrides": {CONFIDENCE_KEY: 0.9}}): row["name"] for row in LIBRARY}


def _reply(designs: list[dict]) -> Reply:
    return Reply([ToolUse("t1", pr.PROPOSE_TOOL, {"designs": designs})], "tool_use", Usage(100, 50, 1))


def _design(slot: int, name: str = "Orchard mapper", purpose: str = "Maps an orchard with a multispectral camera.", **fields) -> dict:
    return {"slot": slot, "name": name, "purpose": purpose,
            "requirement": {"control_system": "gps_autopilot", "equipment_kg": 0.4, "endurance_min": 20, "range_km": 2, **fields}}


# ----------------------------------------------------------------------------- the draw
def test_a_draw_is_the_seeds_whatever_the_batch():
    one = pr.draw(NAMES, 12, seed=4)
    assert one == pr.draw(NAMES, 5, seed=4) + pr.draw(NAMES, 7, seed=4, start=5)  # a draw depends on its number and the seed alone
    assert one != pr.draw(NAMES, 12, seed=5)
    assert [s.slot for s in one] == list(range(12))
    for s in one:
        assert len(set(s.parents)) == 2 and set(s.parents) <= set(NAMES) and s.scale in pr.SCALES and s.twist in pr.TWISTS
    assert pr.draw(list(reversed(NAMES)), 12, seed=4) == one  # nor on the order the library is listed in
    assert len({(s.parents, s.scale, s.twist) for s in pr.draw(NAMES, 200, seed=1)}) > 100  # the draws differ from one another
    with pytest.raises(ValueError, match="two designs or more"):
        pr.draw(["only one"], 3, seed=1)


def test_the_model_reads_the_draw_in_words_the_library_and_the_fields_it_may_set():
    slots = pr.draw(NAMES, 3, seed=2)
    given = pr.model_input(slots, LIBRARY, NAMES)
    assert given["library"] == LIBRARY and given["names_taken"] == sorted(NAMES)
    assert [s["slot"] for s in given["slots"]] == [0, 1, 2] and all(s["twist"] == pr.TWISTS[slot.twist][0] for s, slot in zip(given["slots"], slots, strict=True))
    assert {f["name"] for f in given["fields"]} == set(pr.PROPOSABLE)
    assert all(f["description"] for f in given["fields"])  # each with the schema's own meaning


def test_a_proposal_can_set_mission_fields_and_nothing_of_the_users_or_the_engines():
    assert set(pr.PROPOSABLE) <= set(RequirementSet.model_fields)
    for kept_out in ("margin_profile", "margin_overrides", "budget_usd", "budget_scope", "objective", "quantity", "sorties_per_day", "technicians", "reserve_pct",
                     "mission_class", "pack_reused", "gust_ms"):
        assert kept_out not in pr.PROPOSABLE, kept_out
    tool = pr.propose_tool()
    request = tool["input_schema"]["properties"]["designs"]["items"]["properties"]["requirement"]
    assert tool["name"] == pr.PROPOSE_TOOL and set(request["properties"]) == set(pr.PROPOSABLE) and request["additionalProperties"] is False
    assert "ControlSystem" in tool["input_schema"]["$defs"]  # the schema's own choices and ranges, never a copy
    assert request["properties"]["payload_kg"]["minimum"] == 0


# ----------------------------------------------------------------------------- the screen
def test_a_proposal_that_stands_asks_the_librarys_confidence_and_keeps_its_draw():
    slots = pr.draw(NAMES, 2, seed=3)
    got = pr.screen(_reply([_design(0), _design(1, "Canal inspector", "Follows a canal with a thermal camera, in strong wind.", wind="strong")]), slots, 0.9, KNOWN, NAMES)
    assert got.dropped == [] and [p.name for p in got.kept] == ["Orchard mapper", "Canal inspector"]
    first = got.kept[0]
    assert first.slot == slots[0] and first.requirement["margin_overrides"] == {CONFIDENCE_KEY: 0.9} and first.requirement["equipment_kg"] == 0.4
    assert first.requirement_hash == requirement_hash(first.requirement) and first.purpose.endswith(".")
    RequirementSet(**first.requirement)  # a request the engine takes as it is


@pytest.mark.parametrize(("design", "outcome", "reason"), [
    (_design(0, margin_overrides={"min_twr_moderate": 1.2}), "invalid", "sets margin_overrides: a proposal sets mission fields only"),
    (_design(0, budget_usd=500, quantity=20), "invalid", "sets budget_usd, quantity: a proposal sets mission fields only"),
    (_design(0, payload_kg=-2), "invalid", "payload_kg: Input should be greater than or equal to 0"),
    (_design(0, wind="hurricane"), "invalid", "wind: Input should be 'calm', 'moderate' or 'strong'"),
    (_design(0, control_system="fibre_human"), "invalid", "fields missing: fibre_length_km"),
    (_design(0, video_system="none", control_system="radio_fpv"), "invalid", "video_system none is for a GPS autopilot aircraft"),
    (_design(0, purpose="Maps an orchard for 45 minutes."), "invalid", "its words state 45, which its request does not"),
    (_design(0, name="A very long name that goes on and on and on"), "invalid", "a name of 11 words"),
    (_design(0, name="camera QUAD"), "known", "the name is taken: camera QUAD"),
    ({"slot": 0, "name": "New name", "purpose": "The camera quad again.", "requirement": dict(LIBRARY[0]["requirement"])}, "known", "the same request as Camera quad"),
    ({"slot": 0, "name": "", "purpose": "Nameless.", "requirement": {}}, "invalid", "a proposal is a name, a purpose and a request"),
    ({"slot": 0, "name": "No request", "purpose": "Has none.", "requirement": "a quad"}, "invalid", "a proposal is a name, a purpose and a request"),
])
def test_a_proposal_that_does_not_stand_is_dropped_with_its_reason(design, outcome, reason):
    slots = pr.draw(NAMES, 1, seed=3)
    got = pr.screen(_reply([design]), slots, 0.9, KNOWN, NAMES)
    assert got.kept == [] and len(got.dropped) == 1
    row = got.dropped[0]
    assert row["outcome"] == outcome and reason in row["reason"], row["reason"]
    assert (row["slot"], row["parents"], row["scale"], row["twist"]) == (0, list(slots[0].parents), slots[0].scale, slots[0].twist)  # the draw is kept with the reason


def test_a_number_in_the_words_is_a_number_of_the_request():
    slots = pr.draw(NAMES, 1, seed=3)
    said = _design(0, name="Orchard mapper 20", purpose="Carries a 400 g camera for 20 minutes out to 2 km at 1500 m.", altitude_m=1500)
    assert [p.name for p in pr.screen(_reply([said]), slots, 0.9, KNOWN, NAMES).kept] == ["Orchard mapper 20"]  # 0.4 kg said as 400 g is no new number


def test_dashes_become_commas_and_a_slot_is_answered_once():
    slots = pr.draw(NAMES, 2, seed=3)
    reply = _reply([_design(0, purpose="Maps an orchard — with a multispectral camera"), _design(0, "Second answer", "To the same slot."),
                    _design(7, "No such slot", "Answers nothing."), "not a design"])
    got = pr.screen(reply, slots, 0.9, KNOWN, NAMES)
    assert [p.purpose for p in got.kept] == ["Maps an orchard, with a multispectral camera."]
    assert [(d["slot"], d["outcome"], d["reason"]) for d in got.dropped] == [(1, "missing", "the model handed in no design for this slot")]


def test_a_reply_without_the_tool_call_answers_no_slot():
    slots = pr.draw(NAMES, 2, seed=3)
    got = pr.screen(Reply([TextOut("Here are two ideas...")]), slots, 0.9, KNOWN, NAMES)
    assert got.kept == [] and [d["outcome"] for d in got.dropped] == ["missing", "missing"]


# ----------------------------------------------------------------------------- the loop
def test_propose_asks_the_model_a_batch_at_a_time_through_the_forced_tool_and_remembers_what_it_kept():
    slots = pr.draw(NAMES, 3, seed=3)
    seen: list[dict] = []

    def answer(system, messages, tools):
        given = json.loads(messages[-1]["content"])
        seen.append({"system": system, "given": given, "tools": tools})
        # the second batch repeats the first batch's request under a new name, and its name under a new request
        if len(seen) == 1:
            return _reply([_design(s["slot"], f"Orchard mapper {'ab'[i]}", range_km=2 + i) for i, s in enumerate(given["slots"])])
        return _reply([_design(given["slots"][0]["slot"], "Copy of the first", range_km=2)])

    client = ScriptedClient([answer, answer])
    got, usage = pr.propose(client, slots, LIBRARY, 0.9, KNOWN, NAMES, batch=2)
    assert len(seen) == 2 and [len(c["given"]["slots"]) for c in seen] == [2, 1]
    assert seen[0]["system"] == (ROOT / "rotorforge_llm" / "prompts" / "propose.md").read_text() and [t["name"] for t in seen[0]["tools"]] == [pr.PROPOSE_TOOL]
    assert "Orchard mapper a" in seen[1]["given"]["names_taken"]  # the later batch is told the names the earlier one took
    assert [p.name for p in got.kept] == ["Orchard mapper a", "Orchard mapper b"]
    assert [(d["outcome"], d["reason"]) for d in got.dropped] == [("known", "the same request as Orchard mapper a")]
    assert (usage.calls, usage.input_tokens, usage.output_tokens) == (2, 200, 100)


def test_a_failed_call_drops_its_draws_and_the_run_goes_on():
    slots = pr.draw(NAMES, 2, seed=3)

    def boom(system, messages, tools):
        raise TimeoutError("no answer")

    got, usage = pr.propose(ScriptedClient([boom, lambda s, m, t: _reply([_design(1)])]), slots, LIBRARY, 0.9, KNOWN, NAMES, batch=1)
    assert [p.slot.slot for p in got.kept] == [1] and usage.calls == 1
    assert [(d["slot"], d["outcome"], d["reason"]) for d in got.dropped] == [(0, "missing", "the model call failed: TimeoutError: no answer")]


def test_the_anthropic_client_forces_the_tool_it_is_told_to():
    client = AnthropicClient(LLMSettings(provider="anthropic", api_key="sk-test-not-a-key"))  # constructed, never called: its transport is replaced
    sent: dict = {}

    class Messages:
        def create(self, **kwargs):
            sent.update(kwargs)
            return type("R", (), {"content": [], "stop_reason": "tool_use", "usage": type("U", (), {"input_tokens": 3, "output_tokens": 2})()})()

    client._client = type("C", (), {"messages": Messages()})()
    choice = {"type": "tool", "name": pr.PROPOSE_TOOL}
    client.create("system", [{"role": "user", "content": "{}"}], [pr.propose_tool()], max_tokens=10, tool_choice=choice)
    assert sent["tool_choice"] == choice and sent["tools"][0]["name"] == pr.PROPOSE_TOOL and sent["max_tokens"] == 10
    sent.clear()
    client.create("system", [{"role": "user", "content": "hello"}], [], tool_choice=choice)
    assert "tool_choice" not in sent and "tools" not in sent  # a tool is forced only where one is given


# ----------------------------------------------------------------------------- the stand-in and the exchange
def test_the_stand_in_scales_its_first_parent_and_says_it_is_no_language_model():
    slots = [pr.Slot(0, ("Camera quad", "Fibre scout"), 2.0, "hot"), pr.Slot(27, ("Fibre scout", "Camera quad"), 0.5, "far_reach"),
             pr.Slot(2, ("Heavy lifter", "Camera quad"), 0.25, "long_stay")]
    client = pr.StandInProposer()
    got, usage = pr.propose(client, slots, LIBRARY, 0.9, KNOWN, NAMES)
    assert client.model == FAKE_MODEL and usage.calls == 1 and got.dropped == []
    quad, fibre, lifter = (p.requirement for p in got.kept)
    # the carried mass, its power, the range and the endurance times the scale; the second parent's wind; the twist's field
    assert (quad["equipment_kg"], quad["equipment_w"], quad["endurance_min"], quad["range_km"]) == (1.6, 30.0, 60.0, 10.0)
    assert quad["wind"] == "strong" and quad["temperature_c"] == 40.0
    assert (fibre["range_km"], fibre["fibre_length_km"]) == (10.0, 10.0)  # half, then twice as far: the spool never shorter than the reach
    assert (lifter["payload_kg"], lifter["endurance_min"], lifter["layout"]) == (5.0, 5.0, "hexa")  # a quarter, then twice as long
    assert [p.name for p in got.kept] == ["Stand-in crossing a", "Stand-in crossing ab", "Stand-in crossing c"]  # a name states no number its request does not
    assert all("not written by a language model" in p.purpose for p in got.kept)


def test_the_exchange_hands_a_batch_to_whoever_answers_its_files(tmp_path):
    slots = pr.draw(NAMES, 2, seed=3)
    client = pr.ExchangeProposer(tmp_path / "exchange", "a-session-model", timeout_s=20, poll_s=0.05)

    def answer_when_asked() -> None:
        request = tmp_path / "exchange" / "request-0000-0001.json"  # named by the draws it holds
        while not request.exists():
            threading.Event().wait(0.02)
        asked = json.loads(request.read_text())
        assert asked["system"].startswith("You propose new aircraft") and asked["tool"]["name"] == pr.PROPOSE_TOOL and [s["slot"] for s in asked["input"]["slots"]] == [0, 1]
        half = Path(asked["answer_file"])
        half.write_text('{"designs": [')  # a file still being written is read again, never taken
        threading.Event().wait(0.2)
        half.write_text(json.dumps({"designs": [_design(0), _design(1, "Canal inspector", "Follows a canal with a thermal camera.", wind="strong")]}))

    writer = threading.Thread(target=answer_when_asked)
    writer.start()
    got, usage = pr.propose(client, slots, LIBRARY, 0.9, KNOWN, NAMES, batch=25)
    writer.join()
    assert client.model == "a-session-model" and usage.calls == 1 and [p.name for p in got.kept] == ["Orchard mapper", "Canal inspector"]
    # a run started again on the same directory is given the answer it was given before: nobody is asked twice
    again, _usage = pr.propose(pr.ExchangeProposer(tmp_path / "exchange", "a-session-model", timeout_s=1, poll_s=0.05), slots, LIBRARY, 0.9, KNOWN, NAMES, batch=25)
    assert [p.requirement for p in again.kept] == [p.requirement for p in got.kept]


def test_an_exchange_nobody_answers_times_out_and_the_draws_are_dropped(tmp_path):
    got, _usage = pr.propose(pr.ExchangeProposer(tmp_path, "nobody", timeout_s=0.2, poll_s=0.05), pr.draw(NAMES, 1, seed=3), LIBRARY, 0.9, KNOWN, NAMES)
    assert got.kept == [] and "the model call failed: TimeoutError: no answer in" in got.dropped[0]["reason"]


# ----------------------------------------------------------------------------- the prompt
def test_the_proposers_prompt_keeps_the_model_in_front_of_the_engine_and_is_on_the_review_list():
    prompts = ROOT / "rotorforge_llm" / "prompts"
    prompt = (prompts / "propose.md").read_text()
    for said in ("never compute performance", "never pick a part", "Requests only", "no margin, budget, objective or quantity", "Never name a part, a brand or a product",
                 "The answers in `library` are the engine's", "the engine decides, not you", "A number in the name or the purpose is a number of the request",
                 f"Call `{pr.PROPOSE_TOOL}` once"):
        assert said in prompt, said
    for cap in ("at most", "no more than", "do not exceed", "limit the", "stay under", "stay inside", "safety margin"):
        assert cap not in prompt.lower(), cap  # no caps: the prompt never tells the model to hold a size, a mass or a range down
    review = (prompts / "REVIEW.md").read_text()
    assert "propose.md" in review and "propose.screen" in review


def test_an_exchange_answers_a_batch_by_its_draws_whichever_batches_were_asked_before(tmp_path):
    """A resumed run asks only the rounds it has not finished: the answer a batch gets is the one written for its own draws, never the
    next one in order (a run resumed from its third round was once handed its first round's answer)."""
    slots = pr.draw(NAMES, 4, seed=3)
    first, second = slots[:2], slots[2:]
    (tmp_path / "answer-0000-0001.json").write_text(json.dumps({"designs": [_design(0), _design(1, "Canal inspector", "Follows a canal.", wind="strong")]}))
    (tmp_path / "answer-0002-0003.json").write_text(json.dumps({"designs": [_design(2, "Quarry mapper", "Maps a quarry.", range_km=3), _design(3, "Dyke walker", "Walks a dyke.", range_km=4)]}))
    late, _usage = pr.propose(pr.ExchangeProposer(tmp_path, "a-session-model", timeout_s=1, poll_s=0.05), second, LIBRARY, 0.9, KNOWN, NAMES, batch=2)
    assert [(p.slot.slot, p.name) for p in late.kept] == [(2, "Quarry mapper"), (3, "Dyke walker")] and late.dropped == []
    assert sorted(f.name for f in tmp_path.glob("request-*.json")) == ["request-0002-0003.json"]
    early, _usage = pr.propose(pr.ExchangeProposer(tmp_path, "a-session-model", timeout_s=1, poll_s=0.05), first, LIBRARY, 0.9, KNOWN, NAMES, batch=2)
    assert [(p.slot.slot, p.name) for p in early.kept] == [(0, "Orchard mapper"), (1, "Canal inspector")]
