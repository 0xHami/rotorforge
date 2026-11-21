"""Calculator records joined to the manufacturer records they describe (CAT-035).

eCalc names a motor its own way ("Antigravity MN2806-400", "XING Camo X2207-2750KV", "KDE2306XF-2050") and the
manufacturers theirs ("U8II Pro KV100" on the T-Motor store, "XING E PRO 2306" with the KV in a field on iFlight's,
"KDE2306XF-2050" on KDE's). A calculator record joins a manufacturer record only when both reduce to the same key:

- brand through `BRAND_ALIASES` (KDEDirect, KDE and KDE Direct are one brand);
- size code: the stator digits of the first part code (2207, 2306, 6213, 13842; KDE's 500 class), the letters glued before
  and after them kept apart as the stator marks (MN, X, BL before; XF, SL after) and a generation mark kept on it (2216II,
  6007II); without a stator, a series code (U8II, AM40);
- KV: the KV field and the KV the name states ("-2750KV", "KV100", or a bare number after the size code, "-920"). A record
  whose field and name differ keeps both, so a parse slip on one side (a KV field of 2.05 on a "KDE2306XF-2050" record, as
  candidates read before thousands separators were parsed carry) still meets the calculator through the part number and the
  merge flags the field. An extra figure that agrees with no motor of the same brand and size
  (EMAX's winding code in "BL2210-25") changes nothing.

Two keys agree when brand and size are equal, a KV of one is within `KV_TOLERANCE_RPM_PER_V` of a KV of the other, and
nothing contradicts: a stator mark that differs from the other side's mark in the same place (MN2212 is not MT2212, V2216 is
not X2216; a mark one side leaves out is no contradiction), or a series word (the rest of the name without noise and brand
words: XING, XING2, Camo, Pro, HP, G3) that is neither a word nor a mark of the other side (XING Camo is not XING-E Pro).
Names never choose between candidates: two catalogue motors on one key leave the calculator record unmatched as ambiguous,
and a contradiction vetoes a single candidate. No similarity score, no language model: equal strings and equal numbers only.

The merge keeps the manufacturer record and its id: fields it lacks join with the calculator's provenance, fields both carry
keep the manufacturer value, and a disagreement above the tolerance sets `source_conflict` through the cross-source rule
(`validate.cross_source_conflicts`). Io and its test voltage join only as the calculator's own pair, never one beside the
other source's partner (`PAIRED_FIELDS`). `promote` runs `apply_calculator_records` after `merge_candidates`; a calculator
record that matches nothing is not promoted alone and the run report says why.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, TypeGuard

from ...schema.provenance import Derivation, PublisherClass
from ..validate import Finding, cross_source_conflicts
from .merge import merge_candidates, part_key, read_date

# Spellings of one brand -> the spelling keys compare. Shared with the listing matcher (rotorforge_scrape.listings.match).
BRAND_ALIASES: dict[str, str] = {"kde": "kde direct", "kdedirect": "kde direct", "t-motor": "t-motor", "tmotor": "t-motor", "t motor": "t-motor",
                                 "apc propellers": "apc", "apc props": "apc"}

# Words that never tell two motors of one brand apart (they describe the product page, not the part).
NOISE_WORDS = frozenset({"motor", "motors", "brushless", "outrunner", "fpv", "drone", "uav", "uas", "suas", "multirotor", "multicopter",
                         "multi", "rotor", "series", "type", "for", "the", "and", "with", "black", "edition", "version", "new", "kv", "rpm"})

# Two published KVs name the same winding when they differ by at most this much (rounding of an integer figure; the
# listing matcher uses the same rule).
KV_TOLERANCE_RPM_PER_V = 1.0

# Fields that state one measurement together (io_a is the no-load current at io_at_v volts). A pair joins only when the
# manufacturer record states no member of it and the calculator states its first member, so the merged record never pairs one
# source's figure with the other's: a manufacturer Io stated without its voltage does not take eCalc's 10 V.
PAIRED_FIELDS: tuple[tuple[str, ...], ...] = (("io_a", "io_at_v"),)

NO_CANDIDATE = "no candidate"
KV_DIFFERS = "KV differs"
SIZE_DIFFERS = "size differs"
SERIES_DIFFERS = "series differs"
AMBIGUOUS = "ambiguous"
NO_SIZE = "no size code"
NO_KV = "no KV"
NOT_A_MOTOR = "not a motor"

_NUM = r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?"
_KV_SUFFIX = re.compile(r"(?<![A-Za-z0-9.,])" + _NUM + r"\s*kv\b", re.IGNORECASE)  # 2750KV, 1480 KV
_KV_PREFIX = re.compile(r"\bkv\s*" + _NUM + r"(?![0-9])", re.IGNORECASE)  # KV100, KV 350
_TOKEN = re.compile(r"[A-Za-z0-9]+(?:\.[0-9]+)?")
_STATOR = re.compile(r"^([A-Za-z]*)(\d{3,5})([A-Za-z]*)$")
_SERIES_CODE = re.compile(r"^([A-Za-z]{1,3})(\d{1,2})(ii|iii|iv)?$", re.IGNORECASE)
_ROMAN = frozenset({"ii", "iii", "iv"})
# Keys a record carries that are not spec fields: identity, bookkeeping (the capture, the sources and the candidates file a
# database row was uploaded from) and the conflict flag the merge sets itself.
_IDENTITY = frozenset({"id", "category", "brand", "mpn", "name", "provenance", "datasheet_url", "notes", "capture", "sources", "source",
                       "candidates_file", "source_conflict", "sku_aliases"})


@dataclass(frozen=True)
class MotorKey:
    """What a motor name reduces to. `size` None or `kvs` empty means the record cannot be matched (it stays absent, never guessed).
    `prefix` and `suffix` are the stator marks: the letters glued before and after the stator digits, brand letters left out."""

    brand: str
    size: str | None
    kvs: tuple[float, ...] = ()
    words: frozenset[str] = frozenset()
    prefix: str = ""
    suffix: str = ""

    @property
    def marks(self) -> frozenset[str]:
        """Both stator marks, for excusing a series word the other side writes glued to its stator."""
        return frozenset(m for m in (self.prefix, self.suffix) if m)

    def describe(self) -> str:
        kv = "/".join(f"{k:g}" for k in self.kvs) or "no"
        return f"{self.size or 'no size'} at {kv} KV"

    def code(self) -> str:
        """The stator code as the marks and size spell it (MN2806, 2306XF), for the run report."""
        return f"{self.prefix.upper()}{self.size or ''}{self.suffix.upper()}"


@dataclass
class Pair:
    calculator: dict
    manufacturer: dict


@dataclass
class Unmatched:
    record: dict
    reason: str  # one of the reason constants above
    detail: str  # the numbers and names behind the reason

    @property
    def label(self) -> str:
        return f"{self.record.get('brand')} {self.record.get('mpn')}"


@dataclass
class CalcMatch:
    matched: list[Pair] = field(default_factory=list)
    unmatched: list[Unmatched] = field(default_factory=list)


@dataclass
class Joined:
    """One calculator record matched to one manufacturer record and merged into it (possibly adding no field: the shared fields are
    still compared)."""

    manufacturer_id: str
    calculator: str  # "<brand> <mpn>" of the calculator entry
    fields: list[str]  # calculator fields that joined
    held_back: list[str]  # calculator fields of a pair kept out: the manufacturer states a member, or the calculator lacks the first
    conflicts: list[Finding]
    # the part keys (`merge.part_key`) of the two records, so a caller can trace every input document to the part it joined
    manufacturer_key: tuple[str, str] = ("", "")
    calculator_key: tuple[str, str] = ("", "")


@dataclass
class CalcReport:
    joined: list[Joined] = field(default_factory=list)
    unmatched: list[Unmatched] = field(default_factory=list)
    conflicts: list[Finding] = field(default_factory=list)


def brand_key(brand: str | None, aliases: Mapping[str, str] | None = None) -> str:
    """The comparable form of a brand: lower case, whitespace collapsed, aliases resolved, punctuation dropped."""
    low = re.sub(r"\s+", " ", (brand or "").lower().strip())
    low = (BRAND_ALIASES if aliases is None else aliases).get(low, low)
    return re.sub(r"[^a-z0-9]+", "", low)


def _brand_words(brand: str | None) -> frozenset[str]:
    key = brand_key(brand)
    words = {w for w in re.split(r"[^a-z0-9]+", (brand or "").lower()) if w} | {key}
    for spelling, canonical in BRAND_ALIASES.items():
        if brand_key(canonical) == key:
            words |= {w for w in re.split(r"[^a-z0-9]+", spelling) if w} | {re.sub(r"[^a-z0-9]+", "", spelling)}
    return frozenset(w for w in words if w)


def _figure(whole: str, frac: str | None) -> float:
    return float(whole.replace(",", "") + (f".{frac}" if frac else ""))


def _is_number(v: object) -> TypeGuard[float]:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def motor_key(brand: str | None, name: str | None, kv: float | None = None) -> MotorKey:
    """Reduce a motor name to its key. Assumes `name` is a part number or a short product name (the record's MPN): text in
    parentheses is a combo or a note and is dropped, eCalc's '²' mark is no figure, and the rest is read with Unicode compatibility
    forms folded (NFKC, as the part's identity reads it: T-Motor's 'U8Ⅱ' with the Roman numeral is 'U8II'); `kv` is the record's
    KV field, None when it has none."""
    bwords = _brand_words(brand)
    text = unicodedata.normalize("NFKC", re.sub(r"\([^)]*\)", " ", name or "").replace("²", " "))
    kvs: list[float] = [float(kv)] if _is_number(kv) and kv > 0 else []

    def _take(m: re.Match[str]) -> str:
        kvs.append(_figure(m.group(1), m.group(2)))
        return " "

    text = _KV_PREFIX.sub(_take, _KV_SUFFIX.sub(_take, text))
    tokens: list[tuple[str, str]] = []  # (token, the separator before it)
    prev = 0
    for m in _TOKEN.finditer(text):
        tokens.append((m.group(0), text[prev:m.start()]))
        prev = m.end()
    size: str | None = None
    prefix = suffix = ""
    used: set[int] = set()
    at = -1
    for i, (tok, sep) in enumerate(tokens):
        st = _STATOR.match(tok)
        if not st:
            continue
        pre, digits, suf = st.group(1), st.group(2), st.group(3)
        after_code = i > 0 and "-" in sep and any(ch.isdigit() for ch in tokens[i - 1][0])
        if not pre and not suf and (len(digits) < 4 or after_code):
            continue  # a bare number hyphenated to a code (AM40-1880, 0705-15000) sits where the KV or a winding goes, not a size
        size = digits
        if suf.lower() in _ROMAN:
            size, suf = size + suf.upper(), ""
        prefix = "" if pre.lower() in bwords else pre.lower()  # KDE2306XF: the brand letters are no mark
        suffix = "" if suf.lower() in bwords else suf.lower()
        at = i
        break
    if size is None:
        for i, (tok, _sep) in enumerate(tokens):
            sc = _SERIES_CODE.match(tok)
            if sc:
                size, at = (sc.group(1) + sc.group(2) + (sc.group(3) or "")).upper(), i
                break
    if size is not None:
        used.add(at)
        nxt = at + 1
        if nxt < len(tokens) and tokens[nxt][0].lower() in _ROMAN:  # "2216 II": the generation written apart
            size += tokens[nxt][0].upper()
            used.add(nxt)
            nxt += 1
        if nxt < len(tokens) and tokens[nxt][0].isdigit() and len(tokens[nxt][0]) <= 5 and "-" in tokens[nxt][1]:
            kvs.append(float(int(tokens[nxt][0])))  # "-920" after the size code
            used.add(nxt)
    words = set()
    for i, (tok, _sep) in enumerate(tokens):
        low = tok.lower()
        if i in used or re.fullmatch(r"[0-9.]+", low) or low in NOISE_WORDS or low in bwords:
            continue
        words.add(low)
    return MotorKey(brand=brand_key(brand), size=size, kvs=tuple(sorted({round(k, 3) for k in kvs if k > 0})),
                    words=frozenset(words), prefix=prefix, suffix=suffix)


def record_key(record: Mapping[str, Any]) -> MotorKey:
    """The key of a candidate record: its MPN with its KV field; the product name when the MPN carries no size code."""
    kv = record.get("kv")
    kvf = float(kv) if _is_number(kv) else None
    key = motor_key(record.get("brand"), record.get("mpn"), kvf)
    if key.size is None and record.get("name"):
        key = motor_key(record.get("brand"), record.get("name"), kvf)
    return key


def kv_agrees(a: MotorKey, b: MotorKey) -> bool:
    return any(abs(x - y) <= KV_TOLERANCE_RPM_PER_V for x in a.kvs for y in b.kvs)


def series_agrees(a: MotorKey, b: MotorKey) -> bool:
    """No series word of one side is missing from the other's words and marks."""
    return a.words <= (b.words | b.marks) and b.words <= (a.words | a.marks)


def marks_agree(a: MotorKey, b: MotorKey) -> bool:
    """No stator mark differs from the other side's mark in the same place (MN2212 against MT2212, V2216 against X2216); a mark
    that only one side writes is no contradiction (eCalc's MN2806 and a store's 2806 may be one motor)."""
    return all(not x or not y or x == y for x, y in ((a.prefix, b.prefix), (a.suffix, b.suffix)))


def keys_agree(a: MotorKey, b: MotorKey) -> bool:
    """Same brand, same size code, a shared KV, no contradicting stator mark and no contradicting series word: the test the eCalc
    reader's targets use."""
    return (a.brand == b.brand and a.size is not None and a.size == b.size and kv_agrees(a, b) and marks_agree(a, b)
            and series_agrees(a, b))


def is_calculator_record(record: Mapping[str, Any]) -> bool:
    """Every field of the record was read from a calculator UI (derivation read_calculator)."""
    ders = [p.get("derivation") for p in (record.get("provenance") or {}).values() if isinstance(p, Mapping)]
    return bool(ders) and all(d == Derivation.READ_CALCULATOR.value for d in ders)


def split_calculator_records(records: Iterable[dict]) -> tuple[list[dict], list[dict]]:
    """(calculator records, every other record), input order kept."""
    calc: list[dict] = []
    rest: list[dict] = []
    for r in records:
        (calc if is_calculator_record(r) else rest).append(r)
    return calc, rest


def manufacturer_motors(records: Iterable[dict], publisher_of: Mapping[str, PublisherClass]) -> list[dict]:
    """Motor records with at least one field from a manufacturer's own document: the records a calculator entry may join."""
    out: list[dict] = []
    for r in records:
        if r.get("category") != "motor" or is_calculator_record(r):
            continue
        prov = (r.get("provenance") or {}).values()
        if any(isinstance(p, Mapping) and publisher_of.get(p.get("source_id", "")) == PublisherClass.MANUFACTURER for p in prov):
            out.append(r)
    return out


def _names(cands: list[tuple[dict, MotorKey]]) -> str:
    return ", ".join(sorted({f"{r.get('mpn')} ({r.get('id')})" for r, _k in cands}))


def _kv_list(cands: list[tuple[dict, MotorKey]]) -> str:
    return ", ".join(sorted({f"{v:g}" for _r, k in cands for v in k.kvs}, key=float))


def _judge(rec: dict, key: MotorKey, held: list[tuple[dict, MotorKey]], brand: str) -> tuple[dict | None, Unmatched | None]:
    if key.size is None:
        return None, Unmatched(rec, NO_SIZE, f"no stator or series code in '{rec.get('mpn')}'")
    if not key.kvs:
        return None, Unmatched(rec, NO_KV, "no KV in the record's field or name")
    same_brand = [(r, k) for r, k in held if k.brand == key.brand]
    if not same_brand:
        return None, Unmatched(rec, NO_CANDIDATE, f"no {brand} motor held")
    same_size = [(r, k) for r, k in same_brand if k.size == key.size]
    keyed = [(r, k) for r, k in same_size if kv_agrees(key, k)]
    kv = "/".join(f"{v:g}" for v in key.kvs)
    if not keyed:
        if same_size:
            return None, Unmatched(rec, KV_DIFFERS, f"{brand} {key.size} is held at {_kv_list(same_size)} KV ({_names(same_size)}); the calculator states {kv}")
        same_kv = [(r, k) for r, k in same_brand if kv_agrees(key, k)]
        if same_kv:
            sizes = ", ".join(sorted({str(k.size) for _r, k in same_kv}))
            return None, Unmatched(rec, SIZE_DIFFERS, f"{brand} at {kv} KV is held at size {sizes} ({_names(same_kv)}); the calculator names {key.size}")
        return None, Unmatched(rec, NO_CANDIDATE, f"no {brand} motor held at size {key.size} or at {kv} KV")
    if len(keyed) > 1:
        return None, Unmatched(rec, AMBIGUOUS, f"{len(keyed)} catalogue motors share {brand} {key.describe()}: {_names(keyed)}")
    r, k = keyed[0]
    if not marks_agree(key, k):
        return None, Unmatched(rec, SERIES_DIFFERS, f"{r.get('mpn')} ({r.get('id')}) shares {brand} {key.size} at {kv} KV but its stator code is {k.code()}; the calculator's is {key.code()}")
    if not series_agrees(key, k):
        theirs = ", ".join(sorted(k.words)) or "none"
        ours = ", ".join(sorted(key.words)) or "none"
        return None, Unmatched(rec, SERIES_DIFFERS, f"{r.get('mpn')} ({r.get('id')}) shares {brand} {key.size} at {kv} KV but its series words are {theirs}; the calculator's are {ours}")
    return r, None


def match(calculator_records: Iterable[dict], manufacturer_records: Iterable[dict]) -> CalcMatch:
    """Pair each calculator record with the one manufacturer record of its key, or leave it unmatched with the reason.

    Assumes one record per catalogue part (promote merges documents of one brand and MPN first) and one per calculator entry.
    Two calculator records that would both join the same manufacturer record are both left unmatched: which one is the part
    cannot be told from the names."""
    held = [(r, record_key(r)) for r in manufacturer_records]
    held = [(r, k) for r, k in held if k.size is not None and k.kvs]
    verdicts: list[tuple[dict, dict | None, Unmatched | None]] = []
    for rec in calculator_records:
        if rec.get("category") != "motor":
            verdicts.append((rec, None, Unmatched(rec, NOT_A_MOTOR, f"category {rec.get('category')}: only motors are matched to manufacturer records")))
            continue
        target, why = _judge(rec, record_key(rec), held, str(rec.get("brand")))
        verdicts.append((rec, target, why))
    claims: dict[int, list[dict]] = {}
    for rec, target, _why in verdicts:
        if target is not None:
            claims.setdefault(id(target), []).append(rec)
    out = CalcMatch()
    for rec, target, why in verdicts:
        if target is None:
            out.unmatched.append(why if why is not None else Unmatched(rec, NO_CANDIDATE, "no catalogue motor"))
            continue
        rivals = claims[id(target)]
        if len(rivals) > 1:
            others = ", ".join(sorted(f"{o.get('brand')} {o.get('mpn')}" for o in rivals))
            out.unmatched.append(Unmatched(rec, AMBIGUOUS, f"calculator entries {others} all name {target.get('mpn')} ({target.get('id')})"))
            continue
        out.matched.append(Pair(calculator=rec, manufacturer=target))
    return out


def _absent(v: object) -> bool:
    return v is None or v == [] or v == {} or v == ""


def _held_pairs(manufacturer: Mapping[str, Any], calculator: Mapping[str, Any]) -> set[str]:
    """The members of every pair the calculator may not join: the manufacturer states a member, or the calculator lacks the first."""
    held: set[str] = set()
    for pair in PAIRED_FIELDS:
        if any(not _absent(manufacturer.get(f)) for f in pair) or _absent(calculator.get(pair[0])):
            held |= set(pair)
    return held


def merge_calculator(manufacturer: Mapping[str, Any], calculator: Mapping[str, Any], tolerance: float = 0.08) -> tuple[dict, Joined]:
    """The manufacturer record, under its own id, with the calculator's fields it lacks.

    A joined field carries the calculator's FieldProvenance (source, derivation read_calculator, date) with a note naming the
    calculator entry; a field both records carry keeps the manufacturer's value and provenance. The fields of a pair (io_a with
    io_at_v) join only together from the calculator: when the manufacturer states a member, the calculator's others are held back,
    and a voltage without the calculator's Io is held back too. Numeric disagreement above the tolerance on a shared field sets
    `source_conflict` (`cross_source_conflicts`). Inputs are not changed."""
    merged = deepcopy(dict(manufacturer))
    prov: dict[str, Any] = dict(merged.get("provenance") or {})
    c_prov = calculator.get("provenance") or {}
    label = f"{calculator.get('brand')} {calculator.get('mpn')}"
    joined: list[str] = []
    held_back: list[str] = []
    held_pairs = _held_pairs(manufacturer, calculator)
    for k, v in calculator.items():
        if k in _IDENTITY or _absent(v) or not _absent(merged.get(k)):
            continue
        if k in held_pairs:
            held_back.append(k)
            continue
        merged[k] = deepcopy(v)
        p = c_prov.get(k)
        if isinstance(p, Mapping):
            note = "; ".join(n for n in (p.get("note"), f"calculator entry {label}") if n)
            prov[k] = {**p, "note": note}
        joined.append(k)
    merged["provenance"] = prov
    same_part = {**dict(calculator), "id": manufacturer.get("id"), "brand": manufacturer.get("brand"), "mpn": manufacturer.get("mpn")}
    conflicts = cross_source_conflicts([dict(manufacturer), same_part], tolerance)
    merged["source_conflict"] = bool(manufacturer.get("source_conflict") or calculator.get("source_conflict") or conflicts)
    note = f"calculator entry {label} joined: {', '.join(joined) or 'no field'}" + (f"; held back: {', '.join(held_back)}" if held_back else "")
    merged["notes"] = "; ".join(n for n in (manufacturer.get("notes"), note) if n)
    return merged, Joined(manufacturer_id=str(manufacturer.get("id")), calculator=label, fields=joined, held_back=held_back, conflicts=conflicts,
                          manufacturer_key=part_key(manufacturer), calculator_key=part_key(calculator))


def apply_calculator_records(records: list[dict], calculator_records: list[dict], publisher_of: Mapping[str, PublisherClass],
                             tolerance: float = 0.08) -> tuple[list[dict], CalcReport]:
    """Merge the calculator records into the manufacturer motors among `records` (the other candidates, already merged per
    part by `merge_candidates`). Reads of one calculator entry are first merged with each other, the newest read winning a tie.
    Returns `records` with each matched manufacturer record replaced by its merged form, in the same order, and the report:
    what joined where, the calculator records not promoted with their reasons, and the conflict findings."""
    report = CalcReport()
    if not calculator_records:
        return list(records), report
    newest_first = sorted(calculator_records, key=read_date, reverse=True)
    calc, calc_conflicts = merge_candidates(newest_first, publisher_of, tolerance)
    report.conflicts.extend(calc_conflicts)
    result = match(calc, manufacturer_motors(records, publisher_of))
    report.unmatched = result.unmatched
    replaced: dict[int, dict] = {}
    for pair in result.matched:
        merged, joined = merge_calculator(pair.manufacturer, pair.calculator, tolerance)
        replaced[id(pair.manufacturer)] = merged
        report.joined.append(joined)
        report.conflicts.extend(joined.conflicts)
    return [replaced.get(id(r), r) for r in records], report


def targets_for_calculator(manufacturer_records: Iterable[Mapping[str, Any]]) -> list[MotorKey]:
    """The keys of the motors held, for the eCalc reader's targeted list (`read_motor_records(targets=)`): one per distinct key,
    sorted. Calculator records and records without a size code or a KV are skipped."""
    keys: dict[MotorKey, None] = {}
    for r in manufacturer_records:
        if r.get("category") != "motor" or is_calculator_record(r):
            continue
        k = record_key(r)
        if k.size is not None and k.kvs:
            keys.setdefault(k, None)
    return sorted(keys, key=lambda k: (k.brand, k.size or "", k.kvs, sorted(k.words), k.prefix, k.suffix))
