<script setup lang="ts">
// Margins are the user's choice (WEB-017): a profile with a one-line meaning each, and under "Advanced" every
// user-adjustable policy value with its default, allowed range and meaning, from /api/policy/margins. The panel
// is collapsed by default and shows a badge when anything is non-default. A bad override comes back from the
// engine as an `inputs` refusal (or a feasibility note); the caller passes that reason in as `inlineError`.
import { computed, onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import type { AdjustableValue, MarginsInfo } from "../lib/types";

const props = withDefaults(defineProps<{ fields: Record<string, unknown>; inlineError?: string | null; idPrefix?: string }>(), {
  inlineError: null,
  idPrefix: "rf",
});

const id = (n: string) => `${props.idPrefix}-${n}`;
const info = ref<MarginsInfo | null>(null);
const loadError = ref<string | null>(null);
const open = ref(false);
const advanced = ref(false);

interface Preset {
  name: string;
  profile: string;
  overrides: Record<string, number | string>;
  owner: string | null;
}
const presets = ref<Preset[]>([]);
const presetName = ref("");
const presetMessage = ref<string | null>(null);

const profile = computed(() => (props.fields.margin_profile as string | undefined) ?? "conservative");
const overrides = computed<Record<string, number | string>>(() => {
  const v = props.fields.margin_overrides;
  return v && typeof v === "object" ? (v as Record<string, number | string>) : {};
});
const overrideCount = computed(() => Object.keys(overrides.value).length);
const nonDefault = computed(() => profile.value !== "conservative" || overrideCount.value > 0);
const badge = computed(() => {
  const parts: string[] = [];
  if (profile.value !== "conservative") parts.push(profile.value);
  if (overrideCount.value) parts.push(`${overrideCount.value} override${overrideCount.value === 1 ? "" : "s"}`);
  return parts.join(" · ");
});

onMounted(async () => {
  try {
    info.value = await api.get<MarginsInfo>("/api/policy/margins");
  } catch (e) {
    loadError.value = errorMessage(e);
  }
  try {
    presets.value = await api.get<Preset[]>("/api/margin-presets");
  } catch {
    presets.value = [];
  }
});

function onProfile(e: Event) {
  const v = (e.target as HTMLSelectElement).value;
  if (v === "conservative") delete props.fields.margin_profile;
  else props.fields.margin_profile = v;
}

function profileValue(a: AdjustableValue): number | string {
  const p = info.value?.profiles[profile.value];
  return p && a.key in p ? p[a.key] : a.default;
}

function setOverride(key: string, value: number | string | undefined) {
  const next = { ...overrides.value };
  if (value === undefined || value === "" || (typeof value === "number" && Number.isNaN(value))) delete next[key];
  else next[key] = value;
  if (Object.keys(next).length) props.fields.margin_overrides = next;
  else delete props.fields.margin_overrides;
}

function onOverrideNumber(a: AdjustableValue, e: Event) {
  const raw = (e.target as HTMLInputElement).value;
  setOverride(a.key, raw === "" ? undefined : parseFloat(raw));
}

function onOverrideChoice(a: AdjustableValue, e: Event) {
  const raw = (e.target as HTMLSelectElement).value;
  setOverride(a.key, raw === "" ? undefined : raw);
}

function reset() {
  delete props.fields.margin_overrides;
  delete props.fields.margin_profile;
}

function applyPreset(e: Event) {
  const name = (e.target as HTMLSelectElement).value;
  const p = presets.value.find((x) => x.name === name);
  if (!p) return;
  if (p.profile && p.profile !== "conservative") props.fields.margin_profile = p.profile;
  else delete props.fields.margin_profile;
  if (Object.keys(p.overrides ?? {}).length) props.fields.margin_overrides = { ...p.overrides };
  else delete props.fields.margin_overrides;
  presetMessage.value = `preset "${name}" applied`;
}

async function savePreset() {
  const name = presetName.value.trim();
  if (!name) return;
  try {
    await api.post("/api/margin-presets", { name, profile: profile.value, overrides: overrides.value });
    presets.value = await api.get<Preset[]>("/api/margin-presets");
    presetMessage.value = `preset "${name}" saved`;
    presetName.value = "";
  } catch (e) {
    presetMessage.value = errorMessage(e);
  }
}

async function deletePreset(name: string) {
  try {
    await api.delete(`/api/margin-presets/${encodeURIComponent(name)}`);
    presets.value = presets.value.filter((p) => p.name !== name);
    presetMessage.value = `preset "${name}" deleted`;
  } catch (e) {
    presetMessage.value = errorMessage(e);
  }
}
</script>

<template>
  <section class="rf-card" data-testid="margins-panel" aria-labelledby="margins-title">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 id="margins-title" class="text-sm font-semibold text-slate-800">
        <button type="button" class="rf-btn" :aria-expanded="open" :aria-controls="id('margins-body')" @click="open = !open">
          <span aria-hidden="true">{{ open ? "▾" : "▸" }}</span> Margins
        </button>
      </h3>
      <span v-if="nonDefault" class="rf-badge bg-amber-100 text-amber-900" data-testid="margins-badge">{{ badge }}</span>
      <span v-else class="text-xs text-slate-500">policy defaults ({{ profile }})</span>
    </div>
    <p v-if="inlineError" class="mt-2 rounded-md border border-rose-300 bg-rose-50 p-2 text-sm text-rose-900" role="alert" data-testid="margins-error">
      {{ inlineError }}
    </p>
    <div :id="id('margins-body')" v-show="open" class="mt-3 space-y-3">
      <p v-if="loadError" class="text-sm text-rose-700" role="alert">{{ loadError }}</p>
      <div>
        <label :for="id('margin_profile')" class="rf-label">Margin profile</label>
        <select :id="id('margin_profile')" class="rf-input" data-testid="field-margin_profile" :aria-describedby="`${id('margin_profile')}-help`" :value="profile" @change="onProfile">
          <option v-for="p in Object.keys(info?.profiles ?? { conservative: 1, standard: 1, minimal: 1 })" :key="p" :value="p">
            {{ p }}<template v-if="info?.profile_meanings[p]"> — {{ info.profile_meanings[p] }}</template>
          </option>
        </select>
        <p :id="`${id('margin_profile')}-help`" class="rf-help">
          {{ info?.profile_meanings[profile] ?? "Margin regime for this build; lower margins never change the physics." }}
          <template v-if="info"> Thrust-to-weight can never go below {{ info.hard_floor_twr }}.</template>
        </p>
      </div>

      <div>
        <button type="button" class="rf-btn" :aria-expanded="advanced" :aria-controls="id('margins-advanced')" @click="advanced = !advanced">
          <span aria-hidden="true">{{ advanced ? "▾" : "▸" }}</span> Advanced
        </button>
        <fieldset :id="id('margins-advanced')" v-show="advanced" class="mt-2 rounded-md border border-slate-200 p-2" data-testid="field-margin_overrides">
          <legend class="px-1 text-sm font-medium text-slate-800">Overrides for this build</legend>
          <p class="rf-help mb-2">Every user-adjustable value: leave blank to use the profile value. Keys and ranges are validated by the engine.</p>
          <div class="grid grid-cols-1 gap-2 md:grid-cols-2">
            <div v-for="a in info?.user_adjustable ?? []" :key="a.key" class="rounded border border-slate-100 p-2">
              <label :for="id(`ov-${a.key}`)" class="rf-label font-mono text-xs">{{ a.key }}</label>
              <select v-if="a.choices" :id="id(`ov-${a.key}`)" class="rf-input" :value="overrides[a.key] ?? ''" @change="onOverrideChoice(a, $event)">
                <option value="">profile value ({{ profileValue(a) }})</option>
                <option v-for="c in a.choices" :key="c" :value="c">{{ c }}</option>
              </select>
              <input
                v-else
                :id="id(`ov-${a.key}`)"
                type="number"
                class="rf-input"
                step="any"
                :min="a.min ?? undefined"
                :max="a.max ?? undefined"
                :placeholder="String(profileValue(a))"
                :value="overrides[a.key] ?? ''"
                @input="onOverrideNumber(a, $event)"
              />
              <p class="rf-help">
                default {{ a.default }} · {{ profile }} {{ profileValue(a) }}
                <template v-if="a.min !== null && a.max !== null"> · allowed {{ a.min }} to {{ a.max }}</template>
                <template v-if="a.choices"> · {{ a.choices.join(" / ") }}</template>
              </p>
              <p v-if="a.meaning" class="rf-help">{{ a.meaning }}</p>
            </div>
          </div>
          <div class="mt-2 flex flex-wrap items-center gap-2">
            <button type="button" class="rf-btn" data-testid="margins-reset" @click="reset">Reset to defaults</button>
          </div>
        </fieldset>
      </div>

      <div class="rounded-md border border-slate-200 p-2">
        <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <div>
            <label :for="id('preset-apply')" class="rf-label">Saved presets</label>
            <select :id="id('preset-apply')" class="rf-input" value="" @change="applyPreset">
              <option value="">— apply a saved preset —</option>
              <option v-for="p in presets" :key="p.name" :value="p.name">{{ p.name }} ({{ p.profile }}, {{ Object.keys(p.overrides ?? {}).length }} overrides)</option>
            </select>
          </div>
          <div>
            <label :for="id('preset-name')" class="rf-label">Save the current margins as</label>
            <div class="flex gap-2">
              <input :id="id('preset-name')" type="text" class="rf-input" placeholder="preset name" v-model="presetName" />
              <button type="button" class="rf-btn shrink-0" @click="savePreset">Save preset</button>
            </div>
          </div>
        </div>
        <ul v-if="presets.length" class="mt-2 flex flex-wrap gap-1 text-xs">
          <li v-for="p in presets" :key="p.name" class="flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5">
            {{ p.name }}
            <button type="button" class="text-slate-500 hover:text-rose-700" :aria-label="`Delete preset ${p.name}`" @click="deletePreset(p.name)">×</button>
          </li>
        </ul>
        <p v-if="presetMessage" class="rf-help" role="status">{{ presetMessage }}</p>
      </div>
    </div>
  </section>
</template>
