<script setup lang="ts">
// The headline tiles of a build (ResultHeader and the Mode 2 preview share them): layout, prop, cells, AUW,
// hover, range, TWR with cruise authority beside it, cost, confidence. Units follow the global toggle.
import type { Build } from "../lib/types";
import { distancePrimary, massPrimary, num, pct, ratio, usd } from "../lib/units";

defineProps<{ build: Build; compact?: boolean }>();
</script>

<template>
  <div class="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5" data-testid="result-tiles">
    <div class="rf-tile">
      <div class="rf-tile-label">Layout</div>
      <div class="rf-tile-value" data-testid="tile-layout">{{ build.layout }} · {{ build.performance.rotors }} rotors</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">Propeller</div>
      <div class="rf-tile-value" data-testid="tile-prop">{{ num(build.performance.prop_in, 1) }} in</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">Cells</div>
      <div class="rf-tile-value" data-testid="tile-cells">{{ build.performance.cells }}S · {{ num(build.performance.pack_v_nom, 1) }} V</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">All-up mass</div>
      <div class="rf-tile-value" data-testid="tile-auw">{{ massPrimary(build.performance.auw_g) }}</div>
      <div class="text-xs text-slate-500">cargo {{ massPrimary(build.performance.cargo_g) }}</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">Hover</div>
      <div class="rf-tile-value" data-testid="tile-hover">{{ num(build.performance.hover_min, 1) }} min</div>
      <div class="text-xs text-slate-500">at {{ pct(build.performance.hover_throttle_fraction) }} throttle</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">Range</div>
      <div class="rf-tile-value" data-testid="tile-range">{{ distancePrimary(build.performance.range_km) }}</div>
      <div class="text-xs text-slate-500">cruise {{ num(build.performance.cruise_min, 1) }} min</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">Thrust-to-weight</div>
      <div class="rf-tile-value" data-testid="tile-twr">{{ ratio(build.performance.twr_derated) }}</div>
      <div class="text-xs text-slate-500">derated · {{ ratio(build.performance.twr_published) }} published</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">Cruise authority</div>
      <div class="rf-tile-value" data-testid="tile-cruise-authority">{{ ratio(build.performance.cruise_authority) }}</div>
      <div class="text-xs text-slate-500">thrust over the need at cruise + gust</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">Cost</div>
      <div class="rf-tile-value" data-testid="tile-cost">{{ usd(build.cost_aircraft_usd) }}</div>
      <div class="text-xs text-slate-500">ground kit {{ usd(build.cost_ground_kit_usd) }} · fleet {{ usd(build.cost_fleet_usd) }}</div>
    </div>
    <div class="rf-tile">
      <div class="rf-tile-label">Confidence</div>
      <div class="rf-tile-value" data-testid="tile-confidence">{{ pct(build.confidence.score) }}</div>
      <div class="text-xs text-slate-500">{{ build.confidence.samples.toLocaleString("en-US") }} samples</div>
    </div>
  </div>
</template>
