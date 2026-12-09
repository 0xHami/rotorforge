<script setup lang="ts">
// A design's description (WEB-034): what the drone is, what it is for and how its build answers its request, as a person wrote it
// (DECISIONS.md section 5). Its first paragraph shows at once; the rest opens under "Read the whole description". The text is the
// record's own, split at its blank lines.
import { ChevronDown } from "lucide-vue-next";
import { computed } from "vue";

const props = defineProps<{ text: string }>();

const paragraphs = computed(() =>
  props.text
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0),
);
</script>

<template>
  <div data-testid="design-description">
    <p class="text-sm leading-relaxed text-text" data-testid="design-description-lead">{{ paragraphs[0] }}</p>
    <details v-if="paragraphs.length > 1" class="rf-details mt-3" data-testid="design-description-more">
      <summary>
        <span>Read the whole description</span>
        <ChevronDown class="rf-chevron" aria-hidden="true" />
      </summary>
      <div class="rf-prose px-4 py-3 text-sm leading-relaxed text-text">
        <p v-for="(p, i) in paragraphs.slice(1)" :key="i">{{ p }}</p>
      </div>
    </details>
  </div>
</template>
