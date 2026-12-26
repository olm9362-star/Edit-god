"""Global motion estimation (phase correlation) and motion characterisation.

On tiny grayscale frames, phase correlation gives a reliable per-frame
translation estimate.  That lets EDIT GOD describe *how* a shot moves instead
of merely noting that pixels changed:

* **shake / hand-held** – high-frequency oscillation of the translation vector;
* **whip pan** – a large, sustained translation in one direction;
* **static camera** – near-zero translation with residual cut noise removed;
* **speed ramp proxy** – translation energy accelerating inside a single shot.

Without numpy the module reports ``available: False`` rather than guessing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

from . import media

try:
    import numpy as _np
except Exception:  # pragma: no cover
    _np = None


@dataclass
class FrameMotion:
    index: int
    dx: float
    dy: float
    confidence: float
    magnitude: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"index": self.index, "dx": round(self.dx, 3), "dy": round(self.dy, 3),
                "magnitude": round(self.magnitude, 3),
                "confidence": round(self.confidence, 3)}


def phase_correlation(a: "Any", b: "Any") -> tuple[float, float, float]:
    """Return ``(dx, dy, confidence)`` between two equally sized 2-D arrays."""
    if _np is None:
        raise RuntimeError("numpy required for phase correlation")
    height, width = a.shape
    win = _np.outer(_np.hanning(height), _np.hanning(width)).astype(_np.float32)
    fa = _np.fft.rfft2(a.astype(_np.float32) * win)
    fb = _np.fft.rfft2(b.astype(_np.float32) * win)
    cross = fa * _np.conj(fb)
    magnitude = _np.abs(cross)
    magnitude[magnitude < 1e-6] = 1e-6
    corr = _np.fft.irfft2(cross / magnitude, s=(height, width))
    peak_idx = int(_np.argmax(corr))
    dy, dx = divmod(peak_idx, corr.shape[1])
    if dx > width // 2:
        dx -= width
    if dy > height // 2:
        dy -= height
    peak = float(corr.max())
    spread = float(_np.std(corr)) or 1e-6
    confidence = max(0.0, min(1.0, (peak / spread) / 12.0))
    return float(dx), float(dy), confidence


def global_motion(frames: Sequence[media.Frame]) -> list[FrameMotion]:
    """Per-frame translation series. Empty list when numpy is unavailable."""
    if _np is None or len(frames) < 2:
        return []
    series = [FrameMotion(index=0, dx=0.0, dy=0.0, confidence=0.0)]
    for i in range(1, len(frames)):
        a, b = frames[i - 1].to_numpy(), frames[i].to_numpy()
        if a.shape != b.shape:
            continue
        dx, dy, conf = phase_correlation(a, b)
        series.append(FrameMotion(index=i, dx=dx, dy=dy, confidence=conf,
                                  magnitude=math.hypot(dx, dy)))
    return series


def available() -> bool:
    return _np is not None


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def characterise(motions: Sequence[FrameMotion], start: int, end: int,
                 width: int = 1) -> dict[str, Any]:
    """Describe camera behaviour inside frame range ``[start, end]``."""
    if not motions:
        return {
            "measured": False,
            "reason": "global motion requires numpy",
        }
    window = [m for m in motions if start <= m.index <= end]
    if len(window) < 2:
        return {"measured": True, "label": "static", "dx_mean": 0.0, "dy_mean": 0.0,
                "magnitude_mean": 0.0, "shake_score": 0.0, "whip": False,
                "oscillation_hz": 0.0, "confidence": 0.0}
    mags = [m.magnitude for m in window[1:]]
    mag_mean = _mean(mags)
    dxs = [m.dx for m in window]
    dys = [m.dy for m in window]
    mag_mean = max(mag_mean, 1e-9)
    # sign flips of the dominant axis = oscillation (shake), not travel
    flips = 0
    for i in range(1, len(window)):
        if dxs[i] * dxs[i - 1] < 0 and abs(dxs[i]) > 0.35:
            flips += 1
        elif dys[i] * dys[i - 1] < 0 and abs(dys[i]) > 0.35:
            flips += 1
    oscillation_rate = flips / max(1, len(window) - 1)
    net_travel = math.hypot(sum(dxs), sum(dys))
    gross_travel = sum(mags) or 1e-9
    directionality = net_travel / gross_travel  # 1.0 = steady travel, ~0 = shake
    shake_score = max(0.0, min(1.0, oscillation_rate * 1.6)) * (1.0 - min(1.0, directionality))
    whip = bool(mag_mean > max(1.6, width * 0.05) and directionality > 0.42)
    if shake_score >= 0.28:
        label = "shake"
    elif whip:
        label = "whip-pan"
    elif mag_mean >= max(0.8, width * 0.02):
        label = "camera-move"
    else:
        label = "static"
    # acceleration inside the shot: first half vs second half travel
    half = len(mags) // 2 or 1
    first, second = _mean(mags[:half]), _mean(mags[half:])
    ramp = None
    if first > 1e-6 and second > 1e-6:
        ratio = second / first
        if ratio >= 1.6 or ratio <= 1 / 1.6:
            ramp = {
                "direction": "accelerating" if ratio > 1 else "decelerating",
                "ratio": round(ratio, 3),
                "confidence": 0.5,
                "method": "translation-energy halves (proxy for speed ramp)",
            }
    return {
        "measured": True,
        "label": label,
        "dx_mean": round(_mean(dxs), 3),
        "dy_mean": round(_mean(dys), 3),
        "magnitude_mean": round(mag_mean, 3),
        "max_magnitude": round(max(mags) if mags else 0.0, 3),
        "shake_score": round(shake_score, 3),
        "whip": whip,
        "oscillation_rate": round(oscillation_rate, 3),
        "directionality": round(directionality, 3),
        "speed_ramp": ramp,
        "confidence": round(_mean([m.confidence for m in window]), 3),
    }


def frame_sharpness(frames: Sequence[media.Frame]) -> list[float]:
    """Mean gradient magnitude per frame, normalised to [0, 1]."""
    if _np is None:
        return []
    values: list[float] = []
    for frame in frames:
        arr = frame.to_numpy().astype(_np.float32)
        if arr.size == 0:
            values.append(0.0)
            continue
        gy, gx = _np.gradient(arr)
        magnitude = _np.hypot(gx, gy)
        values.append(float(magnitude.mean()) / 255.0)
    scale = max(values) if values else 1.0
    return [v / (scale or 1.0) for v in values]
