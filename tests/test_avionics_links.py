"""Avionics that pair (package avionics-links): ENG-140 a stack or AIO board that carries its own receiver or video transmitter,
ENG-141 a GPS proved against the flight controller by its interface, ENG-142 closed digital links.

The engine cases run on the synthetic catalogue with the synthetic parts of tests/fixtures/avionics_links/ (README there) and the
synthetic link parts of tests/fixtures/link/. Link budgets are worked by hand in the comments as in tests/test_link_range.py:
FSPL = 20 log10(d / m) + 20 log10(f / Hz) - 147.55, received power = transmit power + both antenna gains - FSPL, and the reach
is the distance where it falls to the sensitivity plus the 20 dB fade margin.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "avionics_links"))
sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "link"))
from synthetic_avionics_parts import (
    CAM_HDZERO,
    CLOSED_HANDSET,
    GOGGLES_HDZERO,
    GPS_CAN,
    GPS_DUAL,
    GPS_NO_INTERFACE,
    MINI_STACK,
    OWN_RX_CRSF,
    OWN_RX_ELRS,
    OWN_VTX_ANALOG,
    OWN_VTX_DIGITAL,
    OWN_VTX_HDZERO,
    board,
    catalogue_with,
    controller,
    put,
)
from synthetic_catalogue import synthetic_catalogue
from synthetic_link_parts import GOGGLES_HIGH_GAIN, RADIO_1W, VTX_1W_STATED_8KM

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.compat.links import (
    CONTROL,
    CONTROL_VIDEO,
    LINK_INTERFACES,
    RF_BACKUP,
    VIDEO,
    carries_video,
    check_link,
    link_proof,
    link_shortfall,
    mission_links,
)
from rotorforge_engine.electrical import gps_port, gps_uart_need, port_kinds
from rotorforge_engine.optimise import enumerate_candidates
from rotorforge_engine.optimise.avionics import _pick, _radio_fits, pick_gps, plan_avionics
from rotorforge_engine.outputs.firmware import betaflight_cli, serialrx_line
from rotorforge_engine.outputs.wiring import Wire, wiring
from rotorforge_engine.physics.link import STATED_LESS_FADE
from rotorforge_engine.schema import (
    AirUnit,
    Build,
    Category,
    ComponentBase,
    Derivation,
    GroundItem,
    Objective,
    Proof,
    ProofState,
    PublisherClass,
    Receiver,
    Refusal,
    Source,
    Stack,
    closed_link_of,
    parse_component,
)
from rotorforge_scrape.adapters.manufacturers.cubepilot import CUBEPILOT
from rotorforge_scrape.adapters.manufacturers.siyi import SIYI

TRAINER = dict(control_system="radio_fpv", prop_size_in=3, wind="calm")  # tests/golden/3_inch_trainer.json: built on the 20x20 stack


def _roles(b: Build) -> dict[str, str]:
    return {p.role: p.component_id for p in b.parts}


def _proofs(b: Build) -> dict[str, Proof]:
    return {p.interface: p for p in b.proofs}


# ----------------------------------------------------------------------------- ENG-140: a board that carries its own receiver or VTX
def test_a_build_on_a_board_with_its_own_receiver_and_vtx_lists_neither_as_a_part():
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL))
    b = Engine(cat, Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(b, Build)
    roles = _roles(b)
    assert roles["stack"] == MINI_STACK and "receiver" not in roles and "vtx" not in roles
    assert roles["camera"] == "RF-CAM-SDIG" and roles["goggles"] == "RF-GOG-SDIG"  # the board's dji transmitter takes the dji camera and goggles
    assert b.selection is not None and b.selection["integrated"] == ["receiver", "vtx"]
    proofs = _proofs(b)
    assert proofs["Receiver to radio handset"].state == ProofState.OK and proofs["Receiver to radio handset"].requirement == "receiver ELRS 2400 MHz"
    assert proofs["Camera to video transmitter"].state == ProofState.OK and proofs["Goggles to video system"].state == ProofState.OK
    stack = next(p for p in b.parts if p.role == "stack")
    assert stack.why is not None and stack.why.endswith("on the board: Synthetic on-board ELRS 2.4 GHz receiver and Synthetic on-board digital video transmitter")
    assert "receiver: the ELRS 2400 MHz receiver on Synthetic F405 mini + 35 A stack (20x20); no separate receiver" in b.warnings
    assert "video transmitter: the dji transmitter on Synthetic F405 mini + 35 A stack (20x20); no separate video transmitter" in b.warnings
    # the parts weigh in the stack and are priced in it: the mass table and the aircraft cost hold the listed parts only
    assert not any("receiver" in m.item or "vtx" in m.item for m in b.mass_table)
    lines = [p.line_usd for p in b.parts if p.bucket == "aircraft"]
    assert all(x is not None for x in lines) and b.cost_aircraft_usd == pytest.approx(sum(x for x in lines if x is not None))
    # the Betaflight CLI reads the output protocol of the receiver on the board (CRSF), through selection['integrated']
    assert "set serialrx_provider = CRSF" in betaflight_cli(b, RequirementSet(**TRAINER), cat)


def test_the_supply_of_the_parts_on_the_board_is_unverified_with_their_draw():
    # the board's own supply feeds its receiver and VTX; the catalogue states their draw (0.3 W and 4 W, in the pack power) and the board's BEC
    # outputs, not which supply feeds them or its rating: the proof says so, UNVERIFIED (rule 5), and a build without parts on the board has none
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL))
    b = Engine(cat, Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(b, Build)
    p = _proofs(b)["Power for the parts on the stack"]
    assert (p.state, p.result) == (ProofState.UNVERIFIED, "Cannot verify")
    assert p.requirement == "Synthetic on-board ELRS 2.4 GHz receiver draws 0.3 W; Synthetic on-board digital video transmitter draws 4 W"
    assert p.chosen == "Synthetic F405 mini + 35 A stack (20x20): BEC outputs 5 V 3 A, 9 V 2 A; the supply of the parts it carries is not in the catalogue"
    assert p.margin == "their draw is in the pack power; check in the board's manual that it powers its own receiver and VTX beside the loads on its BEC outputs"
    unrated = catalogue_with(board(OWN_RX_ELRS.model_copy(update={"power_w": None}), OWN_VTX_DIGITAL))
    quiet = Engine(unrated, Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(quiet, Build) and _proofs(quiet)["Power for the parts on the stack"].requirement.startswith(
        "Synthetic on-board ELRS 2.4 GHz receiver: draw not in the catalogue; ")
    plain = Engine(catalogue_with(), Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(plain, Build) and "Power for the parts on the stack" not in _proofs(plain)
    assert plain.selection is not None and "integrated" not in plain.selection  # a build that takes no part from its board stores the selection it always did


def test_a_stack_candidate_record_gives_its_parts_provenance_field_by_field():
    # ENG-140: an adapter files the board's receiver as a record nested in the stack's; to_component_dict gives every nested field its provenance
    # from the record's source ('receiver.protocol' in field_derivation names its derivation), so the stack passes the sourced gate field by field.
    # The record is the synthetic board's own fields, as an adapter would file them
    st = board(OWN_RX_ELRS)
    src = synthetic_catalogue().sources["src-synthetic-fixture"]

    def bare(d: dict) -> dict:
        return {k: (bare(v) if isinstance(v, dict) else v) for k, v in d.items() if k != "provenance"}

    fields = {k: v for k, v in bare(st.model_dump(mode="json", exclude_none=True)).items()
              if k in ("mass_g", "fc", "esc", "receiver")}
    rec = CandidateRecord(category="stack", brand=st.brand, mpn=st.mpn, name=st.name, fields=fields, source=src,
                          field_derivation={"receiver.band_mhz": Derivation.COMPUTED}, field_derived_from={"receiver.band_mhz": ["synthetic band line"]},
                          field_note={"receiver.band_mhz": "synthetic: how the band was worked out"})
    d = rec.to_component_dict()
    assert d["receiver"]["provenance"]["protocol"] == {"source_id": src.id, "derivation": "stated", "retrieved_at": src.retrieved_at.isoformat()}
    assert d["receiver"]["provenance"]["band_mhz"] == {"source_id": src.id, "derivation": "computed", "retrieved_at": src.retrieved_at.isoformat(),
                                                       "derived_from": ["synthetic band line"], "note": "synthetic: how the band was worked out"}
    assert "id" not in d["receiver"]["provenance"]
    stack = parse_component(d)
    assert isinstance(stack, Stack) and stack.receiver is not None and stack.receiver.protocol == "ELRS"
    assert stack.receiver.provenance["band_mhz"].derived_from == ["synthetic band line"]
    pub = {src.id: PublisherClass.MANUFACTURER}
    assert stack.unsourced_fields(pub) == [] and stack.is_sourced(pub)
    assert stack.fc.unsourced_fields(pub) == [] and stack.esc.unsourced_fields(pub) == []  # the nested FC and ESC records too
    nested = {f"{role}.{f}" for role in ("fc", "esc", "receiver") for f in getattr(stack, role).spec_fields()}
    assert set(stack.unsourced_fields({})) == set(stack.spec_fields()) - {"fc", "esc", "receiver"} | nested  # each nested record field by field (CAT-049)
    assert {"receiver.protocol", "receiver.band_mhz"} <= set(stack.unsourced_fields({}))  # a source no reliable publisher stands behind


def test_a_board_never_holds_the_search_open_for_a_part_no_board_carries():
    # the early catalogue refusal stays when a board carries its own parts but none completes the plan: a camera is no part a board carries, so the
    # refusal and the search's skips are those of the catalogue without the board (the search stops at the first plan, through no motor or pack)
    cameras = tuple(c.id for c in synthetic_catalogue().of(Category.CAMERA))
    req = RequirementSet(control_system="radio_fpv", wind="calm")
    with_board = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL), drop=cameras)
    without = catalogue_with(drop=cameras)
    assert enumerate_candidates(with_board, Policy(), req) == enumerate_candidates(without, Policy(), req)
    cands, skipped = enumerate_candidates(with_board, Policy(), req)
    assert cands == [] and skipped[-1] == "radio_fpv: catalogue has no camera"
    r = Engine(with_board, Policy()).build(req)
    assert isinstance(r, Refusal) and r.constraint == "catalogue" and r.what_to_relax[0] == "add camera to the catalogue"


def test_a_catalogue_without_goggles_builds_and_names_the_video_the_pilots_goggles_must_show():
    # DECISIONS.md section 2: the ground station is not modelled beyond what pairs with the aircraft; with no goggles that show the
    # transmitter's video the build carries the aircraft, its goggles proof is UNVERIFIED and names the video system, and nothing is refused
    goggles = tuple(g.id for g in synthetic_catalogue().of(Category.GOGGLES))
    b = Engine(catalogue_with(drop=goggles), Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(b, Build), getattr(b, "reason", None)
    assert not any(p.role == "goggles" for p in b.parts) and any(p.role == "vtx" for p in b.parts) and any(p.role == "camera" for p in b.parts)
    proof = next(p for p in b.proofs if p.interface == "Goggles to video system")
    assert proof.state == ProofState.UNVERIFIED and "goggles must show" in (proof.margin or "")
    # a board whose own receiver completes the plan keeps the search open: without a separate receiver the build stands on that board
    only_board = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL), drop=OPEN_RX)
    b = Engine(only_board, Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(b, Build) and _roles(b)["stack"] == MINI_STACK and b.selection is not None and "receiver" in b.selection["integrated"]


def test_the_power_of_a_part_on_the_board_is_drawn_from_the_pack():
    # the same selection on a copy of the board whose parts print no draw (0.3 W receiver, 4 W transmitter on the original): the
    # mass is the same, so the hover power differs by the 4.3 W the parts draw
    unpowered = board(OWN_RX_ELRS.model_copy(update={"power_w": None}), OWN_VTX_DIGITAL.model_copy(update={"power_w": None}), new_id="RF-STK-SNODRAW")
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL), unpowered)
    eng = Engine(cat, Policy())
    with_draw = eng.build(RequirementSet(**TRAINER))
    assert isinstance(with_draw, Build) and _roles(with_draw)["stack"] == MINI_STACK
    without = eng.reevaluate(with_draw, {"stack": "RF-STK-SNODRAW"})
    assert isinstance(without, Build) and without.performance.auw_g == pytest.approx(with_draw.performance.auw_g)
    assert with_draw.performance.hover_power_w - without.performance.hover_power_w == pytest.approx(4.3, abs=1e-6)


def test_a_board_whose_receiver_speaks_another_protocol_still_gets_a_separate_one():
    # the synthetic handsets speak ELRS; the board's CRSF receiver binds to none of them, so it is no receiver the plan needs
    b = Engine(catalogue_with(board(OWN_RX_CRSF, OWN_VTX_DIGITAL)), Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(b, Build)
    roles = _roles(b)
    assert roles["receiver"] == "RF-RX-SELRS24" and "vtx" not in roles and b.selection is not None and b.selection["integrated"] == ["vtx"]
    assert _proofs(b)["Receiver to radio handset"].requirement == "receiver ELRS 2400 MHz"


def test_a_board_whose_vtx_is_of_another_video_system_gets_the_one_the_request_takes():
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_ANALOG))
    best = Engine(cat, Policy()).build(RequirementSet(**TRAINER))  # best-reliable takes the complete digital set (ENG-081)
    assert isinstance(best, Build) and _roles(best)["vtx"] == "RF-VTX-SDIG" and best.selection is not None and best.selection["integrated"] == ["receiver"]
    analog = Engine(cat, Policy()).build(RequirementSet(**TRAINER, video_system="analog"))
    assert isinstance(analog, Build)
    roles = _roles(analog)
    assert "vtx" not in roles and roles["camera"] == "RF-CAM-SAN19" and roles["antenna"] == "RF-ANT-SMMCX"  # an antenna for the board's MMCX fitting
    assert analog.selection is not None and analog.selection["integrated"] == ["receiver", "vtx"]
    proofs = _proofs(analog)
    assert proofs["Antenna to video transmitter"].state == ProofState.OK and proofs["Antenna to video transmitter"].chosen == "VTX MMCX"
    assert proofs["Camera to video transmitter"].state == ProofState.OK


def test_a_board_vtx_whose_video_nothing_in_the_catalogue_shows_gets_a_separate_one():
    # the board's HDZero transmitter and no HDZero camera or goggles in the catalogue: like a board receiver no handset binds to, it is no transmitter
    # the plan can use, so a digital or auto request keeps the board (its ELRS receiver in use) with the separate DJI set. Taking it made the plan miss
    # its camera, and the search dropped every candidate on the board for the separate F405 and ESC
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_HDZERO))
    note = ("video transmitter: the hdzero transmitter on Synthetic F405 mini + 35 A stack (20x20) is not used: the catalogue has no hdzero camera and no "
            "goggles that show hdzero video")
    for video in ("digital", "auto"):
        req = RequirementSet(**TRAINER, video_system=video)
        plan = plan_avionics(cat, req, Policy(), 4, False, stack=cat.get(MINI_STACK))
        assert not plan.missing and plan.integrated == ["receiver"] and plan.aircraft["vtx"].id == "RF-VTX-SDIG" and note in plan.notes, video
        b = Engine(cat, Policy()).build(req)
        assert isinstance(b, Build) and _roles(b)["stack"] == MINI_STACK and _roles(b)["vtx"] == "RF-VTX-SDIG" and _roles(b)["camera"] == "RF-CAM-SDIG", video
        assert b.selection is not None and b.selection["integrated"] == ["receiver"] and note in b.warnings, video
    # an analog request never takes a digital transmitter, so the note does not name the board's
    analog = plan_avionics(cat, RequirementSet(**TRAINER, video_system="analog"), Policy(), 4, False, stack=cat.get(MINI_STACK))
    assert analog.aircraft["vtx"].id == "RF-VTX-SAN16" and note not in analog.notes
    # a camera of its system is not enough: without goggles that show it the board's transmitter is still passed over
    camera_only = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_HDZERO), CAM_HDZERO)
    plan = plan_avionics(camera_only, RequirementSet(**TRAINER, video_system="digital"), Policy(), 4, False, stack=camera_only.get(MINI_STACK))
    assert plan.integrated == ["receiver"] and plan.aircraft["vtx"].id == "RF-VTX-SDIG" and (
        "video transmitter: the hdzero transmitter on Synthetic F405 mini + 35 A stack (20x20) is not used: the catalogue has no goggles that show "
        "hdzero video") in plan.notes
    # with an HDZero camera and goggles in the catalogue the board's transmitter serves, as any complete video system does
    complete = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_HDZERO), CAM_HDZERO, GOGGLES_HDZERO)
    b = Engine(complete, Policy()).build(RequirementSet(**TRAINER, video_system="digital"))
    assert isinstance(b, Build) and _roles(b)["stack"] == MINI_STACK and "vtx" not in _roles(b)
    assert (_roles(b)["camera"], _roles(b)["goggles"]) == (CAM_HDZERO.id, GOGGLES_HDZERO.id) and b.selection is not None and b.selection["integrated"] == ["receiver", "vtx"]
    assert _proofs(b)["Camera to video transmitter"].state == ProofState.OK and _proofs(b)["Goggles to video system"].state == ProofState.OK


def test_the_link_check_reads_the_board_receivers_own_figures():
    # control: the 1 W handset (30 dBm, 2 dBi) into the board's receiver (-105 dBm, 0 dBi) at 2.4 GHz with the 20 dB fade margin:
    # allowed 30 + 2 + 0 + 105 - 20 = 117 dB; d = 10^((117 - 187.60 + 147.55) / 20) = 10^(76.95 / 20) = 7.04 km.
    # At 2 km: FSPL = 66.02 + 187.60 - 147.55 = 106.07 dB; P_rx = 32 - 106.07 = -74.07 dBm against -85 dBm: +10.9 dB
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL), RADIO_1W, drop=("RF-RAD-SELRS", "RF-RAD-SELRS24"))
    b = Engine(cat, Policy()).build(RequirementSet(**TRAINER, range_km=2))
    assert isinstance(b, Build) and "receiver" not in _roles(b) and _roles(b)["radio"] == RADIO_1W.id
    control = _proofs(b)[CONTROL]
    assert control.state == ProofState.OK and control.margin is not None
    assert control.margin.startswith("reaches 7.04 km against 2 km needed (link budget with the 20 dB fade margin); +10.9 dB at 2 km")
    assert "Synthetic on-board ELRS 2.4 GHz receiver: sensitivity -105 dBm at synthetic 250 Hz, antenna 0 dBi; 2400 MHz" in control.chosen
    video = _proofs(b)[VIDEO]  # the board's transmitter: 500 mW (27.0 dBm) with its 2 dBi antenna; the goggles print no sensitivity
    assert video.state == ProofState.UNVERIFIED and video.chosen.startswith("Synthetic on-board digital video transmitter: 500 mW (27.0 dBm), antenna 2 dBi")


def test_a_part_on_the_board_is_sourced_field_by_field():
    st = board(OWN_RX_ELRS, OWN_VTX_DIGITAL)
    assert st.receiver is not None
    pub = synthetic_catalogue().publisher_of
    assert st.is_sourced(pub) and st.unsourced_fields(pub) == []
    st.receiver.provenance.pop("protocol")  # the board maker's page read without the receiver's protocol provenance
    assert st.unsourced_fields(pub) == ["receiver.protocol"] and not st.is_sourced(pub)
    cat = catalogue_with(st)
    assert MINI_STACK not in {s.id for s in cat.of(Category.STACK)}  # never offered to a build


def test_a_swap_to_a_stack_without_the_part_is_refused_and_no_swap_keeps_the_board():
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL))
    eng = Engine(cat, Policy())
    b = eng.build(RequirementSet(**TRAINER))
    assert isinstance(b, Build)
    again = eng.reevaluate(b, {})
    assert isinstance(again, Build) and again.selection is not None and again.selection["integrated"] == ["receiver", "vtx"]
    assert _roles(again) == _roles(b)
    put(cat, board(new_id="RF-STK-SPLAIN35"))  # a copy of the stack with nothing on the board
    cat.rebuild_summaries()
    r = eng.reevaluate(b, {"stack": "RF-STK-SPLAIN35"})
    assert isinstance(r, Refusal)
    assert "compatibility: Receiver on the stack" in r.reason and "compatibility: Video transmitter on the stack" in r.reason
    assert r.what_to_relax[0] == "swap back or choose another part for: stack"


def test_the_parts_on_the_board_are_never_silently_counted_as_uart_needs():
    # a part on the board may sit on the board's SPI bus or on a UART its maker wires inside and may leave out of the printed count; the catalogue
    # gives neither, so it counts only as far as the ports allow (rule 5). The board's 6 UARTs leave a port for each: OK, the reason in the margin
    b = Engine(catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL)), Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(b, Build) and b.selection is not None and b.selection["integrated"] == ["receiver", "vtx"]
    ports = _proofs(b)["Serial ports"]
    assert (ports.state, ports.result) == (ProofState.OK, "Enough ports")
    assert ports.requirement == "no UART needed, up to 2 more (receiver on the board, digital video on the board)"
    assert ports.margin == ("6 spare; 2 are left for the receiver on the board and the digital video on the board should each take a UART (which port a "
                            "part on the board uses is not in the catalogue)")
    # one printed UART, taken by the UART GPS: should the board's receiver take a UART none is left, which the catalogue cannot settle, so the proof
    # is UNVERIFIED and the build stands (counting it refused this build as 'compatibility: Serial ports')
    one = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_ANALOG, fc={"uarts": 1}))
    eng = Engine(one, Policy())
    gps = eng.build(RequirementSet(**TRAINER, video_system="analog", needs_gps=True))
    assert isinstance(gps, Build) and gps.selection is not None and gps.selection["integrated"] == ["receiver", "vtx"] and _roles(gps)["gps"] == "RF-GPS-SM10"
    ports = _proofs(gps)["Serial ports"]
    assert (ports.state, ports.result) == (ProofState.UNVERIFIED, "Cannot verify")
    assert ports.requirement == "1 UARTs needed (GPS), up to 1 more (receiver on the board)"
    assert ports.margin == "which port a part on the board uses is not in the catalogue: should the receiver on the board take a UART, no port is left"
    # a separate receiver is wired to a printed UART and counts: with the GPS it needs two of the board's one, refused
    separate = eng.reevaluate(gps, {"receiver": "RF-RX-SELRS24"})
    assert isinstance(separate, Refusal) and separate.constraint == "compatibility: Serial ports"


def test_only_a_board_completes_the_plan_so_no_candidate_lacks_its_part():
    # the catalogue's only receiver is the board's: every candidate stands on that board with its receiver in use, never on another stack or an
    # ESC and controller without a receiver (the per-option plan guard of the search), whatever the size and the objective
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL), drop=OPEN_RX)
    for size in (3, 5):
        for objective in ("best_reliable", "cheap"):
            req = RequirementSet(control_system="radio_fpv", prop_size_in=size, wind="calm", objective=objective)
            cands, _skipped = enumerate_candidates(cat, Policy(), req)
            assert cands and all(c.sel.stack is not None and c.sel.stack.id == MINI_STACK and "receiver" in c.sel.integrated_parts() for c in cands), (size, objective)
            b = Engine(cat, Policy()).build(req)
            assert isinstance(b, Build) and _roles(b)["stack"] == MINI_STACK and "receiver" not in _roles(b), (size, objective)
            assert b.selection is not None and "receiver" in b.selection["integrated"] and "Receiver to radio handset" in _proofs(b)


def test_a_separate_receiver_swapped_in_takes_the_board_receivers_place():
    # a swap that fits a separate receiver to a build that took the board's: the board's receiver is out of use, so its draw leaves the pack power,
    # the power proof and the stack's line name the board's VTX alone, and the serial ports proof counts the separate receiver. A copy of the board
    # whose receiver draws 50 W (0.3 W on the original) gives the same hover power once the separate receiver serves
    hungry = board(OWN_RX_ELRS.model_copy(update={"power_w": 50.0}), OWN_VTX_DIGITAL, new_id="RF-STK-SHUNGRY")
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL), hungry)
    eng = Engine(cat, Policy())
    b = eng.build(RequirementSet(**TRAINER))
    assert isinstance(b, Build) and _roles(b)["stack"] == MINI_STACK and b.selection is not None and b.selection["integrated"] == ["receiver", "vtx"]
    on_board = eng.reevaluate(b, {"stack": "RF-STK-SHUNGRY"})  # the hungry board's receiver in use: its 50 W against 0.3 W
    swapped = eng.reevaluate(b, {"receiver": "RF-RX-SELRS24"})
    on_hungry = eng.reevaluate(b, {"receiver": "RF-RX-SELRS24", "stack": "RF-STK-SHUNGRY"})
    assert isinstance(on_board, Build) and isinstance(swapped, Build) and isinstance(on_hungry, Build)
    assert on_board.performance.hover_power_w - b.performance.hover_power_w == pytest.approx(49.7, abs=1e-6)
    assert on_hungry.performance.hover_power_w == pytest.approx(swapped.performance.hover_power_w)
    for x in (swapped, on_hungry):
        assert _roles(x)["receiver"] == "RF-RX-SELRS24"
        assert _proofs(x)["Power for the parts on the stack"].requirement == "Synthetic on-board digital video transmitter draws 4 W"
        stack = next(p for p in x.parts if p.role == "stack")
        assert stack.why is not None and stack.why.endswith("; on the board: Synthetic on-board digital video transmitter")
        assert _proofs(x)["Serial ports"].requirement == "1 UARTs needed (receiver), up to 1 more (digital video on the board)"


# ----------------------------------------------------------------------------- ENG-141: a GPS proved against the controller by its interface
FIVE_GPS = dict(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap", needs_gps=True)  # a separate F405, analog video


def _gps_row(b: Build, cat) -> Wire:
    return next(w for w in wiring(b, RequirementSet(**FIVE_GPS), Policy(), cat) if w.to == "GPS/compass")


def test_the_gps_port_rule():
    bf, ap = "betaflight", "ardupilot"
    assert port_kinds("UART / I2C") == ["UART", "I2C"] and port_kinds("DroneCAN") == ["CAN"] and port_kinds("TTL serial") == ["UART"] and port_kinds(None) == []
    assert gps_port("UART", 6, None, bf) == ("UART", "ok", "a UART, counted in the serial ports proof")
    assert gps_port("UART", 0, None, bf) == ("UART", "fail", "the controller states no UART")
    assert gps_port("CAN", 6, 0, ap) == ("CAN", "fail", "the controller states no CAN port")
    assert gps_port("CAN", 6, None, ap) == ("CAN", "unverified", "the controller's CAN port count is not in the catalogue")
    assert gps_port("CAN", 6, 2, ap) == ("CAN", "ok", "CAN bus: the controller states 2 CAN ports and ArduPilot drives a CAN GPS")
    assert gps_port("CAN", 6, 1, "px4") == ("CAN", "ok", "CAN bus: the controller states 1 CAN port and PX4 drives a CAN GPS")
    # a CAN port needs a firmware that drives a GPS on it: Betaflight has no CAN driver whatever the controller states; a firmware the table does
    # not name (INAV) or none in the catalogue cannot settle it
    assert gps_port("CAN", 6, 2, bf) == ("CAN", "fail", "Betaflight has no CAN driver for a GPS")
    assert gps_port("CAN", 6, 2, "inav") == ("CAN", "unverified", "the controller states 2 CAN ports, but whether INAV drives a GPS on a CAN port is not settled")
    assert gps_port("CAN", 6, 2, None) == ("CAN", "unverified", "the controller states 2 CAN ports, but the build's firmware is not in the catalogue")
    # a GPS that offers both takes the CAN port when the controller states one and the firmware drives it, else the UART
    assert gps_port("UART/CAN", 6, 1, ap)[:2] == ("CAN", "ok") and gps_port("UART/CAN", 6, None, ap)[:2] == ("UART", "ok")
    assert gps_port("UART/CAN", 6, 1, bf)[:2] == ("UART", "ok")
    # no UART and the CAN count absent: the CAN port may fit, so UNVERIFIED with both reasons, never a FAIL from the UART alone; FAIL when both
    # are refuted, and a tie names both ports
    assert gps_port("UART / CAN", 0, None, ap) == ("CAN", "unverified", "UART: the controller states no UART; CAN: the controller's CAN port count is not in the catalogue")
    assert gps_port("UART / CAN", 0, 0, ap) == ("UART or CAN", "fail", "UART: the controller states no UART; CAN: the controller states no CAN port")
    assert gps_port("UART / CAN", None, None, ap)[:2] == ("UART or CAN", "unverified")
    assert gps_port(None, 6, 1, ap) == (None, "unverified", "the GPS interface is not in the catalogue")
    assert gps_port("I2C", 6, 1, ap) == ("I2C", "unverified", "the controller schema carries no I2C port count")
    # what the serial ports proof counts: a UART need, a possible one with the reason, or none
    assert gps_uart_need("UART", 6, None, bf) == ("yes", "") and gps_uart_need("UART/CAN", 6, 1, bf) == ("yes", "")  # Betaflight runs it on the UART
    assert gps_uart_need("CAN", 6, 1, ap) == ("no", "") and gps_uart_need("UART/CAN", 6, 1, ap) == ("no", "") and gps_uart_need("I2C", 6, 1, ap) == ("no", "")
    assert gps_uart_need("UART/CAN", 6, None, ap) == ("maybe", "the GPS may take a CAN port instead (the controller's CAN port count is not in the catalogue)")
    assert gps_uart_need(None, 6, None, bf) == ("maybe", "the GPS interface is not in the catalogue")


def test_pick_gps_ranks_by_the_gps_proofs_own_rule():
    # the CAN unit is listed under the M10, so the cheap objective takes it wherever the proof would pass it: on ArduPilot with a CAN port, never on
    # Betaflight, which has no CAN driver (the M10 takes a UART there)
    cat = catalogue_with()
    put(cat, GPS_CAN, price_usd=10.0)
    cat.rebuild_summaries()
    on_can = controller("RF-FC-SF405", can_ports=1)
    assert pick_gps(cat, Policy(), on_can, Objective.CHEAP, "ardupilot").id == GPS_CAN.id
    assert pick_gps(cat, Policy(), on_can, Objective.CHEAP, "betaflight").id == "RF-GPS-SM10"
    # a controller with no UART whose CAN count is absent: the UART and CAN unit may fit (UNVERIFIED), the M10 cannot (FAIL), so the dual unit ranks first
    dual = catalogue_with(GPS_DUAL)
    no_uart = controller("RF-FC-SF405", uarts=0)
    assert pick_gps(dual, Policy(), no_uart, Objective.CHEAP, "ardupilot").id == GPS_DUAL.id
    assert pick_gps(dual, Policy(), no_uart, Objective.BEST_RELIABLE, "ardupilot").id == GPS_DUAL.id


def test_a_uart_gps_passes_and_is_wired_to_a_uart():
    # the F405 states no CAN port. The CAN unit is listed under the M10's 22.50 USD, so the cheap objective alone takes it (the avionics plan does):
    # only the per-candidate pick by the controller's ports (pick_gps) keeps the UART unit, and its note says why
    cat = catalogue_with(GPS_NO_INTERFACE, controller("RF-FC-SF405", can_ports=0))
    put(cat, GPS_CAN, price_usd=10.0)
    cat.rebuild_summaries()
    assert cat.unit_price(GPS_CAN.id) < cat.unit_price("RF-GPS-SM10") and plan_avionics(cat, RequirementSet(**FIVE_GPS), Policy(), 4, False).aircraft["gps"].id == GPS_CAN.id
    b = Engine(cat, Policy()).build(RequirementSet(**FIVE_GPS))
    assert isinstance(b, Build) and _roles(b)["gps"] == "RF-GPS-SM10" and _roles(b)["flight_controller"] == "RF-FC-SF405"
    assert ("GPS: Synthetic M10 GPS + compass, whose interface (UART) takes a UART port on Synthetic F405 (Betaflight/INAV): a UART, counted in the serial "
            "ports proof") in b.warnings
    gps = _proofs(b)["GPS to flight controller"]
    assert (gps.state, gps.result, gps.margin) == (ProofState.OK, "On a UART port", "a UART, counted in the serial ports proof")
    assert gps.chosen == "Synthetic F405 (Betaflight/INAV): 6 UARTs, 0 CAN ports, firmware Betaflight"
    assert _proofs(b)["Serial ports"].requirement == "2 UARTs needed (receiver, GPS)"
    row = _gps_row(b, cat)
    assert (row.frm, row.carries) == ("Flight controller UART + I2C", "NMEA/UBX + I2C compass")


def test_a_can_gps_needs_a_can_port_and_a_firmware_that_drives_it():
    # no CAN port on the controller: refused
    cat = catalogue_with(GPS_CAN, controller("RF-FC-SF405", can_ports=0))
    eng = Engine(cat, Policy())
    b = eng.build(RequirementSet(**FIVE_GPS))
    assert isinstance(b, Build)
    r = eng.reevaluate(b, {"gps": GPS_CAN.id})
    assert isinstance(r, Refusal) and r.constraint == "compatibility: GPS to flight controller"
    assert r.reason == "the swapped parts do not meet: compatibility: GPS to flight controller"
    # a CAN port on a Betaflight build: Betaflight has no CAN driver, so the CAN unit is still refused and never picked (the M10 takes a UART)
    cat1 = catalogue_with(GPS_CAN, controller("RF-FC-SF405", can_ports=1))
    eng1 = Engine(cat1, Policy())
    b1 = eng1.build(RequirementSet(**FIVE_GPS))
    assert isinstance(b1, Build) and b1.firmware == "betaflight" and _roles(b1)["gps"] == "RF-GPS-SM10" and _roles(b1)["flight_controller"] == "RF-FC-SF405"
    r1 = eng1.reevaluate(b1, {"gps": GPS_CAN.id})
    assert isinstance(r1, Refusal) and r1.constraint == "compatibility: GPS to flight controller"
    # an ArduPilot build on a controller that states CAN ports: the CAN unit passes, takes no UART and is wired to the CAN port
    auto = RequirementSet(**AUTO, needs_gps=True)
    cat2 = catalogue_with(GPS_CAN, controller("RF-FC-SH743", can_ports=2), controller("RF-FC-SPIX6C", can_ports=2))
    eng2 = Engine(cat2, Policy())
    b2 = eng2.build(auto)
    assert isinstance(b2, Build) and b2.firmware == "ardupilot" and _roles(b2)["flight_controller"] == "RF-FC-SH743"
    on_can = eng2.reevaluate(b2, {"gps": GPS_CAN.id})
    assert isinstance(on_can, Build)
    gps = _proofs(on_can)["GPS to flight controller"]
    assert (gps.state, gps.result, gps.margin) == (ProofState.OK, "On a CAN port", "CAN bus: the controller states 2 CAN ports and ArduPilot drives a CAN GPS")
    assert gps.chosen == "Synthetic H743 (Betaflight/INAV/ArduPilot): 7 UARTs, 2 CAN ports, firmware ArduPilot"
    assert "GPS" not in _proofs(on_can)["Serial ports"].requirement  # a CAN GPS takes no UART
    row = next(w for w in wiring(on_can, auto, Policy(), cat2) if w.to == "GPS/compass")
    assert (row.frm, row.carries) == ("Flight controller CAN port", "CAN bus") and row.note.endswith("; enable the ArduPilot CAN driver for the GPS")
    # a controller whose CAN count is not in the catalogue cannot settle it on ArduPilot either way
    plain = catalogue_with(GPS_CAN, drop=("RF-GPS-SM10",))
    unknown = Engine(plain, Policy()).build(auto)
    assert isinstance(unknown, Build) and _roles(unknown)["gps"] == GPS_CAN.id
    gps = _proofs(unknown)["GPS to flight controller"]
    assert (gps.state, gps.margin) == (ProofState.UNVERIFIED, "the controller's CAN port count is not in the catalogue")
    row = next(w for w in wiring(unknown, auto, Policy(), plain) if w.to == "GPS/compass")
    assert "the port is not proved (the controller's CAN port count is not in the catalogue)" in row.note


def _blind_catalogue() -> Catalogue:
    """The synthetic catalogue whose flight controllers list no firmware and state 2 CAN ports, without its stacks (whose controllers list
    theirs) and with the CAN GPS the only GPS."""
    base = synthetic_catalogue()
    blind = [controller(f.id, firmware_support=[], can_ports=2) for f in base.of(Category.FLIGHT_CONTROLLER)]
    return catalogue_with(GPS_CAN, *blind, drop=tuple(c.id for c in base.of(Category.STACK)) + tuple(g.id for g in base.of(Category.GPS)))


def test_a_controller_that_lists_no_firmware_gives_one_firmware_to_the_proofs_the_wiring_and_the_build():
    # the build's firmware is the mission's when its controller lists none (ArduPilot for an autonomous mission, Betaflight for a radio_fpv quad), and
    # the GPS proof, the GPS pick and the wiring read that same firmware: whether the controller runs it is not in the catalogue, so a CAN port it
    # would drive is UNVERIFIED with that reason, never 'firmware n/a' beside ArduPilot outputs
    assert gps_port("CAN", 6, 2, "ardupilot", listed=False) == ("CAN", "unverified", ("the controller states 2 CAN ports and ArduPilot drives a CAN GPS, "
                                                                 "but the controller lists no firmware, so whether it runs ArduPilot is not in the catalogue"))
    assert gps_port("CAN", 6, 2, "betaflight", listed=False)[1:] == ("fail", "Betaflight has no CAN driver for a GPS")
    assert gps_uart_need("UART/CAN", 6, 2, "ardupilot", listed=False)[0] == "maybe"
    cat = _blind_catalogue()
    auto = RequirementSet(**AUTO, needs_gps=True)
    b = Engine(cat, Policy()).build(auto)
    assert isinstance(b, Build) and b.firmware == "ardupilot" and _roles(b)["gps"] == GPS_CAN.id
    gps = _proofs(b)["GPS to flight controller"]
    assert (gps.state, gps.result) == (ProofState.UNVERIFIED, "Cannot verify") and gps.chosen.endswith(", firmware ArduPilot (the controller lists none)")
    assert gps.margin == ("the controller states 2 CAN ports and ArduPilot drives a CAN GPS, but the controller lists no firmware, so whether it runs "
                          "ArduPilot is not in the catalogue")
    row = next(w for w in wiring(b, auto, Policy(), cat) if w.to == "GPS/compass")
    assert row.frm == "Flight controller CAN port" and row.note.endswith("; enable the ArduPilot CAN driver for the GPS") and "n/a" not in row.note
    assert f"the port is not proved ({gps.margin})" in row.note
    # the per-candidate GPS pick reads the same rule: on these controllers the UART unit is proved and the CAN one is not, so a cheap build takes the
    # UART unit although the CAN one is listed under it, and says why
    base = synthetic_catalogue()
    cheap_can = catalogue_with(*[controller(f.id, firmware_support=[], can_ports=2) for f in base.of(Category.FLIGHT_CONTROLLER)],
                               drop=tuple(c.id for c in base.of(Category.STACK)))
    put(cheap_can, GPS_CAN, price_usd=10.0)
    cheap_can.rebuild_summaries()
    cheap = Engine(cheap_can, Policy()).build(RequirementSet(**AUTO, needs_gps=True, objective="cheap"))
    assert isinstance(cheap, Build) and _roles(cheap)["gps"] == "RF-GPS-SM10" and any(w.startswith("GPS: Synthetic M10 GPS + compass, whose interface (UART)")
                                                                                       for w in cheap.warnings)
    # a radio_fpv quad on such a controller flies Betaflight, which drives no CAN GPS: with a UART unit in the catalogue the pick takes it
    fpv = RequirementSet(**FIVE_GPS, layout="quad")
    with_uart = _blind_catalogue()
    put(with_uart, synthetic_catalogue().get("RF-GPS-SM10"))
    with_uart.rebuild_summaries()
    quad = Engine(with_uart, Policy()).build(fpv)
    assert isinstance(quad, Build) and quad.firmware == "betaflight" and _roles(quad)["gps"] == "RF-GPS-SM10"
    assert _proofs(quad)["GPS to flight controller"].chosen.endswith(", firmware Betaflight (the controller lists none)")


def test_a_can_gps_refused_on_betaflight_names_the_firmware_and_what_to_relax():
    # DECISIONS 2 gives a radio_fpv quad Betaflight, which has no CAN driver: with only a CAN GPS in the catalogue a quad-pinned 5-inch request is
    # refused, though the H743 states 2 CAN ports and lists ArduPilot (flying ArduPilot on a training quad is an owner's decision, not the
    # engine's). The refusal carries the proof's figures, names the firmware the user cannot set, and says what the user can change
    cat = catalogue_with(GPS_CAN, controller("RF-FC-SH743", can_ports=2), drop=("RF-GPS-SM10",))
    r = Engine(cat, Policy()).build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", needs_gps=True, layout="quad"))
    assert isinstance(r, Refusal) and r.constraint == "compatibility: GPS to flight controller"
    assert r.asked == "GPS to flight controller: Synthetic CAN GPS + compass: interface CAN"
    assert ", firmware Betaflight: No CAN driver (Betaflight has no CAN driver for a GPS)" in r.possible
    assert r.what_to_relax[:3] == ["compatibility: GPS to flight controller",
                                   "add a GPS on a UART to the catalogue (Betaflight, the firmware this radio_fpv quad flies, has no CAN driver for a GPS)",
                                   "needs_gps"]
    assert "layout (pinned to quad)" in r.what_to_relax  # a hexa flies ArduPilot, which drives it
    hexa = Engine(cat, Policy()).build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", needs_gps=True))
    assert isinstance(hexa, Build) and (hexa.layout, hexa.firmware) == ("hexa", "ardupilot")


def test_a_gps_without_an_interface_is_unverified_and_never_silently_counted():
    cat = catalogue_with(GPS_NO_INTERFACE, controller("RF-FC-SF405", new_id="RF-FC-SF405U1", uarts=1))
    eng = Engine(cat, Policy())
    b = eng.build(RequirementSet(**FIVE_GPS))
    assert isinstance(b, Build) and _roles(b)["gps"] == "RF-GPS-SM10"
    plain = eng.reevaluate(b, {"gps": GPS_NO_INTERFACE.id})
    assert isinstance(plain, Build)
    gps = _proofs(plain)["GPS to flight controller"]
    assert (gps.state, gps.result, gps.margin) == (ProofState.UNVERIFIED, "Cannot verify", "the GPS interface is not in the catalogue")
    ports = _proofs(plain)["Serial ports"]  # six UARTs, one needed: a port is left whatever the GPS takes
    assert ports.state == ProofState.OK and ports.requirement == "1 UARTs needed (receiver), up to 1 more (GPS)"
    assert ports.margin == "5 spare; one is left for the GPS should it take a UART (the GPS interface is not in the catalogue)"
    row = _gps_row(plain, cat)
    assert (row.frm, row.carries) == ("Flight controller", "GPS interface n/a") and "the port is not proved (the GPS interface is not in the catalogue)" in row.note
    tight = eng.reevaluate(b, {"gps": GPS_NO_INTERFACE.id, "flight_controller": "RF-FC-SF405U1"})  # one UART, taken by the receiver
    assert isinstance(tight, Build)
    ports = _proofs(tight)["Serial ports"]
    assert (ports.state, ports.margin) == (ProofState.UNVERIFIED, "the GPS interface is not in the catalogue: should the GPS take a UART, no port is left")
    full = eng.reevaluate(b, {"flight_controller": "RF-FC-SF405U1"})  # the UART GPS on the same board: two needed, one there
    assert isinstance(full, Refusal) and full.constraint == "compatibility: Serial ports"
    # the note when the pick replaces the plan's GPS follows the proof's verdict: the cheap CAN unit is refuted on this controller (no CAN port, and
    # Betaflight), the GPS without an interface is the best left, and the note says its port cannot be settled, never that a port takes it
    refuted = catalogue_with(GPS_NO_INTERFACE, controller("RF-FC-SF405", can_ports=0), drop=("RF-GPS-SM10",))
    put(refuted, GPS_CAN, price_usd=1.0)
    refuted.rebuild_summaries()
    unsettled = Engine(refuted, Policy()).build(RequirementSet(**FIVE_GPS))
    assert isinstance(unsettled, Build) and _roles(unsettled)["gps"] == GPS_NO_INTERFACE.id
    assert [w for w in unsettled.warnings if w.startswith("GPS:")] == [
        ("GPS: Synthetic GPS without a published interface; no GPS in the catalogue is proved to take a port of Synthetic F405 (Betaflight/INAV), and this "
         "one's port cannot be settled: the GPS interface is not in the catalogue")]
    assert _proofs(unsettled)["GPS to flight controller"].state == ProofState.UNVERIFIED


# ----------------------------------------------------------------------------- ENG-142: closed digital links
FX = Path(__file__).resolve().parents[1] / "tests_scrape" / "fixtures"  # the saved pages (tests_scrape/fixtures/README.md)
SIYI_PAGES = {  # category -> (spec page URL, saved excerpt, page title)
    "radio": ("https://siyi.biz/en/product/hand-gcs/mk32/spec/", "spec_mk32_excerpt.html", "MK32 - Specifications"),
    "receiver": ("https://siyi.biz/en/product/image-digital-link/hm30/spec/", "spec_hm30_excerpt.html", "HM30 - Specifications"),
    "camera": ("https://siyi.biz/en/product/accessories/r1m-fpv-hd-camera/spec/", "spec_r1m-fpv-hd-camera_excerpt.html", "R1M FPV HD Camera - Specs - SIYI"),
}
HERELINK = "https://docs.cubepilot.org/herelink/herelink-overview"
OPEN_RX, OPEN_RADIOS = ("RF-RX-SELRS24", "RF-RX-SELRS915"), ("RF-RAD-SELRS", "RF-RAD-SELRS24")  # the synthetic ELRS parts
SEVEN = dict(control_system="radio_fpv", prop_size_in=7, wind="calm")
FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
FIBRE_NEAR = dict(FIBRE, range_km=1, fibre_length_km=1)  # a point the SIYI closed link reaches with the 20 dB fade margin
AUTO = dict(control_system="autonomous_onboard", endurance_min=15, range_km=1, wind="calm")


def _capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type="text/html", sha256="0" * 64, path="/tmp/saved.html")


def siyi_parts() -> dict[str, tuple[Source, ComponentBase]]:
    """The MK32 (radio), the HM30 (its air unit) and the R1M (camera) as the SIYI adapter files them from the saved pages."""
    out = {}
    for category, (url, name, title) in SIYI_PAGES.items():
        rec = SIYI.parse_specs(_capture(url), (FX / "siyi.biz" / name).read_bytes(), category, SIYI.mpn_of(title) or "", title)
        out[category] = (rec.source, parse_component(rec.to_component_dict()))
    return out


def herelink_parts() -> dict[str, tuple[Source, ComponentBase]]:
    """The Herelink 1.0 and 1.1 controllers and air units as the CubePilot adapter files them from the saved overview page."""
    recs = CUBEPILOT.parse_many(_capture(HERELINK), (FX / "docs.cubepilot.org" / "herelink-overview_excerpt.html").read_bytes(), "radio", "HERELINK")
    return {r.mpn: (r.source, parse_component(r.to_component_dict())) for r in recs}


def with_saved(parts: list[tuple[Source, ComponentBase]], drop: tuple[str, ...] = ()) -> Catalogue:
    """The synthetic catalogue without `drop`, with the parts read from the saved pages and their sources (unpriced: no listing was read)."""
    cat = catalogue_with(drop=drop)
    for src, c in parts:
        cat.add_source(src)
        cat.add_component(c)
    cat.rebuild_summaries()
    return cat


def _links(b: Build) -> dict[str, Proof]:
    return {p.interface: p for p in b.proofs if p.interface in LINK_INTERFACES}


def test_the_saved_siyi_pages_fly_one_closed_link_for_control_and_video():
    parts = siyi_parts()
    (_, radio), (_, air), (_, cam) = parts["radio"], parts["receiver"], parts["camera"]
    cat = with_saved(list(parts.values()), drop=OPEN_RX)
    b = Engine(cat, Policy()).build(RequirementSet(**SEVEN, range_km=1))
    assert isinstance(b, Build)
    roles = _roles(b)
    assert (roles["receiver"], roles["radio"], roles["camera"]) == (air.id, radio.id, cam.id)  # the HM30 air unit takes the R1M's Ethernet video
    assert not {"vtx", "antenna", "goggles"} & set(roles)  # the link carries the video to the MK32: no separate transmitter
    proofs = _proofs(b)
    pairing = proofs["Receiver to radio handset"]
    assert (pairing.state, pairing.result, pairing.requirement, pairing.chosen) == (
        ProofState.OK, "Same closed link", "air unit of the closed link SIYI HM30", "handset of the closed link SIYI HM30")
    camera = proofs["Camera to air unit"]
    assert (camera.state, camera.requirement, camera.chosen) == (ProofState.OK, "camera output Ethernet", "SIYI HM30 takes Ethernet")
    # no goggles or monitor: the MK32's own screen shows the video, as its page prints it ('Monitor Size: 7-inch')
    screen = proofs["Handset screen"]
    assert (screen.state, screen.result, screen.requirement, screen.chosen, screen.margin) == (
        ProofState.OK, "Handset shows the video", "the closed link SIYI HM30 carries the camera's video to SIYI MK32", "SIYI MK32: 7 in screen",
        "no goggles or monitor: the handset's screen is the ground station's display")
    # one link for control and video; the maker states 15 km for the MK32 and 20 km for the HM30, the lower governs (no budget figure is printed),
    # less the 20 dB fade margin (test_a_closed_links_stated_range_verifies_it_only_with_the_fade_margin)
    links = _links(b)
    assert set(links) == {CONTROL_VIDEO}
    assert links[CONTROL_VIDEO].state == ProofState.OK
    assert links[CONTROL_VIDEO].margin == ("reaches 1.50 km against 1 km needed (SIYI MK32's stated maximum range of 15 km less the 20 dB fade margin, "
                                           "x 0.1 in free space)")
    assert links[CONTROL_VIDEO].chosen == "SIYI MK32 and SIYI HM30, the closed link SIYI HM30: the maker states 15 km (SIYI MK32)"
    assert "video: SIYI HM30 carries the camera's video over the closed link SIYI HM30 to its handset; no separate video transmitter" in b.warnings
    rows = wiring(b, RequirementSet(**SEVEN, range_km=1), Policy(), cat)
    assert any((w.frm, w.to, w.carries) == ("SIYI R1M FPV HD Camera", "receiver", "Ethernet video to the air unit's input") for w in rows)
    # a camera the air unit's input does not take is refused: the analog camera gives CVBS, the HM30 takes Ethernet
    swapped = Engine(cat, Policy()).reevaluate(b, {"camera": "RF-CAM-SAN19"})
    assert isinstance(swapped, Refusal) and swapped.constraint == "compatibility: Camera to air unit"
    assert swapped.reason == "the swapped parts do not meet: compatibility: Camera to air unit" and swapped.what_to_relax == ["swap back or choose another part for: camera"]
    # the HM30 page prints its RC output ('S.Bus RC Signal Output: S.Bus Out'): the Betaflight CLI and the wiring name S.Bus, never an assumed CRSF
    assert "set serialrx_provider = SBUS" in betaflight_cli(b, RequirementSet(**SEVEN, range_km=1), cat)
    assert any((w.frm, w.to, w.carries) == ("Flight controller UART", "receiver", "SBUS") for w in rows)
    # with the open ELRS receivers in the catalogue the closed link is still taken: its stated range less the fade margin verifies it, their links
    # are unverified
    both = Engine(with_saved(list(parts.values())), Policy()).build(RequirementSet(**SEVEN, range_km=1))
    assert isinstance(both, Build) and _roles(both)["receiver"] == air.id


def test_a_closed_link_handset_without_a_stated_screen_leaves_the_video_unverified():
    # the link carries the video to the handset and the build fits no goggles or monitor; a handset whose page states no screen cannot be shown
    # to display it, so the proof is UNVERIFIED with the reason, never a silent pass (rule 5); the Herelink controller states its 5.46 in screen
    parts = siyi_parts()
    src, radio = parts["radio"]
    blind = radio.model_copy(deep=True, update={"screen_in": None})
    blind.provenance.pop("screen_in")
    cat = with_saved([parts["receiver"], parts["camera"], (src, blind)], drop=OPEN_RX)
    b = Engine(cat, Policy()).build(RequirementSet(**SEVEN, range_km=1))
    assert isinstance(b, Build) and not {"vtx", "goggles", "monitor"} & set(_roles(b))
    screen = _proofs(b)["Handset screen"]
    assert (screen.state, screen.result, screen.chosen) == (ProofState.UNVERIFIED, "Cannot verify", "SIYI MK32: screen n/a")
    assert screen.margin == "the handset's screen is not in the catalogue; check that it shows the link's video, or add goggles or a monitor, before ordering"
    # a closed link that carries no video (a separate transmitter, the fibre) has goggles or a monitor and no handset screen proof
    analog = Engine(cat, Policy()).build(RequirementSet(**SEVEN, range_km=1, video_system="analog"))
    assert isinstance(analog, Build) and "goggles" in _roles(analog) and "Handset screen" not in _proofs(analog)
    h = herelink_parts()
    assert {m: getattr(c, "screen_in", None) for m, (_, c) in h.items() if m.endswith("CONTROLLER")} == {"HERELINK-1.0-CONTROLLER": 5.46,
                                                                                                         "HERELINK-1.1-CONTROLLER": 5.46}


def test_on_a_fibre_build_the_closed_link_is_the_rf_backup_and_carries_no_video():
    # the camera's video goes down the fibre; the HM30 and the MK32 are the RF backup, checked at the 1 km point on the stated 15 km less the fade
    # margin. At the 10 km point of the 10 km fibre mission the backup reaches 1.50 km of it: refused with both numbers
    parts = siyi_parts()
    cat = with_saved(list(parts.values()), drop=OPEN_RX)
    far = Engine(cat, Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(far, Refusal) and far.constraint == "link_range" and far.reason.endswith("the RF backup link falls 8.50 km short")
    b = Engine(cat, Policy()).build(RequirementSet(**FIBRE_NEAR))
    assert isinstance(b, Build)
    roles = _roles(b)
    assert (roles["receiver"], roles["radio"]) == (parts["receiver"][1].id, parts["radio"][1].id) and roles["camera"] != parts["camera"][1].id
    assert "Camera to air unit" not in _proofs(b) and _proofs(b)["Camera to fibre kit"].state == ProofState.OK
    links = _links(b)
    assert set(links) == {RF_BACKUP} and links[RF_BACKUP].margin == ("reaches 1.50 km against 1 km needed (SIYI MK32's stated maximum range of 15 km "
                                                                     "less the 20 dB fade margin, x 0.1 in free space)")
    rows = wiring(b, RequirementSet(**FIBRE_NEAR), Policy(), cat)
    assert not any(w.to == "receiver" and "video" in w.carries for w in rows)


def test_a_closed_links_stated_range_verifies_it_only_with_the_fade_margin():
    # SIYI states the MK32's 15 km and the HM30's 20 km '(Unobstructed, free of interference)': the distance at which the link holds with no
    # margin at all. Without budget figures the closed link reaches the lower stated range shortened by the policy fade margin in free space,
    # where the received power falls 20 dB per decade of distance: 15 km x 10^(-20/20) = 1.50 km at the default 20 dB, 15 km x 10^(-10/20) =
    # 4.74 km at the minimal profile's 10 dB, and the stated 15 km itself only at an override of 0 dB (free space, no allowance)
    parts = siyi_parts()
    radio, air = parts["radio"][1], parts["receiver"][1]
    assert check_link(CONTROL_VIDEO, radio, air, None, 14_900, 20.0).state == ProofState.FAIL  # 14.9 km on the stated 15 km: refuted, never OK
    lc = check_link(CONTROL_VIDEO, radio, air, None, 1_400, 20.0)
    assert (lc.state, lc.reach_m, lc.governed_by, lc.closed_link) == (ProofState.OK, pytest.approx(1_500.0), STATED_LESS_FADE, "SIYI HM30")
    assert link_proof(lc, one_way=False).margin == ("reaches 1.50 km against 1.4 km needed (SIYI MK32's stated maximum range of 15 km less the 20 dB "
                                                    "fade margin, x 0.1 in free space)")
    meaning = type(Policy()).model_fields["link_fade_margin_db"].description or ""
    assert "stated maximum range" in meaning and "x 10^(-margin/20)" in meaning  # the policy value's meaning says how it applies to a stated range
    assert check_link(CONTROL_VIDEO, radio, air, None, 4_700, 10.0).reach_m == pytest.approx(15_000 * 10 ** -0.5)
    assert check_link(CONTROL_VIDEO, radio, air, None, 14_900, 0.0).reach_m == pytest.approx(15_000.0)
    short = check_link(CONTROL_VIDEO, radio, air, None, 1_600, 20.0)
    assert (short.state, short.reach_m) == (ProofState.FAIL, pytest.approx(1_500.0))
    proof = link_proof(short, one_way=False)
    assert proof.state == ProofState.FAIL and proof.margin is not None and proof.margin.startswith(
        "reaches 1.50 km, 1.6 km needed (SIYI MK32's stated maximum range of 15 km less the 20 dB fade margin")
    sf = link_shortfall([short])
    assert sf.short == "the control and video link falls 0.10 km short"
    assert sf.relax == ("range_km", "link_fade_margin_db (margin override, 20 dB now)",
                        "add control and video link parts whose makers state a range of at least 16.00 km to the catalogue (1.6 km with the 20 dB fade margin)",
                        ("source the control and video link parts' transmit power, receive sensitivity and antenna gains: with a link budget the stated range "
                         "only bounds the reach"))
    # the engine: a 10 km mission on the closed link alone is refused with the numbers, and flies at the margin a user may set
    cat = with_saved(list(parts.values()), drop=OPEN_RX)
    r = Engine(cat, Policy()).build(RequirementSet(**SEVEN, range_km=10))
    assert isinstance(r, Refusal) and r.constraint == "link_range" and "link_fade_margin_db (margin override, 20 dB now)" in r.what_to_relax
    assert r.possible.startswith("1.50 km is the farthest the best control and video link the catalogue offers for this build reaches, SIYI MK32 to SIYI HM30")
    free = Engine(cat, Policy()).build(RequirementSet(**SEVEN, range_km=10, margin_overrides={"link_fade_margin_db": 0.0}))
    assert isinstance(free, Build) and _links(free)[CONTROL_VIDEO].margin == (
        "reaches 15.00 km against 10 km needed (SIYI MK32's stated maximum range of 15 km less the 0 dB fade margin, x 1 in free space)")
    # a stated range below a budget's reach only bounds it; the proof names the fade margin the budget keeps (tests/test_link_range.py works the
    # 11.59 km by hand)
    bound = check_link(VIDEO, VTX_1W_STATED_8KM, GOGGLES_HIGH_GAIN, 5800, 7_000, 20.0)
    assert (bound.state, bound.reach_m) == (ProofState.OK, 8_000) and bound.limit_text() == (
        "Synthetic 1 W digital air unit rated 8 km's stated maximum range; the budget alone allows 11.59 km with the 20 dB fade margin")
    # an open pair whose makers state the same ranges stays unverified while the stated range clears the need: each maker states its own part's
    # range, no figure of the pair, so it only bounds an open budget
    open_air = Receiver(id="RF-RX-SOPEN", brand="Synthetic", mpn="OPEN", name="Synthetic open receiver rated 20 km", protocol="ELRS", band_mhz=2400, max_range_km=20)
    open_radio = GroundItem(id="RF-RAD-SOPEN", category=Category.RADIO, brand="Synthetic", mpn="OPENRAD", name="Synthetic open handset rated 15 km",
                            protocol="ELRS", bands_mhz=[2400], max_range_km=15)
    assert check_link(CONTROL, open_radio, open_air, 2400, 10_000, 20.0).state == ProofState.UNVERIFIED


def test_the_closed_link_carries_the_video_alone_and_pairs_by_its_name_whatever_the_spelling():
    parts = siyi_parts()
    radio, air, cam = parts["radio"][1], parts["receiver"][1], parts["camera"][1]
    sat = synthetic_catalogue()
    vtx, kit, goggles = sat.get("RF-VTX-SDIG"), sat.get("RF-FIB-S10"), sat.get("RF-GOG-SDIG")
    # the air unit takes the camera's Ethernet video and carries it, unless a separate transmitter or the fibre does: then the closed link is the
    # control link alone and the transmitter flies a video link of its own
    assert carries_video({"receiver": air, "camera": cam})
    assert not carries_video({"receiver": air, "camera": cam, "vtx": vtx}) and not carries_video({"receiver": air, "camera": cam, "fibre_kit": kit})
    near = RequirementSet(**SEVEN, range_km=1)
    assert [lc.link for lc in mission_links({"receiver": air, "camera": cam}, {"radio": radio}, near, Policy())] == [CONTROL_VIDEO]
    assert [lc.link for lc in mission_links({"receiver": air, "camera": cam, "vtx": vtx}, {"radio": radio, "goggles": goggles}, near, Policy())] == [CONTROL, VIDEO]
    # two records of one link pair whatever their case and spacing: the plan, the pairing proof and the link check read the link's name alone
    respelled = air.model_copy(update={"closed_link": "siyi  HM30 "})
    assert closed_link_of(respelled) == closed_link_of(radio) == "siyi hm30" and _radio_fits(radio, respelled)
    assert check_link(CONTROL_VIDEO, radio, respelled, None, 1_000, 20.0).state == ProofState.OK
    cat = with_saved([parts["radio"], (parts["receiver"][0], respelled), parts["camera"]], drop=OPEN_RX)
    b = Engine(cat, Policy()).build(near)
    assert isinstance(b, Build) and _roles(b)["receiver"] == air.id and _proofs(b)["Receiver to radio handset"].result == "Same closed link"
    # a check carries a closed link only when both ends name it: an air unit with another link's handset, or an open one, is no pair whose stated
    # range sets the reach, so the stated ranges only refute (15 km and 20 km against the 10 km point: UNVERIFIED, never 1.50 km)
    for handset in (radio.model_copy(update={"closed_link": "SIYI MK15"}), radio.model_copy(update={"closed_link": None, "protocol": "ELRS"})):
        lc = check_link(CONTROL_VIDEO, handset, air, None, 10_000, 20.0)
        assert (lc.closed_link, lc.reach_m, lc.state) == (None, None, ProofState.UNVERIFIED), handset.closed_link


PAIRING_RULE = ("no receiver and radio handset in the catalogue pair (a part of a closed link pairs only with a part of its own link, an open receiver "
                "with a handset of its protocol on its band): ")


def test_an_open_protocol_receiver_never_pairs_with_a_closed_handset():
    radio = siyi_parts()["radio"]
    cat = with_saved([radio], drop=OPEN_RADIOS)  # the synthetic ELRS receivers and the MK32, the only handset
    eng = Engine(cat, Policy())
    # the catalogue holds a radio and receivers, and they pair with nothing: the refusal says so with both links and what would pair with each,
    # never that the catalogue has no radio (rule 6)
    unpaired = (PAIRING_RULE + "receivers on ELRS 2400 MHz (Synthetic ELRS 2.4 GHz receiver), ELRS 915 MHz (Synthetic ELRS 915 MHz receiver); handsets on "
                "the closed link SIYI HM30 (SIYI MK32)")
    for req in (dict(**SEVEN), FIBRE):
        r = eng.build(RequirementSet(**req))
        assert isinstance(r, Refusal) and r.constraint == "catalogue" and unpaired in r.reason and not r.reason.startswith(req["control_system"])
        assert "catalogue has no radio" not in r.reason
        assert r.what_to_relax[:3] == ["add a radio handset on ELRS 2400 MHz to the catalogue", "add a radio handset on ELRS 915 MHz to the catalogue",
                                       "add the air unit of the closed link SIYI HM30 to the catalogue"]
        assert "add components to the catalogue" not in r.what_to_relax
        plan = plan_avionics(cat, RequirementSet(**req), Policy(), 4, False)
        assert plan.missing == ["radio"] and "radio" not in plan.ground_kit and plan.why_missing() == unpaired
    auto = eng.build(RequirementSet(**AUTO))  # the development link is no mission part: neither end is fitted when nothing pairs
    assert isinstance(auto, Build) and not {"receiver", "radio"} & set(_roles(auto))
    assert "no receiver and handset in the catalogue pair, so no development link is fitted; the mission runs without it" in auto.warnings
    # the autonomous branch pairs its handset with its receiver: the cheap objective alone would take the closed handset
    cheap = catalogue_with(CLOSED_HANDSET)
    pol = Policy()
    assert _pick(cheap, pol, cheap.of(Category.RADIO), Objective.CHEAP).id == CLOSED_HANDSET.id
    plan = plan_avionics(cheap, RequirementSet(**AUTO, objective="cheap"), pol, 4, False)
    assert plan.ground_kit["radio"].id != CLOSED_HANDSET.id and _radio_fits(plan.ground_kit["radio"], plan.aircraft["receiver"])
    b = Engine(cheap, pol).build(RequirementSet(**AUTO, objective="cheap"))
    assert isinstance(b, Build) and _proofs(b)["Receiver to radio handset"].state == ProofState.OK
    # an open receiver swapped onto the closed link's handset is refused
    parts = siyi_parts()
    both = with_saved(list(parts.values()), drop=OPEN_RADIOS)
    closed = Engine(both, Policy()).build(RequirementSet(**SEVEN, range_km=1))
    assert isinstance(closed, Build)
    swapped = Engine(both, Policy()).reevaluate(closed, {"receiver": "RF-RX-SELRS24"})
    assert isinstance(swapped, Refusal) and swapped.constraint == "compatibility: Receiver to radio handset"


def test_a_herelink_controller_never_pairs_with_the_other_versions_air_unit():
    h = herelink_parts()
    crossed = with_saved([h["HERELINK-1.0-CONTROLLER"], h["HERELINK-1.1-AIRUNIT"]], drop=OPEN_RX + OPEN_RADIOS)
    eng = Engine(crossed, Policy())
    auto = eng.build(RequirementSet(**AUTO))
    assert isinstance(auto, Build) and not {"receiver", "radio"} & set(_roles(auto))
    # the 1.1 air unit flies only with a 1.1 controller, which the catalogue lacks: the missing part is that handset (no receiver is fitted that no
    # handset flies), and the refusal names both closed links and the counterpart each lacks, never that the catalogue has no receiver
    fpv = eng.build(RequirementSet(**SEVEN))
    assert isinstance(fpv, Refusal) and fpv.constraint == "catalogue" and fpv.reason == (
        PAIRING_RULE + "receivers on the closed link CubePilot Herelink 1.1 (Herelink 1.1 Airunit); handsets on the closed link CubePilot "
        "Herelink 1.0 (Herelink 1.0 Controller)")
    assert fpv.what_to_relax[:2] == ["add the radio handset of the closed link CubePilot Herelink 1.1 to the catalogue",
                                     "add the air unit of the closed link CubePilot Herelink 1.0 to the catalogue"]
    plan = plan_avionics(crossed, RequirementSet(**SEVEN), Policy(), 4, False)
    assert plan.missing == ["radio"] and not {"receiver", "radio"} & (set(plan.aircraft) | set(plan.ground_kit))
    every = with_saved(list(h.values()), drop=OPEN_RX + OPEN_RADIOS)
    for req in (AUTO, SEVEN, FIBRE):
        plan = plan_avionics(every, RequirementSet(**req), Policy(), 4, False)
        rx, radio = plan.aircraft["receiver"], plan.ground_kit["radio"]
        assert isinstance(rx, AirUnit) and rx.mpn.split("-")[1] == radio.mpn.split("-")[1], req  # the same version
        assert _radio_fits(radio, rx) and rx.closed_link == getattr(radio, "closed_link", None)
    b = Engine(every, Policy()).build(RequirementSet(**AUTO))
    assert isinstance(b, Build) and _proofs(b)["Receiver to radio handset"].result == "Same closed link"


def test_a_closed_air_unit_never_falls_back_to_the_open_handsets():
    # the HM30 air unit (saved page) and the synthetic ELRS handsets, no MK32 and no open receiver: the air unit flies only with a handset of its own
    # link, so the plan fits no receiver and names the radio of the link as missing; it never pairs the air unit with an ELRS handset
    air = siyi_parts()["receiver"]
    cat = with_saved([air], drop=OPEN_RX)
    for req in (SEVEN, FIBRE):
        plan = plan_avionics(cat, RequirementSet(**req), Policy(), 4, False)
        assert "receiver" not in plan.aircraft and "radio" not in plan.ground_kit and plan.missing == ["radio"], req
        assert plan.unpaired["radio"] == (PAIRING_RULE + "receivers on the closed link SIYI HM30 (SIYI HM30); handsets on ELRS 2400/915 MHz (Synthetic ELRS "
                                          "dual-band radio handset), ELRS 2400 MHz (Synthetic ELRS 2.4 GHz-only radio handset)")
        assert plan.relax == ["add the radio handset of the closed link SIYI HM30 to the catalogue", "add a receiver on ELRS 2400/915 MHz to the catalogue",
                              "add a receiver on ELRS 2400 MHz to the catalogue"]
    r = Engine(cat, Policy()).build(RequirementSet(**SEVEN))
    assert isinstance(r, Refusal) and r.constraint == "catalogue" and r.what_to_relax[0] == "add the radio handset of the closed link SIYI HM30 to the catalogue"
    # with the open ELRS receivers back, an ELRS receiver flies with an ELRS handset and the air unit stays out of the build
    both = with_saved([air])
    plan = plan_avionics(both, RequirementSet(**SEVEN), Policy(), 4, False)
    assert plan.aircraft["receiver"].id in OPEN_RX and _radio_fits(plan.ground_kit["radio"], plan.aircraft["receiver"]) and not plan.missing


def test_a_request_pinned_to_analog_video_never_takes_the_closed_links_video():
    # the saved SIYI parts with the video pinned to analog: the HM30 still flies control with the MK32, but its Ethernet video is no analog video, so the
    # build fits an analog transmitter, camera and goggles, proves the camera to that transmitter and no camera to the air unit, and flies two links
    parts = siyi_parts()
    cat = with_saved(list(parts.values()), drop=OPEN_RX)
    b = Engine(cat, Policy()).build(RequirementSet(**SEVEN, range_km=1, video_system="analog"))
    assert isinstance(b, Build)
    roles = _roles(b)
    assert (roles["receiver"], roles["radio"]) == (parts["receiver"][1].id, parts["radio"][1].id) and roles["camera"] != parts["camera"][1].id
    vtx, cam = cat.get(roles["vtx"]), cat.get(roles["camera"])
    assert getattr(vtx, "system", None) == "analog" and getattr(cam, "system", None) == "analog"
    proofs = _proofs(b)
    assert "Camera to air unit" not in proofs and proofs["Camera to video transmitter"].state == ProofState.OK
    assert set(_links(b)) == {CONTROL, VIDEO}
    assert not any("carries the camera's video" in w for w in b.warnings)


def test_an_air_unit_whose_video_is_not_carried_flies_a_control_and_a_video_link():
    # the MK32 and the HM30 without an Ethernet camera in the catalogue: the air unit's input takes no camera, so a separate transmitter carries the
    # video. The closed link is then the control link alone (its stated 15 km less the fade margin, 1.50 km, against the 1 km point), and the video
    # link is checked on its own
    parts = siyi_parts()
    cat = with_saved([parts["radio"], parts["receiver"]], drop=OPEN_RX)
    b = Engine(cat, Policy()).build(RequirementSet(**SEVEN, range_km=1))
    assert isinstance(b, Build)
    roles = _roles(b)
    assert roles["receiver"] == parts["receiver"][1].id and "vtx" in roles
    assert "video: SIYI HM30 takes Ethernet video and no camera in the catalogue gives it, so a separate video transmitter is fitted" in b.warnings
    links = _links(b)
    assert set(links) == {CONTROL, VIDEO}
    assert links[CONTROL].state == ProofState.OK and links[CONTROL].chosen == "SIYI MK32 and SIYI HM30, the closed link SIYI HM30: the maker states 15 km (SIYI MK32)"
    assert "Camera to air unit" not in _proofs(b)


def test_a_catalogue_refusal_plans_each_layout_the_request_allows():
    # the unpaired refusal reads the plan of each layout the search tries, with its rotor count and the PDB a hexa takes: a hexa request on a
    # catalogue without a PDB lacks more than the handsets that pair, so the refusal also asks for components; a quad request lacks only those
    radio = siyi_parts()["radio"]
    pdbs = tuple(c.id for c in synthetic_catalogue().of(Category.PDB))
    cat = with_saved([radio], drop=OPEN_RADIOS + pdbs)
    pairing = ["add a radio handset on ELRS 2400 MHz to the catalogue", "add a radio handset on ELRS 915 MHz to the catalogue",
               "add the air unit of the closed link SIYI HM30 to the catalogue"]
    hexa = Engine(cat, Policy()).build(RequirementSet(**SEVEN, layout="hexa"))
    assert isinstance(hexa, Refusal) and hexa.constraint == "catalogue" and hexa.reason.startswith("The catalogue has no power distribution board; " + PAIRING_RULE)
    assert hexa.what_to_relax[:4] == pairing + ["add power distribution board to the catalogue"]
    for layout in ("quad", "auto"):  # an auto request stops at the quad's plan, which misses the handset alone
        r = Engine(cat, Policy()).build(RequirementSet(**SEVEN, layout=layout))
        assert isinstance(r, Refusal) and r.what_to_relax[:3] == pairing and "add components to the catalogue" not in r.what_to_relax, layout
    # a search that never reaches the avionics plan (no battery at all) was not stopped by the pairing: the catalogue lacks more than the handsets
    batteries = tuple(c.id for c in synthetic_catalogue().of(Category.BATTERY))
    flat = Engine(with_saved([radio], drop=OPEN_RADIOS + batteries), Policy()).build(RequirementSet(**SEVEN))
    assert isinstance(flat, Refusal) and flat.constraint == "catalogue" and "no 4S battery in the catalogue" in flat.reason
    assert flat.what_to_relax[:4] == pairing + ["add the parts the reason names to the catalogue"]


def test_the_promote_gate_passes_a_closed_link_part_on_its_link():
    # the promote plan (file and database alike) holds a part that lacks a field the sourced gate requires; a handset or air unit of a closed
    # link names its link in place of the open protocol and band a closed link has none of, so the saved MK32 and HM30 records promote, and
    # one that drops its closed link is held for the protocol it then lacks (the radio by the gate's list, the receiver by its schema)
    from rotorforge_engine.catalog.ingest.promote import gate

    for category in ("radio", "receiver"):
        url, name, title = SIYI_PAGES[category]
        rec = SIYI.parse_specs(_capture(url), (FX / "siyi.biz" / name).read_bytes(), category, SIYI.mpn_of(title) or "", title)
        assert rec.source is not None
        pub = {rec.source.id: PublisherClass.MANUFACTURER}
        comp, reasons, _ = gate(rec.to_component_dict(), pub)
        assert comp is not None and getattr(comp, "closed_link", None) == "SIYI HM30" and reasons == [], category
        open_end = {k: v for k, v in rec.to_component_dict().items() if k != "closed_link"}
        open_end["provenance"] = {k: v for k, v in open_end["provenance"].items() if k != "closed_link"}
        _, held, _ = gate(open_end, pub)
        assert held == (["missing required field 'protocol'"] if category == "radio" else ["parse error: Receiver: protocol: Field required; band_mhz: Field required"])


def _bundle_proofs(b: Build, cat: Catalogue, req: RequirementSet) -> tuple[dict, dict[str, dict]]:
    from rotorforge_engine.outputs import evidence as ev

    bundle = ev.evidence_bundle(b, cat, Policy(), req, command="test")
    proofs = {p["interface"]: p for p in bundle["build"]["proofs"]}
    for interface, p in proofs.items():  # every proof names the fields it compares, and a radio link carries its figures
        assert ev.proof_fields(interface) is not None and p["fields"] is not None and "fields_note" not in p, interface
        assert ("link" in p) is (interface in LINK_INTERFACES), interface
    assert bundle["unexplained"] == [] and bundle["not_reproduced"] == []
    return bundle, proofs


def test_the_evidence_bundle_traces_the_board_parts_the_closed_link_and_the_gps():
    # OUT-023 on this package's builds: a figure a part on the board gives names its field under the stack, a closed link carries its own
    # figures, and the GPS proof names the fields it compares
    cat = catalogue_with(board(OWN_RX_ELRS, OWN_VTX_DIGITAL), RADIO_1W, drop=("RF-RAD-SELRS", "RF-RAD-SELRS24"))
    req = RequirementSet(**TRAINER, range_km=2)
    b = Engine(cat, Policy()).build(req)
    assert isinstance(b, Build) and b.selection is not None and b.selection["integrated"] == ["receiver", "vtx"]
    bundle, proofs = _bundle_proofs(b, cat, req)
    loads = {e["figure"]: [f["field"] for f in e.get("fields", []) if f["field"].startswith("stack.")] for e in bundle["build"]["performance"]}
    assert loads["hover_power_w"] == loads["cruise_power_w"] == ["stack.receiver.power_w", "stack.vtx.power_w"]  # the board's parts draw from the pack
    control, video = proofs[CONTROL]["link"], proofs[VIDEO]["link"]
    assert (control["sensitivity"]["field"], control["sensitivity"]["value"]) == ("stack.receiver.sensitivity_dbm", -105.0) and "source" in control["sensitivity"]
    assert control["reach_m"]["value"] == pytest.approx(7040.0, rel=1e-3) and control["state"] == "ok"
    assert video["transmit_power"]["field"] == "stack.vtx.power_mw_max" and video["state"] == "unverified"
    assert proofs[VIDEO]["absent"] == ["goggles.sensitivity_dbm", "goggles.antenna_gain_dbi"]
    assert proofs["Power for the parts on the stack"]["fields"] == ["stack.receiver.power_w", "stack.vtx.power_w", "stack.esc.bec", "stack.fc.bec"]
    assert proofs["Camera to video transmitter"]["fields"] == ["camera.system", "stack.vtx.system"]
    # the saved SIYI pages: the one link for control and video names the closed link's stated range and the fade margin it is read with
    parts = siyi_parts()
    siyi = with_saved(list(parts.values()), drop=OPEN_RX)
    near = RequirementSet(**SEVEN, range_km=1)
    closed = Engine(siyi, Policy()).build(near)
    assert isinstance(closed, Build)
    _, proofs = _bundle_proofs(closed, siyi, near)
    link = proofs[CONTROL_VIDEO]["link"]
    assert link["closed_link"] == "SIYI HM30" and link["stated_maximum_range"]["value"] == 15_000.0 and link["fade_margin"]["value"] == 20.0
    assert link["reach_m"]["value"] == pytest.approx(1_500.0) and link["reach_m"]["governed_by"] == "stated maximum range less the fade margin"
    assert link["stated_less_fade_m"]["formula_value"] == pytest.approx(1_500.0) and link["stated_less_fade_m"]["formula_equal"] is True
    assert link["band"]["absent"] is True and link["budget"] is None  # SIYI prints no band, power, sensitivity or gain for the link
    assert proofs["Camera to air unit"]["fields"] == ["camera.system", "camera.interface", "receiver.video_in"]
    assert proofs["Handset screen"]["fields"] == ["radio.screen_in"]
    # a CAN GPS on ArduPilot
    can = catalogue_with(GPS_CAN, controller("RF-FC-SH743", can_ports=2), controller("RF-FC-SPIX6C", can_ports=2), drop=("RF-GPS-SM10",))
    auto = RequirementSet(**AUTO, needs_gps=True)
    on_can = Engine(can, Policy()).build(auto)
    assert isinstance(on_can, Build) and _roles(on_can)["gps"] == GPS_CAN.id
    _, proofs = _bundle_proofs(on_can, can, auto)
    assert proofs["GPS to flight controller"]["fields"] == ["gps.interface", "flight_controller.uarts", "flight_controller.can_ports", "flight_controller.firmware_support"]


def test_the_betaflight_cli_names_the_receivers_own_output_protocol():
    # the receiver's printed output protocol, never an assumed CRSF: the synthetic ELRS receivers output CRSF; the Herelink air unit prints S.bus
    trainer = Engine(catalogue_with(), Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(trainer, Build) and "set serialrx_provider = CRSF" in betaflight_cli(trainer, RequirementSet(**TRAINER), catalogue_with())
    h = herelink_parts()
    every = with_saved(list(h.values()), drop=OPEN_RX + OPEN_RADIOS)
    fpv = Engine(every, Policy()).build(RequirementSet(**SEVEN))
    assert isinstance(fpv, Build) and fpv.firmware == "betaflight" and isinstance(every.get(_roles(fpv)["receiver"]), AirUnit)
    assert "set serialrx_provider = SBUS" in betaflight_cli(fpv, RequirementSet(**SEVEN), every)
    # a board's own receiver is read through selection['integrated']; 'S.Bus' as printed is Betaflight's SBUS
    sbus = catalogue_with(board(OWN_RX_ELRS.model_copy(update={"output_protocol": "S.Bus"}), OWN_VTX_DIGITAL))
    on_board = Engine(sbus, Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(on_board, Build) and on_board.selection is not None and on_board.selection["integrated"] == ["receiver", "vtx"]
    assert serialrx_line(on_board, sbus) == "set serialrx_provider = SBUS"
    # an output Betaflight has no serial receiver protocol for, or none in the catalogue, is a comment line
    spi = catalogue_with(board(OWN_RX_ELRS.model_copy(update={"output_protocol": "SPI ExpressLRS"}), OWN_VTX_DIGITAL))
    spi_build = Engine(spi, Policy()).build(RequirementSet(**TRAINER))
    assert isinstance(spi_build, Build) and serialrx_line(spi_build, spi) == (
        "# serialrx_provider: the receiver outputs SPI ExpressLRS, which is no Betaflight serial receiver protocol; configure its input on the bench")
    assert serialrx_line(trainer) == "# serialrx_provider: the receiver's output protocol is not in the catalogue; set it to the receiver's output on the bench"


def test_a_stack_whose_controller_states_no_source_is_not_sourced():
    """CAT-049: a stack's flight controller and ESC are sourced in their own right, field by field; an entry on the stack never
    stands for them, so a stack whose controller carries no provenance is held out of `cat.of()` and builds, naming the fields."""
    from rotorforge_engine.schema import Category

    cat = synthetic_catalogue()
    stack = cat.get("RF-STK-SF405M-35")
    assert cat.is_sourced(stack) and "fc" in stack.provenance  # the stack's own entry for its controller does not decide
    stack.fc.provenance = {}
    cat._sourced_cache.clear()
    cat._of_cache.clear()
    assert not cat.is_sourced(stack) and "fc.uarts" in stack.unsourced_fields(cat.publisher_of)
    assert stack.id not in {c.id for c in cat.of(Category.STACK)}


def test_a_rangefinder_or_flow_sensor_takes_the_port_its_printed_interfaces_name():
    """ENG-144: a rangefinder or optical-flow sensor takes a UART when it prints one (TTL serial), a CAN port when it prints CAN and no
    UART (judged on the controller's CAN count and firmware, as a GPS is), and nothing provable otherwise: an I2C bus the controller
    schema counts no ports of, or RS-232 or RS-485 alone, which a flight controller's TTL UART does not take, are UNVERIFIED. The
    interfaces are those the served Benewake records print."""
    from rotorforge_engine.electrical import sensor_port

    for printed in ("UART", "UART, CAN", "UART, CAN, RS-232, RS-485", "UART, I/O, I²C", "UART, I²C", "UART, RS-485, I/O, I²C"):
        assert sensor_port(printed, 6, 2, "ardupilot")[:2] == ("UART", "ok"), printed
    assert sensor_port("UART", 0, 2, "ardupilot")[:2] == ("UART", "fail")
    assert sensor_port("CAN, RS-485", 6, 1, "ardupilot")[:2] == ("CAN", "ok")
    assert sensor_port("CAN, RS-485", 6, 0, "ardupilot")[:2] == ("CAN", "fail")
    assert sensor_port("RS-232", 6, 2, "ardupilot")[1] == "unverified" and "RS-232" in sensor_port("RS-232", 6, 2, "ardupilot")[2]
    assert sensor_port("I²C", 6, 2, "ardupilot")[:2] == ("I2C", "unverified")
    assert sensor_port(None, 6, 2, "ardupilot")[1] == "unverified"


def test_the_autonomous_build_proves_its_rangefinder_port():
    """Profile 06's synthetic rangefinder printed as 'UART, I/O, I²C' takes a UART: its port proof is OK and the serial ports proof counts
    it; printed as RS-232 alone, the port proof is UNVERIFIED and no UART is counted for it."""
    cat = synthetic_catalogue()
    req = RequirementSet(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate")
    first = Engine(cat, Policy()).build(req)
    assert isinstance(first, Build)
    rf = cat.get(first.selection["avionics"]["rangefinder"])
    rf.interface = "UART, I/O, I²C"
    b = Engine(cat, Policy()).build(req)
    assert isinstance(b, Build)
    proof = next(p for p in b.proofs if p.interface == "Rangefinder to flight controller")
    assert proof.state is ProofState.OK and "UART" in proof.chosen
    assert "rangefinder" in next(p for p in b.proofs if p.interface == "Serial ports").requirement
    rf.interface = "RS-232"
    c = Engine(cat, Policy()).build(req)
    assert isinstance(c, Build) and next(p for p in c.proofs if p.interface == "Rangefinder to flight controller").state is ProofState.UNVERIFIED
    assert "rangefinder" not in next(p for p in c.proofs if p.interface == "Serial ports").requirement
