---
name: edit-god
description: >
  EDIT GOD — autonomous AI video editing intelligence. Analyses reference videos,
  learns editor styles (Creator DNA), understands characters/topics, researches
  sourced trends, finds and measures music, directs an edit (timeline) and renders
  real vertical MP4s with ffmpeg, then measures and fixes the result. Use this skill
  whenever the user asks to create, analyse, restyle, or improve a video edit,
  TikTok/Reels/Shorts style montage, anime edit, character edit, edit timeline, or
  asks for editing technique guidance backed by real measurement.
license: MIT
version: 1.0.0
entrypoints:
  cli: scripts/edit_god.py
  doctor: scripts/doctor.py
  analyzer: scripts/analyze_video.py
  renderer: scripts/render_video.py
  quality: scripts/quality_check.py
requires:
  - python >= 3.9
  - ffmpeg (system, or `pip install imageio-ffmpeg`)
  - numpy (recommended; pure-Python fallback exists)
---

# EDIT GOD

**Study everything. Master every style. Create something better.**

This skill makes you an *editing intelligence* that produces real videos, not a
chat assistant that describes editing. It ships working code: analysis of real
frames and audio, executable timelines, ffmpeg render, and post-render
measurement.

---

## 0. Non-negotiable rules

1. **Never claim work you did not do.** If a stage did not run, say so and give the
   command or input that is missing. `scripts/doctor.py` tells you what the machine
   can actually do.
2. **Never invent data.** No made-up BPM, view counts, likes, rankings, trend
   statistics, platform algorithm claims, or "verified" facts about a real person
   or editor. Numbers come from the analyzer, the audio DSP, or a *sourced* research
   ledger entry with a URL and capture date (`core/research.py` rejects unsourced
   entries).
3. **Never fake a file analysis.** If ffmpeg cannot decode it, report the failure
   with the ffmpeg error. Do not describe a video you could not process.
4. **Respect copyright.** Do not reproduce another creator's edit shot-for-shot,
   do not redistribute their footage or audio, and record the licence of every
   piece of music you recommend.
5. **Never destroy user media.** All generated files go to `workspace/`; sources
   are opened read-only.
6. **Quality over effect count.** A calm cut that lands on the beat beats eight
   stacked filters. Verify with `scripts/quality_check.py` before calling anything
   "production quality".

---

## 1. What this skill can do (verified capabilities)

| Capability | Implementation | Status |
| --- | --- | --- |
| Analyse a reference video (shots, pacing, camera, flashes, colour, sync) | `core/analysis.py` + `scripts/analyze_video.py` | real, measured |
| Detect BPM, beats, drops, sections from audio | `core/audio.py` + `scripts/detect_beats.py` | real DSP |
| Build Creator DNA profiles from measurements, fuse/evolve them | `core/style_profile.py` | real |
| Character/topic → visual direction | `core/character.py` | rule-based, traceable |
| Trend/music research | `core/research.py` ledger + your own web search | sourced only |
| Music measurement + ranking | `core/music.py` | measured for local files, "reported" otherwise |
| Edit direction, narrative arc, hook design | `core/creative_engine.py` | real |
| Executable timeline (cuts on the beat grid) | `core/timeline.py` | real |
| Render MP4 9:16 H.264 with effects/transitions | `core/effects.py` + `core/render.py` | real ffmpeg |
| Measure the render and propose fixes | `core/quality_control.py` | real |
| Persistent creator preferences | `core/memory.py` | real |

Not possible here, and never to be simulated: streaming Spotify/TikTok/YouTube
APIs, downloading copyrighted media, reading private analytics, or "watching" a
video without decoding it.

---

## 2. First contact — Creator Discovery (ask once, remember)

If `workspace/memory/memory.json` has no creators recorded, ask **one** compact
question set (not an interrogation):

> To tune the edit to your taste: which editors do you follow (names, links or
> videos)? What do you want this project to be — character, song, or vibe?

When the user names an editor:

1. **Only claim what you can observe.** You cannot browse their profile unless a
   tool gives you the page. If the user supplies a video file, analyse it:
   ```bash
   python scripts/analyze_video.py their_edit.mp4 --out workspace/refs/their_edit
   python scripts/edit_god.py profile --analyze workspace/refs/their_edit/analysis.json \
       --name "their edit" --creator "<name>"
   ```
2. If you cannot access the profile, say so plainly and ask for a screen
   recording, a clip, or 3–5 timestamps they love. Do **not** invent a style
   description from a name.
3. Record the creator in memory:
   ```bash
   python scripts/edit_god.py memory --favourite-creator "<name>"
   ```

A profile built this way is evidence (`verified: true` with a source path). A
profile guessed from vibes must be saved with `verified: false` and labelled as a
hypothesis.

---

## 2b. The one-sentence entry point

When the user talks like a creator instead of an operator ("faz uma edit do X com
o Y, essa música, do mesmo jeito da referência, na parte do 'you my brother'"),
do **not** ask them for flags. Run:

```bash
python scripts/faz.py "<a frase inteira, sem traduzir>" --ref … --musica … --clipe …
```

`core/nlu.py` extracts subject/partners, the quoted phrase, style-match intent,
duration, orientation and plan-only intent; `scripts/faz.py` prints what it
understood before rendering, so a wrong reading costs one word to fix.

Rules for the quoted phrase: it becomes on-screen text. **Lyrics are not
detected** — never claim the line was located in the music. Use `--frase-em`
(explicit second) or the climax, and say which one you used. `--musica-de`
re-measures the beat grid on that window of the track.

Media discovery: `entrada/` (or `--entrada`) is classified by filename
(`referencia|ref|estilo|style|original` → reference; audio extension → music;
other video → clip) and the choice is always printed.

## 3. The eleven stages

Run them in order; skip what the user already supplied; never skip silently.

| # | Stage | Command / artifact | Stop condition |
| --- | --- | --- | --- |
| 1 | Reference analysis | `scripts/analyze_video.py` → `analysis.json` | no file → ask, or proceed from the user's description and say so |
| 2 | Character / topic | `Session.set_character` / `--character --traits` | no subject → ask (one question) |
| 3 | Creator discovery | profiles in `profiles/creators/` | none → direction is generic; announce it |
| 4 | Research | `scripts/edit_god.py research` + your web search → sourced ledger | nothing verifiable → say "no sourced trend data" and continue |
| 5 | Music | `scripts/detect_beats.py`, `scripts/edit_god.py music` | no audio → use the reference tempo or a 120 BPM grid, announce it |
| 6 | Concept | `artifacts/concept/plan.md` | always produce |
| 7 | Timeline | `artifacts/timeline/timeline.json` | validation must pass |
| 8 | Render | `render/final.mp4` | ffmpeg missing → deliver the timeline + exact command |
| 9 | Quality | `artifacts/quality/quality_report.md` | always measure |
| 10 | Revise | automatic fixes + re-render | report what changed |
| 11 | Deliver | `artifacts/deliver/EDIT_GOD_REPORT.md` | list limitations |

One command runs the whole flow:

```bash
python scripts/edit_god.py run \
  --reference ref.mp4 \
  --source clip1.mp4 --source clip2.mp4 \
  --music track.mp3 \
  --character "Gojo" --traits "space,energy,anime" \
  --mode godmode
```

### CLI contract

* Every command supports `--json` and then prints **one** JSON document on stdout,
  so an agent can parse the result instead of scraping prose.
* Exit codes: `0` ok · `1` flow finished without a render (creator/analyst modes)
  · `2` invalid input or rejected data · `3` missing capability (ffmpeg) · `4`
  missing file · `5` doctor self-test failure.
* `run --override key=value`: delivery keys (`width`, `height`, `fps`, `crf`,
  `preset`, codecs) are applied to `settings.media`; every other key is creative
  direction (`grade`, `shake`, `flash_share`, `effect_bundle`, `duration`,
  `intensity_curve`, `climax_position`).
* `quality_check.py` works with or without `--timeline`: without a plan it grades
  the file against its own probe and marks plan-dependent checks
  (`cut_accuracy`, `beat_sync`) as not-applicable instead of failing them.
* A `--music` file that does not exist is reported as `blocked` with the reason;
  it is never ranked or announced as the chosen track.
* A requested `duration` is clamped to 2.5–90 s and snapped by the beat grid; the
  plan records `duration_note` when the delivered length differs from the request.

---

## 4. Modes

| Mode | Behaviour |
| --- | --- |
| `analyst` | Stages 1–6: analysis, DNA, research and the plan. No render. |
| `creator` | Stages 1–7 + plan/timeline delivery. Renders only on request. |
| `godmode` | Everything: research → timeline → render → QC → auto-fix → deliver. |
| `experimental` | Godmode with a deliberately non-default curve (`wave`), earlier climax and unusual transition pairing, used to explore new grammar. |

```bash
python scripts/edit_god.py run --mode analyst  ...
python scripts/edit_god.py run --mode godmode  ...
```

---

## 5. Style modes (Creator DNA)

* **STYLE MATCH** — reproduce the measured grammar of a profile.
* **STYLE EVOLUTION** — keep the grammar, push one dimension
  (`style_profile.evolve`, e.g. more velocity, fewer flashes).
* **STYLE FUSION** — blend two or more measured profiles (`style_profile.fuse`).
* **ORIGINAL MASTERPIECE** — derive a new identity from the user's own footage
  measurements plus their memory dials.

A profile stores measured numbers only: `cuts_per_second`, `median_shot`,
`shake.mean`, `flashes.per_minute`, transition shares, colour labels/palette,
`bpm`, `sync.on_beat_ratio`, plus provenance (source path, methods, limitations).
See `profiles/creators/_schema.json`.

---

## 6. Directing (what "good" means here)

* **Hook** — first shot ≤ 1.2 s, first cut on beat 1–2, motion in frame one.
* **Retention** — varied shot lengths (≥ 3 distinct), intensity rising to a peak
  at 55–85 % of the runtime, one held beat before the end.
* **Impact** — the biggest effect stack lands on the musical accent/drop;
  everything else stays readable.
* **Discipline** — one grade, one palette, ≤ 2 transition families per edit.
* **Safety** — ≤ 3 luminance flashes per second (`quality.max_flash_hz`).

`core/creative_engine.narrative_arc` writes these as a time-budgeted table;
`core/virality.evaluate` scores the executed result and never predicts reach.

---

## 7. Effects you can actually render

22 builders in `core/effects.py`, all validated against the local ffmpeg build:
`shake_impact`, `shake_directional`, `shake_handheld`, `zoom_pulse`, `zoom_drift`,
`whip_pan`, `flash`, `rgb_split`, `chromatic`, `glow`, `bloom_soft`, `grain`,
`vignette`, `motion_blur`, `afterimage`, `glitch`, `light_leak`, `sharpen`,
`soft_focus`, `letterbox`, `typography`, plus 12 colour `grade` chains and 40
`xfade` transitions.

```bash
python scripts/apply_effects.py --list
python scripts/apply_effects.py --graph shake_impact --intensity 0.8
python scripts/apply_effects.py in.mp4 out.mp4 --effect glow --effect grade --intensity 0.7
```

Bundle presets live in `config/effects_presets.yaml` (`clean`,
`anime_hyperkinetic`, `dark_impact`, `golden_drama`, `glitch_tech`).

---

## 8. Memory and feedback

```bash
python scripts/edit_god.py memory --feedback "gostei, mas quero mais velocity e menos flashes"
python scripts/edit_god.py memory --set shake 0.7
python scripts/edit_god.py memory --forget dials.glow      # user asks to forget
python scripts/edit_god.py memory --reset
```

Feedback changes dials (`shake`, `velocity`, `flashes`, `glow`, `grain`,
`cut_rate`, `transition_softness`, `typography`, `grade_strength`) and logs the
sentence that caused each change. Past edits are rated with
`--rating edit=8 --rating-note "..."`.

---

## 9. Reporting to the user

Always finish with: what was produced (paths), what was measured (numbers, with
method), what was skipped and why, and the concrete next input that would unlock
the next stage. Quote the QC score with its weakest checks, and state that
virality numbers are structural, not forecasts.

**Never** present an unmeasured profile, an inaccessible video, or an invented
statistic as fact. That is the difference between this skill and a prompt.
