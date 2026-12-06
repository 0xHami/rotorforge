"""Design proposals (LLM-013, DECISIONS.md section 4): a language model writes requests for aircraft the library does not hold.

The model is in front of the engine and nowhere else. `draw` picks, from one seed, the crossings to answer: two parent designs, a
scale and a twist. `propose` asks the model for one request per draw through one tool, `propose_designs`, and `screen` keeps a
proposal only when it sets mission fields and nothing else, is a request the schema accepts with nothing missing, states no number
in its name or purpose that its request does not state, and is no request the library already answers. Each kept proposal asks the
confidence the library's profiles ask. The engine then builds it like any other request; nothing here computes a figure of an
aircraft or names a part.

`StandInProposer` answers the same tool without a model (`--provider fake`): it scales the first parent's request and applies the
twist's fields. It is no language model, and every name and purpose it writes says so. `ExchangeProposer` hands each batch to a
model that is reached through files instead of the API (`--provider exchange`): a Claude Code session, for one, answers
`request-<first>-<last>.json` with `answer-<first>-<last>.json`.
"""
from __future__ import annotations

import json
import random
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from rotorforge_engine import RequirementSet
from rotorforge_engine.designs import CONFIDENCE_KEY, requirement_hash
from rotorforge_engine.schema import schema_for_llm

from .client import FAKE_MODEL, LLMClient, Reply, ToolUse, Usage
from .intake import load_prompt
from .tools import compact_schema
from .validate import collect_numbers, is_allowed, numbers_in

PROPOSE_TOOL = "propose_designs"
# the request fields a proposal may set: what the aircraft is, what it must do, where it works, and the pins that name a class of
# aircraft. Margins, money, quantity and the fields the engine derives are the user's or the engine's, never a proposal's
PROPOSABLE = ("control_system", "layout", "payload_kg", "equipment_kg", "equipment_w", "tether_m", "tether_g_per_m", "tether_power_w", "range_km", "endurance_min",
              "one_way", "return_empty", "cruise_speed_kmh", "wind", "thrust_to_weight", "motor_out_tolerance", "fibre_length_km", "sub_250g", "video_system",
              "needs_gps", "dev_video", "ip_rated", "altitude_m", "temperature_c", "prop_size_in", "cells", "max_dimension_mm", "design_life_flights", "hover_share",
              "precision_landing")
SCALES = (0.25, 0.35, 0.5, 0.7, 1.0, 1.4, 2.0, 2.8, 4.0, 6.0)  # the ladder a draw takes its scale from: a quarter of the first parent to six times it
SCALED_FIELDS = ("payload_kg", "equipment_kg", "equipment_w", "range_km", "endurance_min", "fibre_length_km")  # what the stand-in scales
# a twist: the words the model reads, and the fields the stand-in sets for it
TWISTS: dict[str, tuple[str, dict[str, Any]]] = {
    "none": ("no further condition", {}),
    "hot": ("works on a hot day, 40 degrees C", {"temperature_c": 40.0}),
    "cold": ("works on a cold day, -15 degrees C", {"temperature_c": -15.0}),
    "high": ("works at a site 2500 m above sea level", {"altitude_m": 2500.0}),
    "strong_wind": ("works in strong wind", {"wind": "strong"}),
    "calm": ("works in calm air, indoors or sheltered", {"wind": "calm"}),
    "six_rotors": ("has six rotors", {"layout": "hexa"}),
    "motor_out": ("survives one motor failure", {"layout": "hexa", "motor_out_tolerance": True}),
    "single_flight": ("flies once and is not recovered", {"design_life_flights": 1}),
    "weatherproof": ("is weather resistant", {"ip_rated": True}),
    "gps": ("carries a GPS", {"needs_gps": True}),
    "long_stay": ("stays in the air twice as long as the scale alone asks", {}),
    "far_reach": ("reaches twice as far as the scale alone asks", {}),
}
MAX_NAME_WORDS = 8
_DASHES = re.compile(r"\s*[‒–—―]\s*")


@dataclass(frozen=True)
class Slot:
    """One draw: the crossing a proposal answers."""

    slot: int
    parents: tuple[str, str]
    scale: float
    twist: str

    def for_model(self) -> dict[str, Any]:
        return {"slot": self.slot, "parents": list(self.parents), "scale": self.scale, "twist": TWISTS[self.twist][0]}


@dataclass
class Proposal:
    """A request the model wrote for a draw, with the confidence the library asks added to it."""

    slot: Slot
    name: str
    purpose: str
    requirement: dict[str, Any]  # the fields as the engine is asked: the model's mission fields and the confidence override
    requirement_hash: str


@dataclass
class Screened:
    """What `screen` made of one model reply: the proposals kept and, for every draw that gave none, why."""

    kept: list[Proposal] = field(default_factory=list)
    dropped: list[dict[str, Any]] = field(default_factory=list)  # {slot, parents, scale, twist, name, requirement, outcome: invalid|known|missing, reason}


def draw(pool: Sequence[str], count: int, seed: int, start: int = 0) -> list[Slot]:
    """`count` draws numbered from `start`, each from its own generator seeded by (seed, slot number): the same seed gives the same
    draws whatever the batch size, and a later run with another seed gives others. `pool` is the names of the library's designs and
    verified profiles; two different parents are taken for each draw."""
    if len(pool) < 2:
        raise ValueError("a draw needs a library of two designs or more")
    names = sorted(pool)
    out = []
    for i in range(start, start + count):
        rng = random.Random(f"{seed}:{i}")
        a, b = rng.sample(names, 2)
        out.append(Slot(i, (a, b), rng.choice(SCALES), rng.choice(sorted(TWISTS))))
    return out


def propose_tool() -> dict[str, Any]:
    """The one tool of the proposer: a list of designs, each a slot number, a name, a purpose and a request of the proposable fields,
    with the requirement schema's own types, choices and ranges."""
    schema = schema_for_llm()
    props = {k: v for k, v in schema.get("properties", {}).items() if k in PROPOSABLE}
    design = {"type": "object", "additionalProperties": False, "required": ["slot", "name", "purpose", "requirement"],
              "properties": {"slot": {"type": "integer", "description": "The number of the slot this design answers."},
                             "name": {"type": "string", "description": "A plain descriptive name, two to six words, sentence case."},
                             "purpose": {"type": "string", "description": "One sentence: what the aircraft is for and what it carries."},
                             "requirement": {"type": "object", "additionalProperties": False, "properties": props}}}
    return {"name": PROPOSE_TOOL, "description": "Hand in one proposed design for each slot. The engine builds each request or refuses it with numbers.",
            "input_schema": {"type": "object", "additionalProperties": False, "required": ["designs"], "properties": {"designs": {"type": "array", "items": design}},
                             "$defs": schema.get("$defs", {})}}


def model_input(slots: Sequence[Slot], library: Sequence[Mapping[str, Any]], names_taken: Sequence[str]) -> dict[str, Any]:
    """What the model is given for one batch of draws."""
    return {"library": list(library), "fields": [f for f in compact_schema() if f["name"] in PROPOSABLE], "slots": [s.for_model() for s in slots],
            "names_taken": sorted(names_taken)}


def _clean(text: Any) -> str:
    """A name or purpose as one line: dashes other than hyphens made commas, spaces single."""
    return re.sub(r"\s+", " ", _DASHES.sub(", ", str(text or ""))).strip().strip("\"'")


def _unstated_numbers(text: str, requirement: Mapping[str, Any]) -> list[str]:
    """Numbers a text states that its request does not."""
    pool = collect_numbers(dict(requirement))
    return [lit for lit, value in numbers_in(text) if not is_allowed(lit, value, pool)]


def screen(reply: Reply, slots: Sequence[Slot], confidence: float, known: Mapping[str, str], names_taken: Sequence[str]) -> Screened:
    """The proposals of one reply that stand, and why each other draw gave none. `known` is {requirement hash: name} of every request
    the library and this run already hold; `confidence` is what every proposal asks. A proposal is dropped, with the reason recorded,
    when it names no slot of the batch, sets a field outside `PROPOSABLE`, fails the requirement schema, leaves a needed field out,
    states a number its request does not state, repeats a name, or is a request already held."""
    out = Screened()
    by_slot = {s.slot: s for s in slots}
    taken = {n.lower() for n in names_taken}
    hashes = dict(known)
    answered: set[int] = set()
    calls = [t for t in reply.tool_uses if t.name == PROPOSE_TOOL]
    designs = [d for t in calls for d in (t.input.get("designs") or []) if isinstance(d, Mapping)]
    for d in designs:
        try:
            slot = by_slot.get(int(d.get("slot")))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            slot = None
        if slot is None or slot.slot in answered:
            continue  # an answer to no draw of this batch, or a second answer to one: nothing to record against
        answered.add(slot.slot)
        name, purpose = _clean(d.get("name")), _clean(d.get("purpose"))
        fields = d.get("requirement")
        row = {**asdict(slot), "parents": list(slot.parents), "name": name, "purpose": purpose, "requirement": dict(fields) if isinstance(fields, Mapping) else None}

        def drop(outcome: str, reason: str, row: dict[str, Any] = row) -> None:
            out.dropped.append({**row, "outcome": outcome, "reason": reason})

        if not isinstance(fields, Mapping) or not name or not purpose:
            drop("invalid", "a proposal is a name, a purpose and a request")
            continue
        outside = sorted(k for k in fields if k not in PROPOSABLE)
        if outside:
            drop("invalid", f"sets {', '.join(outside)}: a proposal sets mission fields only")
            continue
        if len(name.split()) > MAX_NAME_WORDS:
            drop("invalid", f"a name of {len(name.split())} words")
            continue
        asked = {**{k: v for k, v in fields.items() if v is not None}, "margin_overrides": {CONFIDENCE_KEY: confidence}}
        try:
            req = RequirementSet.model_validate(asked)
        except ValidationError as e:
            drop("invalid", "; ".join(f"{'.'.join(str(x) for x in err.get('loc', ()))}: {err.get('msg')}" for err in e.errors()))
            continue
        missing = req.missing_fields()
        if missing:
            drop("invalid", "fields missing: " + ", ".join(missing))
            continue
        unstated = _unstated_numbers(f"{name}. {purpose}", fields)
        if unstated:
            drop("invalid", f"its words state {', '.join(unstated)}, which its request does not")
            continue
        if name.lower() in taken:
            drop("known", f"the name is taken: {name}")
            continue
        digest = requirement_hash(req)
        if digest in hashes:
            drop("known", f"the same request as {hashes[digest]}")
            continue
        taken.add(name.lower())
        hashes[digest] = name
        out.kept.append(Proposal(slot, name, purpose if purpose.endswith(".") else purpose + ".", asked, digest))
    for s in slots:
        if s.slot not in answered:
            out.dropped.append({**asdict(s), "parents": list(s.parents), "name": None, "purpose": None, "requirement": None, "outcome": "missing",
                                "reason": "the model handed in no design for this slot"})
    return out


def propose(client: LLMClient, slots: Sequence[Slot], library: Sequence[Mapping[str, Any]], confidence: float, known: Mapping[str, str],
            names_taken: Sequence[str], batch: int = 10, max_tokens: int = 6000) -> tuple[Screened, Usage]:
    """One request for every draw that gives one: the model is asked `batch` draws at a time through `propose_designs`, forced, and
    each reply is screened against what the library and the earlier batches already hold. A failed call drops its batch's draws with
    the error as the reason: a run goes on with the others."""
    total, usage = Screened(), Usage()
    hashes, names = dict(known), list(names_taken)
    tool = propose_tool()
    for i in range(0, len(slots), batch):
        part = list(slots[i:i + batch])
        message = {"role": "user", "content": json.dumps(model_input(part, library, names), default=str)}
        try:
            reply = client.create(load_prompt("propose"), [message], [tool], max_tokens=max_tokens, tool_choice={"type": "tool", "name": PROPOSE_TOOL})
        except Exception as e:  # the network, the key, the provider: recorded against the draws, never raised into the run
            total.dropped += [{**asdict(s), "parents": list(s.parents), "name": None, "purpose": None, "requirement": None, "outcome": "missing",
                               "reason": f"the model call failed: {type(e).__name__}: {e}"} for s in part]
            continue
        usage.add(reply.usage)
        got = screen(reply, part, confidence, hashes, names)
        for p in got.kept:
            hashes[p.requirement_hash] = p.name
            names.append(p.name)
        total.kept += got.kept
        total.dropped += got.dropped
    return total, usage


# ----------------------------------------------------------------------------- the stand-in
def _round_sig(value: float, digits: int = 2) -> float:
    """A figure to two significant digits, as a person states a mission."""
    return float(f"{value:.{digits}g}")


def _letters(n: int) -> str:
    """0 -> a, 25 -> z, 26 -> aa: a slot's number in letters, so a stand-in name states no number its request does not."""
    out, n = "", n + 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(97 + r) + out
    return out


class StandInProposer:
    """Answers `propose_designs` without a model: each draw is its first parent's request with the carried masses, the equipment's
    power, the range, the endurance and the fibre length times the scale, and the twist's fields set where the request allows them.
    It reads nothing of the second parent but its wind. Not a language model: every name and purpose it writes says so."""

    model = FAKE_MODEL

    def __init__(self) -> None:
        self._n = 0

    def create(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]], max_tokens: int = 1500,
               tool_choice: dict[str, Any] | None = None) -> Reply:
        data = json.loads(messages[-1]["content"])
        by_name = {row["name"]: row for row in data.get("library", [])}
        designs = []
        for s in data.get("slots", []):
            first, second = (by_name.get(n, {}) for n in s["parents"])
            fields = {k: v for k, v in (first.get("requirement") or {}).items() if k in PROPOSABLE}
            scale = float(s["scale"])
            for key in SCALED_FIELDS:
                if isinstance(fields.get(key), (int, float)) and fields[key] > 0:
                    fields[key] = _round_sig(fields[key] * scale)
            if "wind" in (second.get("requirement") or {}):
                fields["wind"] = second["requirement"]["wind"]
            twist = next((k for k, (words, _f) in TWISTS.items() if words == s["twist"]), "none")
            fields.update(TWISTS[twist][1])
            if twist == "long_stay" and fields.get("endurance_min"):
                fields["endurance_min"] = _round_sig(fields["endurance_min"] * 2)
            if twist == "far_reach" and fields.get("range_km"):
                fields["range_km"] = _round_sig(fields["range_km"] * 2)
            if fields.get("fibre_length_km") is not None and fields.get("range_km") is not None:
                fields["fibre_length_km"] = max(fields["fibre_length_km"], fields["range_km"])
            designs.append({"slot": s["slot"], "name": f"Stand-in crossing {_letters(int(s['slot']))}",
                            "purpose": "A rule-based stand-in's crossing of two library designs, not written by a language model.", "requirement": fields})
        self._n += 1
        return Reply([ToolUse(f"stand-in-{self._n}", PROPOSE_TOOL, {"designs": designs})], "tool_use", Usage(len(messages[-1]["content"]) // 4, 40 * len(designs), 1))


# ----------------------------------------------------------------------------- a model reached through files
class ExchangeProposer:
    """A model that answers through a directory instead of the API. Each call writes `request-<first>-<last>.json`, named by the
    draws it holds (the system prompt, the model's input, the tool's definition and the name of the file to answer in), and waits
    for `answer-<first>-<last>.json`, the input of the `propose_designs` call: `{"designs": [...]}`. Whoever writes the answers is
    the proposer, a Claude Code session for one, and `model` is the name the caller gives it. A batch of the same draws is given
    the answer it was given before, so an interrupted run resumes without asking the model twice, whichever of its rounds are
    already done. Assumes the answer is written by one writer; a file that does not parse yet is read again. Raises TimeoutError
    when no answer comes within `timeout_s`."""

    def __init__(self, directory: str | Path, model: str, timeout_s: float = 3600.0, poll_s: float = 2.0) -> None:
        self.directory = Path(directory)
        self.model = model
        self.timeout_s = timeout_s
        self.poll_s = poll_s
        self.directory.mkdir(parents=True, exist_ok=True)

    def create(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]], max_tokens: int = 1500,
               tool_choice: dict[str, Any] | None = None) -> Reply:
        given = json.loads(messages[-1]["content"])
        slots = [int(s["slot"]) for s in given.get("slots", [])]
        key = f"{min(slots):04d}-{max(slots):04d}" if slots else "none"
        request, answer = self.directory / f"request-{key}.json", self.directory / f"answer-{key}.json"
        request.write_text(json.dumps({"system": system, "input": given, "tool": tools[0] if tools else None, "answer_file": str(answer)}, indent=1, ensure_ascii=False) + "\n")
        waited = 0.0
        while waited <= self.timeout_s:
            if answer.exists():
                try:
                    data = json.loads(answer.read_text())
                except ValueError:
                    data = None  # still being written
                if isinstance(data, dict) and isinstance(data.get("designs"), list):
                    return Reply([ToolUse(f"exchange-{key}", PROPOSE_TOOL, {"designs": data["designs"]})], "tool_use", Usage(0, 0, 1))
            time.sleep(self.poll_s)
            waited += self.poll_s
        raise TimeoutError(f"no answer in {answer} after {self.timeout_s:g} s")
