// Shared build-page logic for Mode 1 and Mode 2: run a build, map a refusal onto the fields it names, pull the
// engine's reason for a rejected margin override so the Margins panel can show it inline.
import { api } from "./api";
import { cleanFields } from "./schema";
import type { Feasibility, Refusal, RunResult } from "./types";

/** POST /api/build with only the fields the user set. */
export function runBuild(fields: Record<string, unknown>): Promise<RunResult> {
  return api.post<RunResult>("/api/build", cleanFields(fields));
}

/** Where the result page lives; null for an inputs refusal that computed nothing (no run id). */
export function resultUrl(r: RunResult): string | null {
  return r.run?.run_id ? `/build/${encodeURIComponent(r.run.run_id)}` : null;
}

const CONSTRAINT_FIELDS: Record<string, string[]> = {
  payload: ["payload_kg"],
  range: ["range_km"],
  endurance: ["endurance_min"],
  payload_and_range: ["payload_kg", "range_km"],
  budget: ["budget_usd"],
  twr: ["wind", "payload_kg"],
  thrust_to_weight: ["thrust_to_weight"],
  fibre: ["fibre_length_km"],
  dimension: ["max_dimension_mm"],
  prop: ["prop_size_in"],
  cells: ["cells"],
};

/** Fields the engine cannot satisfy, each with the possible value, for highlighting in the form. */
export function invalidFromRefusal(r: Refusal | null): Record<string, string> {
  if (!r) return {};
  const out: Record<string, string> = {};
  const names = CONSTRAINT_FIELDS[r.constraint] ?? [];
  for (const n of names) out[n] = `possible: ${r.possible}`;
  for (const n of r.what_to_relax) {
    const key = n.split(" ")[0];
    if (key && key.includes("_") && !(key in out) && key !== "margin_overrides") out[key] = `relax this: ${r.possible}`;
  }
  return out;
}

/** The engine's own words for a rejected margin override: an `inputs` refusal, or the feasibility note. */
export function marginsErrorFrom(result: RunResult | null, feasibility: Feasibility | null): string | null {
  if (result && result.ok === false && (result.constraint === "inputs" || result.what_to_relax.includes("margin_overrides"))) return result.reason;
  const note = feasibility?.notes.find((n) => n.toLowerCase().startsWith("margin overrides rejected"));
  return note ?? null;
}

/** Keep a profile's requirement as the editable fields: drop nulls so untouched fields stay "unset". */
export function fieldsFromRequirement(req: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(req)) {
    if (v === null || v === undefined) continue;
    if (k === "margin_overrides" && typeof v === "object" && Object.keys(v as object).length === 0) continue;
    if (k === "margin_profile" && v === "conservative") continue;
    out[k] = v;
  }
  return out;
}
