"""Configuration loading with a dependency-free YAML fallback.

``config/settings.yaml`` drives every tunable in the skill.  If PyYAML is
installed it is used; otherwise a small parser handles the YAML subset this
repo actually ships (nested mappings, block/inline sequences, inline maps,
scalars, comments).  Keeping the fallback means the skill runs on a bare
Python install with no third-party packages.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from .paths import CONFIG_DIR, DEFAULT_SETTINGS_FILE

_TRUE = {"true", "yes", "on", "y"}
_FALSE = {"false", "no", "off", "n"}
_NULL = {"null", "none", "~", ""}


# --------------------------------------------------------------------------- #
# Minimal YAML subset parser
# --------------------------------------------------------------------------- #
def _strip_comment(line: str) -> str:
    out, quote, escaped = [], None, False
    for ch in line:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\" and quote == '"':
            out.append(ch)
            escaped = True
            continue
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            out.append(ch)
            continue
        if ch == "#" and (not out or out[-1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts, buf, depth, quote, escaped = [], [], 0, None, False
    for ch in text:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and quote == '"':
            buf.append(ch)
            escaped = True
            continue
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            buf.append(ch)
            continue
        if ch in "[{(":
            depth += 1
        elif ch in "]})":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip() != ""]


def _scalar(token: str) -> Any:
    text = token.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        body = text[1:-1]
        if text[0] == '"':
            return body.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
        return body.replace("''", "'")
    low = text.lower()
    if low in _NULL:
        return None
    if low in _TRUE:
        return True
    if low in _FALSE:
        return False
    try:
        return int(text, 10)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _value(token: str) -> Any:
    text = token.strip()
    if text.startswith("[") and text.endswith("]"):
        return [_value(p) for p in _split_top_level(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        result: dict[str, Any] = {}
        for item in _split_top_level(text[1:-1]):
            key, _, raw = item.partition(":")
            result[_scalar(key)] = _value(raw)
        return result
    return _scalar(text)


def _mapping_pair(text: str) -> tuple[str, str] | None:
    """Split ``key: value`` honouring quotes; ``None`` when not a mapping line."""
    quote, escaped = None, False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and quote == '"':
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            continue
        if ch == ":" and (idx + 1 == len(text) or text[idx + 1] in " \t"):
            return _scalar(text[:idx].strip()), text[idx + 1:].strip()
    return None


def parse_yaml(text: str) -> Any:
    """Parse the YAML subset used by the EDIT GOD config files."""
    raw_lines: list[tuple[int, str]] = []
    for line in text.splitlines():
        stripped = _strip_comment(line)
        if not stripped.strip():
            continue
        if stripped.strip() in {"---", "..."}:
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        raw_lines.append((indent, stripped.strip()))
    if not raw_lines:
        return {}

    def parse_block(index: int, indent: int) -> tuple[Any, int]:
        if raw_lines[index][1].startswith("- "):
            return parse_seq(index, indent)
        if raw_lines[index][1] == "-":
            return parse_seq(index, indent)
        return parse_map(index, indent)

    def parse_seq(index: int, indent: int) -> tuple[list[Any], int]:
        items: list[Any] = []
        while index < len(raw_lines):
            cur_indent, content = raw_lines[index]
            if cur_indent < indent or not (content.startswith("-") and
                                           (len(content) == 1 or content[1] in " \t")):
                if cur_indent != indent:
                    break
                break
            body = content[1:].strip()
            index += 1
            if not body:
                if index < len(raw_lines) and raw_lines[index][0] > cur_indent:
                    value, index = parse_block(index, raw_lines[index][0])
                    items.append(value)
                else:
                    items.append(None)
                continue
            pair = _mapping_pair(body)
            if pair is not None:
                key, rest = pair
                node: dict[str, Any] = {}
                if rest:
                    node[key] = _value(rest)
                else:
                    if index < len(raw_lines) and raw_lines[index][0] > cur_indent + 1:
                        value, index = parse_block(index, raw_lines[index][0])
                        node[key] = value
                    else:
                        node[key] = None
                # continuation lines of the same sequence item
                while index < len(raw_lines) and raw_lines[index][0] > cur_indent:
                    sub_indent, sub_content = raw_lines[index]
                    sub_pair = _mapping_pair(sub_content)
                    if sub_pair is None:
                        break
                    skey, srest = sub_pair
                    index += 1
                    if srest:
                        node[skey] = _value(srest)
                    elif index < len(raw_lines) and raw_lines[index][0] > sub_indent:
                        node[skey], index = parse_block(index, raw_lines[index][0])
                    else:
                        node[skey] = None
                items.append(node)
            else:
                items.append(_value(body))
            if index < len(raw_lines) and raw_lines[index][0] > cur_indent and not \
                    raw_lines[index][1].startswith("-"):
                break
        return items, index

    def parse_map(index: int, indent: int) -> tuple[dict[str, Any], int]:
        result: dict[str, Any] = {}
        while index < len(raw_lines):
            cur_indent, content = raw_lines[index]
            if cur_indent < indent:
                break
            if cur_indent > indent:
                index += 1
                continue
            pair = _mapping_pair(content)
            if pair is None:
                index += 1
                continue
            key, rest = pair
            index += 1
            if rest:
                result[key] = _value(rest)
                continue
            if index < len(raw_lines) and raw_lines[index][0] > cur_indent:
                result[key], index = parse_block(index, raw_lines[index][0])
            else:
                result[key] = None
        return result, index

    parsed, _ = parse_block(0, raw_lines[0][0])
    return parsed


def _load_yaml_text(text: str) -> Any:
    try:  # pragma: no cover - exercised only when PyYAML is installed
        import yaml  # type: ignore

        return yaml.safe_load(text)
    except Exception:
        return parse_yaml(text)


def load_file(path: str | Path) -> Any:
    """Load a YAML or JSON file (YAML parsing handles JSON too)."""
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    if file_path.suffix.lower() == ".json":
        return json.loads(text)
    return _load_yaml_text(text)


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "workspace_root": "workspace",
    "mode_default": "creator",
    "media": {
        "target_aspect": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "video_codec": "libx264",
        "crf": 18,
        "preset": "medium",
        "pix_fmt": "yuv420p",
        "audio_codec": "aac",
        "audio_bitrate": "192k",
        "audio_sample_rate": 48000,
    },
    "analysis": {
        "sample_width": 96,
        "sample_fps": 8.0,
        "scene_threshold": 0.32,
        "min_shot_seconds": 0.18,
        "max_keyframes": 24,
        "palette_colors": 6,
    },
    "audio": {
        "analysis_sample_rate": 22050,
        "onset_sensitivity": 1.0,
        "min_bpm": 55,
        "max_bpm": 200,
        "beat_quantize": 0.02,
    },
    "timeline": {
        "min_shot_seconds": 0.22,
        "max_shot_seconds": 3.2,
        "beat_snap_tolerance": 0.06,
        "intensity_curve": "arc",
        "hook_seconds": 2.0,
        "climax_position": 0.72,
        "outro_seconds": 1.6,
    },
    "quality": {
        "min_score_to_ship": 72,
        "max_flash_hz": 3.0,
        "max_black_seconds": 0.35,
        "loudness_target_lufs": -14.0,
        "sync_tolerance_ms": 80,
        "max_retries": 2,
    },
    "safety": {
        "reject_fabricated_metrics": True,
        "require_sources_for_trends": True,
        "preserve_sources": True,
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge ``override`` into a copy of ``base``."""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _env_overrides() -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    mapping = {
        "EDITGOD_MODE": ("mode_default", int, str),
        "EDITGOD_FPS": ("media.fps", int, None),
        "EDITGOD_WIDTH": ("media.width", int, None),
        "EDITGOD_HEIGHT": ("media.height", int, None),
        "EDITGOD_CRF": ("media.crf", int, None),
    }
    for env_key, (dotted, caster, _) in mapping.items():
        raw = os.environ.get(env_key)
        if raw is None:
            continue
        node = overrides
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        try:
            node[parts[-1]] = caster(raw)
        except (TypeError, ValueError):
            node[parts[-1]] = raw
    return overrides


def load_settings(path: str | Path | None = None,
                  overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Load settings, merged over the built-in defaults."""
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    settings["sources"] = []
    candidates: list[Path] = []
    if path:
        candidates.append(Path(path))
    else:
        candidates.append(DEFAULT_SETTINGS_FILE)
        local = CONFIG_DIR / "settings.local.yaml"
        if local.exists():
            candidates.append(local)
    for candidate in candidates:
        if candidate.exists():
            loaded = _load_yaml_text(candidate.read_text(encoding="utf-8")) or {}
            if not isinstance(loaded, dict):
                raise ValueError(f"{candidate} must contain a mapping at the top level")
            settings = deep_merge(settings, loaded)
            settings["sources"].append(str(candidate))
    settings = deep_merge(settings, _env_overrides())
    if overrides:
        settings = deep_merge(settings, overrides)
    return settings


def get(settings: dict[str, Any], dotted: str, default: Any = None) -> Any:
    """Read ``a.b.c`` from a nested dict."""
    node: Any = settings
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def effects_config(path: str | Path | None = None) -> dict[str, Any]:
    return load_file(path or (CONFIG_DIR / "effects_presets.yaml")) or {}


def grades_config(path: str | Path | None = None) -> dict[str, Any]:
    return load_file(path or (CONFIG_DIR / "color_grades.yaml")) or {}
