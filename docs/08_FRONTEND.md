# 08 — Front end (`rotorforge_web/`) — designed, not built

Server-rendered pages (Jinja2 via FastAPI) with Vue 3 components mounted per page
("islands"), Tailwind CSS, Vite for bundling. **Not a SPA.** Navigation per the owner:
Home / Build Drone / Designs / Contractors (Designs and Contractors are placeholders until
the engine and catalogue are complete).

## Package layout

```
rotorforge_web/
  templates/
    base.html            layout, Tailwind, Vite asset tags, nav
    home.html
    build/index.html     mode chooser + the three mode panels (islands)
    build/result.html    the build page (islands: ResultHeader, PartsTable, Proofs, Performance, Visual3D, Confidence, Outputs)
    catalogue/index.html, catalogue/component.html
    admin/policy.html    policy table editor
    admin/ingest.html    held candidates, validation findings, promote
    workshop.html
    designs.html, contractors.html (placeholders)
  src/                   Vue 3 + TS, one entry per page (vite.config multi-entry)
    islands/
      ModeProfiles.vue   Mode 1: pick a profile, edit fields, Build
      ModeLive.vue       Mode 2: form bound to /ws/live; live feasibility banner; refusal banner with numbers; result preview
      ModeChat.vue       Mode 3: chat with the LLM; fields panel fills as the conversation goes; Build button
      RequirementForm.vue shared form generated from the RequirementSet JSON schema (labels from field descriptions; ranges; units with imperial display)
      LifetimePanel.vue  design lifetime and mission profile: flights the airframe must survive (reusable / N / single flight), pack reused, hover share slider, precision landing toggle, gust; shows the derived floors (reserve, hover floor, thermal fraction, ESC headroom, cruise-authority floor) with their origin, live from /api/feasibility
      MarginsPanel.vue   profile selector (conservative / standard / minimal) with a one-line meaning each; "Advanced" reveals every user-adjustable value as a slider/number with its default, allowed range and meaning; a "reset to defaults" button; the panel is collapsed by default and shows a badge when anything is non-default
      ResultHeader.vue   layout/prop/cells/AUW/hover/range/TWR/cost/confidence tiles; flag line
      PartsTable.vue     three buckets; alternatives row with "use this" (calls /api/reevaluate); store links
      Proofs.vue         interface table with OK/FAIL/WARN/UNVERIFIED and margins
      Performance.vue    mass table, performance numbers, landing voltage, climb, ceiling, max payload
      Confidence.vue     score, per-check pass fractions, dominant inputs, explanation text
      Visual3D.vue       three.js scene from /visual.json with labels and dimensions
      Outputs.vue        tabs: BOM (quantity + spares inputs), firmware, wiring, guide, workshop
      PolicyEditor.vue   every policy value with its meaning; save creates a version
      CatalogueBrowser.vue filters; component page with provenance, listings, findings
    lib/api.ts, lib/ws.ts, lib/units.ts (metric + imperial display), lib/schema.ts
  static/ (built assets)
```

## Behaviour

- **Mode 1**: load profile → `RequirementForm` prefilled → Build → result page.
- **Mode 2**: every field change (debounced 200 ms) sends the partial set on `/ws/live`;
  the feasibility banner shows max payload / range / cost for the current inputs; when
  all required fields are filled the result preview updates live; a refusal shows the
  constraint, what was asked, what is possible and what to relax — the user cannot submit
  past it. Fields the engine cannot satisfy are highlighted with the possible value.
- **Mode 3**: chat panel; the LLM's tool calls update the fields panel visibly; the engine's
  feasibility and refusals are relayed verbatim; Build runs the same `/api/build`.
- **Result page**: everything in 01_PRODUCT "Outputs"; the user can swap any part from
  its alternatives and everything recomputes (ENG-123/API-005); confidence explanation
  shown with the breakdown; 3D visual with labelled components and dimensions.
- **Margins**: the Margins panel sits in all three modes. Defaults come from the policy; the
  user may pick a profile or override values; the result page shows the margins used next to
  the defaults (from `Build.margins`) and the first warning when they differ; a refusal that
  names `passes_under_profile` offers a one-click "re-run under <profile>" button that sets
  the field — the user chooses, the engine never lowers margins on its own.
- **Units**: metric with imperial shown (g / oz-lb, km-h / mph, km / mi); props in inches.
- **Admin**: policy editor (meaning next to each value; versioned), ingest queue with
  validation findings and the promote button, catalogue stats.

## Checklist
- [ ] WEB-001 Vite + Vue 3 + TS + Tailwind scaffold with multi-entry islands; Jinja2 base template served by FastAPI — test: page renders with mounted island (Playwright)
- [ ] WEB-002 `RequirementForm` generated from the JSON schema with descriptions, enums, ranges, units — test: all RequirementSet fields appear
- [ ] WEB-003 Mode 1 profiles — test: load profile, build, land on result page
- [ ] WEB-004 Mode 2 live form over WebSocket with feasibility banner and live result — test: typing 5 kg on a 3-inch shows the refusal with the possible number
- [ ] WEB-005 Mode 3 chat island (after LLM-010) — test: conversation fills fields and builds
- [ ] WEB-006 Result page islands: header, parts, proofs, performance, confidence — test: fibre build renders all sections
- [ ] WEB-007 Alternatives "use this" → reevaluate — test: swapping the battery changes hover time on screen
- [ ] WEB-008 Visual3D island from `/visual.json` with labels, dimensions, orbit; legend; no overlapping labels (callout layout) — test: renders, legend count = labelled objects
- [ ] WEB-009 Outputs tabs: BOM with quantity/spares inputs, firmware, wiring, guide — test: BOM totals change with quantity
- [ ] WEB-010 Catalogue browser + component page (provenance, listings, findings) — test: component page shows source URLs
- [ ] WEB-011 Policy editor with versioning — test: change thrust_derate, next build reflects it
- [ ] WEB-012 Ingest admin (held list, promote) — test: promote from the page
- [ ] WEB-013 Workshop page (after WSH-010) — test
- [ ] WEB-014 Units toggle metric/imperial — test: values convert
- [ ] WEB-015 Placeholders for Designs and Contractors nav items — test: pages exist
- [ ] WEB-018 `LifetimePanel` with the derived floors and origins shown live; cruise authority on the result page next to thrust-to-weight — test: setting single flight shows the 3 % reserve and the higher thermal fraction
- [ ] WEB-017 `MarginsPanel` with profiles, advanced overrides, defaults and ranges from `/api/policy/margins`; margins shown on the result page; "re-run under <profile>" on refusals; saved presets — test: choosing minimal rebuilds and the badge shows; a bad override shows the engine's reason inline
- [ ] WEB-016 Accessibility and phone-width layout for the result page — test: no horizontal scroll at 390 px
