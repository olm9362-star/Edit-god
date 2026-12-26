"""Audio analysis: decoding, onset detection, tempo, beats and energy sections.

Design notes
------------
* Every measurement is either computed from real samples or reported as
  ``None``.  Nothing is estimated from a filename or a genre guess.
* numpy makes the spectral path fast; a pure-Python energy fallback keeps the
  tool usable on bare interpreters.  Each result records which path ran via
  ``method`` so downstream reports stay honest.
"""

from __future__ import annotations

import array
import math
import shutil
import tempfile
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import capabilities

try:  # numpy is optional but strongly recommended
    import numpy as _np
except Exception:  # pragma: no cover - exercised on bare installs
    _np = None

HAVE_NUMPY = _np is not None


# --------------------------------------------------------------------------- #
# Decoding / IO
# --------------------------------------------------------------------------- #
def decode_to_wav(ff, source: str | Path, out_wav: str | Path,
                  sample_rate: int = 22050, start: float | None = None,
                  duration: float | None = None) -> Path:
    """Decode any audio/video source to a mono 16-bit WAV via ffmpeg.

    ``start``/``duration`` decode a window — used when an edit uses one section
    of a track ("na parte do …"), so the beat grid is measured on what will
    actually be heard instead of on the whole file.
    """
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    args = ["-y"]
    if start:
        args += ["-ss", f"{float(start):.3f}"]
    if duration:
        args += ["-t", f"{float(duration):.3f}"]
    args += ["-i", str(source), "-vn", "-ac", "1", "-ar", str(int(sample_rate)),
             "-c:a", "pcm_s16le", str(out)]
    ff.run(args)
    return out


def read_wav(path: str | Path) -> tuple[Any, int]:
    """Read a WAV file as normalised float samples plus sample rate."""
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    if width == 2:
        pcm = array.array("h")
        pcm.frombytes(frames)
        samples = [s / 32768.0 for s in pcm]
    elif width == 1:
        pcm = array.array("B")
        pcm.frombytes(frames)
        samples = [(s - 128) / 128.0 for s in pcm]
    elif width == 4:
        pcm = array.array("i")
        pcm.frombytes(frames)
        samples = [s / 2147483648.0 for s in pcm]
    else:
        raise ValueError(f"unsupported WAV sample width: {width} bytes")
    if channels > 1:
        samples = samples[::channels]
    if HAVE_NUMPY:
        return _np.asarray(samples, dtype=_np.float32), rate
    return samples, rate


# --------------------------------------------------------------------------- #
# Envelopes
# --------------------------------------------------------------------------- #
def _as_array(samples: Any) -> Any:
    """Coerce plain lists/arrays of floats to the fastest representation."""
    if HAVE_NUMPY and not isinstance(samples, _np.ndarray):
        return _np.asarray(samples, dtype=_np.float32)
    return samples


def _rms_series(samples: Any, hop: int) -> list[float]:
    samples = _as_array(samples)
    if HAVE_NUMPY:
        total = len(samples) // hop
        trimmed = samples[: total * hop].reshape(total, hop)
        return [float(_np.sqrt(_np.mean(trimmed[i] ** 2)) + 1e-9) for i in range(total)]
    out: list[float] = []
    for start in range(0, len(samples) - hop + 1, hop):
        chunk = samples[start:start + hop]
        energy = sum(float(v) * float(v) for v in chunk) / hop
        out.append(math.sqrt(energy) + 1e-9)
    return out


def onset_envelope(samples: Any, sample_rate: int, frame: int = 1024,
                   hop: int = 256) -> tuple[list[float], float, str]:
    """Half-wave rectified spectral flux (numpy) or energy difference (pure)."""
    samples = _as_array(samples)
    if HAVE_NUMPY and len(samples) > frame * 2:
        window = _np.hanning(frame).astype(_np.float32)
        count = 1 + (len(samples) - frame) // hop
        if count < 4:
            env = _rms_series(samples, hop)
            return _normalise(env), hop / sample_rate, "rms-energy"
        # frame the signal, apply the window, take the magnitude spectrum
        index = _np.arange(frame)[None, :] + hop * _np.arange(count)[:, None]
        frames = samples[index] * window
        spectrum = _np.abs(_np.fft.rfft(frames, axis=1))
        flux = _np.diff(spectrum, axis=0)
        flux = _np.maximum(flux, 0.0).sum(axis=1)
        flux = _np.concatenate([[0.0], flux])
        # mild smoothing keeps vibraphone-style jitter from inflating BPM
        if len(flux) >= 3:
            flux = (flux[:-2] + flux[1:-1] + flux[2:]) / 3.0
            flux = _np.concatenate([[flux[0]], flux, [flux[-1]]])
        return [float(v) for v in flux], hop / sample_rate, "spectral-flux"
    env = _rms_series(samples, hop)
    diff = [0.0] + [max(0.0, env[i] - env[i - 1]) for i in range(1, len(env))]
    return _normalise(diff), hop / sample_rate, "rms-diff"


def _normalise(values: Sequence[float]) -> list[float]:
    if not values:
        return []
    peak = max(values) or 1.0
    return [float(v) / peak for v in values]


def _smooth(values: Sequence[float], radius: int) -> list[float]:
    if radius <= 0 or not values:
        return list(values)
    out = []
    for i in range(len(values)):
        lo, hi = max(0, i - radius), min(len(values), i + radius + 1)
        chunk = values[lo:hi]
        out.append(sum(chunk) / len(chunk))
    return out


# --------------------------------------------------------------------------- #
# Tempo + beats
# --------------------------------------------------------------------------- #
def estimate_tempo(envelope: Sequence[float], hop_time: float,
                   min_bpm: float = 55.0, max_bpm: float = 200.0) -> dict[str, Any]:
    """Autocorrelation tempo estimate with octave correction."""
    if len(envelope) < 8 or hop_time <= 0:
        return {"bpm": None, "confidence": 0.0, "candidates": []}
    env = _normalise([max(0.0, v) for v in envelope])
    mean = sum(env) / len(env)
    centred = [v - mean for v in env]
    min_lag = max(1, int(round(60.0 / max_bpm / hop_time)))
    max_lag = min(len(centred) - 1, int(round(60.0 / min_bpm / hop_time)))
    if max_lag <= min_lag:
        return {"bpm": None, "confidence": 0.0, "candidates": []}
    scores: list[tuple[float, float]] = []
    norm = sum(v * v for v in centred) or 1.0
    for lag in range(min_lag, max_lag + 1):
        acc = 0.0
        for i in range(len(centred) - lag):
            acc += centred[i] * centred[i + lag]
        scores.append((lag, acc / norm))
    if not scores:
        return {"bpm": None, "confidence": 0.0, "candidates": []}
    best_by_lag = sorted(scores, key=lambda item: item[1], reverse=True)[:12]
    candidates = [
        {"bpm": round(60.0 / (lag * hop_time), 2), "strength": round(score, 4)}
        for lag, score in best_by_lag
    ]
    # octave correction: prefer 80-160 BPM unless the raw peak is clearly better
    ranked = sorted(candidates, key=lambda c: c["strength"], reverse=True)
    chosen = ranked[0]
    best_strength = chosen["strength"]
    for cand in ranked:
        bpm = cand["bpm"]
        while bpm < 80:
            bpm *= 2
        while bpm > 170:
            bpm /= 2
        if 80 <= bpm <= 170 and cand["strength"] >= best_strength * 0.82:
            chosen = {"bpm": round(bpm, 2), "strength": cand["strength"]}
            break
    confidence = min(1.0, max(0.0, chosen["strength"] * 3.2))
    return {"bpm": chosen["bpm"], "confidence": round(confidence, 3),
            "candidates": candidates[:6]}


def track_beats(envelope: Sequence[float], hop_time: float, bpm: float | None,
                duration: float, sensitivity: float = 1.0) -> list[dict[str, Any]]:
    """Snap a tempo grid to the strongest local onsets."""
    if not envelope or not bpm or hop_time <= 0:
        return []
    period = 60.0 / bpm
    step = period / hop_time
    env = _normalise([max(0.0, v) for v in envelope])
    # phase search: try each offset inside one beat period
    best_offset, best_score = 0.0, -1.0
    offsets = [i * step / 12.0 for i in range(12)]
    for offset in offsets:
        pos = offset
        score = 0.0
        while pos < len(env):
            idx = int(round(pos))
            if 0 <= idx < len(env):
                score += env[idx]
            pos += step
        if score > best_score:
            best_offset, best_score = offset, score
    threshold = (sum(env) / len(env)) * sensitivity
    beats: list[dict[str, Any]] = []
    pos = best_offset
    tolerance = max(1, int(round(0.035 / hop_time)))
    while pos * hop_time <= duration and pos < len(env):
        centre = int(round(pos))
        lo, hi = max(0, centre - tolerance), min(len(env), centre + tolerance + 1)
        if hi > lo:
            window = env[lo:hi]
            peak_idx = max(range(len(window)), key=lambda k: window[k]) + lo
            strength = window[peak_idx - lo]
            time = peak_idx * hop_time
        else:
            strength, time = 0.0, pos * hop_time
        beats.append({
            "time": round(time, 3),
            "strength": round(float(strength), 4),
            "downbeat": False,
            "bar_position": len(beats) % 4,
        })
        pos += step
    if beats:
        # downbeats: strongest beat inside each group of four
        for group_start in range(0, len(beats), 4):
            group = beats[group_start:group_start + 4]
            if not group:
                continue
            loudest = max(group, key=lambda b: b["strength"])
            loudest["downbeat"] = True
    return [b for b in beats if b["strength"] >= threshold * 0.25] if threshold else beats


# --------------------------------------------------------------------------- #
# Structure / sections
# --------------------------------------------------------------------------- #
def energy_sections(samples: Any, sample_rate: int, window: float = 0.5,
                    minute: float = 0.0) -> list[dict[str, Any]]:
    """RMS energy curve in ``window`` seconds plus coarse section labels."""
    hop = max(1, int(sample_rate * window))
    samples = _as_array(samples)
    rms = _rms_series(samples, hop)
    if not rms:
        return []
    db = [20.0 * math.log10(max(v, 1e-6)) for v in rms]
    smooth = _smooth(db, 2)
    peak = max(smooth) if smooth else 0.0
    floor = min(smooth) if smooth else 0.0
    span = max(peak - floor, 1e-6)
    sections: list[dict[str, Any]] = []
    labels: list[str] = []
    for i, value in enumerate(smooth):
        rel = (value - floor) / span
        if rel < 0.25:
            labels.append("quiet")
        elif rel < 0.55:
            labels.append("build")
        elif rel < 0.85:
            labels.append("groove")
        else:
            labels.append("peak")
    start = 0
    for i in range(1, len(labels) + 1):
        if i == len(labels) or labels[i] != labels[start]:
            sections.append({
                "start": round(start * window + minute, 3),
                "end": round(i * window + minute, 3),
                "label": labels[start],
                "rms_db": round(sum(smooth[start:i]) / max(1, i - start), 2),
            })
            start = i
    # merge flicker: sections shorter than 1.0 s inherit the previous label
    merged: list[dict[str, Any]] = []
    for sec in sections:
        if merged and (sec["end"] - sec["start"]) < 1.0:
            merged[-1]["end"] = sec["end"]
            continue
        merged.append(dict(sec))
    return merged


def detect_drops(sections: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """A drop = a jump of >= 3 dB into ``peak`` from a quieter section."""
    drops: list[dict[str, Any]] = []
    for prev, cur in zip(sections, sections[1:]):
        if cur["label"] == "peak" and cur["rms_db"] - prev["rms_db"] >= 3.0:
            drops.append({
                "time": cur["start"],
                "from_db": prev["rms_db"],
                "to_db": cur["rms_db"],
                "delta_db": round(cur["rms_db"] - prev["rms_db"], 2),
            })
    return drops


def analyse(ff, source: str | Path, sample_rate: int = 22050,
            sensitivity: float = 1.0, min_bpm: float = 55.0,
            max_bpm: float = 200.0, workdir: str | Path | None = None) -> dict[str, Any]:
    """Full music analysis of one media file."""
    tmpdir = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="editgod-audio-"))
    tmpdir.mkdir(parents=True, exist_ok=True)
    wav = tmpdir / "analysis.wav"
    try:
        decode_to_wav(ff, source, wav, sample_rate=sample_rate)
        samples, rate = read_wav(wav)
    finally:
        if workdir is None:
            shutil.rmtree(tmpdir, ignore_errors=True)
    duration = len(samples) / float(rate) if rate else 0.0
    env, hop_time, method = onset_envelope(samples, rate)
    tempo = estimate_tempo(env, hop_time, min_bpm=min_bpm, max_bpm=max_bpm)
    beats = track_beats(env, hop_time, tempo.get("bpm"), duration, sensitivity)
    sections = energy_sections(samples, rate)
    drops = detect_drops(sections)
    intervals = [
        round(beats[i + 1]["time"] - beats[i]["time"], 3) for i in range(len(beats) - 1)
    ]
    strengths = [b["strength"] for b in beats]
    rms_values = [20.0 * math.log10(max(v, 1e-6)) for v in _rms_series(samples, max(1, int(rate * 0.5)))]
    return {
        "source": str(source),
        "duration": round(duration, 3),
        "sample_rate": rate,
        "method": method,
        "numpy": HAVE_NUMPY,
        "bpm": tempo.get("bpm"),
        "bpm_confidence": tempo.get("confidence"),
        "bpm_candidates": tempo.get("candidates", []),
        "beat_count": len(beats),
        "beats": beats,
        "beat_interval_mean": round(sum(intervals) / len(intervals), 3) if intervals else None,
        "beat_strength_mean": round(sum(strengths) / len(strengths), 4) if strengths else None,
        "sections": sections,
        "drops": drops,
        "loudness": {
            "rms_db_mean": round(sum(rms_values) / len(rms_values), 2) if rms_values else None,
            "peak_sample": round(float(max((abs(v) for v in samples), default=0.0)), 4),
            "clipping_ratio": round(
                sum(1 for v in samples if abs(float(v)) > 0.999) / max(1, len(samples)), 6
            ),
        },
        "notes": [] if tempo.get("bpm") else ["tempo not detected; beats unavailable"],
    }


def grid_times(beats: Iterable[dict[str, Any]]) -> list[float]:
    return [float(b["time"]) for b in beats]


def nearest_beat(beats: Sequence[dict[str, Any]], time: float,
                 tolerance: float = 0.06) -> float:
    """Snap ``time`` to a beat when one is within ``tolerance`` seconds."""
    if not beats:
        return time
    candidate = min(beats, key=lambda b: abs(float(b["time"]) - time))
    if abs(float(candidate["time"]) - time) <= tolerance:
        return float(candidate["time"])
    return time


def capabilities_note() -> str:
    caps = capabilities.detect()
    return "numpy spectral path" if caps.numpy_available() else "pure-Python energy path"
