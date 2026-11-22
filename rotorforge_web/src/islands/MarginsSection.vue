<script setup lang="ts">
// The result page's last section (docs/SERVICE.md, result page): the margins the run was computed with against the policy
// defaults, and the floors derived from the design life and mission, for a build and for a refusal alike.
import { computed } from "vue";

import MarginsUsed from "../components/MarginsUsed.vue";
import { useRun } from "../lib/run";
import { isBuild } from "../lib/types";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);
const margins = computed(() => run.result?.margins ?? null);
const firstWarning = computed(() => (isBuild(run.result) ? (run.result.warnings[0] ?? null) : null));
</script>

<template>
  <div data-testid="margins-section">
    <p v-if="run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run.status === 'error'" class="rf-alert-danger" role="alert">{{ run.error }}</p>
    <MarginsUsed v-else-if="margins" :margins="margins" :first-warning="firstWarning" />
    <p v-else class="text-sm text-muted">This run records no margins: it was stored before the engine kept them.</p>
  </div>
</template>
