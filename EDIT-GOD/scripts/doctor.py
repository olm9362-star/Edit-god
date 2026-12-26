#!/usr/bin/env python3
"""Environment doctor: what this machine can actually do.

    python scripts/doctor.py                # capability + config check
    python scripts/doctor.py --selftest     # also renders a 2s proof clip
    python scripts/doctor.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import capabilities, config, effects  # noqa: E402
from core.ffmpeg import FFmpeg  # noqa: E402
from scripts._bootstrap import guard, print_json  # noqa: E402

REQUIRED_PATHS = (
    "SKILL.md", "README.md", "config/settings.yaml", "core", "modules", "scripts",
    "templates", "profiles",
)


def check_layout(root: Path) -> dict[str, bool]:
    return {name: (root / name).exists() for name in REQUIRED_PATHS}


def selftest() -> dict:
    """Render two segments, an xfade and an audio mix to prove the toolchain."""
    from core import render, timeline

    ff = FFmpeg()
    with tempfile.TemporaryDirectory(prefix="editgod-doctor-") as tmp:
        tmpdir = Path(tmp)
        source = tmpdir / "src.mp4"
        audio_file = tmpdir / "music.wav"
        ff.run(["-y", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=3",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(source)])
        ff.run(["-y", "-f", "lavfi", "-i",
                "aevalsrc='0.5*sin(2*PI*90*t)*exp(-10*mod(t,0.5))':d=3:s=44100:c=mono",
                "-ac", "2", str(audio_file)])
        segments = [
            # segment 0 carries the 0.1 s overlap of the hblur transition, so it
            # ends at 1.3 while segment 1 starts at 1.2
            timeline.Segment(index=0, start=0.0, end=1.3, source=str(source),
                             source_in=0.2, source_out=1.5, intensity=0.7,
                             effects=[timeline.EffectSpec("grade", {"name": "cinematic"}),
                                      timeline.EffectSpec("shake_impact", {})],
                             label="hook"),
            timeline.Segment(index=1, start=1.2, end=2.4, source=str(source),
                             source_in=1.4, source_out=2.5, intensity=0.9,
                             effects=[timeline.EffectSpec("grade", {"name": "neon"}),
                                      timeline.EffectSpec("zoom_pulse", {})],
                             transition_in=timeline.Transition("hblur", 0.1), label="climax"),
        ]
        tl = timeline.Timeline(
            segments=segments,
            project={"width": 360, "height": 640, "fps": 30, "grade": "cinematic",
                     "title": "doctor selftest"},
            render={"width": 360, "height": 640, "fps": 30, "crf": 22, "preset": "veryfast",
                    "audio_codec": "aac", "audio_bitrate": "128k",
                    "audio_sample_rate": 48000},
            music={"path": str(audio_file)},
        )
        result = render.render(tl, tmpdir / "selftest.mp4", tmpdir / "work",
                               music=str(audio_file), keep_intermediates=False)
        return {"ok": result.ok, "duration": result.duration, "blocks": result.blocks,
                "probe_ok": bool(result.probe.get("streams"))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EDIT GOD doctor",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--refresh", action="store_true", help="ignore cached capabilities")
    args = parser.parse_args(argv)

    caps = capabilities.detect(refresh=args.refresh)
    layout = check_layout(capabilities.__file__ and
                          Path(capabilities.__file__).resolve().parent.parent)
    try:
        settings = config.load_settings()
        config_ok = True
        config_error = None
    except Exception as exc:
        settings, config_ok, config_error = {}, False, str(exc)
    availability = effects.available_effects()
    payload = {
        "capabilities": caps.to_dict(),
        "layout": layout,
        "config_ok": config_ok,
        "config_error": config_error,
        "settings_sources": settings.get("sources"),
        "effects": availability,
        "effects_available": sum(1 for v in availability.values() if v),
        "effects_total": len(availability),
    }
    if args.selftest:
        if not caps.has_ffmpeg:
            payload["selftest"] = {"ok": False, "reason": "ffmpeg missing"}
        else:
            try:
                payload["selftest"] = selftest()
            except Exception as exc:
                payload["selftest"] = {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}
    if args.json:
        print_json(payload)
        return 0 if payload.get("selftest", {}).get("ok", True) else 5

    print("EDIT GOD — doctor")
    print("=================")
    print(f"ffmpeg      : {caps.ffmpeg or 'MISSING'} [{caps.ffmpeg_origin}]")
    print(f"ffprobe     : {caps.ffprobe or 'MISSING (stderr parser in use)'}")
    print(f"numpy       : {'yes' if caps.numpy_available() else 'NO (pure-Python fallback)'}")
    print(f"effects     : {payload['effects_available']}/{payload['effects_total']} renderable")
    print(f"config      : {'ok' if config_ok else 'INVALID — ' + str(config_error)}")
    if settings.get("sources"):
        print(f"config files: {', '.join(settings['sources'])}")
    missing = [name for name, ok in layout.items() if not ok]
    print(f"layout      : {'ok' if not missing else 'missing ' + ', '.join(missing)}")
    notes = caps.degradation_notes()
    if notes:
        print("\ndegradation notes:")
        for note in notes:
            print(f"  - {note}")
    if args.selftest:
        test = payload.get("selftest", {})
        print("\nselftest    : " + ("PASS" if test.get("ok") else "FAIL"))
        print(f"  {json.dumps(test)}")
        return 0 if test.get("ok") else 5
    if not caps.has_ffmpeg:
        print("\nffmpeg is required for analysis and rendering.")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
