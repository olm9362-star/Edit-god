# Module — Virality Engine

**Purpose.** Maximise the *structural* ingredients of retention, impact and
shareability — and be explicit that reach is not a controllable output.

**Code.** `core/virality.py` · part of the QC report (`artifacts/quality/virality.md`)

## What is scored (and what is not)

| Lever | Measured from the executed timeline | Weight |
| --- | --- | --- |
| Hook | first-shot length, cuts in the first 2 s, opening intensity, opening effects, early text | 0.28 |
| Retention | shot-length variation, longest shot share, intensity peak position, distinct shot lengths | 0.24 |
| Impact | drops that land on cuts, climax effect count, flash accents, cuts on the beat grid | 0.24 |
| Shareability | distinct sources, palette defined, text density, transition variety, grade consistency | 0.14 |
| Platform fit | 9:16, short-edge ≥ 720, standard fps, runtime sanity | 0.10 |

Never scored or claimed: predicted views, predicted likes, algorithm behaviour,
"viral potential" percentages.

## Reading a report

```
Hook               78/100
  - first shot is 0.98s — immediate visual change
  - 2 cuts in the first 2s
  - opening intensity 0.60
Retention          66/100
  - shot-length variation 0.41 — rhythm changes
  - one shot holds 18% of runtime
Impact             88/100
  - 2/2 musical drops land on a cut
  - climax shot stacks 6 effects
```

Each line is a fact about the cut. Use it to decide the next revision, not to
promise an outcome.

## Fix order (highest leverage first)

1. **Hook** — cut the first shot shorter and land a cut before 1.2 s. If the
   opening frame is static, start mid-action instead.
2. **Impact alignment** — move the biggest effect stack onto the drop; remove
   effects from the two shots before it so the peak reads.
3. **Retention shape** — introduce contrast: two fast shots, then one held frame.
   Uniform 0.4 s cuts feel like a metronome.
4. **Clarity** — one grade, one palette, ≤ 2 transition families.
5. **Platform** — 1080×1920, 30/60 fps, −14 LUFS integrated, title inside the
   middle 80 % of the frame.

## Honest language

| Instead of | Say |
| --- | --- |
| "This will go viral" | "The structure is strong: 0.98 s hook, drops on cuts, varied rhythm" |
| "The algorithm loves 7 s" | "7 s fits the loop format you asked for; I have no sourced platform data" |
| "2.1 M potential views" | *(never)* |
| "Engagement up 30 %" | *(never, unless the user's own analytics say so)* |

## Photosensitivity and safety

`quality.max_flash_hz` (default 3/s) is a hard ceiling. `cap_flash_rate()` removes
excess flashes/fade-white cuts automatically during revision, and the QC report
always states the measured peak rate.

## Anti-patterns

| Don't | Do |
| --- | --- |
| Add a flash on every cut | Reserve flashes for the 2–3 biggest musical accents |
| Front-load 4 effects on frame 1 | One hook device, then build |
| Keep effects through the outro | Strip back at the end so the last image lands |
| Chase trend formats blindly | Borrow one packaging idea, keep the edit coherent |
