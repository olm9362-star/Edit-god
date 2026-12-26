#!/usr/bin/env python3
"""Analyze a video reference: shots, pacing, camera, techniques, audio, sync.

Examples
--------
    python scripts/analyze_video.py reference.mp4 --out workspace/ref
    python scripts/analyze_video.py clip.mp4 --quick --json | jq .pacing
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import analysis  # noqa: E402
from scripts._bootstrap import guard, print_json, settings_from_args  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="EDIT GOD universal video analyzer",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("source", help="video file to analyze")
    parser.add_argument("--out", default=None, help="output directory for the report")
    parser.add_argument("--quick", action="store_true",
                        help="coarser sampling (faster, less precise)")
    parser.add_argument("--sample-width", type=int, default=None)
    parser.add_argument("--sample-fps", type=float, default=None)
    parser.add_argument("--scene-threshold", type=float, default=None)
    parser.add_argument("--max-keyframes", type=int, default=None)
    parser.add_argument("--no-keyframes", action="store_true")
    parser.add_argument("--no-audio", action="store_true")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    parser.add_argument("--summary", action="store_true",
                        help="print a one-screen summary instead of a table")
    parser.add_argument("--settings", default=None, help="path to a settings YAML")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--mode", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = settings_from_args(args)
    source = Path(args.source)
    out = Path(args.out) if args.out else (
        Path(settings.get("workspace_root", "workspace")) / "analysis" / source.stem)

    options = analysis.AnalysisOptions()
    if args.quick:
        options.sample_width = 64
        options.sample_fps = 6.0
        options.max_keyframes = 8
        options.keyframe_width = 320
    if args.sample_width:
        options.sample_width = args.sample_width
    if args.sample_fps:
        options.sample_fps = args.sample_fps
    if args.scene_threshold is not None:
        options.scene_threshold = args.scene_threshold
    if args.max_keyframes is not None:
        options.max_keyframes = args.max_keyframes
    if args.no_keyframes:
        options.with_keyframes = False
    if args.no_audio:
        options.with_audio = False

    report = analysis.analyze(source, out, options, settings=settings)
    if args.json:
        print_json(report)
        return 0

    pacing = report.get("pacing", {})
    tech = report.get("techniques", {})
    audio_info = report.get("audio", {})
    sync = report.get("sync", {})
    print(f"EDIT GOD — {source.name}")
    print(f"  duration      : {report['sampling']['duration']} s")
    print(f"  shots         : {report['shots']['shot_count']} "
          f"({pacing.get('cuts_per_second')} cuts/s, {pacing.get('pacing_label')})")
    print(f"  median shot   : {pacing.get('median_shot')} s")
    if tech.get("camera", {}).get("measured"):
        cam = tech["camera"]
        print(f"  camera        : shake mean {cam.get('mean')}, "
              f"{cam.get('whip_shots')} whips, {cam.get('speed_ramp_shots')} ramps")
    flashes = tech.get("flashes", {})
    print(f"  flashes       : {flashes.get('count')} ({flashes.get('per_minute')}/min)")
    counts = (tech.get("transitions") or {}).get("counts", {})
    print(f"  cut types     : {counts}")
    colour = tech.get("colour", {})
    print(f"  colour        : {', '.join(colour.get('labels', []))} "
          f"(luma {colour.get('mean_luma')}, sat {colour.get('mean_saturation')})")
    if audio_info.get("measured"):
        print(f"  music         : {audio_info.get('bpm')} BPM "
              f"(conf {audio_info.get('bpm_confidence')}), "
              f"{len(audio_info.get('drops', []))} drops")
    else:
        print(f"  music         : not measured ({audio_info.get('reason')})")
    if sync.get("measured"):
        print(f"  cut⇄beat      : {round(100 * sync['on_beat_ratio'], 1)}% on beat")
    if report.get("limitations"):
        print("  limitations   :")
        for note in report["limitations"]:
            print(f"    - {note}")
    print(f"  reports       : {report['artifacts']['analysis_markdown']}")
    if report["artifacts"].get("contact_sheet"):
        print(f"  contact sheet : {report['artifacts']['contact_sheet']}")
    if args.summary:
        print("\nStyle profile (for creator DNA):")
        print_json(report.get("style_profile", {}))
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
