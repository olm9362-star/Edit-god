# Module — Creator Discovery

**Purpose.** Learn the user's taste from the editors they follow — without
inventing anything about people you cannot observe.

**Code.** `core/memory.py` (favourites), `core/style_profile.py` (DNA),
`core/orchestrator.py` stage `discovery` · CLI `scripts/edit_god.py`

## The one question

Ask once, compactly:

> Which editors do you follow and consider references? You can send names, links
> or videos. And for this project: who or what is the edit about — character,
> song, or vibe?

Do not turn this into an interview. Two facts are enough to start.

## Handling each kind of answer

### A. The user sends a video file
Best case — you can measure the style.

```bash
python scripts/analyze_video.py matu_edit.mp4 --out workspace/refs/matu
python scripts/edit_god.py profile --analyze workspace/refs/matu/analysis.json \
    --name "matu edit" --creator "Matu"
python scripts/edit_god.py memory --favourite-creator "Matu"
```

Result: a measured profile (`verified: true`, source = the file) in
`profiles/creators/`.

### B. The user gives a link or a handle
You may open it **only** if a browsing/fetch tool is available in the current
session. If you can read the page, cite it in the research ledger:

```json
{
  "kind": "editor", "title": "Matu — profile", "source_url": "https://…",
  "source_name": "…", "captured_at": "2026-12-26",
  "summary": "what you actually saw", "confidence": "reported", "metrics": {}
}
```

If you cannot open it, say exactly that: *"I can't open that profile in this
session — send a clip or 3–5 timestamps you love and I'll measure those."*
A style described from a name alone is a guess; label it as one or refuse it.

### C. The user only names an editor
Do not write a fake style analysis. Options, in order:

1. Ask for one representative clip.
2. Search the web (if the tool exists) for *public descriptions* of their editing
   and record each with a URL + date; mark it `reported`.
3. Proceed with a neutral direction and say so in the plan's `risks`.

## Building the profile

A profile can only claim what was measured (`style_profile.validate` enforces
this). Fill it incrementally:

```bash
python scripts/edit_god.py profile --list
python scripts/edit_god.py profile --show matu
python scripts/edit_god.py profile --fuse matu jjk_amv --name "matu x jjk"
python scripts/edit_god.py profile --evolve matu --name "matu evolved"
```

## Beyond one reference

* Several references from the *same* editor → analyse each, then
  `style_profile.fuse` with weights reflecting how representative each is.
* A *style* rather than a person ("anime hyper-kinetic") → build one profile per
  reference and average.
* A creator whose edits deliberately vary → keep two profiles ("calm", "hype")
  and choose per project; do not average away the contrast.

## Anti-patterns

| Don't | Do |
| --- | --- |
| "Matu uses whip transitions and 180 BPM" (unverified) | "The clip you sent has 1.9 cuts/s, 0 whips, 128 BPM" |
| Copy the reference's cuts 1:1 | Reproduce *grammar* (cut rate, shake level, palette), invent new sequencing |
| Average every profile into mush | Fuse 2–3 compatible profiles with explicit weights |
| Store opinions as measurements | Keep hypotheses in `notes` with `verified: false` |
