"""DAT-023 / DAT-025: the acquisition fields on listings, components and sources, and the catalogue files that carry them."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue  # noqa: E402

from rotorforge_engine import Catalogue  # noqa: E402
from rotorforge_engine.schema import (AccessRoute, Category, CostClass, FailureReport, Listing, PublisherClass,  # noqa: E402
                                      Regulator, Source, Terms, parse_component)


def test_listing_history_and_failure_reports_round_trip_through_the_directory_format(tmp_path):
    cat = synthetic_catalogue()
    m = cat.get("RF-MOT-S2306")
    hist = Listing(component_id=m.id, store="Synthetic US Store", url="https://example.invalid/us/x", price_usd=19.5, currency_original="CAD", price_original=26.7,
                   fx_rate=0.73, fx_date=date(2026, 9, 1), fx_source="ecb", variant="1755KV", sku="S2306-1755", barcode="0012345678905",
                   match_method="identifier", match_score=1.0, stale=False, retrieved_at=date(2026, 9, 1))
    cat.add_listing_history(hist)
    cat.add_failure_report(FailureReport(component_id=m.id, count=1, source="KRC bench", reported_at=date(2026, 9, 2)))
    cat.save_dir(tmp_path)
    assert (tmp_path / "listing_history.json").exists() and (tmp_path / "failure_reports.json").exists()
    back = Catalogue.load_dir(tmp_path)
    assert back.hash() == cat.hash()
    h = back.listing_history[m.id][0]
    assert h.fx_source == "ecb" and h.barcode == "0012345678905" and h.match_method == "identifier"
    assert back.failure_reports[m.id][0].source == "KRC bench"


def test_stale_listings_leave_the_best_price():
    cat = synthetic_catalogue()
    m = cat.get("RF-MOT-S2306")
    best_before = cat.unit_price(m.id)
    cheap = cat.best_listing(m.id)
    cheap.stale = True
    cat.rebuild_summaries()
    assert cat.unit_price(m.id) > best_before
    assert cat.listing_freshness()[1] == "2026-10-08"


def test_source_access_fields_default_safe_and_flag_cost():
    s = Source(id="src-x", url="https://x", publisher="X", publisher_class=PublisherClass.PRO_DATABASE, retrieved_at=date(2026, 10, 9))
    assert s.terms == Terms.UNKNOWN and s.cost == CostClass.FREE and not s.is_paid and s.access is None
    paid = s.model_copy(update={"cost": CostClass.MEMBERSHIP, "access": AccessRoute.BROWSER, "cost_note": "membership; price on the publisher's page"})
    assert paid.is_paid
    cat = synthetic_catalogue()
    cat.add_source(paid)
    assert [p.id for p in cat.paid_sources()] == ["src-x"] and cat.stats()["paid_sources"] == 1


def test_regulator_parses_and_gtin_is_gated_like_any_spec_field():
    r = parse_component({"id": "RF-REG-X", "category": "regulator", "brand": "X", "mpn": "R1", "name": "12 V reg", "input_v_min": 10, "input_v_max": 60,
                         "output_v": 12, "cont_current_a": 5, "mass_g": 20})
    assert isinstance(r, Regulator) and r.category == Category.REGULATOR
    assert not r.is_sourced({})  # no provenance at all
    cat = synthetic_catalogue()
    m = cat.get("RF-MOT-S2306")
    with_gtin = m.model_copy(update={"id": "RF-MOT-SG", "gtin": "0012345678905"})
    assert "gtin" in with_gtin.unsourced_fields(cat.publisher_of)  # a published identifier needs its provenance too
    assert "sku_aliases" not in with_gtin.model_copy(update={"sku_aliases": ["ABC-1"]}).spec_fields()  # store aliases are not specs
