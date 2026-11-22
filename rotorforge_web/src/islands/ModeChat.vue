<script setup lang="ts">
// Mode 3 (LLM-010, the former WEB-005): a conversation over POST /api/chat. The assistant reads the requirement
// schema, fills the fields through tool calls and relays the engine's feasibility, refusals and builds; this island
// shows what the API returns and never computes a number. The session id lives in component state and in
// sessionStorage (per tab) so a reload continues the conversation; "New conversation" deletes the session.
// `provider` is the server's configured provider (fake | anthropic | off) so the banner is right before the first
// reply; the API's own `provider` (the model name, or "rule-based-fake") replaces it afterwards.
import { CircleCheck, CircleX, MessageSquare, Send, TriangleAlert } from "lucide-vue-next";
import { computed, nextTick, onMounted, ref, watch } from "vue";

import RefusalBanner from "../components/RefusalBanner.vue";
import ResultTiles from "../components/ResultTiles.vue";
import { api, errorMessage } from "../lib/api";
import { resultUrl } from "../lib/build";
import { fieldLabel, humanize, valueLabel } from "../lib/labels";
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

function fieldValue(k: string, v: unknown): string {
  if (typeof v === "number") return num(v, 4);
  if (v === null || v === undefined) return "n/a";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "object") return Object.entries(v as Record<string, unknown>).map(([a, b]) => `${fieldLabel(a)} ${String(b)}`).join(", ");
  return valueLabel(k, String(v));
}

function cost(u: ChatUsage): string {
  return u.cost_usd === null ? (u.cost_note ?? "Unpriced") : `$${u.cost_usd.toFixed(4)}`;
}
</script>

<template>
  <div class="space-y-4" data-testid="mode-chat" :data-session-id="sessionId ?? ''">
    <div v-if="providerKind === 'fake'" class="rf-alert-warn" role="status" data-testid="chat-provider">
      <div class="flex flex-wrap items-center gap-2">
        <span class="rf-badge-warn"><TriangleAlert class="h-4 w-4" aria-hidden="true" />Rule-based stand-in</span>
        <strong class="font-semibold">This is a rule-based stand-in, not a language model.</strong>
      </div>
      <p class="mt-2">
        The server runs Mode 3 with <code class="font-mono text-xs">LLM_PROVIDER=fake</code>: a deterministic rule reader that understands
        <code class="font-mono text-xs">field: value</code> text such as "{{ EXAMPLE }}", then "range 10 km", "build", "load profile &lt;name&gt;", "which
        profiles" and "explain". It drives the same tools as the model; only the language is fake, and every reply says so.
      </p>
    </div>
    <div v-else-if="providerKind === 'model'" class="rf-alert-info" role="status" data-testid="chat-provider">
      Assistant model: <span class="font-mono">{{ model ?? "named after the first reply" }}</span>. It fills the fields through tool calls; the engine does
      every number.
    </div>
    <div v-else-if="providerKind === 'off'" class="rf-alert-warn" role="status" data-testid="chat-provider">
      <strong class="font-semibold">Mode 3 is off on this server:</strong> no model is configured. Sending a message shows the server's instructions for turning
      it on; the <a href="/build?mode=live" class="rf-link">live form</a> works without a model.
    </div>
    <div v-else class="rf-alert-info" role="status" data-testid="chat-provider">Provider: known after the first reply.</div>

    <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <section class="rf-card lg:col-span-2" aria-labelledby="chat-title">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h2 id="chat-title" class="flex items-center gap-2 text-sm font-semibold">
            <MessageSquare class="h-4 w-4 text-action" aria-hidden="true" />
            <span>Conversation</span>
            <span v-if="turns" class="font-normal text-muted">{{ turns }} turn{{ turns === 1 ? "" : "s" }}</span>
          </h2>
          <button type="button" class="rf-btn" :disabled="busy" data-testid="chat-new" @click="reset">New conversation</button>
        </div>

        <ol
          ref="transcriptEl"
          role="log"
          aria-live="polite"
          aria-relevant="additions"
          :aria-busy="sending"
          class="mt-3 flex max-h-[28rem] min-h-24 flex-col gap-2 overflow-y-auto rounded-lg border border-edge bg-paper p-3"
          data-testid="chat-transcript"
        >
          <li
            v-for="(m, i) in transcript"
            :key="i"
            class="max-w-[85%] rounded-xl px-3 py-2 text-sm whitespace-pre-wrap"
            :class="m.role === 'user' ? 'self-end bg-action text-on-action' : 'self-start border border-edge bg-surface text-text'"
            data-testid="chat-message"
            :data-role="m.role"
          >
            <span class="sr-only">{{ m.role === "user" ? "You" : "Assistant" }}: </span>{{ m.text }}
          </li>
          <li v-if="sending" class="self-start text-xs text-muted">The assistant is working</li>
          <li v-if="restoring" class="self-start text-xs text-muted">Restoring the conversation</li>
          <li v-if="!transcript.length && !busy" class="self-start text-sm text-muted">
            Tell the assistant what the aircraft must do, for example "{{ EXAMPLE }}". It asks for what is missing; then say "build".
          </li>
        </ol>

        <p v-if="error" class="rf-alert-danger mt-3 flex items-start gap-2" role="alert" data-testid="chat-error">
          <CircleX class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
          <span>{{ error }}</span>
        </p>

        <p class="mt-3 text-xs text-muted" data-testid="chat-guardrail">
          The assistant never computes and never picks a part: every number comes from the engine. Margins change only when you ask.
        </p>

        <form class="mt-3" @submit.prevent="send">
          <label for="chat-message" class="rf-label">Message</label>
          <textarea
            id="chat-message"
            v-model="draft"
            class="rf-input mt-1"
            rows="2"
            :disabled="busy"
            aria-describedby="chat-message-help"
            :placeholder="EXAMPLE"
            @keydown.enter.exact.prevent="send"
          ></textarea>
          <div class="mt-2 flex flex-wrap items-center justify-between gap-2">
            <p id="chat-message-help" class="rf-help mt-0">Enter sends; Shift+Enter starts a new line.</p>
            <button type="submit" class="rf-btn-primary" :disabled="busy || !draft.trim()" data-testid="chat-send">
              <Send class="h-4 w-4" aria-hidden="true" />{{ sending ? "Sending" : "Send" }}
            </button>
          </div>
        </form>

        <p v-if="usage" class="mt-3 text-xs text-muted" data-testid="chat-usage">
          Usage so far: {{ num(usage.input_tokens, 0) }} input and {{ num(usage.output_tokens, 0) }} output tokens, {{ usage.calls }} model
          call{{ usage.calls === 1 ? "" : "s" }}, {{ cost(usage) }}
        </p>
      </section>

      <aside class="space-y-4">
        <section class="rf-card" aria-labelledby="chat-fields-title" data-testid="chat-fields">
          <h3 id="chat-fields-title" class="text-sm font-semibold">Requirement fields</h3>
          <p class="rf-help">Set by the assistant's tool calls.</p>
          <p v-if="!fieldEntries.length" class="mt-2 text-sm text-muted">No field set yet.</p>
          <ul v-else class="mt-2 divide-y divide-edge text-sm">
            <li v-for="[k, v] in fieldEntries" :key="k" class="flex flex-wrap justify-between gap-x-3 py-1" :data-testid="`chat-field-${k}`">
              <span class="text-muted">{{ fieldLabel(k) }}</span>
              <span class="font-medium">{{ fieldValue(k, v) }}</span>
            </li>
          </ul>
          <p v-if="turns" class="mt-3 flex items-start gap-2 text-sm" :class="missing.length ? 'text-warn' : 'text-ok'" data-testid="chat-missing">
            <TriangleAlert v-if="missing.length" class="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <CircleCheck v-else class="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>
              <template v-if="missing.length">Still needed before a build can run: <span class="font-medium">{{ missing.map(fieldLabel).join(", ") }}</span></template>
              <template v-else>Nothing is missing: say "build" to run the engine.</template>
            </span>
          </p>
          <p v-if="toolCalls.length" class="mt-2 text-xs text-muted" data-testid="chat-tools">Tools called this turn: <span class="font-medium">{{ toolCalls.map(humanize).join(", ") }}</span></p>
        </section>

        <section v-if="feasibility" class="rf-card" aria-labelledby="chat-feasibility-title" data-testid="chat-feasibility">
          <h3 id="chat-feasibility-title" class="text-sm font-semibold">Feasibility for the current fields</h3>
          <dl class="mt-3 grid grid-cols-2 gap-3 text-sm">
            <div class="rounded-lg bg-surface-2 p-3">
              <dt class="rf-tile-label">Max payload</dt>
              <dd class="mt-1 font-semibold">{{ feasibility.max_payload_g === null ? "n/a" : massPrimary(feasibility.max_payload_g) }}</dd>
            </div>
            <div class="rounded-lg bg-surface-2 p-3">
              <dt class="rf-tile-label">Max range</dt>
              <dd class="mt-1 font-semibold">{{ feasibility.max_range_km === null ? "n/a" : distancePrimary(feasibility.max_range_km) }}</dd>
            </div>
            <div class="rounded-lg bg-surface-2 p-3">
              <dt class="rf-tile-label">Max endurance</dt>
              <dd class="mt-1 font-semibold">{{ feasibility.max_endurance_min === null ? "n/a" : minutes(feasibility.max_endurance_min) }}</dd>
            </div>
            <div class="rounded-lg bg-surface-2 p-3">
              <dt class="rf-tile-label">From</dt>
              <dd class="mt-1 font-semibold">{{ feasibility.min_cost_usd === null ? "n/a" : usd(feasibility.min_cost_usd) }}</dd>
            </div>
          </dl>
          <p v-if="(feasibility.feasible_layouts ?? []).length" class="mt-3 text-xs text-muted">Layouts: {{ feasibility.feasible_layouts.join(", ") }}</p>
          <ul v-if="(feasibility.notes ?? []).length" class="mt-2 list-inside list-disc space-y-0.5 text-xs text-muted">
            <li v-for="n in feasibility.notes" :key="n">{{ n }}</li>
          </ul>
        </section>
      </aside>
    </div>

    <section v-if="build" class="rf-card" aria-labelledby="chat-result-title" data-testid="chat-result">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 id="chat-result-title" class="text-sm font-semibold">
          Build <span v-if="build.run" class="font-mono text-xs font-normal text-muted">run {{ build.run.run_id }}</span>
        </h3>
        <a v-if="resultLink" :href="resultLink" class="rf-btn-primary no-underline" data-testid="chat-open-result">Open the full result</a>
      </div>
      <p v-if="resultStale" class="mt-2 flex items-start gap-2 text-xs text-warn" data-testid="chat-result-stale">
        <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <span>The fields changed after this build; say "build" to run the engine again.</span>
      </p>
      <ResultTiles class="mt-3" :build="build" compact />
      <p v-if="build.warnings.length" class="mt-3 flex items-start gap-2 text-xs text-warn">
        <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <span>{{ build.warnings[0] }}</span>
      </p>
    </section>
    <div v-else-if="refusal" data-testid="chat-result">
      <RefusalBanner :refusal="refusal" :can-rerun="true" @rerun="rerunUnder" />
      <p v-if="refusal.passes_under_profile" class="rf-help mt-2">Re-running under another profile sends the request through the conversation: margins change only when you ask.</p>
    </div>

    <ul v-if="warnings.length" class="rf-alert-warn space-y-1" role="status" data-testid="chat-warnings">
      <li v-for="w in warnings" :key="w" class="flex items-start gap-2">
        <TriangleAlert class="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden="true" />
        <span>{{ w }}</span>
      </li>
    </ul>
  </div>
</template>
