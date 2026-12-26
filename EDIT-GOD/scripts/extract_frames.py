#!/usr/bin/env python3
"""Extract keyframes: at timestamps, evenly spaced, or one per detected shot.

Examples
--------
    python scripts/extract_frames.py clip.mp4 --timestamps 0.5,2,4.25 --out frames/
    python scripts/extract_frames.py clip.mp4 --count 12 --sheet
    python scripts/extract_frames.py clip.mp4 --per-shot --sheet --out frames/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import media, scenes  # noqa: E402
from core.ffmpeg import FFmpeg  # noqa: E402
from scripts._bootstrap import guard, print_json  # noqa: E402


def parse_times(text: str | None) -> list[float]:
    if not text:
        return []
    out = []
    for chunk in text.replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk and not chunk.startswith("-"):
            start, _, end = chunk.partition("-")
            out.append((float(start), float(end)))
        else:
            out.append(float(chunk))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract frames from a video",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("source")
    parser.add_argument("--out", default="workspace/frames")
    parser.add_argument("--timestamps", default=None, help="comma list, e.g. 0.5,2,4.25")
    parser.add_argument("--count", type=int, default=None, help="evenly spaced frames")
    parser.add_argument("--per-shot", action="store_true", help="one frame per detected shot")
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--sheet", action="store_true", help="build a contact sheet")
    parser.add_argument("--columns", type=int, default=4)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    ff = FFmpeg()
    source = Path(args.source)
    if not source.exists():
        raise FileNotFoundError(source)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    info = ff.probe(source)
    duration = info.duration or 0.0

    times: list[float] = []
    if args.timestamps:
        for item in parse_times(args.timestamps):
            if isinstance(item, tuple):
                start, end = item
                step = max(0.05, (end - start) / 6.0)
                times.extend(round(start + i * step, 3) for i in range(6))
            else:
                times.append(item)
    elif args.count:
        if duration <= 0:
            raise ValueError("cannot space frames without a known duration")
        times = [round(duration * (i + 0.5) / args.count, 3) for i in range(args.count)]
    elif args.per_shot:
        frames, _ = media.sample_frames(ff, source, sample_width=64, fps=6.0,
                                       pix_fmt="gray", info=info, max_frames=4000)
        result = scenes.detect(frames, fps=6.0, threshold=0.32, min_shot_seconds=0.25)
        times = [round(shot.start + shot.duration / 2, 3) for shot in result.shots]
        print(f"detected {len(result.shots)} shots")
    else:
        times = [round(duration * 0.5, 3)]

    paths = []
    for index, time in enumerate(times):
        target = out_dir / f"frame_{index:03d}_{time:.3f}s.jpg"
        ff.snapshot(source, time, target, width=args.width)
        paths.append(str(target))
    sheet = None
    if args.sheet and paths:
        sheet = ff.contact_sheet([Path(p) for p in paths], out_dir / "contact_sheet.jpg",
                                 columns=args.columns, cell_width=320)
    payload = {"source": str(source), "frames": paths,
               "contact_sheet": str(sheet) if sheet else None, "count": len(paths)}
    if args.json:
        print_json(payload)
    else:
        print(f"{len(paths)} frame(s) written to {out_dir}")
        if sheet:
            print(f"contact sheet: {sheet}")
        print(json.dumps(payload["frames"][:6], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
