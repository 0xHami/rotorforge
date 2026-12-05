"""CAT-018 merge, CAT-019 listing loader, CAT-021 nightly job, CAT-022 licence audit, CAT-023 measured import, CAT-024 access gate."""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine.catalog.access import AccessDenied, check_access, load_register
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.measured import import_thrust_stand, read_thrust_stand_csv
from rotorforge_engine.catalog.ingest.merge import merge_candidates
from rotorforge_engine.catalog.jobs import nightly_validation, stale_after
from rotorforge_engine.catalog.listings_io import apply_listings, load_listing_lines, write_listing_lines
from rotorforge_engine.schema import CostClass, Derivation, Licence, Listing, PublisherClass, Source, Terms, parse_component, relative_uncertainty

ROOT = Path(__file__).parents[1]


def _rec(src: Source, deriv: Derivation, **fields) -> dict:
    d = {"id": "RF-MOT-SAME0001", "category": "motor", "brand": "Maker", "mpn": "M-1", "name": "Maker M-1", **fields}
    d["provenance"] = {k: {"source_id": src.id, "derivation": deriv.value, "retrieved_at": "2026-10-10"} for k in fields}
    d["datasheet_url"] = src.url
    return d


def test_merge_takes_the_best_provenance_per_field_and_flags_conflicts():
    pdf = Source(id="src-pdf", url="https://maker.example/m1.pdf", publisher="Maker", publisher_class=PublisherClass.MANUFACTURER, retrieved_at=date(2026, 10, 10))
    bench = Source(id="src-bench", url="https://bench.example/m1", publisher="Bench", publisher_class=PublisherClass.PRO_DATABASE, retrieved_at=date(2026, 10, 10))
    image = Source(id="src-img", url="https://maker.example/m1.png", publisher="Maker", publisher_class=PublisherClass.MANUFACTURER, retrieved_at=date(2026, 10, 10))
    pub = {s.id: s.publisher_class for s in (pdf, bench, image)}
    a = _rec(pdf, Derivation.PARSED_PDF, kv=1000, mass_g=100, cells_min=4, cells_max=6)
    b = _rec(bench, Derivation.MEASURED, mass_g=101, rm_ohm=0.05, io_a=0.8)  # the bench measured it: best for shared fields
    c = _rec(image, Derivation.EXTRACTED_IMAGE, kv=1300, max_current_a=40)  # a transcribed image disagrees on KV by 30 %
    merged, conflicts = merge_candidates([a, b, c], pub)
    assert len(merged) == 1
    m = merged[0]
    assert m["mass_g"] == 101 and m["provenance"]["mass_g"]["source_id"] == "src-bench"  # pro database beats manufacturer
    assert m["kv"] == 1000 and m["provenance"]["kv"]["source_id"] == "src-pdf"  # parsed PDF beats a transcribed image
    assert m["rm_ohm"] == 0.05 and m["max_current_a"] == 40 and m["cells_max"] == 6
    assert m["source_conflict"] is True and any("kv" in f.detail for f in conflicts)
    assert "merged from 3 documents" in m["notes"]
    comp = parse_component({k: v for k, v in m.items() if k not in ("source",)})
    assert comp.is_sourced(pub)
    other = _rec(pdf, Derivation.PARSED_PDF, kv=900) | {"id": "RF-MOT-OTHER001", "mpn": "M-2"}
    assert len(merge_candidates([a, other], pub)[0]) == 2


def test_listing_lines_load_into_the_catalogue_with_history_and_stale(tmp_path):
    cat = synthetic_catalogue()
    m = cat.get("RF-MOT-S2306")
    before = len(cat.listings[m.id])
    newer = Listing(component_id=m.id, store="Synthetic US Store", url=f"https://example.invalid/us/{m.id}", price_usd=21.0, retrieved_at=date(2026, 10, 10))
    newstore = Listing(component_id=m.id, store="Other Store", url="https://other.invalid/x", price_usd=25.0, retrieved_at=date(2026, 10, 9), stale=True)
    ghost = Listing(component_id="RF-MOT-NOPE", store="Other Store", url="https://other.invalid/y", price_usd=5.0, retrieved_at=date(2026, 10, 9))
    path = tmp_path / "listings.jsonl"
    write_listing_lines([newer, newstore, ghost], path)
    loaded = load_listing_lines(path)
    assert len(loaded) == 3
    counts = apply_listings(cat, loaded)
    assert counts["current"] == 2 and counts["history"] == 1 and counts["unknown_component"] == 1 and counts["stale"] == 1
    assert len(cat.listings[m.id]) == before + 1 and len(cat.listing_history[m.id]) == 1
    assert cat.summary(m.id).seller_count == 2  # the stale Other Store listing is not counted
    assert cat.unit_price(m.id) == 13.5  # the CN store is still cheapest
    with pytest.raises(ValueError):
        (tmp_path / "bad.jsonl").write_text('{"component_id": 1}\n')
        load_listing_lines(tmp_path / "bad.jsonl")


def test_listing_lines_taken_as_the_whole_state_drop_a_withdrawn_listing_with_its_history(tmp_path):
    """CAT-072: with `whole`, the lines are every current listing. One the catalogue holds that they do not carry was withdrawn by
    the writer (its page no longer gives it for that part): it leaves the catalogue with the history of its key, and the part is
    priced by what stays. Without `whole` the same lines merge and nothing leaves. No lines at all is refused."""
    cat = synthetic_catalogue()
    m = cat.get("RF-MOT-S2306")
    kept, gone = cat.listings[m.id][0], cat.listings[m.id][1]
    cat.add_listing_history(gone.model_copy(update={"price_usd": gone.price_usd + 1, "retrieved_at": date(2026, 9, 1)}))
    cat.add_listing_history(kept.model_copy(update={"retrieved_at": date(2026, 9, 1)}))
    lines = [l for ls in cat.listings.values() for l in ls if not (l.component_id == m.id and (l.store, l.url) == (gone.store, gone.url))]
    total = sum(len(ls) for ls in cat.listings.values())
    merged = apply_listings(cat, lines)
    assert merged["withdrawn"] == 0 and sum(len(ls) for ls in cat.listings.values()) == total
    counts = apply_listings(cat, lines, whole=True)
    assert counts["withdrawn"] == 1 and sum(len(ls) for ls in cat.listings.values()) == total - 1
    assert (gone.store, gone.url) not in {(l.store, l.url) for l in cat.listings[m.id]} and (kept.store, kept.url) in {(l.store, l.url) for l in cat.listings[m.id]}
    assert all((h.store, h.url) != (gone.store, gone.url) for h in cat.listing_history[m.id]) and any((h.store, h.url) == (kept.store, kept.url) for h in cat.listing_history[m.id])
    assert cat.summary(m.id).seller_count == len({l.store for l in cat.listings[m.id] if not l.stale})
    with pytest.raises(ValueError, match="whole state of no listing"):
        apply_listings(cat, [], whole=True)
    # the command takes the flag
    from rotorforge_engine.catalog.ingest.cli import build_parser

    a = build_parser().parse_args(["listings", "--catalogue", "c", "--lines", "l", "--whole"])
    assert a.whole is True and build_parser().parse_args(["listings", "--catalogue", "c", "--lines", "l"]).whole is False


def test_nightly_validation_writes_a_report_and_marks_stale(tmp_path):
    cat = synthetic_catalogue()
    cat.save_dir(tmp_path / "cat")
    rep = nightly_validation(tmp_path / "cat", tmp_path / "reports", today=date(2026, 10, 10))
    assert rep["components"] == len(cat.components) and rep["validation"]["errors"] == 0
    assert rep["listings"]["total"] > 100 and rep["listings"]["old"] == 0 and rep["licence_flags"] == {}
    assert Path(rep["report_path"]).exists() and json.loads(Path(rep["report_path"]).read_text())["catalogue_hash"] == rep["catalogue_hash"]
    later = nightly_validation(tmp_path / "cat", today=date(2026, 11, 20))
    assert later["listings"]["old"] == later["listings"]["total"]
    n = stale_after(cat, date(2026, 11, 20))
    assert n > 0 and all(l.stale for ls in cat.listings.values() for l in ls)


def test_licence_audit_lists_private_use_and_paid_sources_and_public_view_excludes_them():
    cat = synthetic_catalogue()
    ecalc = Source(id="src-ecalc", url="https://www.ecalc.ch/xcoptercalc.php", publisher="eCalc", publisher_class=PublisherClass.PRO_DATABASE, licence=Licence.PRIVATE_USE,
                   retrieved_at=date(2026, 10, 10), cost=CostClass.MEMBERSHIP, terms=Terms.API_ONLY)
    cat.add_source(ecalc)
    m = cat.get("RF-MOT-S2306")
    m.provenance["rm_ohm"] = m.provenance["rm_ohm"].model_copy(update={"source_id": ecalc.id, "derivation": Derivation.READ_CALCULATOR})
    cat.rebuild_summaries()
    flags = cat.licence_audit()
    assert flags == {m.id: ["paid:src-ecalc:membership", "private_use:src-ecalc"]} or set(flags[m.id]) == {"private_use:src-ecalc", "paid:src-ecalc:membership"}
    pub = cat.public_view()
    assert m.id not in pub.components and len(pub.components) == len(cat.components) - 1 and m.id not in pub.listings


def test_a_policy_value_read_from_a_private_use_source_is_audited_and_left_out_of_the_public_view(tmp_path, capsys):
    """esc_resistance_by_class is eCalc xcopterCalc's controller classes, read on the logged-in calculator on 2026-11-07 (PHY-012):
    the policy carries its source machine-readable, as a catalogue record does (eCalc, a professional database, private use, a
    membership, terms api_only, derivation read_calculator), in code and in the saved table. The policy's licence audit flags it as
    the catalogue's flags a component, its paid sources list eCalc, and its public view leaves the classes out: a build there reads no
    eCalc class, its ESC loss is none and its notes say why. The nightly report and the audit command list the policy's flags."""
    from rotorforge_engine import Engine, Policy, RequirementSet
    from rotorforge_engine.schema import Build

    pol = Policy()
    vs = pol.value_sources["esc_resistance_by_class"]
    src = vs.source
    assert (src.publisher, src.publisher_class, src.licence, src.cost, src.terms, src.url) == (
        "eCalc", PublisherClass.PRO_DATABASE, Licence.PRIVATE_USE, CostClass.MEMBERSHIP, Terms.API_ONLY, "https://www.ecalc.ch/xcoptercalc.php")
    assert (vs.derivation, vs.read_on, src.retrieved_at) == (Derivation.READ_CALCULATOR, date(2026, 11, 7), date(2026, 11, 7)) and src.is_paid
    register = {r["host"]: r for r in json.loads((ROOT / "catalog_data" / "access_register.json").read_text())["hosts"]}["ecalc.ch"]
    assert (register["licence"], register["cost"], register["terms"], register["publisher_class"]) == (src.licence.value, src.cost.value, src.terms.value,
                                                                                                         src.publisher_class.value)
    assert pol.licence_audit() == {"esc_resistance_by_class": [f"private_use:{src.id}", f"paid:{src.id}:membership"]}
    assert [s.id for s in pol.paid_sources()] == [src.id]
    saved = Policy.load(ROOT / "catalog_data" / "policy" / "default.json")
    assert saved.value_sources == pol.value_sources and saved.licence_audit() == pol.licence_audit()
    raw = json.loads((ROOT / "catalog_data" / "policy" / "default.json").read_text())["value_sources"]["esc_resistance_by_class"]
    assert (raw["source"]["licence"], raw["derivation"], raw["read_on"]) == ("private_use", "read_calculator", "2026-11-07")
    pub = pol.public_view()
    assert pub.esc_resistance_by_class == [] and pub.value_sources == {} and pub.licence_audit() == {} and pub.paid_sources() == []
    assert set(pub.diff(pol)) == {"esc_resistance_by_class", "value_sources"} and pub.hash() != pol.hash() and pol.esc_resistance_by_class
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    private, public = Engine(synthetic_catalogue(), pol).build(req), Engine(synthetic_catalogue(), pub).build(req)
    assert isinstance(private, Build) and isinstance(public, Build)
    assert any("eCalc's class" in n for n in private.performance.notes) and not any("eCalc" in n for n in public.performance.notes)
    assert any("the policy holds no ESC class table (policy esc_resistance_by_class is empty): no ESC series resistance in the coefficient model" in n
               for n in public.performance.notes)
    cat = synthetic_catalogue()
    cat.save_dir(tmp_path / "cat")
    rep = nightly_validation(tmp_path / "cat", today=date(2026, 11, 19), policy=pol)
    assert rep["policy_licence_flags"] == pol.licence_audit() and rep["policy_paid_sources"] == [src.id]
    assert "policy_licence_flags" not in nightly_validation(tmp_path / "cat", today=date(2026, 11, 19))
    assert ingest_main(["audit", "--catalogue", str(tmp_path / "cat"), "--policy", str(ROOT / "catalog_data" / "policy" / "default.json")]) == 0
    out = capsys.readouterr().out
    assert f"policy esc_resistance_by_class: private_use:{src.id}, paid:{src.id}:membership" in out
    assert "1 policy value(s) read from a third party would be left out of a public Rotorforge (Policy.public_view)" in out


def test_without_an_esc_resistance_the_note_names_what_each_path_leaves_out():
    """PHY-012 review round 3 (P9): a build with no ESC series resistance (the policy's public view, no class table, and no sourced
    resistance on the ESC) says path by path what that leaves out. A matched thrust table and a measured full-throttle figure were
    measured at the ESC input with the bench's ESC: on the table path the 5-inch cheapest trainer and the 2 kg autonomous build read
    the same thrust-to-weight, hover power and range under the policy and its public view, and the note says the figures are
    unaffected (an rpm the coefficient model gives, which leaves out the ESC's drop, reads high, and the note says so). On the
    coefficient model the ESC's I^2 R loss at hover and its drop at full throttle are left out: those figures read
    optimistic. The fallback efficiency counts motor and ESC together. The evidence bundle names the same source of the ESC term."""
    from rotorforge_engine import Engine, Policy, RequirementSet
    from rotorforge_engine.engine import esc_unmodelled_effect
    from rotorforge_engine.outputs.evidence import evidence_bundle
    from rotorforge_engine.schema import Build

    pol = Policy()
    pub = pol.public_view()
    for kw in ({"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm", "objective": "cheap"},
               {"control_system": "autonomous_onboard", "payload_kg": 2, "range_km": 12, "wind": "calm"}):
        req = RequirementSet(**kw)
        private, public = Engine(synthetic_catalogue(), pol).build(req), Engine(synthetic_catalogue(), pub).build(req)
        assert isinstance(private, Build) and isinstance(public, Build), kw
        a, b = private.performance, public.performance
        assert (a.twr_published, a.twr_derated, a.hover_power_w, a.range_km) == (b.twr_published, b.twr_derated, b.hover_power_w, b.range_km), kw
        said = [n for n in b.notes if n.startswith("no ESC series resistance modelled: ")]
        rpm_from = next(n for n in b.notes if n.startswith("full-throttle thrust ")).rsplit("(", 1)[1].rstrip(")")
        assert said == ["no ESC series resistance modelled: the hover power is the matched table's, measured with the bench's ESC, so it is unaffected; "
                        "the full-throttle thrust is a figure measured at the ESC input with the bench's ESC, so it is unaffected"
                        + ("; its rpm is the coefficient model's, which leaves out the ESC's drop, so it reads high" if rpm_from == "model" else "")], kw
        assert rpm_from != "model" or b.tip_mach > a.tip_mach, kw  # the model's rpm without the ESC's drop: faster
        assert not any(n.startswith("no ESC series resistance modelled") for n in a.notes) and "optimistic" not in " ".join(b.notes), kw
        ev = evidence_bundle(public, synthetic_catalogue(), pub, req)
        twr = next(f for f in ev["build"]["performance"] if f["figure"] == "twr_published")
        assert twr["computation"]["full_throttle"]["esc"]["from"] == ("none: the ESC states no sourced resistance and the policy holds no ESC class table "
                                                                       "(its public view leaves eCalc's classes out), so no ESC loss"), kw
        assert ev["unexplained"] == [] and ev["not_reproduced"] == [], kw
    assert esc_unmodelled_effect("model", "model", "model") == ("no ESC series resistance modelled: the hover power on the coefficient model leaves out the ESC's "
                                                                "I^2 R loss, so it reads optimistic; the full-throttle thrust on the coefficient model leaves out "
                                                                "the ESC's drop, so it and its rpm read optimistic")
    assert esc_unmodelled_effect("fallback", "table", "model").startswith("no ESC series resistance modelled: the hover power on the fallback efficiency counts "
                                                                          "motor and ESC together, so it is unaffected; the full-throttle thrust is a figure measured")
    assert esc_unmodelled_effect("table", "table", "model").endswith("; its rpm is the coefficient model's, which leaves out the ESC's drop, so it reads high")


def test_measured_thrust_stand_csv_imports_with_measured_uncertainty(tmp_path):
    csv_path = tmp_path / "run.csv"
    csv_path.write_text("throttle,thrust_g,current_a,voltage_v,rpm,temperature_c\n0.4,1200,4.1,25.0,2100,31\n0.6,2100,8.9,24.8,2700,34\n0.8,3000,14.2,24.5,3100,38\n1.0,3600,19.0,24.2,3300,41\n")
    pts = read_thrust_stand_csv(csv_path)
    assert len(pts) == 4 and pts[0]["throttle_pct"] == 40 and pts[0]["power_w"] == 102.5 and pts[-1]["temperature_c"] == 41
    rec, src = import_thrust_stand(csv_path, "Maker", "M-1", "27.5x8.9x2", measured_by="H. Kohi", measured_on=date(2026, 10, 10))
    assert src.publisher_class == PublisherClass.MEASURED_INHOUSE and rec.derivation == Derivation.MEASURED
    assert relative_uncertainty(src.publisher_class, rec.derivation) == 0.03
    t = rec.thrust_tables[0]
    assert t["prop_diameter_in"] == 27.5 and t["prop_blades"] == 2 and t["voltage_v"] == 24.6 and len(t["points"]) == 4
    d = rec.to_component_dict()
    assert d["thrust_tables"][0]["provenance"]["derivation"] == "measured"


def test_access_gate_refuses_unknown_and_prohibited_hosts_unless_overridden(tmp_path):
    reg = load_register(ROOT / "catalog_data" / "access_register.json")
    assert check_access("https://www.kdedirect.com/products/kde6213xf-108", reg).publisher == "KDE Direct"
    assert check_access("https://cdn.shopify.com/s/files/1/0496/8205/files/KDE6213-108kV.pdf", reg).cost == CostClass.FREE
    with pytest.raises(AccessDenied, match="no row"):
        check_access("https://unknown-maker.example/motor", reg)
    with pytest.raises(AccessDenied, match="prohibit"):
        check_access("https://www.amazon.com/dp/B000", reg)
    assert check_access("https://www.miniquadtestbench.com/motors", reg).terms.value == "silent"  # terms read 2026-10-10: silent, read at the robots pacing (owner's ruling 2026-11-06)
    unread = {"hosts": [{"host": "unread.example", "publisher": "Unread", "publisher_class": "manufacturer", "terms": "unknown"}]}
    (tmp_path / "unread.json").write_text(json.dumps(unread))
    with pytest.raises(AccessDenied, match="not read yet"):
        check_access("https://www.unread.example/motors", load_register(tmp_path / "unread.json"))
    override = {"hosts": [{"host": "unread.example", "publisher": "Unread", "publisher_class": "manufacturer", "terms": "unknown",
                           "override": {"by": "owner", "date": "2026-10-10", "reason": "permission by email"}}]}
    (tmp_path / "reg.json").write_text(json.dumps(override))
    assert check_access("https://unread.example/motors", load_register(tmp_path / "reg.json")).override["by"] == "owner"
    # the engine CLI refuses before anything else and never fetches; a permitted host is pointed to the acquisition CLI (SCR-006)
    rc = ingest_main(["url", "--url", "https://unknown-maker.example/motor", "--category", "motor", "--brand", "x", "--mpn", "y", "--publisher", "x", "--out", str(tmp_path / "o.json")])
    assert rc == 2 and not (tmp_path / "o.json").exists()
    rc = ingest_main(["url", "--url", "https://www.kdedirect.com/products/kde6213xf-108", "--category", "motor", "--brand", "KDE Direct", "--mpn", "KDE6213XF-108", "--publisher", "KDE Direct", "--out", str(tmp_path / "o.json")])
    assert rc == 2 and not (tmp_path / "o.json").exists()


def test_each_thrust_table_keeps_its_own_source_and_is_gated_on_it():
    """CAT-049: two documents' tables of one motor merge with each table's own provenance, the motor-level entry deciding nothing:
    a table whose source is unreliable leaves the motor unsourced, named by its place ('thrust_tables[1]'), whatever the motor's
    own entry says."""
    from rotorforge_engine.schema import PublisherClass
    from rotorforge_engine.schema.components import parse_component

    def table(v, src):
        return {"voltage_v": v, "prop_diameter_in": 5.0, "prop_pitch_in": 4.0, "prop_blades": 2, "points": [{"throttle_pct": 100, "thrust_g": 900.0, "current_a": 30.0}],
                "provenance": {"source_id": src, "derivation": "parsed_html", "retrieved_at": "2026-11-07"}}

    def rec(src, v):
        prov = {f: {"source_id": src, "derivation": "parsed_html", "retrieved_at": "2026-11-07"} for f in ("kv", "mass_g", "cells_min", "cells_max", "thrust_tables")}
        return {"id": "RF-MOT-TEST0001", "category": "motor", "brand": "Synthetic", "mpn": "M1", "name": "Synthetic M1", "kv": 1800.0, "mass_g": 30.0,
                "cells_min": 4, "cells_max": 6, "thrust_tables": [table(v, src)], "provenance": prov}

    pub = {"src-a": PublisherClass.MANUFACTURER, "src-b": PublisherClass.MANUFACTURER, "src-x": PublisherClass.UNSOURCED}
    merged, _ = merge_candidates([rec("src-a", 16.8), rec("src-b", 25.2)], pub)
    assert len(merged) == 1 and [t["provenance"]["source_id"] for t in merged[0]["thrust_tables"]] == ["src-a", "src-b"]
    motor = parse_component(merged[0])
    assert motor.is_sourced(pub) and [t.provenance.source_id for t in motor.thrust_tables] == ["src-a", "src-b"]
    motor.thrust_tables[1].provenance = motor.thrust_tables[1].provenance.model_copy(update={"source_id": "src-x"})
    assert motor.unsourced_fields(pub) == ["thrust_tables[1]"] and not motor.is_sourced(pub)


def test_the_catalogue_hash_covers_the_sources():
    """CAT-050: a source's publisher class or licence decides what the gate and the licence audit pass, so changing either changes
    the catalogue hash and with it every run id."""
    from rotorforge_engine import Engine, Policy, RequirementSet
    from rotorforge_engine.schema.provenance import Licence, PublisherClass

    cat = synthetic_catalogue()
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    before, run = cat.hash(), Engine(cat, Policy()).run_meta(req, Policy()).run_id
    sid = next(iter(cat.sources))
    cat.add_source(cat.sources[sid].model_copy(update={"publisher_class": PublisherClass.PRO_DATABASE}))
    assert cat.hash() != before and Engine(cat, Policy()).run_meta(req, Policy()).run_id != run
    again = cat.hash()
    cat.add_source(cat.sources[sid].model_copy(update={"licence": Licence.PRIVATE_USE}))
    assert cat.hash() != again
