<script setup lang="ts">
// Home page island (WEB-001): what the service is running on, from /health and /api/stats.
import { onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";

interface Health {
  status: string;
  version: string;
  catalogue_kind: string;
  catalogue_hash: string;
  components: number;
  sourced_components: number;
  listing_freshness: { oldest: string | null; newest: string | null };
  policy_version: number;
  policy_hash: string;
  llm_enabled: boolean;
  notes: string[];
}

const health = ref<Health | null>(null);
const error = ref<string | null>(null);

onMounted(async () => {
  try {
    health.value = await api.get<Health>("/health");
  } catch (e) {
    error.value = errorMessage(e);
  }
});
</script>

<template>
  <div class="rf-card" data-testid="home-stats">
    <h2 class="text-sm font-semibold text-slate-800">What this instance runs on</h2>
    <p v-if="error" class="text-sm text-rose-800" role="alert">{{ error }}</p>
    <p v-else-if="!health" class="text-sm text-slate-500">Loading…</p>
    <dl v-else class="mt-2 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
      <div>
        <dt class="rf-tile-label">Catalogue</dt>
        <dd class="font-semibold">{{ health.catalogue_kind.replace("_", " ") }}</dd>
        <dd class="font-mono text-xs text-slate-500">{{ health.catalogue_hash }}</dd>
      </div>
      <div>
        <dt class="rf-tile-label">Components</dt>
        <dd class="font-semibold">{{ health.components }} components</dd>
        <dd class="text-xs text-slate-500">{{ health.sourced_components }} sourced</dd>
      </div>
      <div>
        <dt class="rf-tile-label">Prices</dt>
        <dd class="font-semibold">{{ health.listing_freshness.newest ?? "none" }}</dd>
        <dd class="text-xs text-slate-500">oldest {{ health.listing_freshness.oldest ?? "none" }}</dd>
      </div>
      <div>
        <dt class="rf-tile-label">Engine and policy</dt>
        <dd class="font-semibold">engine {{ health.version }} · policy v{{ health.policy_version }}</dd>
        <dd class="font-mono text-xs text-slate-500">{{ health.policy_hash }} · LLM {{ health.llm_enabled ? "on" : "off" }}</dd>
      </div>
    </dl>
    <ul v-if="health?.notes.length" class="mt-2 list-inside list-disc text-xs text-slate-600">
      <li v-for="n in health.notes" :key="n">{{ n }}</li>
    </ul>
  </div>
</template>
