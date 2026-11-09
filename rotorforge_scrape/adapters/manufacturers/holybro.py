"""Holybro (SCR-013): the specification source is docs.holybro.com (GitBook). holybro.com, the Shopify store, prohibits spidering (terms
§12(i)) and is a listing-layer question (SCR-023, docs/SOURCES.md GAT-014); the documentation host publishes no terms (silent) and its robots.txt
allows everything, with a sitemap index whose child is sitemap-pages.xml. Learned on 2026-10-10: the HTML pages are GitBook's React
shell — the table of contents is in the HTML, the document body (specification lists, dimensions, pinouts) is not — so the engine's
HTML parser reads no field from them (/autopilot/pixhawk-6c: fields found none). GitBook serves every page as Markdown at <path>.md
(listed in llms.txt), which is the structured route to wire next. Built because terms allow and fixtures exist; the lead decides."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_path

SECTION_CATEGORY = {"autopilot": "flight_controller", "esc": "esc", "gps-and-rtk-system": "gps", "power-module-and-pdb": "pdb", "peripherals": "sensor"}
LEAF_PAGES = {"overview", "technical-specification", "specifications", "specification", "overview-and-specifications", "dimensions", "ports", "pinout", "pinouts",
              "sample-wiring-diagram", "system-diagram-and-pinout", "px4-and-ardupilot-guide", "pwm-signal-voltage-mod", "supported-firmware", "download", "downloads",
              "quick-start-guide", "setup", "firmware"}
NOT_PRODUCTS = ("company/", "welcome", "getting-started", "sitemap", "llms")
NOT_PRODUCT_PAGES = ("controller-comparison",)  # comparison and overview-of-everything pages inside a product section


def doc_segments(url_or_path: str) -> list[str]:
    """The path's segments of a URL or a path, without the query or the fragment (SCR-047)."""
    return [s for s in url_path(url_or_path).strip("/").split("/") if s]


class HolybroDocsAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if not url:
            return None
        segs = doc_segments(url)
        return SECTION_CATEGORY.get(segs[0]) if segs else None  # no keyword guessing on prose pages: 'esc' sits inside 'description'

    def mpn_of(self, title, sku=None, handle=None):
        for text in (handle, title):
            if text and "/" in text:
                segs = [s for s in doc_segments(text) if s not in LEAF_PAGES]
                if segs:
                    return segs[-1].upper()  # '/autopilot/pixhawk-6c/technical-specification' → PIXHAWK-6C; '/ubec' → UBEC
        if title:
            name = title.split("|")[0].strip()
            if name:
                return re.sub(r"\s+", "-", name).upper()
        return sku or None


HOLYBRO = register(HolybroDocsAdapter(
    name="holybro", hosts=("docs.holybro.com",), publisher="Holybro", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="docs",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(),  # the sitemap seed ("https://docs.holybro.com/sitemap.xml") returns with the Markdown route (docs/TODO.md)
    # section pages (/autopilot/pixhawk-6c/…) and GitBook's root-level product pages (/ubec, /pmw3901-optical-flow-sensor); not welcome, company, sitemaps, llms.txt, comparisons
    product_url_patterns=(r"docs\.holybro\.com/(?!" + "|".join(re.escape(x) for x in NOT_PRODUCTS) + r")(?!.*(?:" + "|".join(re.escape(x) for x in NOT_PRODUCT_PAGES) + r"))[a-z0-9-]+(?:/[a-z0-9/-]+)?$",),
    brand="Holybro", status="placeholder", extra={"markdown_route": "https://docs.holybro.com/<path>.md (llms.txt lists every page)", "store_host": "holybro.com (terms prohibit; GAT-014)",
                                                 "seed_when_built": "https://docs.holybro.com/sitemap.xml"},
    note="terms silent (no terms on the docs host), robots allowed (register 2026-10-10); sitemap-index discovery proven on the saved files, but the HTML parser reads nothing: "
         "GitBook renders the document body client-side and only the table of contents is in the HTML; built once the per-page .md route and its parser exist (docs/TODO.md, the Markdown route)"))

ADAPTERS = (HOLYBRO,)
