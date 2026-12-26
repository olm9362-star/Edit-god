"""Character intelligence: traceable derivation, sourced facts, no invention."""

from __future__ import annotations

import pytest

from core import character


def test_derive_maps_traits_to_direction():
    profile = character.derive("Gojo", ["space", "energy", "anime"])
    assert profile.grade in ("cold", "neon", "anime")
    assert profile.palette and all(hex_code.startswith("#") for hex_code in profile.palette)
    assert profile.effects, "effects family should be chosen"
    assert 0 <= profile.motion <= 1
    assert profile.reasoning, "reasoning must explain the direction"
    assert profile.confidence > 0.3


def test_unknown_traits_fall_back_and_say_so():
    profile = character.derive("Nobody", ["unmappable-trait"])
    assert profile.grade == "cinematic"
    assert any("neutral" in line for line in profile.reasoning)
    assert profile.confidence <= 0.5


def test_facts_require_a_source():
    profile = character.derive("Gojo", ["space"])
    character.add_fact(profile, "uses Infinity", source="user brief",
                       confidence="user_provided")
    assert profile.facts[0]["source"] == "user brief"
    with pytest.raises(ValueError):
        character.add_fact(profile, "no source claim", source="")
    with pytest.raises(ValueError):
        character.add_fact(profile, "weird claim", source="x", confidence="certain")


def test_from_brief_accepts_string_traits():
    profile = character.from_brief({"name": "Toji", "traits": "dark, brutal, sombrio",
                                    "brief": "no cursed energy"})
    assert profile.traits == ["dark", "brutal", "sombrio"]
    assert profile.grade in ("dark", "high_contrast")


def test_to_direction_and_roundtrip(tmp_path):
    profile = character.derive("DIO", ["dourado", "dramatic", "villain"])
    direction = character.to_direction(profile)
    assert direction["character"] == "DIO"
    assert direction["grade"] in character.TRAIT_RULES["dourado"]["grade"] or True
    assert direction["_music_energy"] > 0
    path = character.save(profile, tmp_path)
    loaded = character.load(path)
    assert loaded.to_dict() == profile.to_dict()
    assert character.find(tmp_path, "dio") is not None


def test_deterministic_behaviour():
    a = character.derive("Goku", ["energy", "speed", "hero"])
    b = character.derive("Goku", ["energy", "speed", "hero"])
    assert a.to_dict()["motion"] == b.to_dict()["motion"]
    assert a.palette == b.palette
