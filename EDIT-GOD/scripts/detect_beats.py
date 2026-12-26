#!/usr/bin/env python3
"""Measure BPM, beats, drops and section energy of any audio or video file.

    python scripts/detect_beats.py track.mp3 --json
    python scripts/detect_beats.py edit.mp4 --out workspace/beats --csv
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import audio  # noqa: E402
from core.ffmpeg import FFmpeg  # noqa: E402
from scripts._bootstrap import guard, print_json, settings_from_args  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Beat / tempo / structure analysis",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("source", help="audio or video file")
    parser.add_argument("--bpm-min", type=float, default=55.0)
    parser.add_argument("--bpm-max", type=float, default=200.0)
    parser.add_argument("--sensitivity", type=float, default=1.0)
    parser.add_argument("--sample-rate", type=int, default=22050)
    parser.add_argument("--out", default=None, help="directory for beats.json / beats.csv")
    parser.add_argument("--csv", action="store_true", help="also write beats.csv")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--settings", default=None)
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--mode", default=None)
    args = parser.parse_args(argv)

    settings = settings_from_args(args)
    audio_cfg = settings.get("audio", {})
    ff = FFmpeg()
    report = audio.analyse(
        ff, args.source,
        sample_rate=args.sample_rate or int(audio_cfg.get("analysis_sample_rate", 22050)),
        sensitivity=args.sensitivity or float(audio_cfg.get("onset_sensitivity", 1.0)),
        min_bpm=args.bpm_min or float(audio_cfg.get("min_bpm", 55)),
        max_bpm=args.bpm_max or float(audio_cfg.get("max_bpm", 200)),
    )
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        json_path = out / "beats.json"
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["written"] = str(json_path)
        if args.csv:
            csv_path = out / "beats.csv"
            rows = ["time,strength,downbeat,bar_position"]
            rows += [f"{b['time']},{b['strength']},{int(b['downbeat'])},{b['bar_position']}"
                     for b in report["beats"]]
            csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
            report["written_csv"] = str(csv_path)
    if args.json:
        print_json(report)
        return 0
    print(f"{Path(args.source).name}")
    print(f"  duration   : {report['duration']} s")
    print(f"  BPM        : {report['bpm']} (confidence {report['bpm_confidence']})")
    if report["bpm_candidates"]:
        print("  candidates : " + ", ".join(
            f"{c['bpm']} ({c['strength']})" for c in report["bpm_candidates"][:4]))
    print(f"  beats      : {report['beat_count']} "
          f"(mean interval {report['beat_interval_mean']} s)")
    print(f"  method     : {report['method']} (numpy={report['numpy']})")
    print(f"  drops      : {[d['time'] for d in report['drops']]}")
    print("  sections   :")
    for section in report["sections"][:10]:
        print(f"    {section['start']:6.2f}–{section['end']:6.2f}  {section['label']:<8} "
              f"{section['rms_db']} dB")
    if report.get("notes"):
        print(f"  notes      : {report['notes']}")
    if report.get("written"):
        print(f"  written    : {report['written']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
