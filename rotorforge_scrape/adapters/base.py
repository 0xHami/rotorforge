"""The source adapter interface (SCR-012): one object per publisher that says what to fetch (seeds), what is a product URL,
how to find the category and the MPN, how pages are fetched (structured JSON, plain HTTP or the browser), and how to turn a
capture into candidate records or listing candidates. The framework (access, robots, pacing, capture, frontier) is never
bypassed: an adapter never opens a socket itself."""
from __future__ import annotations

import html as htmllib
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import ingest_capture
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from ..listings.shipping import ShippingRule
from ..platforms import jsonld_products, opengraph

# product-type / title / URL-path keywords → catalogue category (shared default; adapters override `category_of` when the site is
# clearer); a URL's host never takes part (`SourceAdapter.url_text`, SCR-052)
CATEGORY_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("flight controller", "flight_controller"), ("fc ", "flight_controller"), ("esc", "esc"), ("speed controller", "esc"),
    ("propeller", "propeller"), ("prop ", "propeller"), ("props", "propeller"), ("blade", "propeller"),
    ("motor", "motor"), ("battery", "battery"), ("lipo", "battery"), ("li-ion", "battery"), ("frame", "frame"), ("charger", "charger"),
    ("gps", "gps"), ("receiver", "receiver"), ("vtx", "vtx"), ("video transmitter", "vtx"), ("camera", "camera"), ("antenna", "antenna"),
)


def host_key(host_or_url: str) -> str:
    """A URL's host name, or a bare host, in lower case without a leading 'www.': never the user info or the port."""
    h = (urlsplit(host_or_url).hostname or "") if "://" in host_or_url else host_or_url.lower().split(":")[0]
    return h.removeprefix("www.")


def guess_category(*texts: str | None) -> str | None:
    blob = " ".join(t.lower() for t in texts if t) + " "
    for kw, cat in CATEGORY_KEYWORDS:
        if kw in blob:
            return cat
    return None


def url_path(text: str) -> str:
    """The path of a URL, a relative path or a bare handle, without its query and fragment: 'https://x.example/products/a-b?variant=1',
    '//x.example/products/a-b' and '/products/a-b#specs' give '/products/a-b', 'a-b?variant=1' gives 'a-b'. A full URL holds '://' or
    starts with '//' (protocol-relative: its first segment is the host, as urljoin reads it), so a host never comes back as part of
    a path (SCR-052); any other text is read as a path, so a ':' in a handle is never taken for a scheme."""
    return urlsplit(text).path if "://" in text or text.startswith("//") else re.split(r"[?#]", text, maxsplit=1)[0]


def url_handle(url_or_handle: str | None) -> str | None:
    """The handle a URL names its page by (SCR-047): the last segment of its path without the query, the fragment or a trailing
    slash ('https://shop.example/products/a-product?variant=1' gives 'a-product',
    '/speedybee-f7-v3/?setCurrencyId=1' gives 'speedybee-f7-v3'); a bare handle is itself without its query and fragment; None when
    nothing is left (a site root, '//store.tmotor.com/' among them, or '?portfolio=h743-slim', whose path is empty). Never the host."""
    if not url_or_handle:
        return None
    return url_path(url_or_handle).rstrip("/").rsplit("/", 1)[-1] or None


# ------------------------------------------------------------------ naming a page from the page (SCR-040)
_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.S | re.I)
_H1 = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")


def page_text(value: Any) -> str | None:
    """The visible text of an HTML fragment or a JSON-LD value (a string, a {"name": ...} object or a list of either): tags
    dropped, entities decoded, whitespace collapsed; None when nothing is left."""
    if isinstance(value, dict):
        return page_text(value.get("name"))
    if isinstance(value, list):
        return page_text(" ".join(t for t in (page_text(v) for v in value) if t))
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", " ", htmllib.unescape(_TAG.sub(" ", value))).strip()
    return text or None


def _key(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _types(obj: dict) -> list:
    t = obj.get("@type")
    return t if isinstance(t, list) else [t]


def page_product(html: str, url: str) -> dict:
    """The page's own JSON-LD Product: the one whose `url` or `@id` is the page, else the first Product, else the first
    ProductGroup; {} when the page carries none."""
    products = jsonld_products(html)
    plain = [p for p in products if "Product" in _types(p)]
    page = url.split("#")[0].rstrip("/")
    for p in plain:
        if any(isinstance(p.get(k), str) and p[k].split("#")[0].rstrip("/") == page for k in ("url", "@id")):
            return p
    return (plain or products or [{}])[0]


def brand_names(value: Any) -> list[str]:
    """The names a JSON-LD `brand` gives: a string, a Brand or Organization object, or a list of them."""
    if isinstance(value, list):
        return [n for v in value for n in brand_names(v)]
    name = page_text(value)
    return [name] if name else []


def same_brand(a: str, b: str) -> bool:
    """The same name with case, spacing and punctuation aside ('KDE Direct' and 'KDEDirect', 'T-Motor' and 'TMOTOR'); nothing looser."""
    return bool(_key(a)) and _key(a) == _key(b)


def _together(names: list[str]) -> str:
    """Field names as they read after 'from the': 'A', 'A and the B together', 'A, the B and the C together'."""
    if len(names) == 1:
        return names[0]
    return ", the ".join(names[:-1]) + " and the " + names[-1] + " together"


def _named_by(value: str, names: tuple[str, ...], texts: tuple[str | None, ...], rule: Callable[..., str | None]) -> str:
    """The page field that names `value`, which `rule` (the adapter's `category_of` or `mpn_of`, taking `texts` in that order)
    made from those fields: the first field, in that order, from which the rule makes the value alone; else the fields the
    value needs (those without which it does not come out), together. A field whose text merely contains the value is never
    credited unless the rule makes the value from it, so a rule that reads the URL or the sku and rewrites what it finds is
    credited to that field, not to the title being tried. The value came from the call with every field, so a call with
    fewer that raises counts as not making it (an adapter rule that needs a field it was not given)."""
    present = [i for i, text in enumerate(texts) if text]

    def makes(keep: set[int]) -> bool:
        try:
            return rule(*(text if i in keep else None for i, text in enumerate(texts))) == value
        except Exception:
            return False

    alone = next((i for i in present if makes({i})), None)
    if alone is not None:
        return names[alone]
    needed = [i for i in present if not makes(set(present) - {i})]
    return _together([names[i] for i in needed or present]) if present else "page"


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
        """The shared keyword guess (`guess_category`) over the product type, the title, the tags and the URL's words (`url_text`: its
        path and this adapter's handle, never its scheme, host or query, SCR-052). Adapters override it where the site is clearer."""
        return guess_category(product_type, title, " ".join(tags), self.url_text(url))

    def url_text(self, url: str | None) -> str | None:
        """The words of a URL a category rule may read (SCR-052): its path, plus the handle this adapter reads off the URL where
        that is not the path's last segment (`handle_from_url`: EMAX's '?motor=<slug>', Matek's '?portfolio=<slug>'). Never the
        scheme, the host, the rest of the query or the fragment, so the word 'motor' in store.tmotor.com or mad-motor.com names no
        part. 'https://store.tmotor.com/product/u-power-u5.html?x=1' and '//store.tmotor.com/product/u-power-u5.html' give
        '/product/u-power-u5.html'; a site root ('https://store.tmotor.com/', '//store.tmotor.com'), or a URL that leaves nothing,
        gives None. Assumes a full URL holds '://' or starts with '//' (`url_path`); other text is read as a path."""
        if not url or not url.strip():
            return None
        text = url.strip()
        path, handle = url_path(text), self.handle_from_url(text)  # both read a protocol-relative URL's path, never its host
        last = path.rstrip("/").rsplit("/", 1)[-1]
        words = [w for w in (path if path.strip("/") else None, handle if handle and handle != last else None) if w]
        return " ".join(words) or None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        if self.mpn_pattern:
            for text in (title, handle, sku):
                if text:
                    m = re.search(self.mpn_pattern, text, re.I)
                    if m:
                        return (m.group(1) if m.groups() else m.group(0)).upper()
        return sku or None

    def handle_from_url(self, url: str) -> str | None:
        """The handle this adapter's `mpn_of` reads off a page's URL, as discovery's sitemap and link routes and `name_from_page`
        hand it over (SCR-047): the last segment of the URL's path without its query or fragment (`url_handle`), so
        '/products/<h>?variant=1' gives '<h>', a site root ('//store.tmotor.com/' too) gives None, and no query, fragment or host
        reaches an MPN. An adapter whose pages name the product in the query reads it there instead (EMAX's directory pages,
        Matek's portfolio pages)."""
        return url_handle(url)

    def spec_url(self, url: str) -> str:
        """The URL that serves a page's specification. Most sites serve it at the page URL itself; a documentation site whose HTML is a
        client-side shell serves it elsewhere and overrides this (GitBook: the page's Markdown rendering at `<path>.md`)."""
        return url

    def pager(self, html: str, url: str, page_index: int) -> str | None:
        """The next page of an index or category page, `page_index` being how many pages were read so far: discovery reads it for
        an HTTP index seed (SCR-038) and the browser pagination for a category (SCR-011); None = the last page."""
        return None

    def name_from_page(self, html: str, url: str) -> dict:
        """The category and MPN a fetched product page states about itself (SCR-040), for a record whose frontier entry lacks one.

        Reads the page's JSON-LD Product (name, sku, mpn, brand, category), then `og:title`, `<title>` and the first `<h1>`, and
        hands each title in that order, with the page's statement of its kind (`page_kind`: the JSON-LD category unless the adapter
        reads it elsewhere), the JSON-LD mpn (else sku) and the URL's handle
        (`handle_from_url`: its last path segment without the query or fragment, unless the adapter reads the product's name in
        the query), to this adapter's own `category_of(url, product_type, title)` and `mpn_of(title, sku, handle)`: the first title with
        which a value comes out gives it. Returns {"title", "category", "mpn", "named_by", "held"}: a value nothing names stays
        None; `named_by` gives, for each value found, the page field from which the adapter's rule makes that value by itself
        (the first in the order handed over), or the fields together when it needs more than one; `title` is the first title
        with which a value came out, else the page's first title. A JSON-LD brand that is not this adapter's `brand` names
        nothing and puts the reason in `held`: another maker's page is never guessed into this one's catalogue. Assumes the
        HTML is the page itself and that `category_of` and `mpn_of` depend on their arguments only; the adapter's naming rules
        are the only rules."""
        ld = page_product(html, url)
        if self.brand:
            other = next((b for b in brand_names(ld.get("brand")) if not same_brand(b, self.brand)), None)
            if other:
                return {"title": page_text(ld.get("name")), "category": None, "mpn": None, "named_by": {},
                        "held": f"the page's JSON-LD brand {other!r} is not {self.brand!r}; capture saved, a human names the part"}
        kind_field, product_type = self.page_kind(html, url, ld)
        part_field, part_no = next(((f, v) for f, v in (("JSON-LD Product mpn", page_text(ld.get("mpn"))), ("JSON-LD Product sku", page_text(ld.get("sku")))) if v),
                                   ("JSON-LD Product sku", None))
        handle = self.handle_from_url(url)
        title_tag, h1 = _TITLE.search(html), _H1.search(html)
        titles: list[tuple[str, str | None]] = [
            (f, t) for f, t in (("JSON-LD Product name", page_text(ld.get("name"))), ("Open Graph title", page_text(opengraph(html).get("og:title"))),
                                ("page title", page_text(title_tag.group(1)) if title_tag else None), ("first heading", page_text(h1.group(1)) if h1 else None)) if t]
        category = mpn = title = None
        named_by: dict[str, str] = {}
        for field_name, text in titles or [("URL", None)]:
            if category is None:
                category = self.category_of(url, product_type, text)
                if category:
                    named_by["category"] = _named_by(category, (field_name, kind_field, "URL"), (text, product_type, url),
                                                     lambda t, pt, u: self.category_of(u, pt, t))
                    title = title or text
            if mpn is None:
                mpn = self.mpn_of(text, part_no, handle)
                if mpn:
                    named_by["mpn"] = _named_by(mpn, (field_name, part_field, "URL"), (text, part_no, handle), self.mpn_of)
                    title = title or text
            if category and mpn:
                break
        return {"title": title or (titles[0][1] if titles else None), "category": category, "mpn": mpn, "named_by": named_by, "held": None}

    def page_kind(self, html: str, url: str, product: dict) -> tuple[str, str | None]:
        """What kind of product the page says it is, handed to `category_of` as the product type by `name_from_page`, with the name
        of the page field it is read from: the JSON-LD Product's `category` (`product`, the page's own Product, `page_product`).
        An adapter whose site prints the kind elsewhere overrides it (HQProp: the breadcrumb's category links, SCR-060)."""
        return "JSON-LD Product category", page_text(product.get("category"))

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """A capture → one candidate record through the engine's parsers (HTML tables, PDF, .dat)."""
        return ingest_capture(cap, content, category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, name)

    def describe(self) -> dict:
        return {"name": self.name, "hosts": list(self.hosts), "publisher": self.publisher, "kind": self.kind, "platform": self.platform, "route": self.route.value,
                "seeds": list(self.seeds), "status": self.status, "note": self.note}
