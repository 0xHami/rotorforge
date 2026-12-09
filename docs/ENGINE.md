# Engine (`rotorforge_engine/`)

Entry points: `Engine(catalogue, policy).build(req, alternatives=None, max_candidates=None) -> Build | Refusal`,
`Engine.feasibility(req) -> Feasibility`, `Engine.reevaluate(build, swaps) -> Build | Refusal`. SI inside the
physics; grams, mm, inches and mAh at the boundaries. Air density ρ, g = 9.80665.

## Modules

| Module | Does |
|---|---|
| `policy.py` | `Policy`: every margin, derate and fallback with a `description`; `load`, `save`, `describe`, `diff`, `bump`, `hash`; profiles `with_profile`, `with_overrides`, `effective`, `margins_used`, `margin_keys`; `user_adjustable` keys and `override_limits` |
| `schema/` | components, provenance, listings, requirements, results (docs/DATA.md) |
| `physics/atmosphere.py` | `air_density(alt_m, temp_c)`, `altitude_for_density`, `speed_of_sound_ms`; `RHO_SEA_LEVEL` |
| `physics/motor.py` | `MotorModel(kv, rm_ohm, io_a, esc_r_ohm)`: `operating_point(rpm, shaft_w, v_pack)`, `max_rpm_at_voltage`; `esc_class_resistance` |
| `physics/propeller.py` | `PropModel(d, pitch, blades, ct0, cp0, fm_fallback)`: thrust, power, torque, figure of merit; `calibrate_from_table`; `typical_ct0` |
| `physics/battery.py` | `PackModel`: OCV(SoC), sag, `current_for_power`, `current_at_nominal`, usable energy; `default_ir_mohm` |
| `physics/rotor.py` | `RotorUnit`: `state_for_thrust` (table, model, fallback), `full_throttle(rho, supply)` (`max_thrust_n` and `max_rpm` its stiff-supply case), `rating_candidates`, `stand_candidates`, `tip_mach`; `match_table`, `published_maximum`, `TABLE_RHO` |
| `physics/performance.py` | `Aircraft` mass model, `hover_state`, `cruise_power_w`, `simulate` (step discharge), `optimal_cruise_speed_ms`, climb, ceiling, max payload, thrust-to-weight, drag area, display clamps, `packs_over_life`; `pack_supply`, `full_throttle`, `rating_current`, `pack_full_throttle_current`, `stand_thrust` |
| `physics/link.py` | free-space path loss, received power, the budget's reach, a stated range bounding it; `link_budget` names what governs |
| `physics/validation.py` | `residual_report`: the fallback model against real published tables |
| `geometry/layout.py`, `geometry/cg.py` | spacing, minimum wheelbase, tip clearance, frame fit, footprint; CG from placement rules |
| `electrical/sizing.py` | wire gauge, connectors, ESC, pack discharge, BEC rails, UARTs, motor outputs, hardware mass |
| `assembly.py` | `Selection` -> `Assembled`: mass table labelled spec or policy, the ESC channel's series resistance (`esc_resistance`), rotor unit (cached per motor, prop, ESC resistance, voltage and density) and rating current (cached per motor, prop, pack, rotor count and density), each cache keyed on every value exactly, the pack's full-throttle current the pack leads are sized for (`lead_current`), pack model, drag area, CG, uncertainties by provenance |
| `compat/rules.py` | `proofs()`: 27 field-against-field interface checks |
| `compat/links.py` | the mission's RF links at the farthest point: `check_link`, `mission_links`, `failing_links`, their proofs, `link_tier` for the planner, `link_shortfall` for both refusal paths |
| `optimise/avionics.py` | control-system-first avionics plan; `pick_charger`, `add_regulators` |
| `optimise/reliability.py` | `reliability_index(c, cat, policy)` |
| `optimise/search.py` | `enumerate_candidates`, `evaluate`, `rank` (`near_tie`, `score_band`, `tie_key`), `choose_cruise_speed` |
| `margins.py` | `derive(req, policy, cruise_speed)`, `apply(policy, derived, wind)` |
| `confidence/montecarlo.py` | `evaluate(nominal, uncertainties, requirements, policy, seed) -> ConfidenceBreakdown` |
| `engine.py` | `Engine`: build, feasibility, reevaluate, refusals, run metadata |
| `outputs/` | BOM, firmware, wiring, placement, visual, models, GLB, CAD, materials, guide, explain, workshop, the design card (below) |
| `designs.py`, `schema/designs.py` | the design library: a build made into a record, what keeps a build out, the records on disk (Designs, below) |
| `catalog/` | store, validator, access register, ingestion parsers, merge, promote (docs/DATA.md) |

## Policy

`Policy` holds 111 values, each with a meaning, plus a version and changelog; `catalog_data/policy/default.json`
is the saved default and `tests/test_policy_version.py` fails when it drifts from the code. Groups: thrust derate and
thrust-to-weight floors by wind; hover throttle band and current fraction; pack mass fraction; climb and
ceiling; duty; ESC, BEC, connector and battery margins; wire current density; connector limits; tip clearance;
OCV curves and default internal resistance per chemistry; cruise defaults and drag area scaling; cargo
density; hardware and frame-spec mass estimates; figure of merit by diameter and its factor by diameter and pitch ratio; fallback efficiency and
uncertainty; the ESC's series resistance by current class; the sea-level density; Monte Carlo samples, seed and near-tie band and
confidence thresholds; reliability weights and failure-report penalty;
motor thermal model; tip Mach; display caps; placement fractions and CG envelope; search beam and battery
classes; pin tolerances; lifetime and mission values; printed-bracket and screw-engagement rules; workshop
thresholds; the radio link fade margin; the lean-angle fraction ArduPilot's ANGLE_MAX takes of the tilt the derated thrust holds level. `margin_profiles` holds the three profiles, `user_adjustable` the keys a user may override per
build, `override_limits` their ranges ([min, max], a null side open; NaN and infinity are refused for every override). Physics constants (density, OCV curves, FM table) are not adjustable
per build. `value_sources` names where a value read from a third party comes from, as a record's provenance does
(`esc_resistance_by_class`: eCalc xcopterCalc, private use, membership); `licence_audit`, `paid_sources` and `public_view` treat
such a value as the catalogue treats a component, and the public view empties it.

## Physics

- Atmosphere: ISA pressure `p = p0 (1 − L h / T0)^(g/(R L))`; `ρ = p / (R T_actual)`, R = 287.05 J/(kg K); ISA sea level
  is `RHO_SEA_LEVEL`, 1.2250123 kg/m³ as this model computes it (101325 Pa / (287.05 × 288.15 K)), the engine's one sea-level
  density (`TABLE_RHO`, `air_density_sea_level`); ceiling where derated thrust-to-weight equals `ceiling_twr` (bisection), in
  air whose temperature is the request's at its altitude and falls 0.0065 K/m above it (`temperature_at`), bounded by the
  lowest `max_altitude_m` the motor and the battery state, the warning naming the part.
- Propeller: `T = ct0 ρ n² D⁴`, `P_shaft = cp0 ρ n³ D⁵`; momentum theory `v_h = sqrt(T / (2 ρ A))`,
  `P_ideal = T v_h`, `FM = P_ideal / P_shaft`. Calibration from a published table: `ct0 = median(T / (ρ n² D⁴))`,
  `cp0` from shaft power `(I − Io) RPM / KV` when Rm, Io and KV are known, else `P_elec η_fallback`.
  Fallback without coefficients: `P_shaft = P_ideal / FM(D)` with FM by diameter from the policy (0.42 at
  3 in to 0.72 at 30 in); uncertainty `fallback_uncertainty` (20 %).
- Motor: `Kt = 60 / (2π KV)`, `E = RPM / KV`, `V_m = E + I Rm`, `τ = Kt (I − Io)`, `P_shaft = (I − Io) E`;
  `P_pack = P_elec + I² R_esc`: the ESC is a series resistance per channel, the ESC record's sourced `resistance_ohm`, else
  eCalc's class for its continuous rating (policy `esc_resistance_by_class`: the largest class at or below the rating, the
  smallest below them all; private use, empty in the public view), else 0 with a note; duty `(V_m + I R_esc) / V_pack`;
  full-throttle rpm by bisection on the propeller's torque curve against the pack's loaded voltage less I R_esc. Fallback
  without Rm and Io: `P_elec = P_shaft / η_fallback` (0.78, motor and ESC together, no ESC term of its own), `V_m ≈ E / 0.9`.
- Rotor unit, three paths in order. First, a thrust table for this prop (±0.15 in, same blades, the pitch within 0.6 in where
  the table states one) within ±6 % of the pack voltage, read at the required thrust and density-corrected once: `sqrt(ρ0/ρ)`
  more power for the same thrust, with ρ0 = `TABLE_RHO`. The most a table gives at ρ is its top thrust × ρ/ρ0 at the same top
  rpm. Below the first point, and in air denser than the table's above the top point up to that maximum, T^1.5 extrapolates,
  with the table's uncertainty plus 0.03. Second, the coefficient model with the DC motor (10 %); coefficients calibrated from
  the motor's table at the same diameter and blade count are fitted at `TABLE_RHO`, so the build's density acts once, through
  the model; a table whose points give no ct0 or cp0 calibrates nothing, and the note says why. The fit (`calibrate_from_table`)
  is the median over the table's points of T / (ρ n² D⁴) and of the shaft power over ρ n³ D⁵. A table states the supply's power,
  and below full throttle the windings carry more current than the supply, so the winding current i comes from the energy balance
  at the back-EMF e = rpm / KV, `P_elec = (e + i Rm) i`, and the shaft power is `e (i − Io)`; on KDE's 30.5 in tables this gives one
  cp0 across the throttle range and a figure of merit near 0.7. Third, momentum theory with
  `fallback_fm` and η_fallback (20 %).
- Full throttle (`performance.full_throttle`, the one point every caller reads) is solved at the loaded pack,
  `V = V_pol − R_pack (N I + P_c / V)`: V_pol the policy voltage (`twr_voltage`: nominal, or full charge) behind the
  resistance the discharge uses, N rotors drawing I each and the continuous loads P_c. The candidates
  (`RotorUnit.full_throttle`): the coefficient model with the DC motor, the motor seeing the pack's voltage less I R_esc, one
  operating point; and every figure measured on this propeller (the matched table's top point, the published maximum: the
  largest point of the tables measured on it), measured at the ESC input with the bench's ESC, so it takes no ESC loss of its
  own. A figure is taken down, never up: × (V/V_ref)² below its voltage, × ρ/ρ0 into thinner air, held at its voltage and the
  bench's density otherwise. Used as measured it is one operating point with its own rpm; anywhere else its thrust, current
  and rpm are lower bounds. The thrust is the largest bound, then the lower of it and the model's point. The rpm is
  min(upper estimate, max(model, floor)), the floor the largest rpm the bounds prove and the upper estimate the smallest they
  allow; `rpm_source` names it ('model', 'floor', 'upper_estimate'; 'table', 'published' or 'propeller' for a figure used as
  measured; 'table_estimate' and 'fallback' for estimates). A figure without a current is taken under the larger of the
  model's current and the motor's `max_current_a`; with neither it bounds nothing, gives the thrust only where nothing else
  does, and the point is unverified. A point that states a throttle below 100 % is part throttle: a lower bound only, never
  one operating point. `max_thrust_n` and `max_rpm` are the same solver on a constant supply (no pack sag).
- Ratings (`performance.rating_current`): the full-throttle current per motor the ESC check, the pack's full-throttle current,
  the wire gauge and the per-amp hardware mass read, an upper estimate on the build's own propeller at full charge (the
  pack's full-charge open-circuit voltage behind its resistance, every rotor drawing, no continuous load): the largest of
  each full-throttle figure's current taken up, never down (× (V/V_ref)² above its voltage, × V/V_ref below it, × ρ/ρ0 in
  denser air), and the coefficient model's current without the ESC's drop; where no full-throttle figure states a current,
  the larger of the model's and the motor's `max_current_a` ('motor_rating'); else none, and the ratings are unverified. A
  point measured below full throttle sets a lower limit, taken down, never up (× min(1, (V/V_ref)²), × min(1, ρ/ρ0)); where
  the candidates fall under it the rating is held at it ('part_throttle', unverified), and a lower limit alone gives no
  rating. The pack's full-throttle current (`Performance.pack_full_throttle_current_a`) is every rotor at the rating current
  (where a lower limit holds it, the larger of it and the ESC's continuous rating per channel; where none, that rating) and
  the continuous loads at the pack's terminal voltage under that draw. The stand figure (`stand_thrust`,
  `Performance.stand_thrust_g`) is the most thrust per motor a stand carries on this propeller at full charge in the bench's
  air: the largest of each full-throttle figure × max(1, (V_full/V_ref)²) and the model's own point there without an ESC
  drop; none where nothing gives one or a part-throttle lower limit lies above every candidate.
- Battery: `V_nom = cells × v_nom_per_cell` (LiPo 3.7, LiHV 3.8, Li-ion 3.6, semi-solid 3.7, LiFe 3.2);
  OCV(SoC) piecewise-linear per chemistry; `R_pack = cells × IR_cell`, datasheet or the policy default scaled
  by 1000 mAh / capacity, times `1 + ir_temp_coeff_per_c × max(0, ir_reference_c − T)` for cold packs;
  loaded current `I = (OCV − sqrt(OCV² − 4 R P)) / (2 R)`, no real root means the pack cannot deliver;
  the hover current and the current at the thrust the mission demands are the same root at `V_nom`
  (`current_at_nominal`), so the sag is in every check that reads them; a power past `V_nom² / 4R` is stated in
  words, never as a number; usable energy = capacity × (1 − reserve).
- Mission equipment (`equipment_kg`, `equipment_w`): the request's own figures for equipment the catalogue does not hold. The
  mass is a line of the mass table with provenance `request`, part of the empty mass, never released, placed where the cargo
  hangs for the CG; the draw is in the continuous loads; the drag area counts it as a cube at the cargo density, as it counts
  cargo without dimensions; 'Supply for the mission equipment' is UNVERIFIED when it draws power.
- Thrust-to-weight (`thrust_to_weight`): the published static thrust at full throttle, all rotors, over the take-off weight,
  that the aircraft is flown for; no upper limit. Times `thrust_derate` it is the build's thrust floor where it is above the
  wind's (`margins.thrust_floor`, `margins.asks_thrust`), on a transit mission too. The beam grounds a pair at the wind's floor
  only and the search tries every pack of a pair, so a figure none reaches is refused on `thrust_to_weight` with the highest
  published figure any combination reaches, read among the candidates whose pack feeds full throttle and whose proofs hold apart
  from the two that read the demanded thrust ('Pack discharge rating', 'Battery connector').
- Tether (`tether_m`, `tether_g_per_m`, `tether_power_w`, all three or none): the cable lifted at full height is a line of the
  mass table with provenance `request`, hung at the centre. The checks `tether_power` (hover power within
  `tether_power_fraction` of the tether's) and `tether_reserve` (the pack alone hovers `tether_reserve_min`) stand in for
  endurance and range, the confidence samples both, and the search sizes the pack for the reserve. `Performance.tethered` is
  set, `hover_min` is the pack's own, and the build says the flight time is the ground supply's. 'Tether drag in wind' and
  'Tether supply to the pack' are UNVERIFIED proofs. ArduPilot and PX4 land on a low pack (the ground power has failed).
- Mass: empty = frame (catalogue or policy spec estimate `120 g (W / 0.224 m)^1.6`, ×1.35 for hexa) +
  N motors (+ ESCs or stack) + N props + FC + packs + avionics + spool canister + airborne unit + compute +
  hardware (`20 g + 5 % of frame, motors and ESCs + 0.8 g per amp` of the rotors' rating current). Take-off =
  empty + cargo + fibre (`length × g/m`, paid out with distance). The fibre pays out at the kit's stated `fibre_g_per_m`, else
  at `fibre_density_g_cm3 × π d² / 4` from its printed `fibre_diameter_mm` when the policy holds a sourced density (unset today:
  no reading is saved under `value_sources`), else at none: the whole spool is empty mass for the mission and the Fibre payout
  proof is UNVERIFIED (`assembly.fibre_payout`). The canister is the spool less its fibre plus the airborne unit; a stated rate
  whose fibre outweighs the spool is refused, never clamped. Frame MTOW estimate when unrated: `1200 g (W / 0.224)^1.6`.
  Drag area `CdA = 0.012 m² (W / 0.224)^1.6` + cargo `1.05 × face area` (dimensions, or a 500 kg/m³ cube).
- Flight: hover `T = m g / N`; pack power = N P_pack(T) + avionics + compute; hover current at the loaded pack
  (above); ESC duty = the rotor's duty at `V_nom` × `V_nom / (V_nom − R I)`. Forward flight at airspeed v:
  `D = ½ ρ v² CdA`, `T = sqrt(W² + D²)`, Glauert induced velocity by fixed point; pack power = static pack
  power at that thrust × `(v_i + v sin α) / v_h` + continuous loads. Headwind: airspeed = cruise + wind ×
  (1.0 one way, 0.5 round trip). Discharge in 100 SoC steps with the fibre paid out; range = distance one way
  or distance / 2 round trip; `return_empty` solves the turnaround with the cargo released.
- Cruise speed: when blank and `optimise_cruise_speed` is on, each candidate flies the speed with the least
  energy per metre (scan `cruise_speed_search_kmh`); the result names user, range-optimal or class default.

Radio links: FSPL(dB) = 20 log10(d / m) + 20 log10(f / Hz) − 147.55; received power = transmit power (dBm) + transmit gain + receive gain − FSPL, free space between the antennas with no cable loss; the reach is the distance where it equals the receiver's sensitivity plus the fade margin; a maker's stated maximum range bounds it, the lower governs and the result names which. A closed link whose parts print no budget figures reaches its maker's stated maximum range less the fade margin, stated x 10^(-margin / 20) (`faded_stated_range_m`): the maker states the range unobstructed and free of interference, which is read as the zero-margin reach (SIYI's 15 km gives 1.50 km at 20 dB). A stated range never verifies a link without the fade margin, and the proof names it. The farthest point is `range_km` (the distance reached, round trip and one way alike). The fade margin (20, 20 and 10 dB by profile, a 0 dB floor and no ceiling) covers multipath, body and airframe shadowing, polarisation and antenna-pattern loss; source: Campbell Scientific application note 3RF-F, section 8 (20 to 30 dB for a mission-critical link), saved as an excerpt under `tests_scrape/fixtures/s.campbellsci.com/`.

## Margins and checks

- `TWR_derated = N T_ft derate / W`, T_ft the full-throttle thrust at the loaded pack, against the floor by wind;
  climb from the hover power balance must exceed `min_climb_rate_ms` (a floor of 0 asks no climb, so neither the
  requirement checks nor the confidence samples carry a climb check); hover current fraction and hover duty below
  their maxima; ESC continuous ≥ `esc_headroom` over the rating current (the proof names a motor's rated current as
  such; over a part-throttle lower limit it is UNVERIFIED, FAIL below the limit × (1 + `esc_headroom`)); pack continuous
  ≥ `battery_c_margin` × hover current, burst ≥ the current at the mission thrust; the pack's full-throttle current above
  its burst is a WARN, which names what the current rests on where no full-throttle figure gives it (the ESC's continuous
  rating per channel, or the larger of a part-throttle lower limit and that rating), UNVERIFIED with no such current;
  connector continuous ≥ 1.5 × hover and momentary ≤ 3 × rating; a PDB rated for the pack's cells, its continuous rating ≥
  `pdb_cont_margin` × hover and the full-throttle current ≤ `connector_peak_factor` × that rating; tip clearance ≥ max(10 % D, 15 mm) with spacing
  `W sin(π/N)`; pack ≤ `max_pack_mass_fraction` of all-up mass; frame rating ≥ all-up mass; max payload at the floor =
  `N T_ft derate / TWR_min − empty − fibre`; motor-out on a hexa: `(N − 2) T_ft derate / W ≥ motor_out_twr`; above sea level,
  the operating altitude ≤ the lowest `max_altitude_m` the motor and the battery state (`altitude_rating`; a refusal names
  the part, the highest rating on offer and the altitude that passes).
- Profiles (conservative, the defaults; standard; minimal): thrust derate 0.70 / 0.80 / 0.90; TWR floors
  calm, moderate, strong 1.9, 2.1, 2.5 / 1.7, 1.9, 2.2 / 1.4, 1.5, 1.8; hover current fraction 0.60 / 0.70 /
  0.85; hover duty 0.80 / 0.85 / 0.92; ESC headroom 0.25 / 0.15 / 0.05; battery C margin 1.25 / 1.15 /
  1.05; connector margin 1.5 / 1.3 / 1.1; PDB margin 1.5 / 1.3 / 1.1; BEC headroom 0.30 / 0.20 / 0.10; pack fraction 0.70 / 0.75 /
  0.80; climb 3.0 / 2.0 / 1.0 m/s; tip clearance 0.10 / 0.08 / 0.05; confidence flag and refuse 0.60 and
  0.40 / 0.50 and 0.30 / 0.40 and 0.20. A floor below 1.15 is refused.
- Derived from lifetime and mission (`margins.derive`): single flight keeps the per-flight thermal curve
  only (`thermal_fraction_by_minutes`: 1.0 at 3 min to 0.6 at 90 min, interpolated on the mission minutes),
  ESC headroom `esc_headroom_single_flight` and reserve `single_flight_reserve_pct` when the pack is not
  reused; reusable keeps min(per-flight, cumulative heat model, profile cap) with the binding one named;
  ambient above `motor_rating_reference_c` derates the allowed fraction by `motor_thermal_derate_per_10c`;
  hover share below `hover_share_threshold` without a precision landing uses `min_twr_transit`; a request's
  `thrust_to_weight` (published static thrust over take-off weight) times `thrust_derate` is the floor when it is
  above that one (`margins.thrust_floor`), with its origin on the result; every
  mission needs cruise authority `N T_ft derate / sqrt(W² + D²)` at cruise + gust ≥ `min_cruise_authority`.
  Mission minutes = endurance, else range / speed (× 2 round trip) / (1 − hover share, a share under 1, never clamped), else
  the policy's `mission_minutes_default`. A request that names no reserve lands at the policy's `reserve_pct_default`.
  `margins.apply` copies the policy with those floors; the physics constants are untouched.
- Confidence: 2,000 samples of thrust and power (correlated by `thrust_power_correlation`), capacity,
  policy masses (20 %), CdA (30 %), avionics (10 %); re-derived TWR, times, range, climb, hover fraction,
  cruise authority; the pass fraction is the score, with a sigma margin per check and the dominant inputs. A motor
  that states no current rating has an unverified `motor_thermal` check (named in the warnings) and no thermal check
  in the samples, never one that passes on no data (ENG-146).
  Every request and every candidate draws the same samples, from the policy's `monte_carlo_seed` (7), which the
  run metadata records.

## Validation of the fallback model

`physics/validation.py` recomputes every published point at 40 % throttle and above. It compares the
model's pack power with the table's watts as printed (supply V × I at the ESC input, the bench's ESC included,
where the table path takes them), as `(P_predicted − P_published) / P_published`. Both paths run on the fallback
efficiency, motor and ESC together, so the model adds no ESC term of its own. On the saved KDE Direct and T-Motor
tables (18 tables, 102 points, 24.5 to 30.5 in, pitch factor 1, at `TABLE_RHO`) the fallback gives median +6.3 %,
median absolute 6.4 %, p10 −0.3 %, p90 +13.2 %, nothing tuned; the coefficient path gives +0.6 %. The
miniquadtestbench leg covers 31 tables of 4.0 to 6.0 in, each at its page's air density (1.178 kg/m³). There the
fallback reads each propeller's pitch: 4 to 6 in +32.6 % (p10 +8.3 %, p90 +60.0 %), 6 to 8 in (6.0 in only)
+23.5 %; the coefficient path +13.0 % and +11.3 %. By the diameter table alone the fallback gives +26.1 % and
+21.9 %. The 3 and 7 in bench tables are SCR-038.

Independent calculator check: `calculator_check.calculator_residuals` gives the engine exactly eCalc
xcopterCalc's inputs and compares the outputs.

- Inputs: the 39 results saved from the logged-in calculator on 2026-11-07 (`tests/fixtures/ecalc/*.json`,
  3 to 30.5 in). Each holds eCalc's own KV, Io, Rm, mass and limit as read back from its database, its cell
  constants, its printed all-up weight, the rotor count, and the elevation and temperature (ISA density).
- Engine side: `assembly.build_rotor_unit` on records built from those values, the ESC's series resistance the
  calculator's own controller resistance (`inERi`), else the policy class by the controller's continuous current
  (`calculator_check.esc_of`). The path is, in order: the motor's published table (T-Motor's U8II Pro page),
  coefficients calibrated from it, published propeller coefficients (UIUC's APC SF 8x3.8 static file), or the
  fallback. Each setup records its path and source, and the fallback also runs on every setup.
- Residual = (engine − eCalc) / eCalc for hover current, hover power, hover throttle, hover flight time and
  maximum thrust (the full-throttle point at the loaded pack against eCalc's thrust-to-weight × all-up weight);
  hover rpm and the full-throttle point's pack current and loaded voltage are diagnostics. Reported by size class,
  by path and overall; the diagnosis splits the hover-power residual into shaft power and drive efficiency. Report:
  `catalog_data/reports/validation_ecalc_2026-11-07.json` (`python -m rotorforge_scrape.gated.ecalc_check report`).

| Size class | Engine hover current against eCalc |
|---|---|
| 3 to 4 in | −10.3 % |
| 5 to 6 in | +0.1 % |
| 7 to 9 in | −22.6 % |
| 10 to 14 in | −27.1 % |
| 15 to 20 in | −24.5 % |
| 21 in and up | −29.6 % |
| all 39 | −24.7 %, 11 within eCalc's stated ±15 % |

Overall, hover throttle is −7.7 % and flight time +38.8 %. The engine's hover shaft power is 23.6 % under
eCalc's; the drive efficiencies agree to +0.5 % at the median (2.8 % median absolute, 9.1 % at most). Acceptance,
with tolerances others published: on UIUC's measured coefficients (3 setups) the engine's drive efficiency lies
within eCalc's ±15 % (−2.1 %, −1.0 %, −1.6 %); its hover current there reads −13.7 % to −14.7 % (8.890, 8.819 and
9.695 A at the loaded pack), its hover power −15.0 % to −15.9 % and its hover shaft power −16.7 % to −16.8 %, a comparison of the two sides' propeller data, not of the engine. Against
T-Motor's measured table (2 setups) the engine's fallback lies within the policy fallback uncertainty of 0.20
(hover power −4.4 % and −3.3 %, rpm −11.8 % and −11.4 %), while eCalc's own hover power lies 41 to 44 % above
that table.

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
checks ESC, pack, BEC rails, UARTs and motor outputs; `rail_assignment` and `board_becs`. Every supply is judged across the
pack's window, empty to full charge (`pack_window`: cells x the record's empty and full cell voltage, else the chemistry's OCV
curve; a 12S LiHV pack is 52.2 V full), compared exactly (`range_holds`): a load runs from the pack when the cell count it states,
else its stated range, holds the whole window; otherwise from the highest board or regulator output exactly inside its range; a
missing bound leaves its supply unproved on that side (`range_words` names it). A regulator qualifies when its input holds the
window and its output sits inside the load's range. Every load runs on one output with its own budget (`assign_outputs`, ENG-152):
outputs are never pooled; a load takes, largest current first, the output in its range with the most current to spare after its
current x (1 + `bec_headroom`); one no output can carry, or none is in range of, gets its own regulator, else a WARN. The loads
(`loads_of`): each part's stated draw; an onboard computer at its maximum draw plus the cameras it feeds over CSI or USB, which are
no loads of their own; a fibre kit's airborne unit at its `airborne_power_w`; a release servo at its stated voltage with its stall
current as a momentary load. A load that states no draw makes its output's budget UNVERIFIED.
Wire gauge per run comes from that run's current (`outputs/wiring.py`; `conductor_for_current`: the thinnest single wire of the AWG
table, 30 to 4/0, that carries it at `wire_current_density_a_per_mm2`, else parallel runs of 4/0, with no ceiling): the pack leads from the larger of the hover current ×
`connector_cont_margin` and the pack's full-throttle current / `connector_peak_factor`, unverified without one; the
distribution and motor leads from the rating current (where a part-throttle lower limit holds it, the larger of it and the
ESC's continuous rating per channel), else from the ESC's continuous rating per channel, named so, else n/a and unverified.
A build stored without these figures is read with the ones its stored selection gives on the catalogue (`wiring.live_build`).

## Assembly, proofs, avionics, reliability

- `assembly.assemble` builds the mass table (spec or policy per item), the rotor unit with a matched table or
  calibrated coefficients and the ESC channel's series resistance, the rating current and the pack's full-throttle
  current, the pack model, drag area and CG; a frame spec (mass from policy, reliability 0) when no frame fits; an
  integrated powertrain without a prop is paired with every catalogue prop in range; dual-channel ESCs count
  ceil(rotors / channels) units; a 4-in-1 is refused for six rotors. No figure counts as zero because no record states it
  (ENG-146): a part's mass is required (a record past the gate raises `MissingFigure`, and the search skips the option, naming
  the part); the wiring and hardware mass takes the current the leads are sized for (`lead_current`: the rating current, else
  the ESC's continuous rating per channel); a load without a stated draw adds nothing beyond `avionics_overhead_w` and a fibre
  kit without a stated airborne unit adds no mass or draw for it, each listed in `Assembled.unstated`. A stack's own receiver and VTX (`Stack.receiver`, `Stack.vtx`) weigh in the stack and draw from the pack; the build lists them as no parts of their own (`selection['integrated']`, written only when there is one). The build's firmware (`firmware_for`): ArduPilot for an onboard autonomous mission, a GPS autopilot, a hexa or motor-out tolerance (else PX4, else the first listed), otherwise Betaflight (else the first listed), the mission's own when the controller lists none; the proofs, the GPS pick, the wiring and `Build.firmware` read this one rule.
- Proofs (`OK` / `FAIL` / `WARN` / `UNVERIFIED`): motor bolt pattern to arms; prop mount to motor; prop size
  in the motor's range, up to a maximum the page states alone (the smallest size then UNVERIFIED, 'Propeller size to
  motor, smallest', never FAIL), or in a table; prop to frame max and tip clearance; FC mount to frame; cells to motor,
  ESC and FC; the pack's voltage from empty to full charge inside the ESC's stated supply window ('Pack voltage to ESC': FAIL
  where a stated bound is crossed, UNVERIFIED where the page states one bound only, absent where it states none; the search
  plans no ESC whose stated window the pack crosses); the rating current to ESC headroom; the full-throttle thrust (UNVERIFIED where nothing bounds the figure's
  current); motor outputs and ESC channels ≥ rotors (a count the catalogue does not hold, an output count or a stack ESC's channels, is UNVERIFIED, never a pass; the search plans no standalone ESC that states no channel count); pack discharge, the pack's full-throttle current against its burst
  (WARN) and connector; hover current to the motor's derived thermal fraction; control system to firmware; camera to
  VTX, antenna to VTX, VTX to pack, camera to fibre kit input, fibre kit to FC, fibre length to mission (the spool against the farther of the fibre length asked and the farthest point; the plan takes the shortest spool that covers it, else the longest, whose proof fails naming both),
  release rating to cargo, cameras to compute CSI ports; each load's supply ('Supply for the receiver': OK from the pack or a
  named board output, UNVERIFIED where its record states no input range on the side its supply needs); each output's own budget
  ('12 V rail budget (the PDB)'); UART budget (a GPS counts by its interface; a part on the board, or a GPS whose interface or CAN port is unsettled, counts only as far as the ports allow, else UNVERIFIED with the reason); a rangefinder or optical-flow sensor to the flight controller by the interfaces it prints ('Rangefinder to flight controller', `sensor_port`: a UART when it prints one, counted in the serial ports proof; CAN when it prints CAN and no UART, judged as a GPS's; I2C alone, or RS-232 or RS-485 alone, UNVERIFIED); GPS to flight controller by its interface (a UART by the controller's count, a CAN port by its count and a firmware that drives a CAN GPS, ArduPilot or PX4, never Betaflight; an absent interface, count or listed firmware is UNVERIFIED); a part the build takes from its stack that a swapped stack lacks (FAIL); the board's supply for its own receiver and VTX (UNVERIFIED with their draw); battery to frame bay;
  frame take-off rating; each load without a stated draw ('Power draw of the receiver'), a fibre kit's airborne unit without a stated mass
  or draw, and a fibre kit's payout rate ('Fibre payout': no stated mass per metre, and no sourced density for a printed diameter), UNVERIFIED; receiver to handset protocol and band, or one closed link by its name (case and spacing aside); camera to a closed link's air unit by its video input; the handset's own screen when a closed link carries the video (OK with the stated screen, UNVERIFIED without); goggles or monitor to video system or fibre
  ground unit; cargo to bay and gear; regulator to load and pack; tip Mach `(π D n / 60 + V) / a` at the full-throttle rpm at
  full charge, its source named, V the cruise airspeed on the advancing tip (WARN); CG (WARN); charger to pack cells and connector; GPS and compass placement (WARN); camera body to the frame cage (WARN with the
  millimetres over and the printed-mount remedy); on an onboard-autonomy build that navigates on optical flow (no GPS), the cruise
  speed against ArduPilot EKF3's flow limit at the rangefinder's range (height up to 0.7 x range - 1 m, ground speed up to
  (EK3_FLOW_MAX - 1) x that height, `flow_navigation_limits`): OK inside it, WARN above it naming the limit and the rangefinder
  range or velocity source that would allow the speed, UNVERIFIED without a range; each RF link the mission flies on, at its farthest point (control radio to receiver and VTX through its antenna to goggles on `radio_fpv` and `gps_autopilot`, one link for control and video when a closed link carries the video, the RF backup on fibre): OK with the reach and the need, FAIL with both, UNVERIFIED naming each
  absent field.
- Avionics by control system: `radio_fpv` receiver, VTX, camera, antenna, goggles and a handset on the
  receiver's band; `gps_autopilot` a GPS (always), a receiver and its handset, a controller that lists ArduPilot or PX4 before
  one that lists no firmware (never one that lists Betaflight or INAV alone), optional video (a closed link's air unit
  carrying a camera's, else a VTX, camera, antenna and goggles where the catalogue pairs them; none with `video_system: none`)
  and a release when the cargo is left at the far end (`return_empty`); `fibre_*` the shortest sufficient fibre kit, a camera matching its video input, a
  long-range receiver, a release when there is cargo, a handset and a monitor taking the ground unit's output
  (for AI ground the same aircraft and handset with no monitor: its ground station is custom and not modelled, so no ground computer or input bridge is picked or required); `autonomous_onboard` compute, two global-shutter
  cameras, rangefinder, optical flow, a development receiver, a release when there is cargo, optional
  development video; GPS when requested; a PDB on a hexa, picked per candidate for its pack's cells (`pick_pdb`; with none rated
  the plan's stays and 'PDB to battery' fails), 'PDB to battery' and 'Current to PDB' proving it, its BECs counted as rails only
  when both pass. Video system by objective when `auto`: digital for
  best reliable when a complete digital set exists, analog for cheap. A charger per candidate in the fleet
  bucket; regulators added for loads without a supply. Links rank the candidates: verified before unverified; a refuted pairing only when every pairing is refuted
  (the farthest-reaching, whose FAIL proof refuses the build); an analog VTX takes the antenna whose link reaches; the objective's video
  system yields to a verified link with a note. A stack's own receiver serves when a handset of the catalogue fits it, its own VTX when the catalogue holds a camera of its video system and goggles that show it; either fills its role with no separate part, else a separate one is fitted and a note says why. A closed link's air unit pairs only with a handset of the same link and carries the camera's video when its video input takes the camera (no VTX, antenna or goggles then); when the catalogue's receivers and handsets pair with nothing, the refusal names each side's links and the part that would pair with each. The GPS is picked per candidate by the GPS proof's rule.
- Reliability index per component: data completeness, independent tests, store rating, review volume,
  sourcing depth (US bonus), support, price stability from the listing history, weighted by
  `reliability_weights`; halved on a source conflict; minus the capped failure-report penalty.

## Search and engine

- `enumerate_candidates`: layouts × a beam of motor and prop combinations per diameter, kept three times over (`search_beam_per_class`
  each, then by the objective; a pair whose derated thrust is under the weight of its own motor and propeller at the thrust-to-weight
  floor, or that has no thrust figure at all, is left out before the ranking and named in the skip reasons, as is, for a pinned
  propeller size, every motor that states neither a propeller range nor a test table and so pairs with nothing): the strongest by the thrust per unit mass the motor can drive at its top cell count (the rotor
  model's thrust, a table measured on the propeller being the model's own figure, held to the power the motor's rated current draws,
  power growing as thrust to the 3/2; a published thrust only where the model cannot run), and the most efficient in grams per watt
  at the class's reference thrust (the median thrust over the thrust-to-weight floor) among the pairs that make it with the floor's
  margin, so a range request keeps the efficient pairs lift alone would drop, and the lightest pairs that still carry the request's
  cargo, mission equipment and tether at the floor with the airframe at `AIRFRAME_SHARE` (1.6) times the propulsion's mass, so a
  small mission keeps the small pairs that are enough for it × cells × one pack per capacity class (a battery of
  that cell count, else the fewest identical batteries in series that make it, at most `search_series_max`, `Selection.packs_series`: the string has their cells,
  resistance and mass added and one battery's capacity; `Selection.string_battery` is the record the voltage proofs read, the
  charger and the connector proofs read the battery itself; the search evaluates `search_batteries_per_cells` classes: every class
  where the catalogue holds no more, else from the first whose pack flies the endurance and range asked by the mission's own cruise
  and energy simulation (`_energy_ratio`, no proofs and no confidence), the smaller ones passed over without an evaluation, and
  where no class flies it the one passed over that came closest, with its two-pack twin) × ESC, FC and frame options,
  with per-run caches, a quick thrust gate on the full-throttle point (`screen_thrust_n`), an ideal-energy gate (a pack
  that cannot cover the endurance even at FM 1 is skipped with a stated reason), charger and regulator picks and a 2P
  retry when only energy fails (and, before it, a harness retry: a candidate whose power distribution board fails its cells or
  current proof is evaluated again without the board, its ESC runs spliced to the pack leads in a harness the workshop builds,
  named in the build's warnings; the candidate with the board stays, infeasible): two packs halve the pack's resistance, so the twin's ESC must carry the two-pack full-throttle
  current with the headroom; the twin keeps its option's ESC where it does, else takes the battery's first option in order whose ESC
  does (named in the build's warning), else is skipped with the reason; each twin is evaluated once. A motor takes every catalogue propeller inside its range or up to a maximum it states
  alone, else one at a size one of its tables was measured at, its mount or bore fitting the motor. The ESC options of
  a battery are those whose continuous rating carries the rating current on that pack with the derived ESC headroom,
  the figure the proof reads. Pins: `prop_size_in` within ±0.3 in below 13 in and ±1 in from 13 in; cells; layout.
- `evaluate`: assembly, cruise speed, derived margins at that speed, simulation, checks with a margin to
  the limit each, cost in three buckets, reliability, proofs, confidence, warnings. A fibre build's range is the lower of
  its energy range and its spool, the performance notes naming which governs, and every confidence sample is bounded by the
  spool too (`range_cap_km`). A check's `ratio` is value / limit
  for a lower bound, limit / value for an upper bound, 1 or 0 for `pack_power`, passing at 1 or more; its `margin` is
  ratio - 1. Feasible = every check
  OK, no FAIL proof, confidence not refused. Each bucket keeps its item count and the parts without a price
  (`Candidate.cost_items`, `unpriced`, `cost_known`); the budget check fails when the priced parts in its scope
  exceed it and is `unverified` (OK, named in the build's warnings as "budget unverified") when they fit but a
  part in scope has no price (ENG-159). Every candidate is kept for a refusal to draw its numbers from; a candidate that is
  not feasible keeps only its failed proofs once it is filed (`Candidate.lighten`: nothing reads the others again, and they
  were half its memory, about 1.8 GB against 0.8 GB on a search of 22,800 selections), a feasible one keeps them all.
- A short link refuses as `link_range` (after range, before endurance) with, per short link, the distance needed, the reach of the best pairing the catalogue offers with its parts and limit, the shortfall and what to relax (range, the fade margin when the budget or a closed link's stated range governs, parts to add; for a closed link also the stated range that would reach and the budget figures that would let the stated range only bound the reach); `reevaluate` refuses a swap that leaves a link short the same way.
- `rank`: objective (reliable or cheap), requirement-margin term, hover band term (the hover fraction from the
  candidate's own full-throttle point) and, under the reliable objective, the mass term that sizes the aircraft to
  the mission: `SCORE_WEIGHTS["mass"]` (0.30) times min(1, `ONE_SIZE` (1.5) × the lightest feasible candidate's
  take-off mass over the candidate's own), so aircraft within 1.5 times the lightest are one size
  (`takeoff_mass_g` and `lightest_feasible_g` in the score terms); score terms kept on every
  candidate so each alternative says why it was not chosen (a heavier one: both take-off masses). A missing price is never a low one: under the cheap objective a candidate with an aircraft part without a
  price ranks after every fully priced one (`unpriced_parts` in its score terms), and under the reliable objective its
  cost term is 0; the why-not wording names the parts left unpriced. Candidates within `score_tie_z` (1.96) standard errors of the top score are a near tie the Monte Carlo
  sample cannot order (`score_band`: the confidence weight × the sampling error of the two scores' difference, each
  pass fraction's variance at least (n − 1) / n², one sample in n; the cheap objective's band reads its own 0.01
  weight). They lead in `tie_key` order: the margins of the capability checks they all carry, the smallest first and
  the larger leading, then the lighter take-off mass, then the lower aircraft cost.

  | Check | Named in results |
  |---|---|
  | `thrust_to_weight` | thrust-to-weight |
  | `climb` | climb |
  | `cruise_authority` | cruise authority |
  | `endurance` | endurance |
  | `range` | range |
  | `motor_thermal` | motor thermal |
  | `throttle_headroom` | throttle headroom at hover |

  Never `pack_fraction` (dead mass raises it), `pack_power`, `frame_rating`, `sub_250g`, `max_dimension`, `motor_out`,
  `budget`, nor a compatibility proof's rating margin. The build's warning names the tie, its candidates and scores
  and the deciding margins of both builds (the autonomous golden: 'decided by thrust-to-weight: this build's +28.3 %
  against the next one's +27.8 %'); every tied build is an alternative whatever count is asked, `alternatives=0`
  included, its why-not naming the deciding check with both figures, written with the decimals their difference needs.
- `Engine.build`: missing fields and bad overrides give `Refusal(inputs)`; the effective policy is the
  profile plus overrides; the result carries `margins`, `run`, `requirement`, `selection`, `score_terms`
  and diverse alternatives. `_refuse`: the nearest candidate (`_nearest`) by its failing checks and proofs alone, never the sampled
  confidence (fewest failures, then the best ratio among them; a short link orders none): a candidate that fails only the
  confidence comes first, ordered as a tie is (the capability margins, then mass, then cost), and gives a confidence refusal
  naming the highest confidence of any candidate that passes every check and proof; the constraint by priority (a fibre spool shorter than the farthest point before the range it bounds); the refusal's `margins.derived` are its nearest build's, at that build's own cruise speed; `passes_under_profile` from a re-run under the less
  conservative profiles, pins in `what_to_relax`. A check the refusal has no sentence of its own for (a span limit) is stated in the check's words: what it asks, and what the closest combination gives. A range or an endurance a refusal gives as possible is printed short of the figure asked, to one decimal or to as many as show the shortfall (27.99 km against 28 km asked, never 28.0). A request whose own `thrust_to_weight` sets the floor and is not reached is refused on `thrust_to_weight`: asked, the figure on published thrust with what the aircraft carries; possible, the highest published thrust-to-weight of any combination whose pack feeds it and whose proofs hold, with that build. A compatibility refusal carries the failing proof's figures (asked: the interface and its requirement; possible: the parts, the result and the margin); a CAN GPS refused because the build's firmware has no CAN driver adds a GPS on a UART and `needs_gps` to what to relax. `feasibility`: max payload, max range and endurance among lifters,
  min cost, feasible layouts and prop sizes, missing fields; a fibre request without a fibre length is probed on the catalogue's longest spool, never an assumed one. `reevaluate`: the stored selection with parts swapped by
  role, evaluated without a search; a swap that breaks a check is a refusal; a swap of a part of another category, into a role
  the build does not hold, or of a part the sourced gate does not pass is refused with the reason, naming the fields without a
  reliable source. A thrust table's uncertainty is graded on its own provenance. `run_meta`: run id = sha256(request,
  policy hash, catalogue hash, engine version; the catalogue hash covers every source's id, publisher class and licence, the
  components and the listings, so a source reclassified changes it); the Monte Carlo seed is the policy's `monte_carlo_seed`, the same for
  every request and candidate, so a field no aircraft figure reads (sorties per day, quantity, technicians) never
  changes the aircraft. A result stored before policy version 12 carries the seed its request gave it, and the
  evidence bundle re-draws its confidence from that seed and says so.

## Outputs (`outputs/`)

| Module | Produces |
|---|---|
| `bom.py` | `bom(build, quantity, SparesPolicy)`: three buckets, per-aircraft and total units, batteries from the sortie schedule (`packs_needed`), props as consumables, unpriced parts listed |
| `firmware.py` | One pack helper for every firmware (`pack_settings`): the bank's capacity (the battery record's capacity times the packs in parallel), the full and empty cell voltages (the record's, else its chemistry's OCV curve at full and empty charge), the low-voltage failsafe at the build's loaded landing cell voltage and the low-capacity warning at its derived reserve, each with its source. ArduPilot parameters (frame, those battery settings, `MOT_THST_HOVER` the hover fraction times the build's thrust derate, failsafe = land, return to launch on a lost radio, a lost ground station or a low battery and the geofence on for a GPS autopilot, EK3 sources for GPS-denied autonomy, `WPNAV_SPEED`, `ANGLE_MAX` the policy's `angle_max_tilt_fraction` of the tilt the derated thrust holds level, `RNGFND1_MAX` from the rangefinder and no minimum the record does not state, `FS_GCS_ENABLE 5` with a companion); PX4 parameters when the controller runs only PX4; Betaflight CLI (voltages, DShot, failsafe, `serialrx_provider` from the receiver's printed output protocol (a comment when none is printed or Betaflight has no such provider), HEXX or QUADX mixer, `resource MOTOR n` from the target's pins); bench steps by class |
| `wiring.py` | wiring rows with gauge from each run's current (`pack_lead_current` for the pack leads) and the connector; the receiver row in its printed output protocol; a closed link's camera to its air unit; the GPS on the port its interface takes on this controller and firmware (UART, with I2C for a compass; CAN with the firmware's driver), with the reason when the port is not proved; `live_build` gives a stored build the full-throttle figures it lacks from its stored selection; `wiring_svg` |
| `placement.py` | `placement()`: every item's size, position, role and component id from the policy fractions, the geometry and the catalogue dimensions, each labelled in words ("Power distribution board", never a role key); the engine's own CG; top and side SVG with dimensions. The drawn outputs follow the pages' copy rules: no arrow, bullet, dash or ellipsis glyph (a wiring row reads "from to to", a long legend "and N more") |
| `visual.py`, `models.py`, `glb.py` | the scene JSON from `placement()`, the self-contained three.js page with two-column callouts and a legend; the manufacturer model store `catalog_data/models/index.json` (glTF, licence per file); GLB export through trimesh |
| `cad.py`, `materials.py` | `planned_parts()`: spool mount, release bracket, camera mount, computer tray, landing-gear extension, frame-spec plates, each dimension with its source; STEP and STL through CadQuery (optional `cad` extra); print settings per material (PETG, ASA, PA-CF) |
| `guide.py` | the nine-section build guide (summary, parts, tools, build order with per-part steps from dimensions, firmware, first flight, cargo, spool and computer specifics with the printed parts, bench checks, software and simulation) as Markdown, HTML and PDF; a parts bucket none of whose lines has a price reads 'unpriced' in the totals line, with its parts named |
| `explain.py` | deterministic English for builds, confidence and refusals; the LLM-off fallback. A cost is stated over priced lines only: an aircraft with no priced part reads unpriced, never $0, and a partly priced one names the parts left out |
| `brand.py` | the logo, one mark for every place it is shown, from the thirteen parts traced from its picture (`assets/logo.json`: the body, two legs, two motor pods and two pairs of blades in slate; four arcs, a spike and a brow in blue; `scripts/trace_logo.py` contours the picture's two colours at sub-pixel accuracy and fits curves that stay within 0.45 px of the contour, cutting each rotor from its pod so the blades can turn). `logo_svg` is the file (animated or still, the mark's own proportions or a square, colours for a light or a dark ground or following the reader's scheme), `logo_inline` the mark set into a page in the page's own two colours, `logo_embedded` the mark inside another drawing. The animation is CSS in the file: no script, and still under `prefers-reduced-motion` |
| `card.py` | `card_svg(entry, theme)`: one self-contained SVG of a design record (the aircraft from above to scale from the record's geometry, a scale bar, the headline figures, the confidence against the confidence asked, who verified it) or of a refused profile (the constraint, what was asked, what is possible, and what a catalogue refusal lacks); the theme's colours, light, dark or following the page; no script, font or image fetched |
| `evidence.py` | the evidence bundle per build, JSON and Markdown (`python -m rotorforge_engine.outputs.evidence --profile P --catalogue DIR --policy FILE [--ecalc DIR] [--reports DIR] [--sitl FILE] --out DIR`), below |

Evidence bundle: every number names its source (URL, path or source id), a policy key or the computation that produced
it. `unexplained` lists a number that names none; `not_reproduced` every comparison with the engine or a stated formula
that does not come out equal, with both values; `absent_as_zero` every entry whose engine number leaves out a figure no
record states (a load's draw beyond the policy overhead, a fibre kit's airborne unit, each also an UNVERIFIED proof of the
build; ENG-146). A bundle with any such entry is never called fully sourced, and the CLI exits 1.

| Part | Content |
|---|---|
| Parts | every spec field with value, unit, source URL, publisher and class, licence, derivation and read date; a field without reliable provenance flagged `unsourced`; an absent field with what the computation uses in its place |
| Mass | each line with the field or policy values behind it and its formula checked; the hardware line's three policy values, the masses its fraction multiplies and the rating current with its candidates |
| Performance | each figure with its formula, the rotor path (table with the density counted once; model with coefficients from the record or calibrated from a named table; fallback with `fallback_fm`'s pieces), and the part fields, policy values and derived margins it read; the full-throttle point (every figure measured on the propeller and the model's own point, the rule that chose the thrust, the floor and the rpm by its source), the ESC's series resistance with its source, the rating current, the pack's full-throttle current, the stand figure and the hover duty |
| Checks and proofs | each margin formula and the figure its value states (`value_from`); each proof with the fields it compares, a radio link with its reach, the limit that sets it and its budget; a closed link's stated range less the fade margin with the formula's own value; a receiver or VTX the build takes from its stack read under the stack (`stack.receiver.sensitivity_dbm`) |
| Policy values | each value the build read with its meaning and origin (override, profile or table); a value read from a third party with its source, licence and cost (`value_source`) |
| Re-evaluation | the stored selection evaluated again with the run's seed; every figure carries `recomputed_equal` |
| Cross-checks | the UIUC sweep, the eCalc calculator check and the propulsion residuals of the build's size class; a saved eCalc result of the same motor, propeller and pack; a simulator report whose layout and frame equal the build's |
| Run | the hashes and the command that reproduces the bundle byte for byte |

## Workshop (`outputs/workshop.py`, `schema/components.py`)

`Category.TOOL` with `Tool(subtype, per, priority, rules, unit, specs)`; subtypes soldering, rework, esd,
hand tools, measurement, power supply, battery safety, thrust stand, crimping, storage, consumable, printer;
`TOOL_REQUIRED_FIELDS` by subtype (soldering `power_w`; power supply `voltage_max_v`, `current_max_a`;
thrust stand `thrust_rating_g`; printer `materials`). `inputs_from_builds` reads each build with its full-throttle
figures (`wiring.live_build`): the highest cell count, the pack-lead gauge (unverified where a build's pack lead is), the
most thrust a motor makes on the stand (`Performance.stand_thrust_g`, at the pack's full charge in the bench's air), the
heaviest all-up mass, screw sizes, connectors, packs to recharge per day and the policy build hours. Rules, one function
each: per technician (station by lead gauge, extractor, ESD, hex drivers from the screws, cutters, multimeter, smoke
stopper); per bench (supply, rework, microscope, scope; benches = ⌈technicians / 2⌉); propulsion test (stand ≥
`workshop_stand_margin` × that thrust, tachometer, scale; a build that carries no stand figure leaves the stand line
unverified and unpriced, naming the build and the reason, as the guide does); charging (class by cells, channels from the
sortie schedule, checker, bags or boxes, extinguisher); crimping for heavy connectors (an unverified pack-lead gauge takes
the heavy station and the crimp tooling, and matches no stripper, crimp tool or lug); consumables from the wiring rows and the geometry
(wire by gauge and length, solder per joint, heat-shrink, connectors, filament); storage; printer or print
service. `workshop()` returns lines with rule, spec, priority and a priced catalogue tool or "unpriced", a
layout, totals and notes; `workshop_cost_estimate` prices the must-have equipment per search candidate for
`budget_scope.workshop`.

## Designs (`designs.py`, `schema/designs.py`, `scripts/designs.py`)

A design is a request and the aircraft the engine built for it (DECISIONS.md section 5). The library is
`catalog_data/designs/`: one record per design under `reference/`, `types/` and `generated/`, `profiles.json` (what the
engine answers to each seeded profile) and `runs/` (a report per generation run).

| Function | Does |
|---|---|
| `requirement_hash(request)` | 16 hex naming a request: the fields that differ from the schema's defaults, as canonical JSON. A field typed at its default and a field left out are one request |
| `confidence_asked(request)` | the confidence a request asks: its `confidence_refuse_below` override, or None |
| `service_outputs(build, req, cat, pol)` | every output the service gives of a build, made as its routes make them: the parts list, firmware, wiring, guide, placement, visual, printed parts, explanation; each `ok` or the error it raised |
| `shortfalls(build, asked, outputs, workshop_lines)` | what keeps a build out of the library, each with its numbers: a confidence under the one asked (or none asked), a failed proof, an unmet requirement check, an output not made, no workshop list, a mass table that does not add up, with the cargo, to the take-off mass |
| `design_record(...)` | the record of a build the library keeps; raises naming every shortfall otherwise. The record copies the engine's figures to four decimals: the request and its hash, the headline aircraft figures, the whole `Performance`, the geometry of the placement, the parts with their component ids, the mass table, the requirement checks, the proofs by state with every interface that is not proven (both sides and the note: what a builder checks by hand), the confidence breakdown, costs, the workshop list's size, the outputs, the selection, and what computed it (engine version, policy version and hash, catalogue hash, seed, run id); a description given with it is kept as given |
| `stated_aircraft(record)` | what a record states about its aircraft, the part a description may quote: the whole record but what computed and verified it, its description, its cost and workshop totals, and each part's price, store and link (a listing moves without the aircraft changing) |
| `with_description(record, earlier)` | `record` with `earlier`'s description when both state the same aircraft (`stated_aircraft`), and whether a description was dropped: one written about another aircraft is never carried to a recomputation |
| `verification_of(build, pol, by, kind, on)` | the verification of a verifier who ran the engine and checked its result: the confidence is the engine's own, the method says what was checked and on which catalogue and policy |
| `profile_verification(...)` | a seeded profile's row: the build with its confidence and its record's id, or the refusal with its constraint, what was asked, what is possible and the reason |
| `DesignLibrary` | `load` (every file validated; a file that is not the record it is named for raises), `save`, `remove`, `save_profiles`, `of_origin`, `known_requests` (the requests the library has an answer to, the refused profiles included) |

`Verification`: who, what kind (model, contractor, owner), the day, the confidence that verifier stands behind, the method,
figures measured on the built aircraft and a note. A record keeps every verification in order and `verified()` is the
latest; a later verifier adds an entry and rewrites none.

A reference or type record carries a `description` (DECISIONS.md section 5): a person's account of what the drone is, what
it is for and how its build answers its request, in paragraphs separated by a blank line. It quotes only figures the
record states and no price, so it holds exactly while `stated_aircraft` does.

`python scripts/designs.py` is the library's tool. Every heavy step builds in worker processes that serve one build each
and are replaced, and starts a further build only while `--min-free-gb` of memory is available.

| Command | Does |
|---|---|
| `verify --verified-by NAME --kind KIND` | builds every profile of `catalog_data/profiles/` on `catalog_data/sourced` with the saved policy and writes `profiles.json` and one record per profile that builds; a profile that no longer builds keeps no record; a record whose aircraft is the one the library holds keeps its description (`with_description`), and the run names every description it drops, of an aircraft that changed or of a profile that no longer builds; a crash or a build short of the library's checks stops the run with nothing written |
| `check` | builds the same profiles and prints where today's answers differ from the library (a row's outcome, hashes, confidence, aircraft or refusal numbers; a record's run id, parts or headline figures); writes nothing and exits 1 on a difference |
| `generate --count N --seed S --verified-by NAME --kind KIND` | draws N crossings of the library, has a model write a request for each (docs/SERVICE.md), builds every request, keeps the builds as records under `generated/` and writes the run's report after every build; `--resume RUN` goes on with an interrupted run as the run it was (its seed, count, day, rounds and batches), builds only the draws it has no outcome for, and reads each round as it read it the first time (the library without the designs the run kept in that round and after it) |
| `pictures` | the cards under `docs/assets/designs/` and the README's pictures, from the records |
| `status` | what the library holds |

A run report (`runs/<day>-seed<S>.json`) states the seed, the rounds' and the batches' size, the model that proposed, who
verified, the catalogue and policy hashes, the token usage, and every proposal with its draw (parents, scale, twist), its request and its outcome: `build`
with the design's id and figures, `refusal` with the constraint, what was asked, what is possible, the reason and the
nearest build, `invalid`, `known` or `missing` with the reason, `short` or `crash`. Its summary counts the outcomes, the
refusals by constraint and the draws by scale, and gives the span of the aircraft kept: take-off mass, propeller size,
cells, layouts and how many different propulsion sets.
