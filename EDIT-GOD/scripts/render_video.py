#!/usr/bin/env python3
"""Render a timeline JSON into a real MP4.

    python scripts/render_video.py workspace/timeline.json --out out/edit.mp4
    python scripts/render_video.py timeline.json --music track.mp3 --json
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import render as render_mod  # noqa: E402
from core import timeline as timeline_mod  # noqa: E402
from scripts._bootstrap import guard, print_json  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render an EDIT GOD timeline",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("timeline", help="timeline.json written by create_timeline.py")
    parser.add_argument("--out", default=None, help="output mp4 (default: <timeline>.mp4)")
    parser.add_argument("--workdir", default=None, help="intermediate directory")
    parser.add_argument("--music", default=None, help="override the music bed")
    parser.add_argument("--no-intermediates", action="store_true",
                        help="delete segment/block files after rendering")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    timeline_path = Path(args.timeline)
    timeline = timeline_mod.Timeline.load(timeline_path)
    out = Path(args.out) if args.out else timeline_path.with_suffix(".mp4")
    workdir = Path(args.workdir) if args.workdir else timeline_path.parent / "render_work"

    problems = timeline.validate()
    if problems:
        print("timeline problems:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2

    started = time.time()
    progress = None
    if not args.quiet and not args.json:
        def progress(stage: str, fraction: float) -> None:
            bar = "#" * int(fraction * 28)
            print(f"\r[{bar:<28}] {fraction * 100:5.1f}% {stage:<28}", end="", flush=True)

    result = render_mod.render(
        timeline, out, workdir, music=args.music, progress=progress,
        keep_intermediates=not args.no_intermediates,
    )
    elapsed = time.time() - started
    if args.json:
        print_json({**result.to_dict(), "elapsed_seconds": round(elapsed, 1)})
        return 0
    if progress:
        print()
    print(f"rendered: {result.output}")
    print(f"  duration : {result.duration} s")
    print(f"  segments : {result.segments} in {result.blocks} transition block(s)")
    print(f"  elapsed  : {elapsed:.1f}s")
    print(f"  log      : {result.log_path}")
    for warning in result.warnings:
        print(f"  warning  : {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
