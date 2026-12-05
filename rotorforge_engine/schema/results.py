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
    price_retrieved_at: str | None = None  # ISO date of the listing behind unit_price_usd (WEB-020)
    price_stale: bool = False
    # every store listing the part was out of stock when it was read: the line stays unpriced, and the last price, its store, URL
    # and date are kept so the page can say so (unit_price_usd stays None)
    out_of_stock: bool = False
    last_price_usd: float | None = None


class MassItem(BaseModel):
    item: str
    mass_g: float
    provenance: str  # "spec" | "policy" | "computed" | "request" (the user's own figure: mission equipment)


class Performance(BaseModel):
    auw_g: float  # all-up mass at takeoff, cargo and spool included
    empty_g: float  # aircraft without cargo
    cargo_g: float
    rotors: int
    prop_in: float
    cells: int  # the pack's cells in series: the battery's own times the batteries in series
    packs_series: int = 1  # identical batteries in series (DECISIONS.md section 9); each is charged on its own
    pack_v_nom: float
    hover_thrust_per_rotor_g: float
    hover_throttle_fraction: float  # of derated max thrust
    hover_current_a: float  # total pack current at hover, avionics included
    hover_power_w: float
    # per motor at full throttle on the build's own propeller, the ratings' upper estimate at full charge (performance.rating_current,
    # PHY-012): the ESC check, the full-throttle current proof, the wiring runs (ENG-055) and the per-amp hardware mass read it
    motor_max_current_a: float | None = None
    # where motor_max_current_a comes from (performance.rating_current): a full-throttle figure on the propeller ('table', 'published',
    # 'model'), the motor's rated current ('motor_rating'), a part-throttle lower limit holding it ('part_throttle', unverified); None
    # without a rating
    motor_max_current_source: str | None = None
    # the pack's current at full throttle at full charge, an upper estimate the pack leads are sized for: every rotor at
    # motor_max_current_a (where a part-throttle lower limit holds it, the larger of it and the ESC's continuous rating per channel;
    # where nothing gives it, that rating) and the continuous loads at the pack's terminal voltage under that draw
    # (assembly.lead_current, physics performance.pack_full_throttle_current)
    pack_full_throttle_current_a: float | None = None
    # the throttle the ESC applies at hover, (V_m + I R_esc) / V at the nominal pack (the throttle_headroom check); None on a table path
    hover_duty: float | None = None
    # per motor: the most thrust a thrust stand carries on the build's propeller, at the pack's full charge in the bench's air, an
    # upper estimate (physics stand_thrust, WSH-010); the workshop and the guide size the stand from it. None (unverified) where
    # nothing gives one or a part-throttle lower limit holds it: a lower limit sizes no stand
    stand_thrust_g: float | None = None
    hover_min: float  # endurance at hover to the reserve
    cruise_speed_kmh: float
    cruise_speed_origin: str | None = None  # "user" | "range-optimal" | "class default"
    cruise_power_w: float
    cruise_min: float
    range_km: float
    twr_derated: float
    twr_published: float
    climb_rate_ms: float
    climb_rate_display: str | None = None  # "> 30 m/s" when the solver sits on its cap (ENG-029)
    climb_rate_clamped: bool = False
    landing_cell_v: float
    max_payload_g: float  # extra cargo liftable at the required TWR, at this battery
    ceiling_m: float | None = None
    ceiling_display: str | None = None  # "> 6000 m" when clamped (ENG-029)
    ceiling_clamped: bool = False
    cruise_authority: float | None = None  # derated max thrust over the thrust needed at cruise airspeed + gust
    mission_minutes: float | None = None  # estimated time in the air for the mission as specified
    design_life_flights: int | None = None
    wheelbase_mm: float
    tip_clearance_mm: float
    overall_diameter_mm: float | None = None  # motor circle plus one propeller: the unfolded footprint (ENG-043)
    footprint_folded_mm: list[float] | None = None  # [l, w, h] when the frame folds and the manufacturer states it (ENG-043)
    tip_mach: float | None = None  # propeller tip Mach at full throttle (ENG-034)
    cg_offset_mm_full: float | None = None  # longitudinal CG offset from the motor-circle centre at take-off (ENG-041)
    cg_offset_mm_empty: float | None = None  # ... with the spool paid out and the cargo released
    packs_over_life: int | None = None  # packs consumed over design_life_flights at the datasheet cycle life (ENG-133)
    tethered: bool = False  # flown on ground power through a tether: hover_min is the pack's own, the reserve; the flight time is the ground supply's
    pack_cycle_life: int | None = None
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
    sigma_margin_by_check: dict[str, float] = Field(default_factory=dict, description="How far each check's nominal value sits from its limit, in standard deviations of the sampled value (ENG-112).")
    thrust_power_correlation: float = 0.0


class MarginsUsed(BaseModel):
    """The margin regime this result was computed with, next to the policy defaults, so a user sees what was changed."""

    profile: str
    values: dict[str, float | str]
    defaults: dict[str, float | str]
    overrides: dict[str, float | str] = Field(default_factory=dict)
    derived: dict[str, float | str | bool] = Field(default_factory=dict, description="Margins derived from design lifetime and mission profile for this build (reserve, hover floor, thermal fraction, ESC headroom, cruise-authority floor) with their origin.")

    def differs(self) -> dict[str, tuple]:
        return {k: (self.defaults.get(k), v) for k, v in self.values.items() if self.defaults.get(k) != v}


class RunMeta(BaseModel):
    """Reproducibility: the same inputs on the same catalogue and policy give the same run_id (ENG-121)."""

    run_id: str
    engine_version: str
    policy_hash: str
    catalogue_hash: str
    seed: int


class Build(BaseModel):
    ok: bool = True
    layout: str
    parts: list[Part]
    mass_table: list[MassItem]
    performance: Performance
    proofs: list[Proof]
    requirement_checks: list[dict]  # {check, ok, asked, got, margin}: margin = how far above (+) or below (-) the limit, as a fraction (ENG-035)
    # the sum of the bucket's priced lines; None when the bucket holds parts and none has a price, so a missing price is never $0
    # (ENG-159); `unpriced_parts` names every line without a price
    cost_aircraft_usd: float | None
    cost_ground_kit_usd: float | None = 0.0
    cost_fleet_usd: float | None = 0.0
    unpriced_parts: list[str] = Field(default_factory=list)
    confidence: ConfidenceBreakdown
    warnings: list[str] = Field(default_factory=list)
    alternatives: list[BuildSummary] = Field(default_factory=list)
    firmware: str | None = None
    margins: MarginsUsed | None = None
    run: RunMeta | None = None
    requirement: dict | None = Field(None, description="The RequirementSet this build answers, serialised, so reevaluate and persistence need nothing else.")
    selection: dict | None = Field(None, description="Component ids by role plus layout, rotors, packs_parallel, packs_series (only above 1), esc_units: enough to rebuild the candidate for Engine.reevaluate (ENG-123).")
    score_terms: dict[str, float] = Field(default_factory=dict, description="The ranking terms of the chosen build (ENG-122).")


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
    cost_aircraft_usd: float | None  # None when no aircraft part has a price (ENG-159)
    confidence: float
    reliability: float
    score_terms: dict[str, float] = Field(default_factory=dict, description="The ranking terms of this alternative (ENG-122).")
    why_not_chosen: str | None = Field(None, description="The terms on which the chosen build beat this one (ENG-122).")
    selection: dict | None = None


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
    run: RunMeta | None = None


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
    run: RunMeta | None = None
    margins: MarginsUsed | None = None  # profile, overrides and the derived floors for these inputs, so the UI can show them before a build
