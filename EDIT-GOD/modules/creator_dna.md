# Module — Creator DNA

**Purpose.** Convert references into reusable, measurable style profiles, and use
them in four modes: match, evolution, fusion, original.

**Code.** `core/style_profile.py` · `profiles/creators/_schema.json`

## Anatomy of a profile

```json
{
  "schema": "editgod.creator_dna.v1",
  "id": "matu",
  "name": "matu edit",
  "verified": true,
  "pacing":    {"cuts_per_second": 1.9, "median_shot": 0.42, "label": "fast"},
  "shake":     {"mean": 0.31, "max": 0.72, "shots_with_shake": 9},
  "flashes":   {"per_minute": 14.0, "share_of_cuts": 0.18},
  "transitions": {"hard_cut_share": 0.62, "flash_share": 0.18, "blend_share": 0.12},
  "camera":    {"whip_shots": 3, "speed_ramp_shots": 5},
  "colour":    {"labels": ["dark", "vivid", "cool"], "palette": ["#0b1020", "#3b7dd8"]},
  "music":     {"bpm": 128.0, "drop_count": 2},
  "sync":      {"on_beat_ratio": 0.86, "median_abs_offset": 0.04},
  "structure": {"intro": {"avg_shot": 0.9}, "climax": {"avg_shot": 0.3}},
  "signature": ["1.9 cuts/s → fast pacing", "moderate camera shake (mean 0.31)", "…"],
  "provenance": {"sources": ["workspace/refs/matu/analysis.json"],
                 "methods": ["pixel+histogram", "phase-correlation"],
                 "limitations": []}
}
```

`signature` is the human-readable sentence list; `provenance` is what makes the
profile defensible.

## Creating one

```bash
python scripts/edit_god.py profile --analyze analysis.json --name "ref" --creator "Name"
```

or programmatically:

```python
from core import style_profile
profile = style_profile.from_analysis(report, name="matu edit", creator="Matu")
style_profile.validate(profile)          # empty list = valid
style_profile.save(profile, "profiles/creators")
```

Never hand-write numbers you did not measure. If you must start from a template,
keep `verified: false` and put the belief in `notes`.

## The four modes

| Mode | Call | Behaviour |
| --- | --- | --- |
| Style match | `to_direction([p], mode="style_match")` | Reproduces pacing/shake/flash shares/grade |
| Style evolution | `style_profile.evolve(p, more={"shake": {"mean": 1.25}, "transitions": {"flash_share": 0.7}})` | Same grammar, one dimension pushed |
| Style fusion | `style_profile.fuse([p1, p2], weights=[0.6, 0.4])` | Weighted numeric blend, union of labels/palette |
| Original | Profiles + `memory` dials as constraints, never as a template | New identity from the user's own footage |

Evolution is where taste improves on the reference: usually *more* velocity and
*less* flashing reads better than the original, because clarity carries impact.

## How direction is derived

`to_direction` maps a profile to the timeline direction:

* `_pacing_target.cuts_per_second` → shot-length bounds (min ≈ 45 % of median,
  max ≈ 220 % of median, capped so at least ~4 shots survive);
* `shake.mean` → impact-shake probability;
* `transitions.flash_share` → how often a cut becomes a white flash;
* colour labels + luma/sat/warmth → grade via `suggest_grade` (nearest ideal);
* `music.bpm` → target BPM for the music finder.

## Quality bar

* Provenance present; `verified: true` only with at least one source.
* Transition shares sum to ≈ 1.0.
* Signature lines readable in one pass.
* If two profiles disagree wildly (0.4 vs 2.6 cuts/s), do not fuse them — ask
  which energy the project wants.
