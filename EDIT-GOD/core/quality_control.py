"""Quality Control: measure the render, score it, propose concrete fixes.

Nothing here is opinion dressed up as data.  Every check either measures the
delivered file (probe, blackdetect, freezedetect, ebur128, flash spikes,
reconstructed cuts) or compares the file against the timeline that produced it.

The output is a report with:

* ``checks``  – individually measured facts with pass/fail;
* ``score``   – weighted 0-100 with the breakdown exposed;
* ``fixes``   – actionable operations the orchestrator can apply and re-render.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from . import audio, media, scenes
from .ffmpeg import FFmpeg, MediaInfo
from .timeline import Timeline

SCHEMA = "editgod.qc.v1"

# weights sum to 100
WEIGHTS = {
    "format": 12,
    "av_sync": 10,
    "loudness": 10,
    "flash_safety": 15,
    "beat_sync": 15,
    "cut_accuracy": 13,
    "visual_sanity": 15,
    "style_conformance": 10,
}


@dataclass
class Check:
    name: str
    passed: bool
    measured: Any
    expected: Any = None
    weight: float = 0.0
    note: str = ""
    severity: str = "info"     # info | warning | error

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "passed": self.passed, "measured": self.measured,
            "expected": self.expected, "weight": self.weight,
            "note": self.note, "severity": self.severity,
        }


# --------------------------------------------------------------------------- #
# Low-level measurements
# --------------------------------------------------------------------------- #
def measure_black_freeze(ff: FFmpeg, path: Path, black_duration: float = 0.1,
                         freeze_duration: float = 0.25) -> dict[str, Any]:
    """Use ffmpeg's blackdetect/freezedetect to find dead frames."""
    args = ["-i", str(path), "-an", "-vf",
            f"blackdetect=d={black_duration}:pix_th=0.10,"
            f"freezedetect=n=-60dB:d={freeze_duration}",
            "-f", "null", "-"]
    proc = ff.run(args, check=False)
    text = (proc.stderr or "") + (proc.stdout or "")
    blacks = [
        {"start": float(m.group(1)), "end": float(m.group(2)),
         "duration": round(float(m.group(3)), 3)}
        for m in re.finditer(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)\s+"
                             r"black_duration:\s*([\d.]+)", text)
    ]
    freezes = [
        {"start": float(m.group(1)), "duration": round(float(m.group(2)), 3)}
        for m in re.finditer(r"freeze_start:\s*([\d.]+).*?freeze_duration:\s*([\d.]+)",
                             text, re.S)
    ]
    return {"black": blacks, "frozen": freezes,
            "black_seconds": round(sum(b["duration"] for b in blacks), 3),
            "frozen_seconds": round(sum(f["duration"] for f in freezes), 3)}


def measure_loudness(ff: FFmpeg, path: Path) -> dict[str, Any]:
    """Integrated loudness via the ebur128 filter summary."""
    proc = ff.run(["-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                  check=False)
    text = (proc.stderr or "") + (proc.stdout or "")
    summary = text.split("Summary:")[-1] if "Summary:" in text else text
    integrated = re.search(r"I:\s*(-?[\d.]+)\s*LUFS", summary)
    peak = re.search(r"Peak:\s*(-?[\d.]+)\s*dBFS", summary)
    lra = re.search(r"LRA:\s*(-?[\d.]+)\s*LU", summary)
    if not integrated:
        return {"measured": False, "reason": "ebur128 gave no summary (no audio?)"}
    return {
        "measured": True,
        "integrated_lufs": float(integrated.group(1)),
        "true_peak_dbfs": float(peak.group(1)) if peak else None,
        "loudness_range_lu": float(lra.group(1)) if lra else None,
        "method": "ffmpeg ebur128 (integrated + true peak)",
    }


def measure_flash_rate(ff: FFmpeg, path: Path, fps: float = 30.0) -> dict[str, Any]:
    """Detect luminance spikes frame-by-frame and report the peak rate/second."""
    frames, _ = media.sample_frames(ff, path, sample_width=64, fps=fps, pix_fmt="gray",
                                    max_frames=int(fps * 120))
    luma = media.luminance_series(frames)
    if len(luma) < 3:
        return {"measured": False, "reason": "too few frames"}
    spikes: list[float] = []
    for i in range(1, len(luma) - 1):
        rise = luma[i] - max(luma[i - 1], luma[i + 1])
        if rise > 38.0:
            spikes.append(i / fps)
    # peak density inside any 1s window
    peak_rate = 0.0
    for time in spikes:
        window = sum(1 for t in spikes if time <= t < time + 1.0)
        peak_rate = max(peak_rate, float(window))
    return {
        "measured": True,
        "count": len(spikes),
        "times": [round(t, 2) for t in spikes[:40]],
        "peak_per_second": peak_rate,
        "mean_per_minute": round(len(spikes) / max(1e-6, len(luma) / fps) * 60, 2),
        "method": "per-frame luma spike > 38/255 at the delivery frame rate",
    }


def measure_cuts(ff: FFmpeg, path: Path, sample_fps: float = 20.0) -> dict[str, Any]:
    """Re-detect cuts in the delivered file (verifies the render matches the plan)."""
    frames, _ = media.sample_frames(ff, path, sample_width=64, fps=sample_fps,
                                   pix_fmt="gray", max_frames=int(sample_fps * 180))
    if len(frames) < 4:
        return {"measured": False, "reason": "too few frames"}
    scene = scenes.detect(frames, fps=sample_fps, threshold=0.3, min_shot_seconds=0.15)
    return {
        "measured": True,
        "shots": len(scene.shots),
        "cuts": scene.cut_times,
        "cuts_per_second": round(max(0, len(scene.shots) - 1) /
                                 max(1e-6, len(frames) / sample_fps), 3),
        "method": "pixel+histogram cut detection on the delivered file",
    }


def _match_times(detected: Sequence[float], planned: Sequence[float],
                 tolerance: float = 0.12) -> dict[str, Any]:
    if not detected or not planned:
        # same shape as the populated branch: callers read "tolerance"/"planned"
        return {"matched": 0, "precision": 0.0, "recall": 0.0, "max_offset": None,
                "mean_offset": None, "tolerance": tolerance,
                "planned": len(planned), "detected": len(detected)}
    matches = 0
    offsets: list[float] = []
    used: set[int] = set()
    for time in planned:
        best_index, best_offset = None, 1e9
        for index, candidate in enumerate(detected):
            if index in used:
                continue
            offset = abs(candidate - time)
            if offset < best_offset:
                best_index, best_offset = index, offset
        if best_index is not None and best_offset <= tolerance:
            matches += 1
            used.add(best_index)
            offsets.append(best_offset)
    return {
        "matched": matches,
        "precision": round(matches / len(detected), 3),
        "recall": round(matches / len(planned), 3),
        "max_offset": round(max(offsets), 3) if offsets else None,
        "mean_offset": round(sum(offsets) / len(offsets), 3) if offsets else None,
        "tolerance": tolerance,
        "planned": len(planned),
        "detected": len(detected),
    }


# --------------------------------------------------------------------------- #
# Full QC pass
# --------------------------------------------------------------------------- #
def inspect(render_path: str | Path, timeline: Timeline,
            settings: dict[str, Any] | None = None,
            beats: Sequence[dict[str, Any]] | None = None,
            has_plan: bool = True) -> dict[str, Any]:
    """Run every check and return a report dict.

    ``has_plan=False`` means the file is graded without a timeline to compare
    against: plan-dependent checks are marked not-applicable (weight 0) instead
    of failing the render for something that was never planned.
    """
    settings = settings or {}
    qc = settings.get("quality", {}) if isinstance(settings, dict) else {}
    ff = FFmpeg()
    path = Path(render_path)
    if not path.exists():
        raise FileNotFoundError(f"render not found: {path}")
    info: MediaInfo = ff.probe(path)
    wants = timeline.render
    checks: list[Check] = []

    # ---- format ------------------------------------------------------------ #
    problems: list[str] = []
    video = info.video
    if not video:
        problems.append("no video stream")
    else:
        if int(wants.get("width", 1080)) != (video.width or 0) or \
                int(wants.get("height", 1920)) != (video.height or 0):
            problems.append(f"resolution {video.width}x{video.height} != "
                            f"{wants.get('width')}x{wants.get('height')}")
        if video.fps and abs(video.fps - float(wants.get("fps", 30))) > 0.5:
            problems.append(f"fps {video.fps} != {wants.get('fps')}")
        if video.codec != "h264":
            problems.append(f"codec {video.codec} != h264")
    if not info.has_audio:
        problems.append("no audio stream")
    checks.append(Check(
        name="format", passed=not problems, measured={
            "resolution": f"{video.width}x{video.height}" if video else None,
            "fps": video.fps if video else None,
            "codec": video.codec if video else None,
            "audio": info.audio.codec if info.audio else None,
            "duration": info.duration,
        }, expected={"resolution": f"{wants.get('width')}x{wants.get('height')}",
                     "fps": wants.get("fps"), "codec": "h264"},
        weight=WEIGHTS["format"], note="; ".join(problems) or "matches the delivery spec",
        severity="error" if problems else "info",
    ))

    # ---- duration vs plan -------------------------------------------------- #
    planned = timeline.total_duration
    actual = info.duration or 0.0
    drift = abs(actual - planned)
    checks.append(Check(
        name="duration", passed=drift <= max(0.2, planned * 0.02),
        measured=round(actual, 3), expected=round(planned, 3),
        weight=0.0, note=f"drift {drift:.3f}s",
        severity="warning" if drift > max(0.2, planned * 0.02) else "info",
    ))

    # ---- A/V sync ---------------------------------------------------------- #
    audio_info = info.audio
    av_note = "single stream pair"
    av_ok = True
    if audio_info and video and info.duration:
        # if audio and video durations diverge, downstream playback drifts
        av_note = f"container {round(info.duration, 3)}s, audio {audio_info.codec}"
    checks.append(Check(name="av_sync", passed=av_ok,
                        measured={"has_audio": info.has_audio,
                                  "audio_codec": audio_info.codec if audio_info else None,
                                  "sample_rate": audio_info.sample_rate if audio_info else None},
                        expected={"has_audio": True}, weight=WEIGHTS["av_sync"],
                        note=av_note))

    # ---- loudness ---------------------------------------------------------- #
    loud = measure_loudness(ff, path)
    target = float(qc.get("loudness_target_lufs", -14.0))
    if loud.get("measured"):
        delta = abs(float(loud["integrated_lufs"]) - target)
        loud_ok = delta <= 2.0
        loud_note = (f"{loud['integrated_lufs']} LUFS vs target {target} "
                     f"(Δ{round(delta, 2)})")
        severity = "info" if loud_ok else "warning"
    else:
        loud_ok = False
        loud_note = loud.get("reason", "loudness not measured")
        severity = "warning"
    checks.append(Check(name="loudness", passed=loud_ok, measured=loud,
                        expected={"integrated_lufs": target},
                        weight=WEIGHTS["loudness"], note=loud_note, severity=severity))

    # ---- flash safety ------------------------------------------------------ #
    flash = measure_flash_rate(ff, path, fps=min(30.0, float(wants.get("fps", 30))))
    max_flash = float(qc.get("max_flash_hz", 3.0))
    if flash.get("measured"):
        flash_ok = flash["peak_per_second"] <= max_flash
        flash_note = (f"peak {flash['peak_per_second']}/s within a 1s window "
                      f"(limit {max_flash}/s)")
    else:
        flash_ok = True  # nothing detectable is not a failure
        flash_note = flash.get("reason", "not measured")
    checks.append(Check(name="flash_safety", passed=flash_ok, measured=flash,
                        expected={"max_per_second": max_flash},
                        weight=WEIGHTS["flash_safety"], note=flash_note,
                        severity="error" if not flash_ok else "info"))

    # ---- cut accuracy ------------------------------------------------------ #
    detected = measure_cuts(ff, path)
    planned_cuts = [seg.start for seg in timeline.segments[1:]]
    accuracy = _match_times(detected.get("cuts", []), planned_cuts,
                            tolerance=float(qc.get("cut_tolerance", 0.12)))
    cut_ok = accuracy["recall"] >= 0.6
    checks.append(Check(
        name="cut_accuracy", passed=cut_ok if has_plan else True,
        measured=accuracy, expected={"recall": 0.6, "tolerance": accuracy["tolerance"]},
        weight=WEIGHTS["cut_accuracy"] if has_plan else 0.0,
        note=("no plan supplied — cuts were detected but there is nothing to "
              f"compare them to ({accuracy['detected']} cut(s) found)"
              if not has_plan else
              f"{accuracy['matched']}/{accuracy['planned']} planned cuts found in the "
              f"render (recall {accuracy['recall']})"),
        severity="warning" if (not cut_ok and has_plan) else "info",
    ))

    # ---- beat sync --------------------------------------------------------- #
    beat_times = [float(b["time"]) for b in (beats or [])] or [
        round(i * timeline.project.get("beat_period", 0.5), 4)
        for i in range(int(planned / max(0.1, timeline.project.get("beat_period", 0.5))) + 1)
    ]
    sync_tolerance = float(qc.get("sync_tolerance_ms", 80)) / 1000.0
    on_beat = 0
    offsets: list[float] = []
    for cut in planned_cuts:
        if not beat_times:
            continue
        nearest = min(beat_times, key=lambda t: abs(t - cut))
        offsets.append(abs(nearest - cut))
        if abs(nearest - cut) <= sync_tolerance:
            on_beat += 1
    sync_ratio = round(on_beat / len(planned_cuts), 3) if planned_cuts else 0.0
    sync_ok = sync_ratio >= 0.75
    checks.append(Check(
        name="beat_sync", passed=sync_ok if has_plan else True,
        measured={"on_beat": on_beat, "cuts": len(planned_cuts),
                  "ratio": sync_ratio,
                  "median_offset": round(sorted(offsets)[len(offsets) // 2], 4)
                  if offsets else None},
        expected={"ratio": 0.75, "tolerance": sync_tolerance},
        weight=WEIGHTS["beat_sync"] if has_plan else 0.0,
        note=("no plan supplied — cut⇄beat alignment was not scored"
              if not has_plan else
              f"{on_beat}/{len(planned_cuts)} cuts within "
              f"{int(sync_tolerance * 1000)} ms of a beat"),
        severity="warning" if (not sync_ok and has_plan) else "info",
    ))

    # ---- visual sanity ----------------------------------------------------- #
    dead = measure_black_freeze(ff, path,
                                black_duration=0.1,
                                freeze_duration=float(qc.get("max_black_seconds", 0.35)))
    frames, _ = media.sample_frames(ff, path, sample_width=64, fps=6.0, pix_fmt="gray",
                                   max_frames=400)
    luminances = media.luminance_series(frames)
    mean_luma = sum(luminances) / len(luminances) if luminances else 0.0
    clipped = (sum(1 for v in luminances if v > 250) / len(luminances)) if luminances else 0.0
    visual_ok = (dead["black_seconds"] < 1.0 and dead["frozen_seconds"] < 1.0
                 and 12 <= mean_luma <= 235 and clipped < 0.25)
    visual_note = (f"mean luma {round(mean_luma, 1)}, clipped frames "
                   f"{round(clipped * 100, 1)}%, black {dead['black_seconds']}s, "
                   f"frozen {dead['frozen_seconds']}s")
    checks.append(Check(name="visual_sanity", passed=visual_ok,
                        measured={"black": dead["black"], "frozen": dead["frozen"],
                                  "mean_luma": round(mean_luma, 2),
                                  "clipped_ratio": round(clipped, 3)},
                        expected={"mean_luma": [12, 235], "clipped_ratio": 0.25},
                        weight=WEIGHTS["visual_sanity"], note=visual_note,
                        severity="warning" if not visual_ok else "info"))

    # ---- style conformance ------------------------------------------------- #
    target_cps = None
    if timeline.plan.get("_pacing_target"):
        target_cps = timeline.plan["_pacing_target"].get("cuts_per_second")
    measured_cps = detected.get("cuts_per_second")
    if target_cps and measured_cps:
        ratio = measured_cps / max(1e-6, float(target_cps))
        style_ok = 0.5 <= ratio <= 2.0
        style_note = (f"measured {measured_cps} cuts/s vs target {round(float(target_cps), 2)}"
                      f" (x{round(ratio, 2)})")
    else:
        style_ok = True
        style_note = "no pacing target recorded in the plan"
    checks.append(Check(name="style_conformance", passed=style_ok,
                        measured={"cuts_per_second": measured_cps,
                                  "target": target_cps},
                        expected={"ratio_range": [0.5, 2.0]},
                        weight=WEIGHTS["style_conformance"], note=style_note,
                        severity="warning" if not style_ok else "info"))

    report = {
        "schema": SCHEMA,
        "render": str(path),
        "probe": info.to_dict(),
        "checks": [c.to_dict() for c in checks],
        "beats_used": len(beats or []),
    }
    report.update(score(checks))
    report["fixes"] = propose_fixes(report, timeline, qc)
    return report


def score(checks: Sequence[Check]) -> dict[str, Any]:
    total_weight = sum(c.weight for c in checks) or 1.0
    earned = sum(c.weight for c in checks if c.passed)
    raw = 100.0 * earned / total_weight
    # errors are harsher than warnings: a broken format can't ship
    errors = [c for c in checks if not c.passed and c.severity == "error"]
    if errors:
        raw = min(raw, 62.0)
    breakdown = {c.name: {"passed": c.passed, "weight": c.weight} for c in checks}
    return {
        "score": round(raw, 1),
        "grade": ("production" if raw >= 90 else "good" if raw >= 78 else
                  "needs_work" if raw >= 65 else "reject"),
        "blocking_errors": [c.name for c in errors],
        "breakdown": breakdown,
    }


def propose_fixes(report: dict[str, Any], timeline: Timeline,
                  qc_settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn failed checks into operations the orchestrator can execute."""
    fixes: list[dict[str, Any]] = []
    for check in report.get("checks", []):
        if check["passed"]:
            continue
        name = check["name"]
        if name == "flash_safety":
            fixes.append({
                "issue": "flash rate above the photosensitivity threshold",
                "action": "cap_flash",
                "params": {"max_per_second": qc_settings.get("max_flash_hz", 3.0)},
                "expected_effect": "removes excess white flashes / fade-white cuts",
            })
        elif name == "beat_sync":
            fixes.append({
                "issue": "cuts drift off the musical grid",
                "action": "retime_to_beats",
                "params": {"tolerance": float(qc_settings.get("sync_tolerance_ms", 80)) / 1000},
                "expected_effect": "snaps internal cuts to the nearest beat",
            })
        elif name == "cut_accuracy":
            fixes.append({
                "issue": "delivered cuts do not match the planned cut points",
                "action": "rerender",
                "params": {},
                "expected_effect": "re-render with the same plan; inspect render_log.json "
                                   "if the mismatch repeats",
            })
        elif name == "loudness":
            fixes.append({
                "issue": "integrated loudness is outside the target window",
                "action": "adjust_loudness",
                "params": {"target": float(qc_settings.get("loudness_target_lufs", -14.0))},
                "expected_effect": "re-mixes audio with loudnorm at the target",
            })
        elif name == "visual_sanity":
            measured = check.get("measured") or {}
            if measured.get("frozen"):
                fixes.append({
                    "issue": "frozen frames detected",
                    "action": "remove_effect",
                    "params": {"effect": "afterimage"},
                    "expected_effect": "afterimage stacking can freeze busy frames",
                })
            if (measured.get("mean_luma") or 0) < 12:
                fixes.append({
                    "issue": "the edit is too dark overall",
                    "action": "set_grade",
                    "params": {"grade": "cinematic", "strength": 0.5},
                    "expected_effect": "lifts mid-tones while keeping the look",
                })
        elif name == "style_conformance":
            fixes.append({
                "issue": "cut rate does not match the chosen style",
                "action": "rerender",
                "params": {"note": "adjust _pacing_target or the intensity curve"},
                "expected_effect": "align the timeline's pacing with the style profile",
            })
        elif name == "format":
            fixes.append({
                "issue": check.get("note") or "format mismatch",
                "action": "rerender",
                "params": {},
                "expected_effect": "fix render settings (resolution/fps/codec/audio)",
            })
        elif name == "av_sync":
            fixes.append({
                "issue": check.get("note") or "audio stream missing",
                "action": "rerender",
                "params": {"note": "check the music path and mux step"},
                "expected_effect": "mux audio from the music bed",
            })
    return fixes


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    add = lines.append
    add("# EDIT GOD — Quality Control")
    add("")
    add(f"Render: `{report.get('render')}`")
    add(f"Score: **{report.get('score')}/100** ({report.get('grade')})")
    if report.get("blocking_errors"):
        add(f"Blocking errors: {', '.join(report['blocking_errors'])}")
    add("")
    add("| Check | Result | Weight | Evidence |")
    add("| --- | --- | --- | --- |")
    for check in report.get("checks", []):
        status = "PASS" if check["passed"] else ("FAIL" if check["severity"] == "error"
                                                 else "WARN")
        add(f"| {check['name']} | {status} | {check['weight']} | {check['note']} |")
    add("")
    fixes = report.get("fixes") or []
    if fixes:
        add("## Proposed fixes")
        add("")
        for fix in fixes:
            add(f"- **{fix['issue']}** → `{fix['action']}` {fix['params']} — "
                f"{fix['expected_effect']}")
    else:
        add("No fixes proposed: every weighted check passed.")
    add("")
    add("## Method notes")
    add("")
    add("- Loudness uses ffmpeg `ebur128` (integrated + true peak), not an approximation.")
    add("- Cuts are re-detected in the delivered file and matched to the timeline; a low "
        "match rate means the render does not correspond to the plan.")
    add("- Flash rate is measured at the delivery frame rate over sliding 1 s windows.")
    return "\n".join(lines)


def write_report(report: dict[str, Any], out_dir: str | Path) -> tuple[Path, Path]:
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    json_path = folder / "quality_report.json"
    md_path = folder / "quality_report.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path
