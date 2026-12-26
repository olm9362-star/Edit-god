"""Config loading: the dependency-free YAML subset must be trustworthy."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import config

SAMPLE = """
# comment line
version: 1
workspace_root: workspace
mode_default: creator
media:
  width: 1080          # inline comment
  fps: 30
  names: [a, b, "c d"]
  nested:
    deep: true
    ratio: 0.5
list_block:
  - cut
  - fade
  - name: hblur
    duration: 0.12
quoted:
  text: "colon: inside"
  single: 'it"s fine'
nullish: ~
"""


def test_parse_yaml_scalars_and_nesting():
    data = config.parse_yaml(SAMPLE)
    assert data["version"] == 1
    assert data["media"]["width"] == 1080
    assert data["media"]["names"] == ["a", "b", "c d"]
    assert data["media"]["nested"]["deep"] is True
    assert data["media"]["nested"]["ratio"] == 0.5
    assert data["nullish"] is None


def test_parse_yaml_list_of_scalars_and_mappings():
    data = config.parse_yaml(SAMPLE)
    assert data["list_block"][0] == "cut"
    assert data["list_block"][2] == {"name": "hblur", "duration": 0.12}


def test_parse_yaml_quoted_values():
    data = config.parse_yaml(SAMPLE)
    assert data["quoted"]["text"] == "colon: inside"
    assert data["quoted"]["single"] == 'it"s fine'


def test_shipped_settings_load_with_expected_values():
    settings = config.load_settings()
    assert settings["media"]["width"] == 1080
    assert settings["media"]["height"] == 1920
    assert settings["timeline"]["intensity_curve"] == "arc"
    assert settings["quality"]["max_flash_hz"] == 3.0
    assert settings["safety"]["require_sources_for_trends"] is True
    assert settings["sources"], "settings source files should be recorded"


def test_deep_merge_and_get():
    base = {"a": {"b": 1, "c": 2}, "d": 3}
    merged = config.deep_merge(base, {"a": {"c": 9}, "e": 4})
    assert merged["a"] == {"b": 1, "c": 9}
    assert merged["e"] == 4
    assert base["a"]["c"] == 2, "merge must not mutate the base"
    assert config.get(merged, "a.c") == 9
    assert config.get(merged, "a.z", "fallback") == "fallback"


def test_env_override(monkeypatch):
    monkeypatch.setenv("EDITGOD_FPS", "60")
    settings = config.load_settings()
    assert settings["media"]["fps"] == 60


def test_invalid_top_level_raises(tmp_path: Path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("- 1\n- 2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        config.load_settings(bad)


def test_effects_and_grades_configs_are_loadable():
    effects = config.effects_config()
    assert "bundles" in effects
    assert "anime_hyperkinetic" in effects["bundles"]
    assert effects["bundles"]["anime_hyperkinetic"]["params"]["shake_impact"]["scale"] == 1.25
    grades = config.grades_config()
    assert "dark" in grades["grades"]
    assert grades["mood_map"]["sombrio"] == "dark"
