"""SpeedyBee (SCR-013, batch B): a BigCommerce store (Stencil; assets on cdn11.bigcommerce.com). Discovery is the BigCommerce
sitemap index `/xmlsitemap.php` (children: pages, products, categories, brands, news; `/sitemap.xml` is 404 and robots has no
Sitemap line). Product pages are `/<slug>/` with every product slug prefixed `speedybee-`; category pages (`/stack/`,
`/frame/`, `/motors/`, `/products/`) are not. A product page carries one two-column specification table the engine's HTML
parser reads (MCU, IMU, UART, Mounting, Dimension, Weight …) and the manual PDFs on store-fhxxhuiq8q.mybigcommerce.com.
The SKU ('SPEEDYBEE-F7V3') is on the page, not in the slug: the MPN is the SKU when a parser hands it over, else the slug
without its `speedybee-` prefix. The category comes from the slug (and the title when one is handed over): a word naming a
complete aircraft or an accessory (drone, duct, cable, wire, arm) names no part whatever part word the slug also carries, so the
record is held; otherwise the part words in order. Terms: none published; the privacy policy is silent (register 2026-10-10)."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

# whole words that make a product a complete aircraft or an accessory, whatever part it also names; from the products sitemap of
# 2026-11-07: '…-hd-digital-vtx-fpv-drone' is a drone, 'bee35-propeller-protection-duct' a duct, '…-lipo-battery-balance-cable-
# charging-extension-wire-22awg' a cable, 'carbon-fiber-arm-for-fs225-v2-frame-1-pcs' a spare arm; none is a catalogue part
NOT_A_PART = frozenset({"drone", "drones", "duct", "cable", "wire", "arm", "arms"})
# order matters: a '…-30x30-stack' slug names a stack, not its flight controller
SLUG_CATEGORY: tuple[tuple[str, str | None], ...] = (
    ("frame", "frame"), ("stack", "stack"), ("4-in-1-esc", "esc"), ("4in1-esc", "esc"), ("-esc", "esc"), ("flight-controller", "flight_controller"),
    ("flight controller", "flight_controller"), ("-fc", "flight_controller"), ("bec", "regulator"), ("vtx", "vtx"), ("receiver", "receiver"), ("motor", "motor"),
    ("propeller", "propeller"), ("goggles", None),
)


class SpeedyBeeAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        blob = " ".join(t for t in (product_type, title, self.url_text(url)) if t).lower().replace(" ", "-").replace("_", "-")  # never the host (SCR-052)
        if NOT_A_PART.intersection(re.split(r"[^a-z0-9]+", blob)):
            return None
        for key, cat in SLUG_CATEGORY:
            if key in blob:
                return cat
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        if sku:
            return sku.strip().upper()
        if handle:
            slug = (url_handle(handle) or "").lower()
            if slug.startswith("speedybee-") and len(slug) > len("speedybee-"):
                return slug.removeprefix("speedybee-").upper()
        return None


SPEEDYBEE = register(SpeedyBeeAdapter(
    name="speedybee", hosts=("speedybee.com",), publisher="SpeedyBee", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=("https://www.speedybee.com/xmlsitemap.php",),
    product_url_patterns=(r"speedybee\.com/speedybee-[a-z0-9-]+/?$",), brand="SpeedyBee", status="built",
    note="BigCommerce store; terms: none published, privacy policy silent (read 2026-10-10), robots allow. Parser reads the spec table; fields found: "
         "mcu, imus, uarts, mount_mm, dims, mass_g, cells_min and cells_max from 'Power Input'; unmapped: Barometer, outputs"))
