# Module — Creator Memory

**Purpose.** Remember the user's taste across projects, learn from explicit
feedback, and let them inspect, edit, export or delete everything.

**Code.** `core/memory.py` · CLI `scripts/edit_god.py memory`
· file `workspace/memory/memory.json`

## What is stored

```json
{
  "creators": [{"name": "Matu", "profile": "matu", "affinity": 0.8}],
  "music": {"approved": [], "rejected": [], "target_bpm": null},
  "effects": {"preferred": ["glitch"], "avoided": ["afterimage"]},
  "dials": {"shake": 0.55, "velocity": 0.7, "flashes": 0.25, "glow": 0.4,
             "grain": 0.3, "transition_softness": 0.4, "typography": 0.35,
             "cut_rate": 0.6, "grade_strength": 0.7},
  "colours": {"favourite_grades": [], "palette": []},
  "format": {"width": 1080, "height": 1920, "fps": 30, "duration_target": 20},
  "ratings": [{"edit": "gojo-v3", "score": 8, "note": "…"}],
  "history": [{"kind": "feedback", "text": "mais velocity e menos flashes", "at": "…"}]
}
```

`history` is the audit trail: every dial change names the sentence that caused it.

## Learning from feedback

```bash
python scripts/edit_god.py memory \
  --feedback "gostei desse estilo, mas quero mais velocity e menos flashes"
```

Result:

```json
{
  "understood": [
    {"clause": "quero mais velocity", "dial": "velocity", "delta": 0.15, "value": 0.65},
    {"clause": "menos flashes", "dial": "flashes", "delta": -0.25, "value": 0.15}
  ],
  "unknown": [],
  "changes": {"velocity": 0.65, "flashes": 0.15}
}
```

Portuguese and English markers are both understood (`mais/more`, `menos/less`,
`sem`, `reduzir`, `too much`, `tira`…). Phrases the parser does not understand are
returned in `unknown` — ask the user to rephrase rather than guessing.

## Dials → direction

`to_direction_overrides()` converts dials into timeline overrides:

| Dial | Direction field | Range |
| --- | --- | --- |
| `shake` | `shake` (impact shake probability) | 0.15–1.0 |
| `flashes` | `flash_share` | 0.05–0.45 |
| `grade_strength` | `grade_strength` | 0.35–1.0 |
| `cut_rate` | used by the pacing target | 0–1 |
| `velocity`, `glow`, `transition_softness`, `typography`, `grain` | recorded as `_memory_dials` for effect choice | 0–1 |

## User control

```bash
python scripts/edit_god.py memory --set shake 0.7
python scripts/edit_god.py memory --favourite-creator "Matu"
python scripts/edit_god.py memory --approve-music "Track — Artist"
python scripts/edit_god.py memory --rating gojo-v3=8 --rating-note "hook perfeito"
python scripts/edit_god.py memory --forget dials.glow      # forget one preference
python scripts/edit_god.py memory --reset                  # start over (keeps format)
```

The file is plain JSON — the user can open, edit or delete it outside the tool at
any time. Nothing is sent anywhere.

## Rules

1. **Explicit feedback only.** Never silently "learn" from a single comment about
   one shot; the parser requires an intent marker (`mais/menos/…`).
2. **Show the change.** After applying feedback, quote the before/after dial and
   the sentence that caused it.
3. **Deletion is immediate and total.** `--forget` removes the key; `--reset`
   restores defaults.
4. **Memory never overrides safety.** `max_flash_hz` and loudness targets win over
   user preferences.
5. **Memory is a nudge, not a template.** Dials bias decisions; the character,
   music and footage still drive the edit.
