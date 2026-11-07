"""Fibre AI ground station: detector on the ground video, stick commands out (docs/SERVICE.md SIT-008).

The station sees what the human pilot sees (the fibre ground unit's video) and moves the sticks the
human would move: a proportional controller centres the detected target under the aircraft by rolling and
pitching, with the throttle at mid-stick so an altitude-holding mode (ALT_HOLD / LOITER) keeps height. Stick
deflection is bounded from the build: the autopilot maps full stick to ANGLE_MAX, so the allowed deflection
is ``min(1, max_tilt_deg / angle_max_deg)`` with ``max_tilt_deg`` from ``Limits.from_build``.

Lost video: sticks go neutral at once; after ``video_lost_land_s`` the mode channel is switched to the LAND
position (and SBUS frames carry the failsafe flag). Nothing here changes the aircraft: the output is RC.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..companion.camera import CameraModel, Frame
from ..companion.link import Limits
from ..companion.perception import Detection, Detector
from .input_bridge import InputBridge


@dataclass(frozen=True)
class StickCommand:
    """Normalised sticks: roll/pitch/yaw in -1..1 (right / forward / clockwise positive), throttle 0..1, plus aux channel values in us."""

    roll: float = 0.0
    pitch: float = 0.0
    throttle: float = 0.5
    yaw: float = 0.0
    aux_us: tuple[int, ...] = ()
    landing: bool = False

    def to_channels_us(self) -> list[int]:
        """AETR order: aileron (roll), elevator (pitch), throttle, rudder (yaw), then aux channels."""
        def axis(v: float) -> int:
            return round(1500 + 500 * max(-1.0, min(1.0, v)))

        thr = round(1000 + 1000 * max(0.0, min(1.0, self.throttle)))
        return [axis(self.roll), axis(self.pitch), thr, axis(self.yaw), *self.aux_us]


@dataclass(frozen=True)
class StationConfig:
    max_stick: float  # 0..1 deflection limit, from the build (see station_config_from_build)
    angle_max_deg: float = 30.0  # what full stick commands in the autopilot (ArduPilot ANGLE_MAX default)
    gain_per_m: float = 0.15  # stick fraction per metre of ground offset
    gain_per_norm: float = 1.0  # stick fraction per unit of normalised image offset when altitude is unknown
    hover_throttle: float = 0.5  # mid-stick holds altitude in ALT_HOLD / LOITER
    video_timeout_s: float = 1.0  # no frame for this long -> neutral sticks
    video_lost_land_s: float = 5.0  # no frame for this long -> LAND
    mode_channel_us: tuple[int, int] = (1000, 2000)  # aux channel values: (normal mode position, LAND position)
    target_label: str = "target"
    min_confidence: float = 0.5
    origin: dict[str, str] = field(default_factory=dict, compare=False)


def station_config_from_build(build: Any, params: dict[str, Any] | None = None, **over: Any) -> StationConfig:
    """Stick limit from the build's tilt limit against the autopilot's full-stick angle."""
    limits = Limits.from_build(build, params)
    params = params or {}
    angle_max = float(params["ANGLE_MAX"]) / 100.0 if "ANGLE_MAX" in params else 30.0
    max_stick = min(1.0, limits.max_tilt_deg / angle_max) if angle_max > 0 else 1.0
    origin = {"max_stick": f"min(1, max_tilt {limits.max_tilt_deg:.1f} deg / ANGLE_MAX {angle_max:.0f} deg); max_tilt from {limits.origin.get('max_tilt_deg', '?')}"}
    return StationConfig(max_stick=max_stick, angle_max_deg=angle_max, origin=origin, **over)


class GroundStation:
    """Detector in, stick frames out. ``step(frame, altitude_m, t)`` returns the StickCommand it sent through the bridge."""

    def __init__(self, detector: Detector, bridge: InputBridge, config: StationConfig, camera: CameraModel | None = None) -> None:
        self.detector = detector
        self.bridge = bridge
        self.config = config
        self.camera = camera or CameraModel()
        self.last_frame_t: float | None = None
        self.last_detection: Detection | None = None
        self.commands: list[StickCommand] = []

    def _clamp(self, v: float) -> float:
        m = self.config.max_stick
        return max(-m, min(m, v))

    def command_for(self, detection: Detection | None, altitude_m: float | None) -> StickCommand:
        """Sticks for one detection (None -> neutral hover)."""
        cfg = self.config
        if detection is None:
            return StickCommand(throttle=cfg.hover_throttle, aux_us=(cfg.mode_channel_us[0],))
        cx, cy = detection.centre()
        u, v = cx - 0.5, cy - 0.5
        if altitude_m is not None and altitude_m > 0:
            forward_m, right_m = self.camera.pixel_offset_to_ground(u, v, altitude_m)
            roll, pitch = cfg.gain_per_m * right_m, cfg.gain_per_m * forward_m
        else:
            roll, pitch = cfg.gain_per_norm * u, -cfg.gain_per_norm * v
        return StickCommand(roll=self._clamp(roll), pitch=self._clamp(pitch), throttle=cfg.hover_throttle, aux_us=(cfg.mode_channel_us[0],))

    def step(self, frame: Frame | None, altitude_m: float | None, t: float) -> StickCommand:
        cfg = self.config
        if frame is not None:
            self.last_frame_t = t
            dets = [d for d in self.detector.detect(frame) if d.label == cfg.target_label and d.confidence >= cfg.min_confidence]
            self.last_detection = max(dets, key=lambda d: d.confidence) if dets else None
            cmd = self.command_for(self.last_detection, altitude_m)
            failsafe = False
        else:
            since = (t - self.last_frame_t) if self.last_frame_t is not None else float("inf")
            if since >= cfg.video_lost_land_s:
                cmd = StickCommand(throttle=cfg.hover_throttle, aux_us=(cfg.mode_channel_us[1],), landing=True)
                failsafe = True
            elif since >= cfg.video_timeout_s:
                cmd = StickCommand(throttle=cfg.hover_throttle, aux_us=(cfg.mode_channel_us[0],))
                failsafe = False
            else:
                cmd = self.command_for(self.last_detection, altitude_m)
                failsafe = False
        self.bridge.send(cmd.to_channels_us(), failsafe=failsafe)
        self.commands.append(cmd)
        return cmd
