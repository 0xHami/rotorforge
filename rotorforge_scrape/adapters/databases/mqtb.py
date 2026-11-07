"""miniquadtestbench (reader: SCR-038): independent small-motor thrust tests, the small-propeller leg of the PHY-002 validation.

Free and ungated. The site's robots.txt asks for a 10 second crawl delay, which the fetcher honours, and its pages carry a
copyright notice only (terms `silent`, read 2026-10-10). Reading its public test pages at that pace, inside the daily page
budget, is ordinary use: the owner ruled on 2026-11-06 that a silent site is read at the robots pacing and nobody is asked
for permission (DECISIONS.md §7, docs/ACQUISITION.md). The permission gate that stood here before was Rotorforge's own
invention, not the site's.

Placeholder until the reader is built (SCR-038): the motor index page -> each test page -> the thrust / current / RPM
table per propeller, saved verbatim under catalog_data/raw/miniquadtestbench.com/ and filed as CandidateRecords with
derivation parsed_html and publisher_class professional_database; then the tables join
`rotorforge_engine.physics.validation.residual_report` so PHY-002 covers 3 to 7 inch propellers. The reader is written
on saved pages under tests_scrape/fixtures/miniquadtestbench.com/ like every other adapter. No seeds until it exists.
"""
from __future__ import annotations

from pathlib import Path

from rotorforge_engine.catalog.access import check_access
from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

HOST = "miniquadtestbench.com"
SITE = f"https://www.{HOST}/"
CRAWL_DELAY_S = 10.0  # from robots.txt, read 2026-10-10
READER_GAP = ("SCR-038: the miniquadtestbench reader (motor index -> test pages -> thrust tables per propeller) is not built yet; "
              "nothing is filed until it is")


class MQTBAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "motor"

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        raise NotImplementedError(READER_GAP)


def fetch_motor_tests(out_path: str | Path) -> Path:
    """Every motor test page -> thrust tables. The access register is consulted first (the row is `silent`, which permits the read at the robots pacing); then the placeholder stops at SCR-038."""
    check_access(SITE)
    raise NotImplementedError(READER_GAP)


MQTB = register(MQTBAdapter(
    name="mqtb", hosts=(HOST,), publisher="miniquadtestbench", kind="database", publisher_class=PublisherClass.PRO_DATABASE, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"miniquadtestbench\.com/[a-z0-9-]+",),
    status="placeholder",
    note="terms silent (copyright notice only, read 2026-10-10), robots Crawl-delay 10 honoured; no permission gate (owner's ruling 2026-11-06); reader is SCR-038",
    extra={"site": SITE, "crawl_delay_s": CRAWL_DELAY_S, "cost": "free"}))
