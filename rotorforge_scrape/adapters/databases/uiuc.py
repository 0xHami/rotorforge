"""UIUC Propeller Data Site (SCR-016): m-selig.ae.illinois.edu/props — wind-tunnel propeller measurements (Ct, Cp against J per
RPM, static Ct0/Cp0 against RPM) in four volumes of plain-text files, plus the whole database as one zip. Publisher class
professional_database; terms read 2026-10-10 on the index page: no terms of use and no statement on automated access or
copying, only the copyright line "© 1994 - 2026 UIUC Applied Aerodynamics Group" and the citation request "The recommended way to
cite this webpage in a publication is: J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig (insert date
downloaded), UIUC Propeller Database, Vols 1-4, University of Illinois at Urbana-Champaign, Department of Aerospace
Engineering, retrieved from https://m-selig.ae.illinois.edu/props/propDB.html" → terms `silent`; no robots.txt (HTTP 404).

Placeholder until two things happen: the host's row enters `catalog_data/access_register.json` (proposed in the SCR-016 report;
a built adapter must have one), and the engine gains a parser for the UIUC file layout (RPM / CT / CP columns and J sweeps per
RPM: the APC PER3 parser reads a different layout). The index page links the four volume pages and the zip, not the data
files themselves, so the volume pages are the discovery seeds once the row exists; the zip (one request for everything) is the
politest bulk route and the owner's call. Every record from here must cite UIUC as the page asks."""
from __future__ import annotations

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

HOST = "m-selig.ae.illinois.edu"
INDEX = f"https://{HOST}/props/propDB.html"
VOLUME_PAGES = tuple(f"https://{HOST}/props/volume-{n}/propDB-volume-{n}.html" for n in (1, 2, 3, 4))
BULK_ZIP = f"https://{HOST}/props/download/UIUC-propDB.zip"
PARSER_GAP = ("UIUC propeller files (RPM / CT / CP columns, J sweeps per RPM) have no engine parser yet (SCR-016 gap, reported): "
              "the APC PER3 parser reads a different layout; nothing is filed until the engine can read them")


class UIUCAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "propeller"

    def mpn_of(self, title, sku=None, handle=None):
        """The data file's stem is the only identifier the URL carries; grouping files per propeller needs the volume page's listing."""
        for text in (title, handle, sku):
            if text and text.lower().endswith(".txt"):
                return text.rsplit("/", 1)[-1][:-4].upper()
        return None

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        raise NotImplementedError(PARSER_GAP)


UIUC = register(UIUCAdapter(
    name="uiuc", hosts=(HOST,), publisher="UIUC Applied Aerodynamics Group", kind="database", publisher_class=PublisherClass.PRO_DATABASE, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"m-selig\.ae\.illinois\.edu/props/volume-\d+/data/[^/?#]+\.txt$",),
    status="placeholder",
    note="terms silent (citation requested, copyright line; read 2026-10-10), no robots.txt; waits for its access-register row and an engine parser for the file layout",
    extra={"index": INDEX, "seeds_when_registered": VOLUME_PAGES, "bulk_download": BULK_ZIP, "cost": "free",
           "terms_evidence": "index page: '© 1994 - 2026 UIUC Applied Aerodynamics Group'; 'The recommended way to cite this webpage in a publication is: ...'"}))
