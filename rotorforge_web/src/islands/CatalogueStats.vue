<script setup lang="ts">
// Home page island (WEB-001): what this instance runs on, from /health. Facts only: the catalogue, its parts and prices,
// the engine and policy versions. No status prose on the pages (owner's instruction, 2026-10-10): the notes stay in /health.
import { Cpu, Database, Receipt, ShieldCheck } from "lucide-vue-next";
import { onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { catalogueKindLabel } from "../lib/labels";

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
    <h2 class="text-sm font-semibold">This instance</h2>
    <p v-if="error" class="mt-2 text-sm text-danger" role="alert">{{ error }}</p>
    <p v-else-if="!health" class="mt-2 text-sm text-muted">Loading</p>
    <dl v-else class="mt-3 grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
      <div class="flex items-start gap-3 rounded-lg bg-surface-2 p-3">
        <Database class="mt-0.5 h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <div>
          <dt class="rf-tile-label">Catalogue</dt>
          <dd class="font-semibold">{{ catalogueKindLabel(health.catalogue_kind) }}</dd>
        </div>
      </div>
      <div class="flex items-start gap-3 rounded-lg bg-surface-2 p-3">
        <ShieldCheck class="mt-0.5 h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <div>
          <dt class="rf-tile-label">Components</dt>
          <dd class="font-semibold">{{ health.components }} components</dd>
          <dd class="text-xs text-muted">{{ health.sourced_components }} sourced</dd>
        </div>
      </div>
      <div class="flex items-start gap-3 rounded-lg bg-surface-2 p-3">
        <Receipt class="mt-0.5 h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <div>
          <dt class="rf-tile-label">Prices</dt>
          <dd class="font-semibold">{{ health.listing_freshness.newest ?? "No listings" }}</dd>
          <dd v-if="health.listing_freshness.oldest" class="text-xs text-muted">Oldest {{ health.listing_freshness.oldest }}</dd>
        </div>
      </div>
      <div class="flex items-start gap-3 rounded-lg bg-surface-2 p-3">
        <Cpu class="mt-0.5 h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <div>
          <dt class="rf-tile-label">Engine and policy</dt>
          <dd class="font-semibold">Engine {{ health.version }}, policy version {{ health.policy_version }}</dd>
          <dd class="text-xs text-muted">Conversation mode {{ health.llm_enabled ? "on" : "off" }}</dd>
        </div>
      </div>
    </dl>
  </div>
</template>
