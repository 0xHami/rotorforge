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
    # no blade or pack count is assumed: the schema's two blades and one per pack carry no source, so promote holds the record (CAT-027)
    comp, reasons, _warnings = gate(rec.to_component_dict(), {rec.source.id: PublisherClass.MANUFACTURER})
    assert comp is not None and reasons == ["unsourced field 'blades'"]  # the file states no blades; no pack count is assumed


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
