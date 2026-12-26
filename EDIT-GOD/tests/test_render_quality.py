"""Real renders + quality inspection (opt in with --run-render)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import audio, config, ffmpeg, quality_control, render, timeline

pytestmark = pytest.mark.render


def build_timeline(media_dir, music_path: Path | None, target: float = 3.0) -> timeline.Timeline:
    ff = ffmpeg.FFmpeg()
    music_data = audio.analyse(ff, music_path) if music_path else {
        "bpm": 100.0, "duration": target, "beats": [], "drops": []}
    sources = []
    for path in media_dir["sources"]:
        info = ff.probe(path)
        sources.append({"path": str(path), "duration": info.duration, "motion": 0.4})
    return timeline.build({
        "sources": sources,
        "music": music_data,
        "target_duration": target,
        "direction": {"title": "render test", "grade": "cinematic", "shake": 0.6,
                      "flash_share": 0.2,
                      "text": [{"text": "EDIT GOD", "at": 0.2, "until": 1.0}]},
        "settings": {"timeline": {"min_shot_seconds": 0.3, "max_shot_seconds": 1.2},
                     "media": {"width": 270, "height": 480, "fps": 24,
                               "crf": 28, "preset": "ultrafast"}},
    })


@pytest.fixture(scope="module")
def rendered(media_dir, tmp_path_factory):
    folder = tmp_path_factory.mktemp("render")
    plan = build_timeline(media_dir, media_dir["music"], target=3.0)
    assert plan.validate() == []
    result = render.render(plan, folder / "final.mp4", folder / "work",
                           music=media_dir["music"], keep_intermediates=False)
    return plan, result, folder


def test_render_produced_a_real_file(rendered):
    plan, result, folder = rendered
    output = Path(result.output)
    assert result.ok is True
    assert output.exists() and output.stat().st_size > 4000
    assert result.segments == len(plan.segments)
    assert result.blocks >= 1


def test_render_probe_matches_the_spec(rendered):
    plan, result, _ = rendered
    probe = result.probe
    assert probe["duration"] == pytest.approx(plan.total_duration, abs=0.25)
    assert result.duration == pytest.approx(plan.total_duration, abs=0.25)
    kinds = {stream["kind"] for stream in probe["streams"]}
    assert "video" in kinds and "audio" in kinds
    info = ffmpeg.FFmpeg().probe(result.output)
    assert info.video.width == 270 and info.video.height == 480
    assert info.video.codec == "h264"
    assert abs(info.video.fps - 24) < 0.6


def test_render_is_not_a_black_screen(rendered):
    _, result, _ = rendered
    ff = ffmpeg.FFmpeg()
    report = quality_control.measure_black_freeze(ff, Path(result.output))
    assert report["black_seconds"] < 0.5, report
    assert report["frozen_seconds"] < 0.5, report


def test_quality_inspection_scores_the_render(rendered, settings):
    plan, result, folder = rendered
    report = quality_control.inspect(result.output, plan, settings,
                                     beats=[])
    assert report["schema"] == quality_control.SCHEMA
    names = {check["name"] for check in report["checks"]}
    assert {"format", "duration", "av_sync", "loudness", "flash_safety",
            "cut_accuracy", "beat_sync", "visual_sanity",
            "style_conformance"} <= names
    by_name = {check["name"]: check for check in report["checks"]}
    assert by_name["format"]["passed"] is True, by_name["format"]["note"]
    assert by_name["duration"]["passed"] is True
    assert by_name["visual_sanity"]["passed"] is True
    assert 0 <= report["score"] <= 100
    assert report["grade"] in ("production", "good", "needs_work", "reject")
    assert report["blocking_errors"] == []


def test_quality_reports_files_written(rendered, settings, tmp_path):
    plan, result, _ = rendered
    report = quality_control.inspect(result.output, plan, settings, beats=[])
    json_path, md_path = quality_control.write_report(report, tmp_path)
    assert json_path.exists() and md_path.exists()
    markdown = md_path.read_text(encoding="utf-8")
    assert "Quality" in markdown or "score" in markdown.lower()
    assert f"{report['score']}" in markdown


def test_quality_catches_a_false_spec(media_dir, tmp_path, settings):
    """A timeline that promises 1080p must not be graded on a 270p file."""
    plan = build_timeline(media_dir, None, target=1.5)
    assert plan.render["width"] == 270
    result = render.render(plan, tmp_path / "small.mp4", tmp_path / "work",
                           keep_intermediates=False)
    lying = timeline.Timeline.from_dict(plan.to_dict())
    lying.render["width"] = 1080
    lying.render["height"] = 1920
    report = quality_control.inspect(result.output, lying, settings, beats=[])
    format_check = next(check for check in report["checks"]
                        if check["name"] == "format")
    assert format_check["passed"] is False
    assert "1080x1920" in format_check["note"]
    assert report["blocking_errors"]
    assert report["score"] <= 62.0


def test_propose_fixes_reacts_to_failures(media_dir, tmp_path, settings):
    plan = build_timeline(media_dir, None, target=1.5)
    result = render.render(plan, tmp_path / "x.mp4", tmp_path / "work",
                           keep_intermediates=False)
    lying = timeline.Timeline.from_dict(plan.to_dict())
    lying.render["width"] = 1080
    lying.render["height"] = 1920
    report = quality_control.inspect(result.output, lying, settings, beats=[])
    fixes = report["fixes"]
    assert fixes, "failing checks must produce concrete fixes"
    assert any(fix.get("action") or fix.get("field") for fix in fixes)


def test_quality_cli_without_a_plan_grades_the_file_itself(rendered, tmp_path):
    """`quality_check.py edit.mp4` must not fail a render for having no plan."""
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    _, result, _ = rendered
    proc = subprocess.run([sys.executable, str(root / "scripts" / "quality_check.py"),
                           result.output, "--out", str(tmp_path / "qc")],
                          capture_output=True, text=True, cwd=str(root))
    assert proc.returncode == 0, proc.stderr[-600:]
    report = json.loads((tmp_path / "qc" / "quality_report.json").read_text(encoding="utf-8"))
    checks = {check["name"]: check for check in report["checks"]}
    assert checks["format"]["passed"] is True
    assert checks["cut_accuracy"]["weight"] == 0.0
    assert checks["beat_sync"]["weight"] == 0.0
    assert "no plan supplied" in checks["cut_accuracy"]["note"]
    assert report["score"] >= 78, report["score"]


def test_render_rejects_missing_assets(media_dir, tmp_path):
    plan = build_timeline(media_dir, None, target=1.0)
    broken = timeline.Timeline.from_dict(plan.to_dict())
    broken.segments[0].source = str(tmp_path / "missing.mp4")
    with pytest.raises(render.RenderError):
        render.render(broken, tmp_path / "bad.mp4", tmp_path / "work")


def test_config_exposes_render_defaults(settings):
    media = settings["media"]
    assert media["video_codec"] == "libx264"
    assert media["pix_fmt"] == "yuv420p"
    assert 0 < media["crf"] <= 30
    assert config.load_settings()["quality"]["max_flash_hz"] > 0
