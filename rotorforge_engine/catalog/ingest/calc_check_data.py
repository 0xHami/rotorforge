"""Published data the engine may use in the calculator check (PHY-004): motors' own thrust tables from candidates files and published
static propeller coefficients from UIUC files, as `calculator_check.PublishedMotor` and `PublishedPropeller`.

A table joins only when its provenance names a reliable publisher (the sourcing rule a build applies). A calculator's name for a
motor joins a record only through the `calc_match` key (brand, size code, KV, no contradicting series word): eCalc's "U8II
Pro-100" is T-Motor's "U8II Pro KV100", its "U8II-100" is not. A UIUC file joins the calculator's propeller type of the same
product line by APC's series code, which both names carry (`UIUC_CALCULATOR_TYPES`).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from ...calculator_check import PublishedMotor, PublishedPropeller
from ...schema.components import ThrustTable
from ...schema.provenance import FieldProvenance, PublisherClass, Source, is_reliable
from .base import read_candidates
from .calc_match import keys_agree, motor_key
from .uiuc_dat import prop_from_filename, static_coefficients

# UIUC's file-name family code -> (the calculator's propeller type of the same product line, brand, UIUC's series line). APC's series
# code is in both names: eCalc "APC SlowFly SF" / UIUC apcsf, eCalc "APC Electric E" / UIUC apce.
UIUC_CALCULATOR_TYPES: dict[str, tuple[str, str, str]] = {"apcsf": ("APC SlowFly SF", "APC", "Slow Flyer"), "apce": ("APC Electric E", "APC", "Thin Electric")}


def _attr(setup: object, name: str):
    return setup.get(name) if isinstance(setup, Mapping) else getattr(setup, name, None)


def _files(where: str | Path | Iterable[str | Path]) -> list[Path]:
    if isinstance(where, (str, Path)):
        p = Path(where)
        return sorted(p.glob("*.json")) if p.is_dir() else [p]
    return [Path(x) for x in where]


def published_motors(where: str | Path | Iterable[str | Path], setups: Iterable[object] = ()) -> list[PublishedMotor]:
    """Motors with published thrust tables in candidates files (a directory's `*.json`, one file, or a list of files; the
    `write_candidates` layout). One entry per motor record that keeps at least one reliably sourced table, in file order; the
    record's KV only when it states one. The motor names of `setups` (dicts or objects with motor_brand, motor_mpn and motor_kv, as
    `CalculatorSetup` writes them) whose key agrees with the record's become its aliases. `source` names the document's URL,
    publisher, derivation and read date; `source_record` and `table_provenance` carry the first kept table's source and provenance as
    the catalogue holds them (the build's uncertainty for that publisher and derivation)."""
    setups = list(setups)
    out: list[PublishedMotor] = []
    for f in _files(where):
        sources, comps = read_candidates(f)
        src_by_id = {s.id: s for s in sources}
        for c in comps:
            if c.get("category") != "motor" or not c.get("thrust_tables"):
                continue
            tables: list[ThrustTable] = []
            text = None
            first: tuple[Source, FieldProvenance] | None = None
            for t in c["thrust_tables"]:
                prov = t.get("provenance") or (c.get("provenance") or {}).get("thrust_tables") or {}
                src = src_by_id.get(str(prov.get("source_id") or ""))
                if src is None or not is_reliable(PublisherClass(src.publisher_class)):
                    continue
                tables.append(ThrustTable.model_validate(t))
                text = text or f"{src.url} ({src.publisher}, {prov.get('derivation')}, {src.retrieved_at.isoformat()})"
                first = first or (src, FieldProvenance.model_validate({k: prov[k] for k in ("source_id", "derivation", "retrieved_at") if prov.get(k)}))
            if not tables:
                continue
            brand, mpn, kv = c.get("brand") or "", c.get("mpn") or "", c.get("kv")
            key = motor_key(brand, mpn, kv)
            aliases = tuple(dict.fromkeys(str(_attr(s, "motor_mpn")) for s in setups
                                          if keys_agree(motor_key(str(_attr(s, "motor_brand") or ""), str(_attr(s, "motor_mpn") or ""), _attr(s, "motor_kv")), key)))
            out.append(PublishedMotor(brand, mpn, kv, tuple(tables), text or "", aliases, source_record=first[0] if first else None,
                                      table_provenance=first[1] if first else None))
    return out


def uiuc_propeller(text: str, url: str, retrieved_at: str, blades: int | None = None) -> PublishedPropeller | None:
    """A UIUC static file -> published coefficients (median CT and CP over its RPM points, `uiuc_dat.static_coefficients`) for the
    calculator's propeller type of the same product line. None for a family `UIUC_CALCULATOR_TYPES` does not hold, a sweep or
    geometry file, or a file without coefficients. UIUC states no blade count: `blades` stays None unless the caller has a source."""
    info = prop_from_filename(url)
    if info is None or info["kind"] != "static" or info["family"] not in UIUC_CALCULATOR_TYPES:
        return None
    s = static_coefficients(text)
    if s["ct0"] is None or s["cp0"] is None:
        return None
    ctype, brand, series = UIUC_CALCULATOR_TYPES[info["family"]]
    lo, hi = s["rpm_range"]
    return PublishedPropeller(ctype, brand, series, info["diameter_in"], info["pitch_in"], blades, s["ct0"], s["cp0"],
                              f"{url} (UIUC Applied Aerodynamics Group, parsed_dat, {retrieved_at}; median of {s['points']} static points, {lo:.0f} to {hi:.0f} RPM)")
