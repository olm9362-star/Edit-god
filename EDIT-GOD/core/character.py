"""Character Intelligence: turn a subject into visual direction.

Two hard rules
--------------
1. **Facts need sources.**  A character profile stores facts as
   ``{"fact": ..., "source": ..., "confidence": ...}``.  Facts supplied by the
   user are marked ``user_provided``; facts from a consulted page carry its URL;
   nothing else is allowed to look like knowledge.
2. **Direction is derived, not remembered.**  Palette, motion and effect
   emphasis come from a transparent rule table applied to traits.  The profile
   records *why* each decision was made, so a review can disagree with it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "editgod.character.v1"

# trait keyword -> visual consequences (all optional)
TRAIT_RULES: dict[str, dict[str, Any]] = {
    "dark": {"grade": "dark", "palette": ["#0b0f14", "#1c2530", "#6b1d24"],
             "motion": 0.6, "effects": ["grain", "vignette", "shake_impact"],
             "mood": ["tense", "heavy"]},
    "sombrio": {"grade": "dark", "palette": ["#0b0f14", "#1c2530", "#6b1d24"],
                "motion": 0.6, "effects": ["grain", "vignette"],
                "mood": ["tense", "heavy"]},
    "brutal": {"grade": "high_contrast", "palette": ["#120a0a", "#8a1414", "#f0d8b0"],
               "motion": 0.85, "effects": ["shake_impact", "flash", "sharpen"],
               "mood": ["aggressive"]},
    "cold": {"grade": "cold", "palette": ["#08131c", "#12324a", "#9fd0e8"],
             "motion": 0.35, "effects": ["vignette", "soft_focus"],
             "mood": ["distant", "clinical"]},
    "energy": {"grade": "neon", "palette": ["#0a1030", "#2f6bff", "#ffe066"],
               "motion": 0.9, "effects": ["zoom_pulse", "motion_blur", "glow"],
               "mood": ["explosive"]},
    "energia": {"grade": "neon", "palette": ["#0a1030", "#2f6bff", "#ffe066"],
                "motion": 0.9, "effects": ["zoom_pulse", "motion_blur", "glow"],
                "mood": ["explosive"]},
    "speed": {"grade": "neon", "palette": ["#07121f", "#27c2ff", "#ffffff"],
              "motion": 0.95, "effects": ["whip_pan", "afterimage", "shake_directional"],
              "mood": ["kinetic"]},
    "velocidade": {"grade": "neon", "palette": ["#07121f", "#27c2ff", "#ffffff"],
                   "motion": 0.95, "effects": ["whip_pan", "afterimage"],
                   "mood": ["kinetic"]},
    "space": {"grade": "cold", "palette": ["#050b1a", "#1b3f8b", "#8fd3ff"],
              "motion": 0.5, "effects": ["rgb_split", "zoom_drift", "glow"],
              "mood": ["vast", "otherworldly"]},
    "distortion": {"grade": "neon", "palette": ["#1a0033", "#7b2bff", "#00e5ff"],
                   "motion": 0.7, "effects": ["rgb_split", "glitch", "chromatic"],
                   "mood": ["unstable"]},
    "dourado": {"grade": "warm", "palette": ["#1a1206", "#c8a24a", "#fff3cf"],
                "motion": 0.55, "effects": ["glow", "light_leak", "grain"],
                "mood": ["regal", "dramatic"]},
    "gold": {"grade": "warm", "palette": ["#1a1206", "#c8a24a", "#fff3cf"],
             "motion": 0.55, "effects": ["glow", "light_leak"],
             "mood": ["regal", "dramatic"]},
    "dramatic": {"grade": "high_contrast", "palette": ["#0d0d12", "#8f1d2c", "#f2e5c8"],
                 "motion": 0.6, "effects": ["flash", "zoom_pulse", "shake_impact"],
                 "mood": ["operatic"]},
    "calm": {"grade": "cinematic", "palette": ["#0e1a1c", "#2e6f6a", "#e8f0e8"],
             "motion": 0.25, "effects": ["zoom_drift", "soft_focus"],
             "mood": ["still"]},
    "horror": {"grade": "desaturated", "palette": ["#08080a", "#2a2a30", "#7a1a1a"],
               "motion": 0.45, "effects": ["grain", "vignette", "shake_handheld"],
               "mood": ["dread"]},
    "anime": {"grade": "anime", "palette": ["#101826", "#3b7dd8", "#ffd166"],
              "motion": 0.75, "effects": ["zoom_pulse", "rgb_split", "light_leak"],
              "mood": ["stylised"]},
    "mystery": {"grade": "dark", "palette": ["#0a0d14", "#26364d", "#b8c7d9"],
                "motion": 0.4, "effects": ["grain", "vignette", "soft_focus"],
                "mood": ["enigmatic"]},
    "hero": {"grade": "cinematic", "palette": ["#0b1320", "#2b6cb0", "#f2c14e"],
             "motion": 0.7, "effects": ["shake_impact", "glow", "zoom_pulse"],
             "mood": ["determined"]},
    "villain": {"grade": "dark", "palette": ["#0b0810", "#4a121f", "#c9a227"],
                "motion": 0.65, "effects": ["flash", "rgb_split", "grain"],
                "mood": ["menacing"]},
}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "character"


@dataclass
class Character:
    name: str
    brief: str = ""
    traits: list[str] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)
    palette: list[str] = field(default_factory=list)
    grade: str | None = None
    motion: float = 0.5
    effects: list[str] = field(default_factory=list)
    mood: list[str] = field(default_factory=list)
    symbols: list[str] = field(default_factory=list)
    music_energy: float = 0.6
    angle: str = ""
    reasoning: list[str] = field(default_factory=list)
    confidence: float = 0.4
    verified: bool = False

    @property
    def id(self) -> str:
        return _slug(self.name)

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "id": self.id, "name": self.name, "brief": self.brief,
                "traits": self.traits, "facts": self.facts, "palette": self.palette,
                "grade": self.grade, "motion": round(self.motion, 3),
                "effects": self.effects, "mood": self.mood, "symbols": self.symbols,
                "music_energy": round(self.music_energy, 3), "angle": self.angle,
                "reasoning": self.reasoning, "confidence": round(self.confidence, 3),
                "verified": self.verified}

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Character":
        return Character(
            name=str(data.get("name", "unnamed")),
            brief=str(data.get("brief", "")),
            traits=list(data.get("traits") or []),
            facts=list(data.get("facts") or []),
            palette=list(data.get("palette") or []),
            grade=data.get("grade"),
            motion=float(data.get("motion", 0.5)),
            effects=list(data.get("effects") or []),
            mood=list(data.get("mood") or []),
            symbols=list(data.get("symbols") or []),
            music_energy=float(data.get("music_energy", 0.6)),
            angle=str(data.get("angle", "")),
            reasoning=list(data.get("reasoning") or []),
            confidence=float(data.get("confidence", 0.4)),
            verified=bool(data.get("verified", False)),
        )


def derive(name: str, traits: Iterable[str], facts: Iterable[dict[str, Any]] | None = None,
           brief: str = "", angle: str = "") -> Character:
    """Build a character profile from traits using the rule table."""
    trait_list = [t.strip().lower() for t in traits if str(t).strip()]
    profile = Character(name=name, brief=brief, traits=trait_list,
                        facts=list(facts or []), angle=angle)
    matched: list[str] = []
    for trait in trait_list:
        for keyword, rule in TRAIT_RULES.items():
            if keyword in trait or trait in keyword:
                matched.append(keyword)
                if not profile.grade:
                    profile.grade = rule.get("grade")
                for hex_code in rule.get("palette", []):
                    if hex_code not in profile.palette:
                        profile.palette.append(hex_code)
                for effect in rule.get("effects", []):
                    if effect not in profile.effects:
                        profile.effects.append(effect)
                for mood in rule.get("mood", []):
                    if mood not in profile.mood:
                        profile.mood.append(mood)
                profile.motion = round((profile.motion + float(rule.get("motion", 0.5))) / 2, 3)
                profile.reasoning.append(
                    f"trait '{trait}' → grade {rule.get('grade')}, motion "
                    f"{rule.get('motion')}, effects {', '.join(rule.get('effects', []))}"
                )
    if matched:
        profile.confidence = round(min(0.85, 0.35 + 0.12 * len(set(matched))), 3)
    else:
        profile.reasoning.append(
            "no matching trait rule: keeping a neutral cinematic direction and asking for a "
            "short brief instead of inventing character details"
        )
    if facts:
        sourced = sum(1 for f in facts if f.get("source"))
        profile.verified = bool(facts) and sourced == len(list(facts))
        profile.confidence = round(min(0.95, profile.confidence + 0.1 * sourced), 3)
    if not profile.grade:
        profile.grade = "cinematic"
    if not profile.palette:
        profile.palette = ["#0b1320", "#2b6cb0", "#f2c14e"]
    if not profile.effects:
        profile.effects = ["shake_impact", "zoom_drift"]
    if not profile.mood:
        profile.mood = ["focused"]
    profile.music_energy = round(min(1.0, 0.35 + 0.65 * profile.motion), 3)
    return profile


def from_brief(brief: dict[str, Any]) -> Character:
    """Accept a user-written brief: name, traits, facts, symbols, angle."""
    name = str(brief.get("name") or brief.get("character") or "unnamed").strip()
    traits = brief.get("traits") or brief.get("keywords") or []
    if isinstance(traits, str):
        traits = [t.strip() for t in re.split(r"[,;/]", traits) if t.strip()]
    profile = derive(name, traits, facts=brief.get("facts"), brief=str(brief.get("brief", "")),
                     angle=str(brief.get("angle", "")))
    for key in ("palette", "symbols"):
        values = brief.get(key)
        if values:
            setattr(profile, key, list(values))
    if brief.get("grade"):
        profile.grade = str(brief["grade"])
    if brief.get("motion") is not None:
        profile.motion = float(brief["motion"])
    return profile


def add_fact(profile: Character, fact: str, source: str, confidence: str = "reported") -> None:
    """Attach a factual claim with its source (never leave it unattributed)."""
    if confidence not in ("verified", "reported", "user_provided", "unverified"):
        raise ValueError("confidence must be verified/reported/user_provided/unverified")
    if not source:
        raise ValueError("a fact without a source is not stored")
    profile.facts.append({"fact": fact, "source": source, "confidence": confidence})
    profile.verified = profile.verified and confidence in ("verified", "user_provided")


def to_direction(profile: Character, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Character → timeline direction overrides."""
    direction = {
        "character": profile.name,
        "grade": profile.grade or "cinematic",
        "palette": profile.palette,
        "shake": round(min(1.0, profile.motion * 0.9), 3),
        "theme": {"mood": profile.mood, "symbols": profile.symbols,
                  "traits": profile.traits, "angle": profile.angle},
        "_character_effects": profile.effects,
        "_music_energy": profile.music_energy,
    }
    direction.update({k: v for k, v in (overrides or {}).items() if v is not None})
    return direction


def save(profile: Character, directory: str | Path) -> Path:
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{profile.id}.json"
    target.write_text(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False),
                      encoding="utf-8")
    return target


def load(path: str | Path) -> Character:
    return Character.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def load_all(directory: str | Path) -> list[Character]:
    folder = Path(directory)
    if not folder.exists():
        return []
    out = []
    for file in sorted(folder.glob("*.json")):
        if file.name.startswith("_"):
            continue
        try:
            out.append(load(file))
        except (json.JSONDecodeError, KeyError):
            continue
    return out


def find(directory: str | Path, name: str) -> Character | None:
    needle = _slug(name)
    for profile in load_all(directory):
        if profile.id == needle or needle in _slug(profile.name):
            return profile
    return None
