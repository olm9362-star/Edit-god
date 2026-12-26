"""Frame sampling, image statistics, shot detection and motion estimation."""

from __future__ import annotations

import math

import pytest

from core import media, motion, scenes
from core.ffmpeg import FFmpeg


@pytest.fixture(scope="module")
def frames(media_dir):
    ff = FFmpeg()
    info = ff.probe(media_dir["reference"])
    gray, size = media.sample_frames(ff, media_dir["reference"], sample_width=64, fps=10.0,
                                    pix_fmt="gray", info=info)
    rgb, _ = media.sample_frames(ff, media_dir["reference"], sample_width=64, fps=4.0,
                                 pix_fmt="rgb24", info=info)
    return {"gray": gray, "rgb": rgb, "size": size}


def test_sampling_geometry_and_count(frames):
    gray = frames["gray"]
    assert len(gray) >= 12
    assert frames["size"][0] == 64
    assert gray[0].width == 64 and gray[0].height > 64
    assert all(len(frame.data) == frame.width * frame.height for frame in gray)
    # 2 s of clip at 10 fps
    assert abs(gray[-1].time - gray[0].time) < 2.5


def test_frame_statistics_are_bounded(frames):
    a, b = frames["gray"][0], frames["gray"][-1]
    diff = media.frame_diff(a, b)
    assert 0.0 <= diff <= 1.0
    hist = media.frame_histogram(a, bins=8)
    assert len(hist) == 8
    assert abs(sum(hist) - 1.0) < 1e-6
    assert 0.0 <= media.histogram_distance(hist, media.frame_histogram(b, bins=8)) <= 1.0


def test_rgb_stats_and_palette(frames):
    stats = media.rgb_stats(frames["rgb"][0])
    assert 0 <= stats["luma"] <= 255
    assert 0 <= stats["saturation"] <= 1
    palette = media.dominant_colors(frames["rgb"], k=4)
    assert palette, "expected a palette"
    assert all(entry["hex"].startswith("#") for entry in palette)
    assert abs(sum(entry["share"] for entry in palette) - 1.0) < 0.05


def test_scene_detection_finds_the_four_shots(frames):
    result = scenes.detect(frames["gray"], fps=10.0, threshold=0.32, min_shot_seconds=0.15)
    assert 3 <= len(result.shots) <= 6, f"expected ~4 shots, got {len(result.shots)}"
    assert result.cut_times
    durations = [shot.duration for shot in result.shots]
    assert all(d > 0 for d in durations)
    pacing = scenes.pacing_summary(result.shots, 2.0)
    assert pacing["cut_count"] == len(result.shots) - 1
    assert pacing["cuts_per_second"] > 0


def test_scene_detection_handles_empty_input():
    result = scenes.detect([], fps=8.0)
    assert result.shots == []
    assert result.cut_times == []


def test_motion_estimation_runs_and_reports(frames):
    series = motion.global_motion(frames["gray"][:10])
    if not motion.available():
        assert series == []
        return
    assert len(series) >= 9
    char = motion.characterise(series, 0, 9, width=64)
    assert char["measured"] is True
    assert char["label"] in ("static", "shake", "whip-pan", "camera-move")
    assert 0.0 <= char["shake_score"] <= 1.0


def test_characterise_without_motion_data():
    char = motion.characterise([], 0, 5)
    assert char["measured"] is False
    assert "numpy" in char["reason"]


def test_phase_correlation_detects_shift():
    if not motion.available():
        pytest.skip("numpy not installed")
    np = pytest.importorskip("numpy")
    base = np.zeros((48, 64), dtype=np.uint8)
    base[10:20, 15:35] = 255
    shifted = np.roll(base, 4, axis=1)
    dx, dy, confidence = motion.phase_correlation(base, shifted)
    assert dx == pytest.approx(-4, abs=1)
    assert dy == pytest.approx(0, abs=1)
    assert math.isfinite(confidence)
