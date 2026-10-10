<script setup lang="ts">
// Global metric / imperial toggle (WEB-014); the choice is persisted in localStorage by lib/units.
import { setUnits, units, type UnitSystem } from "../lib/units";

function onChange(e: Event) {
  setUnits((e.target as HTMLSelectElement).value as UnitSystem);
}
</script>

<template>
  <div class="flex items-center gap-1.5 text-xs text-slate-600">
    <label for="units-toggle">Units</label>
    <select
      id="units-toggle"
      class="rounded-md border border-slate-300 bg-white px-1.5 py-0.5 text-xs text-slate-800"
      data-testid="units-toggle"
      :value="units"
      @change="onChange"
    >
      <option value="metric">metric</option>
      <option value="imperial">imperial</option>
    </select>
  </div>
</template>
