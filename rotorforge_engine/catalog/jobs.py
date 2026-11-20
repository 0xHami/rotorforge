"""Scheduled catalogue jobs (CAT-021): the nightly validation re-runs the plausibility validator and the cross-source
conflict check over the sourced catalogue, counts stale and old listings, and writes a dated JSON report that the admin
page shows. Pure: no network, no database; the timer that runs it is DEP-006."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from ..policy import Policy
from .store import Catalogue
from .validate import cross_source_conflicts, validate_all


def nightly_validation(catalogue_dir: str | Path, report_dir: str | Path | None = None, today: date | None = None, old_after_days: int = 14,
                       policy: Policy | None = None) -> dict:
    """Validate the catalogue at `catalogue_dir`; write `<report_dir>/validation_<date>.json` when a directory is given. With the policy
    in force, the report lists the policy values read from a third party that a public Rotorforge leaves out (`Policy.licence_audit`)
    and their paid sources (`Policy.paid_sources`), beside the catalogue's own."""
    today = today or date.today()
    cat = Catalogue.load_dir(catalogue_dir)
    comps = list(cat.components.values())
    rep = validate_all(comps)
    conflicts = cross_source_conflicts([c.model_dump(mode="json") for c in comps])
    listings = [l for ls in cat.listings.values() for l in ls]
    old = [l for l in listings if (today - l.retrieved_at).days > old_after_days]
    unpriced = [c.id for c in comps if cat.unit_price(c.id) is None]
    report = {
        "run_at": today.isoformat(), "catalogue": str(catalogue_dir), "catalogue_hash": cat.hash(), "components": len(comps),
        "sourced": sum(1 for c in comps if cat.is_sourced(c)), "unsourced": [c.id for c in comps if not cat.is_sourced(c)],
        "validation": rep.summary(),
        "findings": [{"component_id": f.component_id, "severity": f.severity, "check": f.check, "detail": f.detail} for f in rep.findings],
        "conflicts": [{"component_id": c.component_id, "detail": c.detail} for c in conflicts],
        "listings": {"total": len(listings), "stale": sum(1 for l in listings if l.stale), "older_than_days": old_after_days, "old": len(old)},
        "unpriced_components": unpriced,
        "paid_sources": [s.id for s in cat.paid_sources()],
        "licence_flags": cat.licence_audit(),
    }
    if policy is not None:
        report["policy_paid_sources"] = [s.id for s in policy.paid_sources()]
        report["policy_licence_flags"] = policy.licence_audit()
    if report_dir is not None:
        rd = Path(report_dir)
        rd.mkdir(parents=True, exist_ok=True)
        (rd / f"validation_{today.isoformat()}.json").write_text(json.dumps(report, indent=1))
        report["report_path"] = str(rd / f"validation_{today.isoformat()}.json")
    return report


def stale_after(cat: Catalogue, today: date, cycles_missed: int = 2, cycle_days: int = 7) -> int:
    """Mark listings not refreshed for `cycles_missed` refresh cycles as stale (SCR-029's rule, applied by the job). Returns the count marked."""
    cutoff = today - timedelta(days=cycles_missed * cycle_days)
    n = 0
    for ls in cat.listings.values():
        for l in ls:
            if not l.stale and l.retrieved_at < cutoff:
                l.stale = True
                n += 1
    if n:
        cat.rebuild_summaries()
    return n
