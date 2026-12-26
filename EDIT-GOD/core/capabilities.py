"""Runtime capability detection.

EDIT GOD never pretends a tool exists.  Every pipeline step asks this module
what is available and degrades (or refuses with an actionable message) instead
of silently faking results.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class CapabilityError(RuntimeError):
    """Raised when a required tool is missing, with install instructions."""

    def __init__(self, what: str, hint: str, docs: str = "docs/LIMITATIONS.md"):
        self.what = what
        self.hint = hint
        self.docs = docs
        super().__init__(f"{what} is required but not available. {hint} (see {docs})")


def _python_module(name: str) -> dict[str, Any]:
    try:
        module = importlib.import_module(name)
    except Exception as exc:  # ImportError or a broken binary
        return {"available": False, "error": f"{type(exc).__name__}: {exc}"}
    return {
        "available": True,
        "version": str(getattr(module, "__version__", "unknown")),
    }


def _version_of(exe: str) -> str | None:
    try:
        proc = subprocess.run(
            [exe, "-version"], capture_output=True, text=True, timeout=20, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    line = (proc.stdout or proc.stderr or "").splitlines()
    return line[0].strip() if line else None


def _candidate_paths(names: tuple[str, ...]) -> list[str]:
    found: list[str] = []
    for name in names:
        env_key = f"EDITGOD_{name.upper()}"
        env_value = os.environ.get(env_key)
        if env_value:
            found.append(env_value)
        which = shutil.which(name)
        if which:
            found.append(which)
    return found


def local_tools_bin() -> Path:
    """Where ``scripts/get_ffmpeg.py`` puts a self-contained static build."""
    return Path(__file__).resolve().parent.parent / "tools" / "ffmpeg" / "bin"


def find_ffmpeg() -> tuple[str | None, str]:
    """Locate ffmpeg. Returns ``(path, how_it_was_found)``."""
    for name in ("ffmpeg", "ffmpeg.exe"):
        local = local_tools_bin() / name
        if local.exists():
            return str(local), "tools/ffmpeg (scripts/get_ffmpeg.py)"
    for candidate in _candidate_paths(("ffmpeg",)):
        if Path(candidate).exists():
            return candidate, "env/PATH"
    try:  # bundled static build shipped by the imageio-ffmpeg wheel
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe, "python imageio-ffmpeg"
    except Exception:
        pass
    for guess in (
        "/usr/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        "/opt/homebrew/bin/ffmpeg",
        "/snap/bin/ffmpeg",
        r"C:\ffmpeg\bin\ffmpeg.exe",
    ):
        if Path(guess).exists():
            return guess, "well-known path"
    return None, "not found"


def find_ffprobe() -> tuple[str | None, str]:
    for name in ("ffprobe", "ffprobe.exe"):
        local = local_tools_bin() / name
        if local.exists():
            return str(local), "tools/ffmpeg (scripts/get_ffmpeg.py)"
    return _find_ffprobe_system()


def _find_ffprobe_system() -> tuple[str | None, str]:
    for candidate in _candidate_paths(("ffprobe",)):
        if Path(candidate).exists():
            return candidate, "env/PATH"
    for guess in (
        "/usr/bin/ffprobe",
        "/usr/local/bin/ffprobe",
        "/opt/homebrew/bin/ffprobe",
        r"C:\ffmpeg\bin\ffprobe.exe",
    ):
        if Path(guess).exists():
            return guess, "well-known path"
    return None, "not found"


@dataclass
class Capabilities:
    ffmpeg: str | None = None
    ffmpeg_origin: str = "not found"
    ffmpeg_version: str | None = None
    ffprobe: str | None = None
    ffprobe_origin: str = "not found"
    python: dict[str, Any] = field(default_factory=dict)
    filters: dict[str, bool] = field(default_factory=dict)
    encoders: dict[str, bool] = field(default_factory=dict)

    # -- derived helpers ---------------------------------------------------- #
    @property
    def has_ffmpeg(self) -> bool:
        return bool(self.ffmpeg)

    @property
    def has_ffprobe(self) -> bool:
        return bool(self.ffprobe)

    def numpy_available(self) -> bool:
        return bool(self.python.get("numpy", {}).get("available"))

    def get(self, name: str) -> dict[str, Any]:
        return self.python.get(name, {"available": False})

    def has_filter(self, name: str) -> bool:
        return bool(self.filters.get(name, False))

    def require_ffmpeg(self) -> str:
        if not self.ffmpeg:
            raise CapabilityError(
                "ffmpeg",
                "Install it (`brew install ffmpeg`, `sudo apt install ffmpeg`, or "
                "`pip install imageio-ffmpeg`) or point EDITGOD_FFMPEG at the binary.",
            )
        return self.ffmpeg

    def require_module(self, name: str) -> None:
        if not self.get(name).get("available"):
            raise CapabilityError(
                name,
                f"Install it (`pip install {name if name != 'cv2' else 'opencv-python'}`)."
                " Analysis can run without it but with reduced precision.",
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "ffmpeg": {
                "available": self.has_ffmpeg,
                "path": self.ffmpeg,
                "origin": self.ffmpeg_origin,
                "version": self.ffmpeg_version,
            },
            "ffprobe": {
                "available": self.has_ffprobe,
                "path": self.ffprobe,
                "origin": self.ffprobe_origin,
            },
            "python_modules": self.python,
            "ffmpeg_filters": self.filters,
            "ffmpeg_encoders": self.encoders,
            "degraded": self.degradation_notes(),
        }

    def degradation_notes(self) -> list[str]:
        notes: list[str] = []
        if not self.has_ffmpeg:
            notes.append(
                "ffmpeg missing: no probing, frame extraction, audio decoding, or rendering."
            )
        if not self.has_ffprobe:
            notes.append(
                "ffprobe missing: media metadata is parsed from ffmpeg stderr (slightly less detailed)."
            )
        if not self.numpy_available():
            notes.append(
                "numpy missing: analysis uses the pure-Python fallback (slower, coarser)."
            )
        for name in ("cv2", "librosa", "scipy"):
            if not self.get(name).get("available"):
                notes.append(f"{name} missing: optional precision boost unavailable.")
        return notes


_CACHE: Capabilities | None = None


def _filter_names(exe: str) -> set[str]:
    try:
        proc = subprocess.run(
            [exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=25
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    names: set[str] = set()
    for line in (proc.stdout or "").splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].startswith(("T", "S", "A", "V", "N", "|")):
            names.add(parts[1])
        elif len(parts) >= 2 and parts[0] not in {"Filters:", "-------"}:
            names.add(parts[1])
    return names


def _encoder_names(exe: str) -> set[str]:
    try:
        proc = subprocess.run(
            [exe, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=25
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    names: set[str] = set()
    for line in (proc.stdout or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith(("V", "A", "S")):
            names.add(parts[1])
    return names


IMPORTANT_FILTERS = (
    "xfade", "zoompan", "crop", "scale", "eq", "curves", "colorbalance",
    "hue", "huesaturation", "gblur", "boxblur", "unsharp", "noise", "vignette",
    "rgbashift", "chromashift", "tmix", "tblend", "minterpolate", "framerate",
    "setpts", "atempo", "afade", "amix", "loudnorm", "ebur128", "freezedetect",
    "blackdetect", "select", "showinfo", "split", "overlay", "pad", "fade",
    "rotate", "transpose", "lenscorrection", "colorchannelmixer", "normalize",
    "format", "subtitles", "ass", "drawtext", "lagfun", "prewitt",
    "convolution", "edgedetect", "perspective", "scroll", "xlua", "blend",
    "gradients", "perlin", "color", "null", "tile", "xstack", "apad", "atrim",
    "trim", "concat", "astats", "volumedetect", "silencedetect", "sidechaincompress",
)

IMPORTANT_ENCODERS = ("libx264", "libx265", "aac", "libmp3lame", "libvpx-vp9", "libwebp")


def detect(refresh: bool = False) -> Capabilities:
    """Detect and cache the capability set of the current machine."""
    global _CACHE
    if _CACHE is not None and not refresh:
        return _CACHE

    caps = Capabilities()
    caps.ffmpeg, caps.ffmpeg_origin = find_ffmpeg()
    caps.ffprobe, caps.ffprobe_origin = find_ffprobe()
    if caps.ffmpeg:
        caps.ffmpeg_version = _version_of(caps.ffmpeg)
        names = _filter_names(caps.ffmpeg)
        caps.filters = {f: (f in names) for f in IMPORTANT_FILTERS}
        encs = _encoder_names(caps.ffmpeg)
        caps.encoders = {e: (e in encs) for e in IMPORTANT_ENCODERS}

    for module in ("numpy", "cv2", "PIL", "scipy", "yaml", "imageio_ffmpeg",
                   "librosa", "soundfile", "moviepy", "pytest"):
        caps.python[module] = _python_module(module)

    _CACHE = caps
    return caps


def invalidate() -> None:
    global _CACHE
    _CACHE = None


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Report EDIT GOD runtime capabilities")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--refresh", action="store_true", help="ignore the cache")
    args = parser.parse_args(argv)
    caps = detect(refresh=args.refresh)
    if args.json:
        print(json.dumps(caps.to_dict(), indent=2))
        return 0 if caps.has_ffmpeg else 1
    print("EDIT GOD capabilities")
    print("=====================")
    print(f"ffmpeg   : {caps.ffmpeg or 'MISSING'} ({caps.ffmpeg_origin})")
    print(f"           {caps.ffmpeg_version or ''}")
    print(f"ffprobe  : {caps.ffprobe or 'MISSING (stderr parser in use)'}")
    for name, info in caps.python.items():
        state = info.get("version", "missing") if info.get("available") else "MISSING"
        print(f"{name:<9}: {state}")
    if caps.filters:
        available = [f for f, ok in caps.filters.items() if ok]
        print(f"filters  : {len(available)}/{len(caps.filters)} checked present")
    notes = caps.degradation_notes()
    if notes:
        print("\nDegradation notes:")
        for note in notes:
            print(f"  - {note}")
    return 0 if caps.has_ffmpeg else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
