"""Virality engine: structural scoring with evidence, never a reach forecast."""

from __future__ import annotations

import pytest

from core import timeline, virality


def music(seconds: float = 6.0, bpm: float = 100.0, drops: list[float] | None = None) -> dict:
    period = 60.0 / bpm
    beats = []
    index = 0
    while index * period < seconds:
        beats.append({"time": round(index * period, 3), "strength": 1.0,
                      "downbeat": index % 4 == 0})
        index += 1
    return {"bpm": bpm, "duration": seconds, "beats": beats,
            "drops": [{"time": drop, "strength": 1.0} for drop in (drops or [])]}


def build(media_dir, direction: dict | None = None, music_data: dict | None = None,
          target: float = 6.0) -> timeline.Timeline:
    context = {
        "sources": [{"path": str(path), "duration": 4.0, "motion": 0.4}
                    for path in media_dir["sources"]],
        "music": music_data or music(),
        "direction": direction or {},
        "settings": {"timeline": {"min_shot_seconds": 0.28, "max_shot_seconds": 1.4},
                     "media": {"width": 270, "height": 480, "fps": 24}},
        "target_duration": target,
    }
    return timeline.build(context)


@pytest.fixture()
def report(media_dir) -> dict:
    plan = build(media_dir, direction={"grade": "cinematic", "shake": 0.6,
                                       "flash_share": 0.25,
                                       "text": [{"text": "HOOK"}]})
    return virality.evaluate(plan, beats=music()["beats"], research_fresh=3)


def test_report_shape(report):
    assert 0 <= report["overall"] <= 100
    assert set(report["subscores"]) == {"hook", "retention", "impact",
                                        "shareability", "platform"}
    for name, block in report["subscores"].items():
        assert 0 <= block["score"] <= 1, name
        assert block["evidence"], f"{name} must show evidence"


def test_no_fabricated_metrics(report):
    text = str(report)
    # the words may only appear inside the disclaimer, never as claimed numbers
    assert "not a prediction" in report["disclaimer"].lower()
    assert "no number here should be presented as a forecast" in report["disclaimer"]
    body = text.replace(report["disclaimer"], "")
    for word in ("views", "likes", "followers", "retention rate", "watch time"):
        assert word not in body.lower(), f"{word} must not be claimed"
    assert not any(ch.isdigit() for ch in body.lower().split("views")[0][-4:]
                   if "views" in body.lower())


def test_weights_sum_to_one(report):
    assert sum(report["weights"].values()) == pytest.approx(1.0, abs=1e-6)
    recomputed = sum(report["subscores"][name]["score"] * weight
                     for name, weight in report["weights"].items())
    assert report["overall"] == pytest.approx(round(recomputed * 100, 1), abs=0.15)


def test_beat_sync_reflects_the_grid(media_dir):
    plan = build(media_dir)
    synced = virality.evaluate(plan, beats=music()["beats"])
    assert synced["beat_sync_ratio"] > 0.5
    assert any("on the beat" in item for item in synced["subscores"]["impact"]["evidence"])


def test_missing_beats_are_handled(media_dir):
    plan = build(media_dir)
    report = virality.evaluate(plan, beats=None)
    assert report["beat_sync_ratio"] is None
    assert any("beat" in note for note in report["recommendations"])


def test_hook_score_reacts_to_slow_opens(media_dir):
    fast = build(media_dir)
    slow_music = {"bpm": 60.0, "duration": 8.0,
                  "beats": [{"time": index * 1.0, "strength": 1.0} for index in range(8)],
                  "drops": []}
    slow = build(media_dir, music_data=slow_music, target=8.0,
                 direction={"shake": 0.0, "flash_share": 0.0})
    fast_report = virality.evaluate(fast, beats=music()["beats"])
    slow_report = virality.evaluate(slow, beats=slow_music["beats"])
    assert fast_report["subscores"]["hook"]["score"] >= \
        slow_report["subscores"]["hook"]["score"]


def test_drops_raise_impact(media_dir):
    plain = virality.evaluate(build(media_dir), beats=music()["beats"])
    dropped = virality.evaluate(build(media_dir, music_data=music(drops=[3.0])),
                                beats=music(drops=[3.0])["beats"])
    assert dropped["subscores"]["impact"]["score"] >= \
        plain["subscores"]["impact"]["score"]


def test_platform_checks_orientation_and_fps(media_dir):
    plan = build(media_dir)
    plan.project["fps"] = 24
    report = virality.evaluate(plan)
    evidence = " ".join(report["subscores"]["platform"]["evidence"])
    assert "9:16" in evidence
    plan.project["width"] = 1920
    plan.project["height"] = 1080
    landscape = virality.evaluate(plan)
    assert landscape["subscores"]["platform"]["score"] < \
        report["subscores"]["platform"]["score"]


def test_markdown_contains_disclaimer(report):
    markdown = virality.render_markdown(report)
    assert "structural" in markdown.lower()
    assert "Hook" in markdown
    assert "%" in markdown
    assert "forecast" in markdown.lower()


def test_research_freshness_is_reported(report):
    assert report["research_fresh_items"] == 3
