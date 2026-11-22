<script setup lang="ts">
// Parts in three buckets (WEB-006, WEB-020): every price with its store link, the listing's retrieval date and
// a stale marker; "unpriced" when there is no listing. Alternatives with "Use this" (WEB-007): the role
// differences against the chosen selection go to POST /api/reevaluate and the page moves to the new run.
// A bucket total over some of its parts names how many it leaves out. The stale marker keeps the word "stale" in
// the DOM, capitalised by CSS, for the tests.
import { ArrowLeftRight, ExternalLink, TriangleAlert } from "lucide-vue-next";
import { computed, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { resultUrl } from "../lib/build";
import { noteSentence, roleLabel, sentence, storeLabel } from "../lib/labels";
import { useRun } from "../lib/run";
import { isBuild, type Build, type BuildSummary, type Part, type RunResult } from "../lib/types";
import { costTotal, distancePrimary, massPrimary, num, pct, ratio, usd } from "../lib/units";

const props = withDefaults(defineProps<{ run_id?: string; build?: Build | null; showAlternatives?: boolean }>(), {
  run_id: "",
  build: null,
  showAlternatives: true,
});

const run = props.build ? null : props.run_id ? useRun(props.run_id) : null;
const build = computed<Build | null>(() => props.build ?? (run && isBuild(run.result) ? run.result : null));
const swapping = ref<string | null>(null);
const swapError = ref<string | null>(null);

const BUCKETS: Array<{ key: string; title: string; note: string }> = [
  { key: "aircraft", title: "Aircraft", note: "Everything that flies, cargo excluded" },
  { key: "ground_kit", title: "Pilot or ground kit", note: "One per operator" },
  { key: "fleet", title: "Fleet", note: "Shared across the aircraft" },
];

function partsIn(bucket: string): Part[] {
  return (build.value?.parts ?? []).filter((p) => p.bucket === bucket);
}

/** A bucket's total over its priced lines; 'Unpriced' when none of its lines has a price (`costTotal`). */
function bucketTotal(bucket: string): string {
  const b = build.value;
  if (!b) return "Unpriced";
  const total = bucket === "aircraft" ? b.cost_aircraft_usd : bucket === "ground_kit" ? b.cost_ground_kit_usd : b.cost_fleet_usd;
  const parts = partsIn(bucket);
  const priced = parts.filter((p) => p.line_usd !== null && p.line_usd !== undefined).length;
  const missing = parts.length - priced;
  // a partial sum says what it leaves out, so it never reads as the bucket's whole cost
  return priced && missing ? `${costTotal(total, priced)} for the priced parts, ${missing} ${missing === 1 ? "part" : "parts"} unpriced` : costTotal(total, priced);
}

function isSpec(p: Part): boolean {
  return p.component_id.startsWith("SPEC-");
}

function swapsFor(alt: BuildSummary): Record<string, string> {
  const mine = build.value?.selection?.roles ?? {};
  const out: Record<string, string> = {};
  for (const [role, cid] of Object.entries(alt.selection?.roles ?? {})) if (mine[role] !== cid) out[role] = cid;
  return out;
}

async function useAlternative(alt: BuildSummary, idx: number) {
  const b = build.value;
  if (!b?.run) return;
  const swaps = swapsFor(alt);
  swapError.value = null;
  if (!Object.keys(swaps).length) {
    swapError.value = "This alternative uses the same parts in the same roles; there is nothing to swap.";
    return;
  }
  swapping.value = String(idx);
  try {
    const r = await api.post<RunResult>("/api/reevaluate", { run_id: b.run.run_id, swaps });
    const url = resultUrl(r);
    if (url) location.assign(url);
    else swapError.value = r.ok === false ? r.reason : "The engine returned no run id.";
  } catch (e) {
    swapError.value = errorMessage(e);
  } finally {
    swapping.value = null;
  }
}
</script>

<template>
  <div data-testid="parts-table">
    <p v-if="run && run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run && run.status === 'error'" class="rf-alert-danger" role="alert">{{ run.error }}</p>
    <p v-else-if="!build" class="text-sm text-muted">This run is a refusal, so there is no parts list. The summary above shows the constraint and what is possible.</p>
    <template v-else>
      <section v-for="bk in BUCKETS" :key="bk.key" class="mb-6" :aria-labelledby="`bucket-${bk.key}`">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 :id="`bucket-${bk.key}`" class="text-base font-semibold">{{ bk.title }}</h3>
            <p class="text-sm text-muted">{{ bk.note }}</p>
          </div>
          <span class="text-sm text-muted">Total <span class="font-semibold text-ink" :data-testid="`bucket-total-${bk.key}`">{{ bucketTotal(bk.key) }}</span></span>
        </div>
        <p v-if="!partsIn(bk.key).length" class="mt-2 text-sm text-muted">Nothing in this bucket.</p>
        <div v-else class="rf-scroll mt-3">
          <table class="rf-table rf-table-wrap" :data-testid="`parts-${bk.key}`">
            <thead>
              <tr>
                <th scope="col" class="w-40">Role</th>
                <th scope="col">Part</th>
                <th scope="col" class="w-20 text-right">Quantity</th>
                <th scope="col" class="w-36 text-right">Unit price</th>
                <th scope="col" class="w-28 text-right">Line total</th>
                <th scope="col" class="w-28">Reliability</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in partsIn(bk.key)" :key="`${p.role}-${p.component_id}`">
                <td class="font-medium text-text" :title="p.role">{{ roleLabel(p.role) }}</td>
                <td>
                  <a v-if="!isSpec(p)" :href="`/catalogue/${encodeURIComponent(p.component_id)}`" class="rf-link font-medium">{{ p.name }}</a>
                  <template v-else>
                    <span class="font-medium">{{ p.name }}</span>
                    <span class="rf-badge-warn ml-2">Specification</span>
                  </template>
                  <p v-if="p.why" class="mt-0.5 text-xs leading-relaxed text-muted">{{ noteSentence(p.why) }}</p>
                  <p class="mt-0.5 font-mono text-[11px] text-faint">{{ p.component_id }}</p>
                </td>
                <td class="text-right tabular-nums">{{ num(p.quantity, 1) }}</td>
                <td class="text-right" data-testid="part-price">
                  <template v-if="p.unit_price_usd !== null">
                    <span class="font-semibold text-ink">{{ usd(p.unit_price_usd) }}</span>
                    <div class="mt-0.5 flex flex-wrap items-center justify-end gap-x-2 text-xs text-muted">
                      <a v-if="p.url" :href="p.url" target="_blank" rel="noopener noreferrer" class="rf-link inline-flex items-center gap-1">{{ storeLabel(p.store) || "Store" }}<ExternalLink class="h-3.5 w-3.5" aria-hidden="true" /></a>
                      <span v-else>{{ storeLabel(p.store) || "Store not named" }}</span>
                      <time v-if="p.price_retrieved_at" :datetime="p.price_retrieved_at">{{ p.price_retrieved_at }}</time>
                      <span v-if="p.price_stale" class="rf-badge-danger capitalize" data-testid="price-stale" title="Not seen for two refresh cycles"><TriangleAlert class="h-3.5 w-3.5" aria-hidden="true" />stale</span>
                    </div>
                  </template>
                  <template v-else-if="p.out_of_stock && p.last_price_usd !== null && p.last_price_usd !== undefined">
                    <span class="rf-badge-warn" data-testid="part-out-of-stock">Out of stock</span>
                    <div class="mt-0.5 flex flex-wrap items-center justify-end gap-x-2 text-xs text-muted">
                      <span>Last {{ usd(p.last_price_usd) }}</span>
                      <a v-if="p.url" :href="p.url" target="_blank" rel="noopener noreferrer" class="rf-link inline-flex items-center gap-1">{{ storeLabel(p.store) || "Store" }}<ExternalLink class="h-3.5 w-3.5" aria-hidden="true" /></a>
                      <time v-if="p.price_retrieved_at" :datetime="p.price_retrieved_at">{{ p.price_retrieved_at }}</time>
                    </div>
                  </template>
                  <span v-else class="text-muted">Unpriced</span>
                </td>
                <td class="text-right capitalize tabular-nums" :class="p.line_usd === null ? 'text-muted' : ''">{{ usd(p.line_usd) }}</td>
                <td>
                  <span v-if="p.reliability === null" class="text-muted">n/a</span>
                  <div v-else class="flex items-center gap-2" :title="`Reliability index ${num(p.reliability, 2)}`">
                    <span class="h-1.5 w-12 overflow-hidden rounded-full bg-surface-3"><span class="block h-full rounded-full bg-action" :style="{ width: `${Math.round(Math.max(0, Math.min(1, p.reliability)) * 100)}%` }"></span></span>
                    <span class="tabular-nums text-muted">{{ num(p.reliability, 2) }}</span>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section v-if="showAlternatives" aria-labelledby="alternatives-title" class="mt-8">
        <h3 id="alternatives-title" class="text-base font-semibold">Alternatives the search considered</h3>
        <p class="rf-help">"Use this" swaps the differing parts into this build and re-evaluates everything; nothing is searched again. A swap the numbers do not support comes back as a refusal.</p>
        <p v-if="swapError" class="rf-alert-danger mt-2" role="alert" data-testid="swap-error">{{ swapError }}</p>
        <p v-if="!build.alternatives.length" class="mt-2 text-sm text-muted">No alternatives were kept for this run.</p>
        <div v-else class="mt-3 grid gap-3 lg:grid-cols-2" data-testid="alternatives-table">
          <article v-for="(a, i) in build.alternatives" :key="i" class="rf-card flex flex-col gap-3 !p-4" data-testid="alternative-row">
            <div class="flex items-start justify-between gap-3">
              <div>
                <h4 class="text-sm font-semibold">{{ sentence(a.layout) }}, {{ num(a.prop_in, 1) }} in, {{ a.cells }}S</h4>
                <p class="mt-0.5 text-sm text-text">{{ a.motor }}</p>
                <p class="text-xs text-muted">{{ a.battery }}</p>
              </div>
              <button type="button" class="rf-btn shrink-0" :disabled="swapping !== null || !a.selection" @click="useAlternative(a, i)">
                <ArrowLeftRight class="h-4 w-4" aria-hidden="true" />
                {{ swapping === String(i) ? "Re-evaluating" : "Use this" }}
              </button>
            </div>
            <dl class="grid grid-cols-3 gap-x-4 gap-y-3 rounded-lg bg-surface-2 p-3 text-sm">
              <div><dt class="text-xs text-muted">All-up mass</dt><dd class="font-medium tabular-nums">{{ massPrimary(a.auw_g) }}</dd></div>
              <div><dt class="text-xs text-muted">Hover</dt><dd class="font-medium tabular-nums">{{ num(a.hover_min, 1) }} min</dd></div>
              <div><dt class="text-xs text-muted">Range</dt><dd class="font-medium tabular-nums">{{ distancePrimary(a.range_km) }}</dd></div>
              <div><dt class="text-xs text-muted">Thrust-to-weight</dt><dd class="font-medium tabular-nums">{{ ratio(a.twr_derated) }}</dd></div>
              <div><dt class="text-xs text-muted">Aircraft cost</dt><dd class="font-medium capitalize tabular-nums">{{ usd(a.cost_aircraft_usd) }}</dd></div>
              <div><dt class="text-xs text-muted">Confidence</dt><dd class="font-medium tabular-nums">{{ pct(a.confidence) }}</dd></div>
            </dl>
            <p v-if="a.why_not_chosen" class="border-t border-edge pt-3 text-xs leading-relaxed text-muted">{{ noteSentence(a.why_not_chosen) }}</p>
          </article>
        </div>
      </section>
    </template>
  </div>
</template>
