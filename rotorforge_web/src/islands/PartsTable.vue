<script setup lang="ts">
// Parts in three buckets (WEB-006, WEB-020): every price with its store link, the listing's retrieval date and
// a stale marker; "unpriced" when there is no listing. Alternatives with "Use this" (WEB-007): the role
// differences against the chosen selection go to POST /api/reevaluate and the page moves to the new run.
import { computed, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { resultUrl } from "../lib/build";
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
  { key: "aircraft", title: "Aircraft", note: "everything that flies, cargo excluded" },
  { key: "ground_kit", title: "Pilot or ground kit", note: "one per operator" },
  { key: "fleet", title: "Fleet", note: "shared across aircraft" },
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
    swapError.value = "this alternative uses the same parts in the same roles; nothing to swap";
    return;
  }
  swapping.value = String(idx);
  try {
    const r = await api.post<RunResult>("/api/reevaluate", { run_id: b.run.run_id, swaps });
    const url = resultUrl(r);
    if (url) location.assign(url);
    else swapError.value = r.ok === false ? r.reason : "the engine returned no run id";
  } catch (e) {
    swapError.value = errorMessage(e);
  } finally {
    swapping.value = null;
  }
}
</script>

<template>
  <div data-testid="parts-table">
    <p v-if="run && run.status === 'loading'" class="text-sm text-slate-500">Loading parts…</p>
    <p v-else-if="run && run.status === 'error'" class="text-sm text-rose-800" role="alert">{{ run.error }}</p>
    <p v-else-if="!build" class="text-sm text-slate-500">This run is a refusal: there is no parts list. The header shows the constraint and what is possible.</p>
    <template v-else>
      <section v-for="bk in BUCKETS" :key="bk.key" class="mb-4" :aria-labelledby="`bucket-${bk.key}`">
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <h3 :id="`bucket-${bk.key}`" class="text-sm font-semibold text-slate-800">
            {{ bk.title }} <span class="font-normal text-slate-500">· {{ bk.note }}</span>
          </h3>
          <span class="text-sm font-semibold" :data-testid="`bucket-total-${bk.key}`">{{ usd(bucketTotal(bk.key)) }}</span>
        </div>
        <p v-if="!partsIn(bk.key).length" class="text-sm text-slate-500">nothing in this bucket</p>
        <div v-else class="rf-scroll mt-1">
          <table class="rf-table" :data-testid="`parts-${bk.key}`">
            <thead>
              <tr>
                <th scope="col">Role</th>
                <th scope="col">Part</th>
                <th scope="col">Qty</th>
                <th scope="col">Unit price</th>
                <th scope="col">Line</th>
                <th scope="col">Reliability</th>
                <th scope="col">Why</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in partsIn(bk.key)" :key="`${p.role}-${p.component_id}`">
                <td class="font-mono text-xs whitespace-nowrap">{{ p.role }}</td>
                <td>
                  <a v-if="!isSpec(p)" :href="`/catalogue/${encodeURIComponent(p.component_id)}`" class="text-sky-800 underline">{{ p.name }}</a>
                  <span v-else>{{ p.name }} <span class="rf-badge bg-amber-100 text-amber-900">specification</span></span>
                  <div class="font-mono text-xs text-slate-500">{{ p.component_id }}</div>
                </td>
                <td class="whitespace-nowrap">{{ num(p.quantity, 1) }}</td>
                <td data-testid="part-price">
                  <template v-if="p.unit_price_usd !== null">
                    <span class="font-semibold">{{ usd(p.unit_price_usd) }}</span>
                    <div class="text-xs text-slate-600">
                      <a v-if="p.url" :href="p.url" target="_blank" rel="noopener noreferrer" class="text-sky-800 underline">{{ p.store ?? "store" }}</a>
                      <span v-else>{{ p.store ?? "store not named" }}</span>
                      <template v-if="p.price_retrieved_at"> · <time :datetime="p.price_retrieved_at">{{ p.price_retrieved_at }}</time></template>
                      <span v-if="p.price_stale" class="rf-badge ml-1 bg-rose-100 text-rose-900" data-testid="price-stale" title="not seen for two refresh cycles">stale</span>
                    </div>
                  </template>
                  <span v-else class="text-slate-500 italic">unpriced</span>
                </td>
                <td class="whitespace-nowrap">{{ usd(p.line_usd) }}</td>
                <td class="whitespace-nowrap">{{ p.reliability === null ? "n/a" : num(p.reliability, 2) }}</td>
                <td class="max-w-xs text-xs text-slate-600">{{ p.why ?? "" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section v-if="showAlternatives" aria-labelledby="alternatives-title" class="mt-6">
        <h3 id="alternatives-title" class="text-sm font-semibold text-slate-800">Alternatives the search considered</h3>
        <p class="rf-help">"Use this" swaps the differing parts into this build and re-evaluates everything; nothing is searched again. A swap the numbers do not support comes back as a refusal.</p>
        <p v-if="swapError" class="mt-1 rounded-md border border-rose-300 bg-rose-50 p-2 text-sm text-rose-900" role="alert" data-testid="swap-error">{{ swapError }}</p>
        <p v-if="!build.alternatives.length" class="mt-1 text-sm text-slate-500">no alternatives were kept for this run</p>
        <div v-else class="rf-scroll mt-1">
          <table class="rf-table" data-testid="alternatives-table">
            <thead>
              <tr>
                <th scope="col">Layout</th>
                <th scope="col">Motor</th>
                <th scope="col">Battery</th>
                <th scope="col">AUW</th>
                <th scope="col">Hover</th>
                <th scope="col">Range</th>
                <th scope="col">TWR</th>
                <th scope="col">Aircraft</th>
                <th scope="col">Confidence</th>
                <th scope="col">Why not chosen</th>
                <th scope="col"><span class="sr-only">Action</span></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(a, i) in build.alternatives" :key="i" data-testid="alternative-row">
                <td class="whitespace-nowrap">{{ a.layout }} {{ num(a.prop_in, 1) }} in {{ a.cells }}S</td>
                <td>{{ a.motor }}</td>
                <td>{{ a.battery }}</td>
                <td class="whitespace-nowrap">{{ massPrimary(a.auw_g) }}</td>
                <td class="whitespace-nowrap">{{ num(a.hover_min, 1) }} min</td>
                <td class="whitespace-nowrap">{{ distancePrimary(a.range_km) }}</td>
                <td>{{ ratio(a.twr_derated) }}</td>
                <td class="whitespace-nowrap">{{ usd(a.cost_aircraft_usd) }}</td>
                <td>{{ pct(a.confidence) }}</td>
                <td class="text-xs text-slate-600">{{ a.why_not_chosen ?? "" }}</td>
                <td>
                  <button type="button" class="rf-btn whitespace-nowrap" :disabled="swapping !== null || !a.selection" @click="useAlternative(a, i)">
                    {{ swapping === String(i) ? "Re-evaluating…" : "Use this" }}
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
