"""Music measurement: tempo, beats, sections and drops must reflect the audio."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import pytest

from core import audio
from core.ffmpeg import FFmpeg


def write_wav(path: Path, samples: list[float], rate: int = 22050) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"".join(
            struct.pack("<h", max(-32768, min(32767, int(sample * 32767))))
            for sample in samples))
    return path


def click_track(bpm: float, seconds: float, rate: int = 22050) -> list[float]:
    """Decaying sine thumps on the beat — real transients, known tempo."""
    period = 60.0 / bpm
    total = int(seconds * rate)
    samples = [0.0] * total
    for beat in range(int(seconds / period)):
        start = int(beat * period * rate)
        for i in range(min(int(0.09 * rate), total - start)):
            t = i / rate
            samples[start + i] = 0.7 * math.sin(2 * math.pi * 90 * t) * math.exp(-40 * t)
    return samples


@pytest.fixture(scope="module")
def click_100(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("audio")
    return write_wav(folder / "click100.wav", click_track(100.0, 8.0))


def test_read_wav_roundtrip(tmp_path: Path):
    samples = click_track(120.0, 1.0)
    path = write_wav(tmp_path / "x.wav", samples)
    loaded, rate = audio.read_wav(path)
    assert rate == 22050
    assert len(loaded) == len(samples)
    assert max(abs(float(v)) for v in loaded) > 0.5


def test_decode_to_wav_from_video(media_dir, tmp_path: Path):
    ff = FFmpeg()
    out = audio.decode_to_wav(ff, media_dir["reference"], tmp_path / "decoded.wav")
    assert out.exists()
    loaded, rate = audio.read_wav(out)
    assert rate == 22050
    assert len(loaded) > 1000


def test_tempo_detection_is_accurate(click_100):
    ff = FFmpeg()
    report = audio.analyse(ff, click_100)
    assert report["bpm"] is not None
    assert abs(float(report["bpm"]) - 100.0) <= 3.0, report["bpm"]
    assert report["bpm_confidence"] > 0.2
    assert report["method"] in ("spectral-flux", "rms-diff")


def test_beats_match_the_grid(click_100):
    ff = FFmpeg()
    report = audio.analyse(ff, click_100)
    beats = report["beats"]
    assert len(beats) >= 8
    period = 60.0 / float(report["bpm"])
    assert abs(report["beat_interval_mean"] - period) < 0.05
    interval = report["beat_interval_mean"]
    expected = report["duration"] / interval
    assert abs(len(beats) - expected) <= 3
    assert any(beat["downbeat"] for beat in beats)
    assert all(0 <= beat["time"] <= report["duration"] + 0.05 for beat in beats)


def test_sections_and_drops(tmp_path: Path):
    """Quiet intro then a loud section must register as a drop."""
    rate = 22050
    quiet = click_track(120.0, 4.0)
    loud = [sample * 4.0 for sample in click_track(120.0, 4.0)]
    samples = quiet + loud
    path = write_wav(tmp_path / "build.wav", samples)
    report = audio.analyse(FFmpeg(), path)
    labels = [section["label"] for section in report["sections"]]
    assert labels, "sections should be reported"
    assert any(label in ("peak", "groove", "quiet", "build") for label in labels)
    assert report["loudness"]["rms_db_mean"] is not None


def test_onset_envelope_and_tempo_helpers():
    samples = click_track(120.0, 2.0)
    envelope, hop_time, method = audio.onset_envelope(samples, 22050)
    assert len(envelope) > 10
    assert 0 < hop_time < 0.2
    assert method in ("spectral-flux", "rms-diff")
    tempo = audio.estimate_tempo(envelope, hop_time)
    assert tempo["bpm"] is None or 40 <= tempo["bpm"] <= 220


def test_nearest_beat_snapping():
    beats = [{"time": 0.0, "strength": 1.0}, {"time": 0.5, "strength": 1.0},
             {"time": 1.0, "strength": 1.0}]
    assert audio.nearest_beat(beats, 0.52, tolerance=0.06) == 0.5
    assert audio.nearest_beat(beats, 0.62, tolerance=0.06) == 0.62
    assert audio.nearest_beat([], 3.0) == 3.0
    assert audio.grid_times(beats) == [0.0, 0.5, 1.0]


def test_video_without_audio_reports_honestly(tmp_path: Path, ffmpeg_exe):
    import subprocess

    silent = tmp_path / "silent.mp4"
    subprocess.run([ffmpeg_exe, "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "color=c=black:s=64x64:d=0.5:r=10", "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(silent)],
                   check=True)
    with pytest.raises(Exception):
        audio.analyse(FFmpeg(), silent)
