"""EMAX (SCR-014): two hosts of EMAX YINYAN MODEL LTD. shop.emaxmodel.com is a Shopify store (products.json: vendor 'Emax', motors typed
'Motor', one variant per KV with EMAX's product code as SKU) whose product pages carry a 'Shared mechanical specification' table
(weight, dimensions, mounting, shaft, lead), a 'By KV option' table whose row keys are the KV values, and one thrust table per
propeller with the propeller named in the heading above it. emaxmodel.com is a static product directory (sitemap on 2026-10-10: 59
motor, 52 control, 37 propeller detail pages) whose pages are server-rendered shells (name, KV options, SKUs, a four-row <dl>) that
load their tables from data/motor-<slug>.js. Terms silent on both hosts (custom terms, no automation or copying clause), robots allowed.
What the engine's HTML parser reads on the shop page: weight and mounting; what it does not: the KV (table row keys), the per-KV
resistance / idle current / cells (prose cells) and the thrust tables (the propeller stands outside the table). Recorded, not patched."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

# series + stator code: 'ECOII 3210', 'ECO II 2207', 'eco-ii-2004', 'E3 Series 0702B', 'MT2213', 'gtii-2212t', 'RSII 2306'
SERIES_CODE = re.compile(r"\b(ECO\s*-?\s*(?:III|II|I)?|E3|RS\s*-?\s*(?:II)?|MT|GT\s*-?\s*(?:II)?|XA|LS|AVAN)\s*-?\s*(?:series\s*)?(\d{4}[A-Z]{0,2})\b", re.I)
DETAIL_PAGES = {"motor-detail-dark.html": "motor", "propeller-detail-dark.html": "propeller", "control-detail-dark.html": "control"}


def detail_page(url: str | None) -> tuple[str, str] | None:
    """(kind, slug) for an emaxmodel.com detail page URL; None for anything else."""
    if not url or "emaxmodel.com" not in url or "shop.emaxmodel.com" in url:
        return None
    parts = urlsplit(url)
    page = parts.path.rsplit("/", 1)[-1]
    if page not in DETAIL_PAGES:
        return None
    values = [v[0] for v in parse_qs(parts.query).values() if v]
    return DETAIL_PAGES[page], (values[0] if values else "")


class EMAXAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        pt = (product_type or "").strip().lower()
        if pt in ("motor", "motors", "brushless motor"):
            return "motor"
        if pt in ("propeller", "propellers", "props"):
            return "propeller"
        hit = detail_page(url)
        if hit:
            kind, slug = hit
            if kind != "control":
                return kind
            words = set(slug.split("-"))
            if "aio" in words or "all-in-one" in slug or ("flight" in words and "esc" in words) or ("blheli32" in slug and "f4" in words):
                return "stack"
            if "vtx" in words:
                return "vtx"
            if "flight-controller" in slug or words & {"f4", "f7", "f405", "f722", "h7"}:
                return "flight_controller"
            if "esc" in words:
                return "esc"
            return None
        if url and "emaxmodel.com/" in url and "shop.emaxmodel.com" not in url:
            return None  # servo, fpv (finished aircraft), openipc, txrx detail pages and category pages are not parts
        return super().category_of(url, product_type, title, tags)

    def handle_from_url(self, url: str) -> str | None:
        """A directory page names its product in the query ('motor-detail-dark.html?motor=eco-ii-2207' gives 'eco-ii-2207', SCR-047);
        any other URL is named by its path's last segment without the query (`url_handle`)."""
        hit = detail_page(url)
        return (hit[1] or None) if hit else super().handle_from_url(url)

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, handle):
            if text:
                m = SERIES_CODE.search(text)
                if m:
                    return f"{re.sub(r'[\s-]+', '', m.group(1)).upper()}-{m.group(2).upper()}"
        return sku or None  # EMAX's own product code (e.g. 0112012047) when the title names no motor series


EMAX = register(EMAXAdapter(
    name="emax", hosts=("shop.emaxmodel.com", "emaxmodel.com"), publisher="EMAX", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=("https://shop.emaxmodel.com/products.json", "https://emaxmodel.com/sitemap.xml"), file_hosts=("cdn.shopify.com",),
    product_url_patterns=(r"shop\.emaxmodel\.com/(?:collections/[a-z0-9-]+/)?products/[a-z0-9-]+", r"(?<!shop\.)emaxmodel\.com/(?:motor|control|propeller)-detail-dark\.html\?[a-z]+=[a-z0-9-]+"),
    brand="EMAX", status="built", extra={"directory_host": "emaxmodel.com", "directory_data": "data/motor-<slug>.js"},
    note="terms silent on both hosts, robots allowed (register 2026-10-10); parser does not read this layout fully: fields found on the shop page are mass_g, mount_patterns, "
         "mount_screw (kv is the row key of the 'By KV option' table, per-KV resistance/idle current/cells are prose cells, the 18 thrust tables name the propeller in a heading "
         "above the table so none is filed); the directory pages load their tables from data/motor-<slug>.js (a structured route for a later round)"))

ADAPTERS = (EMAX,)
