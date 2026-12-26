"""EDIT GOD — autonomous AI video editing intelligence.

Modules
-------
``analysis``          universal video analyzer
``audio``             music measurement (BPM, beats, drops, sections)
``capabilities``      runtime tool detection (never assumes a tool exists)
``character``         character/topic intelligence
``config``            settings + dependency-free YAML fallback
``creative_engine``   concept, arc, hook and text direction
``effects``           ffmpeg filtergraph builders (the effects master)
``ffmpeg``            ffmpeg/ffprobe wrapper + media probing
``media``             frame sampling and image statistics
``memory``            persistent creator preferences
``motion``            global motion / shake / whip measurement
``music``             music finder (measure + rank + honest limits)
``orchestrator``      the resumable eleven-stage session
``paths``             workspace layout
``pool``              source footage pool
``quality_control``   post-render measurement, scoring and fixes
``render``            the video engine (segments → transitions → mux)
``research``          sourced trend/music ledger (no invented data)
``scenes``            shot detection
``style_profile``     creator DNA (measured profiles, fusion, evolution)
``timeline``          timeline model, edit director, editing operations
``virality``          structural review of the cut
"""

from pathlib import Path

__version__ = "1.0.0"

SKILL_ROOT = Path(__file__).resolve().parent.parent

__all__ = [
    "analysis", "audio", "capabilities", "character", "config", "creative_engine",
    "effects", "ffmpeg", "media", "memory", "motion", "music", "orchestrator",
    "paths", "pool", "quality_control", "render", "research", "scenes",
    "style_profile", "timeline", "virality",
]
