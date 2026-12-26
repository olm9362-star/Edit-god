"""Creative Engine: the Edit Director's brain.

Turns inputs into a decision document (the *plan*) that the timeline builder
can execute:

    character brief + creator DNA + memory + music analysis + research
        → concept, mood, palette, arc, hook design, text, music choice
        → direction dict for :func:`core.timeline.build`

Precedence (lowest to highest): memory dials → creator DNA → character →
explicit overrides in the brief.  The plan records where every value came
from, so the user can argue with the reasoning instead of guessing.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from typing import Any, Sequence

from . import character as character_mod
from . import memory as memory_mod
from . import music as music_mod
from . import style_profile

MODES = ("analyst", "creator", "godmode", "experimental")
STYLE_MODES = ("style_match", "style_evolution", "style_fusion", "original")


def _clean(value: Any) -> Any:
    return value if value is not None else None


def _dedupe(values: Sequence[Any]) -> list[Any]:
    out: list[Any] = []
    for value in values or []:
        if value not in out:
            out.append(value)
    return out


def narrative_arc(duration: float, climax: float = 0.72, hook_seconds: float = 2.0,
                  has_drops: Sequence[float] | None = None) -> list[dict[str, Any]]:
    """Time-budgeted arc with explicit craft instructions per block."""
    beats: list[dict[str, Any]] = []
    hook_end = min(hook_seconds, duration * 0.25)
    build_end = duration * max(0.25, climax - 0.22)
    climax_start = build_end
    climax_end = min(duration - 0.2, duration * (climax + 0.16))
    outro_start = max(climax_end, duration - max(1.0, duration * 0.12))

    beats.append({
        "label": "hook", "start": 0.0, "end": round(hook_end, 3),
        "intent": "stop the scroll: motion in frame one, first cut under ~1.2s",
        "technique": "impact zoom + short shake on the first beat; no logo intro",
    })
    beats.append({
        "label": "setup", "start": round(hook_end, 3), "end": round(build_end, 3),
        "intent": "introduce the subject and the world with breathing room",
        "technique": "longer shots, slow drift, grade locked to the palette",
    })
    beats.append({
        "label": "build", "start": round(build_end, 3), "end": round(climax_start, 3),
        "intent": "raise tension: shorten shots, add motion blur, thin out flashes",
        "technique": "beat-matched cuts every 1–2 beats; directional shake",
    })
    beats.append({
        "label": "climax", "start": round(climax_start, 3), "end": round(climax_end, 3),
        "intent": "peak: the drop carries the biggest visual statement",
        "technique": "stack punch-in + RGB split + glow on the drop, keep framing readable",
    })
    beats.append({
        "label": "release", "start": round(climax_end, 3), "end": round(outro_start, 3),
        "intent": "let the viewer breathe before the last image",
        "technique": "one held frame, fades allowed, audio tail",
    })
    beats.append({
        "label": "outro", "start": round(outro_start, 3), "end": round(duration, 3),
        "intent": "end on a memorable frame, not a dead frame",
        "technique": "light leak or vignette; hold the final image for at least 0.5s",
    })
    if has_drops:
        for drop in has_drops:
            beats.append({
                "label": "drop", "start": round(float(drop), 3), "end": round(float(drop) + 0.5, 3),
                "intent": "musical drop — the visual must acknowledge it",
                "technique": "cut lands on the drop transient; zoom_pulse + rgb_split",
            })
    # drop markers are inserted after the main blocks: keep the arc chronological
    beats.sort(key=lambda beat: (beat["start"], beat["end"]))
    for beat in beats:
        beat["duration"] = round(max(0.0, beat["end"] - beat["start"]), 3)
    return [b for b in beats if b["duration"] > 0.05]


def hook_design(character: character_mod.Character, intensity_target: float,
                first_source_hint: str | None = None) -> dict[str, Any]:
    """Concrete plan for the first ~2 seconds."""
    return {
        "first_frame": "start mid-action — no fade-in, no title card before motion",
        "cut_timing": "first cut on beat 1 or 2, never later than 1.2s",
        "technique": "impact zoom with a short decaying shake; hard flash only if the "
                     "music has a transient on beat 1",
        "text": f"optional 2–4 word caption tied to '{character.name}' lands after the "
                "first visual change, not on frame one",
        "avoid": ["slow logo intro", "dialogue before motion", "static establishing shot"],
        "intensity_target": round(min(1.0, max(0.35, intensity_target)), 3),
        "source_hint": first_source_hint,
    }


def text_elements(character: character_mod.Character, duration: float,
                  include_cta: bool = False) -> list[dict[str, Any]]:
    """Short, legible typography beats (not lyric dumps)."""
    name = character.name.upper()
    lines = [
        {"text": name, "at": 0.45, "until": min(duration, 2.2), "size_ratio": 0.085,
         "role": "hook title"},
        {"text": character.mood[0].upper() if character.mood else "GODMODE",
         "at": max(0.6, duration * 0.62), "until": min(duration, duration * 0.62 + 1.6),
         "size_ratio": 0.06, "role": "climax label"},
    ]
    if include_cta is False:
        lines = lines[:2]
    return lines


def compose(brief: dict[str, Any], character: character_mod.Character | None = None,
            profiles: Sequence[dict[str, Any]] | None = None,
            memory: memory_mod.Memory | None = None,
            music_candidates: Sequence[music_mod.Candidate] | None = None,
            music_analysis: dict[str, Any] | None = None,
            research: dict[str, Any] | None = None,
            session_seed: str | None = None) -> dict[str, Any]:
    """Build the creative plan (no rendering, no fabrication)."""
    character = character or character_mod.derive(
        str(brief.get("character") or brief.get("name") or "subject"),
        brief.get("traits") or [], brief=brief.get("character_brief", ""),
        angle=brief.get("angle", ""))
    profiles = list(profiles or [])
    style_mode = str(brief.get("style_mode") or "style_match")
    if style_mode not in STYLE_MODES:
        raise ValueError(f"style_mode must be one of {', '.join(STYLE_MODES)}")
    if style_mode == "style_fusion":
        profiles = profiles[:3] or profiles
    rng = random.Random(session_seed or brief.get("title") or character.name)

    # ---- duration + music -------------------------------------------------- #
    requested_duration = float(brief.get("duration")
                               or (music_analysis or {}).get("duration") or 18.0)
    duration = max(2.5, min(requested_duration, 90.0))
    duration_note = None
    if abs(duration - requested_duration) > 0.05:
        # never silently change what the user asked for
        duration_note = (f"requested {round(requested_duration, 2)}s was adjusted to "
                         f"{round(duration, 2)}s (allowed range 2.5–90s for a hook plus arc)")
    chosen_music = None
    music_notes: list[str] = []
    if music_candidates:
        ranked = music_mod.rank(
            list(music_candidates),
            target_bpm=brief.get("target_bpm") or (music_analysis or {}).get("bpm"),
            target_duration=duration,
            target_energy=character.music_energy,
        )
        pick = music_mod.plateau(ranked)
        chosen_music = pick
        music_notes = [pick["note"]]
    elif music_analysis:
        music_notes.append("using the analysis of the reference/provided audio")

    # ---- direction merge --------------------------------------------------- #
    style_direction = style_profile.to_direction(profiles, mode=style_mode) if profiles else {}
    char_direction = character_mod.to_direction(character)
    mem_direction = memory.to_direction_overrides() if memory else {}

    direction: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for layer_name, layer in (("memory", mem_direction), ("style", style_direction),
                              ("character", char_direction)):
        for key, value in layer.items():
            if value in (None, [], {}, ""):
                continue
            direction[key] = value
            sources[key] = layer_name
    # explicit brief wins
    for key in ("grade", "palette", "shake", "flash_share", "climax_position",
                "hook_seconds", "intensity_curve", "duration", "target_bpm", "title"):
        if brief.get(key) is not None:
            direction[key] = brief[key]
            sources[key] = "brief"

    palette = _dedupe(list(direction.get("palette") or []) + list(character.palette))
    direction["palette"] = palette[:6]
    direction.update({
        "character": character.name,
        "style_mode": style_mode,
        "creators": [p.get("creator") or p.get("name") for p in profiles],
        "title": brief.get("title") or f"{character.name} — {style_mode.replace('_', ' ')}",
        "grade": direction.get("grade") or character.grade or "cinematic",
        "palette": direction.get("palette") or character.palette,
        "duration": duration,
        "text": text_elements(character, duration, include_cta=bool(brief.get("cta"))),
    })
    if "shake" not in direction:
        direction["shake"] = round(min(1.0, character.motion * 0.9), 3)
    pacing = style_direction.get("_pacing_target")
    if pacing:
        direction["_pacing_target"] = pacing
    if brief.get("character_effects"):
        direction["character_effects"] = brief["character_effects"]

    # ---- concept ----------------------------------------------------------- #
    mood = ", ".join(character.mood[:3]) or "focused"
    grade = direction["grade"]
    arc = narrative_arc(duration,
                        climax=float(direction.get("climax_position", 0.72)),
                        hook_seconds=float(direction.get("hook_seconds", 2.0)),
                        has_drops=(music_analysis or {}).get("drops", []))
    concept = (
        f"A {style_mode.replace('_', ' ')} edit of {character.name}: {mood} framing, "
        f"{grade} grade, rhythm driven by "
        f"{(music_analysis or {}).get('bpm') or 'the supplied beat'} BPM; the cut builds "
        f"from a sub-second hook to a peak at "
        f"{int(round(float(direction.get('climax_position', 0.72)) * 100))}% and releases "
        f"into one held final image."
    )
    plan = {
        "schema": "editgod.plan.v1",
        "title": direction["title"],
        "concept": concept,
        "style_mode": style_mode,
        "mode": brief.get("mode", "creator"),
        "character": character.to_dict(),
        "creators": direction.get("creators") or [],
        "profiles_used": [
            {"id": p.get("id"), "name": p.get("name"), "verified": p.get("verified")}
            for p in profiles
        ],
        "duration": round(duration, 3),
        "duration_note": duration_note,
        "mood": character.mood,
        "palette": _dedupe(direction["palette"])[:6],
        "grade": grade,
        "arc": arc,
        "hook": hook_design(character, float(direction.get("shake", 0.4) or 0.4)),
        "music": {
            "choice": chosen_music,
            "analysis": {
                "bpm": (music_analysis or {}).get("bpm"),
                "drops": (music_analysis or {}).get("drops", []),
                "sections": (music_analysis or {}).get("sections", []),
                "method": (music_analysis or {}).get("method"),
            },
            "notes": music_notes,
        },
        "research": research or {"findings": 0},
        "direction": direction,
        "direction_sources": sources,
        "risks": _risks(character, direction, profiles,
                        extra=[duration_note] if duration_note else []),
        "provenance": {
            "memory_used": bool(memory),
            "profiles": [p.get("id") for p in profiles],
            "character_facts": character.facts,
            "character_confidence": character.confidence,
        },
        "seed": session_seed,
        "random_note": ("tie-breaks are seeded from the project name so a re-run reproduces "
                        "the same creative choices"),
    }
    _ = rng
    return plan


def _risks(character: character_mod.Character, direction: dict[str, Any],
           profiles: Sequence[dict[str, Any]], extra: Sequence[str] = ()) -> list[str]:
    risks: list[str] = list(extra)
    if not character.verified and not character.facts:
        risks.append("character facts are unverified — the visual read is an interpretation")
    if not profiles:
        risks.append("no creator DNA profile supplied: direction is generic, not style-matched")
    else:
        unverified = [p.get("name") for p in profiles if not p.get("verified")]
        if unverified:
            risks.append("profiles used without measurement evidence: "
                         + ", ".join(str(u) for u in unverified))
    if float(direction.get("flash_share") or 0) > 0.3:
        risks.append("high flash density: check photosensitivity safety before publishing")
    if not direction.get("palette"):
        risks.append("palette not defined — grade may drift between shots")
    return risks


def plan_markdown(plan: dict[str, Any]) -> str:
    lines = [f"# {plan['title']}", "", f"_{plan['concept']}_", ""]
    lines += ["## Snapshot", "",
              f"- Character: **{plan['character']['name']}** "
              f"(confidence {plan['character']['confidence']})",
              f"- Style mode: `{plan['style_mode']}` using "
              f"{', '.join(str(c) for c in plan['creators']) or 'no creator profile'}",
              f"- Grade: `{plan['grade']}` · Palette: {', '.join(plan['palette']) or '—'}",
              f"- Duration: {plan['duration']} s", ""]
    lines += ["## Narrative arc", "", "| Block | Start | End | Intent | Technique |",
              "| --- | --- | --- | --- | --- |"]
    for block in plan["arc"]:
        lines.append(f"| {block['label']} | {block['start']} | {block['end']} | "
                     f"{block['intent']} | {block['technique']} |")
    lines += ["", "## Hook", ""]
    for key, value in plan["hook"].items():
        if isinstance(value, list):
            value = ", ".join(value)
        lines.append(f"- {key}: {value}")
    lines += ["", "## Music", ""]
    choice = plan["music"]["choice"] or {}
    recommended = choice.get("recommended")
    if recommended:
        lines.append(f"- Pick: **{recommended['title']}**"
                     f"{' — ' + recommended['artist'] if recommended.get('artist') else ''}"
                     f" (score {recommended['score']})")
        for reason in recommended.get("reasons", []):
            lines.append(f"  - {reason}")
        for warning in recommended.get("warnings", []):
            lines.append(f"  - ⚠ {warning}")
    else:
        lines.append("- No ranked candidates; supply audio files to measure.")
    analysis = plan["music"]["analysis"]
    if analysis.get("bpm"):
        lines.append(f"- Reference audio: {analysis['bpm']} BPM via `{analysis.get('method')}`")
    lines += ["", "## Risks", ""]
    lines += [f"- {risk}" for risk in plan.get("risks", [])] or ["- none identified"]
    lines += ["", "## Where the direction came from", ""]
    for key, origin in plan.get("direction_sources", {}).items():
        lines.append(f"- `{key}` ← {origin}")
    return "\n".join(lines)


def save_plan(plan: dict[str, Any], out_dir: str) -> tuple[str, str]:
    import pathlib
    folder = pathlib.Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    json_path = folder / "plan.json"
    md_path = folder / "plan.md"
    json_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(plan_markdown(plan), encoding="utf-8")
    return str(json_path), str(md_path)
