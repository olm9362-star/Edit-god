"""Shot / cut detection on sampled frames.

A cut score combines two cheap, complementary signals:

* **pixel difference** – catches hard cuts and flashes;
* **luma-histogram distance** – catches cuts between visually similar frames
  (same framing, different take) that pixel diff under-scores.

The score is normalised against the clip's own median so a slow, moody edit and
a hyper-kinetic edit are both segmented correctly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from . import media


@dataclass
class Shot:
    index: int
    start: float
    end: float
    start_frame: int
    end_frame: int
    cut_score: float = 0.0
    motion: float = 0.0
    luma: float = 0.0

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "duration": round(self.duration, 3),
            "cut_score": round(self.cut_score, 4),
            "motion": round(self.motion, 4),
            "luma": round(self.luma, 2),
            "keyframe_time": round(self.start + self.duration / 2.0, 3),
        }


@dataclass
class SceneResult:
    shots: list[Shot] = field(default_factory=list)
    cut_scores: list[float] = field(default_factory=list)
    method: str = "pixel+histogram"
    threshold: float = 0.0
    fps: float = 8.0

    @property
    def cut_times(self) -> list[float]:
        return [round(shot.start, 3) for shot in self.shots[1:]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "fps": self.fps,
            "threshold": round(self.threshold, 4),
            "shot_count": len(self.shots),
            "cuts": self.cut_times,
            "shots": [shot.to_dict() for shot in self.shots],
        }


def cut_scores(frames: Sequence[media.Frame]) -> list[float]:
    """Score each frame transition in [0, 1] (index 0 is always 0)."""
    if len(frames) < 2:
        return [0.0] * len(frames)
    hists = [media.frame_histogram(f, bins=12) for f in frames]
    scores = [0.0]
    for i in range(1, len(frames)):
        pixel = media.frame_diff(frames[i - 1], frames[i])
        hist = media.histogram_distance(hists[i - 1], hists[i])
        scores.append(float(min(1.0, 0.65 * pixel * 4.0 + 0.35 * hist)))
    return scores


def detect(frames: Sequence[media.Frame], fps: float = 8.0, threshold: float = 0.32,
           min_shot_seconds: float = 0.18, adaptive: bool = True) -> SceneResult:
    """Segment sampled frames into shots."""
    scores = cut_scores(frames)
    if not frames:
        return SceneResult(shots=[], cut_scores=[], threshold=threshold, fps=fps)
    median = media.percentile(scores[1:] or [0.0], 50)
    cutoff = threshold
    if adaptive:
        # A cut must stand out from the clip's typical motion level.
        cutoff = max(threshold * 0.45, min(0.92, median * 3.0 + 0.06))
    boundaries = [0]
    min_gap = max(1, int(round(min_shot_seconds * fps)))
    for i in range(1, len(frames)):
        if scores[i] >= cutoff and (i - boundaries[-1]) >= min_gap:
            boundaries.append(i)
    boundaries.append(len(frames))
    shots: list[Shot] = []
    motions = media.motion_series(list(frames))
    lumas = media.luminance_series(list(frames))
    for idx in range(len(boundaries) - 1):
        start_i, end_i = boundaries[idx], boundaries[idx + 1] - 1
        if end_i < start_i:
            end_i = start_i
        slice_motion = motions[start_i:end_i + 1] or [0.0]
        slice_luma = lumas[start_i:end_i + 1] or [0.0]
        shots.append(Shot(
            index=len(shots),
            start=start_i / fps,
            end=(end_i + 1) / fps,
            start_frame=start_i,
            end_frame=end_i,
            cut_score=scores[start_i] if start_i else 0.0,
            motion=sum(slice_motion) / len(slice_motion),
            luma=sum(slice_luma) / len(slice_luma),
        ))
    return SceneResult(shots=shots, cut_scores=scores, method="pixel+histogram",
                       threshold=cutoff, fps=fps)


def pacing_summary(shots: Sequence[Shot], duration: float | None = None) -> dict[str, Any]:
    """Cut-rate statistics used by style profiles and the edit director."""
    if not shots:
        return {"cut_count": 0, "cuts_per_second": 0.0, "avg_shot": None,
                "median_shot": None, "shortest_shot": None, "longest_shot": None}
    durations = [s.duration for s in shots]
    span = duration or (shots[-1].end - shots[0].start) or 1.0
    cuts = max(0, len(shots) - 1)
    per_second = cuts / span if span else 0.0
    if per_second >= 2.2:
        label = "hyper-kinetic"
    elif per_second >= 1.1:
        label = "fast"
    elif per_second >= 0.55:
        label = "medium"
    else:
        label = "slow"
    return {
        "cut_count": cuts,
        "cuts_per_second": round(per_second, 3),
        "avg_shot": round(sum(durations) / len(durations), 3),
        "median_shot": round(media.percentile(durations, 50), 3),
        "shortest_shot": round(min(durations), 3),
        "longest_shot": round(max(durations), 3),
        "pacing_label": label,
        "sample_fps": None,
    }
