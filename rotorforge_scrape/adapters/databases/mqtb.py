"""miniquadtestbench (SCR-038): independent bench tests of mini-quad motors, a thrust, current, power and RPM table per propeller.

Free and ungated. The site's robots.txt asks for a 10 second crawl delay (`Crawl-delay: 10` for every agent, read 2026-10-10 and
again 2026-11-07), which the pacer takes from robots.txt itself, and its pages carry a copyright notice only (terms `silent`,
read 2026-10-10): reading its public test pages at that pace is ordinary use (owner's ruling 2026-11-06, DECISIONS.md §7,
docs/ACQUISITION.md).

The route: the motors index (`/motors/`, the seed) lists ten motor test pages per page and links the next index page (its '>>'
control; `pager`), so discovery walks every index page and files each test page (`index_entries`) with the index's title and
its 'KV - Weight - Stator' line. A test page (`/<slug>.html`) holds no table of its own: it links its "Full Results" page,
`/assets/components/motordata/motorinfo.php?uid=<n>` (`linked_pages`), which the spec refresh files under the test page's name
and the next refresh reads. `parse_many` hands a full-results page to the engine's `mqtb_html.motor_candidate`: one motor
record with one thrust table per propeller, publisher class professional_database, derivation parsed_html, the page as source,
the brand only when the page's name begins with the brand of a registered manufacturer adapter (else held with the reason). A
test page whose results sit elsewhere (older tests link a Google spreadsheet) or that is a dyno test (a script-drawn chart of
torque and thrust against RPM, with no voltage or current) yields a held record naming why; a test page that links its full
results page yields nothing itself. The tables also feed the propulsion validation (`mqtb_html.validation_cases`,
`rotorforge_engine.physics.validation.residual_report`).
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX
from rotorforge_engine.catalog.ingest.mqtb_html import PUBLISHER, RESULTS_URL, TITLE_PREFIX, motor_candidate
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from ...discovery import document_base, links
from .. import REGISTRY, register
from ..base import SourceAdapter, page_text

HOST = "miniquadtestbench.com"
SITE = f"https://www.{HOST}/"
INDEX = f"{SITE}motors/"
CRAWL_DELAY_S = 10.0  # robots.txt 'Crawl-delay: 10' (read 2026-10-10 and 2026-11-07); the pacer reads it from robots.txt
TEST_PAGE = r"^https?://(?:www\.)?miniquadtestbench\.com/[a-z0-9][a-z0-9.\-]*\.html$"
RESULTS_PAGE = RESULTS_URL.pattern
SITE_TITLE = "Mini Quad Test Bench - "
DYNO_CHART = "/assets/dyno/dyno_results/"


def _soup(html: str) -> Any:
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "lxml")


def maker_brands() -> list[str]:
    """The brands the registered manufacturer adapters read: a full-results page's motor name must begin with one of them for its
    record to name a brand (`mqtb_html.motor_identity`)."""
    return sorted({a.brand for a in REGISTRY.values() if a.kind == "manufacturer" and a.brand})


class MQTBAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "motor"

    def mpn_of(self, title, sku=None, handle=None):
        """The motor's name as a title prints it, upper-cased: the index or test page's title ('Five33 Headsup 2207 1950KV') or a
        full-results page's ('MQTB - Motor Data: Five33 Headsup 2207 1950kv'). A frontier label only: the record's brand and MPN come
        from the full-results page itself. A URL names none."""
        if not title:
            return None
        name = page_text(title.removeprefix(TITLE_PREFIX).removeprefix(SITE_TITLE)) or ""
        return name.upper() or None

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """A motors index page -> one record per motor test page it lists (a post's title link), with the title and the post's
        'KV - Weight - Stator' line as the index prints them. Links resolve against the page's `<base href>`, else against `base`, the
        URL that served the page (the seed when None); `index_page` is the seed."""
        root = document_base(body, base or seed)
        out: list[tuple[str, dict]] = []
        for post in _soup(body).select("div.post"):
            a = post.select_one("h2.title a[href]")
            if a is None:
                continue
            url = urljoin(root, a["href"])
            if not self.is_product_url(url):
                continue
            title = page_text(a.get_text(" ")) or ""
            line = post.select_one(".subtext")
            out.append((url, {"category": "motor", "mpn": self.mpn_of(title), "title": title, "index_page": seed,
                              "index_line": page_text(line.get_text(" ")) if line is not None else None}))
        return out

    def pager(self, html: str, url: str, page_index: int) -> str | None:
        """The next motors index page: the page list's '>>' control ('motors/?page=2' on the first page); None on the last page."""
        root = document_base(html, url)
        for li in _soup(html).select("ul.pageList li.control"):
            a = li.find("a", href=True)
            if a is not None and a.get_text(strip=True) == ">>":
                return urljoin(root, a["href"])
        return None

    def linked_pages(self, html: str, url: str) -> list[str]:
        """The full-results pages a motor test page links on this site (`motorinfo.php?uid=<n>`), in page order."""
        return [u for u in links(html, url) if RESULTS_URL.match(u)]

    def held_reason(self, html: str, url: str) -> str:
        """Why a motor test page that links no full-results page on this site files nothing: its 'Full Results' link points to
        another host, or it is a dyno test page, or it links no results at all."""
        soup = _soup(html)
        root = document_base(html, url)
        for a in soup.find_all("a", href=True):
            if "full results" in a.get_text(" ").lower():
                target = urljoin(root, a["href"])
                if not urlsplit(target).netloc.lower().endswith(HOST):
                    return f"the test page links its full results on {urlsplit(target).netloc} ({target}), not on {HOST}; nothing is filed from it"
        frame = next((f["src"] for f in soup.find_all("iframe", src=True) if DYNO_CHART in f["src"]), None)
        if frame:
            return (f"a dyno test page: its chart ({urljoin(root, frame)}) draws torque and thrust against RPM with no voltage or current; "
                    "the reader files bench tables of thrust, current, power and RPM")
        return "the test page links no full results page"

    def parse_many(self, cap: RawCapture, content: bytes, category: str, mpn: str | None, name: str | None = None) -> list[CandidateRecord]:
        """A full-results page -> its motor record (`mqtb_html.motor_candidate`, the brands of `maker_brands`); a motor test page that
        links one -> nothing (the full-results page carries the record); any other test page -> one held record naming why."""
        html = content.decode("utf-8", "replace")
        if RESULTS_URL.match(cap.url):
            m = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
            src = make_source(cap.url, self.publisher, self.publisher_class, self.licence, title=page_text(m.group(1)) if m else None, retrieved_at=cap.fetched_at)
            return [motor_candidate(cap.url, html, src, cap, maker_brands())]
        if self.linked_pages(html, cap.url):
            return []
        return [CandidateRecord(category="motor", brand="", mpn=mpn or "", name=name or "", capture=cap, notes=[HELD_PREFIX + self.held_reason(html, cap.url)])]


MQTB = register(MQTBAdapter(
    name="mqtb", hosts=(HOST,), publisher=PUBLISHER, kind="database", publisher_class=PublisherClass.PRO_DATABASE, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(INDEX,), product_url_patterns=(TEST_PAGE, RESULTS_PAGE),
    status="built",
    note="terms silent (copyright notice only, read 2026-10-10), robots Crawl-delay 10 honoured; no permission gate (owner's ruling 2026-11-06); the motors "
         "index pages -> each motor test page -> its full results page, one thrust table per propeller (SCR-038)",
    extra={"site": SITE, "index": INDEX, "crawl_delay_s": CRAWL_DELAY_S, "cost": "free"}))
