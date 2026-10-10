"""No new numbers (LLM-006): every number in the model's text must come from a tool result or from the user.

`numbers_in` finds the numbers in a text; `collect_numbers` gathers every number in the tool results (values and
numbers inside strings); `strip_unknown_numbers` replaces the ones the model made up with a marker and reports them.
Small integers 0–10 are always allowed (ordinals, list markers, "one or two questions"); a number is allowed when some
known number rounds to it at the precision the text used, or sits within half a percent of it (unit conversions and
re-rounding are not invention).
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

_NUM = re.compile(r"(?<![\w.])[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])[-+]?\d+(?:\.\d+)?")
ALWAYS_ALLOWED_MAX = 10
MARKER = "[number removed]"


def numbers_in(text: str) -> list[tuple[str, float]]:
    """(literal, value) for every number in the text, commas tolerated as thousands separators."""
    out: list[tuple[str, float]] = []
    for m in _NUM.finditer(text):
        lit = m.group(0)
        try:
            out.append((lit, float(lit.replace(",", ""))))
        except ValueError:
            continue
    return out


def collect_numbers(obj: Any, into: set[float] | None = None) -> set[float]:
    """Every number in a JSON-like structure, including numbers written inside strings."""
    pool: set[float] = set() if into is None else into
    if isinstance(obj, bool):
        return pool
    if isinstance(obj, (int, float)):
        pool.add(float(obj))
    elif isinstance(obj, str):
        for _, v in numbers_in(obj):
            pool.add(v)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            collect_numbers(k, pool)
            collect_numbers(v, pool)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            collect_numbers(v, pool)
    return pool


def _decimals(literal: str) -> int:
    return len(literal.split(".")[1]) if "." in literal else 0


def is_allowed(literal: str, value: float, pool: Iterable[float]) -> bool:
    if value == int(value) and 0 <= value <= ALWAYS_ALLOWED_MAX:
        return True
    nd = _decimals(literal)
    for p in pool:
        if p == value or round(p, nd) == value:
            return True
        if p != 0 and abs(p - value) / abs(p) <= 0.005:
            return True
        # the text may have rescaled a unit (g -> kg, mAh -> Ah, fraction -> percent)
        for f in (1000.0, 100.0, 0.001, 0.01):
            if round(p * f, nd) == value:
                return True
    return False


def strip_unknown_numbers(text: str, pool: Iterable[float]) -> tuple[str, list[str]]:
    """Replace every number that is not in the pool (nor always allowed) with MARKER; returns (text, stripped literals)."""
    pool_set = set(pool)
    stripped: list[str] = []

    def sub(m: re.Match[str]) -> str:
        lit = m.group(0)
        try:
            v = float(lit.replace(",", ""))
        except ValueError:
            return lit
        if is_allowed(lit, v, pool_set):
            return lit
        stripped.append(lit)
        return MARKER

    return _NUM.sub(sub, text), stripped
