"""Capability detection must never claim a tool exists."""

from __future__ import annotations

import json

from core import capabilities


def test_detect_returns_consistent_payload():
    caps = capabilities.detect(refresh=True)
    payload = caps.to_dict()
    assert set(payload) >= {"ffmpeg", "ffprobe", "python_modules", "degraded"}
    assert isinstance(payload["degraded"], list)
    if caps.has_ffmpeg:
        assert payload["ffmpeg"]["available"] is True
        assert payload["ffmpeg"]["path"]
        assert caps.ffmpeg_version and "ffmpeg" in caps.ffmpeg_version.lower()
    else:
        assert payload["ffmpeg"]["available"] is False
        assert any("ffmpeg missing" in note for note in payload["degraded"])


def test_require_ffmpeg_raises_with_actionable_hint(monkeypatch):
    caps = capabilities.detect()
    monkeypatch.setattr(caps, "ffmpeg", None)
    try:
        caps.require_ffmpeg()
    except capabilities.CapabilityError as exc:
        message = str(exc)
        assert "imageio-ffmpeg" in message
        assert "LIMITATIONS" in message
    else:  # pragma: no cover
        raise AssertionError("expected CapabilityError")


def test_require_module_reports_missing(monkeypatch):
    caps = capabilities.detect()
    monkeypatch.setitem(caps.python, "cv2", {"available": False})
    try:
        caps.require_module("cv2")
    except capabilities.CapabilityError as exc:
        assert "opencv-python" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected CapabilityError")


def test_filter_and_encoder_maps(caps):
    if not caps.has_ffmpeg:
        assert caps.filters == {}
        return
    assert caps.has_filter("scale") is True
    assert "libx264" in caps.encoders


def test_cli_json_output(capsys):
    code = capabilities.main(["--json"])
    payload = json.loads(capsys.readouterr().out)
    assert "ffmpeg" in payload
    assert code in (0, 1)
