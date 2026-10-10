"""The acquisition status report (SCR-032): per source what was fetched, unchanged, blocked or held; listings attached, unmatched
and stale; exchange rates; paid sources and memberships with their cost (from the register and the gated modules); the
acquisition window. Read from files only, so it runs anywhere without the network."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from rotorforge_scrape import gated

from .access import Register
from .adapters import REGISTRY
from .capture import CaptureStore
from .frontier import Frontier, frontier_sources
from .listings.fx import FxTable
from .listings.writer import ListingsWriter
from .settings import ScrapeSettings

PAID_CALLS_LOG = "paid_calls.jsonl"  # gated modules append {"source","when","calls","cost_usd"} lines here when they run


def paid_calls(status_dir: str | Path) -> list[dict]:
    p = Path(status_dir) / PAID_CALLS_LOG
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def status(settings: ScrapeSettings | None = None, now: datetime | None = None) -> dict:
    s = settings or ScrapeSettings.from_env()
    now = now or datetime.now(UTC)
    reg = Register(s.register_path)
    captures = CaptureStore(s.raw_dir).stats()
    sources = []
    for name in sorted(set(frontier_sources(s.frontier_dir)) | set(REGISTRY)):
        a = REGISTRY.get(name)
        fr = Frontier(s.frontier_dir, name) if (Path(s.frontier_dir) / f"{name}.jsonl").exists() else None
        row = {"source": name, "kind": a.kind if a else None, "status": a.status if a else "frontier only", "hosts": list(a.hosts) if a else [],
               "frontier": fr.counts() if fr else None, "due_now": len(fr.due(now)) if fr else 0,
               "blocked_urls": [r.url for r in fr.records.values() if r.status == "blocked"][:5] if fr else [],
               "captures": {h: captures[h] for h in captures if a and any(h == x or h.endswith("." + x) for x in a.hosts + a.file_hosts)} if a else {},
               "note": a.note if a else None}
        sources.append(row)
    cand_dir = Path(s.candidates_dir)
    candidate_files = sorted(p.name for p in cand_dir.glob("*.json")) if cand_dir.exists() else []
    writer = ListingsWriter(s.listings_dir) if Path(s.listings_dir).exists() else None
    fx = FxTable.load_latest(s.fx_dir)
    paid = [{"host": r.host, "publisher": r.publisher, "cost": r.cost.value, "cost_note": r.cost_note, "terms": r.terms.value} for r in reg.paid_rows()]
    unknown_terms = [r.host for r in reg.rules.values() if r.terms.value in ("unknown", "prohibits_automation") and not r.override]
    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "window": {"hours": s.window, "open_now": s.in_window(now.astimezone())},
        "user_agent": s.user_agent,
        "sources": sources,
        "captures_total": {"hosts": len(captures), "fetches": sum(c["fetches"] for c in captures.values()), "bytes": sum(c["bytes"] for c in captures.values())},
        "candidates": {"files": len(candidate_files), "latest": candidate_files[-1] if candidate_files else None},
        "listings": writer.counts() if writer else {"latest": 0, "note": f"no listings directory at {s.listings_dir}"},
        "fx": {"source": s.fx_source, "date": fx.date.isoformat() if fx else None, "stale": fx.is_stale(now.date()) if fx else None, "currencies": len(fx.rates) if fx else 0},
        "paid_sources": paid,
        "paid_calls": paid_calls(s.status_dir),
        "gated": gated.status(),
        "refused_hosts": unknown_terms,
    }


def render(report: dict) -> str:
    lines = [f"Rotorforge acquisition status  {report['generated_at']}   window {report['window']['hours']} ({'open' if report['window']['open_now'] else 'closed'})", ""]
    lines.append(f"{'source':<20} {'kind':<13} {'status':<12} {'frontier':<40} due  blocked")
    for r in report["sources"]:
        fc = r["frontier"]
        fs = f"{fc['total']} urls: {fc['fetched']} fetched, {fc['discovered']} new, {fc['blocked']} blocked, {fc['gone']} gone" if fc else "-"
        lines.append(f"{r['source']:<20} {r['kind'] or '-':<13} {r['status']:<12} {fs:<40} {r['due_now']:<4} {len(r['blocked_urls'])}")
    c = report["captures_total"]
    lines += ["", f"captures: {c['fetches']} fetches on {c['hosts']} hosts, {c['bytes'] / 1e6:.1f} MB; candidate files: {report['candidates']['files']} (latest {report['candidates']['latest']})"]
    lst = report["listings"]
    lines.append(f"listings: {lst.get('latest', 0)} latest, {lst.get('stale', 0)} stale, {lst.get('unmatched', 0)} unmatched lines, {lst.get('unpriced', 0)} unpriced, {lst.get('gone', 0)} gone")
    fx = report["fx"]
    lines.append(f"fx: {fx['source']} {fx['date'] or 'never fetched'}{' (stale)' if fx['stale'] else ''}, {fx['currencies']} currencies")
    lines.append("paid sources: " + ("; ".join(f"{p['host']} [{p['cost']}: {p['cost_note'] or 'see SOURCES.md'}]" for p in report["paid_sources"]) or "none"))
    calls = report["paid_calls"]
    lines.append(f"paid calls logged: {sum(int(x.get('calls', 0)) for x in calls)} (${sum(float(x.get('cost_usd', 0) or 0) for x in calls):.2f})")
    lines.append("refused until the owner acts (unknown / prohibiting terms): " + (", ".join(report["refused_hosts"]) or "none"))
    g = report["gated"]
    lines.append("gated: " + "; ".join(f"{k}: {'unlocked' if v.get('unlocked') else 'locked'}" for k, v in g.items()) if isinstance(g, dict) else f"gated: {g}")
    return "\n".join(lines)
