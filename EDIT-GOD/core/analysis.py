"""Universal video analyzer.

Turns a media file into a technical report: shots, pacing, camera behaviour,
technique statistics (flashes, shakes, whips, blends), colour, audio structure,
cut-to-beat sync and keyframes.

Honesty contract
----------------
Every technique entry carries ``method``, ``confidence`` and, when something
could not be measured, ``measured: false`` with the reason.  The analyzer is
real: it decodes frames, computes statistics and reports what it actually
found.  Nothing is inferred from a filename, a thumbnail or an expectation.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from . import audio, capabilities, media, motion, scenes
from .ffmpeg import FFmpeg, MediaInfo
from .paths import rel_to_repo

SCHEMA = "editgod.analysis.v1"


@dataclass
class AnalysisOptions:
    sample_width: int = 96
    sample_fps: float = 8.0
    scene_threshold: float = 0.32
    min_shot_seconds: float = 0.18
    max_keyframes: int = 24
    palette_colors: int = 6
    with_audio: bool = True
    with_keyframes: bool = True
    keyframe_width: int = 480
    beat_tolerance: float = 0.08
    extra: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _short(exc: BaseException, limit: int = 180) -> str:
    text = " ".join(str(exc).split())
    return text if len(text) <= limit else text[:limit] + "…"


def _round(value: float | None, digits: int = 3) -> float | None:
    return None if value is None else round(float(value), digits)


def _percentile(values: Sequence[float], q: float) -> float:
    return media.percentile(list(values), q)


def _detect_flashes(luma: Sequence[float], fps: float) -> dict[str, Any]:
    if len(luma) < 3:
        return {"measured": False, "reason": "too few sampled frames"}
    flashes: list[float] = []
    for i in range(1, len(luma) - 1):
        before, here, after = luma[i - 1], luma[i], luma[i + 1]
        rise = here - max(before, after)
        if rise > 38.0 and abs(after - before) < 22.0:
            flashes.append(i / fps)
    rate = len(flashes) / max(1e-6, len(luma) / fps) * 60.0
    return {
        "measured": True,
        "count": len(flashes),
        "times": [round(t, 3) for t in flashes],
        "per_minute": round(rate, 2),
        "method": "single-frame luma spike with return to baseline (>38/255)",
        "confidence": 0.85 if fps >= 8 else 0.6,
        "photosensitivity_note": (
            "rate exceeds 3 flashes/second" if rate / 60.0 > 3.0 else "within a safe range"
        ),
    }


def _classify_cuts(frames: list[media.Frame], shots: Sequence[scenes.Shot],
                   luma: Sequence[float], fps: float) -> dict[str, Any]:
    counts: dict[str, int] = {"hard_cut": 0, "flash": 0, "blend": 0, "spike": 0}
    details: list[dict[str, Any]] = []
    flashes = set()
    for i in range(1, len(luma) - 1):
        if luma[i] - max(luma[i - 1], luma[i + 1]) > 38.0:
            flashes.add(i)
    for shot in shots[1:]:
        idx = shot.start_frame
        prev = frames[idx - 1] if idx - 1 < len(frames) else frames[idx]
        cur = frames[idx] if idx < len(frames) else prev
        diff = media.frame_diff(prev, cur)
        hist = media.histogram_distance(media.frame_histogram(prev, 12),
                                       media.frame_histogram(cur, 12))
        kind = "hard_cut"
        if idx in flashes:
            kind = "flash"
        elif hist < 0.12 and diff > 0.30:
            kind = "spike"
        elif diff < 0.35 and hist < 0.25:
            kind = "blend"
        counts[kind] += 1
        details.append({"time": round(shot.start, 3), "kind": kind,
                        "pixel_diff": round(diff, 3), "hist_distance": round(hist, 3)})
    return {
        "counts": counts,
        "total": sum(counts.values()),
        "details": details[:80],
        "method": "per-cut pixel difference + luma histogram distance (+ flash flag)",
        "confidence": 0.6,
        "notes": [
            "Blends/fades spanning several frames can be labelled hard_cut when the "
            "transition completes inside one sample interval.",
            "Swap/whip/match-cut intent cannot be verified from pixels alone.",
        ],
    }


def _colour_report(rgb_frames: list[media.Frame], palette: list[dict[str, Any]]) -> dict[str, Any]:
    if not rgb_frames:
        return {"measured": False, "reason": "no RGB frames sampled"}
    stats = [media.rgb_stats(f) for f in rgb_frames]
    lumas = [s["luma"] for s in stats]
    sats = [s["saturation"] for s in stats]
    warms = [s["warmth"] for s in stats]
    mean_luma = sum(lumas) / len(lumas)
    contrast = math.sqrt(sum((x - mean_luma) ** 2 for x in lumas) / len(lumas))
    sat = sum(sats) / len(sats)
    warm = sum(warms) / len(warms)
    labels: list[str] = []
    if mean_luma < 78:
        labels.append("dark")
    elif mean_luma > 168:
        labels.append("bright")
    if sat < 0.18:
        labels.append("desaturated")
    elif sat > 0.42:
        labels.append("vivid")
    if warm > 0.05:
        labels.append("warm")
    elif warm < -0.05:
        labels.append("cool")
    if contrast > 46:
        labels.append("high-contrast")
    return {
        "measured": True,
        "mean_luma": round(mean_luma, 2),
        "luma_std": round(contrast, 2),
        "mean_saturation": round(sat, 3),
        "warmth": round(warm, 3),
        "labels": labels or ["neutral"],
        "palette": palette,
        "method": "sampled RGB frames (mean luma/sat/warmth, luma std as contrast)",
        "confidence": 0.7,
    }


def _typography_report(ff: FFmpeg, source: Path, shots: Sequence[scenes.Shot],
                       workdir: Path) -> dict[str, Any]:
    """Optional OCR pass. Reports honestly when OCR is unavailable."""
    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
    except Exception:
        return {
            "measured": False,
            "reason": "OCR not installed (pip install pytesseract pillow + tesseract binary)",
            "how_to_enable": "install pytesseract/Pillow/tesseract, then rerun analysis",
        }
    texts: list[dict[str, Any]] = []
    targets = shots[: min(8, len(shots))]
    for shot in targets:
        try:
            frame_path = workdir / f"ocr_{shot.index}.png"
            ff.snapshot(source, shot.start + shot.duration / 2, frame_path, width=960)
            image = Image.open(frame_path)
            text = (pytesseract.image_to_string(image) or "").strip()
            for line in [t.strip() for t in text.splitlines() if t.strip()]:
                if len(line) >= 2:
                    texts.append({"time": round(shot.start, 3), "text": line[:80]})
                if len(texts) >= 40:
                    break
        except Exception as exc:
            return {"measured": False, "reason": f"OCR failed: {type(exc).__name__}: {exc}"}
        if len(texts) >= 40:
            break
    return {
        "measured": True,
        "strings": texts,
        "count": len(texts),
        "method": "tesseract OCR on one frame per shot",
        "confidence": 0.55,
        "notes": ["Short stylised captions are frequently missed by OCR."],
    }


def _sync_report(cuts: Sequence[float], beats: Sequence[dict[str, Any]],
                 tolerance: float = 0.08) -> dict[str, Any]:
    if not cuts:
        return {"measured": False, "reason": "no cuts detected"}
    if not beats:
        return {"measured": False, "reason": "no beats detected (no audio or no tempo)"}
    beat_times = [float(b["time"]) for b in beats]
    offsets: list[float] = []
    on_beat = 0
    for cut in cuts:
        nearest = min(beat_times, key=lambda t: abs(t - cut))
        offset = cut - nearest
        offsets.append(offset)
        if abs(offset) <= tolerance:
            on_beat += 1
    abs_offsets = [abs(o) for o in offsets]
    return {
        "measured": True,
        "cuts": len(cuts),
        "on_beat": on_beat,
        "on_beat_ratio": round(on_beat / len(cuts), 3),
        "mean_abs_offset": round(sum(abs_offsets) / len(abs_offsets), 3),
        "median_abs_offset": round(_percentile(abs_offsets, 50), 3),
        "tolerance": tolerance,
        "method": "nearest beat distance per cut",
        "confidence": 0.8,
    }


# --------------------------------------------------------------------------- #
# Main pipeline
# --------------------------------------------------------------------------- #
def analyze(source: str | Path, out_dir: str | Path,
            options: AnalysisOptions | None = None,
            settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Analyze ``source`` and write ``analysis.json`` + ``analysis.md`` + frames."""
    opts = options or AnalysisOptions()
    if settings:
        opts.sample_width = int(settings.get("analysis", {}).get("sample_width", opts.sample_width))
        opts.sample_fps = float(settings.get("analysis", {}).get("sample_fps", opts.sample_fps))
        opts.scene_threshold = float(
            settings.get("analysis", {}).get("scene_threshold", opts.scene_threshold))
        opts.min_shot_seconds = float(
            settings.get("analysis", {}).get("min_shot_seconds", opts.min_shot_seconds))
        opts.max_keyframes = int(
            settings.get("analysis", {}).get("max_keyframes", opts.max_keyframes))
        opts.palette_colors = int(
            settings.get("analysis", {}).get("palette_colors", opts.palette_colors))

    source_path = Path(source).expanduser().resolve()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    frames_dir = out / "frames"
    frames_dir.mkdir(exist_ok=True)

    caps = capabilities.detect()
    ff = FFmpeg()
    info: MediaInfo = ff.probe(source_path)
    limitations: list[str] = list(info.warnings)

    if not info.video:
        raise ValueError(
            f"{source_path.name} has no video stream; the analyzer needs a video track"
        )

    # ---- sampled frames ---------------------------------------------------- #
    # One decode pass in RGB: cut detection needs colour (hue-only cuts vanish in
    # grayscale); motion and luma use frames derived from the same pass.
    rgb_frames, (gray_w, gray_h) = media.sample_frames(
        ff, source_path, sample_width=opts.sample_width, fps=opts.sample_fps,
        pix_fmt="rgb24", info=info)
    if not rgb_frames:
        raise RuntimeError("ffmpeg decoded zero frames; the file may be corrupt or unsupported")
    gray_frames = media.to_gray(rgb_frames)
    duration = info.duration or (len(rgb_frames) / opts.sample_fps)

    scene = scenes.detect(rgb_frames, fps=opts.sample_fps,
                          threshold=opts.scene_threshold,
                          min_shot_seconds=opts.min_shot_seconds)
    luma = media.luminance_series(gray_frames)
    palette = media.dominant_colors(rgb_frames, k=opts.palette_colors)

    # ---- camera motion ----------------------------------------------------- #
    global_motion = motion.global_motion(gray_frames)
    shot_motion: list[dict[str, Any]] = []
    for shot in scene.shots:
        char = motion.characterise(global_motion, shot.start_frame, shot.end_frame,
                                   width=gray_w)
        char["shot"] = shot.index
        char["start"] = round(shot.start, 3)
        char["end"] = round(shot.end, 3)
        shot_motion.append(char)

    shake_scores = [c.get("shake_score", 0.0) for c in shot_motion if c.get("measured")]
    whip_shots = [c for c in shot_motion if c.get("whip")]
    ramps = [c for c in shot_motion if c.get("speed_ramp")]
    sharpness = motion.frame_sharpness(gray_frames)

    shake_report = {
        "measured": bool(shake_scores),
        "mean": round(sum(shake_scores) / len(shake_scores), 3) if shake_scores else None,
        "max": round(max(shake_scores), 3) if shake_scores else None,
        "shots_with_shake": sum(1 for s in shake_scores if s >= 0.28),
        "whip_shots": len(whip_shots),
        "speed_ramp_shots": len(ramps),
        "method": "phase-correlation translation series; shake = oscillation with low net travel",
        "confidence": 0.65,
        "reason": None if shake_scores else "requires numpy",
    }
    if not motion.available():
        limitations.append("numpy missing: camera motion/shake/whip measurement skipped")

    # ---- technique reports -------------------------------------------------- #
    tech = {
        "flashes": _detect_flashes(luma, opts.sample_fps),
        "transitions": _classify_cuts(rgb_frames, scene.shots, luma, opts.sample_fps),
        "camera": shake_report,
        "colour": _colour_report(rgb_frames, palette),
        "sharpness": {
            "measured": bool(sharpness),
            "mean": round(sum(sharpness) / len(sharpness), 3) if sharpness else None,
            "min": round(min(sharpness), 3) if sharpness else None,
            "soft_frames_ratio": (
                round(sum(1 for s in sharpness if s < 0.25) / len(sharpness), 3)
                if sharpness else None
            ),
            "method": "mean gradient magnitude per sampled frame (proxy for blur/soft-focus)",
            "confidence": 0.5 if sharpness else 0.0,
            "reason": None if sharpness else "requires numpy",
        },
        "typography": _typography_report(ff, source_path, scene.shots, frames_dir),
    }

    # ---- audio ------------------------------------------------------------- #
    audio_report: dict[str, Any] = {"measured": False, "reason": "no audio stream"}
    beats: list[dict[str, Any]] = []
    if opts.with_audio and info.has_audio:
        try:
            audio_report = audio.analyse(ff, source_path, workdir=frames_dir)
            audio_report["measured"] = True
            beats = audio_report.get("beats", [])
        except Exception as exc:  # keep the visual report even if audio fails
            audio_report = {"measured": False,
                            "reason": f"audio analysis failed: {type(exc).__name__}: {exc}"}
            limitations.append(f"audio analysis failed: {_short(exc)}")

    sync = _sync_report(scene.cut_times, beats, tolerance=opts.beat_tolerance)

    # ---- keyframes --------------------------------------------------------- #
    keyframes: list[dict[str, Any]] = []
    keyframe_files: list[Path] = []
    if opts.with_keyframes and scene.shots:
        picks = _pick_keyframe_shots(scene.shots, opts.max_keyframes)
        for shot in picks:
            target = frames_dir / f"shot_{shot.index:03d}.jpg"
            try:
                ff.snapshot(source_path, shot.start + shot.duration / 2, target,
                            width=opts.keyframe_width)
                keyframe_files.append(target)
                keyframes.append({"shot": shot.index, "time": round(shot.start, 3),
                                  "path": rel_to_repo(target)})
            except Exception as exc:
                limitations.append(f"keyframe {shot.index} failed: {_short(exc)}")
        if keyframes:
            sheet = ff.contact_sheet(keyframe_files[:12],
                                     out / "contact_sheet.jpg", columns=4,
                                     cell_width=320)
            if sheet:
                keyframes_sheet = rel_to_repo(sheet)
            else:
                keyframes_sheet = None
        else:
            keyframes_sheet = None
    else:
        keyframes_sheet = None

    report: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "tool": {
            "name": "EDIT GOD analyzer",
            "version": _version(),
            "ffmpeg": caps.ffmpeg,
            "ffmpeg_version": caps.ffmpeg_version,
            "probed_with": info.probed_with,
            "numpy": caps.numpy_available(),
        },
        "media": info.to_dict(),
        "sampling": {
            "sample_fps": opts.sample_fps,
            "sample_width": opts.sample_width,
            "pix_fmt": "rgb24",
            "difference_space": "rgb",   # cut detection keeps colour
            "motion_space": "gray",      # motion/luma work on derived gray frames
            "frames": len(rgb_frames),
            "gray_frames": len(gray_frames),
            "duration": round(duration, 3),
        },
        "shots": scene.to_dict(),
        "pacing": scenes.pacing_summary(scene.shots, duration),
        "camera_per_shot": shot_motion,
        "techniques": tech,
        "audio": audio_report,
        "sync": sync,
        "keyframes": keyframes,
        "contact_sheet": keyframes_sheet,
        "limitations": limitations,
    }
    report["style_profile"] = build_style_profile(report)

    json_path = out / "analysis.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path = out / "analysis.md"
    md_path.write_text(render_markdown(report), encoding="utf-8")
    report["artifacts"] = {
        "analysis_json": rel_to_repo(json_path),
        "analysis_markdown": rel_to_repo(md_path),
        "frames_dir": rel_to_repo(frames_dir),
        "contact_sheet": keyframes_sheet,
    }
    # rewrite with artifact paths so the file on disk is self-describing
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _version() -> str:
    try:
        return (Path(__file__).resolve().parent.parent / "VERSION").read_text(
            encoding="utf-8").strip()
    except Exception:
        return "0.0.0"


def _pick_keyframe_shots(shots: Sequence[scenes.Shot], limit: int) -> list[scenes.Shot]:
    if len(shots) <= limit:
        return list(shots)
    step = len(shots) / float(limit)
    return [shots[min(len(shots) - 1, int(i * step))] for i in range(limit)]


# --------------------------------------------------------------------------- #
# Style profile (Creator DNA seed)
# --------------------------------------------------------------------------- #
def build_style_profile(report: dict[str, Any]) -> dict[str, Any]:
    """Condense a technical report into reusable technique descriptors."""
    pacing = report.get("pacing", {})
    tech = report.get("techniques", {})
    camera = tech.get("camera", {})
    colour = tech.get("colour", {})
    flashes = tech.get("flashes", {})
    transitions = tech.get("transitions", {})
    sync = report.get("sync", {})
    audio_info = report.get("audio", {})
    counts = transitions.get("counts", {}) or {}
    total_cuts = max(1, sum(counts.values()))
    return {
        "pacing": {
            "cuts_per_second": pacing.get("cuts_per_second"),
            "median_shot": pacing.get("median_shot"),
            "label": pacing.get("pacing_label"),
            "shortest_shot": pacing.get("shortest_shot"),
            "longest_shot": pacing.get("longest_shot"),
        },
        "shake": {
            "mean": camera.get("mean"),
            "max": camera.get("max"),
            "shots_with_shake": camera.get("shots_with_shake"),
        },
        "flashes": {
            "per_minute": flashes.get("per_minute"),
            "count": flashes.get("count"),
            "share_of_cuts": round(min(1.0, (counts.get("flash", 0)) / total_cuts), 3),
        },
        "transitions": {
            "hard_cut_share": round(counts.get("hard_cut", 0) / total_cuts, 3),
            "flash_share": round(counts.get("flash", 0) / total_cuts, 3),
            "blend_share": round(counts.get("blend", 0) / total_cuts, 3),
            "spike_share": round(counts.get("spike", 0) / total_cuts, 3),
        },
        "camera": {
            "whip_shots": camera.get("whip_shots"),
            "speed_ramp_shots": camera.get("speed_ramp_shots"),
        },
        "colour": {
            "labels": colour.get("labels", []),
            "mean_luma": colour.get("mean_luma"),
            "mean_saturation": colour.get("mean_saturation"),
            "warmth": colour.get("warmth"),
            "palette": [c.get("hex") for c in (colour.get("palette") or [])][:6],
        },
        "music": {
            "bpm": audio_info.get("bpm"),
            "bpm_confidence": audio_info.get("bpm_confidence"),
            "drop_count": len(audio_info.get("drops", []) or []),
            "sections": audio_info.get("sections", []),
        },
        "sync": {
            "on_beat_ratio": sync.get("on_beat_ratio"),
            "median_abs_offset": sync.get("median_abs_offset"),
        },
        "provenance": {
            "source": report.get("media", {}).get("path"),
            "measured_at": report.get("generated_at"),
            "analyzer_schema": report.get("schema"),
            "limitations": report.get("limitations", []),
        },
    }


# --------------------------------------------------------------------------- #
# Markdown report
# --------------------------------------------------------------------------- #
def render_markdown(report: dict[str, Any]) -> str:
    media_info = report.get("media", {})
    pacing = report.get("pacing", {})
    tech = report.get("techniques", {})
    audio_info = report.get("audio", {})
    sync = report.get("sync", {})
    lines: list[str] = []
    add = lines.append

    add(f"# EDIT GOD — Technical analysis")
    add("")
    add(f"- Source: `{media_info.get('path')}`")
    add(f"- Duration: {report.get('sampling', {}).get('duration')} s")
    res = media_info.get("streams", [{}])
    video = next((s for s in media_info.get("streams", []) if s.get("kind") == "video"), {})
    audio_stream = next((s for s in media_info.get("streams", []) if s.get("kind") == "audio"), {})
    add(f"- Video: {video.get('width')}x{video.get('height')} @ {video.get('fps')} fps "
        f"({media_info.get('aspect')}), codec `{video.get('codec')}`")
    if audio_stream:
        add(f"- Audio: {audio_stream.get('sample_rate')} Hz, "
            f"{audio_stream.get('channels')} ch, codec `{audio_stream.get('codec')}`")
    add(f"- Analyzed at: {report.get('generated_at')} with {report.get('tool', {}).get('probed_with')}")
    add("")

    add("## Pacing")
    add("")
    add(f"- Shots detected: **{report.get('shots', {}).get('shot_count')}**")
    add(f"- Cuts per second: **{pacing.get('cuts_per_second')}** — {pacing.get('pacing_label')}")
    add(f"- Median shot: {pacing.get('median_shot')} s (min {pacing.get('shortest_shot')} s, "
        f"max {pacing.get('longest_shot')} s)")
    add("")

    add("## Techniques measured")
    add("")
    camera = tech.get("camera", {})
    add(f"- Camera: mean shake {camera.get('mean')}, max {camera.get('max')}, "
        f"{camera.get('whip_shots')} whip shots, {camera.get('speed_ramp_shots')} ramped shots")
    flashes = tech.get("flashes", {})
    add(f"- Flashes: {flashes.get('count')} ({flashes.get('per_minute')}/min) — "
        f"{flashes.get('photosensitivity_note')}")
    counts = tech.get("transitions", {}).get("counts", {})
    add(f"- Cut types: hard {counts.get('hard_cut', 0)}, flash {counts.get('flash', 0)}, "
        f"blend {counts.get('blend', 0)}, spike {counts.get('spike', 0)}")
    colour = tech.get("colour", {})
    add(f"- Colour: {', '.join(colour.get('labels', []))} — luma {colour.get('mean_luma')}, "
        f"sat {colour.get('mean_saturation')}, warmth {colour.get('warmth')}")
    if colour.get("palette"):
        add(f"- Palette: {' '.join(c.get('hex', '') for c in colour['palette'])}")
    sharp = tech.get("sharpness", {})
    add(f"- Sharpness proxy: mean {sharp.get('mean')}, soft-frame ratio {sharp.get('soft_frames_ratio')}")
    typo = tech.get("typography", {})
    add(f"- Typography: {'measured (' + str(typo.get('count')) + ' strings)' if typo.get('measured') else 'not measured — ' + str(typo.get('reason'))}")
    add("")

    add("## Music")
    add("")
    if audio_info.get("measured"):
        add(f"- BPM: {audio_info.get('bpm')} (confidence {audio_info.get('bpm_confidence')})")
        add(f"- Beats: {audio_info.get('beat_count')} — method `{audio_info.get('method')}`")
        add(f"- Drops: {len(audio_info.get('drops', []))} at "
            f"{[d.get('time') for d in audio_info.get('drops', [])][:6]}")
        add("")
        add("| Start | End | Section | RMS dB |")
        add("| --- | --- | --- | --- |")
        for section in (audio_info.get("sections") or [])[:14]:
            add(f"| {section['start']} | {section['end']} | {section['label']} | {section['rms_db']} |")
    else:
        add(f"- Not measured: {audio_info.get('reason')}")
    add("")

    add("## Cut ⇄ beat sync")
    add("")
    if sync.get("measured"):
        add(f"- {sync.get('on_beat')}/{sync.get('cuts')} cuts land on a beat "
            f"({round(100 * float(sync.get('on_beat_ratio') or 0), 1)}%) within "
            f"{sync.get('tolerance')} s")
        add(f"- Median offset: {sync.get('median_abs_offset')} s")
    else:
        add(f"- Not measured: {sync.get('reason')}")
    add("")

    add("## Key moments (shots)")
    add("")
    add("| # | Start | End | Dur | Motion | Luma | Camera |")
    add("| --- | --- | --- | --- | --- | --- | --- |")
    camera_by_shot = {c.get("shot"): c for c in report.get("camera_per_shot", [])}
    for shot in (report.get("shots", {}).get("shots") or [])[:40]:
        cam = camera_by_shot.get(shot.get("index"), {})
        add(f"| {shot['index']} | {shot['start']} | {shot['end']} | {shot['duration']} | "
            f"{shot['motion']} | {shot['luma']} | {cam.get('label', '?')} |")
    add("")

    if report.get("limitations"):
        add("## Limitations of this analysis")
        add("")
        for note in report["limitations"]:
            add(f"- {note}")
        add("")

    add("## Method & confidence")
    add("")
    add(f"- Shot detection: `{report.get('shots', {}).get('method')}` "
        f"(adaptive threshold {report.get('shots', {}).get('threshold')})")
    add(f"- Camera motion: {camera.get('method')} (confidence {camera.get('confidence')})")
    add(f"- Cut classification: {tech.get('transitions', {}).get('method')} "
        f"(confidence {tech.get('transitions', {}).get('confidence')})")
    add("- Proxies (shake, blur, speed ramp) are measured from sampled frames; they describe "
        "observable motion energy, not the editor's intent.")
    add("")
    return "\n".join(lines)
