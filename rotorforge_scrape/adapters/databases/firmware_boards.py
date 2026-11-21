"""Shared pieces of the firmware-project board adapters (SCR-016): scope a docs page to its article, turn the engine parsers'
output into a flight-controller candidate, and the field policy for prose pages. No parsing happens here: the values come
from `rotorforge_engine.catalog.ingest.firmware_targets` and `html_tables`; this module only decides which page part the
parsers see, which of their fields a firmware project's prose page is trusted for, and how the candidate is labelled.

Brand and MPN. A firmware project publishes boards under its own names, not the maker's catalogue numbers, so a record from
here is identified the way the project identifies it (brand = the project, or the maker id Betaflight publishes; MPN = the
page slug or the board name) and says so in its notes. Attaching it to the maker's own record (Holybro docs, Matek docs) is
the merge's job (CAT-018, SCR-026 aliases), never a guess here.

Counts from prose (CAT-028). The phrasings read include "16- PWM servo outputs", "3 general purpose serial ports", an ArduPilot
SERIALn -> UARTx list counted by its UART targets, and "STM32H743" or the family "STM32H7" when that is all the page names. The
phrase each count came from travels in `unmapped` (`uarts_from`, `motor_outputs_from`, `mcu_from`) ahead of everything else, so
it lands in the record's notes. A page that names its sensors as alternatives, per version or per product files no IMU list; the
reason and the sentence or the labels (`imus_unread`) travel in `unmapped` and the notes the same way (CAT-048). A count worked out
from stated figures (a total less the outputs its remark names for an LED or a servo, DECISIONS 6) carries derivation `computed`,
the statements it comes from (`derived_from`) and a note that those outputs were left out.

Field policy. `board_page_facts` reads MCU, IMUs, UART and PWM counts from the usual phrasings. The generic key/value parser
is trusted on these prose pages for mass and dimensions only ("Weight: 59.3g", "Dimensions: 84.8 * 44 * 12.4 mm"): on the
real Pixhawk 6C page it also reads the prose's "FMU Processor" and "Barometer" lines (mcu, has_baro; the page's two "Accel/Gyro"
lines read differently, so it types no IMUs), so those wait for the maker's spec table; the page's electrical lines are port and
rail ratings ("Max input voltage: 6V ... 0V to 10V") that name no cell count, and "32 Bit" is no current: the normaliser reads
neither. Every candidate notes what was read and what was left out (a mass or a size the typing gate keeps raw, with its
reason), and the statement behind every reading left out stays in `unmapped` with its value.
"""
from __future__ import annotations

import re
from html import unescape

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.firmware_targets import board_page_facts
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page, spec_pairs
from rotorforge_engine.catalog.ingest.normalise import derive_fields, normalise_record
from rotorforge_engine.schema.provenance import Derivation, Licence, PublisherClass

# FlightController fields (schema/components.py) a firmware source may fill; anything else the parsers return goes to `unmapped`
FC_FIELDS = frozenset({"mount_mm", "mcu", "imus", "uarts", "motor_outputs", "motor_pins", "firmware_support", "offboard_capable", "cells_min", "cells_max",
                       "bec", "has_baro", "has_osd", "has_blackbox", "can_ports", "power_w", "mass_g", "dims"})
PROSE_PAGE_FIELDS = frozenset({"mass_g", "dims"})  # the generic key/value parser is trusted for these on a firmware project's prose page
BRAND_NOTE = "brand and MPN are the firmware project's own names for the board; the maker's record (manufacturer docs) carries the catalogue brand and part number (CAT-018 merge)"


def article(html: str, pattern: str) -> tuple[str, bool]:
    """(the article part of a docs page, True) when `pattern` (one group) finds it, else (the whole page, False)."""
    m = re.search(pattern, html, re.S)
    return (m.group(1), True) if m else (html, False)


def page_title(html: str) -> str | None:
    """The <title> without the site suffix: 'Pixhawk 6C 6C Mini Flight Controller — Copter documentation' → 'Pixhawk 6C 6C Mini Flight Controller'."""
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    if not m:
        return None
    t = unescape(re.sub(r"\s+", " ", m.group(1))).strip()
    return re.split(r"\s+[—|]\s+", t, maxsplit=1)[0].strip() or None


def board_page_candidate(cap: RawCapture, html: str, *, firmware: str, publisher: str, brand: str, mpn: str, name: str | None, licence: Licence,
                         article_pattern: str) -> CandidateRecord:
    """One board page → one candidate: `board_page_facts` on the article (MCU, IMUs, UARTs, PWM outputs when the page states them),
    mass and dimensions from the generic key/value parser, plus the two facts the listing itself proves (firmware support, offboard capable)."""
    body, scoped = article(html, article_pattern)
    facts = board_page_facts(body)
    computed = facts.pop("computed", {})  # a count worked out from stated figures: derivation computed, with what and how (DECISIONS 6)
    fields = {k: v for k, v in facts.items() if k in FC_FIELDS}
    derived = {k: v for k, v in facts.items() if k.endswith("_from")}  # the phrase each count was read from (CAT-028)
    unread = {k: v for k, v in facts.items() if k.endswith("_unread")}  # why a list the page gives stays unread, with its sentence (CAT-048: imus)
    typing: list[str] = []
    typed_from: dict[str, str] = {}
    generic, unmapped, _tables = parse_component_page(body, "flight_controller", brand, mpn, name, notes=typing, typed_from=typed_from)
    for k in sorted(PROSE_PAGE_FIELDS):
        if k in generic and k not in fields:
            fields[k] = generic[k]
    dropped = sorted(k for k in generic if k not in PROSE_PAGE_FIELDS)
    for k, v in spec_pairs(body).items():  # the statement behind every reading left out stays in unmapped: no published value is lost
        if set(normalise_record({k: v}, "flight_controller")[0]) & set(dropped):
            unmapped.setdefault(k, v)
    fields["firmware_support"] = [firmware]
    fields["offboard_capable"] = True
    title = page_title(html)
    src = make_source(cap.url, publisher, PublisherClass.FIRMWARE_PROJECT, licence, title=title, retrieved_at=cap.fetched_at)
    rec = CandidateRecord(category="flight_controller", brand=brand, mpn=mpn, name=name or title or f"{brand} {mpn}", fields=fields, derivation=Derivation.PARSED_HTML,
                          unmapped={**derived, **unread, **{k: v[:120] for k, v in unmapped.items()}}, source=src, capture=cap)
    read = ", ".join(sorted(k for k in facts if not k.endswith(("_from", "_unread")))) or "nothing"
    how = f" ({'; '.join(f'{k[:-5]} from {v!r}' for k, v in derived.items())})" if derived else ""
    rec.notes.append(f"{publisher} board page, {'article body' if scoped else 'whole page (article marker not found)'}: board_page_facts read {read}{how}; "
                     f"key/value parser gave {', '.join(k for k in sorted(PROSE_PAGE_FIELDS) if k in generic) or 'no mass or dimensions'}")
    # the reason a mass or dimension the page states is not filed: the typing gate's (a module's and a baseboard's weights read
    # differently, a plain weight beside the weight with the cables) and, where the gate names none, the normaliser's (a weight without
    # the board's own cables, `derive_fields`)
    kept = [n for n in typing if n.startswith("kept raw: ") and (any(f" {k} " in f" {n} ".replace(",", " ") for k in PROSE_PAGE_FIELDS) or "part's mass" in n)]
    left = derive_fields("flight_controller", generic, unmapped, None, typed_from).left_out
    rec.notes += kept + [left[k] for k in sorted(PROSE_PAGE_FIELDS) if k in left and not any(f" {k} " in f" {n} ".replace(",", " ") for n in kept)]
    rec.notes.extend(f"{k.removesuffix('_unread')} not read: {v}" for k, v in unread.items())
    for k, (derived_from, how) in computed.items():
        if k in rec.fields:
            rec.field_derivation[k] = Derivation.COMPUTED
            rec.field_derived_from[k], rec.field_note[k] = list(derived_from), how
            rec.notes.append(f"{k} {how}")
    if dropped:
        rec.notes.append(f"key/value parser also read {', '.join(dropped)} from prose: not trusted on a firmware project's page, left out (the maker's table decides); "
                         "the statements stay in unmapped")
    rec.notes.append(f"firmware_support and offboard_capable: the board is on {publisher}'s supported list; every listed board takes MAVLink offboard commands (CAT-017)")
    rec.notes.append(BRAND_NOTE)
    return rec


def index_candidate(cap: RawCapture, *, firmware: str, publisher: str, brand: str, mpn: str, name: str, licence: Licence, title: str | None,
                    extra: dict[str, str]) -> CandidateRecord:
    """One row of a firmware project's board index → a candidate carrying the two facts the index proves (firmware support, offboard
    capable); the board's own page adds UARTs, outputs and sensors on the same component id."""
    src = make_source(cap.url, publisher, PublisherClass.FIRMWARE_PROJECT, licence, title=title, retrieved_at=cap.fetched_at)
    rec = CandidateRecord(category="flight_controller", brand=brand, mpn=mpn, name=name, fields={"firmware_support": [firmware], "offboard_capable": True},
                          derivation=Derivation.PARSED_HTML, unmapped=dict(extra), source=src, capture=cap)
    rec.notes.append(f"from {publisher}'s board index ({extra.get('section', 'listed')}): supported board, MAVLink offboard capable (CAT-017); UARTs, outputs and sensors come from its own page")
    if extra.get("discontinued") == "true":
        rec.notes.append("listed under discontinued boards: still supported by the firmware, no longer sold new")
    rec.notes.append(BRAND_NOTE)
    return rec
