"""The design library (DECISIONS.md section 5, docs/ENGINE.md): a build made into a design record, what keeps a build out of the
library, and the records on disk under `catalog_data/designs/`.

A design is a request and the aircraft the engine built for it, kept only when the build stands at the confidence the request asks
(its `confidence_refuse_below` override) with no failed proof, every requirement check met, every service output and the workshop
list made, and a mass table that adds up, with the cargo, to its take-off mass. Each record names what computed it and who verified it. Nothing here
proposes a request or changes a figure: the engine's result is copied, and the only thing a verifier adds is a verification. A
person may describe a reference or type design; the description is carried to a recomputation only while the record states the
same aircraft (`with_description`).
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

from .catalog.store import Catalogue
from .policy import Policy
from .schema import Build, ProofState, Refusal, RequirementSet
from .schema.designs import DesignOrigin, DesignRecord, ProfileVerification, Verification, VerifierKind
from .version import __version__

CONFIDENCE_KEY = "confidence_refuse_below"  # the margin override through which a request asks its confidence
ORIGIN_DIRS = {DesignOrigin.REFERENCE: "reference", DesignOrigin.TYPE: "types", DesignOrigin.GENERATED: "generated"}
PROFILES_FILE = "profiles.json"
RUNS_DIR = "runs"
MASS_TOLERANCE_G = 1.0  # rounding of the mass table's lines, not a margin: its lines are stored to a tenth of a gram
MAY_BE_EMPTY = ("printed parts",)  # outputs whose empty list is an answer: nothing of this build is printed
DRAWN_APART = ("arm_", "motor_", "prop_")  # placement items the geometry block does not list: the rotor count and the wheelbase give them
LISTING_FIELDS = ("unit_price_usd", "store", "url")  # a part's listing: it moves with the stores while the aircraft stays the same
UNSTATED = {"computed", "verifications", "description", "cost", "workshop"}  # what no description quotes: who computed and checked, prices


def requirement_fields(requirement: Mapping[str, Any] | RequirementSet) -> RequirementSet:
    """The request as the engine reads it."""
    return requirement if isinstance(requirement, RequirementSet) else RequirementSet.model_validate(dict(requirement))


def requirement_hash(requirement: Mapping[str, Any] | RequirementSet) -> str:
    """16 hex naming a request: the sha256 of the fields that differ from the schema's defaults, as canonical JSON. A field typed at
    its default and a field left out are one request, and a field the schema gains later with a default moves no hash."""
    req = requirement_fields(requirement)
    canon = json.dumps(req.model_dump(mode="json", exclude_defaults=True), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()[:16]


def confidence_asked(requirement: Mapping[str, Any] | RequirementSet) -> float | None:
    """The confidence a request asks, 0 to 1: its `confidence_refuse_below` margin override; None when it asks none."""
    overrides = requirement.margin_overrides if isinstance(requirement, RequirementSet) else (requirement.get("margin_overrides") or {})
    value = overrides.get(CONFIDENCE_KEY)
    return None if value is None else float(value)


def slug(text: str, limit: int = 56) -> str:
    """A file-name slug: lower-case words joined by hyphens, cut at a word."""
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return words if len(words) <= limit else words[:limit].rsplit("-", 1)[0]


def _tidy(value: Any) -> Any:
    """The same structure with every float to four decimals: a record is read and compared by people, and the last bits of a float
    are the platform's."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, Mapping):
        return {k: _tidy(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_tidy(v) for v in value]
    return value


# ----------------------------------------------------------------------------- the service's outputs of a build
def service_outputs(build: Build, req: RequirementSet, cat: Catalogue, pol: Policy) -> dict[str, str]:
    """Every output the service gives of a build, made as its routes make them (`rotorforge_api/routes/outputs.py`): the parts list,
    the firmware sets with the bench steps, the wiring list and its drawing, the guide in Markdown and HTML, the placement drawings,
    the 3D scene and its page, the printed parts and the explanation. Each is 'ok', 'empty' or the error it raised: a crash is a
    finding, never raised. The printed parts are made when their list is made: a build on a catalogue frame with nothing to mount
    needs none, and an empty list is that answer."""
    from .outputs import (
        SparesPolicy,
        ardupilot_params,
        bench_steps,
        betaflight_cli,
        bom,
        explain_build,
        firmware_params,
        guide_html,
        guide_markdown,
        html_page,
        placement,
        placement_svg,
        planned_parts,
        scene_from_build,
        wiring,
        wiring_svg,
    )

    makers = {
        "parts list": lambda: bom(build, req.quantity, SparesPolicy(sorties_per_day=req.sorties_per_day)),
        "firmware": lambda: (firmware_params(build, req, cat, pol), ardupilot_params(build, req, cat, pol), betaflight_cli(build, req, cat, pol), bench_steps(build, req)),
        "wiring": lambda: wiring_svg(wiring(build, req, pol, cat)),
        "guide": lambda: guide_html(guide_markdown(build, req, pol, cat, req.quantity)),
        "placement": lambda: [placement_svg(placement(build, req, cat, pol), view) for view in ("top", "side")],
        "visual": lambda: html_page(scene_from_build(build, req, cat, pol)),
        "printed parts": lambda: [s.as_dict() for s in planned_parts(build, req, cat, pol)],
        "explanation": lambda: explain_build(build),
    }
    out: dict[str, str] = {}
    for name, make in makers.items():
        try:
            made = make()
            out[name] = "ok" if made or (name in MAY_BE_EMPTY and made is not None) else "empty"
        except Exception as e:
            out[name] = f"{type(e).__name__}: {e}"
    return out


# ----------------------------------------------------------------------------- what keeps a build out of the library
def shortfalls(build: Build, asked: float | None, outputs: Mapping[str, str], workshop_lines: int) -> list[str]:
    """What keeps a build out of the library, each with its numbers; empty when the build is kept. `asked` is the confidence the
    request asks (None: the request asks none, and a design states the confidence it was built to)."""
    out: list[str] = []
    score = build.confidence.score
    if asked is None:
        out.append(f"the request asks no confidence ({CONFIDENCE_KEY} in its margin overrides), and a design states the confidence it was built to")
    elif score < asked:
        out.append(f"confidence {score:.4f} is under the {asked:g} the request asks")
    failed = [p.interface for p in build.proofs if p.state == ProofState.FAIL]
    if failed:
        out.append("failed proofs: " + ", ".join(failed))
    unmet = [str(c.get("check")) for c in build.requirement_checks if not c.get("ok") and not c.get("unverified")]
    if unmet:
        out.append("requirement checks not met: " + ", ".join(unmet))
    bad = [f"{name} ({state})" for name, state in outputs.items() if state != "ok"]
    if bad or not outputs:
        out.append("service outputs not made: " + (", ".join(bad) or "none was asked"))
    if workshop_lines <= 0:
        out.append("no workshop list")
    p = build.performance  # the mass table itemises the aircraft; the cargo is the request's and is carried on top of it
    total = sum(m.mass_g for m in build.mass_table) + p.cargo_g
    if abs(total - p.auw_g) > MASS_TOLERANCE_G:
        out.append(f"the mass table and the cargo add up to {total:.1f} g against a take-off mass of {p.auw_g:.1f} g")
    return out


# ----------------------------------------------------------------------------- a build made into a record
def aircraft_line(aircraft: Mapping[str, Any]) -> str:
    """The aircraft in one line: layout, propeller, cells, take-off mass."""
    series = f" ({aircraft['packs_series']} batteries in series)" if (aircraft.get("packs_series") or 1) > 1 else ""
    return f"{aircraft['layout']}, {aircraft['prop_in']:g} in, {aircraft['cells']}S{series}, {aircraft['auw_g'] / 1000:.2f} kg"


def _part_name(build: Build, *roles: str) -> str | None:
    return next((p.name for role in roles for p in build.parts if p.role == role), None)


def _aircraft(build: Build) -> dict[str, Any]:
    p = build.performance
    return {
        "layout": str(build.layout), "rotors": p.rotors, "prop_in": p.prop_in, "cells": p.cells, "packs_series": p.packs_series, "pack_wh": p.pack_wh,
        "auw_g": p.auw_g, "empty_g": p.empty_g, "cargo_g": p.cargo_g, "wheelbase_mm": p.wheelbase_mm, "overall_diameter_mm": p.overall_diameter_mm,
        "hover_min": p.hover_min, "range_km": p.range_km, "twr_derated": p.twr_derated, "twr_published": p.twr_published, "tethered": p.tethered,
        "firmware": build.firmware, "frame_is_specification": bool(build.selection and build.selection.get("frame_spec")),
        "motor": _part_name(build, "motor", "powertrain"), "propeller": _part_name(build, "propeller", "powertrain"), "battery": _part_name(build, "battery"),
    }


def _geometry(build: Build, req: RequirementSet, cat: Catalogue, pol: Policy) -> dict[str, Any]:
    """Where the parts sit, from the placement the drawings and the 3D view are made of. Arms, motors and propeller discs follow from
    the rotor count and the wheelbase (an X layout, no arm straight ahead) and are not listed one by one."""
    from .outputs import placement

    pl = placement(build, req, cat, pol)
    motor = pl.by_id("motor_1")
    return {
        "rotors": pl.rotors, "wheelbase_mm": pl.wheelbase_mm, "arm_length_mm": pl.arm_length_mm, "prop_diameter_mm": pl.prop_diameter_mm,
        "overall_diameter_mm": pl.overall_diameter_mm, "plate_mm": pl.plate_mm, "motor_diameter_mm": motor.size[0] if motor else None,
        "cg": {"takeoff_mm": pl.cg.x_takeoff_mm, "end_mm": pl.cg.x_end_mm, "envelope_mm": pl.cg.envelope_mm, "inside": pl.cg.inside},
        "items": [{"id": it.id, "role": it.role, "shape": it.shape, "size": list(it.size), "pos": list(it.pos)} for it in pl.items if not it.id.startswith(DRAWN_APART)],
    }


def _workshop(build: Build, req: RequirementSet, cat: Catalogue, pol: Policy) -> dict[str, Any]:
    from .outputs.workshop import workshop

    ws = workshop([(build, req)], pol, cat, quantity=req.quantity, technicians=req.technicians)
    return {"lines": ws.totals["lines"], "must": sum(1 for line in ws.lines if line.priority == "must"), "priced": sum(1 for line in ws.lines if line.line_usd is not None),
            "usd": ws.totals["usd"] if any(line.line_usd is not None for line in ws.lines) else None}


def verification_method(build: Build, pol: Policy) -> str:
    """What a verifier who ran the engine and checked its result has checked, with what computed it."""
    run = build.run
    on = f"catalogue {run.catalogue_hash}, policy version {pol.version} ({pol.hash()}), Monte Carlo seed {run.seed}" if run else f"policy version {pol.version} ({pol.hash()})"
    return (f"Built by rotorforge_engine {__version__} on the sourced catalogue ({on}). The confidence is the engine's Monte Carlo pass fraction over "
            f"{build.confidence.samples:,} samples. Checked on the result: no failed compatibility proof, every requirement check met, every service output and "
            f"the workshop list made, the mass table and the cargo adding up to the take-off mass.")


def verification_of(build: Build, pol: Policy, by: str, kind: VerifierKind | str, on: date) -> Verification:
    """The verification of a verifier who ran the engine and checked what it returned: the confidence is the engine's own."""
    return Verification(by=by, kind=VerifierKind(kind), on=on, confidence=round(build.confidence.score, 4), method=verification_method(build, pol))


def design_record(design_id: str, name: str, origin: DesignOrigin | str, requirement: Mapping[str, Any], build: Build, cat: Catalogue, pol: Policy,
                  verification: Verification, purpose: str | None = None, lineage: Mapping[str, Any] | None = None,
                  outputs: Mapping[str, str] | None = None, description: str | None = None) -> DesignRecord:
    """A build made into a design record. Assumes `build` is what `Engine(cat, pol).build` returned for `requirement`, and that a
    `description` given was written about this build. Raises ValueError naming every shortfall when the build is not one the
    library keeps (`shortfalls`): a record is never written of a build under the confidence its request asks."""
    req = requirement_fields(requirement)
    made = dict(outputs) if outputs is not None else service_outputs(build, req, cat, pol)
    ws = _workshop(build, req, cat, pol)
    asked = confidence_asked(requirement)
    short = shortfalls(build, asked, made, ws["lines"])
    if short:
        raise ValueError(f"{name}: not a design the library keeps: " + "; ".join(short))
    states: dict[str, int] = {}
    for proof in build.proofs:
        states[proof.state.value] = states.get(proof.state.value, 0) + 1
    c = build.confidence
    run = build.run
    return DesignRecord(
        id=design_id, name=name, origin=DesignOrigin(origin), purpose=purpose, description=description, lineage=dict(lineage) if lineage else None,
        requirement=dict(requirement), requirement_hash=requirement_hash(req), confidence_asked=float(asked or 0.0),
        aircraft=_tidy(_aircraft(build)), performance=_tidy(build.performance.model_dump(mode="json")), geometry=_tidy(_geometry(build, req, cat, pol)),
        parts=[_tidy({"role": p.role, "component_id": p.component_id, "name": p.name, "quantity": p.quantity, "bucket": p.bucket,
                      "unit_price_usd": p.unit_price_usd, "store": p.store, "url": p.url}) for p in build.parts],
        mass_table=[_tidy(m.model_dump(mode="json")) for m in build.mass_table],
        checks=[_tidy(dict(k)) for k in build.requirement_checks],
        proofs={**states, "to_check": [{"interface": p.interface, "state": p.state.value, "requirement": p.requirement, "chosen": p.chosen, "result": p.result, "note": p.margin}
                                       for p in build.proofs if p.state != ProofState.OK]},
        confidence=_tidy({"score": c.score, "samples": c.samples, "pass_fraction_by_check": c.pass_fraction_by_check, "dominant_inputs": c.dominant_inputs,
                          "sigma_margin_by_check": c.sigma_margin_by_check}),
        cost=_tidy({"aircraft_usd": build.cost_aircraft_usd, "ground_kit_usd": build.cost_ground_kit_usd, "fleet_usd": build.cost_fleet_usd,
                    "unpriced_parts": len(build.unpriced_parts)}),
        workshop=_tidy(ws), outputs=made, selection=dict(build.selection or {}),
        computed={"engine_version": __version__, "policy_version": pol.version, "policy_hash": pol.hash(), "catalogue_hash": run.catalogue_hash if run else cat.hash(),
                  "seed": run.seed if run else pol.monte_carlo_seed, "run_id": run.run_id if run else None},
        verifications=[verification])


def stated_aircraft(record: DesignRecord) -> dict[str, Any]:
    """What a record states about its aircraft, the part a description may quote: the whole record but what computed and verified it,
    its description, its cost and workshop totals, and each part's listing (price, store, link), which move with the stores."""
    data = record.model_dump(mode="json", exclude=UNSTATED)
    data["parts"] = [{k: v for k, v in p.items() if k not in LISTING_FIELDS} for p in data["parts"]]
    return data


def with_description(record: DesignRecord, earlier: DesignRecord | None) -> tuple[DesignRecord, bool]:
    """`record` with the description of `earlier` (the record it replaces) when both state the same aircraft, and whether a
    description was dropped. Assumes the description was written about `earlier`'s aircraft: carried to an aircraft that changed,
    it would describe one the record no longer holds."""
    if earlier is None or not earlier.description:
        return record, False
    if stated_aircraft(earlier) == stated_aircraft(record):
        return record.model_copy(update={"description": earlier.description}), False
    return record.model_copy(update={"description": None}), True


def profile_verification(file: str, name: str, origin: DesignOrigin | str, requirement: Mapping[str, Any], result: Build | Refusal, record: DesignRecord | None,
                         cat: Catalogue, pol: Policy, by: str, kind: VerifierKind | str, on: date) -> ProfileVerification:
    """What the engine answered to a seeded profile on `cat` under `pol`, and who checked it. A build names its design record; a
    refusal carries its constraint and its numbers."""
    asked = confidence_asked(requirement)
    common: dict[str, Any] = {"file": file, "name": name, "origin": DesignOrigin(origin), "requirement_hash": requirement_hash(requirement), "confidence_asked": float(asked or 0.0),
                              "catalogue_hash": cat.hash(), "policy_hash": pol.hash(), "verified_by": by, "verified_kind": VerifierKind(kind), "verified_on": on}
    if isinstance(result, Build):
        if record is None:
            raise ValueError(f"{name}: a build is verified through its design record")
        return ProfileVerification(outcome="build", confidence=round(result.confidence.score, 4), design=record.id, aircraft=aircraft_line(record.aircraft), **common)
    return ProfileVerification(outcome="refusal", constraint=result.constraint, asked=str(result.asked), possible=str(result.possible), reason=result.reason, **common)


# ----------------------------------------------------------------------------- the records on disk
class DesignLibrary:
    """The design records of one directory: `<origin>/<id>.json` for each design and `profiles.json`, the table of what the engine
    answers to every seeded profile. Loading validates every record; a file that is not a record raises."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.designs: dict[str, DesignRecord] = {}
        self.profiles: list[ProfileVerification] = []

    @classmethod
    def load(cls, root: str | Path) -> DesignLibrary:
        """The library under `root`; an empty one when the directory does not exist."""
        lib = cls(root)
        for sub in ORIGIN_DIRS.values():
            for f in sorted((lib.root / sub).glob("*.json")):
                record = DesignRecord.model_validate_json(f.read_text())
                if record.id != f.stem or ORIGIN_DIRS[record.origin] != sub:
                    raise ValueError(f"{f}: the record names {record.origin.value}/{record.id}")
                lib.designs[record.id] = record
        table = lib.root / PROFILES_FILE
        if table.exists():
            lib.profiles = [ProfileVerification.model_validate(row) for row in json.loads(table.read_text())["profiles"]]
        return lib

    def path_of(self, record: DesignRecord) -> Path:
        return self.root / ORIGIN_DIRS[record.origin] / f"{record.id}.json"

    def save(self, record: DesignRecord) -> Path:
        """Write one record (and hold it); returns its path."""
        path = self.path_of(record)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record.model_dump(mode="json"), indent=1, ensure_ascii=False) + "\n")
        self.designs[record.id] = record
        return path

    def remove(self, design_id: str) -> None:
        """Take a record out of the library and off the disk."""
        record = self.designs.pop(design_id, None)
        if record is not None:
            self.path_of(record).unlink(missing_ok=True)

    def save_profiles(self, rows: list[ProfileVerification]) -> Path:
        """Write the table of the seeded profiles' verifications."""
        self.profiles = list(rows)
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / PROFILES_FILE
        path.write_text(json.dumps({"profiles": [r.model_dump(mode="json") for r in rows]}, indent=1, ensure_ascii=False) + "\n")
        return path

    def of_origin(self, origin: DesignOrigin | str) -> list[DesignRecord]:
        """The designs of one origin, in id order."""
        return [d for _id, d in sorted(self.designs.items()) if d.origin == DesignOrigin(origin)]

    def known_requests(self) -> dict[str, str]:
        """{requirement hash: name} of every request the library has an answer to: its designs and its verified profiles, the refused
        ones included. A proposal with one of these hashes is no new design."""
        known = {p.requirement_hash: p.name for p in self.profiles}
        known.update({d.requirement_hash: d.name for d in self.designs.values()})
        return known

    def profile_by_name(self) -> dict[str, ProfileVerification]:
        return {p.name: p for p in self.profiles}
