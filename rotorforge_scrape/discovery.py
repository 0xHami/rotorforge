"""Discovery (SCR-009, SCR-011): sitemaps (indexes, gzip) → platform JSON → category pagination through the browser when
neither exists. Finds URLs, filters them with the adapter's `is_product_url`, and files them in the frontier with a kind.
Relative links resolve against the document's `<base href>` when it declares one (SCR-041); links and sitemap URLs are filed
without their fragment (SCR-047)."""
from __future__ import annotations

import gzip
import re
from collections.abc import Callable, Iterable
from html import unescape
from urllib.parse import urldefrag, urljoin, urlsplit
from xml.etree import ElementTree as ET

from .browser import BrowserSession, FakeBrowser, Gate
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
    """Walk the seeds (the adapter's sitemap, robots' Sitemap: lines) and every child of their indexes, in that order; returns every
    page URL found. The conventional /sitemap.xml is asked only when no seed gave a sitemap, and then last: a guessed URL never
    spends a request before the advertised sitemaps are read, and an answer that stops the host (a 403, a challenge) cannot cost
    the children their turn (SCR-043). `fetch(url)` returns the body or None (not found, disallowed, blocked)."""
    base = f"{urlsplit(root_url).scheme}://{urlsplit(root_url).netloc}"
    guess = urljoin(base, "/sitemap.xml")
    queue = list(dict.fromkeys(seeds)) or [guess]
    seen: set[str] = set()
    urls: list[str] = []
    found_sitemap = False
    while len(seen) < max_sitemaps:
        if not queue:
            if found_sitemap or guess in seen:
                break
            queue.append(guess)
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        body = fetch(sm)
        if not body:
            continue
        pages, children = parse_sitemap(body)
        found_sitemap = found_sitemap or bool(pages or children)
        urls.extend(pages)
        queue.extend(c for c in children if c not in seen)
    return list(dict.fromkeys(urls))


def file_urls(frontier: Frontier, urls: Iterable[str], is_product_url: Callable[[str], bool], parent: str | None = None,
              meta_for: Callable[[str], dict] | None = None) -> int:
    """Add product URLs (and linked files) to the frontier; returns how many were new. `meta_for(url)` supplies what the adapter can
    name from the URL alone (category, MPN), so a sitemap-discovered page is not held later for want of them. A URL is filed without
    its fragment, which never reaches the server: '<page>#specs' and '<page>' are one record (SCR-047)."""
    before = len(frontier.records)
    for listed in urls:
        u = urldefrag(listed).url
        kind = kind_for_url(u)
        if kind == "product" and not is_product_url(u):
            continue
        frontier.add(u, kind, parent_url=parent, meta=meta_for(u) if meta_for else None)
    return len(frontier.records) - before


_HREF = re.compile(r'href=["\']([^"\']+)["\']', re.I)
_BASE = re.compile(r"""<base\b[^>]*?\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.I)


def document_base(html: str, page_url: str) -> str:
    """The URL a page's relative links resolve against (SCR-041): the first `<base href>`, itself resolved against the page URL as a
    browser does, when that gives an http(s) URL; otherwise the page URL. T-Motor's store declares the site root as its base and
    links products as 'product/<slug>.html' from category pages under /categorys/."""
    m = _BASE.search(html)
    if m:
        href = unescape(next(g for g in m.groups() if g is not None)).strip()
        if href:
            base = urljoin(page_url, href)
            if urlsplit(base).scheme in ("http", "https"):
                return base
    return page_url


def links(html: str, base: str) -> list[str]:
    """Every href in the page, resolved against `document_base(html, base)`, without its fragment: a fragment never reaches the
    server, so '/products/<h>#reviews' is the page '/products/<h>' (SCR-047). An href that is only a fragment ('#top') points into
    the page itself and is left out; the white space around a value is not part of it, as in a browser. `base` is the page URL."""
    root = document_base(html, base)
    hrefs = (m.group(1).strip() for m in _HREF.finditer(html))
    return list(dict.fromkeys(urldefrag(urljoin(root, h)).url for h in hrefs if h and not h.startswith("#")))


def paginate(seed: str, browser: BrowserSession, is_product_url: Callable[[str], bool], next_page: Callable[[str, str, int], str | None], max_pages: int = 50,
             gate: Gate | None = None) -> list[str]:
    """Category pagination through the browser (SCR-011): `next_page(html, current_url, page_index) -> next url or None` is the adapter's
    pager rule; stops at the last page, on a repeated URL, or at `max_pages`. `gate(url)`, the fetcher's checks (register, robots or
    the row's override, pacing; `HttpFetcher.gate`), runs before each page is requested and goes to the browser for every navigation
    after it (SCR-049); a refusal propagates. A session that reaches the network is driven only with a gate: without one, only a
    FakeBrowser of saved pages."""
    if gate is None and not isinstance(browser, FakeBrowser):
        raise ValueError(f"paginate drives {getattr(browser, 'name', type(browser).__name__)} only through the fetcher's checks: pass gate=")
    found: list[str] = []
    seen_pages: set[str] = set()
    url: str | None = seed
    i = 0
    while url and url not in seen_pages and i < max_pages:
        seen_pages.add(url)
        if gate is not None:
            gate(url)
        page = browser.get(url, gate=gate)
        for u in links(page.html, page.final_url):
            if is_product_url(u) and u not in found:
                found.append(u)
        i += 1
        url = next_page(page.html, page.final_url, i)
    return found


_MD_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")  # a Markdown link or image target: [datasheet](/files/6c.pdf "title")


def linked_files(html: str, base: str, exts: tuple[str, ...] = (".pdf", ".dat", ".png", ".jpg", ".jpeg", ".webp"), markdown: bool = False) -> list[str]:
    """Datasheet PDFs, thrust-table images and .dat files linked from a product page (SCR-018); `base` is the page URL and relative
    paths resolve against the document's `<base href>` when it declares one. Markdown link targets ('[datasheet](/files/6c.pdf)') are
    read only when the caller says the document is Markdown (`markdown=True`, a GitBook `<path>.md` page), resolved against the page
    URL and without their fragment, as `links` gives an href (SCR-047), after its HTML links; an HTML page gives its HTML links and
    image sources alone, whatever text it carries."""
    root = document_base(html, base)
    md_targets = [urldefrag(urljoin(base, m.group(1))).url for m in _MD_LINK.finditer(html)] if markdown else []
    out = []
    for u in dict.fromkeys(links(html, base) + md_targets):
        path = urlsplit(u).path.lower()
        if path.endswith(exts):
            out.append(u)
    for m in re.finditer(r'(?:src|data-src|data-zoom-image)=["\']([^"\'?]+\.(?:png|jpe?g|webp)(?:\?[^"\']*)?)["\']', html, re.I):
        u = urljoin(root, m.group(1))  # a query string (CDN processing parameters) does not hide an image
        if u not in out and urlsplit(u).path.lower().endswith(exts):
            out.append(u)
    return out
