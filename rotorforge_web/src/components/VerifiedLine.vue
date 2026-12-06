<script setup lang="ts">
// What the engine answered to a verified profile or design, and who checked it (WEB-031). A build states its confidence and the
// aircraft in one line; a refusal states the constraint, what was asked and what is possible. The answer is dated: when the
// catalogue or the policy has changed since, the line says so.
import { BadgeCheck, CircleAlert } from "lucide-vue-next";
import { computed } from "vue";

import { constraintLabel, fieldWords, longDate, sentence } from "../lib/labels";

const props = defineProps<{
  outcome: string;
  confidence: number | null;
  aircraft: string | null;
  constraint?: string | null;
  asked?: string | null;
  possible?: string | null;
  verifiedBy: string;
  verifiedOn: string;
  current: boolean;
  /** the name of a loaded design, when the line is about one */
  design?: string | null;
}>();

const built = computed(() => props.outcome === "build");
const percent = computed(() => (props.confidence == null ? "n/a" : `${(props.confidence * 100).toFixed(1)} %`));
const words = (text: string | null | undefined) => sentence(fieldWords(text ?? ""));
</script>

<template>
  <div class="mt-3 flex items-start gap-2 text-sm" :class="built ? 'rf-alert-ok' : 'rf-alert-danger'" data-testid="verified-line" :data-outcome="outcome">
    <BadgeCheck v-if="built" class="mt-0.5 h-4 w-4 shrink-0 text-ok" aria-hidden="true" />
    <CircleAlert v-else class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
    <div class="min-w-0 space-y-1">
      <p v-if="built" class="font-medium">
        <template v-if="design">{{ sentence(design) }}: builds</template><template v-else>Builds</template> at
        <span data-testid="verified-confidence">{{ percent }}</span> confidence<template v-if="aircraft">: {{ aircraft }}</template>.
      </p>
      <template v-else>
        <p class="font-medium">Refused on <span data-testid="verified-constraint">{{ constraintLabel(constraint) }}</span>.</p>
        <p v-if="asked"><span class="text-muted">Asked:</span> {{ words(asked) }}.</p>
        <p v-if="possible"><span class="text-muted">Possible:</span> {{ words(possible) }}.</p>
      </template>
      <p class="text-muted" data-testid="verified-by">Verified by {{ verifiedBy }} on {{ longDate(verifiedOn) }}.</p>
      <p v-if="!current" class="text-muted" data-testid="verified-stale">The catalogue or the policy has changed since this was checked. Build to see today's answer.</p>
    </div>
  </div>
</template>
