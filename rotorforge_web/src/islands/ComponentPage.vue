<script setup lang="ts">
// One component (WEB-010): its fields with the provenance of each (source URL, derivation, date), the
// listings with their dates and stale flags, the validation findings and failure reports.
import { CircleCheck, CircleX, ExternalLink, TriangleAlert } from "lucide-vue-next";
import { computed, onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { fieldLabel, humanize, sentence, storeLabel } from "../lib/labels";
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

/** A field's value in words: a number to three places, a list joined, a yes or no, an identifier-like value with spaces ('shaft_5mm'). */
function fmt(v: unknown): string {
  if (typeof v === "number") return num(v, 3);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "string") return /^[a-z0-9]+(?:_[a-z0-9]+)+$/.test(v) ? humanize(v) : v;
  if (Array.isArray(v)) return v.length ? v.map((x) => fmt(x)).join(", ") : "n/a";
  return JSON.stringify(v);
}

/** A price, or "Unpriced" when no listing carries one (never a silent blank). */
function price(x: unknown): string {
  return typeof x === "number" ? usd(x) : "Unpriced";
}

/** A category key such as flight_controller shown as "Flight controller". */
function categoryLabel(c: unknown): string {
  return typeof c === "string" ? sentence(c.replace(/_/g, " ")) : "n/a";
}

function shipping(l: Listing): string {
  const to = l.ships_to_us ? "ships to the US" : "does not ship to the US";
  return l.ships_from ? `From ${l.ships_from}, ${to}` : sentence(to);
}

function severityClass(severity: string): string {
  if (severity === "error") return "rf-badge-danger";
  if (severity === "warning" || severity === "warn") return "rf-badge-warn";
  return "rf-badge-neutral";
}

const thrustTables = computed(() => (detail.value?.component.thrust_tables as Array<Record<string, unknown>> | undefined) ?? []);
</script>

<template>
  <div data-testid="component-page">
    <p v-if="error" class="rf-alert-danger flex items-start gap-2" role="alert">
      <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span>{{ error }}</span>
    </p>
    <p v-else-if="!detail" class="text-sm text-muted">Loading component {{ component_id }}</p>
    <template v-else>
      <header class="rf-card">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-xl font-semibold">{{ detail.component.name }}</h2>
          <span v-if="detail.sourced" class="rf-badge-ok" data-testid="sourced-badge"><CircleCheck class="h-4 w-4" aria-hidden="true" />Sourced</span>
          <span v-else class="rf-badge-danger" data-testid="sourced-badge"><CircleX class="h-4 w-4" aria-hidden="true" />Unsourced: never enters a build</span>
        </div>
        <dl class="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
          <div class="flex gap-1.5"><dt>Id</dt><dd class="font-mono text-text">{{ detail.component.id }}</dd></div>
          <div class="flex gap-1.5"><dt>Category</dt><dd class="text-text">{{ categoryLabel(detail.component.category) }}</dd></div>
          <div class="flex gap-1.5"><dt>Brand</dt><dd class="text-text">{{ detail.component.brand }}</dd></div>
          <div class="flex gap-1.5"><dt>Part number</dt><dd class="font-mono text-text">{{ detail.component.mpn }}</dd></div>
        </dl>
        <dl class="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
          <div class="rounded-lg bg-surface-2 p-3">
            <dt class="rf-tile-label">Mass</dt>
            <dd class="mt-1 font-semibold">{{ typeof detail.component.mass_g === "number" ? massPrimary(detail.component.mass_g) : "n/a" }}</dd>
          </div>
          <div class="rounded-lg bg-surface-2 p-3">
            <dt class="rf-tile-label">Best price</dt>
            <dd class="mt-1 font-semibold">{{ price(detail.summary.best_price_usd) }}</dd>
            <dd v-if="detail.summary.best_store" class="text-xs text-muted">{{ storeLabel(String(detail.summary.best_store)) }}, {{ detail.summary.newest_retrieved_at }}</dd>
          </div>
          <div class="rounded-lg bg-surface-2 p-3">
            <dt class="rf-tile-label">Sellers</dt>
            <dd class="mt-1 font-semibold">{{ detail.summary.seller_count }}</dd>
            <dd class="text-xs text-muted">{{ detail.summary.us_seller_count }} in the US</dd>
          </div>
          <div class="rounded-lg bg-surface-2 p-3">
            <dt class="rf-tile-label">Rating</dt>
            <dd class="mt-1 font-semibold">
              {{ typeof detail.summary.weighted_rating === "number" ? `${num(detail.summary.weighted_rating, 2)} (${detail.summary.review_count})` : "n/a" }}
            </dd>
          </div>
        </dl>
        <p v-if="detail.unsourced_fields.length" class="rf-alert-danger mt-3 flex items-start gap-2" data-testid="unsourced-fields">
          <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
          <span>Unsourced fields: <span class="font-medium">{{ detail.unsourced_fields.map(fieldLabel).join(", ") }}</span></span>
        </p>
      </header>

      <section class="rf-card mt-4" aria-labelledby="fields-title">
        <h3 id="fields-title" class="text-sm font-semibold">Fields and provenance</h3>
        <p class="rf-help">Every specification field carries where it came from: the source, how it was derived and when it was retrieved. Nothing unsourced enters a build.</p>
        <div class="rf-scroll mt-3">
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
                <th scope="row" class="text-left font-medium" :title="r.key">{{ fieldLabel(r.key) }}</th>
                <td class="tabular-nums">{{ fmt(r.value) }}</td>
                <td class="text-xs">
                  <template v-if="r.prov">
                    <a
                      v-if="sourceById[r.prov.source_id]"
                      :href="sourceById[r.prov.source_id].url"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="rf-link inline-flex items-center gap-1"
                      data-testid="source-link"
                      >{{ sourceById[r.prov.source_id].url }}<ExternalLink class="h-4 w-4 shrink-0" aria-hidden="true"
                    /></a>
                    <span v-else class="font-mono">{{ r.prov.source_id }}</span>
                    <div v-if="sourceById[r.prov.source_id]" class="text-muted">{{ sourceById[r.prov.source_id].publisher }} ({{ sourceById[r.prov.source_id].publisher_class }})</div>
                    <div v-if="r.prov.note" class="text-muted">{{ r.prov.note }}</div>
                  </template>
                  <span v-else class="rf-badge-danger"><CircleX class="h-4 w-4" aria-hidden="true" />No provenance</span>
                </td>
                <td class="text-xs">
                  {{ r.prov?.derivation ? humanize(r.prov.derivation) : "n/a" }}
                  <span v-if="r.prov?.derived_from?.length" class="block text-muted">Derived from {{ r.prov.derived_from.map(fieldLabel).join(", ") }}</span>
                </td>
                <td class="text-xs">{{ r.prov?.retrieved_at ?? "n/a" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="flagRows.length" class="mt-4" data-testid="catalogue-flags">
          <h4 class="text-xs font-semibold">Catalogue flags</h4>
          <p class="rf-help">Maintained by the engine and the catalogue jobs, not published facts: they carry no source on purpose.</p>
          <dl class="mt-2 grid grid-cols-1 gap-2 text-xs sm:grid-cols-2 lg:grid-cols-3">
            <div v-for="r in flagRows" :key="r.key" class="flex flex-wrap gap-x-2 rounded-md bg-surface-2 px-2.5 py-1.5">
              <dt class="text-muted" :title="r.key">{{ fieldLabel(r.key) }}</dt>
              <dd class="break-all font-medium">{{ fmt(r.value) }}</dd>
            </div>
          </dl>
        </div>
      </section>

      <section v-if="thrustTables.length" class="rf-card mt-4" aria-labelledby="thrust-title">
        <h3 id="thrust-title" class="text-sm font-semibold">Thrust tables</h3>
        <ul class="mt-2 space-y-1 text-sm">
          <li v-for="(t, i) in thrustTables" :key="i" class="flex flex-wrap gap-x-3 gap-y-0.5">
            <span class="font-medium">{{ t.prop_name }} at {{ t.voltage_v ?? t.cells }}<template v-if="t.voltage_v"> V</template><template v-else>S</template></span>
            <span class="text-muted">{{ (t.points as unknown[] | undefined)?.length ?? 0 }} points</span>
            <span class="text-muted">Source <span class="font-mono text-xs">{{ (t.provenance as Provenance | undefined)?.source_id ?? "n/a" }}</span></span>
          </li>
        </ul>
      </section>

      <section class="rf-card mt-4" aria-labelledby="listings-title">
        <h3 id="listings-title" class="text-sm font-semibold">Listings</h3>
        <p v-if="!detail.listings.length" class="mt-1 text-sm text-muted">No listings: this part is unpriced</p>
        <div v-else class="rf-scroll mt-3">
          <table class="rf-table" data-testid="listings">
            <thead>
              <tr>
                <th scope="col">Store</th>
                <th scope="col">Price</th>
                <th scope="col">Stock</th>
                <th scope="col">Shipping</th>
                <th scope="col">Rating</th>
                <th scope="col">Retrieved</th>
                <th scope="col">State</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(l, i) in detail.listings" :key="i">
                <td>
                  <a :href="l.url" target="_blank" rel="noopener noreferrer" class="rf-link inline-flex items-center gap-1"
                    >{{ storeLabel(l.store) }}<ExternalLink class="h-4 w-4 shrink-0" aria-hidden="true"
                  /></a>
                </td>
                <td class="font-semibold">
                  {{ price(l.price_usd) }}<span v-if="l.units_per_listing && l.units_per_listing > 1" class="text-xs font-normal text-muted"> per {{ l.units_per_listing }}</span>
                </td>
                <td class="text-xs">{{ l.in_stock ? (l.stock !== null ? `${l.stock} in stock` : "In stock") : "Out of stock" }}</td>
                <td class="text-xs">{{ shipping(l) }}</td>
                <td class="text-xs">{{ l.rating === null ? "n/a" : `${num(l.rating, 1)} (${l.review_count ?? 0})` }}</td>
                <td class="text-xs"><time :datetime="l.retrieved_at">{{ l.retrieved_at }}</time></td>
                <td>
                  <span v-if="l.stale" class="rf-badge-danger"><TriangleAlert class="h-4 w-4" aria-hidden="true" />Stale</span>
                  <span v-else class="rf-badge-ok"><CircleCheck class="h-4 w-4" aria-hidden="true" />Current</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="rf-card mt-4" aria-labelledby="findings-title">
        <h3 id="findings-title" class="text-sm font-semibold">Validation findings</h3>
        <p v-if="!detail.findings.length" class="mt-1 flex items-center gap-2 text-sm text-muted" data-testid="findings">
          <CircleCheck class="h-4 w-4 shrink-0 text-ok" aria-hidden="true" />
          <span>No findings: every check passed</span>
        </p>
        <ul v-else class="mt-2 space-y-1.5 text-sm" data-testid="findings">
          <li v-for="(f, i) in detail.findings" :key="i" class="flex flex-wrap items-start gap-2">
            <span :class="severityClass(f.severity)">{{ sentence(f.severity) }}</span>
            <span><span class="font-medium">{{ humanize(f.check) }}</span>: {{ f.detail }}</span>
          </li>
        </ul>
      </section>

      <section v-if="detail.failure_reports.length" class="rf-card mt-4" aria-labelledby="failures-title">
        <h3 id="failures-title" class="text-sm font-semibold">Failure reports</h3>
        <ul class="mt-2 space-y-1 text-sm">
          <li v-for="(r, i) in detail.failure_reports" :key="i" class="font-mono text-xs break-all">{{ JSON.stringify(r) }}</li>
        </ul>
      </section>

      <section class="rf-card mt-4" aria-labelledby="sources-title">
        <h3 id="sources-title" class="text-sm font-semibold">Sources</h3>
        <ul class="mt-2 space-y-2 text-sm" data-testid="sources">
          <li v-for="s in detail.sources" :key="s.id">
            <a :href="s.url" target="_blank" rel="noopener noreferrer" class="rf-link inline-flex max-w-full items-center gap-1 break-all"
              >{{ s.url }}<ExternalLink class="h-4 w-4 shrink-0" aria-hidden="true"
            /></a>
            <p class="text-xs text-muted">
              {{ s.publisher }} ({{ s.publisher_class }}); licence {{ s.licence }}; cost {{ s.cost }}; retrieved {{ s.retrieved_at }}<template v-if="s.note">; {{ s.note }}</template>
            </p>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>
