# Module — Edit Director

**Purpose.** Decide the whole cut — scenes, cuts, transitions, speed, effects,
grade, climax — and write it as an executable timeline. The user should not be
asked about individual effects.

**Code.** `core/creative_engine.py` (concept, arc, hook), `core/timeline.py`
(model, builder, operations) · artifacts `plan.md`, `timeline.json`

## Decisions and their inputs

| Decision | Driven by |
| --- | --- |
| Duration | music length, user request, concept density |
| Cut points | beat grid, intensity curve, min/max shot length |
| Shot order | source pool energy match, no immediate repeats, variety |
| Speed | shot duration vs available window (slow-mo stretch below 1.0×) |
| Transitions | style `blend_share`, intensity, flash preference |
| Effects per shot | label (hook/build/climax/outro), intensity, character family, bundle |
| Grade | character/style colour labels → `suggest_grade` |
| Hook | first shot ≤ 1.2 s, first cut on beat 1–2, motion in frame one |
| Climax | `climax_position` (default 0.72), drops, strongest beat |
| Ending | one held frame, effects stripped back, audio tail |

## The timeline contract

```json
{
  "index": 4, "start": 4.981, "end": 5.6, "duration": 0.619,
  "source": "clips/hero.mp4", "source_in": 2.03, "source_out": 2.65, "speed": 1.0,
  "intensity": 0.92, "label": "climax", "energy": 0.88,
  "transition_in": {"type": "fadewhite", "duration": 0.12},
  "effects": [{"name": "grade", "params": {"name": "cold", "strength": 0.9}},
              {"name": "zoom_pulse", "params": {"decay": 5.5}}],
  "text": {"text": "GOJO", "at": 0.2, "until": 1.6},
  "notes": "musical drop — punch-in and split land together"
}
```

Semantics that make it executable:

* `start` is the **cut point** (on the beat).
* `end = next_start + transition_in.duration_of_next` — a transition overlaps
  *forward*, so the outgoing shot keeps frames for the blend while the cut still
  happens exactly on the beat.
* `source_in/out` are absolute seconds in the source file; `speed` divides the
  played length (`(out-in)/speed` must cover `duration`).
* Validation (gaps, overlaps, ranges, unknown effects, transition names) runs
  before rendering and blocks the render on failure.

## Intensity curve

`intensity_curve(position, mode, climax)` — `arc` (default): strong hook, small
dip, climb, peak at `climax`, release. Others: `steady`, `wave`, `rising`,
`front_loaded`. The curve sets shot length (`max_shot − (max−min)·I`) and effect
amplitude.

## Directing a shot

1. **Label it** (hook / build / climax / body / outro) — labels drive the effect
   budget.
2. **Choose the shot whose measured motion matches the intensity** — an energetic
   beat with a static shot kills the moment.
3. **Give it one idea**: a punch-in, a whip, a hold. Not three.
4. **Write the note** — the `notes` field explains the intent so a review can
   disagree with the decision.

## Revision operations

```python
timeline.retime_to_beats(timeline, beats, tolerance=0.08)   # snap cuts
timeline.cap_flash_rate(timeline, max_per_second=3.0)       # safety
timeline.remove_effect(timeline, "afterimage")              # remove a problem
timeline.set_grade(timeline, "cinematic", 0.6)              # global look
```

The orchestrator applies these from the QC report automatically, then re-renders.

## Quality bar for a hand-off

* ≥ 4 shots for anything over 4 s; nothing longer than 24 % of runtime.
* ≥ 3 distinct shot lengths.
* All cuts within 80 ms of a beat (or a deliberate off-grid decision, noted).
* One grade, one palette, ≤ 2 transition families.
* Hook under 1.2 s; climax 55–85 %; last frame held ≥ 0.5 s.

## Anti-patterns

| Don't | Do |
| --- | --- |
| Ask "which transition do you want?" per cut | Direct, then show the result |
| Uniform 0.5 s shots throughout | Contrast: fast burst → held breath |
| Effect on every cut | Effects on the 20 % of cuts that matter |
| Cut the climax in the middle of the drop | Cut on the transient, then hold |
| End on a hard cut to black | End on the strongest frame, strip effects |
