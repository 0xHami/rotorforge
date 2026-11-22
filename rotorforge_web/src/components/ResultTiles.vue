<script setup lang="ts">
// The headline tiles of a build (ResultHeader and the Mode 2 preview share them): layout, prop, cells, AUW,
// hover, range, TWR with cruise authority beside it, cost, confidence. Units follow the global toggle.
// Every value element carries only its number so the tests can read it; the context sits on the line below.
import { BatteryCharging, DollarSign, Fan, Gauge, Layers, Route, Scale, ShieldCheck, Timer, Wind } from "lucide-vue-next";

import { computed } from "vue";

import { sentence } from "../lib/labels";
import type { Build } from "../lib/types";
import { costTotal, distancePrimary, massPrimary, num, pct, ratio } from "../lib/units";

const props = defineProps<{ build: Build; compact?: boolean }>();

// each bucket's cost over its priced lines only: a bucket with no price reads 'Unpriced', never $0
function bucket(key: string, total: number | null): { text: string; unpriced: number } {
  const parts = props.build.parts.filter((p) => p.bucket === key);
  const priced = parts.filter((p) => p.line_usd !== null && p.line_usd !== undefined).length;
  return { text: costTotal(total, priced), unpriced: parts.length - priced };
}
const aircraftCost = computed(() => bucket("aircraft", props.build.cost_aircraft_usd));
const costNote = computed(() => {
  const a = aircraftCost.value;
  const word = (t: string) => (t === "Unpriced" ? "unpriced" : t);
  const missing = a.text !== "Unpriced" && a.unpriced ? `${a.unpriced} ${a.unpriced === 1 ? "part" : "parts"} unpriced; ` : "";
  const g = bucket("ground_kit", props.build.cost_ground_kit_usd).text;
  const f = bucket("fleet", props.build.cost_fleet_usd).text;
  return sentence(`${missing}ground kit ${word(g)}, fleet ${word(f)}`);
});
</script>

<template>
  <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5" :class="compact ? 'gap-2' : 'gap-3'" data-testid="result-tiles">
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <Layers class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Layout</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-layout"><span class="capitalize">{{ build.layout }}</span></div>
      <div class="text-xs text-muted">{{ build.performance.rotors }} rotors</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <Fan class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Propeller</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-prop">{{ num(build.performance.prop_in, 1) }} in</div>
      <div class="text-xs text-muted">Diameter</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <BatteryCharging class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Cells</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-cells">{{ build.performance.cells }}S</div>
      <div class="text-xs text-muted">Nominal {{ num(build.performance.pack_v_nom, 1) }} V</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <Scale class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">All-up mass</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-auw">{{ massPrimary(build.performance.auw_g) }}</div>
      <div class="text-xs text-muted">Cargo {{ massPrimary(build.performance.cargo_g) }}</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <Timer class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Hover</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-hover">{{ num(build.performance.hover_min, 1) }} min</div>
      <div class="text-xs text-muted">At {{ pct(build.performance.hover_throttle_fraction) }} throttle</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <Route class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Range</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-range">{{ distancePrimary(build.performance.range_km) }}</div>
      <div class="text-xs text-muted">Cruise {{ num(build.performance.cruise_min, 1) }} min</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <Gauge class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Thrust-to-weight</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-twr">{{ ratio(build.performance.twr_derated) }}</div>
      <div class="text-xs text-muted">Derated; {{ ratio(build.performance.twr_published) }} before the derate</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <Wind class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Cruise authority</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-cruise-authority">{{ ratio(build.performance.cruise_authority) }}</div>
      <div class="text-xs text-muted">Thrust available over the need at cruise with gust</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <DollarSign class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Cost</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-cost">{{ aircraftCost.text }}</div>
      <div class="text-xs text-muted">{{ costNote }}</div>
    </div>
    <div class="rf-tile">
      <div class="flex items-center gap-1.5">
        <ShieldCheck class="h-4 w-4 shrink-0 text-action" aria-hidden="true" />
        <span class="rf-tile-label">Confidence</span>
      </div>
      <div class="rf-tile-value" data-testid="tile-confidence">{{ pct(build.confidence.score) }}</div>
      <div class="text-xs text-muted">From {{ build.confidence.samples.toLocaleString("en-US") }} samples</div>
    </div>
  </div>
</template>
