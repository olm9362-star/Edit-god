#!/usr/bin/env python3
"""Measure a rendered edit: format, sync, loudness, flashes, cuts, sanity.

    python scripts/quality_check.py out/edit.mp4 --timeline timeline.json
    python scripts/quality_check.py edit.mp4 --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import quality_control, timeline as timeline_mod  # noqa: E402
from scripts._bootstrap import guard, print_json, settings_from_args  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EDIT GOD quality control",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("video")
    parser.add_argument("--timeline", default=None,
                        help="timeline JSON to compare the render against")
    parser.add_argument("--beats", default=None, help="beats.json from detect_beats.py")
    parser.add_argument("--out", default=None, help="directory for quality_report.json/md")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--settings", default=None)
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--mode", default=None)
    args = parser.parse_args(argv)

    settings = settings_from_args(args)
    video = Path(args.video)
    if not video.exists():
        raise FileNotFoundError(video)

    plan_source: str | None = None
    if args.timeline:
        timeline = timeline_mod.Timeline.load(args.timeline)
        plan_source = str(args.timeline)
    else:
        # No plan supplied: grade the file against its own probe instead of
        # inventing a delivery spec it can never match.
        from core.ffmpeg import FFmpeg

        info = FFmpeg().probe(video)
        stream = info.video
        width = (stream.width if stream else None) or 1080
        height = (stream.height if stream else None) or 1920
        fps = (stream.fps if stream else None) or 30.0
        length = float(info.duration or 1.0)
        timeline = timeline_mod.Timeline(
            segments=[timeline_mod.Segment(index=0, start=0.0, end=length,
                                           source=str(video), source_in=0.0,
                                           source_out=length)],
            project={"width": width, "height": height, "fps": fps,
                     "title": f"ad-hoc probe of {video.name}"},
            render={"width": width, "height": height, "fps": fps},
        )
    beats = []
    if args.beats:
        payload = json.loads(Path(args.beats).read_text(encoding="utf-8"))
        beats = payload.get("beats", payload if isinstance(payload, list) else [])

    report = quality_control.inspect(video, timeline, settings=settings,
                                     beats=beats, has_plan=plan_source is not None)
    if args.out:
        json_path, md_path = quality_control.write_report(report, args.out)
        report["written"] = {"json": str(json_path), "markdown": str(md_path)}
    if args.json:
        print_json(report)
        return 0

    print(f"EDIT GOD — quality report for {video.name}")
    print(f"score: {report['score']}/100 ({report['grade']})")
    if plan_source is None:
        print("note: no --timeline supplied — format is graded against the render's own "
              "probe, and there is no plan to compare cuts/beats against")
    if report.get("blocking_errors"):
        print("blocking: " + ", ".join(report["blocking_errors"]))
    print()
    print(f"{'check':<18} {'result':<6} {'weight':<7} evidence")
    for check in report["checks"]:
        status = "PASS" if check["passed"] else ("FAIL" if check["severity"] == "error"
                                                 else "WARN")
        print(f"{check['name']:<18} {status:<6} {check['weight']:<7} {check['note']}")
    if report["fixes"]:
        print("\nproposed fixes:")
        for fix in report["fixes"]:
            print(f"  - {fix['issue']} → {fix['action']} {fix['params']}")
    if report.get("written"):
        print(f"\nwritten: {report['written']['markdown']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
