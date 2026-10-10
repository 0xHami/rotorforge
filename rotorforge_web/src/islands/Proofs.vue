<script setup lang="ts">
// Compatibility proofs, field against field (WEB-006): OK / FAIL / WARN / UNVERIFIED with the margin. A missing
// figure is UNVERIFIED, never a silent pass (CLAUDE.md rule 5).
import { computed } from "vue";

import { useRun } from "../lib/run";
import { isBuild, type Proof } from "../lib/types";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);
const build = computed(() => (isBuild(run.result) ? run.result : null));

const counts = computed(() => {
  const c: Record<string, number> = { ok: 0, fail: 0, warn: 0, unverified: 0 };
  for (const p of build.value?.proofs ?? []) c[p.state] = (c[p.state] ?? 0) + 1;
  return c;
});

const STATE_CLASS: Record<Proof["state"], string> = {
  ok: "bg-emerald-100 text-emerald-900",
  fail: "bg-rose-100 text-rose-900",
  warn: "bg-amber-100 text-amber-900",
  unverified: "bg-slate-200 text-slate-800",
};
</script>

<template>
  <div data-testid="proofs">
    <p v-if="run.status === 'loading'" class="text-sm text-slate-500">Loading proofs…</p>
    <p v-else-if="run.status === 'error'" class="text-sm text-rose-800" role="alert">{{ run.error }}</p>
    <p v-else-if="!build" class="text-sm text-slate-500">This run is a refusal: no interfaces were proved.</p>
    <template v-else>
      <p class="mb-2 flex flex-wrap gap-2 text-sm">
        <span class="rf-badge bg-emerald-100 text-emerald-900">{{ counts.ok }} OK</span>
        <span class="rf-badge bg-rose-100 text-rose-900">{{ counts.fail }} FAIL</span>
        <span class="rf-badge bg-amber-100 text-amber-900">{{ counts.warn }} WARN</span>
        <span class="rf-badge bg-slate-200 text-slate-800">{{ counts.unverified }} UNVERIFIED</span>
      </p>
      <div class="rf-scroll">
        <table class="rf-table" data-testid="proofs-table">
          <thead>
            <tr>
              <th scope="col">Interface</th>
              <th scope="col">Requirement</th>
              <th scope="col">Chosen</th>
              <th scope="col">State</th>
              <th scope="col">Result</th>
              <th scope="col">Margin</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(p, i) in build.proofs" :key="i">
              <th scope="row" class="text-left font-medium">{{ p.interface }}</th>
              <td>{{ p.requirement }}</td>
              <td>{{ p.chosen }}</td>
              <td><span class="rf-badge" :class="STATE_CLASS[p.state]">{{ p.state.toUpperCase() }}</span></td>
              <td>{{ p.result }}</td>
              <td class="text-xs text-slate-600">{{ p.margin ?? "" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>
