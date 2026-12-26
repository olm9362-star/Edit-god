# Module — Trend Hunter

**Purpose.** Know what is working *right now* — using only sources you actually
opened, with dates, and without a single invented statistic.

**Code.** `core/research.py` (sourced ledger that rejects unsourced entries) ·
CLI `scripts/edit_god.py research`

## The rule that makes this module trustworthy

Trends are the easiest place to hallucinate. This module refuses:

```python
from core import research
ledger = research.Ledger("workspace/research/ledger.json")
ledger.add({"kind": "trend", "title": "3-second hook edits", "source_url": "", …})
# → ResearchError: a real source URL is required
```

Also enforced: `metrics` values must be strings *copied* from the source, so the
tool can never compute a "views" figure it did not read.

## Workflow

1. **Search** with whatever web tool the session provides. Query the *current*
   month/year and prefer recent results:
   `"best edits december 2026 tiktok format"`, `"anime edit trends this month"`,
   `"audio trend reels week 52 2026"`, plus platform names the user cares about.
2. **Open** the promising results and read them. Only what you read is citable.
3. **Record** each finding with source, date, confidence:

```bash
cat > findings.json <<'JSON'
{"findings": [
  {"kind": "trend", "title": "Fast-cut 7-second loops", "summary": "…",
   "source_url": "https://example.com/article", "source_name": "example.com",
   "captured_at": "2026-12-26", "confidence": "reported", "metrics": {},
   "tags": ["tiktok", "short"]}
]}
JSON
python scripts/edit_god.py research --add findings.json --show
```

4. **Age it.** Anything older than 30 days is marked stale (`ledger.summary()`),
   because a trend you cannot date is a rumour.
5. **Use it as input, not as an order.** The plan's `research` block records the
   ledger summary; trends never override the character, the music fit or the
   quality bar.

## What to look for (checklist)

* Hook length that is working (first 1–3 s).
* Audio formats: original sound vs licensed track vs sped-up/sped-down.
* Editing grammar: cut rate, text style, transition families.
* Formats: single character focus vs ensemble, POV vs montage, loop vs payoff.
* Caption conventions (length, placement, safe margins on 9:16).
* What is *saturated* — the fastest way to look generic is to copy the peak.

## Search hygiene

* Cite the page you opened, not a search-result snippet you did not read.
* Never state platform numbers ("this format gets 2M views") unless the number is
  quoted from a source and the source is named in the sentence.
* Distinguish three layers in the plan:
  **verified** (you read it) · **reported** (a source claims it) ·
  **creative hypothesis** (your idea — label it as such).

## Anti-patterns

| Don't | Do |
| --- | --- |
| "AI edits are trending with 400% growth" | "No sourced trend data in this session; direction is craft-based" |
| Chase every trend in one edit | Borrow one format idea, keep the style coherent |
| Treat a 2023 article as current | Check `is_stale()`; re-search |
| Let trends replace the character | Character first, trend as packaging |
