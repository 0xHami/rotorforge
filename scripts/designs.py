"""The design library's tool (docs/ENGINE.md, Designs): verify the seeded profiles, generate new designs, draw the pictures.

    python scripts/designs.py verify --verified-by NAME --kind model|contractor|owner      # the 27 profiles on catalog_data/sourced
    python scripts/designs.py check                                                          # the same builds against the library; writes nothing
    python scripts/designs.py generate --count 100 --seed 1 --verified-by NAME --kind KIND   # new designs: a model proposes, the engine builds
    python scripts/designs.py pictures                                                       # the cards and the README pictures, from the records
    python scripts/designs.py status                                                         # what the library holds

`verify` builds every profile of `catalog_data/profiles/` with the saved policy and writes `catalog_data/designs/profiles.json` (what
the engine answers to each, and who checked it) and one record for each profile that builds (`reference/`, `types/`); a record
whose aircraft is the one the library holds keeps its description, and the run names every description it drops. `generate`
draws random crossings of the library's designs, has a language model write a request for each (a name, a purpose, mission fields:
never a margin, a part or a number of the result), builds every request with the engine and keeps the ones that stand at the
confidence the library's profiles ask, each a record under `generated/` naming the model that proposed it, the engine that computed
it and who verified it; the run's report (every proposal with its outcome, the refusals with their numbers) goes to `runs/`.
`--provider fake` runs the same loop on the rule-based stand-in, which is no language model and says so in every record.
`--provider exchange --exchange DIR --proposed-by NAME` hands each batch to a model reached through files: the tool writes
`DIR/request-<first>-<last>.json` (named by the draws it holds) and waits for `DIR/answer-<first>-<last>.json`, so a Claude Code
session can be the proposer without an API key.

Nothing here opens the network but the model call of `generate` on the `anthropic` provider. This is a command line, so it prints.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import multiprocessing
import os
import re
import statistics
import sys
import time
from collections import Counter, deque
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TYPE_FILE = re.compile(r"^t(\d{2})-")
_STATE: dict[str, Any] = {}


def profile_tasks(root: Path = ROOT) -> list[dict]:
    """The seeded profiles as build tasks, in file order: the six reference aircraft, then the 21 foundational types."""
    out = []
    for f in sorted((root / "catalog_data" / "profiles").glob("*.json")):
        data = json.loads(f.read_text())
        out.append({"id": f.stem, "file": f.name, "name": str(data["name"]), "origin": "type" if TYPE_FILE.match(f.name) else "reference", "requirement": dict(data["requirement"])})
    return out


def _engine(root: str):
    """The engine on the sourced catalogue with the saved policy, loaded once in each worker process."""
    if root not in _STATE:
        from rotorforge_engine import Catalogue, Engine, Policy

        base = Path(root)
        cat = Catalogue.load_dir(str(base / "catalog_data" / "sourced"), allow_unsourced=False)
        pol = Policy.load(str(base / "catalog_data" / "policy" / "default.json"))
        _STATE[root] = (cat, pol, Engine(cat, pol))
    return _STATE[root]


def build_task(task: dict) -> dict:
    """One request through the engine on the sourced catalogue: the design record when the build is one the library keeps, else the
    refusal with its numbers, the shortfalls, or the crash. Never raises: a crash is a finding. `task` carries id, name, origin,
    requirement, the verifier (by, kind, on) and, for a generated request, its purpose and lineage."""
    from rotorforge_engine import RequirementSet
    from rotorforge_engine import designs as lib
    from rotorforge_engine.schema import Build

    out: dict[str, Any] = {k: task.get(k) for k in ("id", "file", "name", "origin", "requirement", "purpose", "lineage")}
    t0 = time.time()
    try:
        cat, pol, engine = _engine(task.get("root") or str(ROOT))
        req = RequirementSet(**task["requirement"])
        result = engine.build(req)
        on = dt.date.fromisoformat(task["on"])
        if not isinstance(result, Build):
            near = result.nearest_feasible
            out.update(kind="refusal", constraint=result.constraint, asked=str(result.asked), possible=str(result.possible), reason=result.reason,
                       what_to_relax=[str(x) for x in result.what_to_relax],
                       nearest=None if near is None else {"layout": near.layout, "prop_in": near.prop_in, "cells": near.cells, "auw_g": round(near.auw_g),
                                                          "hover_min": round(near.hover_min, 1), "range_km": round(near.range_km, 2), "confidence": near.confidence})
            if task["origin"] != "generated":
                out["verification"] = lib.profile_verification(task["file"], task["name"], task["origin"], task["requirement"], result, None, cat, pol,
                                                               task["by"], task["kind"], on).model_dump(mode="json")
        else:
            outputs = lib.service_outputs(result, req, cat, pol)
            try:
                record = lib.design_record(task["id"], task["name"], task["origin"], task["requirement"], result, cat, pol,
                                           lib.verification_of(result, pol, task["by"], task["kind"], on), purpose=task.get("purpose"), lineage=task.get("lineage"), outputs=outputs)
            except ValueError as e:
                out.update(kind="short", shortfalls=str(e), confidence=result.confidence.score)
            else:
                out.update(kind="build", record=record.model_dump(mode="json"), confidence=record.confidence["score"], aircraft=lib.aircraft_line(record.aircraft))
                if task["origin"] != "generated":
                    out["verification"] = lib.profile_verification(task["file"], task["name"], task["origin"], task["requirement"], result, record, cat, pol,
                                                                   task["by"], task["kind"], on).model_dump(mode="json")
    except Exception as e:
        import traceback

        out.update(kind="crash", error=f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-3000:])
    out["seconds"] = round(time.time() - t0, 1)
    return out


BUILD_RAMP_S = 45.0  # how long a started build is counted as not having taken its memory yet


def memory_available_gb() -> float | None:
    """The memory the machine can still give out, GB (`MemAvailable` of /proc/meminfo); None where that file is not."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1048576.0
    except OSError:
        pass
    return None


def build_all(tasks: list[dict], workers: int, min_free_gb: float, on_result: Callable[[int, dict], None] | None = None) -> list[dict]:
    """Every task built, at most `workers` at a time; the results in the tasks' order. A wide search holds gigabytes while it runs, so
    each worker process serves one build and is replaced (the memory goes back to the machine), and a further build is started only
    while `min_free_gb` of memory is available: with less, the run waits for a running build to finish. One build always runs, so
    the run never stalls. A worker the system kills is recorded as its tasks' crash and the run goes on with a new pool.
    `on_result(index, result)` is called as each build finishes."""
    results: list[dict | None] = [None] * len(tasks)
    pending = deque(enumerate(tasks))
    context = multiprocessing.get_context("forkserver")  # max_tasks_per_child needs a start method that does not fork the parent
    while pending:
        running: dict[Future, tuple[int, float]] = {}  # the task's index and when it started
        try:
            with ProcessPoolExecutor(max_workers=max(1, workers), mp_context=context, max_tasks_per_child=1) as pool:
                while pending or running:
                    while pending and len(running) < max(1, workers):
                        free, now = memory_available_gb(), time.time()
                        # a build that has just started has not taken its memory yet: each one keeps a further share back
                        young = sum(1 for _i, t0 in running.values() if now - t0 < BUILD_RAMP_S)
                        if running and free is not None and free < min_free_gb * (1 + young):
                            break
                        i, task = pending.popleft()
                        running[pool.submit(build_task, task)] = (i, now)
                    done, _ = wait(running, timeout=3.0, return_when=FIRST_COMPLETED)
                    for future in done:
                        i, _t0 = running.pop(future)
                        results[i] = future.result()
                        if on_result is not None:
                            on_result(i, results[i])  # type: ignore[arg-type]
        except BrokenProcessPool:
            for i, _t0 in running.values():  # the builds that were running when a worker died: the system killed one, out of memory most likely
                t = tasks[i]
                results[i] = {**{k: t.get(k) for k in ("id", "file", "name", "origin", "requirement", "purpose", "lineage")}, "kind": "crash", "seconds": 0.0,
                              "error": "the worker process was killed while this build ran (out of memory, most likely)"}
                if on_result is not None:
                    on_result(i, results[i])  # type: ignore[arg-type]
    return [r for r in results if r is not None]


def outcome_line(r: dict) -> str:
    """One result in one line."""
    head = f"{r['id']}: "
    if r["kind"] == "build":
        return head + f"built. {r['aircraft']}, confidence {r['confidence'] * 100:.1f} %, {r['seconds']:g} s"
    if r["kind"] == "refusal":
        return head + f"refused on {r['constraint']}. Asked: {r['asked']}. Possible: {r['possible']}. {r['seconds']:g} s"
    if r["kind"] == "short":
        return head + f"built, not kept. {r['shortfalls']}"
    return head + f"crashed. {r['error']}"


def stamp(tasks: list[dict], a: argparse.Namespace) -> list[dict]:
    """The tasks with the verifier, the day and the repository they are built in on each."""
    return [{**t, "by": a.verified_by, "kind": a.kind, "on": a.on, "root": str(a.root)} for t in tasks]


def cmd_verify(a: argparse.Namespace) -> int:
    from rotorforge_engine.designs import DesignLibrary, with_description
    from rotorforge_engine.schema.designs import DesignOrigin, DesignRecord, ProfileVerification

    tasks = profile_tasks(Path(a.root))
    if a.only:
        tasks = [t for t in tasks if any(t["id"].startswith(p) for p in a.only.split(","))]
    def said(_i: int, r: dict) -> None:
        sys.stdout.write(outcome_line(r) + "\n")
        sys.stdout.flush()

    results = build_all(stamp(tasks, a), a.workers, a.min_free_gb, said)
    library = DesignLibrary.load(a.out)
    bad = [r for r in results if r["kind"] in ("crash", "short")]
    if bad:
        sys.stdout.write(f"{len(bad)} profiles crashed or built short of the library's checks; nothing was written\n")
        return 1
    if a.only:  # a partial run replaces only the rows it built
        rows = {p.file: p for p in library.profiles}
        rows.update({r["file"]: ProfileVerification.model_validate(r["verification"]) for r in results})
        table = [rows[k] for k in sorted(rows)]
    else:
        table = [ProfileVerification.model_validate(r["verification"]) for r in results]
        built = {r["id"] for r in results if r["kind"] == "build"}
        for old in [d for d in library.designs.values() if d.origin != DesignOrigin.GENERATED and d.id not in built]:
            if old.description:
                sys.stdout.write(f"{old.id}: no longer builds, so its record and its description were removed\n")
            library.remove(old.id)  # a profile that no longer builds keeps no record
    for r in results:
        if r["kind"] == "build":
            # a description is about the aircraft it was written for: kept while the record states that aircraft, else dropped
            record, dropped = with_description(DesignRecord.model_validate(r["record"]), library.designs.get(r["id"]))
            if dropped:
                sys.stdout.write(f"{record.id}: the aircraft changed, so its description was dropped; describe the new build\n")
            library.save(record)
    library.save_profiles(table)
    built_n = sum(1 for p in table if p.outcome == "build")
    sys.stdout.write(f"{built_n} of {len(table)} profiles build at the confidence they ask; verified by {a.verified_by}; written to {a.out}\n")
    return 0


WHO = ("verified_by", "verified_kind", "verified_on")  # who checked an answer is not part of the answer


def differences(library, results: list[dict]) -> list[str]:
    """Where the engine's answers to the seeded profiles today (`results`, of `build_task`) differ from the library's: one line for
    each difference, with both values; none when the library is what the engine says. A profile's row is compared field by field
    (the outcome, the request's hash, the catalogue and policy hashes, the confidence, the aircraft, a refusal's constraint and
    numbers) and a built profile's record by its run id, its parts and its headline figures."""
    rows = {p.file: p.model_dump(mode="json") for p in library.profiles}
    out: list[str] = []
    for r in results:
        name = r["name"]
        if r["kind"] in ("crash", "short"):
            out.append(outcome_line(r))
            continue
        stored = rows.pop(r["file"], None)
        if stored is None:
            out.append(f"{name}: the engine answers it today and the library has no row for it")
            continue
        today = r["verification"]
        for key, value in today.items():
            if key in WHO:
                continue
            same = abs(value - stored[key]) <= 1e-4 if isinstance(value, float) and isinstance(stored[key], float) else value == stored[key]
            if not same:
                out.append(f"{name}: {key} is {value!r} today and {stored[key]!r} in the library")
        if r["kind"] == "build":
            record = library.designs.get(r["id"])
            if record is None:
                out.append(f"{name}: it builds today and the library holds no record of it")
                continue
            new = r["record"]
            if record.computed["run_id"] != new["computed"]["run_id"]:
                out.append(f"{name}: run {new['computed']['run_id']} today and {record.computed['run_id']} in the record")
            if [p["component_id"] for p in record.parts] != [p["component_id"] for p in new["parts"]]:
                out.append(f"{name}: the parts are not the record's")
            for key in ("auw_g", "hover_min", "range_km", "twr_derated", "prop_in", "cells"):
                a, b = float(new["aircraft"][key]), float(record.aircraft[key])
                if abs(a - b) > 1e-3 * max(1.0, abs(b)):
                    out.append(f"{name}: {key} is {a:g} today and {b:g} in the record")
    out += [f"{row['name']}: in the library and no longer a profile" for row in rows.values()]
    return out


def cmd_check(a: argparse.Namespace) -> int:
    from rotorforge_engine.designs import DesignLibrary

    tasks = [{**t, "by": "check", "kind": "model", "on": dt.date.today().isoformat(), "root": str(a.root)} for t in profile_tasks(Path(a.root))]

    def said(_i: int, r: dict) -> None:
        sys.stdout.write(outcome_line(r) + "\n")
        sys.stdout.flush()

    results = build_all(tasks, a.workers, a.min_free_gb, said)
    found = differences(DesignLibrary.load(a.out), results)
    built = sum(1 for r in results if r["kind"] == "build")
    sys.stdout.write(f"{built} of {len(results)} profiles build at the confidence they ask\n")
    for line in found:
        sys.stdout.write(f"differs: {line}\n")
    sys.stdout.write("the library is what the engine says today\n" if not found else f"{len(found)} differences: run `verify` to record today's answers\n")
    return 1 if found else 0


# ----------------------------------------------------------------------------- generate
DESIGN_MODEL = "claude-opus-5-5"  # the proposer's model unless ROTORFORGE_DESIGN_MODEL or --model names another
REFUSAL_ROWS = 30  # the newest refusals of the run the model reads beside the library
GENERATED_ROWS = 30  # the generated designs it reads beside the parents of the round's draws, the newest first; every name is always in names_taken


def asked_by_the_profiles(tasks: list[dict]) -> float:
    """The confidence the seeded profiles ask, which every proposal asks too. They ask one value (DECISIONS.md section 5); a library
    whose profiles disagree has no bar to give a proposal, and that is said."""
    from rotorforge_engine.designs import confidence_asked

    asked = {confidence_asked(t["requirement"]) for t in tasks}
    if len(asked) != 1 or None in asked:
        raise SystemExit(f"the seeded profiles ask {sorted(str(x) for x in asked)}: one confidence is needed for the proposals to ask")
    return float(asked.pop())  # type: ignore[arg-type]


def mission_fields(requirement: dict) -> dict:
    """A request as the model reads it: its mission fields, without the margin overrides no proposal sets."""
    return {k: v for k, v in requirement.items() if k != "margin_overrides"}


def answer_words(r: dict) -> str:
    """The engine's answer to a request, for the model's library table."""
    if r.get("outcome") == "build" or r.get("kind") == "build":
        return f"built: {r['aircraft']}, confidence {float(r['confidence']):.3f}"
    reason = f" Reason: {str(r['reason'])[:260]}" if r.get("reason") else ""
    return f"refused on {r['constraint']}. Asked: {r['asked']}. Possible: {r['possible']}.{reason}"


def library_rows(profiles: list, profile_requirements: dict[str, dict], designs: list, refused: list[dict], parents: set[str]) -> list[dict]:
    """What the model reads, each row a request with the engine's answer: every verified profile, every generated design that is a
    parent of one of the round's draws (a model crosses what it is shown), the newest of the other generated designs and the newest
    refusals of this run, whose numbers show where the catalogue ends."""
    from rotorforge_engine.designs import aircraft_line

    def built(d) -> dict:
        return {"name": d.name, "requirement": mission_fields(d.requirement), "answer": f"built: {aircraft_line(d.aircraft)}, confidence {d.confidence['score']:.3f}"}

    rows = [{"name": p.name, "requirement": mission_fields(profile_requirements[p.name]), "answer": answer_words(p.model_dump(mode="json"))} for p in profiles]
    newest = sorted(designs, key=lambda d: (d.verified().on, d.id), reverse=True)
    rows += [built(d) for d in newest if d.name in parents]
    rows += [built(d) for d in [d for d in newest if d.name not in parents][:GENERATED_ROWS]]
    rows += [{"name": r["name"], "requirement": mission_fields(r["requirement"]), "answer": answer_words(r)} for r in refused[-REFUSAL_ROWS:]]
    return rows


def summarise(proposals: list[dict]) -> dict:
    """The run in numbers: what was proposed, kept and refused, by scale and by constraint, and the span of the aircraft kept."""
    kept = [p for p in proposals if p["outcome"] == "build"]
    by_scale: dict[str, dict[str, int]] = {}
    for p in proposals:
        row = by_scale.setdefault(f"{p['scale']:g}", {"drawn": 0, "kept": 0, "refused": 0})
        row["drawn"] += 1
        row["kept"] += p["outcome"] == "build"
        row["refused"] += p["outcome"] == "refusal"
    out: dict[str, Any] = {"proposed": len(proposals), "kept": len(kept), "outcomes": dict(Counter(p["outcome"] for p in proposals)),
                           "refused_on": dict(Counter(p["constraint"] for p in proposals if p["outcome"] == "refusal").most_common()),
                           "by_scale": dict(sorted(by_scale.items(), key=lambda kv: float(kv[0])))}
    if kept:
        mass = sorted(p["auw_g"] / 1000.0 for p in kept)
        out.update(take_off_mass_kg={"lightest": round(mass[0], 2), "median": round(statistics.median(mass), 2), "heaviest": round(mass[-1], 2)},
                   prop_in={"smallest": min(p["prop_in"] for p in kept), "largest": max(p["prop_in"] for p in kept)},
                   cells=sorted({p["cells"] for p in kept}), layouts=dict(Counter(p["layout"] for p in kept)),
                   distinct_aircraft=len({p["propulsion"] for p in kept}))
    return out


def write_json(path: Path, data: dict) -> None:
    """A JSON file written whole or not at all: to a temporary name beside it, then moved over it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def cmd_generate(a: argparse.Namespace) -> int:
    from rotorforge_engine import Catalogue, Policy
    from rotorforge_engine.designs import RUNS_DIR, DesignLibrary, slug
    from rotorforge_engine.schema.designs import DesignOrigin, DesignRecord
    from rotorforge_llm.client import AnthropicClient, LLMSettings
    from rotorforge_llm.propose import TWISTS, ExchangeProposer, StandInProposer, draw, propose

    library = DesignLibrary.load(a.out)
    profiles = profile_tasks(Path(a.root))
    if not library.profiles:
        raise SystemExit("the library holds no verified profile: run `verify` first, the proposals are drawn from its answers")
    confidence = asked_by_the_profiles(profiles)
    profile_requirements = {t["name"]: t["requirement"] for t in profiles}
    if a.provider == "fake":
        client: Any = StandInProposer()
    elif a.provider == "exchange":
        if not a.exchange or not a.proposed_by:
            raise SystemExit("--provider exchange needs --exchange DIR (where the requests and answers are written) and --proposed-by NAME (the model that answers)")
        client = ExchangeProposer(a.exchange, a.proposed_by, timeout_s=a.timeout)
    else:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise SystemExit("ANTHROPIC_API_KEY is not set: load the environment, or run with --provider fake (the rule-based stand-in, no language model)")
        client = AnthropicClient(LLMSettings(provider="anthropic", model=a.model or os.environ.get("ROTORFORGE_DESIGN_MODEL") or DESIGN_MODEL, api_key=key,
                                             timeout_s=a.timeout, max_retries=2))
    cat = Catalogue.load_dir(str(Path(a.root) / "catalog_data" / "sourced"), allow_unsourced=False)
    pol = Policy.load(str(Path(a.root) / "catalog_data" / "policy" / "default.json"))
    runs = Path(a.out) / RUNS_DIR
    if a.resume:
        run_id = a.resume
        path = runs / f"{run_id}.json"
        if not path.exists():
            raise SystemExit(f"no run {run_id} to resume in {runs}")
        report: dict[str, Any] = json.loads(path.read_text())
        if (report["catalogue_hash"], report["policy_hash"]) != (cat.hash(), pol.hash()):
            raise SystemExit(f"run {run_id} was computed on another catalogue or policy: its answers are not today's, start a new run")
        a.seed, a.count, a.on = report["seed"], report["count"], report["on"]  # a resumed run is the run it was: its draws, its rounds, its batches
        a.batch = int(report.get("batch") or a.batch)
    else:
        run_id, n = f"{a.on}-seed{a.seed}", 1
        while (runs / f"{run_id}.json").exists():
            n += 1
            run_id = f"{a.on}-seed{a.seed}-{n}"
        path = runs / f"{run_id}.json"
        report = {"run": run_id, "on": a.on, "seed": a.seed, "count": a.count, "round": a.round, "batch": a.batch, "provider": a.provider, "proposed_by": client.model,
                  "confidence_asked": confidence, "verified_by": a.verified_by, "verified_kind": a.kind, "catalogue_hash": cat.hash(), "policy_version": pol.version,
                  "policy_hash": pol.hash(), "complete": False, "seconds": 0, "usage": {"input_tokens": 0, "output_tokens": 0, "calls": 0}, "summary": {}, "proposals": []}
    proposals: list[dict] = report["proposals"]
    round_size = int(report.get("round") or a.round)
    t0 = time.time() - float(report.get("seconds") or 0)

    def save() -> None:
        proposals.sort(key=lambda x: x["slot"])
        report["summary"] = summarise(proposals)
        report["seconds"] = round(time.time() - t0)
        write_json(path, report)

    for start in range(0, a.count, round_size):
        size = min(round_size, a.count - start)
        recorded = {p["slot"] for p in proposals}
        if all(slot in recorded for slot in range(start, start + size)):
            continue  # a round an earlier start of this run finished
        # a round reads what it read the first time it ran: the library without the designs this run kept in this round and after it
        later = {d.id for d in library.of_origin(DesignOrigin.GENERATED) if (d.lineage or {}).get("run") == run_id and int((d.lineage or {}).get("slot", -1)) >= start}
        seen = [d for d in library.designs.values() if d.id not in later]
        known = {**{p.requirement_hash: p.name for p in library.profiles}, **{d.requirement_hash: d.name for d in seen}}
        before = [p for p in proposals if p["slot"] < start]
        names = sorted({*known.values(), *(p["name"] for p in before if p.get("name"))})
        parents = sorted({p.name for p in library.profiles} | {d.name for d in seen if d.origin == DesignOrigin.GENERATED})
        slots = draw(parents, size, a.seed, start=start)
        refused = [{**p, "kind": "refusal"} for p in before if p["outcome"] == "refusal"]
        shown = library_rows(library.profiles, profile_requirements, [d for d in seen if d.origin == DesignOrigin.GENERATED], refused, {n for slot in slots for n in slot.parents})
        screened, usage = propose(client, slots, shown, confidence, known, names, batch=a.batch)
        for k in ("input_tokens", "output_tokens", "calls"):
            report["usage"][k] += getattr(usage, k)
        for d in screened.dropped:
            if d["slot"] not in recorded:
                proposals.append({"slot": d["slot"], "parents": d["parents"], "scale": d["scale"], "twist": d["twist"], "name": d["name"], "purpose": d["purpose"],
                                  "requirement": d["requirement"], "outcome": d["outcome"], "reason": d["reason"]})
                sys.stdout.write(f"slot {d['slot']}: {d['outcome']}. {d['reason']}\n")
        save()
        todo = [p for p in screened.kept if p.slot.slot not in recorded]
        tasks = [{"id": f"g-{p.requirement_hash[:8]}-{slug(p.name, 44)}", "name": p.name, "origin": "generated", "requirement": p.requirement, "purpose": p.purpose,
                  "lineage": {"proposed_by": client.model, "provider": a.provider, "parents": list(p.slot.parents), "scale": p.slot.scale, "twist": p.slot.twist,
                              "twist_words": TWISTS[p.slot.twist][0], "seed": a.seed, "slot": p.slot.slot, "run": run_id}} for p in todo]

        def record(i: int, r: dict, todo: list = todo) -> None:
            p = todo[i]
            row: dict[str, Any] = {"slot": p.slot.slot, "parents": list(p.slot.parents), "scale": p.slot.scale, "twist": p.slot.twist, "name": p.name, "purpose": p.purpose,
                                   "requirement": p.requirement, "seconds": r["seconds"]}
            if r["kind"] == "build":
                rec = DesignRecord.model_validate(r["record"])
                library.save(rec)
                roles = rec.selection.get("roles", {})
                row.update(outcome="build", design=rec.id, confidence=rec.confidence["score"], aircraft=r["aircraft"], auw_g=rec.aircraft["auw_g"],
                           prop_in=rec.aircraft["prop_in"], cells=rec.aircraft["cells"], layout=rec.aircraft["layout"],
                           propulsion="|".join(str(x) for x in (rec.aircraft["layout"], roles.get("motor") or roles.get("powertrain"), roles.get("propeller"),
                                                                roles.get("battery"), rec.aircraft["packs_series"])))
            elif r["kind"] == "refusal":
                row.update(outcome="refusal", constraint=r["constraint"], asked=r["asked"], possible=r["possible"], reason=r["reason"], what_to_relax=r["what_to_relax"],
                           nearest=r["nearest"])
            elif r["kind"] == "short":
                row.update(outcome="short", reason=r["shortfalls"], confidence=r["confidence"])
            else:
                row.update(outcome="crash", reason=r["error"], trace=r.get("trace"))
            proposals.append(row)
            save()  # after every build: an interrupted run keeps what it has, and `--resume` goes on from it
            sys.stdout.write(f"slot {row['slot']} {outcome_line({**r, 'id': p.name})}\n")
            sys.stdout.flush()

        build_all(stamp(tasks, a), a.workers, a.min_free_gb, record)
        sys.stdout.write(f"round done: {min(start + size, a.count)} of {a.count} drawn, {report['summary']['kept']} kept\n")
        sys.stdout.flush()
    report["complete"] = True
    save()
    sm = report["summary"]
    sys.stdout.write(f"{sm['proposed']} proposed by {report['proposed_by']}, {sm['kept']} kept at confidence {confidence:g} or more, verified by {report['verified_by']}; "
                     f"outcomes {sm['outcomes']}; refused on {sm['refused_on']}; report {path}\n")
    return 0


def cmd_pictures(a: argparse.Namespace) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import readme_assets

    written = readme_assets.write_all(ROOT)
    kinds = Counter(p.parent.name for p in written)
    sys.stdout.write(f"{len(written)} pictures under {ROOT / 'docs' / 'assets'}: " + ", ".join(f"{n} in {k}" for k, n in sorted(kinds.items())) + "\n")
    changed = readme_assets.write_readme(ROOT)
    sys.stdout.write("README.md: the results block " + ("written again from the records" if changed else "is in step with the records") + "\n")
    return 0


def cmd_status(a: argparse.Namespace) -> int:
    from rotorforge_engine.designs import DesignLibrary, aircraft_line

    library = DesignLibrary.load(a.out)
    for p in library.profiles:
        answer = f"{p.aircraft}, confidence {p.confidence * 100:.1f} %" if p.outcome == "build" and p.confidence is not None else f"refused on {p.constraint}: {p.possible}"
        sys.stdout.write(f"{p.file}: {answer}; verified by {p.verified_by} on {p.verified_on}\n")
    for d in library.of_origin("generated"):
        sys.stdout.write(f"{d.id}: {aircraft_line(d.aircraft)}, confidence {d.confidence['score'] * 100:.1f} %; verified by {d.verified().by} on {d.verified().on}\n")
    by_origin = {o: len(library.of_origin(o)) for o in ("reference", "type", "generated")}
    sys.stdout.write(f"{len(library.designs)} designs: {by_origin['reference']} reference, {by_origin['type']} types, {by_origin['generated']} generated\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=str(ROOT), help="the repository whose catalogue, policy and profiles are read (this one)")
    common.add_argument("--out", help="the library's directory (catalog_data/designs under the root)")
    common.add_argument("--workers", type=int, default=3, help="builds at a time (3)")
    common.add_argument("--min-free-gb", type=float, default=3.0, help="a further build starts only while this much memory is available, GB (3)")
    signed = argparse.ArgumentParser(add_help=False)
    signed.add_argument("--verified-by", required=True, help="who runs the engine and checks its results: a model's name or a person's")
    signed.add_argument("--kind", required=True, choices=["model", "contractor", "owner"], help="what the verifier is")
    signed.add_argument("--on", default=dt.date.today().isoformat(), help="the day of the check, YYYY-MM-DD (today)")
    p = sub.add_parser("verify", parents=[common, signed], help="build every seeded profile and write the verification table and the records")
    p.add_argument("--only", help="file-name prefixes, comma separated (t03,04): the other rows are kept as they are")
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("check", parents=[common], help="build every seeded profile and say where today's answers differ from the library; writes nothing")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("generate", parents=[common, signed], help="draw crossings of the library, have a model write a request for each, build every one")
    p.add_argument("--count", type=int, default=100, help="how many aircraft to propose (100)")
    p.add_argument("--seed", type=int, default=1, help="the seed of the draws (1)")
    p.add_argument("--provider", choices=["anthropic", "exchange", "fake"], default="anthropic",
                   help="anthropic: the model, with ANTHROPIC_API_KEY; exchange: a model that answers request files in --exchange; fake: the rule-based stand-in, no language model")
    p.add_argument("--exchange", help="exchange provider: the directory the requests are written to and the answers read from")
    p.add_argument("--proposed-by", help="exchange provider: the name of the model that writes the answers")
    p.add_argument("--model", help=f"the proposer's model (ROTORFORGE_DESIGN_MODEL, else {DESIGN_MODEL})")
    p.add_argument("--round", type=int, default=25, help="proposals per round: each round reads the answers of the rounds before it (25)")
    p.add_argument("--batch", type=int, default=10, help="draws per model call (10)")
    p.add_argument("--timeout", type=float, default=240.0, help="seconds a model call, or an exchange answer, may take (240)")
    p.add_argument("--resume", metavar="RUN", help="go on with an interrupted run of this name (runs/RUN.json): its seed, count and day are kept, its finished builds are not built again")
    p.set_defaults(fn=cmd_generate)
    p = sub.add_parser("pictures", help="the cards and the README's pictures, from the records (docs/assets/)")
    p.set_defaults(fn=cmd_pictures)
    p = sub.add_parser("status", parents=[common], help="what the library holds")
    p.set_defaults(fn=cmd_status)
    a = ap.parse_args(argv)
    if getattr(a, "root", None) and not getattr(a, "out", None):
        a.out = str(Path(a.root) / "catalog_data" / "designs")
    return int(a.fn(a))


if __name__ == "__main__":
    raise SystemExit(main())
