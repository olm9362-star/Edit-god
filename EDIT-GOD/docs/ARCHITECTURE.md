# Architecture

```
EDIT-GOD/
├── SKILL.md                  agent contract (rules, stages, modes, honesty)
├── README.md                 human documentation
├── VERSION · CHANGELOG.md · requirements.txt
├── config/                   settings.yaml · effects_presets.yaml · color_grades.yaml
├── core/                     the implementation (one responsibility per module)
├── modules/                  11 knowledge documents + registry.json
├── scripts/                  10 CLIs (thin wrappers over core/)
├── profiles/                 creators/ (measured DNA) · characters/ (direction presets)
├── templates/                project, plan, DNA, briefs, research, music
├── examples/                 synthetic demo assets + walkthrough
├── docs/                     architecture, limitations
├── tests/                    pytest suite (unit + integration + render)
└── workspace/                everything generated at runtime (git-ignored)
```

## Data flow

```
                 ┌──────────────┐
   reference ───▶│  analysis    │──▶ analysis.json ──▶ style_profile ──▶ profiles/creators/*.json
                 │ media/scenes │                                      │
                 │ motion       │                                      ▼
                 └──────────────┘                            Creator DNA (match/evolve/fuse)
                                                                       │
   music ───────▶ audio ───────▶ beats.json ─────────────┐             │
                                                         ▼             ▼
   brief ───────▶ character ──▶ character.json ──▶ creative_engine.compose ──▶ plan.json/md
                                                         ▲             │
   research ────▶ research.Ledger ───────────────────────┘             ▼
   memory ──────▶ memory.Memory ───────────────────────────▶ timeline.build ──▶ timeline.json
                                                                       │
                                                                       ▼
                                              render (segments → blocks → concat → mux) ──▶ final.mp4
                                                                       │
                                                                       ▼
                                                quality_control.inspect ──▶ score + fixes
                                                                       │
                                                              orchestrator.revise
                                                                       │
                                                                       ▼
                                                       deliver ──▶ EDIT_GOD_REPORT.md
```

## Module responsibilities

| Core module | Responsibility | Key invariant |
| --- | --- | --- |
| `paths` / `config` | workspace layout, settings merging | no third-party YAML dependency |
| `capabilities` | tool detection | never assume ffmpeg/numpy exist |
| `ffmpeg` | process wrapper, probing | ffprobe optional (stderr fallback) |
| `media` | frame sampling, stats | tiny frames → cheap maths |
| `motion` | phase-correlation motion | reports `measured: false` without numpy |
| `scenes` | shot detection | adaptive threshold per clip |
| `audio` | BPM/beats/drops/sections | every number from samples |
| `analysis` | the analyzer pipeline | metrics carry method + confidence |
| `style_profile` | Creator DNA | no unverified numbers |
| `character` | trait → direction | facts require sources; reasoning recorded |
| `research` | sourced ledger | rejects unsourced entries |
| `music` | measure + rank | "reported" ≠ "measured" |
| `creative_engine` | concept, arc, hook | provenance for every direction field |
| `timeline` | model, builder, edits | validates before render |
| `effects` | filtergraph builders | validated against the local build |
| `render` | three-pass render | every command logged |
| `quality_control` | measurement + score | evidence per check |
| `virality` | structural review | no reach predictions |
| `memory` | preferences | audit trail of changes |
| `pool` | footage inventory | one entry per usable window |
| `orchestrator` | eleven-stage session | resumable, honest stop conditions |

## Why tiny frames

All perceptual analysis decodes to 64–96 px wide grayscale frames. A 60-second
1080×1920 clip becomes ~480 frames of ~5 KB instead of gigabytes of RGB. Cut
detection, shake, flash and luma statistics are all scale-invariant enough to
survive this, and the pure-Python fallback stays usable when numpy is absent.

## Why three render passes

`xfade` needs known offsets; `concat` needs identical stream parameters. Joining
transitional segments into blocks and hard-concatenating the blocks keeps every
cut exactly where the director put it, instead of accumulating drift. Each pass
is a separate ffmpeg invocation, so a failure is localised and the argv is in
`render_log.json`.

## Determinism

Timeline building is seeded with the session id + project title: re-running the
same inputs reproduces the same creative choices (window offsets use a
low-discrepancy sequence). This makes quality regressions attributable.

## Extension points

1. **New effect** — add a builder to `core/effects.py`, register it in `BUILDERS`
   and `REQUIRES`, then validate with `scripts/apply_effects.py --graph <name>`.
2. **New grade** — add a chain to `GRADES` (+ `GRADE_REQUIRES` if needed).
3. **New analysis metric** — compute it in the relevant core module and surface it
   in `analysis.build_style_profile` with method + confidence.
4. **New stage** — add to `orchestrator.STAGES` and give it an idempotent method
   that writes into `artifacts/` and calls `self._note(...)`.
5. **New research source** — normalise into `research.Finding` (URL + date
   required) instead of writing free text into prompts.
