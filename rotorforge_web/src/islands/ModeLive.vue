<script setup lang="ts">
// Mode 2 (WEB-004): the form bound to /ws/live. Every change (debounced 200 ms) sends the partial set with a
// seq; the feasibility banner shows what the catalogue and physics allow right now; when nothing is missing the
// result preview updates live; a refusal shows constraint / asked / possible / what to relax and the user cannot
// open a result past it. Fields the engine cannot satisfy are highlighted with the possible value.
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";

import RefusalBanner from "../components/RefusalBanner.vue";
import ResultTiles from "../components/ResultTiles.vue";
import { errorMessage } from "../lib/api";
import { invalidFromRefusal, marginsErrorFrom, resultUrl } from "../lib/build";
import { LIFETIME_FIELDS, MARGIN_FIELDS, cleanFields, loadRequirementSchema, type RequirementSchema } from "../lib/schema";
import type { Build, Feasibility, Refusal, RunResult } from "../lib/types";
import { massPrimary, distancePrimary, minutes, num, usd } from "../lib/units";
import { LiveSocket, debounce } from "../lib/ws";
import LifetimePanel from "./LifetimePanel.vue";
import MarginsPanel from "./MarginsPanel.vue";
import PartsTable from "./PartsTable.vue";
import RequirementForm from "./RequirementForm.vue";

const schema = ref<RequirementSchema | null>(null);
const error = ref<string | null>(null);
const fields = reactive<Record<string, unknown>>({});
const feasibility = ref<Feasibility | null>(null);
const result = ref<RunResult | null>(null);
const invalidErrors = ref<string[]>([]);
const pending = ref(false);
const sentSeq = ref(0);
const answeredSeq = ref(0);

const socket = new LiveSocket();
const state = socket.state;

const refusal = computed<Refusal | null>(() => (result.value && result.value.ok === false ? result.value : null));
const build = computed<Build | null>(() => (result.value && result.value.ok === true ? result.value : null));
const marginsError = computed(() => marginsErrorFrom(result.value, feasibility.value));
const invalid = computed(() => invalidFromRefusal(refusal.value && !marginsError.value ? refusal.value : null));
const derived = computed(() => result.value?.margins?.derived ?? null);
const exclude = [...LIFETIME_FIELDS, ...MARGIN_FIELDS];
const resultLink = computed(() => (build.value ? resultUrl(build.value) : null));
const stateText = computed(() => (state.value === "open" ? "live" : state.value === "connecting" ? "connecting…" : "reconnecting…"));

const send = debounce(() => {
  pending.value = true;
  sentSeq.value = socket.sendFields(cleanFields(fields));
}, 200);

onMounted(async () => {
  try {
    schema.value = await loadRequirementSchema();
  } catch (e) {
    error.value = errorMessage(e);
  }
  socket.onMessage((m) => {
    if (m.seq < sentSeq.value) return; // stale: a newer message is on its way
    answeredSeq.value = m.seq;
    if (m.type === "feasibility") {
      feasibility.value = m.data as unknown as Feasibility;
      invalidErrors.value = [];
      // a result follows only when nothing is missing; clear the old one so the preview never lies
      if ((feasibility.value.missing_fields ?? []).length) {
        result.value = null;
        pending.value = false;
      }
    } else if (m.type === "result") {
      result.value = m.data as unknown as RunResult;
      pending.value = false;
    } else if (m.type === "invalid") {
      invalidErrors.value = (m.errors as Array<{ loc?: unknown[]; msg?: string }>).map((e) =>
        `${Array.isArray(e.loc) ? e.loc.join(".") : ""}${e.loc ? ": " : ""}${e.msg ?? JSON.stringify(e)}`,
      );
      result.value = null;
      pending.value = false;
    }
  });
  socket.connect();
  send();
});

onBeforeUnmount(() => socket.close());

watch(fields, () => send(), { deep: true });

function rerunUnder(profile: string) {
  fields.margin_profile = profile;
}

const propSizes = computed(() => (feasibility.value?.feasible_prop_sizes_in ?? []).map((p) => num(p, 1)).join(", "));
</script>

<template>
  <div class="space-y-4" data-testid="mode-live">
    <div class="rf-card" role="status" aria-live="polite" data-testid="feasibility-banner">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold text-slate-800">Feasibility for the current inputs</h3>
        <span class="text-xs text-slate-500" data-testid="live-state">
          <span class="inline-block h-2 w-2 rounded-full align-middle" :class="state === 'open' ? 'bg-emerald-500' : 'bg-amber-400'" aria-hidden="true"></span>
          {{ stateText }}<template v-if="pending"> · computing…</template>
        </span>
      </div>
      <template v-if="feasibility">
        <dl class="mt-2 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
          <div>
            <dt class="rf-tile-label">Max payload</dt>
            <dd class="font-semibold" data-testid="feas-max-payload">{{ feasibility.max_payload_g === null ? "n/a" : massPrimary(feasibility.max_payload_g) }}</dd>
          </div>
          <div>
            <dt class="rf-tile-label">Max range</dt>
            <dd class="font-semibold">{{ feasibility.max_range_km === null ? "n/a" : distancePrimary(feasibility.max_range_km) }}</dd>
          </div>
          <div>
            <dt class="rf-tile-label">Max endurance</dt>
            <dd class="font-semibold">{{ feasibility.max_endurance_min === null ? "n/a" : minutes(feasibility.max_endurance_min) }}</dd>
          </div>
          <div>
            <dt class="rf-tile-label">From</dt>
            <dd class="font-semibold">{{ feasibility.min_cost_usd === null ? "n/a" : usd(feasibility.min_cost_usd) }}</dd>
          </div>
        </dl>
        <p class="mt-2 text-xs text-slate-600">
          <template v-if="feasibility.feasible_layouts.length">layouts: {{ feasibility.feasible_layouts.join(", ") }}</template>
          <template v-if="propSizes"> · propellers: {{ propSizes }} in</template>
        </p>
        <p v-if="feasibility.missing_fields.length" class="mt-1 text-sm text-amber-900" data-testid="feas-missing">
          Still needed before a build can run: <span class="font-mono">{{ feasibility.missing_fields.join(", ") }}</span>
        </p>
        <ul v-if="feasibility.notes.length" class="mt-1 list-inside list-disc text-xs text-slate-600">
          <li v-for="n in feasibility.notes" :key="n">{{ n }}</li>
        </ul>
      </template>
      <p v-else class="mt-1 text-sm text-slate-500">Waiting for the first answer from the engine…</p>
      <ul v-if="invalidErrors.length" class="mt-2 list-inside list-disc text-sm text-rose-800" role="alert" data-testid="live-invalid">
        <li v-for="e in invalidErrors" :key="e">{{ e }}</li>
      </ul>
    </div>

    <RefusalBanner v-if="refusal && !marginsError" :refusal="refusal" :can-rerun="true" @rerun="rerunUnder" />

    <section v-if="build" class="rf-card" aria-labelledby="live-preview-title" data-testid="live-preview">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 id="live-preview-title" class="text-sm font-semibold text-slate-800">Live result</h3>
        <a v-if="resultLink" :href="resultLink" class="rf-btn-primary" data-testid="open-result">Open full result</a>
      </div>
      <ResultTiles class="mt-2" :build="build" compact />
      <p v-if="build.warnings.length" class="mt-2 text-xs text-amber-900">{{ build.warnings[0] }}</p>
      <details class="mt-2">
        <summary class="cursor-pointer text-sm text-slate-700">Parts</summary>
        <PartsTable :build="build" :show-alternatives="false" />
      </details>
    </section>

    <p v-if="error" class="rounded-md border border-rose-300 bg-rose-50 p-3 text-sm text-rose-900" role="alert">{{ error }}</p>
    <p v-if="!schema && !error" class="text-sm text-slate-500">Loading the requirement schema…</p>
    <template v-else-if="schema">
      <RequirementForm :fields="fields" :schema="schema" :exclude="exclude" :invalid="invalid" id-prefix="m2" />
      <LifetimePanel :fields="fields" :schema="schema" :derived="derived" id-prefix="m2" />
      <MarginsPanel :fields="fields" :inline-error="marginsError" id-prefix="m2" />
    </template>
  </div>
</template>
