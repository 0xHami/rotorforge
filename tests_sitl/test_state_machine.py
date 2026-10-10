"""SIT-005: the Model 3 mission state machine with mocked detector and OCR on a fake link."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from rotorforge_sitl.companion.camera import CameraModel, Frame
from rotorforge_sitl.companion.link import FakeLink, Limits
from rotorforge_sitl.companion.mission import MissionConfig, MissionController, MissionInputs, MissionState
from rotorforge_sitl.companion.perception import Detection, MockDetector, MockOCR, OcrResult, text_matches


def limits():
    return Limits.from_build(SimpleNamespace(performance=SimpleNamespace(cruise_speed_kmh=36.0, climb_rate_ms=3.0, twr_derated=2.0)))


def frame(seq=0):
    return Frame(data=np.zeros((24, 32), dtype=np.uint8), timestamp_s=seq / 10, seq=seq)


CENTRED = Detection("target", 0.9, (0.45, 0.45, 0.55, 0.55))
OFF_RIGHT = Detection("target", 0.9, (0.75, 0.45, 0.85, 0.55))
WEAK = Detection("target", 0.2, (0.45, 0.45, 0.55, 0.55))
OTHER = Detection("car", 0.95, (0.45, 0.45, 0.55, 0.55))


def make(detector, ocr, clock=None, **cfg):
    now = clock or {"t": 0.0}
    link = FakeLink(limits(), lost_link_s=3.0, clock=lambda: now["t"])
    link.connect()
    base = dict(target_text="RF-42", centre_frames=2, lost_frames=3, ocr_attempts=2, search_timeout_s=100.0)
    base.update(cfg)
    config = MissionConfig(**base)
    ctl = MissionController(link, detector, ocr, config, camera=CameraModel())
    return ctl, link, now


def inputs(t, alt, det_frame=True, battery=0.8, landed=False):
    return MissionInputs(t=t, frame=frame() if det_frame else None, rel_alt_m=alt, battery_remaining_fraction=battery, landed=landed)


# --- start ------------------------------------------------------------------------------------------------------------------
def test_start_sets_guided_arms_and_takes_off():
    ctl, link, _ = make(MockDetector([]), MockOCR([]))
    assert ctl.start() and ctl.state is MissionState.ASCEND
    assert link.commands == ["mode GUIDED", "arm", "takeoff 10"]
    assert ctl.transitions() == [("IDLE", "ASCEND")]


def test_start_refused_mode_aborts_on_the_ground():
    ctl, link, _ = make(MockDetector([]), MockOCR([]))
    link.refuse_modes.add("GUIDED")
    assert not ctl.start()
    assert ctl.state is MissionState.ABORT and ctl.abort_reason == "GUIDED refused" and "arm" not in link.commands


def test_steps_before_start_or_after_terminal_do_nothing():
    ctl, link, _ = make(MockDetector([]), MockOCR([]))
    assert ctl.step(inputs(0, 0), 0.1) is None and link.sent == []
    ctl.start()
    link.refuse_modes.clear()
    ctl._abort(1.0, "test")
    assert ctl.step(inputs(2, 10), 0.1) is None


# --- happy path ------------------------------------------------------------------------------------------------------------------
def test_full_mission_ascend_search_candidate_confirm_ocr_land():
    det = MockDetector([[], [], [OFF_RIGHT], [CENTRED], [CENTRED], [CENTRED], [CENTRED], [CENTRED], [CENTRED]])
    ocr = MockOCR([OcrResult("RF 42", 0.9)])
    ctl, link, now = make(det, ocr)
    ctl.start()
    t = 0.0
    # takeoff in progress: no setpoints while the GUIDED takeoff climbs from the ground
    assert ctl.step(inputs(t, 0.2), 0.1) is None
    t += 0.1
    assert ctl.step(inputs(t, 10.0), 0.1) is None and ctl.state is MissionState.SEARCH  # frame consumed? no: ASCEND does not detect
    # search: no detections on the first two frames -> search pattern setpoints forward along the first leg
    for _ in range(2):
        t += 0.1
        sp = ctl.step(inputs(t, 10.0), 0.1)
        assert sp is not None and sp.body_frame and sp.vx == pytest.approx(2.0) and sp.vy == 0
    t += 0.1
    ctl.step(inputs(t, 10.0), 0.1)
    assert ctl.state is MissionState.CANDIDATE and ctl.candidate is not None
    # centring on the candidate: frame 1 off to the right -> positive vy, then two centred frames -> descend
    t += 0.1
    sp = ctl.step(inputs(t, 10.0), 0.1)
    assert ctl.state is MissionState.CANDIDATE
    t += 0.1
    ctl.step(inputs(t, 10.0), 0.1)
    assert ctl.state is MissionState.DESCEND_CONFIRM
    # descending: vz positive (down) until the confirm altitude
    t += 0.1
    sp = ctl.step(inputs(t, 8.0), 0.1)
    assert sp is not None and sp.vz == pytest.approx(0.7)
    t += 0.1
    ctl.step(inputs(t, 3.2), 0.1)
    assert ctl.state is MissionState.OCR_MATCH
    t += 0.1
    ctl.step(inputs(t, 3.0), 0.1)
    assert ctl.state is MissionState.LAND_ON_TARGET and ocr.calls == 1
    t += 0.1
    sp = ctl.step(inputs(t, 2.0), 0.1)
    assert sp is not None and sp.vz == pytest.approx(0.7)
    t += 0.1
    assert ctl.step(inputs(t, 0.5), 0.1) is None and "LAND" in link.modes
    t += 0.1
    ctl.step(inputs(t, 0.0, landed=True), 0.1)
    assert ctl.state is MissionState.DONE
    assert ctl.transitions() == [("IDLE", "ASCEND"), ("ASCEND", "SEARCH"), ("SEARCH", "CANDIDATE"), ("CANDIDATE", "DESCEND_CONFIRM"),
                                 ("DESCEND_CONFIRM", "OCR_MATCH"), ("OCR_MATCH", "LAND_ON_TARGET"), ("LAND_ON_TARGET", "DONE")]
    assert all(s.horizontal_speed() <= link.limits.max_speed_ms + 1e-9 for s in link.sent)


def test_detections_of_other_labels_or_low_confidence_are_ignored():
    ctl, link, _ = make(MockDetector([[OTHER, WEAK]]), MockOCR([]))
    ctl.start()
    ctl.step(inputs(0, 10.0), 0.1)
    ctl.step(inputs(0.1, 10.0), 0.1)
    assert ctl.state is MissionState.SEARCH


def test_candidate_lost_returns_to_search():
    ctl, link, _ = make(MockDetector([[CENTRED], [], [], [], []]), MockOCR([]))
    ctl.start()
    ctl.step(inputs(0, 10.0), 0.1)
    ctl.step(inputs(0.1, 10.0), 0.1)
    assert ctl.state is MissionState.CANDIDATE
    for i in range(3):
        ctl.step(inputs(0.2 + i / 10, 10.0), 0.1)
    assert ctl.state is MissionState.SEARCH and ctl.candidate is None
    assert ("CANDIDATE", "SEARCH") in ctl.transitions()


def test_ocr_mismatch_rejects_candidate_and_ascends():
    det = MockDetector([[CENTRED]])
    ocr = MockOCR([OcrResult("ZZ-99", 0.9), OcrResult("ZZ-98", 0.9), OcrResult("RF-42", 0.9)])
    ctl, link, _ = make(det, ocr)
    ctl.start()
    ctl.step(inputs(0, 10.0), 0.1)  # -> SEARCH
    ctl.step(inputs(0.1, 10.0), 0.1)  # -> CANDIDATE
    ctl.step(inputs(0.2, 10.0), 0.1)
    ctl.step(inputs(0.3, 10.0), 0.1)  # centred twice -> DESCEND_CONFIRM
    assert ctl.state is MissionState.DESCEND_CONFIRM
    ctl.step(inputs(0.4, 3.0), 0.1)  # -> OCR_MATCH
    ctl.step(inputs(0.5, 3.0), 0.1)  # read 1 mismatch
    assert ctl.state is MissionState.OCR_MATCH
    sp = ctl.step(inputs(0.6, 3.0), 0.1)  # read 2 mismatch -> rejected -> ASCEND
    assert ctl.state is MissionState.ASCEND and len(ctl.rejected) == 1 and ctl.rejected[0].ocr_reads == ["ZZ-99", "ZZ-98"]
    assert sp is not None and sp.vz < 0  # climbing back
    ctl.step(inputs(0.7, 10.0), 0.1)
    assert ctl.state is MissionState.SEARCH


# --- safety -------------------------------------------------------------------------------------------------------------------------------
def test_lost_link_lands_safe_then_aborts():
    ctl, link, now = make(MockDetector([]), MockOCR([]))
    ctl.start()
    ctl.step(inputs(0, 10.0), 0.1)
    assert ctl.state is MissionState.SEARCH
    now["t"] = 5.0  # no heartbeat for 5 s > 3 s
    assert ctl.step(inputs(5.0, 10.0), 0.1) is None
    assert ctl.state is MissionState.LAND_SAFE and ctl.abort_reason == "lost link"
    assert link.modes[-1] == "LAND" and link.failsafe_fired
    ctl.step(inputs(20.0, 0.0, landed=True), 0.1)
    assert ctl.state is MissionState.ABORT and "lost link" in ctl.history[-1].reason


def test_battery_at_reserve_lands_safe():
    ctl, link, _ = make(MockDetector([]), MockOCR([]), battery_reserve_fraction=0.10)
    ctl.start()
    ctl.step(inputs(0, 10.0, battery=0.5), 0.1)
    assert ctl.state is MissionState.SEARCH
    ctl.step(inputs(0.1, 10.0, battery=0.10), 0.1)
    assert ctl.state is MissionState.LAND_SAFE and "battery at reserve" in (ctl.abort_reason or "")
    assert link.modes[-1] == "LAND"
    # unknown battery is never treated as full: no transition, mission continues to command
    ctl2, link2, _ = make(MockDetector([]), MockOCR([]))
    ctl2.start()
    ctl2.step(inputs(0, 10.0, battery=None), 0.1)
    assert ctl2.state is MissionState.SEARCH


def test_search_timeout_lands_safe():
    ctl, link, _ = make(MockDetector([]), MockOCR([]), search_timeout_s=1.0)
    ctl.start()
    ctl.step(inputs(0, 10.0), 0.1)
    for i in range(12):
        ctl.step(inputs(0.1 * (i + 1), 10.0), 0.1)
    assert ctl.state is MissionState.LAND_SAFE and "search timeout" in (ctl.abort_reason or "")


def test_centring_setpoints_respect_build_limits_and_point_at_target():
    ctl, link, _ = make(MockDetector([[OFF_RIGHT]]), MockOCR([]), centring_gain=50.0, centre_frames=100)
    ctl.start()
    ctl.step(inputs(0, 10.0), 0.1)
    ctl.step(inputs(0.1, 10.0), 0.1)
    sps = [ctl.step(inputs(0.2 + i / 10, 10.0), 0.1) for i in range(5)]
    assert all(sp is not None and sp.body_frame for sp in sps)
    assert all(sp.horizontal_speed() <= link.limits.max_speed_ms + 1e-9 for sp in sps)
    assert sps[-1].vy > 0 and abs(sps[-1].vx) < 1e-6  # target to the right -> fly right


# --- OCR matching rule ------------------------------------------------------------------------------------------------------------------------
def test_ocr_match_logic():
    assert text_matches(OcrResult("rf-42", 0.9), "RF 42")
    assert text_matches(OcrResult("RF42", 0.9), "RF-42")
    assert not text_matches(OcrResult("RF-42", 0.3), "RF-42")  # confidence
    assert not text_matches(OcrResult("", 0.9), "RF-42")
    assert not text_matches(OcrResult("RF-43", 0.9), "RF-42")  # 5 chars: no edits allowed
    assert text_matches(OcrResult("ABCDEF-12345X", 0.9), "ABCDEF-123456")  # 12 chars: 2 edits allowed
    assert text_matches(OcrResult("A8CDEF-12345G", 0.9), "ABCDEF-123456")  # B/8 and 6/G confusables fold
    assert not text_matches(OcrResult("ZZZZZZ-ZZZZZZ", 0.9), "ABCDEF-123456")
    assert text_matches(OcrResult("RF-43", 0.9), "RF-42", max_edit_distance=1)
