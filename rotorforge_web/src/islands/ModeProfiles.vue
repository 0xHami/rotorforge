<script setup lang="ts">
// Mode 1 (WEB-003): load a saved profile, edit the fields, Build -> the result page. A refusal that computed
// nothing (bad inputs, no run id) is shown here; one with a run id has its own page like any other result.
// A seeded profile shows what the engine answers to it and who checked it (WEB-031), for as long as the fields are the
// profile's own; `?design=` loads a design of the library the same way. Under that line stands the design's description (WEB-034).
import { sentence } from "../lib/labels";
import { ChevronDown, ChevronRight, CircleX, Save, Wrench } from "lucide-vue-next";
import { computed, onMounted, reactive, ref, watch } from "vue";

import DesignDescription from "../components/DesignDescription.vue";
import RefusalBanner from "../components/RefusalBanner.vue";
import VerifiedLine from "../components/VerifiedLine.vue";
import { api, errorMessage } from "../lib/api";
import { fieldsFromRequirement, invalidFromRefusal, marginsErrorFrom, resultUrl, runBuild } from "../lib/build";
import { LIFETIME_FIELDS, MARGIN_FIELDS, cleanFields, loadRequirementSchema, type RequirementSchema } from "../lib/schema";
import type { DesignRecord, Profile, Refusal, RunResult } from "../lib/types";
import LifetimePanel from "./LifetimePanel.vue";
import MarginsPanel from "./MarginsPanel.vue";
import RequirementForm from "./RequirementForm.vue";

const props = defineProps<{ profile?: string | null; design?: string | null }>();

const schema = ref<RequirementSchema | null>(null);
const profiles = ref<Profile[]>([]);
const selected = ref<string>("");
const design = ref<DesignRecord | null>(null);
const fields = reactive<Record<string, unknown>>({});
const building = ref(false);
const error = ref<string | null>(null);
const refusal = ref<Refusal | null>(null);
const lastResult = ref<RunResult | null>(null);
const saveName = ref("");
const saveMessage = ref<string | null>(null);

const marginsError = computed(() => marginsErrorFrom(lastResult.value, null));
const invalid = computed(() => invalidFromRefusal(refusal.value));
const derived = computed(() => lastResult.value?.margins?.derived ?? null);
const exclude = [...LIFETIME_FIELDS, ...MARGIN_FIELDS];
const payloadPreview = computed(() => JSON.stringify(cleanFields(fields), null, 1));

// the profiles in the order the picker lists them: the reference aircraft, the foundational types, other shared profiles, the user's own
const groups = computed(() => {
  const shared = profiles.value.filter((p) => !p.owner);
  const of = (origin: string) => shared.filter((p) => p.verification?.origin === origin);
  return [
    { label: "Reference aircraft", items: of("reference") },
    { label: "Foundational types", items: of("type") },
    { label: "Shared profiles", items: shared.filter((p) => !p.verification) },
    { label: "Your profiles", items: profiles.value.filter((p) => !!p.owner) },
  ].filter((g) => g.items.length > 0);
});

/** The answer the engine gave a profile, after its name in the list: its confidence, or that it is refused. */
function answer(p: Profile): string {
  const v = p.verification;
  if (!v) return "";
  return v.outcome === "build" && v.confidence != null ? ` (${(v.confidence * 100).toFixed(1)} %)` : " (refused)";
}

/** The fields in one canonical text, so two sets of fields compare whatever order they were typed in. */
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    const o = value as Record<string, unknown>;
    return `{${Object.keys(o).sort().map((k) => `${JSON.stringify(k)}:${canonical(o[k])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

const loadedFields = ref<string>("");
const untouched = computed(() => loadedFields.value !== "" && canonical(cleanFields(fields)) === loadedFields.value);
const verification = computed(() => (untouched.value ? (profiles.value.find((p) => p.name === selected.value)?.verification ?? null) : null));
const designShown = computed(() => (untouched.value && !selected.value ? design.value : null));
// the description of the design the line is about: it stands and goes with the line
const description = computed(() => (verification.value ? verification.value.description : designShown.value?.description) ?? null);

function replaceFields(next: Record<string, unknown>) {
  for (const k of Object.keys(fields)) delete fields[k];
  Object.assign(fields, next);
  loadedFields.value = canonical(cleanFields(next));
}

function loadProfile(name: string) {
  selected.value = name;
  design.value = null;
  const p = profiles.value.find((x) => x.name === name);
  replaceFields(p ? fieldsFromRequirement(p.requirement) : {});
  refusal.value = null;
  lastResult.value = null;
  error.value = null;
  const url = new URL(location.href);
  if (name) url.searchParams.set("profile", name);
  else url.searchParams.delete("profile");
  url.searchParams.delete("design");
  history.replaceState(null, "", url.toString());
}

onMounted(async () => {
  try {
    const [s, ps] = await Promise.all([loadRequirementSchema(), api.get<Profile[]>("/api/profiles")]);
    schema.value = s;
    profiles.value = ps;
    if (props.profile && ps.some((p) => p.name === props.profile)) loadProfile(props.profile);
    else if (props.design) {
      const d = await api.get<DesignRecord>(`/api/designs/${encodeURIComponent(props.design)}`);
      design.value = d;
      replaceFields(fieldsFromRequirement(d.requirement));
    }
  } catch (e) {
    error.value = errorMessage(e);
  }
});

async function build() {
  building.value = true;
  error.value = null;
  refusal.value = null;
  try {
    const r = await runBuild(fields);
    lastResult.value = r;
    const url = resultUrl(r);
    if (url) {
      location.assign(url);
      return;
    }
    if (r.ok === false) refusal.value = r; // computed nothing: shown here, the margins panel gets its reason
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    building.value = false;
  }
}

function rerunUnder(profile: string) {
  fields.margin_profile = profile;
  void build();
}

async function saveProfile() {
  const name = saveName.value.trim();
  if (!name) return;
  try {
    const row = await api.post<Profile>("/api/profiles", { name, requirement: cleanFields(fields) });
    profiles.value = [...profiles.value.filter((p) => p.name !== row.name), row];
    selected.value = row.name;
    saveMessage.value = `Saved the profile "${row.name}"`;
    saveName.value = "";
  } catch (e) {
    saveMessage.value = errorMessage(e);
  }
}

watch(
  fields,
  () => {
    if (refusal.value) refusal.value = null;
  },
  { deep: true },
);
</script>

<template>
  <div class="space-y-4" data-testid="mode-profiles">
    <div class="rf-card">
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
        <div>
          <label for="profile-select" class="rf-label">Profile</label>
          <select id="profile-select" class="rf-input mt-1" :value="selected" @change="loadProfile(($event.target as HTMLSelectElement).value)">
            <option value="">Start from an empty requirement</option>
            <optgroup v-for="g in groups" :key="g.label" :label="g.label">
              <option v-for="p in g.items" :key="`${p.owner ?? ''}/${p.name}`" :value="p.name">{{ sentence(p.name) }}{{ p.owner ? ` (${p.owner})` : answer(p) }}</option>
            </optgroup>
          </select>
          <p class="rf-help">A profile is a saved requirement set. Load one, change what you like, then build.</p>
        </div>
        <button type="button" class="rf-btn-primary sm:mb-5" data-testid="build-button" :disabled="building || !schema" @click="build">
          <Wrench class="h-4 w-4" aria-hidden="true" />{{ building ? "Building" : "Build" }}
        </button>
      </div>
      <VerifiedLine
        v-if="verification"
        :outcome="verification.outcome" :confidence="verification.confidence" :aircraft="verification.aircraft" :constraint="verification.constraint"
        :asked="verification.asked" :possible="verification.possible" :verified-by="verification.verified_by" :verified-on="verification.verified_on"
        :current="verification.current"
      />
      <VerifiedLine
        v-else-if="designShown"
        outcome="build" :design="designShown.name" :confidence="designShown.verifications[designShown.verifications.length - 1]?.confidence ?? designShown.confidence.score"
        :aircraft="null" :verified-by="designShown.verifications[designShown.verifications.length - 1]?.by ?? ''"
        :verified-on="designShown.verifications[designShown.verifications.length - 1]?.on ?? ''" :current="designShown.current"
      />
      <DesignDescription v-if="description" :text="description" class="mt-4" />
    </div>

    <p v-if="error" class="rf-alert-danger flex items-start gap-2" role="alert" data-testid="build-error">
      <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span>{{ error }}</span>
    </p>
    <RefusalBanner v-if="refusal && !marginsError" :refusal="refusal" :can-rerun="true" @rerun="rerunUnder" />

    <p v-if="!schema && !error" class="text-sm text-muted">Loading the requirement schema</p>
    <template v-else-if="schema">
      <RequirementForm :fields="fields" :schema="schema" :exclude="exclude" :invalid="invalid" id-prefix="m1" />
      <LifetimePanel :fields="fields" :schema="schema" :derived="derived" id-prefix="m1" />
      <MarginsPanel :fields="fields" :inline-error="marginsError" id-prefix="m1" />
    </template>

    <div class="rf-card">
      <div class="flex flex-wrap items-end gap-2">
        <div class="grow">
          <label for="save-profile-name" class="rf-label">Save these fields as a profile</label>
          <input id="save-profile-name" type="text" class="rf-input mt-1" placeholder="Profile name" v-model="saveName" />
        </div>
        <button type="button" class="rf-btn" @click="saveProfile"><Save class="h-4 w-4" aria-hidden="true" />Save profile</button>
        <button type="button" class="rf-btn-primary" :disabled="building || !schema" @click="build">
          <Wrench class="h-4 w-4" aria-hidden="true" />{{ building ? "Building" : "Build" }}
        </button>
      </div>
      <p v-if="saveMessage" class="rf-help" role="status">{{ saveMessage }}</p>
      <details class="group mt-3 text-xs text-muted">
        <summary class="flex cursor-pointer list-none items-center gap-1 font-medium hover:text-text [&::-webkit-details-marker]:hidden">
          <ChevronRight class="h-4 w-4 group-open:hidden" aria-hidden="true" />
          <ChevronDown class="hidden h-4 w-4 group-open:block" aria-hidden="true" />
          Fields that will be sent
        </summary>
        <pre class="rf-scroll mt-2 bg-surface-2 p-2 font-mono text-text" data-testid="fields-preview">{{ payloadPreview }}</pre>
      </details>
    </div>
  </div>
</template>
