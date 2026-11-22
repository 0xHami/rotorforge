"""CAT-039: UIUC propeller sizes come from the volume page, never from the file name alone, and the whole database enters the
candidates from the one saved zip capture without crawling a file.

Twelve UIUC file names misstate the size: five print millimetres (kpf_96x70 is "96 mm X 70 mm" on volume 2) and seven drop the
decimal point (ancf_125x6 is "12.5 x 6" on volume 3, apce_14x85 "14 x 8.5" on volume 4); read as inches, they would file 57 to
140 inch and 125 inch propellers. Every input here is saved and verbatim, from the UIUC-propDB.zip captured on 2026-11-07: the
volume page excerpts of volumes 2 to 4 and ten data files under fixtures/m-selig.ae.illinois.edu/UIUC-propDB/ (README there),
and the PHY-010 subset under tests/fixtures/ingest/uiuc/ (the volume 1 excerpt and thirteen data files). The small zip is built
here from those files in the archive's layout. Nothing here opens the network (the conftest blocks sockets)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import zipfile
from datetime import date
from pathlib import Path

import pytest

from rotorforge_engine.catalog.access import check_access, load_register
from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates, write_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.uiuc_dat import (
    ARCHIVE_URL,
    archive_candidates,
    citation,
    data_file_name,
    page_files,
    page_size,
    promotion_readiness,
    prop_from_filename,
    size_line,
)
from rotorforge_engine.schema.components import parse_component
from rotorforge_engine.schema.provenance import PublisherClass
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters.databases import UIUC
from rotorforge_scrape.adapters.databases.uiuc import VOLUME_PAGES
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, make_runtime

REPO = Path(__file__).resolve().parents[1]
HOST = "m-selig.ae.illinois.edu"
SIZES = Path(__file__).parent / "fixtures" / HOST / "UIUC-propDB"  # this item's volume 2 to 4 excerpts and ten data files
SUBSET = REPO / "tests" / "fixtures" / "ingest" / "uiuc"  # the PHY-010 subset: the volume 1 excerpt and data files of volumes 1 to 4
RETRIEVED = date(2026, 11, 7)  # the day the zip was captured
IN = 25.4  # millimetres in the international inch: the volume pages' millimetre lines, converted
INTRO_4 = ("This webpage includes wind tunnel measurements for 17 APC Thin Electric 2-bladed, fixed propellers with diameters of 12 to 21 in with "
           "various pitch values.")
CFNQ_HELD = "size unsettled: the volume page's 'Tractor (1.85 in)' states the diameter (1.85 in) and no pitch; a propeller record needs both"

# the twelve static files whose name misstates the size: volume, the page's size line above the link, the size it states (inches)
TWELVE = {
    "kpf_96x70_static_0382rd.txt": (2, "96 mm X 70 mm", 96 / IN, 70 / IN),
    "ef_130x70_static_0350rd.txt": (2, "130 mm X 70 mm", 130 / IN, 70 / IN),
    "pl_100x80_static_0581rd.txt": (2, "100 mm X 80 mm", 100 / IN, 80 / IN),
    "pl_57x20_static_0531rd.txt": (2, "57 mm X 20mm", 57 / IN, 20 / IN),
    "vp_140x45_static_0590rd.txt": (2, "140 mm X 45 mm", 140 / IN, 45 / IN),
    "ancf_125x6_static_0924od.txt": (3, "12.5 x 6", 12.5, 6.0),
    "ancf_125x75_static_0914od.txt": (3, "12.5 x 7.5", 12.5, 7.5),
    "ancf_125x9_static_0905od.txt": (3, "12.5 x 9", 12.5, 9.0),
    "ancf_12x65_static_0806od.txt": (3, "12 x 6.5", 12.0, 6.5),
    "ancf_13x65_static_0570od.txt": (3, "13 x 6.5", 13.0, 6.5),
    "apce_13x65_static_0537od.txt": (4, "13 x 6.5", 13.0, 6.5),
    "apce_14x85_static_1014od.txt": (4, "14 x 8.5", 14.0, 8.5),
}
# the static files the four saved pages link, in page order (volume 1 also holds magf_10x6, printed 'Static' without a link)
LINKED = ["apccf_7.8x6_static_2825cm.txt", "apcsf_8x3.8_static_2777rd.txt", "apcsp_7x6_static_2930cm.txt",
          "cfnq_45t1_static_1320rd.txt", "da4022_5x3.75_3b_static_0690md.txt", "da4022_5x3.75_4b_static_0684rd.txt", "ef_130x70_static_0350rd.txt",
          "gwsdd_5x4.3_static_0493rd.txt", "gwsdd_5x4.3_spec2_static_0420rd.txt", "kpf_96x70_static_0382rd.txt", "mi_3.2x2.2_static_0519rd.txt",
          "pl_57x20_static_0531rd.txt", "pl_100x80_static_0581rd.txt", "vp_140x45_static_0590rd.txt",
          "ancf_9x4_static_0889od.txt", "ancf_12x65_static_0806od.txt", "ancf_125x6_static_0924od.txt", "ancf_125x75_static_0914od.txt",
          "ancf_125x9_static_0905od.txt", "ancf_13x65_static_0570od.txt",
          "apce_13x65_static_0537od.txt", "apce_14x85_static_1014od.txt"]


def page_path(volume: int) -> Path:
    return (SUBSET if volume == 1 else SIZES) / f"volume-{volume}" / f"propDB-volume-{volume}.html"


def data_files(volume: int) -> list[Path]:
    trees = (SUBSET,) if volume == 1 else (SUBSET, SIZES)
    return sorted(p for t in trees for p in (t / f"volume-{volume}" / "data").glob("*.txt"))


def file_url(volume: int, name: str) -> str:
    return f"https://{HOST}/props/volume-{volume}/data/{name}"


def build_zip(path: Path) -> str:
    """The saved pages and data files in the archive's layout (UIUC-propDB/volume-N/propDB-volume-N.html, .../data/<file>); its sha256."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for v in (1, 2, 3, 4):
            z.write(page_path(v), f"UIUC-propDB/volume-{v}/propDB-volume-{v}.html")
            for f in data_files(v):
                z.write(f, f"UIUC-propDB/volume-{v}/data/{f.name}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_twelve_names_that_misstate_the_size_take_the_volume_page_size():
    """On the saved pages, the twelve files are exactly the static links whose name and size line disagree. Read as inches, each
    name would file a size off by inches (96 x 70, 12 x 65, 125 x 6); each takes the size the page states above its link, and
    size_from says why: the page's millimetres, converted, or its inches where the name drops the decimal point."""
    disagree = set()
    for v in (1, 2, 3, 4):
        for href, e in page_files(page_path(v).read_text()).items():
            name, line = data_file_name(href), size_line(e["size"])
            if name is not None and name["kind"] == "static" and name["size"]:
                old = prop_from_filename(href)
                if old is None or (old["diameter_in"], old["pitch_in"]) != (line["diameter_in"], line["pitch_in"]):
                    disagree.add(name["prop"] + "_static_" + name["run"] + ".txt")
    assert disagree == set(TWELVE)
    for fname, (v, line, d, p) in TWELVE.items():
        entry = page_files(page_path(v).read_text())[f"data/{fname}"]
        assert entry["size"] == line, fname
        name = data_file_name(fname)
        assert name is not None
        size = page_size(name, entry)
        assert size["diameter_in"] == pytest.approx(d) and size["pitch_in"] == pytest.approx(p), fname
        assert ("in millimetres, converted at 25.4 mm per inch" in size["size_from"]) == (v == 2), fname
        assert (f"the file name prints {name['size']} without the decimal point" in size["size_from"]) == (v != 2), fname
        old = prop_from_filename(fname)  # the name alone, read as inches: what a crawl filed before
        assert old is not None and (abs(old["diameter_in"] - d) > 1 or abs(old["pitch_in"] - p) > 1), fname


def test_names_of_every_layout_give_the_propeller_key_and_never_a_size_alone():
    """A static, sweep or geometry name gives UIUC's key for the propeller (the MPN): the run, the kind and a 'specN' infix left out,
    a blade infix kept, so the three- and four-bladed DA4022 5x3.75 are two propellers and a second specimen is the same one. The
    size stays the printed text; a name without one prints none."""
    st, sw, ge = data_file_name("da4022_5x3.75_3b_static_0690md.txt"), data_file_name("da4022_5x3.75_3b_0692md_4028.txt"), data_file_name("gwsdd_5x4.3_spec2_geom.txt")
    assert st is not None and (st["kind"], st["key"], st["size"], st["blades"], st["run"], st["rpm"]) == ("static", "da4022_5x3.75_3b", "5x3.75", 3, "0690md", None)
    assert sw is not None and (sw["kind"], sw["key"], sw["run"], sw["rpm"]) == ("sweep", "da4022_5x3.75_3b", "0692md", 4028)
    assert ge is not None and (ge["kind"], ge["key"], ge["specimen"]) == ("geometry", "gwsdd_5x4.3", 2)
    four = data_file_name("da4022_5x3.75_4b_static_0684rd.txt")
    assert four is not None and four["key"] != st["key"]
    cf = data_file_name("UIUC-propDB/volume-2/data/cfnq_45t1_static_1320rd.txt")
    assert cf is not None and (cf["kind"], cf["key"], cf["size"], cf["unread"]) == ("static", "cfnq_45t1", None, ["45t1"])
    nr = data_file_name("nr640_5_15deg_0651rb_4031.txt")
    assert nr is not None and (nr["kind"], nr["key"], nr["size"], nr["run"], nr["rpm"]) == ("sweep", "nr640_5_15deg", None, "0651rb", 4031)
    odd = data_file_name("ance_8.5x6_oddsuffix.txt")
    assert odd is not None and (odd["kind"], odd["key"], odd["run"]) == ("unknown", "ance_8.5x6", "oddsuffix")
    for other in ("propDB-volume-2.html", "PER3_10x45MR.dat", "nothing.txt"):
        assert data_file_name(other) is None, other
    assert UIUC.mpn_of(file_url(2, "da4022_5x3.75_4b_static_0684rd.txt")) == "DA4022_5X3.75_4B" and UIUC.mpn_of("gwsdd_5x4.3_spec2_0422rd_4049.txt") == "GWSDD_5X4.3"


def test_a_size_the_page_does_not_settle_is_held_and_never_guessed():
    """Held, with the reason: a line that disagrees with the name, a diameter without a pitch (the saved Crazyflie line), a diameter
    alone over a name's D x P, no size line above the link whatever the name prints (read as inches, the twelve names would file
    57 to 140 inch and 125 inch propellers), nothing stated anywhere. A record the uiuc adapter parses without the page's lines is
    held too."""
    n125, n88 = data_file_name("ancf_125x6_static_0924od.txt"), data_file_name("apcsf_8x3.8_static_2777rd.txt")
    assert n125 is not None and n88 is not None
    assert page_size(n125, {"size": "12 x 6"}) == {"held": "size unsettled: the file name's 125x6 and the volume page's '12 x 6' disagree"}
    assert page_size(n125, {"size": "Tractor (12.5 in)"}) == {"held": "size unsettled: the volume page states no D x P above the link to confirm the file name's 125x6 "
                                                              "(size line 'Tractor (12.5 in)')"}
    cfnq = data_file_name("cfnq_45t1_static_1320rd.txt")
    assert cfnq is not None
    assert page_size(cfnq, page_files(page_path(2).read_text())["data/cfnq_45t1_static_1320rd.txt"]) == {"held": CFNQ_HELD}
    assert page_size(cfnq, {"size": None}) == {"held": "size unsettled: neither the file name nor the volume page above the link states a diameter"}
    assert page_size(n88, {"size": None}) == {"held": "size unsettled: the volume page states no D x P above the link to confirm the file name's 8x3.8"}
    for fname in TWELVE:  # each name that misstates the size, under no size line: held, never the name read as inches
        name = data_file_name(fname)
        assert name is not None
        assert page_size(name, {"size": None}) == {"held": f"size unsettled: the volume page states no D x P above the link to confirm the file name's {name['size']}"}, fname
    cap = RawCapture(url=file_url(3, "ancf_125x6_static_0924od.txt"), fetched_at=RETRIEVED, content_type="text/plain", sha256="0" * 64, path="/tmp/x.txt")
    body = (SUBSET / "volume-3" / "data" / "ancf_125x6_static_0924od.txt").read_bytes()
    alone = UIUC.parse_specs(cap, body, "propeller", "ANCF_125X6", "Aeronaut Carbon Electric 125x6")  # a frontier entry without the page's lines
    assert alone.fields == {} and is_held(alone) == ("size unsettled: the volume page's line for this file is not known (the record was not discovered from its volume page); "
                                                     "the file name alone never gives the size")


def serve(sess: FakeSession) -> None:
    for v in (1, 2, 3, 4):
        sess.add(VOLUME_PAGES[v - 1], 200, page_path(v).read_bytes())
        for f in data_files(v):
            sess.add(file_url(v, f.name), 200, f.read_bytes(), "text/plain")


def test_discovery_carries_each_file_s_page_line_and_the_adapter_files_the_page_size(tmp_path):
    """Discovery on the four saved pages files 22 static and 127 sweep links, each with the page's own lines; refresh reads the 22
    saved static files (the sweeps answer 404) into 21 candidates with the page's size, its size_from note naming the page, and
    the blade count where the name, a page line or the volume introduction states it. The Crazyflie line states a diameter and no
    pitch: held with the reason. No candidate is larger than the 14 inch APC; a reparse of the saved captures gives the same."""
    sess = FakeSession()
    serve(sess)
    rt = make_runtime(tmp_path, sess)
    rep = jobs.discover("uiuc", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 149
    fr = Frontier(rt.settings.frontier_dir, "uiuc")
    for fname, (v, line, _, _) in TWELVE.items():
        meta = fr.records[file_url(v, fname)].meta
        name = data_file_name(fname)
        assert name is not None and meta["size_line"] == line and meta["volume_page"] == VOLUME_PAGES[v - 1] and meta["mpn"] == name["key"].upper(), fname
        assert meta["volume_blades"] == ([2, INTRO_4] if v == 4 else None), fname
    titles = {n: fr.records[file_url(v, n)].meta["title"] for n, (v, *_rest) in TWELVE.items()}
    assert titles["ancf_125x6_static_0924od.txt"] == "Aeronaut Carbon Electric 12.5x6" and titles["kpf_96x70_static_0382rd.txt"] == "KP Folding 96x70 mm"
    assert titles["apce_14x85_static_1014od.txt"] == "APC Thin Electric 14x8.5" and titles["pl_57x20_static_0531rd.txt"] == "Plantraco 57x20 mm"
    assert fr.records[file_url(2, "gwsdd_5x4.3_spec2_static_0420rd.txt")].meta["title"] == "GWS Direct Drive 5x4.3"  # the specimen is the same propeller
    rep = jobs.refresh_specs("uiuc", rt=rt)
    assert rep["fetched"] == 22 and rep["gone"] == 127 and rep["errors"] == [] and rep["candidates"] == 21
    assert rep["held"] == [{"url": file_url(2, "cfnq_45t1_static_1320rd.txt"), "why": CFNQ_HELD}]
    sources, comps = read_candidates(rep["candidates_file"])
    src = {s.id: s for s in sources}
    by = {c["datasheet_url"].rsplit("/", 1)[1]: c for c in comps}
    assert sorted(by) == sorted(n for n in LINKED if not n.startswith("cfnq"))
    for fname, (v, line, d, p) in TWELVE.items():
        c = by[fname]
        assert c["diameter_in"] == pytest.approx(d) and c["pitch_in"] == pytest.approx(p), fname
        assert f"size_from {VOLUME_PAGES[v - 1]}: volume page '{line}'" in c["notes"], fname
        so = src[c["provenance"]["diameter_in"]["source_id"]]
        assert so.url == file_url(v, fname) and c["notes"].startswith("cite as: " + citation(so.retrieved_at)) and so.terms.value == "silent"
    assert max(c["diameter_in"] for c in comps) == 14.0 and max(c["pitch_in"] for c in comps) == 9.0
    blades = {n: (c.get("blades"), "blades" in c["provenance"]) for n, c in by.items() if c.get("blades")}
    assert blades == {"da4022_5x3.75_3b_static_0690md.txt": (3, True), "da4022_5x3.75_4b_static_0684rd.txt": (4, True), "mi_3.2x2.2_static_0519rd.txt": (2, True),
                      "apce_13x65_static_0537od.txt": (2, True), "apce_14x85_static_1014od.txt": (2, True)}
    assert f"blades_from: volume introduction: '{INTRO_4}'" in by["apce_14x85_static_1014od.txt"]["notes"]
    assert "blades_from: file name infix '4b'; volume page line '5 X 3.75 (4 blade)'" in by["da4022_5x3.75_4b_static_0684rd.txt"]["notes"]
    assert by["da4022_5x3.75_3b_static_0690md.txt"]["id"] != by["da4022_5x3.75_4b_static_0684rd.txt"]["id"]
    assert by["gwsdd_5x4.3_static_0493rd.txt"]["id"] == by["gwsdd_5x4.3_spec2_static_0420rd.txt"]["id"]
    again = jobs.reparse("uiuc", rt=rt)  # the saved captures, no request: the page's lines come from the frontier as in refresh
    assert again["candidates"] == 21 and again["held"] == rep["held"] and again["errors"] == []
    _, comps2 = read_candidates(again["candidates_file"])
    assert {c["datasheet_url"]: (c["diameter_in"], c["pitch_in"], c.get("blades")) for c in comps2} == {c["datasheet_url"]: (c["diameter_in"], c["pitch_in"], c.get("blades")) for c in comps}


def edited_volume_3() -> str:
    """The saved volume 3 excerpt with the Data line of the Aero-naut 12.5 x 6 moved up, between the 'Carbon Electric' series line
    and the first size line of its heading ('9 X 4'): its links then have the brand and the series above them and no size line,
    as on a page edited that way. Nothing else changes; the line endings are kept."""
    lines = page_path(3).read_bytes().decode("utf-8").splitlines(keepends=True)  # bytes keep the page's own line endings (read_text(newline=) needs Python 3.13)
    moved = lines.pop(next(i for i, ln in enumerate(lines) if 'href="data/ancf_125x6_static_0924od.txt"' in ln))
    lines.insert(next(i for i, ln in enumerate(lines) if "<b>Carbon Electric</b>" in ln) + 1, moved)
    return "".join(lines)


def test_a_link_without_a_size_line_above_it_is_held_on_the_crawl_route_and_a_new_reading_replaces_the_last(tmp_path):
    """A link the page states no size line above (the saved volume 3 page with the Aero-naut 12.5 x 6 Data line moved above every
    size line of its heading): read as inches, its name would file a 125 x 6 inch propeller; the crawl holds it. Discovered first
    from the saved page, the file is filed at the page's 12.5 x 6; once discovery reads the edited page, that reading replaces the
    one the frontier kept, the missing size line included, and a reparse of the saved capture (no request) holds the record
    instead of filing a size line the page no longer states above the link."""
    url = file_url(3, "ancf_125x6_static_0924od.txt")
    why = "size unsettled: the volume page states no D x P above the link to confirm the file name's 125x6"
    edited, saved = page_files(edited_volume_3()), page_files(page_path(3).read_text())
    assert edited["data/ancf_125x6_static_0924od.txt"] == {"brand": "Aeronaut", "series": "Carbon Electric", "size": None, "label": "Static"}
    assert {h: e for h, e in edited.items() if "ancf_125x6_" not in h} == {h: e for h, e in saved.items() if "ancf_125x6_" not in h}
    meta = dict(UIUC.index_entries(edited_volume_3(), VOLUME_PAGES[2]))[url]  # what discovery of the edited page records for the file
    assert meta["size_line"] is None and (meta["brand"], meta["series"], meta["volume_page"]) == ("Aeronaut", "Carbon Electric", VOLUME_PAGES[2])
    cap = RawCapture(url=url, fetched_at=RETRIEVED, content_type="text/plain", sha256="0" * 64, path="/tmp/x.txt")
    body = (SUBSET / "volume-3" / "data" / "ancf_125x6_static_0924od.txt").read_bytes()
    rec = UIUC.parse_specs(cap, body, "propeller", meta["mpn"], meta["title"], meta=meta)
    assert rec.fields == {} and is_held(rec) == why
    sess = FakeSession()
    serve(sess)
    rt = make_runtime(tmp_path, sess)
    assert jobs.discover("uiuc", rt=rt)["errors"] == []
    first = jobs.refresh_specs("uiuc", rt=rt)
    _, comps = read_candidates(first["candidates_file"])
    assert [(c["diameter_in"], c["pitch_in"]) for c in comps if c["datasheet_url"] == url] == [(12.5, 6.0)]
    sess.add(VOLUME_PAGES[2], 200, edited_volume_3().encode("utf-8"))
    rep = jobs.discover("uiuc", rt=rt)
    assert rep["errors"] == [] and rep["added"] == 0
    assert Frontier(rt.settings.frontier_dir, "uiuc").records[url].meta == meta  # the new reading whole: no line kept from the saved page's
    again = jobs.reparse("uiuc", rt=rt)
    assert again["errors"] == [] and again["candidates"] == first["candidates"] - 1
    assert sorted(again["held"], key=lambda h: h["url"]) == sorted([*first["held"], {"url": url, "why": why}], key=lambda h: h["url"])


def test_the_saved_zip_enters_the_candidates_without_a_request(tmp_path):
    """The small zip in the archive's layout: one candidate per static file its page links, in page order, sized through the page
    inside the zip. The file the page does not link and the diameter without a pitch are held. Every record cites UIUC, its source
    is the archive member with the register row's publisher, licence, terms, cost, robots and route, its capture is the zip, and
    it is the record the crawl files for the same file."""
    zpath = tmp_path / "UIUC-propDB.zip"
    sha = build_zip(zpath)
    rule = check_access(ARCHIVE_URL, load_register())
    records, held = archive_candidates(zpath, rule, RETRIEVED, sha)
    assert held == [{"member": "UIUC-propDB/volume-1/data/magf_10x6_static_pg0728.txt", "why": "not linked from its volume page"},
                    {"member": "UIUC-propDB/volume-2/data/cfnq_45t1_static_1320rd.txt", "why": CFNQ_HELD}]
    members = [r.source.url.split("#", 1)[1] for r in records if r.source is not None]
    assert [m.rsplit("/", 1)[1] for m in members] == [n for n in LINKED if not n.startswith("cfnq")]
    cite = "cite as: " + citation(RETRIEVED)
    for r, m in zip(records, members, strict=True):
        s = r.source
        assert s is not None and s.url == f"{ARCHIVE_URL}#{m}" and s.title == m and s.retrieved_at == RETRIEVED and s.note == cite == r.notes[0]
        assert (s.publisher, s.publisher_class.value, s.licence, s.terms, s.cost, s.robots, s.access) == (
            rule.publisher, rule.publisher_class, rule.licence, rule.terms, rule.cost, rule.robots, rule.access)
        assert r.capture is not None and (r.capture.url, r.capture.sha256, r.capture.path, r.capture.content_type) == (ARCHIVE_URL, sha, str(zpath), "application/zip")
    assert rule.publisher.startswith("UIUC Applied Aerodynamics Group") and rule.licence.value == "unknown" and rule.terms.value == "silent"
    by = {m.rsplit("/", 1)[1]: r for m, r in zip(members, records, strict=True)}
    for fname, (v, line, d, p) in TWELVE.items():
        r = by[fname]
        assert r.fields["diameter_in"] == pytest.approx(d) and r.fields["pitch_in"] == pytest.approx(p), fname
        assert any(n.startswith(f"size_from UIUC-propDB/volume-{v}/propDB-volume-{v}.html: volume page '{line}'") for n in r.notes), fname
    # the record the crawl files for the same file: the adapter on the page's own lines (discovery's meta) and the saved file
    for fname in ("ancf_125x6_static_0924od.txt", "kpf_96x70_static_0382rd.txt", "apce_14x85_static_1014od.txt"):
        v = TWELVE[fname][0]
        meta = dict(UIUC.index_entries(page_path(v).read_text(), VOLUME_PAGES[v - 1]))[file_url(v, fname)]
        body = next(f for f in data_files(v) if f.name == fname).read_bytes()
        cap = RawCapture(url=file_url(v, fname), fetched_at=RETRIEVED, content_type="text/plain", sha256="0" * 64, path="/tmp/x.txt")
        crawled, archived = UIUC.parse_specs(cap, body, "propeller", meta["mpn"], meta["title"], meta=meta), by[fname]
        assert (crawled.brand, crawled.mpn, crawled.name, crawled.fields, crawled.unmapped) == (archived.brand, archived.mpn, archived.name, archived.fields, archived.unmapped)
        assert [n.replace(VOLUME_PAGES[v - 1], "PAGE") for n in crawled.notes] == [n.replace(f"UIUC-propDB/volume-{v}/propDB-volume-{v}.html", "PAGE") for n in archived.notes]
    # the write_candidates format: the sources travel with the records, and every field cites its member
    out = tmp_path / "uiuc_archive.json"
    write_candidates(records, out)
    sources, comps = read_candidates(out)
    pub = {s.id: s.publisher_class for s in sources}
    by_url = {s.url: s for s in sources}
    assert len(sources) == len(comps) == 21 and set(pub.values()) == {PublisherClass.PRO_DATABASE}
    for c in comps:
        comp = parse_component({k: v for k, v in c.items() if k != "capture"})
        assert {p.source_id for p in comp.provenance.values()} == {by_url[c["datasheet_url"]].id} and set(comp.provenance) >= {"diameter_in", "pitch_in", "ct0", "cp0"}
        assert {p.derivation.value for p in comp.provenance.values()} == {"parsed_dat"} and c["capture"]["sha256"] == sha and c["notes"].startswith(cite)
        assert "units_per_pack" not in comp.unsourced_fields(pub)  # no pack count is assumed (DECISIONS.md section 6)
        assert not comp.is_sourced(pub)  # a wind-tunnel file states no propeller's mass: no record stands alone (ENG-146), blades or not


def test_what_promote_would_do_with_the_uiuc_records_alone(tmp_path):
    """Against the propeller's required fields (diameter, pitch, blades) and its mass (mass_g_each or mass_g, ENG-146): all 21 records
    state a size, five a blade count (the DA4022 3b and 4b infixes, the Micro Invent '2-Blade' line, the volume 4 introduction), none a
    mass. Merged as promote merges them, the two GWS 5x4.3 specimens are one component whose coefficients disagree (a source conflict);
    none promotes alone, since a wind-tunnel file weighs no propeller (its figures join the maker's propeller, CAT-043), and the fifteen
    without a blade count would be held for it too (no pack count is assumed, DECISIONS.md section 6)."""
    zpath = tmp_path / "UIUC-propDB.zip"
    build_zip(zpath)
    records, _ = archive_candidates(zpath, check_access(ARCHIVE_URL, load_register()), RETRIEVED)
    r = promotion_readiness(records)
    assert r["required"] == ["diameter_in", "pitch_in", "blades"] and r["required_one_of"] == [["mass_g_each", "mass_g"]] and r["records"] == 21
    assert r["stating"] == {"diameter_in": 21, "pitch_in": 21, "blades": 5} and r["stating_one_of"] == {"mass_g_each or mass_g": 0}
    assert r["stating_all_required"] == 0 and r["components"] == 20 and r["source_conflicts"] == 1 and r["promote"] == 0
    assert r["unsourced_fields"] == {"blades": 15} and r["validation_errors"] == {}


def load_script():
    spec = importlib.util.spec_from_file_location("rotorforge_uiuc_candidates_script", REPO / "scripts" / "uiuc_candidates.py")
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = script
    spec.loader.exec_module(script)
    return script


def test_the_script_reads_the_newest_capture_and_writes_the_candidates_file(tmp_path, capsys):
    """The script finds the newest 200 capture of the archive in the host's capture index, takes the zip from the raw directory when
    the recorded path is elsewhere, checks its sha256 against the row, and writes the candidates file with a summary of what was
    held and what promote would do. A file that is not the capture the row names is refused."""
    script = load_script()
    host = tmp_path / "raw" / HOST
    host.mkdir(parents=True)
    built = tmp_path / "built.zip"
    sha = build_zip(built)
    (host / f"{sha}.zip").write_bytes(built.read_bytes())
    row = {"sha256": sha, "path": f"/elsewhere/raw/{HOST}/{sha}.zip", "url": ARCHIVE_URL, "host": HOST, "fetched_at": "2026-11-07T17:42:19+00:00", "status": 200,
           "content_type": "application/zip"}
    older = dict(row, sha256="1" * 64, path=f"/elsewhere/raw/{HOST}/{'1' * 64}.zip", fetched_at="2026-10-10T08:00:00+00:00")
    page = {"sha256": "2" * 64, "path": "/elsewhere/x.html", "url": "https://m-selig.ae.illinois.edu/props/propDB.html", "fetched_at": "2026-11-08T00:00:00+00:00", "status": 200}
    (host / "index.jsonl").write_text("".join(json.dumps(x) + "\n" for x in (older, row, page)))
    out = tmp_path / "candidates" / "uiuc_archive.json"
    assert script.main(["--raw", str(tmp_path / "raw"), "--out", str(out)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["capture"]["sha256"] == sha and summary["candidates"] == 21 and summary["candidates_file"] == str(out)
    assert summary["held"] == 2 and summary["held_by_reason"] == {"not linked from its volume page": 1, CFNQ_HELD: 1}
    assert summary["promotion"]["promote"] == 0 and summary["promotion"]["stating_all_required"] == 0  # no file weighs its propeller (ENG-146)
    sources, comps = read_candidates(out)
    assert len(comps) == 21 and len(sources) == 21 and all(c["notes"].startswith("cite as: " + citation(RETRIEVED)) for c in comps)
    (host / f"{sha}.zip").write_bytes(b"not the capture")
    with pytest.raises(SystemExit, match="is not the capture its index row names"):
        script.main(["--raw", str(tmp_path / "raw"), "--out", str(out)])
    (host / "index.jsonl").write_text(json.dumps(page) + "\n")
    with pytest.raises(SystemExit, match=re.escape(f"no capture of {ARCHIVE_URL} in")):
        script.main(["--raw", str(tmp_path / "raw"), "--out", str(out)])
