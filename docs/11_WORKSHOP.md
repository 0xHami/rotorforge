# 11 — Workshop parts picker — designed; seed data migrated

Given a build (or a set of builds), a quantity and the workshop variables, produce the
equipment and consumables needed to build and maintain them: per-technician tools, shared
benches, battery charging and safety, storage, and consumables scaled to units. Default:
one technician, off-the-shelf tools; the user raises technicians and target throughput.

Seed: the contractor's 72-item workshop list is in
`catalog_data/candidates/contractor_v9_workshop_seed.json` (names, priorities,
quantities, seller URLs). It is **seed data only**; every tool becomes a catalogue
component (`category` tool subtypes below) with sourced specs where specs matter
(charger cells/power, iron wattage, thrust stand rating) and listings for price.

## Model

New categories (extend `Category` or a parallel `ToolCategory`): `soldering`, `rework`,
`esd`, `hand_tools`, `measurement` (multimeter, scope, tachometer, scale), `power_supply`,
`charger`, `battery_safety` (bags, boxes, extinguisher), `thrust_stand`, `storage`,
`consumable` (solder, heat-shrink, wire by AWG, connectors, zip ties, thread-lock, TPU
filament if printing), `printer` (optional, only when the user chooses in-house parts).

Each tool record: name, subtype, `per` (technician | bench | shop | aircraft), `priority`
(must | nice), `rules` (conditions that require it), specs, listings.

## Rules layer (`rotorforge_engine/outputs/workshop.py`)

Inputs: builds (parts and classes), quantity, technicians, throughput per week, in_house_parts flag.
Rules (each a function with a test):
- Per technician: soldering station (≥ 60 W; ≥ 100 W when any pack lead is 10 AWG or thicker), fume extractor, ESD mat and strap, hex drivers and screwdrivers (sizes from the frames' screw sizes), cutters/strippers/tweezers, multimeter, smoke stopper (rated for the highest cell count in the builds).
- Per bench (shared): bench power supply (volts ≥ max pack voltage), hot-air rework, microscope (nice), scope or 3-in-1 meter (nice).
- Propulsion test: thrust stand rated above the largest motor's published max thrust (10 kg stand is not enough for 21-inch motors), tachometer, precision scale (≥ 1.2 × AUW of the heaviest build).
- Charging: charger class by the highest cell count (6S, 8S, 12S, 14S) and channels from the sortie schedule (packs to charge per day ÷ charger throughput); battery checker; fireproof bags/boxes sized by pack count; extinguisher(s) by shop size.
- Crimping: AS150/XT150 crimp or solder tooling when any build uses them; 8–10 AWG lugs.
- Consumables scaled by quantity: solder, heat-shrink by wire size, wire by AWG and length from the wiring rows, connectors by type and count, zip ties, thread-lock, double-sided tape, TPU/PETG when in-house parts.
- Storage: bins by part count; shelving by aircraft footprint × quantity in progress.
- Printer/CNC: only when `in_house_parts` is set; otherwise print/CNC services are listed as a service line.

Output: lines (bucket `fleet`), quantities with the rule that produced each, priced from listings where available, unpriced otherwise; a layout summary (benches, charging area away from benches).

## Checklist
- [x] WSH-001 Workshop seed migrated from the contractor files (72 items, unsourced) — run
- [ ] WSH-002 Tool categories and the tool record model; `REQUIRED_FIELDS` for chargers/irons/stands — test: parse
- [ ] WSH-003 Sourced tool catalogue: chargers (6S/12S/14S classes), irons, thrust stands, safety — CAT pipeline on manufacturer pages; test: ≥ 20 sourced tools
- [ ] WSH-010 `workshop.py` rules layer with one test per rule above — tests: a 12S hexa build requires a 12S charger class and a > 10 kg thrust stand; a 4S trainer does not
- [ ] WSH-011 Consumables from the wiring rows (wire length and AWG, connector counts) — test: totals scale with quantity
- [ ] WSH-012 Charger channels from the sortie schedule (uses `packs_needed`) — test
- [ ] WSH-013 API `/api/workshop` and the Workshop page (API-010, WEB-013) — tests
- [ ] WSH-014 Budget scope `workshop` included in the budget check when selected (engine already carries `budget_scope.workshop`; the cost comes from this layer) — test: budget refusal mentions the workshop cost
