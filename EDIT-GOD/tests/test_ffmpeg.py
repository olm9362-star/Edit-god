"""Probing and running ffmpeg, including the no-ffprobe fallback path."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import ffmpeg as ffmpeg_module
from core.ffmpeg import FFmpeg, FFmpegError


def test_probe_identifies_streams(media_dir):
    ff = FFmpeg()
    info = ff.probe(media_dir["reference"])
    assert info.duration and 1.0 < info.duration < 5.0
    video = info.video
    assert video is not None
    assert (video.width, video.height) == (270, 480)
    assert video.fps and abs(video.fps - 30) < 1
    assert video.codec in ("h264", "libx264")
    assert info.has_audio
    assert info.aspect_label in ("9:16", "9:15.9", "270:480") or info.aspect_label == "9:16"
    assert info.streams and len(info.streams) >= 2


def test_probe_stderr_fallback_matches_ffprobe(media_dir, monkeypatch):
    """Force the stderr parser and compare the essentials."""
    ff = FFmpeg()
    with_ffprobe = ff.probe(media_dir["reference"])
    monkeypatch.setattr(ff, "ffprobe", None)
    fallback = ff.probe(media_dir["reference"])
    assert fallback.probed_with == "ffmpeg-stderr"
    assert abs((fallback.duration or 0) - (with_ffprobe.duration or 0)) < 0.2
    assert fallback.video.width == with_ffprobe.video.width
    assert fallback.video.height == with_ffprobe.video.height
    assert fallback.has_audio is True


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        FFmpeg().probe(tmp_path / "nope.mp4")


def test_run_raises_with_command_and_stderr():
    ff = FFmpeg()
    with pytest.raises(FFmpegError) as excinfo:
        ff.run(["-i", "/definitely/not/here.mp4", "-f", "null", "-"])
    assert "ffmpeg failed" in str(excinfo.value)
    assert excinfo.value.command
    assert excinfo.value.stderr


def test_snapshot_and_contact_sheet(media_dir, tmp_path: Path):
    ff = FFmpeg()
    frame = ff.snapshot(media_dir["reference"], 0.5, tmp_path / "frame.jpg", width=180)
    assert frame.exists() and frame.stat().st_size > 500
    second = ff.snapshot(media_dir["reference"], 1.5, tmp_path / "frame2.jpg", width=180)
    sheet = ff.contact_sheet([frame, second], tmp_path / "sheet.jpg", columns=2,
                             cell_width=180)
    assert sheet is not None and sheet.exists()
    info = ff.probe(sheet)
    assert info.video is not None and info.video.width == 360


def test_even_rounds_down():
    assert ffmpeg_module.even(9) == 8
    assert ffmpeg_module.even(1080) == 1080
    assert ffmpeg_module.even(3) == 2
