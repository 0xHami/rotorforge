<script setup lang="ts">
// Design lifetime and mission profile (WEB-018): flights the airframe must survive, pack reuse, hover share,
// precision landing, gust. Shows the floors the engine derived from them (reserve, hover floor, thermal
// fraction, ESC headroom, cruise-authority floor) with their origin, from the latest result's margins.derived.
import { computed, ref, watch } from "vue";

import DerivedFloors from "../components/DerivedFloors.vue";
import type { RequirementSchema } from "../lib/schema";
import type { DerivedMargins } from "../lib/types";
import { imperialHint } from "../lib/units";

const props = withDefaults(
  defineProps<{
    fields: Record<string, unknown>;
    schema: RequirementSchema | null;
    derived?: DerivedMargins | null;
    idPrefix?: string;
  }>(),
  { derived: null, idPrefix: "rf" },
);

const id = (n: string) => `${props.idPrefix}-${n}`;
const desc = (n: string) => props.schema?.byName[n]?.description ?? "";

type LifeMode = "reusable" | "single" | "n";
const lifeMode = computed<LifeMode>(() => {
  const v = props.fields.design_life_flights;
  if (v === undefined || v === null) return "reusable";
  return v === 1 ? "single" : "n";
});
const nFlights = ref<number>(typeof props.fields.design_life_flights === "number" && props.fields.design_life_flights > 1 ? props.fields.design_life_flights : 100);

function set(name: string, value: unknown) {
  if (value === undefined || value === null || value === "") delete props.fields[name];
  else props.fields[name] = value;
}

function onLifeMode(e: Event) {
  const m = (e.target as HTMLSelectElement).value as LifeMode;
  if (m === "reusable") set("design_life_flights", undefined);
  else if (m === "single") set("design_life_flights", 1);
  else set("design_life_flights", nFlights.value);
}

function onNFlights(e: Event) {
  const v = parseInt((e.target as HTMLInputElement).value, 10);
  if (!Number.isNaN(v) && v >= 2) {
    nFlights.value = v;
    set("design_life_flights", v);
  }
}

function onPackReused(e: Event) {
  const v = (e.target as HTMLSelectElement).value;
  set("pack_reused", v === "" ? undefined : v === "true");
}

const hoverShareSet = computed(() => typeof props.fields.hover_share === "number");
function onHoverShareSet(e: Event) {
  if ((e.target as HTMLInputElement).checked) set("hover_share", typeof props.fields.hover_share === "number" ? props.fields.hover_share : 0.5);
  else set("hover_share", undefined);
}
function onHoverShare(e: Event) {
  set("hover_share", parseFloat((e.target as HTMLInputElement).value));
}

function onPrecision(e: Event) {
  set("precision_landing", (e.target as HTMLInputElement).checked);
}

function onGust(e: Event) {
  const raw = (e.target as HTMLInputElement).value;
  set("gust_ms", raw === "" ? undefined : parseFloat(raw));
}

const gustHint = computed(() => (typeof props.fields.gust_ms === "number" ? imperialHint(props.fields.gust_ms, "m/s") : null));

watch(
  () => props.fields.design_life_flights,
  (v) => {
    if (typeof v === "number" && v > 1) nFlights.value = v;
  },
);
</script>

<template>
  <section class="rf-card" data-testid="lifetime-panel" aria-labelledby="lifetime-title">
    <h3 id="lifetime-title" class="text-sm font-semibold">Design lifetime and mission profile</h3>
    <p class="rf-help">The margins that protect cumulative heat and pack cycle life follow these; the physics does not change.</p>
    <div class="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
      <div>
        <label :for="id('design_life_flights')" class="rf-label">Design life</label>
        <select
          :id="id('design_life_flights')"
          class="rf-input mt-1"
          data-testid="field-design_life_flights"
          :aria-describedby="`${id('design_life_flights')}-help`"
          :value="lifeMode"
          @change="onLifeMode"
        >
          <option value="reusable">Reusable for years (default)</option>
          <option value="single">Single flight</option>
          <option value="n">A set number of flights</option>
        </select>
        <p :id="`${id('design_life_flights')}-help`" class="rf-help">{{ desc("design_life_flights") }}</p>
        <div v-if="lifeMode === 'n'" class="mt-3">
          <label :for="id('design_life_n')" class="rf-label">Flights</label>
          <input :id="id('design_life_n')" type="number" min="2" step="1" class="rf-input mt-1" :value="nFlights" @input="onNFlights" />
        </div>
      </div>
      <div>
        <label :for="id('pack_reused')" class="rf-label">Pack reused</label>
        <select
          :id="id('pack_reused')"
          class="rf-input mt-1"
          data-testid="field-pack_reused"
          :aria-describedby="`${id('pack_reused')}-help`"
          :value="fields.pack_reused === undefined ? '' : String(fields.pack_reused)"
          @change="onPackReused"
        >
          <option value="">Engine default</option>
          <option value="true">Yes, recharged and flown again</option>
          <option value="false">No, flown once</option>
        </select>
        <p :id="`${id('pack_reused')}-help`" class="rf-help">{{ desc("pack_reused") }}</p>
      </div>
      <div>
        <div class="flex items-center gap-2">
          <input :id="id('hover_share_set')" type="checkbox" class="h-4 w-4 rounded border-edge accent-action" :checked="hoverShareSet" @change="onHoverShareSet" />
          <label :for="id('hover_share_set')" class="rf-label">Set the hover share</label>
        </div>
        <div class="mt-3 flex flex-wrap items-baseline justify-between gap-x-3">
          <label :for="id('hover_share')" class="rf-label">Hover share</label>
          <span class="font-mono text-xs text-muted">{{ hoverShareSet ? (fields.hover_share as number).toFixed(2) : "Engine default by mission class" }}</span>
        </div>
        <input
          :id="id('hover_share')"
          type="range"
          min="0"
          max="1"
          step="0.05"
          class="mt-1 w-full accent-action"
          data-testid="field-hover_share"
          :aria-describedby="`${id('hover_share')}-help`"
          :disabled="!hoverShareSet"
          :value="hoverShareSet ? (fields.hover_share as number) : 0.5"
          @input="onHoverShare"
        />
        <p :id="`${id('hover_share')}-help`" class="rf-help">{{ desc("hover_share") }}</p>
      </div>
      <div>
        <div class="flex items-start gap-2">
          <input
            :id="id('precision_landing')"
            type="checkbox"
            class="mt-1 h-4 w-4 rounded border-edge accent-action"
            data-testid="field-precision_landing"
            :aria-describedby="`${id('precision_landing')}-help`"
            :checked="(fields.precision_landing as boolean | undefined) ?? true"
            @change="onPrecision"
          />
          <div>
            <label :for="id('precision_landing')" class="rf-label">Precision landing</label>
            <p :id="`${id('precision_landing')}-help`" class="rf-help">{{ desc("precision_landing") }}</p>
          </div>
        </div>
        <label :for="id('gust_ms')" class="rf-label mt-4">Gust (m/s)</label>
        <div class="mt-1 flex items-center gap-2">
          <input
            :id="id('gust_ms')"
            type="number"
            min="0"
            step="any"
            class="rf-input"
            data-testid="field-gust_ms"
            :aria-describedby="`${id('gust_ms')}-help`"
            placeholder="Wind speed times the policy gust factor"
            :value="(fields.gust_ms as number | undefined) ?? ''"
            @input="onGust"
          />
          <span v-if="gustHint" class="shrink-0 text-xs text-muted">{{ gustHint }}</span>
        </div>
        <p :id="`${id('gust_ms')}-help`" class="rf-help">{{ desc("gust_ms") }}</p>
      </div>
    </div>
    <h4 class="mt-5 text-sm font-semibold">Derived floors</h4>
    <DerivedFloors class="mt-2" :derived="derived" />
  </section>
</template>
