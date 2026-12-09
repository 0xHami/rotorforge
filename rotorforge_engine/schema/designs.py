"""A design: a request, the aircraft the engine built for it, and who checked the result (DECISIONS.md section 5).

A design record is data other work is built on, so it names everything needed to get the same aircraft again (the request, the
engine version, the policy and the catalogue it was computed on) and it keeps every verification it has received, in order. A later
verifier, such as a contractor who built and flew the aircraft, adds an entry; none is rewritten.
"""
from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class DesignOrigin(str, Enum):
    REFERENCE = "reference"  # one of the six reference aircraft
    TYPE = "type"  # one of the 21 foundational types of the reference guide
    GENERATED = "generated"  # a request a model proposed from the library; the engine built it like any other


class VerifierKind(str, Enum):
    MODEL = "model"  # a language model that ran the engine and checked what it returned
    CONTRACTOR = "contractor"  # a person who built the aircraft and measured it
    OWNER = "owner"


class Verification(BaseModel):
    """One check of a design by one verifier. `confidence` is the figure that verifier stands behind: the engine's own score when the
    verifier checked the computation, a figure of their own when they measured the aircraft."""

    by: str = Field(min_length=1, description="Who checked the result: a model's name or a person's.")
    kind: VerifierKind
    on: date = Field(description="The day the check was made.")
    confidence: float = Field(ge=0, le=1, description="The confidence this verifier stands behind, 0 to 1.")
    method: str = Field(min_length=1, description="What was checked and how, in plain words.")
    measured: dict[str, float] = Field(default_factory=dict, description="Figures measured on the built aircraft, by the performance field they answer (hover_min, auw_g).")
    note: str | None = None


class ProfileVerification(BaseModel):
    """What the engine answers to one seeded profile on the catalogue the service serves, and who checked it: a build (then `design`
    names its record) or a refusal with its numbers."""

    file: str = Field(description="The profile's file name under catalog_data/profiles/.")
    name: str
    origin: DesignOrigin
    requirement_hash: str = Field(description="Names the request that was checked; a profile whose request has changed since is not verified.")
    outcome: str = Field(description="build | refusal")
    confidence: float | None = Field(None, description="The build's confidence, 0 to 1; None for a refusal.")
    confidence_asked: float = Field(description="The confidence the profile asks.")
    design: str | None = Field(None, description="The id of the design record, for a build.")
    aircraft: str | None = Field(None, description="The build in one line: layout, propeller, cells, take-off mass.")
    constraint: str | None = Field(None, description="A refusal's constraint.")
    asked: str | None = None
    possible: str | None = None
    reason: str | None = Field(None, description="A refusal's reason, in the engine's words.")
    catalogue_hash: str = Field(description="The catalogue the answer was computed on.")
    policy_hash: str = Field(description="The saved policy the answer was computed under.")
    verified_by: str
    verified_kind: VerifierKind
    verified_on: date


class DesignRecord(BaseModel):
    """One verified design. The engine-derived blocks are the engine's own figures, copied; nothing in a record is typed in by hand
    except a verification and a description."""

    schema_version: int = 1
    id: str = Field(description="The file's stem under catalog_data/designs/.")
    name: str
    origin: DesignOrigin
    purpose: str | None = Field(None, description="What the aircraft is for, in one sentence.")
    description: str | None = Field(None, description=(
        "What the drone is, what it is for and how its build answers its request, in paragraphs separated by a blank line, as a person "
        "wrote it. It quotes only what the record states and no price, and it is carried to a recomputation only while the record "
        "states the same aircraft (designs.with_description)."))
    lineage: dict | None = Field(None, description="A generated design: the model that proposed the request, the designs it was drawn from and the draw.")
    requirement: dict = Field(description="The request as asked: the set fields only, so the engine derives the rest with its current rules.")
    requirement_hash: str
    confidence_asked: float = Field(description="The confidence the request asks (its confidence_refuse_below override).")
    aircraft: dict = Field(description="The headline figures: layout, rotors, propeller, cells, masses, footprint, firmware.")
    performance: dict
    geometry: dict = Field(description="Where the parts sit, from the placement the drawings and the 3D view use: wheelbase, arms, propeller discs and each placed part.")
    parts: list[dict]
    mass_table: list[dict]
    checks: list[dict] = Field(description="The requirement checks: asked, got, margin.")
    proofs: dict = Field(description="Compatibility proofs by state, and every interface that is not proven (unverified or a warning) with both sides and the note: what a builder checks by hand.")
    confidence: dict = Field(description="The Monte Carlo breakdown: score, samples, pass fraction by check, the inputs that drive the failures.")
    cost: dict
    workshop: dict
    outputs: dict[str, str] = Field(description="Each output the service gives of the build: ok, or the error it raised.")
    selection: dict = Field(description="Component ids by role: enough to rebuild the candidate with Engine.reevaluate.")
    computed: dict = Field(description="What computed the figures: engine version, policy version and hash, catalogue hash, Monte Carlo seed, run id.")
    verifications: list[Verification] = Field(min_length=1)

    def verified(self) -> Verification:
        """The verification in force: the latest."""
        return self.verifications[-1]
