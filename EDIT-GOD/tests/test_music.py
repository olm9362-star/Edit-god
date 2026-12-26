"""Music finder: measure locally, rank with reasons, never invent metrics."""

from __future__ import annotations

import pytest

from core import music


def test_analyse_local_measures_real_files(media_dir):
    candidates = music.analyse_local([media_dir["music"]])
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.measured, "local files must be measured"
    assert candidate.measured["bpm"] is not None
    assert candidate.measured["duration"] > 0
    assert candidate.measured["method"] in ("spectral-flux", "rms-diff")


def test_analyse_local_reports_missing_files(tmp_path):
    candidates = music.analyse_local([tmp_path / "nope.wav"])
    assert candidates[0].warnings
    assert candidates[0].measured == {}
    assert candidates[0].usable is False
    assert candidates[0].to_dict()["usable"] is False


def test_usable_flag_marks_real_audio(media_dir):
    candidate = music.analyse_local([media_dir["music"]])[0]
    assert candidate.usable is True
    external = music.external_candidate("Track", url="https://sound.example/x",
                                        source="sound.example")
    assert external.usable is True


def test_rank_prefers_bpm_and_duration_fit(media_dir):
    candidates = music.analyse_local([media_dir["music"]])
    bpm = candidates[0].measured["bpm"]
    ranked = music.rank(candidates, target_bpm=float(bpm), target_duration=3.0,
                        target_energy=0.6)
    assert ranked[0].score > 30
    assert any("BPM" in reason for reason in ranked[0].reasons)
    assert any("length" in reason for reason in ranked[0].reasons)


def test_short_track_is_flagged(media_dir):
    candidates = music.analyse_local([media_dir["music"]])
    ranked = music.rank(candidates, target_duration=60.0)
    assert any("shorter than the edit" in warning for warning in ranked[0].warnings)


def test_external_candidate_requires_source_for_bpm():
    with pytest.raises(ValueError):
        music.external_candidate("Track", bpm=128.0)
    candidate = music.external_candidate("Track", artist="Artist",
                                         url="https://sound.example/x",
                                         source="sound.example", bpm=128.0,
                                         licence="trending_audio")
    assert candidate.measured["bpm"] == 128.0
    assert candidate.measured["origin"].startswith("reported by")
    assert any("reported" in warning for warning in candidate.warnings)
    assert candidate.to_dict()["licence_note"]


def test_external_candidate_without_audio_scores_lower():
    measured = music.Candidate(title="local", measured={"bpm": 120, "duration": 10})
    unmeasured = music.Candidate(title="external")
    ranked = music.rank([measured, unmeasured], target_bpm=120, target_duration=10)
    assert ranked[0].title == "local"
    assert any("unmeasured" in warning for warning in
               next(c for c in ranked if c.title == "external").warnings)


def test_plateau_picks_and_explains():
    best = music.Candidate(title="best", score=80.0)
    weak = music.Candidate(title="weak", score=10.0)
    pick = music.plateau([best, weak])
    assert pick["recommended"]["title"] == "best"
    assert pick["fallback"] is None
    empty = music.plateau([])
    assert empty["recommended"] is None


def test_platform_notes_are_caveats():
    notes = music.platform_notes()
    assert any("licence" in note.lower() for note in notes)
    assert any("never" in note.lower() or "popularity" in note.lower() for note in notes)
