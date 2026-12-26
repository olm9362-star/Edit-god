"""Timeline model and the Edit Director's timeline builder.

A timeline is the executable contract between creative decisions and ffmpeg:

* every segment knows its source, in/out points, speed, effects and intensity;
* cuts are placed on the musical grid (or a fallback grid when tempo is
  unknown) and can be snapped within a tolerance;
* transitions overlap *forward*, so a cut still happens exactly on the beat
  while the outgoing shot keeps enough frames for the blend.

``Timeline.validate`` is deliberately strict: gaps, overlaps beyond the
declared transition, out-of-range in/out points and unknown effects are
reported before a single frame is rendered.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import effects

SCHEMA = "editgod.timeline.v1"


# --------------------------------------------------------------------------- #
# Data model
# --------------------------------------------------------------------------- #
@dataclass
class EffectSpec:
    name: str
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "params": self.params}

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "EffectSpec":
        return EffectSpec(name=str(data.get("name", "")), params=dict(data.get("params") or {}))


@dataclass
class Transition:
    type: str = "cut"           # "cut" or an xfade transition name
    duration: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "duration": round(self.duration, 3)}

    @staticmethod
    def from_dict(data: dict[str, Any] | None) -> "Transition":
        if not data:
            return Transition()
        kind = str(data.get("type", "cut"))
        duration = float(data.get("duration", 0.0) or 0.0)
        if kind == "cut":
            return Transition("cut", 0.0)
        return Transition(kind, max(0.04, duration))


@dataclass
class Segment:
    index: int
    start: float
    end: float
    source: str
    source_in: float
    source_out: float
    speed: float = 1.0
    intensity: float = 0.5
    label: str = "body"
    effects: list[EffectSpec] = field(default_factory=list)
    transition_in: Transition = field(default_factory=Transition)
    text: dict[str, Any] | None = None
    notes: str = ""
    energy: float = 0.0

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def source_duration(self) -> float:
        return max(0.0, (self.source_out - self.source_in) / max(0.01, self.speed))

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "duration": round(self.duration, 3),
            "source": self.source,
            "source_in": round(self.source_in, 3),
            "source_out": round(self.source_out, 3),
            "speed": round(self.speed, 3),
            "intensity": round(self.intensity, 3),
            "label": self.label,
            "energy": round(self.energy, 3),
            "transition_in": self.transition_in.to_dict(),
            "effects": [e.to_dict() for e in self.effects],
            "text": self.text,
            "notes": self.notes,
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Segment":
        return Segment(
            index=int(data.get("index", 0)),
            start=float(data.get("start", 0.0)),
            end=float(data.get("end", 0.0)),
            source=str(data.get("source", "")),
            source_in=float(data.get("source_in", 0.0)),
            source_out=float(data.get("source_out", 0.0)),
            speed=float(data.get("speed", 1.0)),
            intensity=float(data.get("intensity", 0.5)),
            label=str(data.get("label", "body")),
            effects=[EffectSpec.from_dict(e) for e in data.get("effects", [])],
            transition_in=Transition.from_dict(data.get("transition_in")),
            text=data.get("text"),
            notes=str(data.get("notes", "")),
            energy=float(data.get("energy", 0.0)),
        )


@dataclass
class Timeline:
    segments: list[Segment] = field(default_factory=list)
    project: dict[str, Any] = field(default_factory=dict)
    music: dict[str, Any] = field(default_factory=dict)
    render: dict[str, Any] = field(default_factory=dict)
    plan: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""

    # -- geometry ----------------------------------------------------------- #
    @property
    def total_duration(self) -> float:
        if not self.segments:
            return 0.0
        return max(seg.end for seg in self.segments)

    @property
    def cut_times(self) -> list[float]:
        return [round(seg.start, 3) for seg in self.segments[1:]]

    def transition_overlap(self) -> float:
        return sum(seg.transition_in.duration for seg in self.segments[1:])

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "created_at": self.created_at,
            "project": self.project,
            "music": self.music,
            "render": self.render,
            "plan": self.plan,
            "total_duration": round(self.total_duration, 3),
            "segment_count": len(self.segments),
            "transition_overlap": round(self.transition_overlap(), 3),
            "cuts": self.cut_times,
            "segments": [seg.to_dict() for seg in self.segments],
        }

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return target

    @staticmethod
    def load(path: str | Path) -> "Timeline":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return Timeline.from_dict(data)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Timeline":
        return Timeline(
            segments=[Segment.from_dict(s) for s in data.get("segments", [])],
            project=dict(data.get("project") or {}),
            music=dict(data.get("music") or {}),
            render=dict(data.get("render") or {}),
            plan=dict(data.get("plan") or {}),
            created_at=str(data.get("created_at", "")),
        )

    # -- validation --------------------------------------------------------- #
    def validate(self, asset_durations: dict[str, float] | None = None) -> list[str]:
        """Return a list of blocking problems (empty list = renderable)."""
        problems: list[str] = []
        if not self.segments:
            return ["timeline has no segments"]
        prev_end = -1.0
        for seg in self.segments:
            tag = f"segment {seg.index}"
            if seg.end <= seg.start:
                problems.append(f"{tag}: end ({seg.end}) <= start ({seg.start})")
            if seg.source_in < 0:
                problems.append(f"{tag}: negative source_in")
            if seg.source_out <= seg.source_in:
                problems.append(f"{tag}: source_out <= source_in")
            if seg.speed <= 0.05 or seg.speed > 8:
                problems.append(f"{tag}: implausible speed {seg.speed}")
            if seg.index and abs(seg.transition_in.duration) > seg.duration:
                problems.append(f"{tag}: transition longer than the segment")
            if prev_end >= 0:
                expected_end = seg.start + seg.transition_in.duration
                if abs(prev_end - expected_end) > 0.02:
                    problems.append(
                        f"{tag}: previous segment ends at {prev_end:.3f} but should end at "
                        f"{expected_end:.3f} (cut {seg.start:.3f} + transition "
                        f"{seg.transition_in.duration:.3f})"
                    )
            prev_end = seg.end
            for effect in seg.effects:
                try:
                    effects.validate(effect.name)
                except effects.EffectUnavailable as exc:
                    problems.append(f"{tag}: {exc}")
            if seg.transition_in.type != "cut":
                try:
                    effects.require_transition(seg.transition_in.type)
                except effects.EffectUnavailable as exc:
                    problems.append(f"{tag}: {exc}")
            if asset_durations is not None:
                source_len = asset_durations.get(seg.source)
                if source_len is not None and seg.source_out > source_len + 0.05:
                    problems.append(
                        f"{tag}: source_out {seg.source_out:.3f} exceeds {seg.source} "
                        f"length {source_len:.3f}"
                    )
        return problems

    def issues_are_fatal(self) -> bool:
        return bool(self.validate())

    # -- convenience -------------------------------------------------------- #
    def describe(self) -> str:
        lines = [f"Timeline — {len(self.segments)} segments, "
                 f"{self.total_duration:.2f}s, "
                 f"{self.project.get('width')}x{self.project.get('height')} @ "
                 f"{self.project.get('fps')} fps"]
        for seg in self.segments:
            fx = ", ".join(e.name for e in seg.effects) or "—"
            trans = seg.transition_in.type
            lines.append(
                f"  {seg.start:6.2f}–{seg.end:6.2f} ({seg.duration:4.2f}s) "
                f"{seg.label:<8} int {seg.intensity:4.2f}  {Path(seg.source).name} "
                f"[{seg.source_in:5.2f}–{seg.source_out:5.2f}] x{seg.speed:.2f} "
                f"| in:{trans} | {fx}"
            )
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Intensity curves
# --------------------------------------------------------------------------- #
def intensity_curve(position: float, mode: str = "arc", climax: float = 0.72,
                    hook: float = 0.06) -> float:
    """Normalised intensity (0..1) at ``position`` in [0, 1]."""
    p = max(0.0, min(1.0, position))
    if mode == "steady":
        return 0.55
    if mode == "wave":
        return 0.35 + 0.4 * (0.5 + 0.5 * math.sin(p * math.pi * 5.0))
    if mode == "rising":
        return 0.25 + 0.7 * p
    if mode == "front_loaded":
        return max(0.15, 1.0 - 0.85 * p)
    # default "arc": strong hook, dip, build, climax, release
    hook_peak = 0.82 * math.exp(-((p - hook) ** 2) / (2 * 0.045 ** 2))
    dip = -0.13 * math.exp(-((p - (hook + 0.18)) ** 2) / (2 * 0.06 ** 2))
    climb = 0.35 * max(0.0, min(1.0, (p - hook) / max(0.05, climax - hook)))
    peak = 0.95 * math.exp(-((p - climax) ** 2) / (2 * 0.07 ** 2))
    release = -0.35 * max(0.0, (p - climax) / max(0.05, 1 - climax))
    value = 0.26 + hook_peak + dip + climb + peak + release
    return max(0.14, min(1.0, value))


def _beat_grid(music: dict[str, Any], total: float) -> list[float]:
    beats = [float(b["time"]) for b in music.get("beats", []) if float(b["time"]) < total]
    if beats:
        return beats
    bpm = float(music.get("bpm") or 120.0)
    period = 60.0 / bpm
    return [round(i * period, 4) for i in range(int(total / period) + 1)]


def _beat_strength_map(music: dict[str, Any]) -> dict[float, float]:
    return {round(float(b["time"]), 3): float(b.get("strength", 0.5))
            for b in music.get("beats", [])}


# --------------------------------------------------------------------------- #
# Builder
# --------------------------------------------------------------------------- #
@dataclass
class ShotSource:
    """One usable window of footage for the timeline builder."""
    path: str
    duration: float
    motion: float = 0.3        # 0..1 observed motion energy
    luma: float = 110.0
    tags: list[str] = field(default_factory=list)
    in_point: float = 0.0      # absolute offset in the file where this window starts

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "ShotSource":
        return ShotSource(
            path=str(data["path"]),
            duration=float(data.get("duration", 0.0)),
            motion=float(data.get("motion", 0.3)),
            luma=float(data.get("luma", 110.0)),
            tags=list(data.get("tags") or []),
            in_point=float(data.get("in_point", 0.0)),
        )


def build(context: dict[str, Any]) -> Timeline:
    """Assemble an executable timeline from analysis, style and direction.

    ``context`` keys (all optional except ``sources``):

    ``sources``        list of :class:`ShotSource` / dicts
    ``music``          audio analysis dict (``duration``, ``beats``, ``bpm``, ``drops``)
    ``style``          style profile dict from the analyzer or a creator DNA file
    ``direction``      creative direction (grade, palette, text, labels, curve…)
    ``settings``       timeline/media settings from ``config/settings.yaml``
    ``target_duration``optional override
    """
    settings = context.get("settings") or {}
    tl_settings = settings.get("timeline", {}) if isinstance(settings, dict) else {}
    media_settings = settings.get("media", {}) if isinstance(settings, dict) else {}
    direction = dict(context.get("direction") or {})
    style = context.get("style") or {}
    music = dict(context.get("music") or {})

    sources = [_as_source(s) for s in context.get("sources", [])]
    sources = [s for s in sources if s.duration > 0.2]
    if not sources:
        raise ValueError("build() needs at least one source clip with duration > 0.2s")

    beat_period = 60.0 / float(music.get("bpm") or 120.0)
    music_duration = float(music.get("duration") or context.get("target_duration") or 12.0)
    target = float(context.get("target_duration") or direction.get("duration") or music_duration)
    target = max(2.0, min(target, music_duration if music_duration > 1 else target))
    fps = float(media_settings.get("fps", 30))
    width = int(media_settings.get("width", 1080))
    height = int(media_settings.get("height", 1920))
    pacing = direction.get("_pacing_target") or {}
    min_shot = float(pacing.get("min_shot") or tl_settings.get("min_shot_seconds", 0.22))
    max_shot = float(pacing.get("max_shot") or tl_settings.get("max_shot_seconds", 3.2))
    # never let one shot eat the edit: keep at least ~4 shots regardless of target
    max_shot = min(max_shot, max(min_shot * 1.5, target * 0.24))
    tolerance = float(tl_settings.get("beat_snap_tolerance", 0.06))
    curve_mode = str(direction.get("intensity_curve") or tl_settings.get("intensity_curve", "arc"))
    climax = float(direction.get("climax_position", tl_settings.get("climax_position", 0.72)))
    hook_seconds = float(direction.get("hook_seconds", tl_settings.get("hook_seconds", 2.0)))
    outro_seconds = float(direction.get("outro_seconds", tl_settings.get("outro_seconds", 1.6)))
    grade_name = str(direction.get("grade") or "cinematic")
    bundle_name = direction.get("effect_bundle")
    if not bundle_name:
        bundle_name = effects.auto_bundle(
            list((style.get("colour") or {}).get("labels") or []) + [grade_name])
    effect_bundle = effects.bundle(bundle_name) if bundle_name else {}
    grade_strength = float(direction.get("grade_strength", 0.85))
    shake_pref = float(direction.get("shake", (style.get("shake") or {}).get("mean") or 0.5))
    flash_pref = float(direction.get("flash_share",
                                    (style.get("transitions") or {}).get("flash_share") or 0.18))

    grid = _beat_grid(music, target + beat_period)
    strengths = _beat_strength_map(music)
    drops = [float(d.get("time", 0.0)) for d in music.get("drops", [])]

    # ---- 1. cut points on the musical grid -------------------------------- #
    cuts: list[float] = [0.0]
    index = 1
    while index < len(grid):
        position = grid[index] / target if target else 0.0
        intensity = intensity_curve(position, curve_mode, climax)
        desired = max_shot - (max_shot - min_shot) * intensity
        if cuts[-1] < hook_seconds and intensity > 0.55:
            desired = min(desired, hook_seconds / 2.0)
        if target - grid[index] < outro_seconds * 0.6:
            desired = max(desired, max_shot * 0.8)
        span = cuts[-1] + desired
        candidate = grid[index]
        while index + 1 < len(grid) and grid[index] < span - beat_period * 0.25:
            index += 1
            candidate = grid[index]
        if candidate - cuts[-1] < min_shot:
            index += 1
            continue
        if candidate >= target - min_shot * 1.5:
            break
        cuts.append(round(candidate, 4))
        index += 1
    cuts.append(round(target, 4))
    cuts = sorted(set(cuts))

    # ---- 2. snap cuts to beats when the grid is imperfect ------------------ #
    if grid:
        snapped = [cuts[0]]
        for time in cuts[1:-1]:
            nearest = min(grid, key=lambda g: abs(g - time))
            snapped.append(nearest if abs(nearest - time) <= tolerance else time)
        snapped.append(cuts[-1])
        cuts = sorted(set(snapped))

    # ---- 3. per-segment creative decisions (two passes) ------------------- #
    # pass A: creative intent per cut interval
    intents: list[dict[str, Any]] = []
    for i in range(len(cuts) - 1):
        start, cut_end = cuts[i], cuts[i + 1]
        position = start / target if target else 0.0
        intensity = intensity_curve(position, curve_mode, climax)
        is_hook = i <= 1 and start < max(hook_seconds, beat_period * 2)
        is_climax = abs(position - climax) <= max(0.07, 3.0 * beat_period / max(target, 1))
        is_outro = cut_end >= target - 0.05
        label = ("hook" if is_hook else "climax" if is_climax else
                 "outro" if is_outro else "build" if position < climax else "body")
        transition = _choose_transition(
            intensity=intensity, index=i, flash_pref=flash_pref, style=style,
            beat_period=beat_period, is_hook=is_hook,
        )
        intents.append({"start": start, "cut_end": cut_end, "intensity": intensity,
                        "label": label, "transition": transition})

    # pass B: geometry (a segment runs until the next cut *plus* its overlap)
    segments: list[Segment] = []
    used_recently: list[str] = []
    text_elements = list(direction.get("text") or [])
    for i, intent in enumerate(intents):
        start = intent["start"]
        next_transition = intents[i + 1]["transition"] if i + 1 < len(intents) else None
        overlap = next_transition.duration if next_transition else 0.0
        end = round(intent["cut_end"] + overlap, 4)
        duration = end - start
        intensity = float(intent["intensity"])
        label = str(intent["label"])
        transition = intent["transition"]
        at_drop = any(abs(start - d) < beat_period * 0.8 for d in drops)

        source = _pick_source(sources, intensity, used_recently)
        used_recently = (used_recently + [source.path])[-3:]

        # slow-motion stretch when the available window is too short for the beat
        speed = 1.0
        usable = max(0.15, source.duration)
        if duration > usable:
            speed = max(0.4, round(usable / duration, 3))
        window = min(usable, duration * speed)
        source_in = round(source.in_point + _window_offset(usable, window, i), 3)
        source_out = round(min(source.in_point + usable, source_in + window), 3)

        fx = _choose_effects(
            intensity=intensity, label=label, index=i, duration=duration,
            grade=grade_name, grade_strength=grade_strength,
            shake_pref=shake_pref, style=style, beat_period=beat_period,
            drop_times=drops, at_drop=at_drop, bundle=effect_bundle,
        )
        text = None
        if text_elements:
            # keep each title on the block it was written for: the hook title
            # belongs to the hook, the climax label to the climax
            wanted = {"hook": "hook title", "climax": "climax label"}.get(label)
            index = None
            if wanted:
                index = next((i for i, element in enumerate(text_elements)
                              if element.get("role") == wanted), None)
            if index is None and label in ("hook", "climax"):
                index = next((i for i, element in enumerate(text_elements)
                              if not element.get("role")), None)
            if index is not None:
                text = dict(text_elements.pop(index))
                # "at" arrives as an offset inside the block; a label written for
                # the whole edit can overshoot a short block, which would draw
                # nothing at all (end <= start), so keep it inside the block
                at = max(0.0, min(float(text.get("at", 0.15)),
                                  max(0.0, duration - 0.25)))
                text["at"] = round(at, 2)
                text["until"] = round(min(duration, max(
                    at + 0.25, float(text.get("until", min(duration, 2.2))))) , 2)

        segments.append(Segment(
            index=i, start=round(start, 3), end=end, source=source.path,
            source_in=source_in, source_out=source_out, speed=speed,
            intensity=round(intensity, 3), label=label, effects=fx,
            transition_in=transition if i else Transition(), text=text,
            energy=round(strengths.get(round(intent["cut_end"], 3), 0.5), 3),
            notes=_note_for(label, intensity, at_drop=at_drop),
        ))

    # a quoted phrase ("na parte do 'you my brother'") is placed where the user
    # asked, defaulting to the climax — lyrics are not detected, so the time is
    # always explicit or derived from the plan, never guessed from the words
    focus = direction.get("focus_text")
    if isinstance(focus, dict) and focus.get("text") and segments:
        place_at = focus.get("at")
        target_time = (float(place_at) if place_at is not None
                       else round(target * climax, 3))
        hold = max(0.2, float(focus.get("hold") or 2.2))
        end_time = target_time + hold
        span = [seg for seg in segments if seg.end > target_time and seg.start < end_time]
        if not span:
            span = [next((seg for seg in segments
                          if seg.start <= target_time < seg.end), segments[-1])]
        size_ratio = float(focus.get("size_ratio") or 0.075)
        # a fast cut does not mean the copy blinks: hold it across every block
        # the phrase covers, like a held title over a run of shots
        for seg in span:
            at = round(max(0.0, target_time - seg.start), 2)
            until = round(min(seg.duration, end_time - seg.start), 2)
            if until - at < 0.2:      # never a 1-frame flash of text
                at = round(min(at, max(0.0, seg.duration - 0.2)), 2)
                until = round(min(seg.duration, at + 0.2), 2)
            seg.text = {"text": str(focus["text"]), "at": at, "until": until,
                        "size_ratio": size_ratio, "role": "focus phrase"}

    project = {
        "title": direction.get("title") or context.get("title") or "EDIT GOD edit",
        "character": direction.get("character"),
        "style_mode": direction.get("style_mode", "style_match"),
        "grade": grade_name,
        "palette": direction.get("palette", []),
        "width": width,
        "height": height,
        "fps": fps,
        "aspect": f"{width}:{height}",
        "intensity_curve": curve_mode,
        "climax_position": climax,
        "hook_seconds": hook_seconds,
        "bpm": music.get("bpm"),
        "beat_period": round(beat_period, 4),
        "creators": direction.get("creators", []),
        "effect_bundle": effect_bundle.get("name") if effect_bundle else None,
    }
    render = {
        "video_codec": media_settings.get("video_codec", "libx264"),
        "crf": int(media_settings.get("crf", 18)),
        "preset": media_settings.get("preset", "medium"),
        "pix_fmt": media_settings.get("pix_fmt", "yuv420p"),
        "audio_codec": media_settings.get("audio_codec", "aac"),
        "audio_bitrate": media_settings.get("audio_bitrate", "192k"),
        "audio_sample_rate": int(media_settings.get("audio_sample_rate", 48000)),
        "fps": fps, "width": width, "height": height,
    }
    timeline = Timeline(
        segments=segments, project=project,
        music={k: v for k, v in music.items() if k in ("path", "bpm", "duration", "offset")},
        render=render, plan=direction,
        created_at=_now(),
    )
    return timeline


def _as_source(item: Any) -> ShotSource:
    if isinstance(item, ShotSource):
        return item
    return ShotSource.from_dict(item)


def _now() -> str:
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _window_offset(usable: float, window: float, seed: int) -> float:
    """Deterministic pseudo-random window start so takes differ."""
    slack = max(0.0, usable - window)
    if slack <= 0:
        return 0.0
    # golden-ratio low-discrepancy sequence: varied but reproducible
    frac = (seed * 0.6180339887498949) % 1.0
    return round(slack * frac, 3)


def _pick_source(sources: Sequence[ShotSource], intensity: float,
                 recent: Sequence[str]) -> ShotSource:
    """Prefer energetic footage at high intensity, avoid immediate repeats."""
    def score(source: ShotSource) -> float:
        energy_match = 1.0 - abs(source.motion - intensity)
        penalty = 0.55 if source.path in recent else 0.0
        return energy_match - penalty
    ranked = sorted(sources, key=score, reverse=True)
    return ranked[0]


def _choose_transition(intensity: float, index: int, flash_pref: float,
                       style: dict[str, Any], beat_period: float,
                       is_hook: bool) -> Transition:
    if index == 0:
        return Transition()
    blend_share = float((style.get("transitions") or {}).get("blend_share") or 0.0)
    if intensity >= 0.78 and flash_pref >= 0.12 and index % 2 == 0:
        return Transition("fadewhite", round(min(0.10, beat_period * 0.22), 3))
    if intensity >= 0.7 and blend_share >= 0.05:
        return Transition("hblur", round(min(0.12, beat_period * 0.25), 3))
    if intensity <= 0.35 and blend_share >= 0.2:
        return Transition("fade", round(min(0.25, beat_period * 0.45), 3))
    if is_hook:
        return Transition("cut")
    return Transition()


def _choose_effects(intensity: float, label: str, index: int, duration: float,
                    grade: str, grade_strength: float, shake_pref: float,
                    style: dict[str, Any], beat_period: float,
                    drop_times: Sequence[float], at_drop: bool,
                    bundle: dict[str, Any] | None = None) -> list[EffectSpec]:
    fx: list[EffectSpec] = []
    fx.append(EffectSpec("grade", {"name": grade,
                                   "strength": round(min(1.0, grade_strength *
                                                          (0.7 + 0.5 * intensity)), 3)}))
    labels = (style.get("colour") or {}).get("labels") or []
    if "dark" in labels or "desaturated" in labels:
        fx.append(EffectSpec("vignette", {}))
    if intensity >= 0.45:
        fx.append(EffectSpec("grain", {"scale": round(0.35 + 0.5 * intensity, 3)}))

    if intensity >= 0.55 and shake_pref >= 0.05:
        fx.append(EffectSpec("shake_impact", {"decay": round(6.0 + 4.0 * intensity, 2)}))
    elif intensity >= 0.3:
        fx.append(EffectSpec("shake_handheld", {}))

    if label == "climax" or at_drop:
        fx.append(EffectSpec("zoom_pulse", {"decay": 5.5}))
        if intensity >= 0.8:
            fx.append(EffectSpec("rgb_split", {"scale": round(intensity, 2)}))
    if label in ("build", "body") and intensity < 0.55:
        fx.append(EffectSpec("zoom_drift", {"amount": 0.10, "direction": "in"}))
    if label == "climax" and intensity >= 0.85:
        fx.append(EffectSpec("glow", {}))
    if label == "hook" and intensity >= 0.6:
        fx.append(EffectSpec("flash", {"duration": 0.06, "strength": 0.8}))
    if label == "outro":
        fx.append(EffectSpec("light_leak", {"hue": 20}))
    if label == "hook" and duration <= beat_period * 1.2:
        fx.append(EffectSpec("sharpen", {}))

    if bundle:
        as_dicts = [{"name": e.name, "params": dict(e.params)} for e in fx]
        merged = effects.apply_bundle(as_dicts, bundle)
        fx = [EffectSpec(name=item["name"], params=dict(item.get("params") or {}))
              for item in merged]
    return fx


def _note_for(label: str, intensity: float, at_drop: bool = False) -> str:
    if at_drop:
        return "musical drop — punch-in and split land together"
    return {
        "hook": "first impression: immediate motion, no dead air",
        "build": "tension step — let the camera drift carry the beat",
        "climax": "highest energy: stacked effects but readable framing",
        "body": "groove section — rhythm through cutting, not more effects",
        "outro": "release: soften and hand the viewer a last image",
    }.get(label, "") + f" (intensity {intensity:.2f})"


# --------------------------------------------------------------------------- #
# Editing operations (used by quality-control fixes and EXPERIMENTAL mode)
# --------------------------------------------------------------------------- #
def remove_effect(timeline: Timeline, effect_name: str, limit: int | None = None) -> int:
    removed = 0
    for seg in timeline.segments:
        kept = []
        for effect in seg.effects:
            if effect.name == effect_name and (limit is None or removed < limit):
                removed += 1
                continue
            kept.append(effect)
        seg.effects = kept
    return removed


def set_grade(timeline: Timeline, grade: str, strength: float = 0.85) -> None:
    for seg in timeline.segments:
        for effect in seg.effects:
            if effect.name == "grade":
                effect.params = {"name": grade, "strength": strength}
        if not any(e.name == "grade" for e in seg.effects):
            seg.effects.insert(0, EffectSpec("grade", {"name": grade, "strength": strength}))


def retime_to_beats(timeline: Timeline, beats: Iterable[float],
                    tolerance: float = 0.06) -> int:
    """Snap every internal cut to the nearest beat within tolerance."""
    grid = sorted(float(b) for b in beats)
    if not grid:
        return 0
    changed = 0
    for seg in timeline.segments[1:]:
        nearest = min(grid, key=lambda b: abs(b - seg.start))
        if 0 < abs(nearest - seg.start) <= tolerance:
            delta = nearest - seg.start
            seg.start = round(nearest, 4)
            seg.end = round(seg.end + delta, 4)
            changed += 1
    # keep continuity: each segment ends where the next one starts (+overlap)
    for prev, nxt in zip(timeline.segments, timeline.segments[1:]):
        prev.end = round(nxt.start + nxt.transition_in.duration, 4)
    return changed


def cap_flash_rate(timeline: Timeline, max_per_second: float = 3.0) -> int:
    """Drop transitions/effects that would exceed a safe flash rate."""
    window = 1.0
    kept = 0
    times: list[float] = []
    for seg in timeline.segments:
        is_flash = seg.transition_in.type in ("fadewhite", "flash")
        has_flash_effect = any(e.name == "flash" for e in seg.effects)
        if not (is_flash or has_flash_effect):
            continue
        recent = [t for t in times if abs(t - seg.start) < window]
        if len(recent) >= max_per_second:
            if is_flash:
                seg.transition_in = Transition()
            seg.effects = [e for e in seg.effects if e.name != "flash"]
            kept += 1
        else:
            times.append(seg.start)
    return kept
