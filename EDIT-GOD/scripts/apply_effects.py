#!/usr/bin/env python3
"""Inspect and apply the Effects Master's effect graphs.

    python scripts/apply_effects.py --list
    python scripts/apply_effects.py --graph shake_impact --intensity 0.8
    python scripts/apply_effects.py input.mp4 out.mp4 --effect glow --intensity 0.7
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import capabilities, effects  # noqa: E402
from core.ffmpeg import FFmpeg  # noqa: E402
from scripts._bootstrap import guard, print_json  # noqa: E402


def parse_params(pairs: list[str]) -> dict:
    out = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        if not value:
            out[key] = True
            continue
        for caster in (int, float):
            try:
                out[key] = caster(value)
                break
            except ValueError:
                continue
        else:
            out[key] = value
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EDIT GOD effects master",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("input", nargs="?", help="source video")
    parser.add_argument("output", nargs="?", help="destination video")
    parser.add_argument("--list", action="store_true", help="list effects and availability")
    parser.add_argument("--graph", default=None, help="print the filtergraph for one effect")
    parser.add_argument("--effect", action="append", default=[],
                        help="effect to apply (repeatable, applied in order)")
    parser.add_argument("--param", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--intensity", type=float, default=0.5)
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--duration", type=float, default=1.0)
    parser.add_argument("--crf", type=int, default=18)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.list or (not args.effect and not args.graph):
        availability = effects.available_effects()
        caps = capabilities.detect()
        payload = {"ffmpeg": caps.ffmpeg, "effects": availability,
                   "transitions": list(effects.TRANSITIONS),
                   "grades": sorted(effects.GRADES)}
        if args.json:
            print_json(payload)
            return 0
        print("Effects (✓ renderable in this ffmpeg build):")
        for name, ok in sorted(availability.items()):
            print(f"  {'✓' if ok else '✗'} {name}")
        print("\nGrades: " + ", ".join(sorted(effects.GRADES)))
        print("Transitions: " + ", ".join(effects.TRANSITIONS))
        if not caps.has_ffmpeg:
            print("\nffmpeg is missing — install it to render anything.")
            return 3
        return 0

    width = args.width or 1080
    height = args.height or 1920
    ctx = effects.EffectContext(width=width - width % 2, height=height - height % 2,
                                fps=args.fps, duration=args.duration,
                                intensity=args.intensity)
    params = parse_params(args.param)

    if args.graph:
        fragments = effects.fragments(args.graph, ctx, params)
        statements = effects.compile_fragments(fragments, "[0:v]", "[vout]", "demo",
                                              in2_label="1:v")
        side = effects.side_input(args.graph, ctx, params)
        if args.json:
            print_json({"effect": args.graph, "fragments": statements, "side_input": side})
        else:
            print("filter_complex:\n" + ";\n".join(statements))
            if side:
                print(f"\nextra input: -f lavfi -i \"{side}\"")
        return 0

    if not (args.input and args.output):
        parser.error("applying effects needs INPUT and OUTPUT")

    ff = FFmpeg()
    source = Path(args.input)
    if not source.exists():
        raise FileNotFoundError(source)
    info = ff.probe(source)
    if info.video and info.video.width and info.video.height:
        height = int(ctx.width * info.video.height / info.video.width)
        height -= height % 2
        ctx = effects.EffectContext(width=ctx.width, height=height, fps=args.fps,
                                    duration=info.duration or args.duration,
                                    intensity=args.intensity)
    statements = [
        f"[0:v]scale={ctx.even_w}:{ctx.even_h}:force_original_aspect_ratio=increase,"
        f"crop={ctx.even_w}:{ctx.even_h},setsar=1,fps={args.fps:g},format=yuv420p[v0]"
    ]
    current = "[v0]"
    side_inputs: list[str] = []
    for i, name in enumerate(args.effect):
        fragments = effects.fragments(name, ctx, params)
        side = effects.side_input(name, ctx, params)
        in2 = None
        if side:
            side_inputs.append(side)
            in2 = "1:v"
        out_label = f"[v{i + 1}]"
        statements.extend(effects.compile_fragments(fragments, current, out_label,
                                                    uid=f"e{i}", in2_label=in2))
        current = out_label
    statements.append(f"{current}format=yuv420p[vout]")
    cmd: list[str] = ["-y", "-i", str(source)]
    for spec in side_inputs:
        cmd += ["-f", "lavfi", "-i", spec]
    cmd += ["-filter_complex", ";".join(statements), "-map", "[vout]", "-an",
            "-c:v", "libx264", "-preset", "medium", "-crf", str(args.crf),
            "-pix_fmt", "yuv420p", str(args.output)]
    ff.run(cmd)
    out_info = ff.probe(args.output)
    payload = {"output": str(args.output), "effects": args.effect,
               "duration": out_info.duration, "resolution": out_info.resolution,
               "filtergraph": ";".join(statements)}
    if args.json:
        print_json(payload)
    else:
        print(f"rendered {args.output} ({out_info.duration}s, "
              f"{out_info.resolution[0]}x{out_info.resolution[1]})")
        print("effects: " + ", ".join(args.effect))
    return 0


if __name__ == "__main__":
    raise SystemExit(guard(lambda: main()))
