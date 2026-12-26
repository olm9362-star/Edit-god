"""The analyzer must produce real, self-describing measurements."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import analysis


@pytest.fixture(scope="module")
def report(media_dir, tmp_path_factory) -> dict:
    out = tmp_path_factory.mktemp("analysis")
    options = analysis.AnalysisOptions(sample_width=64, sample_fps=8.0,
                                       max_keyframes=4, keyframe_width=160)
    return analysis.analyze(media_dir["reference"], out, options)


def test_schema_and_media_block(report):
    assert report["schema"] == analysis.SCHEMA
    assert report["media"]["duration"] > 0.5
    assert report["media"]["aspect"] == "9:16"
    assert report["sampling"]["sample_fps"] == 8.0
    assert report["sampling"]["frames"] > 0
    assert report["sampling"]["difference_space"] == "rgb"
    assert report["sampling"]["motion_space"] == "gray"


def test_shots_and_pacing_are_measured(report):
    shots = report["shots"]
    assert shots["shot_count"] >= 3
    assert len(shots["shots"]) == shots["shot_count"]
    assert all(shot["duration"] > 0 for shot in shots["shots"])
    pacing = report["pacing"]
    assert pacing["cuts_per_second"] > 0
    assert pacing["pacing_label"] in ("hyper-kinetic", "fast", "medium", "slow")
    assert pacing["median_shot"] > 0


def test_techniques_carry_method_and_confidence(report):
    tech = report["techniques"]
    for key in ("flashes", "transitions", "camera", "colour", "sharpness", "typography"):
        assert key in tech
    assert tech["transitions"]["method"]
    assert 0 <= tech["transitions"]["confidence"] <= 1
    assert tech["colour"]["labels"]
    assert tech["colour"]["palette"]
    assert tech["flashes"]["count"] >= 0
    assert "per_minute" in tech["flashes"]
    # typography needs OCR: reporting "not measured" is the honest outcome
    assert tech["typography"]["measured"] in (True, False)
    if not tech["typography"]["measured"]:
        assert tech["typography"]["reason"]


def test_audio_and_sync(report):
    audio_info = report["audio"]
    if audio_info.get("measured"):
        assert audio_info["bpm"] is not None
        assert abs(float(audio_info["bpm"]) - 100.0) <= 4.0
        assert audio_info["beats"]
        assert report["sync"]["measured"] is True
        assert 0.0 <= report["sync"]["on_beat_ratio"] <= 1.0
    else:
        assert audio_info.get("reason")


def test_style_profile_is_reusable(report):
    style = report["style_profile"]
    assert "pacing" in style and "colour" in style
    assert style["pacing"]["cuts_per_second"] is not None
    assert style["provenance"]["source"]
    assert isinstance(style["provenance"]["limitations"], list)


def test_artifacts_written(report, tmp_path: Path):
    artifacts = report["artifacts"]
    assert Path(artifacts["analysis_json"]).exists() or Path(
        artifacts["analysis_json"]).is_absolute()
    md = Path(artifacts["analysis_markdown"])
    if not md.is_absolute():
        md = Path(__file__).resolve().parents[1] / md
    assert md.exists()
    text = md.read_text(encoding="utf-8")
    assert "Pacing" in text and "Techniques measured" in text
    on_disk = json.loads(Path(artifacts["analysis_json"]).read_text(encoding="utf-8")
                         if Path(artifacts["analysis_json"]).is_absolute() else
                         (Path(__file__).resolve().parents[1] /
                          artifacts["analysis_json"]).read_text(encoding="utf-8"))
    assert on_disk["schema"] == analysis.SCHEMA


def test_analysis_without_keyframes(media_dir, tmp_path: Path):
    options = analysis.AnalysisOptions(sample_width=48, sample_fps=6.0, with_keyframes=False)
    result = analysis.analyze(media_dir["reference"], tmp_path / "nokf", options)
    assert result["keyframes"] == []


def test_analyzer_rejects_non_video(tmp_path: Path, media_dir):
    audio_only = media_dir["music"]
    with pytest.raises(ValueError):
        analysis.analyze(audio_only, tmp_path / "out")


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        analysis.analyze(tmp_path / "nope.mp4", tmp_path / "out")
