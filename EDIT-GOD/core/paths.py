"""Filesystem layout resolution for EDIT GOD.

Everything the skill writes at runtime lives under a single workspace root so
that user media is never modified and generated artifacts stay out of git.

Resolution order for the workspace (first match wins):

1. ``--workspace`` CLI flag (passed in by the caller)
2. ``EDITGOD_WORKSPACE`` environment variable
3. ``workspace_root`` in ``config/settings.yaml``
4. ``<repo>/workspace``
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_ROOT.parent

CONFIG_DIR = SKILL_ROOT / "config"
MODULES_DIR = SKILL_ROOT / "modules"
PROFILES_DIR = SKILL_ROOT / "profiles"
TEMPLATES_DIR = SKILL_ROOT / "templates"
EXAMPLES_DIR = SKILL_ROOT / "examples"
SCRIPTS_DIR = SKILL_ROOT / "scripts"
DOCS_DIR = SKILL_ROOT / "docs"

DEFAULT_SETTINGS_FILE = CONFIG_DIR / "settings.yaml"


def workspace_dir(override: str | os.PathLike[str] | None = None,
                  config_value: str | os.PathLike[str] | None = None) -> Path:
    """Return (and create) the workspace root directory."""
    if override:
        path = Path(override).expanduser()
    elif os.environ.get("EDITGOD_WORKSPACE"):
        path = Path(os.environ["EDITGOD_WORKSPACE"]).expanduser()
    elif config_value:
        path = Path(config_value).expanduser()
        if not path.is_absolute():
            path = SKILL_ROOT / path
    else:
        path = SKILL_ROOT / "workspace"
    path.mkdir(parents=True, exist_ok=True)
    return path


def session_id(label: str | None = None) -> str:
    """A sortable, filesystem-safe session identifier."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if not label:
        return stamp
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", label.strip()).strip("-").lower()
    return f"{stamp}-{slug}" if slug else stamp


def session_dir(workspace: Path, sid: str) -> Path:
    path = workspace / "sessions" / sid
    path.mkdir(parents=True, exist_ok=True)
    return path


def subdir(base: Path, *parts: str) -> Path:
    path = base.joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_stem(path: str | os.PathLike[str]) -> str:
    """Filename stem reduced to ``[A-Za-z0-9._-]`` for use in artifact names."""
    stem = Path(path).stem or "media"
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", stem).strip("-")
    return cleaned or "media"


def rel_to_repo(path: Path) -> str:
    """Human-readable path: repo-relative when inside the repo, else absolute."""
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)
