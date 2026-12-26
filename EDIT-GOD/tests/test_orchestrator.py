"""Session orchestration: stage gating, artifacts, modes, honest delivery."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import orchestrator

SOURCES = 3


def inputs(media_dir) -> dict:
    return {
        "references": [media_dir["reference"]],
        "sources": list(media_dir["sources"])[:SOURCES],
        "music": [media_dir["music"]],
        "character_brief": {"name": "Test Hero", "traits": ["energy", "speed"]},
        "overrides": {"duration": 2.5, "width": 270, "height": 480, "fps": 24},
        "revise": False,
    }


@pytest.fixture()
def session(tmp_path) -> orchestrator.Session:
    return orchestrator.Session(workspace=tmp_path / "ws", label="pytest",
                                mode="creator")


def test_session_layout(session):
    root = Path(session.dir)
    assert root.exists()
    assert root.name == session.id
    assert Path(session.state_path).parent == root
    assert all(stage.status == "pending" for stage in session.stages.values())


def test_stage_set_is_the_full_flow(session):
    names = list(session.stages)
    assert names[:3] == ["reference", "character", "discovery"]
    assert names[-1] == "deliver"
    assert len(names) == 11
    for name in names:
        assert session.stages[name].name == name


def test_creator_mode_builds_plan_and_timeline(session, media_dir):
    result = session.run(**inputs(media_dir))
    stages = result["stages"]
    assert stages["reference"] == "done"
    assert stages["character"] == "done"
    assert stages["music"] == "done"
    assert stages["concept"] == "done"
    assert stages["timeline"] == "done"
    assert stages["deliver"] == "done"
    # creator mode never claims a render
    assert stages["render"] == "skipped"
    assert "godmode" in session.stages["render"].detail
    assert stages["quality"] == "pending"
    timeline_artifacts = session.stages["timeline"].artifacts
    assert timeline_artifacts and all(Path(p).exists() for p in timeline_artifacts)
    assert session.stages["concept"].artifacts
    assert all(Path(p).exists() for p in session.stages["concept"].artifacts)
    report = Path(session.stages["deliver"].artifacts[0])
    assert report.name == "EDIT_GOD_REPORT.md"
    text = report.read_text(encoding="utf-8")
    assert "no render in this mode" in text.lower()
    assert session.results["timeline"]["segments"] >= 2


def test_reference_analysis_is_measured(session, media_dir):
    session.run(**inputs(media_dir))
    reference_dir = Path(session.stages["reference"].artifacts[0])
    analysis_files = sorted(reference_dir.glob("*/analysis.json"))
    assert analysis_files, f"no analysis.json under {reference_dir}"
    data = json.loads(analysis_files[0].read_text(encoding="utf-8"))
    assert data["media"]["duration"] > 0
    assert data["shots"]["shot_count"] >= 1
    assert session.results["reference"]["shots"] >= 1


def test_delivery_without_outputs_raises(tmp_path):
    session = orchestrator.Session(workspace=tmp_path / "ws", label="empty",
                                   mode="godmode")
    with pytest.raises(RuntimeError):
        session.deliver()


def test_failed_reference_is_persisted_as_failed(session, tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    result = session.run(references=[broken], sources=list(session.inputs["sources"]),
                         revise=False)
    assert result["error"]
    saved = json.loads(Path(session.state_path).read_text(encoding="utf-8"))
    statuses = {name: stage["status"] for name, stage in saved["stages"].items()}
    assert "failed" in statuses.values()
    assert statuses["deliver"] != "done"


def test_session_roundtrip(session, media_dir):
    session.run(**inputs(media_dir))
    reloaded = orchestrator.Session.load(session.state_path, session.settings)
    assert reloaded.id == session.id
    assert reloaded.mode == session.mode
    assert [stage.status for stage in reloaded.stages.values()] == \
        [stage.status for stage in session.stages.values()]
    assert reloaded.results["timeline"] == session.results["timeline"]


def test_session_listing(session, media_dir):
    session.run(**inputs(media_dir))
    sessions = orchestrator.list_sessions(Path(session.workspace))
    assert any(entry["id"] == session.id for entry in sessions)
    assert orchestrator.find_session(Path(session.workspace), session.id)
    with pytest.raises(Exception):
        orchestrator.find_session(Path(session.workspace), "does-not-exist")


def test_unknown_mode_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        orchestrator.Session(workspace=tmp_path / "ws", mode="yolo")


def test_media_overrides_reach_the_timeline(session, media_dir):
    session.run(**inputs(media_dir))
    project = session.results["timeline"]["project"] if "project" in \
        session.results["timeline"] else None
    assert session.settings["media"]["width"] == 270
    assert session.settings["media"]["height"] == 480
    assert float(session.settings["media"]["fps"]) == 24.0
    if project:
        assert project["aspect"] == "270:480"


def test_music_offset_remeasures_the_window(session, media_dir):
    """'na parte do refrão' means the beat grid must come from that window."""
    args = inputs(media_dir)
    args["overrides"] = {**args["overrides"], "music_offset": 1.0}
    args["sources"] = list(media_dir["sources"])[:2]
    result = session.run(**args)
    assert result["stages"]["timeline"] == "done"
    timeline = session._timeline
    assert timeline is not None
    assert timeline.music["offset"] == 1.0
    assert (session._music_analysis or {}).get("window_start") == 1.0
    assert abs(float(session._music_analysis["duration"]) - 2.5) < 0.6
    assert any("window" in entry.get("detail", "")
               for entry in session.log if entry.get("stage") == "music")


def test_impossible_music_offset_falls_back_to_zero(session, media_dir):
    """An offset beyond the track must not keep a grid it cannot describe."""
    args = inputs(media_dir)
    args["overrides"] = {**args["overrides"], "music_offset": 500.0}
    result = session.run(**args)
    assert result["stages"]["timeline"] == "done"
    assert session._timeline.music["offset"] == 0.0
    assert any("could not be measured" in entry.get("detail", "")
               for entry in session.log if entry.get("status") == "warning")


def test_memory_dials_shape_the_direction(tmp_path, media_dir):
    session = orchestrator.Session(workspace=tmp_path / "ws", label="mem",
                                   mode="creator")
    session.memory.set_dial("shake", 1.0)
    session.memory.set_dial("flashes", 0.0)
    session.memory.save()
    session.run(**inputs(media_dir))
    plan = json.loads((Path(session.stages["concept"].artifacts[0])
                       ).read_text(encoding="utf-8"))
    assert plan["provenance"]["memory_used"] is True
    assert plan["direction"]["shake"] > 0.6, "a maxed shake dial should push the cut"
    assert plan["direction"]["flash_share"] <= 0.2
    assert plan["direction_sources"]["shake"] in ("memory", "character", "style")
    assert Path(session.workspace, "memory", "memory.json").exists()


def test_analyst_mode_stops_before_the_timeline(tmp_path, media_dir):
    session = orchestrator.Session(workspace=tmp_path / "ws", label="analyst",
                                   mode="analyst")
    result = session.run(**inputs(media_dir))
    assert result["stages"]["timeline"] == "skipped"
    assert "research report" in session.stages["timeline"].detail
    assert result["stages"]["reference"] == "done"


def test_missing_character_is_blocked_not_invented(session, media_dir):
    args = inputs(media_dir)
    args["character_brief"] = None
    result = session.run(**args)
    assert result["stages"]["character"] == "blocked"
    assert "brief" in session.stages["character"].detail


def test_missing_music_file_is_blocked_not_recommended(session, media_dir, tmp_path):
    args = inputs(media_dir)
    args["music"] = [str(tmp_path / "nope.wav")]
    result = session.run(**args)
    assert result["stages"]["music"] == "blocked"
    detail = session.stages["music"].detail
    assert "file not found" in detail
    assert result["results"]["music"]["recommended"] is None
    assert result["results"]["music"]["rejected"]
    # the timeline still gets built from the reference tempo grid
    assert result["stages"]["timeline"] == "done"


def test_stage_report_is_readable(session, media_dir):
    session.run(**inputs(media_dir))
    text = session.stage_report()
    assert "timeline" in text
    assert "deliver" in text
