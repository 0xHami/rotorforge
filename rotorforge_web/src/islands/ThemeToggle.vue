<script setup lang="ts">
// Light / dark theme switch (docs/SERVICE.md, WEB-021). The choice is stored in localStorage under "rf-theme" and applied
// as data-theme on <html>; base.html applies the stored or system theme before the first paint, this island only flips it.
import { Moon, Sun } from "lucide-vue-next";
import { onMounted, ref } from "vue";

type Theme = "light" | "dark";
const KEY = "rf-theme";
const theme = ref<Theme>("light");

function current(): Theme {
  return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
}

function apply(next: Theme): void {
  document.documentElement.setAttribute("data-theme", next);
  theme.value = next;
  try {
    window.localStorage.setItem(KEY, next);
  } catch {
    // storage unavailable (private window): the choice lasts for the page only
  }
}

function toggle(): void {
  apply(theme.value === "dark" ? "light" : "dark");
}

onMounted(() => {
  theme.value = current();
});
</script>

<template>
  <button
    type="button"
    class="rf-btn-ghost"
    data-testid="theme-toggle"
    :aria-label="theme === 'dark' ? 'Switch to the light theme' : 'Switch to the dark theme'"
    :title="theme === 'dark' ? 'Switch to the light theme' : 'Switch to the dark theme'"
    :data-theme-current="theme"
    @click="toggle"
  >
    <Sun v-if="theme === 'dark'" class="h-4 w-4" aria-hidden="true" />
    <Moon v-else class="h-4 w-4" aria-hidden="true" />
  </button>
</template>
