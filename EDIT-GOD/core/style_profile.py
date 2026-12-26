"""Creator DNA: turn measured technique statistics into reusable profiles.

A profile is *evidence*, not folklore.  Numbers come from
:mod:`core.analysis` (real frame measurements); anything the agent cannot
measure is stored as ``null`` with a note, and every profile carries
provenance so a later run can tell *what was analysed, when, and with which
method*.

Four usage modes from the skill contract are supported here:

* ``style_match``  – reproduce a profile's measured grammar
* ``style_evolution`` – start from a profile and push it (see :func:`evolve`)
* ``style_fusion`` – blend two or more profiles (see :func:`fuse`)
* ``original``     – a profile built from the user's own measurements
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path
from typing import Any, Iterable, Sequence

SCHEMA = "editgod.creator_dna.v1"

NUMERIC_FIELDS: dict[str, tuple[str, ...]] = {
    "pacing": ("cuts_per_second", "median_shot", "shortest_shot", "longest_shot"),
    "shake": ("mean", "max", "shots_with_shake"),
    "flashes": ("per_minute", "count", "share_of_cuts"),
    "colour": ("mean_luma", "mean_saturation", "warmth"),
    "camera": ("whip_shots", "speed_ramp_shots"),
    "music": ("bpm", "bpm_confidence", "drop_count"),
    "sync": ("on_beat_ratio", "median_abs_offset"),
}
SHARE_FIELDS = ("hard_cut_share", "flash_share", "blend_share", "spike_share")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "profile"


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- #
# Creation
# --------------------------------------------------------------------------- #
def new(name: str, creator: str | None = None, notes: str = "",
        references: Sequence[dict[str, Any]] | None = None) -> dict[str, Any]:
    """An empty, schema-valid profile shell."""
    return {
        "schema": SCHEMA,
        "id": _slug(creator or name),
        "name": name,
        "creator": creator,
        "notes": notes,
        "created_at": _now(),
        "updated_at": _now(),
        "verified": False,
        "references": list(references or []),
        "pacing": {},
        "shake": {},
        "flashes": {},
        "transitions": {},
        "colour": {"labels": [], "palette": []},
        "camera": {},
        "music": {},
        "sync": {},
        "structure": {},
        "signature": [],
        "provenance": {"sources": [], "methods": [], "limitations": []},
    }


def from_analysis(report: dict[str, Any], name: str, creator: str | None = None,
                  mode: str = "measured", notes: str = "") -> dict[str, Any]:
    """Build a profile from an analyzer report."""
    stats = report.get("style_profile") or {}
    profile = new(name=name, creator=creator, notes=notes)
    profile["verified"] = mode == "measured"
    profile["pacing"] = dict(stats.get("pacing") or {})
    profile["shake"] = dict(stats.get("shake") or {})
    profile["flashes"] = dict(stats.get("flashes") or {})
    profile["transitions"] = dict(stats.get("transitions") or {})
    colour = dict(stats.get("colour") or {})
    profile["colour"] = {
        "labels": list(colour.get("labels") or []),
        "mean_luma": colour.get("mean_luma"),
        "mean_saturation": colour.get("mean_saturation"),
        "warmth": colour.get("warmth"),
        "palette": list(colour.get("palette") or []),
    }
    profile["camera"] = dict(stats.get("camera") or {})
    profile["music"] = {k: v for k, v in (stats.get("music") or {}).items()
                        if k != "sections"}
    profile["sync"] = dict(stats.get("sync") or {})
    media = report.get("media", {})
    profile["references"] = [{
        "kind": "video",
        "path": media.get("path"),
        "duration": report.get("sampling", {}).get("duration"),
        "analyzed_at": report.get("generated_at"),
        "method": "editgod analyzer",
        "report": report.get("artifacts", {}).get("analysis_json"),
    }]
    profile["structure"] = _infer_structure(report)
    profile["signature"] = _signature(profile)
    profile["provenance"] = {
        "sources": [str(media.get("path"))],
        "methods": [report.get("shots", {}).get("method") or "pixel+histogram",
                    (report.get("techniques", {}).get("camera") or {}).get("method", "")],
        "limitations": list(report.get("limitations") or []),
    }
    profile["updated_at"] = _now()
    return profile


def _infer_structure(report: dict[str, Any]) -> dict[str, Any]:
    """Describe how the reference is laid out in time (intro/build/climax)."""
    shots = report.get("shots", {}).get("shots") or []
    duration = report.get("sampling", {}).get("duration") or 0.0
    if not shots or not duration:
        return {}
    buckets = {"intro": [], "build": [], "climax": [], "outro": []}
    for shot in shots:
        position = (shot["start"] / duration) if duration else 0.0
        if position < 0.12:
            buckets["intro"].append(shot["duration"])
        elif position < 0.6:
            buckets["build"].append(shot["duration"])
        elif position < 0.88:
            buckets["climax"].append(shot["duration"])
        else:
            buckets["outro"].append(shot["duration"])

    def _avg(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 3) if values else None

    return {key: {"avg_shot": _avg(values), "count": len(values)}
            for key, values in buckets.items()}


def _signature(profile: dict[str, Any]) -> list[str]:
    """Readable, technique-level descriptors (the 'recognisable' part)."""
    out: list[str] = []
    pacing = profile.get("pacing") or {}
    cps = pacing.get("cuts_per_second")
    if cps is not None:
        out.append(f"{cps} cuts/s → {pacing.get('label', 'unknown')} pacing")
    shake = (profile.get("shake") or {}).get("mean")
    if shake is not None:
        level = "heavy" if shake > 0.45 else "moderate" if shake > 0.18 else "light"
        out.append(f"{level} camera shake (mean {shake})")
    flash = (profile.get("flashes") or {}).get("per_minute")
    if flash is not None:
        out.append(f"{flash} flashes/min")
    labels = (profile.get("colour") or {}).get("labels") or []
    if labels:
        out.append("colour: " + ", ".join(labels))
    transitions = profile.get("transitions") or {}
    if transitions:
        dominant = max(transitions.items(), key=lambda kv: kv[1] or 0)
        out.append(f"dominant transition: {dominant[0].replace('_share', '')}")
    if (profile.get("camera") or {}).get("whip_shots"):
        out.append(f"{(profile['camera'])['whip_shots']} whip-pan shots")
    sync = (profile.get("sync") or {}).get("on_beat_ratio")
    if sync is not None:
        out.append(f"{round(float(sync) * 100)}% of cuts on beat")
    return out


# --------------------------------------------------------------------------- #
# Blending / evolving
# --------------------------------------------------------------------------- #
def _blend_value(a: Any, b: Any, weight: float) -> Any:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return round(a * (1 - weight) + b * weight, 4)
    return a if a is not None else b


def fuse(profiles: Sequence[dict[str, Any]], name: str,
         weights: Sequence[float] | None = None) -> dict[str, Any]:
    """Style fusion: weighted blend of two or more measured profiles."""
    if len(profiles) < 2:
        raise ValueError("fuse() needs at least two profiles")
    weights = list(weights or [1.0] * len(profiles))
    total = sum(weights) or 1.0
    weights = [w / total for w in weights]
    fused = new(name=name, creator=None,
                notes="fusion of: " + ", ".join(p.get("name", "?") for p in profiles))
    fused["verified"] = all(bool(p.get("verified")) for p in profiles)
    for section, fields in NUMERIC_FIELDS.items():
        target = fused.setdefault(section, {})
        for field in fields:
            values = [(p.get(section) or {}).get(field) for p in profiles]
            pairs = [(v, w) for v, w in zip(values, weights) if isinstance(v, (int, float))]
            if pairs:
                weight_sum = sum(w for _, w in pairs)
                target[field] = round(sum(v * w for v, w in pairs) / weight_sum, 4)
    merged_labels: list[str] = []
    palette: list[str] = []
    for profile in profiles:
        colour = profile.get("colour") or {}
        for label in colour.get("labels") or []:
            if label not in merged_labels:
                merged_labels.append(label)
        for hex_code in colour.get("palette") or []:
            if hex_code not in palette:
                palette.append(hex_code)
    fused["colour"]["labels"] = merged_labels
    fused["colour"]["palette"] = palette[:8]
    transitions: dict[str, float] = {}
    for profile in profiles:
        for key, value in (profile.get("transitions") or {}).items():
            if isinstance(value, (int, float)):
                transitions[key] = round(transitions.get(key, 0.0) + value / len(profiles), 4)
    fused["transitions"] = transitions
    fused["camera"] = {k: max((p.get("camera") or {}).get(k) or 0 for p in profiles)
                       for k in ("whip_shots", "speed_ramp_shots")}
    fused["music"] = {}
    fused["sync"] = {}
    fused["signature"] = _signature(fused)
    fused["provenance"] = {
        "sources": [s for p in profiles for s in (p.get("provenance") or {}).get("sources", [])],
        "methods": sorted({m for p in profiles
                           for m in (p.get("provenance") or {}).get("methods", []) if m}),
        "limitations": sorted({l for p in profiles
                               for l in (p.get("provenance") or {}).get("limitations", [])}),
        "fusion": [{"profile": p.get("id"), "weight": w} for p, w in zip(profiles, weights)],
    }
    fused["updated_at"] = _now()
    return fused


def evolve(profile: dict[str, Any], name: str | None = None,
           more: dict[str, Any] | None = None) -> dict[str, Any]:
    """Style evolution: keep the grammar, push specific dimensions."""
    evolved = json.loads(json.dumps(profile))
    evolved["id"] = _slug(name or f"{profile.get('id', 'profile')}-evolved")
    evolved["name"] = name or f"{profile.get('name', 'profile')} (evolved)"
    evolved["verified"] = bool(profile.get("verified"))
    evolved.setdefault("notes", "")
    evolved["notes"] = (evolved["notes"] + " | evolved").strip(" |")
    adjustments = dict(more or {})
    for section, fields in NUMERIC_FIELDS.items():
        for field, factor in (adjustments.get(section) or {}).items():
            current = (evolved.get(section) or {}).get(field)
            if isinstance(current, (int, float)) and isinstance(factor, (int, float)):
                evolved.setdefault(section, {})[field] = round(current * float(factor), 4)
    if adjustments.get("colour_labels"):
        labels = list((evolved.get("colour") or {}).get("labels") or [])
        for label in adjustments["colour_labels"]:
            if label not in labels:
                labels.append(label)
        evolved["colour"]["labels"] = labels
    evolved["signature"] = _signature(evolved)
    evolved["updated_at"] = _now()
    provenance = evolved.setdefault("provenance", {})
    provenance.setdefault("evolved_from", profile.get("id"))
    provenance["adjustments"] = adjustments
    return evolved


# --------------------------------------------------------------------------- #
# Direction mapping
# --------------------------------------------------------------------------- #
GRADE_CANDIDATES: dict[str, dict[str, float]] = {
    # grade -> ideal (luma 0-255, saturation 0-1, warmth -1..1)
    "dark": {"luma": 60, "sat": 0.35, "warmth": -0.02},
    "cold": {"luma": 95, "sat": 0.30, "warmth": -0.08},
    "warm": {"luma": 140, "sat": 0.42, "warmth": 0.10},
    "neon": {"luma": 110, "sat": 0.62, "warmth": 0.02},
    "desaturated": {"luma": 120, "sat": 0.22, "warmth": 0.0},
    "high_contrast": {"luma": 115, "sat": 0.40, "warmth": 0.0},
    "cinematic": {"luma": 110, "sat": 0.38, "warmth": 0.02},
    "vintage": {"luma": 135, "sat": 0.30, "warmth": 0.08},
    "anime": {"luma": 150, "sat": 0.55, "warmth": 0.03},
    "teal_orange": {"luma": 105, "sat": 0.44, "warmth": 0.04},
    "bleach": {"luma": 150, "sat": 0.25, "warmth": 0.0},
    "neutral": {"luma": 120, "sat": 0.35, "warmth": 0.0},
}


def suggest_grade(profile: dict[str, Any]) -> tuple[str, float]:
    """Pick the grade that best matches measured colour stats."""
    colour = profile.get("colour") or {}
    luma = colour.get("mean_luma")
    sat = colour.get("mean_saturation")
    warmth = colour.get("warmth")
    if luma is None and sat is None:
        return "cinematic", 0.3
    best, best_score = "cinematic", 1e9
    for grade, ideal in GRADE_CANDIDATES.items():
        score = 0.0
        if luma is not None:
            score += abs(float(luma) - ideal["luma"]) / 120.0
        if sat is not None:
            score += abs(float(sat) - ideal["sat"]) / 0.5
        if warmth is not None:
            score += abs(float(warmth) - ideal["warmth"]) / 0.25
        if score < best_score:
            best, best_score = grade, score
    return best, max(0.15, min(1.0, 1.0 - best_score / 3.0))


def to_direction(profiles: Sequence[dict[str, Any]], overrides: dict[str, Any] | None = None,
                 mode: str = "style_match") -> dict[str, Any]:
    """Translate profiles into the direction dict consumed by the timeline builder."""
    profile = profiles[0] if profiles else new("default")
    if len(profiles) > 1:
        profile = fuse(profiles, name="fusion")
    grade, grade_confidence = suggest_grade(profile)
    pacing = profile.get("pacing") or {}
    cps = pacing.get("cuts_per_second") or 1.1
    median = pacing.get("median_shot") or 0.9
    shake = (profile.get("shake") or {}).get("mean")
    flash_share = (profile.get("transitions") or {}).get("flash_share")
    direction: dict[str, Any] = {
        "style_mode": mode,
        "grade": grade,
        "grade_strength": round(0.55 + 0.45 * grade_confidence, 3),
        "palette": (profile.get("colour") or {}).get("palette") or [],
        "shake": round(float(shake or 0.3), 3),
        "flash_share": round(float(flash_share or 0.0), 3),
        "creators": [p.get("creator") or p.get("name") for p in profiles],
        "intensity_curve": "arc",
        "climax_position": 0.72,
        "hook_seconds": round(min(2.4, max(1.0, median * 2)), 2),
        "target_bpm": (profile.get("music") or {}).get("bpm"),
        "_pacing_target": {
            "cuts_per_second": cps,
            "median_shot": median,
            "min_shot": round(max(0.12, median * 0.45), 3),
            "max_shot": round(min(4.0, median * 2.2), 3),
        },
    }
    if mode == "style_evolution":
        direction["shake"] = round(min(1.0, float(direction["shake"]) * 1.25), 3)
        direction["flash_share"] = round(min(0.45, float(direction["flash_share"]) * 0.8), 3)
        direction["climax_position"] = 0.68
        direction["note"] = ("Same grammar, more velocity and fewer flashes to raise clarity "
                             "and impact without noise.")
    elif mode == "experimental":
        direction["intensity_curve"] = "wave"
        direction["climax_position"] = 0.6
        direction["note"] = "Deliberate deviation: syncopated intensity, unexpected cuts."
    direction.update({k: v for k, v in (overrides or {}).items() if v is not None})
    return direction


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def save(profile: dict[str, Any], directory: str | Path) -> Path:
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    profile["updated_at"] = _now()
    target = folder / f"{profile.get('id') or _slug(profile.get('name', 'profile'))}.json"
    target.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return target


def load(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_all(directory: str | Path) -> list[dict[str, Any]]:
    folder = Path(directory)
    if not folder.exists():
        return []
    out = []
    for file in sorted(folder.glob("*.json")):
        if file.name.startswith("_"):
            continue
        try:
            out.append(load(file))
        except json.JSONDecodeError:
            continue
    return out


def find(directory: str | Path, name: str) -> dict[str, Any] | None:
    """Case-insensitive lookup by id, name or creator."""
    needle = name.strip().lower()
    for profile in load_all(directory):
        candidates = {str(profile.get("id", "")).lower(),
                      str(profile.get("name", "")).lower(),
                      str(profile.get("creator") or "").lower()}
        if needle in candidates:
            return profile
    return None


def validate(profile: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if profile.get("schema") != SCHEMA:
        problems.append(f"schema must be {SCHEMA}")
    if not profile.get("name"):
        problems.append("name is required")
    for section, fields in NUMERIC_FIELDS.items():
        for field in fields:
            value = (profile.get(section) or {}).get(field)
            if value is not None and not isinstance(value, (int, float)):
                problems.append(f"{section}.{field} must be a number or null")
    shares = profile.get("transitions") or {}
    total = sum(v for v in shares.values() if isinstance(v, (int, float)))
    if total > 1.05:
        problems.append(f"transition shares sum to {round(total, 3)} (>1.0)")
    if not profile.get("provenance", {}).get("sources") and profile.get("verified"):
        problems.append("verified profiles must list at least one source")
    return problems
