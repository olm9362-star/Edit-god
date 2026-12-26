"""Effects master: ffmpeg filtergraph builders that actually render.

This module is the executable half of ``modules/effects_master.md``.

Graph contract
--------------
Each builder returns a list of *graph fragments*.  Fragments use placeholders:

``{in}``   the incoming video label (already substituted by the compiler)
``{out}``  the outgoing label
``{in2}``  a second input (only for effects that declare a lavfi side input)

Internal labels written as ``[name]`` are automatically namespaced by the
compiler, so the same effect can be stacked twice in one segment without
colliding.  Example::

    ["{in}split=3[base][blur][src]",
     "[blur]gblur=sigma=12[blur2]",
     "[base][blur2]blend=all_mode=screen[g1]",
     "[g1][src]blend=all_mode=screen{out}"]

Anything that changes frame size restores the target size before ``{out}``,
so chains compose in any order.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from . import capabilities


class EffectUnavailable(RuntimeError):
    """The running ffmpeg cannot render the requested effect."""


@dataclass
class EffectContext:
    width: int = 1080
    height: int = 1920
    fps: float = 30.0
    duration: float = 1.0
    intensity: float = 0.5          # 0..1, scales strength
    beat_period: float = 0.5        # seconds between beats

    def scale(self, low: float, high: float) -> float:
        return low + (high - low) * max(0.0, min(1.0, self.intensity))

    @property
    def even_w(self) -> int:
        return max(2, self.width // 2 * 2)

    @property
    def even_h(self) -> int:
        return max(2, self.height // 2 * 2)


# --------------------------------------------------------------------------- #
# Colour grading
# --------------------------------------------------------------------------- #
GRADES: dict[str, list[str]] = {
    "neutral": [],
    "cinematic": [
        "eq=contrast=1.10:saturation=1.02:gamma=0.98",
        "colorbalance=rs=-0.03:gs=0.0:bs=0.05:rm=0.02:bm=-0.02:rh=0.03:bh=0.06",
        "curves=preset=medium_contrast",
    ],
    "dark": [
        "eq=contrast=1.22:brightness=-0.05:saturation=0.92:gamma=0.92",
        "colorbalance=rs=-0.05:bs=0.04:rh=-0.02:bh=0.05",
    ],
    "neon": [
        "eq=contrast=1.16:saturation=1.42:gamma=0.96",
        "colorbalance=rs=0.06:gs=-0.04:bs=0.10:rm=-0.02:bm=0.06",
    ],
    "cold": [
        "eq=contrast=1.08:saturation=0.94",
        "colorbalance=rs=-0.06:gs=0.01:bs=0.09:rh=-0.05:bh=0.08",
    ],
    "warm": [
        "eq=contrast=1.06:saturation=1.08",
        "colorbalance=rs=0.07:gs=0.02:bs=-0.07:rh=0.06:bh=-0.05",
    ],
    "vintage": [
        "eq=contrast=0.94:saturation=0.82:gamma=1.04",
        "colorbalance=rs=0.05:bs=-0.04:rh=0.07:bh=-0.06",
        "noise=alls=6:allf=t+u",
    ],
    "high_contrast": ["eq=contrast=1.34:saturation=1.05", "curves=preset=strong_contrast"],
    "anime": [
        "eq=contrast=1.14:saturation=1.26:gamma=0.97",
        "unsharp=5:5:0.9:5:5:0.0",
    ],
    "desaturated": ["eq=saturation=0.35:contrast=1.12"],
    "bleach": ["eq=saturation=0.55:contrast=1.18:brightness=0.03",
               "colorbalance=rs=-0.02:bs=0.03"],
    "teal_orange": [
        "colorbalance=rs=-0.08:gs=-0.02:bs=0.10:rm=0.06:gm=0.01:bm=-0.08",
        "eq=contrast=1.12:saturation=1.1",
    ],
}

GRADE_REQUIRES: dict[str, tuple[str, ...]] = {
    "cinematic": ("curves",),
    "high_contrast": ("curves",),
    "anime": ("unsharp",),
    "vintage": ("noise",),
}


def _soften_grade(chain: str, strength: float) -> str:
    """Blend an ``eq`` chain toward neutral by ``strength``."""
    if not chain.startswith("eq="):
        return chain
    neutral = {"contrast": 1.0, "saturation": 1.0, "brightness": 0.0, "gamma": 1.0}
    parts = []
    for token in chain[3:].split(":"):
        key, _, value = token.partition("=")
        try:
            numeric = float(value)
        except ValueError:
            parts.append(token)
            continue
        base = neutral.get(key, numeric)
        parts.append(f"{key}={round(base + (numeric - base) * strength, 4)}")
    return "eq=" + ":".join(parts)


def grade_fragments(name: str, strength: float = 1.0) -> list[str]:
    if name not in GRADES:
        raise EffectUnavailable(
            f"unknown grade '{name}'. Available: {', '.join(sorted(GRADES))}"
        )
    if name == "neutral" or strength <= 0:
        return []
    caps = capabilities.detect()
    for required in GRADE_REQUIRES.get(name, ()):
        if not caps.has_filter(required):
            raise EffectUnavailable(f"grade '{name}' needs ffmpeg filter '{required}'")
    chains = list(GRADES[name])
    if strength < 0.999:
        chains = [_soften_grade(c, strength) for c in chains]
    return chains


# --------------------------------------------------------------------------- #
# Camera effects
# --------------------------------------------------------------------------- #
def _shake(amp_x: float, amp_y: float, freq: float, decay: float = 0.0,
           rotate: float = 0.0) -> Callable[[EffectContext, dict], list[str]]:
    def builder(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
        scale = float(params.get("scale", 1.0))
        ax, ay = amp_x * scale, amp_y * scale
        overscan = 1.0 + 2 * max(ax, ay) + abs(rotate) / 45.0
        ow = max(2, int(ctx.width * overscan) // 2 * 2)
        oh = max(2, int(ctx.height * overscan) // 2 * 2)
        decay_expr = f"*exp(-{decay:.3f}*t)" if decay > 0 else ""
        jx = f"(iw-ow)/2+{ax * ctx.width / 2:.2f}*sin(2*PI*{freq:.3f}*t){decay_expr}"
        jy = (f"(ih-oh)/2+{ay * ctx.height / 2:.2f}"
              f"*sin(2*PI*{freq * 1.31:.3f}*t+1.7){decay_expr}")
        fragments = [
            f"{{in}}scale={ow}:{oh}:flags=bicubic[shakepad]",
            f"[shakepad]crop=w={ctx.even_w}:h={ctx.even_h}:x='{jx}':y='{jy}'[shakecrop]",
        ]
        tail = "[shakecrop]"
        if rotate:
            fragments.append(
                f"{tail}rotate={rotate * math.pi / 180:.5f}*sin(2*PI*{freq * 0.7:.3f}*t)"
                f"{decay_expr}:fillcolor=black[shakerot]"
            )
            tail = "[shakerot]"
        fragments.append(f"{tail}scale={ctx.even_w}:{ctx.even_h}:flags=bicubic{{out}}")
        return fragments
    return builder


def shake_impact(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    return _shake(0.020 * ctx.scale(0.4, 1.2), 0.016 * ctx.scale(0.4, 1.2),
                  float(params.get("freq", 13.0)),
                  decay=float(params.get("decay", 6.5)))(ctx, params)


def shake_directional(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    axis = str(params.get("axis", "x"))
    amp = 0.024 * ctx.scale(0.4, 1.2)
    return _shake(amp if axis == "x" else amp * 0.2,
                  amp if axis == "y" else amp * 0.2,
                  float(params.get("freq", 9.0)),
                  decay=float(params.get("decay", 0.0)),
                  rotate=float(params.get("rotate", 0.0)))(ctx, params)


def shake_handheld(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    return _shake(0.006 * ctx.scale(0.5, 1.5), 0.006 * ctx.scale(0.5, 1.5),
                  float(params.get("freq", 1.7)))(ctx, params)


def zoom_pulse(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    """Beat-driven punch-in that decays back to 1.0."""
    amount = ctx.scale(0.04, 0.16) * float(params.get("amount", 1.0))
    decay = float(params.get("decay", 7.0))
    return [
        f"{{in}}zoompan=z='1+{amount:.4f}*exp(-{decay:.3f}*on/{ctx.fps:g})'"
        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1"
        f":s={ctx.even_w}x{ctx.even_h}:fps={ctx.fps:g}{{out}}"
    ]


def zoom_drift(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    """Slow ken-burns push/pull across the whole shot."""
    span = max(0.02, float(params.get("amount", 0.14)) * ctx.scale(0.3, 1.0))
    dur = max(0.1, ctx.duration)
    frames = max(1.0, dur * ctx.fps)
    if str(params.get("direction", "in")) == "out":
        expr = f"({1 + span:.4f}-{span:.4f}*on/{frames:.3f})"
    else:
        expr = f"(1+{span:.4f}*on/{frames:.3f})"
    return [
        f"{{in}}zoompan=z='max(1.0,{expr})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d=1:s={ctx.even_w}x{ctx.even_h}:fps={ctx.fps:g}{{out}}"
    ]


def whip_pan(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    """Directional blur + translate — the workhorse 'whip' transition."""
    direction = str(params.get("direction", "left"))
    sign = -1 if direction in ("left", "up") else 1
    amount = int(30 + 110 * ctx.intensity)
    sigma = 3 + 16 * ctx.intensity
    dur = max(0.08, ctx.duration)
    dx = f"{sign * amount}*t/{dur:.3f}"
    ow = ctx.even_w + amount * 2
    return [
        f"{{in}}scale={ow}:{ctx.even_h}:flags=bicubic[whip_pad]",
        f"[whip_pad]gblur=sigma={sigma:.2f}:steps=1[whip_blur]",
        f"[whip_blur]crop=w={ctx.even_w}:h={ctx.even_h}"
        f":x='max(0,min(iw-ow,{amount}+({dx})))':y=0{{out}}",
    ]


# --------------------------------------------------------------------------- #
# Visual effects
# --------------------------------------------------------------------------- #
def flash(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    peak = ctx.scale(0.25, 0.72) * float(params.get("strength", 1.0))
    length = float(params.get("duration", 0.07))
    start = float(params.get("at", 0.0))
    return [
        f"{{in}}eq=brightness={peak:.3f}:saturation=0.7"
        f":enable='between(t,{start:.3f},{start + length:.3f})'{{out}}"
    ]


def rgb_split(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    shift = int(round(ctx.scale(2, 22) * float(params.get("scale", 1.0))))
    vertical = max(1, shift // 3)
    return [f"{{in}}rgbashift=rh={shift}:bh=-{shift}:rv={vertical}:bv=-{vertical}{{out}}"]


def chromatic(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    shift = int(round(ctx.scale(1, 12)))
    return [f"{{in}}chromashift=cbh={shift}:crh=-{shift}{{out}}"]


def glow(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    sigma = ctx.scale(5.0, 26.0)
    gain = ctx.scale(0.06, 0.35)
    return [
        "{in}split=3[gl_base][gl_blur][gl_src]",
        f"[gl_blur]gblur=sigma={sigma:.2f}:steps=2[gl_b]",
        f"[gl_b]eq=brightness={gain:.3f}:contrast=1.04[gl_b2]",
        "[gl_base][gl_b2]blend=all_mode=screen:all_opacity=0.65[gl_mix]",
        "[gl_mix][gl_src]blend=all_mode=screen:all_opacity=0.35{out}",
    ]


def bloom_soft(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    sigma = ctx.scale(3.0, 14.0)
    return [
        "{in}split=2[bm_base][bm_src]",
        f"[bm_base]gblur=sigma={sigma:.2f}[bm_b]",
        "[bm_src][bm_b]blend=all_mode=screen:all_opacity=0.25{out}",
    ]


def grain(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    strength = int(round(ctx.scale(3, 26) * float(params.get("scale", 1.0))))
    return [f"{{in}}noise=alls={max(1, strength)}:allf=t+u{{out}}"]


def vignette(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    angle = ctx.scale(math.pi / 6, math.pi / 3.6)
    return [f"{{in}}vignette=angle={angle:.4f}:mode=backward{{out}}"]


def motion_blur(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    frames = max(2, int(round(ctx.scale(2, 5))))
    weights = " ".join(str(frames - i) for i in range(frames))
    return [f"{{in}}tmix=frames={frames}:weights='{weights}'{{out}}"]


def afterimage(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    frames = max(3, int(round(ctx.scale(3, 8))))
    weights = " ".join(str(2 ** (frames - 1 - i)) for i in range(frames))
    return [f"{{in}}tmix=frames={frames}:weights='{weights}'{{out}}"]


def glitch(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    shift = int(round(ctx.scale(3, 18)))
    noise = int(round(ctx.scale(6, 24)))
    rate = float(params.get("rate", 1.0))
    return [
        f"{{in}}rgbashift=rh={shift}:bh=-{shift}:rv=2:bv=-2[gl1]",
        f"[gl1]noise=alls={noise}:allf=t[gl2]",
        f"[gl2]scroll=horizontal=0.0006:vertical=0.015[gl3]",
        f"[gl3]eq=saturation={1 + 0.5 * ctx.intensity:.3f}:contrast=1.05"
        f":enable='lt(mod(t*{rate:.3f},1),0.22)'{{out}}",
    ]


def light_leak(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    """Warm animated gradient added in screen mode (needs a lavfi side input)."""
    opacity = ctx.scale(0.06, 0.26)
    hue = float(params.get("hue", 22))
    return [
        "{in}null[ll_base]",
        f"[{{in2}}]scale={ctx.even_w}:{ctx.even_h}:flags=bilinear,setsar=1,"
        f"hue=h={hue},format=yuv420p[ll_tint]",
        f"[ll_base][ll_tint]blend=all_mode=screen:all_opacity={opacity:.3f}{{out}}",
    ]


def sharpen(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    amount = ctx.scale(0.4, 1.3)
    return [f"{{in}}unsharp=5:5:{amount:.2f}:5:5:0.0{{out}}"]


def soft_focus(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    sigma = ctx.scale(1.2, 6.0)
    return [
        "{in}split=2[sf_base][sf_src]",
        f"[sf_base]gblur=sigma={sigma:.2f}[sf_b]",
        "[sf_b][sf_src]blend=all_mode=normal:all_opacity=0.45{out}",
    ]


def letterbox(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    ratio = float(params.get("ratio", 2.39))
    target_h = min(ctx.even_h, max(2, int(ctx.even_w / ratio) // 2 * 2))
    pad = max(0, (ctx.even_h - target_h) // 2)
    return [
        f"{{in}}crop={ctx.even_w}:{target_h}:0:(ih-{target_h})/2[lb]",
        f"[lb]pad={ctx.even_w}:{ctx.even_h}:0:{pad}:black{{out}}",
    ]


# --------------------------------------------------------------------------- #
# Typography
# --------------------------------------------------------------------------- #
def escape_drawtext(text: str) -> str:
    """Escape a drawtext payload for filtergraph parsing (expansion disabled).

    Only the characters that break filtergraph parsing need escaping; with
    ``expansion=none`` sequences like ``%{...}`` stay literal, so ``%`` is safe.
    Prefer :func:`typography` with ``textfile`` for user-generated copy.
    """
    return text.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")


def typography(ctx: EffectContext, params: dict[str, Any]) -> list[str]:
    """drawtext with fade in/out.

    ``textfile`` is strongly preferred (no escaping traps).  The renderer writes
    a UTF-8 file per text element and passes its path here.
    """
    textfile = params.get("textfile")
    text = str(params.get("text", "")).strip()
    if not textfile and not text:
        return []
    size = int(params.get("size", max(28, int(ctx.width * 0.072))))
    color = str(params.get("color", "white"))
    border = int(params.get("border", max(2, size // 20)))
    y = str(params.get("y", "h*0.76"))
    start = max(0.0, float(params.get("at", 0.0)))
    end = min(ctx.duration, float(params.get("until", ctx.duration)))
    if end <= start:
        return []
    fade = min(0.15, max(0.02, (end - start) / 4))
    alpha = (f"if(lt(t,{start + fade:.3f}),(t-{start:.3f})/{fade:.3f},"
             f"if(gt(t,{end - fade:.3f}),({end:.3f}-t)/{fade:.3f},1))")
    source = (f"textfile='{params['textfile']}'" if textfile
              else f"text='{escape_drawtext(text)}'")
    font = f"fontfile='{params['fontfile']}':" if params.get("fontfile") else ""
    return [
        f"{{in}}drawtext={font}{source}:expansion=none:fontcolor={color}"
        f":fontsize={size}:borderw={border}:bordercolor=black@0.85"
        f":x=(w-text_w)/2:y={y}:alpha='{alpha}'"
        f":enable='between(t,{start:.3f},{end:.3f})'{{out}}"
    ]


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #
Builder = Callable[[EffectContext, dict[str, Any]], list[str]]

BUILDERS: dict[str, Builder] = {
    "shake_impact": shake_impact,
    "shake_directional": shake_directional,
    "shake_handheld": shake_handheld,
    "zoom_pulse": zoom_pulse,
    "zoom_drift": zoom_drift,
    "whip_pan": whip_pan,
    "flash": flash,
    "rgb_split": rgb_split,
    "chromatic": chromatic,
    "glow": glow,
    "bloom_soft": bloom_soft,
    "grain": grain,
    "vignette": vignette,
    "motion_blur": motion_blur,
    "afterimage": afterimage,
    "glitch": glitch,
    "light_leak": light_leak,
    "sharpen": sharpen,
    "soft_focus": soft_focus,
    "letterbox": letterbox,
    "typography": typography,
}

REQUIRES: dict[str, tuple[str, ...]] = {
    "shake_impact": ("crop", "scale"),
    "shake_directional": ("crop", "scale"),
    "shake_handheld": ("crop", "scale"),
    "zoom_pulse": ("zoompan",),
    "zoom_drift": ("zoompan",),
    "whip_pan": ("gblur", "crop"),
    "flash": ("eq",),
    "rgb_split": ("rgbashift",),
    "chromatic": ("chromashift",),
    "glow": ("gblur", "blend"),
    "bloom_soft": ("gblur", "blend"),
    "grain": ("noise",),
    "vignette": ("vignette",),
    "motion_blur": ("tmix",),
    "afterimage": ("tmix",),
    "glitch": ("rgbashift", "scroll", "noise"),
    "light_leak": ("blend", "hue"),
    "sharpen": ("unsharp",),
    "soft_focus": ("gblur", "blend"),
    "letterbox": ("pad", "crop"),
    "typography": ("drawtext",),
}

# Effects that need an extra lavfi input; the spec uses {w}/{h}/{hue} placeholders.
SIDE_INPUTS: dict[str, str] = {
    "light_leak": "gradients=s={w}x{h}:c0=0xff9a3c:c1=0x120018:x0=0:y0=0"
                  ":x1={w}:y1={h}:nb_colors=2:speed=0.015:rate={fps}:d={duration}",
}

TRANSITIONS = (
    "fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight",
    "wipeup", "wipedown", "slideleft", "slideright", "slideup", "slidedown",
    "circlecrop", "rectcrop", "distance", "radial", "smoothleft", "smoothright",
    "smoothup", "smoothdown", "circleopen", "circleclose", "vertopen",
    "vertclose", "horzopen", "horzclose", "pixelize", "diagtl", "diagtr",
    "diagbl", "diagbr", "hlslice", "hrslice", "vuslice", "vdslice", "hblur",
    "zoomin", "squeezeh", "squeezev",
)


def side_input(name: str, ctx: EffectContext, params: dict[str, Any]) -> str | None:
    spec = SIDE_INPUTS.get(name)
    if not spec:
        return None
    return (spec.replace("{w}", str(ctx.even_w)).replace("{h}", str(ctx.even_h))
            .replace("{hue}", str(params.get("hue", 22)))
            .replace("{fps}", f"{ctx.fps:g}")
            .replace("{duration}", f"{max(0.1, ctx.duration):.3f}"))


def validate(name: str) -> None:
    """Raise :class:`EffectUnavailable` if this build cannot render ``name``."""
    if name == "grade":
        return
    if name not in BUILDERS:
        raise EffectUnavailable(
            f"unknown effect '{name}'. Available: grade, {', '.join(sorted(BUILDERS))}"
        )
    caps = capabilities.detect()
    missing = [f for f in REQUIRES.get(name, ()) if not caps.has_filter(f)]
    if missing:
        raise EffectUnavailable(
            f"effect '{name}' needs ffmpeg filter(s) {', '.join(missing)} — not in this build"
        )


def fragments(name: str, ctx: EffectContext, params: dict[str, Any] | None = None) -> list[str]:
    """Return graph fragments for one effect (validated)."""
    params = params or {}
    if name == "grade":
        chains = grade_fragments(str(params.get("name", "cinematic")),
                                 float(params.get("strength", 1.0)))
        if not chains:
            return []
        return ["{in}" + ",".join(chains) + "{out}"]
    validate(name)
    return BUILDERS[name](ctx, params)


def compile_fragments(frag: list[str], in_label: str, out_label: str,
                      uid: str, in2_label: str | None = None) -> list[str]:
    """Substitute placeholders and namespace internal labels."""
    if not frag:
        return []
    joined = ";".join(frag)
    internal = set(re.findall(r"\[([A-Za-z0-9_]+)\]", joined))
    statements: list[str] = []
    for statement in frag:
        text = statement.replace("{in}", in_label)
        if in2_label:
            text = text.replace("{in2}", in2_label)
        for label in internal:
            text = text.replace(f"[{label}]", f"[{uid}_{label}]")
        if "{out}" in text:
            text = text.replace("{out}", out_label)
        statements.append(text)
    return statements


# --------------------------------------------------------------------------- #
# Parameter bundles (config/effects_presets.yaml)
# --------------------------------------------------------------------------- #
def load_bundles() -> dict[str, Any]:
    """Read ``config/effects_presets.yaml``; empty dict when unavailable."""
    try:
        from . import config as config_module

        return config_module.effects_config() or {}
    except Exception:
        return {}


def bundle(name: str | None) -> dict[str, Any]:
    """Return one bundle as ``{"params": {...}, "extra": [...]}``."""
    if not name:
        return {}
    data = load_bundles()
    bundles = data.get("bundles") or {}
    entry = bundles.get(name)
    if not entry:
        return {}
    return {"params": dict(entry.get("params") or {}),
            "extra": [e for e in (entry.get("extra") or []) if e in BUILDERS],
            "name": name, "description": entry.get("description", "")}


def auto_bundle(style_labels: Sequence[str] | None) -> str | None:
    """Map style labels to a bundle name from the config."""
    mapping = (load_bundles().get("auto_bundle_by_label") or {})
    for label in style_labels or []:
        if label in mapping:
            return str(mapping[label])
    return None


def apply_bundle(effect_list: list[dict[str, Any]], bundle_data: dict[str, Any]
                 ) -> list[dict[str, Any]]:
    """Merge bundle parameter overrides and append extra effects (validated)."""
    if not bundle_data:
        return effect_list
    params_by_effect = bundle_data.get("params") or {}
    for item in effect_list:
        overrides = params_by_effect.get(item["name"])
        if isinstance(overrides, dict):
            item["params"] = {**item.get("params", {}), **overrides}
    existing = {item["name"] for item in effect_list}
    for extra in bundle_data.get("extra") or []:
        if extra in existing:
            continue
        try:
            validate(extra)
        except EffectUnavailable:
            continue
        effect_list.append({"name": extra, "params": {}})
        existing.add(extra)
    return effect_list


def available_effects() -> dict[str, bool]:
    caps = capabilities.detect()
    result: dict[str, bool] = {"grade": True}
    for name, requires in REQUIRES.items():
        result[name] = all(caps.has_filter(req) for req in requires)
    return result


def require_transition(name: str) -> str:
    """Validate an xfade transition name."""
    if name == "cut":
        return name
    if name not in TRANSITIONS:
        raise EffectUnavailable(
            f"unknown transition '{name}'. Available: {', '.join(TRANSITIONS)}"
        )
    return name
