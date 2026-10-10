"""What the engine returns: a build, a refusal, a feasibility envelope, a confidence."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class ProofState(str, Enum):
    OK = "ok"
    FAIL = "fail"
    WARN = "warn"
    UNVERIFIED = "unverified"  # a figure is missing from the catalogue; never a silent pass


class Proof(BaseModel):
    """One compatibility interface compared field against field."""

    interface: str
    requirement: str
    chosen: str
    state: ProofState
    result: str
    margin: str | None = None


class Part(BaseModel):
    role: str  # motor, propeller, frame, battery, esc, flight_controller, ...
    component_id: str
    name: str
    quantity: float
    unit_price_usd: float | None = None
    line_usd: float | None = None
    store: str | None = None
    url: str | None = None
    reliability: float | None = None
    bucket: str = "aircraft"  # aircraft | ground_kit | fleet
    why: str | None = None


class MassItem(BaseModel):
    item: str
    mass_g: float
    provenance: str  # "spec" | "policy" | "computed"


class Performance(BaseModel):
    auw_g: float  # all-up mass at takeoff, cargo and spool included
    empty_g: float  # aircraft without cargo
    cargo_g: float
    rotors: int
    prop_in: float
    cells: int
    pack_v_nom: float
    hover_thrust_per_rotor_g: float
    hover_throttle_fraction: float  # of derated max thrust
    hover_current_a: float  # total pack current at hover, avionics included
    hover_power_w: float
    hover_min: float  # endurance at hover to the reserve
    cruise_speed_kmh: float
    cruise_power_w: float
    cruise_min: float
    range_km: float
    twr_derated: float
    twr_published: float
    climb_rate_ms: float
    landing_cell_v: float
    max_payload_g: float  # extra cargo liftable at the required TWR, at this battery
    ceiling_m: float | None = None
    cruise_authority: float | None = None  # derated max thrust over the thrust needed at cruise airspeed + gust
    mission_minutes: float | None = None  # estimated time in the air for the mission as specified
    design_life_flights: int | None = None
    wheelbase_mm: float
    tip_clearance_mm: float
    pack_wh: float
    efficiency_g_per_w: float
    notes: list[str] = Field(default_factory=list)


class ConfidenceBreakdown(BaseModel):
    score: float  # 0..1 probability every requirement is met with its margin
    samples: int
    pass_fraction_by_check: dict[str, float]  # per requirement
    dominant_inputs: list[str]  # inputs whose uncertainty drives the failures
    inputs_uncertainty: dict[str, float]  # relative 1-sigma used per input
    flagged: bool
    refused: bool


class MarginsUsed(BaseModel):
    """The margin regime this result was computed with, next to the policy defaults, so a user sees what was changed."""

    profile: str
    values: dict[str, float | str]
    defaults: dict[str, float | str]
    overrides: dict[str, float | str] = Field(default_factory=dict)
    derived: dict[str, float | str | bool] = Field(default_factory=dict, description="Margins derived from design lifetime and mission profile for this build (reserve, hover floor, thermal fraction, ESC headroom, cruise-authority floor) with their origin.")

    def differs(self) -> dict[str, tuple]:
        return {k: (self.defaults.get(k), v) for k, v in self.values.items() if self.defaults.get(k) != v}


class Build(BaseModel):
    ok: bool = True
    layout: str
    parts: list[Part]
    mass_table: list[MassItem]
    performance: Performance
    proofs: list[Proof]
    requirement_checks: list[dict]
    cost_aircraft_usd: float
    cost_ground_kit_usd: float = 0.0
    cost_fleet_usd: float = 0.0
    confidence: ConfidenceBreakdown
    warnings: list[str] = Field(default_factory=list)
    alternatives: list["BuildSummary"] = Field(default_factory=list)
    firmware: str | None = None
    margins: MarginsUsed | None = None


class BuildSummary(BaseModel):
    layout: str
    prop_in: float
    cells: int
    rotors: int
    motor: str
    battery: str
    auw_g: float
    hover_min: float
    range_km: float
    twr_derated: float
    cost_aircraft_usd: float
    confidence: float
    reliability: float


class Refusal(BaseModel):
    """The engine will not return a build the numbers do not support."""

    ok: bool = False
    constraint: str  # e.g. "payload", "range", "budget", "twr", "catalogue"
    asked: str
    possible: str
    reason: str
    nearest_feasible: BuildSummary | None = None
    what_to_relax: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    margins: MarginsUsed | None = None
    passes_under_profile: str | None = Field(None, description="A less conservative margin profile under which the nearest build passes, if any.")


class Feasibility(BaseModel):
    """Envelope for partial inputs: what the catalogue and physics allow right now."""

    max_payload_g: float | None = None
    max_range_km: float | None = None
    max_endurance_min: float | None = None
    min_cost_usd: float | None = None
    feasible_layouts: list[str] = Field(default_factory=list)
    feasible_prop_sizes_in: list[float] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
