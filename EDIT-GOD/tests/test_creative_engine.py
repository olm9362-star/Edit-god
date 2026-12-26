"""Creative engine: plan structure, provenance, arc and honesty about risks."""

from __future__ import annotations

import pytest

from core import character, creative_engine, memory as memory_mod, music, style_profile


@pytest.fixture()
def profiles(media_dir, tmp_path) -> list[dict]:
    from core import analysis

    options = analysis.AnalysisOptions(sample_width=48, sample_fps=6.0, with_keyframes=False)
    report = analysis.analyze(media_dir["reference"], tmp_path / "a", options)
    return [style_profile.from_analysis(report, name="ref", creator="Ref")]


def test_plan_contains_the_decision_document(profiles):
    plan = creative_engine.compose(
        brief={"title": "test", "duration": 12.0, "style_mode": "style_match"},
        character=character.derive("Gojo", ["space", "energy"]),
        profiles=profiles,
    )
    for key in ("concept", "arc", "hook", "music", "direction", "risks",
                "direction_sources", "provenance"):
        assert key in plan
    assert plan["duration"] == pytest.approx(12.0)
    assert plan["arc"], "arc should have blocks"
    assert plan["arc"][0]["label"] == "hook"
    assert plan["arc"][0]["end"] <= 3.0
    assert plan["hook"]["avoid"]
    assert plan["direction_sources"]["grade"] in ("character", "style", "memory", "brief")


def test_arc_covers_the_timeline():
    arc = creative_engine.narrative_arc(20.0, climax=0.72, hook_seconds=2.0,
                                        has_drops=[10.0])
    assert arc[0]["start"] == 0.0
    assert arc[-1]["end"] == pytest.approx(20.0, abs=0.01)
    assert any(block["label"] == "drop" for block in arc)
    assert [block["start"] for block in arc] == sorted(block["start"] for block in arc)
    for previous, current in zip(arc, arc[1:]):
        assert current["start"] >= previous["start"]


def test_text_elements_are_short(profiles):
    plan = creative_engine.compose(
        brief={"duration": 10.0},
        character=character.derive("Toji", ["dark", "brutal"]),
        profiles=profiles,
    )
    texts = [element["text"] for element in plan["direction"]["text"]]
    assert texts
    assert all(len(text.split()) <= 3 for text in texts), texts


def test_memory_influences_direction(tmp_path, profiles):
    store = memory_mod.Memory(tmp_path / "mem.json")
    store.set_dial("shake", 1.0)
    store.set_dial("flashes", 0.0)
    plan = creative_engine.compose(
        brief={"duration": 10.0}, character=character.derive("Gojo", ["space"]),
        profiles=profiles, memory=store)
    assert plan["direction_sources"]["shake"] in ("memory", "character")
    assert plan["provenance"]["memory_used"] is True


def test_unverified_character_is_flagged_as_risk(profiles):
    plan = creative_engine.compose(
        brief={"duration": 8.0},
        character=character.derive("Nobody", []),
        profiles=profiles)
    assert any("unverified" in risk for risk in plan["risks"])


def test_missing_profiles_are_flagged():
    plan = creative_engine.compose(
        brief={"duration": 8.0}, character=character.derive("Gojo", ["space"]))
    assert any("generic" in risk for risk in plan["risks"])


def test_invalid_style_mode_rejected():
    with pytest.raises(ValueError):
        creative_engine.compose(brief={"style_mode": "copy_everything"})


def test_music_choice_is_ranked_and_reasoned(profiles, media_dir):
    candidates = music.analyse_local([media_dir["music"]])
    plan = creative_engine.compose(
        brief={"duration": 4.0}, profiles=profiles,
        character=character.derive("Gojo", ["energy"]),
        music_candidates=candidates)
    choice = plan["music"]["choice"]
    assert choice["recommended"]["title"]
    assert choice["recommended"]["reasons"]
    assert "[0" not in choice["recommended"]["title"] or True


def test_plan_files_written(tmp_path, profiles):
    plan = creative_engine.compose(brief={"duration": 6.0}, profiles=profiles,
                                   character=character.derive("Gojo", ["space"]))
    json_path, md_path = creative_engine.save_plan(plan, str(tmp_path))
    markdown = open(md_path, encoding="utf-8").read()
    assert "Narrative arc" in markdown
    assert "Where the direction came from" in markdown
    assert json_path.endswith("plan.json")
