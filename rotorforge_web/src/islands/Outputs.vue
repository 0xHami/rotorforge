<script setup lang="ts">
// Outputs tabs (WEB-009): BOM for N aircraft with the spares inputs the engine takes (prop sets, extra packs,
// sorties per day, charge time) and CSV download; firmware parameters; wiring list; the build guide in a
// sandboxed frame; the workshop tab links to the workshop page with this run preselected (WSH-013).
import { BookOpen, Cable, ClipboardList, Cpu, Download, ExternalLink, Hammer, TriangleAlert } from "lucide-vue-next";
import { computed, onMounted, ref, watch, type Component } from "vue";

import { api, errorMessage } from "../lib/api";
import { firmwareLabel, noteSentence, roleLabel, sentence, storeLabel } from "../lib/labels";
import { useRun } from "../lib/run";
import { isBuild, type BomLine, type BomTotals } from "../lib/types";
import { costTotal, num, usd } from "../lib/units";
import { debounce } from "../lib/ws";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);
const build = computed(() => (isBuild(run.result) ? run.result : null));

type Tab = "bom" | "firmware" | "wiring" | "guide" | "workshop";
const TABS: Array<{ id: Tab; label: string; icon: Component }> = [
  { id: "bom", label: "BOM", icon: ClipboardList },
  { id: "firmware", label: "Firmware", icon: Cpu },
  { id: "wiring", label: "Wiring", icon: Cable },
  { id: "guide", label: "Build guide", icon: BookOpen },
  { id: "workshop", label: "Workshop", icon: Hammer },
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

/** A BOM bucket's total over its priced lines; 'Unpriced' when none of its lines has a price (`costTotal`). */
function bomTotal(key: "aircraft" | "ground_kit" | "fleet"): string {
  const b = bom.value;
  if (!b) return "Unpriced";
  const priced = b.lines.filter((l) => l.bucket === key && l.line_usd !== null && l.line_usd !== undefined).length;
  return costTotal(b.totals[key].usd, priced);
}

const unpricedNames = computed(() => {
  const t = bom.value?.totals;
  return t ? [...t.aircraft.unpriced, ...t.ground_kit.unpriced, ...t.fleet.unpriced] : [];
});

// The engine's bucket keys as the page names them.
const BUCKET_LABEL: Record<string, string> = { aircraft: "Aircraft", ground_kit: "Ground kit", fleet: "Fleet" };

function bucketLabel(key: string): string {
  return BUCKET_LABEL[key] ?? sentence(key.replace(/_/g, " "));
}

function csvEscape(v: unknown): string {
  const s = v === null || v === undefined ? "" : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function downloadCsv() {
  if (!bom.value) return;
  const cols: Array<keyof BomLine> = ["bucket", "role", "component_id", "name", "per_aircraft", "spares_per_aircraft", "total_units", "unit_price_usd", "line_usd", "store", "url", "note"];
  const rows = [cols.join(","), ...bom.value.lines.map((l) => cols.map((c) => csvEscape(l[c])).join(","))];
  const t = bom.value.totals;
  rows.push("", `totals for ${t.quantity} aircraft`, `aircraft,${t.aircraft.usd ?? "unpriced"}`, `ground_kit,${t.ground_kit.usd ?? "unpriced"}`, `fleet,${t.fleet.usd ?? "unpriced"}`);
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

// The wiring rows' keys (rotorforge_engine/outputs/wiring.py Wire) as column headings; a key the page does not know is spelt out.
const WIRING_HEADER: Record<string, string> = { n: "No.", frm: "From", to: "To", carries: "Carries", gauge: "Gauge", note: "Note", current_a: "Current (A)" };
const wiringCols = computed(() => (wiring.value && wiring.value.length ? Object.keys(wiring.value[0]) : []));

function wiringHeader(key: string): string {
  return WIRING_HEADER[key] ?? sentence(key.replace(/_/g, " "));
}

function wiringCell(v: unknown): string {
  if (typeof v === "number") return num(v, 1);
  if (v === null || v === undefined) return "n/a";
  return String(v);
}

const guideUrl = computed(() => `/api/builds/${encodeURIComponent(props.run_id)}/guide?format=html`);
</script>

<template>
  <div data-testid="outputs">
    <p v-if="run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run.status === 'error'" class="rf-alert-danger" role="alert">{{ run.error }}</p>
    <p v-else-if="!build" class="text-sm text-muted">This run is a refusal, so it has no outputs.</p>
    <template v-else>
      <div role="tablist" aria-label="Outputs" class="rf-tabs">
        <button
          v-for="(t, i) in TABS"
          :id="`tab-${t.id}`"
          :key="t.id"
          type="button"
          role="tab"
          :aria-selected="tab === t.id"
          :aria-controls="`panel-${t.id}`"
          :tabindex="tab === t.id ? 0 : -1"
          class="rf-tab"
          @click="select(t.id)"
          @keydown="onTabKey($event, i)"
        >
          <component :is="t.icon" class="h-4 w-4" aria-hidden="true" />
          {{ t.label }}
        </button>
      </div>

      <!-- BOM -->
      <div v-show="tab === 'bom'" id="panel-bom" role="tabpanel" aria-labelledby="tab-bom" class="rf-card mt-4">
        <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <div>
            <label for="bom-quantity" class="rf-label">Quantity</label>
            <input id="bom-quantity" v-model.number="quantity" type="number" min="1" step="1" class="rf-input mt-1" aria-describedby="bom-quantity-help" />
            <p id="bom-quantity-help" class="rf-help">Aircraft to build</p>
          </div>
          <div>
            <label for="bom-prop-sets" class="rf-label">Spare propeller sets per aircraft</label>
            <input id="bom-prop-sets" v-model.number="propSets" type="number" min="0" step="0.5" class="rf-input mt-1" aria-describedby="bom-prop-sets-help" />
            <p id="bom-prop-sets-help" class="rf-help">User policy; schools typically keep 2 to 5</p>
          </div>
          <div>
            <label for="bom-extra-packs" class="rf-label">Extra packs per aircraft</label>
            <input id="bom-extra-packs" v-model.number="extraPacks" type="number" min="0" step="1" class="rf-input mt-1" aria-describedby="bom-extra-packs-help" />
            <p id="bom-extra-packs-help" class="rf-help">Beyond the count derived from the sortie schedule</p>
          </div>
          <div>
            <label for="bom-sorties" class="rf-label">Sorties per day</label>
            <input id="bom-sorties" v-model.number="sortiesPerDay" type="number" min="1" step="1" class="rf-input mt-1" aria-describedby="bom-sorties-help" />
            <p id="bom-sorties-help" class="rf-help">Sizes the packs in rotation</p>
          </div>
          <div>
            <label for="bom-charge" class="rf-label">Charge time (min)</label>
            <input id="bom-charge" v-model.number="chargeTimeMin" type="number" min="1" step="1" class="rf-input mt-1" aria-describedby="bom-charge-help" />
            <p id="bom-charge-help" class="rf-help">Per pack, from the charger</p>
          </div>
        </div>
        <p v-if="bomError" class="rf-alert-danger mt-3" role="alert">{{ bomError }}</p>
        <template v-if="bom">
          <dl class="mt-4 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4" data-testid="bom-totals" :aria-busy="bomLoading">
            <div class="rf-tile">
              <dt class="rf-tile-label">Aircraft × {{ bom.totals.quantity }}</dt>
              <dd class="rf-tile-value" data-testid="bom-total-aircraft">{{ bomTotal("aircraft") }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Ground kit</dt>
              <dd class="rf-tile-value" data-testid="bom-total-ground-kit">{{ bomTotal("ground_kit") }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Fleet</dt>
              <dd class="rf-tile-value" data-testid="bom-total-fleet">{{ bomTotal("fleet") }}</dd>
            </div>
            <div class="rf-tile">
              <dt class="rf-tile-label">Packs per aircraft</dt>
              <dd class="rf-tile-value" data-testid="bom-packs">{{ bom.totals.packs_per_aircraft }}</dd>
              <dd class="text-xs text-muted">{{ bom.totals.packs_over_life === null ? "Cycle life not counted" : `Over the design life: ${bom.totals.packs_over_life}` }}</dd>
            </div>
          </dl>
          <p v-if="unpricedNames.length" class="rf-alert-warn mt-3 flex items-start gap-2 text-xs" data-testid="bom-unpriced">
            <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden="true" />
            <span v-if="unpricedNames.length === bom.lines.length">No part of this build has a US-shipping price in the catalogue yet, so the totals are unpriced.</span>
            <span v-else>Unpriced: {{ unpricedNames.join("; ") }}</span>
          </p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="rf-btn" @click="downloadCsv"><Download class="h-4 w-4" aria-hidden="true" />Download CSV</button>
            <a class="rf-btn" :href="bomJsonUrl" download><Download class="h-4 w-4" aria-hidden="true" />Download JSON</a>
          </div>
          <div class="rf-scroll mt-3">
            <table class="rf-table rf-table-wrap" data-testid="bom-table">
              <thead>
                <tr>
                  <th scope="col">Bucket</th>
                  <th scope="col">Role</th>
                  <th scope="col">Part</th>
                  <th scope="col" class="text-right">Per aircraft</th>
                  <th scope="col" class="text-right">Spares</th>
                  <th scope="col" class="text-right">Total units</th>
                  <th scope="col" class="text-right">Unit price</th>
                  <th scope="col" class="text-right">Line total</th>
                  <th scope="col">Note</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(l, i) in bom.lines" :key="i">
                  <td class="text-xs">{{ bucketLabel(l.bucket) }}</td>
                  <td class="font-medium" :title="l.role">{{ roleLabel(l.role) }}</td>
                  <td>
                    {{ l.name }}
                    <a v-if="l.url" :href="l.url" target="_blank" rel="noopener noreferrer" class="rf-link mt-0.5 flex items-center gap-1 text-xs">{{ storeLabel(l.store) || "Store" }}<ExternalLink class="h-4 w-4" aria-hidden="true" /></a>
                  </td>
                  <td class="text-right tabular-nums">{{ num(l.per_aircraft, 1) }}</td>
                  <td class="text-right tabular-nums">{{ num(l.spares_per_aircraft, 1) }}</td>
                  <td class="text-right font-semibold text-ink tabular-nums">{{ num(l.total_units, 1) }}</td>
                  <td class="text-right whitespace-nowrap capitalize" :class="l.unit_price_usd === null ? 'text-muted' : ''">{{ usd(l.unit_price_usd) }}</td>
                  <td class="text-right whitespace-nowrap capitalize" :class="l.line_usd === null ? 'text-muted' : ''">{{ usd(l.line_usd) }}</td>
                  <td class="min-w-48 text-xs leading-relaxed text-muted">{{ l.note ? noteSentence(l.note) : "" }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </div>

      <!-- Firmware -->
      <div v-show="tab === 'firmware'" id="panel-firmware" role="tabpanel" aria-labelledby="tab-firmware" class="rf-card mt-4">
        <p v-if="tabError.firmware" class="rf-alert-danger" role="alert">{{ tabError.firmware }}</p>
        <p v-else-if="!firmware" class="text-sm text-muted">Loading</p>
        <div v-else class="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <section>
            <div class="flex flex-wrap items-center gap-2">
              <h3 class="text-sm font-semibold">{{ firmware.firmware === "betaflight" ? "Betaflight CLI" : "ArduPilot parameters" }}</h3>
              <span class="rf-badge-neutral">{{ firmware.firmware ? firmwareLabel(firmware.firmware) : "n/a" }} firmware</span>
            </div>
            <pre v-if="firmware.firmware === 'betaflight'" class="rf-scroll mt-2 bg-surface-2 p-3 font-mono text-xs leading-relaxed text-text">{{ firmware.betaflight.join("\n") }}</pre>
            <div v-else class="rf-scroll mt-2">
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
            <details v-if="firmware.firmware !== 'betaflight' && firmware.betaflight.length" class="mt-3 text-xs">
              <summary class="cursor-pointer font-medium text-text">Betaflight equivalent</summary>
              <pre class="rf-scroll mt-2 bg-surface-2 p-3 font-mono text-xs leading-relaxed text-text">{{ firmware.betaflight.join("\n") }}</pre>
            </details>
          </section>
          <section>
            <h3 class="text-sm font-semibold">Bench steps</h3>
            <ol class="mt-2 list-inside list-decimal space-y-1 text-sm">
              <li v-for="s in firmware.bench_steps" :key="s">{{ sentence(s) }}</li>
            </ol>
          </section>
        </div>
      </div>

      <!-- Wiring -->
      <div v-show="tab === 'wiring'" id="panel-wiring" role="tabpanel" aria-labelledby="tab-wiring" class="rf-card mt-4">
        <p v-if="tabError.wiring" class="rf-alert-danger" role="alert">{{ tabError.wiring }}</p>
        <p v-else-if="!wiring" class="text-sm text-muted">Loading</p>
        <div v-else class="rf-scroll">
          <table class="rf-table" data-testid="wiring-table">
            <thead>
              <tr>
                <th v-for="c in wiringCols" :key="c" scope="col">{{ wiringHeader(c) }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(w, i) in wiring" :key="i">
                <td v-for="c in wiringCols" :key="c" :class="c === 'note' ? 'text-xs text-muted' : ''">
                  <div v-if="c === 'note' || c === 'carries'" class="max-w-xs whitespace-normal">{{ wiringCell(w[c]) }}</div>
                  <template v-else>{{ wiringCell(w[c]) }}</template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Guide -->
      <div v-show="tab === 'guide'" id="panel-guide" role="tabpanel" aria-labelledby="tab-guide" class="rf-card mt-4">
        <p v-if="tabError.guide" class="rf-alert-danger" role="alert">{{ tabError.guide }}</p>
        <p v-else-if="guideHtml === null" class="text-sm text-muted">Loading</p>
        <template v-else>
          <p class="mb-3 flex flex-wrap gap-2 text-sm">
            <a class="rf-btn" :href="guideUrl" target="_blank" rel="noopener"><ExternalLink class="h-4 w-4" aria-hidden="true" />Open the guide in a new tab</a>
            <a class="rf-btn" :href="`/api/builds/${encodeURIComponent(run_id)}/guide`" download><Download class="h-4 w-4" aria-hidden="true" />Download Markdown</a>
          </p>
          <iframe title="Build guide" sandbox="" class="h-[70vh] w-full rounded-lg border border-edge bg-surface" :srcdoc="guideHtml" data-testid="guide-frame"></iframe>
        </template>
      </div>

      <!-- Workshop -->
      <div v-show="tab === 'workshop'" id="panel-workshop" role="tabpanel" aria-labelledby="tab-workshop" class="rf-card mt-4">
        <p class="text-sm text-text">The workshop equipment and consumables for this build, sized by quantity, technicians and throughput, are on the workshop page, where this build is preselected.</p>
        <a :href="`/workshop?run_id=${run_id}`" class="rf-btn-primary mt-3" data-testid="outputs-workshop-link"><Hammer class="h-4 w-4" aria-hidden="true" />Open the workshop page</a>
      </div>
    </template>
  </div>
</template>
