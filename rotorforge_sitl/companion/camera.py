"""Camera interfaces for the companion computer and a synthetic image stream for simulation (docs/SERVICE.md SIT-007).

``FrameSource`` is what the mission reads frames from. Implementations:

* ``ImageStreamStub``: renders greyscale frames of a flat ground with one bright rectangular target whose
  image position follows the simulated vehicle offset and altitude through a pinhole camera model, so a
  detector sees the target move as the vehicle moves. Deterministic; numpy only.
* ``OpenCvFrameSource``: a USB/MIPI camera through OpenCV (``cv2``), imported lazily; raises
  ``CameraUnavailable`` when cv2 or the device is missing.

A Gazebo camera plugin is not provided here (SITL + stub is the simulation path); the interface is the
seam where one would plug in.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np


class CameraUnavailable(RuntimeError):
    """The camera backend or device cannot be opened."""


@dataclass(frozen=True)
class Frame:
    data: np.ndarray  # H x W (grey) or H x W x 3 uint8
    timestamp_s: float
    seq: int

    @property
    def height(self) -> int:
        return int(self.data.shape[0])

    @property
    def width(self) -> int:
        return int(self.data.shape[1])


class FrameSource(Protocol):
    def read(self) -> Frame | None: ...
    def close(self) -> None: ...


@dataclass(frozen=True)
class CameraModel:
    """Pinhole camera looking straight down: horizontal field of view and image size."""

    width_px: int = 320
    height_px: int = 240
    hfov_deg: float = 70.0

    def focal_px(self) -> float:
        return (self.width_px / 2.0) / math.tan(math.radians(self.hfov_deg) / 2.0)

    def ground_to_pixel(self, dx_m: float, dy_m: float, altitude_m: float) -> tuple[float, float]:
        """Ground offset (forward x, right y) of a point relative to the nadir -> pixel (u right, v down). Needs altitude > 0."""
        f = self.focal_px()
        alt = max(altitude_m, 0.05)
        return self.width_px / 2.0 + f * dy_m / alt, self.height_px / 2.0 - f * dx_m / alt

    def pixel_offset_to_ground(self, u_norm: float, v_norm: float, altitude_m: float) -> tuple[float, float]:
        """Normalised image centre offset (u right, v down in -0.5..0.5 of the image) -> ground offset (forward, right) in metres."""
        f = self.focal_px()
        return (-v_norm * self.height_px) * altitude_m / f, (u_norm * self.width_px) * altitude_m / f

    def ground_footprint_m(self, altitude_m: float) -> tuple[float, float]:
        """Width and height of the ground seen at ``altitude_m``."""
        w = 2.0 * altitude_m * math.tan(math.radians(self.hfov_deg) / 2.0)
        return w, w * self.height_px / self.width_px


class ImageStreamStub:
    """Synthetic nadir camera. ``vehicle_state`` returns (x_m, y_m, altitude_m) of the vehicle over the ground each frame;
    the target sits at ``target_xy_m`` with side ``target_size_m``; pixels of the target are ``target_level``, the ground
    ``ground_level``. ``timestamp`` advances by 1/fps per frame."""

    def __init__(self, vehicle_state: Callable[[], tuple[float, float, float]], target_xy_m: tuple[float, float] = (0.0, 0.0), target_size_m: float = 1.0,
                 camera: CameraModel | None = None, fps: float = 10.0, ground_level: int = 60, target_level: int = 255) -> None:
        self.vehicle_state = vehicle_state
        self.target_xy_m = target_xy_m
        self.target_size_m = target_size_m
        self.camera = camera or CameraModel()
        self.fps = fps
        self.ground_level = ground_level
        self.target_level = target_level
        self._seq = 0
        self._closed = False

    def read(self) -> Frame | None:
        if self._closed:
            return None
        x, y, alt = self.vehicle_state()
        cam = self.camera
        img = np.full((cam.height_px, cam.width_px), self.ground_level, dtype=np.uint8)
        half = self.target_size_m / 2.0
        tx, ty = self.target_xy_m[0] - x, self.target_xy_m[1] - y  # target relative to the vehicle (forward, right)
        u0, v0 = cam.ground_to_pixel(tx + half, ty - half, alt)  # top-left in image (forward edge is up in the image)
        u1, v1 = cam.ground_to_pixel(tx - half, ty + half, alt)
        c0, c1 = math.floor(min(u0, u1)), math.ceil(max(u0, u1))
        r0, r1 = math.floor(min(v0, v1)), math.ceil(max(v0, v1))
        c0, c1 = max(0, c0), min(cam.width_px, c1)
        r0, r1 = max(0, r0), min(cam.height_px, r1)
        if c1 > c0 and r1 > r0:
            img[r0:r1, c0:c1] = self.target_level
        frame = Frame(data=img, timestamp_s=self._seq / self.fps, seq=self._seq)
        self._seq += 1
        return frame

    def close(self) -> None:
        self._closed = True


class OpenCvFrameSource:
    """USB or MIPI camera through OpenCV's VideoCapture (device index or GStreamer pipeline string). cv2 is imported on open."""

    def __init__(self, device: int | str = 0, camera: CameraModel | None = None) -> None:
        self.device = device
        self.camera = camera or CameraModel()
        self._cap: Any = None
        self._seq = 0

    def open(self) -> None:
        try:
            import cv2  # type: ignore[import-not-found]
        except Exception as exc:
            raise CameraUnavailable(f"OpenCV not importable: {exc}") from exc
        self._cap = cv2.VideoCapture(self.device)
        if not self._cap.isOpened():
            raise CameraUnavailable(f"camera {self.device!r} did not open")

    def read(self) -> Frame | None:
        if self._cap is None:
            self.open()
        import time

        ok, img = self._cap.read()
        if not ok:
            return None
        frame = Frame(data=np.asarray(img), timestamp_s=time.monotonic(), seq=self._seq)
        self._seq += 1
        return frame

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
