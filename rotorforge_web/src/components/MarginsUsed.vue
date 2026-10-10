<script setup lang="ts">
// The margins a result was computed with, next to the policy defaults (Build.margins / Refusal.margins), so the
// user sees exactly what was changed; plus the derived floors (docs/08 "Margins", WEB-017, WEB-018).
import { computed } from "vue";

import type { MarginsUsed } from "../lib/types";
import DerivedFloors from "./DerivedFloors.vue";

const props = defineProps<{ margins: MarginsUsed; firstWarning?: string | null }>();

const keys = computed(() => Array.from(new Set([...Object.keys(props.margins.values), ...Object.keys(props.margins.defaults)])).sort());
const differing = computed(() => keys.value.filter((k) => props.margins.values[k] !== props.margins.defaults[k]));
const overrideKeys = computed(() => Object.keys(props.margins.overrides ?? {}));
const nonDefault = computed(() => props.margins.profile !== "conservative" || overrideKeys.value.length > 0 || differing.value.length > 0);
</script>

<template>
  <section class="rf-card" data-testid="margins-used" aria-labelledby="margins-used-title">
    <div class="flex flex-wrap items-center gap-2">
      <h3 id="margins-used-title" class="text-sm font-semibold text-slate-800">Margins used</h3>
      <span class="rf-badge" :class="nonDefault ? 'bg-amber-100 text-amber-900' : 'bg-slate-100 text-slate-700'" data-testid="margins-profile">
        {{ margins.profile }}<template v-if="overrideKeys.length"> · {{ overrideKeys.length }} override{{ overrideKeys.length === 1 ? "" : "s" }}</template>
        <template v-if="!nonDefault"> · policy defaults</template>
      </span>
    </div>
    <p v-if="nonDefault && firstWarning" class="mt-1 text-xs text-amber-900">{{ firstWarning }}</p>
    <div class="mt-2 rf-scroll">
      <table class="rf-table">
        <thead>
          <tr>
            <th scope="col">Value</th>
            <th scope="col">Used</th>
            <th scope="col">Default</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="k in keys" :key="k" :class="differing.includes(k) ? 'bg-amber-50 font-semibold' : ''">
            <th scope="row" class="text-left font-mono text-xs font-normal">{{ k }}</th>
            <td class="font-mono" :data-testid="`margin-used-${k}`">{{ margins.values[k] }}</td>
            <td class="font-mono text-slate-500">{{ margins.defaults[k] }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <h4 class="mt-3 text-sm font-semibold text-slate-800">Derived from the design lifetime and mission profile</h4>
    <DerivedFloors class="mt-1" :derived="margins.derived" />
  </section>
</template>
