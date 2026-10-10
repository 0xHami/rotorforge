<script setup lang="ts">
// One component (WEB-010): its fields with the provenance of each (source URL, derivation, date), the
// listings with their dates and stale flags, the validation findings and failure reports.
import { computed, onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { massPrimary, num, usd } from "../lib/units";

interface Provenance {
  source_id: string;
  derivation: string;
  retrieved_at: string;
  note: string | null;
  derived_from: string[];
}

interface Source {
  id: string;
  url: string;
  publisher: string;
  publisher_class: string;
  licence: string;
  retrieved_at: string;
  title: string | null;
  note: string | null;
  cost: string;
}

interface Listing {
  store: string;
  url: string;
  price_usd: number | null;
  stock: number | null;
  in_stock: boolean;
  ships_to_us: boolean;
  ships_from: string | null;
  rating: number | null;
  review_count: number | null;
  retrieved_at: string;
  stale: boolean;
  units_per_listing: number | null;
}

interface Detail {
  component: Record<string, unknown> & { provenance: Record<string, Provenance> };
  sourced: boolean;
  unsourced_fields: string[];
  sources: Source[];
  listings: Listing[];
  summary: Record<string, unknown>;
  findings: Array<{ severity: string; check: string; detail: string }>;
  failure_reports: Array<Record<string, unknown>>;
}

const props = defineProps<{ component_id: string }>();
const detail = ref<Detail | null>(null);
const error = ref<string | null>(null);

onMounted(async () => {
  try {
    detail.value = await api.get<Detail>(`/api/components/${encodeURIComponent(props.component_id)}`);
  } catch (e) {
    error.value = errorMessage(e);
  }
});

const HEADER_FIELDS = new Set(["id", "category", "brand", "mpn", "name", "provenance", "thrust_tables", "sku_aliases"]);
// Engine-maintained flags and catalogue notes: not published facts, so they carry no provenance by design (the engine's
// ComponentBase.spec_fields() skips the same set) and are shown apart from the spec fields.
const CATALOGUE_FLAGS = new Set(["independent_tests", "source_conflict", "warranty_months", "notes", "datasheet_url"]);

const allRows = computed(() => {
  const c = detail.value?.component;
  if (!c) return [];
  return Object.entries(c)
    .filter(([k, v]) => !HEADER_FIELDS.has(k) && v !== null && v !== undefined && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => ({ key: k, value: v, prov: c.provenance?.[k] ?? null }));
});
const fieldRows = computed(() => allRows.value.filter((r) => !CATALOGUE_FLAGS.has(r.key)));
const flagRows = computed(() => allRows.value.filter((r) => CATALOGUE_FLAGS.has(r.key)));

const sourceById = computed(() => Object.fromEntries((detail.value?.sources ?? []).map((s) => [s.id, s])));

function fmt(v: unknown): string {
  if (typeof v === "number") return num(v, 3);
  if (typeof v === "string" || typeof v === "boolean") return String(v);
  return JSON.stringify(v);
}

const thrustTables = computed(() => (detail.value?.component.thrust_tables as Array<Record<string, unknown>> | undefined) ?? []);
</script>

<template>
  <div data-testid="component-page">
    <p v-if="error" class="rounded-md border border-rose-300 bg-rose-50 p-3 text-sm text-rose-900" role="alert">{{ error }}</p>
    <p v-else-if="!detail" class="text-sm text-slate-500">Loading component {{ component_id }}…</p>
    <template v-else>
      <header class="rf-card">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-xl font-semibold text-slate-900">{{ detail.component.name }}</h2>
          <span class="rf-badge" :class="detail.sourced ? 'bg-emerald-100 text-emerald-900' : 'bg-rose-100 text-rose-900'" data-testid="sourced-badge">{{ detail.sourced ? "sourced" : "unsourced: never enters a build" }}</span>
        </div>
        <p class="mt-1 font-mono text-xs text-slate-600">{{ detail.component.id }} · {{ detail.component.category }} · {{ detail.component.brand }} · {{ detail.component.mpn }}</p>
        <dl class="mt-2 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
          <div>
            <dt class="rf-tile-label">Mass</dt>
            <dd class="font-semibold">{{ typeof detail.component.mass_g === "number" ? massPrimary(detail.component.mass_g) : "n/a" }}</dd>
          </div>
          <div>
            <dt class="rf-tile-label">Best price</dt>
            <dd class="font-semibold">
              {{ usd(detail.summary.best_price_usd as number | null) }}
              <span v-if="detail.summary.best_store" class="block text-xs font-normal text-slate-600">{{ detail.summary.best_store }} · {{ detail.summary.newest_retrieved_at }}</span>
            </dd>
          </div>
          <div>
            <dt class="rf-tile-label">Sellers</dt>
            <dd class="font-semibold">{{ detail.summary.seller_count }} <span class="text-xs font-normal text-slate-600">({{ detail.summary.us_seller_count }} US)</span></dd>
          </div>
          <div>
            <dt class="rf-tile-label">Rating</dt>
            <dd class="font-semibold">{{ detail.summary.weighted_rating === null ? "n/a" : `${num(detail.summary.weighted_rating as number, 2)} (${detail.summary.review_count})` }}</dd>
          </div>
        </dl>
        <p v-if="detail.unsourced_fields.length" class="mt-2 text-sm text-rose-800" data-testid="unsourced-fields">Unsourced fields: {{ detail.unsourced_fields.join(", ") }}</p>
      </header>

      <section class="mt-4" aria-labelledby="fields-title">
        <h3 id="fields-title" class="text-sm font-semibold text-slate-800">Fields and provenance</h3>
        <p class="rf-help">Every spec field carries where it came from: the source, how it was derived and when it was retrieved. Nothing unsourced enters a build.</p>
        <div class="rf-scroll mt-1">
          <table class="rf-table" data-testid="provenance-table">
            <thead>
              <tr>
                <th scope="col">Field</th>
                <th scope="col">Value</th>
                <th scope="col">Source</th>
                <th scope="col">Derivation</th>
                <th scope="col">Retrieved</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in fieldRows" :key="r.key">
                <th scope="row" class="text-left font-mono text-xs font-medium">{{ r.key }}</th>
                <td class="font-mono text-xs break-all">{{ fmt(r.value) }}</td>
                <td class="text-xs">
                  <template v-if="r.prov">
                    <a v-if="sourceById[r.prov.source_id]" :href="sourceById[r.prov.source_id].url" target="_blank" rel="noopener noreferrer" class="text-sky-800 underline break-all" data-testid="source-link">{{ sourceById[r.prov.source_id].url }}</a>
                    <span v-else class="font-mono">{{ r.prov.source_id }}</span>
                    <div v-if="sourceById[r.prov.source_id]" class="text-slate-500">{{ sourceById[r.prov.source_id].publisher }} ({{ sourceById[r.prov.source_id].publisher_class }})</div>
                    <div v-if="r.prov.note" class="text-slate-500">{{ r.prov.note }}</div>
                  </template>
                  <span v-else class="rf-badge bg-rose-100 text-rose-900">no provenance</span>
                </td>
                <td class="text-xs">{{ r.prov?.derivation ?? "n/a" }}<span v-if="r.prov?.derived_from?.length" class="block text-slate-500">from {{ r.prov.derived_from.join(", ") }}</span></td>
                <td class="text-xs whitespace-nowrap">{{ r.prov?.retrieved_at ?? "n/a" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="flagRows.length" class="mt-2" data-testid="catalogue-flags">
          <h4 class="text-xs font-semibold text-slate-700">Catalogue flags</h4>
          <p class="rf-help">Maintained by the engine and the catalogue jobs, not published facts: they carry no source on purpose.</p>
          <dl class="mt-1 grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
            <template v-for="r in flagRows" :key="r.key">
              <dt class="font-mono text-slate-600">{{ r.key }}</dt>
              <dd class="font-mono">{{ fmt(r.value) }}</dd>
            </template>
          </dl>
        </div>
      </section>

      <section v-if="thrustTables.length" class="mt-4" aria-labelledby="thrust-title">
        <h3 id="thrust-title" class="text-sm font-semibold text-slate-800">Thrust tables</h3>
        <ul class="mt-1 text-sm">
          <li v-for="(t, i) in thrustTables" :key="i">
            {{ t.prop_name }} at {{ t.voltage_v ?? t.cells }}<template v-if="t.voltage_v"> V</template><template v-else>S</template> · {{ (t.points as unknown[] | undefined)?.length ?? 0 }} points ·
            source <span class="font-mono text-xs">{{ (t.provenance as Provenance | undefined)?.source_id }}</span>
          </li>
        </ul>
      </section>

      <section class="mt-4" aria-labelledby="listings-title">
        <h3 id="listings-title" class="text-sm font-semibold text-slate-800">Listings</h3>
        <p v-if="!detail.listings.length" class="text-sm text-slate-500">no listings: this part is unpriced</p>
        <div v-else class="rf-scroll mt-1">
          <table class="rf-table" data-testid="listings">
            <thead>
              <tr>
                <th scope="col">Store</th>
                <th scope="col">Price</th>
                <th scope="col">Stock</th>
                <th scope="col">Ships</th>
                <th scope="col">Rating</th>
                <th scope="col">Retrieved</th>
                <th scope="col">State</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(l, i) in detail.listings" :key="i">
                <td><a :href="l.url" target="_blank" rel="noopener noreferrer" class="text-sky-800 underline">{{ l.store }}</a></td>
                <td class="whitespace-nowrap font-semibold">{{ usd(l.price_usd) }}<span v-if="l.units_per_listing && l.units_per_listing > 1" class="text-xs font-normal text-slate-600"> per {{ l.units_per_listing }}</span></td>
                <td class="text-xs">{{ l.in_stock ? (l.stock !== null ? `${l.stock} in stock` : "in stock") : "out of stock" }}</td>
                <td class="text-xs">{{ l.ships_from ? `from ${l.ships_from}` : "" }} {{ l.ships_to_us ? "· ships to the US" : "· does not ship to the US" }}</td>
                <td class="text-xs whitespace-nowrap">{{ l.rating === null ? "n/a" : `${num(l.rating, 1)} (${l.review_count ?? 0})` }}</td>
                <td class="text-xs whitespace-nowrap"><time :datetime="l.retrieved_at">{{ l.retrieved_at }}</time></td>
                <td><span class="rf-badge" :class="l.stale ? 'bg-rose-100 text-rose-900' : 'bg-emerald-100 text-emerald-900'">{{ l.stale ? "stale" : "current" }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="mt-4" aria-labelledby="findings-title">
        <h3 id="findings-title" class="text-sm font-semibold text-slate-800">Validation findings</h3>
        <p v-if="!detail.findings.length" class="text-sm text-slate-500" data-testid="findings">no findings: every check passed</p>
        <ul v-else class="mt-1 space-y-1 text-sm" data-testid="findings">
          <li v-for="(f, i) in detail.findings" :key="i">
            <span class="rf-badge mr-1" :class="f.severity === 'error' ? 'bg-rose-100 text-rose-900' : 'bg-amber-100 text-amber-900'">{{ f.severity }}</span>
            <span class="font-mono text-xs">{{ f.check }}</span>: {{ f.detail }}
          </li>
        </ul>
      </section>

      <section v-if="detail.failure_reports.length" class="mt-4" aria-labelledby="failures-title">
        <h3 id="failures-title" class="text-sm font-semibold text-slate-800">Failure reports</h3>
        <ul class="mt-1 space-y-1 text-sm">
          <li v-for="(r, i) in detail.failure_reports" :key="i" class="font-mono text-xs">{{ JSON.stringify(r) }}</li>
        </ul>
      </section>

      <section class="mt-4" aria-labelledby="sources-title">
        <h3 id="sources-title" class="text-sm font-semibold text-slate-800">Sources</h3>
        <ul class="mt-1 space-y-1 text-sm" data-testid="sources">
          <li v-for="s in detail.sources" :key="s.id">
            <a :href="s.url" target="_blank" rel="noopener noreferrer" class="text-sky-800 underline break-all">{{ s.url }}</a>
            <span class="text-xs text-slate-600">, {{ s.publisher }} ({{ s.publisher_class }}, licence {{ s.licence }}, cost {{ s.cost }}, retrieved {{ s.retrieved_at }})<template v-if="s.note">; {{ s.note }}</template></span>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>
