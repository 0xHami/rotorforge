"""The one requirements schema used by all three modes (DECISIONS.md §4).

Mode 1 loads a profile (a saved RequirementSet). Mode 2 edits fields live. Mode 3
lets the LLM fill fields through tool calls. The engine only ever sees a
RequirementSet. Field descriptions are written for the LLM and the UI alike.
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, model_validator


class ControlSystem(str, Enum):
    RADIO_FPV = "radio_fpv"
    GPS_AUTOPILOT = "gps_autopilot"  # an ArduPilot or PX4 autopilot on GPS (position hold, waypoints), supervised over a radio link
    FIBRE_HUMAN = "fibre_human"
    FIBRE_AI_GROUND = "fibre_ai_ground"
    AUTONOMOUS_ONBOARD = "autonomous_onboard"


class MissionClass(str, Enum):
    TRAINING = "training"
    CARGO = "cargo"
    AUTONOMOUS = "autonomous"


class Layout(str, Enum):
    AUTO = "auto"
    QUAD = "quad"
    HEXA = "hexa"


class Wind(str, Enum):
    CALM = "calm"  # < 5 m/s
    MODERATE = "moderate"  # 5-10 m/s
    STRONG = "strong"  # > 10 m/s


class Objective(str, Enum):
    BEST_RELIABLE = "best_reliable"
    CHEAP = "cheap"


class VideoSystem(str, Enum):
    AUTO = "auto"
    ANALOG = "analog"
    DIGITAL = "digital"
    NONE = "none"  # no video downlink: a GPS autopilot aircraft flown by sight and telemetry


class CargoDims(BaseModel):
    l_mm: float
    w_mm: float
    h_mm: float


class MarginProfile(str, Enum):
    CONSERVATIVE = "conservative"  # the policy defaults: margins for a recoverable aircraft flown near people
    STANDARD = "standard"  # a careful builder's margins
    MINIMAL = "minimal"  # expendable one-way missions, test platforms, cost-driven designs


class BudgetScope(BaseModel):
    aircraft: bool = True
    ground_kit: bool = False
    workshop: bool = False


class RequirementSet(BaseModel):
    # --- what it is ---------------------------------------------------------------
    control_system: ControlSystem | None = Field(
        None, description="How the aircraft is controlled. Decides the avionics the build must carry."
    )
    mission_class: MissionClass | None = Field(
        None, description="Training, cargo or autonomous. Follows from the control system when left empty."
    )
    layout: Layout = Field(Layout.AUTO, description="Quad, hexa, or let the engine decide.")

    # --- what it must do ----------------------------------------------------------
    payload_kg: float = Field(0.0, ge=0, description="Cargo mass only, beyond the aircraft's own parts.")
    equipment_kg: float = Field(0.0, ge=0, description="Mission equipment the aircraft carries and never releases, which the catalogue does not hold: a gimbal camera, a laser scanner, a light, a sprayer's tank and pump. Counted as aircraft mass, itemised as stated here.")
    equipment_w: float = Field(0.0, ge=0, description="Continuous power the mission equipment draws from the aircraft's pack, watts. Zero when it runs on its own battery.")
    tether_m: float | None = Field(None, gt=0, description="Tether length, metres: the aircraft hovers at up to this height on power sent up a tether from the ground, for as long as the ground supply runs. Leave empty for a free-flying aircraft. State the tether's airborne unit in the equipment mass.")
    tether_g_per_m: float | None = Field(None, gt=0, description="Mass of the tether per metre, grams, as its maker states it. Needed with a tether: the aircraft lifts the whole cable at full height.")
    tether_power_w: float | None = Field(None, gt=0, description="Continuous power the tether delivers at the aircraft, watts, as its maker states it. Needed with a tether: the hover must fit inside it with the policy's margin.")
    cargo_dims: CargoDims | None = Field(None, description="Optional cargo box size for bay and CG.")
    range_km: float | None = Field(None, ge=0, description="How far from the launch point the aircraft must reach, the farthest point. It flies there and back unless the mission is one way.")
    endurance_min: float | None = Field(None, ge=0, description="Time in the air required, hover-equivalent.")
    one_way: bool | None = Field(None, description="The aircraft flies out and does not come back. On by default for fibre control.")
    return_empty: bool = Field(False, description="Round trip only: the cargo is released at the far end and the return leg flies empty. Off by default (the cargo is assumed to come back); ignored one-way.")
    cruise_speed_kmh: float | None = Field(None, gt=0, description="Cruise speed. The engine's default for the mission class when left empty.")
    wind: Wind = Field(Wind.MODERATE, description="Wind the aircraft must work in; sets the thrust margin.")
    thrust_to_weight: float | None = Field(None, gt=0, description="Thrust-to-weight the aircraft is flown for: its static thrust at full throttle, all rotors, over its "
                                                                     "take-off weight, as published. A racer asks 12 to 16. The wind's margin applies when left empty or when "
                                                                     "it asks more.")
    motor_out_tolerance: bool = Field(False, description="Must survive one motor failure. Forces hexa.")
    reserve_pct: float | None = Field(None, ge=0, lt=100, description="Battery remaining at landing, percent: any share under the whole pack. The policy's reserve_pct_default when left empty.")
    fibre_length_km: float | None = Field(None, gt=0, description="Spool length for fibre control systems.")
    sub_250g: bool = Field(False, description="All-up mass must stay under 250 g.")
    video_system: VideoSystem = Field(VideoSystem.AUTO, description="Analog, digital, or the engine's choice. None leaves the video downlink out, on a GPS autopilot aircraft only.")
    needs_gps: bool = Field(False, description="GPS is optional; tick to include one. A GPS autopilot aircraft always carries one.")
    dev_video: bool = Field(False, description="Onboard autonomy only: fit an analog video transmitter and camera for development monitoring (plus goggles in the ground kit).")
    ip_rated: bool = Field(False, description="Weather resistance wanted. Recorded with the build; it does not change the parts chosen.")

    # --- environment ----------------------------------------------------------------
    altitude_m: float = Field(0.0, ge=-500, description="Operating altitude above sea level, metres.")
    temperature_c: float = Field(25.0, description="Air temperature, degrees C.")

    # --- pins (user may force a value the engine would otherwise choose) -------------
    prop_size_in: float | None = Field(None, gt=0, description="Force a propeller diameter.")
    cells: int | None = Field(None, gt=0, description="Force a battery cell count.")
    max_dimension_mm: float | None = Field(None, gt=0, description="Optional user limit on motor-to-motor span.")

    # --- design lifetime and mission profile (margins are derived from these) ----------
    design_life_flights: int | None = Field(None, ge=1, description="How many flights the airframe must survive. Empty means reusable for years (the default); 1 means a single-flight aircraft: cumulative heat and pack cycle life stop mattering and the margins that protect them are released.")
    pack_reused: bool | None = Field(None, description="Whether the pack is recharged and flown again. Off by default for a single-flight aircraft, on otherwise. A pack that is never recharged can be run to a lower reserve.")
    hover_share: float | None = Field(None, ge=0, lt=1, description="Share of the mission flown at hover or low speed. The mission class sets it when left empty. A transit mission (small share, no precision landing) needs take-off and cruise authority, not gusty-hover authority.")
    precision_landing: bool = Field(True, description="The mission ends with a controlled hover and landing on a target. Turn it off when the aircraft releases at speed or lands without precision.")
    gust_ms: float | None = Field(None, ge=0, description="Gust airspeed added to cruise for the cruise-authority check. When left empty: the wind speed times the policy gust factor.")

    # --- margins: defaults from the policy table; the user may change them per build ---
    margin_profile: MarginProfile = Field(
        MarginProfile.CONSERVATIVE,
        description="Margin regime for this build: conservative (the default), standard or minimal (expendable one-way, test platforms, cost-driven). Lower margins never change the physics, only how much authority the aircraft keeps in reserve.",
    )
    margin_overrides: dict[str, float | str] = Field(
        default_factory=dict,
        description="Per-build overrides of adjustable policy values, e.g. {'thrust_derate': 0.85, 'min_twr_moderate': 1.6}. Keys and ranges are validated against the policy's user_adjustable list.",
    )

    # --- money and quantity ---------------------------------------------------------
    objective: Objective = Field(Objective.BEST_RELIABLE, description="Best reliable (the default) or cheap.")
    budget_usd: float | None = Field(None, gt=0, description="Hard budget in USD.")
    budget_scope: BudgetScope = Field(default_factory=BudgetScope)
    quantity: int = Field(1, ge=1, description="Number of aircraft to build.")
    sorties_per_day: int = Field(1, ge=1, description="Flights per day per aircraft; sizes battery count.")
    technicians: int = Field(1, ge=1, description="Workshop sizing: people building in parallel.")

    @model_validator(mode="after")
    def _derive(self) -> RequirementSet:
        if self.control_system is not None and self.mission_class is None:
            self.mission_class = {
                ControlSystem.RADIO_FPV: MissionClass.TRAINING,
                ControlSystem.GPS_AUTOPILOT: MissionClass.AUTONOMOUS,
                ControlSystem.FIBRE_HUMAN: MissionClass.CARGO,
                ControlSystem.FIBRE_AI_GROUND: MissionClass.CARGO,
                ControlSystem.AUTONOMOUS_ONBOARD: MissionClass.AUTONOMOUS,
            }[self.control_system]
        if self.one_way is None:
            self.one_way = self.control_system in (ControlSystem.FIBRE_HUMAN, ControlSystem.FIBRE_AI_GROUND)
        if self.pack_reused is None:
            self.pack_reused = self.design_life_flights != 1
        if self.motor_out_tolerance and self.layout == Layout.QUAD:
            raise ValueError("motor_out_tolerance requires hexa; a quad cannot survive a motor failure")
        if self.tether_m is not None:
            if self.control_system in (ControlSystem.FIBRE_HUMAN, ControlSystem.FIBRE_AI_GROUND):
                raise ValueError("a fibre aircraft takes no tether: it flies out on its spool; a tether holds an aircraft over one point")
            if self.one_way:
                raise ValueError("a tethered aircraft is not one way: it holds over its ground station and lands there")
            if self.range_km is not None and self.range_km * 1000.0 > self.tether_m:
                raise ValueError(f"a tethered aircraft reaches no farther than its tether: range_km {self.range_km:g} km is beyond tether_m {self.tether_m:g} m")
        if self.video_system == VideoSystem.NONE and self.control_system is not None and self.control_system != ControlSystem.GPS_AUTOPILOT:
            raise ValueError("video_system none is for a GPS autopilot aircraft: radio FPV is flown through its video, a fibre kit carries its own, "
                             "and onboard autonomy fits development video with dev_video")
        return self

    @property
    def single_flight(self) -> bool:
        return self.design_life_flights == 1

    def reserve_was_set(self) -> bool:
        """Whether the request names a reserve (else the policy's reserve_pct_default stands, or the single-flight reserve)."""
        return self.reserve_pct is not None

    def tethered(self) -> bool:
        """The aircraft flies on ground power through a tether (`tether_m` is stated)."""
        return self.tether_m is not None

    def is_fibre(self) -> bool:
        return self.control_system in (ControlSystem.FIBRE_HUMAN, ControlSystem.FIBRE_AI_GROUND)

    def carries_gps(self) -> bool:
        """The aircraft carries a GPS: the user asked for one, or its control system flies on one (`gps_autopilot`)."""
        return self.needs_gps or self.control_system == ControlSystem.GPS_AUTOPILOT

    def flies_autopilot(self) -> bool:
        """The mission needs an autopilot firmware (ArduPilot or PX4), whatever the layout: onboard autonomy and the GPS autopilot."""
        return self.control_system in (ControlSystem.AUTONOMOUS_ONBOARD, ControlSystem.GPS_AUTOPILOT)

    def missing_fields(self) -> list[str]:
        """Fields that must be filled before a build can run (Mode 3 asks for these)."""
        missing: list[str] = []
        if self.control_system is None:
            missing.append("control_system")
            return missing
        if self.mission_class in (MissionClass.CARGO,) and self.range_km is None and self.endurance_min is None:
            missing.append("range_km or endurance_min")
        if self.is_fibre() and self.fibre_length_km is None:
            missing.append("fibre_length_km")
        if any(v is not None for v in (self.tether_m, self.tether_g_per_m, self.tether_power_w)):  # a tether is its three figures or none
            missing += [f for f in ("tether_m", "tether_g_per_m", "tether_power_w") if getattr(self, f) is None]
        return missing


def schema_for_llm() -> dict:
    """JSON schema with descriptions, for the Mode 3 tool definition."""
    return RequirementSet.model_json_schema()
