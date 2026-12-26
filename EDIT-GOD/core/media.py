"""Frame sampling and lightweight image statistics.

Video is decoded by ffmpeg into *tiny* raw frames (default 96 px wide).  All
perceptual maths then runs on a few thousand bytes per frame, which keeps the
analysis fast and lets the pure-Python fallback stay usable when numpy is
absent.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from . import capabilities

try:
    import numpy as _np
except Exception:  # pragma: no cover
    _np = None

HAVE_NUMPY = _np is not None


@dataclass
class Frame:
    index: int
    time: float
    width: int
    height: int
    data: bytes
    channels: int = 1

    @property
    def mean(self) -> float:
        if HAVE_NUMPY:
            return float(_np.frombuffer(self.data, dtype=_np.uint8).mean())
        return sum(self.data) / max(1, len(self.data))

    def to_numpy(self):
        if not HAVE_NUMPY:
            raise RuntimeError("numpy is required for array access")
        arr = _np.frombuffer(self.data, dtype=_np.uint8)
        if self.channels == 1:
            return arr.reshape(self.height, self.width)
        return arr.reshape(self.height, self.width, self.channels)


def _frame_size(width: int, height: int, channels: int) -> int:
    return width * height * channels


def even(value: int) -> int:
    return int(value) - (int(value) % 2)


def scaled_size(source_w: int, source_h: int, target_width: int) -> tuple[int, int]:
    """Preserve aspect ratio, force even dimensions (yuv420p friendly)."""
    if not source_w or not source_h:
        return even(target_width), even(target_width)
    height = int(round(target_width * source_h / source_w))
    return even(target_width), max(2, even(height))


def stream_frames(ffmpeg_exe: str, path: str | Path, width: int, height: int, *,
                  fps: float = 8.0, start: float | None = None,
                  duration: float | None = None, pix_fmt: str = "gray",
                  max_frames: int | None = None) -> Iterator[Frame]:
    """Stream decoded frames from ffmpeg without buffering the whole file."""
    channels = 1 if pix_fmt == "gray" else 3
    size = _frame_size(width, height, channels)
    vf = f"fps={fps},scale={width}:{height}:flags=fast_bilinear,format={pix_fmt}"
    cmd = [ffmpeg_exe, "-hide_banner", "-nostdin", "-loglevel", "error"]
    if start:
        cmd += ["-ss", f"{max(0.0, float(start)):.3f}"]
    cmd += ["-i", str(path)]
    if duration:
        cmd += ["-t", f"{float(duration):.3f}"]
    cmd += ["-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", pix_fmt, "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None
    offset = float(start or 0.0)
    index = 0
    try:
        while True:
            chunk = proc.stdout.read(size)
            if not chunk or len(chunk) < size:
                break
            yield Frame(index=index, time=offset + index / fps, width=width, height=height,
                        data=chunk, channels=channels)
            index += 1
            if max_frames and index >= max_frames:
                break
    finally:
        proc.stdout.close()
        stderr = b""
        if proc.stderr is not None:
            try:
                stderr = proc.stderr.read() or b""
            finally:
                proc.stderr.close()
        proc.wait(timeout=60)
        if proc.returncode not in (0, None) and index == 0:
            raise RuntimeError(
                "ffmpeg produced no frames for frame sampling: "
                + stderr.decode("utf-8", "replace")[-800:]
            )


def sample_frames(ff, path: str | Path, *, sample_width: int = 96, fps: float = 8.0,
                  pix_fmt: str = "gray", start: float | None = None,
                  duration: float | None = None, max_frames: int | None = None,
                  info: Any | None = None) -> tuple[list[Frame], tuple[int, int]]:
    """Collect sampled frames plus the sampled resolution."""
    caps = capabilities.detect()
    exe = caps.require_ffmpeg()
    width = even(sample_width)
    height = width
    if info is not None:
        video = getattr(info, "video", None)
        if video and video.width and video.height:
            width, height = scaled_size(video.width, video.height, sample_width)
    frames = list(stream_frames(exe, path, width, height, fps=fps, start=start,
                                duration=duration, pix_fmt=pix_fmt,
                                max_frames=max_frames))
    _ = ff
    return frames, (width, height)


# --------------------------------------------------------------------------- #
# Per-frame statistics
# --------------------------------------------------------------------------- #
def frame_diff(a: Frame, b: Frame) -> float:
    """Mean absolute difference in [0, 1] — the motion/scene-change signal."""
    if HAVE_NUMPY:
        arr_a = _np.frombuffer(a.data, dtype=_np.uint8).astype(_np.int16)
        arr_b = _np.frombuffer(b.data, dtype=_np.uint8).astype(_np.int16)
        return float(_np.abs(arr_a - arr_b).mean() / 255.0)
    total = 0
    for x, y in zip(a.data, b.data):
        total += abs(x - y)
    return (total / max(1, len(a.data))) / 255.0


def frame_histogram(frame: Frame, bins: int = 16) -> list[float]:
    if HAVE_NUMPY:
        arr = _np.frombuffer(frame.data, dtype=_np.uint8)
        hist, _ = _np.histogram(arr, bins=bins, range=(0, 256))
        total = hist.sum() or 1
        return [float(v) / float(total) for v in hist]
    counts = [0] * bins
    step = 256 / bins
    for value in frame.data:
        counts[min(bins - 1, int(value / step))] += 1
    total = len(frame.data) or 1
    return [c / total for c in counts]


def histogram_distance(hist_a: list[float], hist_b: list[float]) -> float:
    return 0.5 * sum(abs(a - b) for a, b in zip(hist_a, hist_b))


def rgb_stats(frame: Frame) -> dict[str, float]:
    """Mean luma/saturation for an RGB24 frame."""
    if frame.channels != 3:
        mean = frame.mean
        return {"luma": mean, "saturation": 0.0, "warmth": 0.0}
    if HAVE_NUMPY:
        arr = frame.to_numpy().astype(_np.float32)
        r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        mx = arr.max(axis=2)
        mn = arr.min(axis=2)
        sat = (mx - mn) / _np.maximum(mx, 1.0)
        return {
            "luma": float(luma.mean()),
            "saturation": float(sat.mean()),
            "warmth": float((r.mean() - b.mean()) / 255.0),
        }
    data = frame.data
    total_luma = total_sat = total_warm = 0.0
    pixels = len(data) // 3
    for i in range(0, len(data) - 2, 3):
        r, g, b = data[i], data[i + 1], data[i + 2]
        total_luma += 0.2126 * r + 0.7152 * g + 0.0722 * b
        mx, mn = max(r, g, b), min(r, g, b)
        total_sat += (mx - mn) / max(mx, 1)
        total_warm += (r - b) / 255.0
    pixels = max(1, pixels)
    return {"luma": total_luma / pixels, "saturation": total_sat / pixels,
            "warmth": total_warm / pixels}


def dominant_colors(frames: list[Frame], k: int = 6) -> list[dict[str, Any]]:
    """Quantised palette (median cut on a 4-bit RGB histogram)."""
    if not frames:
        return []
    buckets: dict[tuple[int, int, int], list[float]] = {}
    for frame in frames:
        if frame.channels != 3:
            continue
        data = frame.data
        for i in range(0, len(data) - 2, 3):
            key = (data[i] // 32, data[i + 1] // 32, data[i + 2] // 32)
            slot = buckets.setdefault(key, [0.0, 0.0, 0.0, 0.0])
            slot[0] += data[i]
            slot[1] += data[i + 1]
            slot[2] += data[i + 2]
            slot[3] += 1
    if not buckets:
        return []
    ranked = sorted(buckets.values(), key=lambda s: s[3], reverse=True)[:k]
    total = sum(s[3] for s in ranked) or 1
    palette = []
    for slot in ranked:
        count = slot[3] or 1
        r, g, b = int(slot[0] / count), int(slot[1] / count), int(slot[2] / count)
        palette.append({
            "hex": f"#{r:02x}{g:02x}{b:02x}",
            "rgb": [r, g, b],
            "share": round(slot[3] / total, 3),
        })
    return palette


def to_gray(frames: list[Frame]) -> list[Frame]:
    """Collapse RGB24 frames to single-channel gray frames.

    Cutting decisions are made on the colour frames (a hue-only cut is invisible
    in grayscale); motion and luma statistics use these gray frames.
    """
    out: list[Frame] = []
    for frame in frames:
        if frame.channels == 1:
            out.append(frame)
            continue
        if HAVE_NUMPY:
            arr = frame.to_numpy().astype(_np.float32)
            gray = (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1]
                    + 0.0722 * arr[..., 2]).astype(_np.uint8)
            data = gray.tobytes()
        else:
            source = frame.data
            data = bytes(
                int(0.2126 * source[i] + 0.7152 * source[i + 1] + 0.0722 * source[i + 2])
                for i in range(0, len(source) - 2, 3)
            )
        out.append(Frame(index=frame.index, time=frame.time, width=frame.width,
                         height=frame.height, data=data, channels=1))
    return out


def luminance_series(frames: list[Frame]) -> list[float]:
    return [frame.mean for frame in frames]


def motion_series(frames: list[Frame]) -> list[float]:
    return [0.0] + [frame_diff(frames[i - 1], frames[i]) for i in range(1, len(frames))]


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    pos = min(len(ordered) - 1, max(0, int(round((q / 100.0) * (len(ordered) - 1)))))
    return ordered[pos]
