"""Holybro (SCR-013, CAT-031): the specification source is docs.holybro.com, a GitBook site. holybro.com, the Shopify store, prohibits
spidering (terms §12(i)) and is a listing-layer question (SCR-023, docs/SOURCES.md GAT-014); the documentation host publishes no terms
(silent) and its robots.txt allows everything. GitBook renders the document body client-side, so only the table of contents is in the
HTML and the engine's HTML parser reads nothing from a page (/autopilot/pixhawk-6c, 2026-10-10). Every page is also served as Markdown
at <path>.md, and llms.txt lists them all as a tree (a family page before its sub-pages): the Markdown route. Discovery reads llms.txt
(`index_entries`) and files each part's own page and its specification pages; a page that cannot become one part's record (a section
without a category, a page documenting several products) is filed with the reason and held after its capture is saved; `spec_url`
sends any page URL to its .md rendering; the engine's Markdown parser reads it (derivation parsed_markdown), and `parse_many` gives
one candidate per variant on a page that states fields per variant (the Pixhawk 6C's mass per case: 'Pixhawk 6C (Aluminum Case)' and
'Pixhawk 6C (Plastic Case)'); a datasheet such a page links is filed with the variants and read once per variant (`jobs.refresh_specs`,
`fetch.for_variants`). Live pass 2026-11-07: llms.txt (325 pages) and the Pixhawk 6C specification page through the
HttpFetcher (register row, robots, pacing), two GETs 7.5 s apart, captures e982d175… and 2c8fb069… under
catalog_data/raw/docs.holybro.com/; the sitemap index lists the same pages without the tree and is not a seed."""
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import ingest_variants
from rotorforge_engine.catalog.ingest.markdown_specs import page_body
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_path

SECTION_CATEGORY = {"autopilot": "flight_controller", "esc": "esc", "gps-and-rtk-system": "gps", "power-module-and-pdb": "pdb", "peripherals": "sensor"}
NO_CATEGORY = {("autopilot", "pixhawk-baseboards")}  # carrier boards in the autopilot section are no flight controllers: a human names them
# the pages that state a part's specification, below the part's own page
SPEC_PAGES = frozenset({"overview", "technical-specification", "technical-specifications", "specification", "specifications", "overview-and-specification",
                        "overview-and-specifications", "overview-and-technical-specification", "overview-and-spec", "dimension", "dimensions", "dimension-and-weight"})
# pages that are never a part of their own, whatever sits below them
LEAF_PAGES = SPEC_PAGES | {"ports", "pinout", "pinouts", "sample-wiring-diagram", "wiring-diagram", "system-diagram-and-pinout", "px4-and-ardupilot-guide",
                           "pwm-signal-voltage-mod", "supported-firmware", "firmware-support", "download", "downloads", "quick-start-guide", "setup", "firmware"}
NOT_PRODUCTS = ("company/", "welcome", "getting-started", "sitemap", "llms")  # path prefixes: company pages, the landing page, the indexes
# comparisons, how-to pages and LED meanings, read in llms.txt on 2026-11-07: pages that are no part
NOT_PRODUCT_PAGES = ("controller-comparison", "power-module-comparison", "build-in-magnetometer-comparison", "comparison-between-", "gps-led-and-buzzer",
                     "can-termination-resistance-software-toggle", "esc-3d-file-downloads", "current-sensor-scale", "am32-esc-reverse-motor-direction-instruction",
                     "how-to-flash-am32-firmware-to-holybro-blheli-escs", "motor-direction-setup-in-px4-and-ardupilot")
# parts whose title names one product while their pages document several, read in llms.txt on 2026-11-07 (the sub-page titles name them)
MULTI_PRODUCT_PAGES = {"standard-f9p-uart": "the F9P Rover Lite, F9P Helical and F9P Base",
                       "power-module": "the DroneCAN, analog, digital and PM07 power modules"}
_SEG = r"[a-z0-9+-]+(?:\.\d+)*"  # a GitBook slug: 'inav-vtx+-and-bluetooth-setup', 'px4-vision-dev-kit-v1.5'
_PAGE = re.compile(_SEG + r"$")
_ENTRY = re.compile(r"^\s*[-*]\s+\[(?P<title>[^\]]*)\]\((?P<url>[^)\s]+)\)", re.MULTILINE)  # '- [Pixhawk 6C](https://docs.holybro.com/autopilot/pixhawk-6c.md)'
_MODELS = re.compile(r"[a-z]*\d[\w.-]*\s*[/&]\s*[a-z]*\d", re.IGNORECASE)  # model designators joined by '/' or '&': 'M10/M9N', 'MS4525DO & MS5525DSO'
_SERIES = re.compile(r"\bseries\b", re.IGNORECASE)


def doc_segments(url_or_path: str) -> list[str]:
    """The path's segments of a URL or a path, without the query or the fragment (SCR-047) and without the '.md' of the Markdown
    rendering: '/autopilot/pixhawk-6c/technical-specification.md' and '/autopilot/pixhawk-6c/technical-specification?q=1#overview'
    give ['autopilot', 'pixhawk-6c', 'technical-specification']."""
    return [s for s in url_path(url_or_path).strip("/").removesuffix(".md").split("/") if s]


def several_products(title: str, slug: str) -> str | None:
    """What a part's page documents when that is several products, else None: its title joins model designators with '/' or '&'
    ('Standard M10/M9N/M8N GPS', 'MS4525DO & MS5525DSO I2C Airspeed Sensor') or names a series ('H-RTK ZED-F9P Series (RM3100
    Compass)'), or the part is one MULTI_PRODUCT_PAGES lists because its sub-pages name the products ('Standard F9P (UART)')."""
    if slug in MULTI_PRODUCT_PAGES:
        return MULTI_PRODUCT_PAGES[slug]
    if _SERIES.search(title) or _MODELS.search(title):
        return f"'{title}'"
    return None


def no_category_reason(part: tuple[str, ...]) -> str:
    """Why a filed page has no category, for the spec refresh's held list."""
    if tuple(part[:2]) in NO_CATEGORY:
        return "carrier boards in the autopilot section are no flight controllers: held for a human"
    if len(part) == 1:
        return "a page at the root of the site names no category: held for a human"
    return f"the {part[0]} section names no category: held for a human"


class HolybroDocsAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if not url:
            return None
        segs = doc_segments(url)
        if not segs or tuple(segs[:2]) in NO_CATEGORY:
            return None
        return SECTION_CATEGORY.get(segs[0])  # no keyword guessing on prose pages: 'esc' sits inside 'description'

    def mpn_of(self, title, sku=None, handle=None):
        for text in (handle, title):
            if text and "/" in text:
                segs = [s for s in doc_segments(text) if s not in LEAF_PAGES]
                if segs:
                    return segs[-1].upper()  # '/autopilot/pixhawk-6c/technical-specification' → PIXHAWK-6C; '/ubec.md' → UBEC
        if title:
            name = title.split("|")[0].strip()
            if name:
                return re.sub(r"\s+", "-", name).upper()
        return sku or None

    def spec_url(self, url: str) -> str:
        """A page's Markdown rendering: GitBook serves every page at <path>.md. The query and fragment are dropped (the .md endpoint
        with a query is GitBook's question interface, not the page). A URL that already ends in .md, the root, and files with an
        extension (llms.txt, sitemaps, PDFs) are returned as given, and so is a URL on another host."""
        parts = urlsplit(url)
        path = parts.path.rstrip("/")
        last = path.rsplit("/", 1)[-1]
        if not self.claims(url) or not last or last.endswith(".md") or not _PAGE.match(last):
            return url
        return urlunsplit((parts.scheme, parts.netloc, path + ".md", "", ""))

    def parse_many(self, cap: RawCapture, content: bytes, category: str, mpn: str | None, name: str | None = None) -> list[CandidateRecord]:
        """A page's candidates: one per variant when the page states fields per variant ('Weight (Aluminum Case): 59.3g', 'Weight
        (Plastic Case): 34.6g' give 'PIXHAWK-6C (Aluminum Case)' and 'PIXHAWK-6C (Plastic Case)', every other field shared), else the
        one record `parse_specs` gives (`fetch.ingest_variants`)."""
        if mpn is None:
            raise ValueError(f"{cap.url}: no MPN; the spec refresh holds such a page before parsing it")
        return ingest_variants(cap, content, category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, name)

    def index_entries(self, text: str, url: str, base: str | None = None) -> list[tuple[str, dict]]:
        """llms.txt → [(page .md URL, meta)] for the pages that state a part's specification, in llms.txt order. llms.txt lists every page
        as '- [title](https://docs.holybro.com/<path>.md)' with a family page before its sub-pages, so the paths are the documentation
        tree. A part's own page sits directly under a section heading or at the root, or, nested deeper, has a specification page
        below it (SPEC_PAGES: 'Kakute H7 v2' has an overview); a page in LEAF_PAGES never is one, and neither is a how-to or ports page
        whose sub-pages are downloads or set-up notes ('Multiple Point to Point Setup with Sik Radio', 'Pixhawk Baseboard v2 Ports').
        Every other page belongs to the nearest part above it ('/autopilot/pixhawk-6x/dimensions/rev-8-current' to the Pixhawk 6X).
        A part whose sub-pages include parts is a family page ('Kakute H7 (v1/v2/Mini)'): neither it nor its own pages are filed. Filed
        are each part's own page and its SPEC_PAGES; how-to, wiring, firmware and download pages are not.
        meta: the category (the section's), the MPN (the part's slug), the part's title (the candidate's name) and the page's own title.
        A filed page that cannot become one part's record carries `held` with the reason, and the spec refresh holds it after saving
        its capture: a section that names no category (category None), and a part that documents several products
        (`several_products`; MPN None, because there is no single one). Each reading states the holds afresh: one llms.txt no longer
        gives is lifted at the next discovery (`jobs.discover`), and the page is read at the next refresh. Entries off this host,
        comparison and how-to pages (`is_product_url`) and GitBook's appended 'Agent Instructions' are not read. `base` is not read:
        llms.txt gives every page's URL in full."""
        pages: dict[tuple[str, ...], tuple[str, str]] = {}
        for m in _ENTRY.finditer(page_body(text)):
            u = m.group("url").strip()
            segs = tuple(doc_segments(u))
            if segs and u.endswith(".md") and self.is_product_url(u):
                pages.setdefault(segs, (u, m.group("title").strip()))
        spec_parents = {segs[:-1] for segs in pages if segs[-1] in SPEC_PAGES}

        def is_part(segs: tuple[str, ...]) -> bool:
            return segs[-1] not in LEAF_PAGES and (segs[:-1] not in pages or segs in spec_parents)

        def part_of(segs: tuple[str, ...]) -> tuple[str, ...] | None:
            for k in range(len(segs), 0, -1):
                if segs[:k] in pages and is_part(segs[:k]):
                    return segs[:k]
            return None

        families = {p for p in pages if is_part(p) and any(c[:-1] == p and is_part(c) for c in pages)}
        out: list[tuple[str, dict]] = []
        for segs, (u, title) in pages.items():
            part = part_of(segs)
            if part is None or part in families or not (segs == part or segs[-1] in SPEC_PAGES):
                continue
            meta: dict = {"category": self.category_of(u), "mpn": part[-1].upper(), "title": pages[part][1], "page": title}
            several = several_products(pages[part][1], part[-1])
            if meta["category"] is None:
                meta["held"] = no_category_reason(part)
            elif several:
                meta["mpn"] = None
                meta["held"] = f"the page documents several products ({several}), so it has no single MPN: held for a human"
            out.append((u, meta))
        return out


HOLYBRO = register(HolybroDocsAdapter(
    name="holybro", hosts=("docs.holybro.com",), publisher="Holybro", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="docs",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=("https://docs.holybro.com/llms.txt",),
    # section pages (/autopilot/pixhawk-6c/…) and GitBook's root-level product pages (/ubec, /pmw3901-optical-flow-sensor), as page URLs or their .md
    # renderings; not welcome, company, the indexes, comparisons, how-to pages or files
    product_url_patterns=(r"docs\.holybro\.com/(?!" + "|".join(re.escape(x) for x in NOT_PRODUCTS) + r")(?!.*(?:" + "|".join(re.escape(x) for x in NOT_PRODUCT_PAGES) + r"))"
                          + _SEG + r"(?:/" + _SEG + r")*(?:\.md)?$",),
    brand="Holybro", status="built",
    extra={"markdown_route": "https://docs.holybro.com/<path>.md (llms.txt lists every page)", "store_host": "holybro.com (terms prohibit; GAT-014)",
           "sitemap": "https://docs.holybro.com/sitemap.xml: an index whose child lists the same pages without the tree; not a seed"},
    note="terms silent (no terms on the docs host), robots allowed (register 2026-10-10). GitBook renders the document body client-side and only the table of contents is in the "
         "HTML, so pages are read on the Markdown route: llms.txt lists every page, each is served at <path>.md, and the engine's Markdown parser reads it (CAT-031)"))

ADAPTERS = (HOLYBRO,)
