"""KDE Direct (SCR-013, reference adapter): a Shopify site, so discovery is `products.json` (structured, complete), product pages
carry the specification tables the engine's HTML parser reads, and datasheet PDFs live on cdn.shopify.com (linked files,
SCR-018). Terms silent and robots allowed, so the pages are read at the robots pacing; licence unknown (the register row: the
copyright clause permits copying for ordering or promoting KDE Direct products alone).

The category comes from KDE's own words: the title first where it names an accessory or a part other than the product type
says (KDE files its programming adapter and its UBECs under 'Electronic Speed Controllers'), then the store's product type,
matched whole. The accessory types ('Motor Shafts', 'Propeller Adapters', 'Replacements', 'Torque Wrench', 'Bullet Connectors',
'KDECAN Bus Wires') and any type not in the map name no catalogue part, so those records are held for a human: a keyword in
the type or title is no evidence ('Motor Shafts' is not a motor, a hex 'Blade' is not a propeller). Only an empty product type
falls back to the keyword rule over title and URL."""
from __future__ import annotations

import html as _html
import re

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

# a propeller page's 'Includes:' statement, one per turning direction: 'Two (2) KDE Direct Propeller Blades, 12.5" x 4.3, Dual-Edition (CW
# Matched Pair)' prints the blades of that direction's propeller, its size and its direction (the saved KDE-CF125-DP and -TP pages)
_INCLUDES = re.compile(r"\b[A-Za-z]+\s*\((\d+)\)\s*KDE Direct Propeller Blades,\s*(\d+(?:\.\d+)?)\"\s*x\s*(\d+(?:\.\d+)?),\s*"
                       r"[A-Za-z]+-Edition\s*\((CW|CCW)\s+Matched\s+(?:Pair|Set)\)", re.I)


def page_words(content: bytes) -> str:
    """A page's visible text, whitespace collapsed (scripts and styles dropped)."""
    t = content.decode("utf-8", "replace")
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", t, flags=re.S | re.I)
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", t)).split())


def includes_fields(text: str) -> tuple[dict[str, float | int], str] | None:
    """A KDE propeller's blades, propellers per pack, diameter and pitch as its 'Includes:' statement prints them, with the statement
    quoted: one '<N> (N) ... (CW|CCW Matched Pair|Set)' clause per propeller in the pack ('Two (2) ... 12.5" x 4.3 ... (CW Matched Pair)'
    and its CCW twin give blades 2, units_per_pack 2, 12.5 x 4.3). None when the page prints no such clause, or clauses that disagree on
    the blades or the size, or two of one direction."""
    found = [(int(n), float(d), float(p), hand.upper()) for n, d, p, hand in _INCLUDES.findall(text)]
    if not found or len({(n, d, p) for n, d, p, _ in found}) != 1 or len({h for *_, h in found}) != len(found):
        return None
    n, d, p, _ = found[0]
    quote = "; ".join(m.group(0) for m in _INCLUDES.finditer(text))
    return {"blades": n, "units_per_pack": len(found), "diameter_in": d, "pitch_in": p}, quote

PRODUCT_TYPE_TO_CATEGORY = {
    "brushless motors": "motor", "motors": "motor", "multi-rotor brushless motors": "motor", "uas brushless motors": "motor",
    "electronic speed controllers": "esc", "esc": "esc", "escs": "esc", "uas electronic speed controllers": "esc",
    "propeller blades": "propeller", "propellers": "propeller", "props": "propeller",
}
# phrases in KDE's titles that decide the category whatever the product type says (None: an accessory, no catalogue part);
# 'adapter' covers the Device Manager Adapter, the Propeller Adapters and the Propeller Blade Adapters
TITLE_CATEGORY: tuple[tuple[str, str | None], ...] = (
    ("battery eliminator circuit", "regulator"), ("adapter", None), ("replacement kit", None), ("hex blade", None),
)


_CONTROL_LEAD = re.compile(r"^esc\s+control\s+leads?$", re.I)  # 'ESC Control Lead: 22 AWG, 3-Wire JR (W-R-B)'
_THREE_WIRE = re.compile(r"\b(?:3|three)[\s-]*wire\b", re.I)


def _one_control_lead(rec: CandidateRecord) -> CandidateRecord:
    """An ESC's channel count where its page prints its control lead (DECISIONS.md section 6): one control lead of three wires
    ('ESC Control Lead: 22 AWG, 3-Wire JR (W-R-B)': signal, supply and ground) takes one throttle signal, so the ESC drives one
    motor; computed, with the line quoted. A typed count stands; two control lead lines, or a lead that is no three-wire lead,
    file none."""
    if "channels" in rec.fields:
        return rec
    leads = [(k, v) for k, v in rec.unmapped.items() if _CONTROL_LEAD.match(k.strip())]
    if len(leads) == 1 and _THREE_WIRE.search(leads[0][1]):
        k, v = leads[0]
        rec.fields["channels"] = 1
        rec.field_derivation["channels"] = Derivation.COMPUTED
        rec.field_note["channels"] = f"channels 1: the page's '{k}: {v}' prints one control lead of three wires, which takes one throttle signal for one motor"
    return rec


class KDEAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        t = (title or "").lower()
        for phrase, cat in TITLE_CATEGORY:
            if phrase in t:
                return cat
        key = (product_type or "").strip().lower()
        if key:
            return PRODUCT_TYPE_TO_CATEGORY.get(key)
        return super().category_of(url, product_type, title, tags)

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The engine's parse, and on a propeller page the blades, the propellers per pack and the size its 'Includes:' statement
        prints (`includes_fields`), each with the statement in its note; a field the parse already typed stands, and one the statement
        contradicts is left out with both named. On an ESC page, the one channel its one control lead gives (`_one_control_lead`)."""
        rec = super().parse_specs(cap, content, category, mpn, name)
        if category == "esc":
            return _one_control_lead(rec)
        if category != "propeller":
            return rec
        read = includes_fields(page_words(content))
        if read is None:
            return rec
        values, quote = read
        for f, v in values.items():
            typed = rec.fields.get(f)
            if typed is None:
                rec.fields[f] = v
                rec.field_note[f] = f"{f} {v:g} as printed in the page's statement 'Includes: {quote}'"
            elif float(typed) != float(v):
                del rec.fields[f]
                rec.notes.append(f"{f} left out: the parse gives {typed:g}, the page's 'Includes:' statement {v:g}")
        return rec


KDE = register(KDEAdapter(
    name="kde", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=("https://www.kdedirect.com/products.json",), file_hosts=("cdn.shopify.com",),
    product_url_patterns=(r"kdedirect\.com/products/[a-z0-9-]+",), brand="KDE Direct",
    mpn_pattern=r"\b(KDE\d{3,4}[A-Z]{0,3}-\d{2,4}[A-Z]{0,2}(?:-[A-Z0-9]+)?|KDE-?[A-Z]{2,4}\d{2,3}[A-Z-]*\d*[A-Z]*)\b",
    status="built", note="terms silent, robots allowed; licence unknown (the copyright clause permits copying for one purpose)"))
