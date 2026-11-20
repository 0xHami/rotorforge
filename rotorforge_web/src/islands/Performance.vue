<script setup lang="ts">
// Mass table and performance numbers (WEB-006): hover, cruise, range, climb and ceiling display strings,
// landing voltage, max payload, tip Mach, CG, footprint; the requirement checks with their margins.
import { CircleCheck, CircleX } from "lucide-vue-next";
import { computed } from "vue";

import { sentence } from "../lib/labels";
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
    { label: "All-up mass", value: mass(p.auw_g), note: `Empty ${mass(p.empty_g)}, cargo ${mass(p.cargo_g)}` },
    { label: "Hover thrust per rotor", value: mass(p.hover_thrust_per_rotor_g), note: `Across ${p.rotors} rotors with ${num(p.prop_in, 1)} in propellers` },
    { label: "Hover throttle", value: pct(p.hover_throttle_fraction), note: "Of the derated maximum thrust" },
    {
      label: "Hover current and power",
      value: `${num(p.hover_current_a, 1)} A, ${num(p.hover_power_w, 0)} W`,
      note: `Pack ${p.cells}S, ${num(p.pack_v_nom, 1)} V nominal, ${num(p.pack_wh, 0)} Wh`,
    },
    { label: "Hover endurance", value: minutes(p.hover_min), note: "Down to the reserve" },
    { label: "Cruise speed", value: speed(p.cruise_speed_kmh), note: p.cruise_speed_origin ? `Origin: ${p.cruise_speed_origin}` : undefined },
    { label: "Cruise power and time", value: `${num(p.cruise_power_w, 0)} W, ${minutes(p.cruise_min)}` },
    { label: "Range", value: distance(p.range_km) },
    { label: "Thrust-to-weight", value: `${ratio(p.twr_derated)} derated, ${ratio(p.twr_published)} before the derate` },
    { label: "Cruise authority", value: ratio(p.cruise_authority), note: "Derated maximum thrust over the thrust needed at cruise airspeed plus gust" },
    { label: "Climb rate", value: climb, note: p.climb_rate_clamped ? "Display clamped at the solver's limit" : undefined },
    { label: "Ceiling", value: ceiling, note: p.ceiling_clamped ? "Display clamped" : undefined },
    { label: "Landing voltage", value: `${num(p.landing_cell_v, 2)} V per cell` },
    { label: "Maximum payload", value: mass(p.max_payload_g), note: "Extra cargo liftable at the required thrust-to-weight with this battery" },
    { label: "Mission time", value: p.mission_minutes === null ? "n/a" : minutes(p.mission_minutes) },
    { label: "Tip Mach", value: p.tip_mach === null ? "n/a" : num(p.tip_mach, 3), note: "At full throttle" },
    {
      label: "Centre of gravity offset",
      value: p.cg_offset_mm_full === null ? "n/a" : `${lengthMm(p.cg_offset_mm_full)} at take-off, ${p.cg_offset_mm_empty === null ? "n/a" : lengthMm(p.cg_offset_mm_empty)} empty`,
    },
    { label: "Wheelbase and tip clearance", value: `${lengthMm(p.wheelbase_mm)}, tip gap ${lengthMm(p.tip_clearance_mm)}` },
    {
      label: "Footprint",
      value: p.overall_diameter_mm === null ? "n/a" : lengthMm(p.overall_diameter_mm),
      note: p.footprint_folded_mm ? `Folded ${p.footprint_folded_mm.map((x) => num(x, 0)).join(" × ")} mm` : "Across the propeller tips, unfolded",
    },
    { label: "Efficiency", value: `${num(p.efficiency_g_per_w, 2)} g/W` },
    {
      label: "Packs over the design life",
      value: p.packs_over_life === null ? "n/a" : String(p.packs_over_life),
      note: p.pack_cycle_life ? `Cycle life ${p.pack_cycle_life}${p.design_life_flights ? `, ${p.design_life_flights} flights` : ""}` : "Cycle life not published",
    },
    {
      label: "Full-throttle current",
      value: p.motor_max_current_a === null ? "n/a" : `${num(p.motor_max_current_a, 1)} A`,
      note: `Per motor on this propeller at full charge, the figure the ESC and wire ratings read. Source: ${ratingSource(p.motor_max_current_source)}`,
    },
  ];
});

// Where the rating current comes from (Performance.motor_max_current_source): a figure measured at full throttle or the coefficient
// model (an upper estimate), the motor's rated current, or a lower limit a point measured below full throttle sets (unverified).
function ratingSource(source: string | null): string {
  if (source === "motor_rating") return "rated current";
  if (source === "part_throttle") return "lower limit, unverified";
  if (source === null) return "n/a";
  return "full-throttle figure";
}

interface ProvenanceStyle {
  label: string;
  badge: string;
}

// The engine's provenance keys for a mass-table row; the label says where the number comes from.
const PROVENANCE: Record<string, ProvenanceStyle> = {
  spec: { label: "Part spec", badge: "rf-badge-ok" },
  policy: { label: "Policy estimate", badge: "rf-badge-warn" },
  computed: { label: "Computed", badge: "rf-badge-accent" },
};

function provenanceOf(key: string): ProvenanceStyle {
  return PROVENANCE[key] ?? { label: sentence(key), badge: "rf-badge-neutral" };
}
</script>

<template>
  <div data-testid="performance">
    <p v-if="run.status === 'loading'" class="text-sm text-muted">Loading</p>
    <p v-else-if="run.status === 'error'" class="rf-alert-danger" role="alert">{{ run.error }}</p>
    <p v-else-if="!build || !perf" class="text-sm text-muted">This run is a refusal, so no performance was computed.</p>
    <div v-else class="grid grid-cols-1 gap-6 lg:grid-cols-2">
      <section aria-labelledby="perf-numbers-title">
        <h3 id="perf-numbers-title" class="text-sm font-semibold">Numbers</h3>
        <div class="rf-scroll mt-2">
          <table class="rf-table" data-testid="performance-table">
            <tbody>
              <tr v-for="r in rows" :key="r.label">
                <th scope="row" class="w-1/3 text-left text-sm font-medium text-text normal-case tracking-normal">{{ r.label }}</th>
                <td>
                  <span class="font-mono">{{ r.value }}</span>
                  <div v-if="r.note" class="text-xs text-muted">{{ r.note }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul v-if="perf.notes.length" class="mt-3 list-inside list-disc text-xs text-muted">
          <li v-for="n in perf.notes" :key="n">{{ sentence(n) }}</li>
        </ul>
      </section>
      <div class="space-y-6">
        <section aria-labelledby="mass-title">
          <h3 id="mass-title" class="text-sm font-semibold">Mass table</h3>
          <div class="rf-scroll mt-2">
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
                  <td>{{ sentence(m.item) }}</td>
                  <td class="font-mono">{{ mass(m.mass_g) }}</td>
                  <td><span :class="provenanceOf(m.provenance).badge">{{ provenanceOf(m.provenance).label }}</span></td>
                </tr>
                <tr class="font-semibold text-ink">
                  <td>All-up mass</td>
                  <td class="font-mono">{{ mass(perf.auw_g) }}</td>
                  <td></td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <section aria-labelledby="checks-title">
          <h3 id="checks-title" class="text-sm font-semibold">Requirement checks</h3>
          <div class="rf-scroll mt-2">
            <table class="rf-table" data-testid="requirement-checks">
              <thead>
                <tr>
                  <th scope="col">Check</th>
                  <th scope="col">Asked</th>
                  <th scope="col">Result</th>
                  <th scope="col">Margin</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="c in build.requirement_checks" :key="c.check">
                  <th scope="row" class="text-left font-normal normal-case tracking-normal">
                    <span class="inline-flex items-center gap-2">
                      <span :class="c.ok ? 'rf-badge-ok' : 'rf-badge-danger'">
                        <CircleCheck v-if="c.ok" class="h-4 w-4" aria-hidden="true" />
                        <CircleX v-else class="h-4 w-4" aria-hidden="true" />
                        {{ c.ok ? "OK" : "FAIL" }}
                      </span>
                      <span class="font-mono text-xs text-text">{{ c.check }}</span>
                    </span>
                  </th>
                  <td>{{ c.asked }}</td>
                  <td>{{ c.got }}</td>
                  <td class="font-mono">{{ c.margin === null || c.margin === undefined ? "n/a" : (c.margin >= 0 ? "+" : "") + pct(c.margin, 1) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>
