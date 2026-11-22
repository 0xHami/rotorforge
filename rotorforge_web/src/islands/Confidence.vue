<script setup lang="ts">
// Confidence (WEB-006): the score, per-check pass fractions, sigma margins, dominant inputs and the English
// explanation from /explain (the engine's template; the model's text only when every number in it is the build's), its source in words.
import { CircleCheck, CircleX, TriangleAlert } from "lucide-vue-next";
import { computed, onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { checkLabel, inputLabel } from "../lib/labels";
import { useRun } from "../lib/run";
import { isBuild } from "../lib/types";
import { num, pct } from "../lib/units";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);
const build = computed(() => (isBuild(run.result) ? run.result : null));
const conf = computed(() => build.value?.confidence ?? null);

interface Explanation {
  text: string;
  source: string;
  note: string | null;
  provider: string | null;
}
const explanation = ref<Explanation | null>(null);
const explainError = ref<string | null>(null);

onMounted(async () => {
  try {
    explanation.value = await api.get(`/api/builds/${encodeURIComponent(props.run_id)}/explain`);
  } catch (e) {
    explainError.value = errorMessage(e);
  }
});

const checks = computed(() => Object.entries(conf.value?.pass_fraction_by_check ?? {}).sort((a, b) => a[1] - b[1]));

/** Where the explanation came from, in words (WEB-029): the engine's template, or the model named by the API, whose text the
 *  server accepted only when every number in it was in the build (rotorforge_llm/explain.py). */
function sourceWords(e: Explanation): string {
  const who = e.source === "template" ? "Written from the engine's template." : `Written by ${e.provider ?? e.source} from the build's figures; every number in it was checked against the build.`;
  const note = e.note?.trim().replace(/\.$/, "");
  return note ? `${who} ${note.charAt(0).toUpperCase()}${note.slice(1)}.` : who;
}

/** Bar colour by pass fraction: 90 % and above reads as fine, 60 % as a caution, less as a problem. */
function barClass(v: number): string {
  return v >= 0.9 ? "bg-ok" : v >= 0.6 ? "bg-warn" : "bg-danger";
}
</script>

<template>
  <div data-testid="confidence">
    <p v-if="run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run.status === 'error'" class="rf-alert-danger flex items-start gap-2" role="alert">
      <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span>{{ run.error }}</span>
    </p>
    <p v-else-if="!build || !conf" class="text-sm text-muted">This run is a refusal: no confidence was computed.</p>
    <div v-else class="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <section class="rf-card" aria-labelledby="conf-breakdown-title">
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <h3 id="conf-breakdown-title" class="text-base font-semibold">
            Confidence <span class="ml-1 text-2xl tabular-nums text-ink" data-testid="confidence-score">{{ pct(conf.score) }}</span>
          </h3>
          <span class="text-xs text-muted">{{ conf.samples.toLocaleString("en-US") }} simulated variants</span>
        </div>
        <p class="rf-help">Share of variants that met every requirement with its margin, with the catalogue's uncertainty on each input.</p>
        <div class="rf-scroll mt-3">
          <table class="rf-table rf-table-wrap" data-testid="confidence-checks">
            <thead>
              <tr>
                <th scope="col">Check</th>
                <th scope="col">Variants that pass</th>
                <th scope="col" class="text-right">Sigma margin</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="[k, v] in checks" :key="k">
                <th scope="row" :title="k">{{ checkLabel(k) }}</th>
                <td>
                  <div class="flex items-center gap-2">
                    <div class="h-2 w-28 overflow-hidden rounded-full bg-surface-2" aria-hidden="true">
                      <div class="h-2 rounded-full" :class="barClass(v)" :style="{ width: `${Math.round(v * 100)}%` }"></div>
                    </div>
                    <span class="text-xs tabular-nums">{{ pct(v, 1) }}</span>
                  </div>
                </td>
                <td class="text-right text-xs tabular-nums">{{ conf.sigma_margin_by_check[k] === undefined ? "n/a" : num(conf.sigma_margin_by_check[k], 2) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <dl class="mt-3 grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
          <div class="rounded-xl bg-surface-2 p-3.5">
            <dt class="rf-tile-label">Inputs that drive the misses</dt>
            <dd class="mt-1 text-sm break-words text-text" data-testid="dominant-inputs">{{ conf.dominant_inputs.map(inputLabel).join(", ") || "n/a" }}</dd>
          </div>
          <div class="rounded-xl bg-surface-2 p-3.5">
            <dt class="rf-tile-label">Thrust and power correlation</dt>
            <dd class="mt-1 text-sm tabular-nums text-text">{{ num(conf.thrust_power_correlation, 2) }}</dd>
          </div>
          <div class="rounded-xl bg-surface-2 p-3.5 sm:col-span-2">
            <dt class="rf-tile-label">Input uncertainty (relative, one sigma)</dt>
            <dd class="mt-1.5 flex flex-wrap gap-1.5 text-xs">
              <span v-for="(u, k) in conf.inputs_uncertainty" :key="k" class="rf-badge-neutral">{{ inputLabel(String(k)) }} <span class="tabular-nums text-text">{{ pct(u, 0) }}</span></span>
            </dd>
          </div>
        </dl>
        <p class="mt-3 flex flex-wrap gap-2 text-xs">
          <span v-if="conf.flagged" class="rf-badge-warn"><TriangleAlert class="h-4 w-4" aria-hidden="true" />Flagged</span>
          <span v-else class="rf-badge-ok"><CircleCheck class="h-4 w-4" aria-hidden="true" />Not flagged</span>
          <span v-if="conf.refused" class="rf-badge-danger"><CircleX class="h-4 w-4" aria-hidden="true" />Below the refuse threshold</span>
          <span v-else class="rf-badge-neutral">Above the refuse threshold</span>
        </p>
      </section>
      <section class="rf-card" aria-labelledby="conf-explain-title">
        <h3 id="conf-explain-title" class="text-base font-semibold">Explanation</h3>
        <p v-if="explainError" class="rf-alert-danger mt-2 flex items-start gap-2" role="alert">
          <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
          <span>{{ explainError }}</span>
        </p>
        <p v-else-if="!explanation" class="mt-2 text-sm text-muted">Loading</p>
        <template v-else>
          <p class="mt-2 text-sm leading-7" data-testid="explanation">{{ explanation.text }}</p>
          <p class="rf-help mt-3" data-testid="explanation-source">{{ sourceWords(explanation) }}</p>
        </template>
      </section>
    </div>
  </div>
</template>
