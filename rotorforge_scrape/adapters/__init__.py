"""The adapter registry (SCR-012): every source adapter by name, lookups by host and URL, and the pacing class of a host
(a host that is both a manufacturer site and a store is paced as a store, the stricter class)."""
from __future__ import annotations

from .base import SourceAdapter, host_key

REGISTRY: dict[str, SourceAdapter] = {}


def register(adapter: SourceAdapter) -> SourceAdapter:
    REGISTRY[adapter.name] = adapter
    return adapter


def adapters(kind: str | None = None, status: str | None = None) -> list[SourceAdapter]:
    return [a for a in REGISTRY.values() if (kind is None or a.kind == kind) and (status is None or a.status == status)]


def adapters_for_host(host_or_url: str) -> list[SourceAdapter]:
    h = host_key(host_or_url)
    return [a for a in REGISTRY.values() if any(h == x or h.endswith("." + x) for x in a.hosts + a.file_hosts)]


def adapter_for_url(url: str, kind: str | None = None) -> SourceAdapter | None:
    for a in adapters_for_host(url):
        if (kind is None or a.kind == kind) and (a.is_product_url(url) or any(url.startswith(s) for s in a.seeds)):
            return a
    for a in adapters_for_host(url):
        if kind is None or a.kind == kind:
            return a
    return None


def host_class_of(host: str) -> str:
    """The pacing class of a host: a store's where a store adapter may request it, else a database's, else a manufacturer's. A
    store that only reads the pages already saved (`capture_hosts` and no seeds, SCR-066) makes no request, so it leaves the
    host's class to the adapters that do."""
    kinds = {a.kind for a in adapters_for_host(host) if not (a.kind == "store" and getattr(a, "capture_hosts", ()) and not a.seeds)}
    if "store" in kinds:
        return "store"
    if "database" in kinds:
        return "database"
    return "manufacturer"


def load_builtin() -> None:
    """Import the adapter modules so they register themselves (idempotent)."""
    from . import databases, manufacturers, stores  # noqa: F401


load_builtin()

__all__ = ["REGISTRY", "SourceAdapter", "adapter_for_url", "adapters", "adapters_for_host", "host_class_of", "register"]
