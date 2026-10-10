"""Betaflight unified targets (SCR-016; feeds CAT-016): github.com/betaflight/unified-targets, `configs/default/<MFR>-<BOARD>.config`,
the format the engine's `parse_betaflight_config` reads (resource lines → motor outputs and pins, UARTs; `# Betaflight / <MCU>`
header; baro / OSD / blackbox settings). The directory is listed once through the GitHub contents API (api.github.com,
register terms `api_only`, 60 requests per hour unauthenticated; 433 entries on 2026-10-10) and each target file is read from
raw.githubusercontent.com. Brand is the manufacturer id Betaflight publishes in the file (HBRO, MTKS, SPBE ...), MPN the
board name; mapping the id to the maker's name needs Betaflight's own manufacturer table (not sourced yet, see the notes).
The newer betaflight/config repository (Betaflight 4.5+) publishes `config.h` C headers instead — a format the engine has no
parser for yet, so it is not a seed here (reported as a gap, not fetched)."""
from __future__ import annotations

import json
import re

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.firmware_targets import parse_betaflight_config
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter
from .firmware_boards import BRAND_NOTE, FC_FIELDS

LISTING = "https://api.github.com/repos/betaflight/unified-targets/contents/configs/default"
_TARGET = re.compile(r"(?:^|/)([A-Z0-9]{2,4})-([A-Z0-9_]+)\.config(?:$|[?#])", re.I)


class BetaflightAdapter(SourceAdapter):
    firmware = "betaflight"

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "flight_controller"

    def target_of(self, text: str | None) -> tuple[str, str] | None:
        """(manufacturer id, board name) from a unified-target file name: HBRO-KAKUTEH7.config → ('HBRO', 'KAKUTEH7')."""
        if text:
            m = _TARGET.search(text)
            if m:
                return m.group(1).upper(), m.group(2).upper()
        return None

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, handle, sku):
            t = self.target_of(text)
            if t:
                return t[1]
        return None

    def index_entries(self, body: str, seed: str) -> list[tuple[str, dict]]:
        """The GitHub contents listing (a JSON array) → one record per `.config` file at its raw download URL; anything else in the
        directory (a stray `.txt`, a file without extension, an API error object) is left out."""
        try:
            data = json.loads(body)
        except ValueError:
            return []
        if not isinstance(data, list):
            return []
        out = []
        for e in data:
            url = e.get("download_url") if isinstance(e, dict) else None
            t = self.target_of(e.get("name")) if isinstance(e, dict) and e.get("type") == "file" else None
            if url and t and self.is_product_url(url):
                out.append((url, {"category": "flight_controller", "mpn": t[1], "manufacturer_id": t[0], "title": f"{t[0]}-{t[1]}"}))
        return out

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One target file → one candidate through the engine's parser. Zero counts (no resource lines of that kind) are a missing
        figure, not a measured zero, and are left out; the booleans are the target's default configuration as published."""
        text = content.decode("utf-8", "replace")
        parsed = parse_betaflight_config(text)
        from_name = self.target_of(cap.url) or (None, None)
        brand = parsed.get("manufacturer_id") or from_name[0] or self.publisher
        board = parsed.get("board_name") or from_name[1] or mpn
        fields = {k: v for k, v in parsed.items() if k in FC_FIELDS and v not in (0, [], None)}
        unmapped = {k: json.dumps(v) if not isinstance(v, str) else v for k, v in parsed.items() if k not in FC_FIELDS}
        unmapped["target"] = f"{brand}-{board}"
        src = make_source(cap.url, self.publisher, PublisherClass.FIRMWARE_PROJECT, self.licence, title=f"{brand}-{board}.config", retrieved_at=cap.fetched_at)
        rec = CandidateRecord(category="flight_controller", brand=brand, mpn=board, name=name or f"{brand}-{board}", fields=fields, derivation=Derivation.STATED,
                              unmapped=unmapped, source=src, capture=cap)
        rec.notes.append(f"Betaflight unified target {brand}-{board}: motor_outputs and motor_pins count the MOTOR resources, uarts the SERIAL_TX/RX indices, mcu from the "
                         f"'# Betaflight / <MCU>' header; has_baro / has_osd / has_blackbox are the default target configuration (False = not configured by default)")
        dropped = sorted(k for k, v in parsed.items() if k in FC_FIELDS and v in (0, []))
        if dropped:
            rec.notes.append(f"left out as unverified (no resource lines of that kind in the file): {', '.join(dropped)}")
        rec.notes.append("brand is the manufacturer id Betaflight publishes (HBRO = the id, not the maker's name): " + BRAND_NOTE)
        return rec


BETAFLIGHT = register(BetaflightAdapter(
    name="betaflight_targets", hosts=("raw.githubusercontent.com", "api.github.com"), publisher="Betaflight", kind="database",
    publisher_class=PublisherClass.FIRMWARE_PROJECT, platform="custom", licence=Licence.COMMERCIAL_OK, route=AccessRoute.API, seeds=(LISTING,),
    product_url_patterns=(r"raw\.githubusercontent\.com/betaflight/unified-targets/[^?#]+/configs/default/[A-Za-z0-9_-]+\.config$",),
    status="built", note="GPL-3.0 target files; the directory listed through the GitHub API (api_only, 60 req/h unauthenticated), files read raw; 433 targets at the live pass 2026-10-10"))
