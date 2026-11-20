"""The access and cost register, enforced before any fetch (CAT-024; the decisions are in docs/SOURCES.md and docs/ACQUISITION.md).

`catalog_data/access_register.json` holds one row per publisher host: what its terms say about
automated access, the cost class, the robots verdict, the route, and the owner's recorded override
when one exists. A host without a row, or with terms `unknown` or `prohibits_automation` and no
override, is refused: the ingest CLI stops and says which row to add. Nothing here fetches.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from ..schema.provenance import AccessRoute, CostClass, Licence, PublisherClass, RobotsState, Source, Terms

DEFAULT_REGISTER = Path(__file__).resolve().parents[2] / "catalog_data" / "access_register.json"


class AccessDenied(RuntimeError):
    """The register does not allow fetching this host (yet)."""


@dataclass
class AccessRule:
    host: str
    publisher: str
    publisher_class: str
    terms: Terms = Terms.UNKNOWN
    cost: CostClass = CostClass.FREE
    cost_note: str | None = None
    robots: RobotsState | None = None
    access: AccessRoute | None = None
    licence: Licence = Licence.UNKNOWN
    override: dict | None = None  # {"by", "date", "reason"} — the owner's recorded exception
    note: str | None = None
    read_on: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def allowed(self) -> bool:
        if self.override:
            return True
        return self.terms in (Terms.PERMITS, Terms.SILENT, Terms.API_ONLY)

    def why_not(self) -> str:
        if self.terms == Terms.UNKNOWN:
            return f"{self.host}: terms not read yet (register row says 'unknown'); read them, set terms, or record an owner override"
        if self.terms == Terms.PROHIBITS_AUTOMATION:
            return f"{self.host}: terms prohibit automated access; use the API or paid route in docs/SOURCES.md, or record an owner override"
        return f"{self.host}: not allowed by the register"


def _host(url: str) -> str:
    """The register's key for a URL: its host name in lower case without a leading 'www.', never the user info or the port."""
    h = urlparse(url).hostname or ""
    return h.removeprefix("www.")


def load_register(path: str | Path | None = None) -> dict[str, AccessRule]:
    p = Path(path) if path else DEFAULT_REGISTER
    if not p.exists():
        return {}
    data = json.loads(p.read_text())
    rows = data["hosts"] if isinstance(data, dict) and "hosts" in data else data
    out: dict[str, AccessRule] = {}
    for row in rows:
        r = dict(row)
        host = _host("https://" + r.pop("host"))
        known = {"publisher", "publisher_class", "terms", "cost", "cost_note", "robots", "access", "licence", "override", "note", "read_on"}
        rule = AccessRule(host=host, publisher=r.pop("publisher"), publisher_class=r.pop("publisher_class"),
                          terms=Terms(r.pop("terms", "unknown")), cost=CostClass(r.pop("cost", "free")), cost_note=r.pop("cost_note", None),
                          robots=RobotsState(r["robots"]) if r.get("robots") else None, access=AccessRoute(r["access"]) if r.get("access") else None,
                          licence=Licence(r.pop("licence", "unknown")), override=r.pop("override", None), note=r.pop("note", None), read_on=r.pop("read_on", None))
        rule.extra = {k: v for k, v in r.items() if k not in known}
        out[host] = rule
    return out


def rule_for_url(url: str, register: dict[str, AccessRule]) -> AccessRule | None:
    """The register row that covers `url`'s host: its own row, else the nearest parent domain's (a subdomain inherits its parent's
    row; cdn.shopify.com has one of its own, a CDN is not a publisher); None when no row covers it. No access verdict is given."""
    host = _host(url)
    rule = register.get(host)
    if rule is None:
        parts = host.split(".")
        for i in range(1, len(parts) - 1):
            rule = register.get(".".join(parts[i:]))
            if rule is not None:
                break
    return rule


def licence_from_register(src: Source, register: dict[str, AccessRule]) -> Licence:
    """The licence a source carries once a catalogue registers it (SCR-048): the licence of the register row that covers its URL, read
    at registration (promote, the ingest upload, the service's merge of its database sources at startup), so a licence a candidates file
    or the database kept from an older row never outlives that row. A row that reads unknown, or no row at all, gives unknown, with one
    exception: a source filed as private_use stays private_use, because unknown would let it ship in a public Rotorforge (the licence
    audit flags private use only) and only a row that grants may lift a restriction. KRC's own measurement keeps the licence it was filed
    with, KRC's own to give: publisher class measured_inhouse and a file URL that names no host at all, as `ingest measured` files a
    thrust-stand run (file:///<path>). A source of that class on a web host, or at a file URL that names any host (a publisher's, one
    no row covers, localhost, a user name), is not shown to be KRC's own file and takes its row's licence like any other: unknown
    where no row covers it. Assumes the register is the one in force."""
    rule = rule_for_url(src.url, register)
    parts = urlparse(src.url)
    if src.publisher_class is PublisherClass.MEASURED_INHOUSE and parts.scheme == "file" and parts.netloc == "":
        return src.licence
    if rule is not None and rule.licence is not Licence.UNKNOWN:
        return rule.licence
    return Licence.PRIVATE_USE if src.licence is Licence.PRIVATE_USE else Licence.UNKNOWN


def with_register_licence(src: Source, register: dict[str, AccessRule]) -> Source:
    """`src` itself when it already carries its register licence (`licence_from_register`), else a copy that carries it."""
    licence = licence_from_register(src, register)
    return src if licence is src.licence else src.model_copy(update={"licence": licence})


def check_access(url: str, register: dict[str, AccessRule] | None = None) -> AccessRule:
    """The rule that allows fetching `url`, or AccessDenied with the exact thing to do."""
    reg = register if register is not None else load_register()
    host = _host(url)
    rule = rule_for_url(url, reg)
    if rule is None:
        raise AccessDenied(f"{host}: no row in the access register ({DEFAULT_REGISTER.name}); read the publisher's terms and robots.txt, then add the row (docs/SOURCES.md)")
    if not rule.allowed:
        raise AccessDenied(rule.why_not())
    return rule
