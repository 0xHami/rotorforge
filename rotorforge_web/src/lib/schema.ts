// The RequirementSet JSON schema from /openapi.json, flattened into field specs the RequirementForm renders
// (WEB-002). Labels come from the field names, help text from the Pydantic descriptions, enums from the
// referenced schemas, ranges from minimum/maximum, units from the name suffix (payload_kg -> kg).
import { api } from "./api";

export type FieldKind = "enum" | "number" | "integer" | "boolean" | "object" | "dict" | "string";

export interface FieldSpec {
  name: string;
  label: string;
  description: string;
  kind: FieldKind;
  nullable: boolean;
  default: unknown;
  min?: number;
  max?: number;
  exclusiveMin?: number;
  exclusiveMax?: number;
  choices?: string[];
  unit?: string; // metric unit shown after the label
  /** nested object properties (cargo_dims, budget_scope) */
  properties?: FieldSpec[];
  required?: boolean;
}

interface JsonSchema {
  type?: string | string[];
  anyOf?: JsonSchema[];
  allOf?: JsonSchema[];
  $ref?: string;
  enum?: unknown[];
  default?: unknown;
  description?: string;
  title?: string;
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  exclusiveMaximum?: number;
  properties?: Record<string, JsonSchema>;
  required?: string[];
  additionalProperties?: unknown;
}

interface OpenApi {
  components?: { schemas?: Record<string, JsonSchema> };
  $defs?: Record<string, JsonSchema>;
}

const UNIT_BY_SUFFIX: Record<string, string> = {
  kg: "kg",
  g: "g",
  km: "km",
  kmh: "km/h",
  min: "min",
  in: "in",
  mm: "mm",
  m: "m",
  c: "°C",
  pct: "%",
  usd: "USD",
  ms: "m/s",
};

const ACRONYMS: Record<string, string> = { gps: "GPS", ip: "IP", cg: "CG", esc: "ESC", twr: "TWR", usd: "USD", fpv: "FPV", ai: "AI" };

const LABEL_OVERRIDES: Record<string, string> = {
  prop_size_in: "Prop size (in)",
  cells: "Cells (S)",
  sub_250g: "Sub 250 g",
  one_way: "One way",
  cruise_speed_kmh: "Cruise speed (km/h)",
  design_life_flights: "Design life",
  hover_share: "Hover share",
  gust_ms: "Gust (m/s)",
  cargo_dims: "Cargo dimensions (mm)",
  budget_scope: "Budget scope",
  margin_profile: "Margin profile",
  margin_overrides: "Margin overrides",
  max_dimension_mm: "Max dimension (mm)",
  thrust_to_weight: "Thrust-to-weight",
};

export function unitOf(name: string): string | undefined {
  const parts = name.split("_");
  const suffix = parts[parts.length - 1];
  if (parts.length < 2) return undefined;
  if (name === "sub_250g") return undefined;
  return UNIT_BY_SUFFIX[suffix];
}

export function humanLabel(name: string): string {
  if (LABEL_OVERRIDES[name]) return LABEL_OVERRIDES[name];
  const unit = unitOf(name);
  let parts = name.split("_");
  if (unit) parts = parts.slice(0, -1);
  const words = parts.map((p, i) => {
    if (ACRONYMS[p]) return ACRONYMS[p];
    return i === 0 ? p.charAt(0).toUpperCase() + p.slice(1) : p;
  });
  const base = words.join(" ");
  return unit ? `${base} (${unit})` : base;
}

function refName(ref: string): string {
  return ref.split("/").pop() ?? ref;
}

function resolve(s: JsonSchema, spec: OpenApi): JsonSchema {
  if (s.$ref) {
    const name = refName(s.$ref);
    const target = spec.components?.schemas?.[name] ?? spec.$defs?.[name];
    if (target) return { ...resolve(target, spec), description: s.description ?? target.description, default: s.default ?? target.default };
  }
  return s;
}

function toSpec(name: string, raw: JsonSchema, spec: OpenApi, required: boolean): FieldSpec {
  let s = resolve(raw, spec);
  let nullable = false;
  if (s.anyOf) {
    const nonNull = s.anyOf.filter((x) => x.type !== "null");
    nullable = nonNull.length !== s.anyOf.length;
    const first = nonNull[0] ? resolve(nonNull[0], spec) : {};
    s = { ...first, description: s.description ?? first.description, default: s.default ?? first.default, title: s.title ?? first.title };
  }
  const base: FieldSpec = {
    name,
    label: humanLabel(name),
    description: s.description ?? "",
    kind: "string",
    nullable,
    default: s.default,
    unit: unitOf(name),
    required,
  };
  if (s.enum) {
    return { ...base, kind: "enum", choices: s.enum.map(String) };
  }
  const t = Array.isArray(s.type) ? s.type.find((x) => x !== "null") : s.type;
  if (t === "number" || t === "integer") {
    return { ...base, kind: t, min: s.minimum, max: s.maximum, exclusiveMin: s.exclusiveMinimum, exclusiveMax: s.exclusiveMaximum };
  }
  if (t === "boolean") return { ...base, kind: "boolean" };
  if (t === "object") {
    if (s.properties) {
      const req = s.required ?? [];
      const props = Object.entries(s.properties).map(([k, v]) => toSpec(k, v, spec, req.includes(k)));
      return { ...base, kind: "object", properties: props };
    }
    return { ...base, kind: "dict" };
  }
  return base;
}

export interface RequirementSchema {
  fields: FieldSpec[];
  byName: Record<string, FieldSpec>;
}

let cached: Promise<RequirementSchema> | null = null;

/** The RequirementSet fields, fetched once per page from /openapi.json. */
export function loadRequirementSchema(): Promise<RequirementSchema> {
  if (!cached) {
    cached = api.get<OpenApi>("/openapi.json").then((spec) => {
      const rs = spec.components?.schemas?.RequirementSet;
      if (!rs || !rs.properties) throw new Error("RequirementSet is missing from /openapi.json");
      const required = rs.required ?? [];
      const fields = Object.entries(rs.properties).map(([k, v]) => toSpec(k, v, spec, required.includes(k)));
      const byName: Record<string, FieldSpec> = {};
      for (const f of fields) byName[f.name] = f;
      return { fields, byName };
    });
  }
  return cached;
}

/** Field names the LifetimePanel and MarginsPanel render; the generic form skips them. */
export const LIFETIME_FIELDS = ["design_life_flights", "pack_reused", "hover_share", "precision_landing", "gust_ms"];
export const MARGIN_FIELDS = ["margin_profile", "margin_overrides"];

/** Field groups for the form, in display order; anything not listed lands in "Other". */
export const FIELD_GROUPS: Array<{ title: string; fields: string[] }> = [
  { title: "What it is", fields: ["control_system", "mission_class", "layout"] },
  {
    title: "What it must do",
    fields: [
      "payload_kg",
      "cargo_dims",
      "equipment_kg",
      "equipment_w",
      "tether_m",
      "tether_g_per_m",
      "tether_power_w",
      "range_km",
      "endurance_min",
      "one_way",
      "return_empty",
      "cruise_speed_kmh",
      "wind",
      "thrust_to_weight",
      "motor_out_tolerance",
      "reserve_pct",
      "fibre_length_km",
      "sub_250g",
      "video_system",
      "needs_gps",
      "dev_video",
      "ip_rated",
    ],
  },
  { title: "Environment", fields: ["altitude_m", "temperature_c"] },
  { title: "Pins", fields: ["prop_size_in", "cells", "max_dimension_mm"] },
  { title: "Money and quantity", fields: ["objective", "budget_usd", "budget_scope", "quantity", "sorties_per_day", "technicians"] },
];

/** Drop undefined / null / empty-string values so only fields the user set reach the engine (reserve_pct is "set" only when sent). */
export function cleanFields(fields: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(fields)) {
    if (v === undefined || v === null || v === "") continue;
    if (typeof v === "number" && Number.isNaN(v)) continue;
    if (typeof v === "object" && !Array.isArray(v)) {
      const inner = cleanFields(v as Record<string, unknown>);
      if (Object.keys(inner).length === 0) continue;
      out[k] = inner;
      continue;
    }
    out[k] = v;
  }
  return out;
}
