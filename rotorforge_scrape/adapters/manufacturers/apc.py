"""APC Propellers (SCR-013 / SCR-016): the performance-data index page links one PER3 `.dat` file per propeller; the engine's
`.dat` parser turns each into static coefficients with provenance. One index page plus one small text file per propeller.
PER2 files on the same page are summaries in another layout and are not filed."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter


class APCAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "propeller"

    def mpn_of(self, title, sku=None, handle=None):
        # PER3_10x45MR.dat → "10X45MR": the file stem is the part id APC itself uses; the engine's prop_from_filename reads D x P
        for text in (title, handle, sku):
            if text and "PER3_" in text.upper():
                stem = text.upper().rsplit("/", 1)[-1].replace("PER3_", "").replace(".DAT", "")
                return stem
        return None


APC = register(APCAdapter(
    name="apc", hosts=("apcprop.com",), publisher="APC Propellers", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="woocommerce",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=("https://www.apcprop.com/technical-information/performance-data/",),
    product_url_patterns=(r"(?i)/PER3_[^/]+\.dat$", r"apcprop\.com/product/"), brand="APC", status="built", note="terms silent, robots allowed (register 2026-10-10)"))
