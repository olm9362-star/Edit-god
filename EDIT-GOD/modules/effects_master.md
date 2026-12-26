# Module — Effects Master

**Purpose.** Know exactly which technique to apply, with what parameters, at what
moment — and have it render.

**Code.** `core/effects.py` (22 builders + 12 grades + 40 xfade transitions),
`config/effects_presets.yaml` (bundles) · CLI `scripts/apply_effects.py`

## Inventory

### Camera
| Effect | Builder | Parameters | Use when |
| --- | --- | --- | --- |
| Impact shake | `shake_impact` | `decay` 3–9, `freq` 8–18, `scale` | cut lands on a hard accent |
| Directional shake | `shake_directional` | `axis` x/y, `rotate`, `decay` | impact has a direction (hit, fall) |
| Handheld | `shake_handheld` | `freq` 1–3 | tension, documentary feel |
| Punch-in | `zoom_pulse` | `amount` 0.6–1.4, `decay` 5–9 | beat hit, drop |
| Ken burns | `zoom_drift` | `amount`, `direction` in/out | held shots, builds |
| Whip pan | `whip_pan` | `direction` | transition between two energies |

### Visual
`flash` (`duration` 0.04–0.1, `strength`) · `rgb_split` (`scale`) · `chromatic` ·
`glow` · `bloom_soft` · `grain` (`scale`) · `vignette` · `motion_blur` ·
`afterimage` · `glitch` (`rate`) · `light_leak` (`hue`) · `sharpen` ·
`soft_focus` · `letterbox` (`ratio`) · `typography` (`textfile`, `size`, `at`,
`until`)

### Colour grades
`neutral`, `cinematic`, `dark`, `neon`, `cold`, `warm`, `vintage`,
`high_contrast`, `anime`, `desaturated`, `bleach`, `teal_orange` — each a real
filter chain (`eq` + `colorbalance` + `curves` + optional texture).

### Transitions (`xfade`)
`fade`, `fadeblack`, `fadewhite`, `dissolve`, `wipe*`, `slide*`, `circleopen`,
`pixelize`, `hblur`, `zoomin`, `radial`, `smooth*`, `sqeeze*`, …

## How to apply

```bash
python scripts/apply_effects.py --list
python scripts/apply_effects.py --graph zoom_pulse --intensity 0.9 --width 1080 --height 1920
python scripts/apply_effects.py in.mp4 out.mp4 --effect grade --effect rgb_split \
    --param name=neon --intensity 0.8
```

Programmatically the timeline builder calls them; bundles override parameters:

```yaml
# config/effects_presets.yaml
bundles:
  anime_hyperkinetic:
    params:
      shake_impact: {decay: 5.5, freq: 16.0, scale: 1.25}
      zoom_pulse: {amount: 1.4, decay: 6.0}
    extra: [afterimage]
```

## Discipline (the part that separates a good edit from a filter demo)

1. **Budget per shot**: max **1 camera effect + 1 visual effect + the grade**.
   Three stacked visual effects already read as mush at 9:16.
2. **Intensity scales with the beat**, not with your enthusiasm: `intensity`
   drives amplitude and should follow the arc (0.2 intro → 0.95 climax → 0.3 outro).
3. **Never two shakes on consecutive cuts** — the second one becomes invisible.
4. **Flashes are punctuation**: 2–3 per edit, on the biggest accents, never above
   3/s (photosensitivity guard).
5. **Grade is global**: one look for the whole edit, strength ≤ 1.0, or the shots
   stop feeling like one piece.
6. **Text**: name/label only, 2–4 words, inside the middle 80 % of the frame.
7. **Restore geometry**: every chain ends at the target resolution — the builders
   already do; keep that contract if you extend them.

## When an effect is unavailable

`effects.validate(name)` raises `EffectUnavailable` with the missing filter. The
builder then falls back to a documented alternative (e.g. `chromatic` instead of
`rgb_split`). Never render something different from what you promised — report it.

## Combo recipes

| Moment | Stack |
| --- | --- |
| Drop hit | `zoom_pulse(amount 1.2, decay 6)` + `rgb_split(scale 1.1)` + `glow` |
| Hard cut on snare | `shake_impact(decay 5.5)` + `flash(0.05)` |
| Build tension | `zoom_drift(0.16)` + `soft_focus` + `grain(0.5)` |
| Character reveal | `grade(cold)` + `vignette` + `zoom_pulse(0.7)` + `typography(name)` |
| Outro release | `light_leak(hue 24)` + `bloom_soft` + one held frame |
| Glitch stutter | `glitch(rate 1.4)` + `rgb_split` + `motion_blur` |
