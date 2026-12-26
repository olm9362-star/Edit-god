# Changelog

All notable changes to EDIT GOD. Format: [Keep a Changelog](https://keepachangelog.com/),
versioning: semver.

## [1.0.0] — 2026-12-26

First functional release. Everything below is implemented and exercised by the
test suite; nothing is a stub.

### Added
- **Universal Video Analyzer** (`core/analysis.py`): shots, pacing, camera motion
  via phase correlation, shake/whip/ramp proxies, flash detection, cut
  classification, colour statistics + palette, optional OCR typography, audio
  structure, cut⇄beat sync, keyframes and contact sheets. Every metric carries
  method + confidence; unmeasurable items report `measured: false`.
- **Music analysis** (`core/audio.py`): mono decode, spectral-flux onsets,
  autocorrelation tempo with octave correction, beat tracking with phase search,
  gated RMS sections and drop detection. numpy path and pure-Python fallback.
- **Creator DNA** (`core/style_profile.py`): profiles from measurements, weighted
  fusion, evolution, validation, and direction mapping with grade suggestion.
- **Character Intelligence** (`core/character.py`): trait→direction rule table with
  recorded reasoning; sourced-fact policy; presets for Gojo/Toji/DIO/Goku as
  explicitly user-provided creative direction.
- **Trend Hunter** (`core/research.py`): file-backed ledger that rejects unsourced
  findings, keeps metrics verbatim, marks stale entries and exports Markdown.
- **Music Finder** (`core/music.py`): local measurement + ranking with written
  reasons, external candidate schema that separates *reported* from *measured*,
  licence caveats.
- **Effects Master** (`core/effects.py`): 22 validated filtergraph builders, 12
  grades, 40 transitions, parameter bundles, side-input support, graph compiler
  with namespaced labels.
- **Edit Director** (`core/creative_engine.py`, `core/timeline.py`): concept, hook
  design, time-budgeted narrative arc, intensity curves, beat-grid cut placement,
  executable timeline with strict validation and editing operations
  (retime/cap-flash/remove-effect/set-grade).
- **Video Engine** (`core/render.py`): three-pass render (segments → xfade blocks →
  concat → two-pass loudnorm mux), per-command logging, duration verification.
- **Quality Control** (`core/quality_control.py`): format, A/V, ebur128 loudness,
  flash-rate safety, cut reconstruction against the plan, beat sync, black/frozen
  frame detection, style conformance — weighted score plus actionable fixes.
- **Virality Engine** (`core/virality.py`): structural scoring of hook, retention,
  impact, shareability and platform fit with no reach predictions.
- **Creator Memory** (`core/memory.py`): persistent dials, bilingual feedback
  parsing, ratings, audit trail, forget/reset.
- **Orchestrator** (`core/orchestrator.py`): resumable 11-stage sessions, four
  modes, research ledger integration, auto-revision loop, delivery report.
- **CLIs**: `doctor`, `analyze_video`, `extract_frames`, `detect_scenes`,
  `detect_beats`, `create_timeline`, `apply_effects`, `render_video`,
  `quality_check`, `edit_god` — all with `--json` and meaningful exit codes.
- **Docs**: `SKILL.md` (agent contract), 11 module documents + registry,
  architecture and limitations, templates, demo generator, pytest suite.

### Added (1.0.0 follow-up)
- `scripts/get_ffmpeg.py`: installs a working ffmpeg without root — GitHub static
  build first, `imageio-ffmpeg` wheel fallback — into `tools/ffmpeg/bin/`, which
  `core.capabilities` now prefers. `--check`, `--from`, `--force`, `--json`.
- `core/nlu.py` + `scripts/faz.py` (+ `edit_god.py faz`): one pt-BR sentence
  becomes a full edit. Parses subject/partners, quoted focus phrase,
  style-match ("mesmo jeito", "mesmas transições"), "essa música", duration,
  orientation and "só o plano"; prints the reading before running.
- `entrada/` inbox convention (media git-ignored, `LEIA-ME.md` explaining the
  filename rules) so no flags are needed at all.
- `--musica-de SEGUNDOS`: uses a window of the track and re-measures the beat
  grid on exactly those seconds (`audio.decode_to_wav` gained start/duration).
- `focus_text` direction key: a quoted phrase lands where asked (`--frase-em`) or
  on the climax, and `text_elements` now keeps each title on the block it was
  written for (hook title → hook, climax label → climax).

### Added (1.0.0 follow-up 3)
- `faz.py --quadrado/--square` and NLU support for `quadrado`, `1:1`,
  `1080x1080` → 1080x1080@30 (square edits were impossible before).
- `faz.py --frase-dur`: hold on-screen copy for N seconds. A focus phrase now
  spans every block it covers instead of blinking for a single 0.5 s cut.
- `--clipe/--musica/--ref` accept a folder and expand it into the media inside.

### Fixed (1.0.0 follow-up 3)
- On-screen text never reached the pixels unless the planner happened to add a
  `typography` effect: titles and phrases were dropped silently. The renderer now
  adds the effect and takes `at`/`until`/size from the segment text.
- A label written for the whole edit could land past the end of a short block
  (`at` > duration), which also drew nothing. It is now clamped inside the block.

### Added (1.0.0 follow-up 2)
- `scripts/olhar.py`: take a GitHub URL, a video file or a folder, measure the
  edit, save its creator DNA and print the `faz.py` command that reproduces the
  style. `--musica/--fazer` runs it immediately; failures are diagnosed (404 =
  missing/private, 403 = GitHub app without access, empty repo).
- `faz.py --perfil`: reuse an already-measured DNA profile instead of
  re-analysing the reference on every run.

### Fixed
- Cut detection now runs on colour frames (one `rgb24` decode pass; gray frames
  are derived), so hue-only cuts — invisible in grayscale — are detected. The
  unused second sampling rate (`rgb_fps`) was removed and the `sampling` block
  reports `difference_space` / `motion_space` explicitly.
- `doctor.py --selftest` built a timeline that violated its own overlap
  invariant and failed its own validation; the fixture now matches the geometry
  rule (`prev.end == next.start + transition`).
- `quality_control._match_times` omitted `tolerance`/`planned` when no cuts were
  detected, crashing the cut-accuracy check with `KeyError`; both branches now
  return the same shape.
- `edit_god.py memory|research|profile` ignored `--json` and mixed human text
  into the output; every subcommand now emits one JSON document and rejections
  are reported (`REJECTED: …`, exit 2 when nothing was accepted).
- `--override width/height/fps/crf/preset/…` was silently ignored (media keys
  never reached the timeline builder); they are now split into `settings.media`.
- `research.Ledger.add` raised `TypeError` on plain dicts without `source_name`;
  it now derives the host from the URL and rejects malformed findings with a
  readable `ResearchError`.
- An invalid session mode silently fell back to `creator`; it now raises.
- `revise` said "no fixes were needed" whenever the score was already above the
  ship threshold, hiding the fixes QC had actually proposed; it now reports the
  threshold, the count and the issues left unapplied.
- A requested duration below 2.5 s was silently raised to 2.5 s; the plan now
  records `duration_note` and adds the adjustment to its risk list.
- A `--music` path that does not exist was ranked and announced as the pick;
  unusable candidates (`Candidate.usable == False`) are now rejected, the music
  stage reports `blocked` with the reason and the timeline falls back to the
  reference tempo grid.
- `quality_check.py` without `--timeline` graded the file against a 0x0 stub and
  reported a false format failure; it now probes the render, scores it against
  its own format, and marks plan-dependent checks (`cut_accuracy`, `beat_sync`)
  as not-applicable (weight 0, `has_plan=False`) instead of failing them.
- `build_timeline` ignored overrides that the plan had already filled in
  (`--override text=…`), and `discovery` was reported "skipped" even when the
  supplied reference produced a measured style profile. Overrides are now passed
  through and discovery is marked done with that profile.
- Added `examples/quickstart.sh`: a tested, copy-pasteable stage-by-stage run
  (demo media → analysis → DNA → timeline → render → QC → memory).

### Notes
- ffprobe is optional: probing falls back to parsing `ffmpeg -i` stderr.
- ffmpeg can be obtained without root via `pip install imageio-ffmpeg`.
- Verified on Python 3.11 with a static ffmpeg 9.0 build (libx264, libass,
  frei0r) and numpy 2.4.
