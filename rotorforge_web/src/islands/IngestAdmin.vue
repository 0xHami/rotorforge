<script setup lang="ts">
// Ingest admin (WEB-012): the held candidates with the reasons they are held, candidate upload (a JSON file or
// pasted JSON as the ingest CLI writes it), and the promote button; catalogue stats beside it.
import { ChevronDown, ChevronRight, CircleCheck, CircleX, Database, Upload } from "lucide-vue-next";
import { onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { catalogueKindLabel, sentence } from "../lib/labels";

interface Held {
  id: number;
  component_id: string | null;
  state: string;
  validation: { findings?: Array<{ severity: string; check: string; detail: string }>; unsourced_fields?: string[]; sourced?: boolean } | null;
  record: Record<string, unknown>;
}

interface Report {
  accepted: number;
  held: number;
  rejected: number;
  items: Array<{ id: string | null; state: string; reason?: string; unsourced_fields?: string[]; errors?: Array<{ check: string; detail: string }> }>;
}

interface Stats {
  components: number;
  sources: number;
  listings: number;
  catalogue_kind: string;
  hash: string;
  by_category: Record<string, { total: number; sourced: number }>;
  listing_freshness: { oldest: string | null; newest: string | null };
}

const held = ref<Held[]>([]);
const stats = ref<Stats | null>(null);
const jsonText = ref("");
const report = ref<Report | null>(null);
const promoteResult = ref<Record<string, unknown> | null>(null);
const error = ref<string | null>(null);
const busy = ref(false);

async function loadHeld() {
  held.value = await api.get<Held[]>("/api/ingest/held");
}

async function loadStats() {
  stats.value = await api.get<Stats>("/api/stats");
}

onMounted(async () => {
  try {
    await Promise.all([loadHeld(), loadStats()]);
  } catch (e) {
    error.value = errorMessage(e);
  }
});

function onFile(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (!file) return;
  file.text().then((t) => (jsonText.value = t));
}

async function upload() {
  error.value = null;
  report.value = null;
  let payload: unknown;
  try {
    payload = JSON.parse(jsonText.value);
  } catch {
    error.value = "The candidate text is not valid JSON";
    return;
  }
  busy.value = true;
  try {
    report.value = await api.post<Report>("/api/ingest/candidates", payload);
    await Promise.all([loadHeld(), loadStats()]);
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    busy.value = false;
  }
}

async function promote() {
  error.value = null;
  busy.value = true;
  try {
    promoteResult.value = await api.post<Record<string, unknown>>("/api/ingest/promote", {});
    await Promise.all([loadHeld(), loadStats()]);
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    busy.value = false;
  }
}

/** Why a candidate is held, in the engine's words: failed checks, then the provenance gate, else the state. */
function reasons(h: Held): string[] {
  const out: string[] = [];
  const v = h.validation ?? {};
  for (const f of v.findings ?? []) if (f.severity === "error") out.push(`${f.check}: ${f.detail}`);
  if (v.unsourced_fields?.length) out.push(`Held as unsourced: no provenance for ${v.unsourced_fields.join(", ")}`);
  else if (v.sourced === false) out.push("Held as unsourced: the record does not pass the provenance gate");
  if (!out.length) out.push(`State: ${h.state}`);
  return out;
}

/** A category key such as flight_controller shown as "Flight controller". */
function categoryLabel(c: string): string {
  return sentence(c.replace(/_/g, " "));
}

function stateClass(state: string): string {
  if (state === "new" || state === "queued" || state === "accepted") return "rf-badge-ok";
  if (state === "held") return "rf-badge-warn";
  return "rf-badge-danger";
}

/** The details a validation report item carries besides its state and id, one clause each. */
function itemDetails(it: Report["items"][number]): string[] {
  const out: string[] = [];
  if (it.reason) out.push(sentence(it.reason));
  if (it.unsourced_fields?.length) out.push(`Unsourced fields: ${it.unsourced_fields.join(", ")}`);
  for (const e of it.errors ?? []) out.push(`${e.check}: ${e.detail}`);
  return out;
}
</script>

<template>
  <div data-testid="ingest-admin" class="space-y-4">
    <p v-if="error" class="rf-alert-danger flex items-start gap-2" role="alert" data-testid="ingest-error">
      <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span>{{ error }}</span>
    </p>

    <section class="rf-card" aria-labelledby="ingest-stats-title">
      <h3 id="ingest-stats-title" class="text-sm font-semibold">Catalogue statistics</h3>
      <p v-if="!stats" class="mt-2 text-sm text-muted">Loading</p>
      <template v-else>
        <dl class="mt-3 grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4" data-testid="ingest-stats">
          <div class="rounded-lg bg-surface-2 p-3">
            <dt class="rf-tile-label">Catalogue</dt>
            <dd class="mt-1 font-semibold">{{ catalogueKindLabel(stats.catalogue_kind) }}</dd>
            <dd class="font-mono text-xs text-muted break-all">{{ stats.hash }}</dd>
          </div>
          <div class="rounded-lg bg-surface-2 p-3">
            <dt class="rf-tile-label">Components</dt>
            <dd class="mt-1 font-semibold">{{ stats.components }}</dd>
          </div>
          <div class="rounded-lg bg-surface-2 p-3">
            <dt class="rf-tile-label">Listings</dt>
            <dd class="mt-1 font-semibold">{{ stats.listings }}</dd>
            <dd v-if="stats.listing_freshness.newest" class="text-xs text-muted">Retrieved {{ stats.listing_freshness.oldest }} to {{ stats.listing_freshness.newest }}</dd>
            <dd v-else class="text-xs text-muted">No listing dates</dd>
          </div>
          <div class="rounded-lg bg-surface-2 p-3">
            <dt class="rf-tile-label">Sources</dt>
            <dd class="mt-1 font-semibold">{{ stats.sources }}</dd>
          </div>
        </dl>
        <h4 class="mt-4 text-xs font-semibold">Sourced components by category</h4>
        <ul class="mt-2 flex flex-wrap gap-2 text-xs">
          <li v-for="(v, k) in stats.by_category" :key="k" class="rounded-md bg-surface-2 px-2.5 py-1">
            <span class="font-medium">{{ categoryLabel(k) }}</span> <span class="text-muted">{{ v.sourced }} of {{ v.total }}</span>
          </li>
        </ul>
      </template>
    </section>

    <section class="rf-card" aria-labelledby="ingest-upload-title">
      <h3 id="ingest-upload-title" class="text-sm font-semibold">Upload candidates</h3>
      <p class="rf-help">
        A list of component records, or <code class="font-mono">{"source": {...}, "components": [...]}</code> as the ingest CLI writes it. Each record is
        validated; sourced records are queued, the rest are held with their reasons.
      </p>
      <div class="mt-3 grid grid-cols-1 gap-4">
        <div>
          <label for="ingest-file" class="rf-label">Candidate file (JSON)</label>
          <input
            id="ingest-file"
            type="file"
            accept="application/json,.json"
            class="mt-1 block w-full text-sm text-muted file:mr-3 file:rounded-lg file:border file:border-edge file:bg-surface file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-text hover:file:bg-surface-2"
            @change="onFile"
          />
        </div>
        <div>
          <label for="ingest-json" class="rf-label">Candidate JSON</label>
          <textarea id="ingest-json" class="rf-input mt-1 font-mono text-xs" rows="8" v-model="jsonText" placeholder='{"source": {...}, "components": [...]}'></textarea>
        </div>
        <div class="flex flex-wrap gap-2">
          <button type="button" class="rf-btn-primary" :disabled="busy || !jsonText.trim()" data-testid="ingest-upload" @click="upload">
            <Upload class="h-4 w-4" aria-hidden="true" />Upload
          </button>
          <button type="button" class="rf-btn" :disabled="busy" data-testid="ingest-promote" @click="promote">
            <Database class="h-4 w-4" aria-hidden="true" />Promote queued candidates
          </button>
        </div>
      </div>
      <div v-if="report" class="rf-alert-info mt-4" role="status" data-testid="ingest-report">
        <p class="font-medium">Validation report: accepted {{ report.accepted }}, held {{ report.held }}, rejected {{ report.rejected }}</p>
        <ul class="mt-2 space-y-1.5 text-xs">
          <li v-for="(it, i) in report.items" :key="i" class="flex flex-wrap items-start gap-x-2 gap-y-1">
            <span :class="stateClass(it.state)">{{ sentence(it.state) }}</span>
            <span class="font-mono">{{ it.id ?? "No id" }}</span>
            <span v-if="itemDetails(it).length" class="basis-full text-muted sm:basis-auto">{{ itemDetails(it).join("; ") }}</span>
          </li>
        </ul>
      </div>
      <div v-if="promoteResult" class="mt-4 rounded-lg border border-ok/45 bg-ok-soft px-3.5 py-3 text-sm" role="status" data-testid="promote-result">
        <p class="flex items-start gap-2">
          <CircleCheck class="mt-0.5 h-4 w-4 shrink-0 text-ok" aria-hidden="true" />
          <span>
            <strong class="font-semibold">Promoted.</strong> Added to the live catalogue: <span class="font-semibold" data-testid="promote-added">{{ promoteResult.added_to_live_catalogue }}</span>. The
            catalogue hash is now <code class="font-mono text-xs break-all">{{ promoteResult.catalogue_hash }}</code>.
          </span>
        </p>
        <details class="group mt-2 text-xs">
          <summary class="flex cursor-pointer list-none items-center gap-1 font-medium text-muted hover:text-text [&::-webkit-details-marker]:hidden">
            <ChevronRight class="h-4 w-4 group-open:hidden" aria-hidden="true" />
            <ChevronDown class="hidden h-4 w-4 group-open:block" aria-hidden="true" />
            Full response
          </summary>
          <pre class="rf-scroll mt-2 bg-surface p-2 font-mono text-text">{{ JSON.stringify(promoteResult, null, 1) }}</pre>
        </details>
      </div>
    </section>

    <section class="rf-card" aria-labelledby="ingest-held-title">
      <h3 id="ingest-held-title" class="text-sm font-semibold">Held candidates <span class="font-normal text-muted">({{ held.length }})</span></h3>
      <p v-if="!held.length" class="mt-2 flex items-center gap-2 text-sm text-muted" data-testid="held-empty">
        <CircleCheck class="h-4 w-4 shrink-0 text-ok" aria-hidden="true" />
        <span>Nothing is held</span>
      </p>
      <div v-else class="rf-scroll mt-3">
        <table class="rf-table" data-testid="held-table">
          <thead>
            <tr>
              <th scope="col">Component</th>
              <th scope="col">State</th>
              <th scope="col">Why it is held</th>
              <th scope="col">Record</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="h in held" :key="h.id">
              <td class="font-mono text-xs">
                {{ h.component_id ?? "No id" }}
                <div class="text-muted">{{ h.record?.name }}</div>
              </td>
              <td><span :class="stateClass(h.state)">{{ sentence(h.state) }}</span></td>
              <td class="min-w-64 text-xs whitespace-normal">
                <ul class="list-inside list-disc space-y-0.5">
                  <li v-for="r in reasons(h)" :key="r">{{ r }}</li>
                </ul>
              </td>
              <td>
                <details class="group text-xs">
                  <summary class="flex cursor-pointer list-none items-center gap-1 font-medium text-muted hover:text-text [&::-webkit-details-marker]:hidden">
                    <ChevronRight class="h-4 w-4 group-open:hidden" aria-hidden="true" />
                    <ChevronDown class="hidden h-4 w-4 group-open:block" aria-hidden="true" />
                    Show the record
                  </summary>
                  <pre class="rf-scroll mt-2 max-h-64 bg-surface-2 p-2 font-mono">{{ JSON.stringify(h.record, null, 1) }}</pre>
                </details>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
