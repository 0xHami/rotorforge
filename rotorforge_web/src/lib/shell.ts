// Page boot: every entry calls boot() with the islands its page uses; the islands the base template mounts
// on every page (the units toggle and the theme toggle in the header) are added here so no entry forgets them.
import ThemeToggle from "../islands/ThemeToggle.vue";
import UnitsToggle from "../islands/UnitsToggle.vue";
import { mountIslands, type IslandRegistry } from "./mount";

export function boot(registry: IslandRegistry): void {
  const all: IslandRegistry = { UnitsToggle, ThemeToggle, ...registry };
  const run = () => mountIslands(all);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run, { once: true });
  else run();
}
