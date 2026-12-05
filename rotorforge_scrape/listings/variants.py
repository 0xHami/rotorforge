"""Variants and units (SCR-020): a listing's option values become one label; the number of parts in the listing comes from the
title or the option text ("2 pcs", "set of 4", "pair", "4-pack"; "4PCS/Pair" is one pair) and is otherwise 1 with `units_inferred=False`. No category
default is invented: a propeller listing that does not say how many blades it sells is one unit until it says otherwise."""
from __future__ import annotations

import re
from collections.abc import Iterable

WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10, "twelve": 12}

# A size printed as diameter by pitch ('24.5" x 8.1', '12.5" x 4.3', '5x4.3x3') and a part bundled with the listing ('& 2x
# KDE-TPAHL-ML') state no count of what the listing sells (SCR-065): both are set apart before the count patterns read the text,
# so the pitch's whole number is never taken for a count of pieces.
_SIZE_FORM = re.compile(r"\d+(?:\.\d+)?\s*(?:\"|”|″|''|in\b|inch(?:es)?\b)?\s*[x×*]\s*\d+(?:\.\d+)?(?:\s*[x×*]\s*\d+(?:\.\d+)?)?")
_ADD_ON = re.compile(r"(?:&|\+|\bwith\b|\band\b)\s*\d+\s*[x×]\s*[a-z][\w-]*")

UNIT_PATTERNS: tuple[tuple[str, int | None], ...] = (
    (r"\b\d{1,3}\s*(?:pcs?|pieces?)\s*/\s*pairs?\b", 2),  # '4PCS/Pair': the pieces one pair is made of; the listing sells the pair
    (r"\b(\d{1,3})\s*(?:pcs?|pieces?|units?|count|ct)\b", None),
    (r"\b(?:set|pack|box|bag|lot|bundle|kit)\s+of\s+(\d{1,3})\b", None),
    (r"\b(\d{1,3})[\s-]*(?:pack|set)\b", None),
    (r"\bx\s?(\d{1,3})\b(?!\s*(?:mm|inch|in\b|\"|'|s\b))", None),
    (r"\b(\d{1,3})\s?x\b(?!\s*\d)", None),
    (r"\bqty\.?\s*:?\s*(\d{1,3})\b", None),
    (r"\b(\d{1,3})\s*cw\s*(?:\+|&|and|/)\s*(\d{1,3})\s*ccw\b", -1),  # 2 CW + 2 CCW → sum
    (r"\b(\d{1,3})\s*ccw\s*(?:\+|&|and|/)\s*(\d{1,3})\s*cw\b", -1),  # 2CCW+2CW (HQProp's order) → sum
    (r"\b(\d{1,3})\s*pairs?\b", -2),  # n pairs → 2n
    (r"\bpairs?\b", 2),
    (r"\b(?:twin|dual)[\s-]pack\b", 2),
    (r"\bquad[\s-]pack\b", 4),
    (r"\bsingle\b", 1),
)


def units_from_text(*texts: str | None) -> tuple[int, str | None]:
    """(units, the text that said so); (1, None) when nothing in the texts states a count. A size ('24.5" x 8.1') and a bundled
    part's count ('& 2x KDE-TPAHL-ML') are no count of what the listing sells."""
    for text in texts:
        if not text:
            continue
        low = text.lower()
        for word, n in WORD_NUMBERS.items():
            low = re.sub(rf"\b{word}\b(?=\s*(?:pcs?|pieces?|pack|pairs?))", str(n), low)
        low = _SIZE_FORM.sub(" ", _ADD_ON.sub(" ", low))
        for pat, fixed in UNIT_PATTERNS:
            m = re.search(pat, low)
            if not m:
                continue
            if fixed is None:
                n = int(m.group(1))
            elif fixed == -1:
                n = int(m.group(1)) + int(m.group(2))
            elif fixed == -2:
                n = 2 * int(m.group(1))
            else:
                n = fixed
            if 1 <= n <= 500:
                return n, m.group(0).strip()
    return 1, None


def variant_label(options: Iterable[str | None]) -> str | None:
    parts = [o.strip() for o in options if o and o.strip() and o.strip().lower() != "default title"]
    return " / ".join(parts) if parts else None


def split_variant_fields(label: str | None) -> dict[str, str]:
    """Named fields recognisable in a variant label: kv (e.g. 'KV1700' / '1700KV'), rotation (CW/CCW), colour, pitch."""
    out: dict[str, str] = {}
    if not label:
        return out
    m = re.search(r"\b(\d{3,4})\s*kv\b|\bkv\s*(\d{3,4})\b", label, re.I)
    if m:
        out["kv"] = m.group(1) or m.group(2)
    m = re.search(r"\b(ccw|cw)\b", label, re.I)
    if m:
        out["rotation"] = m.group(1).upper()
    m = re.search(r"\b(\d{1,2}(?:\.\d)?)\s*x\s*(\d{1,2}(?:\.\d+)?)\b", label)
    if m:
        out["diameter_in"], out["pitch_in"] = m.group(1), m.group(2)
    return out
