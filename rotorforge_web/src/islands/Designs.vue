<script setup lang="ts">
// The Designs page (WEB-031, WEB-034): the verified designs of the library, each drawn on its card with who verified it and, under
// it, its description when it has one. A design opens in the parts picker with its request filled in, to be built again or changed.
// The cards are the engine's own drawings (`/api/designs/{id}/card.svg`), asked in the page's theme.
import { CircleX, FileJson, Wrench } from "lucide-vue-next";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

import DesignDescription from "../components/DesignDescription.vue";
import { api, errorMessage } from "../lib/api";
import { longDate, sentence } from "../lib/labels";
import type { DesignList, DesignSummary } from "../lib/types";

type Origin = "all" | "reference" | "type" | "generated";
type Sort = "library" | "mass" | "confidence";

const ORIGINS: Array<{ key: Origin; label: string }> = [
  { key: "all", label: "All designs" },
  { key: "reference", label: "Reference aircraft" },
  { key: "type", label: "Foundational types" },
  { key: "generated", label: "Generated designs" },
];

const list = ref<DesignList | null>(null);
const error = ref<string | null>(null);
const origin = ref<Origin>("all");
const sort = ref<Sort>("library");
const theme = ref<"light" | "dark">("light");
let observer: MutationObserver | null = null;

function readTheme() {
  theme.value = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
}

onMounted(async () => {
  readTheme();
  observer = new MutationObserver(readTheme);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  try {
    list.value = await api.get<DesignList>("/api/designs");
  } catch (e) {
    error.value = errorMessage(e);
  }
});
onBeforeUnmount(() => observer?.disconnect());

const count = (key: Origin) => (key === "all" ? (list.value?.designs.length ?? 0) : (list.value?.counts[key] ?? 0));

const shown = computed<DesignSummary[]>(() => {
  const all = (list.value?.designs ?? []).filter((d) => origin.value === "all" || d.origin === origin.value);
  if (sort.value === "mass") return [...all].sort((a, b) => a.aircraft.auw_g - b.aircraft.auw_g);
  if (sort.value === "confidence") return [...all].sort((a, b) => b.confidence - a.confidence);
  return all;
});

const percent = (v: number) => `${(v * 100).toFixed(1)} %`;
</script>

<template>
  <div data-testid="designs">
    <p v-if="error" class="rf-alert-danger flex items-start gap-2" role="alert">
      <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span>{{ error }}</span>
    </p>
    <p v-else-if="!list" class="text-sm text-muted">Loading the designs</p>
    <template v-else>
      <div class="flex flex-wrap items-end justify-between gap-3">
        <div class="rf-tabs" role="tablist" aria-label="Origin">
          <button
            v-for="o in ORIGINS" :key="o.key" type="button" role="tab" class="rf-tab" :aria-selected="origin === o.key"
            :data-testid="`designs-origin-${o.key}`" @click="origin = o.key"
          >
            {{ o.label }}<span class="rf-badge-neutral">{{ count(o.key) }}</span>
          </button>
        </div>
        <div>
          <label for="designs-sort" class="rf-label">Order</label>
          <select id="designs-sort" v-model="sort" class="rf-input mt-1">
            <option value="library">As the library lists them</option>
            <option value="mass">Lightest first</option>
            <option value="confidence">Highest confidence first</option>
          </select>
        </div>
      </div>

      <p v-if="shown.length === 0" class="rf-alert-info mt-5" data-testid="designs-empty">The library holds no design here yet. A design is kept once the engine builds its request at the confidence it asks.</p>
      <ul v-else class="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3" data-testid="designs-grid">
        <li v-for="d in shown" :key="d.id" class="flex flex-col" :data-testid="`design-${d.id}`">
          <img
            :src="`/api/designs/${encodeURIComponent(d.id)}/card.svg?theme=${theme}`" loading="lazy" class="w-full"
            :alt="`${sentence(d.name)}: ${d.line}, confidence ${percent(d.confidence)}, verified by ${d.verified.by} on ${longDate(d.verified.on)}`"
          />
          <DesignDescription v-if="d.description" :text="d.description" class="mt-3" />
          <p v-if="d.parents?.length" class="rf-help mt-2">Drawn from {{ d.parents.map((p) => sentence(p)).join(" and ") }}.</p>
          <p v-if="!d.current" class="rf-help mt-2" data-testid="design-stale">The catalogue or the policy has changed since this was checked.</p>
          <div class="mt-auto flex flex-wrap gap-2 pt-3">
            <a class="rf-btn-primary no-underline" :href="`/build?mode=profiles&design=${encodeURIComponent(d.id)}`" :data-testid="`design-open-${d.id}`">
              <Wrench class="h-4 w-4" aria-hidden="true" />Open in the parts picker
            </a>
            <a class="rf-btn no-underline" :href="`/api/designs/${encodeURIComponent(d.id)}`"><FileJson class="h-4 w-4" aria-hidden="true" />Record</a>
          </div>
        </li>
      </ul>
    </template>
  </div>
</template>
