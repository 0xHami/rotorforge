"""Catalogue repairs on saved captures: CAT-052 (APC's PER3 files routed by the URL's suffix, the size from the header, no blade count
assumed), SCR-059 (T-Motor's data logger names no part), SCR-060 (HQProp names a page from its breadcrumb) and the frontier repair the
owner runs once the rules have changed (`jobs.rename`).

The inputs are verbatim excerpts of the captures the acquisition runs saved (tests_scrape/fixtures/README.md names each URL, read date
and the capture's sha256). A frontier and a capture store are built in a temporary directory; no test opens the network."""
from __future__ import annotations

from datetime import UTC, datetime

from rotorforge_engine.catalog.ingest.apc_dat import NO_BLADES
from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import capture_format, is_held
from rotorforge_engine.catalog.ingest.promote import gate
from rotorforge_engine.schema.provenance import Derivation, PublisherClass
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters import REGISTRY
from rotorforge_scrape.adapters.base import guess_category
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 20, 23, 0, tzinfo=UTC)
TEXT = "text/plain; charset=utf-8"
APC_INDEX = "https://www.apcprop.com/technical-information/performance-data/"
APC_105X45 = "https://www.apcprop.com/files/PER3_105x45.dat"  # apcprop.com/PER3_105x45_excerpt.txt
APC_10X4P = "https://www.apcprop.com/files/PER3_10x4P.dat"  # apcprop.com/PER3_10x4P_excerpt.txt: its header names 10x4P-LH


class NoNetwork:
    """A session that fails the test on any use: a reparse and the frontier repair read files only."""

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        raise AssertionError(f"nothing here may request anything; it asked for {url}")


def _capture(url: str, path: str, content_type: str = TEXT) -> RawCapture:
    return RawCapture(url=url, fetched_at=NOW.date(), content_type=content_type, sha256="0" * 64, path=path)


# ----------------------------------------------------------------------------------------------------------------- CAT-052 APC
def test_a_per3_file_saved_as_text_goes_to_the_dat_parser_by_its_urls_suffix(tmp_path):
    """The capture store saves the 10.5x4.5 file served as text/plain under .txt; the URL's '.dat' routes it to the PER3 reader, which
    reads 10.5 x 4.5 in from the header (the name prints 105x45) and the static coefficients, and files no blade count."""
    saved = tmp_path / "6ba5d5e51c64c33f.txt"
    saved.write_bytes(fixture_bytes("apcprop.com", "PER3_105x45_excerpt.txt"))
    cap = _capture(APC_105X45, str(saved))
    assert capture_format(cap) == "dat" and capture_format(_capture("https://www.apcprop.com/files/x.dat", str(saved), "text/html")) == "html"
    rec = REGISTRY["apc"].parse_specs(cap, saved.read_bytes(), "propeller", "105X45")
    assert is_held(rec) is None and rec.derivation is Derivation.PARSED_DAT
    assert (rec.fields["diameter_in"], rec.fields["pitch_in"]) == (10.5, 4.5) and "blades" not in rec.fields
    assert rec.fields["ct0"] > 0 and rec.fields["cp0"] > 0
    assert rec.field_note["diameter_in"] == "diameter_in 10.5, pitch_in 4.5 as printed in the PER3 header '10.5x4.5' (105x45.dat)"
    assert NO_BLADES in rec.notes
    # no blade or pack count is assumed: the schema's two blades and one per pack carry no source, so promote holds the record (CAT-027);
    # a performance file states no mass either, so the record promotes only merged with the maker's propeller (ENG-146)
    comp, reasons, _warnings = gate(rec.to_component_dict(), {rec.source.id: PublisherClass.MANUFACTURER})
    assert comp is not None and reasons == ["missing required field 'mass_g_each' or 'mass_g'", "unsourced field 'blades'"]


def test_a_per3_header_that_names_another_file_holds_the_record(tmp_path):
    saved = tmp_path / "75ad0a51dfd40947.txt"
    saved.write_bytes(fixture_bytes("apcprop.com", "PER3_10x4P_excerpt.txt"))
    rec = REGISTRY["apc"].parse_specs(_capture(APC_10X4P, str(saved)), saved.read_bytes(), "propeller", "10X4P")
    held = is_held(rec)
    assert held is not None and "'10x4P-LH' (10x4P-LH.dat)" in held and "PER3_10x4P.dat" in held and rec.fields == {}


def test_the_apc_spec_run_and_its_reparse_read_the_header_size(tmp_path):
    """Through the jobs: the spec run fetches both files as text/plain (saved as .txt) and writes the 10.5x4.5 record with its header
    size; the 10x4P file is held with the reason. A reparse of the saved captures gives the same, with no request."""
    sess = FakeSession()
    sess.add(APC_105X45, 200, fixture_bytes("apcprop.com", "PER3_105x45_excerpt.txt"), TEXT)
    sess.add(APC_10X4P, 200, fixture_bytes("apcprop.com", "PER3_10x4P_excerpt.txt"), TEXT)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.apcprop.com": fixture_text("apcprop.com", "robots.txt")})
    fr = Frontier(rt.settings.frontier_dir, "apc")
    for url, mpn in ((APC_105X45, "105X45"), (APC_10X4P, "10X4P")):
        fr.add(url, "dat", parent_url=APC_INDEX, meta={"category": "propeller", "mpn": mpn})
    fr.save()
    for rep in (jobs.refresh_specs("apc", rt=rt), jobs.reparse("apc", rt=make_runtime(tmp_path, NoNetwork(), NOW))):
        assert rep["candidates"] == 1 and [h["url"] for h in rep["held"]] == [APC_10X4P] and rep["errors"] == []
        _sources, comps = read_candidates(rep["candidates_file"])
        assert comps[0]["capture"]["path"].endswith(".txt") and (comps[0]["diameter_in"], comps[0]["pitch_in"]) == (10.5, 4.5)
        assert "blades" not in comps[0] and comps[0]["provenance"]["diameter_in"]["derivation"] == "parsed_dat"


# ----------------------------------------------------------------------------------------------------------------- SCR-059 T-Motor
VLINK = "https://store.tmotor.com/product/v-link.html"  # store.tmotor.com/product_v-link_excerpt.html
VLINK_TITLE = "V LINK 2.0 Data Box | ESC Data Acquisition & Storage Device"
VLINK_MANUALS = ("https://store.tmotor.com/images/file/202506/061749195099764859.pdf",  # TM_UAVCAN_V2.3 CAN Communication Protocol.pdf
                 "https://store.tmotor.com/images/file/202608/TM_User Manual V.1.0.2.pdf")
HTML = "text/html; charset=utf-8"


def blank_pdf() -> bytes:
    """A one-page PDF with nothing on its page, built here because the manuals were never fetched: only their naming is under test."""
    objects = (b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>")
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(pdf)


def test_the_v_link_data_box_names_no_part():
    """SCR-059: 'data box' and 'data acquisition' name no part, so the title's 'ESC' never makes the data logger an ESC: the rule, the
    page's own naming and the parser give no category and hold it, whatever category an entry filed it under."""
    tm = REGISTRY["tmotor"]
    html = fixture_text("store.tmotor.com", "product_v-link_excerpt.html")
    assert guess_category(VLINK_TITLE) == "esc"  # the shared keyword rule alone reads the title's 'ESC'
    assert tm.category_of(VLINK, None, VLINK_TITLE) is None and tm.category_of(None, "Data Acquisition", None) is None
    assert REGISTRY["tmotor_uav"].category_of(None, None, VLINK_TITLE) is None
    named = tm.name_from_page(html, VLINK)
    assert named["category"] is None and named["title"] == VLINK_TITLE
    for filed in ("esc", "motor"):  # the saved frontier files the page under 'motor' (the host's word) and its manuals under 'esc'
        rec = tm.parse_specs(_capture(VLINK, "/saved/v-link.html", HTML), html.encode(), filed, "ADZ01010008")
        assert is_held(rec) == (f"the product name '{VLINK_TITLE}' names no aircraft part ('data box'), whatever the category it was filed "
                                f"under ({filed}); capture saved, a human names the part")


def test_the_v_link_page_and_its_manuals_are_held_never_an_esc(tmp_path):
    """The saved frontier as the 2026-11-07 run left it: the page filed as a motor (the host's word) with no MPN, its two manuals as
    ESCs under the page's title and the MPN V80A. A reparse of the page and of the manuals' captures writes no candidate: each is held."""
    rt = make_runtime(tmp_path, NoNetwork(), NOW)
    fr = Frontier(rt.settings.frontier_dir, "tmotor")
    fr.add(VLINK, "product", parent_url="https://store.tmotor.com/categorys/uav-esc", meta={"category": "motor", "mpn": None})
    for url in VLINK_MANUALS:
        fr.add(url, "pdf", parent_url=VLINK, meta={"category": "esc", "mpn": "V80A", "title": VLINK_TITLE})
    fr.save()
    rt.store.save(VLINK, fixture_bytes("store.tmotor.com", "product_v-link_excerpt.html"), HTML, 200)
    for url in VLINK_MANUALS:
        rt.store.save(url, blank_pdf(), "application/pdf", 200)
    rep = jobs.reparse("tmotor", rt=rt)
    assert rep["reparsed"] == 3 and rep["candidates"] == 0 and sorted(h["url"] for h in rep["held"]) == sorted([VLINK, *VLINK_MANUALS])
    assert all("names no aircraft part ('data box')" in h["why"] for h in rep["held"])


# ----------------------------------------------------------------------------------------------------------------- SCR-060 HQProp
FLOWERPIG = "https://hqprop.com/flowerpig-r295-2cw2ccw-poly-carbonate-p0508.html"  # hqprop.com/product_flowerpig-r29-5_excerpt.html
FLOWERPIG_NAME = "FlowerPig R29.5 (2CW+2CCW)-Poly Carbonate"


def test_an_hqprop_page_is_filed_as_a_propeller_from_its_breadcrumb():
    """SCR-060: the FlowerPig R29.5 page's URL names no part (the host's 'prop' names nothing, SCR-052) and neither do its titles; its
    breadcrumb's category link 'MultiRotor Prop' names a propeller, and its model number 'FPR29.5-PC' the part, since no size code is in
    its title or slug. Its description lines state the size, blades and weight, and the record passes the promote gate."""
    hq = REGISTRY["hqprop"]
    html = fixture_text("hqprop.com", "product_flowerpig-r29-5_excerpt.html")
    from rotorforge_scrape.adapters.manufacturers.hqprop import breadcrumb, model_number

    assert breadcrumb(html) == ["MultiRotor Prop", '5.1"'] and model_number(html) == "FPR29.5-PC"
    assert hq.category_of(FLOWERPIG) is None and hq.category_of(FLOWERPIG, None, FLOWERPIG_NAME) is None
    named = hq.name_from_page(html, FLOWERPIG)
    assert (named["category"], named["mpn"], named["named_by"]) == ("propeller", "FPR29.5-PC", {"category": "breadcrumb", "mpn": "model number"})
    assert hq.category_of(None, "MultiRotor Prop / Swag", "HQProp T-shirt Dark Grey") is None  # a sub-category that names no part holds
    rec = hq.parse_specs(_capture(FLOWERPIG, "/saved/flowerpig.html", HTML), html.encode(), "propeller", "FPR29.5-PC")
    assert is_held(rec) is None and rec.name == FLOWERPIG_NAME
    assert {k: rec.fields[k] for k in ("diameter_in", "pitch_in", "blades", "mass_g_each", "units_per_pack")} == {
        "diameter_in": 5.1, "pitch_in": 2.95, "blades": 3, "mass_g_each": 4.7, "units_per_pack": 4}
    comp, reasons, _warnings = gate(rec.to_component_dict(), {rec.source.id: PublisherClass.MANUFACTURER})
    assert comp is not None and reasons == []


def test_the_hqprop_reparse_names_the_flowerpig_page_from_its_breadcrumb(tmp_path):
    """Through the reparse, with the entry as the frontier repair leaves it (the host's 'propeller' dropped, no MPN): the page names
    itself and the candidate's note says from which page fields."""
    rt = make_runtime(tmp_path, NoNetwork(), NOW)
    fr = Frontier(rt.settings.frontier_dir, "hqprop")
    fr.add(FLOWERPIG, "product", meta={"category": None, "mpn": None})
    fr.save()
    rt.store.save(FLOWERPIG, fixture_bytes("hqprop.com", "product_flowerpig-r29-5_excerpt.html"), HTML, 200)
    rep = jobs.reparse("hqprop", rt=rt)
    assert rep["candidates"] == 1 and rep["named_from_page"] == 1 and rep["held"] == [] and rep["errors"] == []
    _sources, comps = read_candidates(rep["candidates_file"])
    assert (comps[0]["category"], comps[0]["mpn"], comps[0]["diameter_in"], comps[0]["blades"]) == ("propeller", "FPR29.5-PC", 5.1, 3)
    assert comps[0]["notes"].startswith("Named from the page: category propeller from the breadcrumb, MPN FPR29.5-PC from the model number")


# ----------------------------------------------------------------------------------------------------------------- the frontier repair
TM = "https://store.tmotor.com/"
U5 = TM + "product/u-power-u5.html"
T9545B = TM + "product/t9545-b-polymer-straight.html"
NS14 = TM + "product/ns14x4_8-prop-uav-carbon-fiber.html"
V120A = TM + "product/v120a-24s-uav-esc.html"
V120A_SHEET = TM + "images/file/202510/V120A 24S-en.pdf"
ETHIX_P2 = "https://hqprop.com/ethix-p2-pickle-prop-2cw2ccw-poly-carbonate-p0459.html"
KDE_ADAPTER = "https://www.kdedirect.com/products/kde-dpa-ml"
KDE_TOOL = "https://www.kdedirect.com/products/kde-twhb25"
KDE_CF125 = "https://www.kdedirect.com/products/kde-cf125-dp"
KDE_UNTYPED = "https://www.kdedirect.com/products/kde-untyped-test"  # a test-only entry with no product type: the rule falls back to tags
FETCHED = datetime(2026, 11, 7, 18, 22, 47, tzinfo=UTC)


def _saved_tmotor_frontier(rt) -> Frontier:
    """Rows as catalog_data/frontier/tmotor.jsonl holds them after the 2026-11-07 run (the URLs, kinds and meta of the saved rows):
    U5, T9545-B and the V LINK page carry 'motor', which only the host gave; the V LINK manuals 'esc' under the page's title; NS14x4.8
    and the V120A ESC page and its sheet are named by their slugs; one row a page's markup named and one an index reader holds."""
    fr = Frontier(rt.settings.frontier_dir, "tmotor")
    for url, meta in ((U5, {"category": "motor", "mpn": None}), (T9545B, {"category": "motor", "mpn": None}), (VLINK, {"category": "motor", "mpn": None}),
                      (NS14, {"category": "propeller", "mpn": "NS14X4.8"}), (V120A, {"category": "esc", "mpn": "V120A 24S"}),
                      (TM + "product/markup-named.html", {"category": "motor", "mpn": "X1", "named_from": "Named from the page: category motor from the page title"}),
                      (TM + "product/held.html", {"category": "motor", "mpn": None, "held": "several products"})):
        fr.add(url, "product", meta=meta)
        fr.mark_fetched(url, "0" * 64, etag='"v1"', last_modified="Sat, 07 Nov 2026 18:22:47 GMT", now=FETCHED)
    for url in VLINK_MANUALS:
        fr.add(url, "pdf", parent_url=VLINK, meta={"category": "esc", "mpn": "V80A", "title": VLINK_TITLE})
    fr.add(V120A_SHEET, "pdf", parent_url=V120A, meta={"category": "esc", "mpn": "V120A 24S", "title": None})
    fr.save()
    return fr


def test_the_frontier_repair_drops_the_category_only_the_host_gave(tmp_path):
    """SCR-059: the entries whose 'motor' the host gave (no `named_from`, and the rule gives none from the URL now) drop their category,
    and so do the files the V LINK page passed its name to; each is due at once and fetched whole. Entries the rule still names, a page
    a markup named and an entry an index reader holds stay. A dry run saves nothing, and a second run changes nothing."""
    rt = make_runtime(tmp_path, NoNetwork(), NOW)
    _saved_tmotor_frontier(rt)
    before = Frontier(rt.settings.frontier_dir, "tmotor").path.read_text()
    dry = jobs.rename("tmotor", rt=rt, dry_run=True)
    assert dry["renamed"] == 5 and Frontier(rt.settings.frontier_dir, "tmotor").path.read_text() == before
    rep = jobs.rename("tmotor", rt=rt)
    assert {c["url"]: (c["from"], c["to"]) for c in rep["changes"]} == {U5: ("motor", None), T9545B: ("motor", None), VLINK: ("motor", None),
                                                                        VLINK_MANUALS[0]: ("esc", None), VLINK_MANUALS[1]: ("esc", None)}
    fr = Frontier(rt.settings.frontier_dir, "tmotor")
    assert all("category" not in fr.records[u].meta and fr.records[u].etag is None and fr.records[u].next_due is None for u in (U5, T9545B, VLINK))
    assert fr.records[VLINK_MANUALS[0]].meta == {"mpn": "V80A", "title": VLINK_TITLE}
    assert fr.records[NS14].meta["category"] == "propeller" and fr.records[NS14].etag == '"v1"' and fr.records[V120A_SHEET].meta["category"] == "esc"
    assert fr.records[TM + "product/markup-named.html"].meta["category"] == "motor" and fr.records[TM + "product/held.html"].meta["category"] == "motor"
    assert jobs.rename("tmotor", rt=rt)["renamed"] == 0


def test_the_frontier_repair_renames_hqprop_and_kde_by_their_rules(tmp_path):
    """SCR-060's 'propeller' from hqprop.com goes; the Ethix P2 slug still names a propeller. KDE's products.json entries take the rule's
    answer from their product type and title (an adapter is no propeller, 'Propeller Adapters'; a Wiha hex blade is a tool), and an entry
    whose answer would turn on a product tag the frontier does not keep is left with the reason."""
    rt = make_runtime(tmp_path, NoNetwork(), NOW)
    fr = Frontier(rt.settings.frontier_dir, "hqprop")
    fr.add(FLOWERPIG, "product", meta={"category": "propeller", "mpn": None})
    fr.add(ETHIX_P2, "product", meta={"category": "propeller", "mpn": "ETHIX-P2"})
    fr.save()
    rep = jobs.rename("hqprop", rt=rt)
    assert [(c["url"], c["from"], c["to"]) for c in rep["changes"]] == [(FLOWERPIG, "propeller", None)]
    kde = Frontier(rt.settings.frontier_dir, "kde")
    shopify = {"vendor": "KDE Direct", "sku": None}
    kde.add(KDE_ADAPTER, "product", meta={**shopify, "handle": "kde-dpa-ml", "product_type": "Propeller Adapters", "category": "propeller", "mpn": "KDE-DPA-ML",
                                          "title": "KDE-DPA-ML (legacy version) Propeller Blade Adapter (ML), Dual-Edition for Multi-Rotor"})
    kde.add(KDE_TOOL, "product", meta={**shopify, "handle": "kde-twhb25", "product_type": "Torque Wrench", "category": "propeller", "mpn": "KDE-TWHB25",
                                       "title": "KDE-TWHB25 Wiha Hex 2.5mm Blade"})
    kde.add(KDE_CF125, "product", meta={**shopify, "handle": "kde-cf125-dp", "product_type": "Propellers", "category": "propeller", "mpn": "KDE-CF125-DP",
                                        "title": "KDE-CF125-DP Propeller Blades, 12.5\" x 4.3, Dual-Edition Series (CW/CCW Pair)"})
    kde.add(KDE_UNTYPED, "product", meta={**shopify, "handle": "kde-untyped-test", "product_type": "", "category": "motor", "mpn": "KDE-UNTYPED", "title": "Test-only"})
    kde.save()
    rep = jobs.rename("kde", rt=rt)
    assert {c["url"]: c["to"] for c in rep["changes"]} == {KDE_ADAPTER: None, KDE_TOOL: None}
    assert rep["left"] == [{"url": KDE_UNTYPED, "why": "the rule reads the product's tags, which the frontier does not keep; a discovery renames it"}]
    assert Frontier(rt.settings.frontier_dir, "kde").records[KDE_CF125].meta["category"] == "propeller"


def test_the_frontier_repair_from_the_cli(tmp_path, monkeypatch, capsys):
    """`cli rename --source <s>` prints the report and exits 0; `--dry-run` saves nothing; an adapter whose index reader names its
    entries on each discovery is not renamed here (exit 3). Then `cli reparse` reads the renamed entries: the V LINK page is held."""
    import json as jsonlib

    from rotorforge_scrape import cli

    rt = make_runtime(tmp_path, NoNetwork(), NOW)
    _saved_tmotor_frontier(rt)
    rt.store.save(VLINK, fixture_bytes("store.tmotor.com", "product_v-link_excerpt.html"), HTML, 200)
    for var, attr in (("RAW_DIR", "raw_dir"), ("FRONTIER_DIR", "frontier_dir"), ("CANDIDATES_DIR", "candidates_dir"), ("STATUS_DIR", "status_dir")):
        monkeypatch.setenv(var, str(getattr(rt.settings, attr)))
    assert cli.main(["rename", "--source", "tmotor", "--dry-run"]) == 0
    assert jsonlib.loads(capsys.readouterr().out)["renamed"] == 5 and "category" in Frontier(rt.settings.frontier_dir, "tmotor").records[U5].meta
    assert cli.main(["rename", "--source", "tmotor"]) == 0
    assert jsonlib.loads(capsys.readouterr().out)["renamed"] == 5 and "category" not in Frontier(rt.settings.frontier_dir, "tmotor").records[U5].meta
    assert cli.main(["rename", "--source", "tmotor_uav"]) == 3 and jsonlib.loads(capsys.readouterr().out)["skipped"]
    assert cli.main(["reparse", "--source", "tmotor"]) == 0
    rep = jsonlib.loads(capsys.readouterr().out)
    assert rep["candidates"] == 0 and [h["url"] for h in rep["held"]] == [VLINK]
    assert rep["held"][0]["why"] == "category unknown to the frontier entry and to the page; capture saved, a human names the part"
