# Character direction presets

These files are **creative direction presets**, not encyclopaedia entries.

* `gojo.json`, `toji.json`, `dio.json`, `goku.json` encode the aesthetic
  direction the user described in their brief (palette, motion, effect family,
  mood). Each carries `verified: false` and a fact noting that the direction is
  user-provided artistic guidance, **not** a canon verification.
* Any factual claim about a character must be added with a source:

```python
from core import character
profile = character.load("profiles/characters/gojo.json")
character.add_fact(profile, "fact you actually verified", source="https://…",
                   confidence="reported")
character.save(profile, "profiles/characters")
```

## Fields that matter for an edit

| Field | Effect on the cut |
| --- | --- |
| `grade` | global colour chain |
| `palette` | accents, text colour, light leaks, thumbnail |
| `motion` | shake probability, cut rate |
| `effects` | effect family used at the climax |
| `mood` | tone of the text elements and the plan language |
| `symbols` | props/motifs worth cutting to |
| `music_energy` | target energy for the music finder |
| `angle` | the single emotional read of the edit |

## Creating one

```bash
python scripts/edit_god.py profile --character --character-traits "space,energy,anime" \
    --name "Gojo"
python scripts/edit_god.py profile --character --list
python scripts/edit_god.py profile --character --show gojo
```

The generator prints its `reasoning`: one line per trait, so a reviewer can see
*why* the grade is cold and why the climax carries `rgb_split`.
