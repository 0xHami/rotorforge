<script setup lang="ts">
// A refusal carries numbers (CLAUDE.md rule 6): the constraint, what was asked, what is possible, the nearest
// build and what to relax. `passes_under_profile` offers a one-click re-run when the caller knows the fields.
import { CircleX, RefreshCw } from "lucide-vue-next";

import type { Refusal } from "../lib/types";
import { mass, usd, distance, pct, num, ratio } from "../lib/units";

defineProps<{ refusal: Refusal; canRerun?: boolean }>();
const emit = defineEmits<{ rerun: [profile: string] }>();
</script>

<template>
  <div role="alert" data-testid="refusal-banner" class="rf-alert-danger p-4 sm:p-5">
    <h3 class="flex flex-wrap items-center gap-2 text-base font-semibold">
      <CircleX class="h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span>Refused on <span class="font-mono" data-testid="refusal-constraint">{{ refusal.constraint }}</span></span>
    </h3>
    <dl class="mt-3 grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-[max-content_1fr]">
      <dt class="font-medium text-muted">Asked</dt>
      <dd data-testid="refusal-asked">{{ refusal.asked }}</dd>
      <dt class="font-medium text-muted">Possible</dt>
      <dd class="font-semibold" data-testid="refusal-possible">{{ refusal.possible }}</dd>
      <dt class="font-medium text-muted">Reason</dt>
      <dd>{{ refusal.reason }}</dd>
      <template v-if="refusal.what_to_relax.length">
        <dt class="font-medium text-muted">What to relax</dt>
        <dd>
          <ul class="list-inside list-disc" data-testid="refusal-relax">
            <li v-for="r in refusal.what_to_relax" :key="r">{{ r }}</li>
          </ul>
        </dd>
      </template>
      <template v-if="refusal.missing_fields.length">
        <dt class="font-medium text-muted">Missing fields</dt>
        <dd class="font-mono break-words">{{ refusal.missing_fields.join(", ") }}</dd>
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
