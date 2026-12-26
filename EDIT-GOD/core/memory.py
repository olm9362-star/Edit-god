"""Creator Memory: persistent, editable creative preferences.

Design rules
------------
* Stored as plain JSON the user can read, edit or delete without the tool.
* Every preference records *why* it exists (``history`` entries: explicit
  feedback, accepted recommendation or a rating).
* Feedback parsing is keyword based and bilingual (pt-BR / en); it adjusts
  numeric dials and records the raw sentence so nothing is silently inferred.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = "editgod.memory.v1"

DEFAULT_MEMORY: dict[str, Any] = {
    "schema": SCHEMA,
    "updated_at": None,
    "creators": [],            # {"name", "profile", "affinity"}
    "styles": [],
    "music": {"approved": [], "rejected": [], "target_bpm": None},
    "effects": {"preferred": [], "avoided": []},
    "dials": {
        "shake": 0.5,          # 0..1
        "velocity": 0.5,
        "flashes": 0.4,
        "glow": 0.4,
        "grain": 0.3,
        "transition_softness": 0.4,
        "typography": 0.4,
        "cut_rate": 0.5,       # higher = faster cutting
        "grade_strength": 0.7,
    },
    "colours": {"favourite_grades": [], "palette": []},
    "format": {"width": 1080, "height": 1920, "fps": 30, "duration_target": 20.0},
    "ratings": [],             # {"edit": id, "score": 1-10, "note", "at"}
    "history": [],             # audit trail of changes
    "characters": [],
}

# direction keys each dial influences (used to build overrides)
DIAL_DIRECTION = {
    "shake": "shake",
    "flashes": "flash_share",
    "cut_rate": "cut_rate",
    "velocity": "velocity",
    "glow": "glow",
    "transition_softness": "transition_softness",
}
MAX_HISTORY = 200


class MemoryError(RuntimeError):
    pass


@dataclass
class FeedbackResult:
    understood: list[dict[str, Any]] = field(default_factory=list)
    unknown_phrases: list[str] = field(default_factory=list)
    changes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"understood": self.understood, "unknown": self.unknown_phrases,
                "changes": self.changes}


# keyword -> (dial, delta, description)
POSITIVE: tuple[tuple[tuple[str, ...], str, float], ...] = (
    (("shake", "tremor", "chacoalh"), "shake", +0.15),
    (("velocity", "velocidade", "speed ramp", "ramp"), "velocity", +0.15),
    (("flash", "strobe", "clarão", "clarao"), "flashes", +0.10),
    (("glow", "bloom", "brilho"), "glow", +0.15),
    (("grain", "textura", "film grain"), "grain", +0.15),
    (("corte rápido", "cortes rápidos", "mais cortes", "faster cutting",
      "fast cuts", "ritmo"), "cut_rate", +0.15),
    (("blend", "fade", "transição suave", "suave", "smooth"), "transition_softness", +0.15),
    (("tipografia", "texto", "lettering", "typography"), "typography", +0.15),
    (("contraste", "contrast", "saturação", "saturation"), "grade_strength", +0.10),
)
NEGATIVE: tuple[tuple[tuple[str, ...], str, float], ...] = (
    (("shake", "tremor", "chacoalh"), "shake", -0.20),
    (("velocity", "velocidade"), "velocity", -0.20),
    (("flash", "strobe", "clarão", "clarao"), "flashes", -0.25),
    (("glow", "bloom", "brilho"), "glow", -0.20),
    (("grain", "textura", "ruído", "ruido"), "grain", -0.20),
    (("corte rápido", "cortes rápidos", "mais cortes", "fast cuts", "ritmo"), "cut_rate", -0.20),
    (("blend", "fade", "transição suave", "suave", "smooth"), "transition_softness", -0.15),
    (("tipografia", "texto", "lettering"), "typography", -0.20),
)
NEGATIVE_MARKERS = ("menos", "less", "no more", "sem", "diminuir", "reduzir", "reduce",
                    "too much", "muito", "exagerad", "tira", "remove", "tirar")
POSITIVE_MARKERS = ("mais", "more", "aumentar", "increase", "gostei", "love", "liked",
                    "quero", "want", "add", "botar", "colocar")


def _clamp(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 3)


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


class Memory:
    """Read/write access to the creator memory file."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data = self._load()

    # -- persistence -------------------------------------------------------- #
    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            data = json.loads(json.dumps(DEFAULT_MEMORY))
            data["updated_at"] = _now()
            self._write(data)
            return data
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise MemoryError(f"memory file is not valid JSON: {exc}") from exc
        merged = json.loads(json.dumps(DEFAULT_MEMORY))
        _deep_update(merged, data)
        return merged

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data["updated_at"] = _now()
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                             encoding="utf-8")

    def save(self) -> None:
        self.data["history"] = self.data.get("history", [])[-MAX_HISTORY:]
        self._write(self.data)

    # -- reading ------------------------------------------------------------ #
    @property
    def dials(self) -> dict[str, float]:
        return dict(self.data.get("dials") or {})

    def summary(self) -> str:
        dials = ", ".join(f"{k}={v}" for k, v in sorted(self.dials.items()))
        creators = ", ".join(c.get("name", "?") for c in self.data.get("creators", [])) or "—"
        return (f"Creators: {creators}\nDials: {dials}\n"
                f"Pairs/ratings: {len(self.data.get('ratings', []))}")

    def to_direction_overrides(self) -> dict[str, Any]:
        """Translate dials into timeline direction overrides."""
        dials = self.dials
        return {
            "shake": round(0.15 + 0.85 * float(dials.get("shake", 0.5)), 3),
            "flash_share": round(0.05 + 0.4 * float(dials.get("flashes", 0.4)), 3),
            "grade_strength": round(0.35 + 0.65 * float(dials.get("grade_strength", 0.7)), 3),
            "_memory_dials": dials,
        }

    # -- writing ------------------------------------------------------------ #
    def set_dial(self, name: str, value: float, reason: str = "manual") -> float:
        if name not in (self.data.get("dials") or {}):
            raise MemoryError(f"unknown dial '{name}'")
        value = _clamp(value)
        self.data["dials"][name] = value
        self._log({"kind": "dial", "dial": name, "value": value, "reason": reason})
        return value

    def nudge_dial(self, name: str, delta: float, reason: str) -> float:
        current = float(self.data.get("dials", {}).get(name, 0.5))
        return self.set_dial(name, current + delta, reason)

    def favourite_creator(self, name: str, profile_id: str | None = None,
                          affinity: float = 0.8) -> dict[str, Any]:
        entry = {"name": name, "profile": profile_id, "affinity": round(affinity, 2),
                 "added_at": _now()}
        creators = [c for c in self.data.get("creators", [])
                    if c.get("name", "").lower() != name.lower()]
        creators.append(entry)
        self.data["creators"] = creators
        self._log({"kind": "creator", "name": name, "profile": profile_id})
        return entry

    def approve_music(self, title: str, artist: str | None = None,
                      reason: str = "") -> dict[str, Any]:
        entry = {"title": title, "artist": artist, "reason": reason, "at": _now()}
        self.data.setdefault("music", {}).setdefault("approved", []).append(entry)
        self._log({"kind": "music", "approved": title, "artist": artist})
        return entry

    def reject_music(self, title: str, reason: str = "") -> dict[str, Any]:
        entry = {"title": title, "reason": reason, "at": _now()}
        self.data.setdefault("music", {}).setdefault("rejected", []).append(entry)
        self._log({"kind": "music", "rejected": title})
        return entry

    def add_rating(self, edit: str, score: int, note: str = "") -> dict[str, Any]:
        entry = {"edit": edit, "score": int(score), "note": note, "at": _now()}
        self.data.setdefault("ratings", []).append(entry)
        self._log({"kind": "rating", "edit": edit, "score": score})
        # learn: a low rating with a note nudges dials alongside explicit feedback
        if note:
            self.apply_feedback(note, source="rating-note")
        return entry

    def set_preference(self, dotted: str, value: Any) -> None:
        node = self.data
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
        self._log({"kind": "set", "key": dotted, "value": value})

    def forget(self, dotted: str) -> bool:
        """Delete a preference path (user-facing 'forget that')."""
        node = self.data
        parts = dotted.split(".")
        for part in parts[:-1]:
            if not isinstance(node, dict) or part not in node:
                return False
            node = node[part]
        if isinstance(node, dict) and parts[-1] in node:
            node.pop(parts[-1])
            self._log({"kind": "forget", "key": dotted})
            return True
        return False

    def reset(self, keep_format: bool = True) -> None:
        preserved = self.data.get("format") if keep_format else None
        self.data = json.loads(json.dumps(DEFAULT_MEMORY))
        if keep_format and preserved:
            self.data["format"] = preserved
        self._log({"kind": "reset"})

    # -- feedback ----------------------------------------------------------- #
    def apply_feedback(self, text: str, source: str = "chat") -> FeedbackResult:
        """Parse a natural-language note into dial changes."""
        lowered = text.lower()
        result = FeedbackResult()
        clauses = re.split(r"[.;,\n]| mas | but | e | and ", lowered)
        for clause in clauses:
            clause = clause.strip()
            if not clause:
                continue
            negative = any(marker in clause for marker in NEGATIVE_MARKERS)
            positive = any(marker in clause for marker in POSITIVE_MARKERS)
            if not (negative or positive):
                result.unknown_phrases.append(clause)
                continue
            table = NEGATIVE if negative and not positive else POSITIVE
            matched = False
            for keywords, dial, delta in table:
                if any(keyword in clause for keyword in keywords):
                    new_value = self.nudge_dial(dial, delta, reason=f"feedback: {clause}")
                    result.understood.append({"clause": clause, "dial": dial,
                                              "delta": delta, "value": new_value})
                    result.changes[dial] = new_value
                    matched = True
                    break
            if not matched:
                result.unknown_phrases.append(clause)
            # explicit effect preference
            for effect in ("glitch", "rgb split", "afterimage", "light leak", "vignette",
                           "typography", "grain", "motion blur"):
                if effect in clause:
                    bucket = "avoided" if negative and not positive else "preferred"
                    items = self.data.setdefault("effects", {}).setdefault(bucket, [])
                    if effect not in items:
                        items.append(effect)
        self._log({"kind": "feedback", "text": text, "source": source,
                   "understood": result.understood, "unknown": result.unknown_phrases})
        return result

    def _log(self, entry: dict[str, Any]) -> None:
        entry = {**entry, "at": _now()}
        self.data.setdefault("history", []).append(entry)


def _deep_update(base: dict[str, Any], extra: dict[str, Any]) -> None:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_update(base[key], value)
        else:
            base[key] = value


def load(path: str | Path) -> Memory:
    return Memory(path)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI hook
    import argparse

    parser = argparse.ArgumentParser(description="Inspect or edit creator memory")
    parser.add_argument("--path", default="workspace/memory/memory.json")
    parser.add_argument("--feedback", help="apply a natural-language note")
    parser.add_argument("--set", nargs=2, metavar=("DIAL", "VALUE"))
    parser.add_argument("--forget")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args(argv)
    memory = load(args.path)
    if args.feedback:
        print(json.dumps(memory.apply_feedback(args.feedback).to_dict(), indent=2))
    if args.set:
        print("dial:", memory.set_dial(args.set[0], float(args.set[1]), "cli"))
    if args.forget:
        print("forgot:", memory.forget(args.forget))
    if args.reset:
        memory.reset()
        print("memory reset")
    memory.save()
    print(memory.summary())
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
