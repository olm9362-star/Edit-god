#!/usr/bin/env python3
"""Detect shots/cuts in a video and print the cut sheet.

    python scripts/detect_scenes.py clip.mp4 --fps 10 --json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import media, scenes  # noqa: E402
from core.ffmpeg import FFmpeg  # noqa: E402
from scripts._bootstrap import guard, print_json  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Shot detection",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("source")
    parser.add_argument("--fps", type=float, default=8.0, help="sampling rate for detection")
    parser.add_argument("--threshold", type=float, default=0.32)
    parser.add_argument("--min-shot", type=float, default=0.18)
    parser.add_argument("--width", type=int, default=96)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--csv", default=None, help="write a CSV cut sheet")
    args = parser.parse_args(argv)

    ff = FFmpeg()
    source = Path(args.source)
    info = ff.probe(source)
    frames, size = media.sample_frames(ff, source, sample_width=args.width, fps=args.fps,
                                       pix_fmt="gray", info=info, max_frames=20000)
    result = scenes.detect(frames, fps=args.fps, threshold=args.threshold,
                           min_shot_seconds=args.min_shot)
    pacing = scenes.pacing_summary(result.shots, info.duration)
    payload = {"source": str(source), "sampled_size": size,
               "pacing": pacing, **result.to_dict()}
    if args.csv:
        lines = ["index,start,end,duration,cut_score,motion,luma"]
        for shot in result.shots:
            lines.append(f"{shot.index},{shot.start:.3f},{shot.end:.3f},"
                         f"{shot.duration:.3f},{shot.cut_score:.3f},"
                         f"{shot.motion:.4f},{shot.luma:.2f}")
        Path(args.csv).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.json:
        print_json(payload)
        return 0
    print(f"{result.shots.__len__()} shots, {pacing['cut_count']} cuts "
          f"({pacing['cuts_per_second']}/s, {pacing['pacing_label']})")
    print(f"adaptive threshold: {result.threshold:.3f} (requested {args.threshold})")
    print("  #  start    end      dur    motion   luma")
    for shot in result.shots[:40]:
        print(f"  {shot.index:<3}{shot.start:7.2f} {shot.end:7.2f} {shot.duration:6.2f}  "
              f"{shot.motion:7.4f} {shot.luma:6.1f}")
    if len(result.shots) > 40:
        print(f"  … {len(result.shots) - 40} more (use --json for the full list)")
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
