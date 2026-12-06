<p align="center"><img src="docs/assets/hero.svg" width="100%" alt="Rotorforge: a mission in, a proven aircraft out"></p>

<p align="center">
<img src="docs/assets/badges/types.svg" height="28" alt="Foundational types built">
<img src="docs/assets/badges/reference.svg" height="28" alt="Reference aircraft built">
<img src="docs/assets/badges/generated.svg" height="28" alt="Generated designs kept">
<img src="docs/assets/badges/confidence.svg" height="28" alt="Confidence of every design">
<br>
<img src="docs/assets/badges/parts.svg" height="28" alt="Sourced parts">
<img src="docs/assets/badges/physics.svg" height="28" alt="Engine: deterministic physics">
<img src="docs/assets/badges/python.svg" height="28" alt="Python 3.12 or newer">
<img src="docs/assets/badges/verified.svg" height="28" alt="Verified by">
</p>

# Rotorforge

Rotorforge is a deterministic, physics-based parts picker for multirotor aircraft (quad and hexa, any size) with a
workshop parts picker. A product of Kohi Research Corporation (KRC).

You state a mission, for example "carry 3 kg over 10 km on a fibre link in moderate wind". Rotorforge answers with a
complete, compatible aircraft made of sourced parts: the parts with their store listings, mass and performance, a proof
for every interface between parts, a confidence score, wiring, placement and centre of gravity, a 3D view, firmware
parameters, a build guide and the workshop to build the fleet. When the numbers do not support the mission it refuses,
and the refusal carries the numbers: what was asked, what is possible, the nearest build and what to relax.

| Rule | What it means |
|---|---|
| The engine is physics | Every part is picked and every figure computed by deterministic physics. A language model may fill in the request and write English. It never changes a number or picks a part. |
| Nothing unsourced | Every field of every part carries its source, how it was read and the date. A missing figure is reported as unverified, never passed in silence. |
| No caps | No limit on propeller size, voltage, mass, payload or range. The limits are physics and what the catalogue holds. |
| Margins are yours | Every margin is a named policy value with its meaning. You may change it per build; the physics does not change. |

<p align="center"><img src="docs/assets/pipeline.svg" width="100%" alt="A request's way through the engine: the mission, the engine, the verdict, the outputs"></p>

## Contents

- [The reference book and its results](#the-reference-book-and-its-results)
- [How a design is verified](#how-a-design-is-verified)
- [Generating designs that do not exist](#generating-designs-that-do-not-exist)
- [The app](#the-app)
- [Run it](#run-it)
- [The engine from Python](#the-engine-from-python)
- [Acquisition and ingestion](#acquisition-and-ingestion)
- [Documentation](#documentation)

## The reference book and its results

[`Rotorforge_Reference_Drone_Types.pdf`](Rotorforge_Reference_Drone_Types.pdf) is the book this repository is built to
answer. It describes 21 foundational drone types, from a micro whoop to a heavy-lift cargo hexacopter, each the founder of
a family the picker must be able to build at any size.

In Rotorforge every type is a saved profile ([`catalog_data/profiles/`](catalog_data/profiles/), `tNN-*.json`): a whole
request that asks for a confidence of 90 %. The six reference aircraft the engine was first built against sit beside
them and ask the same. All 27 load from the profile list of the parts picker, each with its verified answer.

`python scripts/designs.py verify` builds every profile on the real catalogue and writes what the engine answers. The
results below are that output, kept in [`catalog_data/designs/`](catalog_data/designs/).

<!-- designs:begin (written by `python scripts/designs.py pictures`; edit the records, not this block) -->

### The 21 foundational types

**16 of the 21 types build at 90 % confidence or more** on the sourced catalogue. The others are refused with the numbers: what was asked, what is possible, and what the catalogue lacks. A card links to the type's record.

<p align="center">
<a href="catalog_data/designs/types/t04-5-inch-freestyle-drone.json"><img src="docs/assets/designs/t04-5-inch-freestyle-drone.svg" width="32%" align="top" alt="Type 04: 5-inch freestyle drone: quad, 4.7 in, 6S, 0.90 kg, confidence 99.5 %"></a>
<a href="catalog_data/designs/types/t05-long-range-cruiser.json"><img src="docs/assets/designs/t05-long-range-cruiser.svg" width="32%" align="top" alt="Type 05: Long-range cruiser: quad, 7 in, 3S, 0.77 kg, confidence 98.0 %"></a>
<a href="catalog_data/designs/types/t06-developer-and-research-drone.json"><img src="docs/assets/designs/t06-developer-and-research-drone.svg" width="32%" align="top" alt="Type 06: Developer and research drone: quad, 18 in, 6S, 2.83 kg, confidence 98.6 %"></a>
<a href="catalog_data/designs/types/t07-heavy-cinema-hexacopter.json"><img src="docs/assets/designs/t07-heavy-cinema-hexacopter.svg" width="32%" align="top" alt="Type 07: Heavy cinema hexacopter: hexa, 30 in, 12S, 17.97 kg, confidence 98.5 %"></a>
<a href="catalog_data/designs/types/t08-mapping-drone.json"><img src="docs/assets/designs/t08-mapping-drone.svg" width="32%" align="top" alt="Type 08: Mapping drone: quad, 17 in, 6S, 3.49 kg, confidence 97.2 %"></a>
<a href="catalog_data/designs/types/t09-lidar-survey-hexacopter.json"><img src="docs/assets/designs/t09-lidar-survey-hexacopter.svg" width="32%" align="top" alt="Type 09: LiDAR survey hexacopter: hexa, 29 in, 8S, 11.43 kg, confidence 92.8 %"></a>
<a href="catalog_data/designs/types/t10-close-range-inspection-drone.json"><img src="docs/assets/designs/t10-close-range-inspection-drone.svg" width="32%" align="top" alt="Type 10: Close-range inspection drone: quad, 14 in, 12S, 4.39 kg, confidence 96.1 %"></a>
<a href="catalog_data/designs/types/t11-confined-space-inspection-drone.json"><img src="docs/assets/designs/t11-confined-space-inspection-drone.svg" width="32%" align="top" alt="Type 11: Confined-space inspection drone: quad, 5 in, 6S, 1.26 kg, confidence 99.2 %"></a>
<a href="catalog_data/designs/types/t12-crop-scouting-drone.json"><img src="docs/assets/designs/t12-crop-scouting-drone.svg" width="32%" align="top" alt="Type 12: Crop-scouting drone: quad, 18 in, 6S, 2.93 kg, confidence 95.6 %"></a>
<a href="catalog_data/designs/types/t14-parcel-delivery-drone.json"><img src="docs/assets/designs/t14-parcel-delivery-drone.svg" width="32%" align="top" alt="Type 14: Parcel delivery drone: quad, 21 in, 12S, 5.80 kg, confidence 96.0 %"></a>
<a href="catalog_data/designs/types/t16-portable-surveillance-and-public-safety-drone.json"><img src="docs/assets/designs/t16-portable-surveillance-and-public-safety-drone.svg" width="32%" align="top" alt="Type 16: Portable surveillance and public-safety drone: quad, 17 in, 6S, 3.75 kg, confidence 95.4 %"></a>
<a href="catalog_data/designs/types/t17-drone-in-a-box-security-patrol.json"><img src="docs/assets/designs/t17-drone-in-a-box-security-patrol.svg" width="32%" align="top" alt="Type 17: Drone-in-a-box security patrol: quad, 17 in, 6S, 3.75 kg, confidence 95.4 %"></a>
<a href="catalog_data/designs/types/t18-tethered-overwatch-drone.json"><img src="docs/assets/designs/t18-tethered-overwatch-drone.svg" width="32%" align="top" alt="Type 18: Tethered overwatch drone: quad, 30 in, 12S, 10.45 kg, confidence 98.0 %"></a>
<a href="catalog_data/designs/types/t19-fibre-optic-fpv-reconnaissance-drone.json"><img src="docs/assets/designs/t19-fibre-optic-fpv-reconnaissance-drone.svg" width="32%" align="top" alt="Type 19: Fibre-optic FPV reconnaissance drone: quad, 8.625 in, 8S, 3.14 kg, confidence 94.7 %"></a>
<a href="catalog_data/designs/types/t20-ai-flown-fibre-optic-drone.json"><img src="docs/assets/designs/t20-ai-flown-fibre-optic-drone.svg" width="32%" align="top" alt="Type 20: AI-flown fibre-optic drone: quad, 14 in, 12S, 5.65 kg, confidence 94.2 %"></a>
<a href="catalog_data/designs/types/t21-light-show-swarm-drone.json"><img src="docs/assets/designs/t21-light-show-swarm-drone.svg" width="32%" align="top" alt="Type 21: Light-show swarm drone: quad, 6.5 in, 3S, 0.84 kg, confidence 95.5 %"></a>
</p>

<p align="center">
<a href="catalog_data/designs/profiles.json"><img src="docs/assets/designs/t01-micro-whoop.svg" width="32%" align="top" alt="Type 01: Micro whoop: refused on the catalogue"></a>
<a href="catalog_data/designs/profiles.json"><img src="docs/assets/designs/t02-sub-250-g-pocket-fpv.svg" width="32%" align="top" alt="Type 02: Sub-250 g pocket FPV: refused on the catalogue"></a>
<a href="catalog_data/designs/profiles.json"><img src="docs/assets/designs/t03-5-inch-racing-drone.svg" width="32%" align="top" alt="Type 03: 5-inch racing drone: refused on thrust-to-weight"></a>
<a href="catalog_data/designs/profiles.json"><img src="docs/assets/designs/t13-agricultural-sprayer-and-spreader.svg" width="32%" align="top" alt="Type 13: Agricultural sprayer and spreader: refused on confidence"></a>
<a href="catalog_data/designs/profiles.json"><img src="docs/assets/designs/t15-heavy-lift-cargo-hexacopter.svg" width="32%" align="top" alt="Type 15: Heavy-lift cargo hexacopter: refused on payload"></a>
</p>

| Profile | Answer | Aircraft | Take-off | Hover | Range | Confidence |
|---|---|---|---|---|---|---|
| Type 01: Micro whoop | refused on the catalogue | Nothing: the catalogue holds no complete combination for this request | | | | |
| Type 02: Sub-250 g pocket FPV | refused on the catalogue | Nothing: the catalogue holds no complete combination for this request | | | | |
| Type 03: 5-inch racing drone | refused on thrust-to-weight | 9.46 is the highest any catalogue combination reaches (quad, 5.1 in, 6S, 0.97 kg), 6.62 after the derate | | | | |
| [Type 04: 5-inch freestyle drone](catalog_data/designs/types/t04-5-inch-freestyle-drone.json) | built | quad, 4 x 4.7 in, 6S | 0.90 kg | 8 min | 2.8 km | **99.5 %** |
| [Type 05: Long-range cruiser](catalog_data/designs/types/t05-long-range-cruiser.json) | built | quad, 4 x 7 in, 3S | 0.77 kg | 44 min | 11.2 km | **98.0 %** |
| [Type 06: Developer and research drone](catalog_data/designs/types/t06-developer-and-research-drone.json) | built | quad, 4 x 18 in, 6S | 2.83 kg | 33 min | 6.3 km | **98.6 %** |
| [Type 07: Heavy cinema hexacopter](catalog_data/designs/types/t07-heavy-cinema-hexacopter.json) | built | hexa, 6 x 30 in, 12S | 17.97 kg | 23 min | 6.3 km | **98.5 %** |
| [Type 08: Mapping drone](catalog_data/designs/types/t08-mapping-drone.json) | built | quad, 4 x 17 in, 6S | 3.49 kg | 53 min | 12.5 km | **97.2 %** |
| [Type 09: LiDAR survey hexacopter](catalog_data/designs/types/t09-lidar-survey-hexacopter.json) | built | hexa, 6 x 29 in, 8S | 11.43 kg | 38 min | 7.7 km | **92.8 %** |
| [Type 10: Close-range inspection drone](catalog_data/designs/types/t10-close-range-inspection-drone.json) | built | quad, 4 x 14 in, 12S | 4.39 kg | 45 min | 15.2 km | **96.1 %** |
| [Type 11: Confined-space inspection drone](catalog_data/designs/types/t11-confined-space-inspection-drone.json) | built | quad, 4 x 5 in, 6S | 1.26 kg | 17 min | 7.9 km | **99.2 %** |
| [Type 12: Crop-scouting drone](catalog_data/designs/types/t12-crop-scouting-drone.json) | built | quad, 4 x 18 in, 6S | 2.93 kg | 43 min | 8.4 km | **95.6 %** |
| Type 13: Agricultural sprayer and spreader | refused on confidence | 89.8 % is the highest confidence of any combination that passes every requirement check and compatibility proof | | | | |
| [Type 14: Parcel delivery drone](catalog_data/designs/types/t14-parcel-delivery-drone.json) | built | quad, 4 x 21 in, 12S | 5.80 kg | 33 min | 9.4 km | **96.0 %** |
| Type 15: Heavy-lift cargo hexacopter | refused on payload | 13.74 kg is the most any catalogue combination lifts at that margin (hexa, 29 in, 12S, 1050 mAh) | | | | |
| [Type 16: Portable surveillance and public-safety drone](catalog_data/designs/types/t16-portable-surveillance-and-public-safety-drone.json) | built | quad, 4 x 17 in, 6S | 3.75 kg | 47 min | 11.6 km | **95.4 %** |
| [Type 17: Drone-in-a-box security patrol](catalog_data/designs/types/t17-drone-in-a-box-security-patrol.json) | built | quad, 4 x 17 in, 6S | 3.75 kg | 47 min | 11.6 km | **95.4 %** |
| [Type 18: Tethered overwatch drone](catalog_data/designs/types/t18-tethered-overwatch-drone.json) | built | quad, 4 x 30 in, 12S | 10.45 kg | ground power | on its tether | **98.0 %** |
| [Type 19: Fibre-optic FPV reconnaissance drone](catalog_data/designs/types/t19-fibre-optic-fpv-reconnaissance-drone.json) | built | quad, 4 x 8.625 in, 8S | 3.14 kg | 22 min | 10.1 km | **94.7 %** |
| [Type 20: AI-flown fibre-optic drone](catalog_data/designs/types/t20-ai-flown-fibre-optic-drone.json) | built | quad, 4 x 14 in, 12S | 5.65 kg | 30 min | 10.1 km | **94.2 %** |
| [Type 21: Light-show swarm drone](catalog_data/designs/types/t21-light-show-swarm-drone.json) | built | quad, 4 x 6.5 in, 3S | 0.84 kg | 19 min | 5.4 km | **95.5 %** |

Every answer in this table was verified by Claude Mythos 5.2 on 2026-12-05.

### The six reference aircraft

The acceptance requests the engine was first built against, asked at the same 90 %: 4 of 6 build.

<p align="center">
<a href="catalog_data/designs/reference/02-5-inch-trainer-cheapest.json"><img src="docs/assets/designs/02-5-inch-trainer-cheapest.svg" width="32%" align="top" alt="5-inch trainer, cheapest: quad, 5 in, 4S, 0.81 kg, confidence 98.5 %"></a>
<a href="catalog_data/designs/reference/03-7-inch-long-range-10-km.json"><img src="docs/assets/designs/03-7-inch-long-range-10-km.svg" width="32%" align="top" alt="7-inch long range, 10 km: quad, 7 in, 4S, 1.08 kg, confidence 97.2 %"></a>
<a href="catalog_data/designs/reference/04-fibre-human-pilot-3-kg-10-km.json"><img src="docs/assets/designs/04-fibre-human-pilot-3-kg-10-km.svg" width="32%" align="top" alt="Fibre, human pilot, 3 kg, 10 km: quad, 30 in, 12S, 15.19 kg, confidence 99.6 %"></a>
<a href="catalog_data/designs/reference/05-fibre-ai-ground-station-3-kg-10-km.json"><img src="docs/assets/designs/05-fibre-ai-ground-station-3-kg-10-km.svg" width="32%" align="top" alt="Fibre, AI ground station, 3 kg, 10 km: quad, 30 in, 12S, 15.19 kg, confidence 99.6 %"></a>
<a href="catalog_data/designs/profiles.json"><img src="docs/assets/designs/01-3-inch-trainer.svg" width="32%" align="top" alt="3-inch trainer: refused on the catalogue"></a>
<a href="catalog_data/designs/profiles.json"><img src="docs/assets/designs/06-autonomous-no-payload-1-km-15-min.svg" width="32%" align="top" alt="Autonomous, no payload, 1 km, 15 min: refused on the catalogue"></a>
</p>

| Profile | Answer | Aircraft | Take-off | Hover | Range | Confidence |
|---|---|---|---|---|---|---|
| 3-inch trainer | refused on the catalogue | Nothing: the catalogue holds no complete combination for this request | | | | |
| [5-inch trainer, cheapest](catalog_data/designs/reference/02-5-inch-trainer-cheapest.json) | built | quad, 4 x 5 in, 4S | 0.81 kg | 16 min | 7.8 km | **98.5 %** |
| [7-inch long range, 10 km](catalog_data/designs/reference/03-7-inch-long-range-10-km.json) | built | quad, 4 x 7 in, 4S | 1.08 kg | 37 min | 15.2 km | **97.2 %** |
| [Fibre, human pilot, 3 kg, 10 km](catalog_data/designs/reference/04-fibre-human-pilot-3-kg-10-km.json) | built | quad, 4 x 30 in, 12S | 15.19 kg | 42 min | 10.1 km | **99.6 %** |
| [Fibre, AI ground station, 3 kg, 10 km](catalog_data/designs/reference/05-fibre-ai-ground-station-3-kg-10-km.json) | built | quad, 4 x 30 in, 12S | 15.19 kg | 42 min | 10.1 km | **99.6 %** |
| Autonomous, no payload, 1 km, 15 min | refused on the catalogue | Nothing: the catalogue holds no complete combination for this request | | | | |

Every answer in this table was verified by Claude Mythos 5.2 on 2026-12-05.

### One scale

<p align="center"><img src="docs/assets/fleet.svg" width="100%" alt="The seeded profiles that build, from above at one scale"></p>

### Designs that did not exist

The generator drew 150 crossings of the library's designs, a model (claude-mythos-5-2) wrote a request for each, and the engine built every one. **102 stand at 90 % confidence or more** and are kept, from 0.58 kg to 19.53 kg at take-off, on 93 different sets of motor, propeller, ESC, controller and battery.

<p align="center"><img src="docs/assets/scale.svg" width="100%" alt="Every design of the library by take-off mass and propeller diameter"></p>

| Run | Proposed by | Drawn | Kept | Refused | Not built for another reason | Lightest | Heaviest |
|---|---|---|---|---|---|---|---|
| [2026-12-05-seed1](catalog_data/designs/runs/2026-12-05-seed1.json) | claude-mythos-5-2 | 100 | **68** | 32 | 0 | 0.58 kg | 19.53 kg |
| [2026-12-05-seed2](catalog_data/designs/runs/2026-12-05-seed2.json) | claude-mythos-5-2 | 50 | **34** | 16 | 0 | 0.61 kg | 17.2 kg |

What the engine refused, by the constraint it named (each refusal is in its run's report with what was asked and what is possible):

| Refused on | Requests |
|---|---|
| confidence | 13 |
| endurance | 12 |
| range | 12 |
| payload | 8 |
| the size limit | 1 |
| payload and range | 1 |
| compatibility, fibre length to mission | 1 |

The lightest nine, then the rest:

<p align="center">
<a href="catalog_data/designs/generated/g-5b8ff050-windy-day-rooftop-peek-drone.json"><img src="docs/assets/designs/g-5b8ff050-windy-day-rooftop-peek-drone.svg" width="32%" align="top" alt="Windy-day rooftop peek drone: quad, 4.5 in, 4S, 0.58 kg, confidence 98.2 %"></a>
<a href="catalog_data/designs/generated/g-c444a71c-rain-proof-inspection-lighting-drone.json"><img src="docs/assets/designs/g-c444a71c-rain-proof-inspection-lighting-drone.svg" width="32%" align="top" alt="Rain-proof inspection lighting drone: quad, 5.7 in, 3S, 0.61 kg, confidence 96.2 %"></a>
<a href="catalog_data/designs/generated/g-4d154a9f-short-hop-indoor-scanning-drone.json"><img src="docs/assets/designs/g-4d154a9f-short-hop-indoor-scanning-drone.svg" width="32%" align="top" alt="Short-hop indoor scanning drone: quad, 4.5 in, 4S, 0.68 kg, confidence 99.2 %"></a>
<a href="catalog_data/designs/generated/g-5e994b4b-piloted-mist-night-light-painting-drone.json"><img src="docs/assets/designs/g-5e994b4b-piloted-mist-night-light-painting-drone.svg" width="32%" align="top" alt="Piloted mist-night light painting drone: quad, 6 in, 3S, 0.70 kg, confidence 99.4 %"></a>
<a href="catalog_data/designs/generated/g-cbf8c18b-packable-hot-climate-pocket-cruiser.json"><img src="docs/assets/designs/g-cbf8c18b-packable-hot-climate-pocket-cruiser.svg" width="32%" align="top" alt="Packable hot-climate pocket cruiser: quad, 4.2 in, 6S, 0.78 kg, confidence 97.5 %"></a>
<a href="catalog_data/designs/generated/g-57ad8bfe-indoor-fly-through-film-drone.json"><img src="docs/assets/designs/g-57ad8bfe-indoor-fly-through-film-drone.svg" width="32%" align="top" alt="Indoor fly-through film drone: quad, 4.75 in, 4S, 0.80 kg, confidence 99.0 %"></a>
<a href="catalog_data/designs/generated/g-8a368c51-hot-climate-marker-light-drone.json"><img src="docs/assets/designs/g-8a368c51-hot-climate-marker-light-drone.svg" width="32%" align="top" alt="Hot-climate marker light drone: quad, 7 in, 3S, 0.84 kg, confidence 96.5 %"></a>
<a href="catalog_data/designs/generated/g-d00337fe-automatic-paddock-check-cruiser.json"><img src="docs/assets/designs/g-d00337fe-automatic-paddock-check-cruiser.svg" width="32%" align="top" alt="Automatic paddock-check cruiser: quad, 7 in, 4S, 0.88 kg, confidence 94.2 %"></a>
<a href="catalog_data/designs/generated/g-f08bdfd3-damp-room-indoor-inspection-hexacopter.json"><img src="docs/assets/designs/g-f08bdfd3-damp-room-indoor-inspection-hexacopter.svg" width="32%" align="top" alt="Damp-room indoor inspection hexacopter: hexa, 6 in, 3S, 0.89 kg, confidence 99.0 %"></a>
</p>

<details>
<summary>The other 93 generated designs</summary>

<p align="center">
<a href="catalog_data/designs/generated/g-7f7d71de-packable-windy-day-freestyle-drone.json"><img src="docs/assets/designs/g-7f7d71de-packable-windy-day-freestyle-drone.svg" width="32%" align="top" alt="Packable windy-day freestyle drone: quad, 4.5 in, 6S, 1.01 kg, confidence 95.6 %"></a>
<a href="catalog_data/designs/generated/g-ed84fd3c-packable-sea-spray-freestyle-drone.json"><img src="docs/assets/designs/g-ed84fd3c-packable-sea-spray-freestyle-drone.svg" width="32%" align="top" alt="Packable sea-spray freestyle drone: quad, 4.5 in, 6S, 1.01 kg, confidence 95.6 %"></a>
<a href="catalog_data/designs/generated/g-ac4fccac-single-flight-hot-duct-inspection-drone.json"><img src="docs/assets/designs/g-ac4fccac-single-flight-hot-duct-inspection-drone.svg" width="32%" align="top" alt="Single-flight hot duct inspection drone: quad, 4.5 in, 6S, 1.02 kg, confidence 99.2 %"></a>
<a href="catalog_data/designs/generated/g-5bc9a02d-hot-glasshouse-indoor-hexacopter.json"><img src="docs/assets/designs/g-5bc9a02d-hot-glasshouse-indoor-hexacopter.svg" width="32%" align="top" alt="Hot-glasshouse indoor hexacopter: hexa, 5 in, 4S, 1.08 kg, confidence 99.5 %"></a>
<a href="catalog_data/designs/generated/g-745cad07-rain-proof-collapse-entry-scout-hexacopter.json"><img src="docs/assets/designs/g-745cad07-rain-proof-collapse-entry-scout-hexacopter.svg" width="32%" align="top" alt="Rain-proof collapse entry scout hexacopter: hexa, 4.2 in, 6S, 1.11 kg, confidence 99.6 %"></a>
<a href="catalog_data/designs/generated/g-6c78d63e-single-flight-7-inch-dune-crest-fibre.json"><img src="docs/assets/designs/g-6c78d63e-single-flight-7-inch-dune-crest-fibre.svg" width="32%" align="top" alt="Single-flight 7-inch dune-crest fibre spotter: quad, 7 in, 4S, 1.19 kg, confidence 95.8 %"></a>
<a href="catalog_data/designs/generated/g-1bd9a196-windy-ridge-7-inch-fibre-autonomy-testbed.json"><img src="docs/assets/designs/g-1bd9a196-windy-ridge-7-inch-fibre-autonomy-testbed.svg" width="32%" align="top" alt="Windy-ridge 7-inch fibre autonomy testbed: quad, 7 in, 4S, 1.19 kg, confidence 96.5 %"></a>
<a href="catalog_data/designs/generated/g-27360d39-storm-weather-flight-control-testbed.json"><img src="docs/assets/designs/g-27360d39-storm-weather-flight-control-testbed.svg" width="32%" align="top" alt="Storm-weather flight control testbed: quad, 5 in, 6S, 1.23 kg, confidence 95.5 %"></a>
<a href="catalog_data/designs/generated/g-e09b8f41-redundant-windy-cooling-tower-inspection.json"><img src="docs/assets/designs/g-e09b8f41-redundant-windy-cooling-tower-inspection.svg" width="32%" align="top" alt="Redundant windy cooling-tower inspection hexacopter: hexa, 4.5 in, 6S, 1.25 kg, confidence 97.7 %"></a>
<a href="catalog_data/designs/generated/g-0e7f10a8-gale-day-coastal-erosion-mapping-drone.json"><img src="docs/assets/designs/g-0e7f10a8-gale-day-coastal-erosion-mapping-drone.svg" width="32%" align="top" alt="Gale-day coastal erosion mapping drone: quad, 7 in, 6S, 1.25 kg, confidence 95.9 %"></a>
<a href="catalog_data/designs/generated/g-a6bb73bd-backpack-search-hexacopter.json"><img src="docs/assets/designs/g-a6bb73bd-backpack-search-hexacopter.svg" width="32%" align="top" alt="Backpack search hexacopter: hexa, 6 in, 4S, 1.38 kg, confidence 97.4 %"></a>
<a href="catalog_data/designs/generated/g-272d42b9-compact-single-flight-radio-gust-probe.json"><img src="docs/assets/designs/g-272d42b9-compact-single-flight-radio-gust-probe.svg" width="32%" align="top" alt="Compact single-flight radio gust probe: quad, 6 in, 6S, 1.44 kg, confidence 97.0 %"></a>
<a href="catalog_data/designs/generated/g-839eca49-long-course-racing-drone.json"><img src="docs/assets/designs/g-839eca49-long-course-racing-drone.svg" width="32%" align="top" alt="Long-course racing drone: quad, 10 in, 8S, 1.48 kg, confidence 97.4 %"></a>
<a href="catalog_data/designs/generated/g-689b9cc0-expendable-short-range-fibre-scout.json"><img src="docs/assets/designs/g-689b9cc0-expendable-short-range-fibre-scout.svg" width="32%" align="top" alt="Expendable short-range fibre scout: quad, 7 in, 4S, 1.54 kg, confidence 96.5 %"></a>
<a href="catalog_data/designs/generated/g-2e74a58a-frozen-roof-fibre-peek-drone.json"><img src="docs/assets/designs/g-2e74a58a-frozen-roof-fibre-peek-drone.svg" width="32%" align="top" alt="Frozen-roof fibre peek drone: quad, 8 in, 6S, 1.54 kg, confidence 96.5 %"></a>
<a href="catalog_data/designs/generated/g-4c8214d3-winter-all-weather-fibre-crew-trainer.json"><img src="docs/assets/designs/g-4c8214d3-winter-all-weather-fibre-crew-trainer.svg" width="32%" align="top" alt="Winter all-weather fibre crew trainer: quad, 8 in, 6S, 1.54 kg, confidence 96.5 %"></a>
<a href="catalog_data/designs/generated/g-2cfab71a-indoor-fibre-autonomy-testbed.json"><img src="docs/assets/designs/g-2cfab71a-indoor-fibre-autonomy-testbed.svg" width="32%" align="top" alt="Indoor fibre autonomy testbed: quad, 8 in, 6S, 1.63 kg, confidence 96.1 %"></a>
<a href="catalog_data/designs/generated/g-a8d55ace-single-flight-desert-wind-fibre-spotter.json"><img src="docs/assets/designs/g-a8d55ace-single-flight-desert-wind-fibre-spotter.svg" width="32%" align="top" alt="Single-flight desert-wind fibre spotter: quad, 9 in, 6S, 1.75 kg, confidence 96.9 %"></a>
<a href="catalog_data/designs/generated/g-d86f1bf6-piloted-perimeter-alarm-responder.json"><img src="docs/assets/designs/g-d86f1bf6-piloted-perimeter-alarm-responder.svg" width="32%" align="top" alt="Piloted perimeter alarm responder: quad, 9 in, 6S, 1.86 kg, confidence 99.0 %"></a>
<a href="catalog_data/designs/generated/g-2bc6d4c0-packable-single-flight-flood-channel-fibre.json"><img src="docs/assets/designs/g-2bc6d4c0-packable-single-flight-flood-channel-fibre.svg" width="32%" align="top" alt="Packable single-flight flood-channel fibre scout hexacopter: hexa, 5.7 in, 4S, 2.08 kg, confidence 96.3 %"></a>
<a href="catalog_data/designs/generated/g-5253b1f1-fibre-flown-desert-wind-light-painting-drone.json"><img src="docs/assets/designs/g-5253b1f1-fibre-flown-desert-wind-light-painting-drone.svg" width="32%" align="top" alt="Fibre-flown desert-wind light painting drone: quad, 10 in, 6S, 2.18 kg, confidence 95.7 %"></a>
<a href="catalog_data/designs/generated/g-d192b79a-fibre-flown-wet-culvert-inspection.json"><img src="docs/assets/designs/g-d192b79a-fibre-flown-wet-culvert-inspection.svg" width="32%" align="top" alt="Fibre-flown wet culvert inspection hexacopter: hexa, 6 in, 4S, 2.23 kg, confidence 95.3 %"></a>
<a href="catalog_data/designs/generated/g-85592809-fibre-flown-mountain-scene-light.json"><img src="docs/assets/designs/g-85592809-fibre-flown-mountain-scene-light.svg" width="32%" align="top" alt="Fibre-flown mountain scene light: quad, 11 in, 6S, 2.40 kg, confidence 95.7 %"></a>
<a href="catalog_data/designs/generated/g-09ea557d-wet-gallery-fibre-autonomy-testbed.json"><img src="docs/assets/designs/g-09ea557d-wet-gallery-fibre-autonomy-testbed.svg" width="32%" align="top" alt="Wet-gallery fibre autonomy testbed: quad, 18 in, 4S, 2.48 kg, confidence 91.8 %"></a>
<a href="catalog_data/designs/generated/g-fe641fbf-single-flight-ice-breakup-fibre-film-drone.json"><img src="docs/assets/designs/g-fe641fbf-single-flight-ice-breakup-fibre-film-drone.svg" width="32%" align="top" alt="Single-flight ice-breakup fibre film drone: quad, 11.5 in, 6S, 2.55 kg, confidence 96.4 %"></a>
<a href="catalog_data/designs/generated/g-3e7997cf-piloted-tethered-mountain-aid-post-overview.json"><img src="docs/assets/designs/g-3e7997cf-piloted-tethered-mountain-aid-post-overview.svg" width="32%" align="top" alt="Piloted tethered mountain aid-post overview drone: quad, 9 in, 8S, 2.56 kg, confidence 98.9 %"></a>
<a href="catalog_data/designs/generated/g-5b18d9db-piloted-tethered-crash-scene-overview-drone.json"><img src="docs/assets/designs/g-5b18d9db-piloted-tethered-crash-scene-overview-drone.svg" width="32%" align="top" alt="Piloted tethered crash-scene overview drone: quad, 12 in, 6S, 2.61 kg, confidence 96.7 %"></a>
<a href="catalog_data/designs/generated/g-68c7d46f-sheltered-stadium-tethered-show-light-drone.json"><img src="docs/assets/designs/g-68c7d46f-sheltered-stadium-tethered-show-light-drone.svg" width="32%" align="top" alt="Sheltered-stadium tethered show light drone: quad, 18 in, 4S, 2.65 kg, confidence 99.0 %"></a>
<a href="catalog_data/designs/generated/g-0b7ba2ad-single-flight-fibre-observation-drone.json"><img src="docs/assets/designs/g-0b7ba2ad-single-flight-fibre-observation-drone.svg" width="32%" align="top" alt="Single-flight fibre observation drone: quad, 18 in, 6S, 2.77 kg, confidence 96.8 %"></a>
<a href="catalog_data/designs/generated/g-60fb361d-packable-all-weather-fibre-scout-hexacopter.json"><img src="docs/assets/designs/g-60fb361d-packable-all-weather-fibre-scout-hexacopter.svg" width="32%" align="top" alt="Packable all-weather fibre scout hexacopter: hexa, 6.5 in, 6S, 2.89 kg, confidence 95.7 %"></a>
<a href="catalog_data/designs/generated/g-6e804055-hot-weather-camera-chase-drone.json"><img src="docs/assets/designs/g-6e804055-hot-weather-camera-chase-drone.svg" width="32%" align="top" alt="Hot-weather camera chase drone: quad, 14 in, 12S, 3.05 kg, confidence 95.6 %"></a>
<a href="catalog_data/designs/generated/g-065f3694-single-flight-frozen-river-fibre-observer.json"><img src="docs/assets/designs/g-065f3694-single-flight-frozen-river-fibre-observer.svg" width="32%" align="top" alt="Single-flight frozen river fibre observer: quad, 18 in, 6S, 3.18 kg, confidence 93.5 %"></a>
<a href="catalog_data/designs/generated/g-ce00f58a-all-weather-fibre-route-scout.json"><img src="docs/assets/designs/g-ce00f58a-all-weather-fibre-route-scout.svg" width="32%" align="top" alt="All-weather fibre route scout: quad, 9 in, 8S, 3.25 kg, confidence 96.4 %"></a>
<a href="catalog_data/designs/generated/g-6c6d82d6-hot-warehouse-fibre-cargo-autonomy-testbed.json"><img src="docs/assets/designs/g-6c6d82d6-hot-warehouse-fibre-cargo-autonomy-testbed.svg" width="32%" align="top" alt="Hot-warehouse fibre cargo autonomy testbed: quad, 17 in, 6S, 3.31 kg, confidence 98.0 %"></a>
<a href="catalog_data/designs/generated/g-c2e6f76a-winter-motor-failure-drill-trainer.json"><img src="docs/assets/designs/g-c2e6f76a-winter-motor-failure-drill-trainer.svg" width="32%" align="top" alt="Winter motor-failure drill trainer hexacopter: hexa, 12 in, 6S, 3.36 kg, confidence 99.4 %"></a>
<a href="catalog_data/designs/generated/g-671e82ef-misty-valley-long-range-cruiser.json"><img src="docs/assets/designs/g-671e82ef-misty-valley-long-range-cruiser.svg" width="32%" align="top" alt="Misty-valley long-range cruiser: quad, 9 in, 8S, 3.53 kg, confidence 92.2 %"></a>
<a href="catalog_data/designs/generated/g-32e2d04d-hot-wind-subject-tracking-research-drone.json"><img src="docs/assets/designs/g-32e2d04d-hot-wind-subject-tracking-research-drone.svg" width="32%" align="top" alt="Hot-wind subject tracking research drone: quad, 22 in, 12S, 3.55 kg, confidence 94.5 %"></a>
<a href="catalog_data/designs/generated/g-397b0367-sheltered-yard-automatic-stockpile-scanning.json"><img src="docs/assets/designs/g-397b0367-sheltered-yard-automatic-stockpile-scanning.svg" width="32%" align="top" alt="Sheltered-yard automatic stockpile scanning hexacopter: hexa, 18 in, 4S, 3.80 kg, confidence 95.8 %"></a>
<a href="catalog_data/designs/generated/g-f5b64181-open-air-fibre-autonomy-sensor-testbed.json"><img src="docs/assets/designs/g-f5b64181-open-air-fibre-autonomy-sensor-testbed.svg" width="32%" align="top" alt="Open-air fibre autonomy sensor testbed: quad, 17 in, 6S, 3.80 kg, confidence 93.1 %"></a>
<a href="catalog_data/designs/generated/g-e67b086f-sheltered-dock-tethered-watch-drone.json"><img src="docs/assets/designs/g-e67b086f-sheltered-dock-tethered-watch-drone.svg" width="32%" align="top" alt="Sheltered-dock tethered watch drone: quad, 20 in, 6S, 3.92 kg, confidence 99.5 %"></a>
<a href="catalog_data/designs/generated/g-4b932cae-single-flight-fibre-squall-probe.json"><img src="docs/assets/designs/g-4b932cae-single-flight-fibre-squall-probe.svg" width="32%" align="top" alt="Single-flight fibre squall probe: quad, 14 in, 8S, 4.02 kg, confidence 95.0 %"></a>
<a href="catalog_data/designs/generated/g-cd7cc21a-still-lake-reflection-show-hexacopter.json"><img src="docs/assets/designs/g-cd7cc21a-still-lake-reflection-show-hexacopter.svg" width="32%" align="top" alt="Still-lake reflection show hexacopter: hexa, 18 in, 4S, 4.08 kg, confidence 95.2 %"></a>
<a href="catalog_data/designs/generated/g-6da1e774-rain-proof-fibre-spot-lamp-hexacopter.json"><img src="docs/assets/designs/g-6da1e774-rain-proof-fibre-spot-lamp-hexacopter.svg" width="32%" align="top" alt="Rain-proof fibre spot lamp hexacopter: hexa, 17 in, 6S, 4.16 kg, confidence 99.0 %"></a>
<a href="catalog_data/designs/generated/g-8e9bd53a-ai-flown-winter-snow-shed-scout-hexacopter.json"><img src="docs/assets/designs/g-8e9bd53a-ai-flown-winter-snow-shed-scout-hexacopter.svg" width="32%" align="top" alt="AI-flown winter snow-shed scout hexacopter: hexa, 18 in, 4S, 4.20 kg, confidence 96.9 %"></a>
<a href="catalog_data/designs/generated/g-deaf2a8b-autopilot-survey-marker-lamp-hexacopter.json"><img src="docs/assets/designs/g-deaf2a8b-autopilot-survey-marker-lamp-hexacopter.svg" width="32%" align="top" alt="Autopilot survey marker lamp hexacopter: hexa, 14 in, 6S, 4.45 kg, confidence 92.8 %"></a>
<a href="catalog_data/designs/generated/g-69ce0e5e-redundant-mine-gallery-mapping-hexacopter.json"><img src="docs/assets/designs/g-69ce0e5e-redundant-mine-gallery-mapping-hexacopter.svg" width="32%" align="top" alt="Redundant mine gallery mapping hexacopter: hexa, 17 in, 6S, 4.50 kg, confidence 99.9 %"></a>
<a href="catalog_data/designs/generated/g-068afe9d-rain-ready-fibre-mapping-autonomy-testbed.json"><img src="docs/assets/designs/g-068afe9d-rain-ready-fibre-mapping-autonomy-testbed.svg" width="32%" align="top" alt="Rain-ready fibre mapping autonomy testbed: quad, 22 in, 8S, 4.53 kg, confidence 93.7 %"></a>
<a href="catalog_data/designs/generated/g-810ac1dd-fibre-pilot-training-hexacopter.json"><img src="docs/assets/designs/g-810ac1dd-fibre-pilot-training-hexacopter.svg" width="32%" align="top" alt="Fibre pilot training hexacopter: hexa, 20 in, 6S, 4.55 kg, confidence 96.8 %"></a>
<a href="catalog_data/designs/generated/g-6dd6f110-expendable-drained-aqueduct-fibre-survey.json"><img src="docs/assets/designs/g-6dd6f110-expendable-drained-aqueduct-fibre-survey.svg" width="32%" align="top" alt="Expendable drained-aqueduct fibre survey drone: quad, 22 in, 8S, 4.66 kg, confidence 97.4 %"></a>
<a href="catalog_data/designs/generated/g-51087c1a-redundant-piloted-lake-shore-mapping.json"><img src="docs/assets/designs/g-51087c1a-redundant-piloted-lake-shore-mapping.svg" width="32%" align="top" alt="Redundant piloted lake-shore mapping hexacopter: hexa, 17 in, 6S, 5.01 kg, confidence 99.2 %"></a>
<a href="catalog_data/designs/generated/g-8f9b5943-expendable-hot-gallery-fibre-mapping.json"><img src="docs/assets/designs/g-8f9b5943-expendable-hot-gallery-fibre-mapping.svg" width="32%" align="top" alt="Expendable hot-gallery fibre mapping hexacopter: hexa, 15 in, 6S, 5.38 kg, confidence 99.9 %"></a>
<a href="catalog_data/designs/generated/g-c6580955-single-flight-desert-scanner-rehearsal.json"><img src="docs/assets/designs/g-c6580955-single-flight-desert-scanner-rehearsal.svg" width="32%" align="top" alt="Single-flight desert scanner rehearsal hexacopter: hexa, 15 in, 8S, 5.52 kg, confidence 98.9 %"></a>
<a href="catalog_data/designs/generated/g-a269037c-single-flight-automatic-dune-scan-rehearsal.json"><img src="docs/assets/designs/g-a269037c-single-flight-automatic-dune-scan-rehearsal.svg" width="32%" align="top" alt="Single-flight automatic dune scan rehearsal hexacopter: hexa, 15 in, 8S, 5.58 kg, confidence 95.9 %"></a>
<a href="catalog_data/designs/generated/g-397085bf-single-flight-sheltered-dock-fibre-autonomy.json"><img src="docs/assets/designs/g-397085bf-single-flight-sheltered-dock-fibre-autonomy.svg" width="32%" align="top" alt="Single-flight sheltered-dock fibre autonomy trial drone: quad, 28 in, 12S, 5.60 kg, confidence 94.9 %"></a>
<a href="catalog_data/designs/generated/g-b8a9fb4d-fibre-guided-tunnel-survey-drone.json"><img src="docs/assets/designs/g-b8a9fb4d-fibre-guided-tunnel-survey-drone.svg" width="32%" align="top" alt="Fibre-guided tunnel survey drone: quad, 21 in, 12S, 5.66 kg, confidence 94.2 %"></a>
<a href="catalog_data/designs/generated/g-ca71e7df-weather-resistant-mast-icing-fibre-scout.json"><img src="docs/assets/designs/g-ca71e7df-weather-resistant-mast-icing-fibre-scout.svg" width="32%" align="top" alt="Weather-resistant mast-icing fibre scout hexacopter: hexa, 13 in, 7S, 5.70 kg, confidence 94.7 %"></a>
<a href="catalog_data/designs/generated/g-5e293201-gale-coast-fibre-rescue-lamp-hexacopter.json"><img src="docs/assets/designs/g-5e293201-gale-coast-fibre-rescue-lamp-hexacopter.svg" width="32%" align="top" alt="Gale-coast fibre rescue lamp hexacopter: hexa, 14 in, 8S, 5.84 kg, confidence 93.8 %"></a>
<a href="catalog_data/designs/generated/g-ba06a5e4-redundant-long-range-lake-cruiser.json"><img src="docs/assets/designs/g-ba06a5e4-redundant-long-range-lake-cruiser.svg" width="32%" align="top" alt="Redundant long-range lake cruiser: hexa, 17 in, 6S, 5.85 kg, confidence 96.5 %"></a>
<a href="catalog_data/designs/generated/g-01dbc5a1-windy-field-harvest-chase-camera-hexacopter.json"><img src="docs/assets/designs/g-01dbc5a1-windy-field-harvest-chase-camera-hexacopter.svg" width="32%" align="top" alt="Windy-field harvest chase camera hexacopter: hexa, 13.5 in, 8S, 5.86 kg, confidence 94.8 %"></a>
<a href="catalog_data/designs/generated/g-d3309c82-single-flight-film-set-fibre-lamp-hexacopter.json"><img src="docs/assets/designs/g-d3309c82-single-flight-film-set-fibre-lamp-hexacopter.svg" width="32%" align="top" alt="Single-flight film-set fibre lamp hexacopter: hexa, 16 in, 6S, 6.01 kg, confidence 95.9 %"></a>
<a href="catalog_data/designs/generated/g-4c95d5a8-redundant-public-safety-crew-trainer.json"><img src="docs/assets/designs/g-4c95d5a8-redundant-public-safety-crew-trainer.svg" width="32%" align="top" alt="Redundant public-safety crew trainer: hexa, 14 in, 8S, 6.15 kg, confidence 99.4 %"></a>
<a href="catalog_data/designs/generated/g-3302a674-redundant-fibre-mapping-hexacopter.json"><img src="docs/assets/designs/g-3302a674-redundant-fibre-mapping-hexacopter.svg" width="32%" align="top" alt="Redundant fibre mapping hexacopter: hexa, 17 in, 6S, 6.17 kg, confidence 91.0 %"></a>
<a href="catalog_data/designs/generated/g-c25da9ba-single-flight-fibre-aid-carrier.json"><img src="docs/assets/designs/g-c25da9ba-single-flight-fibre-aid-carrier.svg" width="32%" align="top" alt="Single-flight fibre aid carrier: quad, 28 in, 12S, 6.28 kg, confidence 90.3 %"></a>
<a href="catalog_data/designs/generated/g-cb2fd246-estate-wide-piloted-crop-scout.json"><img src="docs/assets/designs/g-cb2fd246-estate-wide-piloted-crop-scout.svg" width="32%" align="top" alt="Estate-wide piloted crop scout: quad, 28 in, 12S, 6.46 kg, confidence 93.2 %"></a>
<a href="catalog_data/designs/generated/g-dc79fa55-hot-desert-single-flight-fibre-observer.json"><img src="docs/assets/designs/g-dc79fa55-hot-desert-single-flight-fibre-observer.svg" width="32%" align="top" alt="Hot-desert single-flight fibre observer: quad, 28 in, 12S, 6.59 kg, confidence 94.5 %"></a>
<a href="catalog_data/designs/generated/g-24b44fdf-hot-climate-scanner-crew-training-hexacopter.json"><img src="docs/assets/designs/g-24b44fdf-hot-climate-scanner-crew-training-hexacopter.svg" width="32%" align="top" alt="Hot-climate scanner crew training hexacopter: hexa, 14 in, 8S, 6.75 kg, confidence 99.2 %"></a>
<a href="catalog_data/designs/generated/g-57deb86b-windy-bridge-short-hop-scanning-hexacopter.json"><img src="docs/assets/designs/g-57deb86b-windy-bridge-short-hop-scanning-hexacopter.svg" width="32%" align="top" alt="Windy-bridge short-hop scanning hexacopter: hexa, 16 in, 8S, 6.90 kg, confidence 94.5 %"></a>
<a href="catalog_data/designs/generated/g-d66549c6-single-flight-thin-ice-rescue-drill.json"><img src="docs/assets/designs/g-d66549c6-single-flight-thin-ice-rescue-drill.svg" width="32%" align="top" alt="Single-flight thin-ice rescue drill hexacopter: hexa, 15 in, 8S, 6.98 kg, confidence 99.9 %"></a>
<a href="catalog_data/designs/generated/g-d5f92215-fast-response-incident-pursuit-drone.json"><img src="docs/assets/designs/g-d5f92215-fast-response-incident-pursuit-drone.svg" width="32%" align="top" alt="Fast-response incident pursuit drone: quad, 29 in, 12S, 6.99 kg, confidence 95.6 %"></a>
<a href="catalog_data/designs/generated/g-6a8030ab-expendable-hot-tunnel-long-fibre-scout.json"><img src="docs/assets/designs/g-6a8030ab-expendable-hot-tunnel-long-fibre-scout.svg" width="32%" align="top" alt="Expendable hot-tunnel long fibre scout: quad, 27 in, 12S, 7.11 kg, confidence 93.1 %"></a>
<a href="catalog_data/designs/generated/g-1a822ca6-redundant-high-reservoir-automatic-patrol.json"><img src="docs/assets/designs/g-1a822ca6-redundant-high-reservoir-automatic-patrol.svg" width="32%" align="top" alt="Redundant high-reservoir automatic patrol hexacopter: hexa, 18 in, 8S, 7.37 kg, confidence 92.8 %"></a>
<a href="catalog_data/designs/generated/g-e94c5d3c-redundant-piloted-fibre-reconnaissance.json"><img src="docs/assets/designs/g-e94c5d3c-redundant-piloted-fibre-reconnaissance.svg" width="32%" align="top" alt="Redundant piloted fibre reconnaissance hexacopter: hexa, 14 in, 8S, 7.54 kg, confidence 91.1 %"></a>
<a href="catalog_data/designs/generated/g-9e85398c-fibre-flown-chase-camera-hexacopter.json"><img src="docs/assets/designs/g-9e85398c-fibre-flown-chase-camera-hexacopter.svg" width="32%" align="top" alt="Fibre-flown chase camera hexacopter: hexa, 15.5 in, 12S, 8.26 kg, confidence 91.8 %"></a>
<a href="catalog_data/designs/generated/g-8b6b1cc5-weather-resistant-drainage-adit-mapping.json"><img src="docs/assets/designs/g-8b6b1cc5-weather-resistant-drainage-adit-mapping.svg" width="32%" align="top" alt="Weather-resistant drainage adit mapping hexacopter: hexa, 10 in, 7S, 8.36 kg, confidence 92.7 %"></a>
<a href="catalog_data/designs/generated/g-320cc9f6-redundant-radio-piloted-corridor-mapping.json"><img src="docs/assets/designs/g-320cc9f6-redundant-radio-piloted-corridor-mapping.svg" width="32%" align="top" alt="Redundant radio-piloted corridor mapping hexacopter: hexa, 17 in, 12S, 8.96 kg, confidence 92.5 %"></a>
<a href="catalog_data/designs/generated/g-61790ed7-desert-camp-piloted-tethered-lookout.json"><img src="docs/assets/designs/g-61790ed7-desert-camp-piloted-tethered-lookout.svg" width="32%" align="top" alt="Desert-camp piloted tethered lookout: quad, 30 in, 12S, 9.49 kg, confidence 99.6 %"></a>
<a href="catalog_data/designs/generated/g-b50c86e6-expendable-storm-beacon-drone.json"><img src="docs/assets/designs/g-b50c86e6-expendable-storm-beacon-drone.svg" width="32%" align="top" alt="Expendable storm beacon drone: quad, 28 in, 12S, 9.63 kg, confidence 91.9 %"></a>
<a href="catalog_data/designs/generated/g-5a62ea31-winter-fibre-reconnaissance-hexacopter.json"><img src="docs/assets/designs/g-5a62ea31-winter-fibre-reconnaissance-hexacopter.svg" width="32%" align="top" alt="Winter fibre reconnaissance hexacopter: hexa, 18 in, 12S, 9.63 kg, confidence 94.0 %"></a>
<a href="catalog_data/designs/generated/g-247ad425-incident-scene-mapping-hexacopter.json"><img src="docs/assets/designs/g-247ad425-incident-scene-mapping-hexacopter.svg" width="32%" align="top" alt="Incident-scene mapping hexacopter: hexa, 27 in, 12S, 10.15 kg, confidence 90.0 %"></a>
<a href="catalog_data/designs/generated/g-cf7ee9e1-long-reach-fibre-inspection-drone.json"><img src="docs/assets/designs/g-cf7ee9e1-long-reach-fibre-inspection-drone.svg" width="32%" align="top" alt="Long-reach fibre inspection drone: quad, 24 in, 12S, 10.50 kg, confidence 95.2 %"></a>
<a href="catalog_data/designs/generated/g-f1e35858-wet-weather-piloted-inspection-drone.json"><img src="docs/assets/designs/g-f1e35858-wet-weather-piloted-inspection-drone.svg" width="32%" align="top" alt="Wet-weather piloted inspection drone: quad, 20 in, 12S, 10.63 kg, confidence 92.0 %"></a>
<a href="catalog_data/designs/generated/g-06ae59ed-glasshouse-harvest-runner-camera-hexacopter.json"><img src="docs/assets/designs/g-06ae59ed-glasshouse-harvest-runner-camera-hexacopter.svg" width="32%" align="top" alt="Glasshouse harvest runner camera hexacopter: hexa, 27 in, 12S, 11.21 kg, confidence 99.1 %"></a>
<a href="catalog_data/designs/generated/g-bcd3cb55-redundant-night-lit-fibre-mapping-hexacopter.json"><img src="docs/assets/designs/g-bcd3cb55-redundant-night-lit-fibre-mapping-hexacopter.svg" width="32%" align="top" alt="Redundant night-lit fibre mapping hexacopter: hexa, 19 in, 12S, 11.64 kg, confidence 91.6 %"></a>
<a href="catalog_data/designs/generated/g-40836eaf-automatic-wind-farm-inspection-hexacopter.json"><img src="docs/assets/designs/g-40836eaf-automatic-wind-farm-inspection-hexacopter.svg" width="32%" align="top" alt="Automatic wind-farm inspection hexacopter: hexa, 21 in, 12S, 13.34 kg, confidence 92.8 %"></a>
<a href="catalog_data/designs/generated/g-1186fa38-tethered-winter-broadcast-camera-drone.json"><img src="docs/assets/designs/g-1186fa38-tethered-winter-broadcast-camera-drone.svg" width="32%" align="top" alt="Tethered winter broadcast camera drone: quad, 30 in, 12S, 13.94 kg, confidence 92.8 %"></a>
<a href="catalog_data/designs/generated/g-53d86638-redundant-windy-viaduct-scanning-hexacopter.json"><img src="docs/assets/designs/g-53d86638-redundant-windy-viaduct-scanning-hexacopter.svg" width="32%" align="top" alt="Redundant windy-viaduct scanning hexacopter: hexa, 29 in, 12S, 14.40 kg, confidence 94.6 %"></a>
<a href="catalog_data/designs/generated/g-9fcba020-windy-coast-crowd-show-hexacopter.json"><img src="docs/assets/designs/g-9fcba020-windy-coast-crowd-show-hexacopter.svg" width="32%" align="top" alt="Windy-coast crowd show hexacopter: hexa, 29 in, 12S, 14.65 kg, confidence 95.9 %"></a>
<a href="catalog_data/designs/generated/g-9d399dd7-single-flight-sandstorm-front-fibre-watch.json"><img src="docs/assets/designs/g-9d399dd7-single-flight-sandstorm-front-fibre-watch.svg" width="32%" align="top" alt="Single-flight sandstorm-front fibre watch hexacopter: hexa, 30 in, 12S, 15.50 kg, confidence 95.9 %"></a>
<a href="catalog_data/designs/generated/g-057f477b-redundant-piloted-orchard-sprayer.json"><img src="docs/assets/designs/g-057f477b-redundant-piloted-orchard-sprayer.svg" width="32%" align="top" alt="Redundant piloted orchard sprayer: hexa, 30 in, 12S, 15.82 kg, confidence 95.1 %"></a>
<a href="catalog_data/designs/generated/g-5c2bc113-winter-mountain-hut-parcel-hexacopter.json"><img src="docs/assets/designs/g-5c2bc113-winter-mountain-hut-parcel-hexacopter.svg" width="32%" align="top" alt="Winter mountain-hut parcel hexacopter: hexa, 21.5 in, 12S, 16.33 kg, confidence 90.5 %"></a>
<a href="catalog_data/designs/generated/g-ae556688-single-flight-storm-cut-island-parcel.json"><img src="docs/assets/designs/g-ae556688-single-flight-storm-cut-island-parcel.svg" width="32%" align="top" alt="Single-flight storm-cut island parcel hexacopter: hexa, 24 in, 12S, 16.43 kg, confidence 94.7 %"></a>
<a href="catalog_data/designs/generated/g-91c0c4fc-fibre-flown-mast-de-icing-sprayer-hexacopter.json"><img src="docs/assets/designs/g-91c0c4fc-fibre-flown-mast-de-icing-sprayer-hexacopter.svg" width="32%" align="top" alt="Fibre-flown mast de-icing sprayer hexacopter: hexa, 30 in, 12S, 17.20 kg, confidence 95.1 %"></a>
<a href="catalog_data/designs/generated/g-f3146d83-tethered-winter-scanner-training-hexacopter.json"><img src="docs/assets/designs/g-f3146d83-tethered-winter-scanner-training-hexacopter.svg" width="32%" align="top" alt="Tethered winter scanner training hexacopter: hexa, 29 in, 12S, 19.53 kg, confidence 96.0 %"></a>
</p>

</details>

| Design | Purpose | Aircraft | Take-off | Confidence | Drawn from |
|---|---|---|---|---|---|
| [Windy-day rooftop peek drone](catalog_data/designs/generated/g-5b8ff050-windy-day-rooftop-peek-drone.json) | Makes a short hop of 0.035 km in strong wind and rain to look at a roof edge or gutter under a pilot's control, on a weather resistant airframe under a 300 mm span that carries no cargo. | quad, 4 x 4.5 in, 4S | 0.58 kg | **98.2 %** | Micro whoop and Wet-weather piloted inspection drone, scale 0.35 |
| [Rain-proof inspection lighting drone](catalog_data/designs/generated/g-c444a71c-rain-proof-inspection-lighting-drone.json) | An autopilot lamp drone that lights a wet structure for an inspection crew up to 0.15 km away for 6 minutes at a time, weather resistant and carrying a 0.025 kg lamp that draws 7.5 W, with a video downlink so the crew sees what it lights. | quad, 4 x 5.7 in, 3S | 0.61 kg | **96.2 %** | Light-show swarm drone and Wet-weather piloted inspection drone, scale 0.5 |
| [Short-hop indoor scanning drone](catalog_data/designs/generated/g-4d154a9f-short-hop-indoor-scanning-drone.json) | Scans a hot plant room at 40 degrees C in a 1.5 minute hop under a pilot's radio control, carrying a 0.1 kg laser scanner that draws 5 W. | quad, 4 x 4.5 in, 4S | 0.68 kg | **99.2 %** | Micro whoop and LiDAR survey hexacopter, scale 0.5 |
| [Piloted mist-night light painting drone](catalog_data/designs/generated/g-5e994b4b-piloted-mist-night-light-painting-drone.json) | Draws light trails for long-exposure photography on still, misty nights, flown by a pilot on radio video and carrying a small lamp fed from its pack. | quad, 4 x 6 in, 3S | 0.70 kg | **99.4 %** | Light-show swarm drone and Misty-valley long-range cruiser, scale 0.5 |
| [Packable hot-climate pocket cruiser](catalog_data/designs/generated/g-cbf8c18b-packable-hot-climate-pocket-cruiser.json) | A small radio FPV aircraft that packs into a day bag and flies a 1 km outing in 40 degree C heat on its own camera alone. | quad, 4 x 4.2 in, 6S | 0.78 kg | **97.5 %** | Sub-250 g pocket FPV and Hot-climate marker light drone, scale 2 |
| [Indoor fly-through film drone](catalog_data/designs/generated/g-57ad8bfe-indoor-fly-through-film-drone.json) | Films one-take fly-throughs inside buildings in still air under a pilot's radio control, carrying a 0.105 kg action camera within a 400 mm span to clear doorways. | quad, 4 x 4.75 in, 4S | 0.80 kg | **99.0 %** | 5-inch freestyle drone and Confined-space inspection drone, scale 0.7 |
| [Hot-climate marker light drone](catalog_data/designs/generated/g-8a368c51-hot-climate-marker-light-drone.json) | Flies itself to a point up to 0.42 km out and holds there as a marker light on a 40 degrees C day, carrying a 0.07 kg lamp that draws 21 W and sending video back to the crew. | quad, 4 x 7 in, 3S | 0.84 kg | **96.5 %** | Light-show swarm drone and Autonomous, no payload, 1 km, 15 min, scale 1.4 |
| [Automatic paddock-check cruiser](catalog_data/designs/generated/g-d00337fe-automatic-paddock-check-cruiser.json) | A 7-inch cruiser that flies a programmed circuit on autopilot to look over paddocks and gates up to 1.75 km from the farmyard, sending live video for 8.75 minutes in the air and carrying no cargo and no mission equipment. | quad, 4 x 7 in, 4S | 0.88 kg | **94.2 %** | Long-range cruiser and Crop-scouting drone, scale 0.35 |
| [Damp-room indoor inspection hexacopter](catalog_data/designs/generated/g-f08bdfd3-damp-room-indoor-inspection-hexacopter.json) | A small radio FPV hexacopter that passes a doorway and looks over pipework in wet plant rooms and wash bays with its own camera, carrying nothing else. | hexa, 6 x 6 in, 3S | 0.89 kg | **99.0 %** | Micro whoop and Wet-weather piloted inspection drone, scale 2 |
| [Packable windy-day freestyle drone](catalog_data/designs/generated/g-7f7d71de-packable-windy-day-freestyle-drone.json) | Lets a travelling pilot fly freestyle on exposed ridges and coasts in strong wind under radio control, carrying a 0.15 kg action camera within a 300 mm span that fits a day pack. | quad, 4 x 4.5 in, 6S | 1.01 kg | **95.6 %** | 5-inch freestyle drone and Sub-250 g pocket FPV, scale 1 |
| [Packable sea-spray freestyle drone](catalog_data/designs/generated/g-ed84fd3c-packable-sea-spray-freestyle-drone.json) | Flies freestyle lines over breaking surf in strong wind and spray under a pilot's control, carrying a 0.15 kg action camera that draws 7.5 W from the pack, and packs under a 300 mm span. | quad, 4 x 4.5 in, 6S | 1.01 kg | **95.6 %** | Packable windy-day freestyle drone and Piloted perimeter alarm responder, scale 1 |
| [Single-flight hot duct inspection drone](catalog_data/designs/generated/g-ac4fccac-single-flight-hot-duct-inspection-drone.json) | Flies once into a hot process duct to inspect it by radio video and is left inside, carrying a small inspection camera and lamp fed from its pack. | quad, 4 x 4.5 in, 6S | 1.02 kg | **99.2 %** | Confined-space inspection drone and Hot-climate scanner crew training hexacopter, scale 0.7 |
| [Hot-glasshouse indoor hexacopter](catalog_data/designs/generated/g-5bc9a02d-hot-glasshouse-indoor-hexacopter.json) | Flies along crop rows inside a humid glasshouse at 40 degrees C under a pilot's control, a small weather resistant hexacopter under a 600 mm span that carries no cargo. | hexa, 6 x 5 in, 4S | 1.08 kg | **99.5 %** | Micro whoop and Damp-room indoor inspection hexacopter, scale 4 |
| [Rain-proof collapse entry scout hexacopter](catalog_data/designs/generated/g-745cad07-rain-proof-collapse-entry-scout-hexacopter.json) | Takes a short look inside a collapsed or flooded structure at an incident scene before a crew enters, surviving a motor failure and carrying a small lamp and thermal camera. | hexa, 6 x 4.2 in, 6S | 1.11 kg | **99.6 %** | Confined-space inspection drone and Incident-scene mapping hexacopter, scale 0.35 |
| [Single-flight 7-inch dune-crest fibre spotter](catalog_data/designs/generated/g-6c78d63e-single-flight-7-inch-dune-crest-fibre.json) | A 7-inch fibre-flown drone with a GPS that a vehicle crew sends 0.98 km over a dune crest in strong hot wind to look beyond for 7.35 minutes in the air on its single flight, carrying no cargo and no mission equipment. | quad, 4 x 7 in, 4S | 1.19 kg | **95.8 %** | Single-flight desert-wind fibre spotter and 7-inch long range, 10 km, scale 0.7 |
| [Windy-ridge 7-inch fibre autonomy testbed](catalog_data/designs/generated/g-1bd9a196-windy-ridge-7-inch-fibre-autonomy-testbed.json) | Tests gust-rejection autonomy on short hops over a windy ridge under an AI ground station on a fibre link, on 7 inch propellers with a GPS, carrying no cargo or mission equipment. | quad, 4 x 7 in, 4S | 1.19 kg | **96.5 %** | Indoor fibre autonomy testbed and Single-flight 7-inch dune-crest fibre spotter, scale 0.25 |
| [Storm-weather flight control testbed](catalog_data/designs/generated/g-27360d39-storm-weather-flight-control-testbed.json) | A weather-resistant development aircraft for trying flight-control code in strong wind, carrying a 0.25 kg companion computer drawing 12.5 W on 10 min flights within 0.5 km. | quad, 4 x 5 in, 6S | 1.23 kg | **95.5 %** | Developer and research drone and Drone-in-a-box security patrol, scale 0.5 |
| [Redundant windy cooling-tower inspection hexacopter](catalog_data/designs/generated/g-e09b8f41-redundant-windy-cooling-tower-inspection.json) | Inspects the inside of a wind-swept cooling tower within a 400 mm span under a pilot's radio control, flies on after one motor fails and carries a 0.175 kg inspection camera and lamp that draw 14 W. | hexa, 6 x 4.5 in, 6S | 1.25 kg | **97.7 %** | Confined-space inspection drone and Packable windy-day freestyle drone, scale 0.7 |
| [Gale-day coastal erosion mapping drone](catalog_data/designs/generated/g-0e7f10a8-gale-day-coastal-erosion-mapping-drone.json) | Maps a short stretch of eroding coast on autopilot in strong wind and spray, carrying a light mapping camera and no video downlink. | quad, 4 x 7 in, 6S | 1.25 kg | **95.9 %** | Mapping drone and Single-flight fibre squall probe, scale 0.35 |
| [Backpack search hexacopter](catalog_data/designs/generated/g-a6bb73bd-backpack-search-hexacopter.json) | A hexacopter small enough to carry to a search area on foot, flown by radio FPV with GPS for 30 min sweeps out to 3 km on its own camera alone. | hexa, 6 x 6 in, 4S | 1.38 kg | **97.4 %** | Sub-250 g pocket FPV and Portable surveillance and public-safety drone, scale 6 |
| [Compact single-flight radio gust probe](catalog_data/designs/generated/g-272d42b9-compact-single-flight-radio-gust-probe.json) | Flies once by radio video into a gust front to take readings and is not recovered, a compact aircraft a field team can carry, holding a small instrument package fed from its pack. | quad, 4 x 6 in, 6S | 1.44 kg | **97.0 %** | Single-flight fibre squall probe and Micro whoop, scale 0.7 |
| [Long-course racing drone](catalog_data/designs/generated/g-839eca49-long-course-racing-drone.json) | Races a long outdoor course out to 1.12 km under radio control at thrust-to-weight 8, carrying a GPS so a downed aircraft can be found. | quad, 4 x 10 in, 8S | 1.48 kg | **97.4 %** | 5-inch racing drone and Long-range cruiser, scale 1.4 |
| [Expendable short-range fibre scout](catalog_data/designs/generated/g-689b9cc0-expendable-short-range-fibre-scout.json) | Gives a pilot a single look at a point up to 3.5 km away over fibre on 7 inch propellers, flying once and not coming back. | quad, 4 x 7 in, 4S | 1.54 kg | **96.5 %** | Fibre-optic FPV reconnaissance drone and Long-range cruiser, scale 0.35 |
| [Frozen-roof fibre peek drone](catalog_data/designs/generated/g-2e74a58a-frozen-roof-fibre-peek-drone.json) | Hops up on a pilot's fibre to look over an iced roof edge on a windy winter day where a radio link is not trusted, with only its own camera aboard. | quad, 4 x 8 in, 6S | 1.54 kg | **96.5 %** | Windy-day rooftop peek drone and Fibre, human pilot, 3 kg, 10 km, scale 0.35 |
| [Winter all-weather fibre crew trainer](catalog_data/designs/generated/g-4c8214d3-winter-all-weather-fibre-crew-trainer.json) | Trains ground station crews to run a fibre-linked scout on a short out-and-back circuit in strong wind at -15 degrees C, carrying no cargo or mission equipment. | quad, 4 x 8 in, 6S | 1.54 kg | **96.5 %** | 3-inch trainer and All-weather fibre route scout, scale 0.7 |
| [Indoor fibre autonomy testbed](catalog_data/designs/generated/g-2cfab71a-indoor-fibre-autonomy-testbed.json) | Tests self-flying software in a sheltered hall with the computer on the ground and a fibre link to the aircraft, flying 0.7 km out and back with no cargo. | quad, 4 x 8 in, 6S | 1.63 kg | **96.1 %** | Autonomous, no payload, 1 km, 15 min and Fibre, AI ground station, 3 kg, 10 km, scale 0.7 |
| [Single-flight desert-wind fibre spotter](catalog_data/designs/generated/g-a8d55ace-single-flight-desert-wind-fibre-spotter.json) | Flies once on a pilot's fibre into hot, strongly windy desert air to find a hazard and fix its position, carrying only its camera and a GPS, and is not recovered. | quad, 4 x 9 in, 6S | 1.75 kg | **96.9 %** | Hot-desert single-flight fibre observer and Windy-day rooftop peek drone, scale 0.35 |
| [Piloted perimeter alarm responder](catalog_data/designs/generated/g-d86f1bf6-piloted-perimeter-alarm-responder.json) | A weather-resistant aircraft a guard flies by radio FPV to an alarm point up to 3 km along the perimeter, carrying a 0.4 kg spotlight camera drawing 7.5 W on 15 min sorties. | quad, 4 x 9 in, 6S | 1.86 kg | **99.0 %** | Drone-in-a-box security patrol and Estate-wide piloted crop scout, scale 0.5 |
| [Packable single-flight flood-channel fibre scout hexacopter](catalog_data/designs/generated/g-2bc6d4c0-packable-single-flight-flood-channel-fibre.json) | Scouts a flood channel 5 km out in the rain under a pilot's hands on a fibre link, packs within a 600 mm span on six rotors, flies once and is not recovered, carrying no cargo or mission equipment. | hexa, 6 x 5.7 in, 4S | 2.08 kg | **96.3 %** | Packable all-weather fibre scout hexacopter and Expendable hot-gallery fibre mapping hexacopter, scale 0.5 |
| [Fibre-flown desert-wind light painting drone](catalog_data/designs/generated/g-5253b1f1-fibre-flown-desert-wind-light-painting-drone.json) | Paints light trails over desert dunes for long-exposure photographs on a hot night in strong wind, flown by a pilot on a fibre link and carrying a 0.035 kg lamp that draws 10.5 W. | quad, 4 x 10 in, 6S | 2.18 kg | **95.7 %** | Piloted mist-night light painting drone and Single-flight desert-wind fibre spotter, scale 1.4 |
| [Fibre-flown wet culvert inspection hexacopter](catalog_data/designs/generated/g-d192b79a-fibre-flown-wet-culvert-inspection.json) | Inspects the inside of wet culverts and penstocks where radio does not carry, flown by a pilot over fibre and carrying an inspection camera with its lamp. | hexa, 6 x 6 in, 4S | 2.23 kg | **95.3 %** | Damp-room indoor inspection hexacopter and Fibre-flown mountain scene light, scale 1.4 |
| [Fibre-flown mountain scene light](catalog_data/designs/generated/g-85592809-fibre-flown-mountain-scene-light.json) | Lights a mountain rescue scene at 2500 m for 24 minutes under a pilot flying over fibre, carrying a 0.1 kg lamp that draws 30 W. | quad, 4 x 11 in, 6S | 2.40 kg | **95.7 %** | Light-show swarm drone and Fibre, human pilot, 3 kg, 10 km, scale 2 |
| [Wet-gallery fibre autonomy testbed](catalog_data/designs/generated/g-09ea557d-wet-gallery-fibre-autonomy-testbed.json) | A ground-station-flown fibre aircraft for developing autonomous flights through wet treatment galleries, staying up 29.4 min and reaching 0.98 km on a 1.96 km spool with no extra equipment. | quad, 4 x 18 in, 4S | 2.48 kg | **91.8 %** | Indoor fibre autonomy testbed and Wet-weather piloted inspection drone, scale 1.4 |
| [Single-flight ice-breakup fibre film drone](catalog_data/designs/generated/g-fe641fbf-single-flight-ice-breakup-fibre-film-drone.json) | Films a river ice breakup at close quarters in strong winter wind on a pilot's fibre, carrying a small film camera that runs on its own battery, and stays where it comes down. | quad, 4 x 11.5 in, 6S | 2.55 kg | **96.4 %** | Single-flight frozen river fibre observer and Indoor fly-through film drone, scale 0.5 |
| [Piloted tethered mountain aid-post overview drone](catalog_data/designs/generated/g-3e7997cf-piloted-tethered-mountain-aid-post-overview.json) | Holds an overview of a mountain aid post at 2500 m above sea level from a 25 m tether in strong wind and rain, carrying 0.75 kg of overview camera and tether airborne unit that draws 10 W. | quad, 4 x 9 in, 8S | 2.56 kg | **98.9 %** | Piloted tethered crash-scene overview drone and Single-flight fibre aid carrier, scale 1 |
| [Piloted tethered crash-scene overview drone](catalog_data/designs/generated/g-5b18d9db-piloted-tethered-crash-scene-overview-drone.json) | A hand-flown drone with a GPS that holds a camera over a road crash scene on a 25 m power tether for 120 minutes in strong wind, carrying a 0.75 kg camera and tether power unit that draws 10 W. | quad, 4 x 12 in, 6S | 2.61 kg | **96.7 %** | Tethered overwatch drone and 5-inch freestyle drone, scale 0.25 |
| [Sheltered-stadium tethered show light drone](catalog_data/designs/generated/g-68c7d46f-sheltered-stadium-tethered-show-light-drone.json) | Hangs a show light over a sheltered stadium for 48 min on ground power sent up a 50 m tether, carrying 0.2 kg of lamp and tether airborne unit that draws 60 W. | quad, 4 x 18 in, 4S | 2.65 kg | **99.0 %** | Light-show swarm drone and Tethered overwatch drone, scale 4 |
| [Single-flight fibre observation drone](catalog_data/designs/generated/g-0b7ba2ad-single-flight-fibre-observation-drone.json) | Flies out 2 km over fibre under a pilot's hand and watches a point for up to 30 minutes on its only flight, carrying no cargo and not coming back. | quad, 4 x 18 in, 6S | 2.77 kg | **96.8 %** | Autonomous, no payload, 1 km, 15 min and Fibre, human pilot, 3 kg, 10 km, scale 2 |
| [Packable all-weather fibre scout hexacopter](catalog_data/designs/generated/g-60fb361d-packable-all-weather-fibre-scout-hexacopter.json) | Scouts a route ahead of a team in any weather on a pilot's fibre link, a hexacopter small enough to carry in a pack with only its own camera aboard. | hexa, 6 x 6.5 in, 6S | 2.89 kg | **95.7 %** | All-weather fibre route scout and Sub-250 g pocket FPV, scale 1 |
| [Hot-weather camera chase drone](catalog_data/designs/generated/g-6e804055-hot-weather-camera-chase-drone.json) | Follows race vehicles for film on a 40 degrees C day out to 2 km under radio control at thrust-to-weight 5, carrying a 0.6 kg cinema camera. | quad, 4 x 14 in, 12S | 3.05 kg | **95.6 %** | 5-inch freestyle drone and 5-inch racing drone, scale 4 |
| [Single-flight frozen river fibre observer](catalog_data/designs/generated/g-065f3694-single-flight-frozen-river-fibre-observer.json) | Watches an ice jam on a frozen river 4 km out for 30 min at -15 degrees C on a fibre link under a pilot's control, flies once and is not recovered, and carries no cargo. | quad, 4 x 18 in, 6S | 3.18 kg | **93.5 %** | Hot-desert single-flight fibre observer and Single-flight fibre observation drone, scale 0.5 |
| [All-weather fibre route scout](catalog_data/designs/generated/g-ce00f58a-all-weather-fibre-route-scout.json) | Scouts a route out to 10 km in rain and strong wind, flown by a ground-station AI over fibre and carrying no cargo. | quad, 4 x 9 in, 8S | 3.25 kg | **96.4 %** | Fibre-optic FPV reconnaissance drone and Fibre, AI ground station, 3 kg, 10 km, scale 1 |
| [Hot-warehouse fibre cargo autonomy testbed](catalog_data/designs/generated/g-6c6d82d6-hot-warehouse-fibre-cargo-autonomy-testbed.json) | Develops ground-computed cargo shuttle flights inside a hot warehouse over a fibre link, carrying a small test load out and back. | quad, 4 x 17 in, 6S | 3.31 kg | **98.0 %** | Indoor fibre autonomy testbed and Fibre, human pilot, 3 kg, 10 km, scale 0.25 |
| [Winter motor-failure drill trainer hexacopter](catalog_data/designs/generated/g-c2e6f76a-winter-motor-failure-drill-trainer.json) | Teaches pilots to fly on after one motor is cut, by radio on a calm winter day at -15 degrees C, on six rotors and carrying no cargo or mission equipment. | hexa, 6 x 12 in, 6S | 3.36 kg | **99.4 %** | 3-inch trainer and Incident-scene mapping hexacopter, scale 1 |
| [Misty-valley long-range cruiser](catalog_data/designs/generated/g-671e82ef-misty-valley-long-range-cruiser.json) | Cruises 28 km up a sheltered valley and back in still, damp air under a pilot's control, weather resistant and carrying no cargo or mission equipment. | quad, 4 x 9 in, 8S | 3.53 kg | **92.2 %** | 7-inch long range, 10 km and Wet-weather piloted inspection drone, scale 2.8 |
| [Hot-wind subject tracking research drone](catalog_data/designs/generated/g-32e2d04d-hot-wind-subject-tracking-research-drone.json) | Develops automatic subject-following camera flight under autopilot in hot, strongly windy conditions, carrying a chase camera and the tracking computer that steers it. | quad, 4 x 22 in, 12S | 3.55 kg | **94.5 %** | Hot-weather camera chase drone and Developer and research drone, scale 1 |
| [Sheltered-yard automatic stockpile scanning hexacopter](catalog_data/designs/generated/g-397b0367-sheltered-yard-automatic-stockpile-scanning.json) | Flies a short automatic scan over stockpiles in a sheltered yard with nobody at the controls, a hexacopter carrying a compact laser scanner fed from its pack. | hexa, 6 x 18 in, 4S | 3.80 kg | **95.8 %** | Autonomous, no payload, 1 km, 15 min and LiDAR survey hexacopter, scale 0.25 |
| [Open-air fibre autonomy sensor testbed](catalog_data/designs/generated/g-f5b64181-open-air-fibre-autonomy-sensor-testbed.json) | Tests ground-station autonomy outdoors in wind and rain over a fibre link out to 0.98 km and back, carrying a 0.5 kg development sensor head that draws 25 W. | quad, 4 x 17 in, 6S | 3.80 kg | **93.1 %** | Wet-gallery fibre autonomy testbed and Developer and research drone, scale 1 |
| [Sheltered-dock tethered watch drone](catalog_data/designs/generated/g-e67b086f-sheltered-dock-tethered-watch-drone.json) | Hovers on a 35 m tether over a sheltered dock basin for 168 min watches with a 1.05 kg camera and tether air unit drawing 14 W, sealed against spray. | quad, 4 x 20 in, 6S | 3.92 kg | **99.5 %** | Tethered overwatch drone and All-weather fibre route scout, scale 0.35 |
| [Single-flight fibre squall probe](catalog_data/designs/generated/g-4b932cae-single-flight-fibre-squall-probe.json) | Flies once into a squall 1 km out on a fibre link under a pilot's control and is not recovered, carrying a 0.5 kg weather and flight-data recorder that draws 25 W. | quad, 4 x 14 in, 8S | 4.02 kg | **95.0 %** | Storm-weather flight control testbed and Fibre-optic FPV reconnaissance drone, scale 2 |
| [Still-lake reflection show hexacopter](catalog_data/designs/generated/g-cd7cc21a-still-lake-reflection-show-hexacopter.json) | A six-rotor light-show aircraft that flies programmed formations over a calm lake so its lights mirror in the water, carrying a 0.07 kg lamp that draws 21 W for 16.8 minutes in the air up to 0.42 km from the shore. | hexa, 6 x 18 in, 4S | 4.08 kg | **95.2 %** | Light-show swarm drone and Redundant long-range lake cruiser, scale 1.4 |
| [Rain-proof fibre spot lamp hexacopter](catalog_data/designs/generated/g-6da1e774-rain-proof-fibre-spot-lamp-hexacopter.json) | A pilot-flown fibre hexacopter that holds a 0.025 kg spot lamp drawing 7.5 W over a roadside casualty for 6 min in rain, within 0.15 km of the rescue vehicle. | hexa, 6 x 17 in, 6S | 4.16 kg | **99.0 %** | Fibre-flown mountain scene light and LiDAR survey hexacopter, scale 0.25 |
| [AI-flown winter snow-shed scout hexacopter](catalog_data/designs/generated/g-8e9bd53a-ai-flown-winter-snow-shed-scout-hexacopter.json) | A hexacopter flown by a ground computer over fibre that scouts 2.5 km through sheltered railway snow sheds on a cold day for ice build-up and flies back, carrying no cargo and no mission equipment. | hexa, 6 x 18 in, 4S | 4.20 kg | **96.9 %** | Winter fibre reconnaissance hexacopter and Open-air fibre autonomy sensor testbed, scale 0.25 |
| [Autopilot survey marker lamp hexacopter](catalog_data/designs/generated/g-deaf2a8b-autopilot-survey-marker-lamp-hexacopter.json) | Holds a 0.009 kg signal lamp that draws 2.6 W over a survey control point 0.05 km from the crew on a short programmed flight, on a hexacopter airframe. | hexa, 6 x 14 in, 6S | 4.45 kg | **92.8 %** | Rain-proof fibre spot lamp hexacopter and LiDAR survey hexacopter, scale 0.35 |
| [Redundant mine gallery mapping hexacopter](catalog_data/designs/generated/g-69ce0e5e-redundant-mine-gallery-mapping-hexacopter.json) | Maps mine galleries in still air under ground-station control over fibre, carrying a 0.125 kg mapping camera drawing 2.5 W to 1.25 km and back on a 2.5 km spool, and staying up after a motor failure. | hexa, 6 x 17 in, 6S | 4.50 kg | **99.9 %** | Redundant fibre mapping hexacopter and Micro whoop, scale 0.25 |
| [Rain-ready fibre mapping autonomy testbed](catalog_data/designs/generated/g-068afe9d-rain-ready-fibre-mapping-autonomy-testbed.json) | Develops ground-computed mapping flights over a fibre link in wet weather, carrying a mapping camera and a GPS to place its lines. | quad, 4 x 22 in, 8S | 4.53 kg | **93.7 %** | Indoor fibre autonomy testbed and Mapping drone, scale 1 |
| [Fibre pilot training hexacopter](catalog_data/designs/generated/g-810ac1dd-fibre-pilot-training-hexacopter.json) | Teaches new pilots to fly on a fibre link in calm air, out to 1 km and back on a 2 km spool, on a reusable hexacopter that carries no cargo. | hexa, 6 x 20 in, 6S | 4.55 kg | **96.8 %** | 3-inch trainer and Expendable short-range fibre scout, scale 1 |
| [Expendable drained-aqueduct fibre survey drone](catalog_data/designs/generated/g-6dd6f110-expendable-drained-aqueduct-fibre-survey.json) | A single-flight drone flown by a ground computer over fibre 5 km into a drained aqueduct tunnel, where it lingers over the lining for 30 minutes in the air and is not recovered, carrying a 0.5 kg scanner that draws 4 W. | quad, 4 x 22 in, 8S | 4.66 kg | **97.4 %** | Fibre-guided tunnel survey drone and Single-flight fibre observation drone, scale 0.5 |
| [Redundant piloted lake-shore mapping hexacopter](catalog_data/designs/generated/g-51087c1a-redundant-piloted-lake-shore-mapping.json) | Maps a lake shore over calm water under a pilot's radio control, flies on after one motor fails and carries a 0.42 kg mapping camera that draws 7 W. | hexa, 6 x 17 in, 6S | 5.01 kg | **99.2 %** | Mapping drone and Redundant long-range lake cruiser, scale 0.7 |
| [Expendable hot-gallery fibre mapping hexacopter](catalog_data/designs/generated/g-8f9b5943-expendable-hot-gallery-fibre-mapping.json) | A single-flight hexacopter flown by a ground computer over fibre 0.625 km into a hot, unstable mine gallery to map it and stay there, carrying a 0.0625 kg mapping sensor that draws 1.25 W and flying on if one motor fails. | hexa, 6 x 15 in, 6S | 5.38 kg | **99.9 %** | Redundant mine gallery mapping hexacopter and Single-flight desert scanner rehearsal hexacopter, scale 0.5 |
| [Single-flight desert scanner rehearsal hexacopter](catalog_data/designs/generated/g-c6580955-single-flight-desert-scanner-rehearsal.json) | Lets a scanner crew rehearse an out-only emplacement flight in desert heat and strong wind, flying once with a light practice scanner and staying where it lands. | hexa, 6 x 15 in, 8S | 5.52 kg | **98.9 %** | Hot-climate scanner crew training hexacopter and Windy-bridge short-hop scanning hexacopter, scale 0.25 |
| [Single-flight automatic dune scan rehearsal hexacopter](catalog_data/designs/generated/g-a269037c-single-flight-automatic-dune-scan-rehearsal.json) | Rehearses an automatic scan line over a desert dune face once in strong wind before the real survey, carrying a 0.4375 kg rehearsal scanner that draws 7 W, and is not recovered. | hexa, 6 x 15 in, 8S | 5.58 kg | **95.9 %** | Single-flight desert scanner rehearsal hexacopter and Mapping drone, scale 1.4 |
| [Single-flight sheltered-dock fibre autonomy trial drone](catalog_data/designs/generated/g-397085bf-single-flight-sheltered-dock-fibre-autonomy.json) | Proves watch-keeping autonomy on one long flight around a sheltered dock under an AI ground station on a fibre link, staying up 63 min over 4.2 km, and is not recovered, carrying no cargo or mission equipment. | quad, 4 x 28 in, 12S | 5.60 kg | **94.9 %** | Indoor fibre autonomy testbed and Sheltered-dock tethered watch drone, scale 6 |
| [Fibre-guided tunnel survey drone](catalog_data/designs/generated/g-b8a9fb4d-fibre-guided-tunnel-survey-drone.json) | Surveys a 10 km tunnel from end to end in still air, flown by a ground-station AI over fibre and carrying a 1 kg imaging sensor that draws 8 W. | quad, 4 x 21 in, 12S | 5.66 kg | **94.2 %** | AI-flown fibre-optic drone and Crop-scouting drone, scale 1 |
| [Weather-resistant mast-icing fibre scout hexacopter](catalog_data/designs/generated/g-ca71e7df-weather-resistant-mast-icing-fibre-scout.json) | Checks iced masts 2.5 km out and back before a de-icing flight on a winter day at -15 degrees C, flown by a pilot on a fibre link, weather resistant and able to fly on after one motor fails, carrying no cargo or mission equipment. | hexa, 6 x 13 in, 7S | 5.70 kg | **94.7 %** | Winter fibre reconnaissance hexacopter and Fibre-flown mast de-icing sprayer hexacopter, scale 0.25 |
| [Gale-coast fibre rescue lamp hexacopter](catalog_data/designs/generated/g-5e293201-gale-coast-fibre-rescue-lamp-hexacopter.json) | Lights a cliff rescue on a gale-swept coast in the rain, flown by a pilot on a fibre link with a GPS to hold its place, carrying a 0.07 kg spot lamp that draws 21 W. | hexa, 6 x 14 in, 8S | 5.84 kg | **93.8 %** | Rain-proof fibre spot lamp hexacopter and Gale-day coastal erosion mapping drone, scale 2.8 |
| [Redundant long-range lake cruiser](catalog_data/designs/generated/g-ba06a5e4-redundant-long-range-lake-cruiser.json) | Cruises 14 km out over a sheltered lake and back in calm air under a pilot's control, on a hexacopter airframe that survives a motor failure and carries no cargo. | hexa, 6 x 17 in, 6S | 5.85 kg | **96.5 %** | 7-inch long range, 10 km and Redundant fibre mapping hexacopter, scale 1.4 |
| [Windy-field harvest chase camera hexacopter](catalog_data/designs/generated/g-01dbc5a1-windy-field-harvest-chase-camera-hexacopter.json) | Follows farm machinery at work across open fields in strong wind to film it, a hexacopter flown on a pilot's fibre and carrying a small self-powered camera. | hexa, 6 x 13.5 in, 8S | 5.86 kg | **94.8 %** | Fibre-flown chase camera hexacopter and Estate-wide piloted crop scout, scale 0.25 |
| [Single-flight film-set fibre lamp hexacopter](catalog_data/designs/generated/g-d3309c82-single-flight-film-set-fibre-lamp-hexacopter.json) | A fibre-flown hexacopter that carries a 0.05 kg effect lamp drawing 15 W out 0.3 km over a rain-soaked film set for one 12-minute take and is not recovered, flying on if one motor fails above the crew. | hexa, 6 x 16 in, 6S | 6.01 kg | **95.9 %** | Rain-proof fibre spot lamp hexacopter and Heavy cinema hexacopter, scale 2 |
| [Redundant public-safety crew trainer](catalog_data/designs/generated/g-4c95d5a8-redundant-public-safety-crew-trainer.json) | Trains public-safety crews to fly by radio video on an aircraft that survives a motor failure, carrying the observation camera they will use in service. | hexa, 6 x 14 in, 8S | 6.15 kg | **99.4 %** | 5-inch trainer, cheapest and Portable surveillance and public-safety drone, scale 2 |
| [Redundant fibre mapping hexacopter](catalog_data/designs/generated/g-3302a674-redundant-fibre-mapping-hexacopter.json) | Maps a 5 km corridor where radio cannot be used, flown by a ground-station AI over fibre on six rotors that keep it flying after a motor failure, carrying a 0.5 kg mapping camera that draws 10 W. | hexa, 6 x 17 in, 6S | 6.17 kg | **91.0 %** | AI-flown fibre-optic drone and Mapping drone, scale 0.5 |
| [Single-flight fibre aid carrier](catalog_data/designs/generated/g-c25da9ba-single-flight-fibre-aid-carrier.json) | A single-flight fibre-flown aircraft that takes a 0.5 kg medical kit 2.8 km to a stranded party in rain, watches over them for the rest of its 42 min in the air, and is not recovered. | quad, 4 x 28 in, 12S | 6.28 kg | **90.3 %** | Single-flight fibre observation drone and Fibre, human pilot, 3 kg, 10 km, scale 1.4 |
| [Estate-wide piloted crop scout](catalog_data/designs/generated/g-cb2fd246-estate-wide-piloted-crop-scout.json) | Lets an agronomist fly live over a large estate out to 8 km in calm morning air for 60 minutes under radio control, carrying a 0.8 kg multispectral camera that draws 16 W. | quad, 4 x 28 in, 12S | 6.46 kg | **93.2 %** | Crop-scouting drone and 3-inch trainer, scale 2 |
| [Hot-desert single-flight fibre observer](catalog_data/designs/generated/g-dc79fa55-hot-desert-single-flight-fibre-observer.json) | A single-flight fibre-flown observer that goes 8 km out in 40 degree C heat, watches for the rest of its 60 min in the air, and is not recovered. | quad, 4 x 28 in, 12S | 6.59 kg | **94.5 %** | Single-flight fibre observation drone and Hot-climate marker light drone, scale 2 |
| [Hot-climate scanner crew training hexacopter](catalog_data/designs/generated/g-24b44fdf-hot-climate-scanner-crew-training-hexacopter.json) | Trains survey crews to hand-fly a 1.25 kg laser scanner that draws 20 W, on a piloted hexacopter in calm air at 40 degrees C. | hexa, 6 x 14 in, 8S | 6.75 kg | **99.2 %** | LiDAR survey hexacopter and 3-inch trainer, scale 0.5 |
| [Windy-bridge short-hop scanning hexacopter](catalog_data/designs/generated/g-57deb86b-windy-bridge-short-hop-scanning-hexacopter.json) | Scans the bearings and underside of an exposed bridge a short hop of 0.5 km from the abutment in strong wind and rain on a programmed flight, carrying a 0.9 kg laser scanner that draws 14 W. | hexa, 6 x 16 in, 8S | 6.90 kg | **94.5 %** | Short-hop indoor scanning drone and Storm-weather flight control testbed, scale 1 |
| [Single-flight thin-ice rescue drill hexacopter](catalog_data/designs/generated/g-d66549c6-single-flight-thin-ice-rescue-drill.json) | A piloted hexacopter for a winter rescue drill that flies 0.7 km out over thin ice, stays 14 minutes in the air and is left where it lands, carrying a 1.12 kg thermal camera and loudspeaker that draw 21 W and flying on if one motor fails. | hexa, 6 x 15 in, 8S | 6.98 kg | **99.9 %** | Redundant public-safety crew trainer and Tethered winter scanner training hexacopter, scale 1.4 |
| [Fast-response incident pursuit drone](catalog_data/designs/generated/g-d5f92215-fast-response-incident-pursuit-drone.json) | Races to an incident ahead of ground crews and keeps a moving subject in view, flown by radio video with an observation camera and a GPS aboard. | quad, 4 x 29 in, 12S | 6.99 kg | **95.6 %** | Long-course racing drone and Portable surveillance and public-safety drone, scale 6 |
| [Expendable hot-tunnel long fibre scout](catalog_data/designs/generated/g-6a8030ab-expendable-hot-tunnel-long-fibre-scout.json) | Scouts a hot service tunnel 21 km end to end under an AI ground station on a fibre link, flies once and is not recovered, carrying no cargo or mission equipment. | quad, 4 x 27 in, 12S | 7.11 kg | **93.1 %** | Expendable short-range fibre scout and Fibre-guided tunnel survey drone, scale 6 |
| [Redundant high-reservoir automatic patrol hexacopter](catalog_data/designs/generated/g-1a822ca6-redundant-high-reservoir-automatic-patrol.json) | A weather-resistant six-rotor autopilot aircraft that patrols a mountain reservoir 2500 m above sea level from its box, reaching 9.8 km out and returning, flying on if one motor fails over the water and carrying no cargo and no mission equipment. | hexa, 6 x 18 in, 8S | 7.37 kg | **92.8 %** | Redundant long-range lake cruiser and Drone-in-a-box security patrol, scale 0.7 |
| [Redundant piloted fibre reconnaissance hexacopter](catalog_data/designs/generated/g-e94c5d3c-redundant-piloted-fibre-reconnaissance.json) | Scouts a route 10 km out under a pilot's hands on a fibre link, with six rotors so that it flies on after one motor fails, carrying no cargo or mission equipment. | hexa, 6 x 14 in, 8S | 7.54 kg | **91.1 %** | Fibre-optic FPV reconnaissance drone and Redundant fibre mapping hexacopter, scale 1 |
| [Fibre-flown chase camera hexacopter](catalog_data/designs/generated/g-9e85398c-fibre-flown-chase-camera-hexacopter.json) | Follows vehicles and riders through radio-dead ground on a fibre link with a 0.15 kg action camera, and finishes the shot after a motor failure. | hexa, 6 x 15.5 in, 12S | 8.26 kg | **91.8 %** | Hot-weather camera chase drone and Expendable short-range fibre scout, scale 0.25 |
| [Weather-resistant drainage adit mapping hexacopter](catalog_data/designs/generated/g-8b6b1cc5-weather-resistant-drainage-adit-mapping.json) | Maps a wet drainage adit 7.5 km in and back under an AI ground station on a fibre link, fits a 1000 mm span, flies on after one motor fails and carries a 0.75 kg mapping camera that draws 15 W. | hexa, 6 x 10 in, 7S | 8.36 kg | **92.7 %** | Redundant mine gallery mapping hexacopter and Confined-space inspection drone, scale 6 |
| [Redundant radio-piloted corridor mapping hexacopter](catalog_data/designs/generated/g-320cc9f6-redundant-radio-piloted-corridor-mapping.json) | Maps a pipeline corridor out to 7 km and back under a pilot's radio control, flies on after one motor fails and carries a 0.35 kg mapping camera that draws 7 W. | hexa, 6 x 17 in, 12S | 8.96 kg | **92.5 %** | Redundant fibre mapping hexacopter and Sub-250 g pocket FPV, scale 0.7 |
| [Desert-camp piloted tethered lookout](catalog_data/designs/generated/g-61790ed7-desert-camp-piloted-tethered-lookout.json) | Holds a pilot-steered watch camera over a desert camp through a working day on ground power in heat and strong wind, carrying the camera, the tether's air unit and a GPS. | quad, 4 x 30 in, 12S | 9.49 kg | **99.6 %** | Tethered overwatch drone and Packable hot-climate pocket cruiser, scale 1 |
| [Expendable storm beacon drone](catalog_data/designs/generated/g-b50c86e6-expendable-storm-beacon-drone.json) | A single-flight beacon that flies 1.8 km out in strong wind and rain, shows a 0.3 kg signal light drawing 90 W for 72 min, and is not recovered. | quad, 4 x 28 in, 12S | 9.63 kg | **91.9 %** | Light-show swarm drone and All-weather fibre route scout, scale 6 |
| [Winter fibre reconnaissance hexacopter](catalog_data/designs/generated/g-5a62ea31-winter-fibre-reconnaissance-hexacopter.json) | Scouts 10 km out over frozen ground at -15 degrees C on a fibre link under a pilot's control, on a hexacopter airframe that carries no cargo. | hexa, 6 x 18 in, 12S | 9.63 kg | **94.0 %** | Fibre-optic FPV reconnaissance drone and Heavy-lift cargo hexacopter, scale 1 |
| [Incident-scene mapping hexacopter](catalog_data/designs/generated/g-247ad425-incident-scene-mapping-hexacopter.json) | Maps an incident scene above responders with a 0.6 kg mapping camera drawing 10 W while sending live video to the command post, and keeps flying after a motor failure. | hexa, 6 x 27 in, 12S | 10.15 kg | **90.0 %** | Mapping drone and Portable surveillance and public-safety drone, scale 1 |
| [Long-reach fibre inspection drone](catalog_data/designs/generated/g-cf7ee9e1-long-reach-fibre-inspection-drone.json) | Lets a pilot inspect a pipeline or valley route out to 20 km over fibre, carrying a 0.25 kg lit inspection camera that draws 20 W and a GPS to place what it finds. | quad, 4 x 24 in, 12S | 10.50 kg | **95.2 %** | Fibre-optic FPV reconnaissance drone and Confined-space inspection drone, scale 2 |
| [Wet-weather piloted inspection drone](catalog_data/designs/generated/g-f1e35858-wet-weather-piloted-inspection-drone.json) | Lets a pilot fly close inspections of lines and structures out to 11.2 km in rain under radio control, carrying a 1.4 kg sealed camera that draws 28 W. | quad, 4 x 20 in, 12S | 10.63 kg | **92.0 %** | Close-range inspection drone and 3-inch trainer, scale 1.4 |
| [Glasshouse harvest runner camera hexacopter](catalog_data/designs/generated/g-06ae59ed-glasshouse-harvest-runner-camera-hexacopter.json) | A fibre-flown hexacopter that follows the picking crew along sheltered glasshouse rows up to 0.5 km from the packing table for 4 minutes in the air, filming with a 0.15 kg camera on its own battery and carrying a 3 kg tray of picked fruit. | hexa, 6 x 27 in, 12S | 11.21 kg | **99.1 %** | Windy-field harvest chase camera hexacopter and Fibre, human pilot, 3 kg, 10 km, scale 1 |
| [Redundant night-lit fibre mapping hexacopter](catalog_data/designs/generated/g-bcd3cb55-redundant-night-lit-fibre-mapping-hexacopter.json) | Maps unlit ground and structures at night over a fibre link flown by a ground computer, surviving a motor failure and carrying a mapping camera with its own lamp. | hexa, 6 x 19 in, 12S | 11.64 kg | **91.6 %** | Redundant fibre mapping hexacopter and Light-show swarm drone, scale 1.4 |
| [Automatic wind-farm inspection hexacopter](catalog_data/designs/generated/g-40836eaf-automatic-wind-farm-inspection-hexacopter.json) | A six-rotor autopilot aircraft that flies programmed inspection routes around wind turbines up to 8 km away in strong wind for 30 minutes in the air, recording with a 1 kg inspection camera that draws 20 W and sending no live video. | hexa, 6 x 21 in, 12S | 13.34 kg | **92.8 %** | Close-range inspection drone and Sheltered-yard automatic stockpile scanning hexacopter, scale 1 |
| [Tethered winter broadcast camera drone](catalog_data/designs/generated/g-1186fa38-tethered-winter-broadcast-camera-drone.json) | Holds a 6 kg broadcast camera and tether air unit drawing 80 W on a 200 m tether above a winter sports course through a 960 min day in hard frost, with a pilot framing the shot by radio FPV. | quad, 4 x 30 in, 12S | 13.94 kg | **92.8 %** | Tethered overwatch drone and Indoor fly-through film drone, scale 2 |
| [Redundant windy-viaduct scanning hexacopter](catalog_data/designs/generated/g-53d86638-redundant-windy-viaduct-scanning-hexacopter.json) | Scans a long viaduct above live traffic in strong wind and rain on autopilot, surviving a motor failure and carrying a laser scanner fed from its pack. | hexa, 6 x 29 in, 12S | 14.40 kg | **94.6 %** | Windy-bridge short-hop scanning hexacopter and Windy-coast crowd show hexacopter, scale 2.8 |
| [Windy-coast crowd show hexacopter](catalog_data/designs/generated/g-9fcba020-windy-coast-crowd-show-hexacopter.json) | A show light for windy seafront displays above a crowd, carrying a 0.2 kg lamp drawing 60 W for 48 min out to 1.2 km and staying up after a motor failure. | hexa, 6 x 29 in, 12S | 14.65 kg | **95.9 %** | Light-show swarm drone and Tethered overwatch drone, scale 4 |
| [Single-flight sandstorm-front fibre watch hexacopter](catalog_data/designs/generated/g-9d399dd7-single-flight-sandstorm-front-fibre-watch.json) | Watches the front of a sandstorm from 5.6 km out for 42 min on a hot day in strong wind, flown once by a pilot on a fibre link with a GPS and six rotors, carrying no cargo or mission equipment. | hexa, 6 x 30 in, 12S | 15.50 kg | **95.9 %** | Single-flight desert-wind fibre spotter and Heavy-lift cargo hexacopter, scale 4 |
| [Redundant piloted orchard sprayer](catalog_data/designs/generated/g-057f477b-redundant-piloted-orchard-sprayer.json) | A pilot-flown hexacopter with GPS that sprays 5 kg of liquid along orchard rows from a 1.5 kg tank and pump drawing 50 W, and keeps flying after a motor failure. | hexa, 6 x 30 in, 12S | 15.82 kg | **95.1 %** | Agricultural sprayer and spreader and Long-range cruiser, scale 0.5 |
| [Winter mountain-hut parcel hexacopter](catalog_data/designs/generated/g-5c2bc113-winter-mountain-hut-parcel-hexacopter.json) | A six-rotor autopilot aircraft that delivers a 4 kg parcel of supplies to a snowed-in mountain hut 10 km away on a cold day and flies back empty. | hexa, 6 x 21.5 in, 12S | 16.33 kg | **90.5 %** | Parcel delivery drone and Winter fibre reconnaissance hexacopter, scale 2 |
| [Single-flight storm-cut island parcel hexacopter](catalog_data/designs/generated/g-ae556688-single-flight-storm-cut-island-parcel.json) | Delivers a 2.8 kg parcel of medicine to an island 7 km away that a storm has cut off, lands on the pad there on six rotors in strong wind and is not recovered. | hexa, 6 x 24 in, 12S | 16.43 kg | **94.7 %** | Parcel delivery drone and Windy-bridge short-hop scanning hexacopter, scale 1.4 |
| [Fibre-flown mast de-icing sprayer hexacopter](catalog_data/designs/generated/g-91c0c4fc-fibre-flown-mast-de-icing-sprayer-hexacopter.json) | A fibre-flown hexacopter that sprays 5 kg of de-icing fluid onto an iced broadcast mast on a cold day, where radio control is unreliable, carrying a 1.5 kg tank and pump that draws 50 W and flying on if one motor fails. | hexa, 6 x 30 in, 12S | 17.20 kg | **95.1 %** | Redundant piloted orchard sprayer and Fibre-flown chase camera hexacopter, scale 1 |
| [Tethered winter scanner training hexacopter](catalog_data/designs/generated/g-f3146d83-tethered-winter-scanner-training-hexacopter.json) | Gives scanner crews long cold-weather practice sessions over a fixed spot on ground power, flown by radio video and carrying a heavy survey scanner and the tether's air unit. | hexa, 6 x 29 in, 12S | 19.53 kg | **96.0 %** | Hot-climate scanner crew training hexacopter and Sheltered-dock tethered watch drone, scale 6 |

<!-- designs:end -->

## How a design is verified

A design is a request and the aircraft the engine built for it. The library keeps a build only when all of this holds:

| Check | Meaning |
|---|---|
| Confidence at the bar | The build's confidence is at or above the confidence its request asks (90 % for every profile and generated request). The confidence is the share of 2,000 Monte Carlo samples, drawn over the uncertainty of every sourced figure, in which every requirement is met with its margin. |
| No failed proof | No field-against-field compatibility proof fails. A proof the catalogue cannot decide is listed as unverified, with both sides and what to check by hand. |
| Every requirement check met | Thrust-to-weight, cruise authority, endurance, range, climb, motor temperature, throttle headroom and the others the mission brings. |
| Every output made | The parts list, firmware, wiring, guide, placement, 3D view, printed parts and explanation are all produced, with the workshop list. |
| Mass adds up | The mass table and the cargo add up to the take-off mass. |

Every record names what computed it (engine version, policy version and hash, catalogue hash, Monte Carlo seed, run id)
and who verified it. Verifications are a list kept in order, and the latest is the one in force. The first entry of
every record here was made by Claude Mythos 5.2, which ran the engine and checked its result, so its confidence is the
engine's own. A contractor who builds and flies the aircraft adds an entry with the confidence they stand behind and
what they measured. No entry is rewritten:

```json
{
  "by": "the contractor's name",
  "kind": "contractor",
  "on": "2027-01-15",
  "confidence": 0.85,
  "method": "Built from the parts list and flown: hover timed to the reserve on three packs.",
  "measured": {"hover_min": 20.5, "auw_g": 912.0},
  "note": "Hover came out short of the computed figure."
}
```

| Path | Holds |
|---|---|
| [`catalog_data/designs/profiles.json`](catalog_data/designs/profiles.json) | what the engine answers to each of the 27 profiles: the build with its confidence, or the refusal with its numbers, and who checked it |
| [`catalog_data/designs/types/`](catalog_data/designs/types/), [`reference/`](catalog_data/designs/reference/) | one record per profile that builds: the request, the parts with their component ids, the mass table, performance, geometry, checks, every unproven interface, the confidence breakdown, costs |
| [`catalog_data/designs/generated/`](catalog_data/designs/generated/) | one record per generated design, with the model that proposed its request and the designs it was drawn from |
| [`catalog_data/designs/runs/`](catalog_data/designs/runs/) | a report per generation run: every proposal with its outcome, the refusals with their numbers |
| [`docs/assets/designs/`](docs/assets/designs/) | a card per design and per refused profile, drawn from the records |

## Generating designs that do not exist

`python scripts/designs.py generate` asks whether the engine can build aircraft nobody has specified, larger and smaller
than the library's own.

1. **Draw.** A seed picks the crossings: two parent designs from the library, a scale from a quarter to six times, and
   a twist such as a hot day, a high site, strong wind, six rotors or a single flight.
2. **Propose.** A language model reads the library with the engine's answers and writes one request for each draw: a
   name, a purpose and mission fields. It sets no margin, budget or quantity, sees no part and states no figure of a
   result.
3. **Build.** The engine builds every request like any other, from real parts with real physics, at 90 % confidence.
4. **Keep.** A build that passes the checks above becomes a record. A refusal is kept in the run's report with its
   numbers. A request the library already answers is dropped.

```
python scripts/designs.py verify --verified-by "your name" --kind contractor        # the 27 profiles on catalog_data/sourced
python scripts/designs.py generate --count 100 --seed 1 --verified-by "your name" --kind contractor
python scripts/designs.py generate --provider fake ...                              # the rule-based stand-in, no language model
python scripts/designs.py generate --provider exchange --exchange DIR --proposed-by MODEL ...   # a model session answers request files
python scripts/designs.py generate --resume RUN ...                                 # go on with an interrupted run
python scripts/designs.py pictures                                                  # the cards, the pictures and this page's results
python scripts/designs.py status
```

The `anthropic` provider calls the model with `ANTHROPIC_API_KEY`. Every heavy step runs its builds in worker processes
that serve one build each, and starts another only while the machine has memory to spare.

## The app

One engine, three ways to fill the same request: saved profiles, a live form that recomputes as you type, and a
conversation in which a language model fills the fields and relays the engine's answers.

<table>
<tr>
<td width="50%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screens/picker-dark.png"><img src="docs/assets/screens/picker-light.png" alt="The parts picker with a verified profile loaded"></picture></td>
<td width="50%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screens/result-dark.png"><img src="docs/assets/screens/result-light.png" alt="A result page: the build with its figures, parts, checks and confidence"></picture></td>
</tr>
<tr>
<td>The parts picker. A profile shows what the engine answers to it and who verified it.</td>
<td>A result: the figures, then parts with listings, proofs, performance, confidence and every output.</td>
</tr>
<tr>
<td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screens/designs-dark.png"><img src="docs/assets/screens/designs-light.png" alt="The Designs page: the verified designs on their cards"></picture></td>
<td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screens/refusal-dark.png"><img src="docs/assets/screens/refusal-light.png" alt="A refusal with what was asked and what is possible"></picture></td>
</tr>
<tr>
<td>The design library. A design opens in the picker with its request filled in.</td>
<td>A refusal carries the numbers: what was asked, what is possible, what to relax.</td>
</tr>
</table>

## Run it

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,ingest,api]"               # or: pip install -r requirements.txt (everything)
(cd rotorforge_web && npm ci && npm run build)   # Vite assets (node 22)
playwright install chromium                      # browser for the web tests
pytest -q                                        # every suite
uvicorn rotorforge_api.main:app --reload         # API and pages on http://127.0.0.1:8000
```

The service serves `catalog_data/sourced` and nothing else. The synthetic fixture under `tests/fixtures/` is test data and
never reaches a page.

## The engine from Python

```python
from rotorforge_engine import Engine, Catalogue, Policy, RequirementSet
cat = Catalogue.load_dir("catalog_data/sourced")
eng = Engine(cat, Policy.load("catalog_data/policy/default.json"))
r = eng.build(RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate",
                             margin_overrides={"confidence_refuse_below": 0.9}))
```

`r` is a `Build` (parts, mass table, performance, proofs, costs, confidence, alternatives) or a `Refusal` (constraint,
what was asked, what is possible, the nearest build, what to relax). `eng.feasibility(partial)` gives the envelope on
partial input. Margins are defaults, not limits: `margin_profile` and `margin_overrides` change them per build and every
result records what it used.

## Acquisition and ingestion

```
python -m rotorforge_scrape.cli discover --source kde     # seeds -> frontier
python -m rotorforge_scrape.cli specs --source kde        # due pages -> captures -> candidate files
python -m rotorforge_scrape.cli listings --dry-run        # store listings
python -m rotorforge_scrape.cli status                    # fetched, blocked, held, matched; paid sources
python -m rotorforge_scrape.gated status                  # which gated sources are open on this machine
python -m rotorforge_engine.catalog.ingest.cli promote --candidates catalog_data/candidates --out catalog_data/sourced
```

Every fetched page is saved verbatim under `catalog_data/raw/`; every field records its source, derivation and date;
`promote` admits only records whose required fields are sourced and plausible.

## Documentation

| File | Content |
|---|---|
| [`DECISIONS.md`](DECISIONS.md) | the product rules in force; it wins on conflicts |
| [`CLAUDE.md`](CLAUDE.md) | how to work in the repository |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | packages, dependency direction, data flow, stack, environments |
| [`docs/ENGINE.md`](docs/ENGINE.md) | policy, physics, margins, proofs, search, confidence, outputs, workshop, the design library |
| [`docs/DATA.md`](docs/DATA.md) | schema and provenance, catalogue store, ingestion, promote rules, database |
| [`docs/ACQUISITION.md`](docs/ACQUISITION.md) | the scraper: access register, robots and pacing, discovery, listings, matching, operating |
| [`docs/SOURCES.md`](docs/SOURCES.md) | every source: what Rotorforge needs, what exists, what is blocked and how to get it; accounts and keys |
| [`docs/SERVICE.md`](docs/SERVICE.md) | API, WebSocket, pages and design system, Mode 3, design generation, settings, deployment, simulator |
| [`docs/TESTING.md`](docs/TESTING.md) | suites, acceptance set, the seeded profiles on the sourced catalogue, CI gates, how to add a test |
| [`docs/TODO.md`](docs/TODO.md) | open items with IDs, including the owner's actions |
