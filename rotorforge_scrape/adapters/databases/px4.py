"""PX4's flight-controller docs (SCR-016; feeds CAT-017). The index at docs.px4.io/main/en/flight_controller/ is a VitePress page
whose board list is the sidebar navigation (the article is a short introduction), so the index capture is a 1 MB page whose
links the engine's `parse_px4_index` reads; a few of those links are not boards (series overview, silicon errata, the
discontinued list, the PAB carrier page, the two PilotPi set-up pages) and are left out here by slug. Board pages carry a
"Specification" list in prose: `board_page_facts` reads the MCU, the IMUs, the PWM output count and the serial port count, the
key/value parser the weight and dimensions (the live Pixhawk 6C page, 2026-10-10: STM32H743, ICM-42688-P + BMI055, "16- PWM servo
outputs", "3 general purpose serial ports", 59.3 g, 84.8 × 44 × 12.4 mm; the phrase behind each count travels in the candidate's
unmapped block, CAT-028). Terms permit, robots.txt has no rules (register row read 2026-10-10). The board pages print no licence
(the sidebar's 'Licenses' page is not read), so the register row says licence unknown and so do the records (SCR-048)."""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.firmware_targets import parse_px4_index
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter
from .firmware_boards import board_page_candidate, index_candidate, page_title

INDEX = "https://docs.px4.io/main/en/flight_controller/"
ARTICLE = r"<main[^>]*>(.*?)</main>"
_SLUG = re.compile(r"(?:^|/)([a-z0-9_-]+)\.html(?:$|[?#])", re.I)
# pages under /flight_controller/ that are not boards (the engine parser skips the first four; the rest were seen on the live index 2026-10-10)
NON_BOARD_SLUGS = frozenset({"index", "autopilot_pixhawk_standard", "autopilot_manufacturer_supported", "autopilot_experimental", "pixhawk_series", "silicon_errata",
                             "autopilot_discontinued", "pixhawk_autopilot_bus", "raspberry_pi_pilotpi_rpios", "raspberry_pi_pilotpi_ubuntu_server"})


class PX4Adapter(SourceAdapter):
    firmware = "px4"

    def is_index(self, url: str) -> bool:
        path = urlsplit(url).path.lower().rstrip("/")
        return path.endswith("/flight_controller") or path.endswith("/flight_controller/index.html")

    def is_product_url(self, url: str) -> bool:
        return super().is_product_url(url) and self.mpn_of(url) is not None

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "flight_controller"

    def mpn_of(self, title, sku=None, handle=None):
        """The page slug is PX4's name for the board: pixhawk6c.html → PIXHAWK6C; the non-board pages have none."""
        for text in (title, handle, sku):
            if text:
                m = _SLUG.search(text)
                if m and m.group(1).lower() not in NON_BOARD_SLUGS:
                    return m.group(1).upper()
        return None

    def boards(self, html: str) -> list[dict]:
        return [b for b in parse_px4_index(html) if self.mpn_of(b["page"])]

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """Board pages from the index plus the index as a list page, filed under the seed. Relative links resolve against `base`, the URL
        that served the page (the seed when None)."""
        entries = [(urljoin(base or seed, b["page"]), {"category": "flight_controller", "mpn": self.mpn_of(b["page"]), "title": b["name"]}) for b in self.boards(body)]
        entries.append((seed, {"category": "flight_controller", "mpn": None, "list": True, "title": page_title(body)}))
        return entries

    def parse_many(self, cap: RawCapture, content: bytes, category: str, mpn: str | None, name: str | None = None) -> list[CandidateRecord]:
        html = content.decode("utf-8", "replace")
        if not self.is_index(cap.url):
            return [self.parse_specs(cap, content, category, mpn or self.mpn_of(cap.url) or "", name)]
        return [index_candidate(cap, firmware=self.firmware, publisher=self.publisher, brand=self.publisher, mpn=self.mpn_of(b["page"]), name=b["name"], licence=self.licence,
                                title=page_title(html), extra={"section": "flight controller index", "page": urljoin(cap.url, b["page"])}) for b in self.boards(html)]

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        return board_page_candidate(cap, content.decode("utf-8", "replace"), firmware=self.firmware, publisher=self.publisher, brand=self.publisher, mpn=mpn, name=name,
                                    licence=self.licence, article_pattern=ARTICLE)


PX4 = register(PX4Adapter(
    name="px4_hw", hosts=("docs.px4.io",), publisher="PX4", kind="database", publisher_class=PublisherClass.FIRMWARE_PROJECT, platform="docs",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(INDEX,), product_url_patterns=(r"(?i)docs\.px4\.io/main/en/flight_controller/[a-z0-9_-]+\.html$",),
    status="built", note="terms permit, robots.txt without rules (register 2026-10-10); the board pages print no licence (register row: licence unknown); "
                         "62 boards on the index at the live pass"))
