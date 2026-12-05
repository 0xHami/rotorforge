<script setup lang="ts">
// A refusal carries numbers (CLAUDE.md rule 6): the constraint, what was asked, what is possible, the nearest
// build and what to relax. `passes_under_profile` offers a one-click re-run when the caller knows the fields.
import { CircleX, RefreshCw } from "lucide-vue-next";

import { fieldWords, marginLabel } from "../lib/labels";
import type { Refusal } from "../lib/types";
import { mass, usd, distance, pct, num, ratio } from "../lib/units";

defineProps<{ refusal: Refusal; canRerun?: boolean }>();
const emit = defineEmits<{ rerun: [profile: string] }>();

// the words the banner names a constraint and a request field by, never their identifiers (docs/SERVICE.md: professional wording)
const CONSTRAINTS: Record<string, string> = {
  catalogue: "no complete combination in the catalogue", payload: "payload", range: "range", payload_and_range: "payload and range",
  endurance: "endurance", thrust_to_weight: "thrust-to-weight", link_range: "link range", budget: "budget", sub_250g: "the 250 g limit",
  max_dimension: "the size limit", cruise_authority: "cruise authority", climb: "climb", motor_thermal: "motor temperature",
  pack_power: "pack power", pack_fraction: "the pack's share of the mass", confidence: "confidence", motor_out: "motor-out tolerance",
  throttle_headroom: "throttle headroom at hover",
};
const FIELDS: Record<string, string> = {
  prop_size_in: "Propeller size", payload_kg: "Payload", range_km: "Range", endurance_min: "Endurance", fibre_length_km: "Fibre length",
  budget_usd: "Budget", layout: "Layout", control_system: "Control system", wind: "Wind", margin_profile: "Margin profile",
  cruise_speed_kmh: "Cruise speed", altitude_m: "Altitude", temperature_c: "Temperature", max_dimension_mm: "Largest dimension",
  sub_250g: "Under 250 g", rotors: "Rotors", thrust_to_weight: "Thrust-to-weight", equipment_kg: "Mission equipment",
  tether_m: "Tether length", tether_power_w: "Tether power", needs_gps: "GPS", video_system: "Video system", gust_ms: "Gust",
  cells: "Cells",
};

function constraintLabel(c: string): string {
  if (c.startsWith("compatibility: ")) return `compatibility, ${c.slice("compatibility: ".length)}`;
  return CONSTRAINTS[c] ?? c.replace(/_/g, " ");
}

// one line of a refusal as a sentence: a leading request field named by its label, the first letter in capitals
function sentence(s: string): string {
  // a margin the line names ('tether_reserve_min (margin override)') by the margin's label, a request field by its own, and any
  // identifier left in the line in words: the banner never prints one
  const lead = s
    .replace(/^([a-z][a-z0-9_]*)(?= \(margin override\))/, (m) => marginLabel(m))
    .replace(/^([a-z][a-z0-9_]*)(?=[\s:(]|$)/, (m) => FIELDS[m] ?? m);
  const named = fieldWords(lead);
  return named.charAt(0).toUpperCase() + named.slice(1);
}
</script>

<template>
  <div role="alert" data-testid="refusal-banner" class="rf-alert-danger p-4 sm:p-5">
    <h3 class="flex flex-wrap items-center gap-2 text-base font-semibold">
      <CircleX class="h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span>Refused: <span data-testid="refusal-constraint">{{ constraintLabel(refusal.constraint) }}</span></span>
    </h3>
    <dl class="mt-3 grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-[max-content_1fr]">
      <dt class="font-medium text-muted">Asked</dt>
      <dd data-testid="refusal-asked">{{ sentence(refusal.asked) }}</dd>
      <dt class="font-medium text-muted">Possible</dt>
      <dd class="font-semibold" data-testid="refusal-possible">{{ sentence(refusal.possible) }}</dd>
      <dt class="font-medium text-muted">Reason</dt>
      <dd>{{ sentence(refusal.reason) }}</dd>
      <template v-if="refusal.what_to_relax.length">
        <dt class="font-medium text-muted">What to relax</dt>
        <dd>
          <ul class="space-y-0.5" data-testid="refusal-relax">
            <li v-for="r in refusal.what_to_relax" :key="r">{{ sentence(r) }}</li>
          </ul>
        </dd>
      </template>
      <template v-if="refusal.missing_fields.length">
        <dt class="font-medium text-muted">Missing fields</dt>
        <dd class="break-words">{{ refusal.missing_fields.map((f) => FIELDS[f] ?? f.replace(/_/g, " ")).join(", ") }}</dd>
      </template>
    </dl>
    <div v-if="refusal.nearest_feasible" class="mt-4 rounded-lg border border-edge bg-surface p-3" data-testid="refusal-nearest">
      <p class="rf-tile-label">Nearest build</p>
      <p class="mt-1 font-medium">
        {{ refusal.nearest_feasible.layout }}, {{ num(refusal.nearest_feasible.prop_in, 1) }} in, {{ refusal.nearest_feasible.cells }}S:
        {{ refusal.nearest_feasible.motor }} with {{ refusal.nearest_feasible.battery }}
      </p>
      <dl class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        <div><dt class="inline">AUW </dt><dd class="inline font-mono text-text">{{ mass(refusal.nearest_feasible.auw_g) }}</dd></div>
        <div><dt class="inline">Hover </dt><dd class="inline font-mono text-text">{{ num(refusal.nearest_feasible.hover_min, 1) }} min</dd></div>
        <div><dt class="inline">Range </dt><dd class="inline font-mono text-text">{{ distance(refusal.nearest_feasible.range_km) }}</dd></div>
        <div><dt class="inline">TWR </dt><dd class="inline font-mono text-text">{{ ratio(refusal.nearest_feasible.twr_derated) }}</dd></div>
        <div><dt class="inline">Aircraft </dt><dd class="inline font-mono text-text">{{ usd(refusal.nearest_feasible.cost_aircraft_usd) }}</dd></div>
        <div><dt class="inline">Confidence </dt><dd class="inline font-mono text-text">{{ pct(refusal.nearest_feasible.confidence) }}</dd></div>
      </dl>
    </div>
    <div v-if="refusal.passes_under_profile" class="mt-4 flex flex-wrap items-center gap-3" data-testid="refusal-passes-under">
      <span>
        The nearest build passes under the <strong class="font-semibold">{{ refusal.passes_under_profile }}</strong> margin profile. The engine never lowers
        margins on its own; you choose.
      </span>
      <button v-if="canRerun" type="button" class="rf-btn" @click="emit('rerun', refusal.passes_under_profile!)">
        <RefreshCw class="h-4 w-4" aria-hidden="true" />Re-run under {{ refusal.passes_under_profile }}
      </button>
      <a v-else class="rf-btn no-underline" href="/build?mode=profiles">Change the margins on the build page</a>
    </div>
  </div>
</template>
