# CLAUDE.md — how to work in the Rotorforge repository

Rotorforge is a deterministic, physics-based drone parts picker (quad and hexa, any size)
plus a workshop parts picker. It is a product of Kohi Research Corporation (KRC).
This file is read first by Claude Code. It tells you what the project is, where the
specification lives, the rules that are never broken, and how to pick up work.

## 1. Read these before doing anything

Read in this order. Each file is the authority for its area; `DECISIONS.md` wins on conflicts.

| Order | File | What it is |
|---|---|---|
| 1 | `DECISIONS.md` | The decisions register. Product scope and rules agreed with the owner. Change a decision here first, then the code. |
| 2 | `docs/00_INDEX.md` | Map of all documents, the ID scheme for checklist items, and how to update them. |
| 3 | `docs/15_MILESTONE_1_REPORT.md` | What exists today, what was learned, known limitations. |
| 4 | `docs/16_ROADMAP.md` | Milestones 2 onward with acceptance criteria. Pick work from here. |
| 5 | `docs/02_ARCHITECTURE.md` | Packages, data flow, stack, environments. |
| 6 | The document for the area you are working on (`docs/03`–`docs/14`). Every function in the app is listed there with its status and checklist ID. |

`docs/SOURCES.md` is the register of where catalogue data comes from. `README.md` is the
quick start for humans.

## 2. Rules that are never broken

1. **The engine is deterministic physics.** No LLM, heuristic text, or guess inside
   `rotorforge_engine/`. The LLM sits in front (Mode 3 intake) and behind (English
   explanations) and never changes a number or picks a part.
2. **No caps on anything.** Not propeller size, voltage, mass, payload, range or battery.
   The only limits are physics and what the catalogue contains. Never add a numeric cap
   "for safety"; add a policy value with a meaning instead.
3. **Nothing unsourced enters a build.** Every spec field carries provenance (source id,
   derivation, date). Reliable = the manufacturer's own documentation or a professional
   database (eCalc included under private use). Reseller pages, forums, video, memory and
   conversation are not sources. `Catalogue.is_sourced()` is the gate; do not bypass it.
4. **Every margin lives in the policy table** (`rotorforge_engine/policy.py`,
   `catalog_data/policy/default.json`), with a one-line meaning. No hard-coded margins.
   Margins are defaults the user may change per build (margin profiles `conservative` /
   `standard` / `minimal` and `margin_overrides`, inside `Policy.override_limits`); physics
   constants are not user-adjustable. Margins are also derived from the design lifetime and
   mission profile (`rotorforge_engine/margins.py`); every result records the margins it used
   and where each derived value came from.
5. **A missing figure is UNVERIFIED, never a silent pass.** Compatibility proofs compare
   field against field and say when a field is absent.
6. **Refusals carry numbers**: the constraint, what was asked, what is possible, the
   nearest build, what to relax. A build the numbers do not support is never returned.
7. **No invented spares, failure rates or prices.** Spares are user policy; battery count
   is computed from the sortie schedule; prices come from listings or are "unpriced".
8. **Quad and hexa only. Payload means cargo only.** Spool, compute, cameras, release and
   lights are aircraft mass, itemised.
9. **USD, US shipping, no regulatory layer** in v1 (owner holds permits). Store criterion
   is "ships to the US" only.
10. **Tests prove behaviour.** Every function listed in the docs has a checklist item that
    is ticked only when its test passes. The acceptance tests in
    `tests/test_acceptance.py` are the definition of "the engine works".

## 3. Working method

- Pick an item from `docs/16_ROADMAP.md` (or an unticked `- [ ]` item in the area doc).
  Items have IDs like `API-007`. Reference the ID in commits.
- Before writing code, read the area doc's section for that item: it gives the file, the
  signature, the behaviour and the acceptance test to write.
- Write the test first when the item lists one. Run `pytest -q` before and after.
- When the item is done: tick it (`- [x]`) in the area doc, add a line to the milestone
  report's change log if behaviour changed, and keep `DECISIONS.md` in sync if a decision
  was touched.
- Synthetic data lives only under `tests/fixtures/`. **Never copy fixture values into
  `catalog_data/`.** Real data enters only through the ingestion pipeline with provenance.
- Scrapers and the eCalc extractor run on KRC machines, not in a sandbox. Save every
  fetched page verbatim under `catalog_data/raw/`.
- Keep `rotorforge_engine` free of web, database and LLM dependencies. FastAPI, SQLAlchemy,
  Vue and the Anthropic SDK live in their own packages on top of it (see architecture).

## 4. Commands

```
pip install -e ".[dev,ingest]"        # engine + ingestion tooling
pytest -q                             # 61 tests at milestone 1; must stay green
python demo.py                        # the fourteen acceptance scenarios on the synthetic fixture
python -m rotorforge_engine.catalog.ingest.cli --help
python scripts/checklist.py --open ENG         # checklist progress; open items for an area
python -m rotorforge_engine.catalog.ingest.migrate_contractor --src <dir> --out catalog_data/candidates
```

## 5. Conventions

- Python 3.12+, type hints everywhere, Pydantic v2 models for anything that crosses a
  boundary, dataclasses inside the engine.
- Units: SI inside the physics (N, W, m, kg, s); grams, mm, inches, mAh at the boundaries
  because that is how parts are published. Convert at the edge, never mid-calculation.
- Component ids are `RF-<CAT>-<hash8>` from `sha1(brand|mpn)`. Never reuse the contractor's
  `KRC-` ids.
- Every public function has a docstring that states what it assumes. If it uses a fallback
  (momentum theory, policy mass estimate), it must say so in its returned notes.
- Prefer small pure functions; the search loop is the only place with branching state.
- No print statements in library code; return structured results.

## 6. If something in the docs and the code disagree

The docs describe both the built and the intended state. If code and doc disagree on a
built item, the test decides; fix whichever is wrong and note it in the milestone report.
If a doc describes an unbuilt item in a way that turns out to be impossible, change the
doc first (with the reason), then build.
