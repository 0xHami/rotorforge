"""The access and cost register as the acquisition layer sees it (SCR-002).

The register itself lives in the engine (`rotorforge_engine.catalog.access`: `catalog_data/access_register.json`, one row
per publisher host with terms, cost, robots, route, licence and the owner's override). This module adds what a fetch run
needs on top: a paid-source flag for the status report, the rule that a `paid_*` source without a register row fails the
run, and the `robots_override` honoured when the owner recorded one.
"""
from __future__ import annotations

from pathlib import Path

from rotorforge_engine.catalog.access import DEFAULT_REGISTER, AccessDenied, AccessRule, check_access, load_register
from rotorforge_engine.schema.provenance import CostClass

PAID = {CostClass.ACCOUNT_REQUIRED, CostClass.MEMBERSHIP, CostClass.PAID_API, CostClass.PAID_DATA, CostClass.PAID_PROXY}


class Register:
    """The loaded register with the acquisition-side questions answered."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else DEFAULT_REGISTER
        self.rules: dict[str, AccessRule] = load_register(self.path)

    def check(self, url: str) -> AccessRule:
        return check_access(url, self.rules)

    def rule_for_host(self, host: str) -> AccessRule | None:
        host = host.lower()
        host = host[4:] if host.startswith("www.") else host
        if host in self.rules:
            return self.rules[host]
        parts = host.split(".")
        for i in range(1, len(parts) - 1):
            r = self.rules.get(".".join(parts[i:]))
            if r is not None:
                return r
        return None

    def cost_flag(self, url: str) -> str | None:
        """'<cost class>: <note>' for a source that costs anything, None for a free one (docs/ACQUISITION.md)."""
        rule = self.check(url)
        if rule.cost in PAID:
            return f"{rule.cost.value}: {rule.cost_note or 'see docs/SOURCES.md'}"
        return None

    def paid_rows(self) -> list[AccessRule]:
        return [r for r in self.rules.values() if r.cost in PAID]

    def robots_override(self, host: str) -> dict | None:
        """The owner's recorded robots exception for a host, if any (`robots_override` in the row's extra fields)."""
        rule = self.rule_for_host(host)
        if rule is None:
            return None
        return rule.extra.get("robots_override")

    def require_row_for_paid(self, source_cost: CostClass, host: str) -> None:
        """SCR-032: a paid source without a register row fails the run instead of quietly spending money."""
        if source_cost in PAID and self.rule_for_host(host) is None:
            raise AccessDenied(f"{host}: a {source_cost.value} source has no row in the access and cost register; add it to catalog_data/access_register.json and docs/SOURCES.md first")
