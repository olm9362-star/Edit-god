"""Creator DNA: build from measurements, validate, fuse, evolve, map to direction."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from core import analysis, character, style_profile


@pytest.fixture(scope="module")
def report(media_dir, tmp_path_factory) -> dict:
    out = tmp_path_factory.mktemp("dna")
    options = analysis.AnalysisOptions(sample_width=48, sample_fps=6.0, with_keyframes=False)
    return analysis.analyze(media_dir["reference"], out, options)


@pytest.fixture(scope="module")
def profile(report) -> dict:
    return style_profile.from_analysis(report, name="ref measured", creator="Ref Editor")


def test_profile_is_schema_valid_and_sourced(profile):
    assert profile["schema"] == style_profile.SCHEMA
    assert style_profile.validate(profile) == []
    assert profile["verified"] is True
    assert profile["provenance"]["sources"]
    assert profile["pacing"]["cuts_per_second"] is not None
    assert profile["signature"], "signature lines should be generated"
    assert any("cuts/s" in line for line in profile["signature"])


def test_structure_inference(profile):
    structure = profile["structure"]
    assert set(structure) == {"intro", "build", "climax", "outro"}
    assert structure["intro"]["count"] >= 0


def test_validate_catches_bad_values(profile):
    broken = copy.deepcopy(profile)
    broken["pacing"]["cuts_per_second"] = "fast"
    assert any("cuts_per_second" in problem for problem in style_profile.validate(broken))

    broken = copy.deepcopy(profile)
    broken["schema"] = "nope"
    assert style_profile.validate(broken)

    broken = copy.deepcopy(profile)
    broken["transitions"] = {"hard_cut_share": 0.8, "flash_share": 0.6}
    assert any("shares" in problem for problem in style_profile.validate(broken))

    broken = copy.deepcopy(profile)
    broken["provenance"]["sources"] = []
    assert style_profile.validate(broken)


def test_fuse_blends_numbers_and_labels(profile):
    other = copy.deepcopy(profile)
    other["id"] = "other"
    other["name"] = "other"
    other["pacing"]["cuts_per_second"] = profile["pacing"]["cuts_per_second"] * 3
    other["colour"]["labels"] = ["neon"]
    other["colour"]["palette"] = ["#ff0000"]
    fused = style_profile.fuse([profile, other], name="fusion", weights=[0.5, 0.5])
    expected = (profile["pacing"]["cuts_per_second"] + other["pacing"]["cuts_per_second"]) / 2
    assert fused["pacing"]["cuts_per_second"] == pytest.approx(expected, rel=1e-3)
    assert "neon" in fused["colour"]["labels"]
    assert "#ff0000" in fused["colour"]["palette"]
    assert fused["provenance"]["fusion"]
    assert style_profile.validate(fused) == []


def test_fuse_requires_two_profiles(profile):
    with pytest.raises(ValueError):
        style_profile.fuse([profile], name="nope")


def test_evolve_scales_requested_dimension(profile):
    evolved = style_profile.evolve(profile, name="evolved",
                                   more={"shake": {"mean": 1.25},
                                         "colour_labels": ["neon"]})
    if profile["shake"].get("mean") is not None:
        assert evolved["shake"]["mean"] == pytest.approx(
            profile["shake"]["mean"] * 1.25, rel=1e-3)
    assert "neon" in evolved["colour"]["labels"]
    assert evolved["provenance"]["evolved_from"] == profile["id"]
    assert evolved["id"].endswith("evolved")


def test_save_load_find(tmp_path: Path, profile):
    path = style_profile.save(profile, tmp_path)
    assert path.exists()
    loaded = style_profile.load(path)
    assert loaded["id"] == profile["id"]
    assert style_profile.find(tmp_path, "Ref Editor") is not None
    assert style_profile.find(tmp_path, profile["id"]) is not None
    assert style_profile.find(tmp_path, "nobody") is None
    assert len(style_profile.load_all(tmp_path)) == 1


def test_to_direction_maps_measurements(profile):
    direction = style_profile.to_direction([profile], mode="style_match")
    assert direction["grade"] in style_profile.GRADE_CANDIDATES
    assert 0 <= direction["shake"] <= 1
    assert direction["_pacing_target"]["cuts_per_second"] > 0
    assert direction["_pacing_target"]["min_shot"] < direction["_pacing_target"]["max_shot"]
    assert direction["style_mode"] == "style_match"
    assert direction["creators"] == ["Ref Editor"]


def test_evolution_and_experimental_modes_differ(profile):
    base = style_profile.to_direction([profile], mode="style_match")
    evolved = style_profile.to_direction([profile], mode="style_evolution")
    experimental = style_profile.to_direction([profile], mode="experimental")
    assert evolved["flash_share"] <= base["flash_share"]
    assert evolved["shake"] >= base["shake"]
    assert experimental["intensity_curve"] == "wave"


def test_suggest_grade_reacts_to_colour():
    dark = {"colour": {"mean_luma": 45, "mean_saturation": 0.3, "warmth": -0.05}}
    bright = {"colour": {"mean_luma": 190, "mean_saturation": 0.3, "warmth": 0.02}}
    assert style_profile.suggest_grade(dark)[0] == "dark"
    assert style_profile.suggest_grade(bright)[0] in ("neutral", "bleach", "anime")


def test_shipped_profiles_are_valid():
    folder = Path(__file__).resolve().parents[1] / "profiles" / "creators"
    profiles = style_profile.load_all(folder)
    assert profiles, "expected at least the demo profile"
    for entry in profiles:
        assert style_profile.validate(entry) == [], entry.get("id")


def test_shipped_character_presets_are_marked_as_direction():
    folder = Path(__file__).resolve().parents[1] / "profiles" / "characters"
    presets = character.load_all(folder)
    assert {p.id for p in presets} >= {"gojo", "toji", "dio", "goku"}
    for preset in presets:
        assert preset.verified is False
        assert preset.facts and all(f.get("source") for f in preset.facts)
