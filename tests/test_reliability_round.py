"""ENG-090 reliability index, ENG-091 field failure reports, ENG-092 price stability from the listing history."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue  # noqa: E402

from rotorforge_engine import Policy  # noqa: E402
from rotorforge_engine.optimise import reliability_index  # noqa: E402
from rotorforge_engine.schema import FailureReport  # noqa: E402


def test_reliability_index_is_bounded_and_itemised(cat, policy):
    m = cat.get("RF-MOT-S2306")
    score, parts = reliability_index(m, cat, policy)
    assert 0.0 <= score <= 1.0
    assert set(policy.reliability_weights) <= set(parts)
    conflicted = m.model_copy(update={"id": "RF-MOT-SCONFLICT", "source_conflict": True})
    s2, p2 = reliability_index(conflicted, cat, policy)
    assert s2 < score and p2["source_conflict_penalty"] == 0.5


def test_failure_reports_lower_reliability():
    cat = synthetic_catalogue()
    pol = Policy()
    m = cat.get("RF-MOT-S2306")
    before, _ = reliability_index(m, cat, pol)
    cat.add_failure_report(FailureReport(component_id=m.id, count=2, source="KRC bench", note="bearing seized at 40 h"))
    after, parts = reliability_index(m, cat, pol)
    assert after < before
    assert parts["failure_report_penalty"] == min(pol.failure_report_penalty_max, 2 * pol.failure_report_penalty)
    cat.add_failure_report(FailureReport(component_id=m.id, count=50, source="KRC fleet"))
    capped, parts2 = reliability_index(m, cat, pol)
    assert parts2["failure_report_penalty"] == pol.failure_report_penalty_max and capped >= 0.0


def test_price_stability_comes_from_the_listing_history():
    pol = Policy()
    cat = synthetic_catalogue()
    m = cat.get("RF-MOT-S2306")
    neutral, parts = reliability_index(m, cat, pol)
    assert cat.summary(m.id).price_stability is None and parts["price_stability"] == 0.5
    base = cat.listings[m.id][0]
    for i, price in enumerate([5.0, 40.0, 6.0, 38.0]):  # a part whose price swings wildly
        cat.add_listing_history(base.model_copy(update={"price_usd": price, "retrieved_at": date(2026, 9, 1 + i)}))
    cat.rebuild_summaries()
    volatile, _ = reliability_index(m, cat, pol)
    assert cat.summary(m.id).price_stability < 0.5 and volatile < neutral
    cat2 = synthetic_catalogue()
    m2 = cat2.get("RF-MOT-S2306")
    b2 = cat2.listings[m2.id][0]
    for i, price in enumerate([18.0, 18.0, 18.2, 17.9]):  # a steady one
        cat2.add_listing_history(b2.model_copy(update={"price_usd": price, "retrieved_at": date(2026, 9, 1 + i)}))
    cat2.rebuild_summaries()
    stable, _ = reliability_index(m2, cat2, pol)
    assert cat2.summary(m2.id).price_stability > 0.85 and stable > neutral
