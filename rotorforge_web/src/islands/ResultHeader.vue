<script setup lang="ts">
// Result page header (WEB-006): the tiles, the flag line (confidence state, proofs passed, firmware), the first
// warning, the run metadata and the margins used next to the policy defaults. A stored refusal renders its
// banner instead. Engine warnings are shown verbatim: they are the engine's words, not the page's.
import { CircleCheck, CircleX, TriangleAlert } from "lucide-vue-next";
import { computed } from "vue";

import MarginsUsed from "../components/MarginsUsed.vue";
import RefusalBanner from "../components/RefusalBanner.vue";
import ResultTiles from "../components/ResultTiles.vue";
import { useRun } from "../lib/run";
import { isBuild, isRefusal } from "../lib/types";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);

const build = computed(() => (isBuild(run.result) ? run.result : null));
const refusal = computed(() => (isRefusal(run.result) ? run.result : null));
const firstWarning = computed(() => build.value?.warnings[0] ?? null);
const proofsOk = computed(() => build.value?.proofs.filter((p) => p.state === "ok").length ?? 0);
const proofsTotal = computed(() => build.value?.proofs.length ?? 0);
</script>

<template>
  <div data-testid="result-header">
    <p v-if="run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run.status === 'error'" class="rf-alert-danger" role="alert">{{ run.error }}</p>

    <template v-else-if="build">
      <ResultTiles :build="build" />
      <div class="mt-4 flex flex-wrap items-center gap-2 text-sm" data-testid="flag-line">
        <span v-if="build.confidence.refused" class="rf-badge-danger"><CircleX class="h-4 w-4" aria-hidden="true" />Confidence below the refuse threshold</span>
        <span v-else-if="build.confidence.flagged" class="rf-badge-warn"><TriangleAlert class="h-4 w-4" aria-hidden="true" />Confidence flagged</span>
        <span v-else class="rf-badge-ok"><CircleCheck class="h-4 w-4" aria-hidden="true" />Confidence clear</span>
        <span :class="proofsOk === proofsTotal ? 'rf-badge-ok' : 'rf-badge-warn'">Proofs: {{ proofsOk }} of {{ proofsTotal }} OK</span>
        <span v-if="build.firmware" class="rf-badge-neutral">Firmware {{ build.firmware }}</span>
      </div>
      <p v-if="firstWarning" class="rf-alert-warn mt-3 flex items-start gap-2" data-testid="first-warning">
        <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden="true" />
        <span>{{ firstWarning }}</span>
      </p>
      <ul v-if="build.warnings.length > 1" class="mt-2 list-inside list-disc text-xs text-muted">
        <li v-for="w in build.warnings.slice(1)" :key="w">{{ w }}</li>
      </ul>
      <p v-if="build.run" class="mt-3 flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-muted" data-testid="run-meta">
        <span class="break-all">Run {{ build.run.run_id }}</span>
        <span class="break-all">Engine {{ build.run.engine_version }}</span>
        <span class="break-all">Policy {{ build.run.policy_hash }}</span>
        <span class="break-all">Catalogue {{ build.run.catalogue_hash }}</span>
        <span>Seed {{ build.run.seed }}</span>
      </p>
      <MarginsUsed v-if="build.margins" class="mt-4" :margins="build.margins" :first-warning="firstWarning" />
    </template>

    <template v-else-if="refusal">
      <RefusalBanner :refusal="refusal" :can-rerun="false" />
      <p v-if="refusal.run" class="mt-3 flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-muted" data-testid="run-meta">
        <span class="break-all">Run {{ refusal.run.run_id }}</span>
        <span class="break-all">Engine {{ refusal.run.engine_version }}</span>
        <span class="break-all">Policy {{ refusal.run.policy_hash }}</span>
        <span class="break-all">Catalogue {{ refusal.run.catalogue_hash }}</span>
      </p>
      <MarginsUsed v-if="refusal.margins" class="mt-4" :margins="refusal.margins" />
    </template>
  </div>
</template>
