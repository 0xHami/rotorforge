"""T-Motor adapter (SCR-013) on the saved store pages: the U8II Pro KV100 product excerpt and one category page."""
from __future__ import annotations

from datetime import UTC, date, datetime

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters import REGISTRY
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR, TMOTOR_UAV
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

CATEGORY = "https://store.tmotor.com/categorys/agricultural-uav-motor-p-type"
PRODUCT = "https://store.tmotor.com/categorys/product/P60-pin-kv170-p-type.html"


def test_tmotor_names_categories_and_parts_from_its_own_titles():
    assert TMOTOR.is_product_url(PRODUCT) and TMOTOR.is_product_url("https://store.tmotor.com/product/air-gear-355-combo-set.html") and TMOTOR.is_product_url("https://store.tmotor.com/goods.php?id=1197")
    assert not TMOTOR.is_product_url(CATEGORY) and not TMOTOR.is_product_url("https://store.tmotor.com/")
    assert TMOTOR.mpn_of("U8II Pro KV100") == "U8II Pro KV100" and TMOTOR.mpn_of("MN505-S KV320 Navigator") == "MN505-S KV320"
    assert TMOTOR.mpn_of("NS17x5.8 Prop UAV Carbon Fiber") == "NS17x5.8" and TMOTOR.mpn_of("FLAME 60A 12S ESC") == "FLAME 60A 12S"
    assert TMOTOR.mpn_of(None, handle="P60-pin-kv170-p-type.html") == "P60 PIN KV170" and TMOTOR.mpn_of(None, handle="ns17x5_8-prop-uav-carbon-fiber.html") == "NS17X5.8"
    assert TMOTOR.mpn_of("Something without a model", sku="X1") == "X1" and TMOTOR.mpn_of("nothing") is None
    assert TMOTOR.category_of(title="U8II Pro KV100") == "motor" and TMOTOR.category_of(url=PRODUCT) == "motor"
    assert TMOTOR.category_of(url="https://store.tmotor.com/categorys/product/ns17x5_8-prop-uav-carbon-fiber.html") == "propeller"
    assert TMOTOR.category_of(url="https://store.tmotor.com/product/air-gear-355-combo-set.html") == "powertrain" and TMOTOR.category_of(title="FLAME 60A 12S") == "esc"
    assert len(TMOTOR.seeds) == 20 and all(s.startswith("https://store.tmotor.com/categorys/") for s in TMOTOR.seeds)
    assert TMOTOR_UAV.status == "placeholder" and TMOTOR_UAV.seeds == () and "GAT-008" in TMOTOR_UAV.note and REGISTRY["tmotor_uav"] is TMOTOR_UAV


def test_tmotor_store_page_parses_through_the_engine():
    cap = RawCapture(url="https://store.tmotor.com/goods.php?id=1197", fetched_at=date(2026, 10, 10), content_type="text/html", sha256="0" * 64, path="/tmp/t.html")
    rec = TMOTOR.parse_specs(cap, fixture_bytes("store.tmotor.com", "product_u8ii_pro_excerpt.html"), "motor", "U8II Pro KV100")
    assert rec.brand == "T-Motor" and rec.fields["kv"] == 100 and rec.fields["mass_g"] == 287 and len(rec.thrust_tables) == 3 and rec.source.publisher == "T-Motor"


def test_tmotor_category_page_discovery(tmp_path):
    sess = FakeSession()
    sess.add(CATEGORY, 200, fixture_text("store.tmotor.com", "category_excerpt.html"))
    rt = make_runtime(tmp_path, sess, datetime(2026, 10, 10, 23, 0, tzinfo=UTC))
    saved = TMOTOR.seeds
    try:
        TMOTOR.seeds = (CATEGORY,)
        rep = jobs.discover("tmotor", rt=rt)
    finally:
        TMOTOR.seeds = saved
    assert rep["added"] >= 8 and rep["errors"] == []
    fr = Frontier(rt.settings.frontier_dir, "tmotor")
    kinds = {r.kind for r in fr.records.values()}
    assert kinds == {"product"} and all(TMOTOR.is_product_url(u) for u in fr.records)
    p60 = fr.records[PRODUCT]
    assert p60.meta["category"] == "motor" and p60.meta["mpn"] == "P60 PIN KV170" and p60.parent_url == CATEGORY
    cats = {r.meta["category"] for r in fr.records.values()}
    assert "propeller" in cats and "powertrain" in cats
