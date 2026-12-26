"""The command line contract: --help, --json, exit codes, honest errors."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = sorted(path.name for path in (ROOT / "scripts").glob("*.py")
                 if not path.name.startswith("_"))


def run(script: str, *args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "scripts" / script), *args],
                          capture_output=True, text=True, cwd=str(ROOT),
                          timeout=timeout)


def run_json(script: str, *args: str) -> dict:
    result = run(script, *args)
    assert result.returncode == 0, result.stderr[-800:]
    return json.loads(result.stdout)


def test_every_script_has_help():
    assert len(SCRIPTS) >= 10, SCRIPTS
    for script in SCRIPTS:
        result = run(script, "--help")
        assert result.returncode == 0, f"{script}: {result.stderr[-400:]}"
        assert "usage" in result.stdout.lower(), script


def test_doctor_json_reports_capabilities():
    payload = run_json("doctor.py", "--json")
    assert payload["capabilities"]["ffmpeg"]["available"] is True
    assert payload["config_ok"] is True
    assert payload["effects_total"] == payload["effects_available"]
    assert all(payload["layout"].values())


def test_doctor_selftest_renders_a_proof_clip():
    """The selftest must build a timeline that passes its own validator."""
    result = run("doctor.py", "--selftest", "--json")
    payload = json.loads(result.stdout)
    assert payload["selftest"]["ok"] is True, payload["selftest"]
    assert result.returncode == 0
    assert payload["selftest"]["duration"] > 1.0
    assert payload["selftest"]["probe_ok"] is True


def test_analyze_video_json(tmp_path, media_dir):
    out = tmp_path / "analysis"
    payload = run_json("analyze_video.py", str(media_dir["reference"]),
                       "--out", str(out), "--json")
    assert payload["schema"] == "editgod.analysis.v1"
    assert payload["media"]["duration"] > 0.5
    assert payload["shots"]["shot_count"] >= 2
    assert (out / "analysis.json").exists()
    assert (out / "analysis.md").exists()


def test_analyze_video_quick_flag(tmp_path, media_dir):
    payload = run_json("analyze_video.py", str(media_dir["reference"]),
                       "--out", str(tmp_path / "quick"), "--quick", "--no-keyframes",
                       "--json")
    assert payload["keyframes"] == []
    assert payload["sampling"]["frames"] > 0


def test_detect_scenes_reports_cuts(media_dir):
    payload = run_json("detect_scenes.py", str(media_dir["reference"]), "--json")
    assert payload["shot_count"] >= 3
    assert payload["cuts"] == sorted(payload["cuts"])
    assert payload["pacing"]["cuts_per_second"] > 0


def test_detect_beats_measures_tempo(media_dir):
    payload = run_json("detect_beats.py", str(media_dir["music"]), "--json")
    assert abs(float(payload["bpm"]) - 100.0) <= 4.0
    assert payload["beats"]
    assert payload["method"] in ("spectral-flux", "rms-diff", "rms-energy")


def test_extract_frames_writes_files(tmp_path, media_dir):
    out = tmp_path / "frames"
    payload = run_json("extract_frames.py", str(media_dir["reference"]),
                       "--out", str(out), "--count", "4", "--json")
    assert payload["count"] == 4
    paths = [Path(item) for item in payload["frames"]]
    assert all(path.exists() and path.stat().st_size > 0 for path in paths)


def test_extract_frames_contact_sheet(tmp_path, media_dir):
    payload = run_json("extract_frames.py", str(media_dir["reference"]),
                       "--out", str(tmp_path / "sheet"), "--count", "4", "--sheet",
                       "--json")
    assert payload["contact_sheet"]
    assert Path(payload["contact_sheet"]).exists()


def test_timeline_cli_builds_and_validates(tmp_path, media_dir):
    sources: list[str] = []
    for path in media_dir["sources"]:
        sources += ["--source", str(path)]
    out = tmp_path / "timeline.json"
    payload = run_json("create_timeline.py", *sources, "--music", str(media_dir["music"]),
                       "--duration", "2.5", "--width", "270", "--height", "480",
                       "--fps", "24", "--out", str(out), "--json")
    assert payload["schema"] == "editgod.timeline.v1"
    assert payload["segments"]
    assert out.exists()
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["project"]["aspect"] == "270:480"
    assert saved["project"]["bpm"] and abs(saved["project"]["bpm"] - 100) <= 4


def test_effects_cli_lists_catalog():
    payload = run_json("apply_effects.py", "--list", "--json")
    assert payload["effects"], "effect availability map expected"
    assert payload["effects"]["glow"] is True
    assert payload["effects"]["grade"] is True


def test_effects_cli_prints_a_graph():
    result = run("apply_effects.py", "--graph", "rgb_split")
    assert result.returncode == 0, result.stderr[-400:]
    assert "rgbashift" in result.stdout or "rgb" in result.stdout.lower()


def test_effects_cli_rejects_unknown_effect(tmp_path, media_dir):
    result = run("apply_effects.py", str(media_dir["reference"]), str(tmp_path / "o.mp4"),
                 "--effect", "not_a_filter", "--duration", "0.5")
    assert result.returncode != 0
    assert "not_a_filter" in (result.stdout + result.stderr)


def test_missing_input_exits_4(tmp_path):
    for script, args in (("render_video.py", ["missing.json"]),
                         ("quality_check.py", ["missing.mp4"]),
                         ("analyze_video.py", ["missing.mp4"])):
        result = run(script, *args)
        assert result.returncode == 4, (script, result.returncode, result.stderr)


def test_edit_god_exposes_every_subcommand():
    result = run("edit_god.py", "--help")
    assert result.returncode == 0
    text = result.stdout
    for subcommand in ("run", "status", "sessions", "memory", "music", "research",
                       "profile"):
        assert subcommand in text
    assert "godmode" in text.lower() or "run" in text


def test_edit_god_memory_json(tmp_path):
    workspace = tmp_path / "ws"
    payload = run_json("edit_god.py", "--workspace", str(workspace), "--json",
                       "memory", "--feedback", "quero mais velocity e menos flashes")
    assert payload["feedback"]["understood"]
    assert payload["dials"]["velocity"] > 0.5
    assert payload["dials"]["flashes"] < 0.5
    assert Path(payload["file"]).exists()


def test_edit_god_memory_set_and_forget(tmp_path):
    workspace = str(tmp_path / "ws")
    run_json("edit_god.py", "--workspace", workspace, "--json", "memory",
             "--set", "glow", "0.9")
    payload = run_json("edit_god.py", "--workspace", workspace, "--json", "memory",
                       "--set", "glow", "0.1")
    assert payload["dial"] == 0.1
    payload = run_json("edit_god.py", "--workspace", workspace, "--json", "memory",
                       "--forget", "dials.glow")
    assert payload["forgot"] is True
    result = run("edit_god.py", "--workspace", workspace, "--json", "memory",
                 "--set", "not_a_dial", "0.5")
    assert result.returncode != 0


def test_edit_god_music_json(tmp_path, media_dir):
    payload = run_json("edit_god.py", "--workspace", str(tmp_path / "ws"), "--json",
                       "music", "--analyse", str(media_dir["music"]),
                       "--target-bpm", "100", "--target-duration", "3")
    assert payload["candidates"]
    assert payload["candidates"][0]["measured"]["bpm"] is not None
    assert payload["pick"]["recommended"]
    assert payload["notes"]


def test_edit_god_research_requires_sources(tmp_path):
    report = tmp_path / "findings.json"
    report.write_text(json.dumps([{"title": "no source claim"}]), encoding="utf-8")
    result = run("edit_god.py", "--workspace", str(tmp_path / "ws"), "--json",
                 "research", "--add", str(report))
    assert result.returncode != 0
    assert "source" in (result.stdout + result.stderr).lower()


def test_edit_god_research_records_sourced_items(tmp_path, media_dir):
    analysis = tmp_path / "a"
    run_json("analyze_video.py", str(media_dir["reference"]), "--out", str(analysis),
             "--quick", "--json")
    findings = tmp_path / "findings.json"
    findings.write_text(json.dumps([{
        "kind": "trend", "title": "Sourced example",
        "source_url": "https://example.com/post", "captured_at": "2026-12-26",
        "summary": "recorded for the test ledger", "confidence": "reported"}]),
        encoding="utf-8")
    payload = run_json("edit_god.py", "--workspace", str(tmp_path / "ws"), "--json",
                       "research", "--add", str(findings), "--show")
    assert payload["findings"]
    assert payload["findings"][0]["source_url"] == "https://example.com/post"


def test_edit_god_profile_from_analysis(tmp_path, media_dir):
    analysis = tmp_path / "analysis"
    run_json("analyze_video.py", str(media_dir["reference"]), "--out", str(analysis),
             "--quick", "--json")
    payload = run_json("edit_god.py", "--json", "profile",
                       "--analyze", str(analysis / "analysis.json"),
                       "--name", "cli profile", "--dir", str(tmp_path / "profiles"))
    assert Path(payload["saved"]).exists()
    listed = run_json("edit_god.py", "--json", "profile", "--list",
                      "--dir", str(tmp_path / "profiles"))
    assert listed["profiles"][0]["name"] == "cli profile"


def test_edit_god_profile_character_traits(tmp_path):
    payload = run_json("edit_god.py", "--json", "profile", "--character",
                       "--character-traits", "energy,speed,hero", "--name", "speedster",
                       "--dir", str(tmp_path / "characters"))
    assert Path(payload["saved"]).exists()
    assert payload["character"]["verified"] is False
    assert payload["character"]["confidence"] > 0


def test_faz_one_sentence_plan(tmp_path, media_dir):
    """The friendly entry point: one pt-BR sentence → plan + executable timeline."""
    result = run("faz.py", "--plano", "--json", "--workspace", str(tmp_path / "ws"),
                 "--ref", str(media_dir["reference"]),
                 "--musica", str(media_dir["music"]),
                 "--clipe", str(media_dir["sources"][0]),
                 "--clipe", str(media_dir["sources"][1]),
                 "--duracao", "5",
                 "Faz uma edit do Arthur Morgan com o John Marston, essa música, "
                 "do mesmo jeito da referência, na parte do 'you my brother'")
    assert result.returncode == 0, result.stderr[-600:]
    payload = json.loads(result.stdout)
    assert payload["brief"]["characters"] == ["Arthur Morgan", "John Marston"]
    assert payload["brief"]["focus_phrase"] == "you my brother"
    assert payload["brief"]["wants_style_match"] is True
    assert payload["mode"] == "creator"
    assert payload["stages"]["timeline"] == "done"
    assert payload["stages"]["discovery"] == "done", "the reference is the style source"
    timeline_file = next(Path(tmp_path / "ws").rglob("timeline.json"))
    timeline = json.loads(timeline_file.read_text(encoding="utf-8"))
    texts = [seg["text"]["text"] for seg in timeline["segments"] if seg["text"]]
    assert "you my brother" in texts, texts
    assert timeline["project"]["style_mode"] == "style_match"


def test_faz_explains_what_it_understood(tmp_path, media_dir):
    result = run("faz.py", "--plano", "--workspace", str(tmp_path / "ws"),
                 "--ref", str(media_dir["reference"]),
                 "--clipe", str(media_dir["sources"][0]),
                 "Faz uma edit do Kratos com 5 segundos")
    assert result.returncode == 0, result.stderr[-600:]
    text = result.stdout
    assert "entendi assim" in text
    assert "Kratos" in text
    assert "duração 5s" in text


def test_faz_without_clips_explains_the_inbox(tmp_path):
    result = run("faz.py", "--entrada", str(tmp_path / "vazia"),
                 "Faz uma edit do Arthur Morgan")
    assert result.returncode == 4
    assert "clipe" in result.stderr.lower()
    assert "arquivos" in result.stderr.lower()


def test_faz_without_a_name_asks_once(tmp_path, media_dir):
    result = run("faz.py", "--plano", "--clipe", str(media_dir["sources"][0]),
                 "faz uma edit bem louca de 5 segundos")
    assert result.returncode == 2
    assert "personagem" in result.stderr.lower()


def test_edit_god_faz_alias(tmp_path, media_dir):
    result = run("edit_god.py", "--json", "--workspace", str(tmp_path / "ws"), "faz",
                 "--plano", "--clipe", str(media_dir["sources"][0]),
                 "--duracao", "4", "--personagem", "Gojo",
                 "faz uma edit do Gojo com 4 segundos")
    assert result.returncode == 0, result.stderr[-600:]
    payload = json.loads(result.stdout)
    assert payload["brief"]["subject"] == "Gojo"
    assert payload["stages"]["timeline"] == "done"


def test_olhar_reads_a_local_edit_and_builds_dna(tmp_path, media_dir):
    """`olhar` must measure a file and leave usable creator DNA behind."""
    profiles = tmp_path / "profiles"
    result = run("olhar.py", str(media_dir["reference"]), "--perfil-dir", str(profiles),
                 "--workspace", str(tmp_path / "ws"), "--nome", "edit do repo",
                 "--json")
    assert result.returncode == 0, result.stderr[-600:]
    payload = json.loads(result.stdout)
    assert payload["analysis"]["shots"] >= 3
    assert payload["analysis"]["cuts_per_second"] > 0
    assert payload["analysis"]["transitions"]
    assert Path(payload["profile"]).exists()
    assert payload["diagnosis"]["kind"] == "file"
    saved = json.loads(Path(payload["profile"]).read_text(encoding="utf-8"))
    assert saved["verified"] is True
    assert saved["provenance"]["sources"]


def test_olhar_nome_names_the_profile_file(tmp_path, media_dir):
    """`--nome` must decide the saved file name, so the printed path is usable."""
    profiles = tmp_path / "profiles"
    result = run("olhar.py", str(media_dir["reference"]), "--perfil-dir", str(profiles),
                 "--workspace", str(tmp_path / "ws"), "--nome", "Edit do Rep", "--json")
    assert result.returncode == 0, result.stderr[-600:]
    payload = json.loads(result.stdout)
    assert Path(payload["profile"]).name == "edit-do-rep.json"
    assert Path(payload["profile"]).exists()


def test_olhar_missing_target_is_explained(tmp_path):
    result = run("olhar.py", str(tmp_path / "nada"), "--workspace", str(tmp_path / "ws"))
    assert result.returncode == 4
    assert "não consegui abrir" in result.stderr
    assert "caminho não encontrado" in result.stderr


def test_olhar_suggests_the_edit_command(tmp_path, media_dir, caps):
    profiles = tmp_path / "profiles"
    result = run("olhar.py", str(media_dir["reference"]),
                 "--musica", str(media_dir["music"]), "--perfil-dir", str(profiles),
                 "--workspace", str(tmp_path / "ws"), "--personagem", "Arthur Morgan",
                 "--frase", "you my brother", "--json")
    assert result.returncode == 0, result.stderr[-600:]
    payload = json.loads(result.stdout)
    assert "faz.py" in payload["faz_command"]
    assert "--perfil" in payload["faz_command"]
    assert "you my brother" in payload["faz_command"]


def test_get_ffmpeg_check_json():
    payload = run_json("get_ffmpeg.py", "--check", "--json")
    assert payload["ffmpeg"], "some ffmpeg must resolve in this environment"
    assert set(payload) >= {"ffmpeg", "ffmpeg_origin", "ffprobe", "local_bin"}


def test_edit_god_run_creator_mode_is_dry(tmp_path, media_dir):
    """Creator mode must stop before production and exit non-zero, not fake a render."""
    sources: list[str] = []
    for path in media_dir["sources"]:
        sources += ["--source", str(path)]
    result = run("edit_god.py", "--workspace", str(tmp_path / "ws"), "--json", "run",
                 "--reference", str(media_dir["reference"]), *sources,
                 "--music", str(media_dir["music"]), "--character", "Gojo",
                 "--traits", "space,energy", "--mode", "creator", "--no-revise",
                 "--override", "duration=2.0", "--override", "width=270",
                 "--override", "height=480", "--override", "fps=24")
    payload = json.loads(result.stdout)
    assert result.returncode == 1, "no render happened, so run must not report success"
    assert payload["stages"]["render"] in ("skipped", "pending")
    assert payload["stages"]["timeline"] == "done"
    assert payload["results"]["timeline"]["duration"] > 0
    timelines = list(Path(tmp_path / "ws").rglob("timeline.json"))
    assert timelines, "the executable timeline must be on disk"
    assert json.loads(timelines[0].read_text(encoding="utf-8"))["segments"]
