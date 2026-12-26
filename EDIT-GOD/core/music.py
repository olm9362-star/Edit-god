"""Music Finder: measure audio candidates, rank them, and be honest about limits.

What this module *can* do
-------------------------
* decode any local audio/video file the user supplies and measure BPM, beat
  grid, energy, drops and duration (real DSP, see :mod:`core.audio`);
* rank those files against a concept's target BPM, duration and energy, with
  the reasons written out of the measurements;
* carry externally researched candidates (title/artist/link) through a
  schema that *requires* a source and never invents BPM or statistics;
* warn about obvious copyright risk flags the user must settle themselves.

What it cannot do
-----------------
* stream from Spotify/TikTok/YouTube: no credentials, no scraping.  External
  candidates therefore arrive as research entries, and the tool marks their
  measurements as ``unmeasured`` until the user provides the audio file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import audio, capabilities
from .ffmpeg import FFmpeg

AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aiff",
                    ".mp4", ".mov", ".mkv", ".webm")

LICENCE_NOTES = {
    "unknown": "licence unknown — confirm before publishing",
    "user_owned": "user-declared ownership — keep proof of the licence",
    "royalty_free": "royalty-free library — check attribution terms",
    "platform_library": "platform sound library — usage limited to that platform",
    "trending_audio": "trending audio — platform rules often restrict commercial use",
}


@dataclass
class Candidate:
    title: str
    artist: str | None = None
    path: str | None = None
    url: str | None = None
    source: str | None = None
    licence: str = "unknown"
    note: str = ""
    measured: dict[str, Any] = field(default_factory=dict)
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title, "artist": self.artist, "path": self.path,
            "url": self.url, "source": self.source, "licence": self.licence,
            "licence_note": LICENCE_NOTES.get(self.licence, LICENCE_NOTES["unknown"]),
            "note": self.note, "score": round(self.score, 3),
            "reasons": self.reasons, "warnings": self.warnings,
            "measured": self.measured,
            "measured_available": bool(self.measured),
            "usable": self.usable,
        }

    @property
    def usable(self) -> bool:
        """True only when this candidate can actually be used as the music bed.

        A file that does not exist (or failed analysis) is still listed so the
        user can see what was attempted, but it must never be recommended.
        """
        if any(w.startswith(("file not found", "analysis failed")) for w in self.warnings):
            return False
        return bool(self.measured) or bool(self.url)


def is_media_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in AUDIO_EXTENSIONS


def analyse_local(paths: Iterable[str | Path], settings: dict[str, Any] | None = None
                  ) -> list[Candidate]:
    """Measure BPM/energy/drops for local files."""
    settings = settings or {}
    audio_cfg = settings.get("audio", {}) if isinstance(settings, dict) else {}
    ff = FFmpeg()
    out: list[Candidate] = []
    for path in paths:
        file_path = Path(path)
        if not file_path.exists():
            out.append(Candidate(title=file_path.stem, path=str(file_path),
                                 warnings=[f"file not found: {file_path}"]))
            continue
        try:
            report = audio.analyse(
                ff, file_path,
                sample_rate=int(audio_cfg.get("analysis_sample_rate", 22050)),
                sensitivity=float(audio_cfg.get("onset_sensitivity", 1.0)),
                min_bpm=float(audio_cfg.get("min_bpm", 55)),
                max_bpm=float(audio_cfg.get("max_bpm", 200)),
            )
        except Exception as exc:
            out.append(Candidate(title=file_path.stem, path=str(file_path),
                                 warnings=[f"analysis failed: {type(exc).__name__}: {exc}"]))
            continue
        loudness = report.get("loudness") or {}
        measured = {
            "bpm": report.get("bpm"),
            "bpm_confidence": report.get("bpm_confidence"),
            "duration": report.get("duration"),
            "beat_count": report.get("beat_count"),
            "rms_db_mean": loudness.get("rms_db_mean"),
            "drops": [d.get("time") for d in report.get("drops", [])],
            "sections": report.get("sections", []),
            "method": report.get("method"),
        }
        out.append(Candidate(title=file_path.stem, path=str(file_path),
                             source="local file", measured=measured))
    return out


def _energy_from_sections(measured: dict[str, Any]) -> float:
    sections = measured.get("sections") or []
    if not sections:
        rms = measured.get("rms_db_mean")
        return max(0.0, min(1.0, (float(rms) + 40) / 40)) if rms is not None else 0.5
    peaks = sum(1 for s in sections if s.get("label") == "peak")
    total = max(1, len(sections))
    return round(min(1.0, 0.25 + 0.75 * peaks / total), 3)


def rank(candidates: Sequence[Candidate], target_bpm: float | None = None,
         target_duration: float | None = None, target_energy: float | None = None,
         tolerance_bpm: float = 8.0) -> list[Candidate]:
    """Score candidates against the concept. Mutates scores/reasons in place."""
    for candidate in candidates:
        score = 0.0
        reasons: list[str] = []
        warnings: list[str] = list(candidate.warnings)
        measured = candidate.measured or {}
        bpm = measured.get("bpm")
        if target_bpm and isinstance(bpm, (int, float)) and bpm:
            delta = abs(float(bpm) - float(target_bpm))
            fit = max(0.0, 1.0 - delta / max(1.0, tolerance_bpm * 3))
            score += 45.0 * fit
            reasons.append(f"BPM {bpm} vs target {round(float(target_bpm), 1)} "
                           f"(Δ{round(delta, 1)})")
            if delta <= tolerance_bpm:
                reasons.append("inside the comfortable BPM window")
        elif target_bpm and not bpm:
            score += 12.0
            warnings.append("BPM unmeasured — provide the audio file for a real measurement")
        else:
            score += 20.0
        duration = measured.get("duration")
        if target_duration and isinstance(duration, (int, float)) and duration:
            fit = min(1.0, float(duration) / float(target_duration))
            score += 25.0 * fit
            reasons.append(f"length {round(float(duration), 1)}s vs needed "
                           f"{round(float(target_duration), 1)}s")
            if duration < target_duration * 0.98:
                warnings.append("track is shorter than the edit — a loop or a cut is required")
        if target_energy is not None and measured:
            energy = _energy_from_sections(measured)
            score += 20.0 * max(0.0, 1.0 - abs(energy - float(target_energy)))
            reasons.append(f"energy {energy} vs target {round(float(target_energy), 2)}")
        drops = measured.get("drops") or []
        if drops:
            score += 10.0
            reasons.append(f"{len(drops)} measured drop(s): "
                           f"{', '.join(str(d) for d in drops[:4])}s")
        elif measured:
            reasons.append("no clear drop measured — rely on beat accents")
        if candidate.licence in ("unknown",):
            warnings.append(LICENCE_NOTES["unknown"])
        if not measured:
            score *= 0.6
        candidate.score = score
        candidate.reasons = reasons
        candidate.warnings = warnings
    return sorted(candidates, key=lambda c: c.score, reverse=True)


def external_candidate(title: str, artist: str | None = None, url: str | None = None,
                       source: str | None = None, licence: str = "unknown",
                       bpm: float | None = None, note: str = "") -> Candidate:
    """A researched candidate (no local audio yet).

    ``bpm`` is only accepted when the caller also supplies a ``source``; it is
    then recorded as *reported by the source*, never as measured.
    """
    if not title.strip():
        raise ValueError("title is required")
    measured: dict[str, Any] = {}
    warnings: list[str] = []
    if bpm is not None:
        if not source:
            raise ValueError("reported BPM requires a source — or leave it unmeasured")
        measured["bpm"] = float(bpm)
        measured["bpm_confidence"] = None
        measured["origin"] = f"reported by {source}"
        warnings.append("BPM is reported, not measured locally")
    if not url:
        warnings.append("no link recorded — keep a reference for the user to verify")
    return Candidate(title=title, artist=artist, url=url, source=source,
                     licence=licence, note=note, measured=measured, warnings=warnings)


def for_concept(concept: dict[str, Any]) -> dict[str, Any]:
    """Return the ranking parameters implied by a creative concept."""
    return {
        "target_bpm": concept.get("target_bpm") or concept.get("bpm"),
        "target_duration": concept.get("duration"),
        "target_energy": concept.get("music_energy"),
    }


def plateau(candidates: Sequence[Candidate], min_score: float = 45.0) -> dict[str, Any]:
    """Pick a recommendation with a fallback, and say when nothing fits."""
    ranked = list(candidates)
    if not ranked:
        return {"recommended": None, "fallback": None,
                "note": "no candidates analysed yet"}
    best = ranked[0]
    fallback = next((c for c in ranked[1:] if c.score >= min_score), None)
    note = "best measured fit" if best.score >= min_score else (
        "no candidate reaches the quality bar — supply more options or a different concept")
    return {"recommended": best.to_dict(), "fallback": fallback.to_dict() if fallback else None,
            "note": note}


def platform_notes(ffmpeg_available: bool = True) -> list[str]:
    caps = capabilities.detect()
    notes = [
        "Music choice is a creative decision; popularity alone is never a reason.",
        "Confirm the licence for every track used in a published edit.",
        "For crypto/analytics dashboards the tool measures what it decodes; it never "
        "reports views, likes or rankings it did not read from a real source.",
    ]
    if not caps.has_ffmpeg:
        notes.append("ffmpeg is missing: no audio can be decoded or measured.")
    return notes
