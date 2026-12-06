// Vite build for the Rotorforge pages (docs/SERVICE.md, WEB-001).
//
// One entry per page under src/entries/. The API's Jinja2 global `vite(entry)` looks the entry
// up in static/dist/.vite/manifest.json by its source path (e.g. "src/entries/build.ts") and
// emits the script and stylesheet tags; the API serves static/dist at /static.
import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

const entries = ["home", "build", "result", "catalogue", "component", "admin_policy", "admin_ingest", "workshop", "designs"];

export default defineConfig({
  base: "/static/",
  plugins: [vue(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  build: {
    outDir: "static/dist",
    emptyOutDir: true,
    manifest: true,
    sourcemap: false,
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      input: Object.fromEntries(entries.map((name) => [name, fileURLToPath(new URL(`./src/entries/${name}.ts`, import.meta.url))])),
    },
  },
  server: {
    port: 5173,
    strictPort: true,
    // While developing with VITE_DEV_URL set on the API, the pages load scripts from here and call the API directly.
    proxy: { "/api": "http://127.0.0.1:8000", "/ws": { target: "ws://127.0.0.1:8000", ws: true } },
  },
});
