// Shapes of what the API returns (rotorforge_engine/schema/results.py and the routes). Only the fields the
// pages read are typed; everything else passes through untouched.

export interface RunMeta {
  run_id: string;
  engine_version: string;
  policy_hash: string;
  catalogue_hash: string;
  seed: number;
}

export interface Part {
  role: string;
  component_id: string;
  name: string;
  quantity: number;
  unit_price_usd: number | null;
  line_usd: number | null;
  store: string | null;
  url: string | null;
  reliability: number | null;
  bucket: "aircraft" | "ground_kit" | "fleet" | string;
  why: string | null;
  price_retrieved_at: string | null;
  price_stale: boolean;
}

export interface MassItem {
  item: string;
  mass_g: number;
  provenance: string;
}

export interface Performance {
  auw_g: number;
  empty_g: number;
  cargo_g: number;
  rotors: number;
  prop_in: number;
  cells: number;
  pack_v_nom: number;
  hover_thrust_per_rotor_g: number;
  hover_throttle_fraction: number;
  hover_current_a: number;
  hover_power_w: number;
  motor_max_current_a: number | null;
  hover_min: number;
  cruise_speed_kmh: number;
  cruise_speed_origin: string | null;
  cruise_power_w: number;
  cruise_min: number;
  range_km: number;
  twr_derated: number;
  twr_published: number;
  climb_rate_ms: number;
  climb_rate_display: string | null;
  climb_rate_clamped: boolean;
  landing_cell_v: number;
  max_payload_g: number;
  ceiling_m: number | null;
  ceiling_display: string | null;
  ceiling_clamped: boolean;
  cruise_authority: number | null;
  mission_minutes: number | null;
  design_life_flights: number | null;
  wheelbase_mm: number;
  tip_clearance_mm: number;
  overall_diameter_mm: number | null;
  footprint_folded_mm: number[] | null;
  tip_mach: number | null;
  cg_offset_mm_full: number | null;
  cg_offset_mm_empty: number | null;
  packs_over_life: number | null;
  pack_cycle_life: number | null;
  pack_wh: number;
  efficiency_g_per_w: number;
  notes: string[];
}

export interface Proof {
  interface: string;
  requirement: string;
  chosen: string;
  state: "ok" | "fail" | "warn" | "unverified";
  result: string;
  margin: string | null;
}

export interface ConfidenceBreakdown {
  score: number;
  samples: number;
  pass_fraction_by_check: Record<string, number>;
  dominant_inputs: string[];
  inputs_uncertainty: Record<string, number>;
  flagged: boolean;
  refused: boolean;
  sigma_margin_by_check: Record<string, number>;
  thrust_power_correlation: number;
}

export type DerivedMargins = Record<string, number | string | boolean>;

export interface MarginsUsed {
  profile: string;
  values: Record<string, number | string>;
  defaults: Record<string, number | string>;
  overrides: Record<string, number | string>;
  derived: DerivedMargins;
}

export interface Selection {
  layout: string;
  rotors: number;
  packs_parallel: number;
  esc_units: number;
  roles: Record<string, string>;
  avionics?: Record<string, string>;
  ground_kit?: Record<string, string>;
  fleet?: Record<string, string>;
  frame_spec?: Record<string, unknown>;
}

export interface BuildSummary {
  layout: string;
  prop_in: number;
  cells: number;
  rotors: number;
  motor: string;
  battery: string;
  auw_g: number;
  hover_min: number;
  range_km: number;
  twr_derated: number;
  cost_aircraft_usd: number;
  confidence: number;
  reliability: number;
  score_terms: Record<string, number>;
  why_not_chosen: string | null;
  selection: Selection | null;
}

export interface RequirementCheck {
  check: string;
  ok: boolean;
  asked: string;
  got: string;
  margin: number | null;
}

export interface Build {
  ok: true;
  layout: string;
  parts: Part[];
  mass_table: MassItem[];
  performance: Performance;
  proofs: Proof[];
  requirement_checks: RequirementCheck[];
  cost_aircraft_usd: number;
  cost_ground_kit_usd: number;
  cost_fleet_usd: number;
  confidence: ConfidenceBreakdown;
  warnings: string[];
  alternatives: BuildSummary[];
  firmware: string | null;
  margins: MarginsUsed | null;
  run: RunMeta | null;
  requirement: Record<string, unknown> | null;
  selection: Selection | null;
  score_terms: Record<string, number>;
}

export interface Refusal {
  ok: false;
  constraint: string;
  asked: string;
  possible: string;
  reason: string;
  nearest_feasible: BuildSummary | null;
  what_to_relax: string[];
  missing_fields: string[];
  margins: MarginsUsed | null;
  passes_under_profile: string | null;
  run: RunMeta | null;
}

export type RunResult = Build | Refusal;

export interface Feasibility {
  max_payload_g: number | null;
  max_range_km: number | null;
  max_endurance_min: number | null;
  min_cost_usd: number | null;
  feasible_layouts: string[];
  feasible_prop_sizes_in: number[];
  missing_fields: string[];
  notes: string[];
  run: RunMeta | null;
}

export interface Profile {
  id?: number;
  name: string;
  requirement: Record<string, unknown>;
  owner: string | null;
}

export interface AdjustableValue {
  key: string;
  default: number | string;
  min: number | null;
  max: number | null;
  choices: string[] | null;
  meaning: string | null;
}

export interface MarginsInfo {
  profiles: Record<string, Record<string, number | string>>;
  profile_meanings: Record<string, string>;
  user_adjustable: AdjustableValue[];
  hard_floor_twr: number;
}

export interface BomLine {
  bucket: string;
  role: string;
  component_id: string;
  name: string;
  per_aircraft: number;
  spares_per_aircraft: number;
  total_units: number;
  unit_price_usd: number | null;
  line_usd: number | null;
  store: string | null;
  url: string | null;
  note: string;
}

export interface BomTotals {
  aircraft: { usd: number; unpriced: string[] };
  ground_kit: { usd: number; unpriced: string[] };
  fleet: { usd: number; unpriced: string[] };
  quantity: number;
  packs_per_aircraft: number;
  packs_over_life: number | null;
}

export interface SceneObject {
  id: string;
  shape: "box" | "cylinder" | "disc";
  size: [number, number, number];
  pos: [number, number, number];
  rot_z?: number;
  color: string;
  opacity?: number;
  label: string | null;
}

export interface Scene {
  units: string;
  footprint_mm: number;
  wheelbase_mm: number;
  rotors: number;
  objects: SceneObject[];
  title: string;
}

export interface PolicyDescribe {
  name: string;
  value: unknown;
  meaning: string | null;
}

export interface PolicyPayload {
  version: number;
  hash: string;
  changelog: Array<{ version: number; date: string; who: string; change: string }>;
  values: Record<string, unknown>;
  describe: PolicyDescribe[];
}

export function isBuild(r: RunResult | null | undefined): r is Build {
  return !!r && r.ok === true;
}

export function isRefusal(r: RunResult | null | undefined): r is Refusal {
  return !!r && r.ok === false;
}
