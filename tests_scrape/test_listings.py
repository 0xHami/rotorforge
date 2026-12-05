"""Listings (SCR-019..028): extraction paths, variants and units, matching thresholds of docs/ACQUISITION.md, exchange rates, shipping
rules and the writer's history / latest / stale / gone behaviour. The real sourced catalogue is matched against the saved
KDE products.json so the thresholds are proven on real identifiers."""
from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from rotorforge_engine.catalog.ingest import calc_match
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_scrape.adapters.stores import KDE_STORE
from rotorforge_scrape.listings import extract as ex
from rotorforge_scrape.listings import match as listing_match
from rotorforge_scrape.listings.fx import ECB_URL, FxTable, convert, parse_ecb
from rotorforge_scrape.listings.match import MatchResult, match
from rotorforge_scrape.listings.shipping import ShippingRule
from rotorforge_scrape.listings.variants import split_variant_fields, units_from_text, variant_label
from rotorforge_scrape.listings.writer import ListingsWriter, to_listing
from rotorforge_scrape.platforms import shopify_products
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import fixture_bytes

JSONLD_PAGE = """<html><head><title>KDE6213XF-108</title><script type="application/ld+json">
{"@context":"https://schema.org/","@type":"Product","name":"KDE6213XF-108 Brushless Motor","sku":"KDE6213XF-108","gtin13":"0012345678905","mpn":"KDE6213XF-108",
 "brand":{"@type":"Brand","name":"KDE Direct"},"aggregateRating":{"@type":"AggregateRating","ratingValue":"4.8","reviewCount":"12"},
 "offers":[{"@type":"Offer","url":"https://shop.example/products/kde6213xf-108?variant=1","price":"299.00","priceCurrency":"USD","availability":"https://schema.org/InStock","sku":"KDE6213XF-108"},
           {"@type":"Offer","url":"https://shop.example/products/kde6213xf-108?variant=2","name":"Set of 2","price":"579.00","priceCurrency":"USD","availability":"http://schema.org/OutOfStock"}]}
</script></head><body>page</body></html>"""
OG_PAGE = """<html><head><meta property="og:title" content="Prop 10x4.5 (2 pcs)"><meta property="og:url" content="https://shop.example/p/prop"><meta property="product:price:amount" content="4.99">
<meta property="product:price:currency" content="GBP"><meta property="product:availability" content="instock"></head><body></body></html>"""
SEL_PAGE = "<html><body><h1 class='t'>Motor X 1700KV</h1><span class='p'>$12.50</span><span class='s'>In Stock</span><span class='k'>MX-1700</span></body></html>"


def comp(cid, category, brand, mpn, gtin=None, aliases=(), kv=None):
    return SimpleNamespace(id=cid, category=category, brand=brand, mpn=mpn, gtin=gtin, sku_aliases=list(aliases), kv=kv)


# ---------------------------------------------------------------- extraction (SCR-019)
def test_jsonld_offers_become_candidates_with_identifiers_and_ratings():
    cands = ex.from_jsonld(JSONLD_PAGE, "https://shop.example/products/kde6213xf-108", "shop", date(2026, 10, 10))
    assert len(cands) == 2 and cands[0].method == "jsonld"
    a, b = cands
    assert a.price == 299.0 and a.currency == "USD" and a.availability == "in_stock" and a.in_stock is True and a.barcode == "0012345678905" and a.brand == "KDE Direct"
    assert a.sku == "KDE6213XF-108" and a.mpn == "KDE6213XF-108" and a.rating == 4.8 and a.review_count == 12 and a.units == 1 and a.url.endswith("variant=1")
    assert b.variant == "Set of 2" and b.units == 2 and b.units_inferred and b.availability == "out_of_stock" and b.in_stock is False and b.price == 579.0
    agg = '<script type="application/ld+json">{"@type":"Product","name":"Bulk","offers":{"@type":"AggregateOffer","lowPrice":"10","highPrice":"20","priceCurrency":"EUR","offerCount":3}}</script>'
    c = ex.from_jsonld(agg, "u", "s")[0]
    assert c.price == 10.0 and c.currency == "EUR" and c.availability is None and c.in_stock is None
    assert ex.availability_from("https://schema.org/PreOrder") == "preorder" and ex.availability_from("weird") == "unknown" and ex.availability_from(True) == "in_stock"


def test_opengraph_and_selector_paths_and_the_order():
    og = ex.from_opengraph(OG_PAGE, "https://shop.example/x", "shop")
    assert len(og) == 1 and og[0].price == 4.99 and og[0].currency == "GBP" and og[0].units == 2 and og[0].availability == "in_stock" and og[0].url == "https://shop.example/p/prop" and og[0].method == "og"
    sel = ex.from_selectors(SEL_PAGE, "https://shop.example/m", "shop", {"title": "h1.t", "price": ".p", "availability": ".s", "sku": ".k"})
    assert sel[0].price == 12.5 and sel[0].availability == "in_stock" and sel[0].sku == "MX-1700" and sel[0].method == "selectors"
    assert ex.from_selectors(SEL_PAGE, "u", "s", {"title": "h2.missing"}) == []
    assert ex.extract(JSONLD_PAGE, "u", "s")[0].method == "jsonld" and ex.extract(OG_PAGE, "u", "s")[0].method == "og"
    assert ex.extract(SEL_PAGE, "u", "s", selectors={"title": "h1.t", "price": ".p"})[0].method == "selectors" and ex.extract("<html></html>", "u", "s") == []
    assert ex.extract(SEL_PAGE, "u", "s")[0].as_dict()["retrieved_at"] == date.today().isoformat() if ex.extract(SEL_PAGE, "u", "s") else True


# ---------------------------------------------------------------- variants and units (SCR-020)
@pytest.mark.parametrize("text,units,inferred", [
    ("KDE-CF155-DP Propeller Blades (CW/CCW Pair)", 2, True), ("Set of 4 motors", 4, True), ("Props 4-Pack", 4, True), ("2pcs ESC", 2, True), ("Motor x4", 4, True),
    ("10x4.5 propeller", 1, False), ("2 CW + 2 CCW props", 4, True), ("3 pairs of blades", 6, True), ("Qty: 10", 10, True), ("Twin pack", 2, True), ("Two pcs", 2, True),
    ("KDE6213XF-108 Brushless Motor", 1, False), ("Battery 6S 22000mAh", 1, False), (None, 1, False),
    # a size is no count, nor is a part bundled with the listing (SCR-065): the pitch's 8 in '24.5" x 8.1' sells no 8 pieces
    ('KDE-CF245-TP Propeller Blades, 24.5" x 8.1, Triple-Edition Series (CW/CCW Set)', 1, False),
    ('KDE-CF125-DP Propeller Blades, 12.5" x 4.3, Dual-Edition Series (CW/CCW Pair)', 2, True), ("KDE-CF125-DP & 2x KDE-DPA-ML", 1, False),
    ('24.5" x 8.1 propeller', 1, False), ("HQ MacroQuad Prop 10X4.5X3(2CCW+2CW) Black", 4, True),
    # 'N pcs/pair' is one pair, whatever the pieces that make it (SCR-067): four separated blades, two one-piece propellers
    ("G26*8.5 UAV Propellers 4PCS/Pair – Carbon Fiber Glossy", 2, True), ("P21*6.3 Prop-2PCS/PAIR", 2, True), ("Props 4 pcs", 4, True),
])
def test_units_from_text(text, units, inferred):
    n, matched = units_from_text(text)
    assert n == units and (matched is not None) == inferred


def test_variant_labels_and_fields():
    assert variant_label(["1700KV", "CW", None, "Default Title"]) == "1700KV / CW" and variant_label(["Default Title"]) is None
    assert split_variant_fields("1700KV / CW") == {"kv": "1700", "rotation": "CW"} and split_variant_fields("Blue 10x4.5") == {"diameter_in": "10", "pitch_in": "4.5"}
    assert split_variant_fields("KV 108") == {"kv": "108"} and split_variant_fields(None) == {}


# ---------------------------------------------------------------- exchange rates (SCR-025)
def test_ecb_rates_convert_to_usd_with_provenance(tmp_path):
    t = parse_ecb(fixture_bytes("ecb.europa.eu", "eurofxref-daily.xml"))
    assert t.date == date(2026, 10, 9) and t.rates["USD"] == 1.1206 and t.rates["EUR"] == 1.0 and "GBP" in t.rates and t.source == "ecb"
    assert t.to_usd(100, "USD") == (100.0, 1.0) and t.to_usd(100, "EUR") == (112.06, 1.1206)
    usd, rate = t.to_usd(100, "GBP")
    assert usd == round(100 / t.rates["GBP"] * 1.1206, 2) and rate == 1.1206 / t.rates["GBP"]
    assert t.to_usd(1, "XYZ") == (None, None)
    assert not t.is_stale(date(2026, 10, 14)) and t.is_stale(date(2026, 10, 15))
    p = t.save(tmp_path / "fx")
    assert p.name == "ecb_2026-10-09.json" and FxTable.load_latest(tmp_path / "fx").rates == t.rates and FxTable.load_latest(tmp_path / "nothing") is None
    assert convert(None, "USD", t) == (None, convert(None, "USD", t)[1]) and convert(None, "USD", t)[1].notes == ["no price on the listing"]
    assert convert(10, "USD", None) == (10.0, convert(10, "USD", None)[1]) and convert(10, "USD", None)[1].rate == 1.0
    assert convert(10, "EUR", None)[0] is None and "no exchange-rate table" in convert(10, "EUR", None)[1].notes[0]
    usd, note = convert(10, "GBP", t, today=date(2026, 10, 20))
    assert usd and note.fx_date == "2026-10-09" and note.source == "ecb" and "older than 5 days" in note.notes[0]
    assert convert(10, "XYZ", t)[0] is None and "not in the ecb table" in convert(10, "XYZ", t)[1].notes[0]
    assert ECB_URL.endswith("eurofxref-daily.xml")
    with pytest.raises(ValueError):
        parse_ecb(b"<root/>")


# ---------------------------------------------------------------- shipping (SCR-026)
def test_shipping_rules_give_a_number_or_a_reason():
    assert ShippingRule("flat", flat_usd=9.5).estimate(100) == (9.5, "flat $9.50 per policy")
    assert ShippingRule("free_threshold", flat_usd=7.0, free_above_usd=99.0).estimate(120) == (0.0, "free above $99 per policy")
    assert ShippingRule("free_threshold", flat_usd=7.0, free_above_usd=99.0).estimate(50) == (7.0, "flat $7.00 below the free-shipping threshold")
    assert ShippingRule("free_threshold", free_above_usd=99.0).estimate(50)[0] is None and ShippingRule("free_threshold", free_above_usd=99.0).estimate(None)[0] is None
    assert ShippingRule("per_item", per_item_usd=2.0).estimate(10, units=4) == (8.0, "$2.00 per item per policy")
    assert ShippingRule("free").estimate(1) == (0.0, "free shipping per policy") and ShippingRule().estimate(10) == (None, "shipping policy not read; estimate unavailable")
    assert ShippingRule("flat", flat_usd=5, ships_to_us=False).estimate(10) == (None, "store does not ship to the US")


# ---------------------------------------------------------------- matching (SCR-021)
def test_match_thresholds_methods_and_ambiguity():
    motor = comp("RF-MOT-aaaaaaaa", "motor", "KDE Direct", "KDE6213XF-108", gtin="0012345678905", aliases=["GF-KDE6213-108"], kv=108)
    sibling = comp("RF-MOT-bbbbbbbb", "motor", "KDE Direct", "KDE6213XF-185", kv=185)
    esc = comp("RF-ESC-cccccccc", "esc", "KDE Direct", "KDE-UAS125UVC")
    other_brand = comp("RF-MOT-dddddddd", "motor", "T-Motor", "U8II")
    comps = [motor, sibling, esc, other_brand]
    c = ex.ListingCandidate(store="s", url="u", title="Some motor", barcode="001-2345-67890-5")
    m = match(c, comps)
    assert m.attached and m.component_id == "RF-MOT-aaaaaaaa" and m.method == "identifier" and m.score == 1.0
    c = ex.ListingCandidate(store="s", url="u", title="Motor", sku="gf-kde6213-108")
    assert match(c, comps).method == "identifier"
    c = ex.ListingCandidate(store="s", url="u", title="KDE6213XF-108 Brushless Motor", brand="KDE Direct", sku="KDE6213XF-108")
    m = match(c, comps)
    assert m.method == "brand_mpn" and m.score == 0.95 and m.component_id == "RF-MOT-aaaaaaaa"
    c = ex.ListingCandidate(store="s", url="u", title="Heavy lift motor KDE6213XF-108", variant="108KV")
    assert match(c, comps).method == "title_variant" and match(c, comps).score == 0.90
    c = ex.ListingCandidate(store="s", url="u", title="Heavy lift motor KDE6213XF-108", variant="Blue")
    m = match(c, comps)
    assert m.method == "title" and m.score == 0.85 and m.attached
    c = ex.ListingCandidate(store="s", url="u", title="Heavy lift motor KDE6213XF-108", variant="185KV")  # the variant contradicts the part's KV
    assert not match(c, comps).attached
    c = ex.ListingCandidate(store="s", url="u", title="KDE6213XF-108", brand="T-Motor")  # brand contradiction without an identifier
    assert not match(c, comps).attached
    c = ex.ListingCandidate(store="s", url="u", title="KDE6213XF-108 something", category="esc")  # category gating
    assert not match(c, comps).attached and "no catalogue part" in match(c, comps).reason
    dup = comp("RF-MOT-eeeeeeee", "motor", "KDE Direct", "KDE6213XF-108")
    c = ex.ListingCandidate(store="s", url="u", title="KDE6213XF-108 Brushless Motor", brand="KDE Direct", sku="KDE6213XF-108")
    m = match(c, [*comps, dup])
    assert not m.attached and m.reason.startswith("ambiguous") and len(m.considered) == 2
    assert not match(ex.ListingCandidate(store="s", url="u", title="Unrelated thing"), comps).attached


def test_part_numbers_match_as_whole_codes_and_store_skus_only_when_equal():
    """SCR-066: a store SKU names the part only when it equals the MPN, a contradicting brand always excludes, an MPN counts in a
    title only as a whole code (never inside a longer code or a longer number), and an identifier beats a title-only rival."""
    lumenier = comp("RF-ANT-aaaaaaaa", "antenna", "Lumenier", "10056")
    e, ep, short = comp("RF-PRP-e", "propeller", "APC", "55X45E"), comp("RF-PRP-ep", "propeller", "APC", "55X45EP"), comp("RF-PRP-s", "propeller", "APC", "475X4")
    ec = comp("RF-PRP-ec", "propeller", "APC", "475X45EC")
    comps = [lumenier, e, ep, short, ec]
    # T-Motor's SKU AWD11010056 contains Lumenier's part number 10056 and names another part
    assert not match(ex.ListingCandidate(store="tmotor", url="u", title="MN501-S KV240", brand="T-Motor", sku="AWD11010056"), comps).attached
    # each APC code attaches to its own part: '55X45E' sits inside '5.5x4.5EP' and '475X4' inside '4.75x4.5EC', so neither is a runner-up
    for title, want in (("5.5x4.5EP", "RF-PRP-ep"), ("5.5x4.5E", "RF-PRP-e"), ("4.75x4.5EC", "RF-PRP-ec")):
        m = match(ex.ListingCandidate(store="apc", url="u", title=title), comps)
        assert m.attached and m.component_id == want, (title, m.reason)
        assert all(c.score < 0.85 for c in m.considered[1:])
    # a barcode match is not made ambiguous by a part whose only evidence is the title
    tango = comp("RF-RAD-tango", "radio", "Team BlackSheep", "TBS-TANGO2PRO", gtin="0012345678905")
    tracer = comp("RF-RX-tracer", "radio", "Team BlackSheep", "TANGO2")
    m = match(ex.ListingCandidate(store="tbs", url="u", title="TBS Tango2 radio", barcode="0012345678905"), [tango, tracer])
    assert m.attached and m.component_id == "RF-RAD-tango" and m.method == "identifier"


def test_saved_apc_feed_attaches_each_propeller_to_its_own_part():
    """The APC store feed through the store adapter, matched against the sourced catalogue: each code to its own part (SCR-066)."""
    from rotorforge_scrape.adapters.stores import APC_STORE

    cat = Catalogue.load_dir(REPO_ROOT / "catalog_data" / "sourced")
    comps = list(cat.components.values())
    cands = APC_STORE.listings_from_products(APC_STORE.products(fixture_bytes("apcprop.com", "store_products_search_5x4.5.json")), date(2026, 11, 21))
    by_mpn = {c.mpn: c.id for c in comps if c.brand == "APC"}
    for cand in cands:
        m = match(cand, comps)
        assert m.attached and m.component_id == by_mpn[cand.mpn], (cand.title, m.reason)
        assert cand.price is not None and cand.price < 10 and cand.currency == "USD"  # the Store API's minor units read as dollars
        assert cand.brand == "APC"  # the Store API names no brand: the store sells APC's own parts (SCR-067)


def test_a_makers_own_store_names_its_brand_and_its_part_number_is_not_rivalled_by_a_shorter_code():
    """SCR-067. APC's store names no brand in its feed: its listing of '12x4' is APC's, so T-Motor's propeller of the same code is
    no rival. The store's own part number 'B14X10E-T' names that part, and the shorter 'B14X10E' its title holds as the start of the
    number does not make it ambiguous; a part the title names beside the number, whose code is no part of it, still does."""
    from rotorforge_scrape.adapters.stores import APC_STORE

    assert APC_STORE.brand_rule is not None and APC_STORE.brand_rule("12x4") == "APC"
    twelve = [comp("RF-PRP-apc", "propeller", "APC", "12X4"), comp("RF-PRP-tm", "propeller", "T-Motor", "12X4")]
    unbranded = ex.ListingCandidate(store="apc_store", url="https://www.apcprop.com/product/12x4/", title="12x4", mpn="12X4")
    assert not match(unbranded, twelve).attached  # no brand shown: the two parts of the same code both qualify
    named = ex.ListingCandidate(store="apc_store", url=unbranded.url, title="12x4", mpn="12X4", brand=APC_STORE.brand_rule("12x4"))
    assert match(named, twelve).component_id == "RF-PRP-apc"
    comps = [comp("RF-PRP-t", "propeller", "APC", "B14X10E-T"), comp("RF-PRP-e", "propeller", "APC", "B14X10E"), comp("RF-PRP-o", "propeller", "APC", "14X10")]
    m = match(ex.ListingCandidate(store="apc_store", url="u", title="B14x10E-T", mpn="B14X10E-T", brand="APC"), comps)
    assert (m.component_id, m.method) == ("RF-PRP-t", "brand_mpn") and [c.method for c in m.considered] == ["brand_mpn", "title_variant", "inside"]
    assert match(ex.ListingCandidate(store="apc_store", url="u", title="B14x10E", mpn="B14X10E", brand="APC"), comps).component_id == "RF-PRP-e"
    rival = comps + [comp("RF-PRP-r", "propeller", "APC", "LP14010")]
    amb = match(ex.ListingCandidate(store="apc_store", url="u", title="B14x10E-T replaces LP14010", mpn="B14X10E-T", brand="APC"), rival)
    assert not amb.attached and amb.reason.startswith("ambiguous")


def test_a_propeller_listing_counts_packs():
    """SCR-065: a propeller is counted in packs, so its listing's units are packs (DECISIONS.md section 6)."""
    from rotorforge_scrape.listings.writer import listing_packs

    assert listing_packs(2, True, 2) == (1, None)  # '(CW/CCW Pair)' of a pair: one pack
    assert listing_packs(1, False, 2) == (1, None)  # no count stated: one pack
    assert listing_packs(4, True, 2) == (2, None)
    n, why = listing_packs(3, True, 2)
    assert n is None and "no whole number of packs" in (why or "")
    assert listing_packs(4, True, None) == (4, None)  # a part without a pack size counts the listing's units
    pair = ex.ListingCandidate(store="kde_store", url="u", title="KDE-CF125-DP Propeller Blades, 12.5\" x 4.3 (CW/CCW Pair)", price=95.0, units=2,
                               units_inferred=True, retrieved_at=date(2026, 11, 7))
    listing, _ = to_listing(pair, MatchResult("RF-PRP-aaaaaaaa", "brand_mpn", 0.95), None, ShippingRule(ships_from="US"), pack=2)
    assert listing is not None and listing.units_per_listing == 1 and listing.price_usd == 95.0
    odd = ex.ListingCandidate(store="s", url="u", title="Props x3", price=9.0, units=3, units_inferred=True, retrieved_at=date(2026, 11, 7))
    assert to_listing(odd, MatchResult("RF-PRP-aaaaaaaa", "title", 0.85), None, None, pack=2)[0] is None


def test_the_listing_matcher_shares_the_engines_brand_aliases():
    # one table of brand spellings for listings and calculator records (CAT-035)
    assert listing_match.BRAND_ALIASES is calc_match.BRAND_ALIASES
    assert listing_match.norm_brand("KDEDirect") == listing_match.norm_brand("KDE Direct") == calc_match.brand_key("KDE") == "kdedirect"


def test_real_catalogue_attaches_the_kde_motor_from_products_json():
    cat = Catalogue.load_dir(REPO_ROOT / "catalog_data" / "sourced")
    comps = list(cat.components.values())
    kde = [c for c in comps if c.mpn == "KDE6213XF-108"]
    assert len(kde) == 1, "the sourced catalogue holds the KDE6213XF-108 once"
    cands = KDE_STORE.listings_from_products(shopify_products(fixture_bytes("kdedirect.com", "products_limit3.json"), "https://www.kdedirect.com/"), date(2026, 10, 10))
    results = {c.sku: match(c, comps) for c in cands}
    assert results["KDE6213XF-108"].attached and results["KDE6213XF-108"].component_id == kde[0].id and results["KDE6213XF-108"].method == "brand_mpn"
    assert not results["KDECAN-KIT-V2"].attached


# ---------------------------------------------------------------- writer (SCR-027, SCR-028)
def _cand(store="kde_store", url="https://www.kdedirect.com/products/kde6213xf-108", price=299.0, ccy="USD", avail="in_stock", day=date(2026, 10, 10), title="KDE6213XF-108 Brushless Motor"):
    return ex.ListingCandidate(store=store, url=url, title=title, brand="KDE Direct", sku="KDE6213XF-108", price=price, currency=ccy, availability=avail, retrieved_at=day, method="platform")


def test_to_listing_prices_in_usd_with_fx_and_shipping():
    m = MatchResult("RF-MOT-aaaaaaaa", "brand_mpn", 0.95)
    l, notes = to_listing(_cand(), m, None, ShippingRule("flat", flat_usd=9.5))
    assert l.price_usd == 299.0 and l.fx_rate == 1.0 and l.fx_date is None and l.shipping_estimate_usd == 9.5 and l.match_method == "brand_mpn" and l.in_stock and l.stock is None
    t = parse_ecb(fixture_bytes("ecb.europa.eu", "eurofxref-daily.xml"))
    l, notes = to_listing(_cand(price=100.0, ccy="EUR", avail="out_of_stock"), m, t, None)
    assert l.price_usd == 112.06 and l.fx_rate == 1.1206 and l.fx_date == date(2026, 10, 9) and l.fx_source == "ecb" and l.currency_original == "EUR" and l.price_original == 100.0
    assert not l.in_stock and l.stock == 0 and l.shipping_estimate_usd is None and "no shipping rule" in notes[-1]
    assert to_listing(_cand(price=100.0, ccy="EUR"), m, None, None) == (None, ["no exchange-rate table; EUR price left unconverted"])
    assert to_listing(_cand(), MatchResult(None, None, 0.5, reason="nope"), None, None) == (None, ["nope"])


def test_writer_keeps_history_latest_stale_and_gone(tmp_path):
    w = ListingsWriter(tmp_path / "listings")
    m = MatchResult("RF-MOT-aaaaaaaa", "brand_mpn", 0.95)
    day0 = date(2026, 10, 10)
    l1, _ = to_listing(_cand(day=day0), m, None, None)
    l2, _ = to_listing(_cand(url="https://www.kdedirect.com/products/kde6213xf-108?variant=2", day=day0), MatchResult("RF-MOT-bbbbbbbb", "title", 0.85), None, None)
    l3, _ = to_listing(_cand(store="other_store", url="https://other.example/p", day=day0), m, None, None)
    rep = w.write([l1, l2, l3], day0)
    assert rep == {"written": 3, "latest": 3, "newly_stale": 0, "stale_total": 0, "withdrawn": 0} and len(w.latest()) == 3
    # fifteen days later only kde_store is refreshed and shows l1 alone: l2 (weekly cadence, 2 cycles = 14 d) goes stale, the other store is untouched
    l1b, _ = to_listing(_cand(day=day0 + timedelta(days=15), price=289.0), m, None, None)
    rep = w.write([l1b], day0 + timedelta(days=15), stores_refreshed={"kde_store"})
    latest = {(l.store, l.url): l for l in w.latest()}
    assert rep["newly_stale"] == 1 and latest[("kde_store", l2.url)].stale and not latest[("other_store", l3.url)].stale and latest[("kde_store", l1.url)].price_usd == 289.0
    # a hot part goes stale after two daily cycles
    w2 = ListingsWriter(tmp_path / "hot")
    w2.write([l1, l2], day0)
    rep = w2.write([l1], day0 + timedelta(days=3), hot_ids={"RF-MOT-bbbbbbbb"})
    assert rep["newly_stale"] == 1
    rep = w2.write([l1], day0 + timedelta(days=3))
    assert rep["newly_stale"] == 0
    # gone
    assert w.mark_gone("kde_store", l2.url, 404, day0 + timedelta(days=16)) == 1
    g = {(l.store, l.url): l for l in w.latest()}[("kde_store", l2.url)]
    assert not g.in_stock and g.stock == 0
    w.record_unmatched(_cand(title="KDECAN-KIT-V2"), MatchResult(None, None, 0.0, reason="no catalogue part"))
    w.record_unpriced(_cand(price=10, ccy="EUR"), m, ["no table"])
    c = w.counts()
    assert c["history"] == 4 and c["latest"] == 3 and c["stale"] == 1 and c["out_of_stock"] == 1 and c["unmatched"] == 1 and c["unpriced"] == 1 and c["gone"] == 1
    assert json.loads((tmp_path / "listings" / "listings_unmatched.jsonl").read_text().splitlines()[0])["reason"] == "no catalogue part"


def test_a_size_printed_with_a_star_names_its_part():
    """T-Motor's store prints 'G26*8.5 UAV Propellers - Carbon Fiber Glossy': the star is the x of the size code, so the listing names
    G26X8.5 as a whole code. 'P21*6.3' is a longer code than 21X6.3 and names it only inside (0.80); another size names nothing."""
    comps = [comp("RF-PRP-g26", "propeller", "T-Motor", "G26X8.5"), comp("RF-PRP-p21", "propeller", "T-Motor", "21X6.3")]

    def sold(title):
        return match(ex.ListingCandidate(store="tmotor_store", url="u", title=title, brand="T-Motor"), comps)

    m = sold("G26*8.5 UAV Propellers - Carbon Fiber Glossy")
    assert m.attached and m.component_id == "RF-PRP-g26" and m.method == "title_variant"
    assert sold("G26×8.5 Propellers").component_id == "RF-PRP-g26"
    inside = sold("P21*6.3 UAV CF Polish Propellers - longer Flight Time")
    assert not inside.attached and inside.score == 0.80
    assert sold("G27*8.8 UAV Propellers - Carbon Fiber Glossy").considered == []


def test_two_spellings_of_a_page_are_one_page():
    """SCR-067: 'www.', the scheme, a trailing slash, the fragment and Shopify's variant parameter aside; a query that names the
    product is part of the page."""
    key = listing_match.page_key
    assert key("https://www.kdedirect.com/products/kde-cf305-tp?variant=26558927875") == key("http://KDEdirect.com/products/kde-cf305-tp/") == "kdedirect.com/products/kde-cf305-tp"
    assert key("https://store.tmotor.com/product/a.html#reviews") == "store.tmotor.com/product/a.html"
    one = key("https://shop.iflight.com/index.php?route=product/product&product_id=2155")
    assert one == "shop.iflight.com/index.php?route=product/product&product_id=2155" and one != key("https://shop.iflight.com/index.php?route=product/product&product_id=2141")
    assert key("https://store.tmotor.com") == "store.tmotor.com/" and key(None) == "/"


def test_a_part_is_sold_on_the_page_it_was_read_from():
    """SCR-067: a part read from a product page of a store is sold on that page. Another page of the store that names it sells
    another product (the separated blades of the same size, a combo with the motor) and attaches to nothing; the page's only
    listing is the page's only part, whatever its title prints. A page two parts were read from, a page with several listings, a
    variant and a part with no page on the store are matched by their words."""
    store = "https://store.tmotor.com/product/"
    srcs = {"s1": SimpleNamespace(url=store + "g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html"), "s2": SimpleNamespace(url=store + "u15l-manned-aircraft-uav-motor.html"),
            "s3": SimpleNamespace(url=store + "polish-carbon-fiber-21x6_3-prop.html"), "s4": SimpleNamespace(url="https://uav-en.tmotor.com/2019/Motors_0429/250.html"),
            "s5": SimpleNamespace(url=store + "mn805-s.html"), "s6": SimpleNamespace(url="https://store.tmotor.com/uploads/g26.pdf")}

    def part(cid, category, mpn, *sources, kv=None):
        c = comp(cid, category, "T-Motor", mpn, kv=kv)
        c.provenance = {f"f{i}": SimpleNamespace(source_id=s) for i, s in enumerate(sources)}
        return c

    comps = [part("RF-PRP-g26", "propeller", "G26X8.5", "s1", "s6", "s-unknown"), part("RF-MOT-u15", "motor", "U15L KV43", "s2", kv=43),
             part("RF-PRP-p21", "propeller", "21X6.3", "s3"), part("RF-MOT-mn5", "motor", "MN501-S KV240", "s4", kv=240),
             part("RF-MOT-120", "motor", "MN805-S KV120", "s5", kv=120), part("RF-MOT-170", "motor", "MN805-S KV170", "s5", kv=170)]
    pages = listing_match.own_pages(comps, srcs, lambda u: "store.tmotor.com/product/" in u)
    assert pages.of_part["RF-PRP-g26"] == {"store.tmotor.com/product/g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html"}  # the product page; no file, no unknown source
    assert "RF-MOT-mn5" not in pages.of_part and pages.parts_of["store.tmotor.com/product/mn805-s.html"] == {"RF-MOT-120", "RF-MOT-170"}

    def on(page, title, brand="T-Motor", **kw):
        return ex.ListingCandidate(store="tmotor_store", url=store + page, title=title, brand=brand, **kw)

    own = match(on("g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html", "G26*8.5 UAV Propellers - Carbon Fiber Glossy"), comps, pages=pages)
    assert (own.component_id, own.method, own.score) == ("RF-PRP-g26", "own_page", 1.0)
    # another page of the store that names the part: the separated blades, a combo with the motor
    separated = on("g26x8_5-prop-4pcs-1pair-glossy-carbon-fiber.html", "G26*8.5 UAV Propellers 4PCS/Pair – Carbon Fiber Glossy")
    combo = on("u15l-manned-aircraft-combo.html", "U15L KV43 Manned Aircraft Combo")
    assert not match(separated, comps, pages=pages).attached and not match(combo, comps, pages=pages).attached
    assert match(combo, comps).component_id == "RF-MOT-u15"  # by its words alone the combo names its motor: the page is what tells them apart
    # the page's only listing is the page's only part, whatever the title prints
    polish = on("polish-carbon-fiber-21x6_3-prop.html", "P21*6.3 UAV CF Polish Propellers - longer Flight Time")
    m = match(polish, comps, pages=pages)
    assert (m.component_id, m.method) == ("RF-PRP-p21", "own_page") and m.reason == "the listing is the page the part was read from, the only part read from it"
    assert not match(polish, comps, pages=pages, alone=False).attached  # the page printed several offers: which one is the part's is not said
    assert not match(on("polish-carbon-fiber-21x6_3-prop.html", polish.title, variant="10mm hole"), comps, pages=pages).attached
    assert not match(on("polish-carbon-fiber-21x6_3-prop.html", polish.title, brand="HQProp"), comps, pages=pages).attached
    # a page two parts were read from is matched by its words: a KV resolves it, no KV names neither
    kv = match(on("mn805-s.html", "MN805-S KV170 Heavy Lift Motor"), comps, pages=pages)
    assert (kv.component_id, kv.method) == ("RF-MOT-170", "title_variant") and not match(on("mn805-s.html", "MN805-S Heavy Lift Motor"), comps, pages=pages).attached
    # a part with no page on the store is matched by its words on any page of it
    assert match(on("mn501-s.html", "MN501-S KV240 Motor"), comps, pages=pages).component_id == "RF-MOT-mn5"
    # the part's own page wins over a part only its title names
    comps.append(comp("RF-PRP-x", "propeller", "T-Motor", "G26X8.5 V2"))
    assert match(on("g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html", "G26X8.5 V2 and G26*8.5"), comps, pages=pages).component_id == "RF-PRP-g26"


def test_a_listing_its_page_no_longer_gives_is_withdrawn(tmp_path):
    """SCR-067: a run names the pages it read; a latest row on one of them that the run did not write again leaves the file. Rows
    on pages the run did not read stay, and so does the history of every observation."""
    w = ListingsWriter(tmp_path / "listings")
    day = date(2026, 11, 7)
    motor, combo = MatchResult("RF-MOT-aaaaaaaa", "title_variant", 0.90), "https://store.tmotor.com/product/u15l-manned-aircraft-combo.html"
    wrong, _ = to_listing(_cand(store="tmotor_store", url=combo, day=day), motor, None, None)
    right, _ = to_listing(_cand(store="tmotor_store", url="https://store.tmotor.com/product/u15l-manned-aircraft-uav-motor.html", day=day), motor, None, None)
    unread, _ = to_listing(_cand(store="tmotor_store", url="https://store.tmotor.com/product/other.html", day=day), MatchResult("RF-MOT-bbbbbbbb", "title", 0.85), None, None)
    assert w.write([wrong, right, unread], day)["withdrawn"] == 0
    key = listing_match.page_key
    rep = w.write([right], day, stores_refreshed=set(), reread={("tmotor_store", key(combo)), ("tmotor_store", key(right.url)), ("kde_store", key(unread.url))})
    assert rep["withdrawn"] == 1 and rep["latest"] == 2 and {l.url for l in w.latest()} == {right.url, unread.url}
    assert len(w.history.read_text().splitlines()) == 4  # every observation stays in the history file
    assert w.write([right], day, stores_refreshed=set())["withdrawn"] == 0  # no page named: nothing is withdrawn
