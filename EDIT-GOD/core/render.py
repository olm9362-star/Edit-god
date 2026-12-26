"""Video Engine: turn a timeline into a real MP4.

Three passes, each independently verifiable:

1. **Segments** – one ffmpeg command per segment applies trim, retime, framing
   and the effect graph, writing an intermediate that exactly matches the
   target format.
2. **Transitions** – consecutive segments joined by an ``xfade`` transition are
   rendered into a block; blocks are concatenated with hard cuts, so a cut
   never drifts off the beat.
3. **Audio + mux** – the music bed is trimmed, faded and loudness-normalised,
   then muxed with the picture.

Every command is recorded in ``render_log.json``; failures raise
:class:`RenderError` with the ffmpeg stderr tail so problems are debuggable.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from . import effects
from .ffmpeg import FFmpeg, FFmpegError, MediaInfo, even
from .timeline import EffectSpec, Segment, Timeline

INTERMEDIATE_CRF = 16


class RenderError(RuntimeError):
    """A render step failed; carries the ffmpeg command and stderr tail."""

    def __init__(self, stage: str, message: str, command: Sequence[str] | None = None,
                 stderr: str = ""):
        self.stage = stage
        self.command = list(command or [])
        self.stderr = stderr or message
        super().__init__(f"[{stage}] {message}")


@dataclass
class RenderResult:
    output: str
    ok: bool
    duration: float | None
    probe: dict[str, Any]
    segments: int
    blocks: int
    commands: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    log_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "output": self.output,
            "ok": self.ok,
            "duration": self.duration,
            "probe": self.probe,
            "segments": self.segments,
            "blocks": self.blocks,
            "warnings": self.warnings,
            "log_path": self.log_path,
        }


ProgressFn = Callable[[str, float], None]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def write_text_asset(workdir: Path, segment: Segment, text: dict[str, Any]) -> Path:
    """Write a UTF-8 text file for ``drawtext=textfile=`` (no escaping traps)."""
    texts_dir = workdir / "texts"
    texts_dir.mkdir(parents=True, exist_ok=True)
    path = texts_dir / f"segment_{segment.index:03d}.txt"
    path.write_text(str(text.get("text", "")), encoding="utf-8")
    return path


def segment_filtergraph(seg: Segment, timeline: Timeline, workdir: Path,
                        ff: FFmpeg) -> tuple[list[str], list[str]]:
    """Return (filter_complex statements, extra lavfi input specs)."""
    render = timeline.render
    width = even(int(render.get("width", 1080)))
    height = even(int(render.get("height", 1920)))
    fps = float(render.get("fps", 30))
    duration = seg.duration

    statements: list[str] = []
    side_inputs: list[str] = []
    base = (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height},setsar=1,fps={fps:g},"
        f"setpts=(PTS-STARTPTS)/{seg.speed:.4f},format=yuv420p"
    )
    statements.append(f"{base}[vbase]")
    current = "[vbase]"
    ctx_base = effects.EffectContext(width=width, height=height, fps=fps,
                                     duration=duration, intensity=seg.intensity)

    # On-screen text only reaches the pixels through a typography effect. A plan
    # may set seg.text without one (a focus phrase, a title), so add it here
    # instead of silently dropping the copy.
    planned = list(seg.effects)
    if seg.text and not any(spec.name == "typography" for spec in planned):
        planned.append(EffectSpec(name="typography", params={}))
    typed_specs: list[EffectSpec] = []
    for spec in planned:
        params = dict(spec.params)
        if spec.name == "typography" and seg.text:
            # the copy owns the timing: the effect only decides how it is drawn
            size = int(max(24, float(seg.text.get("size_ratio") or 0.072) * width))
            params.update({
                "textfile": str(write_text_asset(workdir, seg, seg.text)),
                "at": float(seg.text.get("at") or params.get("at", 0.0)),
                "until": float(seg.text.get("until") or params.get("until", duration)),
                "size": int(params.get("size") or size),
            })
        typed_specs.append(EffectSpec(name=spec.name, params=params))

    for position, spec in enumerate(typed_specs):
        fragments = effects.fragments(spec.name, ctx_base, spec.params)
        if not fragments:
            continue
        side = effects.side_input(spec.name, ctx_base, spec.params)
        in2 = None
        if side:
            if side_inputs:
                raise RenderError(
                    "segment",
                    f"segment {seg.index}: two effects need side inputs "
                    f"({spec.name}); split the segment instead",
                )
            side_inputs.append(side)
            in2 = "1:v"
        out_label = f"[vfx{position}]"
        statements.extend(effects.compile_fragments(
            fragments, current, out_label, uid=f"s{seg.index}e{position}", in2_label=in2))
        current = out_label
    statements.append(f"{current}format=yuv420p[vout]")
    return statements, side_inputs


def render_segment(ff: FFmpeg, seg: Segment, timeline: Timeline, workdir: Path,
                   assets: dict[str, str], commands: list[dict[str, Any]]) -> Path:
    """Render one segment to an intermediate file."""
    out = workdir / "segments" / f"seg_{seg.index:03d}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    source = assets.get(seg.source, seg.source)
    if not Path(source).exists():
        raise RenderError("segment", f"missing source file for segment {seg.index}: {source}")

    statements, side_inputs = segment_filtergraph(seg, timeline, workdir, ff)

    render = timeline.render
    fps = float(render.get("fps", 30))
    width = even(int(render.get("width", 1080)))
    height = even(int(render.get("height", 1920)))
    source_in = max(0.0, seg.source_in)
    window = max(0.05, (seg.source_out - seg.source_in))

    args: list[str] = ["-y", "-ss", f"{source_in:.3f}", "-t", f"{window:.3f}",
                       "-i", str(source)]
    for spec in side_inputs:
        args += ["-f", "lavfi", "-i", spec]
    args += ["-filter_complex", ";".join(statements), "-map", "[vout]", "-an",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", str(INTERMEDIATE_CRF),
             "-pix_fmt", "yuv420p", "-r", f"{fps:g}", "-t", f"{seg.duration:.3f}",
             str(out)]
    try:
        ff.run(args)
    except FFmpegError as exc:
        raise RenderError("segment", f"segment {seg.index} failed", exc.command,
                          exc.stderr) from exc
    commands.append({"stage": "segment", "index": seg.index, "output": str(out),
                     "argv": args})
    return out


def _group_segments(segments: Sequence[Segment]) -> list[list[Segment]]:
    blocks: list[list[Segment]] = []
    for seg in segments:
        if blocks and seg.transition_in.type != "cut" and blocks[-1]:
            blocks[-1].append(seg)
        else:
            blocks.append([seg])
    return blocks


def render_block(ff: FFmpeg, block: Sequence[Segment], files: dict[int, Path],
                 workdir: Path, commands: list[dict[str, Any]],
                 block_index: int) -> Path:
    if len(block) == 1:
        return files[block[0].index]
    args: list[str] = ["-y"]
    for seg in block:
        args += ["-i", str(files[seg.index])]
    statements: list[str] = []
    offset = block[0].duration
    current = "[0:v]"
    for position, seg in enumerate(block[1:], start=1):
        transition = seg.transition_in
        duration = max(0.04, transition.duration)
        offset -= duration
        label = f"[xb{block_index}_{position}]"
        statements.append(
            f"{current}[{position}:v]xfade=transition={transition.type}"
            f":duration={duration:.3f}:offset={max(0.0, offset):.3f}{label}"
        )
        current = label
        offset += seg.duration
    out = workdir / "blocks" / f"block_{block_index:03d}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    args += ["-filter_complex", ";".join(statements), "-map", current,
             "-c:v", "libx264", "-preset", "veryfast", "-crf", str(INTERMEDIATE_CRF),
             "-pix_fmt", "yuv420p", "-an", str(out)]
    try:
        ff.run(args)
    except FFmpegError as exc:
        raise RenderError("transition", f"block {block_index} failed", exc.command,
                          exc.stderr) from exc
    commands.append({"stage": "block", "index": block_index, "output": str(out),
                     "argv": args})
    return out


def concat_videos(ff: FFmpeg, files: Sequence[Path], workdir: Path,
                  commands: list[dict[str, Any]]) -> Path:
    if len(files) == 1:
        return files[0]
    listfile = workdir / "concat.txt"
    listfile.write_text("".join(f"file '{Path(f).resolve().as_posix()}'\n" for f in files),
                        encoding="utf-8")
    out = workdir / "video_concat.mp4"
    args = ["-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(INTERMEDIATE_CRF),
            "-pix_fmt", "yuv420p", str(out)]
    try:
        ff.run(args)
    except FFmpegError as exc:
        raise RenderError("concat", "concatenation failed", exc.command, exc.stderr) from exc
    commands.append({"stage": "concat", "output": str(out), "argv": args})
    return out


def measure_loudness(ff: FFmpeg, source: Path, offset: float, duration: float,
                     target: float = -14.0, tp: float = -1.5, lra: float = 11.0
                     ) -> dict[str, float] | None:
    """Two-pass loudnorm: measure the exact music window before applying it."""
    args = ["-ss", f"{offset:.3f}", "-t", f"{duration:.3f}", "-i", str(source),
            "-vn", "-af", f"loudnorm=I={target}:TP={tp}:LRA={lra}:print_format=json",
            "-f", "null", "-"]
    proc = ff.run(args, check=False)
    text = (proc.stderr or "") + (proc.stdout or "")
    block = text[text.rfind("{"):]
    if "}" in block:
        block = block[:block.rfind("}") + 1]
    try:
        data = json.loads(block)
    except (json.JSONDecodeError, ValueError):
        return None
    keys = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    if not all(k in data for k in keys):
        return None
    return {
        "measured_I": float(data["input_i"]),
        "measured_TP": float(data["input_tp"]),
        "measured_LRA": float(data["input_lra"]),
        "measured_thresh": float(data["input_thresh"]),
        "offset": float(data["target_offset"]),
        "target": target, "tp": tp, "lra": lra,
    }


def mux_audio(ff: FFmpeg, video: Path, music: str | Path | None, duration: float,
              out_path: Path, timeline: Timeline, commands: list[dict[str, Any]],
              workdir: Path) -> Path:
    render = timeline.render
    out_path.parent.mkdir(parents=True, exist_ok=True)
    offset = float(timeline.music.get("offset", 0.0) or 0.0)
    fade_out_start = max(0.0, duration - min(0.6, duration * 0.12))
    args: list[str] = ["-y", "-i", str(video)]
    if music and Path(music).exists():
        args += ["-ss", f"{offset:.3f}", "-t", f"{duration:.3f}", "-i", str(music)]
        target = float(timeline.render.get("loudness_target", -14.0))
        measured = measure_loudness(ff, Path(music), offset, duration, target=target)
        if measured:
            # linear gain only when it fits inside the true-peak ceiling;
            # otherwise let loudnorm limit dynamically so the target is reached
            gain = measured["target"] - measured["measured_I"]
            headroom = measured["tp"] - 0.2 - measured["measured_TP"]
            linear = gain <= headroom
            norm = (f"loudnorm=I={measured['target']}:TP={measured['tp']}:LRA={measured['lra']}"
                    f":measured_I={measured['measured_I']}:measured_TP={measured['measured_TP']}"
                    f":measured_LRA={measured['measured_LRA']}"
                    f":measured_thresh={measured['measured_thresh']}"
                    f":offset={measured['offset']}:linear={'true' if linear else 'false'}")
            commands.append({"stage": "loudness-measure", "measured": measured,
                             "gain_db": round(gain, 2), "headroom_db": round(headroom, 2),
                             "mode": "linear" if linear else "dynamic"})
        else:
            norm = f"loudnorm=I={target}:TP=-1.5:LRA=11"
        afilter = (
            f"afade=t=in:st=0:d={min(0.25, duration * 0.05):.3f},"
            f"afade=t=out:st={fade_out_start:.3f}:d={min(0.6, duration * 0.12):.3f},"
            f"{norm},aresample={timeline.render.get('audio_sample_rate', 48000)}"
        )
        args += ["-filter_complex", f"[1:a]{afilter}[aout]", "-map", "0:v", "-map", "[aout]"]
    else:
        args += ["-f", "lavfi", "-i",
                 f"anullsrc=channel_layout=stereo:sample_rate={render.get('audio_sample_rate', 48000)}",
                 "-map", "0:v", "-map", "1:a", "-shortest"]
    args += [
        "-c:v", "copy", "-c:a", render.get("audio_codec", "aac"),
        "-b:a", render.get("audio_bitrate", "192k"),
        "-ar", str(render.get("audio_sample_rate", 48000)),
        "-movflags", "+faststart", "-shortest", str(out_path),
    ]
    try:
        ff.run(args)
    except FFmpegError as exc:
        raise RenderError("mux", "final mux failed", exc.command, exc.stderr) from exc
    commands.append({"stage": "mux", "output": str(out_path), "argv": args})
    return out_path


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def render(timeline: Timeline, out_path: str | Path, workdir: str | Path,
           assets: dict[str, str] | None = None,
           music: str | Path | None = None,
           progress: ProgressFn | None = None,
           keep_intermediates: bool = True) -> RenderResult:
    """Render ``timeline`` to ``out_path``.

    ``assets`` maps the timeline's source identifiers to real file paths
    (identity mapping when omitted). ``music`` overrides ``timeline.music.path``.
    """
    ff = FFmpeg()
    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    asset_map = dict(assets or {})
    commands: list[dict[str, Any]] = []
    warnings: list[str] = []

    def notify(stage: str, fraction: float) -> None:
        if progress:
            progress(stage, fraction)

    durations: dict[str, float] = {}
    for seg in timeline.segments:
        key = seg.source
        if key in durations:
            continue
        path = Path(asset_map.get(key, key))
        if not path.exists():
            raise RenderError("preflight", f"missing source: {path}")
        try:
            durations[key] = ff.probe(path).duration or 0.0
        except Exception as exc:  # keep going; validation will flag the risk
            warnings.append(f"could not probe {path}: {exc}")
            durations[key] = 0.0
    problems = timeline.validate(durations)
    if problems:
        raise RenderError("validate", "timeline is not renderable: " + "; ".join(problems))

    # ---- pass 1: segments -------------------------------------------------- #
    files: dict[int, Path] = {}
    total = len(timeline.segments)
    for position, seg in enumerate(timeline.segments):
        notify(f"segment {position + 1}/{total}", position / max(1, total) * 0.55)
        seg_for_render = seg
        if seg.text and any(e.name == "typography" for e in seg.effects):
            textfile = write_text_asset(work, seg, seg.text)
            seg_for_render = Segment(**{**seg.__dict__})
            seg_for_render.effects = [
                type(e)(name=e.name, params={**e.params, "textfile": str(textfile)})
                if e.name == "typography" else e
                for e in seg.effects
            ]
        files[seg.index] = render_segment(ff, seg_for_render, timeline, work,
                                          asset_map, commands)

    # ---- pass 2: transitions + concat ------------------------------------- #
    blocks = _group_segments(timeline.segments)
    block_files: list[Path] = []
    for index, block in enumerate(blocks):
        notify(f"transition block {index + 1}/{len(blocks)}",
               0.55 + 0.25 * index / max(1, len(blocks)))
        block_files.append(render_block(ff, block, files, work, commands, index))
    video = concat_videos(ff, block_files, work, commands)

    # ---- pass 3: audio + mux ---------------------------------------------- #
    notify("mixing audio", 0.85)
    music_path = music or timeline.music.get("path")
    duration = timeline.total_duration
    final = mux_audio(ff, video, music_path, duration, Path(out_path), timeline,
                      commands, work)
    notify("verifying", 0.95)

    info = ff.probe(final)
    result = RenderResult(
        output=str(final), ok=True, duration=info.duration,
        probe=info.to_dict(), segments=len(timeline.segments), blocks=len(blocks),
        commands=commands, warnings=warnings,
    )
    if info.duration and abs(info.duration - duration) > max(0.2, duration * 0.03):
        result.warnings.append(
            f"rendered duration {info.duration:.2f}s differs from timeline "
            f"{duration:.2f}s by more than 3%"
        )
    log = work / "render_log.json"
    log.write_text(json.dumps({
        "result": result.to_dict(),
        "commands": commands,
        "timeline_total": duration,
    }, indent=2), encoding="utf-8")
    result.log_path = str(log)
    if not keep_intermediates:
        for folder in ("segments", "blocks", "texts"):
            shutil.rmtree(work / folder, ignore_errors=True)
        for extra in (work / "concat.txt", work / "video_concat.mp4"):
            extra.unlink(missing_ok=True)
    notify("done", 1.0)
    return result
