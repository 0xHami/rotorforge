"""ENG-002: policy versioning — version, changelog, diff, and a hash that names the values alone."""
from pathlib import Path

from rotorforge_engine import Policy


def test_policy_version_bump_diff_and_hash():
    p = Policy()
    q = p.bump("raise the derate for the test fleet", who="owner", on="2026-10-09").model_copy(update={"thrust_derate": 0.8})
    assert q.version == p.version + 1 and q.changelog[-1]["change"].startswith("raise") and q.changelog[-1]["who"] == "owner"
    assert p.diff(q) == {"thrust_derate": (0.7, 0.8)}
    assert p.hash() != q.hash()
    assert p.hash() == p.bump("a note only").hash()  # version and changelog are not values


def test_saved_default_policy_is_versioned_and_equals_the_code_defaults():
    saved = Policy.load(Path(__file__).parents[1] / "catalog_data" / "policy" / "default.json")
    assert saved.version >= 2 and saved.changelog
    assert not saved.diff(Policy()), "catalog_data/policy/default.json drifted from Policy() defaults"
    assert saved.hash() == Policy().hash() == Policy.model_validate(Policy().model_dump()).hash()  # ints vs floats must not change the hash
