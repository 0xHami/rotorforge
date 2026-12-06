"""A design library on the synthetic fixture catalogue, for the API and page tests (tests/fixtures/profiles/README.md).

`write_library` builds every profile of a directory that asks a confidence and writes what `scripts/designs.py verify` writes for
the service's own profiles: `profiles.json` and one record per profile that builds. It is written to the directory the test names
(a temporary one), never under `catalog_data/`.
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
            record = lib.design_record(f.stem, data["name"], "reference", fields, result, cat, pol, lib.verification_of(result, pol, by, "model", on))
            library.save(record)
        rows.append(lib.profile_verification(f.name, data["name"], "reference", fields, result, record, cat, pol, by, "model", on))
    library.save_profiles(rows)
    return library
