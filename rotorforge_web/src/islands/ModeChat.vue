<script setup lang="ts">
// Mode 3 (LLM-010, the former WEB-005): a conversation over POST /api/chat. The assistant reads the requirement
// schema, fills the fields through tool calls and relays the engine's feasibility, refusals and builds; this island
// shows what the API returns and never computes a number. The session id lives in component state and in
// sessionStorage (per tab) so a reload continues the conversation; "New conversation" deletes the session.
// `provider` is the server's configured provider (fake | anthropic | off) so the banner is right before the first
// reply; the API's own `provider` (the model name, or "rule-based-fake") replaces it afterwards.
import { computed, nextTick, onMounted, ref, watch } from "vue";

import RefusalBanner from "../components/RefusalBanner.vue";
import ResultTiles from "../components/ResultTiles.vue";
import { api, errorMessage } from "../lib/api";
import { resultUrl } from "../lib/build";
import { isBuild, isRefusal, type ChatMessage, type ChatState, type ChatUsage, type Feasibility, type RunResult } from "../lib/types";
import { distancePrimary, massPrimary, minutes, num, usd } from "../lib/units";

const props = withDefaults(defineProps<{ provider?: string | null }>(), { provider: null });

const STORAGE_KEY = "rotorforge.chat.session";
const FAKE_MODEL = "rule-based-fake";
const EXAMPLE = "control fibre_human, payload 3 kg, fibre 10 km, wind moderate";

const sessionId = ref<string | null>(null);
const transcript = ref<ChatMessage[]>([]);
const fields = ref<Record<string, unknown>>({});
const missing = ref<string[]>([]);
const feasibility = ref<Feasibility | null>(null);
const result = ref<RunResult | null>(null);
const resultFields = ref<string | null>(null); // the fields as they stood when the result arrived
const toolCalls = ref<string[]>([]);
const warnings = ref<string[]>([]);
const usage = ref<ChatUsage | null>(null);
const model = ref<string | null>(null); // the API's `provider`
const turns = ref(0);
const draft = ref("");
const sending = ref(false);
const restoring = ref(false);
const error = ref<string | null>(null);
const transcriptEl = ref<HTMLElement | null>(null);

type ProviderKind = "fake" | "model" | "off" | "unknown";
const configured = computed(() => (props.provider ?? "").trim().toLowerCase());
const providerKind = computed<ProviderKind>(() => {
  if (model.value) return model.value === FAKE_MODEL ? "fake" : "model";
  if (configured.value === "fake") return "fake";
  if (configured.value === "off") return "off";
  return configured.value ? "model" : "unknown";
});

const build = computed(() => (isBuild(result.value) ? result.value : null));
const refusal = computed(() => (isRefusal(result.value) ? result.value : null));
const resultLink = computed(() => (build.value ? resultUrl(build.value) : null));
const fieldEntries = computed(() => Object.entries(fields.value));
const resultStale = computed(() => resultFields.value !== null && resultFields.value !== JSON.stringify(fields.value));
const busy = computed(() => sending.value || restoring.value);

function storedSession(): string | null {
  try {
    return sessionStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

function remember(id: string | null): void {
  try {
    if (id) sessionStorage.setItem(STORAGE_KEY, id);
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    /* storage unavailable: the session lives for this page only */
  }
}

function apply(d: ChatState): void {
  sessionId.value = d.session_id;
  remember(d.session_id);
  transcript.value = d.transcript ?? [];
  fields.value = d.fields ?? {};
  missing.value = d.missing_fields ?? [];
  feasibility.value = d.feasibility ?? null;
  if (d.result) {
    result.value = d.result;
    resultFields.value = JSON.stringify(d.fields ?? {});
  }
  toolCalls.value = d.tool_calls ?? [];
  warnings.value = d.warnings ?? [];
  usage.value = d.usage ?? null;
  if (d.provider) model.value = d.provider;
  turns.value = d.turns ?? 0;
}

async function send(): Promise<void> {
  const text = draft.value.trim();
  if (!text || busy.value) return;
  error.value = null;
  sending.value = true;
  draft.value = "";
  transcript.value = [...transcript.value, { role: "user", text }]; // shown at once; the server's transcript replaces it
  try {
    apply(await api.post<ChatState>("/api/chat", { session_id: sessionId.value ?? undefined, message: text }));
  } catch (e) {
    transcript.value = transcript.value.slice(0, -1);
    draft.value = text;
    error.value = errorMessage(e); // a 503 carries the server's own instructions for turning Mode 3 on
  } finally {
    sending.value = false;
  }
}

/** The refusal's "re-run under <profile>": the user asked by clicking, so the request goes through the conversation. */
function rerunUnder(profile: string): void {
  draft.value = `Build with ${profile} margins.`;
  void send();
}

async function reset(): Promise<void> {
  const sid = sessionId.value;
  sessionId.value = null;
  remember(null);
  transcript.value = [];
  fields.value = {};
  missing.value = [];
  feasibility.value = null;
  result.value = null;
  resultFields.value = null;
  toolCalls.value = [];
  warnings.value = [];
  usage.value = null;
  turns.value = 0;
  error.value = null;
  draft.value = "";
  if (!sid) return;
  try {
    await api.delete<void>(`/api/chat/${encodeURIComponent(sid)}`);
  } catch {
    /* an expired or unknown session is already gone */
  }
}

onMounted(async () => {
  const sid = storedSession();
  if (!sid) return;
  restoring.value = true;
  try {
    apply(await api.get<ChatState>(`/api/chat/${encodeURIComponent(sid)}`));
  } catch {
    remember(null); // expired, or another server: start fresh
  } finally {
    restoring.value = false;
  }
});

watch(
  () => transcript.value.length + (sending.value ? 1 : 0),
  () =>
    void nextTick(() => {
      const el = transcriptEl.value;
      if (el) el.scrollTop = el.scrollHeight;
    }),
);

function fieldValue(v: unknown): string {
  if (typeof v === "number") return num(v, 4);
  if (v === null || v === undefined) return "n/a";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function cost(u: ChatUsage): string {
  return u.cost_usd === null ? (u.cost_note ?? "unpriced") : `$${u.cost_usd.toFixed(4)}`;
}
</script>

<template>
  <div class="space-y-4" data-testid="mode-chat" :data-session-id="sessionId ?? ''">
    <div class="rf-card text-sm" role="status" data-testid="chat-provider">
      <template v-if="providerKind === 'fake'">
        <span class="rf-badge mr-1 bg-amber-100 text-amber-900">rule-based stand-in</span>
        <b>This is a rule-based stand-in, not a language model.</b> The server runs Mode 3 with <code class="font-mono text-xs">LLM_PROVIDER=fake</code>: a
        deterministic rule reader that understands <code class="font-mono text-xs">field: value</code> text such as "{{ EXAMPLE }}", then "range 10 km",
        "build", "load profile &lt;name&gt;", "which profiles" and "explain". It drives the same tools as the model; only the language is fake, and every
        reply says so.
      </template>
      <template v-else-if="providerKind === 'model'">
        Assistant model: <span class="font-mono">{{ model ?? "named after the first reply" }}</span>. It fills the fields through tool calls; the engine does
        every number.
      </template>
      <template v-else-if="providerKind === 'off'">
        <b>Mode 3 is off on this server:</b> no model is configured. Sending a message shows the server's instructions for turning it on; the
        <a href="/build?mode=live" class="text-sky-800 underline">live form</a> works without a model.
      </template>
      <template v-else>Provider: known after the first reply.</template>
    </div>

    <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <section class="rf-card lg:col-span-2" aria-labelledby="chat-title">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h2 id="chat-title" class="text-sm font-semibold text-slate-800">
            Conversation<span v-if="turns" class="font-normal text-slate-500"> · {{ turns }} turn{{ turns === 1 ? "" : "s" }}</span>
          </h2>
          <button type="button" class="rf-btn" :disabled="busy" data-testid="chat-new" @click="reset">New conversation</button>
        </div>

        <ol
          ref="transcriptEl"
          role="log"
          aria-live="polite"
          aria-relevant="additions"
          :aria-busy="sending"
          class="mt-2 flex max-h-[28rem] min-h-24 flex-col gap-2 overflow-y-auto rounded-md border border-slate-200 bg-slate-50 p-3"
          data-testid="chat-transcript"
        >
          <li
            v-for="(m, i) in transcript"
            :key="i"
            class="max-w-[85%] rounded-lg px-3 py-2 text-sm whitespace-pre-wrap shadow-sm"
            :class="m.role === 'user' ? 'self-end bg-sky-700 text-white' : 'self-start border border-slate-200 bg-white text-slate-900'"
            data-testid="chat-message"
            :data-role="m.role"
          >
            <span class="sr-only">{{ m.role === "user" ? "You" : "Assistant" }}: </span>{{ m.text }}
          </li>
          <li v-if="sending" class="self-start text-xs text-slate-500">the assistant is working…</li>
          <li v-if="restoring" class="self-start text-xs text-slate-500">restoring the conversation…</li>
          <li v-if="!transcript.length && !busy" class="self-start text-sm text-slate-500">
            Tell the assistant what the aircraft must do, for example "{{ EXAMPLE }}". It asks for what is missing, then say "build".
          </li>
        </ol>

        <p v-if="error" class="mt-2 rounded-md border border-rose-300 bg-rose-50 p-3 text-sm text-rose-900" role="alert" data-testid="chat-error">{{ error }}</p>

        <p class="mt-2 text-xs text-slate-600" data-testid="chat-guardrail">
          The assistant never computes and never picks a part: every number comes from the engine. Margins change only when you ask.
        </p>

        <form class="mt-2" @submit.prevent="send">
          <label for="chat-message" class="rf-label">Message</label>
          <textarea
            id="chat-message"
            v-model="draft"
            class="rf-input"
            rows="2"
            :disabled="busy"
            aria-describedby="chat-message-help"
            :placeholder="EXAMPLE"
            @keydown.enter.exact.prevent="send"
          ></textarea>
          <div class="mt-2 flex flex-wrap items-center justify-between gap-2">
            <p id="chat-message-help" class="rf-help">Enter sends; Shift+Enter starts a new line.</p>
            <button type="submit" class="rf-btn-primary" :disabled="busy || !draft.trim()" data-testid="chat-send">{{ sending ? "Sending…" : "Send" }}</button>
          </div>
        </form>

        <p v-if="usage" class="mt-2 text-xs text-slate-500" data-testid="chat-usage">
          Usage so far: {{ num(usage.input_tokens, 0) }} input + {{ num(usage.output_tokens, 0) }} output tokens · {{ usage.calls }} model call{{ usage.calls === 1 ? "" : "s" }} ·
          {{ cost(usage) }}
        </p>
      </section>

      <aside class="space-y-4">
        <section class="rf-card" aria-labelledby="chat-fields-title" data-testid="chat-fields">
          <h3 id="chat-fields-title" class="text-sm font-semibold text-slate-800">Requirement fields <span class="font-normal text-slate-500">· set by the assistant's tool calls</span></h3>
          <p v-if="!fieldEntries.length" class="mt-1 text-sm text-slate-500">No field set yet.</p>
          <ul v-else class="mt-1 space-y-0.5 text-sm">
            <li v-for="[k, v] in fieldEntries" :key="k" class="flex flex-wrap justify-between gap-x-3" :data-testid="`chat-field-${k}`">
              <span class="font-mono text-xs text-slate-600">{{ k }}</span>
              <span class="font-medium">{{ fieldValue(v) }}</span>
            </li>
          </ul>
          <p v-if="turns" class="mt-2 text-sm" :class="missing.length ? 'text-amber-900' : 'text-emerald-900'" data-testid="chat-missing">
            <template v-if="missing.length">Still needed before a build can run: <span class="font-mono">{{ missing.join(", ") }}</span></template>
            <template v-else>Nothing is missing: say "build" to run the engine.</template>
          </p>
          <p v-if="toolCalls.length" class="mt-2 text-xs text-slate-500" data-testid="chat-tools">Tools called this turn: <span class="font-mono">{{ toolCalls.join(", ") }}</span></p>
        </section>

        <section v-if="feasibility" class="rf-card" aria-labelledby="chat-feasibility-title" data-testid="chat-feasibility">
          <h3 id="chat-feasibility-title" class="text-sm font-semibold text-slate-800">Feasibility for the current fields</h3>
          <dl class="mt-2 grid grid-cols-2 gap-2 text-sm">
            <div>
              <dt class="rf-tile-label">Max payload</dt>
              <dd class="font-semibold">{{ feasibility.max_payload_g === null ? "n/a" : massPrimary(feasibility.max_payload_g) }}</dd>
            </div>
            <div>
              <dt class="rf-tile-label">Max range</dt>
              <dd class="font-semibold">{{ feasibility.max_range_km === null ? "n/a" : distancePrimary(feasibility.max_range_km) }}</dd>
            </div>
            <div>
              <dt class="rf-tile-label">Max endurance</dt>
              <dd class="font-semibold">{{ feasibility.max_endurance_min === null ? "n/a" : minutes(feasibility.max_endurance_min) }}</dd>
            </div>
            <div>
              <dt class="rf-tile-label">From</dt>
              <dd class="font-semibold">{{ feasibility.min_cost_usd === null ? "n/a" : usd(feasibility.min_cost_usd) }}</dd>
            </div>
          </dl>
          <p v-if="(feasibility.feasible_layouts ?? []).length" class="mt-2 text-xs text-slate-600">layouts: {{ feasibility.feasible_layouts.join(", ") }}</p>
          <ul v-if="(feasibility.notes ?? []).length" class="mt-1 list-inside list-disc text-xs text-slate-600">
            <li v-for="n in feasibility.notes" :key="n">{{ n }}</li>
          </ul>
        </section>
      </aside>
    </div>

    <section v-if="build" class="rf-card" aria-labelledby="chat-result-title" data-testid="chat-result">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 id="chat-result-title" class="text-sm font-semibold text-slate-800">
          Build <span v-if="build.run" class="font-mono text-xs font-normal text-slate-500">run {{ build.run.run_id }}</span>
        </h3>
        <a v-if="resultLink" :href="resultLink" class="rf-btn-primary" data-testid="chat-open-result">Open full result</a>
      </div>
      <p v-if="resultStale" class="mt-1 text-xs text-amber-900" data-testid="chat-result-stale">The fields changed after this build; say "build" to run the engine again.</p>
      <ResultTiles class="mt-2" :build="build" compact />
      <p v-if="build.warnings.length" class="mt-2 text-xs text-amber-900">{{ build.warnings[0] }}</p>
    </section>
    <div v-else-if="refusal" data-testid="chat-result">
      <RefusalBanner :refusal="refusal" :can-rerun="true" @rerun="rerunUnder" />
      <p v-if="refusal.passes_under_profile" class="rf-help mt-1">Re-running under another profile sends the request through the conversation: margins change only when you ask.</p>
    </div>

    <ul v-if="warnings.length" class="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950" role="status" data-testid="chat-warnings">
      <li v-for="w in warnings" :key="w">{{ w }}</li>
    </ul>
  </div>
</template>
