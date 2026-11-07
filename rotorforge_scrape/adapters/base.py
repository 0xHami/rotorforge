"""The source adapter interface (SCR-012): one object per publisher that says what to fetch (seeds), what is a product URL,
how to find the category and the MPN, how pages are fetched (structured JSON, plain HTTP or the browser), and how to turn a
capture into candidate records or listing candidates. The framework (access, robots, pacing, capture, frontier) is never
bypassed: an adapter never opens a socket itself."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import ingest_capture
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from ..listings.shipping import ShippingRule

# product-type / title keywords → catalogue category (shared default; adapters override `category_of` when the site is clearer)
CATEGORY_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("flight controller", "flight_controller"), ("fc ", "flight_controller"), ("esc", "esc"), ("speed controller", "esc"),
    ("propeller", "propeller"), ("prop ", "propeller"), ("props", "propeller"), ("blade", "propeller"),
    ("motor", "motor"), ("battery", "battery"), ("lipo", "battery"), ("li-ion", "battery"), ("frame", "frame"), ("charger", "charger"),
    ("gps", "gps"), ("receiver", "receiver"), ("vtx", "vtx"), ("video transmitter", "vtx"), ("camera", "camera"), ("antenna", "antenna"),
)


def host_key(host_or_url: str) -> str:
    h = urlsplit(host_or_url).netloc.lower() if "://" in host_or_url else host_or_url.lower()
    return h.split(":")[0].removeprefix("www.")


def guess_category(*texts: str | None) -> str | None:
    blob = " ".join(t.lower() for t in texts if t) + " "
    for kw, cat in CATEGORY_KEYWORDS:
        if kw in blob:
            return cat
    return None


@dataclass
class SourceAdapter:
    name: str  # registry key: "kde", "apc", "kde_store"
    hosts: tuple[str, ...]  # publisher hosts (www. stripped); every one needs a register row before a fetch
    publisher: str
    kind: str  # manufacturer | store | database (the pacing class, docs/ACQUISITION.md)
    publisher_class: PublisherClass = PublisherClass.MANUFACTURER
    platform: str = "custom"  # shopify | woocommerce | magento | docs | custom
    licence: Licence = Licence.UNKNOWN
    route: AccessRoute = AccessRoute.HTTP  # how product pages are fetched; STRUCTURED means the platform JSON carries the data
    seeds: tuple[str, ...] = ()  # sitemaps, products.json, category or index pages
    file_hosts: tuple[str, ...] = ()  # where linked PDFs / images live (a CDN), each with its own register row
    product_url_patterns: tuple[str, ...] = (r"/products/",)
    brand: str | None = None  # manufacturer adapters: the brand as the catalogue spells it
    mpn_pattern: str | None = None  # regex with one group over titles / handles
    shipping: ShippingRule | None = None  # stores
    wait_for: str | None = None  # CSS selector the browser waits for (route BROWSER)
    status: str = "built"  # built | placeholder | gated
    note: str | None = None
    extra: dict = field(default_factory=dict)

    def claims(self, url: str) -> bool:
        h = host_key(url)
        return any(h == x or h.endswith("." + x) for x in self.hosts)

    def is_product_url(self, url: str) -> bool:
        return self.claims(url) and any(re.search(p, url) for p in self.product_url_patterns)

    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        return guess_category(product_type, title, " ".join(tags), url)

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        if self.mpn_pattern:
            for text in (title, handle, sku):
                if text:
                    m = re.search(self.mpn_pattern, text, re.I)
                    if m:
                        return (m.group(1) if m.groups() else m.group(0)).upper()
        return sku or None

    def pager(self, html: str, url: str, page_index: int) -> str | None:
        """Next category page for browser pagination (SCR-011); None = single page."""
        return None

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """A capture → one candidate record through the engine's parsers (HTML tables, PDF, .dat)."""
        return ingest_capture(cap, content, category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, name)

    def describe(self) -> dict:
        return {"name": self.name, "hosts": list(self.hosts), "publisher": self.publisher, "kind": self.kind, "platform": self.platform, "route": self.route.value,
                "seeds": list(self.seeds), "status": self.status, "note": self.note}
