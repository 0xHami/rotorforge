"""ENG-071 receiver-handset, ENG-072 goggles-video, ENG-073 charger-pack, ENG-075 GPS placement,
ENG-081 video by objective, ENG-082 input bridge, ENG-083 development video."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.schema import Build, Category, ProofState, Refusal

FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
AUTO = dict(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate")


def test_receiver_and_handset_must_share_protocol_and_band():
    cat = synthetic_catalogue()
    cat.remove_component("RF-RAD-SELRS")  # only the 2.4 GHz-only handset is left; fibre builds carry the 915 MHz receiver
    r = Engine(cat, Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(r, Refusal) and "Receiver to radio handset" in r.constraint


def test_goggles_must_show_the_video_system(engine):
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", video_system="analog"))
    assert isinstance(b, Build)
    gog = next(p for p in b.proofs if p.interface == "Goggles to video system")
    assert gog.state == ProofState.OK
    r = engine.reevaluate(b, {"goggles": "RF-GOG-SDIG"})  # digital goggles on an analog transmitter
    assert isinstance(r, Refusal) and "Goggles to video system" in r.reason


def test_charger_must_cover_the_pack(engine):
    b = engine.build(RequirementSet(**FIBRE))
    assert isinstance(b, Build)
    assert any(p.role == "charger" and p.bucket == "fleet" for p in b.parts)
    ch = next(p for p in b.proofs if p.interface == "Charger to battery")
    assert ch.state == ProofState.OK
    r = engine.reevaluate(b, {"charger": "RF-CHG-S6"})  # a 6S charger for a 12S pack
    assert isinstance(r, Refusal) and "Charger to battery" in r.reason


def test_gps_placement_warns_with_guidance(engine):
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=7, wind="calm", needs_gps=True))
    assert isinstance(b, Build)
    g = next(p for p in b.proofs if p.interface == "GPS / compass placement")
    assert g.state == ProofState.WARN and "mm" in (g.margin or "")


def test_video_system_follows_the_objective(engine):
    best = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    cheap = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap"))
    assert isinstance(best, Build) and isinstance(cheap, Build)
    vtx = lambda b: next(x for x in b.parts if x.role == "vtx").component_id
    assert vtx(best) == "RF-VTX-SDIG"  # a complete digital set exists, so best-reliable takes it
    assert vtx(cheap) == "RF-VTX-SAN16"
    assert any(p.interface == "Goggles to video system" and p.state == ProofState.OK for p in best.proofs)


def test_fibre_ai_ground_picks_no_part_of_its_custom_ground_station(engine):
    # DECISIONS.md section 2: the AI ground station is the owner's custom equipment, so a catalogue with no ground computer and no input
    # bridge still builds it, with the fibre aircraft and the handset the robot holds
    ai = engine.build(RequirementSet(control_system="fibre_ai_ground", payload_kg=3, range_km=10, fibre_length_km=10))
    human = engine.build(RequirementSet(**FIBRE))
    assert isinstance(ai, Build) and isinstance(human, Build)
    assert not any(p.role in ("ground_computer", "input_bridge", "monitor") for p in ai.parts)
    bare = synthetic_catalogue()
    custom = bare.of(Category.GROUND_COMPUTER, sourced_only=False) + [
        m for m in bare.of(Category.MISC, sourced_only=False) if (getattr(m, "kind", "") or "").lower() == "input_bridge"]
    assert custom  # the fixture holds the parts this request no longer takes
    for c in custom:
        bare.remove_component(c.id)
    built = Engine(bare, Policy()).build(RequirementSet(control_system="fibre_ai_ground", payload_kg=3, range_km=10, fibre_length_km=10))
    assert isinstance(built, Build), getattr(built, "reason", None)


def test_development_video_only_when_requested(engine):
    plain = engine.build(RequirementSet(**AUTO))
    dev = engine.build(RequirementSet(**AUTO, dev_video=True))
    assert isinstance(plain, Build) and isinstance(dev, Build)
    assert not any(p.role.startswith("dev_") for p in plain.parts)
    roles = {p.role: p for p in dev.parts}
    assert "dev_vtx" in roles and "dev_camera" in roles and roles["dev_goggles"].bucket == "ground_kit"
    assert any("development video" in w for w in dev.warnings)
