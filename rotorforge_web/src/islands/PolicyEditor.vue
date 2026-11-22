<script setup lang="ts">
// Policy table editor (WEB-011): every value with its one-line meaning (GET /api/policy describe), edits saved
// with PUT /api/policy under optimistic concurrency (expected_version), a change note and who; the new version
// is shown and the history listed. The engine uses the new version on the next build.
import { CircleCheck, CircleX, RefreshCw, Save, Search } from "lucide-vue-next";
import { computed, onMounted, ref } from "vue";

import { ApiError, api, errorMessage } from "../lib/api";
import { marginLabel } from "../lib/labels";
import type { PolicyDescribe, PolicyPayload } from "../lib/types";

interface HistoryRow {
  id: number;
  version: number;
  created_at: string | null;
  created_by: string | null;
  hash: string;
  changelog_tail: Array<{ version: number; date: string; who: string; change: string }>;
}

const policy = ref<PolicyPayload | null>(null);
const history = ref<HistoryRow[]>([]);
const edits = ref<Record<string, string>>({}); // raw editor text per value name
const changeNote = ref("");
const who = ref("admin");
const saving = ref(false);
const message = ref<string | null>(null);
const error = ref<string | null>(null);
const conflict = ref(false);
const filter = ref("");

const READ_ONLY = new Set(["version", "changelog", "value_sources"]); // value_sources is the record of where a value was read, not a value to tune

function isScalar(v: unknown): v is number | string | boolean {
  return typeof v === "number" || typeof v === "string" || typeof v === "boolean";
}

function asText(v: unknown): string {
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  return JSON.stringify(v, null, 1);
}

async function load() {
  error.value = null;
  conflict.value = false;
  try {
    const [p, h] = await Promise.all([api.get<PolicyPayload>("/api/policy"), api.get<HistoryRow[]>("/api/policy/history")]);
    policy.value = p;
    history.value = h;
    edits.value = {};
  } catch (e) {
    error.value = errorMessage(e);
  }
}

onMounted(load);

const rows = computed<PolicyDescribe[]>(() => {
  const all = (policy.value?.describe ?? []).filter((d) => !READ_ONLY.has(d.name));
  const f = filter.value.trim().toLowerCase();
  return f ? all.filter((d) => d.name.toLowerCase().includes(f) || (d.meaning ?? "").toLowerCase().includes(f)) : all;
});

function currentText(d: PolicyDescribe): string {
  return d.name in edits.value ? edits.value[d.name] : asText(d.value);
}

function isChanged(d: PolicyDescribe): boolean {
  return d.name in edits.value && edits.value[d.name] !== asText(d.value);
}

const changedCount = computed(() => (policy.value?.describe ?? []).filter(isChanged).length);

function onEdit(d: PolicyDescribe, e: Event) {
  const el = e.target as HTMLInputElement | HTMLTextAreaElement;
  edits.value = { ...edits.value, [d.name]: el.type === "checkbox" ? String((el as HTMLInputElement).checked) : el.value };
}

/** Parse the editor text back into the value's type; throws with the field name on bad input. */
function parseValue(d: PolicyDescribe, text: string): unknown {
  if (typeof d.value === "number") {
    const n = Number(text);
    if (text.trim() === "" || Number.isNaN(n)) throw new Error(`${d.name}: "${text}" is not a number`);
    return n;
  }
  if (typeof d.value === "boolean") return text === "true";
  if (typeof d.value === "string") return text;
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(`${d.name}: not valid JSON`);
  }
}

async function save() {
  if (!policy.value) return;
  error.value = null;
  message.value = null;
  conflict.value = false;
  const changed: Record<string, unknown> = {};
  try {
    for (const d of policy.value.describe) if (isChanged(d)) changed[d.name] = parseValue(d, edits.value[d.name]);
  } catch (e) {
    error.value = (e as Error).message;
    return;
  }
  if (!Object.keys(changed).length) {
    message.value = "Nothing changed";
    return;
  }
  saving.value = true;
  try {
    const p = await api.put<PolicyPayload>("/api/policy", { policy: changed, change: changeNote.value, who: who.value || "admin", expected_version: policy.value.version });
    const before = policy.value.version;
    policy.value = p;
    edits.value = {};
    history.value = await api.get<HistoryRow[]>("/api/policy/history");
    message.value =
      p.version > before
        ? `The policy was saved as version ${p.version} (hash ${p.hash}); the engine uses it on the next build`
        : `No value changed; the policy is still version ${p.version}`;
    changeNote.value = "";
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) {
      conflict.value = true;
      error.value = errorMessage(e);
    } else error.value = errorMessage(e);
  } finally {
    saving.value = false;
  }
}

function discard() {
  edits.value = {};
  message.value = null;
  error.value = null;
}
</script>

<template>
  <div data-testid="policy-editor">
    <div v-if="error" class="rf-alert-danger mb-4 flex flex-wrap items-start gap-2" role="alert" data-testid="policy-error">
      <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span class="grow">{{ error }}</span>
      <button v-if="conflict" type="button" class="rf-btn" @click="load"><RefreshCw class="h-4 w-4" aria-hidden="true" />Reload the current version</button>
    </div>
    <p v-if="!policy && !error" class="text-sm text-muted">Loading the policy</p>
    <template v-if="policy">
      <div class="rf-card flex flex-wrap items-center justify-between gap-3">
        <p class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" data-testid="policy-version">
          <span>Policy version <strong class="font-semibold">{{ policy.version }}</strong></span>
          <span class="text-muted">Hash <span class="font-mono text-xs">{{ policy.hash }}</span></span>
          <span v-if="changedCount" class="rf-badge-warn">{{ changedCount }} unsaved change{{ changedCount === 1 ? "" : "s" }}</span>
        </p>
        <div class="relative w-full sm:w-72">
          <label for="policy-filter" class="sr-only">Filter values</label>
          <Search class="pointer-events-none absolute inset-y-0 left-3 my-auto h-4 w-4 text-faint" aria-hidden="true" />
          <input id="policy-filter" type="search" class="rf-input pl-9" placeholder="Filter by name or meaning" v-model="filter" />
        </div>
      </div>

      <div class="rf-scroll mt-4">
        <table class="rf-table" data-testid="policy-table">
          <thead>
            <tr>
              <th scope="col">Value</th>
              <th scope="col">Setting</th>
              <th scope="col">Meaning</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in rows" :key="d.name" :class="isChanged(d) ? 'bg-warn-soft' : ''">
              <th scope="row" class="text-left align-top">
                <label :for="`pol-${d.name}`" class="font-medium" :title="d.name">{{ marginLabel(d.name) }}</label>
              </th>
              <td class="align-top">
                <template v-if="typeof d.value === 'boolean'">
                  <input :id="`pol-${d.name}`" type="checkbox" class="h-4 w-4 rounded border-edge accent-action" :checked="currentText(d) === 'true'" @change="onEdit(d, $event)" />
                </template>
                <input v-else-if="typeof d.value === 'number'" :id="`pol-${d.name}`" type="number" step="any" class="rf-input w-36" :value="currentText(d)" @input="onEdit(d, $event)" />
                <input v-else-if="typeof d.value === 'string'" :id="`pol-${d.name}`" type="text" class="rf-input min-w-48" :value="currentText(d)" @input="onEdit(d, $event)" />
                <textarea v-else :id="`pol-${d.name}`" class="rf-input min-w-64 font-mono text-xs" rows="3" :value="currentText(d)" @input="onEdit(d, $event)"></textarea>
                <span v-if="!isScalar(d.value)" class="rf-help block">Structured value: edit it as JSON</span>
              </td>
              <td class="min-w-72 align-top text-sm whitespace-normal">{{ d.meaning ?? "" }}</td>
            </tr>
            <tr v-if="!rows.length">
              <td colspan="3" class="text-center text-muted">No value matches this filter</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="rf-card mt-4">
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_12rem_auto_auto] sm:items-end">
          <div>
            <label for="policy-change" class="rf-label">Change note</label>
            <input id="policy-change" type="text" class="rf-input mt-1" placeholder="One line: what changed and why" v-model="changeNote" />
          </div>
          <div>
            <label for="policy-who" class="rf-label">Who</label>
            <input id="policy-who" type="text" class="rf-input mt-1" v-model="who" />
          </div>
          <button type="button" class="rf-btn-primary" :disabled="saving || !changedCount" data-testid="policy-save" @click="save">
            <Save class="h-4 w-4" aria-hidden="true" />{{ saving ? "Saving" : "Save as a new version" }}
          </button>
          <button type="button" class="rf-btn" :disabled="!changedCount" @click="discard">Discard edits</button>
        </div>
        <p v-if="message" class="mt-3 flex items-start gap-2 text-sm text-ok" role="status" data-testid="policy-message">
          <CircleCheck class="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{{ message }}</span>
        </p>
      </div>

      <section class="rf-card mt-4" aria-labelledby="policy-history-title">
        <h3 id="policy-history-title" class="text-sm font-semibold">History</h3>
        <div class="rf-scroll mt-3">
          <table class="rf-table" data-testid="policy-history">
            <thead>
              <tr>
                <th scope="col">Version</th>
                <th scope="col">Date</th>
                <th scope="col">Who</th>
                <th scope="col">Change</th>
                <th scope="col">Hash</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="h in [...history].reverse()" :key="h.id">
                <td class="font-semibold">{{ h.version }}</td>
                <td class="text-xs">{{ h.changelog_tail[0]?.date ?? (h.created_at ? h.created_at.slice(0, 10) : "n/a") }}</td>
                <td class="text-xs">{{ h.changelog_tail[0]?.who ?? h.created_by ?? "n/a" }}</td>
                <td class="min-w-64 text-sm whitespace-normal">{{ h.changelog_tail[0]?.change ?? "" }}</td>
                <td class="font-mono text-xs">{{ h.hash }}</td>
              </tr>
              <tr v-if="!history.length">
                <td colspan="5" class="text-center text-muted">No saved versions yet</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>
