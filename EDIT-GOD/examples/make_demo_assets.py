"""Generate deterministic demo media for examples and tests.

Everything is synthesised by ffmpeg's lavfi sources, so the demo never depends
on copyrighted material and runs offline.  Two products:

* ``reference_edit.mp4`` – a short fast-cut clip with colour changes, flashes
  and a 120 BPM click track, used to prove the analyzer works end to end;
* ``sources/`` – six labelled source shots plus ``music_120bpm.wav`` which the
  demo edit assembles into a real render.

Usage::

    python examples/make_demo_assets.py --out workspace/demo_assets
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.ffmpeg import FFmpeg  # noqa: E402

BPM = 120
BEAT = 60.0 / BPM


def _pulse_audio(duration: float, dst: Path, ff: FFmpeg, bpm: int = BPM) -> Path:
    """Decaying sine thumps on every beat (a click track with real transients)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    period = 60.0 / bpm
    expr = (
        f"0.55*sin(2*PI*70*t)*exp(-14*mod(t,{period:.6f}))"
        f"+0.25*sin(2*PI*180*t)*exp(-26*mod(t,{period:.6f}))"
        f"+0.08*sin(2*PI*900*t)*exp(-60*mod(t,{period:.6f}))"
    )
    # commas inside mod(t, x) must be protected from filtergraph splitting
    ff.run(["-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':d={duration}:s=44100:c=mono",
            "-ac", "2", "-c:a", "pcm_s16le", str(dst)])
    return dst


def build_reference(ff: FFmpeg, dst: Path, width: int = 360, height: int = 640) -> Path:
    """Fast-cut reference edit: 12 shots, colour drifts, two white flashes."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parent
    shots = []
    palette = ["0x1b3a6b", "0x6b1b2e", "0x0f2b1b", "0x2b1b6b",
               "0x6b521b", "0x1b6b63", "0x331b6b", "0x6b1b52"]
    for i, color in enumerate(palette):
        clip = tmp / f"_ref_{i:02d}.mp4"
        ff.run([
            "-y", "-f", "lavfi",
            "-i", f"color=c={color}:s={width}x{height}:d={BEAT:.4f}:r=30",
            "-vf", (
                "drawbox=x=0:y=0:w=iw:h=ih:color=0xffffff@0.0:t=fill,"
                f"drawtext=text='SHOT {i:02d}':fontcolor=white:fontsize=28:x=(w-tw)/2:y=(h-th)/2"
            ),
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(clip),
        ])
        shots.append(clip)
    two_flashes = tmp / "_flash.mp4"
    ff.run(["-y", "-f", "lavfi", "-i", f"color=c=white:s={width}x{height}:d=0.1:r=30",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(two_flashes)])
    listfile = tmp / "_concat.txt"
    order = [shots[0], shots[1], two_flashes, shots[2], shots[3], shots[4], two_flashes,
             shots[5], shots[6], shots[7]]
    listfile.write_text("".join(f"file '{p.name}'\n" for p in order), encoding="utf-8")
    silent = tmp / "_ref_silent.mp4"
    ff.run(["-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
            "-c", "copy", str(silent)])
    audio_file = _pulse_audio(6.0, tmp / "_ref_audio.wav", ff)
    duration = len(order) * BEAT + 0.1
    ff.run(["-y", "-i", str(silent), "-i", str(audio_file), "-shortest",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", str(dst)])
    for clip in shots + [two_flashes, silent, audio_file, listfile]:
        clip.unlink(missing_ok=True)
    print(f"reference edit: {dst} ({duration:.2f}s)")
    return dst


def build_sources(ff: FFmpeg, out_dir: Path, width: int = 720, height: int = 1280,
                  per_clip: float = 3.0, music_seconds: float = 16.0) -> dict[str, Path]:
    """Six labelled 'footage' clips with camera drift + a click track."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sources: dict[str, Path] = {}
    specs = [
        ("wide-dark", "0x101820", "smptebars"),
        ("hero-blue", "0x102a4a", "testsrc2"),
        ("impact-red", "0x3a1010", "rgbtestsrc"),
        ("speed-gold", "0x2a2418", "testsrc"),
        ("silence-cold", "0x0a1018", "smptehdbars"),
        ("finale-green", "0x0a2018", "testsrc2"),
    ]
    for name, base, pattern in specs:
        dst = out_dir / f"{name}.mp4"
        ff.run([
            "-y", "-f", "lavfi",
            "-i", f"{pattern}=size={width}x{height}:rate=30:duration={per_clip}",
            "-f", "lavfi", "-i", f"color=c={base}:s={width}x{height}:d={per_clip}:r=30",
            "-filter_complex",
            ("[0:v]scale=%d:%d,format=yuv420p[bg];[bg][1:v]blend=all_mode=multiply:"
             "all_opacity=0.55," 
             f"zoompan=z='min(zoom+0.0012,1.18)':d=1:s={width}x{height}:fps=30,"
             f"drawtext=text='{name}':fontcolor=white:fontsize=42:x=40:y=60")
            % (width, height),
            "-t", str(per_clip), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", str(dst),
        ])
        sources[name] = dst
    music = out_dir / "music_120bpm.wav"
    _pulse_audio(music_seconds, music, ff)
    sources["music"] = music
    print(f"{len(sources)} demo sources in {out_dir}")
    return sources


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build EDIT GOD demo media")
    parser.add_argument("--out", default="workspace/demo_assets", help="output directory")
    parser.add_argument("--skip-reference", action="store_true")
    parser.add_argument("--skip-sources", action="store_true")
    args = parser.parse_args(argv)
    ff = FFmpeg()
    out = Path(args.out)
    if not args.skip_reference:
        build_reference(ff, out / "reference_edit.mp4")
    if not args.skip_sources:
        build_sources(ff, out / "sources")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
