# 03 — The engine package (`rotorforge_engine/`)

Pure Python. Entry point: `Engine(catalogue, policy).build(req) -> Build | Refusal`,
`Engine.feasibility(req) -> Feasibility` and `Engine.reevaluate(build, swaps) -> Build | Refusal`.
This document lists every module and function, what it does, and its checklist status. Physics
equations are in `05_PHYSICS.md`. State on 2026-10-09 after the 03/04 development round: every
engine item is built and has a named passing test (106 tests in `tests/`).

## Module map

```
rotorforge_engine/
  __init__.py            exports Engine, Catalogue, Policy, RequirementSet, Build, Refusal, Feasibility, __version__
  version.py             __version__ (its own module so result metadata can import it without a cycle)
  policy.py              Policy (93 values) — load/save/describe; version, changelog, diff, bump, hash
  schema/                components, provenance, listings, requirements, results
  physics/               atmosphere (+ speed of sound), motor (KV/Rm/Io), propeller (CT/CP + calibration), battery, rotor (+ tip Mach), performance
  geometry/layout.py     wheelbase, spacing, tip clearance, frame fit
  geometry/cg.py         longitudinal centre of gravity from placement rules
  electrical/sizing.py   ESC, pack, connector, wire, BEC and UART checks; rail assignment; hardware mass
  assembly.py            Selection -> Assembled (Aircraft + mass table + geometry + CG); rotor-unit cache
  compat/rules.py        proofs(): 24 field-vs-field interface checks
  optimise/avionics.py   control-system-first avionics plan; per-candidate charger and regulator picks
  optimise/reliability.py reliability index per component (policy weights, failure reports, price stability)
  optimise/search.py     evaluate(), enumerate_candidates() (beam, battery classes, 2P, pins), rank() with score terms
  confidence/montecarlo.py evaluate(): P(all requirements met) with correlated thrust/power and per-check sigma margins
  margins.py             margins derived from design lifetime, mission profile and ambient (derive(), apply())
  engine.py              Engine: build(), feasibility(), reevaluate(), refusal logic, run metadata
  outputs/               see 10_OUTPUTS.md
  catalog/               see 06_CATALOGUE_INGESTION.md
```

## policy.py

`class Policy(BaseModel)` — every margin, derate and fallback with a `description`.
Methods: `min_twr(wind)`, `wind_ms(wind)`, `load(path)`, `save(path)`, `describe()`, `diff(other)`, `bump(change, who, on)`, `hash()`,
`with_profile`, `with_overrides`, `effective`, `margins_used`, `margin_keys`.
Default file: `catalog_data/policy/default.json` (version 2; regenerate with `Policy().bump(...).save(...)` after adding a field —
`tests/test_policy_version.py` fails when the file drifts from the code defaults).

Values (93). Milestone 1 (54): thrust_derate 0.70; min_twr_{calm,moderate,strong} 1.9/2.1/2.5; wind_ms_* 5/10/15;
headwind_fraction_{one_way,round_trip} 1.0/0.5; hover_throttle_target_{min,max} 0.40/0.60;
hover_current_fraction_max 0.60; max_pack_mass_fraction 0.70; min_climb_rate_ms 3.0; ceiling_twr 1.3;
max_duty_hover 0.80; esc_headroom 0.25; battery_c_margin 1.25; bec_headroom 0.30;
wire_current_density_a_per_mm2 13; connector_peak_factor 3.0; connector_cont_margin 1.5;
pack_burst_factor_default 1.5; connector_limits_a {XT30 30, XT60 60, XT90 90, AS150 150, XT150 150, EC5 120};
tip_clearance_fraction 0.10; tip_clearance_min_mm 15; ocv_per_cell (5 chemistries); default_ir_mohm_per_cell;
cruise_speed_kmh_default {training 50, cargo 40, autonomous 25}; cd_a_ref_m2 0.012; wheelbase_ref_m 0.224;
cd_a_exponent 1.6; cargo_density_kg_m3 500; cd_cargo 1.05; twr_at_voltage "nominal"; avionics_overhead_w 3;
hardware_mass_{fixed_g 20, fraction 0.05, per_amp_g 0.8}; frame_spec_mass_{ref_g 120, exponent 1.6, hexa_factor 1.35};
frame_mtow_{ref_g 1200, exponent 1.6}; frame_spec_reliability 0; figure_of_merit_by_diameter (7 points);
electrical_efficiency_fallback 0.78; fallback_uncertainty 0.20; air_density_sea_level 1.225;
monte_carlo_samples 2000; confidence_flag_below 0.60; confidence_refuse_below 0.40;
reliability_floor_cheap 0.50; min_us_seller_bonus 0.10.
Design-lifetime and mission-profile values (added 2026-10-09, used by `margins.py`): min_twr_transit 1.3; min_cruise_authority 1.3;
hover_share_threshold 0.10; hover_share_default {training 0.5, cargo 0.2, autonomous 0.5}; gust_factor 1.5; single_flight_reserve_pct 3;
thermal_fraction_by_minutes [(3 min, 1.0), (10, 0.9), (20, 0.8), (40, 0.7), (90, 0.6)]; esc_headroom_single_flight 0.05.
Margin-profile machinery (3 values): `margin_profiles`, `user_adjustable`, `override_limits` — next paragraph.
03/04 round (2026-10-09, 28 values): version 1, changelog []; motor_thermal_derate_per_10c 0.05; motor_rating_reference_c 25;
motor_thermal_time_constant_s 600; motor_temp_rise_rated_c 60; motor_temp_rise_allowed_c 45; max_tip_mach 0.60; climb_display_cap_ms 30;
ceiling_display_cap_m 6000; cg_envelope_fraction 0.10; pack_position_fraction 0; cargo_position_fraction 0; spool_position_fraction 0.35;
compute_position_fraction -0.25; compass_standoff_mm 80; optimise_cruise_speed true; cruise_speed_search_kmh [20, 150, 5];
prop_pin_tolerance_{small_in 0.3, large_in 1.0}; prop_pin_large_threshold_in 13; alternatives_default 4; search_beam_per_class 3;
search_batteries_per_cells 6; thrust_power_correlation -0.5; failure_report_penalty 0.10; failure_report_penalty_max 0.40;
reliability_weights {data_completeness 0.35, independent_tests 0.15, store_rating 0.15, review_volume 0.10, sourcing_depth 0.10, support 0.10, price_stability 0.05}.

Margin profiles and overrides (added 2026-10-09): `margin_profiles` {conservative, standard, minimal} each a dict of
15 margin values; `user_adjustable` (32 keys the user may override per build); `override_limits` (allowed numeric range for 31 of them;
`twr_at_voltage` is a choice of `nominal` / `full` instead; a TWR floor below 1.15 is refused);
`with_profile(name)`, `with_overrides(dict)`, `effective(profile, overrides)`,
`margins_used(profile, overrides)`, `margin_keys()`. Physics constants (air density, OCV curves, FM table) are **not** adjustable per build;
the admin edits them in the policy itself. `max_tip_mach` and `cg_envelope_fraction` are adjustable (they are margins).

- [x] ENG-001 `Policy` model with per-value meaning; `load/save/describe` — test: policy saved in catalog_data, used by all tests; tests/test_policy_version.py::test_saved_default_policy_is_versioned_and_equals_the_code_defaults
- [x] ENG-003 Margin profiles with per-build overrides, whitelist and limits — test: tests/test_margins.py::test_policy_profiles_and_overrides
- [x] ENG-002 Policy versioning: `version` + `changelog`, `diff(other)`, `bump(change, who)`, `hash()` of the values alone — test: tests/test_policy_version.py::test_policy_version_bump_diff_and_hash. The API exposes the diff between saved and default under API-007.

## schema/ (see 04_DATA_MODEL.md for field tables)

- [x] ENG-010 `provenance.py`: `PublisherClass`, `Derivation`, `Licence`, `Source` (+ access, cost, terms, robots fields), `FieldProvenance`, `relative_uncertainty()`, `is_reliable()` — tests: test_schema_catalogue::test_uncertainty_grades, test_schema_round::test_source_access_fields_default_safe_and_flag_cost
- [x] ENG-011 `components.py`: 20 component models incl. `Regulator`, `Category`, `PropMount`, `ThrustTable/ThrustPoint`, `REQUIRED_FIELDS`, `ComponentBase.spec_fields/unsourced_fields/is_sourced` (+ `gtin`, `sku_aliases`), `parse_component()` — tests: test_schema_catalogue::test_unsourced_component_is_excluded, test_schema_round::test_regulator_parses_and_gtin_is_gated_like_any_spec_field
- [x] ENG-012 `listings.py`: `Listing` (+ acquisition fields), `FailureReport`, `ListingSummary` (+ price stability, freshness) — tests: test_listing_summary_prefers_us_shipping_and_unit_price, test_schema_round::test_listing_history_and_failure_reports_round_trip_through_the_directory_format
- [x] ENG-013 `requirements.py`: `RequirementSet` (one schema for 3 modes; + `return_empty`, `dev_video`) with derivations, `missing_fields()`, `schema_for_llm()` — test: test_requirements_derive_mission_and_one_way, test_motor_out_forbids_quad
- [x] ENG-014 `results.py`: `Build` (+ run, requirement, selection, score_terms), `Refusal` (+ run), `Feasibility` (+ run), `Performance` (+ displays, footprint, tip Mach, CG, packs over life, cruise speed origin, motor max current), `Proof`, `Part` (+ price date, stale), `MassItem`, `ConfidenceBreakdown` (+ sigma margins, correlation), `BuildSummary` (+ score terms, why not, selection), `RunMeta` — used by every test

## physics/ (equations in 05_PHYSICS.md)

| Function | Does | Status |
|---|---|---|
| `atmosphere.air_density(alt_m, temp_c)` | ISA pressure at altitude, actual temperature → ρ | built |
| `atmosphere.altitude_for_density(rho, temp_c)` | inverse by bisection (ceiling; solver cap `ALTITUDE_SOLVER_CAP_M`) | built |
| `atmosphere.speed_of_sound_ms(temp_c)` | sqrt(γ R T) for the tip Mach proof | built |
| `motor.MotorModel(kv, rm_ohm, io_a, ...)` | DC model; `operating_point(rpm, shaft_w, v_pack)`, `max_rpm_at_voltage(v, torque_fn)` | built |
| `propeller.PropModel(d, pitch, blades, ct0, cp0, fm_fallback)` | `shaft_power`, `rps_for_thrust`, `thrust_at_rps`, `power_at_rps`, `torque_at_rps`, `figure_of_merit` | built |
| `propeller.calibrate_from_table(table, rho, rm, io, kv, eff_fallback)` | ct0/cp0 from any thrust table | built |
| `propeller.typical_ct0(blades, pitch_ratio)` | fallback for RPM estimate only | built |
| `battery.PackModel(...)` | OCV(SoC), sag, `current_for_power`, usable energy | built |
| `battery.default_ir_mohm(chem, cap, policy_mohm)` | fallback internal resistance | built |
| `rotor.RotorUnit` | `state_for_thrust` (table → model → fallback), `max_thrust_n` (min of published-scaled, table, model), `max_rpm`, `tip_mach` | built |
| `rotor.match_table(tables, prop, v_pack)` | choose the table for this prop and voltage | built |
| `performance.Aircraft` | mass model incl. cargo, fibre payout, continuous power, CdA | built |
| `performance.hover_state`, `cruise_power_w`, `induced_velocity_forward` | hover and Glauert forward flight | built |
| `performance.simulate(..., return_empty)` | step discharge: hover endurance, cruise endurance, range, landing voltage; cargo released at the far end of a round trip when asked | built |
| `performance.optimal_cruise_speed_ms` | the ground speed with the least energy per metre (Glauert bowl minimum) | built |
| `performance.display_clamped`, `packs_over_life` | '> cap' display of solver bounds; packs consumed over the design life | built |
| `performance.max_climb_rate_ms` (cap `CLIMB_SOLVER_CAP_MS`), `service_ceiling_m`, `max_payload_g`, `thrust_to_weight`, `twr_voltage`, `drag_area_m2` | checks and envelope | built |

- [x] ENG-020 atmosphere — tests: test_air_density_*, test_altitude_for_density_inverts
- [x] ENG-021 motor DC model — test: test_motor_dc_model_power_balance
- [x] ENG-022 propeller coefficients + calibration round trip — test: test_prop_coefficient_calibration_roundtrip
- [x] ENG-023 momentum-theory fallback — test: test_momentum_theory_fallback_scales_with_thrust
- [x] ENG-024 battery OCV/sag — test: test_battery_sag_and_ocv
- [x] ENG-025 rotor table interpolation with density correction — test: test_table_interpolation_matches_model_at_table_points
- [x] ENG-026 mission simulation: payload, spool payout, headwind — tests: test_payload_reduces_endurance..., test_spool_payout_extends_range, test_headwind_costs_range
- [x] ENG-027 Glauert bowl — test: test_glauert_cruise_power_has_a_bowl
- [x] ENG-028 density altitude reduces max thrust — test: test_density_altitude_reduces_max_thrust
- [x] ENG-035 Per-check "margin to limit" on the result (`requirement_checks[].margin`, how far above or below the limit as a fraction) and per-check sigma margins in the confidence (pairs with ENG-112) — test: tests/test_search_round.py::test_margins_to_limits_are_reported
- [x] ENG-029 Climb and ceiling display clamps: `climb_rate_display` / `ceiling_display` read "> 30 m/s" / "> 6000 m" (policy caps) when the solver sits on its bound, with `*_clamped` flags and a note — tests: tests/test_physics_round.py::test_display_clamps_report_greater_than_cap, test_build_reports_climb_and_ceiling_displays
- [x] ENG-030 Motor thermal model: the allowed hover fraction is derated with ambient above the rating reference (policy `motor_thermal_derate_per_10c`, `motor_rating_reference_c`), recorded as `ambient_derate` in the derived margins — tests: tests/test_margins_heat.py::test_hot_ambient_lowers_the_allowed_hover_fraction, test_hot_ambient_reaches_the_build
- [x] ENG-031 Round trip with cargo drop: `RequirementSet.return_empty` (off by default) flies the out leg loaded and the return leg empty; the turnaround distance is solved by a damped fixed point — test: tests/test_physics_round.py::test_return_leg_flown_empty_extends_the_range
- [x] ENG-032 Parallel packs: when a candidate fails only on energy (range / endurance) and two packs stay inside the pack mass fraction, the search evaluates 2P of the same pack — test: tests/test_search_round.py::test_parallel_packs_appear_when_only_energy_fails
- [x] ENG-033 Cruise speed optimisation: with the speed blank and policy `optimise_cruise_speed`, each candidate flies the range-optimal speed (scan `cruise_speed_search_kmh`); `Performance.cruise_speed_origin` says user / range-optimal / class default; the derived mission minutes use the chosen speed — test: tests/test_physics_round.py::test_cruise_speed_is_optimised_for_range_when_blank. Behaviour change recorded in 15: the contractor's "autonomous 2 kg 12 km" request now builds at 45 km/h on the fixture.
- [x] ENG-034 Propeller tip Mach at full throttle (`RotorUnit.tip_mach`, policy `max_tip_mach`) as a WARN proof and `Performance.tip_mach` — test: tests/test_physics_round.py::test_tip_mach_is_reported_and_warns_above_the_limit

## geometry/layout.py and geometry/cg.py

`adjacent_spacing_mm(W, N) = W·sin(π/N)`; `min_wheelbase_mm(prop, N, f, c_min)`;
`geometry_for(prop, N, W|None, f, c_min) -> Geometry` (incl. `footprint_mm` = wheelbase + one propeller); `frame_fits(...) -> (bool, why)`.
`cg.estimate_cg(wheelbase, items, envelope_fraction) -> CGResult` with the CG at take-off and at the end of the mission, the envelope and the pack shift that centres it.

- [x] ENG-040 spacing, minimum wheelbase, overlap rejection, spec mode — tests: test_quad_and_hexa_spacing, test_min_wheelbase_grows..., test_frame_fits_rejects_overlap, test_geometry_spec_mode
- [x] ENG-041 Centre-of-gravity estimate from placement (pack, cargo, spool and forward avionics at the policy position fractions; envelope `cg_envelope_fraction` of the wheelbase, spool full and paid out) as a proof — WARN with the pack shift when outside, never FAIL, because placement is the builder's to change; `Performance.cg_offset_mm_full/empty` — tests: tests/test_geometry_round.py::test_cg_estimate_is_on_the_result_and_the_proof_passes, test_cg_outside_the_envelope_says_how_far_to_move_the_pack
- [x] ENG-042 Cargo dimensions against the frame's `payload_bay` and `landing_gear_height_mm` (FAIL when the cargo would touch the ground or not fit; UNVERIFIED when the frame states neither; a frame spec gets the clearance as a requirement) — test: tests/test_geometry_round.py::test_cargo_too_tall_for_the_landing_gear_fails
- [x] ENG-043 Footprint output: `Performance.overall_diameter_mm` always; `footprint_folded_mm` when the frame folds and states `folded_dims` — test: tests/test_geometry_round.py::test_footprint_and_folded_dims_are_reported

## electrical/sizing.py

`wire_awg_for_current`, `connector_for_current`, `esc_check`, `pack_discharge_check` (continuous vs hover, burst vs mission thrust), `connector_check`, `bec_check`, `uart_check`, `motor_outputs_check`, `hardware_mass_g`, `RailLoad`, `rail_assignment(loads, becs, v_pack, cells)`, `loads_of(avionics)`, `board_becs(*boards)`.

- [x] ENG-050 wire and connector sizing — test: test_wire_and_connector_sizing
- [x] ENG-051 ESC headroom per policy — test: test_esc_headroom_policy
- [x] ENG-052 pack discharge continuous/burst and connector continuous/peak — test: tests/test_proofs_explicit.py::test_pack_discharge_and_connector_proofs_pass_on_a_trainer
- [x] ENG-053 BEC rail budget: loads whose input range excludes pack voltage are assigned to a rail; overload → WARN "add a dedicated regulator" when no regulator fits — test: tests/test_proofs_explicit.py::test_rail_budget_warns_when_no_regulator_exists
- [x] ENG-054 Auto-add a regulator component (category `regulator`: input range, output, current) for a load no pack voltage or board rail can feed, or whose rail is overloaded, chosen by objective in `avionics.add_regulators` and added as `regulator_<role>` — test: tests/test_electrical_round.py::test_computer_on_a_quad_gets_its_own_regulator
- [x] ENG-055 Wire gauge per run in the wiring output from the current of that run (pack leads from hover × margin and full throttle / peak factor; distribution and motor leads from the motor's full-throttle current; the computer's regulator run from its draw) — test: tests/test_electrical_round.py::test_wiring_gauges_follow_the_run_currents

## assembly.py

`Selection` (parts for one candidate incl. `fleet`), `FrameSpec`, `Assembled` (+ `cg`), `build_rotor_unit()` (cached per motor, prop, voltage, density and fallback policy),
`motor_max_current()`, `cg_for()`, `assemble()` → mass table (spec/policy labelled), rotor unit with matched table or calibrated coefficients, pack model, drag area, CG, uncertainties by provenance.

- [x] ENG-060 assemble with mass table labelled spec/policy — test: test_every_number_has_a_source_or_is_labelled_policy
- [x] ENG-061 frame spec emitted when no frame fits (mass from policy, reliability 0, warning) — test: 3-inch/large builds in acceptance set
- [x] ENG-062 fibre kit mass split into payout fibre vs canister + airborne unit — test: tests/test_proofs_explicit.py::test_fibre_kit_mass_is_split_into_payout_and_canister
- [x] ENG-063 Integrated powertrain with no bundled prop: the search pairs it with every catalogue prop in the motor's range and mount; the prop's mass and price are counted — test: tests/test_search_round.py::test_powertrain_sold_without_a_prop_gets_a_catalogue_prop
- [x] ENG-064 Hexa with mixed ESC options: dual-channel units count as ceil(rotors / channels) = 3 on a hexa; a 4-in-1 is still refused for six rotors — test: tests/test_electrical_round.py::test_dual_channel_esc_counts_three_units_on_a_hexa

## compat/rules.py — `proofs(asm, req, policy, rho, tip_mach=None) -> list[Proof]`

Interfaces proved (state OK / FAIL / WARN / UNVERIFIED):
1 motor bolt pattern ↔ frame arms; 2 propeller mount ↔ motor (mount type or bore/shaft);
3 propeller size within motor's range or published table; 4 propeller ↔ frame max prop and tip clearance;
5 FC mount ↔ frame (plate frames accept any); 6 cell count ↔ motor/ESC/FC; 7 motor current ↔ ESC headroom;
8 FC motor outputs and ESC channels ≥ rotors; 9 pack discharge (continuous vs hover, burst vs mission thrust) and connector; full-throttle pack-limited WARN;
10 hover current vs motor rating (the derived thermal fraction incl. ambient); 11 control system ↔ firmware (offboard for autonomy; ArduPilot/PX4 for hexa);
12 camera ↔ VTX system; antenna ↔ VTX connector; VTX ↔ pack voltage; camera ↔ fibre kit video input; fibre kit ↔ FC control; fibre length ↔ mission; release rating ↔ cargo; cameras ↔ compute CSI ports;
13 regulated rails incl. regulators as supplies; 14 UART budget; 15 battery ↔ frame bay; 16 frame takeoff rating;
17 receiver ↔ radio handset protocol and band; 18 goggles / monitor ↔ video system or fibre ground unit output; 19 cargo ↔ payload bay and landing gear;
20 regulator ↔ its load and the pack; 21 propeller tip Mach (WARN); 22 centre of gravity (WARN); 23 charger ↔ pack cells and connector; 24 GPS / compass placement (WARN with guidance).

- [x] ENG-070 all interfaces with UNVERIFIED on missing data — test: tests/test_proofs_explicit.py::test_every_interface_is_proved_and_missing_data_is_unverified (and no FAIL on the reference builds, acceptance set)
- [x] ENG-071 Receiver ↔ radio handset protocol and band (`GroundItem.bands_mhz`; the planner prefers a fitting handset) — test: tests/test_avionics_round.py::test_receiver_and_handset_must_share_protocol_and_band
- [x] ENG-072 Goggles / monitor ↔ video system (`GroundItem.video_systems`) and ↔ fibre ground unit output — test: tests/test_avionics_round.py::test_goggles_must_show_the_video_system
- [x] ENG-073 Charger ↔ pack cells and connector (fleet bucket; the search picks a charger per candidate, `avionics.pick_charger`) — test: tests/test_avionics_round.py::test_charger_must_cover_the_pack
- [x] ENG-074 Compute input voltage ↔ chosen regulator output, regulator input ↔ pack at nominal and full charge, regulator current with headroom — test: tests/test_electrical_round.py::test_computer_on_a_quad_gets_its_own_regulator
- [x] ENG-075 GPS/compass placement WARN with the policy standoff as guidance — test: tests/test_avionics_round.py::test_gps_placement_warns_with_guidance

## optimise/

### avionics.py — `plan_avionics(cat, req, policy, rotors, need_pdb) -> AvionicsPlan`; `pick_charger`, `add_regulators`
Control-system-first roles: radio_fpv → receiver, vtx, camera, antenna (analog), goggles that show the system + a handset on the receiver's band in the ground kit;
fibre_* → shortest sufficient fibre kit, camera matching the kit's video input, long-range RF receiver, release (if cargo), handset + a monitor that takes the ground unit's output (+ ground computer and input bridge for AI ground);
autonomous_onboard → compute, two global-shutter cameras, rangefinder, optical flow, dev receiver (noted), release (if cargo), radio (dev), optional development video;
`needs_gps` → GPS; hexa → PDB. Picks by objective (`_pick`). Per candidate: `pick_charger(bat)` into the fleet bucket and `add_regulators(...)` for loads without a supply.

- [x] ENG-080 avionics plan per control system — tests: test_fibre_human_3kg_10km (roles), test_autonomous_model3_small_platform (roles), test_fibre_ai_ground_same_aircraft_different_ground_kit
- [x] ENG-081 Video system choice by objective when `video_system=auto`: digital for best_reliable when a complete digital set (unit, camera, goggles) exists; analog for cheap — test: tests/test_avionics_round.py::test_video_system_follows_the_objective
- [x] ENG-082 Fibre AI ground: input bridge (`misc` with `kind = input_bridge`) in the ground kit, optional — test: tests/test_avionics_round.py::test_fibre_ai_ground_kit_has_an_input_bridge
- [x] ENG-083 Onboard autonomy: `dev_video` adds an analog transmitter, camera and antenna plus goggles in the ground kit, with a note that the mission does not use them — test: tests/test_avionics_round.py::test_development_video_only_when_requested

### reliability.py — `reliability_index(c, cat, policy) -> (score, parts)`
Inputs: data completeness (KEY_FIELDS per category), independent tests, store rating, review volume, sourcing depth (+US bonus), support, price stability from the listing history; weights in `policy.reliability_weights`; ×0.5 on source conflict; minus the failure-report penalty. Memoised on the catalogue per run.

- [x] ENG-090 reliability index — test: tests/test_reliability_round.py::test_reliability_index_is_bounded_and_itemised
- [x] ENG-091 Field failure reports as an input (`catalog_data/<catalogue>/failure_reports.json`, `FailureReport{component_id, count, source}`; policy `failure_report_penalty`, `_max`) — test: tests/test_reliability_round.py::test_failure_reports_lower_reliability
- [x] ENG-092 Price stability as an input: `ListingSummary.price_stability` = 1 − coefficient of variation of unit prices over `listing_history.json` + current listings; neutral 0.5 without history — test: tests/test_reliability_round.py::test_price_stability_comes_from_the_listing_history

### search.py
`Check` (+ `margin`), `Candidate` (feasible = all checks OK, no FAIL proof, confidence not refused; `failing()`, `score_terms`, cruise speed, tip Mach),
`choose_cruise_speed`, `evaluate(cat, policy, req, sel, plan, seed) -> Candidate` (assembly, cruise speed, derived margins with that speed, simulation, checks incl. frame rating and pack fraction, cost in three buckets, reliability, proofs, confidence, warnings),
`enumerate_candidates(cat, policy, req, max_batteries=None, max_candidates=None, seed)` (layouts × beam of motor/prop per diameter × cells × battery classes × ESC/FC/frame options with per-run caches, the quick thrust gate, the ideal-energy gate, charger and regulator picks, 2P retry),
`finish_selection`, `pin_tolerance_in`, `rank(cands, policy, objective, mission_class, endurance_req, range_req)` with score terms on every candidate.

- [x] ENG-100 enumerate with pruning; evaluate; rank with reliable/cheap objectives, requirement-margin term, hover band term — acceptance tests
- [x] ENG-101 budget as a hard check with scope — test: test_budget_is_a_hard_constraint
- [x] ENG-102 frame rating check (manufacturer or policy estimate) and pack mass fraction — test: tests/test_proofs_explicit.py::test_frame_rating_and_pack_fraction_are_checked
- [x] ENG-103 Performance: rotor units cached per (motor, prop, voltage, density, fallback policy); reliability, sourcing gate and category lists memoised on the catalogue; ESC / FC / frame / prop / battery lookups cached per run; constant-mass discharge legs cost one power evaluation; a per-diameter beam of motor + prop combinations and one pack per capacity class (both policy values, see ENG-134) — measured 0.17–0.34 s pinned and 0.8–0.9 s unpinned on a 2,000-part fixture (target < 1 s) — test: tests/test_performance_large.py::test_large_catalogue_builds_quickly (fixture: tests/fixtures/large_catalogue.py, TST-003)
- [x] ENG-104 Search diversity: alternatives always include the best build of the other layout and the cheapest feasible build when they exist and differ from the best — test: tests/test_search_round.py::test_alternatives_are_diverse_and_explained
- [x] ENG-105 `prop_size_in` pin tolerance by class (policy ±0.3 in below 13 in, ±1 in from 13 in) — test: tests/test_search_round.py::test_prop_pin_tolerance_depends_on_the_class
- [x] ENG-106 Cells, prop size and layout pins named in the refusal's `what_to_relax` — test: tests/test_search_round.py::test_refusal_names_the_pins
- [x] ENG-107 `Engine.build(req, alternatives, max_candidates)`: alternatives default from the policy; a candidate budget that, when it bites, is reported in the skipped reasons so a refusal never pretends the catalogue was exhausted; the API exposes both as query params (API-003) — test: tests/test_search_round.py::test_alternatives_and_candidate_budget_are_parameters

## margins.py — `derive(req, policy, cruise_speed_kmh=None) -> DerivedMargins`, `apply(policy, dm, wind) -> Policy`

Inputs: `design_life_flights`, `pack_reused`, `hover_share` (default by class), `precision_landing`, `gust_ms` (default wind × gust_factor),
`reserve_pct` (honoured when the user set it), `temperature_c`, the cruise speed the candidate flies. Derives: reserve (single-flight default when the pack is not reused), hover floor (profile wind
floor, or `min_twr_transit` for a transit mission), thermal fraction (single flight: the per-flight curve; reusable: min of the per-flight curve, the cumulative heat model
`cumulative_heat_fraction(minutes)` and the profile cap, with the binding one named), ambient derate of the motor rating, ESC headroom (`esc_headroom_single_flight` for single-flight),
cruise-authority floor, mission minutes. `apply()` copies the policy with those floors so every downstream check uses them; the physics constants are untouched.

- [x] ENG-127 `derive()`: single-flight releases life insurance (reserve, thermal cap, ESC headroom), never the per-flight heat limit — test: tests/test_lifetime.py::test_single_flight_releases_life_insurance_not_physics
- [x] ENG-128 per-flight thermal fraction from mission minutes (policy curve) — test: test_per_flight_heat_depends_on_flight_length
- [x] ENG-129 transit mission → take-off floor; precision landing keeps the hover floor; `apply()` leaves physics constants alone — test: test_transit_mission_uses_takeoff_floor_and_cruise_authority
- [x] ENG-130 `cruise_authority` check on every build, in the Monte Carlo, in refusals (constraint `cruise_authority` with what to relax), on `Performance` — tests: test_lifetime_changes_the_build_and_is_visible, test_cruise_authority_is_a_real_check
- [x] ENG-131 `MarginsUsed.derived` with origins on every result; explanations state the derived margins — same tests
- [x] ENG-132 Cumulative heat model for reusable airframes: first-order winding temperature rise from current fraction and flight length (policy `motor_thermal_time_constant_s`, `motor_temp_rise_rated_c`, `motor_temp_rise_allowed_c`), applied next to the per-flight curve and the profile cap with the binding one recorded — test: tests/test_margins_heat.py::test_cumulative_heat_model_lowers_the_fraction_for_long_flights
- [x] ENG-133 Pack cycle-life budget: `design_life_flights` against the datasheet `cycle_life` → `Performance.packs_over_life` and the BOM's battery line (replacements beyond the rotation; "not published" when the datasheet is silent) — test: tests/test_search_round.py::test_packs_over_the_design_life_in_performance_and_bom

## confidence/montecarlo.py — `evaluate(nominal, uncertainties, requirements, policy, seed) -> ConfidenceBreakdown`
Samples thrust and power with the policy correlation, capacity, policy masses, CdA, avionics draw; re-derives TWR, hover/cruise time, range, climb, hover current fraction, AUW, duty; pass fraction and sigma margin per check; dominant inputs by separation of failing vs passing samples.

- [x] ENG-110 Monte Carlo confidence with dominant inputs — tests: test_confidence.py (3)
- [x] ENG-113 cruise-authority sampled with thrust, mass and drag-area uncertainty — covered by test_lifetime
- [x] ENG-111 Correlated inputs: thrust and power errors sampled with policy `thrust_power_correlation` (negative: a unit making less thrust also draws more power), recorded on the breakdown — test: tests/test_search_round.py::test_thrust_power_correlation_changes_confidence_monotonically
- [x] ENG-112 Per-check margin in σ (`sigma_margin_by_check`) for the explanation — test: tests/test_search_round.py::test_margins_to_limits_are_reported

## engine.py — `Engine`
`run_meta(req, pol)`: run_id = sha256(request, policy hash, catalogue hash, engine version), the Monte Carlo seed derives from it.
`build(req, alternatives=None, max_candidates=None)`: missing fields → Refusal(inputs); `effective_policy(req)` (profile + overrides, or Refusal(inputs) on a bad override); enumerate → rank → Build with diverse alternatives (why-not and score terms), `margins`, `run`, `requirement`, `selection` | Refusal via `_refuse` with `margins`, `run`, `passes_under_profile` and the pins in `what_to_relax`.
`reevaluate(build, swaps, req=None)`: rebuilds the Selection from `build.selection` with parts swapped by role, re-evaluates without a search; a swap that breaks a check or proof is a Refusal.
`_refuse`: nearest = fewest failures then best ratio; constraint priority thrust → pack_power → cruise_authority → range → endurance → budget → …; `payload`, `payload_and_range`, `range`, `endurance`, `budget`, generic.
`feasibility(req)`: envelope on partial inputs (max payload, max range/endurance among lifters, min cost, feasible layouts and prop sizes, missing fields, run metadata).

- [x] ENG-120 build/refuse/feasibility — tests: acceptance set (17 tests)
- [x] ENG-124 `Engine.effective_policy(req)`: every build, refusal and feasibility runs under the request's margin profile + overrides; bad overrides → Refusal(inputs) with the reason — test: test_margins.py::test_overrides_apply_per_build_and_bad_ones_are_refused
- [x] ENG-125 `MarginsUsed` recorded on every Build and Refusal (values, defaults, overrides); non-default margins are the first warning and appear in the explanation and in `Performance.notes` — test: test_profile_changes_the_answer_and_is_recorded
- [x] ENG-126 Refusal `passes_under_profile`: the search is re-run under the less conservative profiles and the first that yields a build is named in `what_to_relax` — same test
- [x] ENG-121 Deterministic seed and run id on every Build, Refusal and Feasibility (`RunMeta`: run_id, engine_version, policy_hash, catalogue_hash, seed) — test: tests/test_search_round.py::test_run_id_is_deterministic_and_on_every_result
- [x] ENG-122 Explain-why-not-chosen for each alternative (`BuildSummary.why_not_chosen` from the score terms; `score_terms` on the build and every alternative) — test: tests/test_search_round.py::test_alternatives_are_diverse_and_explained
- [x] ENG-123 Build serialisation with the full selection and requirement so the UI can swap a part and re-evaluate without a full search (`Engine.reevaluate(build, swaps)`) — test: tests/test_search_round.py::test_reevaluate_swaps_a_part_without_a_search

## Added during the 03/04 round (step 5 of the owner's cadence: built because it was missing or better)

- [x] ENG-134 Search breadth as policy, not hidden caps: `search_beam_per_class` (motor + prop combinations per propeller diameter, ranked by published thrust per unit mass then the objective; 0 = all) and `search_batteries_per_cells` (one pack per 500 mAh class, best by the objective; 0 = all) replace the hard-coded six-batteries limit of milestone 1 — tests: tests/test_performance_large.py::test_large_catalogue_builds_quickly, tests/test_search_round.py::test_alternatives_and_candidate_budget_are_parameters
- [x] ENG-135 Ideal-energy pruning: a pack whose usable energy cannot cover the endurance even at figure-of-merit-1 hover power is skipped with a stated reason (never a silent drop) — test: tests/test_search_round.py::test_parallel_packs_appear_when_only_energy_fails (the skipped reasons are inspected)
- [x] ENG-136 Catalogue run-time helpers for the API and pages: `kind` (synthetic_fixture | sourced), `best_listing()`, `listing_freshness()`, `paid_sources()`, `remove_component()`, `hash()` with cache, `stats()` with hash, kind and paid-source count — tests: tests/test_schema_round.py::test_stale_listings_leave_the_best_price, test_source_access_fields_default_safe_and_flag_cost
- [x] ENG-137 Every `Part` carries the date and staleness of the price behind it; every `Build` carries its `requirement` so persistence and reevaluate need nothing else — test: tests/test_search_round.py::test_reevaluate_swaps_a_part_without_a_search
- [x] ENG-138 Proof 25, camera to frame cage: the camera's body width against the frame's `camera_width_mm`; WARN with the millimetres over and the printed-mount remedy when it does not fit (OUT-018), UNVERIFIED when either width is missing, never a silent pass. Opened and closed in the 09–13 round (2026-10-10) after the build guide showed the fixture's 20 mm camera in a 19 mm cage — test: tests/test_outputs_round.py::test_camera_cage_proof_matches_the_guide

## Definition of done for an engine item
Code + docstring stating assumptions; test listed on the item passes; `pytest -q` green; no new hard-coded margin (policy value added with meaning if needed); fallbacks reported in notes; DECISIONS.md untouched or updated deliberately.
