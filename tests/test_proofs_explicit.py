"""Named tests for items that were ticked on indirect evidence: ENG-052 pack discharge and connector proofs,
ENG-053 rail budget, ENG-062 fibre kit mass split, ENG-070 every interface proved and missing data UNVERIFIED,
ENG-102 frame rating and pack fraction checks."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue  # noqa: E402

from rotorforge_engine import Engine, Policy, RequirementSet  # noqa: E402
from rotorforge_engine.schema import Build, Category, ProofState, Refusal  # noqa: E402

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
