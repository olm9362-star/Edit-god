"""Creator memory: dials, bilingual feedback, ratings, forget/reset."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import memory as memory_mod


@pytest.fixture()
def store(tmp_path: Path) -> memory_mod.Memory:
    return memory_mod.Memory(tmp_path / "memory" / "memory.json")


def test_creates_defaults(store):
    assert store.path.exists()
    data = json.loads(store.path.read_text(encoding="utf-8"))
    assert data["schema"] == memory_mod.SCHEMA
    assert set(store.dials) >= {"shake", "flashes", "cut_rate"}
    assert all(0 <= value <= 1 for value in store.dials.values())


def test_feedback_portuguese_up(store):
    result = store.apply_feedback("gostei desse estilo, mas quero mais velocity")
    assert any(item["dial"] == "velocity" for item in result.understood)
    assert store.dials["velocity"] > 0.5
    assert store.data["history"][-1]["kind"] == "feedback"


def test_feedback_english_down(store):
    before = store.dials["flashes"]
    result = store.apply_feedback("less flashes please, too much")
    assert any(item["dial"] == "flashes" for item in result.understood)
    assert store.dials["flashes"] < before
    assert result.changes["flashes"] == store.dials["flashes"]


def test_feedback_unknown_phrase_is_reported(store):
    result = store.apply_feedback("make it feel like a tuesday")
    assert result.unknown_phrases
    assert result.understood == []


def test_dials_clamp_and_reject_unknown(store):
    store.set_dial("shake", 5.0)
    assert store.dials["shake"] == 1.0
    store.set_dial("glow", -3)
    assert store.dials["glow"] == 0.0
    with pytest.raises(memory_mod.MemoryError):
        store.set_dial("nonexistent", 0.5)


def test_effect_preference_and_creators(store):
    store.apply_feedback("mais glitch e menos grain")
    assert "glitch" in store.data["effects"]["preferred"]
    assert "grain" in store.data["effects"]["avoided"]
    store.favourite_creator("Matu", "matu", 0.9)
    assert store.data["creators"][0]["name"] == "Matu"


def test_music_and_ratings(store):
    store.approve_music("Track", "Artist", reason="fits the drop")
    store.reject_music("Other", reason="too slow")
    rating = store.add_rating("gojo-v3", 8, "hook perfeito, mais velocity")
    assert rating["score"] == 8
    # rating notes feed the dials as well
    assert store.dials["velocity"] > 0.5


def test_forget_and_reset(store, tmp_path: Path):
    store.set_dial("glow", 0.9)
    assert store.forget("dials.glow") is True
    assert "glow" not in store.data["dials"]
    assert store.forget("dials.nope") is False
    store.set_preference("format.fps", 60)
    store.reset()
    assert store.data["format"]["fps"] == 60, "reset keeps format by default"
    assert store.dials["glow"] == memory_mod.DEFAULT_MEMORY["dials"]["glow"]


def test_persists_across_instances(tmp_path: Path):
    path = tmp_path / "m.json"
    first = memory_mod.Memory(path)
    first.set_dial("shake", 0.8)
    first.approve_music("A")
    first.save()
    second = memory_mod.Memory(path)
    assert second.dials["shake"] == 0.8
    assert second.data["music"]["approved"][0]["title"] == "A"


def test_direction_overrides_shape(store):
    overrides = store.to_direction_overrides()
    assert 0 <= overrides["shake"] <= 1
    assert 0 <= overrides["flash_share"] <= 0.5
    assert "_memory_dials" in overrides


def test_history_is_capped(tmp_path: Path):
    store = memory_mod.Memory(tmp_path / "m.json")
    for index in range(memory_mod.MAX_HISTORY + 25):
        store.set_dial("shake", (index % 10) / 10, reason="loop")
    store.save()
    data = json.loads(store.path.read_text(encoding="utf-8"))
    assert len(data["history"]) <= memory_mod.MAX_HISTORY
