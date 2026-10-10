<script setup lang="ts">
// Parts in three buckets (WEB-006, WEB-020): every price with its store link, the listing's retrieval date and
// a stale marker; "unpriced" when there is no listing. Alternatives with "Use this" (WEB-007): the role
// differences against the chosen selection go to POST /api/reevaluate and the page moves to the new run.
// Machine words the tests read ("unpriced", "stale") stay in the DOM and are capitalised by CSS only.
import { ArrowLeftRight, ExternalLink, TriangleAlert } from "lucide-vue-next";
import { computed, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { resultUrl } from "../lib/build";
import { sentence } from "../lib/labels";
import { useRun } from "../lib/run";
import { isBuild, type Build, type BuildSummary, type Part, type RunResult } from "../lib/types";
import { distancePrimary, massPrimary, num, pct, ratio, usd } from "../lib/units";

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

function bucketTotal(bucket: string): number | null {
  const b = build.value;
  if (!b) return null;
  return bucket === "aircraft" ? b.cost_aircraft_usd : bucket === "ground_kit" ? b.cost_ground_kit_usd : b.cost_fleet_usd;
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
      <section v-for="bk in BUCKETS" :key="bk.key" class="mb-5" :aria-labelledby="`bucket-${bk.key}`">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 :id="`bucket-${bk.key}`" class="text-sm font-semibold">{{ bk.title }}</h3>
            <p class="text-xs text-muted">{{ bk.note }}</p>
          </div>
          <span class="text-sm font-semibold text-ink capitalize" :data-testid="`bucket-total-${bk.key}`">{{ usd(bucketTotal(bk.key)) }}</span>
        </div>
        <p v-if="!partsIn(bk.key).length" class="mt-2 text-sm text-muted">Nothing in this bucket.</p>
        <div v-else class="rf-scroll mt-2">
          <table class="rf-table" :data-testid="`parts-${bk.key}`">
            <thead>
              <tr>
                <th scope="col">Role</th>
                <th scope="col">Part</th>
                <th scope="col">Quantity</th>
                <th scope="col">Unit price</th>
                <th scope="col">Line total</th>
                <th scope="col">Reliability</th>
                <th scope="col">Why chosen</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in partsIn(bk.key)" :key="`${p.role}-${p.component_id}`">
                <td class="font-mono text-xs">{{ p.role }}</td>
                <td>
                  <a v-if="!isSpec(p)" :href="`/catalogue/${encodeURIComponent(p.component_id)}`" class="rf-link">{{ p.name }}</a>
                  <template v-else>
                    <span>{{ p.name }}</span>
                    <span class="rf-badge-warn ml-1">Specification</span>
                  </template>
                  <div class="font-mono text-xs text-faint">{{ p.component_id }}</div>
                </td>
                <td>{{ num(p.quantity, 1) }}</td>
                <td data-testid="part-price">
                  <template v-if="p.unit_price_usd !== null">
                    <span class="font-semibold text-ink">{{ usd(p.unit_price_usd) }}</span>
                    <div class="mt-0.5 flex items-center gap-2 text-xs text-muted">
                      <a v-if="p.url" :href="p.url" target="_blank" rel="noopener noreferrer" class="rf-link inline-flex items-center gap-1">{{ p.store ?? "Store" }}<ExternalLink class="h-4 w-4" aria-hidden="true" /></a>
                      <span v-else>{{ p.store ?? "Store not named" }}</span>
                      <time v-if="p.price_retrieved_at" :datetime="p.price_retrieved_at">{{ p.price_retrieved_at }}</time>
                      <span v-if="p.price_stale" class="rf-badge-danger capitalize" data-testid="price-stale" title="Not seen for two refresh cycles"><TriangleAlert class="h-4 w-4" aria-hidden="true" />stale</span>
                    </div>
                  </template>
                  <span v-else class="text-muted italic">Unpriced</span>
                </td>
                <td class="capitalize">{{ usd(p.line_usd) }}</td>
                <td>{{ p.reliability === null ? "n/a" : num(p.reliability, 2) }}</td>
                <td class="text-xs text-muted">
                  <div class="max-w-xs whitespace-normal">{{ p.why ? sentence(p.why) : "n/a" }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section v-if="showAlternatives" aria-labelledby="alternatives-title" class="mt-6">
        <h3 id="alternatives-title" class="text-sm font-semibold">Alternatives the search considered</h3>
        <p class="rf-help">"Use this" swaps the differing parts into this build and re-evaluates everything; nothing is searched again. A swap the numbers do not support comes back as a refusal.</p>
        <p v-if="swapError" class="rf-alert-danger mt-2" role="alert" data-testid="swap-error">{{ swapError }}</p>
        <p v-if="!build.alternatives.length" class="mt-2 text-sm text-muted">No alternatives were kept for this run.</p>
        <div v-else class="rf-scroll mt-2">
          <table class="rf-table" data-testid="alternatives-table">
            <thead>
              <tr>
                <th scope="col">Layout</th>
                <th scope="col">Motor</th>
                <th scope="col">Battery</th>
                <th scope="col">All-up mass</th>
                <th scope="col">Hover</th>
                <th scope="col">Range</th>
                <th scope="col">Thrust-to-weight</th>
                <th scope="col">Aircraft cost</th>
                <th scope="col">Confidence</th>
                <th scope="col">Why not chosen</th>
                <th scope="col"><span class="sr-only">Action</span></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(a, i) in build.alternatives" :key="i" data-testid="alternative-row">
                <td>{{ sentence(a.layout) }}, {{ num(a.prop_in, 1) }} in, {{ a.cells }}S</td>
                <td>{{ a.motor }}</td>
                <td>{{ a.battery }}</td>
                <td>{{ massPrimary(a.auw_g) }}</td>
                <td>{{ num(a.hover_min, 1) }} min</td>
                <td>{{ distancePrimary(a.range_km) }}</td>
                <td>{{ ratio(a.twr_derated) }}</td>
                <td class="capitalize">{{ usd(a.cost_aircraft_usd) }}</td>
                <td>{{ pct(a.confidence) }}</td>
                <td class="text-xs text-muted">
                  <div class="max-w-xs whitespace-normal">{{ a.why_not_chosen ? sentence(a.why_not_chosen) : "n/a" }}</div>
                </td>
                <td>
                  <button type="button" class="rf-btn" :disabled="swapping !== null || !a.selection" @click="useAlternative(a, i)">
                    <ArrowLeftRight class="h-4 w-4" aria-hidden="true" />
                    {{ swapping === String(i) ? "Re-evaluating" : "Use this" }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>
