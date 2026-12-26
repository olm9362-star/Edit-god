# EDIT GOD — Ultimate AI Video Editor

An autonomous editing intelligence that **analyses real footage, learns editing
grammar, directs a cut and renders actual vertical videos** with ffmpeg — then
measures the result and fixes what it can.

It is not a prompt that describes editing. It is ~6k lines of working Python with
CLIs, tests and a documented honesty contract.

```
study everything · master every style · create something better
```

---

## Install

```bash
cd EDIT-GOD
python -m venv .venv && source .venv/bin/activate     # optional
pip install -r requirements.txt

# ffmpeg: use your system package, or get a static build with pip (no root):
pip install imageio-ffmpeg

python scripts/doctor.py            # what can this machine actually do?
python scripts/doctor.py --selftest # render a 2s proof clip
```

`scripts/doctor.py` prints ffmpeg/ffprobe/numpy availability, which of the 22
effects are renderable, whether the config parses and whether the folder layout is
intact. Nothing in the skill assumes a tool exists — it degrades or refuses with
an actionable message (`docs/LIMITATIONS.md`).

## Quickstart (60 seconds, no assets needed)

```bash
# 1. generate synthetic demo footage + a 120 BPM click track
python examples/make_demo_assets.py --out workspace/demo_assets

# 2. analyse the reference edit
python scripts/analyze_video.py workspace/demo_assets/reference_edit.mp4 \
    --out workspace/demo_assets/ref --summary

# 3. run the whole pipeline: analysis → character → music → plan → timeline →
#    render → quality control → auto-fix → report
python scripts/edit_god.py run \
    --reference workspace/demo_assets/reference_edit.mp4 \
    --source workspace/demo_assets/sources/wide-dark.mp4 \
    --source workspace/demo_assets/sources/hero-blue.mp4 \
    --source workspace/demo_assets/sources/impact-red.mp4 \
    --source workspace/demo_assets/sources/speed-gold.mp4 \
    --music workspace/demo_assets/sources/music_120bpm.wav \
    --character "Gojo" --traits "space,energy,anime" \
    --mode godmode --label my-first-edit
```

You get a session folder with `plan.md`, `timeline.json`, `final.mp4`,
`quality_report.md`, `virality.md` and `EDIT_GOD_REPORT.md`.

## Real workflow with your own footage

```bash
# reference video you love (optional but recommended)
python scripts/analyze_video.py my_ref.mp4 --out workspace/refs/ref1
python scripts/edit_god.py profile --analyze workspace/refs/ref1/analysis.json \
    --name "ref1" --creator "Editor name"

# music: measure it (BPM, beats, drops, sections)
python scripts/detect_beats.py track.mp3 --out workspace/music/track --csv

# one long video? cut from its own shots
python scripts/edit_god.py run \
    --source gameplay.mp4 --split-shots \
    --music track.mp3 --character "Toji" --traits "dark,brutal" \
    --mode godmode
```

## CLI map

| Command | What it does |
| --- | --- |
| `scripts/doctor.py` | capability report + optional render self-test |
| `scripts/analyze_video.py` | universal analyzer → `analysis.json`/`.md`, keyframes, contact sheet |
| `scripts/extract_frames.py` | frames at timestamps / evenly / per shot + contact sheet |
| `scripts/detect_scenes.py` | shot list, pacing, cut sheet CSV |
| `scripts/detect_beats.py` | BPM, beat grid, drops, sections (real DSP) |
| `scripts/create_timeline.py` | build an executable timeline (footage + music + style) |
| `scripts/apply_effects.py` | list/build/apply the 22 effect graphs, 12 grades, 40 transitions |
| `scripts/render_video.py` | render a timeline to MP4 (3 passes, verified) |
| `scripts/quality_check.py` | measure the render: format, sync, loudness, flashes, cuts, sanity |
| `scripts/edit_god.py` | the command centre: `run`, `status`, `sessions`, `memory`, `music`, `research`, `profile` |

Every CLI accepts `--json` for machine-readable output and returns non-zero on
failure (2 = validation/input problem, 3 = missing capability, 4 = missing file,
5 = self-test failure).

## What is actually measured

| Signal | Method |
| --- | --- |
| Cuts / shots | pixel difference + luma-histogram distance, adaptive threshold |
| Camera shake / whip | phase correlation on downscaled frames |
| Flashes | per-frame luma spikes with return to baseline |
| Colour | luma, saturation, warmth, quantised palette |
| BPM / beats / drops | spectral-flux onsets, autocorrelation tempo, gated RMS sections |
| Cut ⇄ beat sync | nearest-beat distance per cut |
| Delivery quality | ffprobe + `blackdetect`/`freezedetect` + `ebur128` + re-detected cuts |

Every metric carries `method` and `confidence`; anything unmeasurable reports
`measured: false` with the reason.

## The four modes

| Mode | Stops after |
| --- | --- |
| `analyst` | analysis + plan (no render) |
| `creator` | plan + executable timeline (no render unless asked) |
| `godmode` | full pipeline incl. render, QC, auto-revision, delivery report |
| `experimental` | godmode with a deliberately non-default curve/climax to explore grammar |

## Effect inventory (all renderable)

`shake_impact`, `shake_directional`, `shake_handheld`, `zoom_pulse`, `zoom_drift`,
`whip_pan`, `flash`, `rgb_split`, `chromatic`, `glow`, `bloom_soft`, `grain`,
`vignette`, `motion_blur`, `afterimage`, `glitch`, `light_leak`, `sharpen`,
`soft_focus`, `letterbox`, `typography` + 12 colour grades + 40 `xfade`
transitions. Bundles: `clean`, `anime_hyperkinetic`, `dark_impact`,
`golden_drama`, `glitch_tech`.

```bash
python scripts/apply_effects.py --list
python scripts/apply_effects.py --graph glow --intensity 0.8
python scripts/apply_effects.py in.mp4 out.mp4 --effect grade --effect rgb_split \
    --param name=neon --intensity 0.8
```

## Memory

```bash
python scripts/edit_god.py memory --feedback "gostei, mas quero mais velocity e menos flashes"
python scripts/edit_god.py memory --forget dials.glow
python scripts/edit_god.py memory --reset
```

Dials: `shake`, `velocity`, `flashes`, `glow`, `grain`, `cut_rate`,
`transition_softness`, `typography`, `grade_strength`. Every change is logged with
the sentence that caused it; the file is plain JSON in `workspace/memory/`.

## Repository layout

```
SKILL.md      agent contract      core/      implementation (22 modules)
modules/      11 knowledge docs   scripts/   10 CLIs
config/       settings + presets  profiles/  measured DNA + character presets
templates/    project/plan/DNA    examples/  synthetic demo + walkthrough
tests/        pytest suite        docs/      architecture + limitations
workspace/    generated at runtime (git-ignored)
```

Details: `docs/ARCHITECTURE.md`. Limits: `docs/LIMITATIONS.md`.

## Tests

```bash
python -m pytest tests -q                     # 198 fast tests (~25 s)
python -m pytest tests -q --run-render        # 207 tests, incl. real renders (~30 s)
python -m pytest tests -q -k virality         # one module
```

The suite builds its own media with ffmpeg (a 4-shot reference, a 100 BPM click
track, three source clips) and a synthetic 120 BPM bed for the end-to-end
session, so it needs no fixtures you have to download. Render and QC tests are
behind `--run-render` because they encode video.

Coverage: config/capabilities/ffmpeg, analyzer, scene + beat detection, effects
(every filtergraph is compiled and run), timeline geometry and invariants,
audio, music ranking, creator DNA, characters, memory, research provenance,
creative engine, virality, render + quality inspection, orchestrator modes and
the CLI contract.

## Honest limits (short version)

No After Effects: no masking, tracking or particle systems. No streaming or
downloading of copyrighted media. No invented trends, statistics or character
facts — the research ledger rejects unsourced entries and character facts require a
source. Trend/music *discovery* needs a web tool in your session or links from you.
Reach cannot be predicted; the virality report scores structure only.

## Licence

MIT. You are responsible for the rights to footage and music you publish.
