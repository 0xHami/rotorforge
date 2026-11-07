"""UIUC Propeller Data Site (SCR-016, CAT-030): m-selig.ae.illinois.edu/props, wind-tunnel propeller measurements in four volumes
of plain-text files (static CT and CP against RPM, CT and CP against J at one RPM, digitised geometry), plus the whole database as
one zip. Publisher class professional_database; terms read 2026-10-10 on the index page: no terms of use and no statement on
automated access or copying, only the copyright line "© 1994 - 2026 UIUC Applied Aerodynamics Group" and the citation request
"The recommended way to cite this webpage in a publication is: J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S.
Selig (insert date downloaded), UIUC Propeller Database, Vols 1-4, University of Illinois at Urbana-Champaign, Department of
Aerospace Engineering, retrieved from https://m-selig.ae.illinois.edu/props/propDB.html" → terms `silent`; no robots.txt (HTTP
404); register row read 2026-10-10.

The index page links the four volume pages and the zip, not the data files, so the volume pages are the seeds. Discovery reads a
volume page with the engine's `parse_volume_index` (`index_entries`): one `product` record per static and sweep file, named for
the propeller the page lists it under (brand heading, series line, size in inches); geometry files are left out because the
schema has no field for them. `parse_specs` hands a file to the engine's `uiuc_dat` parser. A UIUC record carries:

- category propeller; brand: the volume page's heading for the file's family code (`FAMILIES`), or the code itself with a note
  when the table does not hold it; mpn: UIUC's stem for the propeller (APCSF_8X3.8), the same for all of a propeller's files, so
  they land on one component id, and not the maker's part number; name: the page's brand, series and size; datasheet_url: the file;
- diameter_in and pitch_in from the file name (every file); ct0 and cp0 from a static file (the median over its RPM points);
  j_curve, ct_curve and cp_curve from a sweep file (every row at the RPM its name ends in); each with derivation parsed_dat and
  the file as its source;
- notes: the citation UIUC asks for (also the source's note), what was read, and the volume, file kind, run and RPM as
  unmapped fields.

A propeller has one static file and several sweeps at different RPM: merged, its record keeps the curves of the first sweep in
candidates order, whose provenance names that file and so its RPM (nothing in the engine reads the curves yet). UIUC publishes no blade count, mass, mount, bore, material or pack count. The schema's defaults for blades and units_per_pack
have no provenance, so a UIUC record never promotes alone; it promotes only merged with a manufacturer record of the same brand
and MPN that states them. The MPN is UIUC's stem, so that merge needs the maker's part number as an alias of the stem, which does
not exist: no UIUC value reaches the sourced catalogue yet. Volume 1 (read 2026-11-07) lists 139 propellers in 1,114 files under
nine brand headings; the zip is one request for everything and stays the owner's call."""
from __future__ import annotations

from urllib.parse import urljoin

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.uiuc_dat import CITATION, citation, parse_volume_index, prop_from_filename, propeller_name, static_coefficients, sweep_curves, volume_of
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

HOST = "m-selig.ae.illinois.edu"
INDEX = f"https://{HOST}/props/propDB.html"
VOLUME_PAGES = tuple(f"https://{HOST}/props/volume-{n}/propDB-volume-{n}.html" for n in (1, 2, 3, 4))
BULK_ZIP = f"https://{HOST}/props/download/UIUC-propDB.zip"
# UIUC file-name family code → (brand heading, series line) as the volume 1 page lists them (read 2026-11-07; the saved excerpt
# holds one propeller of every series). A code outside the table keeps the code as its brand, with a note, until the volume page
# that lists it has been read: volumes 2 to 4 add codes of their own.
FAMILIES: dict[str, tuple[str, str | None]] = {
    "ance": ("Aeronaut", "Carbon Electric"),
    "apccf": ("APC", "Carbon Fiber"), "apcsf": ("APC", "Slow Flyer"), "apcsp": ("APC", "Sport"), "apce": ("APC", "Thin Electric"), "apc29ff": ("APC", "29 Free Flight"),
    "grcp": ("Graupner", "CAM Prop"), "grcsp": ("Graupner", "CAM Slim"), "grsn": ("Graupner", "Super Nylon"),
    "gwsdd": ("GWS", "Direct-Drive"), "gwssf": ("GWS", "Slow Flyer"),
    "kavfk": ("Kavon", "FK"), "kyosho": ("Kyosho", "Kyosho"),
    "ma": ("Master Airscrew", None), "mae": ("Master Airscrew", "Electric"), "magf": ("Master Airscrew", "G/F"), "mas": ("Master Airscrew", "Scimitar"),
    "rusp": ("Rev Up", "Special Prop Series"), "zin": ("Zingali", None),
}


class UIUCAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "propeller"

    def mpn_of(self, title, sku=None, handle=None):
        """The propeller stem of a data-file name, upper-cased: apcsf_8x3.8_static_2777rd.txt → APCSF_8X3.8 (UIUC's name for the
        propeller, shared by its static, sweep and geometry files; not the maker's part number). A volume or index page has none."""
        for text in (title, handle, sku):
            info = prop_from_filename(text) if text else None
            if info:
                return info["stem"].upper()
        return None

    def index_entries(self, body: str, seed: str) -> list[tuple[str, dict]]:
        """A volume page → one record per static and sweep data file, filed under the propeller the page lists it for (brand heading,
        series line, size). Geometry files are left out (no schema field); the page itself is not filed, it holds no data of its own
        and discovery re-reads the seeds."""
        out: list[tuple[str, dict]] = []
        for e in parse_volume_index(body):
            if e["kind"] == "geometry":
                continue
            url = urljoin(seed, e["href"])
            if not self.is_product_url(url):
                continue
            out.append((url, {"category": "propeller", "mpn": e["stem"].upper(), "title": propeller_name(e["brand"], e["series"], e["stem"]), "brand": e["brand"],
                              "series": e["series"], "file": e["kind"], "run": e["run"], "rpm": e["rpm"], "volume": volume_of(seed), "reference": e["reference"]}))
        return out

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One data file → one propeller candidate through the engine's parser. The file name gives the propeller (family code,
        diameter and pitch in inches) and the run, and is the MPN; the body gives ct0 / cp0 (static file) or the J curves (sweep
        file); a geometry file yields the size only. A layout the parser does not know reads nothing beyond the name and says so.
        `mpn` is the frontier's reading of the same name; a file name that is not UIUC's layout is refused."""
        info = prop_from_filename(cap.url)
        if info is None:
            raise ValueError(f"{cap.url}: not a UIUC data file name (<family>_<D>x<P>_<static_run | run_rpm | geom>.txt)")
        text = content.decode("utf-8", "replace")
        brand, series = FAMILIES.get(info["family"], (info["family"].upper(), None))
        fields: dict = {"diameter_in": info["diameter_in"], "pitch_in": info["pitch_in"]}
        unmapped: dict[str, str] = {"volume": volume_of(cap.url) or "", "file": info["kind"], "run": info["run"] or ""}
        notes = ["cite as: " + citation(cap.fetched_at)]
        if info["kind"] == "static":
            s = static_coefficients(text)
            if s["ct0"] is not None and s["cp0"] is not None:
                fields["ct0"], fields["cp0"] = s["ct0"], s["cp0"]
                lo, hi = s["rpm_range"]
                notes.append(f"static CT0 and CP0: median of {s['points']} wind-tunnel points from {lo:.0f} to {hi:.0f} RPM (run {info['run']}), spread ct {s['ct_spread']:.2f} "
                             f"cp {s['cp_spread']:.2f}, coefficients with n in rev/s (T = CT rho n^2 D^4, P = CP rho n^3 D^5)")
            else:
                notes.append("static file without readable RPM / CT / CP rows: no coefficients filed")
        elif info["kind"] == "sweep":
            unmapped["rpm"] = str(info["rpm"])
            c = sweep_curves(text)
            if c["j_curve"]:
                fields["j_curve"], fields["ct_curve"], fields["cp_curve"] = c["j_curve"], c["ct_curve"], c["cp_curve"]
                lo, hi = c["j_range"]
                notes.append(f"advance-ratio sweep at {info['rpm']} RPM (run {info['run']}): {c['points']} points, J {lo:.3f} to {hi:.3f}, every row as published, "
                             "the efficiency column stays in the capture")
            else:
                notes.append("sweep file without readable J / CT / CP rows: no curves filed")
        elif info["kind"] == "geometry":
            notes.append("digitised blade geometry (the volume page's Geometry link): the schema has no field for it, only the size from the file name is filed")
        else:
            notes.append("file layout not recognised: only the size from the file name is filed")
        if info["family"] not in FAMILIES:
            notes.append(f"brand is the UIUC family code '{info['family']}' (not on the volume 1 page read 2026-11-07): the maker's name is the heading above it on its volume page")
        src = make_source(cap.url, self.publisher, PublisherClass.PRO_DATABASE, self.licence, title=cap.url.rsplit("/", 1)[-1], retrieved_at=cap.fetched_at)
        src.note = notes[0]
        return CandidateRecord(category="propeller", brand=brand, mpn=info["stem"].upper(), name=name or propeller_name(brand, series, info["stem"]), fields=fields,
                               derivation=Derivation.PARSED_DAT, unmapped=unmapped, source=src, capture=cap, notes=notes)


UIUC = register(UIUCAdapter(
    name="uiuc", hosts=(HOST,), publisher="UIUC Applied Aerodynamics Group", kind="database", publisher_class=PublisherClass.PRO_DATABASE, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=VOLUME_PAGES, product_url_patterns=(r"m-selig\.ae\.illinois\.edu/props/volume-\d+/data/[^/?#]+\.txt$",),
    status="built",
    note="terms silent (citation requested, copyright line; read 2026-10-10), no robots.txt; the four volume pages are the seeds, the engine's uiuc_dat parser reads the files "
         "(CAT-030); volume 1 read 2026-11-07: 139 propellers, 1,114 files",
    extra={"index": INDEX, "bulk_download": BULK_ZIP, "cost": "free", "citation": "cite as: " + CITATION.format(downloaded="<date downloaded>"),
           "terms_evidence": "index page: '© 1994 - 2026 UIUC Applied Aerodynamics Group'; 'The recommended way to cite this webpage in a publication is: ...'"}))
