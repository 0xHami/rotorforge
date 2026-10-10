<script setup lang="ts">
// Compatibility proofs, field against field (WEB-006): OK / FAIL / WARN / UNVERIFIED with the margin. A missing
// figure is UNVERIFIED, never a silent pass (CLAUDE.md rule 5). The status word stays as the engine states it;
// an icon sits beside it so the state reads without colour.
import { CircleCheck, CircleHelp, CircleX, TriangleAlert } from "lucide-vue-next";
import { computed, type Component } from "vue";

import { sentence } from "../lib/labels";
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

interface StateStyle {
  badge: string;
  icon: Component;
  word: string;
}

const STATES: Record<Proof["state"], StateStyle> = {
  ok: { badge: "rf-badge-ok", icon: CircleCheck, word: "OK" },
  fail: { badge: "rf-badge-danger", icon: CircleX, word: "FAIL" },
  warn: { badge: "rf-badge-warn", icon: TriangleAlert, word: "WARN" },
  unverified: { badge: "rf-badge-neutral", icon: CircleHelp, word: "UNVERIFIED" },
};

/** The badge for a proof state; an unknown state from a newer engine is shown neutral with its own word. */
function styleOf(state: string): StateStyle {
  return STATES[state as Proof["state"]] ?? { badge: "rf-badge-neutral", icon: CircleHelp, word: state.toUpperCase() };
}
</script>

<template>
  <div data-testid="proofs">
    <p v-if="run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run.status === 'error'" class="rf-alert-danger" role="alert">{{ run.error }}</p>
    <p v-else-if="!build" class="text-sm text-muted">This run is a refusal, so no interfaces were proved.</p>
    <template v-else>
      <div class="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <span class="rf-badge-ok"><CircleCheck class="h-4 w-4" aria-hidden="true" />{{ counts.ok }} OK</span>
        <span class="rf-badge-danger"><CircleX class="h-4 w-4" aria-hidden="true" />{{ counts.fail }} FAIL</span>
        <span class="rf-badge-warn"><TriangleAlert class="h-4 w-4" aria-hidden="true" />{{ counts.warn }} WARN</span>
        <span class="rf-badge-neutral"><CircleHelp class="h-4 w-4" aria-hidden="true" />{{ counts.unverified }} UNVERIFIED</span>
      </div>
      <div class="rf-scroll">
        <table class="rf-table" data-testid="proofs-table">
          <thead>
            <tr>
              <th scope="col">Interface</th>
              <th scope="col">Status</th>
              <th scope="col">Requirement</th>
              <th scope="col">Chosen</th>
              <th scope="col">Result</th>
              <th scope="col">Margin</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(p, i) in build.proofs" :key="i">
              <th scope="row" class="text-left font-medium text-text">{{ sentence(p.interface) }}</th>
              <td>
                <span :class="styleOf(p.state).badge"><component :is="styleOf(p.state).icon" class="h-4 w-4" aria-hidden="true" />{{ styleOf(p.state).word }}</span>
              </td>
              <td>
                <div class="max-w-xs whitespace-normal">{{ sentence(p.requirement) }}</div>
              </td>
              <td>
                <div class="max-w-xs whitespace-normal">{{ sentence(p.chosen) }}</div>
              </td>
              <td>
                <div class="max-w-xs whitespace-normal">{{ sentence(p.result) }}</div>
              </td>
              <td class="text-xs text-muted">{{ p.margin ? sentence(p.margin) : "n/a" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="rf-help">Each interface is proved field against field. A missing figure reads UNVERIFIED; it is never a silent pass.</p>
    </template>
  </div>
</template>
