"""EDIT GOD script bootstrap.

Every CLI in ``scripts/`` imports this first so the ``core`` package resolves
whether the script is called from the repo root, from inside the skill folder,
or from an absolute path.
"""

from __future__ import annotations

import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))


def settings_from_args(args) -> dict:
    """Load settings honouring --settings / --workspace / --mode."""
    from core import config

    overrides: dict = {}
    if getattr(args, "workspace", None):
        overrides["workspace_root"] = str(args.workspace)
    if getattr(args, "mode", None):
        overrides["mode_default"] = args.mode
    if getattr(args, "fps", None):
        overrides.setdefault("media", {})["fps"] = int(args.fps)
    if getattr(args, "width", None):
        overrides.setdefault("media", {})["width"] = int(args.width)
    if getattr(args, "height", None):
        overrides.setdefault("media", {})["height"] = int(args.height)
    return config.load_settings(getattr(args, "settings", None), overrides)


def print_json(data) -> None:
    import json

    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def guard(callable_) -> int:
    """Run a CLI body and turn capability/tool errors into readable exits."""
    from core.capabilities import CapabilityError

    try:
        return int(callable_() or 0)
    except CapabilityError as exc:
        print(f"CAPABILITY ERROR: {exc}", file=sys.stderr)
        return 3
    except FileNotFoundError as exc:
        print(f"FILE ERROR: {exc}", file=sys.stderr)
        return 4
    except (ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
