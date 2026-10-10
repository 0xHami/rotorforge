<script setup lang="ts">
// Outputs tabs (WEB-009): BOM for N aircraft with the spares inputs the engine takes (prop sets, extra packs,
// sorties per day, charge time) and CSV download; firmware parameters; wiring list; the build guide in a
// sandboxed frame; the workshop tab links to the workshop page with this run preselected (WSH-013).
import { computed, onMounted, ref, watch } from "vue";

import { api, errorMessage } from "../lib/api";
import { useRun } from "../lib/run";
import { isBuild, type BomLine, type BomTotals } from "../lib/types";
import { num, usd } from "../lib/units";
import { debounce } from "../lib/ws";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);
const build = computed(() => (isBuild(run.result) ? run.result : null));

type Tab = "bom" | "firmware" | "wiring" | "guide" | "workshop";
const TABS: Array<{ id: Tab; label: string }> = [
  { id: "bom", label: "BOM" },
  { id: "firmware", label: "Firmware" },
  { id: "wiring", label: "Wiring" },
  { id: "guide", label: "Build guide" },
  { id: "workshop", label: "Workshop" },
];
const tab = ref<Tab>("bom");

// --- BOM ------------------------------------------------------------------------------------
const quantity = ref(1);
const propSets = ref(0);
const extraPacks = ref(0);
const sortiesPerDay = ref(1);
const chargeTimeMin = ref(60);
const bom = ref<{ lines: BomLine[]; totals: BomTotals } | null>(null);
const bomError = ref<string | null>(null);
const bomLoading = ref(false);

const bomParams = computed(() => ({
  quantity: Math.max(1, Math.floor(quantity.value || 1)),
  prop_sets: Math.max(0, propSets.value || 0),
  extra_packs: Math.max(0, Math.floor(extraPacks.value || 0)),
  sorties_per_day: Math.max(1, Math.floor(sortiesPerDay.value || 1)),
  charge_time_min: Math.max(1, chargeTimeMin.value || 60),
}));

async function loadBom() {
  bomLoading.value = true;
  bomError.value = null;
  try {
    bom.value = await api.get(`/api/builds/${encodeURIComponent(props.run_id)}/bom`, bomParams.value);
  } catch (e) {
    bomError.value = errorMessage(e);
  } finally {
    bomLoading.value = false;
  }
}
const loadBomDebounced = debounce(() => void loadBom(), 150);
watch(bomParams, () => loadBomDebounced(), { deep: true });

const bomJsonUrl = computed(() => {
  const q = new URLSearchParams(Object.entries(bomParams.value).map(([k, v]) => [k, String(v)]));
  return `/api/builds/${encodeURIComponent(props.run_id)}/bom?${q.toString()}`;
});

function csvEscape(v: unknown): string {
  const s = v === null || v === undefined ? "" : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function downloadCsv() {
  if (!bom.value) return;
  const cols: Array<keyof BomLine> = ["bucket", "role", "component_id", "name", "per_aircraft", "spares_per_aircraft", "total_units", "unit_price_usd", "line_usd", "store", "url", "note"];
  const rows = [cols.join(","), ...bom.value.lines.map((l) => cols.map((c) => csvEscape(l[c])).join(","))];
  const t = bom.value.totals;
  rows.push("", `totals for ${t.quantity} aircraft`, `aircraft,${t.aircraft.usd}`, `ground_kit,${t.ground_kit.usd}`, `fleet,${t.fleet.usd}`);
  const blob = new Blob([rows.join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `rotorforge-bom-${props.run_id}-x${t.quantity}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// --- firmware / wiring / guide ----------------------------------------------------------------
interface Firmware {
  firmware: string | null;
  ardupilot: Record<string, unknown>;
  betaflight: string[];
  bench_steps: string[];
}
const firmware = ref<Firmware | null>(null);
const wiring = ref<Array<Record<string, unknown>> | null>(null);
const guideHtml = ref<string | null>(null);
const tabError = ref<Record<string, string>>({});

async function ensureTab(t: Tab) {
  try {
    if (t === "firmware" && !firmware.value) firmware.value = await api.get<Firmware>(`/api/builds/${encodeURIComponent(props.run_id)}/firmware`);
    if (t === "wiring" && !wiring.value) wiring.value = await api.get(`/api/builds/${encodeURIComponent(props.run_id)}/wiring`);
    if (t === "guide" && guideHtml.value === null) guideHtml.value = await api.text(`/api/builds/${encodeURIComponent(props.run_id)}/guide`, { format: "html", quantity: bomParams.value.quantity });
  } catch (e) {
    tabError.value = { ...tabError.value, [t]: errorMessage(e) };
  }
}

function select(t: Tab) {
  tab.value = t;
  void ensureTab(t);
}

function onTabKey(e: KeyboardEvent, i: number) {
  if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
  const next = (i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length;
  select(TABS[next].id);
  (document.getElementById(`tab-${TABS[next].id}`) as HTMLElement | null)?.focus();
}

onMounted(() => void loadBom());

const wiringCols = computed(() => (wiring.value && wiring.value.length ? Object.keys(wiring.value[0]) : []));
const guideUrl = computed(() => `/api/builds/${encodeURIComponent(props.run_id)}/guide?format=html`);
</script>

<template>
  <div data-testid="outputs">
    <p v-if="run.status === 'loading'" class="text-sm text-slate-500">Loading…</p>
    <p v-else-if="run.status === 'error'" class="text-sm text-rose-800" role="alert">{{ run.error }}</p>
    <p v-else-if="!build" class="text-sm text-slate-500">This run is a refusal: it has no outputs.</p>
    <template v-else>
      <div role="tablist" aria-label="Outputs" class="flex flex-wrap gap-1 border-b border-slate-200">
        <button
          v-for="(t, i) in TABS"
          :id="`tab-${t.id}`"
          :key="t.id"
          type="button"
          role="tab"
          :aria-selected="tab === t.id"
          :aria-controls="`panel-${t.id}`"
          :tabindex="tab === t.id ? 0 : -1"
          class="-mb-px rounded-t-md border px-3 py-1.5 text-sm"
          :class="tab === t.id ? 'border-slate-200 border-b-white bg-white font-semibold text-slate-900' : 'border-transparent text-slate-600 hover:text-slate-900'"
          @click="select(t.id)"
          @keydown="onTabKey($event, i)"
        >
          {{ t.label }}
        </button>
      </div>

      <!-- BOM -->
      <div v-show="tab === 'bom'" id="panel-bom" role="tabpanel" aria-labelledby="tab-bom" class="rf-card rounded-t-none">
        <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <div>
            <label for="bom-quantity" class="rf-label">Quantity</label>
            <input id="bom-quantity" type="number" min="1" step="1" class="rf-input" v-model.number="quantity" />
            <p class="rf-help">aircraft to build</p>
          </div>
          <div>
            <label for="bom-prop-sets" class="rf-label">Spare prop sets per aircraft</label>
            <input id="bom-prop-sets" type="number" min="0" step="0.5" class="rf-input" v-model.number="propSets" />
            <p class="rf-help">user policy; schools use 2–5</p>
          </div>
          <div>
            <label for="bom-extra-packs" class="rf-label">Extra packs per aircraft</label>
            <input id="bom-extra-packs" type="number" min="0" step="1" class="rf-input" v-model.number="extraPacks" />
            <p class="rf-help">beyond the schedule-derived count</p>
          </div>
          <div>
            <label for="bom-sorties" class="rf-label">Sorties per day</label>
            <input id="bom-sorties" type="number" min="1" step="1" class="rf-input" v-model.number="sortiesPerDay" />
            <p class="rf-help">sizes the packs in rotation</p>
          </div>
          <div>
            <label for="bom-charge" class="rf-label">Charge time (min)</label>
            <input id="bom-charge" type="number" min="1" step="1" class="rf-input" v-model.number="chargeTimeMin" />
            <p class="rf-help">from the charger</p>
          </div>
        </div>
        <p v-if="bomError" class="mt-2 text-sm text-rose-800" role="alert">{{ bomError }}</p>
        <template v-if="bom">
          <dl class="mt-3 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4" data-testid="bom-totals" :aria-busy="bomLoading">
            <div class="rf-tile">
              <dt class="rf-tile-label">Aircraft × {{ bom.totals.quantity }}</dt>
              <dd class="rf-tile-value" data-testid="bom-total-aircraft">{{ usd(bom.totals.aircraft.usd) }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Ground kit</dt>
              <dd class="rf-tile-value" data-testid="bom-total-ground-kit">{{ usd(bom.totals.ground_kit.usd) }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Fleet</dt>
              <dd class="rf-tile-value" data-testid="bom-total-fleet">{{ usd(bom.totals.fleet.usd) }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Packs per aircraft</dt>
              <dd class="rf-tile-value" data-testid="bom-packs">{{ bom.totals.packs_per_aircraft }}</dd>
              <dd class="text-xs text-slate-500">{{ bom.totals.packs_over_life === null ? "cycle life not counted" : `${bom.totals.packs_over_life} over the design life` }}</dd>
            </div>
          </dl>
          <p v-if="bom.totals.aircraft.unpriced.length || bom.totals.ground_kit.unpriced.length || bom.totals.fleet.unpriced.length" class="mt-2 text-xs text-amber-900" data-testid="bom-unpriced">
            Unpriced: {{ [...bom.totals.aircraft.unpriced, ...bom.totals.ground_kit.unpriced, ...bom.totals.fleet.unpriced].join("; ") }}
          </p>
          <div class="mt-2 flex flex-wrap gap-2">
            <button type="button" class="rf-btn" @click="downloadCsv">Download CSV</button>
            <a class="rf-btn" :href="bomJsonUrl" download>Download JSON</a>
          </div>
          <div class="rf-scroll mt-3">
            <table class="rf-table" data-testid="bom-table">
              <thead>
                <tr>
                  <th scope="col">Bucket</th>
                  <th scope="col">Role</th>
                  <th scope="col">Part</th>
                  <th scope="col">Per aircraft</th>
                  <th scope="col">Spares</th>
                  <th scope="col">Total units</th>
                  <th scope="col">Unit price</th>
                  <th scope="col">Line</th>
                  <th scope="col">Note</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(l, i) in bom.lines" :key="i">
                  <td class="text-xs">{{ l.bucket.replace("_", " ") }}</td>
                  <td class="font-mono text-xs">{{ l.role }}</td>
                  <td>
                    {{ l.name }}
                    <a v-if="l.url" :href="l.url" target="_blank" rel="noopener noreferrer" class="block text-xs text-sky-800 underline">{{ l.store ?? "store" }}</a>
                  </td>
                  <td>{{ num(l.per_aircraft, 1) }}</td>
                  <td>{{ num(l.spares_per_aircraft, 1) }}</td>
                  <td class="font-semibold">{{ num(l.total_units, 1) }}</td>
                  <td class="whitespace-nowrap">{{ usd(l.unit_price_usd) }}</td>
                  <td class="whitespace-nowrap">{{ usd(l.line_usd) }}</td>
                  <td class="max-w-xs text-xs text-slate-600">{{ l.note }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </div>

      <!-- Firmware -->
      <div v-show="tab === 'firmware'" id="panel-firmware" role="tabpanel" aria-labelledby="tab-firmware" class="rf-card rounded-t-none">
        <p v-if="tabError.firmware" class="text-sm text-rose-800" role="alert">{{ tabError.firmware }}</p>
        <p v-else-if="!firmware" class="text-sm text-slate-500">Loading firmware parameters…</p>
        <div v-else class="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <section>
            <h3 class="text-sm font-semibold text-slate-800">{{ firmware.firmware === "betaflight" ? "Betaflight CLI" : "ArduPilot parameters" }} <span class="font-normal text-slate-500">· firmware {{ firmware.firmware ?? "n/a" }}</span></h3>
            <pre v-if="firmware.firmware === 'betaflight'" class="rf-scroll mt-1 rounded bg-slate-900 p-2 text-xs text-slate-100">{{ firmware.betaflight.join("\n") }}</pre>
            <div v-else class="rf-scroll mt-1">
              <table class="rf-table">
                <thead>
                  <tr>
                    <th scope="col">Parameter</th>
                    <th scope="col">Value</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(v, k) in firmware.ardupilot" :key="k">
                    <td class="font-mono text-xs">{{ k }}</td>
                    <td class="font-mono text-xs">{{ v }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <details v-if="firmware.firmware !== 'betaflight' && firmware.betaflight.length" class="mt-2 text-xs">
              <summary class="cursor-pointer">Betaflight equivalent</summary>
              <pre class="rf-scroll mt-1 rounded bg-slate-900 p-2 text-slate-100">{{ firmware.betaflight.join("\n") }}</pre>
            </details>
          </section>
          <section>
            <h3 class="text-sm font-semibold text-slate-800">Bench steps</h3>
            <ol class="mt-1 list-inside list-decimal space-y-1 text-sm">
              <li v-for="s in firmware.bench_steps" :key="s">{{ s }}</li>
            </ol>
          </section>
        </div>
      </div>

      <!-- Wiring -->
      <div v-show="tab === 'wiring'" id="panel-wiring" role="tabpanel" aria-labelledby="tab-wiring" class="rf-card rounded-t-none">
        <p v-if="tabError.wiring" class="text-sm text-rose-800" role="alert">{{ tabError.wiring }}</p>
        <p v-else-if="!wiring" class="text-sm text-slate-500">Loading the wiring list…</p>
        <div v-else class="rf-scroll">
          <table class="rf-table" data-testid="wiring-table">
            <thead>
              <tr>
                <th v-for="c in wiringCols" :key="c" scope="col">{{ c === "frm" ? "from" : c.replace("_", " ") }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(w, i) in wiring" :key="i">
                <td v-for="c in wiringCols" :key="c" :class="c === 'note' ? 'text-xs text-slate-600' : ''">{{ typeof w[c] === "number" ? num(w[c] as number, 1) : w[c] }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Guide -->
      <div v-show="tab === 'guide'" id="panel-guide" role="tabpanel" aria-labelledby="tab-guide" class="rf-card rounded-t-none">
        <p v-if="tabError.guide" class="text-sm text-rose-800" role="alert">{{ tabError.guide }}</p>
        <p v-else-if="guideHtml === null" class="text-sm text-slate-500">Loading the build guide…</p>
        <template v-else>
          <p class="mb-2 flex flex-wrap gap-2 text-sm">
            <a class="rf-btn" :href="guideUrl" target="_blank" rel="noopener">Open the guide in a new tab</a>
            <a class="rf-btn" :href="`/api/builds/${encodeURIComponent(run_id)}/guide`" download>Markdown</a>
          </p>
          <iframe title="Build guide" sandbox="" class="h-[70vh] w-full rounded border border-slate-200 bg-white" :srcdoc="guideHtml" data-testid="guide-frame"></iframe>
        </template>
      </div>

      <!-- Workshop -->
      <div v-show="tab === 'workshop'" id="panel-workshop" role="tabpanel" aria-labelledby="tab-workshop" class="rf-card rounded-t-none">
        <p class="text-sm text-slate-700">The workshop equipment and consumables for this build, sized by quantity, technicians and throughput, are on <a :href="`/workshop?run_id=${run_id}`" class="text-sky-800 underline" data-testid="outputs-workshop-link">the workshop page</a> (WSH-013); this build is preselected there.</p>
      </div>
    </template>
  </div>
</template>
