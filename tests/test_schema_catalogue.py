from datetime import date

import pytest

from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema import (Category, Derivation, FieldProvenance, Licence, Listing, Motor, PublisherClass,
                                      RequirementSet, Source, relative_uncertainty)


def test_requirements_derive_mission_and_one_way():
    r = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10)
    assert r.mission_class.value == "cargo"
    assert r.one_way is True
    assert r.missing_fields() == []
    r2 = RequirementSet(control_system="radio_fpv")
    assert r2.one_way is False
    assert RequirementSet().missing_fields() == ["control_system"]
    assert "fibre_length_km" in RequirementSet(control_system="fibre_human", range_km=5).missing_fields()


def test_motor_out_forbids_quad():
    with pytest.raises(ValueError):
        RequirementSet(control_system="fibre_human", layout="quad", motor_out_tolerance=True)


def test_unsourced_component_is_excluded():
    cat = Catalogue()
    good = Source(id="s1", url="https://example.invalid/a", publisher="Maker", publisher_class=PublisherClass.MANUFACTURER, retrieved_at=date.today())
    bad = Source(id="s2", url="https://example.invalid/b", publisher="Forum", publisher_class=PublisherClass.UNSOURCED, retrieved_at=date.today())
    cat.add_source(good)
    cat.add_source(bad)
    m = Motor(id="RF-MOT-A", category=Category.MOTOR, brand="X", mpn="A", name="A", kv=1000, mass_g=30, cells_min=4, cells_max=6)
    m.provenance = {k: FieldProvenance(source_id="s1", derivation=Derivation.STATED) for k in ("kv", "mass_g", "cells_min", "cells_max")}
    m0 = Motor(id="RF-MOT-C", category=Category.MOTOR, brand="X", mpn="C", name="C", kv=1000)  # sourced kv but missing required fields
    m0.provenance = {"kv": FieldProvenance(source_id="s1", derivation=Derivation.STATED)}
    cat.add_component(m0)
    m2 = Motor(id="RF-MOT-B", category=Category.MOTOR, brand="X", mpn="B", name="B", kv=1000, mass_g=30)
    m2.provenance = {"kv": FieldProvenance(source_id="s2", derivation=Derivation.STATED)}
    cat.add_component(m)
    cat.add_component(m2)
    assert [c.id for c in cat.of(Category.MOTOR)] == ["RF-MOT-A"]
    assert sorted(m2.unsourced_fields(cat.publisher_of)) == ["kv", "mass_g"]


def test_listing_summary_prefers_us_shipping_and_unit_price():
    cat = Catalogue()
    cat.add_listing(Listing(component_id="RF-MOT-A", store="A", url="u", price_usd=100, units_per_listing=4, ships_to_us=True, ships_from="CN", retrieved_at=date.today()))
    cat.add_listing(Listing(component_id="RF-MOT-A", store="B", url="u", price_usd=30, ships_to_us=False, retrieved_at=date.today()))
    cat.add_listing(Listing(component_id="RF-MOT-A", store="C", url="u", price_usd=28, ships_to_us=True, ships_from="US", rating=4.5, review_count=10, retrieved_at=date.today()))
    cat.rebuild_summaries()
    s = cat.summary("RF-MOT-A")
    assert s.best_price_usd == 25.0  # 100 / 4 beats 28
    assert s.us_seller_count == 1
    assert s.seller_count == 2


def test_uncertainty_grades():
    assert relative_uncertainty(PublisherClass.MEASURED_INHOUSE, Derivation.MEASURED) < relative_uncertainty(PublisherClass.PRO_DATABASE, Derivation.STATED)
    assert relative_uncertainty(PublisherClass.PRO_DATABASE, Derivation.STATED) < relative_uncertainty(PublisherClass.MANUFACTURER, Derivation.EXTRACTED_IMAGE)
    assert relative_uncertainty(PublisherClass.UNSOURCED, Derivation.MIGRATED_UNSOURCED) == 1.0
