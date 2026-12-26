"""Thin, testable wrapper around ffmpeg/ffprobe.

Two responsibilities:

* run ffmpeg/ffprobe commands with predictable arguments and structured errors;
* turn a media file into a :class:`MediaInfo` dataclass, using ffprobe when it
  exists and falling back to parsing ``ffmpeg -i`` output when it does not
  (common in minimal containers where only the static ffmpeg wheel is present).
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import capabilities


class FFmpegError(RuntimeError):
    """Non-zero ffmpeg exit with the tail of stderr attached."""

    def __init__(self, command: Sequence[str], returncode: int, stderr: str):
        self.command = list(command)
        self.returncode = returncode
        self.stderr = stderr
        tail = "\n".join(stderr.strip().splitlines()[-12:])
        super().__init__(f"ffmpeg failed (exit {returncode}):\n{tail}")


@dataclass
class StreamInfo:
    index: int
    kind: str
    codec: str | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    duration: float | None = None
    sample_rate: int | None = None
    channels: int | None = None
    bitrate: int | None = None
    pix_fmt: str | None = None
    rotation: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "raw"}


@dataclass
class MediaInfo:
    path: str
    duration: float | None = None
    size_bytes: int | None = None
    format_name: str | None = None
    bitrate: int | None = None
    streams: list[StreamInfo] = field(default_factory=list)
    probed_with: str = "unknown"
    warnings: list[str] = field(default_factory=list)

    @property
    def video(self) -> StreamInfo | None:
        for stream in self.streams:
            if stream.kind == "video" and (stream.width or 0) > 0:
                return stream
        return None

    @property
    def audio(self) -> StreamInfo | None:
        for stream in self.streams:
            if stream.kind == "audio":
                return stream
        return None

    @property
    def has_audio(self) -> bool:
        return self.audio is not None

    @property
    def fps(self) -> float | None:
        video = self.video
        return video.fps if video else None

    @property
    def resolution(self) -> tuple[int, int] | None:
        video = self.video
        if video and video.width and video.height:
            return (video.width, video.height)
        return None

    @property
    def aspect_label(self) -> str | None:
        res = self.resolution
        if not res:
            return None
        width, height = res
        ratio = width / height
        for label, target in (("9:16", 9 / 16), ("16:9", 16 / 9), ("1:1", 1.0),
                              ("4:5", 4 / 5), ("4:3", 4 / 3), ("3:4", 3 / 4)):
            if abs(ratio - target) < 0.03:
                return label
        return f"{width}:{height}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "duration": self.duration,
            "size_bytes": self.size_bytes,
            "format_name": self.format_name,
            "bitrate": self.bitrate,
            "aspect": self.aspect_label,
            "probed_with": self.probed_with,
            "warnings": self.warnings,
            "streams": [s.to_dict() for s in self.streams],
        }


_TIME_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_BITRATE_RE = re.compile(r"bitrate:\s*(\d+)\s*kb/s")
_STREAM_RE = re.compile(r"Stream #(\d+):(\d+)(?:\[[^\]]*\])?(?:\([^)]*\))?:\s*(\w+):\s*([^,\n]+)(.*)")
_SIZE_RE = re.compile(r"(\d{2,5})x(\d{2,5})")
_FPS_RE = re.compile(r"([\d.]+)\s+(?:fps|tbr)")
_HZ_RE = re.compile(r"(\d+)\s+Hz")
_KBPS_RE = re.compile(r"(\d+)\s+kb/s")
_ROTATE_RE = re.compile(r"rotate\s*:\s*(-?\d+)")


def even(value: int) -> int:
    """Round down to an even integer (yuv420p requires even dimensions)."""
    return int(value) - (int(value) % 2)


def _parse_fraction(text: str) -> float | None:
    try:
        if "/" in text:
            return float(Fraction(text))
        return float(text)
    except (ValueError, ZeroDivisionError):
        return None


class FFmpeg:
    """Stateless facade over the detected ffmpeg/ffprobe binaries."""

    def __init__(self, require: bool = True):
        caps = capabilities.detect()
        self.caps = caps
        self.exe = caps.require_ffmpeg() if require else caps.ffmpeg
        self.ffprobe = caps.ffprobe

    # -- process helpers ---------------------------------------------------- #
    def run(self, args: Sequence[str], *, capture: bool = True, timeout: int = 3600,
            check: bool = True) -> subprocess.CompletedProcess[str]:
        cmd = [self.exe, "-hide_banner", "-nostdin", *args]
        proc = subprocess.run(cmd, capture_output=capture, text=True, timeout=timeout,
                              check=False)
        if check and proc.returncode != 0:
            raise FFmpegError(cmd, proc.returncode, proc.stderr or proc.stdout or "")
        return proc

    def run_bytes(self, args: Sequence[str], timeout: int = 900) -> bytes:
        cmd = [self.exe, "-hide_banner", "-nostdin", *args]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout, check=False)
        if proc.returncode != 0:
            raise FFmpegError(cmd, proc.returncode, proc.stderr.decode("utf-8", "replace"))
        return proc.stdout

    def filter_available(self, name: str) -> bool:
        return self.caps.has_filter(name)

    def encoder_available(self, name: str) -> bool:
        return bool(self.caps.encoders.get(name))

    # -- probing ------------------------------------------------------------ #
    def probe(self, path: str | Path) -> MediaInfo:
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"media not found: {file_path}")
        info = MediaInfo(path=str(file_path), size_bytes=file_path.stat().st_size)
        if self.ffprobe:
            try:
                return self._probe_ffprobe(file_path, info)
            except Exception as exc:  # fall back rather than fail
                info.warnings.append(f"ffprobe failed ({exc}); used ffmpeg stderr parser")
        return self._probe_stderr(file_path, info)

    def _probe_ffprobe(self, path: Path, info: MediaInfo) -> MediaInfo:
        proc = subprocess.run(
            [self.ffprobe, "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, timeout=120, check=False,
        )
        if proc.returncode != 0:
            raise FFmpegError([self.ffprobe or "ffprobe", str(path)], proc.returncode,
                              proc.stderr)
        data = json.loads(proc.stdout or "{}")
        fmt = data.get("format", {})
        info.probed_with = "ffprobe"
        info.format_name = fmt.get("format_name")
        info.bitrate = int(fmt["bit_rate"]) if str(fmt.get("bit_rate", "")).isdigit() else None
        duration = fmt.get("duration")
        info.duration = float(duration) if duration not in (None, "N/A") else None
        for stream in data.get("streams", []):
            kind = stream.get("codec_type", "unknown")
            si = StreamInfo(index=int(stream.get("index", 0)), kind=kind,
                            codec=stream.get("codec_name"), raw=stream)
            if kind == "video":
                si.width = stream.get("width")
                si.height = stream.get("height")
                si.fps = _parse_fraction(stream.get("avg_frame_rate", "0/0") or "0")
                if not si.fps:
                    si.fps = _parse_fraction(stream.get("r_frame_rate", "0/0") or "0")
                si.pix_fmt = stream.get("pix_fmt")
                dur = stream.get("duration")
                si.duration = float(dur) if dur not in (None, "N/A") else None
                rotation = stream.get("tags", {}).get("rotate")
                if rotation is None:
                    for side in stream.get("side_data_list", []) or []:
                        if "rotation" in side:
                            rotation = side["rotation"]
                            break
                if rotation is not None:
                    si.rotation = int(float(rotation))
            elif kind == "audio":
                si.sample_rate = int(stream.get("sample_rate", 0) or 0) or None
                si.channels = stream.get("channels")
                si.bitrate = int(stream["bit_rate"]) if str(stream.get("bit_rate", "")).isdigit() else None
            info.streams.append(si)
        if info.duration is None and info.video and info.video.duration:
            info.duration = info.video.duration
        return info

    def _probe_stderr(self, path: Path, info: MediaInfo) -> MediaInfo:
        proc = subprocess.run(
            [self.exe, "-hide_banner", "-nostdin", "-i", str(path)],
            capture_output=True, text=True, timeout=120, check=False,
        )
        text = (proc.stderr or "") + (proc.stdout or "")
        info.probed_with = "ffmpeg-stderr"
        if proc.returncode == 0 and not info.streams:
            info.warnings.append("ffmpeg reported no streams")
        match = _TIME_RE.search(text)
        if match:
            hours, minutes, seconds = match.groups()
            info.duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        br = _BITRATE_RE.search(text)
        if br:
            info.bitrate = int(br.group(1)) * 1000
        fmt = re.search(r"Input #0,\s*([^,]+),", text)
        if fmt:
            info.format_name = fmt.group(1).strip()
        for line in text.splitlines():
            m = _STREAM_RE.search(line)
            if not m:
                continue
            idx, _sid, kind, codec, rest = m.groups()
            kind = kind.strip().lower()
            # "h264 (Constrained Baseline) (avc1 / 0x31..)" -> "h264"
            codec_name = codec.strip().split(" ")[0]
            si = StreamInfo(index=int(_sid), kind=kind, codec=codec_name)
            if kind == "video":
                size = _SIZE_RE.search(rest)
                if size:
                    si.width, si.height = int(size.group(1)), int(size.group(2))
                fps = _FPS_RE.search(rest)
                if fps:
                    si.fps = _parse_fraction(fps.group(1))
                pf = re.search(r"Video:\s*[^,]+,\s*([a-z0-9]+)", line)
                if pf:
                    si.pix_fmt = pf.group(1)
                rot = _ROTATE_RE.search(text)
                if rot:
                    si.rotation = int(rot.group(1))
            elif kind == "audio":
                hz = _HZ_RE.search(rest)
                if hz:
                    si.sample_rate = int(hz.group(1))
                if "stereo" in rest:
                    si.channels = 2
                elif "mono" in rest:
                    si.channels = 1
                kbps = _KBPS_RE.search(rest)
                if kbps:
                    si.bitrate = int(kbps.group(1)) * 1000
            info.streams.append(si)
        if info.duration is None and info.video and info.video.fps and info.video.width:
            info.warnings.append(
                "container duration unknown; per-frame timestamps will be derived from fps"
            )
        if not info.streams:
            info.warnings.append("no streams parsed from ffmpeg output")
        return info

    # -- convenience -------------------------------------------------------- #
    def has_filter(self, name: str) -> bool:
        return bool(self.caps.filters.get(name, False))

    def snapshot(self, source: str | Path, timestamp: float, out_path: str | Path,
                 *, width: int | None = None, quality: int = 3) -> Path:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        args = ["-y", "-ss", f"{max(0.0, float(timestamp)):.3f}", "-i", str(source),
                "-frames:v", "1"]
        if width:
            args += ["-vf", f"scale={int(width)}:-2:flags=lanczos"]
        args += ["-q:v", str(quality), str(out)]
        self.run(args)
        return out

    def contact_sheet(self, frames: Iterable[Path], out_path: str | Path,
                      columns: int = 4, cell_width: int = 320,
                      cell_height: int | None = None) -> Path | None:
        """Grid of keyframes with correct aspect handling and spacing."""
        frames = [Path(f) for f in frames if Path(f).exists()]
        if not frames:
            return None
        if cell_height is None:
            first = self.probe(frames[0])
            video = first.video
            if video and video.width and video.height:
                cell_height = max(2, even(int(round(cell_width * video.height / video.width))))
            else:
                cell_height = even(int(round(cell_width * 16 / 9)))
        cell_height = max(2, even(cell_height))
        cell_width = max(2, even(cell_width))
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        args: list[str] = ["-y"]
        for frame in frames:
            args += ["-i", str(frame)]
        chains = []
        for i in range(len(frames)):
            chains.append(
                f"[{i}:v]scale={cell_width}:{cell_height}:force_original_aspect_ratio=decrease,"
                f"pad={cell_width}:{cell_height}:(ow-iw)/2:(oh-ih)/2:color=0x101010,"
                f"setsar=1,format=rgb24[v{i}]"
            )
        layout = "|".join(
            f"{(i % columns) * cell_width}_{(i // columns) * cell_height}"
            for i in range(len(frames))
        )
        inputs = "".join(f"[v{i}]" for i in range(len(frames)))
        chains.append(
            f"{inputs}xstack=inputs={len(frames)}:layout={layout}:fill=0x101010"
        )
        args += ["-filter_complex", ";".join(chains), "-frames:v", "1", "-q:v", "3", str(out)]
        self.run(args)
        return out
