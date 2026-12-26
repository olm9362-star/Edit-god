"""Timeline construction: geometry, beat grid, invariants, validation, IO."""

from __future__ import annotations

import json

import pytest

from core import effects, timeline


def make_sources(media_dir, duration: float = 4.0) -> list[timeline.ShotSource]:
    return [timeline.ShotSource(path=str(path), duration=duration, motion=0.4,
                                luma=100.0) for path in media_dir["sources"]]


def make_music(seconds: float = 6.0, bpm: float = 100.0) -> dict:
    period = 60.0 / bpm
    beats = []
    index = 0
    while index * period < seconds:
        beats.append({"time": round(index * period, 3), "strength": 1.0,
                      "downbeat": index % 4 == 0})
        index += 1
    return {"bpm": bpm, "duration": seconds, "beats": beats, "drops": []}


def make_context(media_dir, **overrides) -> dict:
    context = {
        "sources": [source.to_dict() if hasattr(source, "to_dict") else source
                    for source in make_sources(media_dir)],
        "music": make_music(),
        "direction": {"grade": "cinematic", "shake": 0.5, "flash_share": 0.2,
                      "text": [{"text": "HOOK", "at": 0.1, "until": 1.4}]},
        "settings": {"timeline": {"min_shot_seconds": 0.28, "max_shot_seconds": 1.4,
                                  "beat_snap_tolerance": 0.06},
                     "media": {"width": 270, "height": 480, "fps": 24}},
        "target_duration": 6.0,
    }
    context.update(overrides)
    return context


@pytest.fixture()
def built(media_dir) -> timeline.Timeline:
    return timeline.build(make_context(media_dir))


def test_build_requires_sources(media_dir):
    with pytest.raises(ValueError):
        timeline.build(make_context(media_dir, sources=[]))
    with pytest.raises(ValueError):
        timeline.build(make_context(media_dir, sources=[
            {"path": str(media_dir["sources"][0]), "duration": 0.05}]))


def test_timeline_covers_the_target(built):
    assert built.segments
    assert built.total_duration == pytest.approx(6.0, abs=0.02)
    assert built.segments[0].start == 0.0


def test_geometry_invariant(built):
    """prev.end == next.start + next.transition_in.duration (the overlap rule)."""
    assert built.validate() == []
    previous_end = None
    for segment in built.segments:
        if previous_end is not None:
            assert previous_end == pytest.approx(
                segment.start + segment.transition_in.duration, abs=0.02)
        previous_end = segment.end
        assert segment.end > segment.start
        assert segment.duration > 0
        assert segment.transition_in.duration <= segment.duration


def test_source_windows_stay_inside_clip(built, media_dir):
    lengths = {str(source.path): source.duration for source in make_sources(media_dir)}
    assert built.validate(asset_durations=lengths) == []


def test_sources_rotate(built):
    used = {segment.source for segment in built.segments}
    assert len(used) >= 2, "cuts should not stay on a single source"


def test_cuts_land_on_the_beat_grid(built):
    grid = {round(beat["time"], 3) for beat in make_music()["beats"]}
    for cut in built.cut_times:
        nearest = min(grid, key=lambda value: abs(value - cut))
        assert abs(nearest - cut) <= 0.061, f"cut at {cut} is off-grid"


def test_segments_carry_effects_and_grade(built):
    assert any(effect.name == "grade" for segment in built.segments
               for effect in segment.effects)
    assert all(0 < segment.intensity <= 1.0 for segment in built.segments)
    for segment in built.segments:
        for effect in segment.effects:
            effects.validate(effect.name)
    names = {effect.name for segment in built.segments for effect in segment.effects}
    assert names & {"shake_impact", "shake_directional", "shake_handheld"}, names


def test_labels_cover_hook_and_outro(built):
    labels = [segment.label for segment in built.segments]
    assert "hook" in labels
    assert labels[-1] in ("outro", "body", "climax")


def test_text_element_is_placed_once(built):
    texts = [segment.text for segment in built.segments if segment.text]
    assert len(texts) <= 1
    if texts:
        assert texts[0]["text"] == "HOOK"
        assert texts[0]["until"] <= texts[0].get("until") + 1e-6


def test_higher_shake_preference_uses_shake(built, media_dir):
    calm = timeline.build(make_context(media_dir, direction={"grade": "clean",
                                                             "shake": 0.0,
                                                             "flash_share": 0.0}))
    def shake_count(plan):
        return sum(1 for segment in plan.segments for effect in segment.effects
                   if effect.name.startswith("shake"))
    assert shake_count(built) >= shake_count(calm)


def test_no_beats_still_builds(media_dir):
    music = {"bpm": None, "duration": 5.0, "beats": [], "drops": []}
    plan = timeline.build(make_context(media_dir, music=music))
    assert plan.segments
    assert plan.total_duration == pytest.approx(5.0, abs=0.05)


def test_drops_add_impact(media_dir):
    music = make_music()
    music["drops"] = [{"time": 3.0, "strength": 1.0}]
    plan = timeline.build(make_context(media_dir, music=music))
    near_drop = [segment for segment in plan.segments
                 if abs(segment.start - 3.0) < 0.25]
    assert near_drop, "a segment should start on the drop"
    assert any(effect.name in ("zoom_pulse", "rgb_split", "flash")
               for segment in near_drop for effect in segment.effects)


def test_short_source_gets_speed_or_window_guard(media_dir):
    short = [{"path": str(media_dir["sources"][0]), "duration": 0.5}]
    plan = timeline.build(make_context(media_dir, sources=short,
                                       target_duration=3.0))
    assert plan.segments
    for segment in plan.segments:
        assert segment.source_out <= 0.5 + 0.05
        assert segment.speed <= 8


def test_effect_bundle_from_direction(media_dir):
    plan = timeline.build(make_context(media_dir, direction={
        "grade": "cold", "effect_bundle": "dark_impact"}))
    assert plan.project["effect_bundle"] == "dark_impact"
    names = {effect.name for segment in plan.segments for effect in segment.effects}
    assert "letterbox" in names, "bundle extras should be used"


def test_deterministic_build(media_dir):
    first = timeline.build(make_context(media_dir)).to_dict()
    second = timeline.build(make_context(media_dir)).to_dict()
    first["created_at"] = second["created_at"] = None
    assert first == second


def test_to_dict_and_roundtrip(built, tmp_path):
    payload = built.to_dict()
    json.dumps(payload)
    assert payload["schema"] == timeline.SCHEMA
    assert payload["project"]["aspect"] == "270:480"
    path = built.save(tmp_path / "timeline.json")
    assert path.exists()
    loaded = timeline.Timeline.load(path)
    assert loaded.total_duration == pytest.approx(built.total_duration, abs=1e-6)
    assert len(loaded.segments) == len(built.segments)
    assert loaded.validate() == []


def test_validate_detects_broken_geometry(built):
    broken = timeline.Timeline.from_dict(built.to_dict())
    broken.segments[1].start = broken.segments[0].start
    broken.segments[1].end = broken.segments[0].end
    assert broken.validate()


def test_validate_detects_unknown_effect(built):
    broken = timeline.Timeline.from_dict(built.to_dict())
    broken.segments[0].effects.append(timeline.EffectSpec(name="not_a_filter"))
    assert any("not_a_filter" in problem for problem in broken.validate())


def test_describe_is_human_readable(built):
    text = built.describe()
    assert "Segment" in text or "segment" in text
    assert "HOOK" not in text or "text" in text.lower()


# --------------------------------------------------------------------------- #
# on-screen copy: phrases hold over a run of cuts, and text always reaches pixels
# --------------------------------------------------------------------------- #
def test_focus_phrase_holds_across_fast_cuts(media_dir):
    """A phrase must stay on screen over a run of shots, not blink for one cut."""
    context = make_context(media_dir, direction={
        "grade": "cinematic",
        "focus_text": {"text": "YOU'RE MY BROTHER", "at": 1.0, "hold": 2.5},
    })
    built = timeline.build(context)
    carrying = [s for s in built.segments if s.text and s.text.get("role") == "focus phrase"]
    assert len(carrying) >= 2
    assert carrying[0].start <= 1.0 < carrying[0].end
    assert all(s.text["text"] == "YOU'RE MY BROTHER" for s in carrying)
    shown = sum(s.text["until"] - s.text["at"] for s in carrying)
    assert shown == pytest.approx(2.5, abs=0.3)
    assert all(s.text["until"] > s.text["at"] for s in carrying)


def test_focus_phrase_defaults_to_the_climax(media_dir):
    context = make_context(media_dir, direction={
        "grade": "cinematic", "focus_text": {"text": "YOU'RE MY BROTHER"}})
    built = timeline.build(context)
    carrying = [s for s in built.segments if s.text and s.text.get("role") == "focus phrase"]
    assert carrying
    climax = float(built.project["climax_position"]) * built.total_duration
    assert carrying[0].start <= climax + 0.01 <= carrying[-1].end


def test_label_text_stays_inside_its_block(media_dir):
    """A label written for the whole edit must not land past a short block."""
    context = make_context(media_dir, direction={
        "grade": "cinematic",
        "text": [{"text": "HOOK", "at": 0.1, "until": 1.4},
                 {"text": "CLIMAX", "at": 5.9, "until": 6.0}],
    })
    built = timeline.build(context)
    assert any(seg.text for seg in built.segments)
    for seg in built.segments:
        if not seg.text:
            continue
        assert 0.0 <= seg.text["at"] < seg.duration
        assert seg.text["until"] > seg.text["at"]


def test_text_without_a_typography_effect_still_renders(media_dir, tmp_path):
    """Plans may set segment text without the effect; the copy must not vanish."""
    from core import render as render_mod

    built = timeline.build(make_context(media_dir))
    seg = built.segments[0]
    assert seg.text
    seg.effects = [effect for effect in seg.effects if effect.name != "typography"]
    statements, _ = render_mod.segment_filtergraph(seg, built, tmp_path, ff=None)
    assert "drawtext" in ";".join(statements)
    written = tmp_path / "texts" / f"segment_{seg.index:03d}.txt"
    assert written.read_text(encoding="utf-8") == seg.text["text"]
