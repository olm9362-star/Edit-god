# Creator DNA profiles

Each `*.json` file here is a **measured** style profile: numbers produced by
`core/analysis.py` from a real video file, plus provenance.

| File | What it is |
| --- | --- |
| `_schema.json` | JSON Schema the profiles must satisfy |
| `_template.json` in `templates/creator_dna.json` | Blank profile to fill from a real analysis |
| `demo-reference.json` | Example built from `examples/make_demo_assets.py` output — real measurements of a synthetic clip, useful as a format reference |

## Creating a profile

```bash
python scripts/analyze_video.py my_reference.mp4 --out workspace/refs/ref1
python scripts/edit_god.py profile --analyze workspace/refs/ref1/analysis.json \
    --name "ref1" --creator "Editor name"
```

Or via the API:

```python
from core import analysis, style_profile
report = analysis.analyze("ref.mp4", "workspace/refs/ref1")
profile = style_profile.from_analysis(report, name="ref1", creator="Editor name")
style_profile.validate(profile)      # [] means valid
style_profile.save(profile, "profiles/creators")
```

## Rules

1. **No hand-written numbers.** If you did not measure it, leave `null`.
2. **`verified: true` requires a source** in `provenance.sources` (enforced by
   `style_profile.validate`).
3. **Name files by slug** (`matu.json`, `jjk-amv.json`) — the id must match
   `^[a-z0-9-]+$`.
4. **A hypothesis is not a profile.** If you only have a description of an
   editor's style, keep it in `notes` with `verified: false` and say so in the plan
   risks.
5. **Respect the creator.** A profile describes reproducible technique, never a
   licence to re-upload or copy their edit.

## Combining

```bash
python scripts/edit_god.py profile --fuse matu.json jjk-amv.json --name "matu x jjk"
python scripts/edit_god.py profile --evolve matu.json --name "matu evolved"
python scripts/edit_god.py profile --list
```
