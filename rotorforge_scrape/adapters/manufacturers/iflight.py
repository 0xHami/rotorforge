"""iFlight (SCR-014): the official store shop.iflight.com runs OpenCart, so discovery is its flat sitemap (1019 URLs on 2026-10-10;
product pages are /<slug>-Pro<id>, a few are index.php?route=product/product&product_id=<id>; every URL is repeated under a
/runcam-manu12/ manufacturer path, which is filtered out). Product pages carry a JSON-LD ProductGroup/Product (sku, brand, price,
rating) and a 'Specifications' block of 'Key: value' <p> lines the engine's HTML parser reads (KV, weight, peak current, mounting
holes, shaft). One page covers every KV variant ('KV: 1855KV / 2755KV') and the parser keeps the first value: a variant question for
the lead. Product and chart images live on cdn.iflight.com behind OSS-processed URLs (…png?x-oss-process=image/format,webp), which
`discovery.linked_files` does not recognise as images (SCR-018 note); images go through the gated Anthropic API transcription anyway (GAT-008). Terms silent
(no terms page; the privacy policy and the disclaimer say nothing about automation or copying), robots allowed with Crawl-delay 10
(register rows 2026-10-10)."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

PRODUCT_ID_SUFFIX = re.compile(r"-[Pp]ro-?\d+\s*$")
MPN_PATTERNS = (
    re.compile(r"\b(XING(?:2|[- ]?E(?:\s+PRO)?)?(?:\s+ECO)?\s*\d{4}(?:\.\d)?)\b", re.I),  # XING2 2207, XING-E Pro 2207, XING 2814
    re.compile(r"\b(BOB57\s+\d{4})\b", re.I),
    re.compile(r"\b(BLITZ(?:\s+Mini)?\s+[A-Z]?\d{2,3}[A-Z]?(?:\s+(?:Pro|G2|Plus|Mini))*)\b", re.I),  # BLITZ E80 Pro, BLITZ Mini E55S
    re.compile(r"\b(Borg(?:\s+Mini)?\s+H7(?:\s+Stack(?:\s+\d{2,3}[A-Z]*)?)?)\b", re.I),
    re.compile(r"\b(SucceX-?[A-Z]?\s*[A-Z0-9]+(?:\s+(?:V\d|Pro|Mini|Plus))*)\b", re.I),
    re.compile(r"\b(iPower\s+(?:Motor\s+)?GM\d{2,4}(?:[- ]\d{1,2})?)\b", re.I),
)
NOT_A_PART = ("rotor bell", "replacement", "plate kit", "spare", "bearing", "screw", "gimbal", "sticker", "strap")


def slug_text(url_or_slug: str | None) -> str | None:
    """'…/XING2-2207-4S-6S-FPV-Motor-Unibell-Pro1464' → 'XING2 2207 4S 6S FPV Motor Unibell' (None for index.php URLs)."""
    if not url_or_slug:
        return None
    path = urlsplit(url_or_slug).path if "://" in url_or_slug else url_or_slug
    slug = path.rstrip("/").rsplit("/", 1)[-1]
    if not slug or slug.startswith("index.php"):
        return None
    return re.sub(r"\s+", " ", PRODUCT_ID_SUFFIX.sub("", slug).replace("-", " ")).strip()


class IFlightAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        text = " ".join(t for t in (title, slug_text(url), product_type) if t).lower()
        if not text or any(w in text for w in NOT_A_PART):
            return None
        words = set(re.split(r"[\s/()]+", text))
        if "stack" in words:
            return "stack"
        if "esc" in words:
            return "esc"
        if "flight controller" in text or "fc" in words:
            return "flight_controller"
        if "motor" in words or "motors" in words:
            return "motor"
        if "frame" in words:
            return "frame"
        if words & {"prop", "props", "propeller", "propellers"}:
            return "propeller"
        if words & {"radio", "transmitter"}:
            return "radio"
        if "antenna" in words:
            return "antenna"
        if "camera" in words:
            return "camera"
        if "vtx" in words:
            return "vtx"
        if words & {"battery", "lipo", "li-ion"}:
            return "battery"
        return None  # finished aircraft (Nazgul, Chimera, Taurus, Defender, Mach …) and kits are not parts

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, handle):
            t = slug_text(text) if text and " " not in text else text
            if t:
                for pat in MPN_PATTERNS:
                    m = pat.search(t)
                    if m:
                        return re.sub(r"\s+", " ", m.group(1)).upper()
        return sku or None


IFLIGHT = register(IFlightAdapter(
    name="iflight", hosts=("shop.iflight.com",), publisher="iFlight", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=("https://shop.iflight.com/sitemap.xml",), file_hosts=("cdn.iflight.com",),
    product_url_patterns=(r"shop\.iflight\.com/[^/?#\s]+-[Pp]ro-?\d+\s*$", r"shop\.iflight\.com/index\.php\?route=product/product&(?:amp;)?product_id=\d+$"),
    brand="iFlight", status="built", extra={"platform_detail": "opencart"},
    note="terms silent (no terms page; privacy and disclaimer silent), robots allowed with Crawl-delay 10 (register 2026-10-10); parser reads the 'Key: value' "
         "specification lines (kv, mass_g, max_current_a, mount, shaft), keeps the first of the per-KV values and leaves 'Interphase Resistance', 'Input Volts' and "
         "'Max Watt' unmapped (synonyms to add); images on cdn.iflight.com use OSS-processed URLs that linked_files does not see (GAT-008 route anyway)"))

ADAPTERS = (IFLIGHT,)
