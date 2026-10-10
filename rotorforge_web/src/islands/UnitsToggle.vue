<script setup lang="ts">
// Global metric / imperial toggle (WEB-014); the choice is persisted in localStorage by lib/units.
import { setUnits, units, type UnitSystem } from "../lib/units";

function onChange(e: Event) {
  setUnits((e.target as HTMLSelectElement).value as UnitSystem);
}
</script>

<template>
  <div class="flex items-center gap-1.5 text-xs text-muted">
    <label for="units-toggle" class="hidden sm:inline">Units</label>
    <select
      id="units-toggle"
      class="rounded-lg border border-edge bg-surface px-2 py-1 text-xs text-text"
      data-testid="units-toggle"
      aria-label="Units"
      :value="units"
      @change="onChange"
    >
      <option value="metric">Metric</option>
      <option value="imperial">Imperial</option>
    </select>
  </div>
</template>
