#!/usr/bin/env python3
"""Get a working ffmpeg without root.

    python scripts/get_ffmpeg.py                 # auto: existing → GitHub build → PyPI wheel
    python scripts/get_ffmpeg.py --from pypi     # static build from the imageio-ffmpeg wheel
    python scripts/get_ffmpeg.py --from github   # BtbN static build (needs normal internet)
    python scripts/get_ffmpeg.py --check         # only report what is available

The binary lands in ``tools/ffmpeg/bin/`` (git-ignored) and is picked up
automatically by ``core.capabilities`` — no export, no PATH edit, no root.

Why two sources: GitHub release assets are the canonical static builds, but they
are served from ``objects.githubusercontent.com``, which some sandboxes block.
The PyPI wheel ships a real static binary inside the wheel, so it works wherever
PyPI is reachable.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from core import capabilities  # noqa: E402

TOOLS_DIR = SKILL_ROOT / "tools" / "ffmpeg"
BIN_DIR = TOOLS_DIR / "bin"
GITHUB_BASE = ("https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/"
               "download/latest/")
TIMEOUT = 45


def platform_asset() -> str | None:
    """BtbN asset name for this machine, or None when unsupported."""
    machine = platform.machine().lower()
    system = platform.system().lower()
    if system == "windows":
        return "ffmpeg-master-latest-win64-gpl.zip"
    if system == "linux":
        if machine in ("x86_64", "amd64"):
            return "ffmpeg-master-latest-linux64-gpl.tar.xz"
        if machine in ("aarch64", "arm64"):
            return "ffmpeg-master-latest-linuxarm64-gpl.tar.xz"
    if system == "darwin":
        return "ffmpeg-master-latest-osx64-gpl.tar.xz"
    return None


def report() -> dict:
    path, origin = capabilities.find_ffmpeg()
    probe, probe_origin = capabilities.find_ffprobe()
    return {"ffmpeg": path, "ffmpeg_origin": origin,
            "ffprobe": probe, "ffprobe_origin": probe_origin,
            "local_bin": str(BIN_DIR)}


def _download(url: str, target: Path) -> None:
    print(f"→ downloading {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "edit-god"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response, \
            open(target, "wb") as handle:
        shutil.copyfileobj(response, handle, length=1024 * 256)
    size = target.stat().st_size
    if size < 1_000_000:
        raise RuntimeError(f"download too small ({size} bytes) — probably a redirect "
                           "the network refused")
    print(f"  {size / 1e6:.1f} MB")


def _extract(archive: Path, target: Path) -> list[Path]:
    """Unpack ffmpeg/ffprobe out of a .tar.xz or .zip archive."""
    target.mkdir(parents=True, exist_ok=True)
    found: list[Path] = []
    if archive.suffix == ".zip":
        import zipfile

        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.namelist():
                name = Path(member).name
                if name in ("ffmpeg", "ffmpeg.exe", "ffprobe", "ffprobe.exe"):
                    destination = target / name
                    with bundle.open(member) as source, open(destination, "wb") as out:
                        shutil.copyfileobj(source, out)
                    os.chmod(destination, 0o755)
                    found.append(destination)
        return found
    with tarfile.open(archive, "r:*") as bundle:
        for member in bundle.getmembers():
            name = Path(member.name).name
            if name in ("ffmpeg", "ffprobe") and member.isfile():
                extracted = bundle.extractfile(member)
                if extracted is None:
                    continue
                destination = target / name
                with extracted, open(destination, "wb") as out:
                    shutil.copyfileobj(extracted, out)
                os.chmod(destination, 0o755)
                found.append(destination)
    return found


def from_github() -> bool:
    asset = platform_asset()
    if not asset:
        print(f"! no official static build for {platform.system()} {platform.machine()}")
        return False
    suffix = ".zip" if asset.endswith(".zip") else ".tar.xz"
    with tempfile.TemporaryDirectory(prefix="editgod-ffmpeg-") as tmp:
        archive = Path(tmp) / f"ffmpeg{suffix}"
        try:
            _download(GITHUB_BASE + asset, archive)
        except (urllib.error.URLError, RuntimeError, TimeoutError, OSError) as exc:
            print(f"! GitHub download failed: {type(exc).__name__}: {exc}")
            return False
        binaries = _extract(archive, BIN_DIR)
    if not binaries:
        print("! archive did not contain ffmpeg/ffprobe")
        return False
    for binary in binaries:
        print(f"  installed {binary}")
    return any(binary.name.startswith("ffmpeg") for binary in binaries)


def from_pypi() -> bool:
    """Install/copy the static binary shipped inside the imageio-ffmpeg wheel."""
    try:
        import imageio_ffmpeg  # type: ignore
    except Exception:
        print("→ installing imageio-ffmpeg from PyPI")
        proc = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                               "imageio-ffmpeg"], capture_output=True, text=True)
        if proc.returncode != 0:
            print(f"! pip failed: {(proc.stderr or proc.stdout).strip()[-400:]}")
            return False
        try:
            import imageio_ffmpeg  # type: ignore
        except Exception as exc:
            print(f"! imageio-ffmpeg still not importable: {exc}")
            return False
    exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
    if not exe.exists():
        print(f"! wheel reported {exe} but the file is missing")
        return False
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    target = BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    shutil.copy2(exe, target)
    os.chmod(target, 0o755)
    print(f"  installed {target} (static build from the imageio-ffmpeg wheel)")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="install a static ffmpeg without root")
    parser.add_argument("--from", dest="source", choices=("auto", "github", "pypi"),
                        default="auto")
    parser.add_argument("--check", action="store_true",
                        help="report what is available and exit")
    parser.add_argument("--force", action="store_true",
                        help="install a local copy even if ffmpeg already resolves")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    state = report()
    if args.check:
        payload = state
        if args.json:
            import json

            print(json.dumps(payload, indent=2))
        else:
            print(f"ffmpeg  : {state['ffmpeg'] or 'MISSING'} [{state['ffmpeg_origin']}]")
            print(f"ffprobe : {state['ffprobe'] or 'MISSING (stderr parser in use)'} "
                  f"[{state['ffprobe_origin']}]")
            print(f"local   : {state['local_bin']}")
        return 0 if state["ffmpeg"] else 3

    existing = state["ffmpeg"]
    if existing and args.source == "auto" and not args.force:
        print(f"ffmpeg already available: {existing} [{state['ffmpeg_origin']}]")
        print("nothing to do (use --from pypi --force to install a local copy)")
        return 0

    ok = False
    if args.source == "auto" and args.force:
        args.source = "pypi"
    if args.source in ("auto", "github"):
        ok = from_github()
        if not ok and args.source == "github":
            return 1
    if not ok and args.source in ("auto", "pypi"):
        ok = from_pypi()
    if not ok:
        print("\ncould not install ffmpeg automatically.")
        print("manual options:")
        print("  • pip install imageio-ffmpeg   (then core.capabilities finds it)")
        print("  • apt/dnf/brew install ffmpeg")
        print("  • download a static build and set EDITGOD_FFMPEG=/path/to/ffmpeg")
        return 1

    capabilities.detect(refresh=True)
    final = report()
    print(f"\nffmpeg now resolves to: {final['ffmpeg']} [{final['ffmpeg_origin']}]")
    print(f"ffprobe: {final['ffprobe'] or 'MISSING — media probing falls back to ffmpeg stderr'}")
    print("\nnext: python scripts/doctor.py --selftest")
    if args.json:
        import json

        print(json.dumps(final, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
