"""T-Motor (SCR-013): the store (store.tmotor.com) publishes the specification and test tables as HTML on product pages under
`/categorys/product/<slug>.html` and `/product/<slug>.html`, listed on category pages (`/categorys/<slug>`); the engine's
HTML parser reads them (verified on the U8II Pro KV100 page, 2026-10-10). The UAV site (uav-en.tmotor.com) publishes the
same tables as images: that route waits on the gated image transcription through the Anthropic API (docs/SOURCES.md GAT-008) and is a placeholder here.
Terms silent, no robots.txt on either host (register rows 2026-10-10). Product titles are the part numbers T-Motor itself
uses ("U8II Pro KV100", "NS17x5.8", "FLAME 60A 12S"), so the MPN is read from the title, never invented."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

STORE = "https://store.tmotor.com/categorys/"
MULTIROTOR_CATEGORIES = ("uav-motor-u-type", "uav-motor-u-power", "uav-motor-u-efficiency", "uav-mult-motor-antigravity-type", "uav-multi-motor-navigator-type",
                         "multi-rotor-drone-motor", "agricultural-uav-motor-p-type", "uav-esc", "flame-series-bldc-esc", "alpha-series-foc-esc", "thunder-series-bldc-esc",
                         "uav-propeller", "ns-series-carbon-fiber-propeller", "polish-carbon-fiber-propeller", "hep-s-series-heavy-lift-carbon-fiber-uav-propeller",
                         "folding-carbon-fiber-propeller", "integrated-propulsion-system-uav-power", "standard-integrated-propulsion-system", "coaxial-integrated-propulsion",
                         "multi-rotor-uav-power")
KV_RULE = re.compile(r"^(.*?\bKV\s?\d{2,4})\b", re.I)
PROP_RULE = re.compile(r"\b((?:[A-Z]{1,4}\s?)?\d{1,2}(?:[.]\d)?\s?[x×]\s?\d{1,2}(?:[.]\d+)?[A-Z]*)\b", re.I)
ESC_RULE = re.compile(r"\b((?:FLAME|ALPHA|AIR|THUNDER|AT|F|V)[\s-]?\d{2,3}A?(?:[\s-]?(?:\d{1,2}S|HV|LV|PRO|V\d|LITE))*)\b", re.I)


def _from_slug(text: str) -> str:
    return re.sub(r"\.html?$", "", text.rsplit("/", 1)[-1]).replace("_", ".").replace("-", " ").strip()


class TMotorAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        blob = " ".join(x for x in (product_type, title, _from_slug(url) if url else None) if x).lower()
        if any(k in blob for k in ("combo", "integrated", "propulsion", "power system", "air gear", "airgear")):
            return "powertrain"
        if any(k in blob for k in ("prop", "blade")):
            return "propeller"
        if any(k in blob for k in (" esc", "esc ", "flame", "alpha", "thunder", "speed controller")) or blob.startswith("esc"):
            return "esc"
        if re.search(r"\bkv\s?\d{2,4}\b", blob) or "motor" in blob:
            return "motor"
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        for text, from_slug in ((title, False), (handle, True), (sku, False)):
            if not text:
                continue
            t = _from_slug(text) if from_slug or text.endswith(".html") else text.strip()
            m = KV_RULE.search(t) or PROP_RULE.search(t) or ESC_RULE.search(t)
            if m:
                val = re.sub(r"\s+", " ", m.group(1)).strip()
                return val.upper() if from_slug else val
        return sku or None


TMOTOR = register(TMotorAdapter(
    name="tmotor", hosts=("store.tmotor.com",), publisher="T-Motor", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=tuple(STORE + c for c in MULTIROTOR_CATEGORIES),
    product_url_patterns=(r"store\.tmotor\.com/(?:categorys/)?product/[A-Za-z0-9_.-]+\.html", r"store\.tmotor\.com/goods\.php\?id=\d+"), brand="T-Motor", status="built",
    note="terms silent, no robots.txt; HTML spec and test tables on the store pages (verified 2026-10-10); 20 multirotor category seeds, single-page categories"))

TMOTOR_UAV = register(SourceAdapter(
    name="tmotor_uav", hosts=("uav-en.tmotor.com",), publisher="T-Motor", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.BROWSER, seeds=(), product_url_patterns=(r"uav-en\.tmotor\.com/html/\d{4}/[A-Za-z0-9_/-]+\.html",), brand="T-Motor",
    status="placeholder", note="specifications and thrust tables are images on this site: waits on the gated image transcription through the Anthropic API (docs/SOURCES.md GAT-008); the store pages carry the same tables as HTML"))
