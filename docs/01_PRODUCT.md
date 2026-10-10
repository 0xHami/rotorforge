# 01 — Product

## What Rotorforge is

A deterministic, physics-based parts picker that turns a mission ("carry 3 kg over 10 km on
a fibre link in moderate wind") into a complete, compatible, sourced, buildable multirotor
— with every number traceable, every assumption explicit, a mathematically computed
confidence, and the workshop needed to build N of them. Quad and hexa, any size: the only
limits are physics and what the catalogue holds.

Rotorforge is a product of Kohi Research Corporation (KRC). The picker is private use for
now; pricing, tiers and access are out of scope until the engine is complete.

## Who uses it

- The owner and KRC staff, to design the company's own aircraft.
- Later: hobbyists, professionals and defence-technology enthusiasts, each with their own
  requirements, who need the design verified and then build it themselves or through a
  credited contractor.

## The three input modes (one engine)

| Mode | How fields get filled | Engine call |
|---|---|---|
| 1 — Profiles | the user loads a saved `RequirementSet` (a profile), then edits | `build()` |
| 2 — Live form | the user types; every change re-runs the engine; price, parts and compatibility update as they type; impossible requests are refused with the number that is possible | `feasibility()` on partial input, `build()` when complete |
| 3 — Conversation | an LLM reads the requirement schema, asks for what is missing, fills every field, relays the engine's feasibility and refusals; can revise fields | same calls through tools |

The LLM never computes and never picks a part. It cannot change engine code or policy.

## The six reference aircraft (acceptance set)

| # | Aircraft | Control system | Key numbers (owner's spec) |
|---|---|---|---|
| 1 | 3-inch trainer | radio FPV | 4S, Betaflight, analog video |
| 2 | 5-inch trainer | radio FPV | 6S, Betaflight, analog video |
| 3 | 7-inch long range | radio FPV | 6S, Li-ion class endurance |
| 4 | Fibre cargo, human pilot | fibre + human | 3 kg cargo, 1 kg 10 km spool, 8–12 km one way, 14–18 min, 40–50 km/h cruise, RF failsafe |
| 5 | Fibre cargo, AI on the ground | fibre + AI ground | same aircraft as 4; ground kit adds the AI computer and input bridge |
| 6 | Model 3 autonomous | onboard autonomy, GPS-denied | 7–10 in, no payload, ≤ 1 km, 12–18 min, VIO + rangefinder + optical flow, Jetson-class compute, YOLO/OCR |

Plus the contractor's seven requests and the refusals (see `13_TESTING.md`).

## Outputs the product must deliver for a build

1. Parts list with store listings (three buckets: aircraft / pilot-or-ground kit / fleet).
2. Mass table, performance (hover, cruise at the user's or the range-optimal speed, range, climb, ceiling, landing voltage, max payload, tip Mach, footprint, centre of gravity, packs consumed over the design life).
3. Compatibility proofs, field against field (24 interfaces, including handset, goggles, charger, regulator, cargo bay and landing gear).
4. Confidence score with a breakdown and an English explanation.
5. Wiring list and diagram; placement and CG drawing; 3D labelled visual.
6. Firmware parameter set; build guide with bench and first-flight steps.
7. BOM for N aircraft with the spares policy; workshop equipment for N aircraft and T technicians.
8. For autonomy: the drone-side software scaffold with unit tests and SITL simulation.

## Margins are the user's choice

Every build runs under a margin profile — `conservative` (default), `standard` or `minimal`
(expendable one-way missions, test platforms, cost-driven designs) — and the user may
override any user-adjustable policy value for that build. The physics never changes; the
result always shows the margins it was computed with next to the defaults, and a refusal
names the profile under which the request would build.

Margins also follow the **design lifetime and mission profile**: how many flights the
airframe must survive, whether the pack is reused, how much of the mission is hovering,
whether it ends in a precision landing, and the gust it must push through. A single-flight
transit aircraft is held to per-flight heat, take-off authority and cruise authority; a
reusable aircraft that hovers in gusts is held to the full set. Motor heat follows the ambient
temperature and, for reusable airframes, a cumulative heat model. Every derived value and its
origin is on the result, and every result carries a run id that reproduces it.

## Non-negotiables (from DECISIONS.md)

No caps. No vibes: every number sourced or labelled as a policy estimate. Deterministic
engine. Refusals with numbers. Best-reliable by default, cheap as an option, budget as a
hard constraint. Off-the-shelf parts. USD and US shipping. Quad and hexa. Payload = cargo.
