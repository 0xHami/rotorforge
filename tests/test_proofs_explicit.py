"""Named tests for items that were ticked on indirect evidence: ENG-052 pack discharge and connector proofs,
ENG-053 rail budget, ENG-062 fibre kit mass split, ENG-070 every interface proved and missing data UNVERIFIED,
ENG-102 frame rating and pack fraction checks."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.schema import Build, Category, ProofState, Refusal

FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
AUTO = dict(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate")
FIVE = dict(control_system="radio_fpv", prop_size_in=5, wind="calm")


def test_pack_discharge_and_connector_proofs_pass_on_a_trainer(engine):
    b = engine.build(RequirementSet(**FIVE))
    assert isinstance(b, Build)
    st = {p.interface: p.state for p in b.proofs}
    assert st["Pack discharge rating"] == ProofState.OK and st["Battery connector"] == ProofState.OK


def test_rail_budget_warns_when_no_regulator_exists():
    cat = synthetic_catalogue()
    cat.remove_component("RF-REG-S12V5")
    b = Engine(cat, Policy()).build(RequirementSet(**AUTO))
    assert isinstance(b, Build)
    warn = [p for p in b.proofs if p.state == ProofState.WARN and (p.interface.endswith("rail budget") or p.interface == "Power for compute")]
    assert warn and all("regulator" in (p.result + (p.margin or "")).lower() for p in warn)


def test_fibre_kit_mass_is_split_into_payout_and_canister(engine):
    b = engine.build(RequirementSet(**FIBRE))
    assert isinstance(b, Build)
    canister = next(m.mass_g for m in b.mass_table if "canister" in m.item)
    assert 0 < canister < 950  # the 10 km spool is 950 g; the fibre itself pays out and is not in the empty mass
    assert abs((b.performance.auw_g - b.performance.empty_g) - (3000 + 10000 * 0.08)) < 1e-6


def test_every_interface_is_proved_and_missing_data_is_unverified():
    cat = synthetic_catalogue()
    b = Engine(cat, Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(b, Build) and len({p.interface for p in b.proofs}) >= 16
    assert not any(p.state == ProofState.FAIL for p in b.proofs)
    for bat in cat.of(Category.BATTERY):
        bat.connector = None  # the connector is no longer in the catalogue
    cat.rebuild_summaries()
    b2 = Engine(cat, Policy()).build(RequirementSet(**FIVE))
    assert isinstance(b2, Build)
    assert next(p for p in b2.proofs if p.interface == "Battery connector").state == ProofState.UNVERIFIED


def test_frame_rating_and_pack_fraction_are_checked(engine):
    b = engine.build(RequirementSet(**FIVE))
    assert isinstance(b, Build)
    names = {c["check"] for c in b.requirement_checks}
    assert {"frame_rating", "pack_fraction"} <= names
    r = engine.reevaluate(b, {"battery": "RF-BAT-S6S16000"})  # a 1.9 kg pack on a 5-inch frame
    assert isinstance(r, Refusal)
    assert any(k in r.reason for k in ("pack_fraction", "frame_rating", "thrust_to_weight"))


def _saved_kde2306():
    """The KDE2306XF-2050 motor from its saved page through the KDE adapter: 'Propeller Size: Up to 8" (5" Maximum on 6S)' states the
    largest propeller alone (prop_max_in 8, no prop_min_in), and the page prints no thrust table."""
    import hashlib
    from datetime import date

    from rotorforge_engine.catalog.ingest.base import RawCapture
    from rotorforge_engine.schema import parse_component
    from rotorforge_scrape.adapters.manufacturers.kde import KDE

    path = Path(__file__).parents[1] / "tests_scrape" / "fixtures" / "kdedirect.com" / "product_kde2306xf-2050_excerpt.html"
    body = path.read_bytes()
    cap = RawCapture(url="https://www.kdedirect.com/products/kde2306xf-2050", fetched_at=date(2026, 11, 7), content_type="text/html",
                     sha256=hashlib.sha256(body).hexdigest(), path=str(path))
    return parse_component(KDE.parse_specs(cap, body, "motor", "KDE2306XF-2050", None).to_component_dict())


def test_a_motor_that_states_only_its_largest_propeller_turns_any_propeller_up_to_it():
    """E1 of review 4: a motor whose page states its largest propeller alone (the saved KDE2306XF-2050 page, prop_max_in 8 and no
    prop_min_in, 28 promotable KDE motors alike) pairs with every propeller up to that size and never a larger one; the size proof
    reads OK on the maximum and UNVERIFIED on the absent smallest size, never FAIL there. The propellers are the synthetic
    catalogue's 7 in propeller at 5, 7 and 9 in (constructed)."""
    from rotorforge_engine.compat.rules import prop_size_proofs
    from rotorforge_engine.optimise.search import _props_for_motor

    kde = _saved_kde2306()
    assert (kde.prop_min_in, kde.prop_max_in, kde.thrust_tables) == (None, 8.0, [])
    cat = synthetic_catalogue()
    base = next(p for p in cat.of(Category.PROPELLER) if p.diameter_in == 7.0)
    props = {d: base.model_copy(update={"id": f"RF-PRP-LONEMAX{d}", "mpn": f"LONEMAX{d}", "diameter_in": float(d)}) for d in (5, 7, 9)}
    for p in props.values():
        cat.add_component(p)
    paired = {p.id for p in _props_for_motor(cat, kde)}
    assert {props[5].id, props[7].id} <= paired and props[9].id not in paired
    assert all(p.diameter_in <= 8.0 for p in _props_for_motor(cat, kde))
    for d, first in ((5, ProofState.OK), (7, ProofState.OK), (9, ProofState.FAIL)):
        got = [(x.interface, x.state) for x in prop_size_proofs(kde, props[d])]
        assert got == [("Propeller size to motor", first), ("Propeller size to motor, smallest", ProofState.UNVERIFIED)], d


def test_a_fibre_spool_covers_the_mission_and_bounds_the_range():
    """ENG-149: the spool covers the larger of the fibre length asked and the farthest point (range_km). {fibre_human, 1 kg, 15 km,
    fibre 10 km, calm} without the 20 km kit takes the longest spool, whose proof FAILs, so it is refused naming 15 and 10 km; with it
    the build carries the 20 km spool, and its range is the lower of the pack's energy and the spool, here the energy's 19.2 km. Asked
    8 km on a 5 km fibre length, the plan takes the 10 km spool and the range reads 10.0 km, the spool governing. A blank fibre length
    bounds the feasibility envelope by the catalogue's spools: with only the 5 km kit, at most 5.0 km."""
    req = RequirementSet(control_system="fibre_human", payload_kg=1, range_km=15, fibre_length_km=10, wind="calm")
    short = synthetic_catalogue()
    short.remove_component("RF-FIB-S20")
    r = Engine(short, Policy()).build(req)
    assert isinstance(r, Refusal) and r.constraint == "compatibility: Fibre length to mission"
    assert "15 km" in r.asked and "10 km" in r.possible
    b = Engine(synthetic_catalogue(), Policy()).build(req)
    assert isinstance(b, Build) and b.selection["avionics"]["fibre_kit"] == "RF-FIB-S20" and 15.0 <= b.performance.range_km < 20.0
    assert any(n.startswith(f"range {b.performance.range_km:.1f} km: the pack's energy governs (the spool is 20 km)") for n in b.performance.notes)
    proof = next(p for p in b.proofs if p.interface == "Fibre length to mission")
    assert proof.state is ProofState.OK and proof.requirement.startswith("15 km, the farther of the fibre length asked (10 km)")
    far = Engine(synthetic_catalogue(), Policy()).build(RequirementSet(control_system="fibre_human", payload_kg=1, range_km=8, fibre_length_km=5, wind="calm"))
    assert isinstance(far, Build) and far.selection["avionics"]["fibre_kit"] == "RF-FIB-S10" and far.performance.range_km == 10.0
    assert any(n.startswith("range 10.0 km: the 10 km spool governs (the pack's energy reaches ") for n in far.performance.notes)
    five = synthetic_catalogue()
    five.remove_component("RF-FIB-S10")
    five.remove_component("RF-FIB-S20")
    env = Engine(five, Policy()).feasibility(RequirementSet(control_system="fibre_human", payload_kg=1, wind="calm"))
    assert env.max_range_km is not None and env.max_range_km <= 5.0



def test_an_autonomous_cruise_above_the_optical_flow_limit_warns_with_what_would_allow_it():
    """ENG-139: under flow-only navigation ArduPilot's EKF3 holds the height to 0.7 x the rangefinder's range - 1 m and the ground
    speed to (EK3_FLOW_MAX - 1) x that height. With the 12 m rangefinder that is 7.4 m and 11.1 m/s: at 60 km/h the build carries a
    WARN naming the 11.1 m/s and what would allow its speed (a 17.3 m rangefinder, or a GPS or visual-odometry velocity source); at
    35 km/h the proof is OK; a rangefinder stating no range leaves it UNVERIFIED."""
    fast = Engine(synthetic_catalogue(), Policy()).build(RequirementSet(**AUTO, cruise_speed_kmh=60))
    assert isinstance(fast, Build)
    proof = next(p for p in fast.proofs if p.interface == "Optical-flow navigation speed")
    assert proof.state is ProofState.WARN and "11.1 m/s" in proof.chosen
    assert "17.3 m" in proof.margin and "GPS or visual-odometry" in proof.margin
    slow = Engine(synthetic_catalogue(), Policy()).build(RequirementSet(**AUTO, cruise_speed_kmh=35))
    assert isinstance(slow, Build) and next(p for p in slow.proofs if p.interface == "Optical-flow navigation speed").state is ProofState.OK
    blind = synthetic_catalogue()
    rf = blind.get(slow.selection["avionics"]["rangefinder"])
    rf.range_m = None
    rf.provenance.pop("range_m", None)
    b = Engine(blind, Policy()).build(RequirementSet(**AUTO, cruise_speed_kmh=35))
    assert isinstance(b, Build) and next(p for p in b.proofs if p.interface == "Optical-flow navigation speed").state is ProofState.UNVERIFIED
