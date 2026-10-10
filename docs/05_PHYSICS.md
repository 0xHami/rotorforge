# 05 — Physics

Everything the engine computes, with the equation, the inputs, the fallback and its
uncertainty. SI inside; grams/mm/inches at the boundary. Air density ρ, gravity g = 9.80665.

## 5.1 Atmosphere
- Pressure: ISA troposphere `p = p0 (1 − L h / T0)^(g/(R L))`, p0 = 101325 Pa, T0 = 288.15 K, L = 0.0065 K/m, R = 287.05.
- Density: `ρ = p / (R · T_actual)` with the user's temperature at the operating altitude.
- Ceiling: altitude where `TWR_derated(ρ) = policy.ceiling_twr` (thrust ∝ ρ at the same RPM), found by bisection.

## 5.2 Propeller (static)
- `T = ct0 · ρ · n² · D⁴`, `P_shaft = cp0 · ρ · n³ · D⁵`, `Q = P / (2π n)`; n in rev/s, D in m.
- Ideal (momentum theory): `v_h = sqrt(T / (2 ρ A))`, `P_ideal = T · v_h`, A = π D²/4.
- Figure of merit `FM = P_ideal / P_shaft`. With coefficients: `FM = ct0^1.5 · sqrt(2/π) / cp0`.
- **Calibration** from a published/measured table: `ct0 = median(T / (ρ n² D⁴))` over points with RPM; `cp0` from shaft power, where shaft power = `(I − Io) · (RPM / KV)` when the motor's Rm/Io/KV are known, else `P_elec · η_fallback` (flagged).
- **Fallback** when no coefficients: `P_shaft = P_ideal / FM(D)` with FM by diameter from the policy (0.42 at 3 in … 0.72 at 30 in); RPM for the duty check from `typical_ct0(blades, pitch/D)`. Uncertainty = `policy.fallback_uncertainty` (20 %).

## 5.3 Motor (DC equivalent)
- `Kt = 60 / (2π KV)` N·m/A; back-EMF `E = RPM / KV`; `V_m = E + I · Rm`; `τ = Kt (I − Io)`; `P_shaft = (I − Io) · E`.
- Operating point for a required shaft power at RPM: `I = τ / Kt + Io`, `P_elec = V_m · I`, `P_pack = P_elec / η_ESC` (0.97), `duty = V_m / V_pack`.
- Full-throttle RPM: solve `V_pack = E(RPM) + I(RPM) · Rm` with I from the prop torque curve (bisection).
- Fallback when Rm/Io unknown: `P_elec = P_shaft / η_fallback` (0.78 at hover), `V_m ≈ E / 0.9`.

## 5.4 Rotor unit (motor + prop + voltage): three paths, in order
1. **Table**: a thrust table for this prop (±0.15 in, same blade count) within ±6 % of the pack voltage → interpolate pack power at the required thrust; density correction: thrust at the same RPM scales with ρ, so the same thrust costs `sqrt(ρ0/ρ)` more power. Uncertainty from the table's provenance.
2. **Model**: ct0/cp0 + DC motor model (10 %).
3. **Fallback**: momentum theory + FM(D) + η_fallback (20 %).
Max thrust = the **minimum** of: table maximum (density-scaled), published maximum (density- and voltage-scaled, `(V/V_pub)²` when below the test voltage), model prediction. The plausibility validator flags when they disagree.

## 5.5 Battery
- `V_nom = cells · v_nom_per_cell` (chemistry default: LiPo 3.7, LiHV 3.8, Li-ion 3.6, semi-solid 3.7, LiFe 3.2).
- OCV(SoC) piecewise-linear per chemistry (policy table); `R_pack = cells · IR_cell` (datasheet or policy default scaled by 1000 mAh / capacity).
- Loaded current for a power demand: `I = (OCV − sqrt(OCV² − 4 R P)) / (2 R)`; no real root ⇒ the pack cannot deliver (candidate fails `pack_power`).
- Usable energy = capacity × (1 − reserve); the landing cell voltage is reported under the hover load at the reserve SoC.

## 5.6 Mass
- Empty = frame (catalogue or spec estimate) + N·motor (+ N·ESC or stack) + N·prop + FC + pack(s) + avionics + spool canister + airborne unit + compute + hardware.
- Hardware (policy): `20 g + 5 % × (frame + motors + ESCs) + 0.8 g × I_max_pack`.
- Frame spec mass (policy): `120 g × (W / 0.224 m)^1.6` (×1.35 for hexa). Frame MTOW estimate when unrated: `1200 g × (W / 0.224)^1.6`.
- Takeoff = empty + cargo + fibre mass (`length × g/m`); fibre pays out with distance.
- Drag area: `CdA = 0.012 m² × (W / 0.224)^1.6` + cargo `1.05 × face area` (dims or a 500 kg/m³ cube).

## 5.7 Hover and forward flight
- Hover thrust per rotor `T = m g / N`; pack power = `N · P_pack(T) + P_avionics + P_compute`.
- Forward flight at airspeed v: drag `D = ½ ρ v² CdA`, `T_total = sqrt(W² + D²)`, tilt `α = atan(D/W)`.
- Glauert induced velocity: `v_i = v_h² / sqrt((v cos α)² + (v sin α + v_i)²)` (fixed point).
- Rotor ideal power in forward flight = `T (v_i + v sin α)`; pack power = static pack power at that thrust × `(v_i + v sin α) / v_h(T)` (captures the induced-power drop and the drag work), + continuous loads.
- Headwind: airspeed = cruise + wind × (1.0 one-way, 0.5 round trip); ground speed = cruise.
- Endurance/range: discharge in 100 SoC steps; mass updated for fibre payout; `range = distance` (one-way) or `distance / 2` (round trip, i.e. radius).

## 5.8 Margins and checks (policy values)
- `TWR_derated = N · T_max(ρ, V_twr) · derate / W` at nominal (or full) pack voltage; floors 1.9 / 2.1 / 2.5 by wind.
- Climb: solve `P_hover · (Vc/2 + sqrt((Vc/2)² + v_h²)) / v_h = P_pack(T_derated_max)` for Vc; must exceed 3 m/s.
- Hover current fraction ≤ 0.60 of the motor's continuous rating; hover duty ≤ 0.80.
- ESC continuous ≥ 1.25 × motor max current at this prop/voltage. Pack continuous ≥ 1.25 × hover current; pack burst ≥ current at the mission's TWR thrust; full-throttle above burst → WARN.
- Connector: continuous ≥ 1.5 × hover; momentary ≤ 3 × rating.
- Tip clearance ≥ max(10 % D, 15 mm); spacing `s = W sin(π/N)`.
- Pack ≤ 70 % of all-up mass; frame rating ≥ all-up mass.
- Max payload at the TWR floor: `N · T_max · derate / TWR_min − empty − fibre`.

## 5.8b Margin profiles (how much authority the aircraft keeps in reserve)

The values in 5.8 are the **conservative** profile — the defaults. Two more profiles ship in the policy and the user may pick one per build or override individual values (inside the allowed ranges in `Policy.override_limits`):

| Value | conservative (default) | standard | minimal |
|---|---|---|---|
| thrust_derate | 0.70 | 0.80 | 0.90 |
| min_twr calm / moderate / strong | 1.9 / 2.1 / 2.5 | 1.7 / 1.9 / 2.2 | 1.4 / 1.5 / 1.8 |
| hover_current_fraction_max | 0.60 | 0.70 | 0.85 |
| max_duty_hover | 0.80 | 0.85 | 0.92 |
| esc_headroom | 0.25 | 0.15 | 0.05 |
| battery_c_margin | 1.25 | 1.15 | 1.05 |
| connector_cont_margin | 1.5 | 1.3 | 1.1 |
| bec_headroom | 0.30 | 0.20 | 0.10 |
| max_pack_mass_fraction | 0.70 | 0.75 | 0.80 |
| min_climb_rate_ms | 3.0 | 2.0 | 1.0 |
| tip_clearance_fraction | 0.10 | 0.08 | 0.05 |
| confidence flag / refuse below | 0.60 / 0.40 | 0.50 / 0.30 | 0.40 / 0.20 |

What never moves with a profile: the physics (density, motor and propeller models, pack sag, drag), the catalogue data, and the hard floor that a thrust-to-weight floor below 1.15 is refused. `minimal` is meant for expendable one-way missions, bench and test platforms and cost-driven designs; the aircraft flies with little authority to spare, and every output says so. Reserve at landing is a separate user field (`reserve_pct`).

## 5.8c Margins derived from design lifetime and mission profile

Each margin insures a future: the gusty-hover floor insures controllability at the end of the flight, the thermal cap insures a motor over hundreds of flights, the reserve insures the pack over hundreds of cycles, ESC headroom insures against cumulative heat. The engine keeps only the insurance the aircraft can use:

| Input | Effect |
|---|---|
| `design_life_flights = 1` | thermal limit = per-flight curve only (`thermal_fraction_by_minutes`: 1.0 at 3 min → 0.9 at 10 → 0.8 at 20 → 0.7 at 40 → 0.6 at 90, interpolated on the mission minutes); ESC headroom = `esc_headroom_single_flight` (0.05); pack not reused → reserve = `single_flight_reserve_pct` (3 %) unless the user set one |
| reusable (default) | thermal limit = min(per-flight, `hover_current_fraction_max`); profile ESC headroom; user reserve (10 %) |
| `hover_share` < `hover_share_threshold` (0.10) and `precision_landing = False` | hover floor = `min_twr_transit` (1.3) instead of the wind floor |
| every mission | **cruise authority** = N · T_max · derate / sqrt(W² + D²) at airspeed = cruise + gust (gust = wind × `gust_factor` 1.5, or `gust_ms`), must be ≥ `min_cruise_authority` (1.3) |

Mission minutes = endurance if given, else range ÷ cruise speed (× 2 for a round trip) ÷ (1 − hover share), else 15. All of these are user-adjustable policy values inside their limits; the physics (density, motor, propeller, pack, drag) does not move.

## 5.9 Confidence
Monte Carlo (2,000 samples): thrust, power, capacity sampled with provenance σ; policy masses with 20 %; CdA 30 %; avionics 10 %. Re-derive TWR, times, range, climb, hover fraction; score = fraction passing all checks; flag < 0.60, refuse < 0.40; dominant inputs by standardised separation.

## 5.10 Validation checks (catalog/validate.py)
Motor: KV range, mass range, cells order, power vs V·I, Rm units, table monotonic/non-positive, thrust/mass 3–80, **momentum-theory ceiling** (electrical FM > 0.80 ⇒ "optimistic published figure"), RPM ≤ KV·V, table prop vs stated range.
Propeller: pitch ratio 0.15–1.2, ct0 0.04–0.40, cp0 0.01–0.30, implied FM 0.25–0.85, mass range.
Battery: cells, energy density band per chemistry, marketing C ratings, burst ≥ continuous.
Frame: arms, non-overlap floor, mass band. Cross-source: numeric disagreement > 8 % ⇒ conflict.

## Checklist (physics-specific; code items are in 03_ENGINE.md)
- [x] PHY-001 All equations above implemented and unit-tested (ENG-020…028)
- [x] PHY-008 Cruise-authority check and lifetime-derived floors implemented (ENG-127…131) — tests in test_lifetime.py
- [x] PHY-007 Margin profiles leave the physics unchanged (same hover time under the same profile; profile only moves the floors) — test: test_margins.py::test_conservative_is_the_default_and_physics_is_unchanged
- [ ] PHY-002 Validate the fallback FM table and η_fallback against ≥ 10 real published tables (T-Motor, Hobbywing, KDE, miniquadtestbench) and record the residuals in `docs/15` — test: median residual < 15 %
- [ ] PHY-003 Validate the drag-area scaling against ≥ 3 published cruise-power or range figures — test: within 25 %
- [ ] PHY-004 Compare 5-inch and 7-inch results with eCalc (by hand, under membership) and record the deltas — doc only
- [ ] PHY-005 Temperature effect on battery IR (policy `ir_temp_coeff`) — test: cold pack sags more
- [ ] PHY-006 Hexa motor-out case: thrust margin with one rotor failed (remaining 5 at derated max vs W × 1.2) as a check when `motor_out_tolerance` — test: present and sensible
