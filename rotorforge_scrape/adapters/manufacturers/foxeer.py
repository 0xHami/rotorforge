"""Foxeer (SCR-013, batch B): placeholder. foxeer.com is a UEESHOP-class custom store (product pages `/<slug>-g-<n>`,
policy pages `/<slug>-a-<n>`). Its Terms & Conditions (/termsconditions-a-3, read 2026-10-10) prohibit 'The use of data
mining, robots, or similar data gathering and extraction tools on Foxeer.com' and license the site 'only for the purpose
of shopping for personal items sold on the Site': `prohibits_automation` in the register, no seeds, no fetch until Foxeer
permits or the owner records an override. Categories come from the title (camera, VTX, antenna, goggles)."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

TITLE_CATEGORY: tuple[tuple[str, str], ...] = (("goggle", "goggles"), ("antenna", "antenna"), ("vtx", "vtx"), ("video transmitter", "vtx"), ("camera", "camera"), ("cam ", "camera"))


class FoxeerAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        blob = (" ".join(t for t in (product_type, title, self.url_text(url)) if t).lower().replace("-", " ")) + " "  # never the host (SCR-052)
        for key, cat in TITLE_CATEGORY:
            if key in blob:
                return cat
        return super().category_of(url, product_type, title, tags)


FOXEER = register(FoxeerAdapter(
    name="foxeer", hosts=("foxeer.com",), publisher="Foxeer", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"foxeer\.com/[a-z0-9-]+-g-\d+/?$",), brand="Foxeer",
    status="placeholder", note="terms prohibit automation: 'The use of data mining, robots, or similar data gathering and extraction tools on Foxeer.com' "
                               "(Terms & Conditions, read 2026-10-10); robots.txt allows everything. No fetch until Foxeer permits or the owner records an override."))
