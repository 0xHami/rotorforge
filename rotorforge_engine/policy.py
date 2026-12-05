"""The admin-editable policy table (DECISIONS.md §3).

Every margin, derate and fallback the engine uses lives here, with its default and a
one-line meaning. The engine never hard-codes a margin. Load a JSON override with
`Policy.load(path)`; `Policy()` gives the defaults.
"""
from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, Source, Terms


class ValueSource(BaseModel):
    """Where a policy value read from a third party comes from, machine-readable as the catalogue's provenance is: the source record
    (its id, URL, publisher and class, licence, cost and terms, as a catalogue Source carries them), how the value was read
    (derivation) and when, and the files the reading is saved in. `Policy.licence_audit`, `Policy.paid_sources` and
    `Policy.public_view` read it."""

    source: Source
    derivation: Derivation
    read_on: date
    note: str | None = None


def _ecalc_classes_source() -> ValueSource:
    """esc_resistance_by_class's source: eCalc xcopterCalc (ecalc.ch, the access register's row: professional database, private use, a
    membership, terms api_only, read through the browser), its generic controller types read on the logged-in calculator on
    2026-11-07."""
    return ValueSource(
        source=Source(id="src-ecalc-xcoptercalc-controller-classes", url="https://www.ecalc.ch/xcoptercalc.php", publisher="eCalc",
                      publisher_class=PublisherClass.PRO_DATABASE, licence=Licence.PRIVATE_USE, retrieved_at=date(2026, 11, 7),
                      title="xcopterCalc generic controller types 'max N A' and the resistance (inERi) the calculator fills in for each",
                      note=("Private use granted, no copying to other websites or servers; commercial use needs a contract (ecalc.ch, read "
                            "2026-10-08). A public Rotorforge ships Policy.public_view(), which leaves the classes out."),
                      access=AccessRoute.BROWSER, cost=CostClass.MEMBERSHIP, cost_note="membership required for the full database; price on ecalc.ch",
                      terms=Terms.API_ONLY),
        derivation=Derivation.READ_CALCULATOR, read_on=date(2026, 11, 7),
        note=("The saved calculations tests/fixtures/ecalc/*.json (inputs.esc) and the controller-type read "
              "tests/fixtures/ecalc/controllers/ecalc_controller_classes_2026-11-07.json"),
    )


class Policy(BaseModel):
    # Defaults are validated so that Policy() and a reloaded copy hold identical values (30.0, not 30) and the same hash (ENG-121).
    model_config = ConfigDict(validate_default=True)

    # --- identity (ENG-002) -----------------------------------------------------------
    version: int = Field(1, description="Policy version; bumped on every saved change so a result can name the table it was computed with.")
    changelog: list[dict] = Field(default_factory=list, description="One entry per saved change: {version, date, who, change}.")

    # --- thrust and margins -----------------------------------------------------
    thrust_derate: float = Field(0.70, description="Usable fraction of published max thrust (bench, full throttle, still air).")
    min_twr_calm: float = Field(1.9, description="Minimum thrust-to-weight on derated thrust, calm wind.")
    min_twr_moderate: float = Field(2.1, description="Minimum thrust-to-weight on derated thrust, moderate wind.")
    min_twr_strong: float = Field(2.5, description="Minimum thrust-to-weight on derated thrust, strong wind.")
    wind_ms_calm: float = Field(5.0, description="Wind speed assumed for 'calm', m/s.")
    wind_ms_moderate: float = Field(10.0, description="Wind speed assumed for 'moderate', m/s.")
    wind_ms_strong: float = Field(15.0, description="Wind speed assumed for 'strong', m/s.")
    headwind_fraction_one_way: float = Field(1.0, description="Share of the wind added to airspeed on a one-way mission.")
    headwind_fraction_round_trip: float = Field(0.5, description="Share of the wind added to airspeed on a round trip.")
    hover_throttle_target_min: float = Field(0.40, description="Preferred hover thrust fraction of derated max, lower bound.")
    hover_throttle_target_max: float = Field(0.60, description="Preferred hover thrust fraction of derated max, upper bound.")
    hover_current_fraction_max: float = Field(0.60, description="Hover current must stay under this fraction of the motor's max continuous current (thermal).")
    max_pack_mass_fraction: float = Field(0.70, description="A battery heavier than this share of all-up mass is not a sane airframe; hard limit. Long-range builds sit near 0.6.")
    min_climb_rate_ms: float = Field(3.0, description="Minimum vertical climb rate the build must show at mission mass.")
    ceiling_twr: float = Field(1.3, description="Thrust-to-weight on derated thrust that defines the service ceiling.")
    max_duty_hover: float = Field(0.80, description="ESC duty (throttle) at hover must stay below this so full throttle keeps authority.")
    reserve_pct_default: float = Field(10.0, description="Battery remaining at landing when the request names no reserve, percent of capacity (ENG-158).")
    mission_minutes_default: float = Field(15.0, description="Mission minutes the derived margins assume when the request names neither range nor endurance (ENG-158).")
    angle_max_tilt_fraction: float = Field(0.80, description="ArduPilot ANGLE_MAX as a fraction of the tilt at which the derated thrust just holds level "
                                                             "flight, so the steepest lean keeps thrust to climb and to correct (OUT-025).")

    # --- electrical -----------------------------------------------------------------
    esc_headroom: float = Field(0.25, description=("ESC continuous rating must exceed the motor's full-throttle current on the chosen propeller by this "
                                                   "fraction: the current at the pack's full charge, an upper estimate (physics rating_current, PHY-012)."))
    battery_c_margin: float = Field(1.25, description="Pack continuous discharge (C x Ah) must exceed max total current by this factor.")
    bec_headroom: float = Field(0.30, description="Regulated-rail loads must stay under the BEC rating by this fraction.")
    wire_current_density_a_per_mm2: float = Field(13.0, description="Wire sizing: continuous current density for short silicone-insulated airframe runs (10 A -> 18 AWG, 100 A -> 8 AWG).")
    connector_peak_factor: float = Field(3.0, description="A connector's or a PDB's momentary (full-throttle) limit relative to its continuous rating.")
    connector_cont_margin: float = Field(1.5, description="Connector continuous rating must exceed hover current by this factor.")
    pdb_cont_margin: float = Field(1.5, description="A PDB's continuous rating must exceed the hover current by this factor (ENG-150).")
    pack_burst_factor_default: float = Field(1.5, description="Burst discharge relative to continuous when the datasheet gives no burst C rating.")
    connector_limits_a: dict[str, float] = Field(
        default_factory=lambda: {"XT30": 30, "XT60": 60, "XT90": 90, "AS150": 150, "XT150": 150, "EC5": 120},
        description="Continuous current limit per connector family.",
    )

    # --- geometry -------------------------------------------------------------------
    tip_clearance_fraction: float = Field(0.10, description="Minimum gap between adjacent propeller tips, as a fraction of propeller diameter.")
    tip_clearance_min_mm: float = Field(15.0, description="Absolute minimum tip gap in mm.")

    # --- energy and endurance -------------------------------------------------------
    ocv_per_cell: dict[str, list[list[float]]] = Field(
        default_factory=lambda: {
            # [state_of_charge, open-circuit volts per cell]; piecewise linear
            "lipo": [[0.0, 3.30], [0.10, 3.60], [0.20, 3.70], [0.50, 3.80], [0.80, 3.98], [1.0, 4.20]],
            "lihv": [[0.0, 3.30], [0.10, 3.62], [0.20, 3.72], [0.50, 3.85], [0.80, 4.05], [1.0, 4.35]],
            "liion": [[0.0, 2.80], [0.10, 3.30], [0.20, 3.45], [0.50, 3.62], [0.80, 3.90], [1.0, 4.20]],
            "semisolid": [[0.0, 3.30], [0.10, 3.60], [0.20, 3.70], [0.50, 3.80], [0.80, 3.98], [1.0, 4.20]],
            "life": [[0.0, 2.80], [0.10, 3.15], [0.20, 3.22], [0.50, 3.28], [0.80, 3.35], [1.0, 3.60]],
        },
        description="Open-circuit voltage per cell vs state of charge, by chemistry.",
    )
    default_ir_mohm_per_cell: dict[str, float] = Field(
        default_factory=lambda: {"lipo": 3.0, "lihv": 3.0, "liion": 15.0, "semisolid": 2.5, "life": 4.0},
        description="Fallback internal resistance per cell when the datasheet gives none (scaled by 1000 mAh / capacity).",
    )
    cruise_speed_kmh_default: dict[str, float] = Field(
        default_factory=lambda: {"training": 50.0, "cargo": 40.0, "autonomous": 25.0},
        description="Cruise speed when the user leaves it blank.",
    )
    cd_a_ref_m2: float = Field(0.012, description="Airframe drag area (Cd x frontal area) of a reference 224 mm quad, m^2.")
    wheelbase_ref_m: float = Field(0.224, description="Wheelbase of the reference airframe for the drag-area scaling.")
    cd_a_exponent: float = Field(1.6, description="CdA scales with (wheelbase / reference)^exponent; large frames are emptier than small ones.")
    cargo_density_kg_m3: float = Field(500.0, description="Assumed cargo density when no cargo dimensions are given (sizes its frontal area).")
    cd_cargo: float = Field(1.05, description="Drag coefficient of a boxy cargo.")
    twr_at_voltage: str = Field("nominal", description="Evaluate thrust-to-weight at the pack's 'nominal' (mid-discharge) or 'full' charge voltage.")
    avionics_overhead_w: float = Field(3.0, description="Continuous draw of small avionics not itemised (FC, RX, buzzer, LEDs).")
    hardware_mass_fixed_g: float = Field(20.0, description="Wiring added to the parts, connectors, standoffs, straps: fixed part (a part's own leads are in its mass).")
    hardware_mass_fraction: float = Field(0.05, description="Wiring added to the parts and hardware: fraction of frame + motors + ESC mass (never a part's own leads).")
    hardware_mass_per_amp_g: float = Field(0.8, description="Extra wiring and connector mass added per amp of max pack current (heavy-lift harnesses; never a part's own leads).")
    frame_spec_mass_ref_g: float = Field(120.0, description="Mass of a reference 224 mm quad frame, used only to estimate a frame the catalogue lacks.")
    frame_spec_mass_exponent: float = Field(1.6, description="Frame mass scales with (wheelbase / reference)^exponent.")
    frame_spec_hexa_factor: float = Field(1.35, description="Hexa frame mass relative to a quad of the same wheelbase.")
    frame_mtow_ref_g: float = Field(1200.0, description="Estimated takeoff-mass rating of a reference 224 mm frame, used only when the manufacturer states none.")
    frame_mtow_exponent: float = Field(1.6, description="Estimated frame rating scales with (wheelbase / reference)^exponent.")
    frame_spec_reliability: float = Field(0.0, description="Reliability index assigned to a frame that must be specified rather than bought.")

    # --- physics fallbacks (used only when the catalogue lacks the real figure) ------
    figure_of_merit_by_diameter: list[list[float]] = Field(
        default_factory=lambda: [[3.0, 0.42], [5.0, 0.48], [7.0, 0.55], [10.0, 0.60], [15.0, 0.65], [21.0, 0.70], [30.0, 0.72]],
        description="Rotor figure of merit vs propeller diameter (inches) when no CT/CP data exists, times figure_of_merit_pitch_factor when the propeller states its pitch. Small props are poor at hover.",
    )
    figure_of_merit_pitch_factor: list[list[float]] = Field(
        default_factory=lambda: [[3.0, 0.4, 1.02], [3.0, 0.6, 1.28], [3.0, 0.8, 1.26], [3.0, 1.0, 1.02],
                                 [7.0, 0.4, 1.0], [7.0, 0.6, 1.03], [7.0, 0.8, 0.84], [7.0, 1.0, 0.54], [7.0, 1.2, 0.43]],
        description="Factor on figure_of_merit_by_diameter by diameter and pitch over diameter, entries [diameter in, pitch ratio, factor]: each diameter's row is "
                    "interpolated in pitch ratio and held at its ends, and the rows are interpolated in diameter and held beyond the first and the last; a propeller "
                    "that states no pitch uses the diameter table alone. Fitted on the UIUC Propeller Database (Brandt, Deters, Ananda, Dantsker and Selig; "
                    "UIUC-propDB.zip retrieved 2026-11-07, catalog_data/reports/validation_uiuc_2026-11-07.json, prop_validation.fit_pitch_factor): the 248 static "
                    "files that state a pitch, 2.24 to 21 in, 17 brands. Rows at 3 and 7 in, nodes of the diameter table, are the set of its nodes from 3 to 21 in "
                    "that best predicts each brand's files from the other brands' files (leave-one-brand-out); a node every 0.2 of pitch ratio where files of at "
                    "least two brands reach it; values by least squares on the log of measured over fallback figure of merit, each above zero, to two decimals. Propellers of 3 to "
                    "5 in hold their figure of merit to pitch ratio 0.8; from 7 in up it falls from 0.6, as high-pitch blades stall at static thrust. The files' points "
                    "run at blade tip speeds of 8 to 148 m/s, those of 4 to 6 in at 8 to 84 m/s; the miniquadtestbench's 4 to 6 in propellers, run at 80 to 243 m/s "
                    "(SCR-038), show no fall from pitch ratio 0.8 to 1.0 at 5 in, and there the fallback with the factor errs on the pessimistic side. The 7 in row "
                    "is 1.00 at pitch ratio 0.4 and below, so the 24 to 30 in values the manufacturer tables check (PHY-002, pitch ratio 0.32 to 0.33) stay as they are.",
    )
    electrical_efficiency_fallback: float = Field(
        0.78, description=("Motor + ESC efficiency at hover when Rm/Io are unknown (hover is low-load, where motors are least efficient): one "
                           "value for motor and ESC together, shaft power over the power drawn at the ESC input, so the fallback path's pack "
                           "power is the shaft power over this value alone and no separate ESC loss is added (PHY-016)."))
    esc_resistance_by_class: list[list[float]] = Field(
        default_factory=lambda: [[10.0, 0.015], [20.0, 0.010], [30.0, 0.008], [40.0, 0.006], [50.0, 0.005], [60.0, 0.0045], [70.0, 0.004],
                                 [80.0, 0.0035], [90.0, 0.003], [100.0, 0.0025], [120.0, 0.002], [150.0, 0.0015], [200.0, 0.0012], [250.0, 0.001]],
        description=("ESC series resistance by current class, [class current A, ohms], used when the ESC record carries no sourced resistance: "
                     "eCalc xcopterCalc's generic controller types 'max N A' and the resistance (inERi) the calculator fills in for each, read "
                     "on the logged-in calculator on 2026-11-07: 10, 20, 30, 40, 60, 80, 100 and 120 A from the saved calculations "
                     "(tests/fixtures/ecalc/*.json, inputs.esc), 50, 70, 90, 150, 200 and 250 A from the controller-type read "
                     "(tests/fixtures/ecalc/controllers/ecalc_controller_classes_2026-11-07.json, its settled rows; 30, 40, 60 and 80 A agree "
                     "with the calculations); 300 A was not read settled and is absent. An ESC takes the class with the largest current at or "
                     "below its continuous rating; a rating below every class takes the smallest class. The loss is I^2 R at the motor current, "
                     "and at full throttle the motor sees the ESC input voltage less I R, as eCalc models a controller (PHY-012)."),
    )
    value_sources: dict[str, ValueSource] = Field(
        default_factory=lambda: {"esc_resistance_by_class": _ecalc_classes_source()},
        description=("Where each policy value read from a third party comes from (source record, licence, cost, derivation, read date), so the "
                     "licence audit, the paid-source list and the public view see it as they see a catalogue record's: "
                     "esc_resistance_by_class from eCalc xcopterCalc, private use, read on the logged-in calculator on 2026-11-07."),
    )
    fallback_uncertainty: float = Field(0.20, description="Relative 1-sigma uncertainty attached to any fallback figure.")
    air_density_sea_level: float = Field(
        1.2250122659906946, description=("kg/m^3 at ISA sea level, 15 C, as the engine's atmosphere model computes it (101325 Pa over 287.05 "
                                         "J/(kg K) x 288.15 K; physics/atmosphere.py RHO_SEA_LEVEL): standard air at sea level, and the bench's "
                                         "air a published thrust table is taken at (physics/rotor.py TABLE_RHO)."))

    # --- confidence -----------------------------------------------------------------
    monte_carlo_samples: int = Field(2000, description="Samples per confidence evaluation.")
    monte_carlo_seed: int = Field(
        7, description=("The seed every confidence evaluation draws its samples from: every request and every candidate draws the same samples, "
                        "so a field no aircraft figure reads (sorties per day, quantity, technicians) never changes the aircraft, and candidates are "
                        "compared on common samples; recorded in each result's run metadata (ENG-121, ENG-145, DECISIONS.md section 5). Any fixed "
                        "integer reproduces exactly; 7 is the seed search.evaluate and confidence.evaluate default to."))
    score_tie_z: float = Field(
        1.96, description=("Two candidates whose scores differ by less than this many standard errors of their confidence terms' sampling "
                           "(each pass fraction p from monte_carlo_samples n, its variance p (1 - p) at least (n - 1) / n^2, that of one sample in n, "
                           "so a pass fraction of 1 keeps a band; the two combined) are a near tie, which the Monte Carlo sample cannot order: they "
                           "are ranked by the margins of the checks both carry that measure what the aircraft can do (thrust-to-weight, climb, "
                           "cruise authority, endurance, range, motor thermal, throttle headroom at hover; never the pack's share of the mass, which "
                           "dead mass raises, nor a compatibility proof's rating margin), the smallest first and the larger leading, then mass, then "
                           "cost, and the result names the tie (ENG-145, DECISIONS.md section 5). 1.96 is the two-sided 95 % interval of a normal "
                           "sampling distribution."))
    confidence_flag_below: float = Field(0.60, description="Builds below this confidence are shown with a red flag.")
    confidence_refuse_below: float = Field(0.40, description="Builds below this confidence are refused.")

    # --- objectives -----------------------------------------------------------------
    reliability_floor_cheap: float = Field(0.50, description="'Cheap' never picks a part below this reliability index.")
    min_us_seller_bonus: float = Field(0.10, description="Reliability bonus for a listing that ships from the US.")

    # --- design lifetime and mission profile: margins derived from how the aircraft is used ----------
    min_twr_transit: float = Field(1.3, description="Hover-authority floor for a transit mission (little hovering, no precision landing): enough to take off, climb and flare, not to hold a gusty hover.")
    min_cruise_authority: float = Field(1.3, description="Derated max thrust over the thrust needed at cruise airspeed plus gust; applies to every mission.")
    hover_share_threshold: float = Field(0.10, description="Below this share of the mission at hover (and no precision landing) the transit floor replaces the hover floor.")
    hover_share_default: dict[str, float] = Field(default_factory=lambda: {"training": 0.5, "cargo": 0.2, "autonomous": 0.5}, description="Default share of the mission flown at hover or low speed, by mission class.")
    gust_factor: float = Field(1.5, description="Gust airspeed used for the cruise-authority check = wind speed x this factor.")
    single_flight_reserve_pct: float = Field(3.0, description="Default landing reserve when the pack is not reused (single-flight aircraft).")
    thermal_fraction_by_minutes: list[list[float]] = Field(
        default_factory=lambda: [[3.0, 1.0], [10.0, 0.9], [20.0, 0.8], [40.0, 0.7], [90.0, 0.6]],
        description="Per-flight heat: share of the motor's continuous rating that stays safe for a flight of N minutes (ratings are quoted for 60-180 s). Interpolated.",
    )
    esc_headroom_single_flight: float = Field(0.05, description="ESC headroom for a single-flight aircraft, where cumulative heat damage is irrelevant.")

    # --- battery temperature and motor-out (PHY-005, PHY-006) --------------------------------
    ir_temp_coeff_per_c: float = Field(0.03, description="Fractional rise of a cell's internal resistance per degree C of ambient below the datasheet reference; a LiPo roughly doubles its resistance between 25 C and 0 C. Cold packs sag more and land earlier.")
    ir_reference_c: float = Field(25.0, description="Ambient temperature at which datasheet internal resistance is quoted.")
    tether_power_fraction: float = Field(0.8, description="Share of a tether's continuous power the hover of a tethered aircraft may draw; the rest is left for gusts, climb and manoeuvre (DECISIONS.md section 2).")
    tether_reserve_min: float = Field(3.0, description="Minutes of hover the pack of a tethered aircraft must hold on its own: the time to come down from its height and land when the ground power fails.")
    motor_out_twr: float = Field(1.2, description="With one motor failed on a hexa and its opposite throttled back for yaw balance, the four remaining rotors' derated thrust over weight must reach this to hold altitude and land under control.")

    # --- motor heat (ENG-030, ENG-132) ---------------------------------------------------
    motor_thermal_derate_per_10c: float = Field(0.05, description="Share of a motor's continuous current rating lost per 10 C of ambient above the rating reference.")
    motor_rating_reference_c: float = Field(25.0, description="Ambient temperature at which motor continuous ratings are quoted.")
    motor_thermal_time_constant_s: float = Field(600.0, description="First-order thermal time constant of a multirotor motor: how fast it approaches its steady temperature.")
    motor_temp_rise_rated_c: float = Field(60.0, description="Steady-state winding temperature rise at the continuous current rating; the rise scales with current squared.")
    motor_temp_rise_allowed_c: float = Field(45.0, description="Temperature rise a reusable airframe's motors may reach by the end of a flight; below the rated rise so windings last hundreds of flights.")

    # --- geometry, display and placement (ENG-029, ENG-034, ENG-041, ENG-075) ------------
    max_tip_mach: float = Field(0.60, description="Propeller tip Mach at full throttle above which compressibility losses and noise rise sharply; a WARN proof.")
    climb_display_cap_ms: float = Field(30.0, description="Climb rates above this are reported as '> cap': the solver's figure is not meaningful there.")
    ceiling_display_cap_m: float = Field(6000.0, description="Service ceilings above this are reported as '> cap'.")
    cg_envelope_fraction: float = Field(0.10, description="Longitudinal centre of gravity must stay within this fraction of the wheelbase from the motor-circle centre, spool full and paid out.")
    screw_engagement_diameters: float = Field(1.5, description="Thread engagement of a motor mount screw into the motor base, as a multiple of the screw diameter; screw length = arm thickness + this x diameter (build guide, OUT-011).")
    printed_bracket_base_mm: float = Field(3.0, description="Wall thickness of a printed load-bearing bracket at zero load (release bracket, spool mount), mm; the per-kg term adds to it (OUT-018).")
    printed_bracket_mm_per_kg: float = Field(0.5, description="Extra wall thickness of a printed load-bearing bracket per kilogram of rated load, mm/kg (OUT-018).")
    # ---- workshop rules (11_WORKSHOP): margins on the shop equipment, not on the aircraft
    workshop_iron_w_small: float = Field(60.0, description="Soldering station power the workshop needs for builds whose pack leads are thinner than the heavy-lead gauge, W (WSH-010).")
    workshop_iron_w_heavy: float = Field(100.0, description="Soldering station power when any pack lead is at or thicker than `workshop_heavy_lead_awg`, W (WSH-010).")
    workshop_heavy_lead_awg: int = Field(10, description="Pack-lead gauge (AWG number; smaller is thicker) from which the heavy soldering station and the crimp tooling are required (WSH-010).")
    workshop_stand_margin: float = Field(1.2, description=("Thrust-stand rating over the most thrust any motor of the shop's builds makes on the stand at its "
                                                           "pack's full charge (physics stand_thrust: its figures measured on the build's propeller, taken up to "
                                                           "that voltage, and its coefficient model there; WSH-010)."))
    workshop_scale_margin: float = Field(1.2, description="Precision-scale capacity over the heaviest build's all-up mass (WSH-010).")
    workshop_charge_hours_per_day: float = Field(8.0, description="Hours per day the chargers run when sizing charger channels from the sortie schedule (WSH-012).")
    workshop_hours_per_small_aircraft: float = Field(6.0, description="Build hours per aircraft under 2 kg all-up, for throughput planning (WSH-010).")
    workshop_hours_per_large_aircraft: float = Field(16.0, description="Build hours per aircraft at or above 2 kg all-up, for throughput planning (WSH-010).")
    pack_position_fraction: float = Field(0.0, description="Pack position along the fuselage as a fraction of half the wheelbase (0 = centred, positive aft).")
    cargo_position_fraction: float = Field(0.0, description="Cargo hook position as a fraction of half the wheelbase (0 = under the centre).")
    spool_position_fraction: float = Field(0.35, description="Fibre spool position aft of the centre, as a fraction of half the wheelbase.")
    fibre_density_g_cm3: float | None = Field(
        None, gt=0,
        description=("Density of a coated optical fibre, g/cm3, a physical property and no margin: turns a fibre kit's printed diameter into "
                     "the mass per metre it pays out at (density x pi d^2 / 4) when the kit states none. Unset until its reading is saved "
                     "under value_sources['fibre_density_g_cm3']; unset, a kit that states only a diameter pays out nothing, the whole spool "
                     "stays aboard and the Fibre payout proof is UNVERIFIED (PHY-018)."))
    compute_position_fraction: float = Field(-0.25, description="Onboard computer and forward avionics position, forward of the centre (negative), as a fraction of half the wheelbase; balances a spool.")
    compass_standoff_mm: float = Field(80.0, description="Distance a GPS/compass should keep from pack leads and ESCs; given as guidance on a WARN proof.")

    # --- radio links (PHY-014) -------------------------------------------------------------
    link_fade_margin_db: float = Field(20.0, description="Fade margin on every radio link the mission flies on (control, video, the fibre build's RF backup), dB: at the mission's farthest point the free-space received power must exceed the receiver's sensitivity by this much. It covers the losses free-space path loss leaves out: multipath and ground-reflection nulls, body and airframe shadowing, polarisation mismatch and antenna pattern loss off the main lobe; the budget takes the makers' power and gain figures as given and counts no cable or connector loss, so such a loss also comes out of this margin. A closed link whose parts print no budget figures (ENG-142) keeps it too: its maker's stated maximum range, stated unobstructed and free of interference, is read as the distance at which the received power falls to the sensitivity, and the link reaches that range shortened by this margin in free space, x 10^(-margin/20) (a tenth at 20 dB). 20 dB is the low end of the 'minimum fade margin of 20 to 30 dB' that Campbell Scientific application note 3RF-F, The Link Budget and Fade Margin (9/16, section 8), sets as the design goal for a highly reliable, mission critical link; conservative and standard keep it. The same note says a margin under 10 dB calls for every possible option to improve it: 10 dB is the minimal profile's value. Overrides start at 0 dB (free space, no allowance) and have no ceiling: the note's 20 to 30 dB is a minimum to design for, not a limit, so a user may keep more.")

    # --- search (ENG-033, ENG-105, ENG-107) ---------------------------------------------
    optimise_cruise_speed: bool = Field(True, description="When the user leaves cruise speed blank, fly the speed that maximises range (the Glauert bowl minimum) instead of the class default.")
    cruise_speed_search_kmh: list[float] = Field(default_factory=lambda: [20.0, 150.0, 5.0], description="[min, max, step] in km/h scanned for the range-optimal cruise speed.")
    prop_pin_tolerance_small_in: float = Field(0.3, description="A pinned propeller size matches catalogue props within this many inches below the large-prop threshold.")
    prop_pin_tolerance_large_in: float = Field(1.0, description="... and within this many inches at or above the threshold.")
    prop_pin_large_threshold_in: float = Field(13.0, description="Propeller diameter from which the large pin tolerance applies.")
    alternatives_default: int = Field(4, description="Alternatives returned next to the best build when the caller does not say.")
    search_beam_per_class: int = Field(3, description="Motor + propeller combinations evaluated per layout and propeller diameter and per ranking, each then by the objective (ENG-103): the strongest by the thrust per unit mass the motor can drive at its top cell count, and the most efficient (grams per watt) at the class's reference hover thrust among the pairs able to make it. Raise it for a wider search; 0 evaluates every combination. Not a cap on what can be built: every class is still searched.")
    search_batteries_per_cells: int = Field(6, description="Distinct capacity classes tried per cell count, smallest first, best of each class by the objective (ENG-103). 0 tries every pack.")
    search_series_max: int = Field(4, description="The most identical batteries the search joins in series into one pack, for a cell count the catalogue holds no battery of (DECISIONS.md section 9): two 6S for 12S, three 8S for 24S; a count that would take more is not tried. 0 tries any count. A selection that states a longer string is still evaluated.")

    # --- confidence and reliability inputs (ENG-111, ENG-091, ENG-092) ------------------
    thrust_power_correlation: float = Field(-0.5, description="Correlation between a rotor unit's thrust error and its power error in the Monte Carlo: negative means a unit making less thrust than published also draws more power for the same thrust.")
    failure_report_penalty: float = Field(0.10, description="Reliability index deducted per owner-recorded field failure report (catalogue failure_reports.json), up to failure_report_penalty_max.")
    failure_report_penalty_max: float = Field(0.40, description="Largest total deduction field failure reports may apply to one component.")
    reliability_weights: dict[str, float] = Field(
        default_factory=lambda: {"data_completeness": 0.35, "independent_tests": 0.15, "store_rating": 0.15, "review_volume": 0.10,
                                 "sourcing_depth": 0.10, "support": 0.10, "price_stability": 0.05},
        description="Weights of the reliability index inputs (they sum to 1). price_stability comes from the listing history: a part whose price swings is a part whose supply is unsettled.",
    )

    # --- margin profiles: defaults the user starts from, and what a user may change per build ----
    margin_profiles: dict[str, dict[str, float]] = Field(
        default_factory=lambda: {
            # "conservative" is the table's own defaults (listed here so the profile is explicit and editable).
            "conservative": {"thrust_derate": 0.70, "min_twr_calm": 1.9, "min_twr_moderate": 2.1, "min_twr_strong": 2.5,
                             "hover_current_fraction_max": 0.60, "max_duty_hover": 0.80, "esc_headroom": 0.25, "battery_c_margin": 1.25,
                             "connector_cont_margin": 1.5, "pdb_cont_margin": 1.5, "bec_headroom": 0.30, "max_pack_mass_fraction": 0.70, "min_climb_rate_ms": 3.0,
                             "tip_clearance_fraction": 0.10, "confidence_flag_below": 0.60, "confidence_refuse_below": 0.40,
                             "link_fade_margin_db": 20.0},
            # "standard": the margins a careful builder of a recoverable aircraft uses.
            "standard": {"thrust_derate": 0.80, "min_twr_calm": 1.7, "min_twr_moderate": 1.9, "min_twr_strong": 2.2,
                         "hover_current_fraction_max": 0.70, "max_duty_hover": 0.85, "esc_headroom": 0.15, "battery_c_margin": 1.15,
                         "connector_cont_margin": 1.3, "pdb_cont_margin": 1.3, "bec_headroom": 0.20, "max_pack_mass_fraction": 0.75, "min_climb_rate_ms": 2.0,
                         "tip_clearance_fraction": 0.08, "confidence_flag_below": 0.50, "confidence_refuse_below": 0.30,
                         "link_fade_margin_db": 20.0},  # the 3RF-F note gives no figure between its 20 dB goal and its 10 dB floor
            # "minimal": expendable one-way missions, bench and test platforms, cost-driven designs. Physics still rules;
            # the aircraft simply flies with little authority to spare. The engine says so on every output.
            "minimal": {"thrust_derate": 0.90, "min_twr_calm": 1.4, "min_twr_moderate": 1.5, "min_twr_strong": 1.8,
                        "hover_current_fraction_max": 0.85, "max_duty_hover": 0.92, "esc_headroom": 0.05, "battery_c_margin": 1.05,
                        "connector_cont_margin": 1.1, "pdb_cont_margin": 1.1, "bec_headroom": 0.10, "max_pack_mass_fraction": 0.80, "min_climb_rate_ms": 1.0,
                        "tip_clearance_fraction": 0.05, "confidence_flag_below": 0.40, "confidence_refuse_below": 0.20,
                        "link_fade_margin_db": 10.0},  # the 3RF-F note's floor
        },
        description="Named margin regimes a user can pick per build. 'conservative' is the default. Values override the table for that build.",
    )
    user_adjustable: list[str] = Field(
        default_factory=lambda: ["thrust_derate", "min_twr_calm", "min_twr_moderate", "min_twr_strong", "hover_current_fraction_max",
                                 "max_duty_hover", "esc_headroom", "battery_c_margin", "connector_cont_margin", "pdb_cont_margin", "connector_peak_factor",
                                 "bec_headroom", "max_pack_mass_fraction", "min_climb_rate_ms", "tip_clearance_fraction", "tip_clearance_min_mm",
                                 "headwind_fraction_one_way", "headwind_fraction_round_trip", "wind_ms_calm", "wind_ms_moderate", "wind_ms_strong",
                                 "ceiling_twr", "confidence_flag_below", "confidence_refuse_below", "twr_at_voltage",
                                 "min_twr_transit", "min_cruise_authority", "hover_share_threshold", "gust_factor", "single_flight_reserve_pct", "esc_headroom_single_flight",
                                 "max_tip_mach", "cg_envelope_fraction", "motor_out_twr", "link_fade_margin_db", "tether_power_fraction", "tether_reserve_min"],
        description="Policy values a user may override for a single build (margins and assumptions, never physics constants).",
    )
    override_limits: dict[str, list[float | None]] = Field(
        default_factory=lambda: dict[str, list[float | None]]({"thrust_derate": [0.5, 1.0], "min_twr_calm": [1.15, 5.0], "min_twr_moderate": [1.15, 5.0], "min_twr_strong": [1.15, 6.0],
                                 "hover_current_fraction_max": [0.3, 1.0], "max_duty_hover": [0.5, 0.98], "esc_headroom": [0.0, 1.0], "battery_c_margin": [1.0, 3.0],
                                 "connector_cont_margin": [1.0, 3.0], "pdb_cont_margin": [1.0, 3.0], "connector_peak_factor": [1.0, 4.0], "bec_headroom": [0.0, 1.0], "max_pack_mass_fraction": [0.3, 0.9],
                                 "min_climb_rate_ms": [0.0, 15.0], "tip_clearance_fraction": [0.0, 0.5], "tip_clearance_min_mm": [0.0, 100.0],
                                 "headwind_fraction_one_way": [0.0, 1.0], "headwind_fraction_round_trip": [0.0, 1.0], "wind_ms_calm": [0.0, 30.0],
                                 "wind_ms_moderate": [0.0, 30.0], "wind_ms_strong": [0.0, 40.0], "ceiling_twr": [1.05, 3.0],
                                 "confidence_flag_below": [0.0, 1.0], "confidence_refuse_below": [0.0, 1.0],
                                 "min_twr_transit": [1.15, 4.0], "min_cruise_authority": [1.05, 4.0], "hover_share_threshold": [0.0, 1.0], "gust_factor": [1.0, 3.0],
                                 "single_flight_reserve_pct": [0.0, 30.0], "esc_headroom_single_flight": [0.0, 1.0],
                                 "max_tip_mach": [0.4, 0.9], "cg_envelope_fraction": [0.02, 0.3], "motor_out_twr": [1.0, 3.0],
                                 "link_fade_margin_db": [0.0, None], "tether_power_fraction": [0.3, 1.0], "tether_reserve_min": [0.5, 30.0]}),
        description="Allowed range [min, max] for each user override; null leaves that side open (a margin with a floor and no ceiling). A thrust-to-weight floor below 1.15 cannot hover with any authority, so it is refused.",
    )

    @model_validator(mode="after")
    def _density_has_its_source(self) -> Policy:
        """A fibre density is a reading from a third party: set only with its source saved under value_sources (rule 3)."""
        if self.fibre_density_g_cm3 is not None and "fibre_density_g_cm3" not in self.value_sources:
            raise ValueError("fibre_density_g_cm3 is set without value_sources['fibre_density_g_cm3']: a density enters the policy only with its source")
        return self

    @field_validator("figure_of_merit_pitch_factor")
    @classmethod
    def _pitch_factor_entries(cls, v: list[list[float]]) -> list[list[float]]:
        """Each entry is [diameter in, pitch ratio, factor], all three above zero, one factor per diameter and pitch ratio."""
        seen: set[tuple[float, float]] = set()
        for e in v:
            if len(e) != 3 or not all(x > 0 for x in e):
                raise ValueError(f"figure_of_merit_pitch_factor entry {e} is not [diameter in, pitch ratio, factor] with all three above zero")
            if (e[0], e[1]) in seen:
                raise ValueError(f"figure_of_merit_pitch_factor gives {e[0]:g} in at pitch ratio {e[1]:g} twice")
            seen.add((e[0], e[1]))
        return v

    def margin_keys(self) -> list[str]:
        return list(self.margin_profiles["conservative"].keys())

    def with_profile(self, name: str) -> Policy:
        """The policy under a margin profile. 'conservative' means the table's own current values (so an admin edit of a
        default reaches every build); 'standard' and 'minimal' apply their explicit margin dicts on top."""
        if name not in self.margin_profiles:
            raise ValueError(f"unknown margin profile '{name}'; known: {', '.join(self.margin_profiles)}")
        if name == "conservative":
            return self.model_copy()
        return self.model_copy(update=dict(self.margin_profiles[name]))

    def profile_values(self, name: str) -> dict[str, float]:
        """The margin values a profile would use, for display: conservative reads the live table."""
        keys = self.margin_keys()
        p = self.with_profile(name)
        return {k: getattr(p, k) for k in keys}

    def with_overrides(self, overrides: dict[str, float | str]) -> Policy:
        """Apply per-build overrides after checking each key is adjustable and inside its limits. A limit side that is
        None, or a key with no limits entry, is open on that side; NaN and infinity are never a value."""
        bad: list[str] = []
        clean: dict = {}
        for k, v in overrides.items():
            if k not in self.user_adjustable:
                bad.append(f"'{k}' is not a user-adjustable value")
                continue
            if k == "twr_at_voltage":
                if v not in ("nominal", "full"):
                    bad.append("twr_at_voltage must be 'nominal' or 'full'")
                    continue
                clean[k] = v
                continue
            lo, hi = self.override_limits.get(k, [None, None])
            try:
                fv = float(v)
            except (TypeError, ValueError):
                bad.append(f"'{k}' must be a number")
                continue
            if not math.isfinite(fv):
                bad.append(f"'{k}'={fv} is not a finite number")
                continue
            if (lo is not None and fv < lo) or (hi is not None and fv > hi):
                if lo is not None and hi is not None:
                    bad.append(f"'{k}'={fv} is outside the allowed range {lo}-{hi}")
                else:
                    bad.append(f"'{k}'={fv} is below the allowed minimum {lo}" if lo is not None else f"'{k}'={fv} is above the allowed maximum {hi}")
                continue
            clean[k] = fv
        if bad:
            raise ValueError("; ".join(bad))
        return self.model_copy(update=clean)

    def effective(self, profile: str = "conservative", overrides: dict | None = None) -> Policy:
        """The policy for one build: the named profile, then the user's overrides on top."""
        pol = self.with_profile(profile)
        return pol.with_overrides(overrides or {}) if overrides else pol

    def margins_used(self, profile: str, overrides: dict | None) -> dict:
        eff = self.effective(profile, overrides)
        keys = sorted(set(self.margin_keys()) | set((overrides or {}).keys()))
        return {"profile": profile, "values": {k: getattr(eff, k) for k in keys}, "defaults": {k: getattr(self, k) for k in keys},
                "overrides": dict(overrides or {})}

    def min_twr(self, wind: str) -> float:
        return {"calm": self.min_twr_calm, "moderate": self.min_twr_moderate, "strong": self.min_twr_strong}[wind]

    def wind_ms(self, wind: str) -> float:
        return {"calm": self.wind_ms_calm, "moderate": self.wind_ms_moderate, "strong": self.wind_ms_strong}[wind]

    @classmethod
    def load(cls, path: str | Path) -> Policy:
        with open(path) as f:
            return cls.model_validate(json.load(f))

    def save(self, path: str | Path) -> None:
        with open(path, "w") as f:
            json.dump(self.model_dump(mode="json"), f, indent=2)

    # ------------------------------------------------------------------ licences of the values read from a third party (CAT-022)
    def licence_audit(self) -> dict[str, list[str]]:
        """Policy value -> the flags that keep it out of a public Rotorforge, as `Catalogue.licence_audit` flags a component:
        'private_use:<source>' for a private-use licence on its source, 'paid:<source>:<cost>' for a paid source (`value_sources`).
        Empty when nothing is flagged."""
        out: dict[str, list[str]] = {}
        for key, vs in sorted(self.value_sources.items()):
            flags: list[str] = []
            if vs.source.licence == Licence.PRIVATE_USE:
                flags.append(f"private_use:{vs.source.id}")
            if vs.source.is_paid:
                flags.append(f"paid:{vs.source.id}:{vs.source.cost.value}")
            if flags:
                out[key] = flags
        return out

    def paid_sources(self) -> list[Source]:
        """The sources of policy values that cost money, each once (the catalogue's `paid_sources` for the policy table)."""
        seen: dict[str, Source] = {}
        for vs in self.value_sources.values():
            if vs.source.is_paid:
                seen.setdefault(vs.source.id, vs.source)
        return list(seen.values())

    def public_view(self) -> Policy:
        """What a public Rotorforge may ship, as `Catalogue.public_view` leaves out the components its audit flags: a copy in which
        every value the licence audit flags is empty (an empty table: the engine then reads no such figure, and its notes say so)
        and its source entry is gone. Its hash differs from this table's, so a result names which table it was computed with."""
        flagged = self.licence_audit()
        update: dict = {key: type(getattr(self, key))() for key in flagged}
        update["value_sources"] = {k: v for k, v in self.value_sources.items() if k not in flagged}
        return self.model_copy(update=update)

    def describe(self) -> list[dict]:
        """Every policy value with its meaning, for an admin page, each value as JSON (a value's source as its record, dates as ISO
        text), so the API returns it as it stores it."""
        vals = self.model_dump(mode="json")
        return [{"name": name, "value": vals[name], "meaning": field.description} for name, field in type(self).model_fields.items()]

    # ------------------------------------------------------------------ versioning (ENG-002)
    def diff(self, other: Policy) -> dict[str, tuple]:
        """{value name: (this, other)} for every value that differs; version and changelog are not values."""
        out: dict[str, tuple] = {}
        for name in type(self).model_fields:
            if name in ("version", "changelog"):
                continue
            a, b = getattr(self, name), getattr(other, name)
            if a != b:
                out[name] = (a, b)
        return out

    def bump(self, change: str, who: str = "admin", on: str | None = None) -> Policy:
        """A copy with version + 1 and a changelog entry describing the change."""
        from datetime import date as _date

        entry = {"version": self.version + 1, "date": on or _date.today().isoformat(), "who": who, "change": change}
        return self.model_copy(update={"version": self.version + 1, "changelog": [*self.changelog, entry]})

    def hash(self) -> str:
        """sha256 (16 hex) of the policy values, version and changelog excluded: names the table a result was computed with (ENG-121)."""
        import hashlib

        data = self.model_dump(exclude={"version", "changelog"})
        return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:16]
