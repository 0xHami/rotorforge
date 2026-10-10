<script setup lang="ts">
// Ingest admin (WEB-012): the held candidates with the reasons they are held, candidate upload (a JSON file or
// pasted JSON as the ingest CLI writes it), and the promote button; catalogue stats beside it.
import { onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";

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
    error.value = "the candidate text is not valid JSON";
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

function reasons(h: Held): string[] {
  const out: string[] = [];
  const v = h.validation ?? {};
  for (const f of v.findings ?? []) if (f.severity === "error") out.push(`${f.check}: ${f.detail}`);
  if (v.unsourced_fields?.length) out.push(`unsourced fields: ${v.unsourced_fields.join(", ")}`);
  if (!out.length) out.push(`state ${h.state}`);
  return out;
}
</script>

<template>
  <div data-testid="ingest-admin" class="space-y-4">
    <p v-if="error" class="rounded-md border border-rose-300 bg-rose-50 p-3 text-sm text-rose-900" role="alert" data-testid="ingest-error">{{ error }}</p>

    <section class="rf-card" aria-labelledby="ingest-stats-title">
      <h3 id="ingest-stats-title" class="text-sm font-semibold text-slate-800">Catalogue stats</h3>
      <p v-if="!stats" class="text-sm text-slate-500">Loading…</p>
      <template v-else>
        <dl class="mt-1 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4" data-testid="ingest-stats">
          <div>
            <dt class="rf-tile-label">Catalogue</dt>
            <dd class="font-semibold">{{ stats.catalogue_kind.replace("_", " ") }} <span class="font-mono text-xs font-normal">{{ stats.hash }}</span></dd>
          </div>
          <div>
            <dt class="rf-tile-label">Components</dt>
            <dd class="font-semibold">{{ stats.components }}</dd>
          </div>
          <div>
            <dt class="rf-tile-label">Listings</dt>
            <dd class="font-semibold">{{ stats.listings }} <span class="text-xs font-normal text-slate-600">{{ stats.listing_freshness.oldest }} to {{ stats.listing_freshness.newest }}</span></dd>
          </div>
          <div>
            <dt class="rf-tile-label">Sources</dt>
            <dd class="font-semibold">{{ stats.sources }}</dd>
          </div>
        </dl>
        <p class="mt-2 text-xs text-slate-600">
          <span v-for="(v, k) in stats.by_category" :key="k" class="mr-2 inline-block">{{ k }} {{ v.sourced }}/{{ v.total }}</span>
        </p>
      </template>
    </section>

    <section class="rf-card" aria-labelledby="ingest-upload-title">
      <h3 id="ingest-upload-title" class="text-sm font-semibold text-slate-800">Upload candidates</h3>
      <p class="rf-help">A list of component records, or {"source": {...}, "components": [...]} as the ingest CLI writes. Each record is validated; sourced ones are queued, the rest held with reasons.</p>
      <div class="mt-2 grid grid-cols-1 gap-3">
        <div>
          <label for="ingest-file" class="rf-label">Candidate file (JSON)</label>
          <input id="ingest-file" type="file" accept="application/json,.json" class="block text-sm" @change="onFile" />
        </div>
        <div>
          <label for="ingest-json" class="rf-label">Candidate JSON</label>
          <textarea id="ingest-json" class="rf-input font-mono text-xs" rows="8" v-model="jsonText" placeholder='{"source": {...}, "components": [...]}'></textarea>
        </div>
        <div class="flex flex-wrap gap-2">
          <button type="button" class="rf-btn-primary" :disabled="busy || !jsonText.trim()" data-testid="ingest-upload" @click="upload">Upload</button>
          <button type="button" class="rf-btn" :disabled="busy" data-testid="ingest-promote" @click="promote">Promote queued candidates</button>
        </div>
      </div>
      <div v-if="report" class="mt-3 rounded-md border border-slate-200 bg-slate-50 p-2 text-sm" role="status" data-testid="ingest-report">
        <p>
          <b>Validation report:</b> accepted {{ report.accepted }} · held {{ report.held }} · rejected {{ report.rejected }}
        </p>
        <ul class="mt-1 space-y-0.5 text-xs">
          <li v-for="(it, i) in report.items" :key="i">
            <span class="rf-badge mr-1" :class="it.state === 'new' ? 'bg-emerald-100 text-emerald-900' : it.state === 'held' ? 'bg-amber-100 text-amber-900' : 'bg-rose-100 text-rose-900'">{{ it.state }}</span>
            <span class="font-mono">{{ it.id ?? "(no id)" }}</span>
            <template v-if="it.reason"> — {{ it.reason }}</template>
            <template v-if="it.unsourced_fields?.length"> — unsourced: {{ it.unsourced_fields.join(", ") }}</template>
            <template v-if="it.errors?.length"> — {{ it.errors.map((e) => `${e.check}: ${e.detail}`).join("; ") }}</template>
          </li>
        </ul>
      </div>
      <div v-if="promoteResult" class="mt-3 rounded-md border border-emerald-200 bg-emerald-50 p-2 text-sm" role="status" data-testid="promote-result">
        <p>
          <b>Promoted.</b> Added to the live catalogue: <span data-testid="promote-added">{{ promoteResult.added_to_live_catalogue }}</span> · catalogue hash now
          <span class="font-mono text-xs">{{ promoteResult.catalogue_hash }}</span>
        </p>
        <p class="mt-1 font-mono text-xs text-slate-600">{{ JSON.stringify(promoteResult) }}</p>
      </div>
    </section>

    <section class="rf-card" aria-labelledby="ingest-held-title">
      <h3 id="ingest-held-title" class="text-sm font-semibold text-slate-800">Held candidates <span class="font-normal text-slate-500">({{ held.length }})</span></h3>
      <p v-if="!held.length" class="text-sm text-slate-500" data-testid="held-empty">nothing is held</p>
      <div v-else class="rf-scroll mt-1">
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
              <td class="font-mono text-xs">{{ h.component_id ?? "(no id)" }}<div class="text-slate-500">{{ h.record?.name }}</div></td>
              <td class="text-xs">{{ h.state }}</td>
              <td class="text-xs">
                <ul class="list-inside list-disc">
                  <li v-for="r in reasons(h)" :key="r">{{ r }}</li>
                </ul>
              </td>
              <td>
                <details class="text-xs">
                  <summary class="cursor-pointer">show</summary>
                  <pre class="rf-scroll mt-1 max-h-64 rounded bg-slate-100 p-2 font-mono">{{ JSON.stringify(h.record, null, 1) }}</pre>
                </details>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
