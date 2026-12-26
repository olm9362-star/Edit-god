"""Every shipped FFmpeg effect must actually compile and run.

Each parametrised case is a real ffmpeg invocation, so a broken filter graph
fails here instead of at render time.
"""

from __future__ import annotations

import subprocess

import pytest

from core import effects
from core.effects import EffectUnavailable


def effect_names() -> list[str]:
    return sorted(effects.BUILDERS) + ["grade"]


def params_for(name: str) -> dict:
    if name == "grade":
        return {"name": "cinematic", "strength": 0.9}
    if name == "typography":
        return {"text": "EDIT GOD 100%", "position": "bottom"}
    return {}


def build_command(name: str, ffmpeg_exe: str) -> list[str]:
    context = effects.EffectContext(width=270, height=480, fps=24, duration=1.0,
                                    intensity=0.6)
    params = params_for(name)
    fragments = effects.fragments(name, context, params)
    assert fragments, f"{name} produced no fragments"
    side = effects.side_input(name, context, params)
    statements = effects.compile_fragments(fragments, "[0:v]", "[vout]",
                                           f"e_{name}", "1:v" if side else None)
    command = [ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", "testsrc2=size=270x480:rate=24:duration=1"]
    if side:
        command += ["-f", "lavfi", "-i", side]
    command += ["-filter_complex", ";".join(statements), "-map", "[vout]",
                "-frames:v", "4", "-f", "null", "-"]
    return command


@pytest.mark.parametrize("name", effect_names())
def test_effect_renders(name, ffmpeg_exe):
    result = subprocess.run(build_command(name, ffmpeg_exe), capture_output=True,
                            text=True)
    assert result.returncode == 0, result.stderr.strip()[-700:]


def test_unknown_effect_is_rejected():
    context = effects.EffectContext(width=270, height=480, fps=24, duration=1.0)
    with pytest.raises(EffectUnavailable):
        effects.fragments("nonexistent_effect", context, {})


def test_availability_map_covers_the_catalog():
    availability = effects.available_effects()
    assert "grade" in availability
    for name in effects.BUILDERS:
        assert name in availability, name
    assert all(isinstance(value, bool) for value in availability.values())


def test_bundles_load_and_reference_real_effects():
    bundles = effects.load_bundles()
    assert bundles["bundles"], "expected bundled looks"
    for name, data in bundles["bundles"].items():
        assert data["params"], name
        assert data["description"], name
        for effect in list(data["params"]) + list(data.get("extra", [])):
            assert effect in effects.BUILDERS or effect == "grade", \
                f"{name}: unknown effect {effect}"


def test_auto_bundle_matches_labels():
    mapping = effects.load_bundles()["auto_bundle_by_label"]
    assert effects.auto_bundle(["anime", "energy"]) == mapping["anime"]
    assert effects.auto_bundle(["neon"]) == mapping["neon"]
    assert effects.auto_bundle(["dark"]) == mapping["dark"]
    assert effects.auto_bundle([]) is None
    assert effects.auto_bundle(["no-label-matches"]) is None


def test_bundle_lookup_and_apply():
    bundle_data = effects.bundle("glitch_tech")
    assert bundle_data["params"]
    starting = [{"name": "glitch", "params": {"intensity": 0.2}}, {"name": "glow"}]
    applied = effects.apply_bundle(starting, bundle_data)
    names = [entry["name"] for entry in applied]
    # overrides land on effects already in the timeline, extras get appended
    overrides = bundle_data["params"]["glitch"]
    glitch = next(entry for entry in applied if entry["name"] == "glitch")
    for key, value in overrides.items():
        assert glitch["params"][key] == value
    assert glitch["params"]["intensity"] == 0.2, "authored params must survive"
    # bundle params are a parameter library; only extras are auto-appended
    for extra in bundle_data["extra"]:
        assert extra in names
    assert names.count("glow") == 1, "no duplicate effects"
    assert effects.bundle("does-not-exist") == {}
    assert effects.bundle(None) == {}


def test_grade_and_transition_taxonomies():
    assert len(effects.GRADES) >= 10
    assert all(isinstance(name, str) and name for name in effects.GRADES)
    assert len(effects.TRANSITIONS) >= 6
    assert all(isinstance(name, str) and name for name in effects.TRANSITIONS)


def test_compile_fragments_namespaces_labels():
    context = effects.EffectContext(width=270, height=480, fps=24, duration=1.0)
    statements = effects.compile_fragments(effects.fragments("glow", context, {}),
                                           "[0:v]", "[vout]", "unique_id")
    joined = ";".join(statements)
    assert "unique_id" in joined
    assert joined.count("[") >= 2


def test_drawtext_escaping():
    escaped = effects.escape_drawtext("cut: 100% 'yes'")
    assert "\\:" in escaped
    assert "\\'" in escaped


def test_intensity_changes_the_graph():
    low = effects.EffectContext(width=270, height=480, fps=24, duration=1.0, intensity=0.05)
    high = effects.EffectContext(width=270, height=480, fps=24, duration=1.0, intensity=1.0)
    soft = effects.compile_fragments(effects.fragments("shake_impact", low, {}),
                                     "[0:v]", "[vout]", "a")
    hard = effects.compile_fragments(effects.fragments("shake_impact", high, {}),
                                     "[0:v]", "[vout]", "b")
    assert soft != hard


def test_fragments_are_deterministic():
    context = effects.EffectContext(width=270, height=480, fps=24, duration=1.0)
    first = effects.compile_fragments(effects.fragments("glitch", context, {}),
                                      "[0:v]", "[vout]", "x")
    second = effects.compile_fragments(effects.fragments("glitch", context, {}),
                                       "[0:v]", "[vout]", "x")
    assert first == second
