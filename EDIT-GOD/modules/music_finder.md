# Module — Music Finder

**Purpose.** Choose music that fits the character, the tempo and the edit's
structure — measured where possible, sourced where not, never chosen for
popularity alone.

**Code.** `core/music.py`, `core/audio.py` · CLIs `scripts/detect_beats.py`,
`scripts/edit_god.py music`

## What this module can and cannot see

| Can | Cannot |
| --- | --- |
| Decode and measure any local audio/video file (BPM, beats, drops, sections) | Stream Spotify/TikTok/YouTube audio |
| Rank candidates against target BPM/duration/energy with written reasons | Know a track's popularity without a source |
| Carry researched candidates with title/artist/link/licence | Invent BPM for a track it did not measure |
| Warn about licence and platform-use caveats | Provide legal clearance |

## Measuring

```bash
python scripts/detect_beats.py track.mp3 --out workspace/music/track --csv
python scripts/detect_beats.py edit.mp4 --json | jq '{bpm, beat_count, drops, sections}'
```

Output includes `bpm`, `bpm_confidence`, `bpm_candidates`, the full beat grid,
`drops` (energy jumps ≥ 3 dB), `sections` (quiet/build/groove/peak with RMS dB)
and the DSP method used (`spectral-flux` with numpy, `rms-diff` without).

## Ranking

```bash
python scripts/edit_god.py music --analyse a.mp3 --analyse b.mp3 \
    --target-bpm 128 --target-duration 18 --target-energy 0.7
```

Scoring: BPM fit (45 pts) · length fit (25) · energy fit (20) · measured drops
(10). Unmeasured candidates are scaled down and flagged; licence unknown is
flagged on every row.

```python
from core import music
candidates = music.analyse_local(["a.mp3", "b.mp3"])
ranked = music.rank(candidates, target_bpm=128, target_duration=18, target_energy=0.7)
pick = music.plateau(ranked)      # recommended + fallback + honest note
```

## Fit, not fashion

Match the *character and edit*, in this order:

1. **Energy curve** — does the track build where the edit builds?
2. **Tempo** — a 96 BPM edit against a 160 BPM track forces double-time cutting
   unless you want that contrast on purpose.
3. **Drop placement** — the climax must land on a drop (or a deliberate silence).
4. **Texture** — clean synth vs distorted guitars vs orchestral; this is character
   work, not chart work.
5. **Licence** — record it (`user_owned`, `royalty_free`, `platform_library`,
   `trending_audio`, `unknown`) and mention the restriction to the user.

## Structure mapping

From `sections`, build the edit plan:

```
quiet 0.0–4.0      → setup shots, slow drift, no flashes
build 4.0–9.5      → cut every 1–2 beats, introduce shake
peak  9.5–14.0     → climax: biggest stack on the drop onset
peak  14.0–16.0    → hold one frame, let the audio tail carry the exit
```

## Reporting to the user

Always include: name, artist, genre if known, **why** (measured or musical
reason), recommended entry/exit times, BPM with its confidence, and the licence
caveat. Never state a track's stream counts or chart position unless a source is
quoted.

## Anti-patterns

| Don't | Do |
| --- | --- |
| "This is trending, use it" | "128 BPM measured, drop at 9.5 s, fits your climax at 10 s" |
| Guess a BPM from a genre | Measure, or say `unmeasured` |
| Cut a 40 s track to 15 s mid-phrase | Choose the 15 s window that contains a full phrase + drop |
| Ignore copyright | Flag the licence class every time |
