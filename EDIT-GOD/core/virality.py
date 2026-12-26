"""Virality Engine: structural advice computed from *your own* edit.

The engine scores an executed timeline on four levers that are properties of
the cut itself — hook timing, retention shape, impact placement and
shareability — plus platform fit (format, loudness, safe areas).  It never
claims to predict reach, never invents platform statistics and never promises
virality.  Every score comes with the measurement that produced it.
"""

from __future__ import annotations

import statistics
from typing import Any, Sequence

from .timeline import Timeline

WEIGHTS = {"hook": 0.28, "retention": 0.24, "impact": 0.24,
           "shareability": 0.14, "platform": 0.10}

DISCLAIMER = (
    "These are structural checks on the cut, not a prediction of reach. Views, likes and "
    "algorithmic distribution are external outcomes; no number here should be presented as "
    "a forecast."
)


def _clamp(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 3)


def evaluate(timeline: Timeline, beats: Sequence[dict[str, Any]] | None = None,
             research_fresh: int | None = None) -> dict[str, Any]:
    segments = timeline.segments
    if not segments:
        raise ValueError("cannot evaluate an empty timeline")
    total = timeline.total_duration
    cuts = [seg.start for seg in segments[1:]]

    # ---- hook -------------------------------------------------------------- #
    first = segments[0]
    hook_len = first.duration
    cuts_in_first_2s = sum(1 for c in cuts if c <= 2.0)
    hook_evidence = []
    hook_score = 0.0
    if hook_len <= 1.2:
        hook_score += 0.45
        hook_evidence.append(f"first shot is {hook_len:.2f}s — immediate visual change")
    elif hook_len <= 2.4:
        hook_score += 0.3
        hook_evidence.append(f"first shot is {hook_len:.2f}s — acceptable but slower")
    else:
        hook_evidence.append(f"first shot is {hook_len:.2f}s — long before the first cut")
    if cuts_in_first_2s >= 2:
        hook_score += 0.25
        hook_evidence.append(f"{cuts_in_first_2s} cuts in the first 2s")
    elif cuts_in_first_2s == 1:
        hook_score += 0.12
        hook_evidence.append("only one cut in the first 2s")
    if first.intensity >= 0.5:
        hook_score += 0.2
        hook_evidence.append(f"opening intensity {first.intensity:.2f}")
    if any(e.name in ("shake_impact", "zoom_pulse", "flash", "rgb_split")
           for e in first.effects):
        hook_score += 0.1
        hook_evidence.append("the opening shot already carries a high-energy effect")
    if any(getattr(seg, "text", None) for seg in segments[:2]):
        hook_score += 0.05
        hook_evidence.append("a text element lands in the opening")

    # ---- retention --------------------------------------------------------- #
    durations = [seg.duration for seg in segments]
    mean = statistics.mean(durations) if durations else 0.0
    stdev = statistics.pstdev(durations) if len(durations) > 1 else 0.0
    variation = (stdev / mean) if mean else 0.0
    longest_share = (max(durations) / total) if total else 1.0
    intensity_series = [seg.intensity for seg in segments]
    rising = intensity_series[-1] >= intensity_series[0] - 0.1
    peak_index = max(range(len(intensity_series)), key=lambda i: intensity_series[i])
    peak_position = segments[peak_index].start / total if total else 0.0
    retention_score = 0.0
    retention_evidence = []
    if variation >= 0.35:
        retention_score += 0.35
        retention_evidence.append(f"shot-length variation {variation:.2f} — rhythm changes")
    elif variation >= 0.2:
        retention_score += 0.2
        retention_evidence.append(f"moderate shot-length variation {variation:.2f}")
    else:
        retention_evidence.append(f"uniform shot lengths (variation {variation:.2f}) — "
                                  "monotonous rhythm risk")
    if longest_share <= 0.25:
        retention_score += 0.25
        retention_evidence.append(f"longest shot holds {longest_share * 100:.0f}% of runtime")
    else:
        retention_evidence.append(f"one shot holds {longest_share * 100:.0f}% of runtime")
    if 0.55 <= peak_position <= 0.85:
        retention_score += 0.25
        retention_evidence.append(f"intensity peaks at {peak_position * 100:.0f}% of the edit")
    else:
        retention_evidence.append(f"intensity peaks at {peak_position * 100:.0f}% of the edit")
    if len(set(round(d, 2) for d in durations)) >= 3:
        retention_score += 0.15
        retention_evidence.append("at least three distinct shot lengths")
    _ = rising

    # ---- impact ------------------------------------------------------------ #
    drop_times = [float(d.get("time", 0)) for d in (timeline.music or {}).get("drops", [])]
    impact_score = 0.0
    impact_evidence = []
    if drop_times:
        aligned = 0
        for drop in drop_times:
            if any(abs(seg.start - drop) <= 0.12 for seg in segments):
                aligned += 1
        ratio = aligned / len(drop_times)
        impact_score += 0.4 * ratio
        impact_evidence.append(f"{aligned}/{len(drop_times)} musical drops land on a cut")
    else:
        impact_score += 0.2
        impact_evidence.append("no drops in the music — impact relies on beat accents")
    climax = max(segments, key=lambda s: s.intensity)
    climax_effects = len([e for e in climax.effects if e.name != "grade"])
    impact_score += min(0.3, climax_effects / 8.0)
    impact_evidence.append(f"climax shot stacks {climax_effects} effects")
    flash_count = sum(1 for seg in segments for e in seg.effects if e.name == "flash") + \
        sum(1 for seg in segments if seg.transition_in.type == "fadewhite")
    impact_score += 0.15 if 1 <= flash_count <= max(2, int(total)) else 0.05
    impact_evidence.append(f"{flash_count} flash accents")
    beat_sync = None
    if beats:
        grid = [float(b["time"]) for b in beats]
        on_beat = sum(1 for c in cuts
                      if grid and abs(min(grid, key=lambda t: abs(t - c)) - c) <= 0.08)
        beat_sync = round(on_beat / len(cuts), 3) if cuts else 0.0
        impact_score += 0.15 * beat_sync
        impact_evidence.append(f"{on_beat}/{len(cuts)} cuts on the beat grid")

    # ---- shareability ------------------------------------------------------ #
    distinct_sources = len({seg.source for seg in segments})
    palette = (timeline.project.get("palette") or [])
    text_count = len([seg for seg in segments if getattr(seg, "text", None)])
    transition_kinds = len({seg.transition_in.type for seg in segments})
    share_score = 0.0
    share_evidence = []
    if distinct_sources >= 3:
        share_score += 0.25
        share_evidence.append(f"{distinct_sources} distinct sources cut together")
    else:
        share_evidence.append(f"only {distinct_sources} source(s) — repetition risk")
    if len(palette) >= 3:
        share_score += 0.2
        share_evidence.append(f"{len(palette)}-colour palette defined")
    if 1 <= text_count <= 4:
        share_score += 0.2
        share_evidence.append(f"{text_count} typographic beat(s)")
    elif text_count > 6:
        share_evidence.append("text is dense — captions can crowd vertical frames")
    if transition_kinds >= 2:
        share_score += 0.2
        share_evidence.append(f"{transition_kinds} transition types in play")
    if (timeline.project.get("grade") or "cinematic") not in ("neutral", ""):
        share_score += 0.15
        share_evidence.append(f"consistent grade: {timeline.project.get('grade')}")

    # ---- platform fit ------------------------------------------------------ #
    width = int(timeline.project.get("width") or 0)
    height = int(timeline.project.get("height") or 0)
    fps = float(timeline.project.get("fps") or 0)
    platform_score = 0.0
    platform_evidence = []
    if height > width and abs((width / height) - 9 / 16) < 0.03:
        platform_score += 0.4
        platform_evidence.append("9:16 vertical delivery")
    else:
        platform_evidence.append(f"frame is {width}x{height} — not 9:16")
    if min(width, height) >= 720:
        platform_score += 0.2
        platform_evidence.append(f"short edge {min(width, height)}px")
    if fps in (24, 25, 30, 50, 60):
        platform_score += 0.2
        platform_evidence.append(f"{fps:g} fps is a standard delivery rate")
    if 5.0 <= total <= 60.0:
        platform_score += 0.2
        platform_evidence.append(f"{total:.1f}s runtime")
    else:
        platform_evidence.append(f"{total:.1f}s runtime is unusual for short-form")

    subscores = {
        "hook": {"score": _clamp(hook_score), "evidence": hook_evidence},
        "retention": {"score": _clamp(retention_score), "evidence": retention_evidence},
        "impact": {"score": _clamp(impact_score), "evidence": impact_evidence},
        "shareability": {"score": _clamp(share_score), "evidence": share_evidence},
        "platform": {"score": _clamp(platform_score), "evidence": platform_evidence},
    }
    overall = sum(subscores[k]["score"] * WEIGHTS[k] for k in WEIGHTS) * 100
    report = {
        "overall": round(overall, 1),
        "subscores": subscores,
        "weights": WEIGHTS,
        "beat_sync_ratio": beat_sync,
        "recommendations": _recommendations(subscores, timeline),
        "disclaimer": DISCLAIMER,
        "research_fresh_items": research_fresh,
    }
    if beat_sync is None:
        # never imply a sync that was not measured
        report["recommendations"].append(
            "Beat sync was not measurable (no beat grid for this track) — re-run the "
            "music analysis before claiming the cut is on beat.")
    return report


def _recommendations(subscores: dict[str, Any], timeline: Timeline) -> list[str]:
    tips: list[str] = []
    if subscores["hook"]["score"] < 0.6:
        tips.append("Shorten the first shot and land the first cut before ~1.2s.")
    if subscores["retention"]["score"] < 0.6:
        tips.append("Vary shot lengths more: alternate fast bursts with one held frame.")
    if subscores["impact"]["score"] < 0.6:
        tips.append("Place the biggest effect stack exactly on a musical accent or drop.")
    if subscores["shareability"]["score"] < 0.6:
        tips.append("Commit to one readable signature (palette + one transition family).")
    if subscores["platform"]["score"] < 0.8:
        tips.append("Deliver 1080x1920 at 30 or 60 fps for vertical platforms.")
    if not tips:
        tips.append("Structure looks strong; the remaining risk is creative, not technical — "
                    "review the cut with fresh eyes before publishing.")
    return tips


def render_markdown(report: dict[str, Any]) -> str:
    lines = ["# Virality Engine — structural review", "",
             f"**Overall {report['overall']}/100**", ""]
    for name, data in report["subscores"].items():
        lines.append(f"## {name.title()} — {round(data['score'] * 100)}/100")
        for item in data["evidence"]:
            lines.append(f"- {item}")
        lines.append("")
    lines.append("## Recommendations")
    for tip in report["recommendations"]:
        lines.append(f"- {tip}")
    lines.append("")
    lines.append(f"> {report['disclaimer']}")
    return "\n".join(lines)
