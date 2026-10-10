<script setup lang="ts">
// Catalogue browser (WEB-010): filters category / search / cells / prop size / sourced only, paging, and links
// to the component pages. Prices show their store and newest retrieval date (WEB-020).
import { computed, onMounted, ref, watch } from "vue";

import { api, errorMessage } from "../lib/api";
import { massPrimary, num, usd } from "../lib/units";
import { debounce } from "../lib/ws";

interface Card {
  id: string;
  category: string;
  brand: string;
  mpn: string;
  name: string;
  mass_g: number | null;
  sourced: boolean;
  best_price_usd: number | null;
  best_store: string | null;
  seller_count: number;
  weighted_rating: number | null;
  review_count: number;
  price_stability: number | null;
  newest_price_date: string | null;
}

interface Page {
  total: number;
  offset: number;
  limit: number;
  items: Card[];
}

const initial = new URLSearchParams(location.search);
const category = ref(initial.get("category") ?? "");
const q = ref(initial.get("q") ?? "");
const cells = ref(initial.get("cells") ?? "");
const propIn = ref(initial.get("prop_in") ?? "");
const sourcedOnly = ref(initial.get("sourced_only") !== "false");
const offset = ref(parseInt(initial.get("offset") ?? "0", 10) || 0);
const limit = 25;

const categories = ref<string[]>([]);
const page = ref<Page | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);

const params = computed(() => ({
  category: category.value || undefined,
  q: q.value || undefined,
  cells: cells.value || undefined,
  prop_in: propIn.value || undefined,
  sourced_only: sourcedOnly.value,
  limit,
  offset: offset.value,
}));

async function load() {
  loading.value = true;
  error.value = null;
  try {
    page.value = await api.get<Page>("/api/components", params.value);
    const url = new URL(location.href);
    url.search = "";
    for (const [k, v] of Object.entries(params.value)) if (v !== undefined && k !== "limit") url.searchParams.set(k, String(v));
    history.replaceState(null, "", url.toString());
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    loading.value = false;
  }
}

const reload = debounce(() => void load(), 200);
watch([category, q, cells, propIn, sourcedOnly], () => {
  offset.value = 0;
  reload();
});
watch(offset, () => void load());

onMounted(async () => {
  void load();
  try {
    const stats = await api.get<{ by_category: Record<string, unknown> }>("/api/stats");
    categories.value = Object.keys(stats.by_category ?? {}).sort();
  } catch {
    categories.value = [];
  }
});

const from = computed(() => (page.value ? Math.min(page.value.offset + 1, page.value.total) : 0));
const to = computed(() => (page.value ? Math.min(page.value.offset + page.value.items.length, page.value.total) : 0));
</script>

<template>
  <div data-testid="catalogue-browser">
    <form class="rf-card grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5" @submit.prevent="load">
      <div>
        <label for="cat-category" class="rf-label">Category</label>
        <select id="cat-category" class="rf-input" v-model="category">
          <option value="">all categories</option>
          <option v-for="c in categories" :key="c" :value="c">{{ c.replace("_", " ") }}</option>
        </select>
      </div>
      <div>
        <label for="cat-q" class="rf-label">Search</label>
        <input id="cat-q" type="search" class="rf-input" placeholder="brand, part number or name" v-model="q" />
      </div>
      <div>
        <label for="cat-cells" class="rf-label">Cells (S)</label>
        <input id="cat-cells" type="number" min="1" step="1" class="rf-input" v-model="cells" />
      </div>
      <div>
        <label for="cat-prop" class="rf-label">Prop size (in)</label>
        <input id="cat-prop" type="number" min="0" step="any" class="rf-input" v-model="propIn" />
      </div>
      <div class="flex items-center gap-2 pt-6">
        <input id="cat-sourced" type="checkbox" class="h-4 w-4 rounded border-slate-300" v-model="sourcedOnly" />
        <label for="cat-sourced" class="rf-label">Sourced only</label>
      </div>
    </form>

    <p v-if="error" class="mt-3 text-sm text-rose-800" role="alert">{{ error }}</p>
    <div class="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm text-slate-600" role="status">
      <span v-if="page" data-testid="catalogue-count">Showing {{ from }}–{{ to }} of {{ page.total }} components<template v-if="loading"> · loading…</template></span>
      <span v-else>Loading…</span>
      <div class="flex gap-2">
        <button type="button" class="rf-btn" :disabled="!page || page.offset === 0" @click="offset = Math.max(0, offset - limit)">Previous</button>
        <button type="button" class="rf-btn" :disabled="!page || page.offset + page.items.length >= page.total" @click="offset = offset + limit">Next</button>
      </div>
    </div>

    <div v-if="page" class="rf-scroll mt-2">
      <table class="rf-table" data-testid="catalogue-table">
        <thead>
          <tr>
            <th scope="col">Part</th>
            <th scope="col">Category</th>
            <th scope="col">Mass</th>
            <th scope="col">Best price</th>
            <th scope="col">Sellers</th>
            <th scope="col">Rating</th>
            <th scope="col">Sourced</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in page.items" :key="c.id">
            <td>
              <a :href="`/catalogue/${encodeURIComponent(c.id)}`" class="font-medium text-sky-800 underline">{{ c.name }}</a>
              <div class="font-mono text-xs text-slate-500">{{ c.brand }} · {{ c.mpn }} · {{ c.id }}</div>
            </td>
            <td class="text-xs">{{ c.category.replace("_", " ") }}</td>
            <td class="whitespace-nowrap">{{ c.mass_g === null ? "n/a" : massPrimary(c.mass_g) }}</td>
            <td class="whitespace-nowrap">
              <span class="font-semibold">{{ usd(c.best_price_usd) }}</span>
              <div v-if="c.best_store" class="text-xs text-slate-600">{{ c.best_store }}<template v-if="c.newest_price_date"> · {{ c.newest_price_date }}</template></div>
            </td>
            <td>{{ c.seller_count }}</td>
            <td class="whitespace-nowrap">{{ c.weighted_rating === null ? "n/a" : `${num(c.weighted_rating, 1)} (${c.review_count})` }}</td>
            <td><span class="rf-badge" :class="c.sourced ? 'bg-emerald-100 text-emerald-900' : 'bg-slate-200 text-slate-800'">{{ c.sourced ? "sourced" : "unsourced" }}</span></td>
          </tr>
          <tr v-if="!page.items.length">
            <td colspan="7" class="text-center text-slate-500">no component matches these filters</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
