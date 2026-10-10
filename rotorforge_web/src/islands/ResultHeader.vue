<script setup lang="ts">
// Result page header (WEB-006): the tiles, the flag line (first warning, confidence flags, firmware, run
// metadata) and the margins used next to the policy defaults. A stored refusal renders its banner instead.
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
</script>

<template>
  <div data-testid="result-header">
    <p v-if="run.status === 'loading'" class="text-sm text-slate-500">Loading run {{ run_id }}…</p>
    <p v-else-if="run.status === 'error'" class="rounded-md border border-rose-300 bg-rose-50 p-3 text-sm text-rose-900" role="alert">{{ run.error }}</p>

    <template v-else-if="build">
      <ResultTiles :build="build" />
      <div class="mt-3 flex flex-wrap items-center gap-2 text-sm" data-testid="flag-line">
        <span v-if="build.confidence.refused" class="rf-badge bg-rose-100 text-rose-900">confidence below the refuse threshold</span>
        <span v-else-if="build.confidence.flagged" class="rf-badge bg-amber-100 text-amber-900">confidence flagged</span>
        <span v-else class="rf-badge bg-emerald-100 text-emerald-900">confidence clear</span>
        <span v-if="build.firmware" class="rf-badge bg-slate-100 text-slate-800">firmware: {{ build.firmware }}</span>
        <span class="rf-badge bg-slate-100 text-slate-800">{{ build.proofs.filter((p) => p.state === "ok").length }} / {{ build.proofs.length }} proofs OK</span>
        <span v-if="firstWarning" class="text-amber-900" data-testid="first-warning">{{ firstWarning }}</span>
      </div>
      <ul v-if="build.warnings.length > 1" class="mt-1 list-inside list-disc text-xs text-slate-600">
        <li v-for="w in build.warnings.slice(1)" :key="w">{{ w }}</li>
      </ul>
      <p v-if="build.run" class="mt-2 font-mono text-xs text-slate-500" data-testid="run-meta">
        run {{ build.run.run_id }} · engine {{ build.run.engine_version }} · policy {{ build.run.policy_hash }} · catalogue {{ build.run.catalogue_hash }} · seed
        {{ build.run.seed }}
      </p>
      <MarginsUsed v-if="build.margins" class="mt-4" :margins="build.margins" :first-warning="firstWarning" />
    </template>

    <template v-else-if="refusal">
      <RefusalBanner :refusal="refusal" :can-rerun="false" />
      <p v-if="refusal.run" class="mt-2 font-mono text-xs text-slate-500" data-testid="run-meta">
        run {{ refusal.run.run_id }} · engine {{ refusal.run.engine_version }} · policy {{ refusal.run.policy_hash }} · catalogue {{ refusal.run.catalogue_hash }}
      </p>
      <MarginsUsed v-if="refusal.margins" class="mt-4" :margins="refusal.margins" />
    </template>
  </div>
</template>
