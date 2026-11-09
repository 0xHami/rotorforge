"""Every catalogue category gives a candidate its component id.

Assumes the id rule of CLAUDE.md section 6: `RF-<CAT>-<hash8>` with the hash from `sha1(brand|mpn)` in lower case.
A category without a prefix would raise KeyError in `write_candidates` and the run would write no candidates file.
"""

import hashlib

import pytest

from rotorforge_engine.catalog.ingest.base import CandidateRecord
from rotorforge_engine.schema.components import Category


@pytest.mark.parametrize("cat", list(Category), ids=lambda c: c.value)
def test_every_category_member_gives_a_component_id(cat: Category) -> None:
    rec = CandidateRecord(category=cat.value, brand="Brand", mpn="MPN-1", name="A part")
    h = hashlib.sha1(b"brand|mpn-1").hexdigest()[:8].upper()
    cid = rec.component_id()
    assert cid.startswith("RF-")
    assert cid.endswith(f"-{h}")


def test_a_regulator_candidate_is_written_as_rf_reg() -> None:
    rec = CandidateRecord(category="regulator", brand="SpeedyBee", mpn="BEC 12S", name="SpeedyBee BEC 12S")
    assert rec.component_id().startswith("RF-REG-")


def test_no_two_categories_share_a_prefix() -> None:
    prefixes = {CandidateRecord(category=c.value, brand="b", mpn="m", name="n").component_id().split("-")[1] for c in Category}
    assert len(prefixes) == len(Category)
