<script setup lang="ts">
// Result page header (WEB-006): the build named in its title (layout, propeller, cells, mass, the control system), the tiles,
// a status row (confidence, compatibility proofs, firmware), the first warning, and the engine's other notes behind a
// disclosure, each written as a sentence. A stored refusal renders its banner instead. The margins used sit in their own
// section at the end of the page (MarginsSection).
import { ChevronDown, CircleCheck, CircleX, Cpu, Info, TriangleAlert } from "lucide-vue-next";
import { computed } from "vue";

import RefusalBanner from "../components/RefusalBanner.vue";
import ResultTiles from "../components/ResultTiles.vue";
import { controlSystemLabel, firmwareLabel, noteSentence, sentence } from "../lib/labels";
import { useRun } from "../lib/run";
import { isBuild, isRefusal } from "../lib/types";
import { massPrimary, num } from "../lib/units";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);

const build = computed(() => (isBuild(run.result) ? run.result : null));
const refusal = computed(() => (isRefusal(run.result) ? run.result : null));
const firstWarning = computed(() => build.value?.warnings[0] ?? null);
const notes = computed(() => build.value?.warnings.slice(1) ?? []);
const proofsOk = computed(() => build.value?.proofs.filter((p) => p.state === "ok").length ?? 0);
const proofsTotal = computed(() => build.value?.proofs.length ?? 0);
const proofsFailing = computed(() => build.value?.proofs.filter((p) => p.state === "fail").length ?? 0);

const title = computed(() => {
  const b = build.value;
  if (!b) return "";
  return `${sentence(b.layout)} on ${num(b.performance.prop_in, 1)} in propellers, ${b.performance.cells}S`;
});
const subtitle = computed(() => {
  const b = build.value;
  if (!b) return "";
  const cs = typeof b.requirement?.control_system === "string" ? controlSystemLabel(b.requirement.control_system) : null;
  const cargo = b.performance.cargo_g > 0 ? ` with ${massPrimary(b.performance.cargo_g)} of cargo` : "";
  return `${massPrimary(b.performance.auw_g)} all-up${cargo}` + (cs ? `. ${cs}.` : ".");
});
</script>

<template>
  <div data-testid="result-header">
    <p v-if="run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run.status === 'error'" class="rf-alert-danger" role="alert">{{ run.error }}</p>

    <template v-else-if="build">
      <div class="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <p class="rf-kicker">Build result</p>
          <h1 class="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl" data-testid="result-title">{{ title }}</h1>
          <p class="mt-1 text-sm text-muted">{{ subtitle }}</p>
        </div>
        <div class="flex flex-wrap items-center gap-2 text-sm" data-testid="flag-line">
          <span v-if="build.confidence.refused" class="rf-badge-danger"><CircleX class="h-3.5 w-3.5" aria-hidden="true" />Confidence below the refuse threshold</span>
          <span v-else-if="build.confidence.flagged" class="rf-badge-warn"><TriangleAlert class="h-3.5 w-3.5" aria-hidden="true" />Confidence flagged</span>
          <span v-else class="rf-badge-ok"><CircleCheck class="h-3.5 w-3.5" aria-hidden="true" />Confidence clear</span>
          <span :class="proofsFailing ? 'rf-badge-danger' : proofsOk === proofsTotal ? 'rf-badge-ok' : 'rf-badge-warn'">
            {{ proofsOk }} of {{ proofsTotal }} interfaces proved
          </span>
          <span v-if="build.firmware" class="rf-badge-neutral"><Cpu class="h-3.5 w-3.5" aria-hidden="true" />{{ firmwareLabel(build.firmware) }} firmware</span>
        </div>
      </div>

      <ResultTiles class="mt-6" :build="build" />

      <p v-if="firstWarning" class="rf-alert-warn mt-4 flex items-start gap-2.5" data-testid="first-warning">
        <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden="true" />
        <span>{{ noteSentence(firstWarning) }}</span>
      </p>

      <details v-if="notes.length" class="rf-details mt-3" data-testid="engine-notes">
        <summary>
          <span class="inline-flex items-center gap-2"><Info class="h-4 w-4 text-faint" aria-hidden="true" />Engine notes on this build <span class="rf-badge-neutral">{{ notes.length }}</span></span>
          <ChevronDown class="rf-chevron" aria-hidden="true" />
        </summary>
        <ul class="divide-y divide-edge text-sm">
          <li v-for="w in notes" :key="w" class="px-4 py-2.5 leading-relaxed text-text">{{ noteSentence(w) }}</li>
        </ul>
      </details>

      <p v-if="build.run" class="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-xs text-faint" data-testid="run-meta">
        <span>Run <span class="font-mono text-muted">{{ build.run.run_id }}</span></span>
        <span>Engine <span class="font-mono text-muted">{{ build.run.engine_version }}</span></span>
        <span>Policy <span class="font-mono text-muted">{{ build.run.policy_hash }}</span></span>
        <span>Catalogue <span class="font-mono text-muted">{{ build.run.catalogue_hash }}</span></span>
        <span>Seed <span class="font-mono text-muted">{{ build.run.seed }}</span></span>
      </p>
    </template>

    <template v-else-if="refusal">
      <p class="rf-kicker">Build result</p>
      <h1 class="mt-1 mb-5 text-2xl font-semibold tracking-tight sm:text-3xl" data-testid="result-title">No build meets this request</h1>
      <RefusalBanner :refusal="refusal" :can-rerun="false" />
      <p v-if="refusal.run" class="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-xs text-faint" data-testid="run-meta">
        <span>Run <span class="font-mono text-muted">{{ refusal.run.run_id }}</span></span>
        <span>Engine <span class="font-mono text-muted">{{ refusal.run.engine_version }}</span></span>
        <span>Policy <span class="font-mono text-muted">{{ refusal.run.policy_hash }}</span></span>
        <span>Catalogue <span class="font-mono text-muted">{{ refusal.run.catalogue_hash }}</span></span>
      </p>
    </template>
  </div>
</template>
