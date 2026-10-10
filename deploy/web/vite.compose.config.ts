// Vite config for the `web` compose profile (docs/14_DEPLOYMENT.md, DEP-002).
//
// docker-compose.yml mounts this file into the web container as rotorforge_web/vite.compose.config.ts, so its bare
// imports resolve against rotorforge_web/node_modules, and starts the dev server with
// `npm run dev -- --config vite.compose.config.ts --host 0.0.0.0`. It is the project's own vite.config.ts with two
// changes: the /api and /ws proxy targets the `api` service on the compose network instead of 127.0.0.1, and the
// server binds every interface so the browser on the host reaches it through the published port 5173.
// The pages are served by the api; VITE_DEV_URL=http://localhost:5173/static on the api makes them load their scripts
// from here (the base config's `base: "/static/"` puts the dev server's files under that prefix).
import { defineConfig, mergeConfig } from "vite";

import base from "./vite.config";

export default mergeConfig(
  base,
  defineConfig({
    server: {
      host: "0.0.0.0",
      proxy: { "/api": "http://api:8000", "/ws": { target: "ws://api:8000", ws: true } },
    },
  }),
);
