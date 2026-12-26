"""Trend Hunter + Music Finder research ledger.

The skill is allowed to research TikTok/YouTube/Instagram trends only through
tools that actually exist (web search, page fetches, files the user provides).
This module is the *enforcement layer* for the "never invent data" rule:

* every finding must carry a source URL, a source name and a capture date;
* statistics are optional strings copied from the source, never computed or
  guessed by the agent;
* entries without a source are rejected, not "assumed";
* staleness is computed from the capture date so old trends are labelled.

The ledger is plain JSON: the agent appends what it verified, the report
exports it with provenance, and nothing else can enter the pipeline.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SCHEMA = "editgod.research.v1"
KINDS = ("trend", "music", "audio_format", "effect", "hashtag", "character",
         "editor", "platform_behaviour", "reference_video")
CONFIDENCE = ("verified", "reported", "user_provided", "unverified")


class ResearchError(ValueError):
    """A finding was rejected for missing provenance."""


@dataclass
class Finding:
    kind: str
    title: str
    source_url: str
    source_name: str
    captured_at: str
    summary: str = ""
    metrics: dict[str, str] = field(default_factory=dict)   # verbatim from the source
    confidence: str = "reported"
    tags: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "title": self.title, "source_url": self.source_url,
            "source_name": self.source_name, "captured_at": self.captured_at,
            "summary": self.summary, "metrics": self.metrics,
            "confidence": self.confidence, "tags": self.tags, "extra": self.extra,
        }

    def age_days(self, today: _dt.date | None = None) -> int | None:
        try:
            captured = _dt.date.fromisoformat(self.captured_at[:10])
        except (ValueError, TypeError):
            return None
        today = today or _dt.date.today()
        return (today - captured).days

    def is_stale(self, max_age_days: int = 30,
                 today: _dt.date | None = None) -> bool:
        age = self.age_days(today)
        return age is None or age > max_age_days


class Ledger:
    """A file-backed collection of sourced findings."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.findings: list[Finding] = []
        if self.path.exists():
            self._load()

    # -- IO ----------------------------------------------------------------- #
    def _load(self) -> None:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        for raw in data.get("findings", []):
            try:
                self.findings.append(Finding(**raw))
            except TypeError:
                continue

    def save(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": SCHEMA,
            "updated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "count": len(self.findings),
            "findings": [f.to_dict() for f in self.findings],
        }
        self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                             encoding="utf-8")
        return self.path

    # -- writing ------------------------------------------------------------ #
    @staticmethod
    def _coerce(finding: dict[str, Any]) -> Finding:
        """Build a Finding from a plain dict, rejecting it with a clear reason."""
        if not isinstance(finding, dict):
            raise ResearchError(f"a finding must be an object, got {type(finding).__name__}")
        data = dict(finding)
        url = str(data.get("source_url") or "").strip()
        if not str(data.get("source_name") or "").strip():
            # the source name is derivable from the URL; never invent one
            data["source_name"] = urlparse(url).netloc if url else ""
        missing = [key for key in ("kind", "title", "source_url", "captured_at")
                   if not str(data.get(key) or "").strip()]
        if missing:
            raise ResearchError(
                f"finding '{data.get('title') or '?'}' is missing {', '.join(missing)}: "
                "every finding needs a kind, a title, a real source_url and a captured_at date")
        unknown = sorted(set(data) - set(Finding.__dataclass_fields__))
        if unknown:
            raise ResearchError(f"finding '{data.get('title')}' has unknown fields: "
                                f"{', '.join(unknown)}")
        return Finding(**data)

    def add(self, finding: dict[str, Any] | Finding, require_source: bool = True) -> Finding:
        entry = finding if isinstance(finding, Finding) else self._coerce(finding)
        self._validate(entry, require_source)
        # de-duplicate on url+title
        for existing in self.findings:
            if (existing.source_url == entry.source_url
                    and existing.title.lower() == entry.title.lower()):
                return existing
        self.findings.append(entry)
        return entry

    def add_many(self, items: list[dict[str, Any]]) -> list[Finding]:
        return [self.add(item) for item in items]

    @staticmethod
    def _validate(entry: Finding, require_source: bool) -> None:
        if entry.kind not in KINDS:
            raise ResearchError(f"kind must be one of: {', '.join(KINDS)}")
        if entry.confidence not in CONFIDENCE:
            raise ResearchError(f"confidence must be one of: {', '.join(CONFIDENCE)}")
        if require_source:
            if not entry.source_url or not re.match(r"^https?://", entry.source_url):
                raise ResearchError(
                    f"'{entry.title}': a real source URL is required — the skill does not "
                    "record trends it cannot cite"
                )
            host = urlparse(entry.source_url).netloc
            if not entry.source_name:
                entry.source_name = host
            if not entry.captured_at:
                raise ResearchError(f"'{entry.title}': captured_at date is required")
        for key, value in entry.metrics.items():
            if not isinstance(value, str):
                raise ResearchError(
                    f"metric '{key}' must be a string copied from the source, got "
                    f"{type(value).__name__}"
                )

    # -- reading ------------------------------------------------------------ #
    def by_kind(self, kind: str) -> list[Finding]:
        return [f for f in self.findings if f.kind == kind]

    def fresh(self, max_age_days: int = 30) -> list[Finding]:
        return [f for f in self.findings if not f.is_stale(max_age_days)]

    def summary(self, max_age_days: int = 30) -> dict[str, Any]:
        kinds: dict[str, int] = {}
        for finding in self.findings:
            kinds[finding.kind] = kinds.get(finding.kind, 0) + 1
        return {
            "total": len(self.findings),
            "by_kind": kinds,
            "fresh": len(self.fresh(max_age_days)),
            "stale": len(self.findings) - len(self.fresh(max_age_days)),
            "verified": len([f for f in self.findings if f.confidence == "verified"]),
        }

    def to_markdown(self, max_age_days: int = 30) -> str:
        lines = ["# Research ledger", ""]
        age_note = f"entries older than {max_age_days} days are marked stale"
        lines += [f"_Every row has a source. {age_note.capitalize()}._", ""]
        for kind in KINDS:
            items = self.by_kind(kind)
            if not items:
                continue
            lines.append(f"## {kind.replace('_', ' ').title()}")
            lines.append("")
            lines.append("| Finding | Source | Captured | Confidence | Notes |")
            lines.append("| --- | --- | --- | --- | --- |")
            for item in items:
                stale = " (stale)" if item.is_stale(max_age_days) else ""
                metrics = ", ".join(f"{k}={v}" for k, v in item.metrics.items())
                summary = (item.summary or "").replace("|", "/")
                lines.append(
                    f"| {item.title} | [{item.source_name}]({item.source_url}) | "
                    f"{item.captured_at}{stale} | {item.confidence} | "
                    f"{metrics or summary} |"
                )
            lines.append("")
        if not self.findings:
            lines.append("_No findings recorded yet._")
        return "\n".join(lines)

    def music_candidates(self) -> list[dict[str, Any]]:
        """Extract music candidates recorded during research."""
        return [f.to_dict() for f in self.by_kind("music")]

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "summary": self.summary(),
                "findings": [f.to_dict() for f in self.findings]}


def from_search_results(results: list[dict[str, Any]], kind: str,
                        captured_at: str | None = None,
                        confidence: str = "reported") -> list[dict[str, Any]]:
    """Normalise search results into ledger entries (source required).

    ``results`` must contain ``title`` and ``url`` (as returned by a real search
    tool) — anything else is dropped rather than guessed.
    """
    captured = captured_at or _dt.date.today().isoformat()
    out: list[dict[str, Any]] = []
    for item in results:
        url = item.get("url") or item.get("link")
        title = item.get("title") or item.get("name")
        if not url or not title:
            continue
        out.append({
            "kind": kind,
            "title": str(title)[:200],
            "source_url": str(url),
            "source_name": urlparse(str(url)).netloc,
            "captured_at": captured,
            "summary": str(item.get("snippet") or item.get("description") or "")[:400],
            "metrics": {},          # never inferred: only copied verbatim later
            "confidence": confidence,
            "tags": list(item.get("tags") or []),
        })
    return out
