<script setup lang="ts">
// A refusal carries numbers (CLAUDE.md rule 6): the constraint, what was asked, what is possible, the nearest
// build and what to relax. `passes_under_profile` offers a one-click re-run when the caller knows the fields.
import type { Refusal } from "../lib/types";
import { mass, usd, distance, pct, num, ratio } from "../lib/units";

defineProps<{ refusal: Refusal; canRerun?: boolean }>();
const emit = defineEmits<{ rerun: [profile: string] }>();
</script>

<template>
  <div role="alert" data-testid="refusal-banner" class="rounded-lg border border-rose-300 bg-rose-50 p-4 text-sm text-rose-950">
    <h3 class="text-base font-semibold">
      Refused on <span class="font-mono" data-testid="refusal-constraint">{{ refusal.constraint }}</span>
    </h3>
    <dl class="mt-2 grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-[max-content_1fr]">
      <dt class="font-medium">Asked</dt>
      <dd data-testid="refusal-asked">{{ refusal.asked }}</dd>
      <dt class="font-medium">Possible</dt>
      <dd data-testid="refusal-possible">{{ refusal.possible }}</dd>
      <dt class="font-medium">Reason</dt>
      <dd>{{ refusal.reason }}</dd>
      <template v-if="refusal.what_to_relax.length">
        <dt class="font-medium">What to relax</dt>
        <dd>
          <ul class="list-inside list-disc" data-testid="refusal-relax">
            <li v-for="r in refusal.what_to_relax" :key="r">{{ r }}</li>
          </ul>
        </dd>
      </template>
      <template v-if="refusal.missing_fields.length">
        <dt class="font-medium">Missing fields</dt>
        <dd class="font-mono">{{ refusal.missing_fields.join(", ") }}</dd>
      </template>
    </dl>
    <div v-if="refusal.nearest_feasible" class="mt-3 rounded-md border border-rose-200 bg-white/70 p-2" data-testid="refusal-nearest">
      <div class="font-medium">Nearest build</div>
      <div>
        {{ refusal.nearest_feasible.layout }}, {{ num(refusal.nearest_feasible.prop_in, 1) }} in, {{ refusal.nearest_feasible.cells }}S —
        {{ refusal.nearest_feasible.motor }} with {{ refusal.nearest_feasible.battery }}
      </div>
      <div class="text-xs text-rose-900/80">
        AUW {{ mass(refusal.nearest_feasible.auw_g) }} · hover {{ num(refusal.nearest_feasible.hover_min, 1) }} min · range
        {{ distance(refusal.nearest_feasible.range_km) }} · TWR {{ ratio(refusal.nearest_feasible.twr_derated) }} · aircraft
        {{ usd(refusal.nearest_feasible.cost_aircraft_usd) }} · confidence {{ pct(refusal.nearest_feasible.confidence) }}
      </div>
    </div>
    <div v-if="refusal.passes_under_profile" class="mt-3 flex flex-wrap items-center gap-2" data-testid="refusal-passes-under">
      <span>
        The nearest build passes under the <b>{{ refusal.passes_under_profile }}</b> margin profile. The engine never lowers margins on its own; you
        choose.
      </span>
      <button v-if="canRerun" type="button" class="rf-btn" @click="emit('rerun', refusal.passes_under_profile!)">
        Re-run under {{ refusal.passes_under_profile }}
      </button>
      <a v-else class="rf-btn" href="/build?mode=profiles">Change the margins on the build page</a>
    </div>
  </div>
</template>
