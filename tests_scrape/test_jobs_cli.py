"""Jobs, status and the CLI (SCR-029..034) on the fake session: discovery fills the frontier from products.json and an index
page, refresh_specs fetches what is due with conditional GET and writes candidates, refresh_listings matches the KDE store
against the sourced catalogue, refresh_fx saves the day's rates, status reports it all, and the CLI never fetches without
being asked."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import read_candidates
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_scrape import cli, jobs
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.status import render, status

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime, settings_for

KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"
PJ1 = "https://www.kdedirect.com/products.json?limit=250&page=1"
APC_INDEX = "https://www.apcprop.com/technical-information/performance-data/"
NOW = datetime(2026, 10, 10, 23, 0, tzinfo=UTC)


def kde_session() -> FakeSession:
    s = FakeSession()
    s.add(PJ1, 200, fixture_bytes("kdedirect.com", "products_limit3.json"), "application/json")
    s.add(KDE_PRODUCT, 200, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"), ETag='"v1"')
    s.add(APC_INDEX, 200, fixture_text("apcprop.com", "performance-data_excerpt.html"))
    s.add("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", 200, fixture_bytes("ecb.europa.eu", "eurofxref-daily.xml"), "text/xml")
    return s


def test_discover_files_products_and_dat_links(tmp_path):
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("kde", rt=rt)
    assert rep["added"] == 3 and rep["frontier"]["discovered"] == 3 and rep["errors"] == []
    fr = Frontier(rt.settings.frontier_dir, "kde")
    assert fr.records[KDE_PRODUCT].meta["category"] == "motor" and fr.records[KDE_PRODUCT].meta["mpn"] == "KDE6213XF-108" and fr.records[KDE_PRODUCT].kind == "product"
    assert fr.records["https://www.kdedirect.com/products/kdecan-kit-v2"].meta["category"] is None if "https://www.kdedirect.com/products/kdecan-kit-v2" in fr.records else True
    assert sess.urls() == [PJ1]  # fewer than 250 products: one page, no second request
    rep = jobs.discover("apc", rt=rt)
    assert rep["added"] > 50 and all(r.kind == "dat" and r.meta["category"] == "propeller" and r.parent_url == APC_INDEX for r in Frontier(rt.settings.frontier_dir, "apc").records.values())
    rep = jobs.discover("racedayquads", rt=rt)
    assert rep["added"] == 0 and "gated" in rep["skipped"] and not any("racedayquads" in u for u in sess.urls())
    assert jobs.discover("kde", rt=rt, dry_run=True)["skipped"].startswith("dry run")
    with pytest.raises(KeyError):
        jobs.discover("nope", rt=rt)


def test_refresh_specs_conditional_get_candidates_and_linked_pdfs(tmp_path):
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("kde", rt=rt)
    plan = jobs.refresh_specs("kde", rt=rt, dry_run=True)
    assert plan["due"] == 3 and KDE_PRODUCT in plan["would_fetch"]
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["fetched"] == 1 and rep["gone"] == 2 and rep["candidates"] == 1 and rep["linked"] >= 1 and rep["blocked"] == 0
    fr = Frontier(rt.settings.frontier_dir, "kde")
    assert fr.records[KDE_PRODUCT].status == "fetched" and fr.records[KDE_PRODUCT].etag == '"v1"' and fr.records[KDE_PRODUCT].content_sha
    pdfs = [r for r in fr.records.values() if r.kind == "pdf"]
    assert pdfs and all(r.parent_url == KDE_PRODUCT and r.meta["mpn"] == "KDE6213XF-108" and "cdn.shopify.com" in r.url for r in pdfs)
    sources, comps = read_candidates(rep["candidates_file"])
    assert len(comps) == 1 and comps[0]["mpn"] == "KDE6213XF-108" and len(sources) == 1 and sources[0].terms.value == "silent"
    text = Path(rep["candidates_file"]).read_text()
    assert '"kv": 108' in text
    # the linked datasheets are now due themselves (SCR-018); the fake CDN answers 404, so they are marked gone and nothing is left due
    second = jobs.refresh_specs("kde", rt=rt)
    assert second["due"] == rep["linked"] and second["gone"] == rep["linked"] and all("cdn.shopify.com" in u for u in sess.urls()[-rep["linked"]:])
    assert jobs.refresh_specs("kde", rt=rt)["due"] == 0
    # a month later the ETag round-trips and 304 means unchanged
    sess.add(KDE_PRODUCT, 304, b"", ETag='"v1"')
    rt.now = NOW + timedelta(days=31)
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["unchanged"] == 1 and sess.calls[-1][1]["If-None-Match"] == '"v1"'
    assert Frontier(rt.settings.frontier_dir, "kde").records[KDE_PRODUCT].note == "unchanged"


def test_refresh_specs_stops_the_host_on_a_block(tmp_path):
    sess = kde_session()
    sess.add(KDE_PRODUCT, 200, "<html><head><title>Just a moment...</title></head><body><script src='/cdn-cgi/challenge-platform/h/b/x'></script></body></html>")
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("kde", rt=rt)
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["blocked"] == 1 and rep["fetched"] == 0 and "challenge" in rep["errors"][0]
    fr = Frontier(rt.settings.frontier_dir, "kde")
    # due URLs are visited in order (kde-125uvc-usa → 404, kde6213xf-108 → block); the run stops there and kdecan-kit-v2 is never requested
    assert sum(1 for r in fr.records.values() if r.status == "blocked") == 1 and len([u for u in sess.urls() if "/products/" in u]) == 2
    assert fr.records["https://www.kdedirect.com/products/kdecan-kit-v2"].status == "discovered" and not any("kdecan" in u for u in sess.urls())


def test_refresh_listings_matches_the_kde_store_against_the_sourced_catalogue(tmp_path):
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW)
    plan = jobs.refresh_listings(dry_run=True, rt=rt)
    assert any(s["store"] == "kde_store" and s["would_fetch"] == PJ1 for s in plan["stores"]) and sess.calls == []
    assert {s["store"] for s in plan["skipped"]} >= {"racedayquads", "newbeedrone", "rotorriot", "pyrodrone"}
    rep = jobs.refresh_listings(store="kde_store", rt=rt)
    store_rep = rep["stores"][0]
    assert store_rep["pages"] == 1 and store_rep["attached"] >= 1 and store_rep["unmatched"] >= 1 and store_rep["errors"] == [] and rep["written"] == store_rep["attached"]
    latest = (rt.settings.listings_dir / "listings_latest.jsonl").read_text().splitlines()
    rows = [json.loads(l) for l in latest]
    motor = next(r for r in rows if r["sku"] == "KDE6213XF-108")
    # the product's page is the page the motor was read from, the only part read from it (SCR-067)
    assert motor["store"] == "kde_store" and motor["price_usd"] > 0 and motor["match_method"] == "own_page" and motor["fx_rate"] == 1.0 and motor["component_id"].startswith("RF-MOT-")
    assert (rt.settings.listings_dir / "listings_unmatched.jsonl").exists()
    assert Frontier(rt.settings.frontier_dir, "kde_store").records[PJ1].status == "fetched"
    again = jobs.refresh_listings(store="kde_store", rt=rt)
    assert again["skipped"][0]["why"].startswith("not due until")
    forced = jobs.refresh_listings(store="kde_store", rt=rt, force=True)
    assert forced["stores"][0]["pages"] == 1
    assert "error" in jobs.refresh_listings(store="nope", rt=rt)
    assert jobs.refresh_listings(store="racedayquads", rt=rt)["skipped"][0]["why"].startswith("gated") and not any("racedayquads" in u for u in sess.urls())


def test_listings_from_saved_pages_price_parts_with_no_request(tmp_path):
    """SCR-065, SCR-066: the store pages the spec readers saved are priced with no request: KDE's products.json, APC's Store API,
    CNHL's products.json (its US warehouse only) and a Lumenier product page, each listing dated by its capture and counted in
    packs for a propeller."""
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW)
    day = datetime(2026, 11, 7, 12, 0, tzinfo=UTC)
    for url, parts, ctype in (
        ("https://www.kdedirect.com/products.json?limit=250&page=1", ("kdedirect.com", "products_accessories_excerpt.json"), "application/json"),
        ("https://www.apcprop.com/wp-json/wc/store/v1/products?per_page=100&page=1", ("apcprop.com", "store_products_search_5x4.5.json"), "application/json"),
        ("https://chinahobbyline.com/products.json?limit=250&page=1", ("chinahobbyline.com", "products_limit5.json"), "application/json"),
        ("https://www.lumenier.com/products/fiber-optic-canister-v2-10km", ("lumenier.com", "product_fiber-optic-canister-v2-10km_excerpt.html"), "text/html"),
        ("https://store.tmotor.com/product/u-power-u5.html", ("store.tmotor.com", "product_u-power-u5_excerpt.html"), "text/html"),
    ):
        rt.store.save(url, fixture_bytes(*parts), ctype, status=200, fetched_at=day)
    rep = jobs.listings_from_captures(rt=rt)
    assert sess.calls == [] and "error" not in rep
    stores = {r["store"]: r for r in rep["stores"]}
    assert {"kde_store", "apc_store", "cnhl_store", "lumenier_store", "tmotor_store"} <= set(stores)
    assert all(stores[k]["attached"] >= 1 for k in ("kde_store", "apc_store", "cnhl_store", "lumenier_store", "tmotor_store"))
    rows = [json.loads(line) for line in (rt.settings.listings_dir / "listings_latest.jsonl").read_text().splitlines()]
    assert rows and all(r["retrieved_at"] == "2026-11-07" and r["ships_to_us"] for r in rows)
    assert all(r["ships_from"] == ("CN" if r["store"] == "tmotor_store" else "US") for r in rows)
    # T-Motor's store ships by international express, free from USD 200: below it the page states no rate, so no estimate is made
    u5 = next(r for r in rows if r["store"] == "tmotor_store")
    assert u5["price_usd"] == 125.9 and u5["shipping_estimate_usd"] is None
    cat = Catalogue.load_dir(rt.settings.catalogue_dir)
    ids = {(c.brand, c.mpn): c.id for c in cat.components.values()}
    def priced(cid):
        return sorted(r["price_usd"] for r in rows if r["component_id"] == cid)
    assert priced(ids[("KDE Direct", "KDE-CF125-DP")])[0] == 95.0  # a pair of a pair-pack propeller: one pack at $95, not $95 / 2
    assert all(r["units_per_listing"] == 1 for r in rows if r["component_id"] == ids[("KDE Direct", "KDE-CF125-DP")])
    assert priced(ids[("APC", "55X45EP")]) == [2.55] and priced(ids[("APC", "55X45E")]) == [2.55]
    assert priced(ids[("CNHL", "2201206PZ")]) == [39.99]  # the US warehouse's variant; the Global one gives no listing
    assert not any("variant=" in r["url"] and r["store"] == "cnhl_store" and r["variant"] and "Global" in r["variant"] for r in rows)
    canister = next(r for r in rows if r["store"] == "lumenier_store")
    assert canister["price_usd"] == 890.0 and canister["match_method"] == "identifier"
    # the live job leaves the saved-only stores alone: they have no seeds
    plan = jobs.refresh_listings(dry_run=True, rt=rt)
    assert {"apc_store", "cnhl_store", "lumenier_store"} <= {x["store"] for x in plan["skipped"]} and sess.calls == []
    assert "error" in jobs.listings_from_captures(store="racedayquads", rt=rt)
    # iFlight's shop is its United States storefront: its pages are read, from China, at the price the page prints
    from rotorforge_scrape.adapters.stores import IFLIGHT_STORE

    cands = IFLIGHT_STORE.listings_from_capture(fixture_bytes("shop.iflight.com", "product_xing2-2207_excerpt.html"), "https://shop.iflight.com/x", NOW.date())
    assert any(c.price == 20.99 and c.currency == "USD" for c in cands) and IFLIGHT_STORE.shipping.ships_from == "CN" and IFLIGHT_STORE.shipping.ships_to_us


def test_a_saved_page_prices_the_part_read_from_it_and_another_products_price_is_withdrawn(tmp_path):
    """SCR-067 on the sourced catalogue and three saved T-Motor pages. The one-piece G26X8.5 was read from its 2PCS page and is
    priced there, one pair a pack. The 4PCS page of the separated blades names the same size and prices nothing: the price an
    earlier run took from it for the one-piece propeller is withdrawn. The Polish propeller's page prints 'P21*6.3' and is the page
    the part 21X6.3 was read from, the only part read from it, so it prices that part."""
    from datetime import date

    from rotorforge_engine.schema.listings import Listing
    from rotorforge_scrape.listings.writer import ListingsWriter

    rt = make_runtime(tmp_path, FakeSession(), NOW)
    day = datetime(2026, 11, 7, 12, 0, tzinfo=UTC)
    base = "https://store.tmotor.com/product/"
    one_piece, separated, polish_page = "g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html", "g26x8_5-prop-4pcs-1pair-glossy-carbon-fiber.html", "polish-carbon-fiber-21x6_3-prop.html"
    for slug, name in ((one_piece, "product_g26x8_5-2pcs-prop_excerpt.html"), (separated, "product_g26x8_5-4pcs-prop_excerpt.html"), (polish_page, "product_polish-21x6_3-prop_excerpt.html")):
        rt.store.save(base + slug, fixture_bytes("store.tmotor.com", name), "text/html", status=200, fetched_at=day)
    cat = Catalogue.load_dir(rt.settings.catalogue_dir)
    ids = {(c.brand, c.mpn): c.id for c in cat.components.values()}
    g26, polish = ids[("T-Motor", "G26X8.5")], ids[("T-Motor", "21X6.3")]
    assert cat.get(g26).units_per_pack == 2 and cat.get(polish).units_per_pack == 2  # the pair each page's heading sells (CAT-072)
    wrong = Listing(component_id=g26, store="tmotor_store", url=base + separated, price_usd=235.9, units_per_listing=2, retrieved_at=date(2026, 11, 7), match_method="title_variant")
    ListingsWriter(rt.settings.listings_dir).write([wrong], date(2026, 11, 7))
    rep = jobs.listings_from_captures(store="tmotor_store", rt=rt)
    store = rep["stores"][0]
    assert (store["candidates"], store["attached"], store["unmatched"], store["withdrawn"]) == (3, 2, 1, 1) and rep["written"] == 2
    rows = {r["component_id"]: r for r in map(json.loads, (rt.settings.listings_dir / "listings_latest.jsonl").read_text().splitlines())}
    assert set(rows) == {g26, polish}
    assert (rows[g26]["url"], rows[g26]["price_usd"], rows[g26]["units_per_listing"], rows[g26]["match_method"]) == (base + one_piece, 282.9, 1, "own_page")
    assert (rows[polish]["url"], rows[polish]["price_usd"], rows[polish]["units_per_listing"], rows[polish]["match_method"]) == (base + polish_page, 124.9, 1, "own_page")
    unmatched = [json.loads(line) for line in (rt.settings.listings_dir / "listings_unmatched.jsonl").read_text().splitlines()]
    assert [u["url"] for u in unmatched] == [base + separated] and unmatched[0]["candidates"] == []  # the one-piece part is no candidate on another page


def test_refresh_fx_saves_the_days_table(tmp_path):
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW)
    assert jobs.refresh_fx(dry_run=True, rt=rt)["would_fetch"].endswith("eurofxref-daily.xml") and sess.calls == []
    rep = jobs.refresh_fx(rt=rt)
    assert rep["date"] == "2026-10-09" and rep["usd_per_eur"] == 1.1206 and Path(rep["path"]).exists() and rep["currencies"] == 30  # 29 quoted currencies plus EUR itself
    bad = make_runtime(tmp_path / "b", sess, NOW, fx_source="openexchangerates")
    assert "not supported" in jobs.refresh_fx(rt=bad)["error"]
    assert jobs.hot_component_ids(rt.settings) == set()  # no database configured: weekly cadence for everything


def test_status_report_and_render(tmp_path):
    sess = kde_session()
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("kde", rt=rt)
    jobs.refresh_specs("kde", rt=rt)
    jobs.refresh_fx(rt=rt)
    rep = status(rt.settings, NOW)
    kde = next(s for s in rep["sources"] if s["source"] == "kde")
    assert kde["frontier"]["fetched"] == 1 and kde["frontier"]["gone"] == 2 and kde["captures"]["www.kdedirect.com"]["fetches"] >= 2 and kde["status"] == "built"
    assert rep["fx"]["date"] == "2026-10-09" and rep["candidates"]["files"] == 1 and rep["window"]["hours"] == "22-06"
    assert {p["host"] for p in rep["paid_sources"]} >= {"ecalc.ch", "amazon.com"} and "racedayquads.com" in rep["refused_hosts"] and "getfpv.com" in rep["refused_hosts"]
    assert rep["paid_calls"] == [] and isinstance(rep["gated"], dict | list)
    text = render(rep)
    assert "paid sources" in text and "kde" in text and "ecalc.ch" in text and "refused until the owner acts" in text


def test_cli_commands_that_never_fetch(tmp_path, capsys, monkeypatch):
    assert cli.main(["sources"]) == 0 and "kde_store" in capsys.readouterr().out
    assert cli.main(["robots", "--host", "www.kdedirect.com", "--file", str(FIXTURES / "kdedirect.com" / "robots.txt"), "--url", "https://www.kdedirect.com/checkout", "--url", KDE_PRODUCT]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["verdicts"]["https://www.kdedirect.com/checkout"] == "disallowed" and out["verdicts"][KDE_PRODUCT] == "allowed"
    assert cli.main(["match", "--title", "KDE6213XF-108 Brushless Motor for Heavy-Lift", "--brand", "KDE Direct", "--sku", "KDE6213XF-108"]) == 0
    assert json.loads(capsys.readouterr().out)["method"] == "brand_mpn"
    assert cli.main(["match", "--title", "Nothing like a part"]) == 1
    capsys.readouterr()
    # refused by the register before any socket (the conftest blocks sockets: a fetch attempt would raise, not return 2)
    assert cli.main(["fetch", "--url", "https://nowhere.example/x", "--category", "motor", "--brand", "x", "--mpn", "y", "--publisher", "x", "--out", str(tmp_path / "o.json")]) == 2
    assert "refused" in capsys.readouterr().out and not (tmp_path / "o.json").exists()
    for var, val in (("RAW_DIR", tmp_path / "raw"), ("FRONTIER_DIR", tmp_path / "frontier"), ("LISTINGS_DIR", tmp_path / "listings"), ("FX_DIR", tmp_path / "fx"), ("CANDIDATES_DIR", tmp_path / "cand"), ("STATUS_DIR", tmp_path / "rep")):
        monkeypatch.setenv(var, str(val))
    assert cli.main(["status"]) == 0 and "acquisition status" in capsys.readouterr().out
    assert cli.main(["status", "--json"]) == 0 and json.loads(capsys.readouterr().out)["listings"]["latest"] == 0
    assert cli.main(["listings", "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["dry_run"] and any(s["store"] == "kde_store" for s in plan["stores"]) and not (tmp_path / "listings").exists()
    assert cli.main(["discover", "--source", "racedayquads", "--dry-run"]) == 0 and cli.main(["fx", "--dry-run"]) == 0
    assert cli.main(["specs", "--source", "kde", "--dry-run"]) == 0


def test_refresh_specs_uses_the_browser_route_for_javascript_pages(tmp_path):
    """An adapter with route=browser is fetched through the browser session behind the same register, robots and pacing (SCR-005):
    the rendered DOM is the capture, parsed like any page; a challenge page stops the host."""
    from rotorforge_engine.schema.provenance import AccessRoute
    from rotorforge_scrape.adapters import REGISTRY, register
    from rotorforge_scrape.adapters.base import SourceAdapter
    from rotorforge_scrape.browser import FakeBrowser

    challenge = "https://www.kdedirect.com/products/challenge"
    register(SourceAdapter(name="kde_browser_test", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", route=AccessRoute.BROWSER, brand="KDE Direct",
                           product_url_patterns=(r"kdedirect\.com/products/",), wait_for="table", status="built", seeds=()))
    try:
        rt = make_runtime(tmp_path, FakeSession(), NOW)
        rt.browser = FakeBrowser({KDE_PRODUCT: (fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"), "KDE6213XF-108 | KDE Direct", 200),
                                  challenge: ("<html><head><title>Just a moment...</title></head><body></body></html>", "Just a moment...", 200)})
        fr = Frontier(rt.settings.frontier_dir, "kde_browser_test")
        fr.add(KDE_PRODUCT, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": "KDE6213XF-108"})
        fr.save()
        rep = jobs.refresh_specs("kde_browser_test", rt=rt)
        assert rep["fetched"] == 1 and rep["candidates"] == 1 and rep["blocked"] == 0 and rt.browser.visited == [KDE_PRODUCT]
        assert rt.fetcher.log[-1]["action"] == "browser" and rt.fetcher.pacer.state("www.kdedirect.com").requests == 1
        sources, comps = read_candidates(rep["candidates_file"])
        assert comps[0]["mpn"] == "KDE6213XF-108" and comps[0]["kv"] == 108 and comps[0]["capture"]["path"].startswith(str(tmp_path / "raw" / "www.kdedirect.com"))
        fr = Frontier(rt.settings.frontier_dir, "kde_browser_test")
        fr.add(challenge, "product", meta={"category": "motor", "mpn": "X"})
        fr.save()
        rep = jobs.refresh_specs("kde_browser_test", rt=rt)
        assert rep["blocked"] == 1 and Frontier(rt.settings.frontier_dir, "kde_browser_test").records[challenge].status == "blocked"
        assert rt.fetcher.pacer.state("www.kdedirect.com").blocked
    finally:
        REGISTRY.pop("kde_browser_test", None)


def test_window_and_settings_are_reported(tmp_path):
    s = settings_for(tmp_path)
    assert s.in_window(datetime(2026, 10, 10, 23, 0)) and not s.in_window(datetime(2026, 10, 10, 12, 0))


def test_refresh_specs_continues_past_an_empty_shell_page(tmp_path):
    """A JavaScript-only page is marked for the browser route and kept as evidence; the host is not stopped and the next page is fetched."""
    sess = kde_session()
    sess.add(KDE_PRODUCT, 200, "<html><head><script>app()</script></head><body><div id=app></div></body></html>")
    rt = make_runtime(tmp_path, sess, NOW)
    jobs.discover("kde", rt=rt)
    rep = jobs.refresh_specs("kde", rt=rt)
    assert rep["blocked"] == 1 and "empty shell" in rep["errors"][0]
    fr = Frontier(rt.settings.frontier_dir, "kde")
    assert fr.records[KDE_PRODUCT].status == "blocked"
    assert any("kdecan" in u for u in sess.urls()), "the run must go on to the next page"
    assert not rt.fetcher.pacer.state("www.kdedirect.com").blocked


def test_a_spec_run_ends_with_its_report_when_no_browser_can_start(tmp_path, monkeypatch, capsys):
    """SCR-056: with no Chrome to drive (`make_browser` raises `NoBrowser`), `cli specs` prints its report naming why
    (`no_browser`), keeps every browser-route page due at once for the next run (`left_due`; none failed, none on the backoff),
    tries to start a session once, takes no pacing turn and exits 2. A session whose page raises the driver's WebDriverException
    fails that one record as a page without a response, the next record is read and the run ends with its report."""
    from selenium.common.exceptions import WebDriverException

    from rotorforge_engine.schema.provenance import AccessRoute
    from rotorforge_scrape.adapters import REGISTRY, register
    from rotorforge_scrape.adapters.base import SourceAdapter
    from rotorforge_scrape.browser import FakeBrowser, NoBrowser

    other = "https://www.kdedirect.com/products/kde-other"  # constructed: a second page of the source, due first (URL order)
    no_chrome = "no browser session could be started; undetected-chromedriver: Chrome is not installed; seleniumbase-uc: seleniumbase is not installed"
    register(SourceAdapter(name="kde_browser_test", hosts=("kdedirect.com",), publisher="KDE Direct", kind="manufacturer", route=AccessRoute.BROWSER, brand="KDE Direct",
                           product_url_patterns=(r"kdedirect\.com/products/",), wait_for="table", status="built", seeds=()))
    try:
        rt = make_runtime(tmp_path, FakeSession(), NOW)
        starts: list[object] = []

        def make_browser(settings, headed=False):
            starts.append(settings)
            raise NoBrowser(no_chrome)

        monkeypatch.setattr(jobs, "make_browser", make_browser)
        monkeypatch.setattr(jobs, "runtime", lambda settings=None, session=None, now=None: rt)
        fr = Frontier(rt.settings.frontier_dir, "kde_browser_test")
        fr.add(KDE_PRODUCT, "product", meta={"category": "motor", "mpn": "KDE6213XF-108", "title": "KDE6213XF-108"})
        fr.add(other, "product", meta={"category": "motor", "mpn": "KDE-OTHER", "title": "KDE-OTHER"})
        fr.save()
        assert cli.main(["specs", "--source", "kde_browser_test"]) == 2, "the report and exit 2, never a traceback"
        rep = json.loads(capsys.readouterr().out)
        assert rep["no_browser"] == f"NoBrowser: {no_chrome}" and rep["left_due"] == 2 and rep["failed"] == 0 and rep["fetched"] == 0
        assert len(starts) == 1 and rt.fetcher.pacer.state("www.kdedirect.com").requests == 0 and rt.fetcher.log == []
        recs = Frontier(rt.settings.frontier_dir, "kde_browser_test").records
        assert all(recs[u].is_due(NOW) and recs[u].failures == 0 and recs[u].status == "discovered" for u in (KDE_PRODUCT, other))

        class Crashing(FakeBrowser):
            def get(self, url, wait_for=None, scroll=True, timeout_s=45.0, gate=None):
                if url == other:
                    self.visited.append(url)
                    raise WebDriverException("unknown error: net::ERR_CONNECTION_RESET")
                return super().get(url, wait_for=wait_for, scroll=scroll, timeout_s=timeout_s, gate=gate)

        rt.browser = Crashing({KDE_PRODUCT: (fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"), "KDE6213XF-108 | KDE Direct", 200)})
        assert cli.main(["specs", "--source", "kde_browser_test"]) == 0
        rep = json.loads(capsys.readouterr().out)
        assert rep["failed"] == 1 and rep["fetched"] == 1 and rep["candidates"] == 1 and "no_browser" not in rep and rt.browser.visited == [other, KDE_PRODUCT]
        assert rep["errors"] == [f"NetworkError: {other}: WebDriverException: unknown error: net::ERR_CONNECTION_RESET (the browser brought no page back)"]
        assert rt.fetcher.pacer.state("www.kdedirect.com").network_failures == 0, "the page that came back ended the run of failures"
    finally:
        REGISTRY.pop("kde_browser_test", None)
