<script setup lang="ts">
// Margins are the user's choice (WEB-017): a profile with a one-line meaning each, and under "Advanced" every
// user-adjustable policy value with its default, its limit and its meaning, from /api/policy/margins. A limit
// side the API sends as null is open (WEB-026): the limit line reads "Allowed {min} to {max}", "At least {min}"
// or "At most {max}", and the input carries it as its accessible description. The panel is collapsed by default
// and shows a badge when anything is non-default. A bad override comes back from the engine as an `inputs`
// refusal (or a feasibility note); the caller passes that reason in as `inlineError`.
// Profile names (conservative, standard, minimal) are the API's identifiers and keep their spelling.
import { ChevronDown, ChevronRight, CircleX, RotateCcw, Save, X } from "lucide-vue-next";
import { computed, onMounted, ref } from "vue";

import { api, errorMessage } from "../lib/api";
import { marginLabel, sentence } from "../lib/labels";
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
  return parts.join(", ");
});
const profileNames = computed(() => Object.keys(info.value?.profiles ?? { conservative: 1, standard: 1, minimal: 1 }));
/** The selected profile's one-line meaning, in the API's words, then the floor no profile may cross. */
const meaningLine = computed(() => {
  const meaning = info.value?.profile_meanings[profile.value];
  const base = meaning ? `Meaning: ${meaning}.` : "Margin regime for this build; lower margins never change the physics.";
  return info.value ? `${base} Thrust-to-weight can never go below ${info.value.hard_floor_twr}.` : base;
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

/** A policy value for display; a missing one reads n/a. */
function shown(v: number | string | null | undefined): string {
  return v === null || v === undefined || (typeof v === "number" && Number.isNaN(v)) ? "n/a" : String(v);
}

/** The override limit in words. Assumes a null (or absent) side is open, as the API sends it and the engine applies
 *  it; a choice has no numeric limit (the engine checks it against its choices), and a value open on both sides has
 *  no limit line. */
function limitText(a: AdjustableValue): string | null {
  if (a.choices) return null;
  const lo = typeof a.min === "number" ? a.min : null;
  const hi = typeof a.max === "number" ? a.max : null;
  if (lo !== null && hi !== null) return `Allowed ${lo} to ${hi}`;
  if (lo !== null) return `At least ${lo}`;
  if (hi !== null) return `At most ${hi}`;
  return null;
}

const helpId = (a: AdjustableValue) => id(`ov-${a.key}-help`);
const limitId = (a: AdjustableValue) => id(`ov-${a.key}-limit`);
/** The input's description: the values line, then the limit line when there is one. */
const describedBy = (a: AdjustableValue) => (limitText(a) ? `${helpId(a)} ${limitId(a)}` : helpId(a));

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
  presetMessage.value = `Preset "${name}" applied`;
}

async function savePreset() {
  const name = presetName.value.trim();
  if (!name) return;
  try {
    await api.post("/api/margin-presets", { name, profile: profile.value, overrides: overrides.value });
    presets.value = await api.get<Preset[]>("/api/margin-presets");
    presetMessage.value = `Preset "${name}" saved`;
    presetName.value = "";
  } catch (e) {
    presetMessage.value = errorMessage(e);
  }
}

async function deletePreset(name: string) {
  try {
    await api.delete(`/api/margin-presets/${encodeURIComponent(name)}`);
    presets.value = presets.value.filter((p) => p.name !== name);
    presetMessage.value = `Preset "${name}" deleted`;
  } catch (e) {
    presetMessage.value = errorMessage(e);
  }
}
</script>

<template>
  <section class="rf-card" data-testid="margins-panel" aria-labelledby="margins-title">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 id="margins-title" class="text-sm font-semibold">
        <button type="button" class="rf-btn" :aria-expanded="open" :aria-controls="id('margins-body')" @click="open = !open">
          <ChevronDown v-if="open" class="h-4 w-4" aria-hidden="true" />
          <ChevronRight v-else class="h-4 w-4" aria-hidden="true" />
          Margins
        </button>
      </h3>
      <span v-if="nonDefault" class="rf-badge-warn" data-testid="margins-badge">{{ badge }}</span>
      <span v-else class="text-xs text-muted">Policy defaults ({{ profile }})</span>
    </div>
    <p v-if="inlineError" class="rf-alert-danger mt-3 flex items-start gap-2" role="alert" data-testid="margins-error">
      <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span>{{ inlineError }}</span>
    </p>
    <div :id="id('margins-body')" v-show="open" class="mt-4 space-y-4">
      <p v-if="loadError" class="rf-alert-danger flex items-start gap-2" role="alert">
        <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
        <span>{{ loadError }}</span>
      </p>
      <div>
        <label :for="id('margin_profile')" class="rf-label">Margin profile</label>
        <select
          :id="id('margin_profile')"
          class="rf-input mt-1"
          data-testid="field-margin_profile"
          :aria-describedby="`${id('margin_profile')}-help`"
          :value="profile"
          @change="onProfile"
        >
          <option v-for="p in profileNames" :key="p" :value="p">{{ p }}<template v-if="p === 'conservative'"> (default)</template></option>
        </select>
        <p :id="`${id('margin_profile')}-help`" class="rf-help">{{ meaningLine }}</p>
      </div>

      <div>
        <button type="button" class="rf-btn" :aria-expanded="advanced" :aria-controls="id('margins-advanced')" @click="advanced = !advanced">
          <ChevronDown v-if="advanced" class="h-4 w-4" aria-hidden="true" />
          <ChevronRight v-else class="h-4 w-4" aria-hidden="true" />
          Advanced
        </button>
        <fieldset :id="id('margins-advanced')" v-show="advanced" class="mt-3 rounded-xl border border-edge p-4" data-testid="field-margin_overrides">
          <legend class="float-left w-full text-sm font-medium text-ink">Overrides for this build</legend>
          <p class="rf-help clear-both mb-3">Every user-adjustable value: leave a field blank to use the profile value. Keys and ranges are validated by the engine.</p>
          <div class="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div
              v-for="a in info?.user_adjustable ?? []"
              :key="a.key"
              class="rounded-lg border border-edge bg-surface-2/50 p-3"
              :data-testid="`margin-override-${a.key}`"
            >
              <label :for="id(`ov-${a.key}`)" class="rf-label">{{ marginLabel(a.key) }}</label>
              <select
                v-if="a.choices"
                :id="id(`ov-${a.key}`)"
                class="rf-input mt-1"
                :aria-describedby="describedBy(a)"
                :value="overrides[a.key] ?? ''"
                @change="onOverrideChoice(a, $event)"
              >
                <option value="">Profile value ({{ shown(profileValue(a)) }})</option>
                <option v-for="c in a.choices" :key="c" :value="c">{{ c }}</option>
              </select>
              <input
                v-else
                :id="id(`ov-${a.key}`)"
                type="number"
                class="rf-input mt-1"
                step="any"
                :min="a.min ?? undefined"
                :max="a.max ?? undefined"
                :aria-describedby="describedBy(a)"
                :placeholder="shown(profileValue(a))"
                :value="overrides[a.key] ?? ''"
                @input="onOverrideNumber(a, $event)"
              />
              <p :id="helpId(a)" class="rf-help">
                Default {{ shown(a.default) }}; {{ profile }} {{ shown(profileValue(a)) }}<template v-if="a.choices">; choices {{ a.choices.join(", ") }}</template>
              </p>
              <p v-if="limitText(a)" :id="limitId(a)" class="rf-help" data-testid="margin-limit">{{ limitText(a) }}</p>
              <p v-if="a.meaning" class="rf-help">{{ sentence(a.meaning) }}</p>
            </div>
          </div>
          <div class="mt-3 flex flex-wrap items-center gap-2">
            <button type="button" class="rf-btn" data-testid="margins-reset" @click="reset"><RotateCcw class="h-4 w-4" aria-hidden="true" />Reset to defaults</button>
          </div>
        </fieldset>
      </div>

      <div class="rounded-lg border border-edge p-3">
        <h4 class="text-sm font-semibold">Presets</h4>
        <div class="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label :for="id('preset-apply')" class="rf-label">Saved presets</label>
            <select :id="id('preset-apply')" class="rf-input mt-1" value="" @change="applyPreset">
              <option value="">Apply a saved preset</option>
              <option v-for="p in presets" :key="p.name" :value="p.name">{{ p.name }} ({{ p.profile }}, {{ Object.keys(p.overrides ?? {}).length }} overrides)</option>
            </select>
          </div>
          <div>
            <label :for="id('preset-name')" class="rf-label">Save the current margins as</label>
            <div class="mt-1 flex gap-2">
              <input :id="id('preset-name')" type="text" class="rf-input" placeholder="Preset name" v-model="presetName" />
              <button type="button" class="rf-btn shrink-0" @click="savePreset"><Save class="h-4 w-4" aria-hidden="true" />Save preset</button>
            </div>
          </div>
        </div>
        <ul v-if="presets.length" class="mt-3 flex flex-wrap gap-1.5 text-xs">
          <li v-for="p in presets" :key="p.name" class="flex items-center gap-1 rounded-md bg-surface-2 py-0.5 pr-1 pl-2">
            {{ p.name }}
            <button type="button" class="rounded p-0.5 text-muted hover:bg-surface hover:text-danger" :aria-label="`Delete the preset ${p.name}`" @click="deletePreset(p.name)">
              <X class="h-4 w-4" aria-hidden="true" />
            </button>
          </li>
        </ul>
        <p v-if="presetMessage" class="rf-help" role="status">{{ presetMessage }}</p>
      </div>
    </div>
  </section>
</template>
