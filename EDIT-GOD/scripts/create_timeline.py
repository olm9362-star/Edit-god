#!/usr/bin/env python3
"""Build an executable timeline from footage, music and a style direction.

    python scripts/create_timeline.py --source a.mp4 --source b.mp4 \\
        --music track.mp3 --character "Gojo" --traits "space,energy" \\
        --duration 15 --out workspace/timeline.json

The timeline is the contract: it lists every cut, source in/out point, speed,
effect and transition, and it validates before any rendering happens.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import audio, character as character_mod, pool as pool_mod  # noqa: E402
from core import style_profile, timeline as timeline_mod  # noqa: E402
from core.ffmpeg import FFmpeg  # noqa: E402
from scripts._bootstrap import guard, print_json, settings_from_args  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create an EDIT GOD timeline",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--source", action="append", default=[],
                        help="footage file (repeatable)")
    parser.add_argument("--source-dir", default=None, help="folder of footage files")
    parser.add_argument("--split-shots", action="store_true",
                        help="segment long videos into shots and cut from those")
    parser.add_argument("--music", default=None, help="music file to measure and use")
    parser.add_argument("--reference-analysis", default=None,
                        help="analysis.json from analyze_video.py (style + tempo source)")
    parser.add_argument("--profile", action="append", default=[],
                        help="creator DNA profile JSON (repeatable → fusion)")
    parser.add_argument("--style-mode", default="style_match",
                        choices=["style_match", "style_evolution", "style_fusion", "original"])
    parser.add_argument("--character", default=None)
    parser.add_argument("--traits", default="", help="comma-separated traits")
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--grade", default=None)
    parser.add_argument("--intensity-curve", default=None,
                        choices=["arc", "steady", "wave", "rising", "front_loaded"])
    parser.add_argument("--out", default="workspace/timeline.json")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--settings", default=None)
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--mode", default=None)
    parser.add_argument("--fps", type=int, default=None)
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    args = parser.parse_args(argv)

    settings = settings_from_args(args)
    ff = FFmpeg()

    paths = [Path(p) for p in args.source]
    if args.source_dir:
        folder = Path(args.source_dir)
        paths += sorted(p for p in folder.iterdir()
                        if p.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm", ".avi"))
    if not paths:
        raise ValueError("provide at least one --source or --source-dir")
    missing = [p for p in paths if not p.exists()]
    if missing:
        raise FileNotFoundError(f"missing footage: {missing}")

    if args.split_shots:
        source_pool: list[timeline_mod.ShotSource] = []
        for path in paths:
            source_pool.extend(pool_mod.from_video_shots(path, ff))
    else:
        source_pool = pool_mod.from_files(paths, ff)
    if not source_pool:
        raise ValueError("no usable footage found")

    music: dict = {}
    if args.music:
        music = audio.analyse(ff, args.music)
        music["path"] = str(Path(args.music).resolve())
        music["offset"] = 0.0
    elif args.reference_analysis:
        report = json.loads(Path(args.reference_analysis).read_text(encoding="utf-8"))
        music = {"bpm": (report.get("audio") or {}).get("bpm"),
                 "duration": report.get("sampling", {}).get("duration"),
                 "beats": (report.get("audio") or {}).get("beats", []),
                 "drops": (report.get("audio") or {}).get("drops", [])}
        music = {k: v for k, v in music.items() if v}
        if not music.get("bpm"):
            music["bpm"] = 120.0
    else:
        music = {"bpm": 120.0, "duration": args.duration or 15.0}

    profiles = [style_profile.load(p) for p in args.profile]
    for profile in profiles:
        problems = style_profile.validate(profile)
        if problems:
            raise ValueError(f"profile {profile.get('name')} invalid: {problems}")

    character = None
    if args.character:
        character = character_mod.derive(
            args.character, [t for t in args.traits.split(",") if t.strip()])

    direction: dict = {}
    if profiles:
        direction.update(style_profile.to_direction(profiles, mode=args.style_mode))
    if character:
        direction.update(character_mod.to_direction(character))
    if args.grade:
        direction["grade"] = args.grade
    if args.intensity_curve:
        direction["intensity_curve"] = args.intensity_curve
    if args.duration is not None:
        direction["duration"] = args.duration
    direction.setdefault("title", (character.name if character else "EDIT GOD") + " edit")
    direction.setdefault("text", [])
    if character:
        direction["text"] = [
            {"text": character.name.upper(), "at": 0.4, "until": 2.0},
        ]

    context = {
        "sources": pool_mod.to_dict(source_pool),
        "music": music,
        "style": {},
        "direction": direction,
        "settings": settings,
        "target_duration": args.duration or music.get("duration"),
        "title": direction["title"],
    }
    timeline = timeline_mod.build(context)
    problems = timeline.validate()
    if problems:
        print("timeline problems:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2
    out = Path(args.out)
    timeline.save(out)
    if args.json:
        print_json(timeline.to_dict())
        return 0
    print(timeline.describe())
    print(f"\npool: {pool_mod.describe(source_pool)}")
    print(f"beat grid: {music.get('bpm')} BPM, "
          f"{len(music.get('beats', []))} beats, {len(music.get('drops', []))} drops")
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
