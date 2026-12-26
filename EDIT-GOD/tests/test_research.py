"""The research ledger must reject anything it cannot cite."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from core import research


def finding(**overrides) -> dict:
    base = {
        "kind": "trend",
        "title": "Fast-cut 7 second loops",
        "source_url": "https://example.com/trends",
        "source_name": "",
        "captured_at": "2026-12-20",
        "summary": "short loops with an immediate hook",
        "metrics": {},
        "confidence": "reported",
    }
    base.update(overrides)
    return base


def test_add_requires_a_source_url(tmp_path: Path):
    ledger = research.Ledger(tmp_path / "ledger.json")
    with pytest.raises(research.ResearchError):
        ledger.add(finding(source_url=""))
    with pytest.raises(research.ResearchError):
        ledger.add(finding(source_url="not-a-url"))
    assert ledger.findings == []


def test_add_requires_capture_date(tmp_path: Path):
    ledger = research.Ledger(tmp_path / "ledger.json")
    with pytest.raises(research.ResearchError):
        ledger.add(finding(captured_at=""))


def test_metrics_must_be_verbatim_strings(tmp_path: Path):
    ledger = research.Ledger(tmp_path / "ledger.json")
    with pytest.raises(research.ResearchError):
        ledger.add(finding(metrics={"views": 1200000}))
    entry = ledger.add(finding(metrics={"views": "\"1.2M\" — quoted from the article"}))
    assert entry.metrics["views"].startswith('"1.2M"')


def test_unknown_kind_and_confidence_rejected(tmp_path: Path):
    ledger = research.Ledger(tmp_path / "ledger.json")
    with pytest.raises(research.ResearchError):
        ledger.add(finding(kind="rumour"))
    with pytest.raises(research.ResearchError):
        ledger.add(finding(confidence="certain"))


def test_source_name_defaults_to_host(tmp_path: Path):
    ledger = research.Ledger(tmp_path / "ledger.json")
    entry = ledger.add(finding())
    assert entry.source_name == "example.com"


def test_dedupe_on_url_and_title(tmp_path: Path):
    ledger = research.Ledger(tmp_path / "ledger.json")
    ledger.add(finding())
    ledger.add(finding())
    assert len(ledger.findings) == 1


def test_staleness_and_summary(tmp_path: Path):
    ledger = research.Ledger(tmp_path / "ledger.json")
    old = (dt.date.today() - dt.timedelta(days=120)).isoformat()
    ledger.add(finding(captured_at=old, title="Old trend",
                       source_url="https://example.com/old"))
    ledger.add(finding(captured_at=dt.date.today().isoformat(), title="New trend",
                       source_url="https://example.com/new", confidence="verified"))
    summary = ledger.summary(max_age_days=30)
    assert summary["total"] == 2
    assert summary["fresh"] == 1
    assert summary["stale"] == 1
    assert summary["verified"] == 1
    assert ledger.by_kind("trend")
    markdown = ledger.to_markdown()
    assert "Old trend" in markdown and "stale" in markdown
    assert "https://example.com/new" in markdown


def test_persistence(tmp_path: Path):
    path = tmp_path / "ledger.json"
    ledger = research.Ledger(path)
    ledger.add(finding())
    ledger.save()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema"] == research.SCHEMA
    reloaded = research.Ledger(path)
    assert len(reloaded.findings) == 1
    assert reloaded.findings[0].title == "Fast-cut 7 second loops"


def test_from_search_results_drops_incomplete_rows():
    results = [
        {"title": "Real result", "url": "https://site.example/a", "snippet": "text"},
        {"title": "No url"},
        {"url": "https://site.example/b"},
    ]
    entries = research.from_search_results(results, kind="music", captured_at="2026-12-26")
    assert len(entries) == 1
    assert entries[0]["source_name"] == "site.example"
    assert entries[0]["metrics"] == {}


def test_music_candidates_accessor(tmp_path: Path):
    ledger = research.Ledger(tmp_path / "ledger.json")
    ledger.add(finding(kind="music", title="Track X", source_url="https://sound.example/x"))
    ledger.add(finding(kind="trend", title="Other", source_url="https://sound.example/y"))
    candidates = ledger.music_candidates()
    assert len(candidates) == 1 and candidates[0]["title"] == "Track X"
