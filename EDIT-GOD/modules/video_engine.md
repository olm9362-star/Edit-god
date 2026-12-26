# Module — Video Engine

**Purpose.** Render the timeline into a real MP4 with stable geometry, correct
audio and verified output.

**Code.** `core/render.py` · CLIs `scripts/render_video.py`,
`scripts/apply_effects.py`

## Three passes

```
timeline.json
   │
   ├─ pass 1  one ffmpeg command per segment
   │          -ss/-t seek · scale+crop to 9:16 · fps · setpts (speed) · effect graph
   │          → segments/seg_000.mp4 … (CRF 16 intermediates)
   │
   ├─ pass 2  xfade blocks + hard-cut concat
   │          consecutive segments joined by a transition are rendered as one block,
   │          blocks are concatenated → video_concat.mp4
   │
   └─ pass 3  audio: trim music · fade in/out · two-pass loudnorm · aac
              mux + faststart → final.mp4 → probe verification
```

Why blocks: `xfade` needs known offsets, `concat` needs identical streams. Mixing
them naively desynchronises the cut from the beat. Grouping transition segments
and hard-concatenating the groups keeps every cut exactly where the director put
it.

## Command surface

```bash
python scripts/render_video.py workspace/timeline.json --out out/edit.mp4
python scripts/render_video.py timeline.json --music track.mp3 --json
python scripts/render_video.py timeline.json --no-intermediates   # smaller workspace
```

Programmatically:

```python
from core import render, timeline as tl
tl_obj = tl.Timeline.load("timeline.json")
result = render.render(tl_obj, "out/edit.mp4", "work/",
                       music="music.mp3", progress=lambda s, f: print(s, f))
print(result.duration, result.probe["streams"], result.log_path)
```

## Delivery defaults (override in `config/settings.yaml`)

| Setting | Default | Notes |
| --- | --- | --- |
| Resolution | 1080×1920 | 9:16 vertical |
| FPS | 30 | 60 for fast gaming/action |
| Codec | libx264, CRF 18, `yuv420p`, `+faststart` | plays everywhere |
| Audio | AAC 192 kbps, 48 kHz, −14 LUFS integrated, TP −1.5 dBFS | social loudness |
| Intermediates | CRF 16, `veryfast` | quality loss kept imperceptible |

## Speed and audio

* `speed < 1` = slow motion (the builder uses it when a shot is shorter than the
  beat). PTS is divided by speed; audio comes from the music bed, so no atempo is
  needed.
* Loudness is measured with `ebur128`/`loudnorm` **twice**: first pass measures,
  second applies with `linear=true` when the gain fits the true-peak ceiling,
  otherwise dynamic limiting. The choice is written to `render_log.json`.
* No music → an `anullsrc` track is added so the container always has audio.

## Failure modes and what the engine does

| Symptom | Cause | Behaviour |
| --- | --- | --- |
| `missing source` | path in timeline gone | `RenderError("preflight")`, no partial output |
| `timeline is not renderable` | validation problems | lists every problem, exits non-zero |
| `No such filter` | ffmpeg build lacks an effect | `EffectUnavailable` at graph build; use `--effect` alternatives or update ffmpeg |
| `No space left` | intermediates | use `--no-intermediates`, lower resolution in settings |
| Duration drift warning | container/rounding | recorded in `result.warnings`, then QC measures the file |

## Verification

`render_log.json` records every argv. After muxing the engine probes the delivered
file and warns if the duration drifts > 3 % from the timeline. The full
verification (cuts, loudness, flashes, sync) is `scripts/quality_check.py`.

## Manual delivery (no ffmpeg on this machine)

If ffmpeg is unavailable, the engine cannot render — but the timeline is the
deliverable:

```bash
python scripts/edit_god.py run --mode creator ...   # plan + timeline, no render
```

Hand the user `timeline.json` plus the exact command
(`python scripts/render_video.py timeline.json`) and the install hint from
`scripts/doctor.py` (`pip install imageio-ffmpeg` works without root).
