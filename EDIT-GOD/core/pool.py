"""Source pool: the footage the editor is allowed to cut from.

A pool entry is one *usable window* of footage with measured motion and luma,
so the timeline builder can match shot energy to the musical intensity.  Two
ways to build one:

* ``from_files`` – each file is a single take (short clips, b-roll);
* ``from_video_shots`` – a long video is segmented into shots and every shot
  becomes a separate entry (no manual pre-cutting needed).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Sequence

from . import media, scenes
from .ffmpeg import FFmpeg
from .timeline import ShotSource


def _measure(ff: FFmpeg, path: Path, start: float | None = None,
             duration: float | None = None, sample_fps: float = 6.0) -> dict[str, float]:
    frames, _ = media.sample_frames(ff, path, sample_width=64, fps=sample_fps,
                                   pix_fmt="gray", start=start, duration=duration,
                                   max_frames=180)
    if not frames:
        return {"motion": 0.35, "luma": 110.0}
    motions = media.motion_series(frames)
    luma = media.luminance_series(frames)
    # motion normalised against a 0..1 heuristic: 25/255 mean delta ≈ energetic
    motion = min(1.0, (sum(motions) / max(1, len(motions))) / (25 / 255))
    return {"motion": round(motion, 3), "luma": round(sum(luma) / len(luma), 2)}


def from_files(paths: Iterable[str | Path], ff: FFmpeg | None = None,
               tags: Sequence[str] | None = None) -> list[ShotSource]:
    ff = ff or FFmpeg()
    pool: list[ShotSource] = []
    for raw in paths:
        path = Path(raw)
        if not path.exists():
            raise FileNotFoundError(f"source clip not found: {path}")
        info = ff.probe(path)
        if not info.video or not info.duration:
            continue
        stats = _measure(ff, path)
        pool.append(ShotSource(path=str(path), duration=float(info.duration),
                               motion=stats["motion"], luma=stats["luma"],
                               tags=list(tags or [path.stem])))
    return pool


def from_video_shots(path: str | Path, ff: FFmpeg | None = None,
                     min_shot: float = 0.4, threshold: float = 0.32,
                     max_shots: int = 60, sample_fps: float = 6.0) -> list[ShotSource]:
    """Split one long video into shots; each shot becomes a pool entry."""
    ff = ff or FFmpeg()
    file_path = Path(path)
    info = ff.probe(file_path)
    if not info.video:
        raise ValueError(f"{file_path} has no video stream")
    frames, _ = media.sample_frames(ff, file_path, sample_width=64, fps=sample_fps,
                                   pix_fmt="gray", info=info, max_frames=int(sample_fps * 900))
    if not frames:
        raise RuntimeError("no frames decoded from the source video")
    result = scenes.detect(frames, fps=sample_fps, threshold=threshold,
                           min_shot_seconds=min_shot)
    pool: list[ShotSource] = []
    for shot in result.shots[:max_shots]:
        if shot.duration < min_shot:
            continue
        motion_energy = min(1.0, shot.motion / (25 / 255))
        pool.append(ShotSource(
            path=str(file_path), duration=round(shot.duration, 3),
            motion=round(motion_energy, 3), luma=round(shot.luma * 255, 2),
            tags=[f"shot{shot.index}"], in_point=round(shot.start, 3),
        ))
    # ShotSource.in_point marks where the window starts; duration covers the shot
    return pool


def describe(pool: Sequence[ShotSource]) -> str:
    if not pool:
        return "empty pool"
    energies = [p.motion for p in pool]
    total = sum(p.duration for p in pool)
    return (f"{len(pool)} clips, {total:.1f}s total, motion "
            f"{min(energies):.2f}–{max(energies):.2f} (mean "
            f"{sum(energies) / len(energies):.2f})")


def to_dict(pool: Sequence[ShotSource]) -> list[dict[str, Any]]:
    return [{"path": p.path, "duration": p.duration, "motion": p.motion,
             "luma": p.luma, "tags": p.tags, "in_point": p.in_point} for p in pool]
