"""Discovery (SCR-009, SCR-011): sitemaps (indexes, gzip) → platform JSON → category pagination through the browser when
neither exists. Finds URLs, filters them with the adapter's `is_product_url`, and files them in the frontier with a kind."""
from __future__ import annotations

import gzip
import re
from collections.abc import Callable, Iterable
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET

from .browser import BrowserSession
from .frontier import Frontier

SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def parse_sitemap(content: bytes) -> tuple[list[str], list[str]]:
    """(page URLs, child sitemap URLs) from a sitemap or sitemap index; gzip bodies are unpacked."""
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return [], []
    tag = root.tag.replace(SITEMAP_NS, "")
    locs = [el.text.strip() for el in root.iter(f"{SITEMAP_NS}loc") if el.text] or [el.text.strip() for el in root.iter("loc") if el.text]
    if tag == "sitemapindex":
        return [], locs
    return locs, []


def kind_for_url(url: str) -> str:
    path = urlsplit(url).path.lower()
    if path.endswith(".pdf"):
        return "pdf"
    if path.endswith((".png", ".jpg", ".jpeg", ".webp")):
        return "image"
    if path.endswith(".dat"):
        return "dat"
    if path.endswith(".json") or "/products.json" in path:
        return "json"
    return "product"


def discover_sitemaps(root_url: str, fetch: Callable[[str], bytes | None], seeds: Iterable[str] = (), max_sitemaps: int = 50) -> list[str]:
    """Walk from robots' Sitemap: lines (seeds) and /sitemap.xml through indexes; returns every page URL found. `fetch(url)` returns
    the body or None (not found, disallowed)."""
    base = f"{urlsplit(root_url).scheme}://{urlsplit(root_url).netloc}"
    queue = list(dict.fromkeys(list(seeds) + [urljoin(base, "/sitemap.xml")]))
    seen: set[str] = set()
    urls: list[str] = []
    while queue and len(seen) < max_sitemaps:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        body = fetch(sm)
        if not body:
            continue
        pages, children = parse_sitemap(body)
        urls.extend(pages)
        queue.extend(c for c in children if c not in seen)
    return list(dict.fromkeys(urls))


def file_urls(frontier: Frontier, urls: Iterable[str], is_product_url: Callable[[str], bool], parent: str | None = None,
              meta_for: Callable[[str], dict] | None = None) -> int:
    """Add product URLs (and linked files) to the frontier; returns how many were new. `meta_for(url)` supplies what the adapter can
    name from the URL alone (category, MPN), so a sitemap-discovered page is not held later for want of them."""
    before = len(frontier.records)
    for u in urls:
        kind = kind_for_url(u)
        if kind == "product" and not is_product_url(u):
            continue
        frontier.add(u, kind, parent_url=parent, meta=meta_for(u) if meta_for else None)
    return len(frontier.records) - before


_HREF = re.compile(r'href=["\']([^"\'#]+)["\']', re.I)


def links(html: str, base: str) -> list[str]:
    return list(dict.fromkeys(urljoin(base, m.group(1)) for m in _HREF.finditer(html)))


def paginate(seed: str, browser: BrowserSession, is_product_url: Callable[[str], bool], next_page: Callable[[str, str, int], str | None], max_pages: int = 50) -> list[str]:
    """Category pagination through the browser (SCR-011): `next_page(html, current_url, page_index) -> next url or None` is the adapter's
    pager rule; stops at the last page, on a repeated URL, or at `max_pages`."""
    found: list[str] = []
    seen_pages: set[str] = set()
    url: str | None = seed
    i = 0
    while url and url not in seen_pages and i < max_pages:
        seen_pages.add(url)
        page = browser.get(url)
        for u in links(page.html, page.final_url):
            if is_product_url(u) and u not in found:
                found.append(u)
        i += 1
        url = next_page(page.html, page.final_url, i)
    return found


def linked_files(html: str, base: str, exts: tuple[str, ...] = (".pdf", ".dat", ".png", ".jpg", ".jpeg", ".webp")) -> list[str]:
    """Datasheet PDFs, thrust-table images and .dat files linked from a product page (SCR-018)."""
    out = []
    for u in links(html, base):
        path = urlsplit(u).path.lower()
        if path.endswith(exts):
            out.append(u)
    for m in re.finditer(r'(?:src|data-src|data-zoom-image)=["\']([^"\'?]+\.(?:png|jpe?g|webp)(?:\?[^"\']*)?)["\']', html, re.I):
        u = urljoin(base, m.group(1))  # a query string (CDN processing parameters) does not hide an image
        if u not in out and urlsplit(u).path.lower().endswith(exts):
            out.append(u)
    return out
