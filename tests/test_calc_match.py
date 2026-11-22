"""CAT-035: calculator records matched to the manufacturer motors the catalogue holds and merged under the manufacturer id.

Every record is an excerpt of a real candidates file: `tests/fixtures/ingest/calc_match/` holds eCalc motors read on 2026-11-07
and the KDE Direct, iFlight and T-Motor records they should and should not meet (the README there and the `excerpt` key of each
file name the origin). The match is deterministic: brand through the alias table, size code, KV; a stator mark or a series word
that contradicts the other side vetoes a single candidate; two catalogue motors on one key leave the record unmatched with the
reason. Records marked constructed are a real record with one name or field changed, to show a rule the real files lack a case of."""
from __future__ import annotations

import json
import random
import shutil
from datetime import date
from pathlib import Path

from rotorforge_engine import Catalogue
from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.calc_match import (
    AMBIGUOUS,
    KV_DIFFERS,
    NO_CANDIDATE,
    NO_KV,
    NO_SIZE,
    NOT_A_MOTOR,
    SERIES_DIFFERS,
    SIZE_DIFFERS,
    apply_calculator_records,
    brand_key,
    keys_agree,
    manufacturer_motors,
    match,
    merge_calculator,
    motor_key,
    record_key,
    split_calculator_records,
    targets_for_calculator,
)
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.normalise import PAGE_WEIGHTS, derive_fields
from rotorforge_engine.catalog.validate import cross_source_conflicts
from rotorforge_engine.schema import Motor, PublisherClass
from rotorforge_scrape.adapters.manufacturers.lumenier import LUMENIER

FIX = Path(__file__).parent / "fixtures" / "ingest" / "calc_match"
# a weight page printed to a tenth of a gram (synthetic, tests/fixtures/ingest/normaliser_forms.json)
_FORMS = json.loads((Path(__file__).parent / "fixtures" / "ingest" / "normaliser_forms.json").read_text())
FORMS_WEIGHT_PAGE = _FORMS["weight_precision_page"]
FORMS_KG_PAGE = _FORMS["kilogram_weight_page"]  # a weight page printed in kilograms (synthetic)
ECALC_SOURCE = "src-ea6c6007f0"  # the source every record of the 2026-11-07 eCalc read cites


def _load(*names: str) -> tuple[dict[str, PublisherClass], list[dict]]:
    pub: dict[str, PublisherClass] = {}
    recs: list[dict] = []
    for name in names:
        srcs, comps = read_candidates(FIX / name)
        pub.update({s.id: s.publisher_class for s in srcs})
        recs.extend(comps)
    return pub, recs


PUB, CALC = _load("ecalc_motors.json")
MPUB, MAKERS = _load("kde.json", "iflight.json", "tmotor.json")
ALL_PUB = {**PUB, **MPUB}
HELD = manufacturer_motors(MAKERS, ALL_PUB)


def _by(recs: list[dict], mpn: str) -> dict:
    return next(r for r in recs if r["mpn"] == mpn)


def _outcome() -> tuple[set[tuple[str, str]], dict[str, str], dict[str, str]]:
    res = match(CALC, HELD)
    pairs = {(p.calculator["mpn"], p.manufacturer["mpn"]) for p in res.matched}
    return pairs, {u.record["mpn"]: u.reason for u in res.unmatched}, {u.record["mpn"]: u.detail for u in res.unmatched}


def test_keys_read_brand_size_and_kv_from_each_publishers_naming():
    assert brand_key("KDEDirect") == brand_key("KDE") == brand_key("KDE Direct") == "kdedirect" and brand_key("TMotor") == brand_key("T-Motor")
    kde = motor_key("KDE Direct", "KDE2306XF-2050", 2050.0)  # the brand letters before the stator are no mark; XF after it is
    assert (kde.brand, kde.size, kde.kvs, kde.words, kde.prefix, kde.suffix) == ("kdedirect", "2306", (2050.0,), frozenset(), "", "xf")
    assert kde.marks == frozenset({"xf"}) and kde.code() == "2306XF"
    assert motor_key("KDE Direct", "KDE2306XF-2050").kvs == (2050.0,)  # "-2050" after the size code when no field states it
    ifl = motor_key("iFlight", "XING E PRO 2306", 1750.0)  # the KV only in a field
    assert (ifl.size, ifl.kvs, ifl.words, ifl.marks) == ("2306", (1750.0,), frozenset({"xing", "e", "pro"}), frozenset())
    camo = motor_key("iFlight", "XING Camo X2207-2750KV")
    assert (camo.size, camo.kvs, camo.words, camo.prefix, camo.suffix) == ("2207", (2750.0,), frozenset({"xing", "camo"}), "x", "")
    u8 = motor_key("T-Motor", "U8II Pro KV100")  # a series code instead of a stator, the KV written "KV100"
    assert (u8.size, u8.kvs, u8.words) == ("U8II", (100.0,), frozenset({"pro"}))
    heli = motor_key("KDE Direct", "KDE500XF-1350-G3", 1.35)  # a three-digit class code; the field's slip and the name's KV both kept
    assert (heli.size, heli.kvs, heli.words) == ("500", (1.35, 1350.0), frozenset({"g3"}))
    assert motor_key("T-Motor", "Air 2216II-880 (Air Gear 450II)", 880.0).size == "2216II"  # a generation mark stays on the size
    assert motor_key("T-Motor", "Antigravity 6007-320").size != motor_key("T-Motor", "Antigravity 6007II-320").size
    assert motor_key("Hobbywing", "M8108-085 HP").kvs == (85.0,) and motor_key("SunnySky", "EOLO 10015 KV100").size == "10015"
    assert motor_key("T-Motor", "AM40-1880 V2.0").size == "AM40" and motor_key("T-Motor", "AM40-1880 V2.0").kvs == (1880.0,)
    assert motor_key("iFlight", "XING Camo X2208", 1700.0).kvs == (1700.0,)  # no KV in the name: the field alone
    assert motor_key("KDE Direct", "KDE4012XF-SR").kvs == () and motor_key("iFlight", "IPOWER MOTOR GM4108").size == "4108"
    assert motor_key("T-Motor", "AIR 2216 II KV880").size == "2216II"  # the generation written apart joins the size
    assert motor_key("CNHL", "RPMSENSOR GL").size is None  # a record filed as a motor whose name carries no size code
    assert record_key({"brand": "iFlight", "mpn": "XING", "name": "iFlight XING 1303", "kv": 5000.0}).size == "1303"  # MPN without one: the name


def test_records_the_matcher_cannot_key_or_place_are_left_unmatched_with_the_reason():
    camo = _by(CALC, "XING Camo X2208")  # eCalc's label states no KV; its field does
    assert match([camo], HELD).unmatched[0].reason == NO_CANDIDATE
    assert match([{k: v for k, v in camo.items() if k != "kv"}], HELD).unmatched[0].reason == NO_KV  # without the field: absent, never guessed
    assert match([{**camo, "mpn": "XING", "name": "iFlight XING"}], HELD).unmatched[0].reason == NO_SIZE
    _bpub, cells = _load("ecalc_batteries.json")
    assert match(cells, HELD).unmatched[0].reason == NOT_A_MOTOR and match(cells, HELD).matched == []


def test_kde_exact_part_numbers_match_and_a_different_kv_or_size_does_not():
    pairs, reasons, details = _outcome()
    assert ("KDE2315XF-885", "KDE2315XF-885") in pairs and ("KDE7215XF-135", "KDE7215XF-135") in pairs
    # KDE's page gave "2,050" as 2.05 KV; the part number states 2050, so the record still meets eCalc's entry (the merge flags the KV)
    assert ("KDE2306XF-2050", "KDE2306XF-2050") in pairs
    assert reasons["KDE2315XF-965"] == KV_DIFFERS and "885" in details["KDE2315XF-965"] and "965" in details["KDE2315XF-965"]
    assert reasons["KDE2306XF-2550"] == KV_DIFFERS
    assert reasons["KDE4012XF-400"] == SIZE_DIFFERS and "3520" in details["KDE4012XF-400"] and "4012" in details["KDE4012XF-400"]


def test_iflight_kv_from_a_field_matches_and_a_series_word_vetoes_a_single_candidate():
    pairs, reasons, details = _outcome()
    assert ("XING X1303-5000KV", "XING 1303") in pairs  # the manufacturer names no KV; its field says 5000
    # XING-E Pro 2207 is the only iFlight 2207 held at 1800 KV (and weighs within 1 % of eCalc's entries), but neither the XING Camo
    # nor the XING line is the XING-E Pro: a single candidate whose series words differ is vetoed, so no Rm or Io joins silently
    assert reasons["XING Camo X2207-1800KV"] == SERIES_DIFFERS and reasons["XING X2207-1800KV"] == SERIES_DIFFERS
    assert "XING E PRO 2207" in details["XING Camo X2207-1800KV"] and "camo" in details["XING Camo X2207-1800KV"]
    assert reasons["XING X1404-7000KV"] == NO_CANDIDATE and reasons["BL2210-25"] == NO_CANDIDATE and "EMAX" in details["BL2210-25"]


def test_two_catalogue_motors_on_one_key_leave_the_record_unmatched():
    _pairs, reasons, details = _outcome()
    # iFlight holds XING 2205 and XING2 2205, both at 2300 KV: names do not choose between two catalogue parts
    assert reasons["XING X2205-2300KV"] == AMBIGUOUS
    assert "RF-MOT-767A5837" in details["XING X2205-2300KV"] and "RF-MOT-51F34D41" in details["XING X2205-2300KV"]


def test_two_calculator_entries_naming_one_motor_are_both_left_unmatched():
    x1303 = _by(CALC, "XING X1303-5000KV")
    twin = {**x1303, "id": "RF-MOT-TWIN1303", "mpn": "XING X1303 5000KV"}  # constructed: the same entry under a second label
    res = match([x1303, twin], HELD)
    assert res.matched == [] and {u.reason for u in res.unmatched} == {AMBIGUOUS}
    assert all("RF-MOT-85667943" in u.detail for u in res.unmatched)


def test_tmotor_mn_series_names_key_on_the_stator_and_meet_the_store_naming():
    mn = record_key(_by(CALC, "Antigravity MN2806-400"))
    assert (mn.brand, mn.size, mn.kvs, mn.words, mn.prefix, mn.suffix) == ("tmotor", "2806", (400.0,), frozenset({"antigravity"}), "mn", "")
    # the T-Motor store writes "<series code> KV<kv>" (U8II Pro KV100): the same motor written that way meets eCalc's key; the MN
    # mark may stand on either side; a missing series word, another KV or another stator does not meet it
    assert keys_agree(mn, motor_key("T-Motor", "Antigravity MN2806 KV400")) and keys_agree(mn, motor_key("T-Motor", "Antigravity 2806 KV400"))
    assert not keys_agree(mn, motor_key("T-Motor", "MN2806 KV400")) and not keys_agree(mn, motor_key("T-Motor", "Antigravity MN2806 KV650"))
    assert not keys_agree(mn, motor_key("T-Motor", "Antigravity MN5008 KV400"))
    assert keys_agree(record_key(_by(CALC, "Antigravity 5008-340")), motor_key("T-Motor", "Antigravity MN5008 KV340"))
    _pairs, reasons, details = _outcome()  # the catalogue holds only the U8II Pro KV100 from T-Motor
    assert reasons["Antigravity MN2806-400"] == NO_CANDIDATE and "2806" in details["Antigravity MN2806-400"] and "400" in details["Antigravity MN2806-400"]


def test_a_contradicting_stator_mark_vetoes_the_pair():
    # the letters glued to the stator name the product line: MN2212 is not MT2212, MN5008 is not U5008, V2216 is not X2216, and
    # the place after the digits counts the same; a mark that only one side writes is no contradiction
    assert not keys_agree(motor_key("T-Motor", "MN2212 KV920"), motor_key("T-Motor", "MT2212-920"))
    assert not keys_agree(motor_key("T-Motor", "MN5008 KV340"), motor_key("T-Motor", "U5008 KV340"))
    assert not keys_agree(motor_key("SunnySky", "V2216 KV900"), motor_key("SunnySky", "X2216-900"))
    assert not keys_agree(motor_key("KDE Direct", "KDE2306XF-2050"), motor_key("KDE Direct", "KDE2306SL-2050"))
    assert keys_agree(motor_key("T-Motor", "MN5008 KV340"), motor_key("T-Motor", "5008-340")) and keys_agree(motor_key("T-Motor", "MN5008 KV340"), motor_key("T-Motor", "MN5008-340"))
    # one held candidate whose mark contradicts: eCalc's Antigravity MN2806-400 does not join an Antigravity MT2806 at 400 KV
    mn = _by(CALC, "Antigravity MN2806-400")
    mt = {**_by(HELD, "U8II Pro KV100"), "mpn": "Antigravity MT2806 KV400", "kv": 400.0}  # constructed: the T-Motor record renamed
    res = match([mn], [mt])
    assert res.matched == [] and res.unmatched[0].reason == SERIES_DIFFERS
    assert "stator code is MT2806" in res.unmatched[0].detail and "the calculator's is MN2806" in res.unmatched[0].detail
    assert [p.manufacturer["mpn"] for p in match([mn], [{**mt, "mpn": "Antigravity MN2806 KV400"}]).matched] == ["Antigravity MN2806 KV400"]


def test_matching_does_not_depend_on_input_order():
    first = _outcome()
    rng = random.Random(7)
    calc, held = list(CALC), list(HELD)
    for _ in range(5):
        rng.shuffle(calc)
        rng.shuffle(held)
        res = match(calc, held)
        assert {(p.calculator["mpn"], p.manufacturer["mpn"]) for p in res.matched} == first[0]
        assert {u.record["mpn"]: (u.reason, u.detail) for u in res.unmatched} == {k: (first[1][k], first[2][k]) for k in first[1]}


def test_merge_joins_missing_fields_under_the_manufacturer_id_with_the_calculator_provenance():
    xing, ex = _by(HELD, "XING 1303"), _by(CALC, "XING X1303-5000KV")
    m, jx = merge_calculator(xing, ex)
    assert m["id"] == xing["id"] == "RF-MOT-85667943" and jx.fields == ["io_a", "io_at_v", "rm_ohm", "max_power_w"] and jx.held_back == []
    assert (m["rm_ohm"], m["io_a"], m["io_at_v"]) == (0.386, 0.44, 5.0) and m["kv"] == 5000.0 and m["mass_g"] == 6.5
    p = m["provenance"]["rm_ohm"]
    assert (p["source_id"], p["derivation"], p["retrieved_at"]) == (ECALC_SOURCE, "read_calculator", "2026-11-07")
    assert "calculator entry iFlight XING X1303-5000KV" in p["note"]
    assert all(m["provenance"][f]["source_id"] == ECALC_SOURCE for f in jx.fields) and m["provenance"]["kv"]["derivation"] == "parsed_html"
    assert m["notes"].endswith("calculator entry iFlight XING X1303-5000KV joined: io_a, io_at_v, rm_ohm, max_power_w")
    assert Motor.model_validate({k: v for k, v in m.items() if k != "capture"}).rm_ohm == 0.386
    assert "rm_ohm" not in xing and "rm_ohm" not in xing["provenance"]  # the inputs are not changed
    # iFlight's page states the interphase resistance (386 mOhm) and the maximum power in lines the normaliser leaves unmapped
    # (CAT-033), so these fields cite eCalc for now; once the page's own figure is on the record it keeps it (the next tests)
    assert "Interphase Resistance" in xing["notes"] and "rm_ohm" not in xing


def test_io_and_its_voltage_join_only_as_the_calculators_pair():
    kde, e885 = _by(HELD, "KDE2315XF-885"), _by(CALC, "KDE2315XF-885")
    merged, j = merge_calculator(kde, e885)
    # KDE's record states Io (0.5 A, its page's "Io (@10V)" read without the voltage); eCalc's 10 V is the voltage of eCalc's own Io,
    # so it stays out: the merged record never pairs one source's current with the other's voltage. Nothing else is missing.
    assert merged["id"] == "RF-MOT-19BB52C3" and j.fields == [] and j.held_back == ["io_at_v"] and "io_at_v" not in merged
    assert merged["io_a"] == kde["io_a"] == 0.5 and merged["provenance"]["io_a"] == kde["provenance"]["io_a"]
    assert merged["notes"].endswith("calculator entry KDE Direct KDE2315XF-885 joined: no field; held back: io_at_v")
    assert merged["source_conflict"] is False and j.conflicts == []  # the shared fields agree within 8 %
    xing, ex = _by(HELD, "XING 1303"), _by(CALC, "XING X1303-5000KV")
    no_io = {k: v for k, v in ex.items() if k != "io_a"}  # constructed: a voltage without the calculator's Io describes nothing
    m, jn = merge_calculator(xing, no_io)
    assert "io_at_v" not in m and jn.held_back == ["io_at_v"] and jn.fields == ["rm_ohm", "max_power_w"]
    volts = {**xing, "io_at_v": 10.0, "provenance": {**xing["provenance"], "io_at_v": xing["provenance"]["kv"]}}  # constructed
    m2, jv = merge_calculator(volts, ex)  # a manufacturer voltage without its current: eCalc's Io stays out the same way
    assert "io_a" not in m2 and m2["io_at_v"] == 10.0 and jv.held_back == ["io_a"] and jv.fields == ["rm_ohm", "max_power_w"]


def test_a_disagreement_above_8_percent_keeps_the_manufacturer_value_and_flags_the_conflict():
    m, j = merge_calculator(_by(HELD, "KDE7215XF-135"), _by(CALC, "KDE7215XF-135"))
    assert (m["max_power_w"], m["rm_ohm"]) == (2915.0, 0.074) and m["source_conflict"] is True and j.fields == []
    assert m["provenance"]["rm_ohm"] == _by(HELD, "KDE7215XF-135")["provenance"]["rm_ohm"]
    assert {f.detail.split(":")[0] for f in j.conflicts} == {"max_power_w", "rm_ohm"} and all(f.component_id == "RF-MOT-976D195E" for f in j.conflicts)
    m2, j2 = merge_calculator(_by(HELD, "KDE2306XF-2050"), _by(CALC, "KDE2306XF-2050"))
    assert m2["kv"] == 2.05 and m2["source_conflict"] is True and [f.detail.split(":")[0] for f in j2.conflicts] == ["kv"]


def test_a_calculator_mass_equal_to_any_weight_the_page_states_is_no_conflict():
    """DECISIONS.md section 6: a part's mass is its weight as delivered, and a calculator mass equal to any weight the page states is
    no conflict. The KDE2306XF-2050 page prints 'Motor Weight: 29 g (42 g with Wires/Bullets)': read whole it files 42 g and the
    mass's note lists both weights (constructed on the run's record, its KV read whole as 2050), so eCalc's 29 g, the motor without its
    wires, joins with no conflict; a calculator mass the page states nowhere (constructed: 50 g) still conflicts."""
    run = _by(HELD, "KDE2306XF-2050")
    d = derive_fields("motor", {"mass_g": 42.0}, {}, None, {"Motor Weight": "29 g (42 g with Wires/Bullets)"})
    assert d.notes["mass_g"].endswith(f"{PAGE_WEIGHTS}29 g, 42 g")
    page = {**run, "kv": 2050.0, "mass_g": 42.0, "provenance": {**run["provenance"], "mass_g": {**run["provenance"]["mass_g"], "note": d.notes["mass_g"]}}}
    m, j = merge_calculator(page, _by(CALC, "KDE2306XF-2050"))
    assert (m["mass_g"], _by(CALC, "KDE2306XF-2050")["mass_g"]) == (42.0, 29.0) and j.conflicts == [] and m["source_conflict"] is False
    _, j2 = merge_calculator(page, {**_by(CALC, "KDE2306XF-2050"), "mass_g": 50.0})
    assert [f.detail for f in j2.conflicts] == ["mass_g: 42.0 vs 50.0 across 2 sources"]
    _, j3 = merge_calculator({**page, "provenance": run["provenance"]}, _by(CALC, "KDE2306XF-2050"))  # no note: 42 g against 29 g
    assert [f.detail for f in j3.conflicts] == ["mass_g: 29.0 vs 42.0 across 2 sources"]


def _with_mass(record: dict, mass: float, note: str | None, *, calculator: bool = False, source: str | None = None) -> dict:
    """A record with its mass and the mass's note set (constructed), read from a calculator when `calculator` (every field's derivation
    read_calculator) and cited to `source` when given."""
    prov = {k: {**v, **({"derivation": "read_calculator"} if calculator else {}), **({"source_id": source} if source else {})}
            for k, v in record["provenance"].items()}
    prov["mass_g"] = {**prov.get("mass_g", next(iter(prov.values()))), "note": note} if note else {k: v for k, v in prov.get("mass_g", {}).items() if k != "note"}
    return {**record, "mass_g": mass, "provenance": prov}


def test_only_a_calculators_mass_equal_to_a_weight_the_page_states_clears_a_mass_conflict():
    """Review 3, P1 (DECISIONS.md section 6: a calculator mass equal to any weight the page states is no conflict): only a calculator
    record's mass clears, only when it equals at printed precision a weight the other record's note lists, and never a gross weight with
    the packing; every other comparison is as stated. The KDE2306XF-2050 page read whole files 42 g with 'weights the page states: 29 g,
    42 g': another source's 31 g of the motor conflicts with it, and so do two pages' 42 g [29, 42] and 60 g [30, 60]; eCalc's 29 g does
    not. Lumenier's saved Caddx Baby Ratel 2 page prints 'Weight: 3g (N.W.), 41g(G.W)': it files 3 g and lists no 41 g, so a calculator's
    41 g or 40 g of the part conflicts. A weight printed to a tenth of a gram ('29.0 g', synthetic) is equal to 29.04 g and not to 29.3 g.
    The records are the run's and the saved pages' with their mass and note set (constructed)."""
    run = _by(HELD, "KDE2306XF-2050")
    note = derive_fields("motor", {"mass_g": 42.0}, {}, None, {"Motor Weight": "29 g (42 g with Wires/Bullets)"}).notes["mass_g"]
    page = _with_mass({**run, "kv": 2050.0}, 42.0, note)
    other = _with_mass({**run, "kv": 2050.0}, 31.0, None, source="src-another")
    assert [f.detail for f in cross_source_conflicts([page, other])] == ["mass_g: 31.0 vs 42.0 across 2 sources"]
    sixty = _with_mass({**run, "kv": 2050.0}, 60.0, f"mass_g 60 as printed in 'Weight: 30 g (60 g with wires)'; {PAGE_WEIGHTS}30 g, 60 g", source="src-another")
    assert [f.detail for f in cross_source_conflicts([page, sixty])] == ["mass_g: 42.0 vs 60.0 across 2 sources"]
    ecalc = _by(CALC, "KDE2306XF-2050")
    assert ecalc["mass_g"] == 29.0 and cross_source_conflicts([page, {**ecalc, "kv": 2050.0}]) == []
    url = "https://www.lumenier.com/products/caddx-baby-ratel-2-1200tvl-1-8mm-fpv-camera"
    html = (Path(__file__).parents[1] / "tests_scrape" / "fixtures" / "lumenier.com" / "product_caddx-baby-ratel-2-1200tvl-1-8mm-fpv-camera_excerpt.html").read_bytes()
    cap = RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type="text/html", sha256="0" * 64, path="/tmp/x.html")
    caddx = LUMENIER.parse_specs(cap, html, "camera", "15890", "Caddx Baby Ratel 2 1200TVL 1.8mm FPV Camera").to_component_dict()
    assert caddx["mass_g"] == 3.0 and caddx["provenance"]["mass_g"]["note"] == \
        "mass_g 3 as printed in 'Weight: 3g (N.W.), 41g(G.W)'; the line's 41 g weighs it with its packing"  # no weight list: one weight of the part
    for grams in (41.0, 40.0):
        calc = _with_mass(caddx, grams, None, calculator=True, source=ECALC_SOURCE)
        assert [f.detail for f in cross_source_conflicts([caddx, calc])] == [f"mass_g: 3.0 vs {grams} across 2 sources"], grams
    tenth = derive_fields("motor", {"mass_g": 42.0}, {}, None, FORMS_WEIGHT_PAGE).notes["mass_g"]
    assert tenth.endswith(f"{PAGE_WEIGHTS}29.0 g, 42 g")
    precise = _with_mass({**run, "kv": 2050.0}, 42.0, tenth)
    for grams, conflicts in ((29.04, []), (29.3, ["mass_g: 29.3 vs 42.0 across 2 sources"])):
        assert [f.detail for f in cross_source_conflicts([precise, {**ecalc, "kv": 2050.0, "mass_g": grams}])] == conflicts, grams
    # the precision both ways (review 4): a weight printed in kilograms stands for its printed span in grams ('1.35kg' is 1345 to 1355
    # g, synthetic), and a calculator's figure is read as it shows it
    kg_note = derive_fields("motor", {"mass_g": 1500.0}, {}, None, FORMS_KG_PAGE).notes["mass_g"]
    assert kg_note.endswith(f"{PAGE_WEIGHTS}1.35 kg, 1.50 kg")
    heavy = _with_mass({**run, "kv": 2050.0}, 1500.0, kg_note)
    for grams, conflicts in ((1352.0, []), (1360.0, ["mass_g: 1360.0 vs 1500.0 across 2 sources"])):
        assert [f.detail for f in cross_source_conflicts([heavy, {**ecalc, "kv": 2050.0, "mass_g": grams}])] == conflicts, grams
    # only a manufacturer's note lists page weights: a calculator record's note that lists them clears no other calculator record
    calc_note = _with_mass(ecalc, 42.0, note, calculator=True)
    assert [f.detail for f in cross_source_conflicts([calc_note, {**ecalc, "mass_g": 29.0}])] == ["mass_g: 29.0 vs 42.0 across 2 sources"]


def test_apply_replaces_matched_records_and_reports_the_rest():
    calc, rest = split_calculator_records(CALC + MAKERS)
    assert {r["id"] for r in calc} == {r["id"] for r in CALC} and len(rest) == len(MAKERS)
    out, rep = apply_calculator_records(rest, calc, ALL_PUB)
    assert len(out) == len(rest) and {j.manufacturer_id for j in rep.joined} == {"RF-MOT-19BB52C3", "RF-MOT-85C13B52", "RF-MOT-976D195E", "RF-MOT-85667943"}
    assert {j.manufacturer_id for j in rep.joined if j.fields} == {"RF-MOT-85667943"}  # the KDE records state every field but the voltage
    assert len(rep.unmatched) == len(CALC) - 4 and {c.component_id for c in rep.conflicts} == {"RF-MOT-85C13B52", "RF-MOT-976D195E"}
    assert _by(out, "XING 1303")["rm_ohm"] == 0.386 and "rm_ohm" not in _by(rest, "XING 1303")  # the input is not changed in place
    same, empty = apply_calculator_records(rest, [], ALL_PUB)
    assert same == rest and empty.joined == [] and empty.unmatched == [] and empty.conflicts == []


def test_targets_are_the_keys_of_the_manufacturer_motors_held():
    targets = targets_for_calculator(HELD)
    assert len(targets) == len(HELD) == 11 and all(t.size and t.kvs for t in targets)
    assert record_key(_by(HELD, "KDE2306XF-2050")) in targets and record_key(_by(HELD, "U8II Pro KV100")) in targets
    assert targets_for_calculator(CALC) == [] and targets == targets_for_calculator(list(reversed(HELD)))


def test_promote_merges_calculator_records_and_the_audit_lists_the_private_use_source(tmp_path, capsys):
    cand = tmp_path / "cand"
    shutil.copytree(FIX, cand)
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    out = capsys.readouterr().out
    cat = Catalogue.load_dir(tmp_path / "sourced")
    xing = cat.get("RF-MOT-85667943")  # iFlight XING 1303 under the manufacturer's id gains eCalc's Rm, Io and its voltage
    assert cat.is_sourced(xing) and (xing.rm_ohm, xing.io_a, xing.io_at_v) == (0.386, 0.44, 5.0) and xing.provenance["rm_ohm"].source_id == ECALC_SOURCE
    assert xing.provenance["io_at_v"].derivation.value == "read_calculator" and xing.provenance["kv"].derivation.value == "parsed_html"
    kde = cat.get("RF-MOT-19BB52C3")  # KDE2315XF-885 is matched, but its Io stays KDE's own and eCalc's voltage is held back
    assert cat.is_sourced(kde) and kde.io_a == 0.5 and kde.io_at_v is None and {p.source_id for p in kde.provenance.values()} == {"src-cf4e00e4cc"}
    assert cat.get("RF-MOT-976D195E").source_conflict and cat.get("RF-MOT-85C13B52").source_conflict and not kde.source_conflict
    # unmatched calculator records are not promoted alone; the run report lists each with the reason
    calculator_only = {r["id"] for r in CALC} - {r["id"] for r in MAKERS}
    assert calculator_only and not calculator_only & set(cat.components)
    assert "calculator record not promoted: iFlight XING X2205-2300KV: ambiguous" in out
    assert "calculator record not promoted: EMAX BL2210-25: no candidate" in out and "calculator record not promoted: KDE Direct KDE2315XF-965: KV differs" in out
    assert "calculator record not promoted: Samsung INR18650-20S: not a motor" in out  # an eCalc cell type is no catalogue part alone
    assert "calculator iFlight XING X1303-5000KV -> RF-MOT-85667943: joined io_a, io_at_v, rm_ohm, max_power_w" in out
    assert "calculator KDE Direct KDE2315XF-885 -> RF-MOT-19BB52C3: joined no field; held back io_at_v" in out
    assert "calculator KDE Direct KDE7215XF-135 -> RF-MOT-976D195E: joined no field; held back io_at_v; conflict" in out
    assert "calculator records matched 4 (fields added to 1), not promoted 13" in out
    # the eCalc source travels with the candidates, and the licence audit names the component that now carries it
    assert cat.sources[ECALC_SOURCE].licence.value == "private_use" and cat.sources[ECALC_SOURCE].publisher_class == PublisherClass.PRO_DATABASE
    flags = cat.licence_audit()
    assert {cid for cid, fl in flags.items() if f"private_use:{ECALC_SOURCE}" in fl} == {"RF-MOT-85667943"}
    assert not {"RF-MOT-19BB52C3", "RF-MOT-976D195E", "RF-MOT-8C0D3B4B", "RF-MOT-F0B47061"} & set(flags)  # they took nothing from eCalc
    assert "RF-MOT-85667943" not in cat.public_view().components and "RF-MOT-19BB52C3" in cat.public_view().components
    assert ingest_main(["audit", "--catalogue", str(tmp_path / "sourced")]) == 0
    assert f"RF-MOT-85667943: private_use:{ECALC_SOURCE}" in capsys.readouterr().out


def test_two_sources_agreeing_to_their_printed_precision_are_no_conflict():
    """ENG-158: two sources conflict only when the spans their figures stand for do not overlap (a figure printed to one place stands
    for half its last digit either side): '30' g and '30.4' g agree, '30' g and '31' g do not, and 100 g against 107 g conflicts
    though it is inside the old 8 % tolerance."""
    from rotorforge_engine.catalog.validate import cross_source_conflicts

    def rec(src, mass):
        return {"id": "RF-ESC-TEST0001", "category": "esc", "brand": "Test", "mpn": "E1", "mass_g": mass, "datasheet_url": f"https://example.invalid/{src}"}

    assert cross_source_conflicts([rec("a", 30), rec("b", 30.4)]) == []
    assert [f.check for f in cross_source_conflicts([rec("a", 30), rec("b", 31)])] == ["source_conflict"]
    assert [f.check for f in cross_source_conflicts([rec("a", 100), rec("b", 107)])] == ["source_conflict"]
