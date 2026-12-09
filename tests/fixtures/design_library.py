"""A design library on the synthetic fixture catalogue, for the API and page tests (tests/fixtures/profiles/README.md).

`write_library` builds every profile of a directory that asks a confidence and writes what `scripts/designs.py verify` writes for
the service's own profiles: `profiles.json` and one record per profile that builds, with the description `DESCRIPTIONS` gives it,
as a person writes one for a reference or type design. It is written to the directory the test names (a temporary one), never
under `catalog_data/`.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from rotorforge_engine import Catalogue, Engine, Policy, RequirementSet
from rotorforge_engine import designs as lib
from rotorforge_engine.schema import Build

VERIFIER = "Fixture verifier"
ON = date(2026, 12, 1)
# synthetic words for the tests, in paragraphs separated by a blank line as a description is written (DECISIONS.md section 5)
DESCRIPTIONS = {
    "v1-trainer-asking-90": "The fixture trainer is a synthetic aircraft that stands for a described design in the tests. This first paragraph "
    "is the one a page shows at once.\n\nThis second paragraph opens the rest of the description, given on request.\n\nThis third "
    "paragraph ends it.",
}


def write_library(root: Path, cat: Catalogue, pol: Policy, profiles_dir: Path, by: str = VERIFIER, on: date = ON) -> lib.DesignLibrary:
    """The library of the profiles in `profiles_dir` that ask a confidence, built on `cat` under `pol` and written to `root`."""
    library = lib.DesignLibrary(root)
    engine = Engine(cat, pol)
    rows = []
    for f in sorted(profiles_dir.glob("*.json")):
        data = json.loads(f.read_text())
        fields = data["requirement"]
        if lib.confidence_asked(fields) is None:
            continue
        result = engine.build(RequirementSet(**fields))
        record = None
        if isinstance(result, Build):
            record = lib.design_record(f.stem, data["name"], "reference", fields, result, cat, pol, lib.verification_of(result, pol, by, "model", on),
                                       description=DESCRIPTIONS.get(f.stem))
            library.save(record)
        rows.append(lib.profile_verification(f.name, data["name"], "reference", fields, result, record, cat, pol, by, "model", on))
    library.save_profiles(rows)
    return library
