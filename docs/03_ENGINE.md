# 03 — The engine package (`rotorforge_engine/`)

Pure Python. Entry point: `Engine(catalogue, policy).build(req) -> Build | Refusal` and
`Engine.feasibility(req) -> Feasibility`. This document lists every module and function,
what it does, and its checklist status. Physics equations are in `05_PHYSICS.md`.

## Module map

```
rotorforge_engine/
  __init__.py            exports Engine, Catalogue, Policy, RequirementSet, Build, Refusal, Feasibility
  policy.py              Policy (65 values) — load/save/describe
  schema/                components, provenance, listings, requirements, results
  physics/               atmosphere, motor, propeller, battery, rotor, performance
  geometry/layout.py     wheelbase, spacing, tip clearance, frame fit
  electrical/sizing.py   ESC, pack, connector, wire, BEC, UART, motor-output checks; hardware mass
  assembly.py            Selection -> Assembled (Aircraft + mass table + geometry)
  compat/rules.py        proofs(): the field-vs-field interface checks
  optimise/avionics.py   control-system-first avionics plan
  optimise/reliability.py reliability index per component
  optimise/search.py     evaluate(), enumerate_candidates(), rank()
  confidence/montecarlo.py evaluate(): P(all requirements met)
  margins.py             margins derived from design lifetime and mission profile (derive(), apply())
  engine.py              Engine: build(), feasibility(), refusal logic
  outputs/               see 10_OUTPUTS.md
  catalog/               see 06_CATALOGUE_INGESTION.md
```

## policy.py

`class Policy(BaseModel)` — every margin, derate and fallback with a `description`.
Methods: `min_twr(wind)`, `wind_ms(wind)`, `load(path)`, `save(path)`, `describe()`.
Default file: `catalog_data/policy/default.json` (regenerate with `Policy().save(...)` after adding a field).

Values (65; the 54 from milestone 1 first): thrust_derate 0.70; min_twr_{calm,moderate,strong} 1.9/2.1/2.5; wind_ms_* 5/10/15;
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

Margin profiles and overrides (added 2026-10-09): `margin_profiles` {conservative, standard, minimal} each a dict of
15 margin values; `user_adjustable` (30 keys the user may override per build); `override_limits` (allowed numeric range for 29 of them;
`twr_at_voltage` is a choice of `nominal` / `full` instead; a TWR floor below 1.15 is refused); `with_profile(name)`, `with_overrides(dict)`, `effective(profile, overrides)`,
`margins_used(profile, overrides)`, `margin_keys()`. Physics constants (air density, OCV curves, FM table) are **not** adjustable per build;
the admin edits them in the policy itself.

- [x] ENG-001 `Policy` model with per-value meaning; `load/save/describe` — test: policy saved in catalog_data, used by all tests
- [x] ENG-003 Margin profiles with per-build overrides, whitelist and limits — test: tests/test_margins.py::test_policy_profiles_and_overrides
- [ ] ENG-002 Policy versioning: `version` field + change log; API exposes diff between saved and default — test: tests_api/test_policy.py

## schema/ (see 04_DATA_MODEL.md for field tables)

- [x] ENG-010 `provenance.py`: `PublisherClass`, `Derivation`, `Licence`, `Source`, `FieldProvenance`, `relative_uncertainty()`, `is_reliable()` — test: test_schema_catalogue::test_uncertainty_grades
- [x] ENG-011 `components.py`: 19 component models, `Category`, `PropMount`, `ThrustTable/ThrustPoint`, `REQUIRED_FIELDS`, `ComponentBase.spec_fields/unsourced_fields/is_sourced`, `parse_component()` — test: test_schema_catalogue::test_unsourced_component_is_excluded
- [x] ENG-012 `listings.py`: `Listing`, `ListingSummary` — test: test_listing_summary_prefers_us_shipping_and_unit_price
- [x] ENG-013 `requirements.py`: `RequirementSet` (one schema for 3 modes) with derivations, `missing_fields()`, `schema_for_llm()` — test: test_requirements_derive_mission_and_one_way, test_motor_out_forbids_quad
- [x] ENG-014 `results.py`: `Build`, `Refusal`, `Feasibility`, `Performance`, `Proof`, `Part`, `MassItem`, `ConfidenceBreakdown`, `BuildSummary` — used by acceptance tests

## physics/ (equations in 05_PHYSICS.md)

| Function | Does | Status |
|---|---|---|
| `atmosphere.air_density(alt_m, temp_c)` | ISA pressure at altitude, actual temperature → ρ | built |
| `atmosphere.altitude_for_density(rho, temp_c)` | inverse by bisection (ceiling) | built |
| `motor.MotorModel(kv, rm_ohm, io_a, ...)` | DC model; `operating_point(rpm, shaft_w, v_pack)`, `max_rpm_at_voltage(v, torque_fn)` | built |
| `propeller.PropModel(d, pitch, blades, ct0, cp0, fm_fallback)` | `shaft_power`, `rps_for_thrust`, `thrust_at_rps`, `power_at_rps`, `torque_at_rps`, `figure_of_merit` | built |
| `propeller.calibrate_from_table(table, rho, rm, io, kv, eff_fallback)` | ct0/cp0 from any thrust table | built |
| `propeller.typical_ct0(blades, pitch_ratio)` | fallback for RPM estimate only | built |
| `battery.PackModel(...)` | OCV(SoC), sag, `current_for_power`, usable energy | built |
| `battery.default_ir_mohm(chem, cap, policy_mohm)` | fallback internal resistance | built |
| `rotor.RotorUnit` | `state_for_thrust` (table → model → fallback), `max_thrust_n` (min of published-scaled, table, model) | built |
| `rotor.match_table(tables, prop, v_pack)` | choose the table for this prop and voltage | built |
| `performance.Aircraft` | mass model incl. cargo, fibre payout, continuous power, CdA | built |
| `performance.hover_state`, `cruise_power_w`, `induced_velocity_forward` | hover and Glauert forward flight | built |
| `performance.simulate(...)` | step discharge: hover endurance, cruise endurance, range, landing voltage | built |
| `performance.max_climb_rate_ms`, `service_ceiling_m`, `max_payload_g`, `thrust_to_weight`, `twr_voltage`, `drag_area_m2` | checks and envelope | built |

- [x] ENG-020 atmosphere — tests: test_air_density_*, test_altitude_for_density_inverts
- [x] ENG-021 motor DC model — test: test_motor_dc_model_power_balance
- [x] ENG-022 propeller coefficients + calibration round trip — test: test_prop_coefficient_calibration_roundtrip
- [x] ENG-023 momentum-theory fallback — test: test_momentum_theory_fallback_scales_with_thrust
- [x] ENG-024 battery OCV/sag — test: test_battery_sag_and_ocv
- [x] ENG-025 rotor table interpolation with density correction — test: test_table_interpolation_matches_model_at_table_points
- [x] ENG-026 mission simulation: payload, spool payout, headwind — tests: test_payload_reduces_endurance..., test_spool_payout_extends_range, test_headwind_costs_range
- [x] ENG-027 Glauert bowl — test: test_glauert_cruise_power_has_a_bowl
- [x] ENG-028 density altitude reduces max thrust — test: test_density_altitude_reduces_max_thrust
- [ ] ENG-035 Per-check "margin to limit" in the result so a user sees how far each check is from its floor under the chosen profile (pairs with ENG-112) — test: fields present
- [ ] ENG-029 Climb and ceiling display clamps (report "> 30 m/s", "> 6000 m" instead of the solver caps 40 / 12000) — test: new in test_physics
- [ ] ENG-030 Motor thermal model: continuous current limit derated with ambient temperature (policy `motor_thermal_derate_per_10c`) — test: hotter ambient lowers allowed hover fraction
- [ ] ENG-031 Round-trip profile with cargo drop: one-way loaded, return empty (fibre is one-way; radio/autonomous cargo may return) — field `return_empty: bool`; test: return leg cheaper
- [ ] ENG-032 Parallel packs (`packs_parallel > 1`): search tries 2P when a single pack fails energy and pack fraction allows — test: a 2P candidate appears
- [ ] ENG-033 Cruise speed optimisation: when the user leaves cruise speed blank, pick the speed that maximises range (Glauert bowl minimum) instead of the class default — test: optimal speed within the bowl
- [ ] ENG-034 Prop tip speed check (policy `max_tip_mach 0.6`) as a WARN proof — test: large prop at high KV warns

## geometry/layout.py

`adjacent_spacing_mm(W, N) = W·sin(π/N)`; `min_wheelbase_mm(prop, N, f, c_min)`;
`geometry_for(prop, N, W|None, f, c_min) -> Geometry`; `frame_fits(...) -> (bool, why)`.

- [x] ENG-040 spacing, minimum wheelbase, overlap rejection, spec mode — tests: test_quad_and_hexa_spacing, test_min_wheelbase_grows..., test_frame_fits_rejects_overlap, test_geometry_spec_mode
- [ ] ENG-041 Centre-of-gravity estimate from placement (pack, cargo, spool position; CG envelope policy ±10 % of wheelbase) as a proof — test: spool aft + cargo below keeps CG inside envelope
- [ ] ENG-042 Cargo dimensions → bay and landing-gear height check against the frame (when frame has `battery_bay`/`payload_bay`) — test: cargo too tall → FAIL
- [ ] ENG-043 Folding frame / transport footprint output (`footprint_folded_mm` when frame.folding) — test: present in Performance

## electrical/sizing.py

`wire_awg_for_current`, `connector_for_current`, `esc_check`, `pack_discharge_check` (continuous vs hover, burst vs mission thrust), `connector_check`, `bec_check`, `uart_check`, `motor_outputs_check`, `hardware_mass_g`.

- [x] ENG-050 wire and connector sizing — test: test_wire_and_connector_sizing
- [x] ENG-051 ESC headroom per policy — test: test_esc_headroom_policy
- [x] ENG-052 pack discharge continuous/burst and connector continuous/peak — exercised by acceptance builds (all proofs OK)
- [x] ENG-053 BEC rail budget: loads whose input range excludes pack voltage are assigned to a rail; overload → WARN "add a dedicated regulator" — exercised by Model 3 build
- [ ] ENG-054 Auto-add a regulator component (catalogue category `regulator`, input range, output, current) when a rail is overloaded, instead of a WARN — test: Jetson on a quad gets a regulator line
- [ ] ENG-055 Wire gauge per run in the wiring output from the real current of that run (motor leads, pack leads, rails) — test: pack lead AWG ≤ motor lead AWG

## assembly.py

`Selection` (parts for one candidate), `FrameSpec`, `Assembled`, `build_rotor_unit()`,
`motor_max_current()`, `assemble()` → mass table (spec/policy labelled), rotor unit with matched table or calibrated coefficients, pack model, drag area, uncertainties by provenance.

- [x] ENG-060 assemble with mass table labelled spec/policy — test: test_every_number_has_a_source_or_is_labelled_policy
- [x] ENG-061 frame spec emitted when no frame fits (mass from policy, reliability 0, warning) — test: 3-inch/large builds in acceptance set
- [x] ENG-062 fibre kit mass split into payout fibre vs canister + airborne unit — exercised by fibre builds
- [ ] ENG-063 Integrated powertrain with no bundled prop: pick prop from catalogue by the powertrain's prop range — test: synthetic powertrain without prop
- [ ] ENG-064 Hexa with mixed ESC options (6 singles vs 3 dual-channel) — allow `channels == 2` ESC units — test: dual ESC counted as 3 units

## compat/rules.py — `proofs(asm, req, policy, rho) -> list[Proof]`

Interfaces proved (state OK / FAIL / WARN / UNVERIFIED):
1 motor bolt pattern ↔ frame arms; 2 propeller mount ↔ motor (mount type or bore/shaft);
3 propeller size within motor's range or published table; 4 propeller ↔ frame max prop and tip clearance;
5 FC mount ↔ frame (plate frames accept any); 6 cell count ↔ motor/ESC/FC; 7 motor current ↔ ESC headroom;
8 FC motor outputs and ESC channels ≥ rotors; 9 pack discharge (continuous vs hover, burst vs mission thrust) and connector; full-throttle pack-limited WARN;
10 hover current vs motor rating; 11 control system ↔ firmware (offboard for autonomy; ArduPilot/PX4 for hexa);
12 camera ↔ VTX system; antenna ↔ VTX connector; VTX ↔ pack voltage; camera ↔ fibre kit video input; fibre kit ↔ FC control; fibre length ↔ mission; release rating ↔ cargo; cameras ↔ compute CSI ports;
13 regulated rails; 14 UART budget; 15 battery ↔ frame bay; 16 frame takeoff rating.

- [x] ENG-070 all 16 interfaces with UNVERIFIED on missing data — exercised by acceptance builds; no FAIL on reference builds
- [ ] ENG-071 Receiver ↔ radio handset protocol and band (ground kit) — test: ELRS 915 receiver with a 2.4-only handset → FAIL
- [ ] ENG-072 Goggles/monitor ↔ video system or fibre ground unit output — test: digital goggles with analog VTX → FAIL
- [ ] ENG-073 Charger ↔ pack cells and connector (fleet bucket) — test: 6S charger with 12S pack → FAIL
- [ ] ENG-074 Compute input voltage ↔ chosen regulator/PDB output — follows ENG-054
- [ ] ENG-075 GPS/compass placement warning near pack leads (when `needs_gps`) — WARN with guidance

## optimise/

### avionics.py — `plan_avionics(cat, req, policy, rotors, need_pdb) -> AvionicsPlan`
Control-system-first roles: radio_fpv → receiver, vtx, camera, antenna (analog), goggles + radio in ground kit;
fibre_* → shortest sufficient fibre kit, camera matching the kit's video input, long-range RF receiver, release (if cargo), radio + monitor (+ ground computer for AI ground);
autonomous_onboard → compute, two global-shutter cameras, rangefinder, optical flow, dev receiver (noted), release (if cargo), radio (dev);
`needs_gps` → GPS; hexa → PDB. Picks by objective (`_pick`).

- [x] ENG-080 avionics plan per control system — tests: test_fibre_human_3kg_10km (roles), test_autonomous_model3_small_platform (roles), test_fibre_ai_ground_same_aircraft_different_ground_kit
- [ ] ENG-081 Video system choice by objective when `video_system=auto` (digital for best_reliable when goggles exist; analog for cheap) — test: both objectives
- [ ] ENG-082 Fibre AI ground: input bridge component (`misc`, USB→SBUS/CRSF) in the ground kit — test: present
- [ ] ENG-083 Onboard autonomy: optional VTX for development monitoring (`dev_video: bool`) — test: present only when set

### reliability.py — `reliability_index(c, cat, policy) -> (score, parts)`
Weights: data completeness 0.35 (KEY_FIELDS per category), independent tests 0.15, store rating 0.15, review volume 0.10, sourcing depth 0.15 (+US bonus), support 0.10; ×0.5 on source conflict.

- [x] ENG-090 reliability index — exercised by ranking; synthetic data gives 0.5–0.6
- [ ] ENG-091 Field failure reports as an input (owner-maintained table `failure_reports`: component id, count, source) — test: a reported part scores lower
- [ ] ENG-092 Price stability as an input (listing history variance) — needs listing history (DAT-020)

### search.py
`Check`, `Candidate` (feasible = all checks OK, no FAIL proof, confidence not refused),
`evaluate(cat, policy, req, sel, plan) -> Candidate` (simulation, checks incl. frame rating and pack fraction, cost in three buckets, reliability, proofs, confidence, warnings),
`enumerate_candidates(cat, policy, req)` (layouts × motor/prop × cells × batteries × ESC/FC/frame options with quick thrust gate),
`rank(cands, policy, objective, mission_class, endurance_req, range_req)`.

- [x] ENG-100 enumerate with pruning; evaluate; rank with reliable/cheap objectives, requirement-margin term, hover band term — acceptance tests
- [x] ENG-101 budget as a hard check with scope — test: test_budget_is_a_hard_constraint
- [x] ENG-102 frame rating check (manufacturer or policy estimate) and pack mass fraction — exercised (5-inch with 16 Ah pack no longer chosen)
- [ ] ENG-103 Performance: cache `RotorUnit` per (motor, prop, cells) and `AvionicsPlan` per run; vectorise `_discharge`; target < 1 s for a 2,000-part catalogue — test: timing test with a generated large fixture
- [ ] ENG-104 Search diversity: alternatives must include the best quad and the best hexa when both are feasible, and the cheapest feasible — test: alternatives contain both layouts when feasible
- [ ] ENG-105 `prop_size_in` pin tolerance by class (±0.3 in small, ±1 in above 13 in) — test: 17 in pin matches 18 in prop
- [ ] ENG-106 Cells pin and layout pin honoured in the refusal "what to relax" (suggest unpinning) — test: pinned 4S on a cargo mission → relax lists "cells"
- [ ] ENG-107 Max alternatives and candidate counts configurable through API query params — follows API-003

## margins.py — `derive(req, policy) -> DerivedMargins`, `apply(policy, dm, wind) -> Policy`

Inputs: `design_life_flights`, `pack_reused`, `hover_share` (default by class), `precision_landing`, `gust_ms` (default wind × gust_factor),
`reserve_pct` (honoured when the user set it). Derives: reserve (single-flight default when the pack is not reused), hover floor (profile wind
floor, or `min_twr_transit` for a transit mission), thermal fraction (per-flight curve by mission minutes; cumulative-life cap only when reusable),
ESC headroom (`esc_headroom_single_flight` for single-flight), cruise-authority floor, mission minutes. `apply()` copies the policy with those
floors so every downstream check uses them; the physics constants are untouched. `evaluate()` adds the `cruise_authority` check:
derated max thrust × N over `sqrt(W² + D(v_cruise + gust)²)`.

- [x] ENG-127 `derive()`: single-flight releases life insurance (reserve, thermal cap, ESC headroom), never the per-flight heat limit — test: tests/test_lifetime.py::test_single_flight_releases_life_insurance_not_physics
- [x] ENG-128 per-flight thermal fraction from mission minutes (policy curve) — test: test_per_flight_heat_depends_on_flight_length
- [x] ENG-129 transit mission → take-off floor; precision landing keeps the hover floor; `apply()` leaves physics constants alone — test: test_transit_mission_uses_takeoff_floor_and_cruise_authority
- [x] ENG-130 `cruise_authority` check on every build, in the Monte Carlo, in refusals (constraint `cruise_authority` with what to relax), on `Performance` — tests: test_lifetime_changes_the_build_and_is_visible, test_cruise_authority_is_a_real_check
- [x] ENG-131 `MarginsUsed.derived` with origins on every result; explanations state the derived margins — same tests
- [ ] ENG-132 Cumulative heat model for reusable airframes: motor temperature rise per flight from current fraction and flight length (policy thermal time constant) replacing the single life cap — test: longer flights lower the allowed fraction
- [ ] ENG-133 Pack cycle-life budget for reusable aircraft (`design_life_flights` vs datasheet cycle life at the chosen depth of discharge) → number of packs over the life in the BOM — test: 500 flights with a 300-cycle pack needs 2 packs

## confidence/montecarlo.py — `evaluate(nominal, uncertainties, requirements, policy) -> ConfidenceBreakdown`
Samples thrust, power, capacity, policy masses, CdA, avionics draw; re-derives TWR, hover/cruise time, range, climb, hover current fraction, AUW, duty; pass fraction per check; dominant inputs by separation of failing vs passing samples.

- [x] ENG-110 Monte Carlo confidence with dominant inputs — tests: test_confidence.py (3)
- [x] ENG-113 cruise-authority sampled with thrust, mass and drag-area uncertainty — covered by test_lifetime
- [ ] ENG-111 Correlated inputs: thrust and power sampled with correlation (a motor that makes less thrust also draws differently) — policy `thrust_power_correlation`; test: score changes monotonically
- [ ] ENG-112 Per-check margin reporting (how far each check is from its limit in σ) for the explanation — test: fields present

## engine.py — `Engine`
`build(req, alternatives=4)`: missing fields → Refusal(inputs); `effective_policy(req)` (profile + overrides, or Refusal(inputs) on a bad override); enumerate → rank → Build with alternatives (distinct layout/prop/cells) and `margins` | Refusal via `_refuse` with `margins` and `passes_under_profile`.
`_refuse`: nearest = fewest failures then best ratio; constraint priority thrust → pack_power → range → endurance → budget → …; `payload`, `payload_and_range`, `range`, `endurance`, `budget`, generic.
`feasibility(req)`: envelope on partial inputs (max payload, max range/endurance among lifters, min cost, feasible layouts and prop sizes, missing fields).

- [x] ENG-120 build/refuse/feasibility — tests: acceptance set (17 tests)
- [x] ENG-124 `Engine.effective_policy(req)`: every build, refusal and feasibility runs under the request's margin profile + overrides; bad overrides → Refusal(inputs) with the reason — test: test_margins.py::test_overrides_apply_per_build_and_bad_ones_are_refused
- [x] ENG-125 `MarginsUsed` recorded on every Build and Refusal (values, defaults, overrides); non-default margins are the first warning and appear in the explanation and in `Performance.notes` — test: test_profile_changes_the_answer_and_is_recorded
- [x] ENG-126 Refusal `passes_under_profile`: the search is re-run under the less conservative profiles and the first that yields a build is named in `what_to_relax` — same test
- [ ] ENG-121 Deterministic seed and run id on every Build/Refusal (`run_id`, `engine_version`, `policy_hash`, `catalogue_hash`) for reproducibility — test: same inputs → same hash
- [ ] ENG-122 Explain-why-not-chosen for each alternative (the score terms) — test: present on alternatives
- [ ] ENG-123 Build serialisation to/from JSON with the full candidate so the UI can swap a part and re-evaluate without a full search (`Engine.reevaluate(build, swaps)`) — test: swap battery → recomputed performance

## Definition of done for an engine item
Code + docstring stating assumptions; test listed on the item passes; `pytest -q` green; no new hard-coded margin (policy value added with meaning if needed); fallbacks reported in notes; DECISIONS.md untouched or updated deliberately.
