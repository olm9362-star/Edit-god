# Limitations — what EDIT GOD cannot do (and what it does instead)

Being explicit here is part of the skill's contract. Every item below is enforced
in code, not just documented.

## Environment

| Requires | Without it | What the tool does |
| --- | --- | --- |
| ffmpeg | nothing decodes, nothing renders | `scripts/doctor.py` reports it; install with `pip install imageio-ffmpeg` (no root needed) or a system package. Analysis/rendering exit with a capability error instead of pretending. |
| ffprobe | slightly less detailed probing | parses `ffmpeg -i` stderr into the same `MediaInfo` structure |
| numpy | slower, coarser analysis | pure-Python fallbacks for frames/beats; camera-motion analysis is reported as `measured: false` |
| pytesseract + pillow | no OCR | typography is reported as `measured: false` with the install hint |
| libx264 | no H.264 output | `scripts/doctor.py` lists available encoders; render fails with the missing-encoder message |

## Analysis

* **Intent is not measurable.** Shake, blur, "speed ramp" and transition *types*
  are measured proxies of motion energy. The analyzer never claims an editor used
  a specific plugin or preset.
* **Sampling is lossy by design.** Cuts shorter than ~1/8 s can be merged at the
  default 8 fps sampling; flashes shorter than one frame at the delivery rate can
  be missed. Methods and sample rates are always reported.
* **Blends vs hard cuts** can be mislabelled when a fade completes inside one
  sampling interval.
* **Cut detection uses colour + luma histograms** on downscaled RGB frames. Two
  consecutive shots with the same palette and composition (e.g. a locked-off
  interview) can be merged; the shot count is a measurement, not a ground truth.
* **Requested durations are clamped** to 2.5–90 s and quantised by the beat grid
  when music is supplied. The plan records `duration_note` whenever the number
  differs from what was asked for.
* **Typography** needs OCR; stylised captions are frequently missed.
* **No semantic understanding.** The tool measures brightness, motion, colour and
  rhythm — not "this shot is sad". Story-level claims must come from you or the
  user.

## Research and trends

* **No private APIs.** No Spotify/TikTok/YouTube/Instagram credentials are used and
  none are requested. Trend and music discovery depends on a web search/fetch tool
  being available in the session, or on links the user provides.
* **No invented statistics.** `core/research.py` rejects entries without a real URL
  and capture date, and only accepts metric strings copied from the source.
* **Staleness is explicit.** Findings older than 30 days are marked stale.
* **Reach is not predictable.** `core/virality.py` scores structure only.

## Music

* Releases are **not** downloaded or streamed.
* BPM/beats are measured only for files that exist locally.
* External candidates carry title/artist/link and optionally a *reported* BPM with
  its source; the tool never guesses.
* Licensing is the user's responsibility — the tool records a licence class and
  the caveat for each candidate.

## Rendering

* Effects are ffmpeg filters: no After Effects-style masking, tracking, rotoscoping,
  particle systems, 3D camera or per-object motion blur. `glow`, `glitch`,
  `light_leak`, `afterimage` are convincing approximations, not AE plugins.
* **Transitions** are `xfade` families. A true "whip" or "match cut" requires
  hand-matched frames; the builder approximates them with blur + translate.
* Speed ramps are implemented as slow-motion stretches per segment; arbitrary
  in-shot curve ramps are approximated (documented in `core/motion.py`).
* One side-input effect per segment (`light_leak`); stacking two would need a
  different graph shape and is rejected with a clear error.
* Rendering is CPU-bound: expect roughly 3–6× realtime at 1080×1920 with several
  effects. Lower the resolution for drafts.

## Creator DNA and characters

* A profile is only as good as the reference it was measured from: one clip is one
  data point.
* Characters are **creative direction**, not canon. Facts need sources; the tools
  refuse to store unattributed claims (`character.add_fact` raises).
* No automatic face/scene recognition: the tool cannot identify who is on screen.

## Orchestration

* A stage that lacks its input is marked `blocked` or `skipped` with the missing
  input named — never `done`.
* Auto-revision only applies the fixes the QC report can justify (flash capping,
  beat retiming, grade lift, effect removal, audio compression). Creative problems
  ("this concept is boring") are flagged for a human decision.

## Legal and ethical

* Do not use this tool to reproduce another creator's edit shot-for-shot, to
  remove watermarks, or to publish copyrighted footage or audio without rights.
* Flash density is capped at 3/s by default for photosensitivity safety.
* Rendered videos are watermarked only if you add text; attribution is the user's
  responsibility.
