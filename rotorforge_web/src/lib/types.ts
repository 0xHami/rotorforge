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
  /** every store listing was out of stock when read: the line is unpriced and `last_price_usd` is the last price (ENG-159) */
  out_of_stock?: boolean;
  last_price_usd?: number | null;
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
  packs_series?: number;
  pack_v_nom: number;
  hover_thrust_per_rotor_g: number;
  hover_throttle_fraction: number;
  hover_current_a: number;
  hover_power_w: number;
  motor_max_current_a: number | null;
  motor_max_current_source: string | null;
  pack_full_throttle_current_a: number | null;
  hover_duty: number | null;
  stand_thrust_g: number | null;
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
  packs_series?: number;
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
  cost_aircraft_usd: number | null;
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
  /** neither met nor failed: a figure the catalogue does not hold (a part in the budget's scope without a price) */
  unverified?: boolean;
}

export interface Build {
  ok: true;
  layout: string;
  parts: Part[];
  mass_table: MassItem[];
  performance: Performance;
  proofs: Proof[];
  requirement_checks: RequirementCheck[];
  /** the sum of the bucket's priced lines; null when the bucket's parts have no price at all (ENG-159) */
  cost_aircraft_usd: number | null;
  cost_ground_kit_usd: number | null;
  cost_fleet_usd: number | null;
  unpriced_parts?: string[];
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

/** What the engine answers to a seeded profile and who checked it (GET /api/profiles, from the design library). */
export interface ProfileVerification {
  name: string;
  origin: "reference" | "type" | "generated" | string;
  outcome: "build" | "refusal" | string;
  /** 0 to 1; null for a refusal */
  confidence: number | null;
  confidence_asked: number;
  design: string | null;
  /** the build in one line: layout, propeller, cells, take-off mass */
  aircraft: string | null;
  constraint: string | null;
  asked: string | null;
  possible: string | null;
  reason: string | null;
  verified_by: string;
  verified_kind: string;
  verified_on: string;
  /** the description of the design the answer names; null for a refusal or a design without one */
  description: string | null;
  /** false when the catalogue or the policy has changed since the check */
  current: boolean;
}

export interface Profile {
  id?: number;
  name: string;
  requirement: Record<string, unknown>;
  owner: string | null;
  verification?: ProfileVerification | null;
}

/** A design of the library in a list (GET /api/designs). */
export interface DesignSummary {
  id: string;
  name: string;
  origin: "reference" | "type" | "generated" | string;
  purpose: string | null;
  /** what the drone is and what it is for, in paragraphs separated by a blank line; null when the design has none */
  description: string | null;
  /** layout, propeller, cells, take-off mass */
  line: string;
  aircraft: { layout: string; rotors: number; prop_in: number; cells: number; packs_series: number; auw_g: number; hover_min: number; range_km: number; twr_derated: number; tethered: boolean };
  confidence: number;
  confidence_asked: number;
  verified: { by: string; kind: string; on: string };
  verifications: number;
  proposed_by: string | null;
  parents: string[] | null;
  current: boolean;
}

export interface DesignList {
  designs: DesignSummary[];
  counts: Record<string, number>;
}

/** A design record (GET /api/designs/{id}); only what the pages read is typed. */
export interface DesignRecord {
  id: string;
  name: string;
  origin: string;
  purpose: string | null;
  description: string | null;
  requirement: Record<string, unknown>;
  aircraft: Record<string, unknown>;
  confidence: { score: number };
  confidence_asked: number;
  verifications: Array<{ by: string; kind: string; on: string; confidence: number; method: string }>;
  current: boolean;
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
  aircraft: { usd: number | null; unpriced: string[] };
  ground_kit: { usd: number | null; unpriced: string[] };
  fleet: { usd: number | null; unpriced: string[] };
  quantity: number;
  packs_per_aircraft: number;
  packs_over_life: number | null;
}

export interface SceneModel {
  url: string;
  format: string;
  licence: string;
  source_url?: string | null;
  retrieved_at?: string | null;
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
  role?: string | null;
  component_id?: string | null;
  /** A manufacturer's glTF for this component (OUT-016); the primitive is drawn until it loads. */
  model?: SceneModel | null;
}

export interface Scene {
  units: string;
  axes?: string;
  footprint_mm: number;
  wheelbase_mm: number;
  rotors: number;
  objects: SceneObject[];
  title: string;
  cg?: { takeoff_mm: number; end_mm: number; envelope_mm: number; inside: boolean };
  models_available?: string[];
  notes?: string[];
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

// --- Mode 3 (LLM-010): POST /api/chat and GET /api/chat/{session_id} -------------------------------------------
export interface ChatMessage {
  role: "user" | "assistant";
  text: string;
}

export interface ChatUsage {
  input_tokens: number;
  output_tokens: number;
  calls: number;
  /** Dollars at the configured prices, or null when no price is configured (then `cost_note` says so). */
  cost_usd: number | null;
  cost_note: string | null;
}

export interface ChatState {
  session_id: string;
  /** The model name, or "rule-based-fake" for the stand-in; null when no provider is configured. */
  provider: string | null;
  reply: string | null;
  fields: Record<string, unknown>;
  missing_fields: string[];
  feasibility: Feasibility | null;
  /** A Build or a Refusal when this turn ran the engine (also stored as a run), else null. */
  result: RunResult | null;
  tool_calls: string[];
  warnings: string[];
  usage: ChatUsage;
  transcript: ChatMessage[];
  turns: number;
}

// --- Workshop (WSH-013): GET /api/builds and POST /api/workshop ------------------------------------------------
export interface StoredRun {
  run_id: string;
  created_at: string | null;
  ok: boolean;
  layout: string | null;
  constraint: string | null;
  owner: string | null;
}

export interface WorkshopLine {
  name: string;
  subtype: string;
  /** technician | bench | shop | aircraft */
  per: string;
  quantity: number;
  unit: string;
  /** per_technician | per_bench | propulsion_test | charging | crimping | consumables | storage | printer */
  rule: string;
  priority: "must" | "nice" | string;
  spec: string;
  component_id: string | null;
  unit_price_usd: number | null;
  line_usd: number | null;
  store: string | null;
  url: string | null;
  note: string;
}

export interface WorkshopLayout {
  benches: number;
  technicians: number;
  charging_area: string;
  storage_m2: number;
  propulsion_test: string;
}

export interface WorkshopTotals {
  usd: number;
  usd_must: number;
  unpriced: string[];
  lines: number;
}

export interface WorkshopResult {
  lines: WorkshopLine[];
  layout: WorkshopLayout;
  totals: WorkshopTotals;
  inputs: Record<string, unknown>;
  notes: string[];
  run_ids: string[];
}

export function isBuild(r: RunResult | null | undefined): r is Build {
  return !!r && r.ok === true;
}

export function isRefusal(r: RunResult | null | undefined): r is Refusal {
  return !!r && r.ok === false;
}
