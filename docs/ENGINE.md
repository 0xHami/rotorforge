# Engine (`rotorforge_engine/`)

Entry points: `Engine(catalogue, policy).build(req, alternatives=None, max_candidates=None) -> Build | Refusal`,
`Engine.feasibility(req) -> Feasibility`, `Engine.reevaluate(build, swaps) -> Build | Refusal`. SI inside the
physics; grams, mm, inches and mAh at the boundaries. Air density ρ, g = 9.80665.

## Modules

| Module | Does |
|---|---|
| `policy.py` | `Policy`: every margin, derate and fallback with a `description`; `load`, `save`, `describe`, `diff`, `bump`, `hash`; profiles `with_profile`, `with_overrides`, `effective`, `margins_used`, `margin_keys`; `user_adjustable` keys and `override_limits` |
| `schema/` | components, provenance, listings, requirements, results (docs/DATA.md) |
| `physics/atmosphere.py` | `air_density(alt_m, temp_c)`, `altitude_for_density`, `speed_of_sound_ms` |
| `physics/motor.py` | `MotorModel(kv, rm_ohm, io_a)`: `operating_point(rpm, shaft_w, v_pack)`, `max_rpm_at_voltage` |
| `physics/propeller.py` | `PropModel(d, pitch, blades, ct0, cp0, fm_fallback)`: thrust, power, torque, figure of merit; `calibrate_from_table`; `typical_ct0` |
| `physics/battery.py` | `PackModel`: OCV(SoC), sag, `current_for_power`, usable energy; `default_ir_mohm` |
| `physics/rotor.py` | `RotorUnit`: `state_for_thrust` (table, model, fallback), `max_thrust_n`, `max_rpm`, `tip_mach`; `match_table` |
| `physics/performance.py` | `Aircraft` mass model, `hover_state`, `cruise_power_w`, `simulate` (step discharge), `optimal_cruise_speed_ms`, climb, ceiling, max payload, thrust-to-weight, drag area, display clamps, `packs_over_life` |
| `physics/link.py` | free-space path loss, received power, the budget's reach, a stated range bounding it; `link_budget` names what governs |
| `physics/validation.py` | `residual_report`: the fallback model against real published tables |
| `geometry/layout.py`, `geometry/cg.py` | spacing, minimum wheelbase, tip clearance, frame fit, footprint; CG from placement rules |
| `electrical/sizing.py` | wire gauge, connectors, ESC, pack discharge, BEC rails, UARTs, motor outputs, hardware mass |
| `assembly.py` | `Selection` -> `Assembled`: mass table labelled spec or policy, rotor unit (cached per motor, prop, voltage, density), pack model, drag area, CG, uncertainties by provenance |
| `compat/rules.py` | `proofs()`: 26 field-against-field interface checks |
| `compat/links.py` | the mission's RF links at the farthest point: `check_link`, `mission_links`, `failing_links`, their proofs, `link_tier` for the planner, `link_shortfall` for both refusal paths |
| `optimise/avionics.py` | control-system-first avionics plan; `pick_charger`, `add_regulators` |
| `optimise/reliability.py` | `reliability_index(c, cat, policy)` |
| `optimise/search.py` | `enumerate_candidates`, `evaluate`, `rank`, `choose_cruise_speed` |
| `margins.py` | `derive(req, policy, cruise_speed)`, `apply(policy, derived, wind)` |
| `confidence/montecarlo.py` | `evaluate(nominal, uncertainties, requirements, policy, seed) -> ConfidenceBreakdown` |
| `engine.py` | `Engine`: build, feasibility, reevaluate, refusals, run metadata |
| `outputs/` | BOM, firmware, wiring, placement, visual, models, GLB, CAD, materials, guide, explain, workshop (below) |
| `catalog/` | store, validator, access register, ingestion parsers, merge, promote (docs/DATA.md) |

## Policy

`Policy` holds 106 values, each with a meaning, plus a version and changelog; `catalog_data/policy/default.json`
is the saved default and `tests/test_policy_version.py` fails when it drifts from the code. Groups: thrust derate and
thrust-to-weight floors by wind; hover throttle band and current fraction; pack mass fraction; climb and
ceiling; duty; ESC, BEC, connector and battery margins; wire current density; connector limits; tip clearance;
OCV curves and default internal resistance per chemistry; cruise defaults and drag area scaling; cargo
density; hardware and frame-spec mass estimates; figure of merit by diameter and its factor by diameter and pitch ratio; fallback efficiency and
uncertainty; Monte Carlo samples and confidence thresholds; reliability weights and failure-report penalty;
motor thermal model; tip Mach; display caps; placement fractions and CG envelope; search beam and battery
classes; pin tolerances; lifetime and mission values; printed-bracket and screw-engagement rules; workshop
thresholds; the radio link fade margin. `margin_profiles` holds the three profiles, `user_adjustable` the keys a user may override per
build, `override_limits` their ranges ([min, max], a null side open; NaN and infinity are refused for every override). Physics constants (density, OCV curves, FM table) are not adjustable
per build.

## Physics

- Atmosphere: ISA pressure `p = p0 (1 − L h / T0)^(g/(R L))`; `ρ = p / (R T_actual)`; ceiling where derated
  thrust-to-weight equals `ceiling_twr` (bisection).
- Propeller: `T = ct0 ρ n² D⁴`, `P_shaft = cp0 ρ n³ D⁵`; momentum theory `v_h = sqrt(T / (2 ρ A))`,
  `P_ideal = T v_h`, `FM = P_ideal / P_shaft`. Calibration from a published table: `ct0 = median(T / (ρ n² D⁴))`,
  `cp0` from shaft power `(I − Io) RPM / KV` when Rm, Io and KV are known, else `P_elec η_fallback`.
  Fallback without coefficients: `P_shaft = P_ideal / FM(D)` with FM by diameter from the policy (0.42 at
  3 in to 0.72 at 30 in); uncertainty `fallback_uncertainty` (20 %).
- Motor: `Kt = 60 / (2π KV)`, `E = RPM / KV`, `V_m = E + I Rm`, `τ = Kt (I − Io)`, `P_shaft = (I − Io) E`;
  `P_pack = P_elec / η_ESC` (0.97); duty `V_m / V_pack`; full-throttle RPM by bisection on the prop torque
  curve. Fallback without Rm and Io: `P_elec = P_shaft / η_fallback` (0.78), `V_m ≈ E / 0.9`.
- Rotor unit, three paths in order. First, a thrust table for this prop (±0.15 in, same blades) within ±6 %
  of the pack voltage, read at the required thrust and density-corrected once: `sqrt(ρ0/ρ)` more power for
  the same thrust, with ρ0 = `TABLE_RHO`, 1.225 kg/m³, ISA sea level. The most a table gives at ρ is its top
  thrust × ρ/ρ0 at the same top rpm. Below the first point, and in air denser than the table's above the top
  point up to that maximum, T^1.5 extrapolates, with the table's uncertainty plus 0.03. Second, the
  coefficient model with the DC motor (10 %); coefficients calibrated from the motor's table at the same
  diameter are fitted at `TABLE_RHO`, so the build's density acts once, through the model. Third, momentum
  theory with `fallback_fm` and η_fallback (20 %). Max thrust is
  the minimum of the table maximum, the published maximum scaled by density and `(V/V_pub)²` below the test
  voltage, and the model prediction.
- Battery: `V_nom = cells × v_nom_per_cell` (LiPo 3.7, LiHV 3.8, Li-ion 3.6, semi-solid 3.7, LiFe 3.2);
  OCV(SoC) piecewise-linear per chemistry; `R_pack = cells × IR_cell`, datasheet or the policy default scaled
  by 1000 mAh / capacity, times `1 + ir_temp_coeff_per_c × max(0, ir_reference_c − T)` for cold packs;
  loaded current `I = (OCV − sqrt(OCV² − 4 R P)) / (2 R)`, no real root means the pack cannot deliver;
  usable energy = capacity × (1 − reserve).
- Mass: empty = frame (catalogue or policy spec estimate `120 g (W / 0.224 m)^1.6`, ×1.35 for hexa) +
  N motors (+ ESCs or stack) + N props + FC + packs + avionics + spool canister + airborne unit + compute +
  hardware (`20 g + 5 % of frame, motors and ESCs + 0.8 g per amp`). Take-off = empty + cargo + fibre
  (`length × g/m`, paid out with distance). Frame MTOW estimate when unrated: `1200 g (W / 0.224)^1.6`.
  Drag area `CdA = 0.012 m² (W / 0.224)^1.6` + cargo `1.05 × face area` (dimensions, or a 500 kg/m³ cube).
- Flight: hover `T = m g / N`; pack power = N P_pack(T) + avionics + compute. Forward flight at airspeed v:
  `D = ½ ρ v² CdA`, `T = sqrt(W² + D²)`, Glauert induced velocity by fixed point; pack power = static pack
  power at that thrust × `(v_i + v sin α) / v_h` + continuous loads. Headwind: airspeed = cruise + wind ×
  (1.0 one way, 0.5 round trip). Discharge in 100 SoC steps with the fibre paid out; range = distance one way
  or distance / 2 round trip; `return_empty` solves the turnaround with the cargo released.
- Cruise speed: when blank and `optimise_cruise_speed` is on, each candidate flies the speed with the least
  energy per metre (scan `cruise_speed_search_kmh`); the result names user, range-optimal or class default.

Radio links: FSPL(dB) = 20 log10(d / m) + 20 log10(f / Hz) − 147.55; received power = transmit power (dBm) + transmit gain + receive gain − FSPL, free space between the antennas with no cable loss; the reach is the distance where it equals the receiver's sensitivity plus the fade margin; a maker's stated maximum range bounds it, the lower governs and the result names which. The farthest point is `range_km` (the distance reached, round trip and one way alike). The fade margin (20, 20 and 10 dB by profile, a 0 dB floor and no ceiling) covers multipath, body and airframe shadowing, polarisation and antenna-pattern loss; source: Campbell Scientific application note 3RF-F, section 8 (20 to 30 dB for a mission-critical link), saved as an excerpt under `tests_scrape/fixtures/s.campbellsci.com/`.

## Margins and checks

- `TWR_derated = N T_max(ρ, V) derate / W` at nominal (or full) pack voltage against the floor by wind;
  climb from the hover power balance must exceed `min_climb_rate_ms`; hover current fraction and hover duty
  below their maxima; ESC continuous ≥ `esc_headroom` over the motor's full-throttle current; pack continuous
  ≥ `battery_c_margin` × hover current, burst ≥ the current at the mission thrust (full throttle above burst
  is a WARN); connector continuous ≥ 1.5 × hover and momentary ≤ 3 × rating; tip clearance ≥ max(10 % D,
  15 mm) with spacing `W sin(π/N)`; pack ≤ `max_pack_mass_fraction` of all-up mass; frame rating ≥ all-up
  mass; max payload at the floor = `N T_max derate / TWR_min − empty − fibre`; motor-out on a hexa:
  `(N − 2) T_max derate / W ≥ motor_out_twr`.
- Profiles (conservative, the defaults; standard; minimal): thrust derate 0.70 / 0.80 / 0.90; TWR floors
  calm, moderate, strong 1.9, 2.1, 2.5 / 1.7, 1.9, 2.2 / 1.4, 1.5, 1.8; hover current fraction 0.60 / 0.70 /
  0.85; hover duty 0.80 / 0.85 / 0.92; ESC headroom 0.25 / 0.15 / 0.05; battery C margin 1.25 / 1.15 /
  1.05; connector margin 1.5 / 1.3 / 1.1; BEC headroom 0.30 / 0.20 / 0.10; pack fraction 0.70 / 0.75 /
  0.80; climb 3.0 / 2.0 / 1.0 m/s; tip clearance 0.10 / 0.08 / 0.05; confidence flag and refuse 0.60 and
  0.40 / 0.50 and 0.30 / 0.40 and 0.20. A floor below 1.15 is refused.
- Derived from lifetime and mission (`margins.derive`): single flight keeps the per-flight thermal curve
  only (`thermal_fraction_by_minutes`: 1.0 at 3 min to 0.6 at 90 min, interpolated on the mission minutes),
  ESC headroom `esc_headroom_single_flight` and reserve `single_flight_reserve_pct` when the pack is not
  reused; reusable keeps min(per-flight, cumulative heat model, profile cap) with the binding one named;
  ambient above `motor_rating_reference_c` derates the allowed fraction by `motor_thermal_derate_per_10c`;
  hover share below `hover_share_threshold` without a precision landing uses `min_twr_transit`; every
  mission needs cruise authority `N T_max derate / sqrt(W² + D²)` at cruise + gust ≥ `min_cruise_authority`.
  Mission minutes = endurance, else range / speed (× 2 round trip) / (1 − hover share), else 15.
  `margins.apply` copies the policy with those floors; the physics constants are untouched.
- Confidence: 2,000 samples of thrust and power (correlated by `thrust_power_correlation`), capacity,
  policy masses (20 %), CdA (30 %), avionics (10 %); re-derived TWR, times, range, climb, hover fraction,
  cruise authority; the pass fraction is the score, with a sigma margin per check and the dominant inputs.

## Validation of the fallback model

`physics/validation.py` recomputes every published point at 40 % throttle and above. It compares the
model's pack power, ESC loss included, with the table's watts as printed (supply V × I at the ESC input,
where the table path takes them), as `(P_predicted − P_published) / P_published`. On the saved KDE Direct
and T-Motor tables (19 tables, 102 points, 24.5 to 30.5 in, pitch factor 1) the fallback gives median
+9.6 %, median absolute 9.6 %, p10 +2.8 %, p90 +16.7 %, nothing tuned; the coefficient path gives +3.7 %.
The miniquadtestbench leg covers 31 tables of 4.0 to 6.0 in, each at its page's air density
(1.178 kg/m³). There the fallback reads each propeller's pitch: 4 to 6 in +36.7 % (p10 +11.6 %, p90
+64.9 %), 6 to 8 in (6.0 in only) +27.3 %; the coefficient path +16.5 % and +14.7 %. By the diameter table
alone the fallback gives +30.0 % and +25.7 %. Every fallback-efficiency pack power carries the ESC term
twice, as in a build (PHY-016). The 3 and 7 in bench tables are SCR-038.

Independent calculator check: `calculator_check.calculator_residuals` gives the engine exactly eCalc
xcopterCalc's inputs and compares the outputs.

- Inputs: the 39 results saved from the logged-in calculator on 2026-11-07 (`tests/fixtures/ecalc/*.json`,
  3 to 30.5 in). Each holds eCalc's own KV, Io, Rm, mass and limit as read back from its database, its cell
  constants, its printed all-up weight, the rotor count, and the elevation and temperature (ISA density).
- Engine side: `assembly.build_rotor_unit` on records built from those values. The path is, in order: the
  motor's published table (T-Motor's U8II Pro page), coefficients calibrated from it, published propeller
  coefficients (UIUC's APC SF 8x3.8 static file), or the fallback. Each setup records its path and source,
  and the fallback also runs on every setup.
- Residual = (engine − eCalc) / eCalc for hover current, hover power, hover throttle, hover flight time and
  maximum thrust (eCalc's thrust-to-weight × all-up weight); hover rpm is a diagnostic. Reported by size
  class, by path and overall; the diagnosis splits the hover-power residual into shaft power and drive
  efficiency. Report: `catalog_data/reports/validation_ecalc_2026-11-07.json`
  (`python -m rotorforge_scrape.gated.ecalc_check report`).

| Size class | Engine hover current against eCalc |
|---|---|
| 3 to 4 in | −9.9 % |
| 5 to 6 in | +0.8 % |
| 7 to 9 in | −21.3 % |
| 10 to 14 in | −26.1 % |
| 15 to 20 in | −23.6 % |
| 21 in and up | −28.3 % |
| all 39 | −24.0 %, 11 within eCalc's stated ±15 % |

Overall, hover throttle is −9.2 % and flight time +35.7 %. The engine's hover shaft power is 23.6 % under
eCalc's; the drive efficiencies agree within 1.3 %. Acceptance, with tolerances others published: on UIUC's
measured coefficients (3 setups) the engine's hover current and power lie within eCalc's ±15 % (−12.7 % to
−13.8 %); against T-Motor's measured table (2 setups) the engine's fallback lies within the policy fallback
uncertainty of 0.20 (hover power −1.6 % and −0.6 %, rpm −11.8 % and −11.4 %), while eCalc's own hover power
lies 41 to 44 % above that table.

`physics/prop_validation.py` checks the propeller model against the whole UIUC wind-tunnel database (`scripts/uiuc_sweep.py`, report `catalog_data/reports/validation_uiuc_2026-11-07.json`): 262 static files, 1.85 to 21 in, 4,145 points. The implied hover-power error is (predicted − measured) / measured: the fallback's is FM_point / FM_policy − 1, the coefficient path's (CT/ct0)^1.5 · cp0/CP − 1 with the file's median ct0 and cp0.

| Path | Median | p10 | p90 |
|---|---|---|---|
| fallback (per file) | −1.6 % | −33.5 % | +17.4 % |
| coefficients (per point) | +0.2 % | −14.6 % | +8.2 % |

The fallback figure of merit is `propeller.fallback_fm`: `figure_of_merit_by_diameter` at the diameter times `figure_of_merit_pitch_factor` at the diameter and pitch ratio (each row linear in pitch ratio and held at its ends, the rows linear in diameter and held beyond them; a propeller that states no pitch keeps the diameter value and says so). The factor is fitted on the 248 UIUC static files that state a pitch (17 brands) by least squares on log(FM_measured / FM_fallback), every node at zero or above, a node only where files of two brands reach it, the row set chosen by leave-one-brand-out error (0.02744 against 0.03814 for one row); the 7 in row's 0.4 node is fixed at 1 so the PHY-002 tables keep a factor of 1. Fallback error by pitch-ratio class, diameter table alone then with the factor: under 0.5, +0.1 % then −0.9 %; 0.5 to 0.75, +3.5 % then +4.3 %; 0.75 to 1.0, −12.8 % then +3.0 %; 1.0 and over, −50.9 % then −4.5 %. The fit covers blade tip speeds of 8 to 148 m/s; the miniquadtestbench tables run at 80 to 243 m/s (PHY-019). Size and blade count come only from the volume page's own line (5 names print millimetres, 7 drop the decimal point, 14 print no size); the zip's sha256 is checked before reading.

## Geometry and electrical

`adjacent_spacing_mm(W, N) = W sin(π/N)`; `min_wheelbase_mm`; `geometry_for(prop, N, W, f, c_min)` with
`footprint_mm`; `frame_fits`; folded footprint when the frame states folded dimensions. `cg.estimate_cg`
places the pack, cargo, spool and forward avionics at the policy position fractions and reports the CG at
take-off and at the end of the mission against `cg_envelope_fraction` of the wheelbase, with the pack shift
that centres it. Cargo dimensions are checked against the frame's payload bay and landing-gear height.
`electrical/sizing.py` sizes wire by current density, picks connectors by peak and continuous current,
checks ESC, pack, BEC rails (loads whose input range excludes pack voltage are assigned to a rail; an
overload is a WARN naming the regulator), UARTs and motor outputs; `rail_assignment` and `board_becs`.
Wire gauge per run comes from that run's current (pack leads from hover × margin and full throttle / peak
factor; distribution and motor leads from the full-throttle current).

## Assembly, proofs, avionics, reliability

- `assembly.assemble` builds the mass table (spec or policy per item), the rotor unit with a matched table or
  calibrated coefficients, the pack model, drag area and CG; a frame spec (mass from policy, reliability 0)
  when no frame fits; an integrated powertrain without a prop is paired with every catalogue prop in range;
  dual-channel ESCs count ceil(rotors / channels) units; a 4-in-1 is refused for six rotors.
- Proofs (`OK` / `FAIL` / `WARN` / `UNVERIFIED`): motor bolt pattern to arms; prop mount to motor; prop size
  in the motor's range or table; prop to frame max and tip clearance; FC mount to frame; cells to motor, ESC
  and FC; motor current to ESC headroom; motor outputs and ESC channels ≥ rotors; pack discharge and
  connector; hover current to the motor's derived thermal fraction; control system to firmware; camera to
  VTX, antenna to VTX, VTX to pack, camera to fibre kit input, fibre kit to FC, fibre length to mission,
  release rating to cargo, cameras to compute CSI ports; regulated rails; UART budget; battery to frame bay;
  frame take-off rating; receiver to handset protocol and band; goggles or monitor to video system or fibre
  ground unit; cargo to bay and gear; regulator to load and pack; tip Mach (WARN); CG (WARN); charger to pack
  cells and connector; GPS and compass placement (WARN); camera body to the frame cage (WARN with the
  millimetres over and the printed-mount remedy); each RF link the mission flies on, at its farthest point (control radio to receiver and VTX through its
  antenna to goggles on `radio_fpv`, the RF backup on fibre): OK with the reach and the need, FAIL with both, UNVERIFIED naming each
  absent field.
- Avionics by control system: `radio_fpv` receiver, VTX, camera, antenna, goggles and a handset on the
  receiver's band; `fibre_*` the shortest sufficient fibre kit, a camera matching its video input, a
  long-range receiver, a release when there is cargo, a handset and a monitor taking the ground unit's output
  (plus the ground computer and input bridge for AI ground); `autonomous_onboard` compute, two global-shutter
  cameras, rangefinder, optical flow, a development receiver, a release when there is cargo, optional
  development video; GPS when requested; a PDB on a hexa. Video system by objective when `auto`: digital for
  best reliable when a complete digital set exists, analog for cheap. A charger per candidate in the fleet
  bucket; regulators added for loads without a supply. Links rank the candidates: verified before unverified; a refuted pairing only when every pairing is refuted
  (the farthest-reaching, whose FAIL proof refuses the build); an analog VTX takes the antenna whose link reaches; the objective's video
  system yields to a verified link with a note.
- Reliability index per component: data completeness, independent tests, store rating, review volume,
  sourcing depth (US bonus), support, price stability from the listing history, weighted by
  `reliability_weights`; halved on a source conflict; minus the capped failure-report penalty.

## Search and engine

- `enumerate_candidates`: layouts × a beam of motor and prop combinations per diameter (ranked by published
  thrust per unit mass, then the objective) × cells × one pack per capacity class × ESC, FC and frame options,
  with per-run caches, a quick thrust gate, an ideal-energy gate (a pack that cannot cover the endurance even
  at FM 1 is skipped with a stated reason), charger and regulator picks and a 2P retry when only energy fails.
  Pins: `prop_size_in` within ±0.3 in below 13 in and ±1 in from 13 in; cells; layout.
- `evaluate`: assembly, cruise speed, derived margins at that speed, simulation, checks with a margin to
  the limit each, cost in three buckets, reliability, proofs, confidence, warnings. Feasible = every check
  OK, no FAIL proof, confidence not refused.
- A short link refuses as `link_range` (after range, before endurance) with, per short link, the distance needed, the reach of the best pairing the catalogue offers with its parts and limit, the shortfall and what to relax (range, the fade margin when the budget governs, parts to add); `reevaluate` refuses a swap that leaves a link short the same way.
- `rank`: objective (reliable or cheap), requirement-margin term, hover band term; score terms kept on every
  candidate so each alternative says why it was not chosen.
- `Engine.build`: missing fields and bad overrides give `Refusal(inputs)`; the effective policy is the
  profile plus overrides; the result carries `margins`, `run`, `requirement`, `selection`, `score_terms`
  and diverse alternatives. `_refuse`: the nearest candidate (fewest failures, then best ratio), the
  constraint by priority, `passes_under_profile` from a re-run under the less conservative profiles, pins in
  `what_to_relax`. `feasibility`: max payload, max range and endurance among lifters, min cost, feasible
  layouts and prop sizes, missing fields. `reevaluate`: the stored selection with parts swapped by role,
  evaluated without a search; a swap that breaks a check is a refusal. `run_meta`: run id =
  sha256(request, policy hash, catalogue hash, engine version); the Monte Carlo seed comes from the request alone, so a policy value or part a build does not read never reseeds it.

## Outputs (`outputs/`)

| Module | Produces |
|---|---|
| `bom.py` | `bom(build, quantity, SparesPolicy)`: three buckets, per-aircraft and total units, batteries from the sortie schedule (`packs_needed`), props as consumables, unpriced parts listed |
| `firmware.py` | ArduPilot parameters (frame, battery from cells and reserve, motor seeds, failsafe = land, EK3 sources for GPS-denied autonomy, `WPNAV_SPEED`, `ANGLE_MAX` from the derated margin, `RNGFND1_MAX/MIN` from the rangefinder, `FS_GCS_ENABLE 5` with a companion); PX4 parameters when the controller runs only PX4; Betaflight CLI (voltages, DShot, failsafe, HEXX or QUADX mixer, `resource MOTOR n` from the target's pins); bench steps by class |
| `wiring.py` | wiring rows with gauge from each run's current and the connector; `wiring_svg` |
| `placement.py` | `placement()`: every item's size, position, role and component id from the policy fractions, the geometry and the catalogue dimensions; the engine's own CG; top and side SVG with dimensions |
| `visual.py`, `models.py`, `glb.py` | the scene JSON from `placement()`, the self-contained three.js page with two-column callouts and a legend; the manufacturer model store `catalog_data/models/index.json` (glTF, licence per file); GLB export through trimesh |
| `cad.py`, `materials.py` | `planned_parts()`: spool mount, release bracket, camera mount, computer tray, landing-gear extension, frame-spec plates, each dimension with its source; STEP and STL through CadQuery (optional `cad` extra); print settings per material (PETG, ASA, PA-CF) |
| `guide.py` | the nine-section build guide (summary, parts, tools, build order with per-part steps from dimensions, firmware, first flight, cargo, spool and computer specifics with the printed parts, bench checks, software and simulation) as Markdown, HTML and PDF |
| `explain.py` | deterministic English for builds, confidence and refusals; the LLM-off fallback |
| `evidence.py` | the evidence bundle per build, JSON and Markdown (`python -m rotorforge_engine.outputs.evidence --profile P --catalogue DIR --policy FILE [--ecalc DIR] [--reports DIR] [--sitl FILE] --out DIR`), below |

Evidence bundle: every number names its source (URL, path or source id), a policy key or the computation that produced
it. `unexplained` lists a number that names none; `not_reproduced` every comparison with the engine or a stated formula
that does not come out equal, with both values; `absent_as_zero` every entry whose engine number counts a figure no
record states as zero (a part's mass, an avionics part's power, the motor current in the hardware line and the Monte
Carlo's thermal check, ENG-146). A bundle with any such entry is never called fully sourced, and the CLI exits 1.

| Part | Content |
|---|---|
| Parts | every spec field with value, unit, source URL, publisher and class, licence, derivation and read date; a field without reliable provenance flagged `unsourced`; an absent field with what the computation uses in its place |
| Mass | each line with the field or policy values behind it and its formula checked; the hardware line's three policy values, the masses its fraction multiplies and the motor current |
| Performance | each figure with its formula, the rotor path (table with the density counted once; model with coefficients from the record or calibrated from a named table; fallback with `fallback_fm`'s pieces), and the part fields, policy values and derived margins it read |
| Checks and proofs | each margin formula; each proof with the fields it compares, a radio link with its reach, the limit that sets it and its budget |
| Re-evaluation | the stored selection evaluated again with the run's seed; every figure carries `recomputed_equal` |
| Cross-checks | the UIUC sweep, the eCalc calculator check and the propulsion residuals of the build's size class; a saved eCalc result of the same motor, propeller and pack; a simulator report whose layout and frame equal the build's |
| Run | the hashes and the command that reproduces the bundle byte for byte |

## Workshop (`outputs/workshop.py`, `schema/components.py`)

`Category.TOOL` with `Tool(subtype, per, priority, rules, unit, specs)`; subtypes soldering, rework, esd,
hand tools, measurement, power supply, battery safety, thrust stand, crimping, storage, consumable, printer;
`TOOL_REQUIRED_FIELDS` by subtype (soldering `power_w`; power supply `voltage_max_v`, `current_max_a`;
thrust stand `thrust_rating_g`; printer `materials`). `inputs_from_builds` reads the highest cell count, the
pack-lead gauge, the largest published thrust, the heaviest all-up mass, screw sizes, connectors, packs to
recharge per day and the policy build hours. Rules, one function each: per technician (station by lead
gauge, extractor, ESD, hex drivers from the screws, cutters, multimeter, smoke stopper); per bench (supply,
rework, microscope, scope; benches = ⌈technicians / 2⌉); propulsion test (stand ≥ `workshop_stand_margin` ×
the largest thrust, tachometer, scale); charging (class by cells, channels from the sortie schedule, checker,
bags or boxes, extinguisher); crimping for heavy connectors; consumables from the wiring rows and the geometry
(wire by gauge and length, solder per joint, heat-shrink, connectors, filament); storage; printer or print
service. `workshop()` returns lines with rule, spec, priority and a priced catalogue tool or "unpriced", a
layout, totals and notes; `workshop_cost_estimate` prices the must-have equipment per search candidate for
`budget_scope.workshop`.
