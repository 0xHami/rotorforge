<script setup lang="ts">
// Compatibility proofs, field against field (WEB-006): OK, fail, warning or unverified, with the margin under the result. The
// interfaces that need attention come first (fail, warning, unverified), then the ones that pass. A missing figure is
// unverified, never a silent pass (CLAUDE.md rule 5); an icon sits beside each state so it reads without colour.
import { CircleCheck, CircleHelp, CircleX, TriangleAlert } from "lucide-vue-next";
import { computed, type Component } from "vue";

import { engineText, noteSentence, proofStateLabel } from "../lib/labels";
import { useRun } from "../lib/run";
import { isBuild, type Proof } from "../lib/types";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);
const build = computed(() => (isBuild(run.result) ? run.result : null));

const ORDER: Record<string, number> = { fail: 0, warn: 1, unverified: 2, ok: 3 };
const proofs = computed(() => [...(build.value?.proofs ?? [])].sort((a, b) => (ORDER[a.state] ?? 4) - (ORDER[b.state] ?? 4)));

const counts = computed(() => {
  const c: Record<string, number> = { ok: 0, fail: 0, warn: 0, unverified: 0 };
  for (const p of build.value?.proofs ?? []) c[p.state] = (c[p.state] ?? 0) + 1;
  return c;
});

interface StateStyle {
  badge: string;
  icon: Component;
}

const STATES: Record<Proof["state"], StateStyle> = {
  ok: { badge: "rf-badge-ok", icon: CircleCheck },
  fail: { badge: "rf-badge-danger", icon: CircleX },
  warn: { badge: "rf-badge-warn", icon: TriangleAlert },
  unverified: { badge: "rf-badge-neutral", icon: CircleHelp },
};

/** The badge for a proof state; an unknown state from a newer engine is shown neutral. */
function styleOf(state: string): StateStyle {
  return STATES[state as Proof["state"]] ?? { badge: "rf-badge-neutral", icon: CircleHelp };
}
</script>

<template>
  <div data-testid="proofs">
    <p v-if="run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run.status === 'error'" class="rf-alert-danger" role="alert">{{ run.error }}</p>
    <p v-else-if="!build" class="text-sm text-muted">This run is a refusal, so no interfaces were proved.</p>
    <template v-else>
      <div class="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <span class="rf-badge-ok"><CircleCheck class="h-3.5 w-3.5" aria-hidden="true" />{{ counts.ok }} OK</span>
        <span :class="counts.fail ? 'rf-badge-danger' : 'rf-badge-neutral'"><CircleX class="h-3.5 w-3.5" aria-hidden="true" />{{ counts.fail }} failing</span>
        <span :class="counts.warn ? 'rf-badge-warn' : 'rf-badge-neutral'"><TriangleAlert class="h-3.5 w-3.5" aria-hidden="true" />{{ counts.warn }} with a warning</span>
        <span class="rf-badge-neutral"><CircleHelp class="h-3.5 w-3.5" aria-hidden="true" />{{ counts.unverified }} unverified</span>
      </div>
      <div class="rf-scroll">
        <table class="rf-table rf-table-wrap" data-testid="proofs-table">
          <thead>
            <tr>
              <th scope="col" class="w-56">Interface</th>
              <th scope="col" class="w-32">Status</th>
              <th scope="col">Requirement</th>
              <th scope="col">Chosen</th>
              <th scope="col">Result</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(p, i) in proofs" :key="i">
              <th scope="row">{{ engineText(p.interface) }}</th>
              <td>
                <span :class="styleOf(p.state).badge"><component :is="styleOf(p.state).icon" class="h-3.5 w-3.5" aria-hidden="true" />{{ proofStateLabel(p.state) }}</span>
              </td>
              <td>{{ engineText(p.requirement) }}</td>
              <td>{{ engineText(p.chosen) }}</td>
              <td>
                <span class="text-text">{{ engineText(p.result) }}</span>
                <p v-if="p.margin" class="mt-0.5 text-xs leading-relaxed text-muted">{{ noteSentence(p.margin) }}</p>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="rf-help">Each interface is proved field against field. A missing figure reads as unverified; it is never a silent pass.</p>
    </template>
  </div>
</template>
