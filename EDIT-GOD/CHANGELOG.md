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
- Added `examples/quickstart.sh`: a tested, copy-pasteable stage-by-stage run
  (demo media → analysis → DNA → timeline → render → QC → memory).

### Notes
- ffprobe is optional: probing falls back to parsing `ffmpeg -i` stderr.
- ffmpeg can be obtained without root via `pip install imageio-ffmpeg`.
- Verified on Python 3.11 with a static ffmpeg 9.0 build (libx264, libass,
  frei0r) and numpy 2.4.
