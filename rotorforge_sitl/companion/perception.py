"""Detector and OCR interfaces for the companion computer (docs/SERVICE.md SIT-006), mocks, and OCR text matching.

The mission state machine only sees ``Detector.detect(frame)`` and ``OCR.read(frame, box)``. Backends:

* ``MockDetector`` / ``MockOCR``: scripted answers for unit tests.
* ``ThresholdDetector``: a deterministic bright-blob detector (numpy only) that finds the target the
  ``ImageStreamStub`` renders, so the end-to-end simulation (SIT-007) runs without any ML dependency.
* ``YoloDetector``: YOLOv8 through the optional ``ultralytics`` package, imported lazily; ``available()``
  says whether the import and the weights file are present so tests can skip with a reason.

Boxes are normalised image coordinates (x0, y0, x1, y1 in 0..1, origin top-left). Nothing here invents a
detection: a backend that cannot run raises ``PerceptionUnavailable`` rather than returning an empty list.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np


class PerceptionUnavailable(RuntimeError):
    """A backend's dependency or weights file is missing."""


@dataclass(frozen=True)
class Detection:
    label: str
    confidence: float
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 normalised

    def centre(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.box
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)

    def area(self) -> float:
        x0, y0, x1, y1 = self.box
        return max(0.0, x1 - x0) * max(0.0, y1 - y0)


@dataclass(frozen=True)
class OcrResult:
    text: str
    confidence: float


class Detector(Protocol):
    def detect(self, frame: Any) -> list[Detection]: ...


class OCR(Protocol):
    def read(self, frame: Any, box: tuple[float, float, float, float] | None = None) -> OcrResult: ...


# --- mocks ----------------------------------------------------------------------------------------------------
class MockDetector:
    """Returns scripted detections: a sequence consumed one entry per call (the last entry repeats), or a callable of the frame."""

    def __init__(self, script: Sequence[list[Detection]] | Callable[[Any], list[Detection]]) -> None:
        self._script = script
        self._i = 0
        self.calls = 0

    def detect(self, frame: Any) -> list[Detection]:
        self.calls += 1
        if callable(self._script):
            return list(self._script(frame))
        if not self._script:
            return []
        out = self._script[min(self._i, len(self._script) - 1)]
        self._i += 1
        return list(out)


class MockOCR:
    """Returns scripted OCR results, one per call (the last repeats)."""

    def __init__(self, script: Sequence[OcrResult]) -> None:
        self._script = list(script)
        self._i = 0
        self.calls = 0

    def read(self, frame: Any, box: tuple[float, float, float, float] | None = None) -> OcrResult:
        self.calls += 1
        if not self._script:
            return OcrResult("", 0.0)
        out = self._script[min(self._i, len(self._script) - 1)]
        self._i += 1
        return out


# --- deterministic numpy detector --------------------------------------------------------------------------------
class ThresholdDetector:
    """Bright-blob detector on a greyscale uint8 frame: pixels above ``threshold`` form the target; the box is their extent.

    Confidence is the fill ratio of the box (1.0 for a solid rectangle). Assumes one target in view; a frame without
    bright pixels gives no detection. This is the detector the synthetic image stream is built for.
    """

    def __init__(self, label: str = "target", threshold: int = 200, min_pixels: int = 16) -> None:
        self.label = label
        self.threshold = threshold
        self.min_pixels = min_pixels

    def detect(self, frame: Any) -> list[Detection]:
        img = np.asarray(frame.data if hasattr(frame, "data") else frame)
        if img.ndim == 3:
            img = img.mean(axis=2)
        mask = img >= self.threshold
        n = int(mask.sum())
        if n < self.min_pixels:
            return []
        ys, xs = np.nonzero(mask)
        h, w = img.shape[:2]
        x0, x1 = xs.min() / w, (xs.max() + 1) / w
        y0, y1 = ys.min() / h, (ys.max() + 1) / h
        fill = n / max(1.0, (xs.max() + 1 - xs.min()) * (ys.max() + 1 - ys.min()))
        return [Detection(self.label, float(min(1.0, fill)), (float(x0), float(y0), float(x1), float(y1)))]


# --- YOLOv8 (optional) ------------------------------------------------------------------------------------------------
class YoloDetector:
    """YOLOv8 detector through ``ultralytics`` (optional dependency, imported on first use).

    ``weights`` is a path to a .pt file; ``classes`` restricts the labels returned. ``available()`` is the test gate.
    """

    def __init__(self, weights: str | Path, classes: Sequence[str] | None = None, confidence: float = 0.25, device: str | None = None) -> None:
        self.weights = Path(weights)
        self.classes = set(classes) if classes else None
        self.confidence = confidence
        self.device = device
        self._model: Any = None

    @staticmethod
    def available(weights: str | Path | None) -> tuple[bool, str]:
        """(True, '') when ultralytics imports and the weights file exists; otherwise (False, reason)."""
        if not weights:
            return False, "no YOLO weights given (set ROTORFORGE_YOLO_WEIGHTS)"
        if not Path(weights).exists():
            return False, f"weights file {weights} not found"
        try:
            import ultralytics  # noqa: F401
        except Exception as exc:
            return False, f"ultralytics not importable: {exc}"
        return True, ""

    def _load(self) -> Any:
        if self._model is None:
            ok, why = self.available(self.weights)
            if not ok:
                raise PerceptionUnavailable(why)
            from ultralytics import YOLO

            self._model = YOLO(str(self.weights))
        return self._model

    def detect(self, frame: Any) -> list[Detection]:
        model = self._load()
        img = np.asarray(frame.data if hasattr(frame, "data") else frame)
        if img.ndim == 2:
            img = np.stack([img] * 3, axis=2)
        results = model.predict(img, conf=self.confidence, verbose=False, device=self.device)
        out: list[Detection] = []
        h, w = img.shape[:2]
        for r in results:
            names = r.names
            for b in r.boxes:
                label = names[int(b.cls[0])]
                if self.classes and label not in self.classes:
                    continue
                x0, y0, x1, y1 = (float(v) for v in b.xyxy[0].tolist())
                out.append(Detection(label, float(b.conf[0]), (x0 / w, y0 / h, x1 / w, y1 / h)))
        return out


# --- OCR text matching -------------------------------------------------------------------------------------------------------
_CONFUSABLE = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6"})


def normalise_text(text: str, fold_confusables: bool = False) -> str:
    """Upper-case, keep letters and digits only; optionally fold the usual OCR confusables (O/0, I/1, S/5, B/8...) onto digits."""
    t = re.sub(r"[^A-Z0-9]", "", text.upper())
    return t.translate(_CONFUSABLE) if fold_confusables else t


def edit_distance(a: str, b: str) -> int:
    """Levenshtein distance."""
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def text_matches(read: OcrResult, target: str, *, min_confidence: float = 0.5, max_edit_distance: int | None = None) -> bool:
    """OCR match rule: confidence at least ``min_confidence`` and the normalised read within ``max_edit_distance`` of the
    normalised target (default: one edit per 6 characters of target, confusables folded on both sides). An empty read
    never matches."""
    if read.confidence < min_confidence:
        return False
    t = normalise_text(target, fold_confusables=True)
    r = normalise_text(read.text, fold_confusables=True)
    if not r or not t:
        return False
    allowed = max_edit_distance if max_edit_distance is not None else len(t) // 6
    return edit_distance(r, t) <= allowed
