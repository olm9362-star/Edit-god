# Module — Universal Video Analyzer

**Purpose.** Turn any video into evidence: shots, pacing, camera behaviour,
flashes, colour, audio structure and cut⇄beat sync — with a method and a
confidence attached to every number.

**Code.** `core/analysis.py`, `core/media.py`, `core/scenes.py`, `core/motion.py`,
`core/audio.py` · CLI `scripts/analyze_video.py`

## When to use

* The user sends a reference edit ("make it like this").
* You need to know whether an edit is fast, shaky, flashy or warm before directing.
* You are building or updating a Creator DNA profile.
* You are diagnosing a delivered file (`scripts/quality_check.py` reuses the same
  primitives).

## Procedure

```bash
# 1. full pass (recommended)
python scripts/analyze_video.py reference.mp4 --out workspace/refs/ref1 --summary

# 2. fast pass while iterating
python scripts/analyze_video.py reference.mp4 --quick --out workspace/refs/ref1

# 3. raw numbers for your own reasoning
python scripts/analyze_video.py reference.mp4 --json > analysis.json
```

Artifacts: `analysis.json` (machine), `analysis.md` (human), `frames/*.jpg`
(keyframes), `contact_sheet.jpg`.

## What is measured, and how

| Metric | Method | Confidence |
| --- | --- | --- |
| Shots/cuts | pixel difference + luma-histogram distance on downscaled frames, adaptive threshold | 0.6 |
| Pacing label | cuts per second (hyper-kinetic ≥ 2.2 / fast ≥ 1.1 / medium ≥ 0.55) | derived |
| Camera shake | phase-correlation translation series; shake = oscillation with low net travel | 0.65 |
| Whip pan | large mean translation with high directionality | 0.6 |
| Speed ramp (proxy) | translation energy in the second half vs first half of a shot | 0.5 |
| Flashes | single-frame luma spike > 38/255 that returns to baseline | 0.85 |
| Cut types | per-cut pixel/histogram signature + flash flag | 0.6 |
| Colour | mean luma, saturation, warmth, luma spread, quantised palette | 0.7 |
| Blur/softness | mean gradient magnitude per frame (proxy) | 0.5 |
| Typography | OCR when `pytesseract` + `pillow` are installed, else `measured: false` | 0.55 |
| BPM / beats / drops | spectral-flux onsets, autocorrelation tempo, gated RMS sections | 0.8 |
| Cut⇄beat sync | nearest-beat distance per cut | 0.8 |

## Rules

1. **Sample, then measure.** Frames are decoded at 8 fps and 96 px wide by default;
   this is enough for cuts and motion and 50–100× faster than full-res analysis.
2. **Report the sampling.** Never compare a number measured at 8 fps with one
   measured at 30 fps without saying so.
3. **Proxies are labelled proxies.** Shake/blur/ramp describe observable motion
   energy, not the editor's intent ("they used a whip transition" is a hypothesis
   unless the pixels support it).
4. **Unmeasurable ≠ zero.** `measured: false` with a `reason` is the correct
   answer for OCR-less typography, missing numpy or silent video.
5. **Never describe an unprocessed file.** If ffmpeg fails, quote the error.

## Reading the output

```json
{
  "pacing": {"cuts_per_second": 1.67, "median_shot": 0.5, "pacing_label": "fast"},
  "techniques": {
    "camera": {"mean": 0.0, "whip_shots": 0, "measured": true},
    "flashes": {"count": 2, "per_minute": 28.2},
    "colour": {"labels": ["dark", "vivid", "cool"], "mean_luma": 56.5}
  },
  "audio": {"bpm": 120.19, "bpm_confidence": 1.0, "beats": [...], "drops": []},
  "sync": {"on_beat_ratio": 0.143, "median_abs_offset": 0.152},
  "limitations": []
}
```

Adjectives for the user follow from numbers, not the other way round: "median
shot 0.50 s, 1.7 cuts/s" → *fast*; "on-beat ratio 0.14" → *this reference mostly
cuts off the grid*.
