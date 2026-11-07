"""Model 3 mission state machine for the companion computer (docs/SERVICE.md SIT-005).

States: IDLE -> ASCEND -> SEARCH -> CANDIDATE -> DESCEND_CONFIRM -> OCR_MATCH -> LAND_ON_TARGET -> DONE, with
LAND_SAFE (then ABORT) entered from any flying state on a lost link, battery at the reserve, a search timeout
or a failed command. A rejected OCR candidate goes back to ASCEND then SEARCH.

The controller is driven by ``step(inputs, dt)``: it reads one camera frame and the telemetry it is given,
runs the detector (and the OCR when confirming), and sends at most one velocity setpoint through the link
per step. The link bounds every setpoint (speed, climb, acceleration) from the build; the mission only
decides direction and intent. Detector and OCR are interfaces (``perception``); the camera model turns image
offsets into ground offsets at the current altitude.

Assumptions: nadir camera with its forward axis along the body x axis (setpoints for centring are sent in
the body frame); the autopilot's own failsafes (battery, RC) are configured by the generated parameter file
and act independently of this logic; the mission mirrors the battery reserve so that it stops commanding.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .camera import CameraModel, Frame
from .link import Link, Setpoint
from .perception import OCR, Detection, Detector, text_matches


class MissionState(str, Enum):
    IDLE = "IDLE"
    ASCEND = "ASCEND"
    SEARCH = "SEARCH"
    CANDIDATE = "CANDIDATE"
    DESCEND_CONFIRM = "DESCEND_CONFIRM"
    OCR_MATCH = "OCR_MATCH"
    LAND_ON_TARGET = "LAND_ON_TARGET"
    LAND_SAFE = "LAND_SAFE"
    ABORT = "ABORT"
    DONE = "DONE"


FLYING_STATES = {MissionState.ASCEND, MissionState.SEARCH, MissionState.CANDIDATE, MissionState.DESCEND_CONFIRM, MissionState.OCR_MATCH, MissionState.LAND_ON_TARGET}
TERMINAL_STATES = {MissionState.ABORT, MissionState.DONE}


@dataclass(frozen=True)
class MissionConfig:
    """Mission parameters. Speeds here are requests; the link clamps them to the build's limits."""

    target_text: str
    target_label: str = "target"
    search_alt_m: float = 10.0
    confirm_alt_m: float = 3.0
    land_handover_alt_m: float = 0.6  # below this the autopilot's LAND mode finishes the descent
    alt_tolerance_m: float = 0.5
    search_speed_ms: float = 2.0
    search_leg_m: float = 10.0  # expanding square: leg i is ceil((i+1)/2) legs long
    search_timeout_s: float = 300.0
    centre_tolerance: float = 0.05  # normalised image offset counted as centred
    centre_frames: int = 3  # consecutive centred frames before descending
    lost_frames: int = 10  # frames without the candidate before going back to search
    min_detection_confidence: float = 0.5
    min_ocr_confidence: float = 0.5
    ocr_attempts: int = 5
    centring_gain: float = 0.8  # m/s per metre of ground offset
    descent_speed_ms: float = 0.7
    climb_speed_ms: float = 1.5
    battery_reserve_fraction: float = 0.10  # from the requirement's reserve_pct; the autopilot's BATT_LOW_MAH mirrors it


@dataclass(frozen=True)
class MissionInputs:
    """What the companion knows at one step. ``battery_remaining_fraction`` is 0..1; None means unknown (never assumed full)."""

    t: float
    frame: Frame | None = None
    rel_alt_m: float | None = None
    battery_remaining_fraction: float | None = None
    landed: bool = False


@dataclass(frozen=True)
class Transition:
    t: float
    src: MissionState
    dst: MissionState
    reason: str


@dataclass
class Candidate:
    detection: Detection
    frames_lost: int = 0
    centred_frames: int = 0
    ocr_attempts: int = 0
    ocr_reads: list[str] = field(default_factory=list)


class MissionController:
    """The Model 3 mission. Construct with a link, a detector, an OCR and a config; call ``start()`` then ``step()`` per frame."""

    def __init__(self, link: Link, detector: Detector, ocr: OCR, config: MissionConfig, camera: CameraModel | None = None,
                 on_transition: Callable[[Transition], None] | None = None) -> None:
        self.link = link
        self.detector = detector
        self.ocr = ocr
        self.config = config
        self.camera = camera or CameraModel()
        self.on_transition = on_transition
        self.state = MissionState.IDLE
        self.history: list[Transition] = []
        self.candidate: Candidate | None = None
        self.rejected: list[Candidate] = []
        self.abort_reason: str | None = None
        self._search_t = 0.0
        self._leg_index = 0
        self._leg_elapsed = 0.0
        self._land_commanded = False

    # --- transitions -------------------------------------------------------------------------
    def _go(self, dst: MissionState, t: float, reason: str) -> None:
        tr = Transition(t, self.state, dst, reason)
        self.history.append(tr)
        self.state = dst
        if self.on_transition is not None:
            self.on_transition(tr)

    def start(self, t: float = 0.0) -> bool:
        """GUIDED, arm, take off to the search altitude. Any refusal aborts before leaving the ground."""
        if self.state is not MissionState.IDLE:
            raise RuntimeError(f"start() called in state {self.state.value}")
        if not self.link.set_mode("GUIDED"):
            self._abort(t, "GUIDED refused")
            return False
        if not self.link.arm():
            self._abort(t, "arming refused")
            return False
        if not self.link.takeoff(self.config.search_alt_m):
            self._abort(t, "takeoff refused")
            return False
        self._go(MissionState.ASCEND, t, "started")
        return True

    def _abort(self, t: float, reason: str) -> None:
        self.abort_reason = reason
        self._go(MissionState.ABORT, t, reason)

    def _land_safe(self, t: float, reason: str) -> None:
        self.abort_reason = reason
        if not self._land_commanded:
            self.link.land()
            self._land_commanded = True
        self._go(MissionState.LAND_SAFE, t, reason)

    # --- the loop ---------------------------------------------------------------------------------
    def step(self, inputs: MissionInputs, dt: float) -> Setpoint | None:
        """One control step. Returns the setpoint sent (after the link's bounding), or None when none was sent."""
        cfg = self.config
        t = inputs.t
        if self.state in TERMINAL_STATES or self.state is MissionState.IDLE:
            return None
        # safety first, in every flying state
        if self.state in FLYING_STATES:
            if not self.link.check_link() or self.link.link_lost():
                self._land_commanded = True  # the link already commanded LAND
                self._land_safe(t, "lost link")
                return None
            if inputs.battery_remaining_fraction is not None and inputs.battery_remaining_fraction <= cfg.battery_reserve_fraction:
                self._land_safe(t, f"battery at reserve ({inputs.battery_remaining_fraction:.0%} <= {cfg.battery_reserve_fraction:.0%})")
                return None
        if self.state is MissionState.LAND_SAFE:
            if inputs.landed:
                self._go(MissionState.ABORT, t, f"landed after: {self.abort_reason}")
            return None
        if self.state is MissionState.ASCEND:
            return self._step_ascend(inputs, dt)
        if self.state is MissionState.SEARCH:
            return self._step_search(inputs, dt)
        if self.state is MissionState.CANDIDATE:
            return self._step_candidate(inputs, dt)
        if self.state is MissionState.DESCEND_CONFIRM:
            return self._step_descend_confirm(inputs, dt)
        if self.state is MissionState.OCR_MATCH:
            return self._step_ocr(inputs, dt)
        if self.state is MissionState.LAND_ON_TARGET:
            return self._step_land_on_target(inputs, dt)
        return None

    # --- per-state ----------------------------------------------------------------------------------
    def _at_altitude(self, inputs: MissionInputs, target: float) -> bool:
        return inputs.rel_alt_m is not None and abs(inputs.rel_alt_m - target) <= self.config.alt_tolerance_m

    def _step_ascend(self, inputs: MissionInputs, dt: float) -> Setpoint | None:
        cfg = self.config
        if self._at_altitude(inputs, cfg.search_alt_m):
            self._search_t, self._leg_index, self._leg_elapsed = 0.0, 0, 0.0
            self._go(MissionState.SEARCH, inputs.t, f"at search altitude {cfg.search_alt_m:g} m")
            return None
        if inputs.rel_alt_m is None or inputs.rel_alt_m < cfg.search_alt_m - cfg.alt_tolerance_m:
            if self.history and self.history[-1].reason == "started" and inputs.rel_alt_m is not None and inputs.rel_alt_m < cfg.alt_tolerance_m:
                return None  # the GUIDED takeoff is climbing; sending setpoints would cancel it
            return self.link.send_velocity(Setpoint(vz=-cfg.climb_speed_ms, body_frame=True))
        return self.link.send_velocity(Setpoint(vz=cfg.descent_speed_ms, body_frame=True))

    def _detections(self, frame: Frame | None) -> list[Detection]:
        if frame is None:
            return []
        cfg = self.config
        return [d for d in self.detector.detect(frame) if d.label == cfg.target_label and d.confidence >= cfg.min_detection_confidence]

    def _step_search(self, inputs: MissionInputs, dt: float) -> Setpoint | None:
        cfg = self.config
        self._search_t += dt
        dets = self._detections(inputs.frame)
        if dets:
            best = max(dets, key=lambda d: d.confidence)
            self.candidate = Candidate(best)
            self._go(MissionState.CANDIDATE, inputs.t, f"detected {best.label} at {best.confidence:.2f}")
            return self.link.send_velocity(Setpoint(body_frame=True))
        if self._search_t > cfg.search_timeout_s:
            self._land_safe(inputs.t, f"search timeout after {cfg.search_timeout_s:g} s")
            return None
        # expanding square, time-based legs: forward, right, back x2, left x2, forward x3, ...
        leg_len = cfg.search_leg_m * math.ceil((self._leg_index + 1) / 2.0)
        leg_time = leg_len / max(cfg.search_speed_ms, 1e-6)
        heading = self._leg_index % 4
        vx, vy = [(1, 0), (0, 1), (-1, 0), (0, -1)][heading]
        self._leg_elapsed += dt
        if self._leg_elapsed >= leg_time:
            self._leg_index += 1
            self._leg_elapsed = 0.0
        return self.link.send_velocity(Setpoint(vx=vx * cfg.search_speed_ms, vy=vy * cfg.search_speed_ms, body_frame=True))

    def _centring_setpoint(self, det: Detection, alt_m: float | None, vz: float = 0.0) -> tuple[Setpoint, bool]:
        """Velocity towards the detection; True when it is within the centre tolerance."""
        cfg = self.config
        cx, cy = det.centre()
        u, v = cx - 0.5, cy - 0.5
        centred = abs(u) <= cfg.centre_tolerance and abs(v) <= cfg.centre_tolerance
        alt = alt_m if alt_m is not None else cfg.search_alt_m
        forward_m, right_m = self.camera.pixel_offset_to_ground(u, v, alt)
        return Setpoint(vx=cfg.centring_gain * forward_m, vy=cfg.centring_gain * right_m, vz=vz, body_frame=True), centred

    def _track(self, inputs: MissionInputs) -> Detection | None:
        """Update the candidate with this frame's best detection; None (and a lost-frame count) when it is missing."""
        assert self.candidate is not None
        dets = self._detections(inputs.frame)
        if not dets:
            self.candidate.frames_lost += 1
            return None
        self.candidate.frames_lost = 0
        self.candidate.detection = max(dets, key=lambda d: d.confidence)
        return self.candidate.detection

    def _step_candidate(self, inputs: MissionInputs, dt: float) -> Setpoint | None:
        cfg = self.config
        det = self._track(inputs)
        if det is None:
            if self.candidate is not None and self.candidate.frames_lost >= cfg.lost_frames:
                self._go(MissionState.SEARCH, inputs.t, f"candidate lost for {cfg.lost_frames} frames")
                self.candidate = None
            return self.link.send_velocity(Setpoint(body_frame=True))
        sp, centred = self._centring_setpoint(det, inputs.rel_alt_m)
        assert self.candidate is not None
        self.candidate.centred_frames = self.candidate.centred_frames + 1 if centred else 0
        if self.candidate.centred_frames >= cfg.centre_frames:
            self._go(MissionState.DESCEND_CONFIRM, inputs.t, f"centred for {cfg.centre_frames} frames")
        return self.link.send_velocity(sp)

    def _step_descend_confirm(self, inputs: MissionInputs, dt: float) -> Setpoint | None:
        cfg = self.config
        det = self._track(inputs)
        if det is None:
            if self.candidate is not None and self.candidate.frames_lost >= cfg.lost_frames:
                self.candidate = None
                self._go(MissionState.ASCEND, inputs.t, "candidate lost while descending")
            return self.link.send_velocity(Setpoint(body_frame=True))
        if inputs.rel_alt_m is not None and inputs.rel_alt_m <= cfg.confirm_alt_m + cfg.alt_tolerance_m:
            self._go(MissionState.OCR_MATCH, inputs.t, f"at confirm altitude {cfg.confirm_alt_m:g} m")
            sp, _ = self._centring_setpoint(det, inputs.rel_alt_m)
            return self.link.send_velocity(sp)
        sp, _ = self._centring_setpoint(det, inputs.rel_alt_m, vz=cfg.descent_speed_ms)
        return self.link.send_velocity(sp)

    def _step_ocr(self, inputs: MissionInputs, dt: float) -> Setpoint | None:
        cfg = self.config
        det = self._track(inputs)
        cand = self.candidate
        assert cand is not None
        if det is None or inputs.frame is None:
            if cand.frames_lost >= cfg.lost_frames:
                self.candidate = None
                self._go(MissionState.ASCEND, inputs.t, "candidate lost before OCR")
            return self.link.send_velocity(Setpoint(body_frame=True))
        read = self.ocr.read(inputs.frame, det.box)
        cand.ocr_attempts += 1
        cand.ocr_reads.append(read.text)
        sp, _ = self._centring_setpoint(det, inputs.rel_alt_m)
        if text_matches(read, cfg.target_text, min_confidence=cfg.min_ocr_confidence):
            self._go(MissionState.LAND_ON_TARGET, inputs.t, f"OCR matched {read.text!r} to {cfg.target_text!r} at {read.confidence:.2f}")
            return self.link.send_velocity(sp)
        if cand.ocr_attempts >= cfg.ocr_attempts:
            self.rejected.append(cand)
            self.candidate = None
            self._go(MissionState.ASCEND, inputs.t, f"OCR mismatch after {cand.ocr_attempts} reads: {cand.ocr_reads}")
            return self.link.send_velocity(Setpoint(vz=-cfg.climb_speed_ms, body_frame=True))
        return self.link.send_velocity(sp)

    def _step_land_on_target(self, inputs: MissionInputs, dt: float) -> Setpoint | None:
        cfg = self.config
        if inputs.landed:
            self._go(MissionState.DONE, inputs.t, "landed on target")
            return None
        if self._land_commanded:
            return None
        if inputs.rel_alt_m is not None and inputs.rel_alt_m <= cfg.land_handover_alt_m:
            self.link.land()
            self._land_commanded = True
            return None
        det = self._track(inputs)
        if det is None:
            return self.link.send_velocity(Setpoint(vz=cfg.descent_speed_ms, body_frame=True))
        sp, _ = self._centring_setpoint(det, inputs.rel_alt_m, vz=cfg.descent_speed_ms)
        return self.link.send_velocity(sp)

    # --- introspection ------------------------------------------------------------------------------------
    def transitions(self) -> list[tuple[str, str]]:
        return [(tr.src.value, tr.dst.value) for tr in self.history]

    def summary(self) -> dict[str, Any]:
        return {"state": self.state.value, "abort_reason": self.abort_reason, "transitions": self.transitions(), "rejected": len(self.rejected)}
