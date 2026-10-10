<script setup lang="ts">
// Confidence (WEB-006): the score, per-check pass fractions, sigma margins, dominant inputs and the English
// explanation from /explain (deterministic template; the LLM layer may replace it later, never the numbers).
import { computed, onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { useRun } from "../lib/run";
import { isBuild } from "../lib/types";
import { num, pct } from "../lib/units";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);
const build = computed(() => (isBuild(run.result) ? run.result : null));
const conf = computed(() => build.value?.confidence ?? null);

const explanation = ref<{ text: string; source: string; note: string | null } | null>(null);
const explainError = ref<string | null>(null);

onMounted(async () => {
  try {
    explanation.value = await api.get(`/api/builds/${encodeURIComponent(props.run_id)}/explain`);
  } catch (e) {
    explainError.value = errorMessage(e);
  }
});

const checks = computed(() => Object.entries(conf.value?.pass_fraction_by_check ?? {}).sort((a, b) => a[1] - b[1]));
</script>

<template>
  <div data-testid="confidence">
    <p v-if="run.status === 'loading'" class="text-sm text-slate-500">Loading confidence…</p>
    <p v-else-if="run.status === 'error'" class="text-sm text-rose-800" role="alert">{{ run.error }}</p>
    <p v-else-if="!build || !conf" class="text-sm text-slate-500">This run is a refusal: no confidence was computed.</p>
    <div v-else class="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <section aria-labelledby="conf-breakdown-title">
        <h3 id="conf-breakdown-title" class="text-sm font-semibold text-slate-800">
          Confidence <span class="font-mono" data-testid="confidence-score">{{ pct(conf.score) }}</span>
          <span class="font-normal text-slate-500"> · {{ conf.samples.toLocaleString("en-US") }} simulated variants</span>
        </h3>
        <p class="rf-help">Share of variants that met every requirement with its margin, with the catalogue's uncertainty on each input.</p>
        <div class="rf-scroll mt-2">
          <table class="rf-table" data-testid="confidence-checks">
            <thead>
              <tr>
                <th scope="col">Check</th>
                <th scope="col">Pass fraction</th>
                <th scope="col">Sigma margin</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="[k, v] in checks" :key="k">
                <th scope="row" class="text-left font-mono text-xs font-normal">{{ k }}</th>
                <td>
                  <div class="flex items-center gap-2">
                    <div class="h-2 w-28 rounded bg-slate-200" aria-hidden="true">
                      <div class="h-2 rounded" :class="v >= 0.9 ? 'bg-emerald-500' : v >= 0.6 ? 'bg-amber-400' : 'bg-rose-500'" :style="{ width: `${Math.round(v * 100)}%` }"></div>
                    </div>
                    <span class="font-mono text-xs">{{ pct(v, 1) }}</span>
                  </div>
                </td>
                <td class="font-mono text-xs">{{ conf.sigma_margin_by_check[k] === undefined ? "n/a" : `${num(conf.sigma_margin_by_check[k], 2)} σ` }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <dl class="mt-3 grid grid-cols-1 gap-2 text-sm sm:grid-cols-2">
          <div>
            <dt class="rf-tile-label">Dominant inputs</dt>
            <dd class="font-mono text-xs" data-testid="dominant-inputs">{{ conf.dominant_inputs.join(", ") || "n/a" }}</dd>
          </div>
          <div>
            <dt class="rf-tile-label">Thrust / power correlation</dt>
            <dd class="font-mono text-xs">{{ num(conf.thrust_power_correlation, 2) }}</dd>
          </div>
          <div class="sm:col-span-2">
            <dt class="rf-tile-label">Input uncertainty (relative 1 σ)</dt>
            <dd class="font-mono text-xs">
              <span v-for="(u, k) in conf.inputs_uncertainty" :key="k" class="mr-2 inline-block">{{ k }} {{ pct(u, 0) }}</span>
            </dd>
          </div>
        </dl>
        <p class="mt-2 flex gap-2 text-xs">
          <span class="rf-badge" :class="conf.flagged ? 'bg-amber-100 text-amber-900' : 'bg-emerald-100 text-emerald-900'">{{ conf.flagged ? "flagged" : "not flagged" }}</span>
          <span class="rf-badge" :class="conf.refused ? 'bg-rose-100 text-rose-900' : 'bg-slate-100 text-slate-800'">{{ conf.refused ? "below the refuse threshold" : "above the refuse threshold" }}</span>
        </p>
      </section>
      <section aria-labelledby="conf-explain-title">
        <h3 id="conf-explain-title" class="text-sm font-semibold text-slate-800">Explanation</h3>
        <p v-if="explainError" class="text-sm text-rose-800" role="alert">{{ explainError }}</p>
        <p v-else-if="!explanation" class="text-sm text-slate-500">Loading the explanation…</p>
        <template v-else>
          <p class="mt-1 text-sm leading-relaxed text-slate-800" data-testid="explanation">{{ explanation.text }}</p>
          <p class="rf-help mt-2">source: {{ explanation.source }}<template v-if="explanation.note"> · {{ explanation.note }}</template></p>
        </template>
      </section>
    </div>
  </div>
</template>
