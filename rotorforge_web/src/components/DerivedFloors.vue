<script setup lang="ts">
// The margins the engine derived from the design lifetime and mission profile (rotorforge_engine/margins.py),
// with the origin the engine recorded for each. Shown live in Mode 2 and on every result (WEB-018).
import { computed } from "vue";

import type { DerivedMargins } from "../lib/types";
import { minutes, num, windSpeed } from "../lib/units";

const props = defineProps<{ derived: DerivedMargins | null | undefined }>();

interface Row {
  key: string;
  label: string;
  value: string;
  origin: string;
}

function yesNo(v: unknown): string {
  return v === true ? "yes" : v === false ? "no" : "n/a";
}

const rows = computed<Row[]>(() => {
  const d = props.derived;
  if (!d) return [];
  const n = (k: string) => (typeof d[k] === "number" ? (d[k] as number) : null);
  const s = (k: string) => (typeof d[k] === "string" ? (d[k] as string) : "");
  const lifetime = `single flight: ${yesNo(d.single_flight)}; pack reused: ${yesNo(d.pack_reused)}`;
  const out: Row[] = [];
  if (n("reserve_pct") !== null) out.push({ key: "reserve_pct", label: "Reserve at landing", value: `${num(n("reserve_pct"), 1)} %`, origin: lifetime });
  if (n("hover_floor") !== null) out.push({ key: "hover_floor", label: "Hover thrust-to-weight floor", value: num(n("hover_floor"), 2), origin: s("hover_floor_origin") });
  if (n("cruise_authority_floor") !== null)
    out.push({
      key: "cruise_authority_floor",
      label: "Cruise-authority floor",
      value: num(n("cruise_authority_floor"), 2),
      origin: n("gust_ms") !== null ? `at cruise airspeed plus a ${windSpeed(n("gust_ms"))} gust` : "",
    });
  if (n("thermal_fraction_max") !== null)
    out.push({ key: "thermal_fraction_max", label: "Motor thermal fraction (max)", value: num(n("thermal_fraction_max"), 2), origin: s("thermal_origin") });
  if (n("esc_headroom") !== null) out.push({ key: "esc_headroom", label: "ESC headroom", value: num(n("esc_headroom"), 2), origin: lifetime });
  if (n("hover_share") !== null) out.push({ key: "hover_share", label: "Hover share", value: num(n("hover_share"), 2), origin: "mission profile" });
  if (n("gust_ms") !== null) out.push({ key: "gust_ms", label: "Gust", value: windSpeed(n("gust_ms")), origin: "requirement, or wind speed × policy gust factor" });
  if (n("mission_minutes") !== null) out.push({ key: "mission_minutes", label: "Mission time", value: minutes(n("mission_minutes")), origin: "estimated from the mission" });
  if (n("ambient_derate") !== null) out.push({ key: "ambient_derate", label: "Ambient thrust derate", value: num(n("ambient_derate"), 3), origin: "air temperature" });
  for (const [k, v] of Object.entries(d)) {
    if (out.some((r) => r.key === k) || k.endsWith("_origin") || k === "single_flight" || k === "pack_reused") continue;
    out.push({ key: k, label: k.replace(/_/g, " "), value: typeof v === "number" ? num(v, 3) : String(v), origin: "" });
  }
  return out;
});
</script>

<template>
  <div data-testid="derived-floors">
    <p v-if="!rows.length" class="text-sm text-slate-500">
      Derived floors appear with the first result: live as you type in Mode 2, after Build in Mode 1, and on every result page.
    </p>
    <div v-else class="rf-scroll">
      <table class="rf-table">
        <thead>
          <tr>
            <th scope="col">Derived margin</th>
            <th scope="col">Value</th>
            <th scope="col">Origin</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.key">
            <th scope="row" class="text-left font-medium text-slate-800">{{ r.label }}</th>
            <td class="font-mono whitespace-nowrap" :data-testid="`derived-${r.key}`">{{ r.value }}</td>
            <td class="text-slate-600">{{ r.origin }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
