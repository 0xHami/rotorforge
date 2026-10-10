<script setup lang="ts">
// Mode 1 (WEB-003): load a saved profile, edit the fields, Build -> the result page. A refusal that computed
// nothing (bad inputs, no run id) is shown here; one with a run id has its own page like any other result.
import { sentence } from "../lib/labels";
import { ChevronDown, ChevronRight, CircleX, Save, Wrench } from "lucide-vue-next";
import { computed, onMounted, reactive, ref, watch } from "vue";

import RefusalBanner from "../components/RefusalBanner.vue";
import { api, errorMessage } from "../lib/api";
import { fieldsFromRequirement, invalidFromRefusal, marginsErrorFrom, resultUrl, runBuild } from "../lib/build";
import { LIFETIME_FIELDS, MARGIN_FIELDS, cleanFields, loadRequirementSchema, type RequirementSchema } from "../lib/schema";
import type { Profile, Refusal, RunResult } from "../lib/types";
import LifetimePanel from "./LifetimePanel.vue";
import MarginsPanel from "./MarginsPanel.vue";
import RequirementForm from "./RequirementForm.vue";

const props = defineProps<{ profile?: string | null }>();

const schema = ref<RequirementSchema | null>(null);
const profiles = ref<Profile[]>([]);
const selected = ref<string>("");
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

function replaceFields(next: Record<string, unknown>) {
  for (const k of Object.keys(fields)) delete fields[k];
  Object.assign(fields, next);
}

function loadProfile(name: string) {
  selected.value = name;
  const p = profiles.value.find((x) => x.name === name);
  replaceFields(p ? fieldsFromRequirement(p.requirement) : {});
  refusal.value = null;
  lastResult.value = null;
  error.value = null;
  const url = new URL(location.href);
  if (name) url.searchParams.set("profile", name);
  else url.searchParams.delete("profile");
  history.replaceState(null, "", url.toString());
}

onMounted(async () => {
  try {
    const [s, ps] = await Promise.all([loadRequirementSchema(), api.get<Profile[]>("/api/profiles")]);
    schema.value = s;
    profiles.value = ps;
    if (props.profile && ps.some((p) => p.name === props.profile)) loadProfile(props.profile);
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
            <option v-for="p in profiles" :key="p.name" :value="p.name">{{ sentence(p.name) }}<template v-if="p.owner"> ({{ p.owner }})</template></option>
          </select>
          <p class="rf-help">A profile is a saved requirement set. Load one, change what you like, then build.</p>
        </div>
        <button type="button" class="rf-btn-primary sm:mb-5" data-testid="build-button" :disabled="building || !schema" @click="build">
          <Wrench class="h-4 w-4" aria-hidden="true" />{{ building ? "Building" : "Build" }}
        </button>
      </div>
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
