"""Shared fixtures: real (synthetic) media, isolated workspaces, skip markers."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from core import capabilities, config  # noqa: E402


def pytest_addoption(parser):
    parser.addoption("--run-render", action="store_true", default=False,
                     help="also run tests that render video (slow)")
    parser.addoption("--run-slow", action="store_true", default=False,
                     help="also run the heaviest analysis tests")


def pytest_configure(config):  # noqa: ARG001
    config.addinivalue_line("markers", "render: renders video with ffmpeg")
    config.addinivalue_line("markers", "slow: long-running analysis")


def pytest_collection_modifyitems(config, items):
    run_render = config.getoption("--run-render")
    run_slow = config.getoption("--run-slow")
    skip_render = pytest.mark.skip(reason="needs --run-render")
    skip_slow = pytest.mark.skip(reason="needs --run-slow")
    for item in items:
        if "render" in item.keywords and not run_render:
            item.add_marker(skip_render)
        if "slow" in item.keywords and not (run_slow or run_render):
            item.add_marker(skip_slow)


@pytest.fixture(scope="session")
def caps() -> capabilities.Capabilities:
    return capabilities.detect()


@pytest.fixture(scope="session")
def ffmpeg_exe(caps) -> str:
    if not caps.has_ffmpeg:
        pytest.skip("ffmpeg is not available in this environment")
    return caps.ffmpeg


@pytest.fixture(scope="session")
def settings() -> dict:
    return config.load_settings()


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory, ffmpeg_exe) -> Path:
    """Four-shot reference clip + a 100 BPM click track + short source clips."""
    folder = tmp_path_factory.mktemp("media")
    reference = folder / "reference.mp4"
    music = folder / "music_100bpm.wav"
    sources: list[Path] = []

    def run(args: list[str]) -> None:
        subprocess.run([ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-y", *args],
                       check=True, capture_output=True, text=True)

    colors = ["0x101728", "0xd8d0c0", "0x1f3d24", "0x9a2030"]
    clip_files = []
    for index, color in enumerate(colors):
        clip = folder / f"shot_{index}.mp4"
        run(["-f", "lavfi", "-i", f"color=c={color}:s=270x480:d=0.5:r=30",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(clip)])
        clip_files.append(clip)
    listing = folder / "concat.txt"
    listing.write_text("".join(f"file '{c.name}'\n" for c in clip_files), encoding="utf-8")
    silent = folder / "silent.mp4"
    run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(silent)])
    run(["-f", "lavfi", "-i",
         "aevalsrc='0.6*sin(2*PI*80*t)*exp(-16*mod(t,0.6))+0.2*sin(2*PI*300*t)"
         "*exp(-40*mod(t,0.6))':d=4:s=44100:c=mono", "-ac", "2",
         "-c:a", "pcm_s16le", str(music)])
    run(["-i", str(silent), "-i", str(music), "-shortest", "-c:v", "libx264",
         "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "96k", str(reference)])
    for index in range(3):
        source = folder / f"source_{index}.mp4"
        run(["-f", "lavfi", "-i",
             f"testsrc2=size=270x480:rate=30:duration=2", "-c:v", "libx264",
             "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p", str(source)])
        sources.append(source)
    return {"dir": folder, "reference": reference, "music": music, "sources": sources,
            "shots": clip_files}


@pytest.fixture()
def workspace(tmp_path) -> Path:
    path = tmp_path / "workspace"
    path.mkdir()
    return path
