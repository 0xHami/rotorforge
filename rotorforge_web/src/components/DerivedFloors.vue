<script setup lang="ts">
// The margins the engine derived from the design lifetime and mission profile (rotorforge_engine/margins.py),
// with the origin the engine recorded for each. Shown live in Mode 2 and on every result (WEB-018).
import { computed } from "vue";

import { humanize, sentence } from "../lib/labels";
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

/** The design life as the engine saw it: a single flight, a reusable airframe, or unknown. */
function designLife(v: unknown): string {
  return v === true ? "single flight" : v === false ? "reusable airframe" : "n/a";
}

const rows = computed<Row[]>(() => {
  const d = props.derived;
  if (!d) return [];
  const n = (k: string) => (typeof d[k] === "number" ? (d[k] as number) : null);
  const s = (k: string) => (typeof d[k] === "string" ? sentence(d[k] as string) : "");
  const lifetime = `Design life: ${designLife(d.single_flight)}; pack reused: ${yesNo(d.pack_reused)}`;
  const out: Row[] = [];
  if (n("reserve_pct") !== null) out.push({ key: "reserve_pct", label: "Reserve at landing", value: `${num(n("reserve_pct"), 1)} %`, origin: lifetime });
  if (n("hover_floor") !== null) out.push({ key: "hover_floor", label: "Hover thrust-to-weight floor", value: num(n("hover_floor"), 2), origin: s("hover_floor_origin") });
  if (n("cruise_authority_floor") !== null)
    out.push({
      key: "cruise_authority_floor",
      label: "Cruise-authority floor",
      value: num(n("cruise_authority_floor"), 2),
      origin: n("gust_ms") !== null ? `At cruise airspeed plus a ${windSpeed(n("gust_ms"))} gust` : "",
    });
  if (n("thermal_fraction_max") !== null)
    out.push({ key: "thermal_fraction_max", label: "Motor thermal fraction (max)", value: num(n("thermal_fraction_max"), 2), origin: s("thermal_origin") });
  if (n("esc_headroom") !== null) out.push({ key: "esc_headroom", label: "ESC headroom", value: num(n("esc_headroom"), 2), origin: lifetime });
  if (n("hover_share") !== null) out.push({ key: "hover_share", label: "Hover share", value: num(n("hover_share"), 2), origin: "Mission profile" });
  if (n("gust_ms") !== null) out.push({ key: "gust_ms", label: "Gust", value: windSpeed(n("gust_ms")), origin: "The requirement, or the wind speed times the policy gust factor" });
  if (n("mission_minutes") !== null) out.push({ key: "mission_minutes", label: "Mission time", value: minutes(n("mission_minutes")), origin: "Estimated from the mission" });
  if (n("ambient_derate") !== null) out.push({ key: "ambient_derate", label: "Ambient thrust derate", value: num(n("ambient_derate"), 3), origin: "Air temperature" });
  for (const [k, v] of Object.entries(d)) {
    if (out.some((r) => r.key === k) || k.endsWith("_origin") || k === "single_flight" || k === "pack_reused") continue;
    out.push({ key: k, label: humanize(k), value: typeof v === "number" ? num(v, 3) : String(v), origin: "" });
  }
  return out;
});
</script>

<template>
  <div data-testid="derived-floors">
    <p v-if="!rows.length" class="text-sm text-muted">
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
            <th scope="row" class="text-left font-medium">{{ r.label }}</th>
            <td class="whitespace-nowrap font-medium tabular-nums text-ink" :data-testid="`derived-${r.key}`">{{ r.value }}</td>
            <td class="min-w-64 text-muted whitespace-normal">{{ r.origin || "n/a" }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
