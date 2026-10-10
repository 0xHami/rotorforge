"""Adapters and the registry (SCR-012..016, SCR-022..024): every built adapter's hosts are permitted by the register, every
gated store is refused by it, KDE and APC classify and name parts, the Shopify store path yields listing candidates."""
from __future__ import annotations

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host, host_class_of
from rotorforge_scrape.adapters.base import guess_category, host_key
from rotorforge_scrape.adapters.manufacturers.apc import APC
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.adapters.stores import KDE_STORE
from rotorforge_scrape.platforms import shopify_products

from .fakes import fixture_bytes, fixture_text

KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"


def test_registry_is_consistent_with_the_access_register():
    reg = Register()
    assert len(REGISTRY) >= 13 and {"kde", "apc", "kde_store", "ardupilot_hw", "px4_hw", "betaflight_targets", "ecalc", "tyto", "mqtb"} <= set(REGISTRY)
    for a in adapters(status="built"):
        for host in a.hosts + a.file_hosts:
            assert reg.rule_for_host(host) is not None, f"{a.name}: {host} has no register row"
            if a.seeds:
                reg.check(f"https://{host}/")  # a built adapter with seeds is one the register permits
    for a in adapters(kind="store", status="gated"):
        assert a.seeds == (), f"{a.name} is gated but has seeds"
        with pytest.raises(AccessDenied):
            reg.check(f"https://www.{a.hosts[0]}/products.json")
    for a in adapters(status="gated"):
        assert a.seeds == ()
    assert all(a.describe()["kind"] in ("manufacturer", "store", "database") for a in REGISTRY.values())


def test_lookups_by_host_url_and_pacing_class():
    assert {a.name for a in adapters_for_host("www.kdedirect.com")} == {"kde", "kde_store"}
    assert adapter_for_url(KDE_PRODUCT, kind="manufacturer").name == "kde" and adapter_for_url(KDE_PRODUCT, kind="store").name == "kde_store"
    assert adapter_for_url("https://cdn.shopify.com/s/files/1/0496/8205/files/KDE6213-108kV.pdf").name in {"kde", "emax"}  # a CDN shared by publishers: the linking page names the publisher
    assert adapter_for_url("https://nowhere.example/x") is None
    assert host_class_of("www.kdedirect.com") == "store" and host_class_of("www.apcprop.com") == "manufacturer" and host_class_of("database.tytorobotics.com") == "database"
    assert host_class_of("unknown.example") == "manufacturer"
    assert host_key("https://WWW.KDEDirect.com:443/x") == "kdedirect.com"
    assert guess_category(None, "F7 Flight Controller") == "flight_controller" and guess_category("Brushless Motors") == "motor" and guess_category("Wires") is None


def test_kde_adapter_classifies_and_names_parts():
    assert KDE.is_product_url(KDE_PRODUCT) and not KDE.is_product_url("https://www.kdedirect.com/pages/about") and not KDE.is_product_url("https://other.example/products/x")
    assert KDE.category_of(product_type="Brushless Motors") == "motor" and KDE.category_of(product_type="Electronic Speed Controllers") == "esc"
    assert KDE.category_of(product_type="Propeller Blades") == "propeller" and KDE.category_of(product_type="KDECAN Bus Wires") is None
    assert KDE.mpn_of("KDE6213XF-108 Brushless Motor for Heavy-Lift Electric Multi-Rotor (UAS) Series") == "KDE6213XF-108"
    assert KDE.mpn_of("KDE-125UVC-USA Electronic Speed Controller (ESC)", sku="KDE-125UVC-USA") == "KDE-125UVC-USA"
    assert KDE.mpn_of("Something else", sku=None) is None
    assert KDE.seeds == ("https://www.kdedirect.com/products.json",) and KDE.platform == "shopify" and KDE.route.value == "structured"
    cap = RawCapture(url=KDE_PRODUCT, fetched_at=__import__("datetime").date(2026, 10, 10), content_type="text/html", sha256="x" * 64, path="/tmp/x.html")
    rec = KDE.parse_specs(cap, fixture_bytes("kdedirect.com", "product_kde6213xf-108_excerpt.html"), "motor", "KDE6213XF-108")
    assert rec.brand == "KDE Direct" and rec.fields["kv"] == 108 and rec.source.publisher == "KDE Direct"


def test_apc_adapter_names_dat_files():
    assert APC.is_product_url("https://www.apcprop.com/files/PER3_10x45MR.dat") and APC.is_product_url("https://www.apcprop.com/files/PER3_10x45MR.DAT") and APC.category_of() == "propeller"
    assert not APC.is_product_url("https://www.apcprop.com/files/PER2_MAXPE.DAT")  # PER2 summaries are not the per-propeller tables the engine parses
    assert APC.mpn_of("https://www.apcprop.com/files/PER3_10x45MR.dat") == "10X45MR" and APC.mpn_of("/files/PER2_MAXPE.DAT") is None
    assert APC.mpn_of("PER3_18x8E.dat") == "18X8E"
    assert APC.seeds[0].startswith("https://www.apcprop.com/technical-information/")


def test_shopify_store_yields_listing_candidates_from_products_json():
    prods = shopify_products(fixture_bytes("kdedirect.com", "products_limit3.json"), "https://www.kdedirect.com/")
    cands = KDE_STORE.listings_from_products(prods, __import__("datetime").date(2026, 10, 10))
    assert len(cands) >= 3 and all(c.store == "kde_store" and c.method == "platform" and c.currency == "USD" for c in cands)
    motor = next(c for c in cands if c.sku == "KDE6213XF-108")
    assert motor.brand == "KDE Direct" and motor.mpn == "KDE6213XF-108" and motor.category == "motor" and motor.price > 0 and motor.availability in ("in_stock", "out_of_stock")
    assert motor.url.startswith("https://www.kdedirect.com/products/kde6213xf-108") and motor.units == 1 and not motor.units_inferred
    esc = next(c for c in cands if c.sku == "KDE-125UVC-USA")
    assert esc.category == "esc"
    assert KDE_STORE.products_json_url(2) == "https://www.kdedirect.com/products.json?limit=250&page=2"
    assert KDE_STORE.shipping.estimate(299.0) == (None, "shipping policy not read; estimate unavailable")
    gated = REGISTRY["racedayquads"]
    assert gated.status == "gated" and gated.shipping.ships_from == "US" and "GAT-014" in gated.note


def test_robots_fixture_matches_the_register_claims():
    """The register says kdedirect.com robots 'allowed' and apcprop.com disallows only /wp-admin/: the saved files agree."""
    assert "Disallow: /wp-admin/" in fixture_text("apcprop.com", "robots.txt") and "Disallow: /files" not in fixture_text("apcprop.com", "robots.txt")
    assert "Disallow: /products.json" not in fixture_text("kdedirect.com", "robots.txt")
