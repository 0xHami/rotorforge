"""SIT-006 (detector/OCR backends) and SIT-007 (frames flow from the image stream to the detector and close the loop with the mission)."""
from __future__ import annotations

import math
import os
from types import SimpleNamespace

import numpy as np
import pytest

from rotorforge_sitl.companion.camera import CameraModel, CameraUnavailable, Frame, ImageStreamStub, OpenCvFrameSource
from rotorforge_sitl.companion.link import FakeLink, Limits
from rotorforge_sitl.companion.mission import MissionConfig, MissionController, MissionInputs, MissionState
from rotorforge_sitl.companion.perception import Detection, MockDetector, MockOCR, OcrResult, PerceptionUnavailable, ThresholdDetector, YoloDetector


# --- mocks ------------------------------------------------------------------------------------------------------------------
def test_mock_detector_and_ocr_follow_their_scripts():
    d1, d2 = Detection("target", 0.9, (0, 0, 0.1, 0.1)), Detection("target", 0.8, (0.5, 0.5, 0.6, 0.6))
    det = MockDetector([[d1], [], [d2]])
    assert det.detect(None) == [d1] and det.detect(None) == [] and det.detect(None) == [d2] and det.detect(None) == [d2]
    assert det.calls == 4
    fn = MockDetector(lambda f: [d1] if f == "yes" else [])
    assert fn.detect("yes") == [d1] and fn.detect("no") == []
    ocr = MockOCR([OcrResult("A", 0.5)])
    assert ocr.read(None) == OcrResult("A", 0.5) and ocr.read(None).text == "A"
    assert MockOCR([]).read(None) == OcrResult("", 0.0)
    assert d2.centre() == (0.55, 0.55) and d2.area() == pytest.approx(0.01)


# --- camera model ----------------------------------------------------------------------------------------------------------------
def test_camera_model_pixel_ground_round_trip():
    cam = CameraModel(width_px=320, height_px=240, hfov_deg=70)
    u, v = cam.ground_to_pixel(2.0, -1.0, 10.0)  # 2 m forward, 1 m left
    assert v < 120 and u < 160  # forward is up, left is left
    fwd, right = cam.pixel_offset_to_ground(u / 320 - 0.5, v / 240 - 0.5, 10.0)
    assert fwd == pytest.approx(2.0) and right == pytest.approx(-1.0)
    w, h = cam.ground_footprint_m(10.0)
    assert w == pytest.approx(2 * 10 * math.tan(math.radians(35))) and h == pytest.approx(w * 0.75)


# --- synthetic stream + threshold detector -------------------------------------------------------------------------------------------
def test_threshold_detector_finds_the_stub_target_under_the_vehicle():
    stub = ImageStreamStub(lambda: (0.0, 0.0, 10.0), target_xy_m=(0.0, 0.0), target_size_m=1.0)
    frame = stub.read()
    assert isinstance(frame, Frame) and frame.seq == 0 and frame.data.dtype == np.uint8
    dets = ThresholdDetector().detect(frame)
    assert len(dets) == 1
    cx, cy = dets[0].centre()
    assert cx == pytest.approx(0.5, abs=0.02) and cy == pytest.approx(0.5, abs=0.02) and dets[0].confidence > 0.9
    assert stub.read().seq == 1
    stub.close()
    assert stub.read() is None


def test_stub_target_moves_opposite_to_the_vehicle_and_grows_when_lower():
    det = ThresholdDetector()
    # vehicle 2 m ahead of the target -> the target appears behind (lower in the image)
    behind = det.detect(ImageStreamStub(lambda: (2.0, 0.0, 10.0)).read())[0]
    assert behind.centre()[1] > 0.5 and abs(behind.centre()[0] - 0.5) < 0.01
    # vehicle 1 m left of the target -> the target appears to the right
    right = det.detect(ImageStreamStub(lambda: (0.0, -1.0, 10.0)).read())[0]
    assert right.centre()[0] > 0.5
    high = det.detect(ImageStreamStub(lambda: (0.0, 0.0, 10.0)).read())[0]
    low = det.detect(ImageStreamStub(lambda: (0.0, 0.0, 3.0)).read())[0]
    assert low.area() > high.area() * 5
    # out of view -> no detection, never a fabricated one
    assert det.detect(ImageStreamStub(lambda: (50.0, 0.0, 10.0)).read()) == []


def test_frames_flow_from_stream_to_detector_to_mission_and_close_the_loop():
    """SIT-007 end to end: the stub renders what the simulated vehicle sees, the detector finds it, the mission steers the fake link, the
    vehicle (integrating the sent setpoints) ends over the target and lands on it."""
    state = {"x": 3.0, "y": -2.0, "alt": 10.0}
    stub = ImageStreamStub(lambda: (state["x"], state["y"], state["alt"]), target_xy_m=(0.0, 0.0), target_size_m=1.0)
    link = FakeLink(Limits.from_build(SimpleNamespace(performance=SimpleNamespace(cruise_speed_kmh=36.0, climb_rate_ms=3.0, twr_derated=2.0))), clock=lambda: state.get("t", 0.0))
    link.connect()
    cfg = MissionConfig(target_text="RF-42", search_alt_m=10.0, confirm_alt_m=3.0, centre_frames=3, lost_frames=5, centring_gain=0.8)
    ctl = MissionController(link, ThresholdDetector(), MockOCR([OcrResult("RF-42", 0.95)]), cfg, camera=stub.camera)
    ctl.start()
    dt, t = 0.1, 0.0
    for _ in range(600):
        t += dt
        state["t"] = t
        link.feed_heartbeat()  # the autopilot's 1 Hz heartbeat, as the real link would hear it
        frame = stub.read()
        landed = state["alt"] <= 0.05
        sp = ctl.step(MissionInputs(t=t, frame=frame, rel_alt_m=state["alt"], battery_remaining_fraction=0.8, landed=landed), dt)
        if sp is not None:  # body frame with yaw 0: x forward = +x, y right = +y, z down
            state["x"] += sp.vx * dt
            state["y"] += sp.vy * dt
            state["alt"] = max(0.0, state["alt"] - sp.vz * dt)
        elif ctl.state is MissionState.LAND_ON_TARGET and "LAND" in link.modes:
            state["alt"] = max(0.0, state["alt"] - 0.5 * dt)  # the autopilot's LAND mode
        if ctl.state is MissionState.DONE:
            break
    assert ctl.state is MissionState.DONE, ctl.summary()
    assert abs(state["x"]) < 0.3 and abs(state["y"]) < 0.3, state
    seen = [tr.dst for tr in ctl.history]
    assert seen == [MissionState.ASCEND, MissionState.SEARCH, MissionState.CANDIDATE, MissionState.DESCEND_CONFIRM, MissionState.OCR_MATCH, MissionState.LAND_ON_TARGET, MissionState.DONE]
    assert all(s.horizontal_speed() <= link.limits.max_speed_ms + 1e-9 and -link.limits.max_climb_ms - 1e-9 <= s.vz <= link.limits.max_descent_ms + 1e-9 for s in link.sent)


# --- optional backends --------------------------------------------------------------------------------------------------------------------
def test_yolo_backend_reports_why_it_is_unavailable(tmp_path):
    ok, why = YoloDetector.available(None)
    assert not ok and "weights" in why
    ok, why = YoloDetector.available(tmp_path / "missing.pt")
    assert not ok and "not found" in why
    det = YoloDetector(tmp_path / "missing.pt")
    with pytest.raises(PerceptionUnavailable):
        det.detect(np.zeros((8, 8), dtype=np.uint8))


WEIGHTS = os.environ.get("ROTORFORGE_YOLO_WEIGHTS")
_yolo_ok, _yolo_why = YoloDetector.available(WEIGHTS)


@pytest.mark.skipif(not _yolo_ok, reason=f"YOLOv8 backend: {_yolo_why}")
def test_yolo_backend_smoke_on_a_synthetic_frame():
    det = YoloDetector(WEIGHTS)
    frame = ImageStreamStub(lambda: (0.0, 0.0, 10.0)).read()
    out = det.detect(frame)
    assert isinstance(out, list) and all(isinstance(d, Detection) and 0 <= d.box[0] <= d.box[2] <= 1 for d in out)


def test_opencv_source_is_unavailable_without_cv2_or_device():
    src = OpenCvFrameSource(device=9999)
    with pytest.raises(CameraUnavailable):
        src.open()
