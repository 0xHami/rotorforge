"""ArduPilot's autopilot hardware docs (SCR-016; feeds CAT-017). The Copter "Choosing an Autopilot" page lists every supported
board under Open Hardware / Closed Hardware / Linux Based Autopilots / Discontinued Boards; each board page describes its UART
mapping, PWM outputs and sensors in prose. Discovery reads the index with the engine's `parse_ardupilot_index` (`index_entries`),
files one `product` record per board page and the index itself as a list page; `parse_many` turns the index capture into one
candidate per board (firmware support, offboard capable, section) and hands a board page to `parse_specs` (`board_page_facts`
plus mass and dimensions from the key/value parser). Terms permit (CC BY-SA documentation), robots.txt allows everything
(register row read 2026-10-10; live pass 2026-10-10: index 81 KB, 171 boards; the Pixhawk 6C page gives "16 PWM outputs", six
UARTs from its SERIAL0..7 mapping list (the two USB entries are not UARTs) and the family "STM32H7 cpus" as the MCU; CAT-028)."""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.firmware_targets import parse_ardupilot_index
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter
from .firmware_boards import board_page_candidate, index_candidate, page_title

INDEX = "https://ardupilot.org/copter/docs/common-autopilots.html"
ARTICLE = r'<div[^>]+itemprop="articleBody"[^>]*>(.*?)(?:<footer|</body>)'
_SLUG = re.compile(r"common-([A-Za-z0-9_-]+)\.html", re.I)


class ArduPilotAdapter(SourceAdapter):
    firmware = "ardupilot"

    def is_index(self, url: str) -> bool:
        return urlsplit(url).path.lower().endswith("/common-autopilots.html")

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "flight_controller"

    def mpn_of(self, title, sku=None, handle=None):
        """The page slug is ArduPilot's name for the board: common-holybro-pixhawk6C.html → HOLYBRO-PIXHAWK6C; the index itself has none."""
        for text in (title, handle, sku):
            if text:
                m = _SLUG.search(text)
                if m and m.group(1).lower() != "autopilots":
                    return m.group(1).upper()
        return None

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """Board pages from the index (engine parser; nav links outside the hardware sections are not boards) plus the index as a list page,
        filed under the seed. Relative links resolve against `base`, the URL that served the page (the seed when None)."""
        entries = [(urljoin(base or seed, b["page"]), {"category": "flight_controller", "mpn": self.mpn_of(b["page"]), "title": b["name"], "section": b["section"],
                                               "discontinued": b["discontinued"]}) for b in parse_ardupilot_index(body)]
        entries.append((seed, {"category": "flight_controller", "mpn": None, "list": True, "title": page_title(body)}))
        return entries

    def parse_many(self, cap: RawCapture, content: bytes, category: str, mpn: str | None, name: str | None = None) -> list[CandidateRecord]:
        """The index → one candidate per listed board; any other page → `parse_specs`."""
        html = content.decode("utf-8", "replace")
        if not self.is_index(cap.url):
            return [self.parse_specs(cap, content, category, mpn or self.mpn_of(cap.url) or "", name)]
        return [index_candidate(cap, firmware=self.firmware, publisher=self.publisher, brand=self.publisher, mpn=self.mpn_of(b["page"]), name=b["name"], licence=self.licence,
                                title=page_title(html), extra={"section": b["section"], "discontinued": "true" if b["discontinued"] else "false", "page": urljoin(cap.url, b["page"])})
                for b in parse_ardupilot_index(html) if self.mpn_of(b["page"])]

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        return board_page_candidate(cap, content.decode("utf-8", "replace"), firmware=self.firmware, publisher=self.publisher, brand=self.publisher, mpn=mpn, name=name,
                                    licence=self.licence, article_pattern=ARTICLE)


ARDUPILOT = register(ArduPilotAdapter(
    name="ardupilot_hw", hosts=("ardupilot.org",), publisher="ArduPilot", kind="database", publisher_class=PublisherClass.FIRMWARE_PROJECT, platform="docs",
    licence=Licence.COMMERCIAL_OK, route=AccessRoute.HTTP, seeds=(INDEX,), product_url_patterns=(r"(?i)ardupilot\.org/copter/docs/common-[a-z0-9_-]+\.html$",),
    status="built", note="CC BY-SA docs, terms permit, robots allow everything (register 2026-10-10); 171 boards on the index at the live pass"))
