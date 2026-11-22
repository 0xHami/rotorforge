<script setup lang="ts">
// The margins a result was computed with, next to the policy defaults (Build.margins / Refusal.margins), each by its label, so
// the user sees exactly what was changed; plus the derived floors (docs/SERVICE.md "Margins", WEB-017, WEB-018).
import { TriangleAlert } from "lucide-vue-next";
import { computed } from "vue";

import { marginLabel, noteSentence } from "../lib/labels";
import type { MarginsUsed } from "../lib/types";
import DerivedFloors from "./DerivedFloors.vue";

const props = defineProps<{ margins: MarginsUsed; firstWarning?: string | null }>();

const keys = computed(() =>
  Array.from(new Set([...Object.keys(props.margins.values), ...Object.keys(props.margins.defaults)])).sort((a, b) => marginLabel(a).localeCompare(marginLabel(b))),
);
const differing = computed(() => keys.value.filter((k) => props.margins.values[k] !== props.margins.defaults[k]));
const overrideKeys = computed(() => Object.keys(props.margins.overrides ?? {}));
const nonDefault = computed(() => props.margins.profile !== "conservative" || overrideKeys.value.length > 0 || differing.value.length > 0);
const profileLabel = computed(() => props.margins.profile.charAt(0).toUpperCase() + props.margins.profile.slice(1));
</script>

<template>
  <section class="rf-card" data-testid="margins-used" aria-labelledby="margins-used-title">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 id="margins-used-title" class="text-base font-semibold">Margins used</h3>
      <span :class="nonDefault ? 'rf-badge-warn' : 'rf-badge-neutral'" data-testid="margins-profile">
        {{ profileLabel }} profile<template v-if="overrideKeys.length">, {{ overrideKeys.length }} override{{ overrideKeys.length === 1 ? "" : "s" }}</template>
        <template v-if="!nonDefault">, policy defaults</template>
      </span>
    </div>
    <p v-if="nonDefault && firstWarning" class="mt-2 flex items-start gap-2 text-sm text-warn">
      <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{{ noteSentence(firstWarning) }}</span>
    </p>
    <p v-if="differing.length" class="mt-2 text-sm text-muted">{{ differing.length }} margin{{ differing.length === 1 ? " differs" : "s differ" }} from the policy default, highlighted below.</p>
    <div class="rf-scroll mt-4">
      <table class="rf-table rf-table-wrap">
        <thead>
          <tr>
            <th scope="col">Margin</th>
            <th scope="col" class="text-right">Used</th>
            <th scope="col" class="text-right">Policy default</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="k in keys" :key="k" :class="differing.includes(k) ? 'bg-warn-soft' : ''">
            <th scope="row" :title="k">{{ marginLabel(k) }}</th>
            <td class="text-right tabular-nums" :class="differing.includes(k) ? 'font-semibold text-ink' : ''" :data-testid="`margin-used-${k}`">{{ margins.values[k] }}</td>
            <td class="text-right tabular-nums text-muted">{{ margins.defaults[k] }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <h4 class="mt-6 text-base font-semibold">Derived from the design life and mission</h4>
    <p class="rf-help">Floors the engine worked out for this mission, each with where it came from.</p>
    <DerivedFloors class="mt-3" :derived="margins.derived" />
  </section>
</template>
