# Module — Character Intelligence

**Purpose.** Make the edit belong to the subject: palette, motion, palette,
symbols and text that fit the character or topic — derived from a brief and
traceable rules, never from invented canon.

**Code.** `core/character.py` · presets in `profiles/characters/`

## Inputs

A brief with whichever of these the user provides:

```json
{
  "name": "Gojo",
  "traits": ["space", "energy", "anime"],
  "brief": "the untouchable strongest; calm then explosive",
  "facts": [{"fact": "uses Limitless/Infinity", "source": "user brief",
             "confidence": "user_provided"}],
  "angle": "focus on the moment he stops joking",
  "grade": null, "motion": null
}
```

```bash
python scripts/edit_god.py profile --character --character-traits "space,energy,anime" \
    --name "Gojo"
```

## What the module produces

* `grade` — the colour direction (`cold`, `neon`, `dark`, …)
* `palette` — 3 hex anchors for thumbnails, text and light leaks
* `motion` — 0..1 energy that drives shake probability and cut rate
* `effects` — the effect family that carries the character
* `mood`, `symbols`, `music_energy`, `angle`
* `reasoning` — one line per trait explaining the consequence
* `confidence`, `verified` — how much this is evidence vs interpretation

## Trait → direction (excerpt)

| Traits | Grade | Motion | Effect family |
| --- | --- | --- | --- |
| space, distortion, anime | cold / neon | 0.5–0.7 | rgb_split, glitch, glow, zoom_drift |
| dark, sombrio, brutal | dark / high_contrast | 0.6–0.85 | grain, vignette, shake_impact, flash |
| speed, energia, hype | neon | 0.9–0.95 | whip_pan, afterimage, zoom_pulse |
| dourado, gold, dramatic | warm | 0.55 | glow, light_leak, grain |
| horror, terror | desaturated | 0.45 | grain, vignette, handheld shake |
| calm, melancholic | cinematic | 0.25 | zoom_drift, soft_focus |

Full table: `core/character.py: TRAIT_RULES`.

## Facts policy

* User statements → `confidence: "user_provided"`.
* Page you actually read → `confidence: "reported"` + the URL in `source`.
* Anything else → do **not** store. If the user asks for canon details, do a
  sourced lookup or say you cannot verify them in this session.
* A profile is `verified` only when every stored fact has a source.

## Turning a character into an edit

1. Pick **one angle** — a single emotional read is stronger than a montage of
   everything the character does.
2. Choose the palette anchor: what colour dominates the frame the user remembers?
3. Choose motion: does the character *move* or *arrive*? Movement → shake/whips;
   arrival → slow drifts, punch-ins on single accents.
4. Choose the climax: the most recognisable moment belongs at 65–80 % of the edit.
5. Keep text to a name or a 2–4 word line; nothing explains the character.

## Presets

`profiles/characters/*.json` ships *creative direction presets* (including the
user's own examples: Gojo, Toji, DIO, Goku). They are explicitly labelled as
user-provided artistic direction, **not** verified canon facts. Enhance them with
`add_fact(...)` only when you have a source.

## Anti-patterns

| Don't | Do |
| --- | --- |
| "Gojo is canonically 190 cm, so…" (unverified) | Use the user's brief or omit |
| Stack every effect the character could justify | Pick one family, execute it precisely |
| Reuse the same preset for every project | Start from the preset, override 1–2 dimensions |
| Explain the character in on-screen text | Let framing, colour and rhythm carry it |
