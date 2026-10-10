<script setup lang="ts">
// Mass table and performance numbers (WEB-006): hover, cruise, range, climb and ceiling display strings,
// landing voltage, max payload, tip Mach, CG, footprint; the requirement checks with their margins.
import { computed } from "vue";

import { useRun } from "../lib/run";
import { isBuild } from "../lib/types";
import { altitude, distance, lengthMm, mass, minutes, num, pct, ratio, speed } from "../lib/units";

const props = defineProps<{ run_id: string }>();
const run = useRun(props.run_id);
const build = computed(() => (isBuild(run.result) ? run.result : null));
const perf = computed(() => build.value?.performance ?? null);

interface Row {
  label: string;
  value: string;
  note?: string;
}

const rows = computed<Row[]>(() => {
  const p = perf.value;
  if (!p) return [];
  const climb = p.climb_rate_display ?? `${num(p.climb_rate_ms, 1)} m/s`;
  const ceiling = p.ceiling_display ?? (p.ceiling_m === null ? "n/a" : altitude(p.ceiling_m));
  return [
    { label: "All-up mass", value: mass(p.auw_g), note: `empty ${mass(p.empty_g)}, cargo ${mass(p.cargo_g)}` },
    { label: "Hover thrust per rotor", value: mass(p.hover_thrust_per_rotor_g), note: `${p.rotors} rotors, ${num(p.prop_in, 1)} in` },
    { label: "Hover throttle", value: pct(p.hover_throttle_fraction), note: "of derated max thrust" },
    { label: "Hover current and power", value: `${num(p.hover_current_a, 1)} A · ${num(p.hover_power_w, 0)} W`, note: `${p.cells}S, ${num(p.pack_v_nom, 1)} V nominal, ${num(p.pack_wh, 0)} Wh` },
    { label: "Hover endurance", value: minutes(p.hover_min), note: "to the reserve" },
    { label: "Cruise speed", value: speed(p.cruise_speed_kmh), note: p.cruise_speed_origin ? `origin: ${p.cruise_speed_origin}` : undefined },
    { label: "Cruise power and time", value: `${num(p.cruise_power_w, 0)} W · ${minutes(p.cruise_min)}` },
    { label: "Range", value: distance(p.range_km) },
    { label: "Thrust-to-weight", value: `${ratio(p.twr_derated)} derated · ${ratio(p.twr_published)} published` },
    { label: "Cruise authority", value: ratio(p.cruise_authority), note: "derated max thrust over the thrust needed at cruise airspeed + gust" },
    { label: "Climb rate", value: climb, note: p.climb_rate_clamped ? "display clamped at the solver's cap" : undefined },
    { label: "Ceiling", value: ceiling, note: p.ceiling_clamped ? "display clamped" : undefined },
    { label: "Landing voltage", value: `${num(p.landing_cell_v, 2)} V per cell` },
    { label: "Max payload", value: mass(p.max_payload_g), note: "extra cargo liftable at the required TWR with this battery" },
    { label: "Mission time", value: p.mission_minutes === null ? "n/a" : minutes(p.mission_minutes) },
    { label: "Tip Mach", value: p.tip_mach === null ? "n/a" : num(p.tip_mach, 3), note: "at full throttle" },
    { label: "Centre of gravity offset", value: p.cg_offset_mm_full === null ? "n/a" : `${lengthMm(p.cg_offset_mm_full)} at take-off · ${p.cg_offset_mm_empty === null ? "n/a" : lengthMm(p.cg_offset_mm_empty)} empty` },
    { label: "Wheelbase and tip clearance", value: `${lengthMm(p.wheelbase_mm)} · gap ${lengthMm(p.tip_clearance_mm)}` },
    { label: "Footprint", value: p.overall_diameter_mm === null ? "n/a" : lengthMm(p.overall_diameter_mm), note: p.footprint_folded_mm ? `folded ${p.footprint_folded_mm.map((x) => num(x, 0)).join(" × ")} mm` : "across propeller tips, unfolded" },
    { label: "Efficiency", value: `${num(p.efficiency_g_per_w, 2)} g/W` },
    { label: "Packs over the design life", value: p.packs_over_life === null ? "n/a" : String(p.packs_over_life), note: p.pack_cycle_life ? `cycle life ${p.pack_cycle_life}${p.design_life_flights ? `, ${p.design_life_flights} flights` : ""}` : "cycle life not published" },
    { label: "Motor max current", value: p.motor_max_current_a === null ? "n/a" : `${num(p.motor_max_current_a, 1)} A`, note: "per motor at full throttle on this prop and voltage" },
  ];
});

const PROV_CLASS: Record<string, string> = { spec: "bg-emerald-100 text-emerald-900", policy: "bg-amber-100 text-amber-900", computed: "bg-sky-100 text-sky-900" };
</script>

<template>
  <div data-testid="performance">
    <p v-if="run.status === 'loading'" class="text-sm text-slate-500">Loading performance…</p>
    <p v-else-if="run.status === 'error'" class="text-sm text-rose-800" role="alert">{{ run.error }}</p>
    <p v-else-if="!build || !perf" class="text-sm text-slate-500">This run is a refusal: no performance was computed for a build.</p>
    <div v-else class="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <section aria-labelledby="perf-numbers-title">
        <h3 id="perf-numbers-title" class="text-sm font-semibold text-slate-800">Numbers</h3>
        <div class="rf-scroll mt-1">
          <table class="rf-table" data-testid="performance-table">
            <tbody>
              <tr v-for="r in rows" :key="r.label">
                <th scope="row" class="w-1/3 text-left font-medium">{{ r.label }}</th>
                <td>
                  <span class="font-mono">{{ r.value }}</span>
                  <div v-if="r.note" class="text-xs text-slate-500">{{ r.note }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul v-if="perf.notes.length" class="mt-2 list-inside list-disc text-xs text-slate-600">
          <li v-for="n in perf.notes" :key="n">{{ n }}</li>
        </ul>
      </section>
      <div class="space-y-4">
        <section aria-labelledby="mass-title">
          <h3 id="mass-title" class="text-sm font-semibold text-slate-800">Mass table</h3>
          <div class="rf-scroll mt-1">
            <table class="rf-table" data-testid="mass-table">
              <thead>
                <tr>
                  <th scope="col">Item</th>
                  <th scope="col">Mass</th>
                  <th scope="col">Provenance</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(m, i) in build.mass_table" :key="i">
                  <td>{{ m.item }}</td>
                  <td class="font-mono whitespace-nowrap">{{ mass(m.mass_g) }}</td>
                  <td><span class="rf-badge" :class="PROV_CLASS[m.provenance] ?? 'bg-slate-100 text-slate-800'">{{ m.provenance }}</span></td>
                </tr>
                <tr class="font-semibold">
                  <td>All-up mass</td>
                  <td class="font-mono whitespace-nowrap">{{ mass(perf.auw_g) }}</td>
                  <td></td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <section aria-labelledby="checks-title">
          <h3 id="checks-title" class="text-sm font-semibold text-slate-800">Requirement checks</h3>
          <div class="rf-scroll mt-1">
            <table class="rf-table" data-testid="requirement-checks">
              <thead>
                <tr>
                  <th scope="col">Check</th>
                  <th scope="col">Asked</th>
                  <th scope="col">Got</th>
                  <th scope="col">Margin</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="c in build.requirement_checks" :key="c.check">
                  <th scope="row" class="text-left font-mono text-xs font-normal">
                    <span class="rf-badge mr-1" :class="c.ok ? 'bg-emerald-100 text-emerald-900' : 'bg-rose-100 text-rose-900'">{{ c.ok ? "OK" : "FAIL" }}</span>{{ c.check }}
                  </th>
                  <td>{{ c.asked }}</td>
                  <td>{{ c.got }}</td>
                  <td class="font-mono whitespace-nowrap">{{ c.margin === null || c.margin === undefined ? "n/a" : (c.margin >= 0 ? "+" : "") + pct(c.margin, 1) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>
