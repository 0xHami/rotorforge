<script setup lang="ts">
// The workshop page (WSH-013, the former WEB-013): pick stored builds, set the shop variables, POST /api/workshop and
// show the lines grouped by the rule that produced each, with the spec a tool must meet, the catalogue tool and its
// price (or "unpriced"), the totals, the layout summary and the notes. Only runs that are builds are offered: a
// refusal has nothing to build, so the API's 409 is unreachable from here. `?run_id=<id>` (repeatable) preselects.
import { ExternalLink, Hammer, TriangleAlert, Wrench } from "lucide-vue-next";
import { computed, onMounted, reactive, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { sentence } from "../lib/labels";
import type { StoredRun, WorkshopLine, WorkshopResult } from "../lib/types";
import { num, usd } from "../lib/units";

// The engine's rule order (rotorforge_engine/outputs/workshop.py); a rule the page does not know is appended by name.
const RULES: Array<{ key: string; title: string; meaning: string }> = [
  { key: "per_technician", title: "Per technician", meaning: "One of each per technician" },
  { key: "per_bench", title: "Per bench", meaning: "One of each per bench" },
  { key: "propulsion_test", title: "Propulsion test", meaning: "One set for the shop, rated from the largest motor and the heaviest aircraft" },
  { key: "charging", title: "Charging and battery safety", meaning: "Charger channels from the pack charges per day; a bag or box per pack in rotation" },
  { key: "crimping", title: "Crimping", meaning: "Heavy connectors and pack lugs" },
  { key: "consumables", title: "Consumables", meaning: "Wire, solder and hardware scaled to the aircraft total from the wiring rows" },
  { key: "storage", title: "Storage", meaning: "Bins per part type and shelving per aircraft in progress" },
  { key: "printer", title: "Printed parts", meaning: "A printer when parts are made in house, a print service otherwise" },
];

const runs = ref<StoredRun[]>([]);
const refusals = ref(0);
const loading = ref(true);
const loadError = ref<string | null>(null);
const selected = reactive<Record<string, boolean>>({});
const quantity = ref<number | "">("");
const technicians = ref<number | "">(1);
const throughput = ref<number | "">("");
const inHouse = ref(false);
const chargeTime = ref<number | "">(60);
const busy = ref(false);
const error = ref<string | null>(null);
const result = ref<WorkshopResult | null>(null);

const selectedIds = computed(() => runs.value.map((r) => r.run_id).filter((id) => selected[id]));

onMounted(async () => {
  try {
    const all = await api.get<StoredRun[]>("/api/builds", { limit: 200 });
    runs.value = all.filter((r) => r.ok);
    refusals.value = all.length - runs.value.length;
    for (const id of new URLSearchParams(location.search).getAll("run_id")) if (runs.value.some((r) => r.run_id === id)) selected[id] = true;
  } catch (e) {
    loadError.value = errorMessage(e);
  } finally {
    loading.value = false;
  }
});

/** A typed number, or null for an empty input (the API applies its own default); nothing is clamped here. */
function numberOrNull(v: number | ""): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

async function compute(): Promise<void> {
  if (!selectedIds.value.length || busy.value) return;
  error.value = null;
  busy.value = true;
  const body: Record<string, unknown> = { run_ids: selectedIds.value, in_house_parts: inHouse.value };
  const q = numberOrNull(quantity.value);
  const t = numberOrNull(technicians.value);
  const w = numberOrNull(throughput.value);
  const c = numberOrNull(chargeTime.value);
  if (q !== null) body.quantity = q;
  if (t !== null) body.technicians = t;
  if (w !== null) body.throughput_per_week = w;
  if (c !== null) body.charge_time_min = c;
  try {
    result.value = await api.post<WorkshopResult>("/api/workshop", body);
  } catch (e) {
    error.value = errorMessage(e); // 422 with the field, 404 for a vanished run, 409 should a refusal ever be sent
  } finally {
    busy.value = false;
  }
}

const groups = computed(() => {
  const byRule = new Map<string, WorkshopLine[]>();
  for (const l of result.value?.lines ?? []) byRule.set(l.rule, [...(byRule.get(l.rule) ?? []), l]);
  const known = RULES.map((r) => r.key);
  const order = [...known, ...[...byRule.keys()].filter((k) => !known.includes(k))];
  return order
    .filter((k) => byRule.has(k))
    .map((k) => {
      const rule = RULES.find((r) => r.key === k);
      return { key: k, title: rule?.title ?? sentence(k.replace(/_/g, " ")), meaning: rule?.meaning ?? "", lines: byRule.get(k) ?? [] };
    });
});

const inputEntries = computed(() => Object.entries(result.value?.inputs ?? {}));

function when(r: StoredRun): string {
  return r.created_at ? r.created_at.slice(0, 16).replace("T", " ") : "";
}

function fmt(v: unknown): string {
  if (typeof v === "number") return num(v, 2);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (Array.isArray(v)) return v.length ? v.map(String).join(", ") : "n/a";
  if (v === null || v === undefined) return "n/a";
  return String(v);
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}
</script>

<template>
  <div class="space-y-4" data-testid="workshop">
    <p v-if="loadError" class="rf-alert-danger" role="alert">{{ loadError }}</p>
    <p v-else-if="loading" class="text-sm text-muted">Loading</p>

    <section v-else-if="!runs.length" class="rf-card" aria-labelledby="workshop-empty-title" data-testid="workshop-empty">
      <h2 id="workshop-empty-title" class="text-base font-semibold">No builds yet</h2>
      <p class="mt-1 text-sm text-text">The workshop is sized from the aircraft it must build and maintain, so build an aircraft first; every run is stored and appears here.</p>
      <p v-if="refusals" class="rf-help">Not listed: {{ refusals }} stored {{ refusals === 1 ? "run that is a refusal" : "runs that are refusals" }}. A workshop needs builds.</p>
      <a href="/build" class="rf-btn-primary mt-4"><Wrench class="h-4 w-4" aria-hidden="true" />Build a drone</a>
    </section>

    <template v-else>
      <form class="rf-card" aria-labelledby="workshop-form-title" @submit.prevent="compute">
        <h2 id="workshop-form-title" class="text-sm font-semibold">Shop variables</h2>
        <fieldset class="mt-3">
          <legend class="rf-label">Builds</legend>
          <p class="rf-help">
            Stored builds the shop must be able to build and maintain. Refusals are not offered<template v-if="refusals"> ({{ refusals }} stored)</template>: a workshop needs builds.
          </p>
          <ul class="mt-2 max-h-56 space-y-1.5 overflow-y-auto rounded-lg border border-edge p-2" data-testid="workshop-runs">
            <li v-for="r in runs" :key="r.run_id" class="flex items-start gap-3">
              <input
                :id="`workshop-run-${r.run_id}`"
                type="checkbox"
                class="mt-1 h-4 w-4 shrink-0 rounded border-edge accent-action"
                :data-testid="`workshop-run-${r.run_id}`"
                :checked="!!selected[r.run_id]"
                @change="selected[r.run_id] = ($event.target as HTMLInputElement).checked"
              />
              <label :for="`workshop-run-${r.run_id}`" class="flex flex-wrap items-baseline gap-x-2 text-sm text-text">
                <span class="font-medium">{{ sentence(r.layout ?? "build") }}</span>
                <span class="font-mono text-xs text-muted">{{ r.run_id }}</span>
                <span v-if="when(r)" class="text-xs text-muted">{{ when(r) }}</span>
                <span v-if="r.owner" class="text-xs text-muted">{{ r.owner }}</span>
              </label>
              <a :href="`/build/${encodeURIComponent(r.run_id)}`" class="rf-link ml-auto shrink-0 text-xs">View result</a>
            </li>
          </ul>
        </fieldset>

        <div class="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <div>
            <label for="workshop-quantity" class="rf-label">Quantity per build</label>
            <input id="workshop-quantity" v-model.number="quantity" type="number" min="1" step="1" class="rf-input mt-1" placeholder="Each build's own" aria-describedby="workshop-quantity-help" />
            <p id="workshop-quantity-help" class="rf-help">Aircraft per selected build; empty keeps each requirement's own quantity</p>
          </div>
          <div>
            <label for="workshop-technicians" class="rf-label">Technicians</label>
            <input id="workshop-technicians" v-model.number="technicians" type="number" min="1" step="1" class="rf-input mt-1" aria-describedby="workshop-technicians-help" />
            <p id="workshop-technicians-help" class="rf-help">Sizes the per-technician and per-bench lines</p>
          </div>
          <div>
            <label for="workshop-throughput" class="rf-label">Throughput per week</label>
            <input id="workshop-throughput" v-model.number="throughput" type="number" min="0" step="any" class="rf-input mt-1" placeholder="Optional" aria-describedby="workshop-throughput-help" />
            <p id="workshop-throughput-help" class="rf-help">Aircraft per week; the notes say whether the technicians keep up</p>
          </div>
          <div>
            <label for="workshop-charge" class="rf-label">Charge time (min)</label>
            <input id="workshop-charge" v-model.number="chargeTime" type="number" min="1" step="any" class="rf-input mt-1" aria-describedby="workshop-charge-help" />
            <p id="workshop-charge-help" class="rf-help">Per pack, from the charger; sizes the charger channels</p>
          </div>
          <div class="flex items-start gap-3 pt-1">
            <input id="workshop-in-house" v-model="inHouse" type="checkbox" class="mt-1 h-4 w-4 shrink-0 rounded border-edge accent-action" aria-describedby="workshop-in-house-help" />
            <div>
              <label for="workshop-in-house" class="rf-label">In-house printed parts</label>
              <p id="workshop-in-house-help" class="rf-help">Sizes a printer and filament instead of a print service</p>
            </div>
          </div>
        </div>

        <div class="mt-4 flex flex-wrap items-center gap-3">
          <button type="submit" class="rf-btn-primary" :disabled="busy || !selectedIds.length" data-testid="workshop-compute">
            <Hammer class="h-4 w-4" aria-hidden="true" />
            {{ busy ? "Computing" : "Compute workshop" }}
          </button>
          <span class="text-xs text-muted" data-testid="workshop-selected">{{ plural(selectedIds.length, "build") }} selected</span>
        </div>
        <p v-if="error" class="rf-alert-danger mt-3" role="alert" data-testid="workshop-error">{{ error }}</p>
      </form>

      <template v-if="result">
        <section class="rf-card" aria-labelledby="workshop-totals-title">
          <div class="flex flex-wrap items-baseline gap-x-2">
            <h2 id="workshop-totals-title" class="text-sm font-semibold">Totals</h2>
            <p class="text-xs text-muted">For {{ fmt(result.inputs.aircraft_total) }} aircraft and {{ plural(result.layout.technicians, "technician") }}</p>
          </div>
          <dl class="mt-3 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4" data-testid="workshop-totals">
            <div class="rf-tile">
              <dt class="rf-tile-label">Priced lines</dt>
              <dd class="rf-tile-value capitalize" data-testid="workshop-total">{{ usd(result.totals.usd) }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Must-have lines, priced</dt>
              <dd class="rf-tile-value capitalize" data-testid="workshop-total-must">{{ usd(result.totals.usd_must) }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Lines</dt>
              <dd class="rf-tile-value">{{ result.totals.lines }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Unpriced lines</dt>
              <dd class="rf-tile-value">{{ result.totals.unpriced.length }}</dd>
            </div>
          </dl>
          <p v-if="result.totals.unpriced.length" class="rf-alert-warn mt-3 flex items-start gap-2 text-xs" data-testid="workshop-unpriced">
            <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden="true" />
            <span>Unpriced, with the spec a tool must meet (no sourced tool with a listing meets it): {{ result.totals.unpriced.join("; ") }}</span>
          </p>
          <ul v-if="result.notes.length" class="mt-3 list-inside list-disc text-sm text-text" data-testid="workshop-notes">
            <li v-for="n in result.notes" :key="n">{{ sentence(n) }}</li>
          </ul>
        </section>

        <section class="rf-card" aria-labelledby="workshop-layout-title">
          <h2 id="workshop-layout-title" class="text-sm font-semibold">Layout</h2>
          <dl class="mt-3 grid grid-cols-1 gap-x-6 gap-y-1.5 text-sm sm:grid-cols-[max-content_1fr]" data-testid="workshop-layout">
            <dt class="font-medium text-text">Benches</dt>
            <dd>{{ result.layout.benches }} for {{ plural(result.layout.technicians, "technician") }}</dd>
            <dt class="font-medium text-text">Storage</dt>
            <dd>{{ num(result.layout.storage_m2, 1) }} m²</dd>
            <dt class="font-medium text-text">Charging area</dt>
            <dd>{{ sentence(result.layout.charging_area) }}</dd>
            <dt class="font-medium text-text">Propulsion test</dt>
            <dd>{{ sentence(result.layout.propulsion_test) }}</dd>
          </dl>
        </section>

        <div class="space-y-4" data-testid="workshop-lines">
          <section v-for="g in groups" :key="g.key" class="rf-card" :aria-labelledby="`workshop-rule-${g.key}-title`" :data-testid="`workshop-rule-${g.key}`">
            <div class="flex flex-wrap items-baseline gap-x-2">
              <h2 :id="`workshop-rule-${g.key}-title`" class="text-sm font-semibold">{{ g.title }}</h2>
              <span class="font-mono text-xs text-faint">{{ g.key }}</span>
            </div>
            <p v-if="g.meaning" class="text-xs text-muted">{{ g.meaning }}</p>
            <div class="rf-scroll mt-3">
              <table class="rf-table">
                <thead>
                  <tr>
                    <th scope="col">Item</th>
                    <th scope="col">Quantity</th>
                    <th scope="col">Specification</th>
                    <th scope="col">Priority</th>
                    <th scope="col">Price</th>
                    <th scope="col">Note</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(l, i) in g.lines" :key="`${g.key}-${i}`" data-testid="workshop-line">
                    <td>
                      <a v-if="l.component_id" :href="`/catalogue/${encodeURIComponent(l.component_id)}`" class="rf-link">{{ l.name }}</a>
                      <span v-else>{{ l.name }}</span>
                      <div class="font-mono text-xs text-faint">{{ l.component_id ?? l.subtype }}</div>
                    </td>
                    <td>
                      <span class="font-semibold text-ink">{{ num(l.quantity, 1) }} {{ l.unit }}</span>
                      <div class="text-xs text-muted">Per {{ l.per }}</div>
                    </td>
                    <td class="text-xs text-text">
                      <div class="max-w-xs whitespace-normal">{{ l.spec ? sentence(l.spec) : "n/a" }}</div>
                    </td>
                    <td>
                      <span class="capitalize" :class="l.priority === 'must' ? 'rf-badge-accent' : 'rf-badge-neutral'" data-testid="workshop-priority">{{ l.priority }}</span>
                    </td>
                    <td data-testid="workshop-price">
                      <template v-if="l.unit_price_usd !== null">
                        <span class="font-semibold text-ink capitalize">{{ usd(l.line_usd) }}</span>
                        <div class="mt-0.5 flex items-center gap-2 text-xs text-muted">
                          <span>{{ usd(l.unit_price_usd) }} each</span>
                          <a v-if="l.url" :href="l.url" target="_blank" rel="noopener noreferrer" class="rf-link inline-flex items-center gap-1">{{ l.store ?? "Store" }}<ExternalLink class="h-4 w-4" aria-hidden="true" /></a>
                          <span v-else-if="l.store">{{ l.store }}</span>
                        </div>
                      </template>
                      <span v-else class="text-muted italic" data-testid="unpriced">Unpriced</span>
                    </td>
                    <td class="text-xs text-muted">
                      <div class="max-w-xs whitespace-normal">{{ l.note ? sentence(l.note) : "" }}</div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        </div>

        <details class="rf-card text-sm">
          <summary class="cursor-pointer font-semibold text-ink">Inputs the rules read from the builds</summary>
          <dl class="mt-3 grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-[max-content_1fr]" data-testid="workshop-inputs">
            <template v-for="[k, v] in inputEntries" :key="k">
              <dt class="font-mono text-xs text-muted">{{ k }}</dt>
              <dd class="break-words">{{ fmt(v) }}</dd>
            </template>
          </dl>
        </details>
      </template>
    </template>
  </div>
</template>
