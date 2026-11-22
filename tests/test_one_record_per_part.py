"""One record per part (CAT-055, DECISIONS.md section 6) and every table a KDE sheet gives with the voltage its own figures and place
agree on (CAT-066).

Assumes the fixture KDE2306XF-2050 record (`tests/fixtures/ingest/calc_match/kde.json`, KDE's page read of 2026-11-07) passes the
sourced gate alone; the respelled, recategorised and rewound copies of it are constructed, each under its own constructed page URL.
The KDE5215XF-220 sheet text is pdfplumber's text of KDE's saved datasheet."""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import CandidateRecord, identity_text, loose_identity, part_hash, read_candidates
from rotorforge_engine.catalog.ingest.kde_pdf import _contradicted, parse_kde_performance
from rotorforge_engine.catalog.ingest.merge import part_key
from rotorforge_engine.catalog.ingest.promote import plan_promotion, plan_scope

FIX = Path(__file__).parent / "fixtures" / "ingest"
KDE2306 = "RF-MOT-85C13B52"


def _kde2306() -> tuple[dict, dict]:
    sources, items = read_candidates(FIX / "calc_match" / "kde.json")
    (rec,) = [r for r in items if r.get("mpn") == "KDE2306XF-2050"]
    return rec, {s.id: s.publisher_class for s in sources}


def _copy(rec: dict, *, mpn: str | None = None, category: str | None = None, kv: float | None = None, name: str | None = None, page: str,
          path: str | None = None) -> dict:
    """The record read again from another page (constructed): its MPN, category, KV or name as given, its id as a read of that page
    gives it, its capture at `path` when given (a PDF datasheet's)."""
    out = copy.deepcopy(rec)
    out.update({k: v for k, v in (("mpn", mpn), ("category", category), ("kv", kv), ("name", name)) if v is not None})
    out["capture"] = {**out["capture"], "url": page, **({"path": path} if path else {})}
    out["datasheet_url"] = page
    code = {"motor": "MOT", "propeller": "PRP"}[out["category"]]
    out["id"] = f"RF-{code}-{part_hash(out['brand'], out['mpn'])}"
    return out


def test_the_identity_folds_compatibility_forms_case_and_spacing() -> None:
    assert identity_text("U8Ⅱ PRO KV100") == identity_text("U8II Pro KV100") == "u8ii pro kv100"  # T-Motor's two spellings
    assert identity_text("ＫＤＥ2306XF-2050") == "kde2306xf-2050"
    assert identity_text("UBEC-5A-V2-Air  2-8S GL") == "ubec-5a-v2-air 2-8s gl"
    assert part_hash("T-Motor", "U8Ⅱ PRO KV100") == part_hash("T-Motor", "U8II Pro KV100") == "8C0D3B4B"
    assert part_hash("KDE Direct", "KDE2306XF-2050") == KDE2306.rsplit("-", 1)[1]  # an ASCII identity keeps its id
    rec = CandidateRecord(category="motor", brand="T-Motor", mpn="U8Ⅱ PRO KV100", name="U8Ⅱ PRO KV100")
    assert rec.component_id() == "RF-MOT-8C0D3B4B"
    assert part_key({"brand": "T-Motor", "mpn": "U8Ⅱ PRO KV100"}) == part_key({"brand": "t-motor", "mpn": "U8II  Pro KV100"})


@pytest.mark.parametrize(("a", "b", "same"), [
    (("KDE Direct", "KDE2306XF-2050"), ("KDE Direct", "KDE 2306XF 2050KV"), True),
    (("T-Motor", "U8II PRO KV100"), ("TMotor", "U8II-PRO 100KV"), True),
    (("KDE Direct", "KDE2306XF-2050"), ("KDE Direct", "KDE2306XF-2550"), False),  # two windings
    (("APC", "5.1x4.5E"), ("APC", "51x45E"), False),  # a decimal point is no punctuation
    (("APC", "5.1x4.5E"), ("APC", "5.1x4.5E-3"), False),  # the three-blade
])
def test_the_loose_identity_sets_spacing_punctuation_and_the_kv_mark_aside(a, b, same: bool) -> None:
    assert (loose_identity(*a) == loose_identity(*b)) is same


def test_two_spellings_of_one_part_are_held_naming_each_other() -> None:
    rec, pub = _kde2306()
    twin = _copy(rec, mpn="KDE 2306XF 2050KV", page="https://www.kdedirect.com/products/kde-2306xf-2050kv")
    plan = plan_promotion([rec, twin], pub)
    by_id = {o.record["id"]: o for o in plan.outcomes}
    assert set(by_id) == {KDE2306, twin["id"]} and not plan.promoted
    assert by_id[KDE2306].reasons == [(f"the same part as {twin['id']} (KDE Direct KDE 2306XF 2050KV), spelled another way: one part is one "
                                      "record, so neither spelling is served until one stands")]
    assert by_id[twin["id"]].reasons == [(f"the same part as {KDE2306} (KDE Direct KDE2306XF-2050), spelled another way: one part is one "
                                         "record, so neither spelling is served until one stands")]
    assert plan_scope([rec, twin], [0]) == [0, 1]  # the database plans the twin with the arrival


def test_two_windings_stay_two_parts() -> None:
    rec, pub = _kde2306()
    other = _copy(rec, mpn="KDE2306XF-2550", kv=2550, page="https://www.kdedirect.com/products/kde2306xf-2550")
    plan = plan_promotion([rec, other], pub)
    assert sorted(o.record["id"] for o in plan.promoted) == sorted([KDE2306, other["id"]])


def test_a_compatibility_spelling_merges_into_the_part() -> None:
    rec, pub = _kde2306()
    wide = _copy(rec, mpn="ＫＤＥ2306XF-2050", page="https://www.kdedirect.com/products/kde2306xf-2050-wide")
    assert wide["id"] == KDE2306
    plan = plan_promotion([rec, wide], pub)
    (o,) = plan.outcomes
    assert o.promoted and o.record["id"] == KDE2306 and o.inputs == [0, 1]


def test_a_part_filed_under_two_categories_is_held_with_both() -> None:
    rec, pub = _kde2306()
    as_prop = _copy(rec, category="propeller", page="https://www.kdedirect.com/products/kde2306xf-2050-prop")
    plan = plan_promotion([rec, as_prop], pub)
    (o,) = plan.outcomes
    assert not o.promoted
    assert (f"its reads file it under 2 categories (motor, propeller; ids {KDE2306}, {as_prop['id']}): one part is one record, so it is "
            "held until its page's category is read") in o.reasons


def test_the_kde5215xf_220_sheet_gives_each_condition_once_at_the_voltage_it_is_printed_at() -> None:
    """KDE's sheet prints a 15.5x5.3 2-blade table among its 42.0 V tables whose watts over amps give 50.4 V (866 W at 17.2 A),
    the voltage of the 15.5x5.3 2-blade table printed with the 50.4 V tables (5648 g at 1058 W and 21.0 A). That table is left out
    with the note, never stored as a second 50.4 V table; the 50.4 V table stored is the one printed there."""
    tables, notes = parse_kde_performance((FIX / "kde_5215xf_220_performance.txt").read_text())
    conditions = [(t["voltage_v"], t["prop_diameter_in"], t["prop_pitch_in"], t["prop_blades"]) for t in tables]
    assert len(tables) == 19 and len(set(conditions)) == 19
    (at_504,) = [t for t in tables if t["voltage_v"] == 50.4 and t["prop_diameter_in"] == 15.5 and t["prop_blades"] == 2]
    assert at_504["points"][-1]["thrust_g"] == 5648 and at_504["points"][-1]["power_w"] == 1058
    assert ("KDE sheet: a 15.5x5.3 2-blade table printed between the 33.6 V and 42 V tables gives watts over amps of 50.4 V, the voltage "
            "of another 15.5x5.3 2-blade table printed with the 50.4 V tables; its figures contradict where it is printed, so it is left out") in notes


def _table(v: float, thrust: float) -> dict:
    return {"voltage_v": v, "prop_diameter_in": 15.5, "prop_pitch_in": 5.3, "prop_blades": 2, "points": [{"throttle_pct": 100.0, "thrust_g": thrust}]}


def test_two_tables_of_one_condition_the_order_does_not_tell_apart_are_both_left_out() -> None:
    tables = [_table(42.0, 4069), _table(42.0, 4100), _table(50.4, 5648)]  # constructed: both inside the 42.0 V run
    assert _contradicted(tables) == {0: "KDE sheet: 2 15.5x5.3 2-blade tables at 42 V give different figures; none is stored",
                                     1: "KDE sheet: 2 15.5x5.3 2-blade tables at 42 V give different figures; none is stored"}
    assert _contradicted([_table(42.0, 4069), _table(42.0, 4069)]) == {1: "KDE sheet: the 15.5x5.3 2-blade table at 42 V is printed twice; it is stored once"}


def test_one_code_on_two_products_pages_of_one_site_is_held_naming_each_page() -> None:
    """T-Motor's store prints the JSON-LD sku 'AWD01010267' on its MN1325 and MN1330 pages (constructed here on the KDE record: the
    same code on a page of another product of the same site). The merge would make one record of two products."""
    rec, pub = _kde2306()
    other = _copy(rec, name="KDE Direct KDE2306XF-2050 Race Edition", page="https://www.kdedirect.com/products/kde2306xf-2050-race")
    (o,) = plan_promotion([rec, other], pub).outcomes
    assert not o.promoted
    assert o.reasons == [("2 pages of www.kdedirect.com give its code to different products: "
                         f"'{rec['name']}' ({rec['capture']['url']}); 'KDE Direct KDE2306XF-2050 Race Edition' (https://www.kdedirect.com/products/kde2306xf-2050-race); "
                         "one record is one product, so it is held until each has its own code")]


def test_one_product_at_two_urls_or_with_its_datasheet_merges() -> None:
    rec, pub = _kde2306()
    twice = _copy(rec, page="https://www.kdedirect.com/collections/motors/products/kde2306xf-2050")  # the same name at a second URL
    sheet = _copy(rec, name="KDE2306XF-2050 performance data", page="https://cdn.shopify.com/s/files/1/0496/8205/files/KDE2306XF-2050.pdf",
                  path="catalog_data/raw/cdn.shopify.com/0000.pdf")  # its datasheet, another host and no page
    for docs in ([rec, twice], [rec, sheet]):
        (o,) = plan_promotion(docs, pub).outcomes
        assert o.promoted, o.reasons


def test_an_unsourced_record_joins_no_merge_and_flags_no_conflict() -> None:
    """CAT-049: where a part has another record, a record that cites only unreliable sources (a contractor's) is left out of its
    merge and its conflict check, so it changes no value and flags no conflict (TBS's VTX, RF-VTX-184A2457, promotes for it); a part
    with only such records keeps them, and the gate holds it."""
    from rotorforge_engine.catalog.ingest.merge import merge_candidates
    from rotorforge_engine.schema.provenance import PublisherClass

    def rec(src, mass):
        return {"id": "RF-VTX-TEST0001", "category": "vtx", "brand": "Synthetic", "mpn": "V1", "name": "Synthetic V1", "system": "analog", "mass_g": mass,
                "provenance": {f: {"source_id": src, "derivation": "parsed_html", "retrieved_at": "2026-11-07"} for f in ("system", "mass_g")}}

    pub = {"src-maker": PublisherClass.MANUFACTURER, "src-contractor": PublisherClass.UNSOURCED}
    merged, conflicts = merge_candidates([rec("src-maker", 6.0), rec("src-contractor", 9.5)], pub)
    assert conflicts == [] and len(merged) == 1 and merged[0]["mass_g"] == 6.0 and merged[0]["provenance"]["mass_g"]["source_id"] == "src-maker"
    alone, _ = merge_candidates([rec("src-contractor", 9.5)], pub)
    assert alone[0]["mass_g"] == 9.5  # nothing reliable to prefer: the record stays, and the sourced gate holds it
