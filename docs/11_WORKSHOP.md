# 11 — Workshop parts picker — built (09–13 round, 2026-10-10); the real tool catalogue is milestone 5 data

Given a build (or a set of builds), a quantity and the workshop variables, produce the
equipment and consumables needed to build and maintain them: per-technician tools, shared
benches, battery charging and safety, storage, and consumables scaled to units. Default:
one technician, off-the-shelf tools; the user raises technicians and target throughput.

Seed: the contractor's 72-item workshop list is in
`catalog_data/candidates/contractor_v9_workshop_seed.json` (names, priorities,
quantities, seller URLs). It is **seed data only**; every tool becomes a catalogue
component (`Category.TOOL` with the subtypes below) with sourced specs where specs matter
(iron wattage, supply voltage and current, thrust stand rating, scale capacity, smoke-stopper
cells) and listings for price. Today the only tools are the 38 synthetic ones of the test
fixture; the rules run against them and every line says which spec a real tool must meet.

## Model (as built, `rotorforge_engine/schema/components.py`)

`Category.TOOL` with `Tool(ComponentBase)`: `subtype: ToolCategory` (`soldering`, `rework`, `esd`, `hand_tools`,
`measurement`, `power_supply`, `battery_safety`, `thrust_stand`, `crimping`, `storage`, `consumable`, `printer`), `per`
(technician | bench | shop | aircraft), `priority` (must | nice), `rules`, `unit` (consumables), and the specs the
rules read: `power_w`, `voltage_max_v`, `current_max_a`, `cells_max`, `thrust_rating_g`, `capacity_g`, `resolution_g`,
`awg_min`, `awg_max`, `connector_types`, `materials`, `enclosed`. Subtype, per, priority, rules and unit are workshop
policy, not published facts, so they need no provenance; the specs do. `TOOL_REQUIRED_FIELDS` gates by subtype
(soldering → `power_w`; power supply → `voltage_max_v`, `current_max_a`; thrust stand → `thrust_rating_g`; printer →
`materials`); a tool without rule-relevant specs (tweezers) is sourced by its listing alone. Chargers stay
`Category.CHARGER`: the engine already puts one in every build's fleet bucket (ENG-073) and the workshop sizes its
channels. Ingestion gives tools `RF-TOL-<hash8>` ids.

## Rules layer (`rotorforge_engine/outputs/workshop.py`, as built)

`inputs_from_builds(builds, policy, cat, quantity, technicians, throughput_per_week, in_house_parts, charge_time_min)` reads
what the rules need from the builds and their catalogue parts (highest cell count, pack-lead gauge from the wiring rows,
the largest motor's published thrust, the heaviest all-up mass, the motors' screw sizes, the packs' connectors, packs
to recharge per day from `packs_needed`, build hours from the policy). One function per rule, each with a test:

| Rule | What it does | Policy values |
|---|---|---|
| `rule_per_technician` | soldering station (≥ `workshop_iron_w_small`, or ≥ `workshop_iron_w_heavy` when any pack lead is at or thicker than `workshop_heavy_lead_awg`), fume extractor, ESD mat and strap, hex drivers sized from the motors' screws (ISO 4762 key sizes), cutters/strippers down to the pack-lead gauge, multimeter ≥ the pack voltage, smoke stopper ≥ the highest cell count; × technicians | `workshop_iron_w_*`, `workshop_heavy_lead_awg` |
| `rule_per_bench` | bench supply ≥ the max pack voltage, hot-air rework, microscope (nice), scope or 3-in-1 (nice); benches = ⌈technicians / 2⌉ | |
| `rule_propulsion_test` | thrust stand ≥ `workshop_stand_margin` × the largest motor's published maximum thrust (a 5 kg stand is chosen for the 5-inch trainer, a 40 kg stand for the 21-inch hexa); tachometer; precision scale ≥ `workshop_scale_margin` × the heaviest all-up mass | `workshop_stand_margin`, `workshop_scale_margin` |
| `rule_charging` | charger class by the highest cell count (6 / 8 / 12 / 14 / 16 S) and **channels from the sortie schedule** (WSH-012: packs to recharge per day ÷ packs one channel charges in `workshop_charge_hours_per_day`), using the charger the build already carries; battery checker; fireproof bags (≤ 6S) or boxes, one per pack in rotation; lithium-rated extinguisher per two benches | `workshop_charge_hours_per_day` |
| `rule_crimping` | heavy crimp or solder tooling and lugs when any pack uses AS150 / XT150 / QS8 / XT90 or the pack leads are heavy | `workshop_heavy_lead_awg` |
| `rule_consumables` | **wire by gauge and length from the wiring rows and the geometry** (WSH-011: pack leads half a wheelbase × 2 with 30 % slack, distribution runs an arm length each, phase leads 150 mm × 3 per rotor, signal runs 300 mm), solder (1.5 g per joint, two joints per run), heat-shrink, connector pairs by type, zip ties, thread-lock, foam tape, filament when printing in house; all × quantity | |
| `rule_storage` | bins by part types and aircraft in progress; shelving by footprint² × aircraft in progress | |
| `rule_printer` | an enclosed PA-CF-capable printer when `in_house_parts`, else a print/CNC service line | |

`workshop(builds, …)` returns `WorkshopList`: lines (name, subtype, per, quantity, unit, **rule**, priority, **spec**, catalogue
tool id and price when a sourced tool meets the spec — cheapest listing — or "unpriced" with the spec), `layout` (benches,
charging area away from the benches, storage area, thrust-stand guard), `totals` (`usd`, `usd_must`, the unpriced names) and
notes (throughput vs technicians at the policy build hours). `workshop_cost_estimate(...)` prices the must-have equipment
for one search candidate from its numbers alone, for the budget (WSH-014): with `budget_scope.workshop` the search adds it
to the in-scope cost, the budget check's `got` says "incl. workshop $…", and a budget refusal names the workshop's share.

API: `POST /api/workshop {run_ids, quantity?, technicians, throughput_per_week?, in_house_parts, charge_time_min}` (404
unknown run, 409 for a refusal). Page: `/workshop` (island `Workshop.vue`): pick stored builds, set the variables, the
lines grouped by rule with prices or the unpriced marker, totals, layout.

## Checklist
- [x] WSH-001 Workshop seed migrated from the contractor files (72 items, unsourced) — run
- [x] WSH-002 `Category.TOOL`, `ToolCategory`, the `Tool` record and `TOOL_REQUIRED_FIELDS` by subtype — test: tests/test_workshop.py::test_tool_model_parses_and_gates_by_subtype
- [x] WSH-003 ~~Sourced tool catalogue: chargers, irons, thrust stands, safety — CAT pipeline on manufacturer pages; test: ≥ 20 sourced tools~~ — struck 2026-10-10 as a checklist box: it is catalogue population, the same kind of work as CAT-020, and belongs to the milestone 5 acceptance in docs/16 ("the workshop list for 10 aircraft and 2 technicians is produced" from sourced tools). The path is proved on 38 synthetic tools (the rules match by subtype and spec, price from listings, say "unpriced" otherwise); real tool pages go through the ingest CLI once their publishers have access-register rows
- [x] WSH-010 `workshop.py` rules layer with one test per rule — tests: tests/test_workshop.py::test_rule_per_technician, test_rule_per_bench, test_rule_propulsion_test (the 12S hexa gets the 40 kg stand and the 50 kg scale, the 4S trainer the 5 kg ones), test_rule_charging_and_channels (12S class), test_rule_crimping, test_rule_storage_and_printer, test_workshop_list_is_priced_and_laid_out
- [x] WSH-011 Consumables from the wiring rows and the geometry (wire metres by gauge, connector counts, solder by joints) — test: tests/test_workshop.py::test_consumables_scale_with_quantity_from_the_wiring_rows (ten aircraft need ten times the wire)
- [x] WSH-012 Charger channels from the sortie schedule (`packs_needed` × quantity ÷ charges per channel per day) — test: tests/test_workshop.py::test_rule_charging_and_channels
- [x] WSH-013 API `/api/workshop` and the Workshop page (the former API-010 and WEB-013) — tests: tests_api/test_workshop.py::test_workshop_endpoint; Playwright: tests_web/test_workshop.py::test_workshop_page_lists_tools_for_the_selected_builds
- [x] WSH-014 Budget scope `workshop` in the budget check (`workshop_cost_estimate` per candidate; the refusal names the workshop's share and `budget_scope.workshop` as something to relax) — test: tests/test_workshop.py::test_budget_scope_workshop_adds_the_shop_and_the_refusal_says_so
